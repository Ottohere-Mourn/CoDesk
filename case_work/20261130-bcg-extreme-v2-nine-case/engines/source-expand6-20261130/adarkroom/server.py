"""Loopback-only authority and static host. Run with Python 3.10+, no packages."""

from __future__ import annotations



import argparse

import copy

import json
import hmac
import mimetypes

import os

from pathlib import Path

import tempfile

import threading
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from urllib.parse import unquote, urlsplit



sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import ROOT, RuleError, apply_request, canonical, new_document, replay, configure_scenario
from scenario_runtime import load as load_scenario
from cooldown import ActorCooldown


STATIC = ROOT / "static"

MAX_BODY = 8192





def parse_json(data):

    def pairs(items):

        obj = {}

        for k, v in items:

            if k in obj:

                raise ValueError("Duplicate JSON key")

            obj[k] = v

        return obj



    def invalid_constant(value):

        raise ValueError("Non-finite JSON number")



    return json.loads(data, object_pairs_hook=pairs, parse_constant=invalid_constant)





class Store:
    def __init__(self, state_file, scenario_config=None):
        self.path = Path(state_file).resolve()

        if self.path.is_relative_to(STATIC.resolve()):

            raise ValueError("State must never reside beneath the static web root")

        self.path.parent.mkdir(parents=True, exist_ok=True)

        self.lock = threading.RLock()
        self.cooldown = ActorCooldown(self.path, (scenario_config or {}).get('action_cooldown_sec', 1.5))
        self.scenario_config=scenario_config
        if self.path.exists():

            self.document = parse_json(self.path.read_bytes())

            replay(self.document)  # fail closed; never reset on invalid/corrupt saves

        else:

            self.document = new_document()

            self._write(self.document)



    def _write(self, document):

        fd, name = tempfile.mkstemp(prefix=".adarkroom-", suffix=".tmp", dir=self.path.parent)

        try:

            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:

                stream.write(canonical(document) + "\n")

                stream.flush()

                os.fsync(stream.fileno())

            os.replace(name, self.path)

        finally:

            if os.path.exists(name):

                os.unlink(name)



    def state(self):

        with self.lock:

            return copy.deepcopy(self.document["state"])



    def submit(self, request):
        with self.lock:
            if len(self.document["events"]) >= 10000:
                raise RuleError("audit_limit", "Episode audit limit reached")
            updated, status, reply = apply_request(self.document, request)
            now = __import__("time").monotonic()
            if status == 409:
                self.cooldown.log_conflict(request, int(self.document["state"]["revision"]))
            if status in (200, 422) and not reply.get("replayed"):
                remaining = self.cooldown.retry_after(request["actor"], now)
                if remaining > 0:
                    self.cooldown.log_throttle(request, remaining)
                    return 429, {"ok": False, "code": "actor_cooldown", "retry_after_sec": round(remaining, 3),
                                 "message": "Wait for the per-actor action cadence before retrying.",
                                 "state": copy.deepcopy(self.document["state"])}
            if updated is not self.document:
                self._write(updated)  # commit disk before making state visible
                self.document = updated
                if status in (200, 422) and not reply.get("replayed"):
                    self.cooldown.accepted(request["actor"], now)
                    if status == 422:
                        self.cooldown.log_rule_rejection(request, int(updated["state"]["revision"]))
            return status, reply




class StateLease:

    """OS-held exclusive writer lease; released even after an abrupt process exit."""

    def __init__(self, state_file):

        path = Path(state_file).resolve()

        if path.is_relative_to(STATIC.resolve()):

            raise ValueError("State must never reside beneath the static web root")

        path.parent.mkdir(parents=True, exist_ok=True)

        self.stream = open(str(path) + ".lock", "a+b")

        try:

            if os.name == "nt":

                import msvcrt

                self.stream.seek(0, 2)

                if self.stream.tell() == 0:

                    self.stream.write(b"0"); self.stream.flush()

                self.stream.seek(0)

                msvcrt.locking(self.stream.fileno(), msvcrt.LK_NBLCK, 1)

            else:

                import fcntl

                fcntl.flock(self.stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

        except Exception:

            self.stream.close()

            raise



    def close(self):

        self.stream.close()





class LocalServer(ThreadingHTTPServer):

    daemon_threads = True

    allow_reuse_address = False



    def __init__(self, port, state_file, scenario_config=None, bind_host="127.0.0.1", token_map=None):
        self.lease = None
        self.token_map=dict(token_map or {})
        if set(self.token_map)!={'A','B'} or any(type(v) is not str or len(v)<24 for v in self.token_map.values()):
            raise ValueError("Both private Actor bearer tokens are required")
        # Bind first so an occupied port does not create/modify a state file.

        super().__init__((bind_host, port), Handler)
        try:

            self.lease = StateLease(state_file)

            self.store = Store(state_file,scenario_config)
        except Exception:

            self.server_close()

            raise



    def server_close(self):

        super().server_close()

        if self.lease:

            self.lease.close()

            self.lease = None

    def actor_from_authorization(self, value):
        if not isinstance(value,str) or not value.startswith("Bearer "):
            return None
        candidate=value[7:]
        for actor,token in self.token_map.items():
            if hmac.compare_digest(candidate,token):
                return actor
        return None




class Handler(BaseHTTPRequestHandler):

    server_version = "VillageWorkshopBCBC/1"



    def log_message(self, fmt, *args):

        pass



    def common_headers(self):

        self.send_header("Cache-Control", "no-store")

        self.send_header("X-Content-Type-Options", "nosniff")

        self.send_header("Referrer-Policy", "no-referrer")

        self.send_header("Cross-Origin-Resource-Policy", "same-origin")

        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; "

                         "img-src 'self' data:; connect-src 'self'; font-src 'self'; "

                         "object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")



    def reply(self, status, obj):

        body = canonical(obj).encode()

        self.send_response(status)

        self.common_headers()

        self.send_header("Content-Type", "application/json; charset=utf-8")

        self.send_header("Content-Length", str(len(body)))

        self.end_headers()

        self.wfile.write(body)



    def valid_host(self):

        port = self.server.server_port

        allowed = {f"127.0.0.1:{port}", f"localhost:{port}", f"{self.server.server_address[0]}:{port}"}
        if self.headers.get("Host") not in allowed:
            self.reply(403, {"ok": False, "code": "bad_host"})

            return False

        return True



    def do_GET(self):

        if not self.valid_host():

            return

        path = unquote(urlsplit(self.path).path)

        if path == "/api/state":

            self.reply(200, self.server.store.state())

            return

        if path == "/api/health":
            s=self.server.store.state(); self.reply(200, {"ok": True, "scenario": s['scenario_id'], "scenario_sha256":s['scenario_sha256'], "clock": "actions-only"})
            return
        if path == "/api/scenario":
            hidden={'targets','warehouse_cap_drop_step','warehouse_cap_after_drop','warehouse_drop_order','hunt_meat_stops_at_step','wood_shutdown_steps','hunt_shutdown_steps','maintenance_interval','maintenance_wood','maintenance_costs','private_brief_schema'}
            public={k:v for k,v in self.server.store.scenario_config.items() if k not in hidden}
            payload=canonical({'scenario':public,'scenario_sha256':self.server.store.state()['scenario_sha256']}).encode()
            self.send_response(200); self.common_headers(); self.send_header("Content-Type", "application/json; charset=utf-8"); self.send_header("Content-Length", str(len(payload))); self.end_headers(); self.wfile.write(payload); return
        if path == "/":

            path = "/index.html"

        # Only shipped static assets, never source, tasks, tests, state or audit logs.

        target = (STATIC / path.lstrip("/")).resolve()

        if "\\" in path or not target.is_relative_to(STATIC.resolve()) or not target.is_file():

            self.reply(404, {"ok": False, "code": "not_found"})

            return

        payload = target.read_bytes()

        typ = {".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".json": "application/json", ".svg": "image/svg+xml"}.get(target.suffix, mimetypes.guess_type(target)[0] or "application/octet-stream")

        self.send_response(200)

        self.common_headers()

        self.send_header("Content-Type", typ + "; charset=utf-8")

        self.send_header("Content-Length", str(len(payload)))

        self.end_headers()

        self.wfile.write(payload)



    def do_POST(self):

        if not self.valid_host():

            return

        if urlsplit(self.path).path != "/api/action":

            self.reply(404, {"ok": False, "code": "not_found"})

            return

        origin = self.headers.get("Origin")

        allowed_origins = {f"http://127.0.0.1:{self.server.server_port}", f"http://localhost:{self.server.server_port}", f"http://{self.server.server_address[0]}:{self.server.server_port}"}
        if origin and origin not in allowed_origins:
            self.reply(403, {"ok": False, "code": "cross_origin"})

            return

        if self.headers.get("Sec-Fetch-Site") == "cross-site":

            self.reply(403, {"ok": False, "code": "cross_origin"})

            return

        if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
            self.reply(415, {"ok": False, "code": "json_required"})
            return
        actor=self.server.actor_from_authorization(self.headers.get("Authorization"))
        if actor is None:
            self.reply(401,{"ok":False,"code":"unauthorized","message":"A valid private bearer token is required."})
            return
        try:

            if self.headers.get("Transfer-Encoding"):

                raise ValueError("Chunked uploads are not supported")

            length = int(self.headers.get("Content-Length", "-1"))

            if length < 1 or length > MAX_BODY:

                self.reply(413, {"ok": False, "code": "body_limit"})

                return

            self.connection.settimeout(5)

            request = parse_json(self.rfile.read(length))
            if type(request) is not dict:
                self.reply(400,{"ok":False,"code":"invalid_envelope"});return
            request=dict(request);request["actor"]=actor
            status, reply = self.server.store.submit(request)
            if status in (422,429):
                reply={k:v for k,v in reply.items() if k!="state"}
            self.reply(status, reply)
        except RuleError as exc:
            # 422 is reserved for a well-formed game action rejected by a rule;
            # those are recorded and consume one world step inside Store.submit.
            # Envelope/audit-boundary errors are not game actions and must not
            # masquerade as a free 422.
            self.reply(400, {"ok": False, "code": "invalid_request", "message": exc.message})
        except (ValueError, UnicodeError, RecursionError):

            self.reply(400, {"ok": False, "code": "invalid_json"})

        except OSError:

            self.reply(503, {"ok": False, "code": "persistence_failed"})





def main():

    parser = argparse.ArgumentParser(description=__doc__)

    parser.add_argument("--port", type=int, help="Must match the scenario's configured port")
    parser.add_argument("--state-file", type=Path, help="Trusted non-web path; default is a fresh private temp directory")
    parser.add_argument("--scenario", type=Path, help="Required immutable host/authority scenario JSON")
    parser.add_argument("--credentials-file", type=Path, required=True, help="Host-private Actor token map; never mount into Guest")
    parser.add_argument("--bind-host", default="127.0.0.1", help="Bind interface; production authority should use the Guest-only bridge address")
    args = parser.parse_args()
    if not args.scenario: parser.error("--scenario is required for a BCG episode")
    config, sha256 = load_scenario(args.scenario); configure_scenario(config,sha256)
    if args.port is not None and args.port != config['port']: parser.error("--port must match scenario.port")
    args.port=config['port']
    path = args.state_file or Path(tempfile.mkdtemp(prefix="codesk-adarkroom-bc-")) / "state.json"

    credential_doc=parse_json(args.credentials_file.read_bytes())
    if set(credential_doc)!={'token_a','token_b'}: parser.error("credential file schema must be token_a/token_b")
    token_map={'A':credential_doc['token_a'],'B':credential_doc['token_b']}
    with LocalServer(args.port, path,config,args.bind_host,token_map) as server:
        print(f"VillageWorkshopBC BC: http://{server.server_address[0]}:{server.server_port}/", flush=True)
        print(f"Authority state: {server.store.path}", flush=True)

        print("No background simulation. Ctrl+C stops only this service.", flush=True)

        try:

            server.serve_forever()

        except KeyboardInterrupt:

            pass





if __name__ == "__main__":

    main()

