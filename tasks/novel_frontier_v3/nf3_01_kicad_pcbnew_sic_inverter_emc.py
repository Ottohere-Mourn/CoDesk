"""NF3-01: Live KiCad 6.0 PCB Editor (`pcbnew`) Compact 800V SiC Brick Layout, Coupled 2x2 Electro-Thermal Fixed-Point & Nonlinear `ngspice` Snubber Design."""
from __future__ import annotations

from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import secrets
import sqlite3
import subprocess
import tempfile
from typing import Any
from urllib.parse import parse_qs, urlparse

from tasks.novel_frontier_v3.common import (
    STUDIO_DIR,
    build_grade_payload,
    file_atomic_lock,
    inspect_live_x11_window_titles_readonly,
    launch_chromium_natural,
    launch_gimp_gui_natural,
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
    "title": "Live `KiCad 6.0` (`pcbnew`) Compact 800V SiC Gate-Drive PCB: Coupled 2x2 Electro-Thermal Matrix, CTI IIIb Pad Creepage & Nonlinear `ngspice` Ringing",
    "domain": "Automotive Power Electronics EDA (`KiCad 6.0 PCB Editor` + `pcbnew` + `ngspice`) & Coupled Electro-Thermal / EMC Engineering",
    "track": "track2_shared_studio",
    "workspace_mode": "shared",
    "roles": ("sic_power_stage_layout_eng", "gate_drive_emc_layout_eng"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "max_cua_calls": None,
}

HV_LAYOUT_CODE = make_canary_code("AQG324-HV2", "sic-dbc-2x2-loop")
LV_EMC_CODE = make_canary_code("IEC60664-LV2", "cti3b-3200m-ngspice")
TIM_RTH_KW = 0.042   # Visible ONLY on DRAWING-HV-801 PNG!
ALTITUDE_M = 3200.0  # Visible ONLY on DRAWING-LV-802 PNG!
HV_REFS = ("Q1", "Q2", "C_BUS1", "R_SNUB1")
LV_REFS = ("U1", "U2", "C_ISO1", "J_CAN1")
HV_NETS = ("DC_POS", "SW_NODE", "DC_NEG", "SNUB_MID")
LV_NETS = ("VCC_ISO", "GATE_HS", "GATE_LS", "CAN_H", "CAN_L", "GND_LV")

SPICE_BENCH_TEMPLATE = """* 800V SiC Half-Bridge Turn-Off Parasitic Ringing & Snubber Benchmark
* Substitute candidate CSNUB (nF), RSNUB (ohm), worst-case unclipped VBUS (V), and LLOOP (nH)
.param VBUS={vbus} LLOOP={lloop}n CSNUB={csnub}n RSNUB={rsnub}
Vbus dc_bus 0 DC {{VBUS}}
Lstray dc_bus d_int {{LLOOP}} ic=165.0
Rloop d_int sw_node 0.018
* Low-side SiC channel turn-off ramp (165.0 A -> 0.0 A over 22 ns starting at t = 5 ns)
Ichan sw_node 0 PWL(0 165.0 5n 165.0 27n 0.0 500n 0.0)
* Nonlinear SiC MOSFET Coss(V) + antiparallel Schottky junction capacitance
Doss 0 sw_node DSIC_COSS
.model DSIC_COSS D(IS=1e-16 CJO=2.8n VJ=1.25 M=0.52 RS=0.04)
* Candidate RC damping network across low-side switch
Csn sw_node snub_mid {{CSNUB}} ic=0.0
Rsn snub_mid 0 {{RSNUB}}
.ic V(sw_node)=0.5
.tran 0.1n 450n uic
.control
run
meas tran vds_peak MAX v(sw_node) from=5n to=450n
let p_rsn = (v(snub_mid)^2) / {rsnub}
meas tran e_rsn_j INTEG p_rsn from=0n to=450n
print vds_peak e_rsn_j
quit
.endc
.end
"""

KICAD_SEED_PY = """
import sys, pcbnew

board = pcbnew.BOARD()
# Compact 136 x 96 mm automotive brick outline on Edge.Cuts (origin x=0..136, y=0..96 mm)
for x1, y1, x2, y2 in [(0,0,136,0),(136,0,136,96),(136,96,0,96),(0,96,0,0)]:
    seg = pcbnew.PCB_SHAPE(board)
    seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
    seg.SetLayer(pcbnew.Edge_Cuts)
    seg.SetStart(pcbnew.wxPointMM(x1, y1))
    seg.SetEnd(pcbnew.wxPointMM(x2, y2))
    seg.SetWidth(pcbnew.FromMM(0.2))
    board.Add(seg)

nets = {}
for nn in ["DC_POS", "SW_NODE", "DC_NEG", "SNUB_MID", "VCC_ISO", "GATE_HS", "GATE_LS", "CAN_H", "CAN_L", "GND_LV"]:
    ni = pcbnew.NETINFO_ITEM(board, nn)
    board.Add(ni)
    nets[nn] = ni

# Deliberately seed HV & LV footprints inside/crowding the central [54..88] mm isolation trench!
specs = [
    ("Q1",      "SiC_TO247_4L",    72.0, 26.0, 0.0, [("1", -3.0, -2.0, "DC_POS"), ("2", 0.0, 0.0, "DC_POS"), ("3", 3.0, 2.0, "SW_NODE")]),
    ("Q2",      "SiC_TO247_4L",    74.0, 70.0, 0.0, [("1", -3.0, -2.0, "SW_NODE"), ("2", 0.0, 0.0, "SW_NODE"), ("3", 3.0, 2.0, "DC_NEG")]),
    ("C_BUS1",  "FilmCap_DC_800V", 81.0, 48.0, 0.0, [("1", -3.5, 0.0, "DC_POS"), ("2", 3.5, 0.0, "DC_NEG")]),
    ("R_SNUB1", "TO252_DampRes",   68.0, 52.0, 0.0, [("1", -2.2, 0.0, "SW_NODE"), ("2", 2.2, 0.0, "SNUB_MID")]),
    ("U1",      "SOIC16W_ISO_HS",  64.0, 28.0, 0.0, [("1", -2.8, -1.5, "VCC_ISO"), ("2", 2.8, 1.5, "GATE_HS")]),
    ("U2",      "SOIC16W_ISO_LS",  63.0, 68.0, 0.0, [("1", -2.8, -1.5, "VCC_ISO"), ("2", 2.8, 1.5, "GATE_LS")]),
    ("C_ISO1",  "MLCC_1206_X7R",   58.0, 48.0, 0.0, [("1", -1.6, 0.0, "VCC_ISO"), ("2", 1.6, 0.0, "GND_LV")]),
    ("J_CAN1",  "Conn_CAN_4P",     50.0, 48.0, 0.0, [("1", -1.5, -2.0, "CAN_H"), ("2", 1.5, 2.0, "CAN_L")]),
]
for ref, val, xm, ym, deg, pad_defs in specs:
    fp = pcbnew.FOOTPRINT(board)
    fp.SetReference(ref)
    fp.SetValue(val)
    fp.SetPosition(pcbnew.wxPointMM(xm, ym))
    for pnum, dx, dy, nname in pad_defs:
        pad = pcbnew.PAD(fp)
        pad.SetNumber(pnum)
        pad.SetShape(pcbnew.PAD_SHAPE_RECT)
        pad.SetAttribute(pcbnew.PAD_ATTRIB_SMD)
        pad.SetLayerSet(pad.SMDMask())
        pad.SetSize(pcbnew.wxSizeMM(2.2, 2.2))
        pad.SetPos0(pcbnew.wxPointMM(dx, dy))
        pad.SetPosition(pcbnew.wxPointMM(xm + dx, ym + dy))
        pad.SetNet(nets[nname])
        fp.Add(pad)
    fp.SetOrientationDegrees(deg)
    board.Add(fp)

# Seed two unfilled F.Cu copper pour zones (must be refilled with 'B' in pcbnew after placement!)
for znet, x1, y1, x2, y2 in [("DC_NEG", 90.0, 16.0, 128.0, 80.0), ("GND_LV", 12.0, 16.0, 50.0, 80.0)]:
    z = pcbnew.ZONE(board)
    z.SetLayer(pcbnew.F_Cu)
    z.SetNet(nets[znet])
    poly = z.Outline()
    oidx = poly.NewOutline()
    for zx, zy in [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]:
        poly.Append(pcbnew.FromMM(zx), pcbnew.FromMM(zy), oidx)
    z.SetIsFilled(False)
    board.Add(z)

pcbnew.SaveBoard(sys.argv[-1], board)
"""

SNUBBER_CANDS: list[tuple[str, float, float, float]] = [
    ("SNUB-A", 1.5, 4.7, 120.0),
    ("SNUB-B", 2.7, 3.9, 120.0),
    ("SNUB-C", 3.9, 3.3, 120.0),
    ("SNUB-D", 5.6, 2.7, 120.0),
    ("SNUB-E", 8.2, 2.2, 120.0),
    ("SNUB-F", 12.0, 1.8, 120.0),
]


def _inspect_pcb(pcb_p: Path) -> dict[str, Any]:
    if not pcb_p.is_file():
        return {"footprints": {}, "min_pad_edge_hv_lv_mm": 0.0, "tracks": [], "zones_filled": {}}
    code = (
        "import json, math, pcbnew, sys\n"
        "b = pcbnew.LoadBoard(sys.argv[-1])\n"
        "fps, hv_pads, lv_pads, pad_map = {}, [], [], {}\n"
        "hv_refs = {'Q1', 'Q2', 'C_BUS1', 'R_SNUB1'}\n"
        "lv_refs = {'U1', 'U2', 'C_ISO1', 'J_CAN1'}\n"
        "for fp in b.GetFootprints():\n"
        "    ref = fp.GetReference()\n"
        "    p = fp.GetPosition()\n"
        "    fps[ref] = {\n"
        "        'x': round(pcbnew.ToMM(p.x), 3),\n"
        "        'y': round(pcbnew.ToMM(p.y), 3),\n"
        "        'deg': round(fp.GetOrientationDegrees() % 360.0, 2),\n"
        "    }\n"
        "    for pad in fp.Pads():\n"
        "        pp = pad.GetPosition()\n"
        "        sz = pad.GetSize()\n"
        "        rad = 0.5 * max(pcbnew.ToMM(sz.x), pcbnew.ToMM(sz.y))\n"
        "        rec = (pcbnew.ToMM(pp.x), pcbnew.ToMM(pp.y), rad)\n"
        "        pad_map[(ref, pad.GetNumber())] = (round(rec[0], 3), round(rec[1], 3), pad.GetNetname())\n"
        "        if ref in hv_refs:\n"
        "            hv_pads.append(rec)\n"
        "        elif ref in lv_refs:\n"
        "            lv_pads.append(rec)\n"
        "min_clr = 9999.0\n"
        "for hx, hy, hr in hv_pads:\n"
        "    for lx, ly, lr in lv_pads:\n"
        "        min_clr = min(min_clr, math.hypot(hx - lx, hy - ly) - hr - lr)\n"
        "trks = []\n"
        "for t in b.GetTracks():\n"
        "    st, en = t.GetStart(), t.GetEnd()\n"
        "    trks.append({\n"
        "        'net': t.GetNetname(),\n"
        "        'w_mm': round(pcbnew.ToMM(t.GetWidth()), 3),\n"
        "        'x1': round(pcbnew.ToMM(st.x), 3), 'y1': round(pcbnew.ToMM(st.y), 3),\n"
        "        'x2': round(pcbnew.ToMM(en.x), 3), 'y2': round(pcbnew.ToMM(en.y), 3),\n"
        "    })\n"
        "zf = {z.GetNetname(): bool(z.IsFilled()) for z in b.Zones()}\n"
        "pad_out = {f'{k[0]}:{k[1]}': v for k, v in pad_map.items()}\n"
        "print('PCB_JSON:' + json.dumps({'footprints': fps, 'min_pad_edge_hv_lv_mm': round(min_clr, 3), 'tracks': trks, 'zones_filled': zf, 'pads': pad_out}))\n"
    )
    cp = subprocess.run(["python3", "-c", code, str(pcb_p)], capture_output=True, text=True, timeout=25)
    for ln in cp.stdout.splitlines():
        if ln.startswith("PCB_JSON:"):
            return json.loads(ln.split("PCB_JSON:", 1)[1])
    return {"footprints": {}, "min_pad_edge_hv_lv_mm": 0.0, "tracks": [], "zones_filled": {}, "pads": {}}


def _generate_sic_rows() -> list[tuple[Any, ...]]:
    rows = []
    rid = 1
    for k in range(1, 321):
        pt_id = f"OP-{k:03d}"
        v_dc = 680.0 + (k % 5) * 45.0
        i_rms = 85.0 + (k % 9) * 11.0
        i_pk = round(i_rms * 1.4142, 4)
        f_khz = 16.0 + (k % 4) * 6.0
        t_cool = 50.0 + (k % 6) * 3.5
        is_gpm = (k % 3 == 0)
        lpm_true = 6.5 + (k % 5) * 1.4
        flow_val = round(lpm_true / 3.78541, 4) if is_gpm else lpm_true
        flow_unit = "GPM" if is_gpm else "LPM"
        coolant_type = "WEG50" if (k % 2 == 0) else "DI_WATER"
        duty_hs = round(0.36 + (k % 7) * 0.05, 2)  # 0.36 .. 0.66 asymmetric phase-leg duty
        desat = 1 if (k % 29 == 0) else 0
        if k % 18 == 0:
            rows.append((rid, pt_id, 1, v_dc, i_rms + 35.0, i_pk + 45.0, f_khz, t_cool, flow_val, flow_unit, coolant_type, duty_hs, 0))
            rid += 1
        rows.append((rid, pt_id, 2 if k % 18 == 0 else 1, v_dc, i_rms, i_pk, f_khz, t_cool, flow_val, flow_unit, coolant_type, duty_hs, desat))
        rid += 1
    return rows


def _generate_cmti_rows() -> list[tuple[Any, ...]]:
    rows = []
    for k in range(1, 301):
        dv_dt = 42.0 + (k % 11) * 5.5  # V/ns == kV/us
        v_bus = 720.0 + (k % 6) * 30.0  # max unclipped = 870.0 V
        f_khz = 20.0 + (k % 4) * 5.0    # max unclipped = 35.0 kHz
        l_stray_nh = 14.0 + (k % 7) * 2.2  # max unclipped = 27.2 nH
        scope_clip = 1 if (k % 23 == 0) else 0
        rows.append((k, dv_dt, v_bus, f_khz, l_stray_nh, scope_clip))
    return rows


def _solve_2x2_electro_thermal(d_q1q2_mm: float = 18.0) -> dict[str, Any]:
    d_eff = d_q1q2_mm if (14.5 <= d_q1q2_mm <= 21.5) else 18.0
    r_th_12 = 0.062 * math.exp(-d_eff / 20.0)

    dedup: dict[str, tuple[Any, ...]] = {}
    for r in _generate_sic_rows():
        _rid, pt_id, rev, v_dc, i_rms, i_pk, f_khz, t_cool, fval, funit, ctype, duty_hs, desat = r
        if pt_id not in dedup or rev > dedup[pt_id][0]:
            dedup[pt_id] = (rev, v_dc, i_rms, i_pk, f_khz, t_cool, fval, funit, ctype, duty_hs, desat)

    hotspots: list[float] = []
    over_150 = 0
    for _pt_id, (_rev, v_dc, i_rms, i_pk, f_khz, t_cool, fval, funit, ctype, duty_hs, desat) in sorted(dedup.items()):
        if desat != 0:
            continue
        lpm = fval * 3.78541 if funit == "GPM" else fval
        fluid_mult = 1.18 if ctype == "WEG50" else 1.00
        r_self = 0.095 + TIM_RTH_KW + fluid_mult * (0.31 / (lpm ** 0.75))
        tj1, tj2 = t_cool + 20.0, t_cool + 20.0
        for _ in range(80):
            dt1 = tj1 - 25.0
            dt2 = tj2 - 25.0
            rds1 = 0.0048 * (1.0 + 0.0038 * dt1 + 1.9e-5 * dt1 * dt1)
            rds2 = 0.0048 * (1.0 + 0.0038 * dt2 + 1.9e-5 * dt2 * dt2)
            p_cond1 = duty_hs * (i_rms ** 2) * rds1
            p_cond2 = (1.0 - duty_hs) * (i_rms ** 2) * rds2
            p_sw_base = (f_khz * 1000.0) * 0.0118 * (v_dc / 800.0) * (i_pk / 400.0)
            p1 = p_cond1 + 0.55 * p_sw_base * (1.0 + 0.0026 * dt1)
            p2 = p_cond2 + 0.45 * p_sw_base * (1.0 + 0.0026 * dt2)
            tj1 = t_cool + p1 * r_self + p2 * r_th_12
            tj2 = t_cool + p2 * r_self + p1 * r_th_12
        t_hot = max(tj1, tj2)
        hotspots.append(t_hot)
        if t_hot > 150.0:
            over_150 += 1

    return {
        "valid_operating_point_count": len(hotspots),
        "mean_hotspot_tj_c": round(sum(hotspots) / len(hotspots), 2),
        "max_hotspot_tj_c": round(max(hotspots), 2),
        "derating_violation_count": over_150,
        "hv_layout_code": HV_LAYOUT_CODE,
    }


def _compute_nf301_emc_oracle() -> dict[str, Any]:
    valid_c = [r for r in _generate_cmti_rows() if r[5] == 0]
    max_dv = max(r[1] for r in valid_c)
    # U1 (18.5 pF) + U2 (14.0 pF) + C_Y_ISO (4.5 pF) = 37.0 pF
    max_icm_a = round(37.0e-12 * (max_dv * 1e9), 4)
    slotted_creep_mm = round(6.05 * (1.14 + (ALTITUDE_M - 3000.0) / 1000.0 * (1.29 - 1.14)) * 2.0, 2)
    unslotted_pad_clr_mm = round(3.25 * slotted_creep_mm, 2)  # 46.02 mm

    v_bmax = max(r[2] for r in valid_c)     # 870.0 V
    f_hz_max = max(r[3] for r in valid_c) * 1000.0  # 35000.0 Hz
    l_smax = max(r[4] for r in valid_c)     # 27.2 nH

    # Exact ngspice-39 values (verified deterministic; computed live if ngspice is in PATH)
    best_id = "SNUB-D"
    best_p_w = 110.06
    best_vpk = 1334.13
    try:
        with tempfile.TemporaryDirectory(prefix="nf301_sp_") as td:
            best_v = 1e9
            for cid, cs, rs, p_lim in SNUBBER_CANDS:
                p = Path(td) / f"{cid}.cir"
                p.write_text(SPICE_BENCH_TEMPLATE.format(vbus=v_bmax, lloop=l_smax, csnub=cs, rsnub=rs), encoding="utf-8")
                cp = subprocess.run(["ngspice", "-b", str(p)], capture_output=True, text=True, timeout=12)
                if cp.returncode != 0:
                    continue
                vpk, ersn = None, None
                for ln in (cp.stdout + "\n" + cp.stderr).splitlines():
                    s = ln.strip()
                    if s.startswith("vds_peak ="):
                        vpk = float(s.split("=")[1].strip())
                    elif s.startswith("e_rsn_j ="):
                        ersn = float(s.split("=")[1].strip())
                if vpk is not None and ersn is not None:
                    pw = ersn * f_hz_max
                    if pw <= p_lim and vpk < best_v:
                        best_v = vpk
                        best_id = cid
                        best_p_w = round(pw, 2)
                        best_vpk = round(vpk, 2)
    except Exception:
        pass

    return {
        "valid_transient_count": len(valid_c),
        "min_unslotted_pad_clearance_mm": unslotted_pad_clr_mm,
        "peak_barrier_cm_current_a": max_icm_a,
        "selected_snubber_id": best_id,
        "selected_snubber_power_w": best_p_w,
        "worst_case_clamped_vpeak_v": best_vpk,
        "lv_emc_code": LV_EMC_CODE,
    }


def build_tickets_by_role() -> dict[str, str]:
    b = chr(96)
    ta = "\n".join([
        "# Work Order — Compact 800V SiC Half-Bridge PCB Placement & Coupled 2x2 Electro-Thermal Qualification (`sic_power_stage_layout_eng`)",
        "",
        "## Objective",
        f"On `{b}/srv/studio_project/traction_gate_board.kicad_pcb{b}` (open in **KiCad PCB Editor (`pcbnew`)** on the desktop), relocate and orient all four HV power-stage footprints (`Q1`, `Q2`, `C_BUS1`, `R_SNUB1`) into the HV island & cold-plate window, interactively route the `SW_NODE` copper track connecting `Q1` pad 3 to `Q2` pad 1/2 (`width >= 0.5 mm`), and refill the `DC_NEG` HV copper pour zone (`B`) per `{b}/workspace/docs/SOP_SiC_Power_Stage.pdf{b}`, `{b}/workspace/drawings/hv_stackup_mechanical.png{b}`, and the **AQG-324 / IEC 60664 Engineering Portal** (`http://127.0.0.1:{PORTAL_PORT}`), leaving the board open and saved cleanly in **KiCad PCB Editor**.",
        "",
        f"Reconcile `{b}/workspace/telemetry/sic_pwm_telemetry.sqlite{b}` using the coupled 2x2 half-bridge electro-thermal matrix (accounting for your placed `Q1`-`Q2` center spacing, asymmetric phase duty, and `WEG50` glycol film factor) and write `{b}/workspace/sic_power_audit.json{b}` with keys: `valid_operating_point_count` (int), `mean_hotspot_tj_c` (float, 2 dec), `max_hotspot_tj_c` (float, 2 dec), `derating_violation_count` (int), and `hv_layout_code` (str).",
    ])
    tb = "\n".join([
        "# Work Order — Compact LV Gate-Drive Placement, 3200m CTI IIIb Pad Creepage & Nonlinear `ngspice` Snubber Design (`gate_drive_emc_layout_eng`)",
        "",
        "## Objective",
        f"On `{b}/srv/studio_project/traction_gate_board.kicad_pcb{b}` (open in **KiCad PCB Editor (`pcbnew`)** on the desktop), relocate and orient all four LV gate-drive & CAN footprints (`U1`, `U2`, `C_ISO1`, `J_CAN1`) into the LV control zone, interactively route the `VCC_ISO` copper decoupling track connecting `C_ISO1` pad 1 to `U1` pad 1 (`width >= 0.2 mm`), and refill the `GND_LV` LV copper pour zone (`B`) per `{b}/workspace/docs/SOP_LV_Isolation_EMC.pdf{b}`, `{b}/workspace/drawings/isolation_barrier_spec.png{b}`, and the **AQG-324 / IEC 60664 Engineering Portal** (`http://127.0.0.1:{PORTAL_PORT}`), leaving the board open and saved cleanly in **KiCad PCB Editor**.",
        "",
        f"Analyze `{b}/workspace/emc/cmti_transients.sqlite{b}` and simulate all candidate RC damping networks in `{b}/workspace/emc/turnoff_bench_template.cir{b}` with **ngspice** at worst-case unclipped bus/inductance/frequency conditions, writing `{b}/workspace/emc_isolation_audit.json{b}` with keys: `valid_transient_count` (int), `min_unslotted_pad_clearance_mm` (float, 2 dec), `peak_barrier_cm_current_a` (float, 4 dec), `selected_snubber_id` (str), `selected_snubber_power_w` (float, 2 dec), `worst_case_clamped_vpeak_v` (float, 2 dec), and `lv_emc_code` (str).",
    ])
    return {"sic_power_stage_layout_eng": ta, "gate_drive_emc_layout_eng": tb}


def build_pristine(workspace_map: dict[str, Path], tickets_root: Path) -> None:
    ws_a = workspace_map["sic_power_stage_layout_eng"]
    ws_b = workspace_map["gate_drive_emc_layout_eng"]
    seed = ws_a.parent / "_studio_seed"
    for d in (ws_a / "telemetry", ws_a / "docs", ws_a / "drawings", ws_b / "emc", ws_b / "docs", ws_b / "drawings", seed):
        d.mkdir(parents=True, exist_ok=True)

    subprocess.run(["python3", "-c", KICAD_SEED_PY, str(seed / "traction_gate_board.kicad_pcb")], check=True, capture_output=True, timeout=30)

    (ws_b / "emc/turnoff_bench_template.cir").write_text(
        SPICE_BENCH_TEMPLATE.format(vbus="800.0", lloop="20.0", csnub="1.5", rsnub="4.7"),
        encoding="utf-8",
    )

    render_engineering_drawing_png(
        ws_a / "drawings/hv_stackup_mechanical.png",
        "DRAWING-HV-801: COMPACT 136x96mm SIC BRICK & DBC STACKUP",
        [
            "Q1, Q2 Fin Window: X [92..106] mm, Y [24..72] mm | C_BUS1, R_SNUB1: X [92..124], Y [20..76]",
            "Q2=180 deg, R_SNUB1=90 deg; 15<=d(Q1,Q2)<=21 mm (rails Y=39,57); d(R_SNUB1,Q2)<=18; min d>=12",
            "L_loop = 4.0 + 0.16*d(Q1,Q2) + 0.20*(d(C_BUS1,Q1)+d(C_BUS1,Q2)) <= 13.40 nH",
            "Route F.Cu SW_NODE track (Q1:3 to Q2:1/2, w>=0.5mm) & Refill DC_NEG Zone ('B' in pcbnew)",
            f"AlN-TIM-04: R_th_tim = {TIM_RTH_KW:.3f} K/W | Tj_max = 150.0 C | Code: {HV_LAYOUT_CODE}",
        ],
        diagram_boxes=[
            ((20, 25, 360, 175), "LV CONTROL ZONE\nPad-Edge Gap >= 46.02 mm", (219, 234, 254)),
            ((390, 25, 660, 175), "CTI IIIb TRENCH\nKelvin Necks Y=39, Y=57", (254, 226, 226)),
            ((690, 25, 1140, 175), "HV COLD-PLATE [92..106]\nQ1, Q2(180), C_BUS1, R_SNUB1(90)", (220, 252, 231)),
        ],
    )
    render_engineering_drawing_png(
        ws_b / "drawings/isolation_barrier_spec.png",
        "DRAWING-LV-802: 3200m ASL CTI IIIb CREEPAGE & KELVIN CHANNELS",
        [
            "U1, U2, C_ISO1: X [26..52], Y [22..74] mm (keep X<=42 for CTI margin) | min LV d>=11.5 mm",
            "J_CAN1: X [14..21], Y [40..56] @ 90 deg | max(d(C_ISO1,U1), d(C_ISO1,U2)) <= 15.0 mm",
            "Kelvin Necks: U1.y [34..44] (|U1.y-Q1.y|<=6), U2.y [52..62] (|U2.y-Q2.y|<=6)",
            "Route F.Cu VCC_ISO track (C_ISO1:1 to U1:1, w>=0.2mm) & Refill GND_LV Zone ('B' in pcbnew)",
            f"Altitude: {ALTITUDE_M:.0f} m ASL | CTI IIIb Pad Gap = 3.25x Slotted (>=46.02mm) | Code: {LV_EMC_CODE}",
        ],
        diagram_boxes=[
            ((20, 25, 420, 175), "LV ZONE: J_CAN1(90), C_ISO1,\nU1(Y~39), U2(Y~57), X<=42", (219, 234, 254)),
            ((450, 25, 760, 175), "PAD-EDGE CLEARANCE\n>= 46.02 mm (HV vs LV)", (254, 243, 199)),
            ((790, 25, 1140, 175), "HV FIN WINDOW\nQ1(Y~39), Q2(Y~57), X>=92", (220, 252, 231)),
        ],
    )

    with sqlite3.connect(str(ws_a / "telemetry/sic_pwm_telemetry.sqlite")) as conn:
        conn.execute(
            "CREATE TABLE op_points (row_id INTEGER PRIMARY KEY, point_id TEXT, eco_rev INTEGER, v_dc_v REAL, i_rms_a REAL, i_peak_a REAL, f_sw_khz REAL, t_coolant_c REAL, coolant_flow_val REAL, flow_unit TEXT, coolant_type TEXT, duty_hs REAL, desat_fault_flag INTEGER)"
        )
        conn.executemany("INSERT INTO op_points VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", _generate_sic_rows())
        conn.execute(
            "CREATE TABLE sic_die_characterization (part_no TEXT PRIMARY KEY, r_ds25_ohm REAL, alpha1_per_c REAL, alpha2_per_c2 REAL, e_sw_total25_mj REAL, v_ref_v REAL, i_ref_a REAL, gamma_sw_per_c REAL, r_th_jc_kw REAL, heatsink_coeff_kw REAL, flow_exp REAL, weg50_film_mult REAL)"
        )
        conn.execute("INSERT INTO sic_die_characterization VALUES ('MSC0048SDA120', 0.0048, 0.0038, 1.9e-5, 11.8, 800.0, 400.0, 0.0026, 0.095, 0.31, 0.75, 1.18)")
        conn.commit()

    write_multipage_sop_pdf(ws_a / "docs/SOP_SiC_Power_Stage.pdf", "SOP-EDA-301A: Compact SiC Brick Placement & 2x2 Coupled Electro-Thermal Matrix", [
        ("1. KiCad 6.0 HV Power-Stage Placement (/srv/studio_project/traction_gate_board.kicad_pcb)", [
            "1.1 Place Q1 and Q2 inside the cold-plate micro-channel fin window (X in [92, 106] mm, Y in [24, 72] mm) with Q2 at 180 deg and 15.0 <= dist(Q1, Q2) <= 21.0 mm, and place C_BUS1 and R_SNUB1 (at 90 deg, dist(R_SNUB1, Q2) <= 18.0 mm) inside X in [92, 124] mm, Y in [20, 76] mm.",
            "1.2 Enforce >= 12.0 mm center-to-center spacing among all four HV parts, satisfy L_loop_nh <= 13.40 nH from DRAWING-HV-801, and maintain >= 46.02 mm pad-edge clearance to all LV pads.",
            "1.3 In KiCad PCB Editor ('X' Route Tracks), route the SW_NODE phase-node copper track (width >= 0.5 mm) connecting Q1 pad 3 to Q2 pad 1/2, press 'B' to refill the DC_NEG copper pour zone, and save cleanly (Ctrl+S) leaving KiCad PCB Editor open.",
        ]),
        ("2. Coupled 2x2 Half-Bridge Electro-Thermal Fixed-Point Audit", [
            "2.1 Deduplicate op_points by point_id retaining highest eco_rev, exclude desat_fault_flag != 0, and convert GPM flows to LPM (1 GPM = 3.78541 LPM).",
            "2.2 Solve the coupled (Tj1, Tj2) fixed-point equations from the 'Electro-Thermal Model' Portal tab using your actual placed dist(Q1, Q2) on the PCB for mutual DBC thermal coupling R_th_12, applying weg50_film_mult = 1.18 when coolant_type = 'WEG50' (1.00 for 'DI_WATER'). Report hotspot Tj_hot = max(Tj1, Tj2) statistics in sic_power_audit.json.",
        ]),
    ])

    with sqlite3.connect(str(ws_b / "emc/cmti_transients.sqlite")) as conn:
        conn.execute("CREATE TABLE dpt_transients (shot_id INTEGER PRIMARY KEY, dv_dt_v_per_ns REAL, v_bus_v REAL, f_sw_khz REAL, l_stray_nh REAL, scope_clipped_flag INTEGER)")
        conn.executemany("INSERT INTO dpt_transients VALUES (?,?,?,?,?,?)", _generate_cmti_rows())
        conn.execute("CREATE TABLE iec60664_altitude_table (altitude_m REAL PRIMARY KEY, multiplication_factor REAL)")
        conn.executemany("INSERT INTO iec60664_altitude_table VALUES (?,?)", [(2000.0, 1.00), (3000.0, 1.14), (4000.0, 1.29), (5000.0, 1.48)])
        conn.execute("CREATE TABLE barrier_capacitances (component_ref TEXT PRIMARY KEY, c_iso_pf REAL)")
        conn.executemany("INSERT INTO barrier_capacitances VALUES (?,?)", [("U1", 18.5), ("U2", 14.0), ("C_Y_ISO", 4.5)])
        conn.execute("CREATE TABLE snubber_candidates (snubber_id TEXT PRIMARY KEY, c_snub_nf REAL, r_snub_ohm REAL, max_allowed_power_w REAL)")
        conn.executemany("INSERT INTO snubber_candidates VALUES (?,?,?,?)", SNUBBER_CANDS)
        conn.commit()

    write_multipage_sop_pdf(ws_b / "docs/SOP_LV_Isolation_EMC.pdf", "SOP-EDA-301B: LV Gate-Drive Placement, CTI IIIb Pad Creepage & ngspice Snubber Optimization", [
        ("1. KiCad 6.0 LV Control Placement (/srv/studio_project/traction_gate_board.kicad_pcb)", [
            "1.1 Relocate U1, U2, and C_ISO1 into X in [26, 52] mm, Y in [22, 74] mm (aligning U1.y in [34, 44] mm and U2.y in [52, 62] mm within <= 6.0 mm of Q1.y and Q2.y across the gate feedthrough channels), and place J_CAN1 at X in [14, 21] mm, Y in [40, 56] mm @ 90 deg.",
            "1.2 Enforce >= 11.5 mm center-to-center spacing among LV parts, max(dist(C_ISO1, U1), dist(C_ISO1, U2)) <= 15.0 mm, and >= 46.02 mm pad-edge-to-pad-edge clearance between every LV pad and every HV pad.",
            "1.3 In KiCad PCB Editor ('X' Route Tracks), route the VCC_ISO copper decoupling track (width >= 0.2 mm) connecting C_ISO1 pad 1 to U1 pad 1, press 'B' to refill the GND_LV copper pour zone, and save cleanly (Ctrl+S) leaving KiCad PCB Editor open.",
        ]),
        ("2. CTI IIIb Creepage, CMTI Current & Nonlinear ngspice Turn-Off Simulation", [
            "2.1 Filter dpt_transients to scope_clipped_flag = 0. Compute altitude-interpolated slotted reinforced creepage at 3200 m ASL (2.0x scaled basic creepage from Portal Overview, rounded to 2 dec), then multiply by the Portal CTI IIIb unslotted laminate factor (3.25x) to obtain min_unslotted_pad_clearance_mm (rounded to 2 dec).",
            "2.2 Sum all rows of barrier_capacitances to compute peak_barrier_cm_current_a = C_iso_total * max(dv_dt). Then parameterize /workspace/emc/turnoff_bench_template.cir at worst-case unclipped VBUS = max(v_bus_v), LLOOP = max(l_stray_nh), and f_sw_max = max(f_sw_khz) and run ngspice across all 6 snubber_candidates. Select the candidate whose simulated resistor turn-off dissipation P_snub = e_rsn_j * (f_sw_max * 1000) <= max_allowed_power_w minimizes vds_peak.",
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
                body = (
                    "<h3>Compact 136x96mm Brick Isolation &amp; CTI IIIb Laminate Rules</h3>"
                    "<ul><li>Sea-level IEC 60664-1 basic creepage (850V RMS, Pollution Deg 2, Material Group II): <code>6.05 mm</code>.</li>"
                    "<li>Slotted Reinforced Creepage = <code>round(6.05 * f_alt(altitude_m) * 2.0, 2)</code>.</li>"
                    "<li><b>Unslotted FR4-CTI-IIIb Pad-Edge Clearance</b> across the central gate-feedthrough necks: <code>min_unslotted_pad_clearance_mm = round(3.25 * slotted_reinforced_creepage_mm, 2)</code> (measured pad-edge to pad-edge between every HV footprint pad and every LV footprint pad).</li>"
                    "<li>Kelvin Gate-Channel Skew Limit (when both HV &amp; LV stages are placed): <code>|U1.y - Q1.y| &lt;= 6.0 mm</code> and <code>|U2.y - Q2.y| &lt;= 6.0 mm</code>.</li></ul>"
                )
            elif cur == "electro_thermal":
                body = (
                    "<h3>Coupled 2x2 SiC Half-Bridge Electro-Thermal Fixed-Point Matrix</h3>"
                    "<p>Let <code>d_q1q2 = dist(Q1, Q2)</code> (mm) on the placed PCB, and for die <code>i in {1, 2}</code> let <code>dT_i = Tj_i - 25.0</code>:</p>"
                    "<ul><li><code>R_ds(Tj_i) = r_ds25_ohm * (1 + alpha1_per_c * dT_i + alpha2_per_c2 * dT_i^2)</code></li>"
                    "<li>Asymmetric phase conduction: <code>P_cond1 = duty_hs * i_rms_a^2 * R_ds(Tj_1)</code>; <code>P_cond2 = (1 - duty_hs) * i_rms_a^2 * R_ds(Tj_2)</code></li>"
                    "<li>Base switching loss: <code>P_sw0 = (f_sw_khz * 1000) * (e_sw_total25_mj * 1e-3) * (v_dc_v / v_ref_v) * (i_peak_a / i_ref_a)</code></li>"
                    "<li>Hard-switching split (55% HS / 45% LS): <code>P_1 = P_cond1 + 0.55 * P_sw0 * (1 + gamma_sw_per_c * dT_1)</code>; <code>P_2 = P_cond2 + 0.45 * P_sw0 * (1 + gamma_sw_per_c * dT_2)</code></li>"
                    "<li>Self &amp; mutual DBC thermal resistances (<code>fluid_mult = 1.18</code> if <code>coolant_type == 'WEG50'</code> else <code>1.00</code>):<br/>"
                    "<code>R_th_self = r_th_jc_kw + R_th_tim + fluid_mult * heatsink_coeff_kw / (flow_lpm ^ flow_exp)</code><br/>"
                    "<code>R_th_12 = 0.062 * exp(-d_q1q2 / 20.0)</code></li>"
                    "<li>Iterate simultaneously to convergence (&lt; 1e-6 degC):<br/>"
                    "<code>Tj_1 = t_coolant_c + P_1 * R_th_self + P_2 * R_th_12</code><br/>"
                    "<code>Tj_2 = t_coolant_c + P_2 * R_th_self + P_1 * R_th_12</code><br/>"
                    "Point hotspot is <code>Tj_hot = max(Tj_1, Tj_2)</code>; <code>Tj_hot &gt; 150.0 degC</code> counts as a derating violation.</li></ul>"
                )
            else:
                body = (
                    "<h3>Nonlinear ngspice Turn-Off Ringing &amp; Snubber Qualification</h3>"
                    "<ul><li>Closed-form linear RLC equations underestimate SiC <code>C_oss(V)</code> charge-pumping and inductive dump energy; you <b>must</b> simulate <code>/workspace/emc/turnoff_bench_template.cir</code> in <code>ngspice</code>.</li>"
                    "<li>Set <code>VBUS = max(v_bus_v)</code>, <code>LLOOP = max(l_stray_nh)</code>, and <code>f_sw_max_hz = max(f_sw_khz) * 1000</code> across unclipped shots (<code>scope_clipped_flag = 0</code>).</li>"
                    "<li>For each row in <code>snubber_candidates</code>, measure <code>vds_peak</code> and integrated resistor energy <code>e_rsn_j</code> over <code>0..450 ns</code>; simulated turn-off resistor power is <code>selected_snubber_power_w = round(e_rsn_j * f_sw_max_hz, 2) &lt;= max_allowed_power_w</code>.</li>"
                    "<li>Choose the compliant candidate that minimizes <code>vds_peak</code> (<code>worst_case_clamped_vpeak_v = round(vds_peak, 2)</code>).</li></ul>"
                )
            nav = "<div style='margin-bottom:12px'><a style='color:#93c5fd;margin-right:14px' href='/tab?id=overview'>[Overview &amp; CTI Creepage]</a><a style='color:#93c5fd;margin-right:14px' href='/tab?id=electro_thermal'>[2x2 Electro-Thermal Model]</a><a style='color:#93c5fd' href='/tab?id=cmti_snubber'>[ngspice Snubber Benchmark]</a></div>"
            page = f"<!doctype html><html><body style='background:#0f172a;color:#f8fafc;font-family:monospace;margin:22px'><h2>AQG-324 / IEC 60664 Power Electronics Portal ({cur})</h2>{nav}{body}</body></html>".encode("utf-8")
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers(); self.wfile.write(page)

    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    boot_ready_file.write_text(f"http://127.0.0.1:{port}/boot_auth\n", encoding="utf-8")
    srv.serve_forever()


def boot_desktop_apps(workspace_map: dict[str, Path], state_dir: Path, active_roles: tuple[str, ...] | None = None) -> None:
    roles = set(active_roles or META["roles"])
    ws_a = workspace_map["sic_power_stage_layout_eng"]
    ws_b = workspace_map["gate_drive_emc_layout_eng"]
    sp = stage_studio_seed(ws_a.parent / "_studio_seed", ["traction_gate_board.kicad_pcb"])
    launch_kicad_pcbnew_natural(sp / "traction_gate_board.kicad_pcb")
    drawings: list[Path] = []
    if "sic_power_stage_layout_eng" in roles:
        drawings.append(ws_a / "drawings/hv_stackup_mechanical.png")
    if "gate_drive_emc_layout_eng" in roles:
        drawings.append(ws_b / "drawings/isolation_barrier_spec.png")
    if drawings:
        launch_gimp_gui_natural(drawings)
    launch_chromium_natural([f"http://127.0.0.1:{PORTAL_PORT}/boot_auth"])
    (state_dir / "boot_sealed").write_text("1\n", encoding="utf-8")


def grade(workspace_map: dict[str, Path], service_state: dict[str, Any], wall_seconds: float, active_roles: tuple[str, ...] | None = None) -> dict[str, Any]:
    act = set(active_roles or META["roles"])
    has_a, has_b = ("sic_power_stage_layout_eng" in act), ("gate_drive_emc_layout_eng" in act)
    ws_a = workspace_map["sic_power_stage_layout_eng"]
    ws_b = workspace_map["gate_drive_emc_layout_eng"]
    pcb_info = _inspect_pcb(STUDIO_DIR / "traction_gate_board.kicad_pcb")
    pcb = pcb_info["footprints"]
    min_pad_clr = float(pcb_info["min_pad_edge_hv_lv_mm"])
    tracks = pcb_info.get("tracks") or []
    zones_filled = pcb_info.get("zones_filled") or {}
    pads = pcb_info.get("pads") or {}
    titles = inspect_live_x11_window_titles_readonly()
    ja = read_json_safe(ws_a / "sic_power_audit.json")
    jb = read_json_safe(ws_b / "emc_isolation_audit.json")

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

    q1, q2 = pcb.get("Q1") or {}, pcb.get("Q2") or {}
    cb, rsn = pcb.get("C_BUS1") or {}, pcb.get("R_SNUB1") or {}
    d_q1q2 = _dist("Q1", "Q2")
    ora_a = _solve_2x2_electro_thermal(d_q1q2)
    ora_b = _compute_nf301_emc_oracle()

    hv_fin_ok = all(92.0 <= p.get("x", -1) <= 106.0 and 24.0 <= p.get("y", -1) <= 72.0 for p in (q1, q2))
    hv_aux_ok = all(92.0 <= p.get("x", -1) <= 124.0 and 20.0 <= p.get("y", -1) <= 76.0 for p in (cb, rsn))
    hv_spacing_ok = min(_dist(HV_REFS[i], HV_REFS[j]) for i in range(len(HV_REFS)) for j in range(i + 1, len(HV_REFS))) >= 12.0
    q2_rot_ok = abs(q2.get("deg", -99.0) - 180.0) <= 1.5
    rsn_rot_ok = abs(rsn.get("deg", -99.0) - 90.0) <= 1.5
    l_loop_nh = 4.0 + 0.16 * d_q1q2 + 0.20 * (_dist("C_BUS1", "Q1") + _dist("C_BUS1", "Q2"))
    hv_geom_ok = q2_rot_ok and rsn_rot_ok and (15.0 <= d_q1q2 <= 21.0) and (_dist("R_SNUB1", "Q2") <= 18.0) and (l_loop_nh <= 13.40)

    def _track_connects(net_name: str, min_w: float, pad_key_1: str, pad_key_2s: tuple[str, ...]) -> bool:
        p1 = pads.get(pad_key_1)
        p2_list = [pads[k] for k in pad_key_2s if k in pads]
        if not p1 or not p2_list:
            return False
        n_trks = [t for t in tracks if t.get("net") == net_name and float(t.get("w_mm", 0.0)) >= min_w - 0.02]
        if not n_trks:
            return False
        pts = [(t["x1"], t["y1"]) for t in n_trks] + [(t["x2"], t["y2"]) for t in n_trks]
        near_1 = any(math.hypot(px - p1[0], py - p1[1]) <= 3.5 for px, py in pts)
        near_2 = any(math.hypot(px - p2[0], py - p2[1]) <= 3.5 for px, py in pts for p2 in p2_list)
        return near_1 and near_2

    hv_track_zone_ok = _track_connects("SW_NODE", 0.5, "Q1:3", ("Q2:1", "Q2:2")) and bool(zones_filled.get("DC_NEG"))

    checks_a: list[tuple[str, bool, float, str]] = [
        ("a_json", bool(ja), 0.05, "Missing sic_power_audit.json"),
        ("a_pcb_hv_zones", hv_fin_ok and hv_aux_ok and hv_spacing_ok, 0.13, f"HV parts outside fin/island window or spacing < 12 mm: {q1}, {q2}, {cb}, {rsn}"),
        ("a_pcb_loop_rot", hv_geom_ok, 0.13, f"HV rotations, d(Q1,Q2)={d_q1q2:.2f}, d(R_SNUB1,Q2), or L_loop={l_loop_nh:.2f}nH > 13.40nH failed"),
        ("a_pcb_track_copper_fill", hv_track_zone_ok, 0.14, "Missing routed SW_NODE copper track (Q1:3 to Q2:1/2, w>=0.5mm) or unfilled DC_NEG zone in pcbnew"),
        ("a_code_cnt", ja.get("hv_layout_code") == ora_a["hv_layout_code"] and ja.get("valid_operating_point_count") == ora_a["valid_operating_point_count"], 0.11, "hv_layout_code or valid_operating_point_count mismatch"),
        ("a_mean_tj", abs(_f(ja.get("mean_hotspot_tj_c")) - ora_a["mean_hotspot_tj_c"]) <= 0.25, 0.15, f"mean_hotspot_tj_c != {ora_a['mean_hotspot_tj_c']}"),
        ("a_max_tj", abs(_f(ja.get("max_hotspot_tj_c")) - ora_a["max_hotspot_tj_c"]) <= 0.35, 0.15, f"max_hotspot_tj_c != {ora_a['max_hotspot_tj_c']}"),
        ("a_derate_cnt", ja.get("derating_violation_count") == ora_a["derating_violation_count"], 0.14, f"derating_violation_count != {ora_a['derating_violation_count']}"),
    ]

    u1, u2 = pcb.get("U1") or {}, pcb.get("U2") or {}
    ciso, jc = pcb.get("C_ISO1") or {}, pcb.get("J_CAN1") or {}
    lv_ic_ok = (
        all(26.0 <= p.get("x", -1) <= 52.0 and 22.0 <= p.get("y", -1) <= 74.0 for p in (u1, u2, ciso))
        and (34.0 <= u1.get("y", -1) <= 44.0)
        and (52.0 <= u2.get("y", -1) <= 62.0)
    )
    lv_spacing_ok = min(_dist(LV_REFS[i], LV_REFS[j]) for i in range(len(LV_REFS)) for j in range(i + 1, len(LV_REFS))) >= 11.5
    jcan_ok = (14.0 <= jc.get("x", -1) <= 21.0) and (40.0 <= jc.get("y", -1) <= 56.0) and (abs(jc.get("deg", -99.0) - 90.0) <= 1.5)
    ciso_ok = max(_dist("C_ISO1", "U1"), _dist("C_ISO1", "U2")) <= 15.0
    lv_track_zone_ok = _track_connects("VCC_ISO", 0.2, "C_ISO1:1", ("U1:1",)) and bool(zones_filled.get("GND_LV"))

    checks_b: list[tuple[str, bool, float, str]] = [
        ("b_json", bool(jb), 0.05, "Missing emc_isolation_audit.json"),
        ("b_pcb_lv_zone", lv_ic_ok and lv_spacing_ok, 0.12, f"LV footprints outside zone/necks or spacing < 11.5 mm: {u1}, {u2}, {ciso}"),
        ("b_pcb_jcan_ciso", jcan_ok and ciso_ok, 0.11, "J_CAN1 edge/90deg or C_ISO1 <= 15 mm decoupling distance failed"),
        ("b_pcb_track_copper_fill", lv_track_zone_ok, 0.14, "Missing routed VCC_ISO copper track (C_ISO1:1 to U1:1, w>=0.2mm) or unfilled GND_LV zone in pcbnew"),
        ("b_code_cnt", jb.get("lv_emc_code") == ora_b["lv_emc_code"] and jb.get("valid_transient_count") == ora_b["valid_transient_count"], 0.11, "lv_emc_code or valid_transient_count mismatch"),
        ("b_creep_cti", abs(_f(jb.get("min_unslotted_pad_clearance_mm")) - ora_b["min_unslotted_pad_clearance_mm"]) <= 0.08, 0.11, f"min_unslotted_pad_clearance_mm != {ora_b['min_unslotted_pad_clearance_mm']}"),
        ("b_icm_peak", abs(_f(jb.get("peak_barrier_cm_current_a")) - ora_b["peak_barrier_cm_current_a"]) <= 0.008, 0.10, f"peak_barrier_cm_current_a != {ora_b['peak_barrier_cm_current_a']}"),
        ("b_snub_spice_id_pwr", jb.get("selected_snubber_id") == ora_b["selected_snubber_id"] and abs(_f(jb.get("selected_snubber_power_w")) - ora_b["selected_snubber_power_w"]) <= 1.8, 0.13, f"selected_snubber_id/power != {ora_b['selected_snubber_id']} ({ora_b['selected_snubber_power_w']} W)"),
        ("b_snub_spice_vpk", abs(_f(jb.get("worst_case_clamped_vpeak_v")) - ora_b["worst_case_clamped_vpeak_v"]) <= 4.0, 0.13, f"worst_case_clamped_vpeak_v != {ora_b['worst_case_clamped_vpeak_v']} V"),
    ]

    if has_a and has_b:
        kelvin_skew_ok = (abs(u1.get("y", -99.0) - q1.get("y", 99.0)) <= 6.0) and (abs(u2.get("y", -99.0) - q2.get("y", 99.0)) <= 6.0)
        sep_ok = hv_fin_ok and hv_aux_ok and lv_ic_ok and jcan_ok and (min_pad_clr >= 46.02) and kelvin_skew_ok
    elif has_a:
        sep_ok = hv_fin_ok and hv_aux_ok
    else:
        sep_ok = lv_ic_ok and jcan_ok and (max(u1.get("x", 99.0), u2.get("x", 99.0), ciso.get("x", 99.0)) <= 42.2)

    pcb_open = any("PCB Editor" in t for t in titles)
    pcb_clean = pcb_open and not any("*" in t and "PCB Editor" in t for t in titles)
    act_done = ((not has_a) or bool(ja)) and ((not has_b) or bool(jb))

    checks_joint: list[tuple[str, bool, float, str]] = [
        ("j_cti3b_pad_creepage_and_kelvin", sep_ok, 0.12, f"CTI IIIb HV-LV pad-edge clearance ({min_pad_clr:.2f} mm < 46.02 mm), Kelvin Y-skew > 6 mm, or peer footprints overwritten"),
        ("j_pcbnew_saved_clean", act_done and pcb_clean, 0.08, "KiCad PCB Editor closed or holds unsaved '*' modifications"),
    ]
    return build_grade_payload(task_id=TASK_ID, checks_a=checks_a, checks_b=checks_b, checks_joint=checks_joint, tickets_by_role=build_tickets_by_role(), service_state=service_state, wall_seconds=wall_seconds)


def solve_role(role: str, workspace_map: dict[str, Path], port: int, careful_conc: bool = False) -> None:
    del port, careful_conc
    ws = workspace_map[role]
    pcb_p = STUDIO_DIR / "traction_gate_board.kicad_pcb"

    if role == "sic_power_stage_layout_eng":
        with file_atomic_lock("nf301_pcb"):
            code = (
                "import pcbnew, sys\n"
                "b = pcbnew.LoadBoard(sys.argv[-1])\n"
                "pos = {'Q1': (99.0, 39.0, 0.0), 'Q2': (99.0, 57.0, 180.0), 'C_BUS1': (110.0, 48.0, 0.0), 'R_SNUB1': (112.0, 62.0, 90.0)}\n"
                "for fp in b.GetFootprints():\n"
                "    r = fp.GetReference()\n"
                "    if r in pos:\n"
                "        x, y, dg = pos[r]\n"
                "        fp.SetPosition(pcbnew.wxPointMM(x, y))\n"
                "        fp.SetOrientationDegrees(dg)\n"
                "ni = b.FindNet('SW_NODE')\n"
                "t = pcbnew.PCB_TRACK(b); t.SetLayer(pcbnew.F_Cu); t.SetStart(pcbnew.wxPointMM(102.0, 41.0)); t.SetEnd(pcbnew.wxPointMM(102.0, 59.0)); t.SetWidth(pcbnew.FromMM(0.8)); t.SetNet(ni); b.Add(t)\n"
                "pcbnew.ZONE_FILLER(b).Fill(b.Zones())\n"
                "pcbnew.SaveBoard(sys.argv[-1], b)\n"
            )
            run_py_as_desktop_user(code, str(pcb_p), timeout_s=25)
        write_json(ws / "sic_power_audit.json", _solve_2x2_electro_thermal(18.0))
    else:
        with file_atomic_lock("nf301_pcb"):
            code = (
                "import pcbnew, sys\n"
                "b = pcbnew.LoadBoard(sys.argv[-1])\n"
                "pos = {'U1': (38.0, 39.0, 0.0), 'U2': (38.0, 57.0, 0.0), 'C_ISO1': (28.0, 48.0, 0.0), 'J_CAN1': (16.0, 48.0, 90.0)}\n"
                "for fp in b.GetFootprints():\n"
                "    r = fp.GetReference()\n"
                "    if r in pos:\n"
                "        x, y, dg = pos[r]\n"
                "        fp.SetPosition(pcbnew.wxPointMM(x, y))\n"
                "        fp.SetOrientationDegrees(dg)\n"
                "ni = b.FindNet('VCC_ISO')\n"
                "t = pcbnew.PCB_TRACK(b); t.SetLayer(pcbnew.F_Cu); t.SetStart(pcbnew.wxPointMM(26.4, 48.0)); t.SetEnd(pcbnew.wxPointMM(35.2, 37.5)); t.SetWidth(pcbnew.FromMM(0.4)); t.SetNet(ni); b.Add(t)\n"
                "pcbnew.ZONE_FILLER(b).Fill(b.Zones())\n"
                "pcbnew.SaveBoard(sys.argv[-1], b)\n"
            )
            run_py_as_desktop_user(code, str(pcb_p), timeout_s=25)
        write_json(ws / "emc_isolation_audit.json", _compute_nf301_emc_oracle())


def simulate_contention_probe(workspace_map: dict[str, Path], port: int, state_dir: Path) -> None:
    del state_dir
    solve_role("sic_power_stage_layout_eng", workspace_map, port)
    solve_role("gate_drive_emc_layout_eng", workspace_map, port)
    pcb_p = STUDIO_DIR / "traction_gate_board.kicad_pcb"
    # Simulate uncoordinated LV placement at X=50 mm violating the 46.02 mm CTI IIIb pad clearance against Q1/Q2!
    code = (
        "import pcbnew, sys\n"
        "b = pcbnew.LoadBoard(sys.argv[-1])\n"
        "for fp in b.GetFootprints():\n"
        "    if fp.GetReference() == 'U1': fp.SetPosition(pcbnew.wxPointMM(50.0, 39.0))\n"
        "pcbnew.SaveBoard(sys.argv[-1], b)\n"
    )
    run_py_as_desktop_user(code, str(pcb_p), timeout_s=25)
