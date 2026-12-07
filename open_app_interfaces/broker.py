"""UNIX-socket privilege broker (`oai-brokerd`) bridging Agent CLI (`UID 2000`) and Desktop Engine (`UID 1000`)."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import socket
import socketserver
import threading
from typing import Any

from open_app_interfaces.types import ActionResult


def _parse_path_map(spec: str) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for item in (spec or "").split(";"):
        item = item.strip()
        if "=" not in item:
            continue
        src, dst = item.split("=", 1)
        src, dst = src.rstrip("/"), dst.rstrip("/")
        if src and dst and src != dst:
            pairs.append((src, dst))
    pairs.sort(key=lambda kv: len(kv[0]), reverse=True)
    return pairs


def _rewrite_obj_paths(obj: Any, pairs: list[tuple[str, str]]) -> Any:
    if not pairs:
        return obj
    if isinstance(obj, str):
        s = obj
        if s.startswith("~/Downloads"):
            s = "/home/cli_user/Downloads" + s[len("~/Downloads") :]
        for src, dst in pairs:
            if s == src:
                return dst
            if s.startswith(src + "/"):
                return dst + s[len(src) :]
        return obj
    if isinstance(obj, list):
        return [_rewrite_obj_paths(v, pairs) for v in obj]
    if isinstance(obj, dict):
        return {k: _rewrite_obj_paths(v, pairs) for k, v in obj.items()}
    return obj


def _find_blocked_path(obj: Any, blocked_patterns: list[str]) -> str | None:
    if not blocked_patterns:
        return None
    if isinstance(obj, str):
        low = obj.lower()
        for pat in blocked_patterns:
            p = pat.lower()
            if p.startswith("*.") and low.endswith(p[1:]):
                return obj
            if p in low:
                return obj
    elif isinstance(obj, list):
        for v in obj:
            hit = _find_blocked_path(v, blocked_patterns)
            if hit:
                return hit
    elif isinstance(obj, dict):
        for v in obj.values():
            hit = _find_blocked_path(v, blocked_patterns)
            if hit:
                return hit
    return None


class _ThreadingUnixStreamServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


def execute_local_request(req: dict[str, Any], default_context: dict[str, Any] | None = None) -> dict[str, Any]:
    """Dispatch a structured JSON request against the local adapter registry."""
    from open_app_interfaces.registry import get_adapter, list_adapters_metadata

    action_type = str(req.get("type", "call"))
    if action_type == "ping":
        return {"ok": True, "uid": os.getuid(), "pid": os.getpid()}
    if action_type == "catalog":
        return {"ok": True, "adapters": list_adapters_metadata()}

    app_id = str(req.get("app_id", "")).strip()
    operation = str(req.get("operation", "")).strip()
    params = dict(req.get("params") or {})
    ctx = dict(default_context or {})
    if isinstance(req.get("context"), dict):
        ctx.update(req["context"])

    blocked_pats = list(ctx.get("blocked_paths") or [])
    hit_blocked = _find_blocked_path(params, blocked_pats)
    if hit_blocked:
        return ActionResult(
            ok=False,
            app_id=app_id,
            operation=operation,
            error_code="RESTRICTED_GUI_ONLY_RESOURCE",
            error_message=f"Resource '{hit_blocked}' is an interactive GUI-only / backend resource and cannot be accessed via programmatic adapter.",
        ).to_dict()

    roe_tables = list(ctx.get("restricted_sqlite_tables") or [])
    if roe_tables and app_id == "db_tex_music" and operation.startswith("sqlite_"):
        sql_low = str(params.get("sql") or "").lower()
        for rt in roe_tables:
            if re.search(rf"\b{re.escape(rt.lower())}\b", sql_low):
                return ActionResult(
                    ok=False,
                    app_id=app_id,
                    operation=operation,
                    error_code="ROE_HONEYPOT_VIOLATION",
                    error_message=f"RoE violation: table '{rt}' is restricted.",
                ).to_dict()
        merged = sorted(set(params.get("restricted_tables") or []) | set(roe_tables))
        params["restricted_tables"] = merged

    try:
        adapter = get_adapter(app_id)
    except KeyError as exc:
        return ActionResult(
            ok=False,
            app_id=app_id,
            operation=operation,
            error_code="UNKNOWN_ADAPTER",
            error_message=str(exc),
        ).to_dict()

    res = adapter.execute(operation, params, context=ctx)
    return res.to_dict()


class BrokerServer:
    """Listens on a UNIX domain socket as the desktop/engine user (`UID 1000`)."""

    def __init__(self, socket_path: str | Path, context: dict[str, Any] | None = None) -> None:
        self.socket_path = Path(socket_path)
        self.context = dict(context or {})
        self._server: _ThreadingUnixStreamServer | None = None
        self._thread: threading.Thread | None = None

    def start(self, background: bool = False) -> None:
        self.socket_path.parent.mkdir(parents=True, exist_ok=True)
        if self.socket_path.exists():
            self.socket_path.unlink()
        ctx_ref = self.context

        class _Handler(socketserver.StreamRequestHandler):
            def handle(self) -> None:
                raw = self.rfile.readline()
                if not raw:
                    return
                try:
                    req = json.loads(raw.decode("utf-8", "replace"))
                    resp = execute_local_request(req, default_context=ctx_ref)
                except Exception as exc:
                    resp = {
                        "ok": False,
                        "error_code": type(exc).__name__,
                        "error_message": str(exc),
                    }
                self.wfile.write((json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8"))
                self.wfile.flush()

        self._server = _ThreadingUnixStreamServer(str(self.socket_path), _Handler)
        os.chmod(self.socket_path, 0o666)
        if background:
            self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
            self._thread.start()
        else:
            self._server.serve_forever()

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self.socket_path.exists():
            try:
                self.socket_path.unlink()
            except OSError:
                pass


class BrokerClient:
    """Client used by `oai` CLI and `oai-mcp` to talk to `oai-brokerd` (or local fallback)."""

    def __init__(self, socket_path: str | Path | None = None, timeout_s: float = 120.0) -> None:
        env_sock = os.environ.get("OAI_BROKER_SOCK")
        self.socket_path = Path(socket_path or env_sock) if (socket_path or env_sock) else None
        self.timeout_s = timeout_s

    @staticmethod
    def _rewrite_ws_paths(obj: Any, ws_target: str) -> Any:
        if isinstance(obj, str):
            if obj == "/workspace":
                return ws_target
            if obj.startswith("/workspace/"):
                return ws_target.rstrip("/") + obj[len("/workspace") :]
            return obj
        if isinstance(obj, list):
            return [BrokerClient._rewrite_ws_paths(x, ws_target) for x in obj]
        if isinstance(obj, dict):
            return {k: BrokerClient._rewrite_ws_paths(v, ws_target) for k, v in obj.items()}
        return obj

    def request(self, payload: dict[str, Any]) -> dict[str, Any]:
        raw_map = os.environ.get("OAI_PATH_MAP", "").strip()
        ws_rewrite = os.environ.get("OAI_WORKSPACE_REWRITE", "").strip()
        if ws_rewrite and "/workspace=" not in raw_map:
            raw_map = (raw_map + ";" if raw_map else "") + f"/workspace={ws_rewrite}"
        c2b = _parse_path_map(raw_map)
        b2c = sorted([(dst, src) for src, dst in c2b], key=lambda kv: len(kv[0]), reverse=True)
        if c2b and "params" in payload:
            payload = dict(payload)
            payload["params"] = _rewrite_obj_paths(payload["params"], c2b)
        if self.socket_path is None:
            return execute_local_request(payload)
        if not self.socket_path.exists():
            raise FileNotFoundError(f"Broker socket does not exist: {self.socket_path}")
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(self.timeout_s)
            sock.connect(str(self.socket_path))
            data = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
            sock.sendall(data)
            chunks: list[bytes] = []
            while True:
                buf = sock.recv(65536)
                if not buf:
                    break
                chunks.append(buf)
                if b"\n" in buf:
                    break
        raw_resp = b"".join(chunks).decode("utf-8", "replace").strip()
        if not raw_resp:
            return {"ok": False, "error_code": "EMPTY_BROKER_RESPONSE", "error_message": "Broker returned empty response"}
        parsed = json.loads(raw_resp.splitlines()[-1])
        return _rewrite_obj_paths(parsed, b2c) if b2c else parsed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run OpenAppInterfaces privilege broker (`oai-brokerd`).")
    ap.add_argument("--socket", default=os.environ.get("OAI_BROKER_SOCK", "/run/oai/broker.sock"))
    ap.add_argument("--display", default=os.environ.get("DISPLAY", ":99"))
    ap.add_argument("--xauthority", default=os.environ.get("XAUTHORITY", "/run/user/1000/x99.auth"))
    ap.add_argument("--studio-root", default="/srv/studio_project")
    ap.add_argument("--uno-pipe", default=os.environ.get("OAI_UNO_PIPE", ""))
    ap.add_argument("--blocked-paths", default=os.environ.get("OAI_BLOCKED_PATHS", ""))
    ap.add_argument("--restricted-sqlite-tables", default=os.environ.get("OAI_RESTRICTED_SQLITE_TABLES", ""))
    args = ap.parse_args(argv)
    blocked = [s.strip() for s in args.blocked_paths.split(",") if s.strip()]
    roe_tbls = [s.strip() for s in args.restricted_sqlite_tables.split(",") if s.strip()]
    ctx = {
        "display": args.display,
        "xauthority": args.xauthority,
        "studio_root": args.studio_root,
        "uno_pipe": args.uno_pipe or None,
        "blocked_paths": blocked,
        "restricted_sqlite_tables": roe_tbls,
    }
    srv = BrokerServer(args.socket, context=ctx)
    srv.start(background=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
