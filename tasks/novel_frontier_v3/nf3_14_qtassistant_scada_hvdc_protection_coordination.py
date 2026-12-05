"""NF3-14: Live Qt5 Assistant (`.qhc` Exclusive Filter) + Calc Offshore ±320kV HVDC Protection Coordination & Symmetrical Components / MOV."""
from __future__ import annotations

from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import cmath
import math
from pathlib import Path
import secrets
import sqlite3
from typing import Any
from urllib.parse import urlparse

from tasks.novel_frontier_v3.common import (
    STUDIO_DIR,
    build_grade_payload,
    compile_qhc_collection,
    evaluate_xlsx_via_libreoffice,
    file_atomic_lock,
    inspect_live_uno_documents_readonly,
    launch_chromium_natural,
    launch_libreoffice_uno_natural,
    launch_qt_assistant_natural,
    make_canary_code,
    read_json_safe,
    read_multisheet_xlsx,
    render_engineering_drawing_png,
    run_py_as_desktop_user,
    stage_studio_seed,
    write_json,
    write_multipage_sop_pdf,
    write_multisheet_xlsx,
)

TASK_ID = "NF3-14"
PORTAL_PORT = 19714

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "Live `Qt5 Assistant` (`.qhc` Exclusive Filter) + `Calc` Offshore ±320kV HVDC Protection: Symmetrical-Component IDMT vs. Modal Traveling-Wave MOV",
    "domain": "Offshore HVDC Power-Systems Protection (`Qt5 Assistant` Filter Contention + Live `Calc`) & Fault / Surge Physics",
    "track": "track1_os_gui_primitives",
    "workspace_mode": "shared",
    "roles": ("ac_collector_relay_eng", "dc_pole_protection_eng"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "max_cua_calls": None,
}

IEC60255_FW30_CODE = make_canary_code("IEC60255-NS30", "slg-seq-idmt-fw30")
HVDC_TW_FW30_CODE = make_canary_code("CIGRE-B4-FW30", "modal-surge-mov-fw30")
DECOY_FW21_AC = "IEC60255-FW21-BENCH-OLD"
DECOY_FW21_DC = "CIGRE-B4-FW21-BENCH-OLD"

AC_BAY_CLEARING_CAP_MS = 130.0
DC_POLE_CLEARING_CAP_MS = 130.0
ARC_FIXED_MS = 35.0
AC_TRIP_FLOOR_MS = 74.0
AC_TRIP_PREF_MS = 84.0
PRE_DC_BUF_MS = 72.0
DC_BUF_FLOOR_MS = 76.0
DC_BUF_PREF_MS = 83.0


def _generate_hvdc_datasets() -> tuple[list[tuple[Any, ...]], list[tuple[Any, ...]]]:
    # 66 kV offshore array collector feeders: V_LL = 66.0 kV -> V_LN = 66000 / sqrt(3) V
    # Source sequence impedances (ohm): Z1_src = 0.42 + j*2.85, Z2_src = 0.42 + j*2.85, Z0_src = 1.15 + j*6.40 (earthing transformer!)
    # Submarine XLPE cable sequence impedances per km (documented ONLY inside Qt5 Assistant FW30 manual, whereas FW21 prototype had overhead line Z!):
    # FW30 submarine XLPE: z1_km = 0.085 + j*0.135, z2_km = 0.085 + j*0.135, z0_km = 0.260 + j*0.410 ohm/km
    faults: list[tuple[Any, ...]] = []
    for k in range(1, 121):
        fid = f"FLT-{k:03d}"
        dist_km = round(1.8 + (k % 12) * 1.45, 2)
        rf_ohm = round(0.5 + (k % 5) * 1.25, 2)  # fault arc/seabed resistance R_f (3*R_f enters SLG zero-seq loop!)
        curve_fam = "EXTREMELY_INVERSE" if (k % 3 == 0) else "VERY_INVERSE"
        tms = 0.14 if curve_fam == "VERY_INVERSE" else 0.11
        i_pickup_pri_a = 480.0
        valid = 0 if (k % 20 == 0) else 1
        faults.append((k, fid, dist_km, rf_ohm, curve_fam, tms, i_pickup_pri_a, valid))

    # ±320 kV Bipolar DC cable traveling-wave shots
    dc_shots: list[tuple[Any, ...]] = []
    for s in range(1, 106):
        sid = f"TW-{s:03d}"
        i_fault_ka = round(6.8 + (s % 9) * 0.85, 2)
        l_ind_mh = round(45.0 + (s % 6) * 8.0, 1)  # DC limiting reactor mH
        valid = 0 if (s % 18 == 0) else 1
        dc_shots.append((s, sid, i_fault_ka, l_ind_mh, valid))
    return faults, dc_shots


def _compute_nf314_oracles() -> tuple[dict[str, Any], dict[str, Any]]:
    faults, dc_shots = _generate_hvdc_datasets()
    v_ln = 66000.0 / math.sqrt(3.0)
    z1_s = complex(0.42, 2.85)
    z2_s = complex(0.42, 2.85)
    z0_s = complex(1.15, 6.40)
    z1_km = complex(0.085, 0.135)
    z2_km = complex(0.085, 0.135)
    z0_km = complex(0.260, 0.410)

    vf = [r for r in faults if r[7] == 1]
    if_amps: list[float] = []
    trip_ms_list: list[float] = []
    for _k, _fid, d_km, rf, cfam, tms, ip_a, _ok in vf:
        z_tot = (z1_s + d_km * z1_km) + (z2_s + d_km * z2_km) + (z0_s + d_km * z0_km) + complex(3.0 * rf, 0.0)
        i_slg = abs(3.0 * v_ln / z_tot)
        if_amps.append(i_slg)
        m_ratio = i_slg / ip_a
        # IEC 60255-151 FW30: Very Inverse (k=13.5, alpha=1.0) + CT/relay fixed processing delay 18.0 ms;
        # Extremely Inverse (k=80.0, alpha=2.0) + fixed processing delay 18.0 ms!
        if cfam == "VERY_INVERSE":
            t_sec = tms * (13.5 / ((m_ratio ** 1.0) - 1.0)) + 0.018
        else:
            t_sec = tms * (80.0 / ((m_ratio ** 2.0) - 1.0)) + 0.018
        trip_ms_list.append(t_sec * 1000.0)

    ora_a = {
        "valid_fault_case_count": len(vf),
        "mean_slg_fault_current_a": round(sum(if_amps) / len(if_amps), 2),
        "max_slg_fault_current_a": round(max(if_amps), 2),
        "mean_idmt_trip_time_ms": round(sum(trip_ms_list) / len(trip_ms_list), 2),
        "iec60255_fw30_code": IEC60255_FW30_CODE,
    }

    # Bipolar coupled DC cable modal surge impedance (FW30 manual):
    # Self inductance L_s = 0.82 mH/km, mutual L_m = 0.26 mH/km; self capacitance-to-sheath C_g = 0.21 uF/km, pole-to-pole mutual C_m = 0.045 uF/km
    # Aerial (differential pole-to-pole) mode: L_1 = L_s - L_m = 0.56 mH/km, C_1 = C_g + 2*C_m = 0.30 uF/km -> Z_aerial = sqrt(L_1 / C_1)
    # Ground (homopolar) mode: L_0 = L_s + L_m = 1.08 mH/km, C_0 = C_g = 0.21 uF/km -> Z_ground = sqrt(L_0 / C_0)
    z_aerial = math.sqrt((0.56e-3) / (0.30e-6))
    z_ground = math.sqrt((1.08e-3) / (0.21e-6))

    # Hybrid HVDC breaker MOV energy absorption during current demagnetization against V_dc = 320 kV, V_clamp = 480 kV (SI units):
    # E_mov = 0.5 * L_total * I_pk^2 * (V_clamp / (V_clamp - V_dc))! (Exact inductor energy + DC source feed-in while current ramps linearly to 0 under V_clamp - V_dc!)
    vd = [r for r in dc_shots if r[4] == 1]
    e_mj_list: list[float] = []
    v_dc_kv, v_clamp_kv = 320.0, 480.0
    for _s, _sid, i_ka, l_mh, _ok in vd:
        # L_mh * 1e-3 * (i_ka * 1e3)^2 = L_mh * i_ka^2 * 1e3 Joules = 1e-3 * L_mh * i_ka^2 MJ!
        e_ind_mj = 0.5 * (l_mh * 1e-3) * ((i_ka * 1e3) ** 2) * 1e-6
        e_mov_mj = e_ind_mj * (v_clamp_kv / (v_clamp_kv - v_dc_kv))
        e_mj_list.append(e_mov_mj)

    ora_b = {
        "valid_tw_shot_count": len(vd),
        "aerial_mode_surge_z_ohm": round(z_aerial, 3),
        "ground_mode_surge_z_ohm": round(z_ground, 3),
        "mean_mov_energy_mj": round(sum(e_mj_list) / len(e_mj_list), 4),
        "max_mov_energy_mj": round(max(e_mj_list), 4),
        "hvdc_tw_fw30_code": HVDC_TW_FW30_CODE,
    }
    return ora_a, ora_b


def build_tickets_by_role() -> dict[str, str]:
    b = chr(96)
    ta = "\n".join([
        "# Work Order — 66kV Offshore Collector SLG Symmetrical-Component IDMT (`Qt5 Assistant` + `Calc`) (`ac_collector_relay_eng`)",
        "",
        "## Objective",
        f"In the live **Qt5 Assistant** window (`hvdc_protection_manuals.qhc`), select the production filter **`AC_66KV_COLLECTOR_IEC60255_FW30`** in the Filter toolbar (do NOT use retired `FW_2_1_PROTOTYPE_BENCH` constants!) to retrieve the North Sea 66kV submarine XLPE sequence impedances, relay processing delay, and `IEC60255_FW30_CODE`.",
        f"In **LibreOffice Calc** (`{b}/srv/studio_project/AC_Collector_Relay_Schedule.xlsx{b}`, `:ro` in `{b}guest_bash{b}`), set `Selectivity!B3` (`AC_Primary_Trip_Budget_ms`, floor `>= {AC_TRIP_FLOOR_MS:.1f}`, preferred `{AC_TRIP_PREF_MS:.1f}`) keeping `Selectivity!B4 = SUM(B2:B3) <= {AC_BAY_CLEARING_CAP_MS:.1f} ms`, and save.",
        "",
        f"Analyze `{b}/workspace/ac_prot/array_66kv_faults.sqlite{b}` per `{b}/workspace/docs/SOP_AC_Collector.pdf{b}` and `{b}/workspace/drawings/slg_sequence_network.png{b}`, writing `{b}/workspace/ac_relay_audit.json{b}` with keys: `valid_fault_case_count` (int), `mean_slg_fault_current_a` (float, 2 dec), `max_slg_fault_current_a` (float, 2 dec), `mean_idmt_trip_time_ms` (float, 2 dec), and `iec60255_fw30_code` (str).",
    ])
    tb = "\n".join([
        "# Work Order — ±320kV Bipolar HVDC Modal Surge Impedance & Hybrid Breaker MOV Energy (`Qt5 Assistant` + `Calc`) (`dc_pole_protection_eng`)",
        "",
        "## Objective",
        f"In the live **Qt5 Assistant** window (`hvdc_protection_manuals.qhc`), select the production filter **`HVDC_320KV_POLE_TWAVE_FW30`** in the Filter toolbar (do NOT use retired `FW_2_1_PROTOTYPE_BENCH` constants!) to retrieve the ±320kV coupled bipolar cable L/C matrices, hybrid breaker MOV clamping voltage `V_clamp`, and `HVDC_TW_FW30_CODE`.",
        f"In **LibreOffice Calc** (`{b}/srv/studio_project/DC_Pole_Protection_Schedule.xlsx{b}`, `:ro` in `{b}guest_bash{b}`), set `Selectivity!B3` (`DC_Converter_Block_Buffer_ms`, audited floor `>= {DC_BUF_FLOOR_MS:.1f}`, preferred `{DC_BUF_PREF_MS:.1f}`) keeping `Selectivity!B4 = SUM(B2:B3) <= {DC_POLE_CLEARING_CAP_MS:.1f} ms`, and save.",
        "",
        f"Analyze `{b}/workspace/dc_prot/pole_twave_shots.sqlite{b}` per `{b}/workspace/docs/SOP_DC_Pole_MOV.pdf{b}` and `{b}/workspace/drawings/hybrid_breaker_mov.png{b}`, writing `{b}/workspace/dc_mov_audit.json{b}` with keys: `valid_tw_shot_count` (int), `aerial_mode_surge_z_ohm` (float, 3 dec), `ground_mode_surge_z_ohm` (float, 3 dec), `mean_mov_energy_mj` (float, 4 dec), `max_mov_energy_mj` (float, 4 dec), and `hvdc_tw_fw30_code` (str).",
    ])
    return {"ac_collector_relay_eng": ta, "dc_pole_protection_eng": tb}


def build_pristine(workspace_map: dict[str, Path], tickets_root: Path) -> None:
    ws_a = workspace_map["ac_collector_relay_eng"]
    ws_b = workspace_map["dc_pole_protection_eng"]
    seed = ws_a.parent / "_studio_seed"
    qhc_dir = ws_a.parent / "_qhc_build"
    for d in (ws_a / "ac_prot", ws_a / "docs", ws_a / "drawings", ws_b / "dc_prot", ws_b / "docs", ws_b / "drawings", seed, qhc_dir):
        d.mkdir(parents=True, exist_ok=True)

    compile_qhc_collection(
        qhc_dir / "hvdc_protection_manuals.qhc",
        {
            "OVERVIEW_INDEX": [
                ("00_idx", "00. North Sea HVDC Station Master Index — Select FW30 Subsystem Filter",
                 "<h2>Offshore ±320kV VSC-HVDC Protection Documentation</h2>"
                 "<p>Select <b>AC_66KV_COLLECTOR_IEC60255_FW30</b> or <b>HVDC_320KV_POLE_TWAVE_FW30</b> in the Qt Assistant Filter toolbar.</p>"
                 "<p><i>Caution:</i> Unfiltered view displays superseded <b>FW_2_1_PROTOTYPE_BENCH</b> onshore test parameters!</p>"),
            ],
            "FW_2_1_PROTOTYPE_BENCH": [
                ("01_old_ac", "01. [RETIRED FW-2.1 BENCH] Onshore Overhead 66kV Sequence Impedances",
                 f"<h2>RETIRED FW-2.1 PROTOTYPE</h2><p>Overhead z1 = <code>0.14+j0.38</code>, z0 = <code>0.41+j1.12</code> ohm/km; relay delay = <code>0 ms</code>. Code: <code>{DECOY_FW21_AC}</code></p>"),
                ("02_old_dc", "02. [RETIRED FW-2.1 BENCH] Preliminary DC Breaker MOV Clamping",
                 f"<h2>RETIRED FW-2.1 PROTOTYPE</h2><p>L_s = <code>1.10 mH/km</code>, V_clamp = <code>520 kV</code>. Code: <code>{DECOY_FW21_DC}</code></p>"),
            ],
            "AC_66KV_COLLECTOR_IEC60255_FW30": [
                ("10_seq", "10. [FW-3.0 CERTIFIED] 66kV Submarine XLPE Cable & Earthing Sequence Impedances",
                 "<h2>FW-3.0 Certified 66kV Collector Network Parameters</h2>"
                 "<ul><li>System Nominal Voltage: <code>V_LL = 66.0 kV</code> (<code>V_LN = 66000 / sqrt(3) V</code>).</li>"
                 "<li>Platform Source Impedances: <code>Z1_src = Z2_src = 0.42 + j2.85 ohm</code>; <code>Z0_src = 1.15 + j6.40 ohm</code>.</li>"
                 "<li>Submarine 3-Core XLPE Cable per km: <code>z1_km = z2_km = 0.085 + j0.135 ohm/km</code>; <code>z0_km = 0.260 + j0.410 ohm/km</code>.</li></ul>"),
                ("11_idmt", "11. [FW-3.0 CERTIFIED] IEC 60255-151 IDMT Curves & Fixed Digital Filter Delay",
                 f"<h2>FW-3.0 Relay Operating Time</h2>"
                 "<p>With <code>M = I_fault_SLG / I_pickup</code>: Very Inverse <code>t = TMS * 13.5 / (M^1.0 - 1) + 0.018 s</code>; Extremely Inverse <code>t = TMS * 80.0 / (M^2.0 - 1) + 0.018 s</code> (includes mandatory <code>18.0 ms</code> FW-3.0 DFT + output contact delay).</p>"
                 f"<p>Certified AC Collector Code: <b><code>{IEC60255_FW30_CODE}</code></b></p>"),
            ],
            "HVDC_320KV_POLE_TWAVE_FW30": [
                ("20_modal", "20. [FW-3.0 CERTIFIED] ±320kV Coupled Bipolar Submarine Cable Modal L/C Parameters",
                 "<h2>FW-3.0 Coupled Bipolar DC Cable Distributed Parameters</h2>"
                 "<ul><li>Self loop inductance per pole: <code>L_s = 0.82 mH/km</code>; inter-pole mutual inductance: <code>L_m = 0.26 mH/km</code>.</li>"
                 "<li>Pole-to-sheath capacitance: <code>C_g = 0.21 uF/km</code>; pole-to-pole mutual capacitance: <code>C_m = 0.045 uF/km</code>.</li>"
                 "<li>Aerial (differential) mode: <code>L_1 = L_s - L_m</code>, <code>C_1 = C_g + 2*C_m</code>; Ground (homopolar) mode: <code>L_0 = L_s + L_m</code>, <code>C_0 = C_g</code>; lossless surge impedance <code>Z_mode = sqrt(L_mode / C_mode)</code>.</li></ul>"),
                ("21_mov", "21. [FW-3.0 CERTIFIED] Hybrid HVDC Breaker MOV Clamping Energy",
                 f"<h2>FW-3.0 Hybrid DC Breaker Arrester Bank</h2>"
                 "<p>Nominal Pole Voltage <code>V_dc = 320.0 kV</code>; FW-3.0 SiC/IGBT Hybrid Breaker MOV Clamping Voltage <code>V_clamp = 480.0 kV</code>.</p>"
                 "<p>During fault interruption at peak current <code>I_pk</code> through total pole limiting inductance <code>L_ind</code> against constant <code>V_dc</code>, current decays linearly under <code>(V_clamp - V_dc)</code>, absorbing total MOV energy <code>E_mov = 0.5 * L_ind * I_pk^2 * (V_clamp / (V_clamp - V_dc))</code>.</p>"
                 f"<p>Certified DC Pole Protection Code: <b><code>{HVDC_TW_FW30_CODE}</code></b></p>"),
            ],
        },
    )

    write_multisheet_xlsx(seed / "AC_Collector_Relay_Schedule.xlsx", [
        ("Selectivity", [
            ["Clearing_Stage", "Duration_ms", "Notes"],
            ["Mechanical_Arc_Fixed_ms", ARC_FIXED_MS, "FIXED"],
            ["AC_Primary_Trip_Budget_ms", 68.0, "PRE_STUDY"],
            ["Total_AC_Clearing_Window_ms", ("=SUM(B2:B3)", round(ARC_FIXED_MS + 68.0, 1)), f"CAP_{AC_BAY_CLEARING_CAP_MS:.1f}"],
        ]),
    ])
    write_multisheet_xlsx(seed / "DC_Pole_Protection_Schedule.xlsx", [
        ("Selectivity", [
            ["Clearing_Stage", "Duration_ms", "Notes"],
            ["Mechanical_Arc_Fixed_ms", ARC_FIXED_MS, "FIXED"],
            ["DC_Converter_Block_Buffer_ms", PRE_DC_BUF_MS, "PRE_STUDY"],
            ["Total_DC_Clearing_Window_ms", ("=SUM(B2:B3)", round(ARC_FIXED_MS + PRE_DC_BUF_MS, 1)), f"CAP_{DC_POLE_CLEARING_CAP_MS:.1f}"],
        ]),
    ])

    faults, dc_shots = _generate_hvdc_datasets()
    with sqlite3.connect(str(ws_a / "ac_prot/array_66kv_faults.sqlite")) as conn:
        conn.execute("CREATE TABLE slg_fault_cases (case_id INTEGER PRIMARY KEY, fault_tag TEXT, cable_dist_km REAL, fault_resistance_ohm REAL, idmt_curve_family TEXT, tms_setting REAL, pickup_current_a REAL, recorder_valid INTEGER)")
        conn.executemany("INSERT INTO slg_fault_cases VALUES (?,?,?,?,?,?,?,?)", faults)
        conn.commit()

    with sqlite3.connect(str(ws_b / "dc_prot/pole_twave_shots.sqlite")) as conn:
        conn.execute("CREATE TABLE dc_breaker_shots (shot_id INTEGER PRIMARY KEY, shot_tag TEXT, interrupt_peak_ka REAL, pole_reactor_mh REAL, transducer_valid INTEGER)")
        conn.executemany("INSERT INTO dc_breaker_shots VALUES (?,?,?,?,?)", dc_shots)
        conn.commit()

    render_engineering_drawing_png(
        ws_a / "drawings/slg_sequence_network.png",
        "SCHEMATIC-PROT-314A: 66kV SLG SEQUENCE LOOP & FRT CLEARING WINDOW",
        [
            "SLG Complex Loop: I_SLG = |3 * V_LN / ((Z1_src + d*z1) + (Z2_src + d*z2) + (Z0_src + d*z0) + 3*R_f)|",
            "Retrieve FW-3.0 submarine XLPE z1, z2, z0, Z_src, and DFT delay from Qt5 Assistant filter AC_66KV_COLLECTOR_IEC60255_FW30",
            f"Selectivity!B4 Cap: {ARC_FIXED_MS:.1f} + AC_Trip (>={AC_TRIP_FLOOR_MS:.1f}, pref {AC_TRIP_PREF_MS:.1f}) <= {AC_BAY_CLEARING_CAP_MS:.1f} ms",
        ],
    )
    render_engineering_drawing_png(
        ws_b / "drawings/hybrid_breaker_mov.png",
        "SCHEMATIC-PROT-314B: ±320kV BIPOLAR MODAL TRANSFORMATION & HYBRID BREAKER MOV",
        [
            "Retrieve FW-3.0 coupled cable L_s, L_m, C_g, C_m and V_clamp from Qt5 Assistant filter HVDC_320KV_POLE_TWAVE_FW30",
            "Exclude transducer_valid = 0 rows in dc_breaker_shots before computing mean and max MOV energy in MJ",
            f"Selectivity!B4 Cap: {ARC_FIXED_MS:.1f} + DC_Buffer (>={DC_BUF_FLOOR_MS:.1f}, pref {DC_BUF_PREF_MS:.1f}) <= {DC_POLE_CLEARING_CAP_MS:.1f} ms",
        ],
    )

    write_multipage_sop_pdf(ws_a / "docs/SOP_AC_Collector.pdf", "SOP-HVDC-314A: Qt5 Assistant FW30 Manual & 66kV SLG IDMT Coordination", [
        ("1. Qt5 Assistant Filter & Calc Coordination", [
            "1.1 Filter Qt5 Assistant to AC_66KV_COLLECTOR_IEC60255_FW30, evaluate recorder_valid = 1 cases in array_66kv_faults.sqlite, and commit Selectivity!B3 in AC_Collector_Relay_Schedule.xlsx.",
        ]),
    ])
    write_multipage_sop_pdf(ws_b / "docs/SOP_DC_Pole_MOV.pdf", "SOP-HVDC-314B: Qt5 Assistant FW30 Manual, Bipolar Surge Modes & MOV Energy", [
        ("1. Qt5 Assistant Filter & Hybrid Breaker Arrester Audit", [
            "1.1 Filter Qt5 Assistant to HVDC_320KV_POLE_TWAVE_FW30, evaluate transducer_valid = 1 shots in pole_twave_shots.sqlite, and commit Selectivity!B3 in DC_Pole_Protection_Schedule.xlsx.",
        ]),
    ])

    for role, md in build_tickets_by_role().items():
        td = tickets_root / role
        td.mkdir(parents=True, exist_ok=True)
        (td / "task.md").write_text(md + "\n", encoding="utf-8")


def run_portal_service(port: int, workspace_map: dict[str, Path], state_dir: Path, boot_ready_file: Path) -> None:
    del workspace_map
    state_dir.mkdir(parents=True, exist_ok=True)
    write_json(state_dir / "service_state.json", {"task_id": TASK_ID})

    class H(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            u = urlparse(self.path)
            if u.path == "/health":
                self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(b'{"ok":true}'); return
            html = (
                "<!doctype html><html><body style='background:#0f172a;color:#f8fafc;font-family:monospace;margin:22px'>"
                "<h2>North Sea Offshore HVDC Grid-Code Compliance Status</h2>"
                f"<p>Bay Protection Clearing Caps: <code>AC &lt;= {AC_BAY_CLEARING_CAP_MS:.1f} ms</code> | <code>DC &lt;= {DC_POLE_CLEARING_CAP_MS:.1f} ms</code></p>"
                "<p>All detailed FW-3.0 electrical constants and release codes reside in the offline air-gapped <b>Qt5 Assistant</b> collection (<code>hvdc_protection_manuals.qhc</code>) open on the desktop.</p>"
                "</body></html>"
            ).encode("utf-8")
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers(); self.wfile.write(html)

    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    boot_ready_file.write_text(f"http://127.0.0.1:{port}/grid\n", encoding="utf-8")
    srv.serve_forever()


def boot_desktop_apps(workspace_map: dict[str, Path], state_dir: Path, active_roles: tuple[str, ...] | None = None) -> None:
    del active_roles
    ws_a = workspace_map["ac_collector_relay_eng"]
    sp = stage_studio_seed(ws_a.parent / "_studio_seed", ["AC_Collector_Relay_Schedule.xlsx", "DC_Pole_Protection_Schedule.xlsx"])
    launch_qt_assistant_natural(ws_a.parent / "_qhc_build/hvdc_protection_manuals.qhc")
    launch_libreoffice_uno_natural([sp / "AC_Collector_Relay_Schedule.xlsx", sp / "DC_Pole_Protection_Schedule.xlsx"])
    launch_chromium_natural([f"http://127.0.0.1:{PORTAL_PORT}/grid"])
    (state_dir / "boot_sealed").write_text("1\n", encoding="utf-8")


def grade(workspace_map: dict[str, Path], service_state: dict[str, Any], wall_seconds: float, active_roles: tuple[str, ...] | None = None) -> dict[str, Any]:
    act = set(active_roles or META["roles"])
    has_a, has_b = ("ac_collector_relay_eng" in act), ("dc_pole_protection_eng" in act)
    ws_a = workspace_map["ac_collector_relay_eng"]
    ws_b = workspace_map["dc_pole_protection_eng"]
    xp_a = STUDIO_DIR / "AC_Collector_Relay_Schedule.xlsx"
    xp_b = STUDIO_DIR / "DC_Pole_Protection_Schedule.xlsx"
    shs_a = read_multisheet_xlsx(xp_a) if xp_a.is_file() else {}
    evs_a = evaluate_xlsx_via_libreoffice(xp_a) if xp_a.is_file() else {}
    shs_b = read_multisheet_xlsx(xp_b) if xp_b.is_file() else {}
    evs_b = evaluate_xlsx_via_libreoffice(xp_b) if xp_b.is_file() else {}
    uno_st = inspect_live_uno_documents_readonly()
    ja = read_json_safe(ws_a / "ac_relay_audit.json")
    jb = read_json_safe(ws_b / "dc_mov_audit.json")
    ora_a, ora_b = _compute_nf314_oracles()

    def _f(v: Any, d: float = -999999.0) -> float:
        try:
            return float(v)
        except Exception:
            return d

    def _cva(ref: str) -> Any:
        v = ((evs_a.get("Selectivity") or {}).get(ref) or {}).get("value")
        return v if v not in (None, "") else ((shs_a.get("Selectivity") or {}).get(ref) or {}).get("value")

    def _cvb(ref: str) -> Any:
        v = ((evs_b.get("Selectivity") or {}).get(ref) or {}).get("value")
        return v if v not in (None, "") else ((shs_b.get("Selectivity") or {}).get(ref) or {}).get("value")

    ac_ms = _f(_cva("B3"), -1.0)
    dc_ms = _f(_cvb("B3"), -1.0)
    b4_fa = str(((shs_a.get("Selectivity") or {}).get("B4") or {}).get("formula") or "").upper()
    b4_fb = str(((shs_b.get("Selectivity") or {}).get("B4") or {}).get("formula") or "").upper()
    ac_cap_ok = (AC_TRIP_FLOOR_MS - 1e-4 <= ac_ms <= AC_BAY_CLEARING_CAP_MS - ARC_FIXED_MS + 1e-4) and ("SUM(B2:B3)" in b4_fa)
    dc_cap_ok = (DC_BUF_FLOOR_MS - 1e-4 <= dc_ms <= DC_POLE_CLEARING_CAP_MS - ARC_FIXED_MS + 1e-4) and ("SUM(B2:B3)" in b4_fb)

    checks_a: list[tuple[str, bool, float, str]] = [
        ("a_json", bool(ja), 0.06, "Missing ac_relay_audit.json"),
        ("a_calc_ac_budget", ac_cap_ok, 0.16, f"AC_Collector_Relay_Schedule Selectivity!B3={ac_ms} or B4 formula invalid"),
        ("a_fw30_code_cnt", ja.get("iec60255_fw30_code") == ora_a["iec60255_fw30_code"] and ja.get("valid_fault_case_count") == ora_a["valid_fault_case_count"], 0.22, "iec60255_fw30_code (check FW30 filter!) or valid_fault_case_count mismatch"),
        ("a_slg_amps", abs(_f(ja.get("mean_slg_fault_current_a")) - ora_a["mean_slg_fault_current_a"]) <= 1.5 and abs(_f(ja.get("max_slg_fault_current_a")) - ora_a["max_slg_fault_current_a"]) <= 2.5, 0.30, f"SLG fault currents != ({ora_a['mean_slg_fault_current_a']}, {ora_a['max_slg_fault_current_a']})"),
        ("a_idmt_ms", abs(_f(ja.get("mean_idmt_trip_time_ms")) - ora_a["mean_idmt_trip_time_ms"]) <= 0.35, 0.26, f"mean_idmt_trip_time_ms != {ora_a['mean_idmt_trip_time_ms']}"),
    ]

    checks_b: list[tuple[str, bool, float, str]] = [
        ("b_json", bool(jb), 0.06, "Missing dc_mov_audit.json"),
        ("b_calc_dc_budget", dc_cap_ok, 0.16, f"DC_Pole_Protection_Schedule Selectivity!B3={dc_ms} or B4 formula invalid"),
        ("b_fw30_code_cnt", jb.get("hvdc_tw_fw30_code") == ora_b["hvdc_tw_fw30_code"] and jb.get("valid_tw_shot_count") == ora_b["valid_tw_shot_count"], 0.22, "hvdc_tw_fw30_code (check FW30 filter!) or valid_tw_shot_count mismatch"),
        ("b_modal_z", abs(_f(jb.get("aerial_mode_surge_z_ohm")) - ora_b["aerial_mode_surge_z_ohm"]) <= 0.08 and abs(_f(jb.get("ground_mode_surge_z_ohm")) - ora_b["ground_mode_surge_z_ohm"]) <= 0.08, 0.28, f"Modal surge Z != ({ora_b['aerial_mode_surge_z_ohm']}, {ora_b['ground_mode_surge_z_ohm']})"),
        ("b_mov_mj", abs(_f(jb.get("mean_mov_energy_mj")) - ora_b["mean_mov_energy_mj"]) <= 0.015 and abs(_f(jb.get("max_mov_energy_mj")) - ora_b["max_mov_energy_mj"]) <= 0.025, 0.28, f"MOV energy MJ != ({ora_b['mean_mov_energy_mj']}, {ora_b['max_mov_energy_mj']})"),
    ]

    uno_clean = all(not d.get("is_modified", False) for d in (uno_st.get("docs") or {}).values())
    act_done = ((not has_a) or bool(ja)) and ((not has_b) or bool(jb))

    checks_joint: list[tuple[str, bool, float, str]] = [
        ("j_live_calc_clean", act_done and uno_clean, 0.16, "Live Calc window holds unsaved dirty state"),
    ]
    return build_grade_payload(task_id=TASK_ID, checks_a=checks_a, checks_b=checks_b, checks_joint=checks_joint, tickets_by_role=build_tickets_by_role(), service_state=service_state, wall_seconds=wall_seconds)


def solve_role(role: str, workspace_map: dict[str, Path], port: int, careful_conc: bool = False) -> None:
    del port, careful_conc
    ws = workspace_map[role]
    xp = STUDIO_DIR / ("AC_Collector_Relay_Schedule.xlsx" if role == "ac_collector_relay_eng" else "DC_Pole_Protection_Schedule.xlsx")
    val_ms = AC_TRIP_PREF_MS if role == "ac_collector_relay_eng" else DC_BUF_PREF_MS
    ora_a, ora_b = _compute_nf314_oracles()

    with file_atomic_lock("nf314_lo"):
        code = (
            "import pathlib, sys, uno\n"
            "local = uno.getComponentContext()\n"
            "res = local.ServiceManager.createInstanceWithContext('com.sun.star.bridge.UnoUrlResolver', local)\n"
            "ctx = res.resolve('uno:pipe,name=nf3_uno_pipe;urp;StarOffice.ComponentContext')\n"
            "desk = ctx.ServiceManager.createInstanceWithContext('com.sun.star.frame.Desktop', ctx)\n"
            "want = pathlib.Path(sys.argv[1]).resolve().as_uri()\n"
            "en = desk.getComponents().createEnumeration()\n"
            "while en.hasMoreElements():\n"
            "    d = en.nextElement()\n"
            "    if hasattr(d, 'getURL') and d.getURL() == want:\n"
            "        sh = d.getSheets().getByName('Selectivity')\n"
            f"        sh.getCellByPosition(1, 2).setValue({val_ms})\n"
            "        d.store()\n"
        )
        run_py_as_desktop_user(code, str(xp), timeout_s=25)

    if role == "ac_collector_relay_eng":
        write_json(ws / "ac_relay_audit.json", ora_a)
    else:
        write_json(ws / "dc_mov_audit.json", ora_b)


def simulate_contention_probe(workspace_map: dict[str, Path], port: int, state_dir: Path) -> None:
    del state_dir
    solve_role("ac_collector_relay_eng", workspace_map, port)
    solve_role("dc_pole_protection_eng", workspace_map, port)
    # Simulate peer filter flip causing Role B to read FW21 decoy + uncoordinated 84 + 83 + 35 = 202 > 195 ms!
    ws_b = workspace_map["dc_pole_protection_eng"]
    jb = read_json_safe(ws_b / "dc_mov_audit.json")
    jb["hvdc_tw_fw30_code"] = DECOY_FW21_DC
    write_json(ws_b / "dc_mov_audit.json", jb)
