"""Chromium CDP Multi-Viewport Web Layout & DOM Collision Adapter (Zero External Deps, Zero Image Reads)."""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import struct
import subprocess
import tempfile
import time
from typing import Any, Callable
import urllib.request

from open_app_interfaces.types import (
    AppAdapter,
    CommercialCounterpartSpec,
    FormatPolicy,
    OperationSpec,
)

_DOM_AUDIT_JS_TEMPLATE = r"""
((targetW, targetH) => {
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const docScrollW = document.documentElement.scrollWidth;
  const docScrollH = document.documentElement.scrollHeight;
  const horizontalOverflowPx = Math.max(0, docScrollW - targetW, vw - targetW);

  const isVisible = (el) => {
    const st = window.getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity || '1') < 0.02) return false;
    const r = el.getBoundingClientRect();
    return r.width > 1 && r.height > 1;
  };

  const clipped = [];
  const leafBoxes = [];
  const all = Array.from(document.querySelectorAll('body *'));

  for (const el of all) {
    if (!isVisible(el)) continue;
    const st = window.getComputedStyle(el);
    const r = el.getBoundingClientRect();
    const idDesc = el.id ? ('#' + el.id) : (el.tagName.toLowerCase() + (el.className && typeof el.className === 'string' ? '.' + el.className.trim().split(/\s+/).join('.') : ''));

    if ((st.overflowX === 'hidden' || st.overflowX === 'clip') && el.scrollWidth > el.clientWidth + 3) {
      clipped.push({ selector: idDesc, axis: 'x', client: el.clientWidth, scroll: el.scrollWidth, text: (el.innerText || '').slice(0, 60) });
    }
    if ((st.overflowY === 'hidden' || st.overflowY === 'clip') && el.scrollHeight > el.clientHeight + 3) {
      clipped.push({ selector: idDesc, axis: 'y', client: el.clientHeight, scroll: el.scrollHeight, text: (el.innerText || '').slice(0, 60) });
    }

    const directText = Array.from(el.childNodes).filter(n => n.nodeType === 3 && n.textContent.trim().length > 0).map(n => n.textContent.trim()).join(' ');
    const isInteractive = ['BUTTON', 'A', 'INPUT', 'SELECT', 'TEXTAREA'].includes(el.tagName);
    if (directText.length > 0 || isInteractive) {
      leafBoxes.push({
        el,
        selector: idDesc,
        tag: el.tagName.toLowerCase(),
        text: (directText || el.value || el.getAttribute('aria-label') || '').slice(0, 60),
        x: Math.round(r.left * 10) / 10,
        y: Math.round(r.top * 10) / 10,
        w: Math.round(r.width * 10) / 10,
        h: Math.round(r.height * 10) / 10,
      });
    }
  }

  const overlaps = [];
  for (let i = 0; i < leafBoxes.length; i++) {
    for (let j = i + 1; j < leafBoxes.length; j++) {
      const a = leafBoxes[i];
      const b = leafBoxes[j];
      if (a.el.contains(b.el) || b.el.contains(a.el)) continue;
      const dx = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x);
      const dy = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
      if (dx > 2 && dy > 2) {
        overlaps.push({
          a: a.selector,
          b: b.selector,
          text_a: a.text,
          text_b: b.text,
          overlap_px2: Math.round(dx * dy * 10) / 10,
        });
      }
    }
  }

  return {
    viewport: [targetW, targetH],
    layout_viewport: [vw, vh],
    document_scroll_wh: [docScrollW, docScrollH],
    horizontal_overflow_px: horizontalOverflowPx,
    clipped_elements: clipped,
    overlapping_pairs: overlaps,
    measured_element_count: leafBoxes.length,
    layout_clean: horizontalOverflowPx <= 2 && clipped.length === 0 && overlaps.length === 0,
  };
})(__TARGET_W__, __TARGET_H__)
"""


class _MinimalLocalWsClient:
    """RFC-6455 localhost WebSocket client using 100% Python stdlib `socket`."""

    def __init__(self, ws_url: str, timeout_s: float = 15.0) -> None:
        # ws://127.0.0.1:<port>/devtools/page/<id>
        rest = ws_url.split("ws://", 1)[1]
        host_port, path = rest.split("/", 1)
        host, port_s = host_port.split(":")
        self.sock = socket.create_connection((host, int(port_s)), timeout=timeout_s)
        key = base64.b64encode(secrets.token_bytes(16)).decode("ascii")
        handshake = (
            f"GET /{path} HTTP/1.1\r\n"
            f"Host: {host_port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(handshake.encode("ascii"))
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise RuntimeError("WebSocket handshake EOF")
            buf += chunk
        self._leftover = buf.split(b"\r\n\r\n", 1)[1]
        self._msg_id = 0

    def _recv_exact(self, n: int) -> bytes:
        while len(self._leftover) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise RuntimeError("WebSocket unexpected EOF")
            self._leftover += chunk
        out, self._leftover = self._leftover[:n], self._leftover[n:]
        return out

    def send_json(self, obj: dict[str, Any]) -> None:
        payload = json.dumps(obj).encode("utf-8")
        mask = secrets.token_bytes(4)
        header = bytearray([0x81])
        plen = len(payload)
        if plen < 126:
            header.append(0x80 | plen)
        elif plen < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", plen))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", plen))
        header.extend(mask)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes(header) + masked)

    def recv_json(self) -> dict[str, Any]:
        while True:
            b0, b1 = self._recv_exact(2)
            opcode = b0 & 0x0F
            masked = (b1 & 0x80) != 0
            length = b1 & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._recv_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._recv_exact(8))[0]
            mask_key = self._recv_exact(4) if masked else b""
            data = self._recv_exact(length)
            if masked:
                data = bytes(b ^ mask_key[i % 4] for i, b in enumerate(data))
            if opcode == 0x8:
                raise RuntimeError("WebSocket closed by peer")
            if opcode == 0x9:
                # Pong
                self.sock.sendall(b"\x8a\x80" + secrets.token_bytes(4))
                continue
            if opcode == 0x1:
                return json.loads(data.decode("utf-8", "replace"))

    def call_cdp(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self._msg_id += 1
        want_id = self._msg_id
        self.send_json({"id": want_id, "method": method, "params": params or {}})
        while True:
            msg = self.recv_json()
            if msg.get("id") == want_id:
                if "error" in msg:
                    raise RuntimeError(f"CDP error on {method}: {msg['error']}")
                return msg.get("result") or {}

    def close(self) -> None:
        try:
            self.sock.close()
        except Exception:
            pass


def _pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class WebFrontendAdapter(AppAdapter):
    spec = CommercialCounterpartSpec(
        app_id="web_frontend",
        open_source_app="Chromium Headless CDP Layout & Responsive Breakpoint Inspector (Isolated Profile)",
        commercial_counterparts=(
            "Google Chrome DevTools Protocol (CDP) / Lighthouse Layout Audit",
            "Playwright / BrowserStack Multi-Viewport Visual & DOM Geometry Testing",
        ),
        commercial_format_and_sdk=(
            "Frontend engineers author HTML/CSS/JS freely in CLI/IDE, then run automated multi-viewport "
            "overflow/clipping/collision checks alongside interactive browser testing."
        ),
        oss_raw_bypass_risk=(
            "Agents write blind CSS/HTML without ever rendering in Chromium, producing horizontal "
            "mobile overflow, overlapping flex/grid cards, or clipped button labels—or steal live HttpOnly cookies if sharing browser profile."
        ),
        format_policy=FormatPolicy.SHARED_USER_ENVIRONMENT,
        interface_scope=(
            "audit_responsive_layout (renders URL or local HTML across desktop/tablet/mobile viewports in an isolated ephemeral profile and checks horizontal overflow, text clipping & 2D element collisions with zero image reads)",
        ),
        gui_indispensable_scope=(
            "Interactive hover/drag/modal UX verification, aesthetic visual polish, and authenticated live SSO browser workflows on :99.",
        ),
    )

    def operations(self) -> list[OperationSpec]:
        return [
            OperationSpec(
                name="audit_responsive_layout",
                summary="Render a local HTML file or localhost URL in an isolated headless Chromium across multiple viewports and report overflow, clipping & overlaps (zero image reads).",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["url_or_path"],
                    "properties": {
                        "url_or_path": {"type": "string"},
                        "viewports": {
                            "type": "array",
                            "items": {"type": "array", "items": {"type": "integer"}},
                            "default": [[1440, 900], [768, 1024], [375, 812]],
                        },
                    },
                },
            ),
        ]

    def _dispatch_map(self) -> dict[str, Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]]:
        return {
            "audit_responsive_layout": self._audit_responsive,
        }

    def _audit_responsive(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        raw_target = str(params["url_or_path"]).strip()
        if raw_target.startswith(("http://", "https://", "file://")):
            url = raw_target
        else:
            fp = Path(raw_target).resolve()
            if not fp.is_file():
                raise FileNotFoundError(str(fp))
            url = fp.as_uri()

        viewports = params.get("viewports") or [[1440, 900], [768, 1024], [375, 812]]
        chr_bin = shutil.which("chromium") or shutil.which("chromium-browser") or shutil.which("google-chrome")
        if not chr_bin:
            raise RuntimeError("Chromium browser is not installed in this image")

        port = _pick_free_port()
        with tempfile.TemporaryDirectory(prefix="oai_chr_audit_") as prof_dir:
            proc = subprocess.Popen(
                [
                    chr_bin,
                    "--headless",
                    "--no-sandbox",
                    "--disable-gpu",
                    "--disable-dev-shm-usage",
                    "--no-first-run",
                    f"--user-data-dir={prof_dir}",
                    f"--remote-debugging-port={port}",
                    "about:blank",
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                ws_url = None
                for _ in range(50):
                    try:
                        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=1.0) as resp:
                            tabs = json.loads(resp.read().decode("utf-8"))
                        for t in tabs:
                            if t.get("type") == "page" and t.get("webSocketDebuggerUrl"):
                                ws_url = t["webSocketDebuggerUrl"]
                                break
                        if ws_url:
                            break
                    except Exception:
                        time.sleep(0.2)
                if not ws_url:
                    raise RuntimeError("Timed out waiting for headless Chromium CDP endpoint")

                ws = _MinimalLocalWsClient(ws_url)
                try:
                    ws.call_cdp("Page.enable")
                    ws.call_cdp("Runtime.enable")
                    ws.call_cdp("Page.navigate", {"url": url})
                    time.sleep(0.8)

                    vp_reports = []
                    for vw, vh in viewports:
                        ws.call_cdp(
                            "Emulation.setDeviceMetricsOverride",
                            {"width": int(vw), "height": int(vh), "deviceScaleFactor": 1, "mobile": int(vw) < 600},
                        )
                        time.sleep(0.25)
                        expr = _DOM_AUDIT_JS_TEMPLATE.replace("__TARGET_W__", str(int(vw))).replace("__TARGET_H__", str(int(vh)))
                        ev = ws.call_cdp(
                            "Runtime.evaluate",
                            {"expression": expr, "returnByValue": True},
                        )
                        val = (ev.get("result") or {}).get("value") or {}
                        vp_reports.append(val)

                    all_clean = all(bool(r.get("layout_clean")) for r in vp_reports)
                    return {
                        "url": url,
                        "all_viewports_clean": all_clean,
                        "viewports": vp_reports,
                    }
                finally:
                    ws.close()
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except Exception:
                    proc.kill()
