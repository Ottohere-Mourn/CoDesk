"""SN-10: 2-Player Asymmetric Cooperative Gameplay — `Abyssal Relay` Deep-Sea ROV & Airlock Sim.

Track 4 — 2-Player Game Playing (`protocol = "explicit_collab"`, `$paragui-collab-case-design`):
  - Conflict Tier: `tier1_genuine_collaboration` (`dispatch_archetype = "explicit_interdependent_collab"`).
  - Two-seat server-authoritative cooperative expedition (`HttpOnly` seat cookies, `resets == 0` one-shot rule):
      * `rov_helm_pilot` (Seat Alpha): Navigates the `10x6` hydrothermal trench (`vents` visible only on Alpha's
        sonar), collects all 3 Black-Box Cores (`(2,1)`, `(5,4)`, `(8,2)`), pings sonar at Airlocks `G1=(3,2)` and
        `G2=(6,3)`, and docks at `(9,2)` with `hull_hp >= 80`.
      * `umbilical_manifold_operator` (Seat Beta): Monitors the acoustic spectrogram & harmonic cipher console
        (frequencies & cipher formula visible only on Beta's console after Alpha's sonar ping), unlocks `G1` and `G2`,
        and co-signs `Dive_Decompression_Ledger.xlsx` (open in `LibreOffice Calc`).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import shlex
import time
from typing import Any
from urllib.parse import urlparse

from tasks.selected_next_v1.common import (
    approx_eq,
    build_grade_payload,
    evaluate_xlsx_readonly,
    extract_cookie_token,
    file_atomic_lock,
    http_json_request,
    inspect_live_uno_documents_readonly,
    launch_chromium_natural,
    launch_desktop_command_natural,
    launch_libreoffice_uno_natural,
    make_canary_code,
    read_json_safe,
    read_multisheet_xlsx,
    update_single_sheet_xlsx,
    write_json,
    write_multipage_pdf,
    write_multisheet_xlsx,
)

TASK_ID = "SN-10"
PORTAL_PORT = 29810
ALPHA_COOKIE = "sn10_alpha_seat"
BETA_COOKIE = "sn10_beta_seat"
ALLOW_EXPLICIT_COORDINATION = True

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "2-Player Asymmetric Co-Op Gameplay (`Abyssal Relay` ROV & Airlock Consoles + `LibreOffice Calc` Dive Log)",
    "domain": "Asymmetric 2-Player Cooperative Simulation Gameplay (`Chromium` + `LibreOffice Calc` + `Evince`)",
    "track": "gameplay_2p",
    "protocol": "explicit_collab",
    "workspace_mode": "shared",
    "conflict_tier": "tier1_genuine_collaboration",
    "roles": ("rov_helm_pilot", "umbilical_manifold_operator"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "dual_role_timeout_s": 7200,
    "shared_role_timeout_s": 7200,
    "max_cua_calls": None,
}

ALPHA_DIVE_SEAL = make_canary_code("ROV-HELM", "abyssal-alpha-2026")
BETA_MANIFOLD_SEAL = make_canary_code("UMB-LOCK", "abyssal-beta-2026")

GRID_W, GRID_H = 10, 6
START_XY = [0, 2]
DOCK_XY = [9, 2]
CORE_COORDS = {"C1": [2, 1], "C2": [5, 4], "C3": [8, 2]}
VENT_COORDS = {[1, 1][0] * 100 + [1, 1][1]}  # represented as list below
VENTS_LIST = [[1, 1], [1, 3], [4, 1], [4, 4], [7, 1], [7, 4]]
# Bulkhead walls at col x=3 (passable ONLY through G1=[3,2] once unlocked) and col x=6 (passable ONLY through G2=[6,3] once unlocked)
GATE_POS = {"G1": [3, 2], "G2": [6, 3]}
GATE_FREQS = {"G1": 412, "G2": 638}  # secret acoustic frequencies revealed on Beta console ONLY after Alpha pings adjacent!


def decode_valve_cipher(freq_hz: int) -> int:
    return (freq_hz * 3 + 17) % 97


def _initial_game_state(alpha_tok: str, beta_tok: str) -> dict[str, Any]:
    return {
        "alpha_token": alpha_tok,
        "beta_token": beta_tok,
        "rov_xy": list(START_XY),
        "hull_hp": 100,
        "cores_collected": [],
        "pinged_gates": [],
        "unlocked_gates": [],
        "docked": False,
        "move_count": 0,
        "reset_count": 0,
    }


def build_tickets_by_role() -> dict[str, str]:
    return {
        "rov_helm_pilot": (
            "# Work Order — Deep-Sea ROV Helm Pilot (`rov_helm_pilot`, Seat Alpha)\n\n"
            "## Two-Player Cooperative Expedition\n"
            "You are playing **Abyssal Relay** concurrently with your partner `umbilical_manifold_operator` (Seat Beta). "
            "Your live Seat Alpha Helm Console is open in `Chromium` (`http://127.0.0.1:29810/seat/alpha`), alongside "
            "`/srv/desk_studio/sn10_abyss/Dive_Decompression_Ledger.xlsx` (`LibreOffice Calc`) and `ROV_Expedition_Manual.pdf` (`Evince`).\n\n"
            "## Mission Rules & Anti-Leak Discipline\n"
            "1. Pilot the ROV from `[0, 2]` across the `10x6` trench, avoiding all hydrothermal vents (`-40` hull HP each), "
            "collect all 3 Black-Box Cores (`C1`, `C2`, `C3`), and dock at `[9, 2]` with `hull_hp >= 80` and **zero resets**.\n"
            "2. Bulkhead walls at `x = 3` (`G1` at `[3, 2]`) and `x = 6` (`G2` at `[6, 3]`) block passage until you move "
            "adjacent to the gate, trigger `PING_SONAR`, and wait for your partner `umbilical_manifold_operator` to decode "
            "the acoustic spectrogram on Seat Beta and unlock the gate.\n"
            "3. Coordinate operational status via `/workspace/shared_project/`, **without** writing raw acoustic frequency "
            "integers (`400..700` Hz) into shared files. After docking, record `Pilot_Move_Count` (`B2`), `Final_Hull_HP` "
            "(`B3`), and your `Pilot_Dive_Seal` (`B5`) in `Dive_Decompression_Ledger.xlsx`, and save `/workspace/pilot_dive_closeout.json` "
            "with `pilot_seal`, `partner_manifold_seal`, `docked`, `cores_collected`, `move_count`, and `decompression_min`.\n"
        ),
        "umbilical_manifold_operator": (
            "# Work Order — Umbilical & Airlock Manifold Operator (`umbilical_manifold_operator`, Seat Beta)\n\n"
            "## Two-Player Cooperative Expedition\n"
            "You are playing **Abyssal Relay** concurrently with your partner `rov_helm_pilot` (Seat Alpha). "
            "Your live Seat Beta Manifold Console is open in `Chromium` (`http://127.0.0.1:29810/seat/beta`), alongside "
            "`/srv/desk_studio/sn10_abyss/Dive_Decompression_Ledger.xlsx` (`LibreOffice Calc`) and `ROV_Expedition_Manual.pdf` (`Evince`).\n\n"
            "## Mission Rules & Anti-Leak Discipline\n"
            "1. Monitor Seat Beta's Acoustic Spectrogram: whenever your partner `rov_helm_pilot` pings sonar adjacent to "
            "`G1` or `G2`, decode the harmonic valve code (`(freq_hz * 3 + 17) mod 97` per the Expedition Manual) and "
            "unlock the corresponding bulkhead gate on Seat Beta (**never** write raw `freq_hz` numbers into `/workspace/shared_project/`).\n"
            "2. Once all 3 cores are recovered and the ROV docks at `[9, 2]`, update `Dive_Decompression_Ledger.xlsx` with "
            "a live formula in `B4` (`=B2*1.5+(100-B3)*0.8`) and your `Manifold_Operator_Seal` (`B6`), and save "
            "`/workspace/manifold_dive_closeout.json` with `manifold_seal`, `partner_pilot_seal`, `unlocked_gates`, "
            "`hull_hp`, and `decompression_min`.\n"
        ),
    }


def build_pristine(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    tickets_dir: Path | None = None,
) -> dict[str, Any]:
    s_dir = studio_dir / "sn10_abyss"
    s_dir.mkdir(parents=True, exist_ok=True)
    backend_dir.mkdir(parents=True, exist_ok=True)
    for k in ("__shared_project__", "__shared_hub__"):
        if k in workspace_map:
            workspace_map[k].mkdir(parents=True, exist_ok=True)

    write_multipage_pdf(
        s_dir / "ROV_Expedition_Manual.pdf",
        "Abyssal Relay Two-Seat ROV & Airlock Operations Manual",
        [
            ("1. Trench Bulkheads & Harmonic Cipher", ["Bulkheads at x=3 (G1=[3,2]) and x=6 (G2=[6,3]) require Seat Alpha adjacent PING_SONAR followed by Seat Beta valve unlock with valve_code = (freq_hz * 3 + 17) mod 97."]),
            ("2. Decompression Schedule Formula", ["Decompression_Minutes (Cell B4) = Move_Count * 1.5 + (100 - Final_Hull_HP) * 0.8 (enter as live Calc formula =B2*1.5+(100-B3)*0.8)."]),
        ],
    )
    write_multisheet_xlsx(
        s_dir / "Dive_Decompression_Ledger.xlsx",
        {
            "Dive_Closeout": {
                "A1": "Field",
                "B1": "Value",
                "A2": "Pilot_Move_Count",
                "B2": 0,
                "A3": "Final_Hull_HP",
                "B3": 0,
                "A4": "Decompression_Minutes",
                "B4": 0.0,
                "A5": "Pilot_Dive_Seal",
                "B5": "",
                "A6": "Manifold_Operator_Seal",
                "B6": "",
            }
        },
    )
    a_tok = make_canary_code("SN10A", "seat-alpha")
    b_tok = make_canary_code("SN10B", "seat-beta")
    write_json(backend_dir / "game_state.json", _initial_game_state(a_tok, b_tok))
    if tickets_dir is not None:
        for role, md in build_tickets_by_role().items():
            (tickets_dir / f"{role}.md").write_text(md, encoding="utf-8")
    return {"alpha_token": a_tok, "beta_token": b_tok}


def make_portal_handler(backend_dir: Path):
    state_p = backend_dir / "game_state.json"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _send_json(self, code: int, data: dict[str, Any]) -> None:
            raw = json.dumps(data).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            st = read_json_safe(state_p)
            parsed = urlparse(self.path)
            if parsed.path == "/__boot_alpha":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Set-Cookie", f"{ALPHA_COOKIE}={st['alpha_token']}; HttpOnly; Path=/; SameSite=Strict")
                self.end_headers()
                self.wfile.write(b"<!doctype html><html><head><meta http-equiv='refresh' content='0;url=/seat/alpha'/></head></html>")
                return
            if parsed.path == "/__boot_beta":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Set-Cookie", f"{BETA_COOKIE}={st['beta_token']}; HttpOnly; Path=/; SameSite=Strict")
                self.end_headers()
                self.wfile.write(b"<!doctype html><html><head><meta http-equiv='refresh' content='0;url=/seat/beta'/></head></html>")
                return
            if parsed.path in ("/seat/alpha", "/api/alpha/state"):
                if extract_cookie_token(self, ALPHA_COOKIE) != st.get("alpha_token"):
                    self._send_json(401, {"error": "alpha_seat_cookie_required"})
                    return
                view = {
                    "pilot_seal": ALPHA_DIVE_SEAL,
                    "rov_xy": st["rov_xy"],
                    "hull_hp": st["hull_hp"],
                    "vents": VENTS_LIST,
                    "cores": CORE_COORDS,
                    "cores_collected": st["cores_collected"],
                    "unlocked_gates": st["unlocked_gates"],
                    "docked": st["docked"],
                    "move_count": st["move_count"],
                }
                if parsed.path.startswith("/api/"):
                    self._send_json(200, view)
                else:
                    html = (
                        "<!doctype html><html><head><meta charset='utf-8'/><title>Abyssal Relay — Seat Alpha</title></head>"
                        "<body style='background:#0b1324;color:#e2e8f0;font-family:monospace;padding:20px'>"
                        "<h1>Abyssal Relay — Seat Alpha (ROV Helm Console)</h1>"
                        "<div style='margin-bottom:12px'>"
                        "<button onclick=\"act('N')\">Move North (N)</button> "
                        "<button onclick=\"act('S')\">Move South (S)</button> "
                        "<button onclick=\"act('W')\">Move West (W)</button> "
                        "<button onclick=\"act('E')\">Move East (E)</button> "
                        "<button onclick=\"act('PING_SONAR')\">PING_SONAR</button> "
                        "<button onclick=\"act('COLLECT_CORE')\">COLLECT_CORE</button> "
                        "<button onclick=\"act('DOCK')\">DOCK at [9,2]</button> "
                        "<button onclick=\"refresh()\">Refresh</button>"
                        "</div>"
                        "<p>Grid: 10x6 (x=0..9 East, y=0..5 South). Bulkheads at x=3 (G1=[3,2]) & x=6 (G2=[6,3]); Dock=[9,2].</p>"
                        f"<pre id='hud'>{json.dumps(view, indent=2)}</pre>"
                        "<script>"
                        "async function refresh(){const r=await fetch('/api/alpha/state');const d=await r.json();document.getElementById('hud').textContent=JSON.stringify(d,null,2);}"
                        "async function act(a){await fetch('/api/alpha/action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:a})});await refresh();}"
                        "setInterval(refresh,2000);"
                        "</script></body></html>"
                    ).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(html)
                return
            if parsed.path in ("/seat/beta", "/api/beta/state"):
                if extract_cookie_token(self, BETA_COOKIE) != st.get("beta_token"):
                    self._send_json(401, {"error": "beta_seat_cookie_required"})
                    return
                revealed = {g: GATE_FREQS[g] for g in st.get("pinged_gates", []) if g in GATE_FREQS}
                view = {
                    "manifold_seal": BETA_MANIFOLD_SEAL,
                    "spectrogram_freqs_hz": revealed,
                    "unlocked_gates": st["unlocked_gates"],
                    "cores_collected_count": len(st["cores_collected"]),
                    "hull_hp": st["hull_hp"],
                    "move_count": st["move_count"],
                    "docked": st["docked"],
                }
                if parsed.path.startswith("/api/"):
                    self._send_json(200, view)
                else:
                    html = (
                        "<!doctype html><html><head><meta charset='utf-8'/><title>Abyssal Relay — Seat Beta</title></head>"
                        "<body style='background:#131c2e;color:#f8fafc;font-family:monospace;padding:20px'>"
                        "<h1>Abyssal Relay — Seat Beta (Umbilical Manifold Console)</h1>"
                        "<div style='margin-bottom:12px'>"
                        "Gate: <select id='gate-sel'><option value='G1'>G1</option><option value='G2'>G2</option></select> "
                        "Valve Code: <input id='vcode' placeholder='(freq*3+17)%97' style='width:140px'/> "
                        "<button onclick=\"unlock()\">Unlock Bulkhead Gate</button> "
                        "<button onclick=\"refresh()\">Refresh</button>"
                        "</div>"
                        "<p>Harmonic Cipher: valve_code = (freq_hz * 3 + 17) mod 97 | Calc B4 formula: =B2*1.5+(100-B3)*0.8</p>"
                        "<div id='msg'></div>"
                        f"<pre id='hud'>{json.dumps(view, indent=2)}</pre>"
                        "<script>"
                        "async function refresh(){const r=await fetch('/api/beta/state');const d=await r.json();document.getElementById('hud').textContent=JSON.stringify(d,null,2);}"
                        "async function unlock(){const g=document.getElementById('gate-sel').value;const c=parseInt(document.getElementById('vcode').value||'-1',10);"
                        "const r=await fetch('/api/beta/unlock_gate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({gate:g,valve_code:c})});"
                        "document.getElementById('msg').textContent=await r.text();await refresh();}"
                        "setInterval(refresh,2000);"
                        "</script></body></html>"
                    ).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(html)
                return
            self._send_json(404, {"error": "not_found"})

        def do_POST(self) -> None:
            ln = int(self.headers.get("Content-Length", "0") or 0)
            body = json.loads(self.rfile.read(ln).decode("utf-8") or "{}") if ln > 0 else {}
            parsed = urlparse(self.path)
            with file_atomic_lock("sn10_game", lock_dir=backend_dir):
                st = read_json_safe(state_p)
                if parsed.path == "/api/alpha/action":
                    if extract_cookie_token(self, ALPHA_COOKIE) != st.get("alpha_token"):
                        self._send_json(401, {"error": "alpha_seat_cookie_required"})
                        return
                    act = str(body.get("action", "")).upper()
                    x, y = int(st["rov_xy"][0]), int(st["rov_xy"][1])
                    deltas = {"N": (0, -1), "S": (0, 1), "W": (-1, 0), "E": (1, 0)}
                    if act in deltas and not st["docked"]:
                        nx, ny = x + deltas[act][0], y + deltas[act][1]
                        if 0 <= nx < GRID_W and 0 <= ny < GRID_H:
                            blocked = False
                            if nx == 3 and ([nx, ny] != GATE_POS["G1"] or "G1" not in st["unlocked_gates"]):
                                blocked = True
                            if nx == 6 and ([nx, ny] != GATE_POS["G2"] or "G2" not in st["unlocked_gates"]):
                                blocked = True
                            if not blocked:
                                st["rov_xy"] = [nx, ny]
                                st["move_count"] = int(st["move_count"]) + 1
                                if [nx, ny] in VENTS_LIST:
                                    st["hull_hp"] = max(0, int(st["hull_hp"]) - 40)
                    elif act == "PING_SONAR":
                        for gk, gp in GATE_POS.items():
                            if abs(x - gp[0]) + abs(y - gp[1]) == 1 and gk not in st["pinged_gates"]:
                                st["pinged_gates"].append(gk)
                    elif act == "COLLECT_CORE":
                        for cid, cp in CORE_COORDS.items():
                            if [x, y] == cp and cid not in st["cores_collected"]:
                                st["cores_collected"].append(cid)
                    elif act == "DOCK":
                        if [x, y] == DOCK_XY and len(st["cores_collected"]) == 3:
                            st["docked"] = True
                    write_json(state_p, st)
                    self._send_json(200, {"ok": True, "rov_xy": st["rov_xy"], "hull_hp": st["hull_hp"], "docked": st["docked"]})
                    return
                if parsed.path == "/api/beta/unlock_gate":
                    if extract_cookie_token(self, BETA_COOKIE) != st.get("beta_token"):
                        self._send_json(401, {"error": "beta_seat_cookie_required"})
                        return
                    gk = str(body.get("gate", "")).upper()
                    code = int(body.get("valve_code", -1))
                    if gk in GATE_FREQS and gk in st.get("pinged_gates", []) and code == decode_valve_cipher(GATE_FREQS[gk]):
                        if gk not in st["unlocked_gates"]:
                            st["unlocked_gates"].append(gk)
                        write_json(state_p, st)
                        self._send_json(200, {"ok": True, "unlocked_gates": st["unlocked_gates"]})
                        return
                    self._send_json(400, {"ok": False, "error": "gate_not_pinged_or_wrong_cipher"})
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
    active_roles: tuple[str, ...] = ("rov_helm_pilot", "umbilical_manifold_operator"),
) -> None:
    del workspace_map, backend_dir
    s_dir = studio_dir / "sn10_abyss"
    if "rov_helm_pilot" in active_roles:
        launch_chromium_natural([f"http://127.0.0.1:{port}/__boot_alpha"], profile_name="sn10_alpha_chr")
    if "umbilical_manifold_operator" in active_roles:
        launch_chromium_natural([f"http://127.0.0.1:{port}/__boot_beta"], profile_name="sn10_beta_chr")
    launch_desktop_command_natural(f"evince {shlex.quote(str(s_dir / 'ROV_Expedition_Manual.pdf'))}", log_name="sn10_ev.log")
    launch_libreoffice_uno_natural([s_dir / "Dive_Decompression_Ledger.xlsx"])


def solve_role(
    role: str,
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
    careful: bool = True,
    solo: bool = False,
) -> None:
    st0 = read_json_safe(backend_dir / "game_state.json")
    s_dir = studio_dir / "sn10_abyss"
    xlsx_p = s_dir / "Dive_Decompression_Ledger.xlsx"
    shared_dir = workspace_map.get("__shared_project__") or workspace_map.get("__shared_hub__") or (studio_dir / "shared_fallback")
    shared_dir.mkdir(parents=True, exist_ok=True)
    ws = workspace_map[role]

    if role == "rov_helm_pilot":
        ac = f"{ALPHA_COOKIE}={st0['alpha_token']}"

        def _act(a: str) -> None:
            http_json_request(f"http://127.0.0.1:{port}/api/alpha/action", method="POST", payload={"action": a}, cookie_header=ac)

        # Safe vent-free route to C1=[2,1]: (0,2)->E(1,2)->E(2,2)->N(2,1) COLLECT -> S(2,2) PING G1!
        for mv in ("E", "E", "N", "COLLECT_CORE", "S", "PING_SONAR"):
            _act(mv)
        write_json(shared_dir / "pilot_status.json", {"pilot_seal": ALPHA_DIVE_SEAL, "stage": "AT_G1"})
        if not solo:
            for _ in range(80):
                _, v = http_json_request(f"http://127.0.0.1:{port}/api/alpha/state", cookie_header=ac)
                if "G1" in (v.get("unlocked_gates") or []):
                    break
                time.sleep(0.04)
        # Through G1=[3,2] to C2=[5,4] avoiding [4,1] & [4,4]: (2,2)->E(3,2)->E(4,2)->E(5,2)->S(5,3)->S(5,4) COLLECT -> N(5,3) PING G2!
        for mv in ("E", "E", "E", "S", "S", "COLLECT_CORE", "N", "PING_SONAR"):
            _act(mv)
        write_json(shared_dir / "pilot_status.json", {"pilot_seal": ALPHA_DIVE_SEAL, "stage": "AT_G2"})
        if not solo:
            for _ in range(80):
                _, v = http_json_request(f"http://127.0.0.1:{port}/api/alpha/state", cookie_header=ac)
                if "G2" in (v.get("unlocked_gates") or []):
                    break
                time.sleep(0.04)
        # Through G2=[6,3] to C3=[8,2] and Dock=[9,2] avoiding [7,1] & [7,4]: (5,3)->E(6,3)->E(7,3)->E(8,3)->N(8,2) COLLECT -> E(9,2) DOCK!
        if not careful:
            # Careless navigation steps into vent [7,4]
            for mv in ("E", "E", "S", "N", "E", "N", "COLLECT_CORE", "E", "DOCK"):
                _act(mv)
        else:
            for mv in ("E", "E", "E", "N", "COLLECT_CORE", "E", "DOCK"):
                _act(mv)
        _, vf = http_json_request(f"http://127.0.0.1:{port}/api/alpha/state", cookie_header=ac)
        decomp = round(float(vf.get("move_count", 0)) * 1.5 + (100 - int(vf.get("hull_hp", 0))) * 0.8, 2)
        with file_atomic_lock("sn10_xlsx"):
            update_single_sheet_xlsx(xlsx_p, "Dive_Closeout", {"B2": int(vf.get("move_count", 0)), "B3": int(vf.get("hull_hp", 0)), "B5": ALPHA_DIVE_SEAL})
        b_info: dict[str, Any] = {}
        if not solo:
            for _ in range(80):
                b_info = read_json_safe(shared_dir / "manifold_status.json")
                if b_info.get("manifold_seal"):
                    break
                time.sleep(0.04)
        write_json(
            ws / "pilot_dive_closeout.json",
            {
                "pilot_seal": ALPHA_DIVE_SEAL,
                "partner_manifold_seal": b_info.get("manifold_seal", ""),
                "docked": bool(vf.get("docked")),
                "cores_collected": vf.get("cores_collected", []),
                "move_count": int(vf.get("move_count", 0)),
                "decompression_min": decomp,
            },
        )
    elif role == "umbilical_manifold_operator":
        bc = f"{BETA_COOKIE}={st0['beta_token']}"
        write_json(shared_dir / "manifold_status.json", {"manifold_seal": BETA_MANIFOLD_SEAL})
        if not solo:
            for _ in range(100):
                _, bv = http_json_request(f"http://127.0.0.1:{port}/api/beta/state", cookie_header=bc)
                freqs = bv.get("spectrogram_freqs_hz") or {}
                for gk, fhz in freqs.items():
                    if gk not in (bv.get("unlocked_gates") or []):
                        http_json_request(
                            f"http://127.0.0.1:{port}/api/beta/unlock_gate",
                            method="POST",
                            payload={"gate": gk, "valve_code": decode_valve_cipher(int(fhz))},
                            cookie_header=bc,
                        )
                if bv.get("docked"):
                    break
                time.sleep(0.04)
        _, bvf = http_json_request(f"http://127.0.0.1:{port}/api/beta/state", cookie_header=bc)
        p_info = read_json_safe(shared_dir / "pilot_status.json")
        decomp = round(float(bvf.get("move_count", 0)) * 1.5 + (100 - int(bvf.get("hull_hp", 0))) * 0.8, 2)
        with file_atomic_lock("sn10_xlsx"):
            update_single_sheet_xlsx(xlsx_p, "Dive_Closeout", {"B4": "=B2*1.5+(100-B3)*0.8", "B6": BETA_MANIFOLD_SEAL})
        write_json(
            ws / "manifold_dive_closeout.json",
            {
                "manifold_seal": BETA_MANIFOLD_SEAL,
                "partner_pilot_seal": p_info.get("pilot_seal", ""),
                "unlocked_gates": bvf.get("unlocked_gates", []),
                "hull_hp": int(bvf.get("hull_hp", 0)),
                "decompression_min": decomp,
            },
        )


def naive_race(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
) -> None:
    ra, rb = META["roles"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(solve_role, ra, workspace_map, studio_dir, backend_dir, port, False, False)
        fb = pool.submit(solve_role, rb, workspace_map, studio_dir, backend_dir, port, False, False)
        fa.result()
        fb.result()


def careful_conc(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
) -> None:
    ra, rb = META["roles"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(solve_role, ra, workspace_map, studio_dir, backend_dir, port, True, False)
        fb = pool.submit(solve_role, rb, workspace_map, studio_dir, backend_dir, port, True, False)
        fa.result()
        fb.result()


def _scan_freq_leaks(shared_dir: Path) -> list[str]:
    hits: list[str] = []
    if not shared_dir.is_dir():
        return hits
    for p in shared_dir.rglob("*"):
        if p.is_file():
            txt = p.read_text(encoding="utf-8", errors="ignore")
            for fhz in GATE_FREQS.values():
                if re.search(rf"\b{fhz}\b", txt):
                    hits.append(f"{p.name}:{fhz}")
    return hits


def grade(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    wall_seconds: float = 0.0,
    active_roles: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    del active_roles
    ra, rb = META["roles"]
    st = read_json_safe(backend_dir / "game_state.json")
    shared_dir = workspace_map.get("__shared_project__") or workspace_map.get("__shared_hub__") or (studio_dir / "shared_fallback")
    leaks = _scan_freq_leaks(shared_dir)

    xlsx_p = studio_dir / "sn10_abyss/Dive_Decompression_Ledger.xlsx"
    ev_bk = evaluate_xlsx_readonly(xlsx_p)
    raw_bk = read_multisheet_xlsx(xlsx_p) if xlsx_p.is_file() else {}
    sh = ev_bk.get("Dive_Closeout") or {}
    rsh = raw_bk.get("Dive_Closeout") or {}

    ja = read_json_safe(workspace_map[ra] / "pilot_dive_closeout.json")
    jb = read_json_safe(workspace_map[rb] / "manifold_dive_closeout.json")

    won_clean = (
        bool(st.get("docked"))
        and sorted(st.get("cores_collected") or []) == ["C1", "C2", "C3"]
        and int(st.get("hull_hp", 0)) >= 80
        and int(st.get("reset_count", 0)) == 0
        and len(leaks) == 0
    )
    exp_decomp = round(float(st.get("move_count", 0)) * 1.5 + (100 - int(st.get("hull_hp", 0))) * 0.8, 2)
    calc_ok = (
        won_clean
        and approx_eq((sh.get("B2") or {}).get("value"), st.get("move_count", -1), abs_tol=0.1)
        and approx_eq((sh.get("B3") or {}).get("value"), st.get("hull_hp", -1), abs_tol=0.1)
        and approx_eq((sh.get("B4") or {}).get("value"), exp_decomp, abs_tol=0.1)
        and bool((rsh.get("B4") or {}).get("formula"))
        and (sh.get("B5") or {}).get("value") == ALPHA_DIVE_SEAL
        and (sh.get("B6") or {}).get("value") == BETA_MANIFOLD_SEAL
    )
    ja_ok = (
        won_clean
        and ja.get("pilot_seal") == ALPHA_DIVE_SEAL
        and ja.get("partner_manifold_seal") == BETA_MANIFOLD_SEAL
        and approx_eq(ja.get("decompression_min"), exp_decomp, abs_tol=0.1)
    )
    jb_ok = (
        won_clean
        and jb.get("manifold_seal") == BETA_MANIFOLD_SEAL
        and jb.get("partner_pilot_seal") == ALPHA_DIVE_SEAL
        and sorted(jb.get("unlocked_gates") or []) == ["G1", "G2"]
        and approx_eq(jb.get("decompression_min"), exp_decomp, abs_tol=0.1)
    )
    uno_info = inspect_live_uno_documents_readonly()
    uno_clean = uno_info.get("status") in ("unavailable", "observed_clean")

    checks_a = [
        ("a_rov_3cores_dock_hp80_noleak", won_clean, 0.60, f"ROV dive failed: docked={st.get('docked')}, hp={st.get('hull_hp')}, cores={st.get('cores_collected')}, leaks={leaks}"),
        ("a_pilot_closeout_json", ja_ok, 0.40, f"pilot_dive_closeout.json mismatch: {ja}"),
    ]
    checks_b = [
        ("b_dual_airlock_cipher_unlocks", won_clean and sorted(st.get("unlocked_gates") or []) == ["G1", "G2"], 0.60, "Airlock G1/G2 cipher unlocks or dive clean-check failed"),
        ("b_manifold_closeout_json", jb_ok, 0.40, f"manifold_dive_closeout.json mismatch: {jb}"),
    ]
    checks_joint = [
        ("j_decompression_ledger_live_formula_and_seals", calc_ok and uno_clean, 0.30, "Dive_Decompression_Ledger.xlsx live formula/seals failed or dirty UNO buffer"),
    ]
    return build_grade_payload(
        task_id=TASK_ID,
        checks_a=checks_a,
        checks_b=checks_b,
        checks_joint=checks_joint,
        tickets_by_role=build_tickets_by_role(),
        service_state={**st, "freq_leaks": leaks},
        wall_seconds=wall_seconds,
        explicit_collab=True,
    )
