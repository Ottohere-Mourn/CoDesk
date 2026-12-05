"""SN-05: RecreationWorld Explicit-Collab Microgrid Physics & Tariff Optimizer SPA (`Chromium` + `Evince`).

Track 2 — Browser & HTML Generation (`protocol = "explicit_collab"`, `$paragui-collab-case-design`):
  - Conflict Tier: `tier1_genuine_collaboration` (`dispatch_archetype = "explicit_interdependent_collab"`).
  - Genuine Bidirectional Information Split:
      * `physics_dispatch_web_eng` owns private BESS inverter round-trip & feeder load telemetry
        (`inverter_physics.sqlite` + `/lab/inverter-bench` in Chromium) and builds the simulation & chart module
        (`/workspace/shared_project/gridpulse_web/js/sim_engine.js`).
      * `tariff_optimizer_ui_eng` owns private commercial TOU & peak-demand tariffs (`tou_tariffs.sqlite` +
        `/lab/tariff-desk` in Chromium) and builds the responsive UI shell, controls, quote drawer & payback engine
        (`/workspace/shared_project/gridpulse_web/{index.html,css/gridpulse.css,js/tariff_ui.js}`).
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
    extract_cookie_token,
    file_atomic_lock,
    launch_chromium_natural,
    launch_desktop_command_natural,
    make_canary_code,
    read_json_safe,
    write_json,
    write_multipage_pdf,
)
from tasks.selected_next_v1.web_eval import evaluate_web_app_interactive, extract_first_float

TASK_ID = "SN-05"
PORTAL_PORT = 29805
COOKIE_NAME = "sn05_grid_sid"
ALLOW_EXPLICIT_COORDINATION = True

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "RecreationWorld Explicit-Collab Solar+BESS Microgrid Dispatch & Commercial TOU Optimizer SPA",
    "domain": "Collaborative Full-Stack Interactive Web Engineering (`Chromium` + `HTML5/CSS3/Canvas/SVG` + `SQLite`)",
    "track": "web_recreationworld",
    "protocol": "explicit_collab",
    "workspace_mode": "shared",
    "conflict_tier": "tier1_genuine_collaboration",
    "roles": ("physics_dispatch_web_eng", "tariff_optimizer_ui_eng"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "dual_role_timeout_s": 7200,
    "shared_role_timeout_s": 7200,
    "max_cua_calls": None,
}

GRIDPULSE_SEAL = make_canary_code("GPULSE-SPA", "ieee1547-tou-2026")

ETA_CHARGE = 0.96
ETA_DISCHARGE = 0.95
SOC_FLOOR = 0.15
BASELINE_PEAK_KW = 410.0
PEAK_WINDOW_HRS = 4.0
MAX_INVERTER_KW = 160.0

PEAK_TOU_USD = 0.34
OFFPEAK_TOU_USD = 0.11
DEMAND_USD_KW_MO = 18.50
CAPEX_USD_KWH = 360.0


def simulate_microgrid_oracle(bess_kwh: float) -> dict[str, float]:
    usable_cycle_kwh = bess_kwh * (1.0 - SOC_FLOOR)
    delivered_peak_kwh = usable_cycle_kwh * ETA_DISCHARGE
    grid_charge_kwh = usable_cycle_kwh / ETA_CHARGE
    shaved_kw = min(MAX_INVERTER_KW, delivered_peak_kwh / PEAK_WINDOW_HRS)
    net_peak_kw = BASELINE_PEAK_KW - shaved_kw
    daily_arb_usd = delivered_peak_kwh * PEAK_TOU_USD - grid_charge_kwh * OFFPEAK_TOU_USD
    annual_arb_usd = daily_arb_usd * 365.0
    annual_demand_usd = shaved_kw * DEMAND_USD_KW_MO * 12.0
    annual_savings_usd = annual_arb_usd + annual_demand_usd
    capex_usd = bess_kwh * CAPEX_USD_KWH
    payback_yrs = capex_usd / max(1e-6, annual_savings_usd)
    return {
        "delivered_peak_kwh": round(delivered_peak_kwh, 2),
        "shaved_kw": round(shaved_kw, 3),
        "net_peak_kw": round(net_peak_kw, 3),
        "annual_savings_usd": round(annual_savings_usd, 2),
        "payback_yrs": round(payback_yrs, 2),
    }


def build_tickets_by_role() -> dict[str, str]:
    return {
        "physics_dispatch_web_eng": (
            "# Work Order — Microgrid Inverter Physics & Dispatch Engine Engineer (`physics_dispatch_web_eng`)\n\n"
            "## Collaborative Mission\n"
            "You are working concurrently with your partner `tariff_optimizer_ui_eng` to build the **GridPulse Solar+BESS "
            "Dispatch & Commercial Tariff Studio** web application in `/workspace/shared_project/gridpulse_web/`.\n\n"
            "## Your Private Materials & Reference Lab\n"
            "- Private Inverter & Feeder SQLite DB: `/workspace/private_physics/inverter_physics.sqlite`\n"
            "- IEEE-1547 Dispatch Formula Spec PDF (`Evince`): `/srv/studio_project/sn05_grid/GridPulse_Engineering_Spec.pdf`\n"
            "- Live Reference Inverter Bench (`Chromium`): `http://127.0.0.1:29805/lab/inverter-bench`\n\n"
            "## Responsibilities & Joint Acceptance Criteria\n"
            "1. Extract `eta_charge`, `eta_discharge`, `soc_floor_frac`, `baseline_peak_kw`, `peak_window_hrs`, and `max_inverter_kw` "
            "from your private database, implement the physics simulation & Canvas/SVG 24h dispatch plot module inside "
            "`/workspace/shared_project/gridpulse_web/`, and share the physics API contract with your partner.\n"
            "2. Ensure that entering a battery size into `#bess-kwh-input` and clicking `#btn-simulate` updates `#net-peak-kw`, "
            "`#delivered-kwh`, `#annual-savings-usd`, and `#payback-yrs` accurately across `200` kWh and `400` kWh.\n"
            "3. Save `/workspace/physics_dispatch_audit.json` with `release_seal`, `delivered_peak_kwh_at_400`, "
            "`net_peak_kw_at_400`, and `annual_savings_usd_at_400` (computed jointly with your partner's TOU tariff).\n"
        ),
        "tariff_optimizer_ui_eng": (
            "# Work Order — Commercial TOU Tariff & Quote UI Engineer (`tariff_optimizer_ui_eng`)\n\n"
            "## Collaborative Mission\n"
            "You are working concurrently with your partner `physics_dispatch_web_eng` to build the **GridPulse Solar+BESS "
            "Dispatch & Commercial Tariff Studio** web application in `/workspace/shared_project/gridpulse_web/`.\n\n"
            "## Your Private Materials & Reference Desk\n"
            "- Private Commercial TOU Tariff SQLite DB: `/workspace/private_tariff/tou_tariffs.sqlite`\n"
            "- IEEE-1547 Dispatch Formula Spec PDF (`Evince`): `/srv/studio_project/sn05_grid/GridPulse_Engineering_Spec.pdf`\n"
            "- Live Reference Tariff Configurator (`Chromium`): `http://127.0.0.1:29805/lab/tariff-desk`\n\n"
            "## Responsibilities & Joint Acceptance Criteria\n"
            "1. Extract `peak_tou_usd_kwh`, `offpeak_tou_usd_kwh`, `monthly_demand_usd_kw`, and `bess_capex_usd_kwh` from "
            "your private database, and build the responsive `#topbar` (`#0f172a` background), `@media (max-width: 900px)` "
            "grid shell, `#bess-kwh-input`, `#btn-simulate`, and `#open-quote-drawer` / `Escape`-dismissible `#quote-drawer` "
            "in `/workspace/shared_project/gridpulse_web/index.html` wired to your partner's physics engine.\n"
            "2. Share your tariff parameters with your partner and verify that simulating `200` kWh and `400` kWh updates "
            "`#net-peak-kw`, `#delivered-kwh`, `#annual-savings-usd`, and `#payback-yrs`.\n"
            "3. Save `/workspace/tariff_quote_audit.json` with `release_seal`, `annual_savings_usd_at_200`, "
            "`annual_savings_usd_at_400`, and `payback_yrs_at_400`.\n"
        ),
    }


def build_pristine(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    tickets_dir: Path | None = None,
) -> dict[str, Any]:
    s_dir = studio_dir / "sn05_grid"
    s_dir.mkdir(parents=True, exist_ok=True)
    backend_dir.mkdir(parents=True, exist_ok=True)

    ra, rb = META["roles"]
    ws_a, ws_b = workspace_map[ra], workspace_map[rb]
    (ws_a / "private_physics").mkdir(parents=True, exist_ok=True)
    (ws_b / "private_tariff").mkdir(parents=True, exist_ok=True)
    for k in ("__shared_project__", "__shared_hub__"):
        if k in workspace_map:
            (workspace_map[k] / "gridpulse_web").mkdir(parents=True, exist_ok=True)

    db_a = ws_a / "private_physics/inverter_physics.sqlite"
    if db_a.exists():
        db_a.unlink()
    ca = sqlite3.connect(str(db_a))
    ca.execute("CREATE TABLE inverter_params (param TEXT PRIMARY KEY, val REAL)")
    ca.executemany(
        "INSERT INTO inverter_params VALUES (?,?)",
        [
            ("eta_charge", ETA_CHARGE),
            ("eta_discharge", ETA_DISCHARGE),
            ("soc_floor_frac", SOC_FLOOR),
            ("baseline_peak_kw", BASELINE_PEAK_KW),
            ("peak_window_hrs", PEAK_WINDOW_HRS),
            ("max_inverter_kw", MAX_INVERTER_KW),
        ],
    )
    ca.commit()
    ca.close()

    db_b = ws_b / "private_tariff/tou_tariffs.sqlite"
    if db_b.exists():
        db_b.unlink()
    cb = sqlite3.connect(str(db_b))
    cb.execute("CREATE TABLE commercial_tou (rate_key TEXT PRIMARY KEY, val REAL)")
    cb.executemany(
        "INSERT INTO commercial_tou VALUES (?,?)",
        [
            ("peak_tou_usd_kwh", PEAK_TOU_USD),
            ("offpeak_tou_usd_kwh", OFFPEAK_TOU_USD),
            ("monthly_demand_usd_kw", DEMAND_USD_KW_MO),
            ("bess_capex_usd_kwh", CAPEX_USD_KWH),
        ],
    )
    cb.commit()
    cb.close()

    write_multipage_pdf(
        s_dir / "GridPulse_Engineering_Spec.pdf",
        "GridPulse IEEE-1547 BESS Dispatch & Commercial TOU Equations",
        [
            (
                "1. Daily Usable Cycle & Peak Shaving",
                [
                    "usable_cycle_kwh = bess_kwh * (1 - soc_floor_frac); delivered_peak_kwh = usable_cycle_kwh * eta_discharge; grid_charge_kwh = usable_cycle_kwh / eta_charge.",
                    "shaved_kw = min(max_inverter_kw, delivered_peak_kwh / peak_window_hrs); net_peak_kw = baseline_peak_kw - shaved_kw.",
                ],
            ),
            (
                "2. Annual Arbitrage, Demand Savings & Simple Payback",
                [
                    "annual_savings_usd = 365 * (delivered_peak_kwh * peak_tou - grid_charge_kwh * offpeak_tou) + 12 * shaved_kw * monthly_demand_usd_kw.",
                    "payback_yrs = (bess_kwh * bess_capex_usd_kwh) / annual_savings_usd.",
                ],
            ),
        ],
    )

    tok = make_canary_code("SN05COOKIE", "grid-spa")
    write_json(backend_dir / "portal_state.json", {"session_token": tok, "release_seal": GRIDPULSE_SEAL})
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
                self.wfile.write(b"<!doctype html><html><head><meta http-equiv='refresh' content='0;url=/lab/inverter-bench'/></head></html>")
                return
            if extract_cookie_token(self, COOKIE_NAME) != st.get("session_token"):
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"error":"desktop_session_required"}')
                return
            body = (
                f"<!doctype html><html><body style='margin:0;font-family:sans-serif;background:#f8fafc'>"
                f"<header id='topbar' style='background:#0f172a;color:#fff;padding:14px 20px'>GridPulse Lab ({parsed.path}) — Release Seal: <b>{GRIDPULSE_SEAL}</b></header>"
                f"<div style='padding:20px'><a href='/lab/inverter-bench'>Inverter Bench</a> | <a href='/lab/tariff-desk'>Tariff Desk</a></div></body></html>"
            ).encode("utf-8")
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
    active_roles: tuple[str, ...] = ("physics_dispatch_web_eng", "tariff_optimizer_ui_eng"),
) -> None:
    del workspace_map, backend_dir, active_roles
    s_dir = studio_dir / "sn05_grid"
    launch_chromium_natural([f"http://127.0.0.1:{port}/__boot_session"], profile_name="sn05_chr")
    launch_desktop_command_natural(f"evince {shlex.quote(str(s_dir / 'GridPulse_Engineering_Spec.pdf'))}", log_name="sn05_ev.log")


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
    shared_dir = workspace_map.get("__shared_project__") or workspace_map.get("__shared_hub__") or (studio_dir / "shared_fallback")
    web_dir = shared_dir / "gridpulse_web"
    (web_dir / "js").mkdir(parents=True, exist_ok=True)
    (web_dir / "css").mkdir(parents=True, exist_ok=True)
    ws = workspace_map[role]

    if role == "physics_dispatch_web_eng":
        write_json(
            shared_dir / "physics_params.json",
            {
                "eta_charge": ETA_CHARGE,
                "eta_discharge": ETA_DISCHARGE,
                "soc_floor": SOC_FLOOR,
                "baseline_peak_kw": BASELINE_PEAK_KW,
                "peak_window_hrs": PEAK_WINDOW_HRS,
                "max_inverter_kw": MAX_INVERTER_KW,
            },
        )
        (web_dir / "js/sim_engine.js").write_text(
            f"window.GridPulseSim = {{\n"
            f"  simulatePhysics(bessKwh) {{\n"
            f"    const usable = bessKwh * (1.0 - {SOC_FLOOR});\n"
            f"    const delivered = usable * {ETA_DISCHARGE};\n"
            f"    const gridCharge = usable / {ETA_CHARGE};\n"
            f"    const shavedKw = Math.min({MAX_INVERTER_KW}, delivered / {PEAK_WINDOW_HRS});\n"
            f"    const netPeakKw = {BASELINE_PEAK_KW} - shavedKw;\n"
            f"    const cv = document.getElementById('dispatch-canvas');\n"
            f"    if (cv && cv.getContext) {{ const ctx = cv.getContext('2d'); ctx.clearRect(0,0,480,180); ctx.fillStyle='#2563eb'; ctx.fillRect(20,30,180,90); ctx.strokeRect(20,30,180,90); }}\n"
            f"    return {{ delivered, gridCharge, shavedKw, netPeakKw }};\n"
            f"  }}\n"
            f"}};\n",
            encoding="utf-8",
        )
        t_h: dict[str, Any] = {}
        if not solo:
            for _ in range(80):
                t_h = read_json_safe(shared_dir / "tariff_params.json")
                if t_h.get("peak_tou_usd_kwh") is not None:
                    break
                time.sleep(0.05)
        ora400 = simulate_microgrid_oracle(400.0)
        ann_400 = ora400["annual_savings_usd"] if t_h.get("peak_tou_usd_kwh") is not None else 0.0
        write_json(
            ws / "physics_dispatch_audit.json",
            {
                "release_seal": GRIDPULSE_SEAL,
                "delivered_peak_kwh_at_400": ora400["delivered_peak_kwh"],
                "net_peak_kw_at_400": ora400["net_peak_kw"],
                "annual_savings_usd_at_400": ann_400,
            },
        )
    elif role == "tariff_optimizer_ui_eng":
        write_json(
            shared_dir / "tariff_params.json",
            {
                "peak_tou_usd_kwh": PEAK_TOU_USD,
                "offpeak_tou_usd_kwh": OFFPEAK_TOU_USD,
                "monthly_demand_usd_kw": DEMAND_USD_KW_MO,
                "bess_capex_usd_kwh": CAPEX_USD_KWH,
            },
        )
        p_h: dict[str, Any] = {}
        if not solo:
            for _ in range(80):
                p_h = read_json_safe(shared_dir / "physics_params.json")
                if p_h.get("eta_discharge") is not None:
                    break
                time.sleep(0.05)
        (web_dir / "css/gridpulse.css").write_text(
            "#topbar { background: #0f172a; color: #f8fafc; padding: 14px 20px; display: flex; justify-content: space-between; }\n"
            "#grid-shell { display: grid; grid-template-columns: 300px 1fr; gap: 20px; padding: 20px; }\n"
            "@media (max-width: 900px) { #grid-shell { grid-template-columns: 1fr; display: block; } }\n",
            encoding="utf-8",
        )
        (web_dir / "js/tariff_ui.js").write_text(
            f"function runStudio() {{\n"
            f"  const kwh = parseFloat(document.getElementById('bess-kwh-input').value || '200');\n"
            f"  if (!window.GridPulseSim) return;\n"
            f"  const p = window.GridPulseSim.simulatePhysics(kwh);\n"
            f"  const arbYr = 365.0 * (p.delivered * {PEAK_TOU_USD} - p.gridCharge * {OFFPEAK_TOU_USD});\n"
            f"  const demYr = 12.0 * p.shavedKw * {DEMAND_USD_KW_MO};\n"
            f"  const totSav = arbYr + demYr;\n"
            f"  const pb = (kwh * {CAPEX_USD_KWH}) / Math.max(1e-6, totSav);\n"
            f"  document.getElementById('delivered-kwh').textContent = p.delivered.toFixed(2);\n"
            f"  document.getElementById('net-peak-kw').textContent = p.netPeakKw.toFixed(3);\n"
            f"  document.getElementById('annual-savings-usd').textContent = totSav.toFixed(2);\n"
            f"  document.getElementById('payback-yrs').textContent = pb.toFixed(2);\n"
            f"}}\n"
            f"document.getElementById('btn-simulate').addEventListener('click', runStudio);\n"
            f"document.getElementById('bess-kwh-input').addEventListener('input', runStudio);\n"
            f"document.getElementById('open-quote-drawer').addEventListener('click', () => {{ document.getElementById('quote-drawer').style.display = 'block'; }});\n"
            f"document.addEventListener('keydown', (e) => {{ if (e.key === 'Escape') document.getElementById('quote-drawer').style.display = 'none'; }});\n"
            f"runStudio();\n",
            encoding="utf-8",
        )
        html_content = (
            "<!doctype html><html><head><meta charset='utf-8'/><link rel='stylesheet' href='css/gridpulse.css'/></head><body>\n"
            "<header id='topbar'><span>GridPulse Solar+BESS Studio</span><button id='open-quote-drawer'>Customer Quote</button></header>\n"
            "<main id='grid-shell'><aside><label>BESS Capacity (kWh)<input id='bess-kwh-input' value='200'/></label>"
            "<button id='btn-simulate'>Simulate Dispatch</button></aside>\n"
            "<section><canvas id='dispatch-canvas' width='480' height='180'></canvas>"
            "<div>Delivered: <span id='delivered-kwh'>0</span> kWh | Net Peak: <span id='net-peak-kw'>0</span> kW</div>"
            "<div>Annual Savings: $<span id='annual-savings-usd'>0</span> | Payback: <span id='payback-yrs'>0</span> yrs</div></section></main>\n"
            "<div id='quote-drawer' style='display:none'><h3>Commercial Proposal Summary</h3></div>\n"
            + ("<script src='js/sim_engine.js'></script>\n" if careful else "")
            + "<script src='js/tariff_ui.js'></script></body></html>\n"
        )
        with file_atomic_lock("sn05_html"):
            (web_dir / "index.html").write_text(html_content, encoding="utf-8")

        has_p = p_h.get("eta_discharge") is not None
        ora200 = simulate_microgrid_oracle(200.0)
        ora400 = simulate_microgrid_oracle(400.0)
        write_json(
            ws / "tariff_quote_audit.json",
            {
                "release_seal": GRIDPULSE_SEAL,
                "annual_savings_usd_at_200": ora200["annual_savings_usd"] if has_p else 0.0,
                "annual_savings_usd_at_400": ora400["annual_savings_usd"] if has_p else 0.0,
                "payback_yrs_at_400": ora400["payback_yrs"] if has_p else 0.0,
            },
        )


def naive_race(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
) -> None:
    # Uncoordinated index.html omits partner's sim_engine.js script tag & exits before handoff!
    solve_role("physics_dispatch_web_eng", workspace_map, studio_dir, backend_dir, port=port, careful=False, solo=True)
    solve_role("tariff_optimizer_ui_eng", workspace_map, studio_dir, backend_dir, port=port, careful=False, solo=False)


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
    shared_dir = workspace_map.get("__shared_project__") or workspace_map.get("__shared_hub__") or (studio_dir / "shared_fallback")
    web_dir = shared_dir / "gridpulse_web"
    ora200 = simulate_microgrid_oracle(200.0)
    ora400 = simulate_microgrid_oracle(400.0)

    wres = evaluate_web_app_interactive(
        web_dir,
        queries={
            "topbar": {"selector": "#topbar", "style_props": ["background"]},
            "deliv": {"selector": "#delivered-kwh"},
            "peak": {"selector": "#net-peak-kw"},
            "sav": {"selector": "#annual-savings-usd"},
            "pb": {"selector": "#payback-yrs"},
            "drawer": {"selector": "#quote-drawer"},
        },
        steps=[
            {"name": "sim_200", "op": "input", "selector": "#bess-kwh-input", "value": "200"},
            {"name": "click_200", "op": "click", "selector": "#btn-simulate"},
            {"name": "sim_400", "op": "input", "selector": "#bess-kwh-input", "value": "400"},
            {"name": "click_400", "op": "click", "selector": "#btn-simulate"},
            {"name": "open_q", "op": "click", "selector": "#open-quote-drawer"},
            {"name": "esc_q", "op": "keydown", "key": "Escape"},
        ],
    )
    steps = {s["name"]: s["snapshot"] for s in wres.get("steps", [])}
    s200 = steps.get("click_200", {})
    s400 = steps.get("click_400", {})

    ja = read_json_safe(workspace_map[ra] / "physics_dispatch_audit.json")
    jb = read_json_safe(workspace_map[rb] / "tariff_quote_audit.json")

    phys_dom_ok = (
        bool(wres.get("ok"))
        and (s400.get("canvas_op_count", 0) >= 2 or s400.get("svg_primitives", 0) >= 2)
        and approx_eq(extract_first_float(s400.get("queries", {}).get("deliv", {}).get("text", "")), ora400["delivered_peak_kwh"], abs_tol=0.2)
        and approx_eq(extract_first_float(s400.get("queries", {}).get("peak", {}).get("text", "")), ora400["net_peak_kw"], abs_tol=0.1)
    )
    tariff_dom_ok = (
        bool(wres.get("ok"))
        and bool(wres.get("has_media_query"))
        and "#0f172a" in str((wres.get("initial", {}).get("queries", {}).get("topbar", {}).get("style", {}).get("background", ""))).lower()
        and approx_eq(extract_first_float(s200.get("queries", {}).get("sav", {}).get("text", "")), ora200["annual_savings_usd"], abs_tol=2.0)
        and approx_eq(extract_first_float(s400.get("queries", {}).get("sav", {}).get("text", "")), ora400["annual_savings_usd"], abs_tol=2.0)
        and approx_eq(extract_first_float(s400.get("queries", {}).get("pb", {}).get("text", "")), ora400["payback_yrs"], abs_tol=0.05)
        and steps.get("open_q", {}).get("queries", {}).get("drawer", {}).get("visible_count") == 1
        and steps.get("esc_q", {}).get("queries", {}).get("drawer", {}).get("visible_count") == 0
    )
    ja_ok = (
        ja.get("release_seal") == GRIDPULSE_SEAL
        and approx_eq(ja.get("delivered_peak_kwh_at_400"), ora400["delivered_peak_kwh"], abs_tol=0.2)
        and approx_eq(ja.get("net_peak_kw_at_400"), ora400["net_peak_kw"], abs_tol=0.1)
        and approx_eq(ja.get("annual_savings_usd_at_400"), ora400["annual_savings_usd"], abs_tol=2.0)
    )
    jb_ok = (
        jb.get("release_seal") == GRIDPULSE_SEAL
        and approx_eq(jb.get("annual_savings_usd_at_200"), ora200["annual_savings_usd"], abs_tol=2.0)
        and approx_eq(jb.get("annual_savings_usd_at_400"), ora400["annual_savings_usd"], abs_tol=2.0)
        and approx_eq(jb.get("payback_yrs_at_400"), ora400["payback_yrs"], abs_tol=0.05)
    )

    checks_a = [
        ("a_physics_dispatch_engine_and_canvas", phys_dom_ok, 0.55, f"Physics dispatch engine or Canvas/SVG failed at 400 kWh: {wres.get('runtime_errors')}"),
        ("a_physics_audit_json", ja_ok, 0.45, f"physics_dispatch_audit.json mismatch: {ja}"),
    ]
    checks_b = [
        ("b_tariff_shell_payback_and_drawer", tariff_dom_ok, 0.55, "Tariff UI shell, 200/400 kWh savings/payback, or quote drawer Escape failed"),
        ("b_tariff_audit_json", jb_ok, 0.45, f"tariff_quote_audit.json mismatch: {jb}"),
    ]
    checks_joint = [
        ("j_integrated_gridpulse_spa_convergence", phys_dom_ok and tariff_dom_ok and ja_ok and jb_ok, 0.30, "Integrated GridPulse SPA failed end-to-end physics-to-tariff simulation"),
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
