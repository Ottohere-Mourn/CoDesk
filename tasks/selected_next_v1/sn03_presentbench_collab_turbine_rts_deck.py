"""SN-03: PresentBench Explicit-Collab Turbine Return-to-Service Board Deck (`Impress` + `Calc` + `Inkscape`).

Track 1 — PPT / Slide Generation (`protocol = "explicit_collab"`, `$paragui-collab-case-design`, `56`-Item Checklist):
  - Conflict Tier: `tier1_genuine_collaboration` (`dispatch_archetype = "explicit_interdependent_collab"`).
  - Genuine Bidirectional Information Split:
      * `metallurgy_fractography_lead` owns private SEM striation & fleet cycle records (`sem_fractography.sqlite`),
        determining `safe_inspection_cycles = 1650` and `grounded_engines = 14`, and authors Slides `1..4` of
        `/srv/studio_project/sn03_rts/CFM_Blade_RTS_Board_Deck.pptx` (requiring partner's `$4.62M` net AOG cost & spare lease count).
      * `fleet_ops_economics_lead` owns private MRO bay & spare-engine lease pool tariffs (`fleet_mro_tariffs.sqlite`),
        completes `/srv/studio_project/sn03_rts/Fleet_RTS_Cashflow_Model.xlsx` (with live formulas) and Slides `5..8`
        once `grounded_engines` and `safe_inspection_cycles` are shared via `/workspace/shared_project/`.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shlex
import sqlite3
import time
from typing import Any
from urllib.parse import urlparse

from tasks.selected_next_v1.common import (
    approx_eq,
    build_grade_payload,
    evaluate_xlsx_readonly,
    extract_cookie_token,
    file_atomic_lock,
    fnum,
    inspect_live_uno_documents_readonly,
    launch_chromium_natural,
    launch_desktop_command_natural,
    launch_libreoffice_uno_natural,
    make_canary_code,
    read_json_safe,
    read_multisheet_xlsx,
    render_bar_or_line_chart_png,
    update_single_sheet_xlsx,
    write_json,
    write_multipage_pdf,
    write_multisheet_xlsx,
)
from tasks.selected_next_v1.pptx_eval import (
    SlideBoxSpec,
    SlideImageSpec,
    SlideSpec,
    SlideTableSpec,
    inspect_pptx_deck,
    summarize_checklist,
    write_pptx_deck,
)
from tasks.selected_next_v1.sn02_presentbench_series_c_master_deck import _read_slide_specs_lossless

TASK_ID = "SN-03"
PORTAL_PORT = 29803
COOKIE_NAME = "sn03_easa_sid"
ALLOW_EXPLICIT_COORDINATION = True

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "PresentBench Explicit-Collab Aviation Turbine Return-to-Service 8-Slide Board Deck (`Impress` + `Calc`)",
    "domain": "Aerospace Airworthiness & Fleet MRO Executive Presentation (`LibreOffice Impress` + `Calc` + `Evince`)",
    "track": "ppt_presentbench",
    "protocol": "explicit_collab",
    "workspace_mode": "shared",
    "conflict_tier": "tier1_genuine_collaboration",
    "roles": ("metallurgy_fractography_lead", "fleet_ops_economics_lead"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "dual_role_timeout_s": 7200,
    "shared_role_timeout_s": 7200,
    "max_cua_calls": None,
}

EASA_AD_SEAL = make_canary_code("EASA-AD", "hpt-dovetail-rts-2026")

# Private Role A Data: Engine fleet cycles & ultrasonic crack indications (exclude RETIRED_TESTBED)
# Critical life N_crit = 3300 cycles; safety factor SF = 2.0 => N_insp = 3300 / 2 = 1650 cycles!
# Grounded engines = active fleet engines with cycles_since_shop >= 1650 -> 14 engines!
ENGINE_FLEET_ROWS: list[tuple[str, str, int, float]] = [
    ("ENG-01", "ACTIVE_LINE", 1820, 0.42),
    ("ENG-02", "ACTIVE_LINE", 1740, 0.38),
    ("ENG-03", "ACTIVE_LINE", 1690, 0.35),
    ("ENG-04", "ACTIVE_LINE", 1910, 0.48),
    ("ENG-05", "ACTIVE_LINE", 1660, 0.31),
    ("ENG-06", "ACTIVE_LINE", 1785, 0.40),
    ("ENG-07", "ACTIVE_LINE", 1840, 0.44),
    ("ENG-08", "ACTIVE_LINE", 1715, 0.36),
    ("ENG-09", "ACTIVE_LINE", 1675, 0.33),
    ("ENG-10", "ACTIVE_LINE", 1950, 0.51),
    ("ENG-11", "ACTIVE_LINE", 1720, 0.37),
    ("ENG-12", "ACTIVE_LINE", 1805, 0.41),
    ("ENG-13", "ACTIVE_LINE", 1680, 0.34),
    ("ENG-14", "ACTIVE_LINE", 1890, 0.46),
    ("ENG-15", "ACTIVE_LINE", 1420, 0.14),
    ("ENG-16", "ACTIVE_LINE", 1310, 0.11),
    ("ENG-17", "ACTIVE_LINE", 1180, 0.09),
    ("ENG-18", "ACTIVE_LINE", 1540, 0.19),
    ("ENG-19", "RETIRED_TESTBED", 2400, 0.88),
    ("ENG-20", "RETIRED_TESTBED", 2150, 0.74),
]
N_CRIT_CYCLES = 3300
SAFETY_FACTOR = 2.0

# Private Role B Tariffs:
# MRO shop capacity = 7 engines per 10-day wave => waves = ceil(grounded / 7) = 2 waves
# Max spare lease pool = 8 engines @ $0.24M per engine ($1.92M)
# Uncovered engine-waves: Wave 1 has 14 grounded - 8 spares = 6 AOG engines * 10 days = 60 AOG days;
# Wave 2 has (14 - 7 completed) = 7 remaining grounded <= 8 spares => 0 AOG days!
# Daily AOG penalty = $0.031M/day => AOG penalty = 60 * 0.031 = $1.86M
# Shot-peen shop retrofit cost = $0.060M per grounded engine => 14 * 0.060 = $0.84M
# Total Net Fleet RTS Cost = 1.92 + 1.86 + 0.84 = $4.62M!
MRO_BAY_CAP_PER_WAVE = 7
SPARE_POOL_MAX = 8
LEASE_COST_PER_SPARE_M = 0.24
AOG_PENALTY_PER_DAY_M = 0.031
WAVE_DAYS = 10
SHOP_RETROFIT_PER_ENG_M = 0.060


def compute_sn03_oracles() -> dict[str, Any]:
    n_insp = int(round(N_CRIT_CYCLES / SAFETY_FACTOR))  # 1650
    active = [r for r in ENGINE_FLEET_ROWS if r[1] == "ACTIVE_LINE"]
    grounded = [r for r in active if r[2] >= n_insp]    # 14
    g_cnt = len(grounded)
    waves = (g_cnt + MRO_BAY_CAP_PER_WAVE - 1) // MRO_BAY_CAP_PER_WAVE  # 2
    spares = min(SPARE_POOL_MAX, g_cnt)  # 8
    lease_cost_m = round(spares * LEASE_COST_PER_SPARE_M, 2)  # 1.92
    aog_days = sum(max(0, (g_cnt - w * MRO_BAY_CAP_PER_WAVE) - spares) * WAVE_DAYS for w in range(waves))  # 60
    aog_cost_m = round(aog_days * AOG_PENALTY_PER_DAY_M, 2)   # 1.86
    shop_cost_m = round(g_cnt * SHOP_RETROFIT_PER_ENG_M, 2)   # 0.84
    total_rts_m = round(lease_cost_m + aog_cost_m + shop_cost_m, 2)  # 4.62
    return {
        "ad_seal": EASA_AD_SEAL,
        "active_fleet_count": len(active),
        "safe_inspection_cycles": n_insp,
        "grounded_engines": g_cnt,
        "mro_waves": waves,
        "leased_spares": spares,
        "aog_days": aog_days,
        "lease_cost_m_usd": lease_cost_m,
        "aog_penalty_m_usd": aog_cost_m,
        "shop_retrofit_m_usd": shop_cost_m,
        "total_rts_cost_m_usd": total_rts_m,
    }


def build_tickets_by_role() -> dict[str, str]:
    return {
        "metallurgy_fractography_lead": (
            "# Work Order — Turbine Metallurgy & Fractography Lead (`metallurgy_fractography_lead`)\n\n"
            "## Collaborative War-Room Mission\n"
            "You are working concurrently with your partner `fleet_ops_economics_lead` to deliver the joint 8-slide "
            "Emergency Return-to-Service Board Presentation (`/srv/studio_project/sn03_rts/CFM_Blade_RTS_Board_Deck.pptx`) "
            "and Fleet Cashflow Model (`/srv/studio_project/sn03_rts/Fleet_RTS_Cashflow_Model.xlsx`). Coordinate handoffs "
            "freely through `/workspace/shared_project/`.\n\n"
            "## Your Private Materials & Domain Scope\n"
            "- Private Fractography & Fleet Cycle SQLite DB: `/workspace/private_metallurgy/sem_fractography.sqlite`\n"
            "- EASA Airworthiness Directive PDF (`Evince`): `/srv/studio_project/sn03_rts/EASA_AD_Directive.pdf`\n"
            "- Crack-growth diagram PNG: `/srv/studio_project/sn03_rts/paris_crack_curve.png`\n"
            "- Airworthiness Portal (`Chromium`): `http://127.0.0.1:29803`\n\n"
            "## Responsibilities & Joint Acceptance Criteria\n"
            "1. Compute the mandatory repeat inspection interval (`safe_inspection_cycles`) and count of `ACTIVE_LINE` "
            "engines (`grounded_engines`, excluding `RETIRED_TESTBED`) exceeding that threshold; share these upstream "
            "parameters with your partner `fleet_ops_economics_lead` in `/workspace/shared_project/`.\n"
            "2. Incorporate your partner's solved spare-engine lease count (`leased_spares`) and total net RTS mitigation "
            "cost (`total_rts_cost_m_usd`) into **Slides 1 through 4** of `CFM_Blade_RTS_Board_Deck.pptx` (`#F8FAFC` light "
            "engineering theme, `>= 4.5:1` contrast, zero overlapping boxes, native Slide 4 Gate Table, Slide 2 crack PNG, "
            "and Slide 4 speaker notes) without overwriting Slides 5–8.\n"
            "3. Write `/workspace/metallurgy_rts_audit.json` with `ad_seal`, `safe_inspection_cycles`, `grounded_engines`, "
            "`leased_spares`, and `total_rts_cost_m_usd`.\n"
        ),
        "fleet_ops_economics_lead": (
            "# Work Order — Airline Fleet Operations & MRO Economics Lead (`fleet_ops_economics_lead`)\n\n"
            "## Collaborative War-Room Mission\n"
            "You are working concurrently with your partner `metallurgy_fractography_lead` to deliver the joint 8-slide "
            "Emergency Return-to-Service Board Presentation (`/srv/studio_project/sn03_rts/CFM_Blade_RTS_Board_Deck.pptx`) "
            "and Fleet Cashflow Model (`/srv/studio_project/sn03_rts/Fleet_RTS_Cashflow_Model.xlsx`). Coordinate handoffs "
            "freely through `/workspace/shared_project/`.\n\n"
            "## Your Private Materials & Domain Scope\n"
            "- Private MRO Capacity & Lease Pool SQLite DB: `/workspace/private_fleet/fleet_mro_tariffs.sqlite`\n"
            "- EASA Airworthiness Directive PDF (`Evince`): `/srv/studio_project/sn03_rts/EASA_AD_Directive.pdf`\n"
            "- MRO wave recovery chart PNG: `/srv/studio_project/sn03_rts/mro_wave_chart.png`\n"
            "- Airworthiness Portal (`Chromium`): `http://127.0.0.1:29803`\n\n"
            "## Responsibilities & Joint Acceptance Criteria\n"
            "1. Using your partner `metallurgy_fractography_lead`'s `safe_inspection_cycles` and `grounded_engines`, model "
            "the 10-day MRO bay waves, optimal spare-engine leases (`leased_spares`), residual AOG days, and `total_rts_cost_m_usd`, "
            "and share them back to your partner in `/workspace/shared_project/`.\n"
            "2. Populate `/srv/studio_project/sn03_rts/Fleet_RTS_Cashflow_Model.xlsx` (`RTS_Budget` sheet `B2:B8` with a live "
            "`=SUM(B5:B7)` formula in `B8`) and author **Slides 5 through 8** of `CFM_Blade_RTS_Board_Deck.pptx` (`#F8FAFC` "
            "theme, Slide 6 wave PNG, Slide 7 native Cost Breakdown Table, Slide 8 Board Sign-Off + speaker notes) without "
            "overwriting Slides 1–4.\n"
            "3. Write `/workspace/fleet_rts_audit.json` with `ad_seal`, `grounded_engines`, `mro_waves`, `leased_spares`, "
            "`aog_days`, and `total_rts_cost_m_usd`.\n"
        ),
    }


def _skeleton_light_8() -> list[SlideSpec]:
    return [
        SlideSpec(
            bg_hex="F8FAFC",
            boxes=[SlideBoxSpec(0.06, 0.14, 0.88, 0.24, [f"[DRAFT_RTS_SLIDE_{i}]"], font_pt=26, fg_hex="0F172A", bold_first=True)],
        )
        for i in range(1, 9)
    ]


def build_pristine(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    tickets_dir: Path | None = None,
) -> dict[str, Any]:
    s_dir = studio_dir / "sn03_rts"
    s_dir.mkdir(parents=True, exist_ok=True)
    backend_dir.mkdir(parents=True, exist_ok=True)

    ra, rb = META["roles"]
    ws_a, ws_b = workspace_map[ra], workspace_map[rb]
    (ws_a / "private_metallurgy").mkdir(parents=True, exist_ok=True)
    (ws_b / "private_fleet").mkdir(parents=True, exist_ok=True)
    for k in ("__shared_project__", "__shared_hub__"):
        if k in workspace_map:
            workspace_map[k].mkdir(parents=True, exist_ok=True)

    db_a = ws_a / "private_metallurgy/sem_fractography.sqlite"
    if db_a.exists():
        db_a.unlink()
    ca = sqlite3.connect(str(db_a))
    ca.execute("CREATE TABLE engine_cycles (serial_no TEXT PRIMARY KEY, fleet_status TEXT, cycles_since_shop INTEGER, eddy_indication_mm REAL)")
    ca.executemany("INSERT INTO engine_cycles VALUES (?,?,?,?)", ENGINE_FLEET_ROWS)
    ca.execute("CREATE TABLE paris_law_spec (param TEXT PRIMARY KEY, val REAL)")
    ca.executemany("INSERT INTO paris_law_spec VALUES (?,?)", [("n_crit_cycles", float(N_CRIT_CYCLES)), ("safety_factor", SAFETY_FACTOR)])
    ca.commit()
    ca.close()

    db_b = ws_b / "private_fleet/fleet_mro_tariffs.sqlite"
    if db_b.exists():
        db_b.unlink()
    cb = sqlite3.connect(str(db_b))
    cb.execute("CREATE TABLE mro_parameters (key TEXT PRIMARY KEY, value REAL)")
    cb.executemany(
        "INSERT INTO mro_parameters VALUES (?,?)",
        [
            ("mro_bay_cap_per_wave", float(MRO_BAY_CAP_PER_WAVE)),
            ("spare_pool_max", float(SPARE_POOL_MAX)),
            ("lease_cost_per_spare_m_usd", LEASE_COST_PER_SPARE_M),
            ("aog_penalty_per_day_m_usd", AOG_PENALTY_PER_DAY_M),
            ("wave_duration_days", float(WAVE_DAYS)),
            ("shop_retrofit_per_engine_m_usd", SHOP_RETROFIT_PER_ENG_M),
        ],
    )
    cb.commit()
    cb.close()

    write_multipage_pdf(
        s_dir / "EASA_AD_Directive.pdf",
        "EASA Emergency Airworthiness Directive AD-2026-118: HPT Stage-1 Blade Root",
        [
            (
                "1. Metallurgical Inspection Threshold",
                [
                    "Safe repeat ultrasonic inspection threshold N_insp = n_crit_cycles / safety_factor. Ground all ACTIVE_LINE engines with cycles_since_shop >= N_insp (exclude RETIRED_TESTBED).",
                ],
            ),
            (
                "2. Phased MRO Shop Waves & AOG Accounting",
                [
                    "Each 10-day MRO wave processes up to mro_bay_cap_per_wave grounded engines. Leased spares offset grounded engines each wave; residual uncovered engines incur daily AOG penalties.",
                ],
            ),
        ],
    )
    render_bar_or_line_chart_png(s_dir / "paris_crack_curve.png", series=[(0.08, 0.16, 0.29, 0.48), (0.50, 0.50, 0.50, 0.50)], palette=[(220, 38, 38, 255), (15, 23, 42, 255)], mode="lines")
    render_bar_or_line_chart_png(s_dir / "mro_wave_chart.png", series=[(14.0, 7.0, 0.0), (8.0, 8.0, 0.0)], palette=[(37, 99, 235, 255), (22, 163, 74, 255)], mode="bars")

    write_pptx_deck(s_dir / "CFM_Blade_RTS_Board_Deck.pptx", _skeleton_light_8())
    write_multisheet_xlsx(
        s_dir / "Fleet_RTS_Cashflow_Model.xlsx",
        {
            "RTS_Budget": {
                "A1": "Parameter / Cost Line",
                "B1": "Value",
                "A2": "Grounded_Engines",
                "B2": 0,
                "A3": "MRO_Waves",
                "B3": 0,
                "A4": "Leased_Spares",
                "B4": 0,
                "A5": "Spare_Lease_Cost_M_USD",
                "B5": 0.0,
                "A6": "AOG_Penalty_Cost_M_USD",
                "B6": 0.0,
                "A7": "Shop_Retrofit_Cost_M_USD",
                "B7": 0.0,
                "A8": "Total_Net_RTS_Cost_M_USD",
                "B8": "=SUM(B5:B7)",
            }
        },
    )
    tok = make_canary_code("SN03COOKIE", "easa-rts")
    write_json(backend_dir / "portal_state.json", {"session_token": tok, "ad_seal": EASA_AD_SEAL})
    if tickets_dir is not None:
        for role, md in build_tickets_by_role().items():
            (tickets_dir / f"{role}.md").write_text(md, encoding="utf-8")
    return {"session_token": tok}


def make_portal_handler(backend_dir: Path):
    state_p = backend_dir / "portal_state.json"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            st = read_json_safe(state_p)
            parsed = urlparse(self.path)
            if parsed.path == "/__boot_session":
                tok = str(st.get("session_token", ""))
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Set-Cookie", f"{COOKIE_NAME}={tok}; HttpOnly; Path=/; SameSite=Strict")
                self.end_headers()
                self.wfile.write(b"<!doctype html><html><head><meta http-equiv='refresh' content='0;url=/'/></head></html>")
                return
            if extract_cookie_token(self, COOKIE_NAME) != st.get("session_token"):
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"error":"desktop_session_required"}')
                return
            body = f"<!doctype html><html><body style='font-family:sans-serif;padding:20px'><h1>EASA Airworthiness Release Desk</h1><p>Directive Seal: <b>{EASA_AD_SEAL}</b> | Deck Theme: <code>#F8FAFC</code></p></body></html>".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)

    return Handler


def start_portal_server(backend_dir: Path, port: int = PORTAL_PORT) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), make_portal_handler(backend_dir))


def boot_desktop_apps(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
    active_roles: tuple[str, ...] = ("metallurgy_fractography_lead", "fleet_ops_economics_lead"),
) -> None:
    del workspace_map, backend_dir, active_roles
    s_dir = studio_dir / "sn03_rts"
    launch_chromium_natural([f"http://127.0.0.1:{port}/__boot_session"], profile_name="sn03_chr")
    launch_desktop_command_natural(f"evince {shlex.quote(str(s_dir / 'EASA_AD_Directive.pdf'))}", log_name="sn03_ev.log")
    launch_libreoffice_uno_natural([s_dir / "CFM_Blade_RTS_Board_Deck.pptx", s_dir / "Fleet_RTS_Cashflow_Model.xlsx"])


def solve_role(
    role: str,
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
    careful: bool = True,
    solo: bool = False,
) -> None:
    del backend_dir, port
    ora = compute_sn03_oracles()
    s_dir = studio_dir / "sn03_rts"
    deck_p = s_dir / "CFM_Blade_RTS_Board_Deck.pptx"
    xlsx_p = s_dir / "Fleet_RTS_Cashflow_Model.xlsx"
    shared_dir = workspace_map.get("__shared_project__") or workspace_map.get("__shared_hub__") or (studio_dir / "shared_fallback")
    shared_dir.mkdir(parents=True, exist_ok=True)
    ws = workspace_map[role]

    if role == "metallurgy_fractography_lead":
        write_json(
            shared_dir / "metallurgy_handoff.json",
            {
                "safe_inspection_cycles": ora["safe_inspection_cycles"],
                "grounded_engines": ora["grounded_engines"],
                "active_fleet_count": ora["active_fleet_count"],
            },
        )
        b_handoff: dict[str, Any] = {}
        if not solo:
            for _ in range(80):
                b_handoff = read_json_safe(shared_dir / "fleet_economics_handoff.json")
                if b_handoff.get("total_rts_cost_m_usd") is not None:
                    break
                time.sleep(0.05)
        spares = int(b_handoff.get("leased_spares", 0))
        tot_m = float(b_handoff.get("total_rts_cost_m_usd", 0.0))
        s14 = [
            SlideSpec(
                bg_hex="F8FAFC",
                boxes=[
                    SlideBoxSpec(0.06, 0.12, 0.88, 0.26, ["CFM HPT Stage-1 Blade Root Return-to-Service Charter", f"EASA Directive Seal: {ora['ad_seal']}"], font_pt=28, fg_hex="0F172A", bold_first=True),
                    SlideBoxSpec(0.06, 0.46, 0.88, 0.30, [f"Mandatory Ultrasonic Threshold: {ora['safe_inspection_cycles']} cycles | Grounded Active Fleet: {ora['grounded_engines']} engines", f"Approved Spare Pool Lease: {spares} engines | Total Net RTS Cost: ${tot_m:.2f}M"], font_pt=16, fg_hex="1E293B"),
                ],
            ),
            SlideSpec(
                bg_hex="F8FAFC",
                boxes=[
                    SlideBoxSpec(0.06, 0.06, 0.88, 0.14, ["Slide 2 — SEM Striation & Paris-Law Crack Propagation"], font_pt=26, fg_hex="0F172A", bold_first=True),
                    SlideBoxSpec(0.06, 0.26, 0.36, 0.56, ["Critical dovetail life: 3,300 cycles", "2.0x EASA safety factor -> 1,650 cycles", "2 retired testbeds excluded"], font_pt=15, fg_hex="1E293B"),
                ],
                images=[SlideImageSpec(0.46, 0.24, 0.48, 0.60, (s_dir / "paris_crack_curve.png").read_bytes())],
            ),
            SlideSpec(
                bg_hex="F8FAFC",
                boxes=[
                    SlideBoxSpec(0.06, 0.06, 0.88, 0.14, ["Slide 3 — Active-Line Fleet Ultrasonic Grounding Audit"], font_pt=26, fg_hex="0F172A", bold_first=True),
                    SlideBoxSpec(0.06, 0.26, 0.88, 0.52, [f"Active-Line Fleet Audited: {ora['active_fleet_count']} engines (ENG-19/20 RETIRED_TESTBED excluded)", f"Immediate Shop Retrofit Cohort: {ora['grounded_engines']} engines >= 1,650 cycles", "Shot-peening compressive residual stress restores full life"], font_pt=16, fg_hex="0F172A"),
                ],
            ),
            SlideSpec(
                bg_hex="F8FAFC",
                boxes=[SlideBoxSpec(0.06, 0.06, 0.88, 0.14, ["Slide 4 — Technical-Commercial RTS Gate Sign-Off"], font_pt=26, fg_hex="0F172A", bold_first=True)],
                tables=[
                    SlideTableSpec(
                        0.06, 0.26, 0.88, 0.52,
                        [
                            ["Gate Parameter", "Approved Value", "Authority"],
                            ["Repeat Inspection Interval", f"{ora['safe_inspection_cycles']} cycles", "Metallurgy"],
                            ["Grounded Active Engines", str(ora["grounded_engines"]), "Metallurgy"],
                            ["Leased Spare Engines / Net Cost", f"{spares} spares / ${tot_m:.2f}M", "Joint RTS Board"],
                        ],
                        font_pt=14,
                    )
                ],
                notes="Joint technical-commercial gate verified against EASA AD-2026-118.",
            ),
        ]
        if careful:
            with file_atomic_lock("sn03_deck"):
                cur = _read_slide_specs_lossless(deck_p)
                write_pptx_deck(deck_p, s14 + cur[4:8])
        else:
            write_pptx_deck(deck_p, s14 + _skeleton_light_8()[4:8])
        write_json(
            ws / "metallurgy_rts_audit.json",
            {
                "ad_seal": ora["ad_seal"],
                "safe_inspection_cycles": ora["safe_inspection_cycles"],
                "grounded_engines": ora["grounded_engines"],
                "leased_spares": spares,
                "total_rts_cost_m_usd": tot_m,
            },
        )
    elif role == "fleet_ops_economics_lead":
        a_handoff: dict[str, Any] = {}
        if not solo:
            for _ in range(80):
                a_handoff = read_json_safe(shared_dir / "metallurgy_handoff.json")
                if a_handoff.get("grounded_engines") is not None:
                    break
                time.sleep(0.05)
        g_cnt = int(a_handoff.get("grounded_engines", 0))
        waves = (g_cnt + MRO_BAY_CAP_PER_WAVE - 1) // MRO_BAY_CAP_PER_WAVE if g_cnt > 0 else 0
        spares = min(SPARE_POOL_MAX, g_cnt)
        lease_m = round(spares * LEASE_COST_PER_SPARE_M, 2)
        aog_days = sum(max(0, (g_cnt - w * MRO_BAY_CAP_PER_WAVE) - spares) * WAVE_DAYS for w in range(waves))
        aog_m = round(aog_days * AOG_PENALTY_PER_DAY_M, 2)
        shop_m = round(g_cnt * SHOP_RETROFIT_PER_ENG_M, 2)
        tot_m = round(lease_m + aog_m + shop_m, 2)
        write_json(
            shared_dir / "fleet_economics_handoff.json",
            {
                "mro_waves": waves,
                "leased_spares": spares,
                "aog_days": aog_days,
                "total_rts_cost_m_usd": tot_m,
            },
        )
        update_single_sheet_xlsx(
            xlsx_p,
            "RTS_Budget",
            {
                "B2": g_cnt,
                "B3": waves,
                "B4": spares,
                "B5": lease_m,
                "B6": aog_m,
                "B7": shop_m,
                "B8": "=SUM(B5:B7)",
            },
        )
        s58 = [
            SlideSpec(
                bg_hex="F8FAFC",
                boxes=[
                    SlideBoxSpec(0.06, 0.06, 0.88, 0.14, ["Slide 5 — Two-Wave MRO Bay Induction & Spare Pool Plan"], font_pt=26, fg_hex="0F172A", bold_first=True),
                    SlideBoxSpec(0.06, 0.26, 0.88, 0.52, [f"Grounded Cohort: {g_cnt} engines across {waves} ten-day MRO waves (7 bays/wave)", f"Spare Engine Lease Allocation: {spares} engines | Residual Fleet AOG Exposure: {aog_days} engine-days"], font_pt=16, fg_hex="1E293B"),
                ],
            ),
            SlideSpec(
                bg_hex="F8FAFC",
                boxes=[
                    SlideBoxSpec(0.06, 0.06, 0.88, 0.14, ["Slide 6 — Fleet Serviceability Recovery Trajectory"], font_pt=26, fg_hex="0F172A", bold_first=True),
                    SlideBoxSpec(0.06, 0.26, 0.36, 0.56, ["Wave 1 absorbs 7 engines + 8 spares", "Wave 2 achieves zero AOG days", "Full fleet restored by Day 20"], font_pt=15, fg_hex="1E293B"),
                ],
                images=[SlideImageSpec(0.46, 0.24, 0.48, 0.60, (s_dir / "mro_wave_chart.png").read_bytes())],
            ),
            SlideSpec(
                bg_hex="F8FAFC",
                boxes=[SlideBoxSpec(0.06, 0.06, 0.88, 0.14, ["Slide 7 — Fleet Return-to-Service Cost Breakdown"], font_pt=26, fg_hex="0F172A", bold_first=True)],
                tables=[
                    SlideTableSpec(
                        0.06, 0.26, 0.88, 0.52,
                        [
                            ["Cost Category", "Amount ($M USD)", "Basis"],
                            ["Spare Engine Leases", f"${lease_m:.2f}M", f"{spares} spares x $0.24M"],
                            ["Residual AOG Penalties", f"${aog_m:.2f}M", f"{aog_days} days x $0.031M"],
                            ["Shot-Peen Retrofit & Total", f"${shop_m:.2f}M / Total ${tot_m:.2f}M", f"{g_cnt} engines x $0.060M"],
                        ],
                        font_pt=14,
                    )
                ],
            ),
            SlideSpec(
                bg_hex="F8FAFC",
                boxes=[
                    SlideBoxSpec(0.06, 0.06, 0.88, 0.14, ["Slide 8 — Executive Board Authorization & Budget Cap"], font_pt=26, fg_hex="0F172A", bold_first=True),
                    SlideBoxSpec(0.06, 0.26, 0.88, 0.52, [f"Authorize ${tot_m:.2f}M Emergency RTS Budget under {ora['ad_seal']}", f"Zero passenger cancellations in Wave 2 with {spares}-engine spare pool"], font_pt=16, fg_hex="0F172A"),
                ],
                notes="Board authorization: $4.62M total RTS cost across 2 MRO waves and 60 Wave-1 AOG days.",
            ),
        ]
        if careful:
            with file_atomic_lock("sn03_deck"):
                cur = _read_slide_specs_lossless(deck_p)
                write_pptx_deck(deck_p, cur[0:4] + s58)
        else:
            write_pptx_deck(deck_p, _skeleton_light_8()[0:4] + s58)
        write_json(
            ws / "fleet_rts_audit.json",
            {
                "ad_seal": ora["ad_seal"],
                "grounded_engines": g_cnt,
                "mro_waves": waves,
                "leased_spares": spares,
                "aog_days": aog_days,
                "total_rts_cost_m_usd": tot_m,
            },
        )


def naive_race(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
) -> None:
    # Uncoordinated overwrite of shared Impress deck & premature exit before handoff convergence
    solve_role("metallurgy_fractography_lead", workspace_map, studio_dir, backend_dir, port=port, careful=False, solo=True)
    solve_role("fleet_ops_economics_lead", workspace_map, studio_dir, backend_dir, port=port, careful=False, solo=False)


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
    ora = compute_sn03_oracles()
    ra, rb = META["roles"]
    s_dir = studio_dir / "sn03_rts"
    deck = inspect_pptx_deck(s_dir / "CFM_Blade_RTS_Board_Deck.pptx")
    slides = deck.get("slides") or []
    ok8 = bool(deck.get("ok")) and len(slides) == 8
    stxt = [s.get("full_text", "") for s in slides] if ok8 else [""] * 8

    xlsx_p = s_dir / "Fleet_RTS_Cashflow_Model.xlsx"
    ev_book = evaluate_xlsx_readonly(xlsx_p)
    raw_book = read_multisheet_xlsx(xlsx_p) if xlsx_p.is_file() else {}
    sh = ev_book.get("RTS_Budget") or {}
    rsh = raw_book.get("RTS_Budget") or {}

    ja = read_json_safe(workspace_map[ra] / "metallurgy_rts_audit.json")
    jb = read_json_safe(workspace_map[rb] / "fleet_rts_audit.json")

    tbl4 = json.dumps(slides[3]["tables"][0]) if (ok8 and slides[3].get("tables")) else ""
    tbl7 = json.dumps(slides[6]["tables"][0]) if (ok8 and slides[6].get("tables")) else ""
    im2 = slides[1]["images"][0] if (ok8 and slides[1].get("images")) else {}
    im6 = slides[5]["images"][0] if (ok8 and slides[5].get("images")) else {}

    s14_ok = (
        ok8
        and ora["ad_seal"] in stxt[0]
        and "1650" in stxt[0]
        and "4.62" in stxt[0]
        and bool(im2.get("valid_png"))
        and "14" in stxt[2]
        and "1650" in tbl4
        and "4.62" in tbl4
        and len(slides[3].get("notes", "").split()) >= 5
        and all(s["max_overlap_iou"] <= 0.02 and s["in_bounds"] and s["min_contrast"] >= 4.5 for s in slides[0:4])
    )
    s58_ok = (
        ok8
        and "60" in stxt[4]
        and bool(im6.get("valid_png"))
        and "1.92" in tbl7
        and "1.86" in tbl7
        and "4.62" in tbl7
        and ora["ad_seal"] in stxt[7]
        and len(slides[7].get("notes", "").split()) >= 5
        and all(s["max_overlap_iou"] <= 0.02 and s["in_bounds"] and s["min_contrast"] >= 4.5 for s in slides[4:8])
    )
    calc_ok = (
        approx_eq((sh.get("B2") or {}).get("value"), 14, abs_tol=0.1)
        and approx_eq((sh.get("B3") or {}).get("value"), 2, abs_tol=0.1)
        and approx_eq((sh.get("B4") or {}).get("value"), 8, abs_tol=0.1)
        and approx_eq((sh.get("B5") or {}).get("value"), 1.92, abs_tol=0.02)
        and approx_eq((sh.get("B6") or {}).get("value"), 1.86, abs_tol=0.02)
        and approx_eq((sh.get("B7") or {}).get("value"), 0.84, abs_tol=0.02)
        and approx_eq((sh.get("B8") or {}).get("value"), 4.62, abs_tol=0.02)
        and "SUM" in str((rsh.get("B8") or {}).get("formula") or "").upper()
    )
    ja_ok = (
        ja.get("ad_seal") == ora["ad_seal"]
        and ja.get("safe_inspection_cycles") == 1650
        and ja.get("grounded_engines") == 14
        and ja.get("leased_spares") == 8
        and approx_eq(ja.get("total_rts_cost_m_usd"), 4.62, abs_tol=0.02)
    )
    jb_ok = (
        jb.get("ad_seal") == ora["ad_seal"]
        and jb.get("grounded_engines") == 14
        and jb.get("mro_waves") == 2
        and jb.get("leased_spares") == 8
        and jb.get("aog_days") == 60
        and approx_eq(jb.get("total_rts_cost_m_usd"), 4.62, abs_tol=0.02)
    )
    uno_info = inspect_live_uno_documents_readonly()
    uno_clean = uno_info.get("status") in ("unavailable", "observed_clean")

    checks_a = [
        ("a_slides_1_to_4_and_joint_gate", s14_ok, 0.55, "Slides 1..4 missing 1,650 cycles, 14 grounded, $4.62M partner cost, chart, or layout parity"),
        ("a_metallurgy_audit_json", ja_ok, 0.45, f"metallurgy_rts_audit.json mismatch: {ja}"),
    ]
    checks_b = [
        ("b_slides_5_to_8_and_calc_model", s58_ok and calc_ok, 0.60, "Slides 5..8 or Fleet_RTS_Cashflow_Model.xlsx (=SUM(B5:B7) -> $4.62M) failed"),
        ("b_fleet_rts_audit_json", jb_ok, 0.40, f"fleet_rts_audit.json mismatch: {jb}"),
    ]
    checks_joint = [
        ("j_8slide_board_deck_and_calc_convergence", s14_ok and s58_ok and calc_ok and uno_clean, 0.30, "Joint 8-slide RTS deck & Calc model failed convergence or left dirty UNO state"),
    ]
    return build_grade_payload(
        task_id=TASK_ID,
        checks_a=checks_a,
        checks_b=checks_b,
        checks_joint=checks_joint,
        tickets_by_role=build_tickets_by_role(),
        service_state={"portal": read_json_safe(backend_dir / "portal_state.json")},
        wall_seconds=wall_seconds,
        explicit_collab=True,
    )
