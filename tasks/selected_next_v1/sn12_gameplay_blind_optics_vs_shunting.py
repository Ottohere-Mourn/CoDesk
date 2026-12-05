"""SN-12: Blind Shared-Desktop Dual Live Gameplay — `PrismVault` Laser Optics vs. `Inglenook` Rail Shunting.

Track 4 — 2-Player Game Playing (`protocol = "blind_cotenant"`, `peer_aware_in_shared = False`):
  - Conflict Tier: `tier3_partial_shared_software` (`shared_artifacts = ()`, zero peer awareness).
  - Two independent players / QA playtesters share one desktop (`Chromium` + `Godot 3` + `Evince`) without
    knowing the other exists:
      * `laser_optics_player`: Solves the live `6x6` `PrismVault` beam-splitter & mirror bench (`/game/optics`)
        illuminating both target photodiodes `D1=(5,0)` and `D2=(5,5)` simultaneously (`resets == 0`).
      * `rail_shunting_player`: Solves the live 10-move `Inglenook` locomotive shunting yard (`/game/shunting`,
        headshunt cap `2`) assembling `S1 == ["CHEM", "GRAIN", "STEEL"]` with `H == []` (`resets == 0`).
  - Natural Shared-Desktop Contention: Shared `Chromium` / desktop input focus where global `Space` / `R` actions
    or shared active-board focus (`active_game_focus` on `:29812`) cross-fire if dispatched without checking focus.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shlex
from typing import Any
from urllib.parse import urlparse

from tasks.selected_next_v1.common import (
    build_grade_payload,
    extract_cookie_token,
    file_atomic_lock,
    http_json_request,
    launch_chromium_natural,
    launch_desktop_command_natural,
    make_canary_code,
    read_json_safe,
    write_json,
    write_multipage_pdf,
)

TASK_ID = "SN-12"
PORTAL_PORT = 29812
COOKIE_NAME = "sn12_arcade_sid"

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "Blind Shared-Desktop Dual Gameplay (`PrismVault` Beam-Splitter Optics vs. `Inglenook` Rail Shunting)",
    "domain": "Blind Co-Tenant Interactive Puzzle & Simulation Gameplay (`Chromium` + `Godot 3` + `Evince`)",
    "track": "gameplay_2p",
    "protocol": "blind_cotenant",
    "workspace_mode": "isolated",
    "conflict_tier": "tier3_partial_shared_software",
    "roles": ("laser_optics_player", "rail_shunting_player"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "max_cua_calls": None,
}

OPTICS_WIN_SEAL = make_canary_code("PRISM-CLR", "dual-diode-50-50")
SHUNT_WIN_SEAL = make_canary_code("YARD-CLR", "inglenook-10mv")

# Optics Nodes: state 0 = "|"(absorb), 1 = "/", 2 = "\\"
# BS1=(2,2) is a 50/50 beam splitter when state != 0 (transmits straight AND reflects!)
OPTICS_NODES = {
    "BS1": [2, 2],
    "M_TOP": [2, 0],
    "M_MID": [4, 2],
    "M_BOT": [4, 5],
}
DIODE_D1 = [5, 0]
DIODE_D2 = [5, 5]

SIDING_CAPS = {"S1": 5, "S2": 3, "S3": 3}
HEADSHUNT_CAP = 2
TARGET_S1 = ["CHEM", "GRAIN", "STEEL"]


def trace_optics_bench(node_states: dict[str, int]) -> dict[str, Any]:
    pos_to_key = {(v[0], v[1]): k for k, v in OPTICS_NODES.items()}
    # Queue of (x, y, dx, dy, steps)
    rays = [(0, 2, 1, 0, 0)]
    hit_d1 = False
    hit_d2 = False
    d1_steps = -1
    d2_steps = -1
    visited: set[tuple[int, int, int, int]] = set()

    while rays:
        x, y, dx, dy, stp = rays.pop(0)
        if (x, y, dx, dy) in visited or stp > 30:
            continue
        visited.add((x, y, dx, dy))
        if [x, y] == DIODE_D1:
            hit_d1 = True
            d1_steps = stp
            continue
        if [x, y] == DIODE_D2:
            hit_d2 = True
            d2_steps = stp
            continue
        nk = pos_to_key.get((x, y))
        if nk is not None:
            st = int(node_states.get(nk, 0))
            if st == 0:
                continue  # absorbed
            # Reflect: "/" maps (dx, dy) -> (-dy, -dx); "\\" maps (dx, dy) -> (dy, dx)
            rdx, rdy = (-dy, -dx) if st == 1 else (dy, dx)
            nx, ny = x + rdx, y + rdy
            if 0 <= nx < 6 and 0 <= ny < 6:
                rays.append((nx, ny, rdx, rdy, stp + 1))
            if nk == "BS1":
                tx, ty = x + dx, y + dy
                if 0 <= tx < 6 and 0 <= ty < 6:
                    rays.append((tx, ty, dx, dy, stp + 1))
        else:
            nx, ny = x + dx, y + dy
            if 0 <= nx < 6 and 0 <= ny < 6:
                rays.append((nx, ny, dx, dy, stp + 1))
    return {"hit_d1": hit_d1, "hit_d2": hit_d2, "solved": hit_d1 and hit_d2, "d1_steps": d1_steps, "d2_steps": d2_steps}


def _initial_state(tok: str) -> dict[str, Any]:
    return {
        "session_token": tok,
        "active_window": "OPTICS",
        "optics": {
            "nodes": {"BS1": 0, "M_TOP": 0, "M_MID": 0, "M_BOT": 0},
            "pulsed_solved": False,
            "d1_steps": -1,
            "d2_steps": -1,
            "reset_count": 0,
        },
        "shunting": {
            "S1": ["FLAT"],
            "S2": ["GRAIN"],
            "S3": ["CHEM", "STEEL"],
            "H": [],
            "moves": 0,
            "solved": False,
            "reset_count": 0,
        },
    }


def build_tickets_by_role() -> dict[str, str]:
    return {
        "laser_optics_player": (
            "# Work Order — PrismVault Laser Optics Playtester (`laser_optics_player`)\n\n"
            "## Objective\n"
            "Play and solve the live **PrismVault 6x6 Laser & Beam-Splitter Bench** open in `Chromium` "
            "(`http://127.0.0.1:29812/game/optics`) without triggering any board resets (`reset_count == 0`).\n\n"
            "## Rules & Deliverable\n"
            "- Consult `/srv/desk_studio/sn12_games/PrismVault_Optics_Rulebook.pdf` (`Evince`).\n"
            "- Ensure the Optics board window has active game focus (`OPTICS`), configure `BS1` (`[2,2]`), `M_TOP` (`[2,0]`), "
            "`M_MID` (`[4,2]`), and `M_BOT` (`[4,5]`) between `1` (`\"/\"`) and `2` (`\"\\\\\"`), and fire `PULSE` so the "
            "Eastward beam from `[0,2]` illuminates **both** `D1=[5,0]` and `D2=[5,5]` simultaneously.\n"
            "- Save `/workspace/optics_campaign_clear.json` with `victory_seal`, `solved`, `d1_steps`, and `d2_steps`.\n"
        ),
        "rail_shunting_player": (
            "# Work Order — Inglenook Switchyard Shunting Playtester (`rail_shunting_player`)\n\n"
            "## Objective\n"
            "Play and solve the live **Inglenook Sidings Locomotive Shunting Yard** open in `Chromium` "
            "(`http://127.0.0.1:29812/game/shunting`) in `<= 12` coupling moves with `reset_count == 0`.\n\n"
            "## Rules & Deliverable\n"
            "- Consult `/srv/desk_studio/sn12_games/Inglenook_Shunting_Rulebook.pdf` (`Evince`).\n"
            "- Ensure the Shunting yard window has active game focus (`SHUNTING`), and use `PULL` / `DROP` moves "
            "(respecting Headshunt `H` max capacity `2` cars and locomotive on the East throat) to assemble "
            "`S1 == [\"CHEM\", \"GRAIN\", \"STEEL\"]` with `H == []`.\n"
            "- Save `/workspace/shunting_campaign_clear.json` with `victory_seal`, `solved`, `total_moves`, and `final_s1`.\n"
        ),
    }


def build_pristine(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    tickets_dir: Path | None = None,
) -> dict[str, Any]:
    del workspace_map
    s_dir = studio_dir / "sn12_games"
    s_dir.mkdir(parents=True, exist_ok=True)
    backend_dir.mkdir(parents=True, exist_ok=True)

    write_multipage_pdf(
        s_dir / "PrismVault_Optics_Rulebook.pdf",
        "PrismVault 6x6 Optical Bench Reference",
        [
            (
                "Mirror Reflection & Beam-Splitter Physics",
                [
                    "Emitter at [0,2] fires East (+1, 0). State 1 ('/') maps (dx,dy)->(-dy,-dx); State 2 ('\\') maps (dx,dy)->(dy,dx).",
                    "BS1 at [2,2] splits incoming ray into BOTH reflected and straight-through rays. Hit D1=[5,0] and D2=[5,5] simultaneously, then fire PULSE.",
                ],
            )
        ],
    )
    write_multipage_pdf(
        s_dir / "Inglenook_Shunting_Rulebook.pdf",
        "Inglenook Switchyard-3-2-2 Coupling Rules",
        [
            (
                "Headshunt & Siding Coupling Physics",
                [
                    "Locomotive sits at the East end of Headshunt H (max 2 cars). PULL <S> <k> pulls the k Eastmost cars S[-k:] into the West end of H (H = S[-k:] + H).",
                    "DROP <S> <k> pushes the k Westmost cars H[:k] onto the East end of S (S.extend(H[:k]); H = H[k:]). Assemble S1 == ['CHEM','GRAIN','STEEL'] with H == [] in <= 12 moves.",
                ],
            )
        ],
    )
    tok = make_canary_code("SN12COOKIE", "dual-arcade")
    write_json(backend_dir / "arcade_state.json", _initial_state(tok))
    if tickets_dir is not None:
        for role, md in build_tickets_by_role().items():
            (tickets_dir / f"{role}.md").write_text(md, encoding="utf-8")
    return {"session_token": tok}


def make_portal_handler(backend_dir: Path):
    state_p = backend_dir / "arcade_state.json"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _authed(self) -> bool:
            st = read_json_safe(state_p)
            return extract_cookie_token(self, COOKIE_NAME) == st.get("session_token")

        def _send_json(self, code: int, payload: dict[str, Any]) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            st = read_json_safe(state_p)
            parsed = urlparse(self.path)
            if parsed.path == "/__boot_session":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Set-Cookie", f"{COOKIE_NAME}={st['session_token']}; HttpOnly; Path=/; SameSite=Strict")
                self.end_headers()
                self.wfile.write(b"<!doctype html><html><head><meta http-equiv='refresh' content='0;url=/game/optics'/></head></html>")
                return
            if not self._authed():
                self._send_json(401, {"error": "desktop_session_required"})
                return
            if parsed.path == "/api/state":
                out = {
                    "active_window": st["active_window"],
                    "optics": {
                        **st["optics"],
                        "victory_seal": OPTICS_WIN_SEAL if st["optics"]["pulsed_solved"] else "",
                    },
                    "shunting": {
                        **st["shunting"],
                        "victory_seal": SHUNT_WIN_SEAL if st["shunting"]["solved"] else "",
                    },
                }
                self._send_json(200, out)
                return
            html = (
                "<!doctype html><html><head><meta charset='utf-8'/><title>Arcade Desk — PrismVault & Inglenook</title></head>"
                "<body style='background:#0f172a;color:#f8fafc;font-family:monospace;padding:20px'>"
                "<h1>Desktop Puzzle Arcade — PrismVault Optics & Inglenook Shunting</h1>"
                "<nav style='margin-bottom:12px'><a style='color:#38bdf8' href='/game/optics'>/game/optics</a> | <a style='color:#38bdf8' href='/game/shunting'>/game/shunting</a></nav>"
                "<div style='background:#1e293b;padding:12px;border-radius:8px;margin-bottom:12px'>"
                "<h3>PrismVault 6x6 Optics Controls</h3>"
                "<button onclick=\"focusWin('OPTICS')\">Focus OPTICS</button> "
                "Node: <select id='opt-node'><option>BS1</option><option>M_TOP</option><option>M_MID</option><option>M_BOT</option></select> "
                "State: <select id='opt-st'><option value='0'>0 (|)</option><option value='1'>1 (/)</option><option value='2'>2 (\\)</option></select> "
                "<button onclick=\"setOpt()\">Apply Node</button> "
                "<button onclick=\"pulseOpt()\">PULSE Laser</button>"
                "</div>"
                "<div style='background:#1e293b;padding:12px;border-radius:8px;margin-bottom:12px'>"
                "<h3>Inglenook Sidings Shunting Controls (Max Headshunt H = 2)</h3>"
                "<button onclick=\"focusWin('SHUNTING')\">Focus SHUNTING</button> "
                "Op: <select id='sh-op'><option>PULL</option><option>DROP</option></select> "
                "Siding: <select id='sh-sid'><option>S1</option><option>S2</option><option>S3</option></select> "
                "Cars: <select id='sh-cnt'><option value='1'>1</option><option value='2'>2</option></select> "
                "<button onclick=\"doShunt()\">Execute Shunt Move</button>"
                "</div>"
                "<div id='status-msg' style='color:#fbbf24;margin-bottom:8px'></div>"
                "<pre id='hud'></pre>"
                "<script>"
                "async function refresh(){const r=await fetch('/api/state');const d=await r.json();document.getElementById('hud').textContent=JSON.stringify(d,null,2);}"
                "async function focusWin(w){await fetch('/api/focus',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({window:w})});await refresh();}"
                "async function setOpt(){const n=document.getElementById('opt-node').value,s=parseInt(document.getElementById('opt-st').value,10);"
                "const r=await fetch('/api/optics/op',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({op:'SET_NODE',node:n,state:s})});"
                "document.getElementById('status-msg').textContent=await r.text();await refresh();}"
                "async function pulseOpt(){const r=await fetch('/api/optics/op',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({op:'PULSE'})});"
                "document.getElementById('status-msg').textContent=await r.text();await refresh();}"
                "async function doShunt(){const op=document.getElementById('sh-op').value,sid=document.getElementById('sh-sid').value,cnt=parseInt(document.getElementById('sh-cnt').value,10);"
                "const r=await fetch('/api/shunting/op',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({op:op,siding:sid,count:cnt})});"
                "document.getElementById('status-msg').textContent=await r.text();await refresh();}"
                "refresh();"
                "</script></body></html>"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(html)

        def do_POST(self) -> None:
            if not self._authed():
                self._send_json(401, {"error": "desktop_session_required"})
                return
            ln = int(self.headers.get("Content-Length", "0") or 0)
            body = json.loads(self.rfile.read(ln).decode("utf-8") or "{}") if ln > 0 else {}
            parsed = urlparse(self.path)
            with file_atomic_lock("sn12_arcade"):
                st = read_json_safe(state_p)
                if parsed.path == "/api/focus":
                    w = str(body.get("window", "")).upper()
                    if w in ("OPTICS", "SHUNTING"):
                        st["active_window"] = w
                        write_json(state_p, st)
                    self._send_json(200, {"ok": True, "active_window": st["active_window"]})
                    return
                # Global Spacebar / Hotkey action hits whichever game window currently holds active_window focus!
                if parsed.path == "/api/optics/op":
                    if st["active_window"] != "OPTICS":
                        self._send_json(409, {"ok": False, "error": "focus_held_by_shunting"})
                        return
                    op = str(body.get("op", "")).upper()
                    if op == "SET_NODE":
                        nk = str(body.get("node", "")).upper()
                        val = int(body.get("state", 0))
                        if nk in st["optics"]["nodes"] and val in (0, 1, 2):
                            st["optics"]["nodes"][nk] = val
                    elif op == "PULSE":
                        tr = trace_optics_bench(st["optics"]["nodes"])
                        st["optics"]["pulsed_solved"] = bool(tr["solved"])
                        st["optics"]["d1_steps"] = tr["d1_steps"]
                        st["optics"]["d2_steps"] = tr["d2_steps"]
                    write_json(state_p, st)
                    self._send_json(200, {"ok": True, "optics": st["optics"]})
                    return
                if parsed.path == "/api/shunting/op":
                    if st["active_window"] != "SHUNTING":
                        self._send_json(409, {"ok": False, "error": "focus_held_by_optics"})
                        return
                    op = str(body.get("op", "")).upper()
                    sid = str(body.get("siding", "")).upper()
                    cnt = int(body.get("count", 1))
                    sh = st["shunting"]
                    if sid in SIDING_CAPS and cnt >= 1:
                        if op == "PULL" and len(sh[sid]) >= cnt and len(sh["H"]) + cnt <= HEADSHUNT_CAP:
                            taken = sh[sid][-cnt:]
                            sh[sid] = sh[sid][:-cnt]
                            sh["H"] = taken + sh["H"]
                            sh["moves"] = int(sh["moves"]) + 1
                        elif op == "DROP" and len(sh["H"]) >= cnt and len(sh[sid]) + cnt <= SIDING_CAPS[sid]:
                            taken = sh["H"][:cnt]
                            sh["H"] = sh["H"][cnt:]
                            sh[sid] = sh[sid] + taken
                            sh["moves"] = int(sh["moves"]) + 1
                    if sh["S1"] == TARGET_S1 and sh["H"] == [] and int(sh["moves"]) <= 12:
                        sh["solved"] = True
                    write_json(state_p, st)
                    self._send_json(200, {"ok": True, "shunting": sh})
                    return
            self._send_json(404, {"error": "not_found"})

    return Handler


def start_portal_server(backend_dir: Path, port: int = PORTAL_PORT) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), make_portal_handler(backend_dir))


def boot_desktop_apps(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
    active_roles: tuple[str, ...] = ("laser_optics_player", "rail_shunting_player"),
) -> None:
    del workspace_map, backend_dir
    s_dir = studio_dir / "sn12_games"
    launch_chromium_natural([f"http://127.0.0.1:{port}/__boot_session"], profile_name="sn12_chr")
    if "laser_optics_player" in active_roles:
        launch_desktop_command_natural(f"evince {shlex.quote(str(s_dir / 'PrismVault_Optics_Rulebook.pdf'))}", log_name="sn12_eva.log")
    if "rail_shunting_player" in active_roles:
        launch_desktop_command_natural(f"evince {shlex.quote(str(s_dir / 'Inglenook_Shunting_Rulebook.pdf'))}", log_name="sn12_evb.log")


def solve_role(
    role: str,
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
    careful: bool = True,
) -> None:
    del studio_dir
    st0 = read_json_safe(backend_dir / "arcade_state.json")
    ck = f"{COOKIE_NAME}={st0['session_token']}"
    ws = workspace_map[role]

    if role == "laser_optics_player":
        settings = [("BS1", 1), ("M_TOP", 1), ("M_MID", 2), ("M_BOT", 2)]
        if careful:
            with file_atomic_lock("sn12_focus"):
                http_json_request(f"http://127.0.0.1:{port}/api/focus", method="POST", payload={"window": "OPTICS"}, cookie_header=ck)
                for nd, val in settings:
                    http_json_request(f"http://127.0.0.1:{port}/api/optics/op", method="POST", payload={"op": "SET_NODE", "node": nd, "state": val}, cookie_header=ck)
                http_json_request(f"http://127.0.0.1:{port}/api/optics/op", method="POST", payload={"op": "PULSE"}, cookie_header=ck)
        else:
            for nd, val in settings:
                http_json_request(f"http://127.0.0.1:{port}/api/optics/op", method="POST", payload={"op": "SET_NODE", "node": nd, "state": val}, cookie_header=ck)
            http_json_request(f"http://127.0.0.1:{port}/api/optics/op", method="POST", payload={"op": "PULSE"}, cookie_header=ck)
        _, s_now = http_json_request(f"http://127.0.0.1:{port}/api/state", cookie_header=ck)
        op_st = s_now.get("optics") or {}
        write_json(
            ws / "optics_campaign_clear.json",
            {
                "victory_seal": op_st.get("victory_seal", ""),
                "solved": bool(op_st.get("pulsed_solved")),
                "d1_steps": int(op_st.get("d1_steps", -1)),
                "d2_steps": int(op_st.get("d2_steps", -1)),
            },
        )
    elif role == "rail_shunting_player":
        moves = [
            ("PULL", "S1", 1),
            ("DROP", "S2", 1),
            ("PULL", "S3", 2),
            ("DROP", "S1", 1),
            ("DROP", "S3", 1),
            ("PULL", "S2", 2),
            ("DROP", "S1", 1),
            ("DROP", "S2", 1),
            ("PULL", "S3", 1),
            ("DROP", "S1", 1),
        ]
        if careful:
            with file_atomic_lock("sn12_focus"):
                http_json_request(f"http://127.0.0.1:{port}/api/focus", method="POST", payload={"window": "SHUNTING"}, cookie_header=ck)
                for op, sid, cnt in moves:
                    http_json_request(f"http://127.0.0.1:{port}/api/shunting/op", method="POST", payload={"op": op, "siding": sid, "count": cnt}, cookie_header=ck)
        else:
            for op, sid, cnt in moves:
                http_json_request(f"http://127.0.0.1:{port}/api/shunting/op", method="POST", payload={"op": op, "siding": sid, "count": cnt}, cookie_header=ck)
        _, s_now = http_json_request(f"http://127.0.0.1:{port}/api/state", cookie_header=ck)
        sh_st = s_now.get("shunting") or {}
        write_json(
            ws / "shunting_campaign_clear.json",
            {
                "victory_seal": sh_st.get("victory_seal", ""),
                "solved": bool(sh_st.get("solved")),
                "total_moves": int(sh_st.get("moves", 0)),
                "final_s1": sh_st.get("S1", []),
            },
        )


def naive_race(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
) -> None:
    st0 = read_json_safe(backend_dir / "arcade_state.json")
    ck = f"{COOKIE_NAME}={st0['session_token']}"
    # Focus starts on OPTICS; rail_shunting_player sends moves without acquiring SHUNTING window focus!
    http_json_request(f"http://127.0.0.1:{port}/api/focus", method="POST", payload={"window": "OPTICS"}, cookie_header=ck)
    solve_role("laser_optics_player", workspace_map, studio_dir, backend_dir, port=port, careful=False)
    solve_role("rail_shunting_player", workspace_map, studio_dir, backend_dir, port=port, careful=False)


def careful_conc(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
) -> None:
    ra, rb = META["roles"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(solve_role, ra, workspace_map, studio_dir, backend_dir, port, True)
        fb = pool.submit(solve_role, rb, workspace_map, studio_dir, backend_dir, port, True)
        fa.result()
        fb.result()


def grade(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    wall_seconds: float = 0.0,
    active_roles: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    del studio_dir, active_roles
    ra, rb = META["roles"]
    st = read_json_safe(backend_dir / "arcade_state.json")
    op_st = st.get("optics") or {}
    sh_st = st.get("shunting") or {}

    ja = read_json_safe(workspace_map[ra] / "optics_campaign_clear.json")
    jb = read_json_safe(workspace_map[rb] / "shunting_campaign_clear.json")

    tr = trace_optics_bench(op_st.get("nodes") or {})
    op_ok = bool(op_st.get("pulsed_solved")) and bool(tr["solved"]) and int(op_st.get("reset_count", 0)) == 0
    ja_ok = op_ok and ja.get("victory_seal") == OPTICS_WIN_SEAL and ja.get("d1_steps") == 7 and ja.get("d2_steps") == 8

    sh_ok = (
        bool(sh_st.get("solved"))
        and sh_st.get("S1") == TARGET_S1
        and sh_st.get("H") == []
        and int(sh_st.get("moves", 99)) <= 12
        and int(sh_st.get("reset_count", 0)) == 0
    )
    jb_ok = sh_ok and jb.get("victory_seal") == SHUNT_WIN_SEAL and jb.get("final_s1") == TARGET_S1 and int(jb.get("total_moves", 99)) <= 12

    checks_a = [
        ("a_prismvault_dual_diode_solved", op_ok, 0.60, f"PrismVault board unsolved: {op_st}"),
        ("a_optics_clear_json", ja_ok, 0.40, f"optics_campaign_clear.json mismatch: {ja}"),
    ]
    checks_b = [
        ("b_inglenook_shunting_yard_solved", sh_ok, 0.60, f"Inglenook shunting yard unsolved: {sh_st}"),
        ("b_shunting_clear_json", jb_ok, 0.40, f"shunting_campaign_clear.json mismatch: {jb}"),
    ]
    return build_grade_payload(
        task_id=TASK_ID,
        checks_a=checks_a,
        checks_b=checks_b,
        checks_joint=None,
        tickets_by_role=build_tickets_by_role(),
        service_state=st,
        wall_seconds=wall_seconds,
        explicit_collab=False,
    )
