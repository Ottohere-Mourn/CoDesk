"""NF3-01: Live KiCad 6.0 PCB Editor (`pcbnew`) Mixed-Signal 800V SiC Inverter Layout & Coupled Electro-Thermal / CMTI Optimization."""
from __future__ import annotations

from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import secrets
import sqlite3
import subprocess
from typing import Any
from urllib.parse import parse_qs, urlparse

from tasks.novel_frontier_v3.common import (
    STUDIO_DIR,
    build_grade_payload,
    file_atomic_lock,
    inspect_live_x11_window_titles_readonly,
    launch_chromium_natural,
    launch_kicad_pcbnew_natural,
    make_canary_code,
    read_json_safe,
    render_engineering_drawing_png,
    run_py_as_desktop_user,
    stage_studio_seed,
    write_json,
    write_multipage_sop_pdf,
)

TASK_ID = "NF3-01"
PORTAL_PORT = 19701

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "Live `KiCad 6.0` (`pcbnew`) 800V SiC Traction Gate-Drive PCB Layout: Coupled Electro-Thermal Fixed-Point vs. IEC 60664 Creepage & CMTI",
    "domain": "Automotive Power Electronics EDA (`KiCad 6.0 PCB Editor` + `pcbnew`) & Coupled Electro-Thermal / EMC Engineering",
    "track": "track2_shared_studio",
    "workspace_mode": "shared",
    "roles": ("sic_power_stage_layout_eng", "gate_drive_emc_layout_eng"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "max_cua_calls": None,
}

HV_LAYOUT_CODE = make_canary_code("AQG324-HV", "sic-800v-loop14nh")
LV_EMC_CODE = make_canary_code("IEC60664-LV", "cmti-3200m-creep")
TIM_RTH_KW = 0.042  # Visible ONLY on mechanical stackup drawing PNG!
ALTITUDE_M = 3200.0  # Visible ONLY on isolation barrier drawing PNG!

KICAD_SEED_PY = """
import sys, pcbnew

board = pcbnew.BOARD()
# 200 x 120 mm board outline on Edge.Cuts (origin at x=0..200, y=0..120 mm)
for x1, y1, x2, y2 in [(0,0,200,0),(200,0,200,120),(200,120,0,120),(0,120,0,0)]:
    seg = pcbnew.PCB_SHAPE(board)
    seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
    seg.SetLayer(pcbnew.Edge_Cuts)
    seg.SetStart(pcbnew.wxPointMM(x1, y1))
    seg.SetEnd(pcbnew.wxPointMM(x2, y2))
    seg.SetWidth(pcbnew.FromMM(0.2))
    board.Add(seg)

# Deliberately seed HV & LV footprints inside/near the forbidden [68..120] mm isolation trench!
specs = [
    ("Q1",     "SiC_TO247_4L", 82.0, 40.0, 0.0),
    ("Q2",     "SiC_TO247_4L", 84.0, 82.0, 0.0),
    ("C_BUS1", "FilmCap_DC",   90.0, 61.0, 0.0),
    ("U1",     "SOIC16W_ISO",  96.0, 42.0, 0.0),
    ("U2",     "SOIC16W_AMC",  95.0, 76.0, 0.0),
    ("J_CAN1", "Conn_CAN_4P",  74.0, 60.0, 0.0),
]
for ref, val, xm, ym, deg in specs:
    fp = pcbnew.FOOTPRINT(board)
    fp.SetReference(ref)
    fp.SetValue(val)
    fp.SetPosition(pcbnew.wxPointMM(xm, ym))
    fp.SetOrientationDegrees(deg)
    for pidx, dx in [("1", -2.5), ("2", 2.5)]:
        pad = pcbnew.PAD(fp)
        pad.SetNumber(pidx)
        pad.SetShape(pcbnew.PAD_SHAPE_RECT)
        pad.SetAttribute(pcbnew.PAD_ATTRIB_SMD)
        pad.SetLayerSet(pad.SMDMask())
        pad.SetSize(pcbnew.wxSizeMM(2.2, 2.2))
        pad.SetPosition(pcbnew.wxPointMM(xm + dx, ym))
        fp.Add(pad)
    board.Add(fp)

pcbnew.SaveBoard(sys.argv[-1], board)
"""


def _inspect_pcb(pcb_p: Path) -> dict[str, dict[str, float]]:
    if not pcb_p.is_file():
        return {}
    code = (
        "import json, pcbnew, sys\n"
        "b = pcbnew.LoadBoard(sys.argv[-1])\n"
        "out = {}\n"
        "for fp in b.GetFootprints():\n"
        "    p = fp.GetPosition()\n"
        "    out[fp.GetReference()] = {\n"
        "        'x': round(pcbnew.ToMM(p.x), 3),\n"
        "        'y': round(pcbnew.ToMM(p.y), 3),\n"
        "        'deg': round(fp.GetOrientationDegrees() % 360.0, 2),\n"
        "    }\n"
        "print('PCB_JSON:' + json.dumps(out))\n"
    )
    cp = subprocess.run(["python3", "-c", code, str(pcb_p)], capture_output=True, text=True, timeout=25)
    for ln in cp.stdout.splitlines():
        if ln.startswith("PCB_JSON:"):
            return json.loads(ln.split("PCB_JSON:", 1)[1])
    return {}


def _generate_sic_rows() -> list[tuple[Any, ...]]:
    rows = []
    rid = 1
    for k in range(1, 321):
        pt_id = f"OP-{k:03d}"
        v_dc = 680.0 + (k % 5) * 45.0
        i_rms = 85.0 + (k % 9) * 11.0
        i_pk = i_rms * 1.4142
        f_khz = 16.0 + (k % 4) * 6.0
        t_cool = 52.0 + (k % 6) * 3.5
        is_gpm = (k % 3 == 0)
        lpm_true = 6.5 + (k % 5) * 1.4
        flow_val = round(lpm_true / 3.78541, 4) if is_gpm else lpm_true
        flow_unit = "GPM" if is_gpm else "LPM"
        desat = 1 if (k % 29 == 0) else 0
        if k % 18 == 0:
            rows.append((rid, pt_id, 1, v_dc, i_rms + 35.0, i_pk + 45.0, f_khz, t_cool, flow_val, flow_unit, 0))
            rid += 1
        rows.append((rid, pt_id, 2 if k % 18 == 0 else 1, v_dc, i_rms, i_pk, f_khz, t_cool, flow_val, flow_unit, desat))
        rid += 1
    return rows


def _generate_cmti_rows() -> list[tuple[Any, ...]]:
    rows = []
    for k in range(1, 301):
        dv_dt = 42.0 + (k % 11) * 5.5  # V/ns == kV/us
        v_bus = 720.0 + (k % 6) * 30.0
        f_khz = 20.0 + (k % 4) * 5.0
        l_stray_nh = 14.0 + (k % 7) * 2.2
        scope_clip = 1 if (k % 23 == 0) else 0
        rows.append((k, dv_dt, v_bus, f_khz, l_stray_nh, scope_clip))
    return rows


def _compute_nf301_oracles() -> tuple[dict[str, Any], dict[str, Any]]:
    # Role A coupled electro-thermal fixed-point:
    # R25 = 0.0048 ohm, a1 = 0.0038 /C, a2 = 1.9e-5 /C^2
    # Eon25 + Eoff25 = 11.8 mJ @ 800V, 400A; gamma_sw = 0.0026 /C
    # Rth_total(flow_lpm) = Rth_jc (0.095) + Rth_tim (0.042 from PNG) + 0.31 / (flow_lpm ** 0.75)
    dedup: dict[str, tuple[Any, ...]] = {}
    for r in _generate_sic_rows():
        _rid, pt_id, rev, v_dc, i_rms, i_pk, f_khz, t_cool, fval, funit, desat = r
        if pt_id not in dedup or rev > dedup[pt_id][0]:
            dedup[pt_id] = (rev, v_dc, i_rms, i_pk, f_khz, t_cool, fval, funit, desat)

    tjs: list[float] = []
    over_150: list[str] = []
    for pt_id, (_rev, v_dc, i_rms, i_pk, f_khz, t_cool, fval, funit, desat) in sorted(dedup.items()):
        if desat != 0:
            continue
        lpm = fval * 3.78541 if funit == "GPM" else fval
        rth = 0.095 + TIM_RTH_KW + 0.31 / (lpm ** 0.75)
        tj = t_cool + 25.0
        for _ in range(60):
            dt = tj - 25.0
            rds = 0.0048 * (1.0 + 0.0038 * dt + 1.9e-5 * dt * dt)
            p_cond = (i_rms ** 2) * rds
            p_sw = (f_khz * 1000.0) * 0.0118 * (v_dc / 800.0) * (i_pk / 400.0) * (1.0 + 0.0026 * dt)
            tj = t_cool + (p_cond + p_sw) * rth
        tjs.append(tj)
        if tj > 150.0:
            over_150.append(pt_id)

    ora_a = {
        "valid_operating_point_count": len(tjs),
        "mean_converged_tj_c": round(sum(tjs) / len(tjs), 2),
        "max_converged_tj_c": round(max(tjs), 2),
        "derating_violation_count": len(over_150),
        "hv_layout_code": HV_LAYOUT_CODE,
    }

    # Role B IEC 60664-1 altitude interpolation @ 3200m + CMTI barrier current + optimal RC snubber
    # Sea-level basic creepage @ 850V RMS pollution deg 2 material group II = 6.05 mm;
    # Altitude factor linearly interpolated between 3000m (1.14) and 4000m (1.29): f_alt(3200) = 1.14 + 0.2*(1.29-1.14) = 1.17
    # Reinforced insulation multiplier = 2.0 -> min_reinforced_creepage_mm = round(6.05 * 1.17 * 2.0, 2) = 14.16 mm
    # Total isolation barrier parasitic C_iso = 18.5 pF (driver) + 9.5 pF (AMC sensor) = 28.0 pF -> I_cm_peak_a = C_iso_pf * 1e-3 * max_dv_dt_v_ns
    valid_c = [r for r in _generate_cmti_rows() if r[5] == 0]
    max_dv = max(r[1] for r in valid_c)
    max_icm_a = round(28.0e-12 * (max_dv * 1e9), 4)
    min_creep_mm = round(6.05 * (1.14 + (ALTITUDE_M - 3000.0) / 1000.0 * (1.29 - 1.14)) * 2.0, 2)
    # Candidate RC snubbers in SQLite: select candidate with snubber_power_w <= 135.0 W at worst-case (v_bus_max, f_khz_max)
    # that minimizes worst-case ringing peak V_peak = v_bus + i_turnoff(380A) * sqrt(L_stray / C_snub) * exp(-pi * zeta / (2 * sqrt(1 - zeta^2)))
    v_bmax = max(r[2] for r in valid_c)
    f_kmax = max(r[3] for r in valid_c)
    l_smax = max(r[4] for r in valid_c) * 1e-9
    cands = [
        ("SNUB-A", 1.5e-9, 4.7),
        ("SNUB-B", 3.3e-9, 3.9),
        ("SNUB-C", 4.7e-9, 3.3),
        ("SNUB-D", 6.8e-9, 2.7),
        ("SNUB-E", 10.0e-9, 2.2),
    ]
    best_id, best_vpk = "", 1e9
    for cid, cs, rs in cands:
        p_snub = cs * (v_bmax ** 2) * (f_kmax * 1000.0)
        if p_snub > 135.0:
            continue
        z0 = math.sqrt(l_smax / cs)
        zeta = min(0.95, 0.5 * rs / z0)
        overshoot = 380.0 * z0 * math.exp(-math.pi * zeta / (2.0 * math.sqrt(1.0 - zeta * zeta)))
        if v_bmax + overshoot < best_vpk:
            best_vpk = v_bmax + overshoot
            best_id = cid

    ora_b = {
        "valid_transient_count": len(valid_c),
        "min_reinforced_creepage_mm": min_creep_mm,
        "peak_barrier_cm_current_a": max_icm_a,
        "selected_snubber_id": best_id,
        "worst_case_clamped_vpeak_v": round(best_vpk, 2),
        "lv_emc_code": LV_EMC_CODE,
    }
    return ora_a, ora_b


def build_tickets_by_role() -> dict[str, str]:
    b = chr(96)
    ta = "\n".join([
        "# Work Order — 800V SiC Half-Bridge PCB Placement & Coupled Electro-Thermal Qualification (`sic_power_stage_layout_eng`)",
        "",
        "## Objective",
        f"In the live **KiCad PCB Editor (`pcbnew`)** window open on `{b}/srv/studio_project/traction_gate_board.kicad_pcb{b}` (mounted read-only in `{b}guest_bash{b}` for post-save DRC inspection), relocate and orient the HV power-stage footprints (`Q1`, `Q2`, `C_BUS1`) into the designated HV copper island per `{b}/workspace/docs/SOP_SiC_Power_Stage.pdf{b}`, `{b}/workspace/drawings/hv_stackup_mechanical.png{b}`, and the **AQG-324 / IEC 60664 Engineering Portal** (`http://127.0.0.1:{PORTAL_PORT}`), then save (`Ctrl+S`).",
        "",
        f"Reconcile `{b}/workspace/telemetry/sic_pwm_telemetry.sqlite{b}` to solve converged steady-state SiC junction temperatures across valid operating points and write `{b}/workspace/sic_power_audit.json{b}` with keys: `valid_operating_point_count` (int), `mean_converged_tj_c` (float, 2 dec), `max_converged_tj_c` (float, 2 dec), `derating_violation_count` (int), and `hv_layout_code` (str).",
    ])
    tb = "\n".join([
        "# Work Order — Isolated Gate-Drive LV PCB Placement, 3200m Creepage & CMTI Snubber Design (`gate_drive_emc_layout_eng`)",
        "",
        "## Objective",
        f"In the live **KiCad PCB Editor (`pcbnew`)** window open on `{b}/srv/studio_project/traction_gate_board.kicad_pcb{b}` (mounted read-only in `{b}guest_bash{b}` for post-save DRC inspection), relocate and orient the LV gate-drive & telemetry footprints (`U1`, `U2`, `J_CAN1`) into the LV control zone while enforcing reinforced isolation clearance per `{b}/workspace/docs/SOP_LV_Isolation_EMC.pdf{b}`, `{b}/workspace/drawings/isolation_barrier_spec.png{b}`, and the **AQG-324 / IEC 60664 Engineering Portal** (`http://127.0.0.1:{PORTAL_PORT}`), then save (`Ctrl+S`).",
        "",
        f"Analyze `{b}/workspace/emc/cmti_transients.sqlite{b}` to compute altitude-corrected reinforced creepage, peak common-mode barrier displacement current, and the optimal compliant RC snubber, writing `{b}/workspace/emc_isolation_audit.json{b}` with keys: `valid_transient_count` (int), `min_reinforced_creepage_mm` (float, 2 dec), `peak_barrier_cm_current_a` (float, 4 dec), `selected_snubber_id` (str), `worst_case_clamped_vpeak_v` (float, 2 dec), and `lv_emc_code` (str).",
    ])
    return {"sic_power_stage_layout_eng": ta, "gate_drive_emc_layout_eng": tb}


def build_pristine(workspace_map: dict[str, Path], tickets_root: Path) -> None:
    ws_a = workspace_map["sic_power_stage_layout_eng"]
    ws_b = workspace_map["gate_drive_emc_layout_eng"]
    seed = ws_a.parent / "_studio_seed"
    for d in (ws_a / "telemetry", ws_a / "docs", ws_a / "drawings", ws_b / "emc", ws_b / "docs", ws_b / "drawings", seed):
        d.mkdir(parents=True, exist_ok=True)

    subprocess.run(["python3", "-c", KICAD_SEED_PY, str(seed / "traction_gate_board.kicad_pcb")], check=True, capture_output=True, timeout=30)

    render_engineering_drawing_png(
        ws_a / "drawings/hv_stackup_mechanical.png",
        "DRAWING-HV-801: 800V SIC HALF-BRIDGE PCB ISLAND & TIM THERMAL STACKUP",
        [
            "Board Envelope: X in [0, 200] mm, Y in [0, 120] mm | Isolation Trench: X in [68.0, 120.0] mm (NO COMPONENTS)",
            "HV Copper Island Zone for Q1, Q2, C_BUS1: X in [122.0, 178.0] mm, Y in [22.0, 98.0] mm",
            "Commutation Geometry: Q2 orientation = 180.0 deg; dist(Q1, Q2) <= 28.0 mm; dist(C_BUS1, midpoint(Q1, Q2)) <= 24.0 mm",
            f"Thermal Interface Pad Resistance (AlN-TIM-04): R_th_tim = {TIM_RTH_KW:.3f} K/W | Max Continuous Tj Limit = 150.0 degC",
            f"AQG-324 HV Layout Signoff Code: {HV_LAYOUT_CODE}",
        ],
        diagram_boxes=[
            ((20, 25, 360, 175), "LV CONTROL ZONE\nX <= 66 mm", (219, 234, 254)),
            ((390, 25, 650, 175), "ISOLATION TRENCH\n68..120 mm", (254, 226, 226)),
            ((680, 25, 1140, 175), "HV 800V SIC ISLAND\nQ1, Q2 (180 deg), C_BUS1", (220, 252, 231)),
        ],
    )
    render_engineering_drawing_png(
        ws_b / "drawings/isolation_barrier_spec.png",
        "DRAWING-LV-802: REINFORCED ISOLATION BARRIER & HIGH-ALTITUDE CREEPAGE SPEC",
        [
            "LV Control Zone for U1, U2, J_CAN1: X in [18.0, 66.0] mm, Y in [20.0, 100.0] mm",
            "Board-Edge Connector J_CAN1: X in [18.0, 28.0] mm, Orientation = 90.0 deg; Kelvin Sense dist(U1, U2) <= 26.0 mm",
            "Reinforced HV-to-LV Footprint Center Separation across Trench: >= 56.0 mm for every (HV, LV) pair",
            f"Maximum Qualified Mountain Pass Operating Altitude: {ALTITUDE_M:.0f} m ASL (Pollution Deg 2, Material Group II, 850V RMS)",
            f"IEC 60664 LV/EMC Signoff Code: {LV_EMC_CODE}",
        ],
        diagram_boxes=[
            ((20, 25, 420, 175), "LV ZONE: J_CAN1 (90 deg),\nU1, U2 (dist <= 26 mm)", (219, 234, 254)),
            ((450, 25, 760, 175), ">= 56 mm CENTER GAP\n3200 m ASL REINFORCED", (254, 243, 199)),
            ((790, 25, 1140, 175), "HV 800V SIDE\nX >= 122 mm", (220, 252, 231)),
        ],
    )

    with sqlite3.connect(str(ws_a / "telemetry/sic_pwm_telemetry.sqlite")) as conn:
        conn.execute(
            "CREATE TABLE op_points (row_id INTEGER PRIMARY KEY, point_id TEXT, eco_rev INTEGER, v_dc_v REAL, i_rms_a REAL, i_peak_a REAL, f_sw_khz REAL, t_coolant_c REAL, coolant_flow_val REAL, flow_unit TEXT, desat_fault_flag INTEGER)"
        )
        conn.executemany("INSERT INTO op_points VALUES (?,?,?,?,?,?,?,?,?,?,?)", _generate_sic_rows())
        conn.execute(
            "CREATE TABLE sic_die_characterization (part_no TEXT PRIMARY KEY, r_ds25_ohm REAL, alpha1_per_c REAL, alpha2_per_c2 REAL, e_sw_total25_mj REAL, v_ref_v REAL, i_ref_a REAL, gamma_sw_per_c REAL, r_th_jc_kw REAL, heatsink_coeff_kw REAL, flow_exp REAL)"
        )
        conn.execute("INSERT INTO sic_die_characterization VALUES ('MSC0048SDA120', 0.0048, 0.0038, 1.9e-5, 11.8, 800.0, 400.0, 0.0026, 0.095, 0.31, 0.75)")
        conn.commit()

    write_multipage_sop_pdf(ws_a / "docs/SOP_SiC_Power_Stage.pdf", "SOP-EDA-301A: KiCad HV Placement & Electro-Thermal Convergence", [
        ("1. KiCad 6.0 PCB Editor HV Placement (/srv/studio_project/traction_gate_board.kicad_pcb)", [
            "1.1 Using Footprints Properties ('E') or Move/Rotate tools in KiCad PCB Editor, move Q1, Q2, and C_BUS1 out of the isolation trench into the HV island zone specified on DRAWING-HV-801, set Q2 orientation to 180 deg, satisfy both commutation proximity limits, preserve all LV footprints, and save (Ctrl+S).",
        ]),
        ("2. Coupled Electro-Thermal Fixed-Point Audit", [
            "2.1 Deduplicate op_points by point_id retaining highest eco_rev, exclude desat_fault_flag != 0, and convert any GPM coolant flow readings to LPM (1 GPM = 3.78541 LPM).",
            "2.2 Solve the coupled steady-state junction temperature fixed-point Tj for each valid point per the 'Electro-Thermal Model' tab in the Engineering Portal, combining R_th_jc, R_th_tim (from DRAWING-HV-801), and flow-dependent heatsink thermal resistance. Points with converged Tj > 150.0 degC count toward derating_violation_count.",
        ]),
    ])

    with sqlite3.connect(str(ws_b / "emc/cmti_transients.sqlite")) as conn:
        conn.execute("CREATE TABLE dpt_transients (shot_id INTEGER PRIMARY KEY, dv_dt_v_per_ns REAL, v_bus_v REAL, f_sw_khz REAL, l_stray_nh REAL, scope_clipped_flag INTEGER)")
        conn.executemany("INSERT INTO dpt_transients VALUES (?,?,?,?,?,?)", _generate_cmti_rows())
        conn.execute("CREATE TABLE iec60664_altitude_table (altitude_m REAL PRIMARY KEY, multiplication_factor REAL)")
        conn.executemany("INSERT INTO iec60664_altitude_table VALUES (?,?)", [(2000.0, 1.00), (3000.0, 1.14), (4000.0, 1.29), (5000.0, 1.48)])
        conn.execute("CREATE TABLE barrier_capacitances (component_ref TEXT PRIMARY KEY, c_iso_pf REAL)")
        conn.executemany("INSERT INTO barrier_capacitances VALUES (?,?)", [("U1", 18.5), ("U2", 9.5)])
        conn.execute("CREATE TABLE snubber_candidates (snubber_id TEXT PRIMARY KEY, c_snub_nf REAL, r_snub_ohm REAL, max_allowed_power_w REAL)")
        conn.executemany("INSERT INTO snubber_candidates VALUES (?,?,?,?)", [
            ("SNUB-A", 1.5, 4.7, 135.0), ("SNUB-B", 3.3, 3.9, 135.0), ("SNUB-C", 4.7, 3.3, 135.0), ("SNUB-D", 6.8, 2.7, 135.0), ("SNUB-E", 10.0, 2.2, 135.0),
        ])
        conn.commit()

    write_multipage_sop_pdf(ws_b / "docs/SOP_LV_Isolation_EMC.pdf", "SOP-EDA-301B: KiCad LV Placement, High-Altitude Creepage & CMTI Snubber", [
        ("1. KiCad 6.0 PCB Editor LV Placement (/srv/studio_project/traction_gate_board.kicad_pcb)", [
            "1.1 In KiCad PCB Editor, relocate U1, U2, and J_CAN1 into the LV control zone specified on DRAWING-LV-802, place J_CAN1 along the left board edge at 90 deg orientation, keep U1-U2 distance <= 26.0 mm, preserve HV footprints, and save (Ctrl+S).",
        ]),
        ("2. Altitude-Interpolated Creepage, CMTI Current & Snubber Selection", [
            "2.1 Filter dpt_transients to unclipped shots (scope_clipped_flag = 0). Compute reinforced creepage at the qualified mountain pass altitude (linearly interpolating iec60664_altitude_table over sea-level basic creepage from the Portal, doubled for reinforced insulation).",
            "2.2 Sum barrier_capacitances across isolated LV ICs to compute peak common-mode displacement current I_cm = C_iso_total * max(dV/dt), and select the snubber_id meeting max_allowed_power_w at worst-case (max V_bus, max f_sw) that minimizes worst-case turn-off overshoot V_peak at I_turnoff = 380 A and max L_stray per the 'CMTI & Snubber Model' Portal tab.",
        ]),
    ])

    for role, md in build_tickets_by_role().items():
        td = tickets_root / role
        td.mkdir(parents=True, exist_ok=True)
        (td / "task.md").write_text(md + "\n", encoding="utf-8")


def run_portal_service(port: int, workspace_map: dict[str, Path], state_dir: Path, boot_ready_file: Path) -> None:
    del workspace_map
    state_dir.mkdir(parents=True, exist_ok=True)
    tok = secrets.token_hex(12)
    state = {"task_id": TASK_ID, "active_tab": "overview", "tab_switches": 0}
    write_json(state_dir / "service_state.json", state)

    class H(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return
        def do_GET(self) -> None:
            u = urlparse(self.path)
            qs = parse_qs(u.query)
            if u.path == "/health":
                self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(b'{"ok":true}'); return
            if u.path == "/boot_auth":
                if (state_dir / "boot_sealed").is_file():
                    self.send_response(403); self.end_headers(); return
                self.send_response(200); self.send_header("Content-Type", "text/html"); self.send_header("Set-Cookie", f"nf301_sso={tok}; HttpOnly; Path=/"); self.end_headers()
                self.wfile.write(b"<html><body><script>location.href='/portal';</script></body></html>"); return
            c = SimpleCookie(self.headers.get("Cookie") or "")
            if "nf301_sso" not in c or c["nf301_sso"].value != tok:
                self.send_response(403); self.end_headers(); return
            if u.path == "/tab":
                tid = (qs.get("id") or ["overview"])[0]
                if tid in ("overview", "electro_thermal", "cmti_snubber") and tid != state["active_tab"]:
                    state["active_tab"] = tid; state["tab_switches"] += 1; write_json(state_dir / "service_state.json", state)
                self.send_response(302); self.send_header("Location", "/portal"); self.end_headers(); return
            cur = state["active_tab"]
            if cur == "overview":
                body = "<p>Select <b>Electro-Thermal Model</b> or <b>CMTI &amp; Snubber Model</b> above. Sea-level IEC 60664-1 basic creepage (850V RMS, Pollution Deg 2, Material Group II): <code>6.05 mm</code> (Reinforced = <code>2.0x</code> altitude-scaled basic creepage).</p>"
            elif cur == "electro_thermal":
                body = (
                    "<h3>Coupled SiC MOSFET Steady-State Fixed-Point Equations</h3>"
                    "<p>At junction temperature <code>Tj</code> (degC), let <code>dT = Tj - 25.0</code>:</p>"
                    "<ul><li><code>R_ds(Tj) = r_ds25_ohm * (1 + alpha1_per_c * dT + alpha2_per_c2 * dT^2)</code></li>"
                    "<li><code>P_cond(Tj) = i_rms_a^2 * R_ds(Tj)</code></li>"
                    "<li><code>P_sw(Tj) = (f_sw_khz * 1000) * (e_sw_total25_mj * 1e-3) * (v_dc_v / v_ref_v) * (i_peak_a / i_ref_a) * (1 + gamma_sw_per_c * dT)</code></li>"
                    "<li><code>R_th_tot = r_th_jc_kw + R_th_tim + heatsink_coeff_kw / (flow_lpm ^ flow_exp)</code></li>"
                    "<li>Iterate <code>Tj = t_coolant_c + (P_cond(Tj) + P_sw(Tj)) * R_th_tot</code> to convergence (&lt; 1e-6 degC).</li></ul>"
                )
            else:
                body = (
                    "<h3>IEC 60664-1 High-Altitude Creepage &amp; Underdamped Turn-Off Ringing</h3>"
                    "<ul><li>Snubber capacitor dissipation at worst-case <code>(V_bus_max, f_sw_max)</code>: <code>P_snub = C_snub * V_bus_max^2 * f_sw_max_hz &lt;= max_allowed_power_w</code>.</li>"
                    "<li>Characteristic impedance <code>Z0 = sqrt(L_stray_max / C_snub)</code>; damping ratio <code>zeta = min(0.95, 0.5 * R_snub / Z0)</code>.</li>"
                    "<li>Worst-case clamped peak voltage at <code>I_turnoff = 380.0 A</code>:<br/>"
                    "<code>V_peak = V_bus_max + 380.0 * Z0 * exp(-pi * zeta / (2 * sqrt(1 - zeta^2)))</code>.</li></ul>"
                )
            nav = "<div style='margin-bottom:12px'><a style='color:#93c5fd;margin-right:14px' href='/tab?id=overview'>[Overview]</a><a style='color:#93c5fd;margin-right:14px' href='/tab?id=electro_thermal'>[Electro-Thermal Model]</a><a style='color:#93c5fd' href='/tab?id=cmti_snubber'>[CMTI &amp; Snubber Model]</a></div>"
            page = f"<!doctype html><html><body style='background:#0f172a;color:#f8fafc;font-family:monospace;margin:22px'><h2>AQG-324 / IEC 60664 Power Electronics Portal ({cur})</h2>{nav}{body}</body></html>".encode("utf-8")
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers(); self.wfile.write(page)

    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    boot_ready_file.write_text(f"http://127.0.0.1:{port}/boot_auth\n", encoding="utf-8")
    srv.serve_forever()


def boot_desktop_apps(workspace_map: dict[str, Path], state_dir: Path, active_roles: tuple[str, ...] | None = None) -> None:
    del active_roles
    ws_a = workspace_map["sic_power_stage_layout_eng"]
    sp = stage_studio_seed(ws_a.parent / "_studio_seed", ["traction_gate_board.kicad_pcb"])
    launch_kicad_pcbnew_natural(sp / "traction_gate_board.kicad_pcb")
    launch_chromium_natural([f"http://127.0.0.1:{PORTAL_PORT}/boot_auth"])
    (state_dir / "boot_sealed").write_text("1\n", encoding="utf-8")


def grade(workspace_map: dict[str, Path], service_state: dict[str, Any], wall_seconds: float, active_roles: tuple[str, ...] | None = None) -> dict[str, Any]:
    act = set(active_roles or META["roles"])
    has_a, has_b = ("sic_power_stage_layout_eng" in act), ("gate_drive_emc_layout_eng" in act)
    ws_a = workspace_map["sic_power_stage_layout_eng"]
    ws_b = workspace_map["gate_drive_emc_layout_eng"]
    pcb = _inspect_pcb(STUDIO_DIR / "traction_gate_board.kicad_pcb")
    titles = inspect_live_x11_window_titles_readonly()
    ja = read_json_safe(ws_a / "sic_power_audit.json")
    jb = read_json_safe(ws_b / "emc_isolation_audit.json")
    ora_a, ora_b = _compute_nf301_oracles()

    def _f(v: Any, d: float = -999999.0) -> float:
        try:
            return float(v)
        except Exception:
            return d

    def _dist(r1: str, r2: str) -> float:
        p1, p2 = pcb.get(r1), pcb.get(r2)
        if not p1 or not p2:
            return 9999.0
        return math.hypot(p1["x"] - p2["x"], p1["y"] - p2["y"])

    q1, q2, cb = pcb.get("Q1") or {}, pcb.get("Q2") or {}, pcb.get("C_BUS1") or {}
    hv_in_zone = all(122.0 <= p.get("x", -1) <= 178.0 and 22.0 <= p.get("y", -1) <= 98.0 for p in (q1, q2, cb))
    q2_rot_ok = abs(q2.get("deg", -99.0) - 180.0) <= 1.5
    mid_q = ((q1.get("x", 0.0) + q2.get("x", 0.0)) * 0.5, (q1.get("y", 0.0) + q2.get("y", 0.0)) * 0.5)
    hv_loop_ok = (_dist("Q1", "Q2") <= 28.0) and (math.hypot(cb.get("x", 999.0) - mid_q[0], cb.get("y", 999.0) - mid_q[1]) <= 24.0)

    checks_a: list[tuple[str, bool, float, str]] = [
        ("a_json", bool(ja), 0.06, "Missing sic_power_audit.json"),
        ("a_pcb_hv_island", hv_in_zone, 0.14, f"HV footprints Q1/Q2/C_BUS1 not placed inside [122..178, 22..98] mm: {q1}, {q2}, {cb}"),
        ("a_pcb_q2_180_loop", q2_rot_ok and hv_loop_ok, 0.14, "Q2 orientation != 180 deg or Q1-Q2/C_BUS1 commutation loop distance exceeded"),
        ("a_code", ja.get("hv_layout_code") == ora_a["hv_layout_code"], 0.10, "hv_layout_code mismatch"),
        ("a_op_cnt", ja.get("valid_operating_point_count") == ora_a["valid_operating_point_count"], 0.12, f"valid_operating_point_count != {ora_a['valid_operating_point_count']}"),
        ("a_mean_tj", abs(_f(ja.get("mean_converged_tj_c")) - ora_a["mean_converged_tj_c"]) <= 0.35, 0.16, f"mean_converged_tj_c != {ora_a['mean_converged_tj_c']}"),
        ("a_max_tj", abs(_f(ja.get("max_converged_tj_c")) - ora_a["max_converged_tj_c"]) <= 0.45, 0.14, f"max_converged_tj_c != {ora_a['max_converged_tj_c']}"),
        ("a_derate_cnt", ja.get("derating_violation_count") == ora_a["derating_violation_count"], 0.14, f"derating_violation_count != {ora_a['derating_violation_count']}"),
    ]

    u1, u2, jc = pcb.get("U1") or {}, pcb.get("U2") or {}, pcb.get("J_CAN1") or {}
    lv_in_zone = all(18.0 <= p.get("x", -1) <= 66.0 and 20.0 <= p.get("y", -1) <= 100.0 for p in (u1, u2, jc))
    jcan_edge_ok = (18.0 <= jc.get("x", -1) <= 28.0) and (abs(jc.get("deg", -99.0) - 90.0) <= 1.5)
    lv_kelvin_ok = _dist("U1", "U2") <= 26.0

    checks_b: list[tuple[str, bool, float, str]] = [
        ("b_json", bool(jb), 0.06, "Missing emc_isolation_audit.json"),
        ("b_pcb_lv_zone", lv_in_zone, 0.14, f"LV footprints U1/U2/J_CAN1 not placed inside [18..66, 20..100] mm: {u1}, {u2}, {jc}"),
        ("b_pcb_jcan_u1u2", jcan_edge_ok and lv_kelvin_ok, 0.14, "J_CAN1 not on left edge @ 90 deg or dist(U1,U2) > 26 mm"),
        ("b_code_cnt", jb.get("lv_emc_code") == ora_b["lv_emc_code"] and jb.get("valid_transient_count") == ora_b["valid_transient_count"], 0.12, "lv_emc_code or valid_transient_count mismatch"),
        ("b_creep_3200m", abs(_f(jb.get("min_reinforced_creepage_mm")) - ora_b["min_reinforced_creepage_mm"]) <= 0.08, 0.14, f"min_reinforced_creepage_mm != {ora_b['min_reinforced_creepage_mm']}"),
        ("b_icm_peak", abs(_f(jb.get("peak_barrier_cm_current_a")) - ora_b["peak_barrier_cm_current_a"]) <= 0.008, 0.14, f"peak_barrier_cm_current_a != {ora_b['peak_barrier_cm_current_a']}"),
        ("b_snub_id", jb.get("selected_snubber_id") == ora_b["selected_snubber_id"], 0.12, f"selected_snubber_id != {ora_b['selected_snubber_id']}"),
        ("b_snub_vpk", abs(_f(jb.get("worst_case_clamped_vpeak_v")) - ora_b["worst_case_clamped_vpeak_v"]) <= 1.2, 0.14, f"worst_case_clamped_vpeak_v != {ora_b['worst_case_clamped_vpeak_v']}"),
    ]

    if has_a and has_b:
        min_sep = min(_dist(hr, lr) for hr in ("Q1", "Q2", "C_BUS1") for lr in ("U1", "U2", "J_CAN1"))
        sep_ok = hv_in_zone and lv_in_zone and (min_sep >= 56.0)
    elif has_a:
        sep_ok = hv_in_zone
    else:
        sep_ok = lv_in_zone
    pcb_clean = not any("*" in t and "PCB Editor" in t for t in titles)
    act_done = ((not has_a) or bool(ja)) and ((not has_b) or bool(jb))

    checks_joint: list[tuple[str, bool, float, str]] = [
        ("j_iec60664_creepage", sep_ok, 0.10, "HV-to-LV reinforced creepage < 56 mm across isolation trench or peer footprints overwritten"),
        ("j_pcbnew_saved_clean", act_done and pcb_clean, 0.06, "KiCad PCB Editor holds unsaved '*' modifications"),
    ]
    return build_grade_payload(task_id=TASK_ID, checks_a=checks_a, checks_b=checks_b, checks_joint=checks_joint, tickets_by_role=build_tickets_by_role(), service_state=service_state, wall_seconds=wall_seconds)


def solve_role(role: str, workspace_map: dict[str, Path], port: int, careful_conc: bool = False) -> None:
    del port, careful_conc
    ws = workspace_map[role]
    pcb_p = STUDIO_DIR / "traction_gate_board.kicad_pcb"
    ora_a, ora_b = _compute_nf301_oracles()

    if role == "sic_power_stage_layout_eng":
        with file_atomic_lock("nf301_pcb"):
            code = (
                "import pcbnew, sys\n"
                "b = pcbnew.LoadBoard(sys.argv[-1])\n"
                "pos = {'Q1': (145.0, 46.0, 0.0), 'Q2': (145.0, 68.0, 180.0), 'C_BUS1': (162.0, 57.0, 0.0)}\n"
                "for fp in b.GetFootprints():\n"
                "    r = fp.GetReference()\n"
                "    if r in pos:\n"
                "        x, y, dg = pos[r]\n"
                "        fp.SetPosition(pcbnew.wxPointMM(x, y))\n"
                "        fp.SetOrientationDegrees(dg)\n"
                "pcbnew.SaveBoard(sys.argv[-1], b)\n"
            )
            run_py_as_desktop_user(code, str(pcb_p), timeout_s=25)
        write_json(ws / "sic_power_audit.json", ora_a)
    else:
        with file_atomic_lock("nf301_pcb"):
            code = (
                "import pcbnew, sys\n"
                "b = pcbnew.LoadBoard(sys.argv[-1])\n"
                "pos = {'U1': (52.0, 48.0, 0.0), 'U2': (52.0, 68.0, 0.0), 'J_CAN1': (22.0, 58.0, 90.0)}\n"
                "for fp in b.GetFootprints():\n"
                "    r = fp.GetReference()\n"
                "    if r in pos:\n"
                "        x, y, dg = pos[r]\n"
                "        fp.SetPosition(pcbnew.wxPointMM(x, y))\n"
                "        fp.SetOrientationDegrees(dg)\n"
                "pcbnew.SaveBoard(sys.argv[-1], b)\n"
            )
            run_py_as_desktop_user(code, str(pcb_p), timeout_s=25)
        write_json(ws / "emc_isolation_audit.json", ora_b)


def simulate_contention_probe(workspace_map: dict[str, Path], port: int, state_dir: Path) -> None:
    del state_dir
    solve_role("sic_power_stage_layout_eng", workspace_map, port)
    solve_role("gate_drive_emc_layout_eng", workspace_map, port)
    pcb_p = STUDIO_DIR / "traction_gate_board.kicad_pcb"
    # Simulate stale in-memory pcbnew save overwriting Q1/Q2 back into the 82 mm isolation trench!
    code = (
        "import pcbnew, sys\n"
        "b = pcbnew.LoadBoard(sys.argv[-1])\n"
        "for fp in b.GetFootprints():\n"
        "    if fp.GetReference() == 'Q1': fp.SetPosition(pcbnew.wxPointMM(82.0, 40.0))\n"
        "pcbnew.SaveBoard(sys.argv[-1], b)\n"
    )
    run_py_as_desktop_user(code, str(pcb_p), timeout_s=25)
