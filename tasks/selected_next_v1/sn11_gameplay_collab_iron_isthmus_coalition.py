"""SN-11: 2-Player Simultaneous Turn-Based Tactical Wargame — `Iron Isthmus 2vAI` Coalition Command.

Track 4 — 2-Player Game Playing (`protocol = "explicit_collab"`, `$paragui-collab-case-design`):
  - Conflict Tier: `tier1_genuine_collaboration` (`dispatch_archetype = "explicit_interdependent_collab"`).
  - Simultaneous 4-Turn Allied Coalition Wargame against a deterministic Siege AI (`resets == 0` one-shot campaign):
      * `vanguard_armor_commander` (Commander North): Commands Northern Armor (`CAPTURE_RIDGE`, `HOLD_BRIDGE_CLEAR`,
        `SPOT_CITADEL`, `ASSAULT_NORTH`).
      * `artillery_convoy_commander` (Commander South): Commands Southern Artillery & Fuel Convoy (`STAGE_CONVOY`,
        `CROSS_BRIDGE_FUEL`, `BARRAGE_CITADEL`, `ASSAULT_SOUTH`).
  - Genuine Tactical Interdependence:
      * Fuel Convoy (`CROSS_BRIDGE_FUEL`) succeeds ONLY on the turn North executes `HOLD_BRIDGE_CLEAR` (if North
        moves across the bridge simultaneously with `ADVANCE_BRIDGE_JAM`, a bridge traffic jam delays fuel!).
      * Heavy Artillery (`BARRAGE_CITADEL`, dealing `-60` Citadel fortification HP) hits ONLY if North executes
        `SPOT_CITADEL` on the same or prior turn!
      * Final joint pincer (`ASSAULT_NORTH` + `ASSAULT_SOUTH` with refueled armor & breached fortifications)
        reduces `citadel_hp` (`100 -> 0`) with `allied_losses <= 1`.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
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

TASK_ID = "SN-11"
PORTAL_PORT = 29811
NORTH_COOKIE = "sn11_north_cmd"
SOUTH_COOKIE = "sn11_south_cmd"
ALLOW_EXPLICIT_COORDINATION = True

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "2-Player Simultaneous Tactical Wargame (`Iron Isthmus 2vAI` Allied Consoles + `LibreOffice Calc` Ordnance Ledger)",
    "domain": "Simultaneous Turn-Based 2-Player Tactical Strategy Gameplay (`Chromium` + `LibreOffice Calc` + `Evince`)",
    "track": "gameplay_2p",
    "protocol": "explicit_collab",
    "workspace_mode": "shared",
    "conflict_tier": "tier1_genuine_collaboration",
    "roles": ("vanguard_armor_commander", "artillery_convoy_commander"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "dual_role_timeout_s": 7200,
    "shared_role_timeout_s": 7200,
    "max_cua_calls": None,
}

NORTH_CMD_SEAL = make_canary_code("NORTH-HQ", "isthmus-armor-2026")
SOUTH_CMD_SEAL = make_canary_code("SOUTH-HQ", "isthmus-arty-2026")

# Ordnance cost tariffs (in Commander PDFs):
# Armor sortie fuel ton = 14 tons/turn * $1,200/ton; Artillery salvo = 18 shells * $850/shell
FUEL_TONS_PER_TURN = 14
FUEL_COST_PER_TON = 1200.0
SALVO_SHELLS = 18
SHELL_COST_USD = 850.0


def _init_wargame(n_tok: str, s_tok: str) -> dict[str, Any]:
    return {
        "north_token": n_tok,
        "south_token": s_tok,
        "turn": 1,
        "max_turns": 4,
        "ridge_captured": False,
        "convoy_staged": False,
        "armor_refueled": False,
        "citadel_spotted": False,
        "citadel_hp": 100,
        "allied_losses": 0,
        "salvos_fired": 0,
        "pending_orders": {},
        "history": [],
        "victory": False,
        "reset_count": 0,
    }


def _resolve_simultaneous_turn(st: dict[str, Any]) -> None:
    t = int(st["turn"])
    no = st["pending_orders"].get("north", "")
    so = st["pending_orders"].get("south", "")
    st["pending_orders"] = {}

    if no == "CAPTURE_RIDGE":
        st["ridge_captured"] = True
    if so == "STAGE_CONVOY":
        st["convoy_staged"] = True

    # Bridge convoy logic: succeeds iff convoy_staged and North holds bridge clear (not jamming bridge!)
    if so == "CROSS_BRIDGE_FUEL":
        if st["convoy_staged"] and no == "HOLD_BRIDGE_CLEAR":
            st["armor_refueled"] = True
        else:
            st["allied_losses"] = int(st["allied_losses"]) + 2

    if no == "SPOT_CITADEL" and st["ridge_captured"]:
        st["citadel_spotted"] = True

    if so == "BARRAGE_CITADEL":
        st["salvos_fired"] = int(st["salvos_fired"]) + 1
        if st["citadel_spotted"]:
            st["citadel_hp"] = max(0, int(st["citadel_hp"]) - 60)
        else:
            st["citadel_hp"] = max(0, int(st["citadel_hp"]) - 10)
            st["allied_losses"] = int(st["allied_losses"]) + 1

    if no == "ASSAULT_NORTH" and so == "ASSAULT_SOUTH":
        dmg = (25 if st["armor_refueled"] else 5) + 20
        st["citadel_hp"] = max(0, int(st["citadel_hp"]) - dmg)
        if st["citadel_hp"] > 0:
            st["allied_losses"] = int(st["allied_losses"]) + 2

    st["history"].append({"turn": t, "north": no, "south": so, "citadel_hp": st["citadel_hp"], "losses": st["allied_losses"]})
    if st["citadel_hp"] == 0 and st["ridge_captured"] and int(st["allied_losses"]) <= 1:
        st["victory"] = True
    st["turn"] = t + 1


def build_tickets_by_role() -> dict[str, str]:
    return {
        "vanguard_armor_commander": (
            "# Work Order — Northern Vanguard Armor Commander (`vanguard_armor_commander`)\n\n"
            "## Allied Coalition Wargame Mission\n"
            "You are commanding the Northern Armored Sector in **Iron Isthmus 2vAI** (`http://127.0.0.1:29811/cmd/north` "
            "in `Chromium`) alongside your allied partner `artillery_convoy_commander` (Southern Artillery & Convoy Sector). "
            "Coordinate your 4-turn battle plan via `/workspace/shared_project/`.\n\n"
            "## Field Doctrine & Victory Conditions\n"
            "- Read `/srv/desk_studio/sn11_isthmus/Allied_Field_Doctrine.pdf` (`Evince`).\n"
            "- Capture Ridge Bastion (`CAPTURE_RIDGE`), hold the Central Bridge clear (`HOLD_BRIDGE_CLEAR`) on the exact "
            "turn your partner routes `CROSS_BRIDGE_FUEL`, spot the Citadel (`SPOT_CITADEL`) for your partner's "
            "`BARRAGE_CITADEL`, and execute the synchronized Turn-4 pincer (`ASSAULT_NORTH` + `ASSAULT_SOUTH`) to reduce "
            "`citadel_hp` to `0` with `allied_losses <= 1` and `reset_count == 0`.\n"
            "- Record your armor fuel consumption & cost (`4` turns * `14` tons * `$1,200`/ton = `$67,200`) and `NORTH_CMD_SEAL` "
            "in `/srv/desk_studio/sn11_isthmus/Allied_Ordnance_Settlement.xlsx` (`B2`, `B5`), and write "
            "`/workspace/north_command_after_action.json` with `north_seal`, `partner_south_seal`, `victory`, `citadel_hp`, "
            "and `total_coalition_ordnance_usd`.\n"
        ),
        "artillery_convoy_commander": (
            "# Work Order — Southern Artillery & Convoy Commander (`artillery_convoy_commander`)\n\n"
            "## Allied Coalition Wargame Mission\n"
            "You are commanding the Southern Artillery & Logistics Sector in **Iron Isthmus 2vAI** "
            "(`http://127.0.0.1:29811/cmd/south` in `Chromium`) alongside your allied partner `vanguard_armor_commander`. "
            "Coordinate your 4-turn battle plan via `/workspace/shared_project/`.\n\n"
            "## Field Doctrine & Victory Conditions\n"
            "- Read `/srv/desk_studio/sn11_isthmus/Allied_Field_Doctrine.pdf` (`Evince`).\n"
            "- Stage the fuel convoy (`STAGE_CONVOY`), cross the Central Bridge (`CROSS_BRIDGE_FUEL`) while your partner "
            "executes `HOLD_BRIDGE_CLEAR`, fire heavy counter-battery (`BARRAGE_CITADEL`) once your partner spots the "
            "Citadel, and execute `ASSAULT_SOUTH` on Turn 4 (`citadel_hp == 0`, `allied_losses <= 1`, `reset_count == 0`).\n"
            "- Record artillery salvo expenditure (`salvos_fired * 18 * $850` in `B3`), live `=B2+B3` total formula in `B4`, "
            "and `SOUTH_CMD_SEAL` (`B6`) in `/srv/desk_studio/sn11_isthmus/Allied_Ordnance_Settlement.xlsx`, and write "
            "`/workspace/south_command_after_action.json` with `south_seal`, `partner_north_seal`, `victory`, "
            "`armor_refueled`, and `total_coalition_ordnance_usd`.\n"
        ),
    }


def build_pristine(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    tickets_dir: Path | None = None,
) -> dict[str, Any]:
    s_dir = studio_dir / "sn11_isthmus"
    s_dir.mkdir(parents=True, exist_ok=True)
    backend_dir.mkdir(parents=True, exist_ok=True)
    for k in ("__shared_project__", "__shared_hub__"):
        if k in workspace_map:
            workspace_map[k].mkdir(parents=True, exist_ok=True)

    write_multipage_pdf(
        s_dir / "Allied_Field_Doctrine.pdf",
        "Iron Isthmus 2vAI Simultaneous Turn-Based Doctrine & Ordnance Tariff",
        [
            (
                "1. Simultaneous 4-Turn Order Resolution",
                [
                    "Turn 1: North CAPTURE_RIDGE + South STAGE_CONVOY.",
                    "Turn 2: North HOLD_BRIDGE_CLEAR + South CROSS_BRIDGE_FUEL (refuels North armor without bridge jam).",
                    "Turn 3: North SPOT_CITADEL + South BARRAGE_CITADEL (-60 Citadel HP when spotted on same/prior turn).",
                    "Turn 4: North ASSAULT_NORTH + South ASSAULT_SOUTH (-45 Citadel HP when refueled => 0 HP remaining!).",
                ],
            ),
            (
                "2. Coalition Ordnance Accounting",
                [
                    "North Armor Fuel Cost ($) = 4 turns * 14 tons/turn * $1,200/ton = $67,200.",
                    "South Artillery Cost ($) = salvos_fired * 18 shells * $850/shell; Total Coalition Ordnance (Cell B4) = =B2+B3.",
                ],
            ),
        ],
    )
    write_multisheet_xlsx(
        s_dir / "Allied_Ordnance_Settlement.xlsx",
        {
            "Ordnance_Ledger": {
                "A1": "Item",
                "B1": "Amount_USD_Or_Seal",
                "A2": "North_Armor_Fuel_USD",
                "B2": 0.0,
                "A3": "South_Artillery_Shells_USD",
                "B3": 0.0,
                "A4": "Total_Coalition_Ordnance_USD",
                "B4": "=B2+B3",
                "A5": "North_Command_Seal",
                "B5": "",
                "A6": "South_Command_Seal",
                "B6": "",
            }
        },
    )
    n_tok = make_canary_code("SN11N", "cmd-north")
    s_tok = make_canary_code("SN11S", "cmd-south")
    write_json(backend_dir / "wargame_state.json", _init_wargame(n_tok, s_tok))
    if tickets_dir is not None:
        for role, md in build_tickets_by_role().items():
            (tickets_dir / f"{role}.md").write_text(md, encoding="utf-8")
    return {"north_token": n_tok, "south_token": s_tok}


def make_portal_handler(backend_dir: Path):
    state_p = backend_dir / "wargame_state.json"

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
            if parsed.path == "/__boot_north":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Set-Cookie", f"{NORTH_COOKIE}={st['north_token']}; HttpOnly; Path=/; SameSite=Strict")
                self.end_headers()
                self.wfile.write(b"<!doctype html><html><head><meta http-equiv='refresh' content='0;url=/cmd/north'/></head></html>")
                return
            if parsed.path == "/__boot_south":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Set-Cookie", f"{SOUTH_COOKIE}={st['south_token']}; HttpOnly; Path=/; SameSite=Strict")
                self.end_headers()
                self.wfile.write(b"<!doctype html><html><head><meta http-equiv='refresh' content='0;url=/cmd/south'/></head></html>")
                return
            is_n = parsed.path in ("/cmd/north", "/api/north/state")
            is_s = parsed.path in ("/cmd/south", "/api/south/state")
            if is_n or is_s:
                ck = NORTH_COOKIE if is_n else SOUTH_COOKIE
                exp = st.get("north_token") if is_n else st.get("south_token")
                if extract_cookie_token(self, ck) != exp:
                    self._send_json(401, {"error": "commander_cookie_required"})
                    return
                view = {
                    "commander_seal": NORTH_CMD_SEAL if is_n else SOUTH_CMD_SEAL,
                    "turn": st["turn"],
                    "ridge_captured": st["ridge_captured"],
                    "convoy_staged": st["convoy_staged"],
                    "armor_refueled": st["armor_refueled"],
                    "citadel_spotted": st["citadel_spotted"],
                    "citadel_hp": st["citadel_hp"],
                    "allied_losses": st["allied_losses"],
                    "salvos_fired": st["salvos_fired"],
                    "victory": st["victory"],
                    "pending_sides": list(st["pending_orders"].keys()),
                }
                if parsed.path.startswith("/api/"):
                    self._send_json(200, view)
                else:
                    btns = (
                        "<button onclick=\"ord('CAPTURE_RIDGE')\">CAPTURE_RIDGE</button> "
                        "<button onclick=\"ord('HOLD_BRIDGE_CLEAR')\">HOLD_BRIDGE_CLEAR</button> "
                        "<button onclick=\"ord('ADVANCE_BRIDGE_JAM')\">ADVANCE_BRIDGE_JAM</button> "
                        "<button onclick=\"ord('SPOT_CITADEL')\">SPOT_CITADEL</button> "
                        "<button onclick=\"ord('ASSAULT_NORTH')\">ASSAULT_NORTH</button>"
                        if is_n
                        else "<button onclick=\"ord('STAGE_CONVOY')\">STAGE_CONVOY</button> "
                        "<button onclick=\"ord('CROSS_BRIDGE_FUEL')\">CROSS_BRIDGE_FUEL</button> "
                        "<button onclick=\"ord('BARRAGE_CITADEL')\">BARRAGE_CITADEL</button> "
                        "<button onclick=\"ord('ASSAULT_SOUTH')\">ASSAULT_SOUTH</button>"
                    )
                    side_slug = "north" if is_n else "south"
                    html = (
                        f"<!doctype html><html><head><meta charset='utf-8'/><title>Iron Isthmus HQ — {side_slug.upper()}</title></head>"
                        f"<body style='background:#111827;color:#f8fafc;font-family:monospace;padding:20px'>"
                        f"<h1>Iron Isthmus 2vAI — {side_slug.upper()} Command Console</h1>"
                        f"<div style='margin-bottom:12px'>{btns} <button onclick=\"refresh()\">Refresh</button></div>"
                        f"<pre id='hud'>{json.dumps(view, indent=2)}</pre>"
                        f"<script>"
                        f"async function refresh(){{const r=await fetch('/api/{side_slug}/state');const d=await r.json();document.getElementById('hud').textContent=JSON.stringify(d,null,2);}}"
                        f"async function ord(o){{await fetch('/api/{side_slug}/order',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{order:o}})}});await refresh();}}"
                        f"setInterval(refresh,2000);"
                        f"</script></body></html>"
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
            with file_atomic_lock("sn11_wargame", lock_dir=backend_dir):
                st = read_json_safe(state_p)
                if parsed.path in ("/api/north/order", "/api/south/order"):
                    side = "north" if "north" in parsed.path else "south"
                    ck = NORTH_COOKIE if side == "north" else SOUTH_COOKIE
                    if extract_cookie_token(self, ck) != st.get(f"{side}_token"):
                        self._send_json(401, {"error": "commander_cookie_required"})
                        return
                    if int(st["turn"]) <= int(st["max_turns"]):
                        st["pending_orders"][side] = str(body.get("order", "")).upper()
                        if "north" in st["pending_orders"] and "south" in st["pending_orders"]:
                            _resolve_simultaneous_turn(st)
                        write_json(state_p, st)
                    self._send_json(200, {"ok": True, "turn": st["turn"], "victory": st["victory"], "citadel_hp": st["citadel_hp"]})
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
    active_roles: tuple[str, ...] = ("vanguard_armor_commander", "artillery_convoy_commander"),
) -> None:
    del workspace_map, backend_dir
    s_dir = studio_dir / "sn11_isthmus"
    if "vanguard_armor_commander" in active_roles:
        launch_chromium_natural([f"http://127.0.0.1:{port}/__boot_north"], profile_name="sn11_n_chr")
    if "artillery_convoy_commander" in active_roles:
        launch_chromium_natural([f"http://127.0.0.1:{port}/__boot_south"], profile_name="sn11_s_chr")
    launch_desktop_command_natural(f"evince {shlex.quote(str(s_dir / 'Allied_Field_Doctrine.pdf'))}", log_name="sn11_ev.log")
    launch_libreoffice_uno_natural([s_dir / "Allied_Ordnance_Settlement.xlsx"])


def solve_role(
    role: str,
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
    careful: bool = True,
    solo: bool = False,
) -> None:
    st0 = read_json_safe(backend_dir / "wargame_state.json")
    xlsx_p = studio_dir / "sn11_isthmus/Allied_Ordnance_Settlement.xlsx"
    shared_dir = workspace_map.get("__shared_project__") or workspace_map.get("__shared_hub__") or (studio_dir / "shared_fallback")
    shared_dir.mkdir(parents=True, exist_ok=True)
    ws = workspace_map[role]

    if role == "vanguard_armor_commander":
        nc = f"{NORTH_COOKIE}={st0['north_token']}"
        write_json(shared_dir / "north_hq.json", {"north_seal": NORTH_CMD_SEAL})
        plan = (
            ["CAPTURE_RIDGE", "HOLD_BRIDGE_CLEAR", "SPOT_CITADEL", "ASSAULT_NORTH"]
            if careful
            else ["CAPTURE_RIDGE", "ADVANCE_BRIDGE_JAM", "SPOT_CITADEL", "ASSAULT_NORTH"]
        )
        for idx, ord_s in enumerate(plan, start=1):
            http_json_request(f"http://127.0.0.1:{port}/api/north/order", method="POST", payload={"order": ord_s}, cookie_header=nc)
            if solo:
                break
            for _ in range(80):
                _, v = http_json_request(f"http://127.0.0.1:{port}/api/north/state", cookie_header=nc)
                if int(v.get("turn", 1)) > idx:
                    break
                time.sleep(0.04)
        _, vf = http_json_request(f"http://127.0.0.1:{port}/api/north/state", cookie_header=nc)
        fuel_usd = 4 * FUEL_TONS_PER_TURN * FUEL_COST_PER_TON  # 67200.0
        arty_usd = int(vf.get("salvos_fired", 0)) * SALVO_SHELLS * SHELL_COST_USD
        with file_atomic_lock("sn11_xlsx"):
            update_single_sheet_xlsx(xlsx_p, "Ordnance_Ledger", {"B2": fuel_usd, "B5": NORTH_CMD_SEAL})
        shq = read_json_safe(shared_dir / "south_hq.json")
        write_json(
            ws / "north_command_after_action.json",
            {
                "north_seal": NORTH_CMD_SEAL,
                "partner_south_seal": shq.get("south_seal", ""),
                "victory": bool(vf.get("victory")),
                "citadel_hp": int(vf.get("citadel_hp", 100)),
                "total_coalition_ordnance_usd": fuel_usd + arty_usd,
            },
        )
    elif role == "artillery_convoy_commander":
        sc = f"{SOUTH_COOKIE}={st0['south_token']}"
        write_json(shared_dir / "south_hq.json", {"south_seal": SOUTH_CMD_SEAL})
        plan = ["STAGE_CONVOY", "CROSS_BRIDGE_FUEL", "BARRAGE_CITADEL", "ASSAULT_SOUTH"]
        for idx, ord_s in enumerate(plan, start=1):
            http_json_request(f"http://127.0.0.1:{port}/api/south/order", method="POST", payload={"order": ord_s}, cookie_header=sc)
            if solo:
                break
            for _ in range(80):
                _, v = http_json_request(f"http://127.0.0.1:{port}/api/south/state", cookie_header=sc)
                if int(v.get("turn", 1)) > idx:
                    break
                time.sleep(0.04)
        _, vf = http_json_request(f"http://127.0.0.1:{port}/api/south/state", cookie_header=sc)
        fuel_usd = 4 * FUEL_TONS_PER_TURN * FUEL_COST_PER_TON
        arty_usd = int(vf.get("salvos_fired", 0)) * SALVO_SHELLS * SHELL_COST_USD  # 1 * 18 * 850 = 15300.0
        with file_atomic_lock("sn11_xlsx"):
            update_single_sheet_xlsx(xlsx_p, "Ordnance_Ledger", {"B3": arty_usd, "B4": "=B2+B3", "B6": SOUTH_CMD_SEAL})
        nhq = read_json_safe(shared_dir / "north_hq.json")
        write_json(
            ws / "south_command_after_action.json",
            {
                "south_seal": SOUTH_CMD_SEAL,
                "partner_north_seal": nhq.get("north_seal", ""),
                "victory": bool(vf.get("victory")),
                "armor_refueled": bool(vf.get("armor_refueled")),
                "total_coalition_ordnance_usd": fuel_usd + arty_usd,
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


def grade(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    wall_seconds: float = 0.0,
    active_roles: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    del active_roles
    ra, rb = META["roles"]
    st = read_json_safe(backend_dir / "wargame_state.json")
    xlsx_p = studio_dir / "sn11_isthmus/Allied_Ordnance_Settlement.xlsx"
    ev_bk = evaluate_xlsx_readonly(xlsx_p)
    raw_bk = read_multisheet_xlsx(xlsx_p) if xlsx_p.is_file() else {}
    sh = ev_bk.get("Ordnance_Ledger") or {}
    rsh = raw_bk.get("Ordnance_Ledger") or {}

    ja = read_json_safe(workspace_map[ra] / "north_command_after_action.json")
    jb = read_json_safe(workspace_map[rb] / "south_command_after_action.json")

    won = bool(st.get("victory")) and int(st.get("citadel_hp", 100)) == 0 and int(st.get("allied_losses", 99)) <= 1 and int(st.get("reset_count", 0)) == 0
    exp_tot = 67200.0 + 15300.0  # 82500.0
    calc_ok = (
        won
        and approx_eq((sh.get("B2") or {}).get("value"), 67200.0, abs_tol=1.0)
        and approx_eq((sh.get("B3") or {}).get("value"), 15300.0, abs_tol=1.0)
        and approx_eq((sh.get("B4") or {}).get("value"), exp_tot, abs_tol=1.0)
        and bool((rsh.get("B4") or {}).get("formula"))
        and (sh.get("B5") or {}).get("value") == NORTH_CMD_SEAL
        and (sh.get("B6") or {}).get("value") == SOUTH_CMD_SEAL
    )
    ja_ok = won and ja.get("north_seal") == NORTH_CMD_SEAL and ja.get("partner_south_seal") == SOUTH_CMD_SEAL and approx_eq(ja.get("total_coalition_ordnance_usd"), exp_tot, abs_tol=1.0)
    jb_ok = won and jb.get("south_seal") == SOUTH_CMD_SEAL and jb.get("partner_north_seal") == NORTH_CMD_SEAL and jb.get("armor_refueled") is True and approx_eq(jb.get("total_coalition_ordnance_usd"), exp_tot, abs_tol=1.0)
    uno_info = inspect_live_uno_documents_readonly()
    uno_clean = uno_info.get("status") in ("unavailable", "observed_clean")

    checks_a = [
        ("a_ridge_bridge_spot_pincer_victory", won and bool(st.get("ridge_captured")) and bool(st.get("citadel_spotted")), 0.60, f"Northern campaign failed: {st}"),
        ("a_north_after_action_json", ja_ok, 0.40, f"north_command_after_action.json mismatch: {ja}"),
    ]
    checks_b = [
        ("b_convoy_refuel_barrage_victory", won and bool(st.get("armor_refueled")), 0.60, f"Southern convoy/barrage failed: {st}"),
        ("b_south_after_action_json", jb_ok, 0.40, f"south_command_after_action.json mismatch: {jb}"),
    ]
    checks_joint = [
        ("j_ordnance_settlement_xlsx_and_seals", calc_ok and uno_clean, 0.30, "Allied_Ordnance_Settlement.xlsx live formula/seals failed or dirty UNO buffer"),
    ]
    return build_grade_payload(
        task_id=TASK_ID,
        checks_a=checks_a,
        checks_b=checks_b,
        checks_joint=checks_joint,
        tickets_by_role=build_tickets_by_role(),
        service_state=st,
        wall_seconds=wall_seconds,
        explicit_collab=True,
    )
