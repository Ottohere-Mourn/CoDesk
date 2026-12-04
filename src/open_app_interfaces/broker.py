"""UNIX-socket privilege broker (`oai-brokerd`) bridging Agent CLI (`UID 2000`) and Desktop Engine (`UID 1000`)."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import socket
import socketserver
import threading
from typing import Any

from open_app_interfaces.types import ActionResult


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
    params = req.get("params") or {}
    ctx = dict(default_context or {})
    if isinstance(req.get("context"), dict):
        ctx.update(req["context"])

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

    def request(self, payload: dict[str, Any]) -> dict[str, Any]:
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
        return json.loads(raw_resp.splitlines()[-1])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run OpenAppInterfaces privilege broker (`oai-brokerd`).")
    ap.add_argument("--socket", default=os.environ.get("OAI_BROKER_SOCK", "/run/oai/broker.sock"))
    ap.add_argument("--display", default=os.environ.get("DISPLAY", ":99"))
    ap.add_argument("--xauthority", default=os.environ.get("XAUTHORITY", "/run/user/1000/x99.auth"))
    ap.add_argument("--studio-root", default="/srv/studio_project")
    ap.add_argument("--uno-pipe", default=os.environ.get("OAI_UNO_PIPE", ""))
    args = ap.parse_args(argv)
    ctx = {
        "display": args.display,
        "xauthority": args.xauthority,
        "studio_root": args.studio_root,
        "uno_pipe": args.uno_pipe or None,
    }
    srv = BrokerServer(args.socket, context=ctx)
    srv.start(background=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
