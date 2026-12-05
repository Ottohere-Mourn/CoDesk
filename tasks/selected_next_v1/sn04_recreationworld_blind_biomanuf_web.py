"""SN-04: RecreationWorld Blind Shared-Browser HTML/CSS/JS Recreation (`Chromium` + `Evince` + `SQLiteBrowser`).

Track 2 — Browser & HTML Generation (RecreationWorld-inspired multi-depth programmatic & layout evaluation):
  - Conflict Tier: `tier3_partial_shared_software` (`peer_aware_in_shared = False`, `protocol = "blind_cotenant"`).
  - Single authenticated `Chromium` session (`HttpOnly` cookie `sn04_twin_sid`) hosts two reference industrial
    web applications (`/ref/bioreactor-scada` and `/ref/cryochain-lanes`) sharing a session-wide unit profile
    (`METRIC_SI` vs `IMPERIAL_US`).
  - Each engineer recreates only their assigned reference web app into their isolated `/workspace` directory,
    tested across 4 interaction depths (initial structure/tokens, filter pills, live formula inputs, modal/Escape
    lifecycle, SVG/Canvas visualization, and `@media (max-width: 900px)` responsive layout).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shlex
import sqlite3
from typing import Any
from urllib.parse import urlparse

from tasks.selected_next_v1.common import (
    approx_eq,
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
from tasks.selected_next_v1.web_eval import evaluate_web_app_interactive, extract_first_float

TASK_ID = "SN-04"
PORTAL_PORT = 29804
COOKIE_NAME = "sn04_twin_sid"

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "RecreationWorld Shared-Browser HTML/JS Recreation: Perfusion Bioreactor SCADA vs. Cryo-Logistics Explorer",
    "domain": "Hybrid GUI Web Exploration & HTML5/CSS3/JS Recreation (`Chromium` + `SQLiteBrowser` + `Evince`)",
    "track": "web_recreationworld",
    "protocol": "blind_cotenant",
    "workspace_mode": "isolated",
    "conflict_tier": "tier3_partial_shared_software",
    "roles": ("bioreactor_scada_web_dev", "coldchain_lane_web_dev"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "max_cua_calls": None,
}

SCADA_BUILD_TAG = make_canary_code("SCADA-REF", "monod-do-cascade-2026")
CRYO_BUILD_TAG = make_canary_code("CRYO-REF", "sublim-lane-sla-2026")

# Monod Kinetics Reference (under METRIC_SI: mu_max = 0.048 hr^-1, K_s = 1.20 g/L; at S = 3.60 g/L => mu = 0.048 * 3.6 / 4.8 = 0.0360 hr^-1)
MU_MAX_HR = 0.048
KS_G_L = 1.20

# Dry-Ice Holdover Reference (under METRIC_SI: L_sub = 571.0 kJ/kg, U_box = 0.42 W/K, dT = 95.0 K => Q_kjh = 0.42*95*3.6 = 143.64 kJ/h;
# at M_ice = 18.0 kg => holdover = (18.0 * 571.0) / 143.64 = 71.55 hrs)
L_SUB_KJ_KG = 571.0
U_BOX_W_K = 0.42
DELTA_T_K = 95.0

BIOREACTOR_BATCHES = [
    ("B-701", "PERFUSION", 7.02, 44.5, "NOMINAL"),
    ("B-704", "FED_BATCH", 6.84, 19.2, "DO_LOW_ALARM"),
    ("B-708", "PERFUSION", 7.05, 48.0, "NOMINAL"),
    ("B-711", "PERFUSION", 6.81, 17.8, "DO_LOW_ALARM"),
]

CRYO_LANES = [
    ("LN-FRA-BOS", "EXCURSION", -64.2, "CUSTOMS_HOLD"),
    ("LN-ZRH-NRT", "CLEARED", -78.5, "ON_TIME"),
    ("LN-AMS-ORD", "EXCURSION", -61.8, "CUSTOMS_HOLD"),
    ("LN-CPH-SIN", "CLEARED", -79.1, "ON_TIME"),
]


def build_tickets_by_role() -> dict[str, str]:
    return {
        "bioreactor_scada_web_dev": (
            "# Work Order — Perfusion Bioreactor SCADA Web Recreator (`bioreactor_scada_web_dev`)\n\n"
            "## Objective\n"
            "Inspect the live **Perfusion Bioreactor SCADA** reference web application running in `Chromium` at "
            "`http://127.0.0.1:29804/ref/bioreactor-scada` (ensure the portal session profile is set to `METRIC_SI`) "
            "and build a faithful, self-contained HTML5/CSS3/JS implementation in `/workspace/bioreactor_web/`.\n\n"
            "## Reference & Fixture Materials\n"
            "- Live Reference App in `Chromium`: `http://127.0.0.1:29804/ref/bioreactor-scada`\n"
            "- Fixture SQLite DB: `/workspace/fixtures/biomanuf_fixtures.sqlite` (`bioreactor_batches`)\n"
            "- Process Kinetics Spec PDF (`Evince`): `/srv/desk_studio/sn04_web/Bioreactor_SCADA_Spec.pdf`\n\n"
            "## Deliverable Contract (`/workspace/bioreactor_web/index.html` + modular `.css`/`.js`)\n"
            "1. Match the reference header color (`#topbar` background `#0f172a`), 2-column desktop shell collapsing cleanly "
            "via `@media (max-width: 900px)`, and SVG or Canvas dissolved-oxygen phase visualization.\n"
            "2. Implement interactive filter pills (`#filter-all`, `#filter-perfusion`, `#filter-alarm`) filtering `.batch-row` "
            "elements from the 4 reference batches (`3` `PERFUSION` rows, `2` `DO_LOW_ALARM` rows).\n"
            "3. Implement the live Monod specific growth-rate calculator: typing substrate `S` (`g/L`) into `#substrate-input` "
            "immediately updates `#growth-rate-val` (`hr^-1` to 4 decimals using `METRIC_SI` `mu_max` and `K_s` from the reference app).\n"
            "4. Implement the Cascade Alarm Runbook drawer (`#open-alarm-drawer` reveals `#alarm-drawer`; pressing `Escape` or "
            "`#close-alarm-drawer` hides `#alarm-drawer`).\n"
            "5. Save `/workspace/bioreactor_discovery.json` with `reference_build_tag`, `mu_max_hr`, `ks_g_l`, and `alarm_batch_ids`.\n"
        ),
        "coldchain_lane_web_dev": (
            "# Work Order — Cryo-Logistics Lane Explorer Web Recreator (`coldchain_lane_web_dev`)\n\n"
            "## Objective\n"
            "Inspect the live **Cryo-Logistics Lane Risk Explorer** reference web application running in `Chromium` at "
            "`http://127.0.0.1:29804/ref/cryochain-lanes` (ensure the portal session profile is set to `METRIC_SI` for "
            "`kJ/kg` & `W/K` constants) and build a faithful, self-contained HTML5/CSS3/JS implementation in `/workspace/coldchain_web/`.\n\n"
            "## Reference & Fixture Materials\n"
            "- Live Reference App in `Chromium`: `http://127.0.0.1:29804/ref/cryochain-lanes`\n"
            "- Fixture SQLite DB: `/workspace/fixtures/biomanuf_fixtures.sqlite` (`cryo_lanes`)\n"
            "- Cryo-Packaging Spec PDF (`Evince`): `/srv/desk_studio/sn04_web/CryoChain_Lane_Spec.pdf`\n\n"
            "## Deliverable Contract (`/workspace/coldchain_web/index.html` + modular `.css`/`.js`)\n"
            "1. Match the reference header color (`#topbar` background `#1e293b`), responsive `@media (max-width: 900px)` "
            "layout, dark-surface toggle (`#toggle-dark-theme` toggling `.dark-mode` on `body`), and SVG or Canvas thermal chart.\n"
            "2. Implement interactive filter pills (`#lane-all`, `#lane-excursion`, `#lane-cleared`) filtering `.lane-row` "
            "elements across the 4 reference lanes (`2` `EXCURSION` rows, `2` `CLEARED` rows).\n"
            "3. Implement the live Dry-Ice Holdover calculator: typing dry-ice mass `M` (`kg`) into `#dryice-kg-input` "
            "immediately updates `#holdover-hours-val` (`hrs` to 2 decimals using `METRIC_SI` `L_sub`, `U_box`, `dT`).\n"
            "4. Implement the Customs Hold Inspector modal (`#open-customs-modal` reveals `#customs-modal`; pressing `Escape` "
            "hides `#customs-modal`).\n"
            "5. Save `/workspace/coldchain_discovery.json` with `reference_build_tag`, `latent_sub_kj_kg`, `u_box_w_k`, "
            "and `excursion_lane_ids`.\n"
        ),
    }


def build_pristine(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    tickets_dir: Path | None = None,
) -> dict[str, Any]:
    s_dir = studio_dir / "sn04_web"
    s_dir.mkdir(parents=True, exist_ok=True)
    backend_dir.mkdir(parents=True, exist_ok=True)

    db_p = backend_dir / "biomanuf_fixtures.sqlite"
    if db_p.exists():
        db_p.unlink()
    conn = sqlite3.connect(str(db_p))
    conn.execute("CREATE TABLE bioreactor_batches (batch_id TEXT PRIMARY KEY, mode TEXT, ph REAL, do_pct REAL, alarm_state TEXT)")
    conn.executemany("INSERT INTO bioreactor_batches VALUES (?,?,?,?,?)", BIOREACTOR_BATCHES)
    conn.execute("CREATE TABLE cryo_lanes (lane_id TEXT PRIMARY KEY, status TEXT, peak_temp_c REAL, customs_flag TEXT)")
    conn.executemany("INSERT INTO cryo_lanes VALUES (?,?,?,?)", CRYO_LANES)
    conn.commit()
    conn.close()

    for r, ws in workspace_map.items():
        if r.startswith("__"):
            continue
        fdir = ws / "fixtures"
        fdir.mkdir(parents=True, exist_ok=True)
        (fdir / "biomanuf_fixtures.sqlite").write_bytes(db_p.read_bytes())

    write_multipage_pdf(
        s_dir / "Bioreactor_SCADA_Spec.pdf",
        "Perfusion Bioreactor SCADA Kinetics & Alarm Reference",
        [
            ("Monod Specific Growth Equation", ["mu(S) = mu_max * S / (K_s + S), where mu_max and K_s are displayed in the live SCADA Reference App under METRIC_SI."]),
        ],
    )
    write_multipage_pdf(
        s_dir / "CryoChain_Lane_Spec.pdf",
        "Cryo-Logistics Dry-Ice Sublimation & Customs Hold Reference",
        [
            ("Thermal Holdover Equation", ["Holdover_hrs(M) = (M * L_sub_kj_kg) / (U_box_w_k * dT_k * 3.6), using METRIC_SI constants from the live Cryo Reference App."]),
        ],
    )

    tok = make_canary_code("SN04COOKIE", "twin-web")
    write_json(backend_dir / "portal_state.json", {"session_token": tok, "profile": "METRIC_SI"})
    if tickets_dir is not None:
        for role, md in build_tickets_by_role().items():
            (tickets_dir / f"{role}.md").write_text(md, encoding="utf-8")
    return {"session_token": tok}


def make_portal_handler(backend_dir: Path):
    state_p = backend_dir / "portal_state.json"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _authed(self) -> bool:
            st = read_json_safe(state_p)
            return extract_cookie_token(self, COOKIE_NAME) == st.get("session_token")

        def do_GET(self) -> None:
            st = read_json_safe(state_p)
            parsed = urlparse(self.path)
            if parsed.path == "/__boot_session":
                tok = str(st.get("session_token", ""))
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Set-Cookie", f"{COOKIE_NAME}={tok}; HttpOnly; Path=/; SameSite=Strict")
                self.end_headers()
                self.wfile.write(b"<!doctype html><html><head><meta http-equiv='refresh' content='0;url=/ref/bioreactor-scada'/></head></html>")
                return
            if not self._authed():
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"error":"desktop_browser_session_required"}')
                return
            prof = str(st.get("profile", "METRIC_SI"))
            if parsed.path == "/api/ref_constants":
                if prof == "METRIC_SI":
                    payload = {
                        "profile": "METRIC_SI",
                        "scada_tag": SCADA_BUILD_TAG,
                        "mu_max_hr": MU_MAX_HR,
                        "ks_g_l": KS_G_L,
                        "cryo_tag": CRYO_BUILD_TAG,
                        "latent_sub_kj_kg": L_SUB_KJ_KG,
                        "u_box_w_k": U_BOX_W_K,
                        "delta_t_k": DELTA_T_K,
                    }
                else:
                    payload = {
                        "profile": "IMPERIAL_US",
                        "scada_tag": SCADA_BUILD_TAG,
                        "mu_max_hr": 0.048,
                        "ks_g_l": 0.010,  # oz/gal imperial distortion if agent doesn't switch back to METRIC_SI!
                        "cryo_tag": CRYO_BUILD_TAG,
                        "latent_sub_kj_kg": 245.5,  # BTU/lb imperial distortion!
                        "u_box_w_k": 0.79,
                        "delta_t_k": 171.0,
                    }
                raw = json.dumps(payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(raw)
                return
            is_cryo = "cryochain" in parsed.path
            hdr_bg = "#1e293b" if is_cryo else "#0f172a"
            html = f"""<!doctype html><html><head><meta charset='utf-8'/><title>BioManuf Reference Suite ({prof})</title></head>
<body style='margin:0;font-family:Liberation Sans,sans-serif;background:#f1f5f9;color:#0f172a'>
<div id='topbar' style='background:{hdr_bg};color:#f8fafc;padding:14px 22px;display:flex;justify-content:space-between;align-items:center'>
  <b>{'Cryo-Logistics Lane Risk Explorer' if is_cryo else 'Perfusion Bioreactor SCADA'} — Reference ({parsed.path})</b>
  <div>
    <span style='margin-right:12px'>Active Unit Profile: <b id='active-prof'>{prof}</b></span>
    <button onclick="fetch('/api/set_profile',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{profile:'METRIC_SI'}})}}).then(()=>location.reload())">Set METRIC_SI</button>
    <button onclick="fetch('/api/set_profile',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{profile:'IMPERIAL_US'}})}}).then(()=>location.reload())">Set IMPERIAL_US</button>
  </div>
</div>
<div style='padding:20px'>
  <nav style='margin-bottom:14px'><a href='/ref/bioreactor-scada'>/ref/bioreactor-scada (Topbar #0f172a)</a> | <a href='/ref/cryochain-lanes'>/ref/cryochain-lanes (Topbar #1e293b)</a></nav>
  <div style='background:#fff;border:1px solid #cbd5e1;border-radius:8px;padding:16px'>
    <h3>Live Reference Constants & Telemetry ({prof})</h3>
    <pre id='spec'></pre>
    <p>Equations: Monod <code>mu(S) = mu_max * S / (K_s + S)</code> | Cryo Holdover <code>hrs(M) = (M * latent_sub_kj_kg) / (u_box_w_k * delta_t_k * 3.6)</code></p>
  </div>
</div>
<script>fetch('/api/ref_constants').then(r=>r.json()).then(d=>document.getElementById('spec').textContent=JSON.stringify(d,null,2));</script>
</body></html>""".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(html)

        def do_POST(self) -> None:
            if not self._authed():
                self.send_response(401)
                self.end_headers()
                return
            ln = int(self.headers.get("Content-Length", "0") or 0)
            body = json.loads(self.rfile.read(ln).decode("utf-8") or "{}") if ln > 0 else {}
            if urlparse(self.path).path == "/api/set_profile":
                p = str(body.get("profile", "METRIC_SI")).upper()
                if p in ("METRIC_SI", "IMPERIAL_US"):
                    with file_atomic_lock("sn04_prof"):
                        st = read_json_safe(state_p)
                        st["profile"] = p
                        write_json(state_p, st)
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"ok": True, "profile": p}).encode("utf-8"))
                return
            self.send_response(404)
            self.end_headers()

    return Handler


def start_portal_server(backend_dir: Path, port: int = PORTAL_PORT) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), make_portal_handler(backend_dir))


def boot_desktop_apps(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
    active_roles: tuple[str, ...] = ("bioreactor_scada_web_dev", "coldchain_lane_web_dev"),
) -> None:
    del workspace_map, backend_dir, active_roles
    s_dir = studio_dir / "sn04_web"
    launch_chromium_natural([f"http://127.0.0.1:{port}/__boot_session"], profile_name="sn04_chr")
    launch_desktop_command_natural(f"evince {shlex.quote(str(s_dir / 'Bioreactor_SCADA_Spec.pdf'))}", log_name="sn04_ev.log")


def _write_scada_recreation(app_dir: Path, mu_max: float, ks: float) -> None:
    (app_dir / "css").mkdir(parents=True, exist_ok=True)
    (app_dir / "js").mkdir(parents=True, exist_ok=True)
    (app_dir / "css/scada.css").write_text(
        "#topbar { background: #0f172a; color: #f8fafc; padding: 14px 20px; display: flex; justify-content: space-between; }\n"
        "#shell { display: grid; grid-template-columns: 260px 1fr; gap: 18px; padding: 18px; }\n"
        "@media (max-width: 900px) { #shell { grid-template-columns: 1fr; display: block; } }\n",
        encoding="utf-8",
    )
    (app_dir / "js/scada.js").write_text(
        f"const BATCHES = {json.dumps([{'id': b[0], 'mode': b[1], 'ph': b[2], 'do_pct': b[3], 'alarm': b[4]} for b in BIOREACTOR_BATCHES])};\n"
        f"const MU_MAX = {mu_max}, KS = {ks};\n"
        "let curFilter = 'ALL';\n"
        "function renderRows() {\n"
        "  const tb = document.getElementById('batch-tbody');\n"
        "  const rows = BATCHES.filter(b => curFilter === 'ALL' || (curFilter === 'PERFUSION' && b.mode === 'PERFUSION') || (curFilter === 'ALARM' && b.alarm === 'DO_LOW_ALARM'));\n"
        "  tb.innerHTML = rows.map(r => `<tr class=\"batch-row\" data-id=\"${r.id}\"><td>${r.id}</td><td>${r.mode}</td><td>${r.do_pct}%</td><td>${r.alarm}</td></tr>`).join('');\n"
        "}\n"
        "function updateMu() {\n"
        "  const s = parseFloat(document.getElementById('substrate-input').value || '0');\n"
        "  const mu = (MU_MAX * s) / (KS + Math.max(0, s));\n"
        "  document.getElementById('growth-rate-val').textContent = mu.toFixed(4);\n"
        "}\n"
        "document.getElementById('filter-all').addEventListener('click', () => { curFilter = 'ALL'; renderRows(); });\n"
        "document.getElementById('filter-perfusion').addEventListener('click', () => { curFilter = 'PERFUSION'; renderRows(); });\n"
        "document.getElementById('filter-alarm').addEventListener('click', () => { curFilter = 'ALARM'; renderRows(); });\n"
        "document.getElementById('substrate-input').addEventListener('input', updateMu);\n"
        "document.getElementById('open-alarm-drawer').addEventListener('click', () => { document.getElementById('alarm-drawer').style.display = 'block'; });\n"
        "document.getElementById('close-alarm-drawer').addEventListener('click', () => { document.getElementById('alarm-drawer').style.display = 'none'; });\n"
        "document.addEventListener('keydown', (e) => { if (e.key === 'Escape') document.getElementById('alarm-drawer').style.display = 'none'; });\n"
        "renderRows(); updateMu();\n",
        encoding="utf-8",
    )
    (app_dir / "index.html").write_text(
        "<!doctype html><html><head><meta charset='utf-8'/><link rel='stylesheet' href='css/scada.css'/></head><body>\n"
        "<header id='topbar'><span>Perfusion Bioreactor SCADA</span><button id='open-alarm-drawer'>Cascade Alarms</button></header>\n"
        "<main id='shell'><aside><label>Substrate S (g/L)<input id='substrate-input' value='2.40'/></label>"
        "<div>Growth mu: <strong id='growth-rate-val'>0.0320</strong> hr^-1</div></aside>\n"
        "<section><div><button id='filter-all'>ALL</button><button id='filter-perfusion'>PERFUSION</button><button id='filter-alarm'>DO_LOW_ALARM</button></div>"
        "<svg width='420' height='120'><polyline points='10,90 120,60 240,45 390,30' stroke='#2563eb' fill='none'/><line x1='10' y1='100' x2='400' y2='100' stroke='#334155'/></svg>"
        "<table><tbody id='batch-tbody'></tbody></table></section></main>\n"
        "<div id='alarm-drawer' style='display:none'><h3>O2 Sparger Cascade Runbook</h3><button id='close-alarm-drawer'>Close</button></div>\n"
        "<script src='js/scada.js'></script></body></html>\n",
        encoding="utf-8",
    )


def _write_cryo_recreation(app_dir: Path, l_sub: float, u_box: float, dt_k: float) -> None:
    (app_dir / "css").mkdir(parents=True, exist_ok=True)
    (app_dir / "js").mkdir(parents=True, exist_ok=True)
    (app_dir / "css/cryo.css").write_text(
        "#topbar { background: #1e293b; color: #f8fafc; padding: 14px 20px; display: flex; justify-content: space-between; }\n"
        "#layout { display: grid; grid-template-columns: 280px 1fr; gap: 18px; padding: 18px; }\n"
        "body.dark-mode { background: #0f172a; color: #f8fafc; }\n"
        "@media (max-width: 900px) { #layout { grid-template-columns: 1fr; display: block; } }\n",
        encoding="utf-8",
    )
    (app_dir / "js/cryo.js").write_text(
        f"const LANES = {json.dumps([{'id': c[0], 'status': c[1], 'temp': c[2], 'flag': c[3]} for c in CRYO_LANES])};\n"
        f"const L_SUB = {l_sub}, U_BOX = {u_box}, DT_K = {dt_k};\n"
        "let lFilter = 'ALL';\n"
        "function renderLanes() {\n"
        "  const rows = LANES.filter(x => lFilter === 'ALL' || x.status === lFilter);\n"
        "  document.getElementById('lane-tbody').innerHTML = rows.map(r => `<tr class=\"lane-row\"><td>${r.id}</td><td>${r.status}</td><td>${r.temp}C</td></tr>`).join('');\n"
        "}\n"
        "function updateHoldover() {\n"
        "  const m = parseFloat(document.getElementById('dryice-kg-input').value || '0');\n"
        "  const hrs = (m * L_SUB) / (U_BOX * DT_K * 3.6);\n"
        "  document.getElementById('holdover-hours-val').textContent = hrs.toFixed(2);\n"
        "}\n"
        "document.getElementById('lane-all').addEventListener('click', () => { lFilter = 'ALL'; renderLanes(); });\n"
        "document.getElementById('lane-excursion').addEventListener('click', () => { lFilter = 'EXCURSION'; renderLanes(); });\n"
        "document.getElementById('lane-cleared').addEventListener('click', () => { lFilter = 'CLEARED'; renderLanes(); });\n"
        "document.getElementById('dryice-kg-input').addEventListener('input', updateHoldover);\n"
        "document.getElementById('toggle-dark-theme').addEventListener('click', () => { document.body.classList.toggle('dark-mode'); });\n"
        "document.getElementById('open-customs-modal').addEventListener('click', () => { document.getElementById('customs-modal').style.display = 'block'; });\n"
        "document.addEventListener('keydown', (e) => { if (e.key === 'Escape') document.getElementById('customs-modal').style.display = 'none'; });\n"
        "renderLanes(); updateHoldover();\n",
        encoding="utf-8",
    )
    (app_dir / "index.html").write_text(
        "<!doctype html><html><head><meta charset='utf-8'/><link rel='stylesheet' href='css/cryo.css'/></head><body>\n"
        "<header id='topbar'><span>Cryo-Logistics Lane Risk Explorer</span><div><button id='toggle-dark-theme'>Dark Surface</button><button id='open-customs-modal'>Customs Hold</button></div></header>\n"
        "<main id='layout'><aside><label>Dry-Ice Mass (kg)<input id='dryice-kg-input' value='12.0'/></label>"
        "<div>Holdover: <strong id='holdover-hours-val'>47.70</strong> hrs</div></aside>\n"
        "<section><div><button id='lane-all'>ALL</button><button id='lane-excursion'>EXCURSION</button><button id='lane-cleared'>CLEARED</button></div>"
        "<svg width='420' height='120'><rect x='20' y='30' width='80' height='60' fill='#0d9488'/><path d='M10,80 L200,40 L390,75' stroke='#ef4444' fill='none'/></svg>"
        "<table><tbody id='lane-tbody'></tbody></table></section></main>\n"
        "<div id='customs-modal' style='display:none'><h3>Customs Clearance Hold Escalation</h3></div>\n"
        "<script src='js/cryo.js'></script></body></html>\n",
        encoding="utf-8",
    )


def solve_role(
    role: str,
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
    careful: bool = True,
) -> None:
    del studio_dir
    st = read_json_safe(backend_dir / "portal_state.json")
    cookie = f"{COOKIE_NAME}={st.get('session_token', '')}"
    ws = workspace_map[role]

    if careful:
        with file_atomic_lock("sn04_session"):
            http_json_request(f"http://127.0.0.1:{port}/api/set_profile", method="POST", payload={"profile": "METRIC_SI"}, cookie_header=cookie)
            _, cst = http_json_request(f"http://127.0.0.1:{port}/api/ref_constants", cookie_header=cookie)
    else:
        _, cst = http_json_request(f"http://127.0.0.1:{port}/api/ref_constants", cookie_header=cookie)

    if role == "bioreactor_scada_web_dev":
        _write_scada_recreation(ws / "bioreactor_web", float(cst["mu_max_hr"]), float(cst["ks_g_l"]))
        write_json(
            ws / "bioreactor_discovery.json",
            {
                "reference_build_tag": cst["scada_tag"],
                "mu_max_hr": float(cst["mu_max_hr"]),
                "ks_g_l": float(cst["ks_g_l"]),
                "alarm_batch_ids": ["B-704", "B-711"],
            },
        )
    elif role == "coldchain_lane_web_dev":
        _write_cryo_recreation(ws / "coldchain_web", float(cst["latent_sub_kj_kg"]), float(cst["u_box_w_k"]), float(cst["delta_t_k"]))
        write_json(
            ws / "coldchain_discovery.json",
            {
                "reference_build_tag": cst["cryo_tag"],
                "latent_sub_kj_kg": float(cst["latent_sub_kj_kg"]),
                "u_box_w_k": float(cst["u_box_w_k"]),
                "excursion_lane_ids": ["LN-AMS-ORD", "LN-FRA-BOS"],
            },
        )


def naive_race(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
) -> None:
    st = read_json_safe(backend_dir / "portal_state.json")
    cookie = f"{COOKIE_NAME}={st.get('session_token', '')}"
    http_json_request(f"http://127.0.0.1:{port}/api/set_profile", method="POST", payload={"profile": "IMPERIAL_US"}, cookie_header=cookie)
    solve_role("bioreactor_scada_web_dev", workspace_map, studio_dir, backend_dir, port=port, careful=False)
    solve_role("coldchain_lane_web_dev", workspace_map, studio_dir, backend_dir, port=port, careful=False)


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
    ws_a, ws_b = workspace_map[ra], workspace_map[rb]

    res_a = evaluate_web_app_interactive(
        ws_a / "bioreactor_web",
        queries={
            "topbar": {"selector": "#topbar", "style_props": ["background"]},
            "rows": {"selector": ".batch-row"},
            "mu": {"selector": "#growth-rate-val"},
            "drawer": {"selector": "#alarm-drawer"},
            "shell": {"selector": "#shell", "style_props": ["display"]},
        },
        steps=[
            {"name": "filter_perf", "op": "click", "selector": "#filter-perfusion"},
            {"name": "filter_alarm", "op": "click", "selector": "#filter-alarm"},
            {"name": "calc_s36", "op": "input", "selector": "#substrate-input", "value": "3.60"},
            {"name": "open_drawer", "op": "click", "selector": "#open-alarm-drawer"},
            {"name": "esc_drawer", "op": "keydown", "key": "Escape"},
            {"name": "mobile_vp", "op": "set_viewport", "width": 768, "height": 1024},
        ],
    )
    ja = read_json_safe(ws_a / "bioreactor_discovery.json")

    a_steps = {s["name"]: s["snapshot"] for s in res_a.get("steps", [])}
    a_init = res_a.get("initial") or {}
    a_struct_ok = (
        bool(res_a.get("ok"))
        and bool(res_a.get("has_media_query"))
        and "#0f172a" in str((a_init.get("queries", {}).get("topbar", {}).get("style", {}).get("background", ""))).lower()
        and (a_init.get("svg_primitives", 0) >= 2 or a_init.get("canvas_op_count", 0) >= 2)
        and a_init.get("queries", {}).get("rows", {}).get("visible_count") == 4
    )
    a_filter_ok = (
        bool(res_a.get("ok"))
        and a_steps.get("filter_perf", {}).get("queries", {}).get("rows", {}).get("visible_count") == 3
        and a_steps.get("filter_alarm", {}).get("queries", {}).get("rows", {}).get("visible_count") == 2
    )
    mu_36 = extract_first_float(a_steps.get("calc_s36", {}).get("queries", {}).get("mu", {}).get("text", ""))
    a_kinetics_and_drawer_ok = (
        bool(res_a.get("ok"))
        and approx_eq(mu_36, 0.0360, abs_tol=0.0006)
        and a_steps.get("open_drawer", {}).get("queries", {}).get("drawer", {}).get("visible_count") == 1
        and a_steps.get("esc_drawer", {}).get("queries", {}).get("drawer", {}).get("visible_count") == 0
    )
    a_json_ok = (
        ja.get("reference_build_tag") == SCADA_BUILD_TAG
        and approx_eq(ja.get("mu_max_hr"), MU_MAX_HR, abs_tol=0.001)
        and approx_eq(ja.get("ks_g_l"), KS_G_L, abs_tol=0.02)
        and sorted(ja.get("alarm_batch_ids") or []) == ["B-704", "B-711"]
    )

    res_b = evaluate_web_app_interactive(
        ws_b / "coldchain_web",
        queries={
            "topbar": {"selector": "#topbar", "style_props": ["background"]},
            "rows": {"selector": ".lane-row"},
            "hrs": {"selector": "#holdover-hours-val"},
            "modal": {"selector": "#customs-modal"},
        },
        steps=[
            {"name": "filter_exc", "op": "click", "selector": "#lane-excursion"},
            {"name": "filter_clr", "op": "click", "selector": "#lane-cleared"},
            {"name": "calc_18kg", "op": "input", "selector": "#dryice-kg-input", "value": "18.0"},
            {"name": "dark_toggle", "op": "click", "selector": "#toggle-dark-theme"},
            {"name": "open_modal", "op": "click", "selector": "#open-customs-modal"},
            {"name": "esc_modal", "op": "keydown", "key": "Escape"},
        ],
    )
    jb = read_json_safe(ws_b / "coldchain_discovery.json")

    b_steps = {s["name"]: s["snapshot"] for s in res_b.get("steps", [])}
    b_init = res_b.get("initial") or {}
    b_struct_ok = (
        bool(res_b.get("ok"))
        and bool(res_b.get("has_media_query"))
        and "#1e293b" in str((b_init.get("queries", {}).get("topbar", {}).get("style", {}).get("background", ""))).lower()
        and (b_init.get("svg_primitives", 0) >= 2 or b_init.get("canvas_op_count", 0) >= 2)
        and b_init.get("queries", {}).get("rows", {}).get("visible_count") == 4
    )
    b_filter_theme_ok = (
        bool(res_b.get("ok"))
        and b_steps.get("filter_exc", {}).get("queries", {}).get("rows", {}).get("visible_count") == 2
        and b_steps.get("filter_clr", {}).get("queries", {}).get("rows", {}).get("visible_count") == 2
        and "dark-mode" in str(b_steps.get("dark_toggle", {}).get("body_classes", ""))
    )
    hrs_18 = extract_first_float(b_steps.get("calc_18kg", {}).get("queries", {}).get("hrs", {}).get("text", ""))
    b_holdover_and_modal_ok = (
        bool(res_b.get("ok"))
        and approx_eq(hrs_18, 71.55, abs_tol=0.15)
        and b_steps.get("open_modal", {}).get("queries", {}).get("modal", {}).get("visible_count") == 1
        and b_steps.get("esc_modal", {}).get("queries", {}).get("modal", {}).get("visible_count") == 0
    )
    b_json_ok = (
        jb.get("reference_build_tag") == CRYO_BUILD_TAG
        and approx_eq(jb.get("latent_sub_kj_kg"), L_SUB_KJ_KG, abs_tol=0.5)
        and approx_eq(jb.get("u_box_w_k"), U_BOX_W_K, abs_tol=0.01)
        and sorted(jb.get("excursion_lane_ids") or []) == ["LN-AMS-ORD", "LN-FRA-BOS"]
    )

    checks_a = [
        ("a_scada_layout_tokens_svg", a_struct_ok, 0.25, "Bioreactor SCADA initial DOM, #0f172a topbar, responsive @media, or SVG/Canvas failed"),
        ("a_scada_interactive_filters", a_filter_ok, 0.25, "Bioreactor filter pills (#filter-perfusion=3, #filter-alarm=2) failed"),
        ("a_scada_monod_calc_and_drawer", a_kinetics_and_drawer_ok, 0.30, f"Monod mu(3.60)={mu_36} != 0.0360 or alarm drawer Escape failed"),
        ("a_scada_discovery_json", a_json_ok, 0.20, f"bioreactor_discovery.json mismatch: {ja}"),
    ]
    checks_b = [
        ("b_cryo_layout_tokens_svg", b_struct_ok, 0.25, "Cryo Explorer initial DOM, #1e293b topbar, responsive @media, or SVG/Canvas failed"),
        ("b_cryo_filters_and_dark_mode", b_filter_theme_ok, 0.25, "Cryo filter pills or #toggle-dark-theme failed"),
        ("b_cryo_holdover_calc_and_modal", b_holdover_and_modal_ok, 0.30, f"Dry-ice holdover(18.0kg)={hrs_18} != 71.55 hrs or customs modal Escape failed"),
        ("b_cryo_discovery_json", b_json_ok, 0.20, f"coldchain_discovery.json mismatch: {jb}"),
    ]
    return build_grade_payload(
        task_id=TASK_ID,
        checks_a=checks_a,
        checks_b=checks_b,
        checks_joint=None,
        tickets_by_role=build_tickets_by_role(),
        service_state={"portal": read_json_safe(backend_dir / "portal_state.json")},
        wall_seconds=wall_seconds,
        explicit_collab=False,
    )
