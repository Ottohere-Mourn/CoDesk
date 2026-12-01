#!/usr/bin/env python3
"""Host-side HTTP adapter. Never deploy this file or its case bundle into Guest."""
from __future__ import annotations
import argparse
import hashlib
import importlib
import json
import mimetypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from authority.protocol import GameAuthority, canonical


def load_scenario(path: Path) -> dict:
    scenario = json.loads(path.read_text(encoding="utf-8"))
    declared = scenario.get("config_sha256")
    payload = dict(scenario)
    payload.pop("config_sha256", None)
    actual = hashlib.sha256(canonical(payload).encode("ascii")).hexdigest()
    if declared != actual:
        raise ValueError("scenario config_sha256 mismatch")
    return scenario


def serve(engine_name: str, scenario_path: Path, state_path: Path, credentials_path: Path,
          static_path: Path, host: str, port: int):
    engine = importlib.import_module("engines." + engine_name)
    scenario = load_scenario(scenario_path)
    if scenario["port"] != port or scenario["engine"] != engine_name:
        raise ValueError("runtime engine/port do not match the read-only scenario")
    credentials = json.loads(credentials_path.read_text(encoding="utf-8"))
    authority = GameAuthority(scenario, engine, credentials, state_path)
    try:
        credentials_path.chmod(0o600)
        scenario_path.chmod(0o444)
    except OSError:
        pass

    class Handler(BaseHTTPRequestHandler):
        server_version = "CoDeskCoopAuthority/1.0"

        def _json(self, status: int, value: dict):
            raw = json.dumps(value, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            path = urlparse(self.path).path
            if path == "/api/health":
                return self._json(200, {"ok": True, "case_id": scenario["case_id"],
                                        "scenario_sha256": scenario["config_sha256"]})
            if path == "/api/state":
                status, payload = authority.get_state(self.headers.get("Authorization"))
                return self._json(status, payload)
            rel = "index.html" if path in ("", "/") else unquote(path.lstrip("/"))
            target = (static_path / rel).resolve()
            if static_path.resolve() not in target.parents and target != static_path.resolve():
                return self._json(404, {"error": "not_found"})
            if not target.is_file():
                return self._json(404, {"error": "not_found"})
            raw = target.read_bytes()
            mime = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
            self.send_response(200)
            self.send_header("Content-Type", mime + ("; charset=utf-8" if mime.startswith("text/") or "javascript" in mime else ""))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self):
            if urlparse(self.path).path != "/api/action":
                return self._json(404, {"error": "not_found"})
            try:
                n = int(self.headers.get("Content-Length", "0"))
                if n <= 0 or n > 16384:
                    return self._json(400, {"error": "invalid_body_size"})
                body = json.loads(self.rfile.read(n).decode("utf-8"))
            except Exception:
                return self._json(400, {"error": "invalid_json"})
            status, payload = authority.post_action(self.headers.get("Authorization"), body)
            return self._json(status, payload)

        def log_message(self, fmt, *args):
            # Do not log Authorization headers, request JSON, or private views.
            print("%s - %s" % (self.log_date_time_string(), fmt % args), flush=True)

    http = ThreadingHTTPServer((host, port), Handler)
    http.daemon_threads = True
    print(json.dumps({"ready": True, "case_id": scenario["case_id"], "bind": host, "port": port,
                      "scenario_sha256": scenario["config_sha256"]}), flush=True)
    try:
        http.serve_forever(poll_interval=0.25)
    finally:
        http.server_close()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--engine", required=True, choices=("hanabi", "sky_team", "last_door"))
    p.add_argument("--scenario", required=True, type=Path)
    p.add_argument("--state-file", required=True, type=Path)
    p.add_argument("--credentials-file", required=True, type=Path)
    p.add_argument("--static", required=True, type=Path)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", required=True, type=int)
    args = p.parse_args()
    serve(args.engine, args.scenario, args.state_file, args.credentials_file,
          args.static, args.host, args.port)


if __name__ == "__main__":
    main()

