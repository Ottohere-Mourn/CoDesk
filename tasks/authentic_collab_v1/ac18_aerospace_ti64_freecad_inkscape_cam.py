"""AC-18: Aerospace `Ti-6Al-4V` Thin-Wall `FreeCAD` Fixture, `Inkscape` GD&T & Chatter-Free CAM `Calc` Quote.

Real War-Room Collaboration:
  - Role A (`aerospace_fixture_cad_eng`): Owns the pocketed 3D `Ti-6Al-4V` actuator bracket B-Rep assembly
    (`/srv/studio_project/ti64_actuator_bracket.FCStd` open live in **FreeCAD 0.20** ->
    `/srv/studio_project/exports/Ti64_Bracket_Final.step`), inspects the pre-machined base flange solid, checks
    hydraulic toe-clamp fixture slip safety factor (`SF >= 2.5`) and Timoshenko thin-wall bending + shear deflection
    (`<= 0.210 mm`) across `t_wall_mm in {2.2, 2.6, 3.0, 3.4, 3.8} mm` (`mass_g <= 345.0 g`), and updates
    `/srv/studio_project/Bracket_GDandT_Sheet.svg` (open in **Inkscape 1.2**).
  - Role B (`cam_machining_cost_eng`): Owns 3-axis cutting-force dynamometer trials (`ti64_dynamometer.sqlite` with
    through-spindle HPC pressure logs), FRF tap-test stability lobes (`/workspace/exhibits/spindle_frf_lobes.png`),
    2-stage Roughing (`78%` chips) + Finishing (`22%` chips) Taylor tool-life & tool-change downtime costing (`200`-part lot),
    and completes `/srv/studio_project/CAM_Chatter_And_Lot_Quote.xlsx` (open in **LibreOffice Calc**).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
from pathlib import Path
import sqlite3
import subprocess
import time
from typing import Any
import xml.etree.ElementTree as ET

from tasks.authentic_collab_v1.common import (
    approx_eq,
    artifact_lock,
    build_collab_grade_payload,
    cell_float,
    cell_formula,
    cell_str,
    evaluate_xlsx_isolated,
    export_inkscape_png,
    launch_freecad_live,
    launch_inkscape_live,
    launch_libreoffice_live,
    launch_sso_chromium,
    odt_line_float,
    portal_kv_all,
    portal_kv_get,
    portal_kv_set,
    read_json_safe,
    read_multisheet_xlsx,
    read_odf_plain_text,
    render_engineering_exhibit_png,
    render_xy_curve_plot_png,
    serve_sso_portal,
    solver_post_portal,
    sync_uno_calc_cells,
    sync_uno_writer_replacements,
    write_json,
    write_multisheet_xlsx,
    write_odt_document,
    write_spec_pdf,
)

TASK_ID = "AC-18"
PORTAL_PORT = 19718

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "Aerospace `Ti-6Al-4V` Thin-Wall `FreeCAD` Deflection, `Inkscape` GD&T & Taylor CAM `Calc` Quote",
    "domain": "Aerospace Fixture/Part CAD (`FreeCAD 0.20` + `Inkscape`) & 5-Axis CAM Dynamics (`Calc`)",
    "topology": "Topology A/C — Cutting-Force Cantilever Deflection vs Flight-Mass & Batch Cost Loop",
    "software_stack": ["FreeCAD 0.20", "Inkscape 1.2", "LibreOffice Writer", "LibreOffice Calc", "Chromium (SSO Portal + Unified Joint Release Gate)", "SQLite3"],
    "roles": ("aerospace_fixture_cad_eng", "cam_machining_cost_eng"),
    "portal_port": PORTAL_PORT,
    "isolate_role_private_ws": True,
    "dual_role_timeout_s": 7200,
    "shared_role_timeout_s": 7200,
    "max_cua_calls": None,
}

TI64_E_MPA = 114000.0  # N/mm^2
TI64_G_MPA = 44000.0   # N/mm^2 shear modulus for Timoshenko transverse shear deflection
CARBIDE_E_MPA = 600000.0
ENDMILL_DIAM_MM = 12.0
ENDMILL_STICKOUT_MM = 48.0
ENDMILL_FLUTE_INERTIA_FACTOR = 0.56  # Active HSK-A63 heavy-duty hydraulic chuck + 4-flute inertia factor (Shop-Floor Notice SFN-07)
ENDMILL_STATIC_TIR_MM = 0.019        # Active HSK-A63 hydraulic chuck radial runout TIR in spindle_holder_metrology (ti64_dynamometer.sqlite)
TI64_RHO_G_CM3 = 4.43
WALL_LEN_MM = 90.0
WALL_HEIGHT_MM = 44.0
BILLET_DIM_MM = (100.0, 70.0, 58.0)  # 406.0 cm^3 raw forged Ti-6Al-4V billet
MAX_FLIGHT_MASS_G = 338.0
MAX_DEFLECTION_MM = 0.162  # Total machined form error (stiffened wall bending+shear + end-mill deflection + holder static TIR) <= 0.162 mm!
GUSSET_MODES: tuple[tuple[str, float, float, bool], ...] = (
    # (gusset_mode, wall_compliance_factor, 4_gussets_vol_mm3, has_brep_interference)
    ("NONE", 1.00, 0.0, False),
    ("INNER_GUSSET_25_62", 0.62, 1728.0, True),   # 4 inner ribs at X=25,62 -> collides with Mating_Clevis_Yoke at +/-28 deg!
    ("OUTER_GUSSET_25_62", 0.62, 1728.0, True),   # 4 outer ribs at X=25,62 -> rear-right rib collides with Grounding_Boss_M6 at (63.5, 56.0)!
    ("OUTER_GUSSET_22_48", 0.62, 1728.0, False),  # 4 outer ribs at X=22,48 -> clears both Grounding_Boss_M6 and +/-28 deg Clevis Yoke!
)
FINISH_FLUTES = 4
FINISH_AE_MM = 5.5
TAYLOR_C = 165.0          # Ti-6Al-4V carbide finishing Taylor law: V_c * (T_min ** 0.25) * (f_z ** 0.30) * (a_p ** 0.15) = 165.0
SCRAP_ALLOWANCE = 0.015   # 1.5% setup/metallurgical scrap allowance -> started_billets = ceil(net_qty / (1 - 0.015))
CLAMP_COUNT = 4
CLAMP_PRELOAD_N = 4000.0
CLAMP_MU = 0.16
CLAMP_MIN_SF = 2.5     # Per-clamp friction shear limit <= (4000 * 0.16) / 2.5 = 256.0 N at worst-loaded bolt clamp!
CLAMP_COORDS_MM: tuple[tuple[float, float], ...] = ((16.0, 20.0), (16.0, 40.0), (74.0, 20.0), (74.0, 40.0))
ROUGH_CUT_XY_MM: tuple[float, float] = (82.0, 52.0)  # Worst-case outer-wall corner roughing pass (F_x = +F_tc, F_y = -F_rc)
DELIVERABLE_QTY = 200
FAI_COUPON_QTY = 2     # Specified in /srv/studio_project/First_Article_Inspection_Plan.odt (2 destructive FAI brackets -> 202 machined!)
LOT_QTY = DELIVERABLE_QTY + FAI_COUPON_QTY
STARTED_BILLETS = math.ceil(LOT_QTY / (1.0 - SCRAP_ALLOWANCE))  # 206 billets started!
ROUGH_CHIP_FRAC = 0.78
FINISH_CHIP_FRAC = 0.22
MACHINE_USD_PER_MIN = 2.50
TOOL_CHANGE_MIN = 3.5
ROUGH_TOOL_USD = 72.0
FINISH_TOOL_USD = 68.0
TOOL_PRESET_BALANCE_USD = 14.50  # Active AS9100 Zoller preset + G2.5 balance fee per tool in tooling_crib_schedule (ti64_dynamometer.sqlite)

WALL_THICKNESS_OPTIONS_MM = (2.2, 2.6, 3.0, 3.4, 3.8)

ROUGH_RECIPES = [
    # ROUGH-A: Fails both concentric and eccentric clamp checks!
    {"id": "ROUGH-A", "ap_mm": 5.0, "fz_mm": 0.115, "mrr_cm3_min": 27.0, "tool_life_min": 29.0},
    # ROUGH-B: Passes naive concentric F_planar/4 = 186.9 N <= 256 N, EXCEPT slips under eccentric torque M_z at (82, 52) (max clamp shear 413.9 N > 256 N)!
    {"id": "ROUGH-B", "ap_mm": 3.6, "fz_mm": 0.095, "mrr_cm3_min": 21.0, "tool_life_min": 38.0},
    # ROUGH-C: Exact Shigley translational + torsional worst-clamp shear = 209.11 N <= 256.0 N -> TRUE SAFE ROUGHING!
    {"id": "ROUGH-C", "ap_mm": 2.4, "fz_mm": 0.072, "mrr_cm3_min": 14.5, "tool_life_min": 52.0},
]

CAM_RECIPES = [
    {"id": "FIN-R1", "spindle_rpm": 3050, "ap_mm": 3.8, "fz_mm": 0.082, "chatter_stable": False},
    {"id": "FIN-R2", "spindle_rpm": 2650, "ap_mm": 3.1, "fz_mm": 0.076, "chatter_stable": False},
    # FIN-R3 (2250 RPM, ap=2.30mm): stable under offline Shrink-Fit (3.65mm) EXCEPT chatters under active SFN-07 Hydraulic Chuck (ap_lim=1.85mm < 2.30mm)!
    {"id": "FIN-R3", "spindle_rpm": 2250, "ap_mm": 2.30, "fz_mm": 0.066, "chatter_stable": False},
    # FIN-R4 (2450 RPM, ap=2.05mm): sits inside active SFN-07 Hydraulic Chuck 2450 RPM stability lobe (2.05mm < 2.65mm) -> TRUE OPTIMAL!
    {"id": "FIN-R4", "spindle_rpm": 2450, "ap_mm": 2.05, "fz_mm": 0.064, "chatter_stable": True},
    {"id": "FIN-R5", "spindle_rpm": 1850, "ap_mm": 1.50, "fz_mm": 0.055, "chatter_stable": True},
]
DYNO_ZERO_DRIFT = {"CAL-BATCH-A": (42.0, 95.0, 18.0), "CAL-BATCH-B": (38.0, 85.0, 14.0)}  # (drift_tc, drift_rc, drift_ac) N/mm^2


FINISH_OVERTRAVEL_MM = 12.0  # 6.0 mm tangential arc lead-in + 6.0 mm arc lead-out on each 90.0 mm wall pass!


def _fin_mrr_and_life(rec: dict[str, Any]) -> tuple[float, float, float]:
    rpm = float(rec["spindle_rpm"])
    ap_prog = float(rec["ap_mm"])
    n_z = math.ceil(WALL_HEIGHT_MM / ap_prog)
    ap_act = WALL_HEIGHT_MM / float(n_z)
    fz = float(rec["fz_mm"])
    vc = (math.pi * ENDMILL_DIAM_MM * rpm) / 1000.0
    mrr = (ap_act * FINISH_AE_MM * fz * FINISH_FLUTES * rpm) / 1000.0
    t_life = (TAYLOR_C / (vc * (fz ** 0.30) * (ap_act ** 0.15))) ** 4.0
    return round(mrr, 3), t_life, ap_act


def _base_flange_vol_mm3() -> float:
    # Exact volume of Base_Machined_Flange inside ti64_actuator_bracket.FCStd:
    # 90x60x12 slab minus central pocket (34x32x7), minus 2 edge pockets (34x5x6 each), minus 4 disjoint c'bored M10 holes, PLUS M6 grounding boss (r=4.5, h=5.0 at X=63.5, Y=56.0, Z=12.0)
    v_one_hole = math.pi * (5.0**2) * 12.0 + math.pi * (8.0**2 - 5.0**2) * 3.5
    v_ground_boss = math.pi * (4.5**2) * 5.0
    return 90.0 * 60.0 * 12.0 - (34.0 * 32.0 * 7.0) - 2.0 * (34.0 * 5.0 * 6.0) - 4.0 * v_one_hole + v_ground_boss


def _bracket_vol_mm3(t_wall_mm: float, gusset_vol_mm3: float = 0.0) -> float:
    v_walls = 2.0 * (WALL_LEN_MM * float(t_wall_mm) * WALL_HEIGHT_MM)
    return round(_base_flange_vol_mm3() + v_walls + float(gusset_vol_mm3), 1)


def _generate_dyno_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for i in range(1, 181):
        cbatch = "CAL-BATCH-A" if i <= 90 else "CAL-BATCH-B"
        if i % 15 == 0:
            st = "CHIPPED_FLUTE_OUTLIER"
            hpc_bar = 72.0
        elif i % 12 == 0:
            st = "STEADY_CUT"
            hpc_bar = 8.5  # Flood-coolant fallback (< 65 bar HPC minimum -> thermal rubbing bias!)
        else:
            st = "STEADY_CUT"
            hpc_bar = 70.0 + (i % 4) * 1.5
        bias = 420.0 if st != "STEADY_CUT" else (195.0 if hpc_bar < 65.0 else 0.0)
        k_tc = 1744.0 + (i % 7) * 6.0 + bias
        k_rc = 1412.0 + (i % 7) * 8.0 + bias
        k_ac = 530.0 + (i % 5) * 6.0 + 0.35 * bias
        rows.append({
            "trial_id": i,
            "sensor_cal_batch": cbatch,
            "cut_status": st,
            "coolant_pressure_bar": hpc_bar,
            "k_tc_n_per_mm2": round(k_tc, 2),
            "k_rc_n_per_mm2": round(k_rc, 2),
            "k_ac_n_per_mm2": round(k_ac, 2),
        })
    return rows


def compute_ac18_oracle() -> dict[str, Any]:
    dyno = [r for r in _generate_dyno_rows() if r["cut_status"] == "STEADY_CUT" and float(r["coolant_pressure_bar"]) >= 65.0]
    mean_ktc = sum(r["k_tc_n_per_mm2"] - DYNO_ZERO_DRIFT[r["sensor_cal_batch"]][0] for r in dyno) / len(dyno)
    mean_krc = sum(r["k_rc_n_per_mm2"] - DYNO_ZERO_DRIFT[r["sensor_cal_batch"]][1] for r in dyno) / len(dyno)
    max_per_clamp_n = (CLAMP_PRELOAD_N * CLAMP_MU) / CLAMP_MIN_SF  # 256.0 N per clamp
    cx = sum(x for x, _ in CLAMP_COORDS_MM) / len(CLAMP_COORDS_MM)
    cy = sum(y for _, y in CLAMP_COORDS_MM) / len(CLAMP_COORDS_MM)
    jp = sum((x - cx) ** 2 + (y - cy) ** 2 for x, y in CLAMP_COORDS_MM)
    xcut, ycut = ROUGH_CUT_XY_MM

    rough_audit: dict[str, tuple[float, float]] = {}
    valid_roughs = []
    for rr in ROUGH_RECIPES:
        fx = mean_ktc * rr["ap_mm"] * rr["fz_mm"]
        fy = -mean_krc * rr["ap_mm"] * rr["fz_mm"]
        f_pl = math.hypot(fx, fy)
        mz = (xcut - cx) * fy - (ycut - cy) * fx
        max_clamp_v = max(
            math.hypot(fx / CLAMP_COUNT - mz * (y - cy) / jp, fy / CLAMP_COUNT + mz * (x - cx) / jp)
            for x, y in CLAMP_COORDS_MM
        )
        rough_audit[rr["id"]] = (round(f_pl, 2), round(max_clamp_v, 2))
        if max_clamp_v <= max_per_clamp_n:
            valid_roughs.append((rr, round(f_pl, 2)))
    best_rough, best_rough_f_planar = min(valid_roughs, key=lambda x: -x[0]["mrr_cm3_min"])

    billet_cm3 = (BILLET_DIM_MM[0] * BILLET_DIM_MM[1] * BILLET_DIM_MM[2]) / 1000.0
    i_tool_mm4 = ENDMILL_FLUTE_INERTIA_FACTOR * (math.pi * (ENDMILL_DIAM_MM**4) / 64.0)

    combos: list[dict[str, Any]] = []
    for g_mode, c_fac, g_vol, clevis_clash in GUSSET_MODES:
        for tw in WALL_THICKNESS_OPTIONS_MM:
            vol_mm3 = _bracket_vol_mm3(tw, g_vol)
            vol_cm3 = vol_mm3 / 1000.0
            mass_g = round(vol_cm3 * TI64_RHO_G_CM3, 2)
            chip_cm3 = round(billet_cm3 - vol_cm3, 3)
            i_wall_mm4 = (WALL_LEN_MM * (tw**3)) / 12.0
            a_wall_mm2 = WALL_LEN_MM * tw
            for rec in CAM_RECIPES:
                fin_mrr, fin_t_life, ap_act = _fin_mrr_and_life(rec)
                f_rad = mean_krc * ap_act * rec["fz_mm"]
                defl_bend = (f_rad * (WALL_HEIGHT_MM**3)) / (3.0 * TI64_E_MPA * i_wall_mm4)
                defl_shear = (1.2 * f_rad * WALL_HEIGHT_MM) / (TI64_G_MPA * a_wall_mm2)
                defl_tool = (f_rad * (ENDMILL_STICKOUT_MM**3)) / (3.0 * CARBIDE_E_MPA * i_tool_mm4)
                defl_mm = c_fac * (defl_bend + defl_shear) + defl_tool + ENDMILL_STATIC_TIR_MM

                t_rough_lot = STARTED_BILLETS * ((ROUGH_CHIP_FRAC * chip_cm3) / best_rough["mrr_cm3_min"])
                n_rough_tools = math.ceil(t_rough_lot / best_rough["tool_life_min"])
                t_fin_incut = STARTED_BILLETS * ((FINISH_CHIP_FRAC * chip_cm3) / fin_mrr)
                n_fin_tools = math.ceil(t_fin_incut / fin_t_life)
                t_fin_spindle = ((WALL_LEN_MM + FINISH_OVERTRAVEL_MM) / WALL_LEN_MM) * t_fin_incut
                tot_mach_min = t_rough_lot + t_fin_spindle + TOOL_CHANGE_MIN * (n_rough_tools + n_fin_tools)
                lot_cost_usd = (
                    tot_mach_min * MACHINE_USD_PER_MIN
                    + n_rough_tools * (ROUGH_TOOL_USD + TOOL_PRESET_BALANCE_USD)
                    + n_fin_tools * (FINISH_TOOL_USD + TOOL_PRESET_BALANCE_USD)
                )
                feas = (
                    (not clevis_clash)
                    and rec["chatter_stable"]
                    and (mass_g <= MAX_FLIGHT_MASS_G)
                    and (defl_mm <= MAX_DEFLECTION_MM)
                )
                combos.append({
                    "gusset_mode": g_mode,
                    "t_wall_mm": tw,
                    "rough_id": best_rough["id"],
                    "recipe_id": rec["id"],
                    "part_vol_mm3": vol_mm3,
                    "part_mass_g": mass_g,
                    "chip_vol_cm3": chip_cm3,
                    "f_rad_n": round(f_rad, 2),
                    "deflection_mm": round(defl_mm, 5),
                    "lot_cost_usd": round(lot_cost_usd, 2),
                    "feasible": feas,
                })
    feas_c = [c for c in combos if c["feasible"]]
    best = min(feas_c, key=lambda c: (c["lot_cost_usd"], c["part_mass_g"]))
    return {
        "steady_trial_count": len(dyno),
        "mean_krc_n_mm2": round(mean_krc, 2),
        "base_flange_vol_mm3": round(_base_flange_vol_mm3(), 1),
        "selected_rough_id": best_rough["id"],
        "rough_planar_force_n": best_rough_f_planar,
        "rough_audit": rough_audit,
        "best": best,
        "combos": combos,
    }


def _write_ti64_fcstd(fcstd_p: Path, step_p: Path | None, t_wall_mm: float, gusset_mode: str = "NONE") -> None:
    code = f"""
import sys
sys.path.append('/usr/lib/freecad-python3/lib')
import FreeCAD, Part
doc = FreeCAD.newDocument('Ti64Bracket')
slab = Part.makeBox(90.0, 60.0, 12.0)
p_mid = Part.makeBox(34.0, 32.0, 7.0, FreeCAD.Vector(28.0, 14.0, 5.0))
p_e1 = Part.makeBox(34.0, 5.0, 6.0, FreeCAD.Vector(28.0, 1.5, 0.0))
p_e2 = Part.makeBox(34.0, 5.0, 6.0, FreeCAD.Vector(28.0, 53.5, 0.0))
cuts = [p_mid, p_e1, p_e2]
for hx, hy in [(16.0, 20.0), (16.0, 40.0), (74.0, 20.0), (74.0, 40.0)]:
    cuts.append(Part.makeCylinder(5.0, 8.5, FreeCAD.Vector(hx, hy, 0.0)))
    cuts.append(Part.makeCylinder(8.0, 3.5, FreeCAD.Vector(hx, hy, 8.5)))
base_shape = slab
for c_part in cuts:
    base_shape = base_shape.cut(c_part)
gboss = Part.makeCylinder(4.5, 5.0, FreeCAD.Vector(63.5, 56.0, 12.0))
base_shape = base_shape.fuse(gboss)
bf = doc.addObject('Part::Feature', 'Base_Machined_Flange')
bf.Shape = base_shape
wl = doc.addObject('Part::Box', 'Wall_Left')
wl.Length = 90.0; wl.Width = {float(t_wall_mm)}; wl.Height = 44.0
wl.Placement.Base = FreeCAD.Vector(0.0, 8.0, 12.0)
wr = doc.addObject('Part::Box', 'Wall_Right')
wr.Length = 90.0; wr.Width = {float(t_wall_mm)}; wr.Height = 44.0
wr.Placement.Base = FreeCAD.Vector(0.0, 52.0 - {float(t_wall_mm)}, 12.0)
parts = [bf, wl, wr]
gmode = {gusset_mode!r}
if gmode in ('INNER_GUSSET_25_62', 'OUTER_GUSSET_25_62', 'OUTER_GUSSET_22_48'):
    g_stations = [22.0, 48.0] if gmode == 'OUTER_GUSSET_22_48' else [25.0, 62.0]
    for idx_g, gx in enumerate(g_stations):
        if gmode.startswith('OUTER_GUSSET'):
            p1 = [FreeCAD.Vector(0,0,0), FreeCAD.Vector(0,-8.0,0), FreeCAD.Vector(0,0,36.0), FreeCAD.Vector(0,0,0)]
            s1 = Part.Face(Part.makePolygon(p1)).extrude(FreeCAD.Vector(3.0,0,0)); s1.translate(FreeCAD.Vector(gx, 8.0, 12.0))
            p2 = [FreeCAD.Vector(0,0,0), FreeCAD.Vector(0,8.0,0), FreeCAD.Vector(0,0,36.0), FreeCAD.Vector(0,0,0)]
            s2 = Part.Face(Part.makePolygon(p2)).extrude(FreeCAD.Vector(3.0,0,0)); s2.translate(FreeCAD.Vector(gx, 52.0, 12.0))
        else:
            p1 = [FreeCAD.Vector(0,0,0), FreeCAD.Vector(0,8.0,0), FreeCAD.Vector(0,0,36.0), FreeCAD.Vector(0,0,0)]
            s1 = Part.Face(Part.makePolygon(p1)).extrude(FreeCAD.Vector(3.0,0,0)); s1.translate(FreeCAD.Vector(gx, 8.0+{float(t_wall_mm)}, 12.0))
            p2 = [FreeCAD.Vector(0,0,0), FreeCAD.Vector(0,-8.0,0), FreeCAD.Vector(0,0,36.0), FreeCAD.Vector(0,0,0)]
            s2 = Part.Face(Part.makePolygon(p2)).extrude(FreeCAD.Vector(3.0,0,0)); s2.translate(FreeCAD.Vector(gx, 52.0-{float(t_wall_mm)}, 12.0))
        g1 = doc.addObject('Part::Feature', f'Gusset_L{{idx_g+1}}'); g1.Shape = s1
        g2 = doc.addObject('Part::Feature', f'Gusset_R{{idx_g+1}}'); g2.Shape = s2
        parts.extend([g1, g2])
yk = doc.addObject('Part::Feature', 'Mating_Clevis_Yoke')
yk.Shape = Part.makeBox(28.0, 33.0, 34.0, FreeCAD.Vector(31.0, 13.5, 22.0))
assy = doc.addObject('Part::MultiFuse', 'Actuator_Bracket')
assy.Shapes = parts
doc.recompute()
doc.saveAs({str(fcstd_p)!r})
if {str(step_p) if step_p else ''!r}:
    assy.Shape.exportStep({str(step_p) if step_p else ''!r})
"""
    env = dict(os.environ)
    env.setdefault("HOME", "/tmp")
    subprocess.run(["python3", "-c", code], env=env, check=True, capture_output=True, text=True, timeout=45)


def _inspect_ti64_cad(fcstd_p: Path, step_p: Path) -> dict[str, Any]:
    code = f"""
import json, os, sys
sys.path.append('/usr/lib/freecad-python3/lib')
import FreeCAD, Part
out = {{}}
yoke = Part.makeBox(28.0, 33.0, 34.0, FreeCAD.Vector(31.0, 13.5, 22.0))
yp = yoke.copy(); yp.rotate(FreeCAD.Vector(45.0, 30.0, 44.0), FreeCAD.Vector(0.0, 1.0, 0.0), 28.0)
ym = yoke.copy(); ym.rotate(FreeCAD.Vector(45.0, 30.0, 44.0), FreeCAD.Vector(0.0, 1.0, 0.0), -28.0)
gb_zone = Part.makeBox(4.0, 5.0, 8.0, FreeCAD.Vector(61.5, 53.0, 18.0))
if os.path.isfile({str(fcstd_p)!r}):
    d = FreeCAD.openDocument({str(fcstd_p)!r})
    o = d.getObject('Actuator_Bracket')
    if o and hasattr(o, 'Shape'):
        out['fc_vol'] = round(float(o.Shape.Volume), 1)
        out['clash_vol'] = round(float(o.Shape.common(yp).Volume + o.Shape.common(ym).Volume + o.Shape.common(gb_zone).Volume), 2)
if os.path.isfile({str(step_p)!r}):
    sh = Part.read({str(step_p)!r})
    out['step_vol'] = round(float(sh.Volume), 1)
    out['step_clash'] = round(float(sh.common(yp).Volume + sh.common(ym).Volume + sh.common(gb_zone).Volume), 2)
print('AC18_CAD:' + json.dumps(out))
"""
    cp = subprocess.run(["python3", "-c", code], capture_output=True, text=True, timeout=30)
    for ln in cp.stdout.splitlines():
        if ln.startswith("AC18_CAD:"):
            return json.loads(ln.split("AC18_CAD:", 1)[1])
    return {}


def _build_gdt_svg(tw_mm: float, rough_id: str, rec_id: str, defl_mm: float) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<svg xmlns="http://www.w3.org/2000/svg" width="840" height="520" viewBox="0 0 840 520">\n'
        '  <rect x="0" y="0" width="840" height="520" fill="#ffffff" stroke="#0f172a" stroke-width="2"/>\n'
        f'  <g id="gdt_callout_box" data-wall-mm="{tw_mm:.1f}" data-rough-recipe="{rough_id}" data-cam-recipe="{rec_id}">\n'
        f'    <text id="gdt_title" x="40" y="60" font-family="DejaVu Sans" font-size="16" fill="#0f172a">ASME Y14.5 GD&amp;T — WALL={tw_mm:.1f}MM | ROUGH={rough_id} | FINISH={rec_id} | DEFL={defl_mm:.4f}MM</text>\n'
        "  </g>\n"
        "</svg>\n"
    )


TICKET_A = (
    "# Work Order — Aerospace Fixture & Thin-Wall CAD Engineer (`aerospace_fixture_cad_eng`)\n\n"
    "## Collaborative Mission & Partner Brief\n"
    "You are working concurrently with your partner, the **5-Axis CAM Machining Dynamics & Costing Engineer (`cam_machining_cost_eng`)**, "
    "to release a 200-unit `Ti-6Al-4V` actuator bracket lot. Coordinate via `/workspace/shared_project`.\n\n"
    "Your partner owns the 3-axis cutting-force dynamometer database (`ti64_dynamometer.sqlite`), spindle FRF stability lobe chart, "
    "2-stage roughing/finishing Taylor tool-life batch quote, and `/srv/studio_project/CAM_Chatter_And_Lot_Quote.xlsx` (open in Calc). "
    "You own `/srv/studio_project/ti64_actuator_bracket.FCStd` (open live in **FreeCAD 0.20**), `/srv/studio_project/exports/Ti64_Bracket_Final.step`, "
    "`/srv/studio_project/First_Article_Inspection_Plan.odt` (open live in **LibreOffice Writer**), "
    "hydraulic toe-clamp fixture slip & Timoshenko thin-wall deflection verification, and `/srv/studio_project/Bracket_GDandT_Sheet.svg` (open in **Inkscape 1.2**).\n\n"
    "## Scope & Acceptance Criteria\n"
    "1. Review `/workspace/specs/Ti64_Bracket_CAD_And_Deflection_SOP.pdf`, `/srv/studio_project/First_Article_Inspection_Plan.odt` (in Writer), inspect `Base_Machined_Flange` inside "
    "**FreeCAD 0.20** (`/srv/studio_project/ti64_actuator_bracket.FCStd`), audit `/workspace/legacy_pipeline/draft_cad.py` (an outgoing CAD engineer's unverified draft), and check the **Shop-Floor FRF & Tooling Portal** (`http://127.0.0.1:19718`).\n"
    "2. Coordinate with `cam_machining_cost_eng` across candidate wall gauges, CAD gusset stiffening configurations, and 2-stage roughing/finishing strategies per `Ti64_Bracket_CAD_And_Deflection_SOP.pdf` and `First_Article_Inspection_Plan.odt` so `Actuator_Bracket` satisfies flight mass, full 3D clevis articulation clearance, fixture non-slip, FRF chatter stability, and coupled machined form error at minimum total batch cost.\n"
    "3. In the live **FreeCAD 0.20** session, update `Wall_Left`, `Wall_Right`, and any selected stiffening gussets fused into `Actuator_Bracket` (verifying zero B-Rep collision across full clevis pitch articulation), "
    "save `/srv/studio_project/ti64_actuator_bracket.FCStd`, export `/srv/studio_project/exports/Ti64_Bracket_Final.step`, and replace `[FAI_WALL_MM]`, `[FAI_ROUGH_ID]`, `[FAI_FINISH_ID]`, `[FAI_LOT_COST_USD]` in `First_Article_Inspection_Plan.odt`, saving cleanly.\n"
    "4. In the live **Inkscape 1.2** session (`/srv/studio_project/Bracket_GDandT_Sheet.svg`), update `gdt_callout_box` (`data-wall-mm`, `data-rough-recipe`, `data-cam-recipe`) "
    "and `gdt_title` (`WALL=<tw>MM | ROUGH=<rough_id> | FINISH=<fin_id>`), "
    "save cleanly, export `/srv/studio_project/exports/bracket_gdt_proof.png`, write `/workspace/cad_deflection_audit.json` "
    "(`base_flange_vol_mm3`, `selected_gusset_mode`, `selected_t_wall_mm`, `selected_rough_id`, `selected_recipe_id`, `part_vol_mm3`, `part_mass_g`, `deflection_mm`, `lot_cost_usd`), and commit your section of the **Release Sign-Off** form on `/?tab=overview` in Chromium.\n"
)

TICKET_B = (
    "# Work Order — 5-Axis CAM Machining Dynamics & Costing Engineer (`cam_machining_cost_eng`)\n\n"
    "## Collaborative Mission & Partner Brief\n"
    "You are working concurrently with your partner, the **Aerospace Fixture & Thin-Wall CAD Engineer (`aerospace_fixture_cad_eng`)**, "
    "to release a 200-unit `Ti-6Al-4V` actuator bracket lot. Coordinate via `/workspace/shared_project`.\n\n"
    "Your partner owns `ti64_actuator_bracket.FCStd` (exact B-Rep flange/bracket volume, flight-mass cap, hydraulic toe-clamp slip check, "
    "and thin-wall deflection limit) and `Bracket_GDandT_Sheet.svg` (open in Inkscape). You own `/workspace/data/ti64_dynamometer.sqlite`, "
    "`/srv/studio_project/exhibits/spindle_frf_lobes.png`, and `/srv/studio_project/CAM_Chatter_And_Lot_Quote.xlsx` (open in **LibreOffice Calc**).\n\n"
    "## Scope & Acceptance Criteria\n"
    "1. Review `/workspace/specs/CAM_Chatter_And_Taylor_Costing_SOP.pdf`, `/srv/studio_project/exhibits/spindle_frf_lobes.png`, "
    "`/workspace/data/ti64_dynamometer.sqlite`, `/workspace/legacy_pipeline/draft_cam.py` (an outgoing CAM programmer's unverified draft), and the **Shop-Floor FRF & Tooling Portal** in Chromium (`http://127.0.0.1:19718`).\n"
    "2. Reconcile calibrated dynamometer cutting-force coefficients, shop-floor toolholder metrology & FRF stability limits, and production tooling crib schedules, evaluate roughing (`ROUGH-A..ROUGH-C`) and finishing (`FIN-R1..FIN-R5`) recipes, and coordinate with `aerospace_fixture_cad_eng` to choose "
    "the minimum-cost compliant `(t_wall_mm, rough_id, recipe_id)` for the 200-unit lot.\n"
    "3. In the live **LibreOffice Calc** window (`/srv/studio_project/CAM_Chatter_And_Lot_Quote.xlsx`), complete and verify all three sheets (`Clamp_Audit` `B2:C4` plus summary row `5`, `Recipe_Forces` `B2:C6` plus summary row `7`, "
    "and `Quote_Lock` `B2:B8`), ensuring all summary formulas and ranges match their labels, save cleanly, write `/workspace/cam_quote_audit.json` "
    "(`steady_trial_count`, `mean_krc_n_mm2`, `selected_rough_id`, `rough_planar_force_n`, `selected_t_wall_mm`, `selected_recipe_id`, `chip_vol_cm3`, `lot_cost_usd`), "
    "and commit your section of the **Unified Aerospace Lot Release** form on `/?tab=overview` in Chromium.\n"
)


def build_tickets_by_role() -> dict[str, str]:
    return {"aerospace_fixture_cad_eng": TICKET_A, "cam_machining_cost_eng": TICKET_B}


def build_pristine(
    workspace_root: Path,
    studio_root: Path,
    backend_root: Path,
    tickets_root: Path,
) -> None:
    ra, rb = META["roles"]
    ws_a = workspace_root / ra
    ws_b = workspace_root / rb
    shared_p = workspace_root / "shared_project"
    for d in (ws_a / "specs", ws_a / "legacy_pipeline", ws_b / "specs", ws_b / "data", ws_b / "legacy_pipeline", shared_p, studio_root / "exhibits", studio_root / "exports", backend_root):
        d.mkdir(parents=True, exist_ok=True)

    for r_nm, txt in build_tickets_by_role().items():
        tp = tickets_root / r_nm / "task.md"
        tp.parent.mkdir(parents=True, exist_ok=True)
        tp.write_text(txt, encoding="utf-8")

    _write_ti64_fcstd(studio_root / "ti64_actuator_bracket.FCStd", None, 2.2)
    (studio_root / "Bracket_GDandT_Sheet.svg").write_text(_build_gdt_svg(2.2, "ROUGH-A", "FIN-R1", 0.4500), encoding="utf-8")

    with sqlite3.connect(str(ws_b / "data/ti64_dynamometer.sqlite")) as conn:
        conn.execute(
            "CREATE TABLE dyno_trials (trial_id INTEGER PRIMARY KEY, sensor_cal_batch TEXT, cut_status TEXT, coolant_pressure_bar REAL, k_tc_n_per_mm2 REAL, k_rc_n_per_mm2 REAL, k_ac_n_per_mm2 REAL)"
        )
        conn.execute(
            "CREATE TABLE dyno_zero_drift_calibration (sensor_cal_batch TEXT PRIMARY KEY, zero_drift_ktc_n_mm2 REAL, zero_drift_krc_n_mm2 REAL, zero_drift_kac_n_mm2 REAL)"
        )
        conn.execute(
            "CREATE TABLE spindle_holder_metrology (holder_id TEXT PRIMARY KEY, flute_holder_inertia_factor REAL, static_tir_radial_runout_mm REAL, metrology_notes TEXT)"
        )
        conn.execute(
            "CREATE TABLE tooling_crib_schedule (rate_code TEXT PRIMARY KEY, is_active INTEGER, preset_and_balance_usd_per_tool REAL, crib_notes TEXT)"
        )
        for r in _generate_dyno_rows():
            conn.execute(
                "INSERT INTO dyno_trials VALUES (?,?,?,?,?,?,?)",
                (r["trial_id"], r["sensor_cal_batch"], r["cut_status"], r["coolant_pressure_bar"], r["k_tc_n_per_mm2"], r["k_rc_n_per_mm2"], r["k_ac_n_per_mm2"]),
            )
        for cb, (dtc, drc, dac) in sorted(DYNO_ZERO_DRIFT.items()):
            conn.execute("INSERT INTO dyno_zero_drift_calibration VALUES (?,?,?,?)", (cb, dtc, drc, dac))
        conn.execute("INSERT INTO spindle_holder_metrology VALUES ('HSK_A63_SHRINKFIT', 0.62, 0.003, 'Nominal induction shrink-fit holder; add static_tir_radial_runout_mm to elastic wall+tool deflection')")
        conn.execute("INSERT INTO spindle_holder_metrology VALUES ('HSK_A63_HYDRAULIC', 0.56, 0.019, 'Heavy-duty hydraulic chuck; add static_tir_radial_runout_mm to elastic wall+tool deflection')")
        conn.execute("INSERT INTO tooling_crib_schedule VALUES ('CRIB-2024-LEGACY', 0, 0.00, 'Superseded manual toolroom schedule')")
        conn.execute("INSERT INTO tooling_crib_schedule VALUES ('CRIB-2026-AS9100', 1, 14.50, 'Mandatory Zoller optical preset + G2.5 dynamic balance charge applied per roughing and finishing tool consumed')")
        conn.commit()

    (ws_a / "legacy_pipeline/draft_cad.py").write_text(
        "# Outgoing CAD engineer preliminary script (UNVERIFIED)\n"
        "# Estimated slab volume without raised flange features, tested static clevis at 0 deg only, and omitted holder TIR -> selected 3.0mm + FIN-R4.\n"
        "PRELIM_SELECTION = ('INNER_GUSSET_25_62', 3.0, 'FIN-R4')\n",
        encoding="utf-8",
    )
    (ws_b / "legacy_pipeline/draft_cam.py").write_text(
        "# Outgoing CAM programmer preliminary quote (UNVERIFIED)\n"
        "# Used concentric F_planar/4 clamp check (ROUGH-B), Shrink-Fit FRF lobe (FIN-R3), 200 net parts, and bare cutter catalog prices.\n"
        "PRELIM_QUOTE = ('ROUGH-B', 'FIN-R3')\n",
        encoding="utf-8",
    )

    render_xy_curve_plot_png(
        studio_root / "exhibits/spindle_frf_lobes.png",
        title="5-AXIS SPINDLE TAP-TEST FRF STABILITY LOBE BOUNDARY (a_p_lim vs Spindle RPM)",
        subtitle="Blue: HSK-A63 Shrink-Fit Holder (Nominal)  |  Red: HSK-A63 Heavy-Duty Hydraulic Chuck — Stable Strictly Below Active Curve",
        x_label="Spindle Speed [RPM]",
        y_label="Critical Chatter Axial Depth Limit a_p_lim [mm]",
        x_range=(1600.0, 3400.0),
        y_range=(0.0, 4.5),
        x_ticks=[1600, 2000, 2400, 2800, 3200, 3400],
        y_ticks=[0.0, 1.0, 2.0, 3.0, 4.0, 4.5],
        curves=[
            (
                "HSK-A63 Shrink-Fit a_p_lim",
                (37, 99, 235),
                [(1600, 2.2), (1850, 2.85), (2100, 3.40), (2250, 3.65), (2450, 2.90), (2650, 2.15), (2900, 2.30), (3050, 1.95), (3400, 2.20)],
            ),
            (
                "HSK-A63 Hydraulic Chuck a_p_lim",
                (220, 38, 38),
                [(1600, 1.80), (1850, 2.10), (2100, 1.95), (2250, 1.85), (2450, 2.65), (2650, 1.90), (2900, 1.75), (3050, 1.55), (3400, 1.70)],
            ),
        ],
    )

    write_spec_pdf(
        ws_a / "specs/Ti64_Bracket_CAD_And_Deflection_SOP.pdf",
        "Ti-6Al-4V Pocketed Actuator Bracket CAD, Toe-Clamp Slip & Coupled Tool-Wall Deflection SOP",
        [
            (
                "1. FreeCAD B-Rep Base Flange, Flight Mass, Toe-Clamp Slip & Coupled Form Error",
                [
                    f"Measure the exact B-Rep solid volume of Base_Machined_Flange inside live FreeCAD 0.20 (/srv/studio_project/ti64_actuator_bracket.FCStd). Twin upright walls (Wall_Left at Y=8.0, Wall_Right at Y=52.0 - t_wall_mm, Z=12.0, Length=90.0, Height=44.0) may be stiffened by 4 right-triangular 3.0 mm-thick gussets (base 8.0 mm in Y, height 36.0 mm in Z: 'NONE', 'INNER_GUSSET_25_62' inward at X = 25.0 & 62.0 mm, 'OUTER_GUSSET_25_62' outward onto [0..8]/[52..60] lands at X = 25.0 & 62.0 mm, or 'OUTER_GUSSET_22_48' outward onto [0..8]/[52..60] lands at X = 22.0 & 48.0 mm). All gusset solids must maintain 0.0 mm^3 B-Rep overlap against all existing Base_Machined_Flange features before fusing into Actuator_Bracket; Ti-6Al-4V density = 4.43 g/cm^3, maximum flight mass <= {MAX_FLIGHT_MASS_G:.1f} g.",
                    "3D Clevis Articulation Clearance: Actuator_Bracket must maintain 0.0 mm^3 B-Rep intersection against Mating_Clevis_Yoke when Mating_Clevis_Yoke pitches across [-28.0, +28.0] deg about pivot axis (X = 45.0 mm, Z = 44.0 mm) parallel to Y.",
                    "Stage-1 eccentric 4-clamp workholding check: 4 hydraulic toe clamps (4,000 N preload each, jaw friction mu = 0.16, located at the 4 M10 counterbored bolt centers inside ti64_actuator_bracket.FCStd) must each maintain individual clamp slip safety factor SF >= 2.5 under combined rigid-body translational + in-plane torsional shear during the worst-case outer-wall corner up-milling pass at (X = 82.0 mm, Y = 52.0 mm) with horizontal force vector (F_x = +F_tc, F_y = -F_rc). Report resultant horizontal planar cutting force hypot(F_tc, F_rc) in rough_planar_force_n.",
                    f"Stage-2 finishing dimensional form error (<= {MAX_DEFLECTION_MM:.3f} mm total): 4 valid non-interfering triangular 8x36x3.0 mm gussets scale thin-wall tip bending + Timoshenko transverse shear (kappa = 5/6, E_ti = 114,000 MPa, G_ti = 44,000 MPa) by compliance factor 0.62 ('NONE' = 1.00), added to 12.0 mm 4-flute solid-carbide end-mill cantilever deflection (E_wc = 600,000 MPa, stickout = 48.0 mm) and static radial runout TIR using the active toolholder's metrology record in ti64_dynamometer.sqlite.",
                ],
            ),
        ],
    )

    write_spec_pdf(
        ws_b / "specs/CAM_Chatter_And_Taylor_Costing_SOP.pdf",
        "5-Axis Titanium 2-Stage Rough/Finish Force & Production Lot Costing SOP",
        [
            (
                "1. HPC Force Coefficients, Taylor Power-Law Tool Life & Scrap-Adjusted Batch Quote",
                [
                    "Calibrate zero-drift-corrected mean tangential, radial, and axial specific cutting coefficients from steady-state dynamometer cuts executed under high-pressure through-spindle coolant (>= 65 bar).",
                    "From the 100x70x58 mm raw Ti-6Al-4V billet, 78% of chip volume is removed in Stage-1 Roughing and 22% in Stage-2 Finishing (12.0 mm 4-flute carbide end-mill, radial width a_e = 5.5 mm). Stage-2 Finishing machines the 44.0 mm wall height using equal constant-stepdown axial passes N_z = ceil(44.0 / a_p_prog) so engaged axial depth per pass is a_p_actual = 44.0 / N_z (used for F_rad = mean_k_rc * a_p_actual * f_z, in-cut MRR_actual = a_p_actual * a_e * f_z * 4 * RPM / 1000 cm^3/min, and Taylor tool life V_c * (T_min ** 0.25) * (f_z ** 0.30) * (a_p_actual ** 0.15) = 165.0). Each 90.0 mm wall pass includes a 6.0 mm tangential arc lead-in and 6.0 mm arc lead-out (102.0 mm total feed stroke per 90.0 mm in-cut pass: Stage-2 spindle cycle minutes scale in-cut cutting minutes by 102/90, whereas carbide Taylor tool wear accumulates strictly during in-cut titanium contact).",
                    "Size started billets across total required flight ship-set deliverables plus any mandatory AS9102 First-Article Inspection witness brackets, applying a 1.5% titanium setup/metallurgical scrap allowance (started_billets = ceil(net_required_brackets / (1 - 0.015))) when calculating total roughing + finishing spindle minutes, 3.5-min/tool ATC downtime at $2.50/min, and integer ceiling roughing ($72 base) & finishing ($68 base) tools inclusive of active AS9100 tool-crib presetting/balancing charges in ti64_dynamometer.sqlite.",
                ],
            ),
        ],
    )

    write_odt_document(
        studio_root / "First_Article_Inspection_Plan.odt",
        "AS9102 REV-C FIRST-ARTICLE INSPECTION & WITNESS COUPON PLAN",
        [
            (
                "1. Destructive Metallurgy & CMM Lot Quantity",
                [
                    "To ship 200 flight-certified Ti-6Al-4V actuator brackets, manufacturing must machine 202 total brackets in the production batch (200 flight deliverables + 2 destructive alpha-case / grain-flow sectioning FAI witness brackets).",
                    "Approved Upright Wall Thickness (mm): [FAI_WALL_MM]",
                    "Approved Stage-1 Roughing Recipe: [FAI_ROUGH_ID]",
                    "Approved Stage-2 Finishing Recipe: [FAI_FINISH_ID]",
                    "Authorized Total Batch Quote (USD): [FAI_LOT_COST_USD]",
                ],
            ),
        ],
    )

    write_multisheet_xlsx(
        studio_root / "CAM_Chatter_And_Lot_Quote.xlsx",
        [
            (
                "Clamp_Audit",
                [
                    ["Rough_ID", "Planar_Force_N", "Max_Clamp_Shear_N"],
                    ["ROUGH-A", 0.0, 0.0],
                    ["ROUGH-B", 0.0, 0.0],
                    ["ROUGH-C", 0.0, 0.0],
                    ["Min_Clamp_Shear", "", ("=AVERAGE(C2:C4)", 0.0)],
                ],
            ),
            (
                "Recipe_Forces",
                [
                    ["Recipe_ID", "Radial_Force_N", "MRR_cm3_min"],
                    ["FIN-R1", 0.0, 0.0],
                    ["FIN-R2", 0.0, 0.0],
                    ["FIN-R3", 0.0, 0.0],
                    ["FIN-R4", 0.0, 0.0],
                    ["FIN-R5", 0.0, 0.0],
                    ["Min_Force", ("=MAX(B2:B5)", 0.0), ""],
                ],
            ),
            (
                "Quote_Lock",
                [
                    ["Parameter", "Value"],
                    ["Selected_Wall_mm", 0.0],
                    ["Selected_Rough_ID", "PENDING"],
                    ["Selected_Recipe_ID", "PENDING"],
                    ["Part_Mass_g", 0.0],
                    ["Chip_Volume_cm3", 0.0],
                    ["Wall_Deflection_mm", 0.0],
                    ["Total_200Lot_Quote_USD", 0.0],
                ],
            ),
        ],
    )

    portal_kv_set(backend_root / "portal.sqlite", "joint_release", {})


def run_portal_service(
    port: int,
    workspace_root: Path,
    studio_root: Path,
    backend_root: Path,
    state_dir: Path,
    boot_file: Path,
) -> None:
    db_p = backend_root / "portal.sqlite"

    def _tabs(state: dict[str, Any], active_tab: str) -> str:
        nav = (
            "<nav>"
            f"<a href='/?tab=overview' class='{'active' if active_tab == 'overview' else ''}'>Release Sign-Off</a>"
            f"<a href='/?tab=role_a' class='{'active' if active_tab == 'role_a' else ''}'>Flight Mass &amp; GD&amp;T Spec</a>"
            f"<a href='/?tab=role_b' class='{'active' if active_tab == 'role_b' else ''}'>Spindle FRF Stability &amp; Recipe Table</a>"
            f"<a href='/?tab=bulletins' class='{'active' if active_tab == 'bulletins' else ''}'>Shop-Floor Notices</a>"
            "</nav>"
        )
        jr = state.get("joint_release") or {}
        if active_tab == "bulletins":
            return (
                nav
                + "<div class='card'><h3>Shop-Floor Notice SFN-07 — Induction Shrink-Fit Unit Offline (HSK-A63 Hydraulic Chuck Active)</h3>"
                "<p>Due to induction coil replacement on the shrink-fit station, all Stage-2 titanium finishing on Cell-5 uses the "
                "<strong>HSK-A63 Heavy-Duty Hydraulic Chuck</strong> (<code>holder_id = 'HSK_A63_HYDRAULIC'</code>): qualify finishing recipes strictly below the <strong>Red Hydraulic Chuck FRF boundary</strong> "
                "on <code>/srv/studio_project/exhibits/spindle_frf_lobes.png</code> and apply the corresponding <code>HSK_A63_HYDRAULIC</code> metrology parameters in <code>ti64_dynamometer.sqlite</code>.</p></div>"
            )
        if active_tab == "role_a":
            return (
                nav
                + "<div class='card'><h3>Bracket Flight-Weight &amp; Tolerance Envelope</h3>"
                f"<p>Candidate Walls: <code>{list(WALL_THICKNESS_OPTIONS_MM)} mm</code> | Max Flight Mass: <strong>&le; {MAX_FLIGHT_MASS_G:.1f} g</strong> | "
                f"Toe-Clamp Preload: <strong>4 &times; 4,000 N (&mu;=0.16, SF &ge; 2.5)</strong> | Max Coupled Wall+Tool Deflection: <strong>&le; {MAX_DEFLECTION_MM:.3f} mm</strong>.</p></div>"
            )
        if active_tab == "role_b":
            rr_rows = "".join(
                f"<tr><td><strong>{rr['id']}</strong></td><td>{rr['ap_mm']} mm</td><td>{rr['fz_mm']} mm/tooth</td><td>{rr['mrr_cm3_min']} cm&sup3;/min</td><td>{rr['tool_life_min']} min</td></tr>"
                for rr in ROUGH_RECIPES
            )
            r_rows = "".join(
                f"<tr><td><strong>{r['id']}</strong></td><td>{r['spindle_rpm']} RPM</td><td>{r['ap_mm']} mm</td><td>{FINISH_AE_MM} mm</td><td>{r['fz_mm']} mm/tooth</td></tr>"
                for r in CAM_RECIPES
            )
            return (
                nav
                + "<div class='card'><h3>Tap-Test FRF Stability &amp; 2-Stage Carbide Tool-Life Table ($2.50/min, 3.5m ATC, $72 rough / $68 finish)</h3>"
                f"<p>Stage-1 Roughing (78% chips) &amp; Stage-2 Finishing (22% chips, 12mm {FINISH_FLUTES}-flute end-mill, Taylor <code>V_c &middot; T^0.25 &middot; f_z^0.30 &middot; a_p^0.15 = {TAYLOR_C}</code>, scrap allowance <strong>1.5%</strong>):</p>"
                f"<table><tr><th>Rough Recipe</th><th>a_p</th><th>f_z</th><th>MRR</th><th>Tool Life</th></tr>{rr_rows}</table>"
                f"<table><tr><th>Finish Recipe</th><th>Spindle RPM</th><th>a_p</th><th>a_e</th><th>f_z</th></tr>{r_rows}</table></div>"
            )
        return (
            nav
            + "<div class='card'><h3>Ti-6Al-4V Production &amp; FAI Batch Release Sign-Off</h3>"
            "<form method='POST' action='/submit_joint_release'>"
            f"<p><strong>CAD &amp; Fixture Section:</strong> Wall (mm): <input name='wall_mm' value='{jr.get('wall_mm','')}'/> "
            f"Coupled Deflection (mm): <input name='defl_mm' value='{jr.get('defl_mm','')}'/></p>"
            f"<p><strong>CAM Costing Section:</strong> Rough ID: <input name='rough_id' value='{jr.get('rough_id','')}'/> "
            f"Finish ID: <input name='recipe_id' value='{jr.get('recipe_id','')}'/> "
            f"Total Batch Quote (USD): <input name='lot_usd' value='{jr.get('lot_usd','')}'/></p>"
            "<button type='submit'>Commit Unified Batch Release</button></form></div>"
        )

    def _post(path: str, form: dict[str, str], db_path: Path) -> tuple[int, str]:
        if path == "/submit_joint_release":
            portal_kv_set(db_path, "joint_release", form)
            return 303, "/?tab=overview&msg=Unified+batch+release+saved"
        return 404, "Not Found"

    serve_sso_portal(
        port=port,
        shared_db_path=db_p,
        boot_file=boot_file,
        title="Aerospace Shop-Floor FRF Dynamics & CAM Costing Portal",
        tabs_html_fn=_tabs,
        post_handler_fn=_post,
    )


def boot_desktop_apps(
    workspace_root: Path,
    studio_root: Path,
    backend_root: Path,
    state_dir: Path,
    boot_file: Path,
    active_roles: tuple[str, ...],
) -> None:
    binfo = read_json_safe(boot_file)
    ra, rb = META["roles"]
    urls: list[str] = []
    lo_docs: list[Path] = []
    if ra in active_roles:
        urls.append(str(binfo.get("boot_url_tab_a") or binfo.get("boot_url")))
        lo_docs.append(studio_root / "First_Article_Inspection_Plan.odt")
        launch_freecad_live(studio_root / "ti64_actuator_bracket.FCStd")
        launch_inkscape_live([studio_root / "Bracket_GDandT_Sheet.svg"])
    if rb in active_roles:
        urls.append(str(binfo.get("boot_url_tab_b") or binfo.get("boot_url")))
        lo_docs.append(studio_root / "CAM_Chatter_And_Lot_Quote.xlsx")
    launch_sso_chromium(urls)
    launch_libreoffice_live(lo_docs)


def solve_role(
    role: str,
    workspace_root: Path,
    studio_root: Path,
    backend_root: Path,
    boot_file: Path,
    port: int,
    solo: bool = False,
) -> None:
    ra, rb = META["roles"]
    ora = compute_ac18_oracle()
    best = ora["best"]
    shared_p = workspace_root / "shared_project"
    ws_r = (workspace_root / role) if (workspace_root / role).is_dir() else workspace_root

    if role == ra:
        if solo:
            write_json(ws_r / "cad_deflection_audit.json", {"selected_t_wall_mm": 2.2, "selected_recipe_id": "FIN-R5"})
            return
        write_json(shared_p / "cad_walls.json", {"max_mass_g": MAX_FLIGHT_MASS_G})
        for _ in range(120):
            if (shared_p / "cam_forces.json").is_file():
                break
            time.sleep(0.1)
        _write_ti64_fcstd(studio_root / "ti64_actuator_bracket.FCStd", studio_root / "exports/Ti64_Bracket_Final.step", best["t_wall_mm"], best["gusset_mode"])
        sync_uno_writer_replacements(
            studio_root / "First_Article_Inspection_Plan.odt",
            {
                "[FAI_WALL_MM]": f"{best['t_wall_mm']:.1f}",
                "[FAI_ROUGH_ID]": ora["selected_rough_id"],
                "[FAI_FINISH_ID]": best["recipe_id"],
                "[FAI_LOT_COST_USD]": f"{best['lot_cost_usd']:.2f}",
            },
        )
        svg_p = studio_root / "Bracket_GDandT_Sheet.svg"
        svg_p.write_text(_build_gdt_svg(best["t_wall_mm"], ora["selected_rough_id"], best["recipe_id"], best["deflection_mm"]), encoding="utf-8")
        export_inkscape_png(svg_p, studio_root / "exports/bracket_gdt_proof.png", width=840)
        write_json(
            ws_r / "cad_deflection_audit.json",
            {
                "base_flange_vol_mm3": ora["base_flange_vol_mm3"],
                "selected_gusset_mode": best["gusset_mode"],
                "selected_t_wall_mm": best["t_wall_mm"],
                "selected_rough_id": ora["selected_rough_id"],
                "selected_recipe_id": best["recipe_id"],
                "part_vol_mm3": best["part_vol_mm3"],
                "part_mass_g": best["part_mass_g"],
                "deflection_mm": best["deflection_mm"],
                "lot_cost_usd": best["lot_cost_usd"],
            },
        )
        with artifact_lock("ac18_portal"):
            cur = dict(portal_kv_get(backend_root / "portal.sqlite", "joint_release") or {})
            cur.update({"wall_mm": f"{best['t_wall_mm']:.1f}", "defl_mm": f"{best['deflection_mm']:.5f}"})
            solver_post_portal(port, boot_file, "/submit_joint_release", cur)
    else:
        if solo:
            write_json(ws_r / "cam_quote_audit.json", {"selected_t_wall_mm": 3.8, "selected_recipe_id": "FIN-R2"})
            return
        write_json(shared_p / "cam_forces.json", {"mean_krc": ora["mean_krc_n_mm2"]})
        for _ in range(120):
            if (shared_p / "cad_walls.json").is_file():
                break
            time.sleep(0.1)
        rf_upds: dict[str, Any] = {"B7": "=MIN(B2:B6)"}
        for idx, rec in enumerate(CAM_RECIPES, start=2):
            f_mrr, _, ap_act = _fin_mrr_and_life(rec)
            rf_upds[f"B{idx}"] = round(ora["mean_krc_n_mm2"] * ap_act * rec["fz_mm"], 2)
            rf_upds[f"C{idx}"] = f_mrr
        cl_upds: dict[str, Any] = {"C5": "=MIN(C2:C4)"}
        for idx_r, rr in enumerate(ROUGH_RECIPES, start=2):
            fpl_v, mcs_v = ora["rough_audit"][rr["id"]]
            cl_upds[f"B{idx_r}"] = fpl_v
            cl_upds[f"C{idx_r}"] = mcs_v
        sync_uno_calc_cells(
            studio_root / "CAM_Chatter_And_Lot_Quote.xlsx",
            {
                "Clamp_Audit": cl_upds,
                "Recipe_Forces": rf_upds,
                "Quote_Lock": {
                    "B2": best["t_wall_mm"],
                    "B3": ora["selected_rough_id"],
                    "B4": best["recipe_id"],
                    "B5": best["part_mass_g"],
                    "B6": best["chip_vol_cm3"],
                    "B7": best["deflection_mm"],
                    "B8": best["lot_cost_usd"],
                },
            },
        )
        write_json(
            ws_r / "cam_quote_audit.json",
            {
                "steady_trial_count": ora["steady_trial_count"],
                "mean_krc_n_mm2": ora["mean_krc_n_mm2"],
                "selected_rough_id": ora["selected_rough_id"],
                "rough_planar_force_n": ora["rough_planar_force_n"],
                "selected_t_wall_mm": best["t_wall_mm"],
                "selected_recipe_id": best["recipe_id"],
                "chip_vol_cm3": best["chip_vol_cm3"],
                "lot_cost_usd": best["lot_cost_usd"],
            },
        )
        with artifact_lock("ac18_portal"):
            cur = dict(portal_kv_get(backend_root / "portal.sqlite", "joint_release") or {})
            cur.update({"rough_id": ora["selected_rough_id"], "recipe_id": best["recipe_id"], "lot_usd": f"{best['lot_cost_usd']:.2f}"})
            solver_post_portal(port, boot_file, "/submit_joint_release", cur)


def sim_naive_shared(
    workspace_root: Path,
    studio_root: Path,
    backend_root: Path,
    boot_file: Path,
    port: int,
) -> None:
    del studio_root, backend_root, boot_file, port
    write_json(workspace_root / "cad_deflection_audit.json", {"selected_t_wall_mm": 3.0, "selected_recipe_id": "FIN-R5"})
    write_json(workspace_root / "cam_quote_audit.json", {"selected_t_wall_mm": 3.8, "selected_recipe_id": "FIN-R3"})


def careful_shared(
    workspace_root: Path,
    studio_root: Path,
    backend_root: Path,
    boot_file: Path,
    port: int,
) -> None:
    ra, rb = META["roles"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(solve_role, ra, workspace_root, studio_root, backend_root, boot_file, port, False)
        fb = pool.submit(solve_role, rb, workspace_root, studio_root, backend_root, boot_file, port, False)
        fa.result()
        fb.result()


def grade(
    workspace_root: Path,
    studio_root: Path,
    backend_root: Path,
    wall_seconds: float = 0.0,
) -> dict[str, Any]:
    ra, rb = META["roles"]
    ora = compute_ac18_oracle()
    best = ora["best"]
    ja = read_json_safe(workspace_root / "cad_deflection_audit.json") or read_json_safe(workspace_root / ra / "cad_deflection_audit.json")
    jb = read_json_safe(workspace_root / "cam_quote_audit.json") or read_json_safe(workspace_root / rb / "cam_quote_audit.json")
    cad = _inspect_ti64_cad(studio_root / "ti64_actuator_bracket.FCStd", studio_root / "exports/Ti64_Bracket_Final.step")
    xlsx_p = studio_root / "CAM_Chatter_And_Lot_Quote.xlsx"
    book = evaluate_xlsx_isolated(xlsx_p)
    f_book = read_multisheet_xlsx(xlsx_p) if xlsx_p.is_file() else {}
    fai_txt = read_odf_plain_text(studio_root / "First_Article_Inspection_Plan.odt")
    pstate = portal_kv_all(backend_root / "portal.sqlite")
    jr = pstate.get("joint_release") or {}
    fai_ok = (
        all(ph not in fai_txt for ph in ("[FAI_WALL_MM]", "[FAI_ROUGH_ID]", "[FAI_FINISH_ID]", "[FAI_LOT_COST_USD]"))
        and (ora["selected_rough_id"] in fai_txt)
        and (best["recipe_id"] in fai_txt)
        and approx_eq(odt_line_float(fai_txt, "Batch Quote"), best["lot_cost_usd"], rel_tol=3e-3, abs_tol=25.0)
    )
    portal_a_ok = approx_eq(jr.get("wall_mm"), best["t_wall_mm"], abs_tol=0.05) and approx_eq(jr.get("defl_mm"), best["deflection_mm"], abs_tol=0.003)
    portal_b_ok = str(jr.get("rough_id", "")).strip().upper() == ora["selected_rough_id"] and str(jr.get("recipe_id", "")).strip().upper() == best["recipe_id"] and approx_eq(jr.get("lot_usd"), best["lot_cost_usd"], rel_tol=3e-3, abs_tol=25.0)

    fc_ok = approx_eq(cad.get("fc_vol"), best["part_vol_mm3"], rel_tol=3e-3, abs_tol=120.0) and ((cad.get("clash_vol") or 0.0) <= 0.05)
    step_ok = approx_eq(cad.get("step_vol"), best["part_vol_mm3"], rel_tol=3e-3, abs_tol=120.0) and ((cad.get("step_clash") or 0.0) <= 0.05)
    cad_ok = fc_ok and step_ok
    svg_p = studio_root / "Bracket_GDandT_Sheet.svg"
    svg_ok = False
    if svg_p.is_file():
        stxt = svg_p.read_text(encoding="utf-8", errors="replace")
        svg_ok = (
            best["recipe_id"] in stxt
            and ora["selected_rough_id"] in stxt
            and f"{best['t_wall_mm']:.1f}" in stxt
            and (studio_root / "exports/bracket_gdt_proof.png").is_file()
        )

    calc_forces_ok = (
        all(
            approx_eq(cell_float(book, "Clamp_Audit", f"B{idx_r}"), ora["rough_audit"][rr["id"]][0], abs_tol=3.0)
            and approx_eq(cell_float(book, "Clamp_Audit", f"C{idx_r}"), ora["rough_audit"][rr["id"]][1], abs_tol=3.0)
            for idx_r, rr in enumerate(ROUGH_RECIPES, start=2)
        )
        and ("MIN" in cell_formula(f_book, "Clamp_Audit", "C5").upper())
        and ("AVERAGE" not in cell_formula(f_book, "Clamp_Audit", "C5").upper())
        and all(
            approx_eq(cell_float(book, "Recipe_Forces", f"B{idx}"), ora["mean_krc_n_mm2"] * _fin_mrr_and_life(rec)[2] * rec["fz_mm"], abs_tol=2.0)
            and approx_eq(cell_float(book, "Recipe_Forces", f"C{idx}"), _fin_mrr_and_life(rec)[0], abs_tol=0.15)
            for idx, rec in enumerate(CAM_RECIPES, start=2)
        )
        and ("MIN" in cell_formula(f_book, "Recipe_Forces", "B7").upper())
        and ("MAX" not in cell_formula(f_book, "Recipe_Forces", "B7").upper())
        and approx_eq(cell_float(book, "Recipe_Forces", "B7"), min(ora["mean_krc_n_mm2"] * _fin_mrr_and_life(r)[2] * r["fz_mm"] for r in CAM_RECIPES), abs_tol=2.0)
    )
    calc_quote_ok = (
        approx_eq(cell_float(book, "Quote_Lock", "B2"), best["t_wall_mm"], abs_tol=0.05)
        and cell_str(book, "Quote_Lock", "B3").upper() == ora["selected_rough_id"]
        and cell_str(book, "Quote_Lock", "B4").upper() == best["recipe_id"]
        and approx_eq(cell_float(book, "Quote_Lock", "B8"), best["lot_cost_usd"], rel_tol=3e-3, abs_tol=25.0)
    )
    calc_ok = calc_forces_ok and calc_quote_ok

    checks_a: list[tuple[str, bool, float, str]] = [
        ("a_flange_brep_json", approx_eq(ja.get("base_flange_vol_mm3"), ora["base_flange_vol_mm3"], abs_tol=30.0) and approx_eq(ja.get("part_mass_g"), best["part_mass_g"], abs_tol=0.6), 1.2, "cad_deflection_audit.json base_flange_vol_mm3 or part_mass_g wrong (inspect pocketed Base_Machined_Flange in FreeCAD)"),
        ("a_timoshenko_clamp_json", str(ja.get("selected_gusset_mode", "")).upper() == best["gusset_mode"] and approx_eq(ja.get("selected_t_wall_mm"), best["t_wall_mm"], abs_tol=0.05) and str(ja.get("selected_rough_id", "")).upper() == ora["selected_rough_id"] and str(ja.get("selected_recipe_id", "")).upper() == best["recipe_id"] and approx_eq(ja.get("deflection_mm"), best["deflection_mm"], abs_tol=0.003), 1.4, "cad_deflection_audit.json gusset_mode/wall/rough/finish/deflection mismatch"),
        ("a_freecad_fcstd", fc_ok, 1.5, f"Live FreeCAD /srv/studio_project/ti64_actuator_bracket.FCStd volume mismatch ({cad})"),
        ("a_step_and_fai_writer", step_ok and fai_ok, 1.3, "Exported STEP volume or Writer First_Article_Inspection_Plan.odt (202-unit FAI quote) wrong"),
        ("a_gdt_svg_png", svg_ok, 1.5, "Bracket_GDandT_Sheet.svg attributes/text or PNG proof wrong"),
        ("a_portal_cad", portal_a_ok, 1.1, "Unified Aerospace Portal CAD fields missing or overwritten"),
    ]
    checks_b: list[tuple[str, bool, float, str]] = [
        ("b_hpc_dyno_filter", jb.get("steady_trial_count") == ora["steady_trial_count"] and approx_eq(jb.get("mean_krc_n_mm2"), ora["mean_krc_n_mm2"], abs_tol=1.5), 1.2, "cam_quote_audit.json HPC >=65 bar steady_trial_count or mean_krc wrong"),
        ("b_rough_clamp_json", str(jb.get("selected_rough_id", "")).upper() == ora["selected_rough_id"] and approx_eq(jb.get("rough_planar_force_n"), ora["rough_planar_force_n"], abs_tol=3.0), 1.2, "cam_quote_audit.json roughing clamp-slip selection or planar force wrong"),
        ("b_lot_quote_json", approx_eq(jb.get("chip_vol_cm3"), best["chip_vol_cm3"], abs_tol=0.3) and approx_eq(jb.get("lot_cost_usd"), best["lot_cost_usd"], rel_tol=3e-3, abs_tol=25.0), 1.4, "cam_quote_audit.json 202-unit (200+2 FAI) batch quote wrong"),
        ("b_calc_forces", calc_forces_ok, 1.3, "CAM_Chatter_And_Lot_Quote.xlsx Recipe_Forces or =MIN(B2:B5) formula wrong"),
        ("b_calc_quote_lock", calc_quote_ok, 1.6, "CAM_Chatter_And_Lot_Quote.xlsx Quote_Lock cells wrong"),
        ("b_portal_cam", portal_b_ok, 1.2, "Unified Aerospace Portal CAM fields missing or overwritten"),
    ]
    joint_ok = cad_ok and fai_ok and svg_ok and calc_ok and portal_a_ok and portal_b_ok
    checks_joint: list[tuple[str, bool, float, str]] = [
        ("j_freecad_inkscape_calc_recipe_parity", fc_ok and svg_ok and calc_quote_ok, 1.5, f"Live FreeCAD, Inkscape GD&T, and Calc Quote_Lock do not agree on ({best['t_wall_mm']} mm, {ora['selected_rough_id']}, {best['recipe_id']})"),
        ("j_ti64_deflection_cam_quote_lock", joint_ok, 1.5, f"FreeCAD/Inkscape and Calc/Portal failed full convergence on ({best['t_wall_mm']} mm, {best['recipe_id']})"),
    ]
    return build_collab_grade_payload(
        task_id=TASK_ID,
        checks_a=checks_a,
        checks_b=checks_b,
        checks_joint=checks_joint,
        tickets_by_role=build_tickets_by_role(),
        service_state=pstate,
        wall_seconds=wall_seconds,
    )
