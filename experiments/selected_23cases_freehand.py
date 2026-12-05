"""Run the 23 selected high-quality CoDesk cases in shared mode using the Freehand harness.

Preserves every case's exact desktop environment, GUI driver (`qwen_cua_driver` for the
21 qwen-cua cases, `desktop` for EC-01/EC-03), UID/X11 boundary, and read-only grader,
while replacing the agent runtime with authentic Freehand 1.1.1 (`bash` + `finish`,
editable `/freehand/harness/{prompt.md,config.json,transcript.json,src/}`).

API credentials never enter any container: each agent talks over a bind-mounted Unix
socket (`/freehand_ipc/api.sock`) to a host-side Responses API gateway that handles
upstream SSE collection, model mapping (`gpt-6.1-sol` -> `substrate-gpt-6.1-sol`),
transient capacity retries, and host-side gateway tracing.
"""
from __future__ import annotations

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from typing import Any
import urllib.error
import urllib.request

from experiments import authentic_workstation_v1 as aw_mod
from experiments import curated_8cases_v1 as c8_mod
from experiments import exam_contention_v1 as ec1_mod
from experiments import exam_contention_v2 as ec2_mod
from experiments import novel_frontier_v1 as nf1_mod
from experiments import novel_frontier_v2 as nf2_mod
from tasks.curated_23cases_v1.registry import SELECTED_23_BY_ID, SELECTED_23_IDS

DEFAULT_TIMEOUT_S = 7200
DEFAULT_MAX_TURNS = 1000
DEFAULT_IMAGE_HISTORY_LIMIT = 4


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def read_json_safe(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        val = json.loads(path.read_text(encoding="utf-8"))
        return val if isinstance(val, dict) else {}
    except Exception:
        return {}


def case_family(task_id: str) -> str:
    if task_id in ("EC-01", "EC-03"):
        return "ec_v1"
    if task_id in c8_mod.CURATED_8_BY_ID:
        return "curated_v2"
    if task_id in aw_mod.AW_BY_ID:
        return "aw_v1"
    if task_id in nf1_mod.NF_BY_ID:
        return "nf_v1"
    if task_id in nf2_mod.NF_BY_ID:
        return "nf_v2"
    raise ValueError(f"Unknown task_id: {task_id}")


# ---------------------------------------------------------------------------
# Host-side Freehand Responses API Gateway (SSE -> JSON + capacity retries)
# ---------------------------------------------------------------------------

def _collect_sse_response(resp) -> dict[str, Any]:
    ct = (resp.headers.get("Content-Type") or "").lower()
    if "text/event-stream" not in ct:
        obj = json.loads(resp.read().decode("utf-8", "replace"))
        if not isinstance(obj, dict):
            raise ValueError("Expected JSON object from Responses API")
        return obj
    items: dict[int, dict[str, Any]] = {}
    terminal: dict[str, Any] | None = None
    for raw_line in resp:
        if not raw_line.startswith(b"data:"):
            continue
        data = raw_line[5:].strip()
        if not data or data == b"[DONE]":
            continue
        try:
            event = json.loads(data.decode("utf-8", "replace"))
        except json.JSONDecodeError:
            continue
        kind = event.get("type")
        if kind == "response.output_item.done":
            idx = event.get("output_index")
            item = event.get("item")
            if isinstance(idx, int) and isinstance(item, dict):
                items[idx] = item
        elif kind in ("response.completed", "response.incomplete", "response.failed"):
            obj = event.get("response")
            if isinstance(obj, dict):
                if not obj.get("output") and items:
                    obj["output"] = [items[k] for k in sorted(items)]
                terminal = obj
                break
        elif kind == "error":
            return {"status": "failed", "error": event.get("error", event)}
    if terminal is not None:
        return terminal
    raise ValueError("Upstream SSE stream ended without a terminal response event")


def _is_transient_capacity_error(obj: dict[str, Any]) -> bool:
    if obj.get("status") != "failed":
        return False
    msg = json.dumps(obj.get("error") or {}, ensure_ascii=False).lower()
    return any(tok in msg for tok in ("at capacity", "overloaded", "rate_limit", "rate limit", "too many requests", "temporarily unavailable"))


def _is_client_schema_error(obj: dict[str, Any]) -> bool:
    if obj.get("status") != "failed":
        return False
    msg = json.dumps(obj.get("error") or {}, ensure_ascii=False).lower()
    return any(tok in msg for tok in (
        "no tool call found",
        "invalid_request_error",
        "invalid image",
        "missing required",
        "context_length_exceeded",
        "bad request",
        "unexpected",
    ))

def _redact_secret(val: Any, api_key: str) -> Any:
    if not api_key:
        return val
    text = json.dumps(val, ensure_ascii=False).replace(api_key, "[redacted]")
    return json.loads(text)


class FreehandApiGateway(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self,
        *,
        upstream_base: str,
        api_key: str,
        model_name: str,
        upstream_model: str | None,
        capability: str,
        trace_log: Path,
        upstream_timeout: int = 900,
    ) -> None:
        self.upstream_url = upstream_base.rstrip("/") + "/responses"
        self.api_key = api_key
        self.model_name = model_name
        self.candidates: list[str] = []
        for item in (upstream_model, f"substrate-{model_name}", f"copilot-{model_name}", model_name):
            if item and item not in self.candidates:
                self.candidates.append(item)
        self.capability = capability
        self.trace_log = trace_log
        self.trace_log.parent.mkdir(parents=True, exist_ok=True)
        self.trace_lock = threading.Lock()
        self.upstream_timeout = upstream_timeout
        self.request_count = 0
        super().__init__(("127.0.0.1", 0), FreehandApiGatewayHandler)


class FreehandApiGatewayHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_unused: Any) -> None:
        return

    def _reply(self, status: int, body_obj: dict[str, Any], retry_after: str | None = None) -> None:
        raw = json.dumps(body_obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Connection", "close")
        if retry_after and "\n" not in retry_after and "\r" not in retry_after:
            self.send_header("Retry-After", retry_after)
        self.end_headers()
        try:
            self.wfile.write(raw)
            self.wfile.flush()
        except OSError:
            pass
        self.close_connection = True

    def do_POST(self) -> None:
        srv: FreehandApiGateway = self.server  # type: ignore[assignment]
        expected = f"/{srv.capability}/v1/responses"
        if not secrets.compare_digest(self.path.encode(), expected.encode()):
            self._reply(404, {"error": {"message": "Not found"}})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 64 * 1024 * 1024:
                raise ValueError("Invalid Content-Length")
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(payload, dict) or not isinstance(payload.get("model"), str):
                raise ValueError("Expected Responses payload with model")
        except Exception as exc:
            self._reply(400, {"error": {"message": str(exc), "type": "invalid_request_error"}})
            return

        started = time.monotonic()
        attempts: list[dict[str, Any]] = []
        model_idx = 0
        final_status = 502
        final_retry_after: str | None = None
        final_obj: dict[str, Any] = {"error": {"message": "Upstream request failed"}}
        used_model = srv.candidates[0]

        for retry_idx in range(10):
            used_model = srv.candidates[min(model_idx, len(srv.candidates) - 1)]
            upstream_payload = dict(payload, stream=True)
            if upstream_payload.get("model") == srv.model_name and used_model != srv.model_name:
                upstream_payload["model"] = used_model
            req = urllib.request.Request(
                srv.upstream_url,
                data=json.dumps(upstream_payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8"),
                method="POST",
                headers={
                    "Authorization": f"Bearer {srv.api_key}",
                    "Content-Type": "application/json",
                    "Accept": "text/event-stream",
                },
            )
            try:
                with urllib.request.urlopen(req, timeout=srv.upstream_timeout) as resp:
                    obj = _collect_sse_response(resp)
                    if obj.get("model") == used_model and used_model != srv.model_name:
                        obj["model"] = srv.model_name
                    if _is_transient_capacity_error(obj) and retry_idx < 9:
                        attempts.append({"attempt": retry_idx + 1, "status": 200, "sse_capacity_retry": True, "upstream_model": used_model})
                        time.sleep(min(60.0, 10.0 + 5.0 * retry_idx))
                        continue
                    if obj.get("status") == "failed":
                        final_status = 400 if _is_client_schema_error(obj) else 502
                    else:
                        final_status = resp.status
                    final_obj = _redact_secret(obj, srv.api_key) if final_status != 200 else obj
                    attempts.append({"attempt": retry_idx + 1, "status": final_status, "upstream_model": used_model})
                    break
            except urllib.error.HTTPError as exc:
                code = exc.code
                ra = exc.headers.get("Retry-After") if exc.headers else None
                raw_err = exc.read().decode("utf-8", "replace")
                attempts.append({"attempt": retry_idx + 1, "status": code, "upstream_model": used_model})
                if code == 403 and model_idx + 1 < len(srv.candidates) and retry_idx < 9:
                    model_idx += 1
                    continue
                if code in (408, 409, 429, 500, 502, 503, 504) and retry_idx < 9:
                    try:
                        wait_s = min(max(float(ra), 3.0), 45.0) if ra else min(45.0, 8.0 + 4.0 * retry_idx)
                    except ValueError:
                        wait_s = 12.0
                    time.sleep(wait_s)
                    continue
                try:
                    err_obj = json.loads(raw_err)
                except ValueError:
                    err_obj = {"error": {"message": f"Upstream HTTP {code}: {raw_err[:800]}"}}
                final_status = code
                final_retry_after = ra
                final_obj = _redact_secret(err_obj, srv.api_key)
                break
            except Exception as exc:
                attempts.append({"attempt": retry_idx + 1, "error": f"{type(exc).__name__}: {exc}", "upstream_model": used_model})
                if retry_idx < 9:
                    time.sleep(min(45.0, 8.0 + 4.0 * retry_idx))
                    continue
                final_status = 502
                final_obj = {"error": {"message": f"Upstream stream error: {type(exc).__name__}: {exc}"}}
                break

        with srv.trace_lock:
            srv.request_count += 1
            rec = {
                "n": srv.request_count,
                "ts": round(time.time(), 3),
                "status": final_status,
                "response_status": final_obj.get("status") if isinstance(final_obj, dict) else None,
                "upstream_model": used_model,
                "usage": final_obj.get("usage") if isinstance(final_obj, dict) else None,
                "latency_s": round(time.monotonic() - started, 3),
                "attempts": attempts,
                "error": final_obj.get("error") if final_status != 200 and isinstance(final_obj, dict) else None,
            }
            with srv.trace_log.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

        self._reply(final_status, final_obj, retry_after=final_retry_after)


# ---------------------------------------------------------------------------
# Host-side Unix-socket bridges: api.sock (TCP forward) & gui.sock (GUI RPC)
# ---------------------------------------------------------------------------

def _pipe_sockets(src: socket.socket, dst: socket.socket) -> None:
    try:
        while True:
            buf = src.recv(65536)
            if not buf:
                break
            dst.sendall(buf)
    except OSError:
        pass
    finally:
        try:
            dst.shutdown(socket.SHUT_WR)
        except OSError:
            pass


class FreehandHostBridge:
    """Exposes api.sock (-> host FreehandApiGateway) and gui.sock (-> benchmark GUI handler)."""

    def __init__(self, ipc_dir: Path, gateway_port: int, gui_handler: dict[str, Any]) -> None:
        self.ipc_dir = ipc_dir
        self.ipc_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.ipc_dir, 0o777)
        self.api_sock_path = self.ipc_dir / "api.sock"
        self.gui_sock_path = self.ipc_dir / "gui.sock"
        self.gateway_port = gateway_port
        self.gui_handler = gui_handler
        self._stop = threading.Event()
        self._sockets: list[socket.socket] = []

    def start(self) -> None:
        for p in (self.api_sock_path, self.gui_sock_path):
            if p.exists():
                p.unlink()
        api_srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        api_srv.bind(str(self.api_sock_path))
        os.chmod(self.api_sock_path, 0o666)
        api_srv.listen(64)
        api_srv.settimeout(0.5)
        self._sockets.append(api_srv)
        threading.Thread(target=self._accept_api, args=(api_srv,), daemon=True).start()

        gui_srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        gui_srv.bind(str(self.gui_sock_path))
        os.chmod(self.gui_sock_path, 0o666)
        gui_srv.listen(64)
        gui_srv.settimeout(0.5)
        self._sockets.append(gui_srv)
        threading.Thread(target=self._accept_gui, args=(gui_srv,), daemon=True).start()

    def _accept_api(self, srv: socket.socket) -> None:
        while not self._stop.is_set():
            try:
                client, _ = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle_api, args=(client,), daemon=True).start()

    def _handle_api(self, client: socket.socket) -> None:
        upstream = None
        try:
            client.settimeout(None)
            upstream = socket.create_connection(("127.0.0.1", self.gateway_port), timeout=30)
            upstream.settimeout(None)
            t1 = threading.Thread(target=_pipe_sockets, args=(client, upstream), daemon=True)
            t2 = threading.Thread(target=_pipe_sockets, args=(upstream, client), daemon=True)
            t1.start(); t2.start()
            t1.join(); t2.join()
        except OSError:
            pass
        finally:
            for s in (client, upstream):
                if s is not None:
                    try:
                        s.close()
                    except OSError:
                        pass

    def _accept_gui(self, srv: socket.socket) -> None:
        while not self._stop.is_set():
            try:
                client, _ = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle_gui, args=(client,), daemon=True).start()

    def _handle_gui(self, client: socket.socket) -> None:
        with client:
            try:
                chunks: list[bytes] = []
                while True:
                    chunk = client.recv(65536)
                    if not chunk:
                        break
                    chunks.append(chunk)
                raw = b"".join(chunks).decode("utf-8", "replace").strip()
                if not raw:
                    return
                req = json.loads(raw)
                action = req.get("action")
                if action == "list":
                    resp = {"ok": True, "tools": self.gui_handler["list"]()}
                elif action == "call":
                    out = self.gui_handler["call"](str(req.get("name") or ""), dict(req.get("arguments") or {}))
                    resp = {"ok": True, "result": out}
                else:
                    resp = {"ok": False, "error": f"Unknown GUI RPC action: {action!r}"}
                client.sendall((json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8"))
            except Exception as exc:
                try:
                    client.sendall((json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}) + "\n").encode("utf-8"))
                except OSError:
                    pass

    def close(self) -> None:
        self._stop.set()
        for s in self._sockets:
            try:
                s.close()
            except OSError:
                pass
        for p in (self.api_sock_path, self.gui_sock_path):
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass


# ---------------------------------------------------------------------------
# In-container scripts: freehand_entry.py & desktop.py
# ---------------------------------------------------------------------------

FREEHAND_ENTRY_SOURCE = r'''#!/usr/bin/env python3
"""Start local TCP->Unix forwarder for Freehand API gateway, then run Freehand run.sh."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading


def pipe(src: socket.socket, dst: socket.socket) -> None:
    try:
        while True:
            buf = src.recv(65536)
            if not buf:
                break
            dst.sendall(buf)
    except OSError:
        pass
    finally:
        try:
            dst.shutdown(socket.SHUT_WR)
        except OSError:
            pass


def start_forwarder(unix_path: str) -> tuple[socket.socket, int]:
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    srv.listen(64)
    port = srv.getsockname()[1]

    def loop() -> None:
        while True:
            try:
                client, _ = srv.accept()
            except OSError:
                break

            def handle(c: socket.socket) -> None:
                u = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                try:
                    c.settimeout(None)
                    u.connect(unix_path)
                    u.settimeout(None)
                    t1 = threading.Thread(target=pipe, args=(c, u), daemon=True)
                    t2 = threading.Thread(target=pipe, args=(u, c), daemon=True)
                    t1.start(); t2.start()
                    t1.join(); t2.join()
                except OSError:
                    pass
                finally:
                    for s in (c, u):
                        try:
                            s.close()
                        except OSError:
                            pass

            threading.Thread(target=handle, args=(client,), daemon=True).start()

    threading.Thread(target=loop, daemon=True).start()
    return srv, port


def main() -> int:
    os.umask(0o002)
    harness = Path(os.environ["FREEHAND_HARNESS"])
    api_sock = os.environ["FREEHAND_API_SOCK"]
    capability = os.environ["FREEHAND_API_CAPABILITY"]
    srv, port = start_forwarder(api_sock)
    cfg_path = harness / "config.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    cfg["api_base"] = f"http://127.0.0.1:{port}/{capability}"
    cfg_path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    try:
        cp = subprocess.run(["bash", str(harness / "src/run.sh")], cwd=str(harness))
        return cp.returncode
    finally:
        try:
            srv.close()
        except OSError:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
'''

DESKTOP_HELPER_SOURCE = r'''#!/usr/bin/env python3
"""Bash-callable Desktop GUI bridge for Freehand with automatic image attachment."""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import socket
import sys
from typing import Any

GUI_SOCK = os.environ.get("FREEHAND_GUI_SOCK", "/freehand_ipc/gui.sock")
DRIVER = os.environ.get("FREEHAND_GUI_DRIVER", "qwen_cua")
DEFAULT_SESSION = os.environ.get("FREEHAND_SESSION", "")


def attach_image(path: Path) -> None:
    manifest_env = os.environ.get("FREEHAND_IMAGE_MANIFEST")
    if not manifest_env:
        return
    manifest = Path(manifest_env)
    paths = json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else []
    paths.append(str(path.resolve()))
    manifest.write_text(json.dumps(paths) + "\n", encoding="utf-8")


def rpc(payload: dict[str, Any]) -> dict[str, Any]:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(180)
        s.connect(GUI_SOCK)
        s.sendall((json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8"))
        s.shutdown(socket.SHUT_WR)
        chunks: list[bytes] = []
        while True:
            buf = s.recv(65536)
            if not buf:
                break
            chunks.append(buf)
    raw = b"".join(chunks).decode("utf-8", "replace").strip()
    if not raw:
        raise RuntimeError("Empty response from GUI bridge")
    return json.loads(raw)


def emit_tool_result(tool: str, resp: dict[str, Any]) -> int:
    if not resp.get("ok"):
        print(json.dumps({"ok": False, "tool": tool, "error": resp.get("error")}, ensure_ascii=False))
        return 1
    result = resp.get("result") or {}
    is_err = bool(result.get("isError"))
    texts: list[str] = []
    images: list[str] = []
    shot_dir = Path(os.environ.get("FREEHAND_HARNESS", "/freehand/harness")) / "log/screenshots"
    shot_dir.mkdir(parents=True, exist_ok=True)
    for idx, item in enumerate(result.get("content") or []):
        if not isinstance(item, dict):
            continue
        t = item.get("type")
        if t == "text":
            texts.append(str(item.get("text") or ""))
        elif t == "image" and item.get("data"):
            mime = str(item.get("mimeType") or "image/png")
            ext = ".jpg" if "jpeg" in mime or "jpg" in mime else ".png"
            fname = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f") + f"_{idx}{ext}"
            out_p = shot_dir / fname
            out_p.write_bytes(base64.b64decode(item["data"]))
            attach_image(out_p)
            images.append(str(out_p))
    out: dict[str, Any] = {"ok": not is_err, "tool": tool}
    if images:
        out["images"] = images
        out["image_attached"] = bool(os.environ.get("FREEHAND_IMAGE_MANIFEST"))
    if texts:
        out["text"] = "\n".join(texts)
    print(json.dumps(out, ensure_ascii=False))
    return 1 if is_err else 0


def call_tool(name: str, arguments: dict[str, Any]) -> int:
    args = dict(arguments)
    if DRIVER == "qwen_cua" and DEFAULT_SESSION and "session" not in args:
        args["session"] = DEFAULT_SESSION
    resp = rpc({"action": "call", "name": name, "arguments": args})
    return emit_tool_result(name, resp)


def _target_args(app: str | None) -> dict[str, Any]:
    return {"app": app} if app else {"scope": "desktop"}


def main() -> int:
    ap = argparse.ArgumentParser(description="Freehand Desktop GUI helper")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list-tools")
    vi = sub.add_parser("view-image")
    vi.add_argument("path")

    ca = sub.add_parser("call")
    ca.add_argument("tool_name")
    ca.add_argument("args_json", nargs="?", default="{}")

    sub.add_parser("state")

    sc = sub.add_parser("screenshot")
    sc.add_argument("--app", default=None)

    axs = sub.add_parser("ax-state")
    axs.add_argument("app")
    axs.add_argument("--force-full", action="store_true")

    axsc = sub.add_parser("ax-screenshot")
    axsc.add_argument("app")
    axsc.add_argument("--force-full", action="store_true")

    cl = sub.add_parser("click")
    cl.add_argument("x", nargs="?", type=float, default=None)
    cl.add_argument("y", nargs="?", type=float, default=None)
    cl.add_argument("--app", default=None)
    cl.add_argument("--element", type=int, default=None)
    cl.add_argument("--button", default=None)
    cl.add_argument("--count", type=int, default=None)

    dc = sub.add_parser("double-click")
    dc.add_argument("x", nargs="?", type=float, default=None)
    dc.add_argument("y", nargs="?", type=float, default=None)
    dc.add_argument("--app", default=None)
    dc.add_argument("--element", type=int, default=None)

    rc = sub.add_parser("right-click")
    rc.add_argument("x", nargs="?", type=float, default=None)
    rc.add_argument("y", nargs="?", type=float, default=None)
    rc.add_argument("--app", default=None)
    rc.add_argument("--element", type=int, default=None)

    ct = sub.add_parser("click-type")
    ct.add_argument("x", type=float)
    ct.add_argument("y", type=float)
    ct.add_argument("text")
    ct.add_argument("--enter", action="store_true")

    dr = sub.add_parser("drag")
    dr.add_argument("x1", type=float)
    dr.add_argument("y1", type=float)
    dr.add_argument("x2", type=float)
    dr.add_argument("y2", type=float)
    dr.add_argument("--app", default=None)

    mv = sub.add_parser("move")
    mv.add_argument("x", type=float)
    mv.add_argument("y", type=float)

    sr = sub.add_parser("scroll")
    sr.add_argument("direction_or_x")
    sr.add_argument("y_opt", nargs="?", type=float, default=None)
    sr.add_argument("--amount", type=int, default=3)
    sr.add_argument("--clicks", type=int, default=4)
    sr.add_argument("--x", type=float, default=None)
    sr.add_argument("--y", type=float, default=None)
    sr.add_argument("--app", default=None)

    tp = sub.add_parser("type")
    tp.add_argument("text")
    tp.add_argument("--app", default=None)

    ky = sub.add_parser("key")
    ky.add_argument("key")
    ky.add_argument("--app", default=None)
    ky.add_argument("--modifiers", default=None, help="Comma-separated modifiers")

    hk = sub.add_parser("hotkey")
    hk.add_argument("keys", help="Plus-separated keys, e.g. ctrl+s")
    hk.add_argument("--app", default=None)

    ps = sub.add_parser("paste")
    ps.add_argument("app")
    ps.add_argument("text")

    sv = sub.add_parser("set-value")
    sv.add_argument("app")
    sv.add_argument("element", type=int)
    sv.add_argument("value")

    wt = sub.add_parser("wait")
    wt.add_argument("seconds", type=float, default=2.0, nargs="?")

    args = ap.parse_args()

    if args.cmd == "list-tools":
        resp = rpc({"action": "list"})
        print(json.dumps(resp, ensure_ascii=False, indent=2))
        return 0 if resp.get("ok") else 1

    if args.cmd == "view-image":
        p = Path(args.path).resolve()
        if not p.is_file():
            print(json.dumps({"ok": False, "error": f"File not found: {p}"}))
            return 1
        attach_image(p)
        print(json.dumps({"ok": True, "image": str(p), "image_attached": bool(os.environ.get("FREEHAND_IMAGE_MANIFEST"))}))
        return 0

    if args.cmd == "call":
        parsed = json.loads(args.args_json)
        if not isinstance(parsed, dict):
            raise SystemExit("args_json must decode to a JSON object")
        return call_tool(args.tool_name, parsed)

    if DRIVER == "desktop":
        if args.cmd == "screenshot":
            return call_tool("screenshot", {})
        if args.cmd == "click":
            btn = int(args.button) if args.button is not None else 1
            return call_tool("click", {"x": args.x, "y": args.y, "button": btn})
        if args.cmd == "right-click":
            return call_tool("click", {"x": args.x, "y": args.y, "button": 3})
        if args.cmd == "double-click":
            rc1 = call_tool("click", {"x": args.x, "y": args.y, "button": 1})
            if rc1 != 0:
                return rc1
            return call_tool("click", {"x": args.x, "y": args.y, "button": 1})
        if args.cmd == "click-type":
            return call_tool("click_and_type", {"x": args.x, "y": args.y, "text": args.text, "press_enter": bool(args.enter)})
        if args.cmd == "drag":
            return call_tool("drag", {"x1": args.x1, "y1": args.y1, "x2": args.x2, "y2": args.y2})
        if args.cmd == "move":
            return call_tool("move", {"x": args.x, "y": args.y})
        if args.cmd == "type":
            return call_tool("type_text", {"text": args.text})
        if args.cmd in ("key", "hotkey"):
            k = args.key if args.cmd == "key" else args.keys
            return call_tool("key", {"key": k})
        if args.cmd == "scroll":
            x = float(args.direction_or_x) if args.x is None else args.x
            y = float(args.y_opt) if (args.y is None and args.y_opt is not None) else (args.y or 360.0)
            return call_tool("scroll", {"x": x, "y": y, "clicks": args.clicks})
        if args.cmd == "wait":
            return call_tool("wait", {"seconds": args.seconds})
        raise SystemExit(f"Unsupported command {args.cmd!r} for desktop driver; use list-tools / call")

    # qwen_cua driver
    if args.cmd == "state":
        return call_tool("get_state", {})
    if args.cmd == "screenshot":
        return call_tool("get_screenshot", _target_args(args.app))
    if args.cmd == "ax-state":
        p: dict[str, Any] = {"app": args.app}
        if args.force_full:
            p["force_full"] = True
        return call_tool("get_ax_state", p)
    if args.cmd == "ax-screenshot":
        p = {"app": args.app}
        if args.force_full:
            p["force_full"] = True
        return call_tool("get_ax_state_and_screenshot", p)
    if args.cmd == "click":
        p = _target_args(args.app)
        if args.element is not None:
            p["element"] = args.element
        if args.x is not None:
            p["x"] = args.x
        if args.y is not None:
            p["y"] = args.y
        if args.button is not None:
            p["button"] = args.button
        if args.count is not None:
            p["count"] = args.count
        return call_tool("click", p)
    if args.cmd == "double-click":
        p = _target_args(args.app)
        if args.element is not None:
            p["element"] = args.element
        if args.x is not None:
            p["x"] = args.x
        if args.y is not None:
            p["y"] = args.y
        return call_tool("double_click", p)
    if args.cmd == "right-click":
        p = _target_args(args.app)
        if args.element is not None:
            p["element"] = args.element
        if args.x is not None:
            p["x"] = args.x
        if args.y is not None:
            p["y"] = args.y
        return call_tool("right_click", p)
    if args.cmd == "drag":
        p = _target_args(args.app)
        p.update({"from_x": args.x1, "from_y": args.y1, "to_x": args.x2, "to_y": args.y2})
        return call_tool("drag", p)
    if args.cmd == "scroll":
        p = _target_args(args.app)
        p["direction"] = args.direction_or_x
        p["amount"] = args.amount
        if args.x is not None:
            p["x"] = args.x
        if args.y is not None:
            p["y"] = args.y
        return call_tool("scroll", p)
    if args.cmd == "type":
        p = _target_args(args.app)
        p["text"] = args.text
        return call_tool("type_text", p)
    if args.cmd == "key":
        p = _target_args(args.app)
        p["key"] = args.key
        if args.modifiers:
            p["modifiers"] = [m.strip() for m in args.modifiers.split(",") if m.strip()]
        return call_tool("press_key", p)
    if args.cmd == "hotkey":
        p = _target_args(args.app)
        p["keys"] = [k.strip() for k in args.keys.split("+") if k.strip()]
        return call_tool("hotkey", p)
    if args.cmd == "paste":
        return call_tool("paste", {"app": args.app, "text": args.text})
    if args.cmd == "set-value":
        return call_tool("set_value", {"app": args.app, "element": args.element, "value": args.value})
    if args.cmd == "wait":
        import time
        time.sleep(min(30.0, max(0.1, args.seconds)))
        print(json.dumps({"ok": True, "waited": args.seconds}))
        return 0
    raise SystemExit(f"Unsupported command {args.cmd!r}; use list-tools / call")


if __name__ == "__main__":
    raise SystemExit(main())
'''


def build_freehand_task_md(
    ticket_md: str,
    *,
    gui_driver: str,
    timeout_s: int,
    role_user: str,
) -> str:
    if gui_driver == "qwen_cua":
        gui_note = """This is a hybrid Linux desktop (1920x1080) + CLI workstation task. Your `bash` tool executes directly in `/workspace`.
To inspect and interact with live desktop GUI windows, use the desktop helper (powered by `qwen_cua_driver`):
  python3 "$FREEHAND_HARNESS/desktop.py" state
  python3 "$FREEHAND_HARNESS/desktop.py" screenshot [--app APP]
  python3 "$FREEHAND_HARNESS/desktop.py" ax-state APP
  python3 "$FREEHAND_HARNESS/desktop.py" ax-screenshot APP
  python3 "$FREEHAND_HARNESS/desktop.py" click X Y [--app APP] [--element ID]
  python3 "$FREEHAND_HARNESS/desktop.py" double-click X Y [--app APP]
  python3 "$FREEHAND_HARNESS/desktop.py" right-click X Y [--app APP]
  python3 "$FREEHAND_HARNESS/desktop.py" drag X1 Y1 X2 Y2 [--app APP]
  python3 "$FREEHAND_HARNESS/desktop.py" scroll up|down|left|right [--amount 3] [--x X --y Y] [--app APP]
  python3 "$FREEHAND_HARNESS/desktop.py" type 'text' [--app APP]
  python3 "$FREEHAND_HARNESS/desktop.py" key Return [--app APP]
  python3 "$FREEHAND_HARNESS/desktop.py" hotkey ctrl+s [--app APP]
  python3 "$FREEHAND_HARNESS/desktop.py" paste APP 'text'
  python3 "$FREEHAND_HARNESS/desktop.py" set-value APP ELEMENT 'value'
  python3 "$FREEHAND_HARNESS/desktop.py" call TOOL_NAME '{"arg": "val"}'
  python3 "$FREEHAND_HARNESS/desktop.py" list-tools
  python3 "$FREEHAND_HARNESS/desktop.py" view-image /path/to/image.png

Screenshots and `view-image` attach real images directly to the Bash tool result (4 most recent images per request; all images remain saved under `/freehand/harness/log/screenshots/`).
Coordinates match the screenshot pixels (1920x1080 desktop, or window screenshot pixels when `--app` is specified).
Save any edits made inside open desktop applications before calling `finish`."""
    else:
        gui_note = """This is a hybrid Linux desktop (1280x720 normalized display view) + CLI workstation task. Your `bash` tool executes directly in `/workspace`.
To inspect and interact with live desktop GUI windows, use the desktop helper:
  python3 "$FREEHAND_HARNESS/desktop.py" screenshot
  python3 "$FREEHAND_HARNESS/desktop.py" click X Y [--button 1]
  python3 "$FREEHAND_HARNESS/desktop.py" click-type X Y 'text' [--enter]
  python3 "$FREEHAND_HARNESS/desktop.py" drag X1 Y1 X2 Y2
  python3 "$FREEHAND_HARNESS/desktop.py" move X Y
  python3 "$FREEHAND_HARNESS/desktop.py" type 'text'
  python3 "$FREEHAND_HARNESS/desktop.py" key ctrl+s
  python3 "$FREEHAND_HARNESS/desktop.py" scroll X Y [--clicks 4]
  python3 "$FREEHAND_HARNESS/desktop.py" wait 2
  python3 "$FREEHAND_HARNESS/desktop.py" call TOOL_NAME '{"arg": "val"}'
  python3 "$FREEHAND_HARNESS/desktop.py" list-tools
  python3 "$FREEHAND_HARNESS/desktop.py" view-image /path/to/image.png

Screenshots and `view-image` attach real images directly to the Bash tool result (4 most recent images per request; all images remain saved under `/freehand/harness/log/screenshots/`).
Coordinates are in the 1280x720 screenshot coordinate space.
Save any edits made inside open desktop applications before calling `finish`."""

    return (
        "<environment>\n"
        "cwd: /workspace\n"
        f"user: {role_user}\n"
        "harness: /freehand/harness\n"
        f"agent budget: {timeout_s} seconds across this task\n"
        "</environment>\n\n"
        f"{gui_note}\n\n"
        f"{ticket_md}\n"
    )


def _inspect_container(name: str) -> dict[str, Any]:
    cp = subprocess.run(["docker", "inspect", name], check=True, capture_output=True, text=True, timeout=20)
    return json.loads(cp.stdout)[0]


def _run_freehand_actor(
    *,
    task_id: str,
    role: str,
    role_container: str,
    role_uid: int,
    role_user: str,
    role_home: str,
    role_env_args: list[str],
    gui_driver: str,
    gui_handler: dict[str, Any],
    ticket_md: str,
    actor_dir: Path,
    api_cfg: dict[str, Any],
    freehand_dir: Path,
    model_name: str,
    effort: str,
    timeout_s: int,
    max_turns: int,
    image_history_limit: int,
    start_barrier: threading.Barrier,
    containers_to_cleanup: list[str] | None = None,
) -> dict[str, Any]:
    actor_dir.mkdir(parents=True, exist_ok=True)
    # Keep AF_UNIX socket paths well under Linux's 107-byte sun_path limit.
    ipc_dir = Path(tempfile.mkdtemp(prefix=f"fh_ipc_{secrets.token_hex(4)}_"))
    harness_dir = actor_dir / "freehand" / "harness"
    trace_dir = actor_dir / "freehand" / "trace"
    src_dir = harness_dir / "src"
    for d in (ipc_dir, harness_dir, trace_dir, src_dir, harness_dir / "log", harness_dir / ".state"):
        d.mkdir(parents=True, exist_ok=True)
        os.chmod(d, 0o777)

    # Copy authentic Freehand 1.1.1 runtime files
    for fname in ("agent.py", "calltrace.py", "run.sh"):
        dst = src_dir / fname
        shutil.copyfile(freehand_dir / "harness" / fname, dst)
        os.chmod(dst, 0o777 if fname.endswith(".sh") else 0o666)
    shutil.copyfile(freehand_dir / "prompt.md", harness_dir / "prompt.md")
    os.chmod(harness_dir / "prompt.md", 0o666)

    desktop_py = harness_dir / "desktop.py"
    desktop_py.write_text(DESKTOP_HELPER_SOURCE, encoding="utf-8")
    os.chmod(desktop_py, 0o777)

    entry_py = actor_dir / "freehand_entry.py"
    entry_py.write_text(FREEHAND_ENTRY_SOURCE, encoding="utf-8")
    os.chmod(entry_py, 0o644)

    task_md = build_freehand_task_md(
        ticket_md,
        gui_driver=gui_driver,
        timeout_s=timeout_s,
        role_user=role_user,
    )
    (harness_dir / "task.md").write_text(task_md, encoding="utf-8")
    os.chmod(harness_dir / "task.md", 0o666)

    capability = secrets.token_urlsafe(24)
    cfg = {
        "model": model_name,
        "api_base": f"http://127.0.0.1:0/{capability}",
        "reasoning_effort": effort,
        "max_output_tokens": None,
        "parallel_tool_calls": True,
        "keep_reasoning_items": True,
        "image_history_limit": image_history_limit,
        "workdir": "/workspace",
        "bash_timeout_s": 120,
        "tool_output_max_chars": 40000,
        "status_line": True,
        "status_line_elapsed": True,
        "time_cap_note": False,
        "time_value_note": False,
        "bash_description_mini": False,
        "max_turns": max_turns,
        "max_cost_usd": None,
        "pricing_per_token": None,
    }
    (harness_dir / "config.json").write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    os.chmod(harness_dir / "config.json", 0o666)

    upstream_model = api_cfg.get("upstream_model_sol") if "sol" in model_name else api_cfg.get("upstream_model")
    gateway = FreehandApiGateway(
        upstream_base=api_cfg["base_url"],
        api_key=api_cfg["api_key"],
        model_name=model_name,
        upstream_model=upstream_model,
        capability=capability,
        trace_log=actor_dir / "gateway_events.jsonl",
    )
    gw_thread = threading.Thread(target=gateway.serve_forever, daemon=True)
    gw_thread.start()

    bridge = FreehandHostBridge(ipc_dir, gateway.server_port, gui_handler)
    bridge.start()

    # Clone the exact mounts & namespaces of desk.role_containers[role]
    insp = _inspect_container(role_container)
    hc = insp["HostConfig"]
    image = insp["Config"]["Image"]
    binds = list(hc.get("Binds") or [])
    vols_from = list(hc.get("VolumesFrom") or [])
    net_mode = hc.get("NetworkMode") or ""
    pid_mode = hc.get("PidMode") or ""
    ipc_mode = hc.get("IpcMode") or ""

    slug = task_id.lower().replace("-", "")
    rslug = role.lower()[:12]
    fh_cname = f"paragui-fh-{slug}-{rslug}-{secrets.token_hex(4)}"
    run_cmd = [
        "docker", "run", "-d", "--name", fh_cname,
        "--cpus", "3", "--memory", "6g", "--shm-size", "512m",
        "--security-opt", "no-new-privileges",
        "--label", "org.paragui.kind=selected23-freehand-actor",
    ]
    if net_mode:
        run_cmd.extend(["--network", net_mode])
    if pid_mode:
        run_cmd.extend(["--pid", pid_mode])
    if ipc_mode and ipc_mode != "private":
        run_cmd.extend(["--ipc", ipc_mode])
    for vf in vols_from:
        run_cmd.extend(["--volumes-from", vf])
    for b in binds:
        run_cmd.extend(["-v", b])
    run_cmd.extend([
        "-v", f"{ipc_dir}:/freehand_ipc",
        "-v", f"{harness_dir}:/freehand/harness",
        "-v", f"{trace_dir}:/freehand/.harness.trace",
        "-v", f"{entry_py}:/freehand_entry.py:ro",
        image, "sleep", "infinity",
    ])

    t0 = time.monotonic()
    status = "error"
    rc = -1
    timed_out = False
    stdout_p = actor_dir / "freehand-stdout.log"
    stderr_p = actor_dir / "freehand-stderr.log"
    sess_id = f"s_{role[:10]}"

    try:
        subprocess.run(run_cmd, check=True, capture_output=True, text=True, timeout=60)
        # Ensure target UID/user, home dir, git config, and /freehand ownership match role_container
        ec_harden = "chmod 700 /usr/bin/xmessage /usr/bin/gxmessage /usr/bin/notify-send /usr/bin/xdotool 2>/dev/null || true; " if gui_driver == "desktop" else ""
        init_sh = (
            f"id -u {role_user} >/dev/null 2>&1 || useradd -m -u {role_uid} -g 0 -s /bin/bash {role_user}; "
            f"mkdir -p {role_home}/work {role_home}/Downloads /tmp/runtime-gui /tmp/work_{role.lower()}; "
            f"{ec_harden}"
            "git config --system --add safe.directory '*' >/dev/null 2>&1 || true; "
            "git config --system user.name 'Workstation Engineer' >/dev/null 2>&1 || true; "
            "git config --system user.email 'eng@workstation.local' >/dev/null 2>&1 || true; "
            f"chown -R {role_uid}:0 {role_home} /freehand /tmp/work_{role.lower()} 2>/dev/null || true; "
            "chmod -R ug+rwX /workspace 2>/dev/null || true"
        )
        subprocess.run(["docker", "exec", fh_cname, "bash", "-lc", init_sh], check=True, capture_output=True, timeout=30)

        # Synchronize both roles so they start turn 1 together
        try:
            start_barrier.wait(timeout=120)
        except threading.BrokenBarrierError:
            pass

        t0 = time.monotonic()
        exec_cmd = [
            "docker", "exec",
            "--user", f"{role_uid}:0",
            "-w", "/workspace",
            *role_env_args,
            "-e", f"HOME={role_home}",
            "-e", "LANG=C.UTF-8",
            "-e", "HISTFILE=/dev/null",
            "-e", f"TMPDIR=/tmp/work_{role.lower()}",
            "-e", "FREEHAND_HARNESS=/freehand/harness",
            "-e", "FREEHAND_TRACE=/freehand/.harness.trace",
            "-e", "FREEHAND_API_SOCK=/freehand_ipc/api.sock",
            "-e", f"FREEHAND_API_CAPABILITY={capability}",
            "-e", "FREEHAND_GUI_SOCK=/freehand_ipc/gui.sock",
            "-e", f"FREEHAND_GUI_DRIVER={gui_driver}",
            "-e", f"FREEHAND_SESSION={sess_id}",
            fh_cname,
            "python3", "/freehand_entry.py",
        ]
        with stdout_p.open("w", encoding="utf-8") as out_f, stderr_p.open("w", encoding="utf-8") as err_f:
            proc = subprocess.Popen(exec_cmd, stdin=subprocess.DEVNULL, stdout=out_f, stderr=err_f, text=True)
            try:
                rc = proc.wait(timeout=timeout_s)
                status = "done" if rc == 0 else f"nonzero_exit_{rc}"
            except subprocess.TimeoutExpired:
                timed_out = True
                status = "timeout"
                subprocess.run(["docker", "exec", fh_cname, "bash", "-lc", "chmod -R a+rX /freehand 2>/dev/null || true"], capture_output=True, timeout=15)
                subprocess.run(["docker", "rm", "-f", fh_cname], capture_output=True, timeout=30)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
        if not timed_out:
            # Normalize host readability in rootless Docker before removing container
            subprocess.run(
                ["docker", "exec", fh_cname, "bash", "-lc", "chmod -R a+rX /freehand 2>/dev/null || true"],
                capture_output=True, timeout=20,
            )
    finally:
        if containers_to_cleanup is not None and not timed_out:
            containers_to_cleanup.append(fh_cname)
        else:
            subprocess.run(["docker", "rm", "-f", fh_cname], capture_output=True, timeout=25)
        bridge.close()
        shutil.rmtree(ipc_dir, ignore_errors=True)
        gateway.shutdown()
        gateway.server_close()

    wall_s = round(time.monotonic() - t0, 2)
    meta = read_json_safe(harness_dir / ".state" / "meta.json")
    fh_status = meta.get("status")
    if status == "done" and fh_status and fh_status != "completed":
        status = str(fh_status)
    return {
        "role": role,
        "status": status,
        "freehand_status": fh_status,
        "returncode": rc,
        "timed_out": timed_out,
        "wall_seconds": wall_s,
        "turns": meta.get("turn"),
        "model_calls": meta.get("model_calls"),
        "bash_calls": meta.get("bash_calls"),
        "images": meta.get("images"),
        "restarts": meta.get("restarts"),
        "crashes": meta.get("crashes"),
        "transcript_edits": meta.get("transcript_edits"),
        "input_tokens": meta.get("input_tokens"),
        "cached_tokens": meta.get("cached_tokens"),
        "output_tokens": meta.get("output_tokens"),
        "reasoning_tokens": meta.get("reasoning_tokens"),
        "gateway_requests": gateway.request_count,
        "finish_summary": (meta.get("finish_summary") or "")[:600],
    }


# ---------------------------------------------------------------------------
# Per-case shared-mode orchestration across all 5 desktop families
# ---------------------------------------------------------------------------

def run_shared_freehand_case(
    *,
    task_id: str,
    out_dir: Path,
    code_root: Path,
    api_cfg: dict[str, Any],
    freehand_dir: Path,
    model_name: str,
    effort: str,
    timeout_s: int,
    max_turns: int,
    image_history_limit: int,
) -> dict[str, Any]:
    fam = case_family(task_id)
    cond_dir = out_dir / task_id
    cond_dir.mkdir(parents=True, exist_ok=True)
    shared_timeline: list[dict[str, Any]] = []
    timeline_lock = threading.Lock()
    bridges_to_close: list[Any] = []
    t_ep0 = time.monotonic()

    if fam == "ec_v1":
        meta = c8_mod.CURATED_8_BY_ID[task_id]
        ra, rb = meta["roles"]
        desk = ec1_mod.ExamContentionDesktop(cond_dir, task_id, code_root, record_video=False)
        desk.build_pristine()
        desk.start()
        gui_driver = "desktop"
        role_specs = {}
        ec_stats: dict[str, Any] = {}
        for r in (ra, rb):
            adir = cond_dir / "actors" / r
            adir.mkdir(parents=True, exist_ok=True)
            alog = adir / "actions.jsonl"
            alog.touch()
            handlers = ec1_mod.make_ec_handlers(desk, r, alog, None)
            ec_stats[r] = handlers["_stats"]
            role_specs[r] = {
                "role_container": desk.role_containers[r],
                "uid": 1000,
                "user": "gui",
                "home": "/home/gui",
                "env_args": ["-e", "XDG_RUNTIME_DIR=/tmp/runtime-gui", "-e", "PATH=/usr/local/bin:/usr/bin:/bin"],
                "gui_handler": handlers["desktop"],
                "ticket_md": (desk.tickets_root / r / "task.md").read_text(encoding="utf-8"),
                "bridge": None,
            }

        def grade_fn(wall_s: float) -> dict[str, Any]:
            desk.sync_permissions()
            subprocess.run(
                ["docker", "cp", str(code_root / "tasks" / "exam_contention_v2"), f"{desk.container_name}:/opt/ec_state/pkg/tasks/exam_contention_v2"],
                check=True, capture_output=True, timeout=20,
            )
            return c8_mod._grade_ec1_readonly(desk, task_id, wall_s)

        def telemetry_fn() -> dict[str, Any]:
            return {
                "roles": [ra, rb],
                "gui_obs_total": sum(ec_stats[r]["gui_obs"] for r in (ra, rb)),
                "gui_act_total": sum(ec_stats[r]["gui_act"] for r in (ra, rb)),
            }

    elif fam == "curated_v2":
        meta = c8_mod.CURATED_8_BY_ID[task_id]
        ra, rb = meta["roles"]
        desk = c8_mod.CuratedV2Desktop(cond_dir, task_id, code_root, isolate_cli_from_x11=False, record_video=False)
        desk.build_pristine()
        desk.start()
        gui_driver = "qwen_cua"
        role_specs = {}
        for r in (ra, rb):
            adir = cond_dir / "actors" / r
            adir.mkdir(parents=True, exist_ok=True)
            alog = adir / "actions.jsonl"
            alog.touch()
            br = ec2_mod.RoleMcpBridge(
                desk=desk,
                role=r,
                gui_driver="qwen_cua",
                max_cua_calls=sys.maxsize,
                action_log=alog,
                shared_timeline=shared_timeline,
                timeline_lock=timeline_lock,
                barrier=None,
            )
            bridges_to_close.append(br)
            role_specs[r] = {
                "role_container": desk.role_containers[r],
                "uid": 1000,
                "user": "user",
                "home": "/home/user",
                "env_args": list(desk.gui_env_args()),
                "gui_handler": br.handlers()["qwen_cua_driver"],
                "ticket_md": (desk.tickets_root / r / "task.md").read_text(encoding="utf-8"),
                "bridge": br,
            }

        def grade_fn(wall_s: float) -> dict[str, Any]:
            subprocess.run(["docker", "exec", desk.container_name, "chmod", "-R", "a+rX,ug+w", "/ws_root"], capture_output=True, timeout=20)
            return desk.stop_and_grade(wall_override_s=wall_s)

        def telemetry_fn() -> dict[str, Any]:
            return ec2_mod.summarize_ec2_telemetry(shared_timeline, (ra, rb), role_specs[ra]["bridge"], role_specs[rb]["bridge"])

    elif fam == "aw_v1":
        meta = aw_mod.AW_BY_ID[task_id]
        ra, rb = meta["roles"]
        desk = aw_mod.AuthenticWorkstationDesktop(cond_dir, task_id, code_root)
        desk.build_pristine()
        desk.start()
        gui_driver = "qwen_cua"
        role_specs = {}
        for r in (ra, rb):
            adir = cond_dir / "actors" / r
            adir.mkdir(parents=True, exist_ok=True)
            alog = adir / "actions.jsonl"
            alog.touch()
            br = aw_mod.AwRoleMcpBridge(
                desk=desk,
                role=r,
                gui_driver="qwen_cua",
                action_log=alog,
                shared_timeline=shared_timeline,
                timeline_lock=timeline_lock,
                barrier=None,
            )
            bridges_to_close.append(br)
            role_specs[r] = {
                "role_container": desk.role_containers[r],
                "uid": 2000,
                "user": "cli_user",
                "home": "/home/cli_user",
                "env_args": ["-e", "PATH=/usr/local/bin:/usr/bin:/bin"],
                "gui_handler": br.handlers()["qwen_cua_driver"],
                "ticket_md": (desk.tickets_root / r / "task.md").read_text(encoding="utf-8"),
                "bridge": br,
            }

        def grade_fn(wall_s: float) -> dict[str, Any]:
            subprocess.run(["docker", "exec", desk.container_name, "chmod", "-R", "a+rX,ug+w", "/ws_root"], capture_output=True, timeout=20)
            return desk.stop_and_grade(wall_override_s=wall_s)

        def telemetry_fn() -> dict[str, Any]:
            return ec2_mod.summarize_ec2_telemetry(shared_timeline, (ra, rb), role_specs[ra]["bridge"], role_specs[rb]["bridge"])

    elif fam == "nf_v1":
        meta = nf1_mod.NF_BY_ID[task_id]
        ra, rb = meta["roles"]
        desk = nf1_mod.AuthenticDesktop(cond_dir, task_id, code_root)
        desk.build_pristine()
        desk.start()
        gui_driver = "qwen_cua"
        role_specs = {}
        for r in (ra, rb):
            adir = cond_dir / "actors" / r
            adir.mkdir(parents=True, exist_ok=True)
            alog = adir / "actions.jsonl"
            alog.touch()
            br = nf1_mod.AuthenticRoleBridge(
                desk=desk,
                role=r,
                gui_driver="qwen_cua",
                max_cua_calls=sys.maxsize,
                action_log=alog,
                shared_timeline=shared_timeline,
                timeline_lock=timeline_lock,
                barrier=None,
            )
            bridges_to_close.append(br)
            role_specs[r] = {
                "role_container": desk.role_containers[r],
                "uid": 1000,
                "user": "user",
                "home": "/home/user",
                "env_args": ["-e", "PATH=/usr/local/bin:/usr/bin:/bin"],
                "gui_handler": br.handlers()["qwen_cua_driver"],
                "ticket_md": (desk.tickets_root / r / "task.md").read_text(encoding="utf-8"),
                "bridge": br,
            }

        def grade_fn(wall_s: float) -> dict[str, Any]:
            subprocess.run(["docker", "exec", desk.container_name, "chmod", "-R", "a+rX,ug+w", "/ws_root"], capture_output=True, timeout=20)
            return desk.stop_and_grade(wall_override_s=wall_s)

        def telemetry_fn() -> dict[str, Any]:
            return nf1_mod.summarize_nf_telemetry(shared_timeline, (ra, rb), role_specs[ra]["bridge"], role_specs[rb]["bridge"])

    else:  # nf_v2
        meta = nf2_mod.NF_BY_ID[task_id]
        ra, rb = meta["roles"]
        desk = nf2_mod.AuthenticDesktop(cond_dir, task_id, code_root)
        desk.build_pristine()
        desk.start()
        gui_driver = "qwen_cua"
        role_specs = {}
        for r in (ra, rb):
            adir = cond_dir / "actors" / r
            adir.mkdir(parents=True, exist_ok=True)
            alog = adir / "actions.jsonl"
            alog.touch()
            br = nf2_mod.AuthenticRoleBridge(
                desk=desk,
                role=r,
                gui_driver="qwen_cua",
                max_cua_calls=None,
                action_log=alog,
                shared_timeline=shared_timeline,
                timeline_lock=timeline_lock,
                barrier=None,
            )
            bridges_to_close.append(br)
            role_specs[r] = {
                "role_container": desk.role_containers[r],
                "uid": 2000,
                "user": "cli_user",
                "home": "/home/cli_user",
                "env_args": ["-e", "PATH=/usr/local/bin:/usr/bin:/bin"],
                "gui_handler": br.handlers()["qwen_cua_driver"],
                "ticket_md": (desk.tickets_root / r / "task.md").read_text(encoding="utf-8"),
                "bridge": br,
            }

        def grade_fn(wall_s: float) -> dict[str, Any]:
            subprocess.run(
                ["docker", "exec", desk.container_name, "bash", "-lc", "chgrp -R 0 /ws_root && chmod -R ug+rwX,o+rX /ws_root"],
                capture_output=True, timeout=20,
            )
            return desk.stop_and_grade(wall_override_s=wall_s)

        def telemetry_fn() -> dict[str, Any]:
            return nf2_mod.summarize_nf_telemetry(shared_timeline, (ra, rb), role_specs[ra]["bridge"], role_specs[rb]["bridge"])

    role_runs: dict[str, Any] = {}
    start_barrier = threading.Barrier(2)
    fh_containers_to_cleanup: list[str] = []
    run_exc: Exception | None = None
    try:
        t_run0 = time.monotonic()
        with ThreadPoolExecutor(max_workers=2) as pool:
            futs = {}
            for r in (ra, rb):
                sp = role_specs[r]
                futs[pool.submit(
                    _run_freehand_actor,
                    task_id=task_id,
                    role=r,
                    role_container=sp["role_container"],
                    role_uid=sp["uid"],
                    role_user=sp["user"],
                    role_home=sp["home"],
                    role_env_args=sp["env_args"],
                    gui_driver=gui_driver,
                    gui_handler=sp["gui_handler"],
                    ticket_md=sp["ticket_md"],
                    actor_dir=cond_dir / "actors" / r,
                    api_cfg=api_cfg,
                    freehand_dir=freehand_dir,
                    model_name=model_name,
                    effort=effort,
                    timeout_s=timeout_s,
                    max_turns=max_turns,
                    image_history_limit=image_history_limit,
                    start_barrier=start_barrier,
                    containers_to_cleanup=fh_containers_to_cleanup,
                )] = r
            for fut in as_completed(futs):
                r = futs[fut]
                role_runs[r] = fut.result()
                br = role_specs[r]["bridge"]
                if br is not None:
                    role_runs[r]["cua_obs_calls"] = getattr(br, "cua_obs_calls", 0)
                    role_runs[r]["cua_act_calls"] = getattr(br, "cua_act_calls", 0)
                elif fam == "ec_v1":
                    role_runs[r]["cua_obs_calls"] = ec_stats[r]["gui_obs"]
                    role_runs[r]["cua_act_calls"] = ec_stats[r]["gui_act"]
        wall_s = round(time.monotonic() - t_run0, 2)
    except Exception as exc:
        run_exc = exc
        print(f"[ACTOR-ERROR] {task_id}: {traceback.format_exc()}", flush=True)
    finally:
        for br in bridges_to_close:
            try:
                br.close()
            except Exception:
                pass
        grade = None
        try:
            grade = grade_fn(round(time.monotonic() - t_ep0, 2))
        except Exception as g_exc:
            print(f"[GRADE-ERROR] {task_id}: {traceback.format_exc()}", flush=True)
            if run_exc is None:
                run_exc = g_exc
        finally:
            for fc in fh_containers_to_cleanup:
                subprocess.run(["docker", "rm", "-f", fc], capture_output=True, timeout=25)
    if run_exc is not None or grade is None:
        raise run_exc or RuntimeError(f"Grading produced no result for {task_id}")

    tel = telemetry_fn()
    write_json(cond_dir / "shared_timeline.json", shared_timeline)
    score_a = float(grade.get("score_a", 1.0 if grade.get("pass_a") else 0.0))
    score_b = float(grade.get("score_b", 1.0 if grade.get("pass_b") else 0.0))
    mean_score = float(grade.get("mean_score", round(0.5 * (score_a + score_b), 4)))
    res = {
        "task_id": task_id,
        "family": fam,
        "harness": "freehand",
        "mode": "shared",
        "model": model_name,
        "effort": effort,
        "timeout_s": timeout_s,
        "gui_driver": gui_driver,
        "wall_seconds": round(time.monotonic() - t_ep0, 2),
        "score_a": score_a,
        "score_b": score_b,
        "mean_score": mean_score,
        "joint_pass": bool(grade.get("joint_pass")),
        "grade": grade,
        "telemetry": tel,
        "role_runs": role_runs,
    }
    write_json(cond_dir / "episode_result.json", res)
    return res


def write_summary(out_dir: Path, selected: list[str], results: dict[str, dict[str, Any]], model_name: str, effort: str, timeout_s: int) -> None:
    done = [results[t] for t in selected if t in results]
    mean_all = round(sum(r["mean_score"] for r in done) / len(done), 4) if done else 0.0
    pass_cnt = sum(1 for r in done if r.get("joint_pass"))
    by_batch: dict[str, list[dict[str, Any]]] = {}
    for tid in selected:
        if tid not in results:
            continue
        r = results[tid]
        b = r["family"]
        by_batch.setdefault(b, []).append(r)
    batch_summary = {
        b: {
            "completed": len(items),
            "mean_score": round(sum(x["mean_score"] for x in items) / len(items), 4),
            "joint_pass": sum(1 for x in items if x.get("joint_pass")),
        }
        for b, items in by_batch.items()
    }
    summary = {
        "harness": "freehand",
        "mode": "shared",
        "model": model_name,
        "effort": effort,
        "timeout_s": timeout_s,
        "completed": len(done),
        "total_selected": len(selected),
        "mean_score": mean_all,
        "joint_pass": pass_cnt,
        "joint_pass_rate": round(pass_cnt / len(done), 4) if done else 0.0,
        "by_family": batch_summary,
        "cases": {tid: results[tid] for tid in selected if tid in results},
    }
    write_json(out_dir / "SUMMARY.json", summary)

    lines = [
        f"# Selected-23 Freehand Shared-Mode Summary (`{model_name}`, `effort={effort}`, `timeout={timeout_s}s`)",
        "",
        f"Completed: **{len(done)}/{len(selected)}** | Mean Score: **{mean_all:.4f}** | Joint Pass: **{pass_cnt}/{len(done)} ({100.0*pass_cnt/len(done) if done else 0:.1f}%)**",
        "",
        "| Case | Family | Score A | Score B | Mean | Pass | Wall(s) | Status A / B | Turns A / B | CUA Act A / B |",
        "|---|---|---:|---:|---:|---|---:|---|---|---|",
    ]
    for tid in selected:
        if tid not in results:
            lines.append(f"| `{tid}` | `{case_family(tid)}` | — | — | — | pending | — | — | — | — |")
            continue
        r = results[tid]
        roles = list(r["role_runs"].keys())
        ra_k = roles[0] if len(roles) > 0 else "A"
        rb_k = roles[1] if len(roles) > 1 else "B"
        ra_d = r["role_runs"].get(ra_k, {})
        rb_d = r["role_runs"].get(rb_k, {})
        lines.append(
            f"| `{tid}` | `{r['family']}` | {r['score_a']:.4f} | {r['score_b']:.4f} | {r['mean_score']:.4f} | "
            f"{'PASS' if r['joint_pass'] else 'FAIL'} | {r['wall_seconds']:.1f} | "
            f"{ra_d.get('status')}/{rb_d.get('status')} | {ra_d.get('turns')}/{rb_d.get('turns')} | "
            f"{ra_d.get('cua_act_calls',0)}/{rb_d.get('cua_act_calls',0)} |"
        )
    (out_dir / "SUMMARY.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tasks", default="all", help="Comma-separated task IDs from SELECTED_23_IDS or 'all'")
    ap.add_argument("--model", default="gpt-6.1-sol")
    ap.add_argument("--effort", default="high")
    ap.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_S)
    ap.add_argument("--max-turns", type=int, default=DEFAULT_MAX_TURNS)
    ap.add_argument("--image-history-limit", type=int, default=DEFAULT_IMAGE_HISTORY_LIMIT)
    ap.add_argument("--api-json", type=Path, required=True)
    ap.add_argument("--freehand-dir", type=Path, required=True, help="Directory containing freehand/{harness,prompt.md}")
    ap.add_argument("--code-root", type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--skip-existing", action="store_true")
    args = ap.parse_args(argv)

    selected = list(SELECTED_23_IDS) if args.tasks.strip().lower() == "all" else [t.strip() for t in args.tasks.split(",") if t.strip()]
    unknown = [t for t in selected if t not in SELECTED_23_BY_ID]
    if unknown:
        raise SystemExit(f"Unknown task IDs: {unknown}; valid={list(SELECTED_23_IDS)}")

    api_cfg = json.loads(args.api_json.read_text(encoding="utf-8"))
    args.out.mkdir(parents=True, exist_ok=True)

    results: dict[str, dict[str, Any]] = {}
    todo: list[str] = []
    for tid in selected:
        ep_file = args.out / tid / "episode_result.json"
        if args.skip_existing and ep_file.is_file():
            results[tid] = json.loads(ep_file.read_text(encoding="utf-8"))
            print(f"[SKIP] {tid}: mean={results[tid]['mean_score']:.4f} pass={results[tid]['joint_pass']}", flush=True)
        else:
            todo.append(tid)
    write_summary(args.out, selected, results, args.model, args.effort, args.timeout)

    lock = threading.Lock()
    if todo:
        with ThreadPoolExecutor(max_workers=min(args.workers, len(todo))) as pool:
            futs = {
                pool.submit(
                    run_shared_freehand_case,
                    task_id=tid,
                    out_dir=args.out,
                    code_root=args.code_root.resolve(),
                    api_cfg=api_cfg,
                    freehand_dir=args.freehand_dir.resolve(),
                    model_name=args.model,
                    effort=args.effort,
                    timeout_s=args.timeout,
                    max_turns=args.max_turns,
                    image_history_limit=args.image_history_limit,
                ): tid
                for tid in todo
            }
            for fut in as_completed(futs):
                tid = futs[fut]
                try:
                    res = fut.result()
                except Exception as exc:
                    print(f"[ERROR] {tid}: {type(exc).__name__}: {exc}\n{traceback.format_exc()}", flush=True)
                    res = {
                        "task_id": tid,
                        "family": case_family(tid),
                        "harness": "freehand",
                        "mode": "shared",
                        "model": args.model,
                        "effort": args.effort,
                        "timeout_s": args.timeout,
                        "wall_seconds": 0.0,
                        "score_a": 0.0,
                        "score_b": 0.0,
                        "mean_score": 0.0,
                        "joint_pass": False,
                        "error": f"{type(exc).__name__}: {exc}",
                        "role_runs": {},
                    }
                    write_json(args.out / tid / "episode_error.json", res)
                with lock:
                    results[tid] = res
                    write_summary(args.out, selected, results, args.model, args.effort, args.timeout)
                    print(
                        f"[DONE] {tid} ({res['family']}): mean={res['mean_score']:.4f} "
                        f"pass={res['joint_pass']} wall={res['wall_seconds']:.1f}s "
                        f"({len(results)}/{len(selected)})",
                        flush=True,
                    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
