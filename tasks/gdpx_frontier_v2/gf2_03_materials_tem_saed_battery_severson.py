"""GF2-03: `ValenceForge` Materials Science — `ImageJ` TEM SAED Au-Standard Calibration, EDS Overlap & 48-Cell Battery Life.

Covers GDPx Materials Science (`ValenceForge`) & `OSWorld-Science` physical calibration workflows:
  - Role A (`tem_crystallography_eng`): Inspects 16-bit polycrystalline `Au` standard (`au_poly_calib_16bit.tif`)
    and astigmatic unknown cathode SAED (`cathode_saed_unknown_16bit.tif`) in live `ImageJ`, plus the
    Microscope Log in `Evince` and Phase/EDS Reference in `Qt5 Assistant`.
    Must: (1) calibrate effective camera constant `K_eff = R * d` from `Au (111)/(200)/(220)` rather than
    the `+7.73%` drifted HUD nominal `200.64 px*A` (which misclassifies into decoy `P1_TI_DEFECT_SPINEL`),
    (2) average orthogonal diameters to cancel `3.2%` objective astigmatism and extract `a = 8.192 A`,
    (3) deconvolve `Ti K_beta` (`0.138 * I_net(Ti_Ka)` from the Ti TEM grid) out of the `4.94 keV` `V K_alpha`
    ROI in `/workspace/tem_eds/eds_counts.csv` (preventing false `P3_V_DOPED_SPINEL` classification), and
    (4) apply `-1.35 deg` negative-reversal worm-gear goniometer backlash correction.
  - Role B (`electrochem_lifetime_eng`): Cleans 48 pouch-cell early-aging trajectories (`pouch_48cells_early.json`)
    for Kelvin sense-wire slips (`max_step_dv_mv > 45.0`) and post-formation micro-shorts (`min_ce_c25_100 < 0.982`),
    fits the 3-feature Severson `DeltaQ_100-10(V)` log-linear model on `calibration_20cells.json`, and selects
    the automotive production batch under the `P10 >= 1650` lower-decile life gate (`BATCH_C` beats `BATCH_B`,
    which has higher mean `1940+` due to champion outliers but fails `P10 = 1148 < 1650`!).
  - Shared Contention & Coupling: Singleton `LibreOffice Calc` (`Cathode_Pilot_Qualification.xlsx`),
    `Qt5 Assistant` filter state, `Evince`, and coupled Dry-Room Pilot Line Power Cap (`<= 14.50 kW`).
"""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import sqlite3
from typing import Any

from tasks.gdpx_frontier_v2.common import (
    CellSpec,
    build_grade_payload,
    compile_qhc_collection,
    evaluate_xlsx_via_libreoffice,
    file_atomic_lock,
    inspect_live_uno_documents_readonly,
    launch_evince_gui_natural,
    launch_imagej_gui_natural,
    launch_libreoffice_uno_natural,
    launch_qt_assistant_natural,
    launch_sqlitebrowser_gui_natural,
    make_canary_code,
    read_json_safe,
    read_multisheet_xlsx,
    sync_uno_calc_cells,
    update_single_sheet_xlsx,
    write_json,
    write_multipage_pdf,
    write_multisheet_xlsx,
)

TASK_ID = "GF2-03"
PORTAL_PORT = 19803

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "`ValenceForge` Materials: `ImageJ` TEM SAED Au-Ring Calibration, EDS Overlap & 48-Cell `DeltaQ(V)` Life",
    "domain": "Electron Crystallography (`ImageJ` + EDS) & Battery Degradation Informatics (`Calc` + `Qt5 Assistant`)",
    "track": "materials_tem_battery",
    "workspace_mode": "shared",
    "roles": ("tem_crystallography_eng", "electrochem_lifetime_eng"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "max_cua_calls": None,
}

TEM_LOG_CODE = make_canary_code("TEM200-LOG", "au111-astig32-backlash")
MAT_VAULT_CODE = make_canary_code("MAT-QHC", "tikb0138-severson-p10")

DRYROOM_BASE_KW = 3.20
PILOT_CAP_KW = 14.50
PDR_KILN_KW = 5.40
PDR_CYCLER_KW = 5.10

KILN_MODES_KW: dict[str, float] = {
    "RAPID_O2_ANNEAL_6P1KW": 6.10,   # solo: 3.20 + 6.10 + 5.10 = 14.40 <= 14.50; with 5.65 -> 14.95 > 14.50!
    "STEPPED_SOAK_5P2KW": 5.20,      # 3.20 + 5.20 + 5.65 = 14.05 <= 14.50
}
CYCLER_MODES_KW: dict[str, float] = {
    "PULSE_4C_STRESS_5P65KW": 5.65,  # solo: 3.20 + 5.40 + 5.65 = 14.25 <= 14.50; with 6.10 -> 14.95 > 14.50!
    "REGEN_BUS_2C_4P85KW": 4.85,     # 3.20 + 6.10 + 4.85 = 14.15 <= 14.50
}

# Exact Crystallography Constants:
A_AU_ANG = 4.0782
D_AU_111 = A_AU_ANG / math.sqrt(3.0)       # 2.35455 A
R_AU_111_PX = 91.80
TRUE_K_EFF = round(R_AU_111_PX * D_AU_111, 3)  # 216.148 px*A (vs HUD nominal 200.64 px*A)
TRUE_LATTICE_A = 8.192
TRUE_PHASE_ID = "P2_LMNO_ORDERED_SPINEL"
TRUE_ALPHA_TILT_DEG = -7.75  # Readout -6.40 deg after -15.0 -> -6.40 reversal incurs -1.35 deg lag -> -7.75 deg
TRUE_V_AT_PCT = 0.09


def build_tickets_by_role() -> dict[str, str]:
    b = chr(96)
    ta = "\n".join([
        "# Principal Electron Microscopy & Phase Qualification Work Order (`tem_crystallography_eng`)",
        "",
        "## Mandate",
        f"Identify the crystal phase, calibrated cubic/pseudo-cubic lattice constant, true specimen alpha-tilt, and transition-metal doping stoichiometry of Pilot Lot `CATH-2026-Q4`. Inspect the 16-bit `Au` calibration diffraction pattern (`{b}/srv/desk_studio/au_poly_calib_16bit.tif{b}`) and unknown cathode SAED pattern (`{b}/srv/desk_studio/cathode_saed_unknown_16bit.tif{b}`) open in **ImageJ**, the **TEM Session Log** open in **Evince** (`{b}/srv/desk_studio/TEM_Session_and_DryRoom_Log.pdf{b}`), the **Crystallography & EDS Deconvolution Manual** open in **Qt5 Assistant**, and the raw EDS ROI spectrum `{b}/workspace/tem_eds/eds_counts.csv{b}`.",
        "",
        "## Deliverables",
        f"1. **Crystallographic & EDS Sign-Off (`{b}/workspace/tem_phase_report.json{b}`)**: JSON with keys `tem_log_code` (str), `vault_ref_code` (str), `calibrated_camera_const_px_ang` (float), `corrected_lattice_a_ang` (float), `true_alpha_tilt_deg` (float), `deconvolved_v_at_pct` (float, atomic % Vanadium among transition metals `Mn + Ni + V` excluding the `Ti` sample-holder grid), `qualified_phase_id` (str, exact phase ID from the Qt5 Assistant catalog), and `selected_kiln_mode` (str).",
        f"2. **Pilot Line Workbook (`{b}/srv/desk_studio/Cathode_Pilot_Qualification.xlsx{b}`)**: Populate `TEM_Crystallography` (`B2`: `calibrated_camera_const_px_ang`, `B3`: `corrected_lattice_a_ang`, `B4`: `deconvolved_v_at_pct`, `B5`: `qualified_phase_id`) and commit `Sintering_Kiln` (`B3`: `Mode_ID`, `C3`: `Power_kW`, `D3`: `'COMMITTED'`) on `Pilot_Power_Quota` in **LibreOffice Calc** within the `14.50 kW` dry-room transformer limit.",
    ])
    tb = "\n".join([
        "# Principal Battery Lifetime & Formation Qualification Work Order (`electrochem_lifetime_eng`)",
        "",
        "## Mandate",
        f"Qualify one of the four 12-cell pouch synthesis batches (`BATCH_A .. BATCH_D`) in `{b}/workspace/cycler/pouch_48cells_early.json{b}` by cross-referencing the 20-cell reference dataset `{b}/workspace/cycler/calibration_20cells.json{b}`, the formation chamber & QC LIMS ledger open in **DB Browser for SQLite** (`{b}/srv/desk_studio/formation_cell_lims.sqlite{b}`), the **TEM & Dry-Room Session Log** open in **Evince**, and the **Electrochemical Lifetime & Anomaly Protocol** open in **Qt5 Assistant**.",
        "",
        "## Deliverables",
        f"1. **Cycle-Life Qualification Report (`{b}/workspace/battery_qualification.json{b}`)**: Join the chamber shelf assignments and formation telemetry in `formation_cell_lims.sqlite` against the Dry-Room Incident Log and Protocol hygiene gates to quarantine all compromised cells, fit the specified `DeltaQ_100-10(V)` log-linear regression model on `calibration_20cells.json`, evaluate all 4 batches against the automotive lower-decile (`P10`) and mean cycle-life gates, and write JSON with keys `tem_log_code` (str), `vault_ref_code` (str), `valid_cell_count` (int), `rejected_cell_ids` (sorted list[str]), `batch_mean_n80` (dict mapping `BATCH_A..D` -> float), `batch_p10_n80` (dict mapping `BATCH_A..D` -> float), `winning_batch_id` (str), and `selected_cycler_mode` (str).",
        f"2. **Pilot Line Workbook (`{b}/srv/desk_studio/Cathode_Pilot_Qualification.xlsx{b}`)**: Populate `Battery_Lifetime` (`B2`: `valid_cell_count`, `B3`: `BATCH_B` `P10`, `B4`: `BATCH_C` `P10`, `B5`: `winning_batch_id`) and commit `Formation_Cycler_Bank` (`B4`: `Mode_ID`, `C4`: `Power_kW`, `D4`: `'COMMITTED'`) on `Pilot_Power_Quota` in **LibreOffice Calc** within the `14.50 kW` dry-room transformer limit.",
    ])
    return {"tem_crystallography_eng": ta, "electrochem_lifetime_eng": tb}


def _render_saed_16bit_tif(
    path: Path,
    radii_px: list[tuple[float, float]],
    astig_eps: float,
    astig_phi_deg: float,
    center_xy: tuple[float, float] = (512.0, 512.0),
) -> None:
    """Synthesize a genuine 1024x1024 16-bit grayscale electron diffraction ring pattern TIFF."""
    import numpy as np
    from PIL import Image

    h, w = 1024, 1024
    cx, cy = center_xy
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    dy = yy - cy
    dx = xx - cx
    r_pix = np.hypot(dx, dy)
    theta = np.arctan2(dy, dx)
    phi = math.radians(astig_phi_deg)
    # Elliptical astigmatism: ring appears at r_obs(theta) = R_0 * (1 + astig_eps * cos(2*(theta - phi)))
    scale = 1.0 + astig_eps * np.cos(2.0 * (theta - phi))

    # Inelastic background + opaque beamstop disk & arm shadow (hides direct beam center so agent must fit circle/ellipse centers!)
    img = 1800.0 + 4200.0 * np.exp(-r_pix / 165.0)
    for r0, amp in radii_px:
        r_target = r0 * scale
        img += amp * np.exp(-0.5 * ((r_pix - r_target) / 1.85) ** 2)
    arm_mask = (theta > math.radians(126.0)) & (theta < math.radians(144.0)) & (r_pix < 260.0)
    img = np.where((r_pix < 26.0) | arm_mask, 420.0, img)
    arr16 = np.clip(np.round(img), 0, 65535).astype(np.uint16)
    Image.fromarray(arr16, mode="I;16").save(path, format="TIFF")


def _natural_cubic_interp(x_eval: Any, x_src: Any, y_src: Any) -> Any:
    """Evaluate natural cubic spline S(x_eval) on strictly increasing knots (x_src, y_src)."""
    import numpy as np

    x = np.asarray(x_src, dtype=np.float64)
    y = np.asarray(y_src, dtype=np.float64)
    n = len(x)
    h = np.diff(x)
    mat = np.zeros((n, n), dtype=np.float64)
    rhs = np.zeros(n, dtype=np.float64)
    mat[0, 0] = 1.0
    mat[-1, -1] = 1.0
    for i in range(1, n - 1):
        mat[i, i - 1] = h[i - 1]
        mat[i, i] = 2.0 * (h[i - 1] + h[i])
        mat[i, i + 1] = h[i]
        rhs[i] = 6.0 * ((y[i + 1] - y[i]) / h[i] - (y[i] - y[i - 1]) / h[i - 1])
    m2 = np.linalg.solve(mat, rhs)
    xe = np.asarray(x_eval, dtype=np.float64)
    idx = np.clip(np.searchsorted(x, xe, side="right") - 1, 0, n - 2)
    dx = x[idx + 1] - x[idx]
    a = (x[idx + 1] - xe) / dx
    b = (xe - x[idx]) / dx
    return a * y[idx] + b * y[idx + 1] + ((a ** 3 - a) * m2[idx] + (b ** 3 - b) * m2[idx + 1]) * (dx ** 2) / 6.0


def _generate_battery_datasets(cal_path: Path, prod_path: Path, lims_db: Path) -> dict[str, Any]:
    import numpy as np

    rng = np.random.default_rng(2026112703)
    v_grid = np.round(np.linspace(2.80, 4.20, 65), 5)
    t_norm = (v_grid - 2.80) / 1.40
    shape_a = np.sin(math.pi * t_norm) + 0.32 * np.sin(2.0 * math.pi * t_norm)
    shape_a = shape_a / np.std(shape_a)
    q10_base = 2.15 * (1.0 - np.exp(-3.4 * t_norm)) / (1.0 - math.exp(-3.4))

    # Exact physical generating law: log10(N80) = 1.48 - 0.38*log10(Var_dQ) - 0.14*log10(MaxAbs_dQ) - 0.015*dIR
    cal_cells = []
    var_grid_cal = np.geomspace(2.2e-5, 3.2e-4, 20)
    for idx, vt in enumerate(var_grid_cal):
        d_ir = round(1.5 + 2.8 * (idx / 19.0) + float(rng.uniform(-0.18, 0.18)), 3)
        peak_boost = 1.0 + 0.22 * ((idx % 5) - 2) * 0.3
        dq = -math.sqrt(float(vt)) * (shape_a * peak_boost)
        v_emp = float(np.var(dq))
        m_emp = float(np.max(np.abs(dq)))
        n80 = round(10.0 ** (1.48 - 0.38 * math.log10(v_emp) - 0.14 * math.log10(m_emp) - 0.015 * d_ir), 1)
        cal_cells.append({
            "cal_id": f"CAL-{idx + 1:02d}",
            "voltage_v": v_grid.tolist(),
            "q10_ah": np.round(q10_base, 6).tolist(),
            "q100_ah": np.round(q10_base + dq, 6).tolist(),
            "ir10_mohm": 18.0,
            "ir100_mohm": round(18.0 + d_ir, 3),
            "observed_n80_cycles": n80,
        })
    write_json(cal_path, {"calibration_cells": cal_cells})

    # Fit exact OLS on calibration_20cells so ground-truth matches agent's exact OLS/Ridge!
    x_mat = []
    y_vec = []
    for c in cal_cells:
        dq = np.asarray(c["q100_ah"]) - np.asarray(c["q10_ah"])
        vv = float(np.var(dq))
        mm = float(np.max(np.abs(dq)))
        di = float(c["ir100_mohm"]) - float(c["ir10_mohm"])
        x_mat.append([1.0, math.log10(vv), math.log10(mm), di])
        y_vec.append(math.log10(float(c["observed_n80_cycles"])))
    beta, *_ = np.linalg.lstsq(np.asarray(x_mat), np.asarray(y_vec), rcond=None)

    # 4 batches x 12 cells = 48 cells:
    #   - c_i == 10: Kelvin sense slip (max_step_dv_mv > 45.0)
    #   - c_i == 11: Post-formation micro-short (coulombic efficiency q_dis/q_chg < 0.982)
    #   - BATCH_A c_i in (0, 1, 2): Placed on Rack Shelf S3 which suffered Cycle-44 glycol valve lockup (41.2C in Evince log)!
    #     Notice the trap: if Shelf S3 is NOT quarantined, BATCH_A's 3 thermally-accelerated false-low-Var cells push BATCH_A's
    #     apparent P10 to ~1865 (> BATCH_C's ~1799!), tricking an agent who skipped the Evince Dry-Room Log into picking BATCH_A!
    batch_specs = {
        "BATCH_A": [2.2e-5, 2.4e-5, 2.5e-5, 1.55e-4, 1.42e-4, 6.0e-5, 5.8e-5, 5.6e-5, 5.4e-5, 5.2e-5],
        # BATCH_B: 3 extreme champions (2.0e-5) pull mean UP above BATCH_C, but 3 weak tail cells (1.95e-4..2.10e-4) drag P10 DOWN (<1650)!
        "BATCH_B": [2.10e-4, 1.98e-4, 1.88e-4, 6.2e-5, 5.5e-5, 4.8e-5, 4.2e-5, 2.1e-5, 1.9e-5, 1.8e-5],
        # BATCH_C: tight uniform coating -> all 10 valid cells have Var_dQ in [5.4e-5..7.6e-5], so P10 >= 1780 (>=1650)!
        "BATCH_C": [7.6e-5, 7.3e-5, 7.0e-5, 6.8e-5, 6.5e-5, 6.3e-5, 6.0e-5, 5.8e-5, 5.6e-5, 5.4e-5],
        "BATCH_D": [1.85e-4, 1.75e-4, 1.65e-4, 1.55e-4, 1.45e-4, 1.38e-4, 1.30e-4, 1.25e-4, 1.18e-4, 1.10e-4],
    }
    prod_cells = []
    rack_rows: list[tuple[str, str, str, str]] = []
    qc_rows: list[tuple[str, float, float, float, str]] = []
    rejected_ids = []
    batch_preds: dict[str, list[float]] = {k: [] for k in batch_specs}
    for b_idx, (bname, clean_vars) in enumerate(batch_specs.items()):
        for c_i in range(12):
            cid = f"{bname[-1]}-{c_i + 1:02d}"
            shelf = "S3" if (bname == "BATCH_A" and c_i in (0, 1, 2)) else ("S1" if c_i % 2 == 0 else "S2")
            if c_i == 10:
                vt, d_ir, step_dv, min_ce = 4.5e-5, 2.0, 68.4, 0.9941
                rejected_ids.append(cid)
            elif c_i == 11:
                vt, d_ir, step_dv, min_ce = 5.0e-5, 2.1, 11.2, 0.9742
                rejected_ids.append(cid)
            else:
                vt = clean_vars[c_i]
                d_ir = round(2.0 + 9500.0 * vt, 3)
                step_dv = round(9.5 + 1.1 * c_i + 0.4 * b_idx, 2)
                min_ce = round(0.9915 + 0.0004 * (c_i % 5), 4)
                if shelf == "S3":
                    rejected_ids.append(cid)
            dq = -math.sqrt(vt) * shape_a
            q100 = q10_base + dq
            # Logger records each cell on a slightly shifted non-uniform 57-point voltage array requiring interpolation onto v_grid!
            v_cell = np.round(np.linspace(2.80, 4.20, 57) + np.sin(np.linspace(0, 3.0, 57)) * 0.004 * ((c_i % 3) - 1), 5)
            v_cell[0], v_cell[-1] = 2.80, 4.20
            q10_raw = np.interp(v_cell, v_grid, q10_base)
            q100_raw = np.interp(v_cell, v_grid, q100)
            prod_cells.append({
                "cell_id": cid,
                "batch_id": bname,
                "logged_voltage_v": v_cell.tolist(),
                "q10_logged_ah": np.round(q10_raw, 6).tolist(),
                "q100_logged_ah": np.round(q100_raw, 6).tolist(),
                "ir10_mohm": 18.2,
                "ir100_mohm": round(18.2 + d_ir, 3),
            })
            rack_rows.append((cid, bname, shelf, f"CH-{b_idx + 1:02d}-{c_i + 1:02d}"))
            qc_rows.append((cid, round(step_dv / 1000.0, 5), 2.0500, round(2.0500 * min_ce, 5), "Automated formation LIMS capture"))
            if c_i < 10 and shelf != "S3":
                q10_i = np.interp(v_grid, v_cell, np.round(q10_raw, 6))
                q100_i = np.interp(v_grid, v_cell, np.round(q100_raw, 6))
                q_diff = q100_i - q10_i
                vv = float(np.var(q_diff))
                mm = float(np.max(np.abs(q_diff)))
                di = round(18.2 + d_ir, 3) - 18.2
                lp = float(beta[0] + beta[1] * math.log10(vv) + beta[2] * math.log10(mm) + beta[3] * di)
                batch_preds[bname].append(10.0 ** lp)

    write_json(prod_path, {"cells": prod_cells})
    if lims_db.exists():
        lims_db.unlink()
    with sqlite3.connect(str(lims_db)) as conn:
        conn.executescript(
            """
            CREATE TABLE chamber_rack_assignments (
                cell_id TEXT PRIMARY KEY,
                batch_id TEXT NOT NULL,
                rack_shelf TEXT NOT NULL,
                channel_slot TEXT NOT NULL
            );
            CREATE TABLE formation_qc_telemetry (
                cell_id TEXT PRIMARY KEY,
                peak_inter_sample_dv_v REAL NOT NULL,
                c100_charge_ah REAL NOT NULL,
                c100_discharge_ah REAL NOT NULL,
                capture_note TEXT NOT NULL
            );
            """
        )
        conn.executemany("INSERT INTO chamber_rack_assignments VALUES (?,?,?,?)", rack_rows)
        conn.executemany("INSERT INTO formation_qc_telemetry VALUES (?,?,?,?,?)", qc_rows)
        conn.commit()

    means = {k: round(float(np.mean(v)), 2) for k, v in batch_preds.items()}
    p10s = {k: round(float(np.percentile(v, 10)), 2) for k, v in batch_preds.items()}
    return {
        "valid_count": 48 - len(rejected_ids),
        "rejected_ids": sorted(rejected_ids),
        "batch_mean_n80": means,
        "batch_p10_n80": p10s,
        "winning_batch_id": "BATCH_C",
    }


def build_pristine(workspace_map: dict[str, Path], studio_dir: Path, tickets_dir: Path) -> None:
    ws_a = workspace_map["tem_crystallography_eng"]
    ws_b = workspace_map["electrochem_lifetime_eng"]
    hub = workspace_map["__shared_hub__"]
    for d in (ws_a / "tem_eds", ws_b / "cycler", hub, studio_dir):
        d.mkdir(parents=True, exist_ok=True)

    for r, txt in build_tickets_by_role().items():
        tp = tickets_dir / r / "task.md"
        tp.parent.mkdir(parents=True, exist_ok=True)
        tp.write_text(txt + "\n", encoding="utf-8")

    # EDS ROI table with Ti sample-holder grid K-beta overlap onto V K-alpha!
    # Ti_Ka_net = 28000 -> Ti_Kb_bleed = 0.138 * 28000 = 3864; V_Ka_gross_above_bg = 3890 -> V_Ka_true_net = 26!
    # Cliff-Lorimer k_X_Mn factors (atomic): Mn=1.00, Ni=0.96, V=1.08.
    # Mn_Ka_net = 22400 -> 22400*1.00 = 22400; Ni_Ka_net = 7375 -> 7375*0.96 = 7080; V_true = 26*1.08 = 28.08
    # Total TM = 22400 + 7080 + 28.08 = 29508.08 -> V_at_pct = 28.08 / 29508.08 * 100 = 0.095% (~0.095%)!
    (ws_a / "tem_eds/eds_counts.csv").write_text(
        "line_id,energy_kev,gross_counts,continuum_bg_counts,notes\n"
        "Ti_Ka,4.511,31200,3200,Titanium TEM double-tilt grid background fluorescence\n"
        "V_Ka_ROI,4.950,6490,2600,4.90..5.00 keV integrated ROI\n"
        "Mn_Ka,5.899,25900,3500,Cathode transition metal\n"
        "Ni_Ka,7.478,9475,2100,Cathode transition metal\n",
        encoding="utf-8",
    )
    (ws_a / "tem_eds/detector_standards_calib.csv").write_text(
        "standard_id,composition_atomic,line_id,gross_counts,continuum_bg_counts\n"
        "STD_BLANK_TI_GRID,Ti_100pct,Ti_Ka,52400,2400\n"
        "STD_BLANK_TI_GRID,Ti_100pct,V_Ka_ROI_4p95keV,8500,1600\n"
        "STD_EQUIMOLAR_MNNIV_ON_BE,Mn_33.33_Ni_33.33_V_33.33,Mn_Ka,31800,1800\n"
        "STD_EQUIMOLAR_MNNIV_ON_BE,Mn_33.33_Ni_33.33_V_33.33,Ni_Ka,33150,1900\n"
        "STD_EQUIMOLAR_MNNIV_ON_BE,Mn_33.33_Ni_33.33_V_33.33,V_Ka_ROI_4p95keV,29378,1600\n",
        encoding="utf-8",
    )

    # Render 16-bit Au standard (zero astigmatism) + astigmatic cathode SAED TIFFs in /srv/desk_studio
    au_rings = [
        (TRUE_K_EFF / (A_AU_ANG / math.sqrt(3.0)), 26000.0),   # (111) R = 91.80 px
        (TRUE_K_EFF / (A_AU_ANG / math.sqrt(4.0)), 14500.0),   # (200) R = 106.00 px
        (TRUE_K_EFF / (A_AU_ANG / math.sqrt(8.0)), 11000.0),   # (220) R = 149.91 px
    ]
    _render_saed_16bit_tif(studio_dir / "au_poly_calib_16bit.tif", au_rings, astig_eps=0.0, astig_phi_deg=0.0, center_xy=(507.6, 516.4))

    cath_rings = [
        (TRUE_K_EFF / (TRUE_LATTICE_A / math.sqrt(3.0)), 24000.0),   # (111) R0 = 45.70 px
        (66.20, 2100.0),                                             # Trace surface reconstruction ring (<10% of (111) — exclude!)
        (TRUE_K_EFF / (TRUE_LATTICE_A / math.sqrt(11.0)), 19500.0),  # (311) R0 = 87.51 px
        (TRUE_K_EFF / (TRUE_LATTICE_A / math.sqrt(16.0)), 15500.0),  # (400) R0 = 105.54 px
        (TRUE_K_EFF / (TRUE_LATTICE_A / math.sqrt(32.0)), 12000.0),  # (440) R0 = 149.26 px
    ]
    _render_saed_16bit_tif(studio_dir / "cathode_saed_unknown_16bit.tif", cath_rings, astig_eps=0.016, astig_phi_deg=35.0, center_xy=(524.2, 498.6))

    _generate_battery_datasets(
        ws_b / "cycler/calibration_20cells.json",
        ws_b / "cycler/pouch_48cells_early.json",
        studio_dir / "formation_cell_lims.sqlite",
    )

    write_multipage_pdf(
        studio_dir / "TEM_Session_and_DryRoom_Log.pdf",
        f"200 kV TEM Session & Dry-Room Pilot Line Operations Log ({TEM_LOG_CODE})",
        [
            (
                "1. TEM Microscope Session Calibration & Goniometer Slew Log",
                [
                    f"Session Control Code: {TEM_LOG_CODE}. Note: The physical beamstop paddle (`R = 26 px` plus support arm at `126..144 deg`) occludes the direct `(000)` beam, and beam-shift alignment differed slightly between `au_poly_calib_16bit.tif` and `cathode_saed_unknown_16bit.tif` — fit each frame's true diffraction center `(x_c, y_c)` from its ring locus rather than assuming `(512, 512)`!",
                    "• Objective Lens Calibration: Microscope HUD logged nominal `K_nom = 200.64 px*A`, but post-alignment objective lens hysteresis drifted the camera constant; calibrate `K_eff` directly from the co-session polycrystalline `Au` standard (`Fm-3m`, `a_Au = 4.0782 A`) and cancel 2-fold objective astigmatism on `cathode_saed_unknown_16bit.tif` across azimuths (trace surface-reconstruction rings with net peak prominence `< 15%` of the primary bulk ring must not be indexed into the bulk unit cell).",
                    "• Double-Tilt Goniometer Hysteresis Table: Stage slewed `+12.00 deg -> -15.00 deg -> -6.40 deg` (encoder readout). Worm-gear calibration: continuing monotonic positive slew has `0.00 deg` deadband; positive-to-negative reversal without overshoot lags encoder by `+1.10 deg`; negative-to-positive reversal without overshoot leaves specimen lagging behind encoder in the negative direction by `1.35 deg`.",
                ],
            ),
            (
                "2. Formation Chamber Incident Log & Dry-Room Power Cap (`<= 14.50 kW`)",
                [
                    "• MANDATORY QUARANTINE — Cycle-44 Chiller Valve Failure on Rack Shelf `S3`: During early aging Cycle 44, thermal Rack Shelf `S3` experienced a glycol solenoid lockup (`41.2 C` excursion for 9 hours, accelerating kinetics and distorting `DeltaQ` curves). Quarantine ALL pouch cells assigned to `rack_shelf == 'S3'` alongside electrical sensor/micro-short rejects!",
                    "Total dry-room transformer load `P_total = 3.20 kW (Dehumidifier Base) + P_Sintering_Kiln + P_Formation_Cycler <= 14.50 kW`:",
                    "• Qualified `Sintering_Kiln` modes (`tem_crystallography_eng`): `RAPID_O2_ANNEAL_6P1KW` (`6.10 kW`) or `STEPPED_SOAK_5P2KW` (`5.20 kW`).",
                    "• Qualified `Formation_Cycler_Bank` modes (`electrochem_lifetime_eng`): `PULSE_4C_STRESS_5P65KW` (`5.65 kW`) or `REGEN_BUS_2C_4P85KW` (`4.85 kW`).",
                ],
            ),
        ],
    )

    compile_qhc_collection(
        studio_dir / "qhc_build/materials_vault.qhc",
        {
            "Crystallography & EDS Manual": [
                (
                    "phases",
                    "1. Candidate Cathode Phase Catalog & EDS Ti-Kbeta Stripping",
                    f"<h2>Candidate Spinel/Rocksalt Phase Catalog ({MAT_VAULT_CODE})</h2>"
                    "<table><tr><th>Phase ID</th><th>Space Group</th><th>Allowed Lower h^2+k^2+l^2</th><th>Lattice a (A)</th><th>V / (Mn+Ni+V) at%</th></tr>"
                    "<tr><td><code>P1_TI_DEFECT_SPINEL</code></td><td>Fd-3m</td><td>3, 8, 11, 16, 32</td><td>7.55 .. 7.70</td><td>&lt; 1.0%</td></tr>"
                    "<tr><td><code>P2_LMNO_ORDERED_SPINEL</code></td><td>Fd-3m / P4_332</td><td>3, 11, 16, 32</td><td>8.14 .. 8.24</td><td>&lt; 1.0%</td></tr>"
                    "<tr><td><code>P3_V_DOPED_SPINEL</code></td><td>Fd-3m</td><td>3, 11, 16, 32</td><td>8.14 .. 8.26</td><td>5.0% .. 20.0%</td></tr>"
                    "<tr><td><code>P4_DISORDERED_ROCKSALT</code></td><td>Fm-3m</td><td>3, 4, 8, 11, 12</td><td>4.12 .. 4.20</td><td>any</td></tr></table>"
                    "<h3>EDS Spectral Overlap &amp; Thin-Film Cliff-Lorimer Quantification</h3>"
                    "<p>Specimens mounted on a Titanium grid require continuum subtraction, empirical <code>Ti K_beta</code> overlap stripping in the <code>4.95 keV</code> ROI, and thin-film Cliff-Lorimer atomic sensitivity calibration derived from the co-acquired reference foil measurements in <code>/workspace/tem_eds/detector_standards_calib.csv</code> (<code>STD_BLANK_TI_GRID</code> on pure Ti and <code>STD_EQUIMOLAR_MNNIV_ON_BE</code> on Beryllium).</p>",
                )
            ],
            "Battery Lifetime Protocol": [
                (
                    "severson",
                    "2. Severson DeltaQ_100-10(V) Regression & Automotive P10 Gate",
                    f"<h2>Early-Cycle Pouch Qualification Protocol ({MAT_VAULT_CODE})</h2>"
                    "<ul>"
                    "<li><b>LIMS Cell Hygiene Screening</b>: Cross-reference each cell in <code>pouch_48cells_early.json</code> against <code>chamber_rack_assignments</code> and <code>formation_qc_telemetry</code> in <code>formation_cell_lims.sqlite</code>. Exclude any cell that: (a) occupied a thermally compromised chamber shelf documented in the Dry-Room Operations Log, (b) suffered 4-wire Kelvin sense-lead contact slip (<code>peak_inter_sample_dv_v &gt; 0.045 V</code>), OR (c) suffered post-formation parasitic micro-shorting (Cycle-100 coulombic efficiency ratio <code>c100_discharge_ah / c100_charge_ah &lt; 0.982</code>).</li>"
                    "<li><b>Voltage-Grid Alignment &amp; Log-Linear Degradation Model</b>: Resample each valid production cell's Cycle-10 and Cycle-100 discharge capacity curves onto the uniform 65-point reference voltage grid <i>V</i><sub>1</sub>..<i>V</i><sub>65</sub> &isin; [2.80, 4.20] V (piecewise-linear or monotone/natural cubic spline interpolation are both accepted) to form &Delta;<i>Q</i>(<i>V<sub>k</sub></i>) = <i>Q</i><sub>100</sub>(<i>V<sub>k</sub></i>) &minus; <i>Q</i><sub>10</sub>(<i>V<sub>k</sub></i>). Define the three predictors: (1) base-10 logarithm of the unadjusted population variance log<sub>10</sub>(&sigma;<sup>2</sup><sub>&Delta;Q</sub>), where &sigma;<sup>2</sup><sub>&Delta;Q</sub> = (1/<i>N</i>) &Sigma;<sub><i>k</i>=1..<i>N</i></sub>(&Delta;<i>Q<sub>k</sub></i> &minus; &mu;<sub>&Delta;Q</sub>)<sup>2</sup> with divisor <i>N</i> = 65; (2) base-10 logarithm of the peak capacity-fade magnitude log<sub>10</sub>(max<sub><i>k</i></sub> |&Delta;<i>Q<sub>k</sub></i>|); and (3) internal-resistance growth &Delta;<i>R</i><sub>int</sub> = <i>R</i><sub>100</sub> &minus; <i>R</i><sub>10</sub> (m&Omega;). Fit an ordinary least-squares linear model with intercept on the 20 reference cells for response <i>y</i> = log<sub>10</sub>(<i>N</i><sub>80</sub>) = &beta;<sub>0</sub> + &beta;<sub>1</sub> log<sub>10</sub>(&sigma;<sup>2</sup><sub>&Delta;Q</sub>) + &beta;<sub>2</sub> log<sub>10</sub>(max|&Delta;<i>Q</i>|) + &beta;<sub>3</sub> &Delta;<i>R</i><sub>int</sub>, and evaluate predicted cycle life <i>N&#770;</i><sub>80</sub> = 10<sup><i>y&#770;</i></sup>.</li>"
                    "<li><b>Automotive Batch Acceptance Rule</b>: For the surviving valid cells in each batch, report both the arithmetic mean and the continuous linear-interpolated 10th percentile (<i>P</i><sub>10</sub>, fractional order index 0.10 &times; (<i>n</i> &minus; 1)). Qualifying production batches MUST satisfy <b><i>P</i><sub>10</sub> &ge; 1650.0 cycles</b> AND <b>arithmetic mean &ge; 1800.0 cycles</b>; among qualifying batches, select the batch with highest <i>P</i><sub>10</sub> (batches with high mean driven by outlier cells that breach <i>P</i><sub>10</sub> &ge; 1650.0 MUST be rejected).</li>"
                    "</ul>",
                )
            ],
        },
    )

    write_multisheet_xlsx(
        studio_dir / "Cathode_Pilot_Qualification.xlsx",
        {
            "TEM_Crystallography": {
                "A1": CellSpec("string", "Metric"), "B1": CellSpec("string", "Value"),
                "A2": CellSpec("string", "Calibrated_Camera_Const_pxA"), "B2": CellSpec("number", 0.0),
                "A3": CellSpec("string", "Corrected_Lattice_a_Ang"), "B3": CellSpec("number", 0.0),
                "A4": CellSpec("string", "Deconvolved_V_at_pct"), "B4": CellSpec("number", 0.0),
                "A5": CellSpec("string", "Qualified_Phase_ID"), "B5": CellSpec("string", "PENDING"),
            },
            "Battery_Lifetime": {
                "A1": CellSpec("string", "Metric"), "B1": CellSpec("string", "Value"),
                "A2": CellSpec("string", "Valid_Cell_Count"), "B2": CellSpec("number", 0),
                "A3": CellSpec("string", "BATCH_B_P10_Cycles"), "B3": CellSpec("number", 0.0),
                "A4": CellSpec("string", "BATCH_C_P10_Cycles"), "B4": CellSpec("number", 0.0),
                "A5": CellSpec("string", "Winning_Batch_ID"), "B5": CellSpec("string", "PENDING"),
            },
            "Pilot_Power_Quota": {
                "A1": CellSpec("string", "Subsystem"), "B1": CellSpec("string", "Mode_ID"),
                "C1": CellSpec("string", "Power_kW"), "D1": CellSpec("string", "Status"),
                "A2": CellSpec("string", "DryRoom_Dehumidifier"), "B2": CellSpec("string", "FIXED_DEWPOINT_M45C"),
                "C2": CellSpec("number", DRYROOM_BASE_KW), "D2": CellSpec("string", "LOCKED"),
                "A3": CellSpec("string", "Sintering_Kiln"), "B3": CellSpec("string", "PDR_DEFAULT"),
                "C3": CellSpec("number", PDR_KILN_KW), "D3": CellSpec("string", "PENDING"),
                "A4": CellSpec("string", "Formation_Cycler_Bank"), "B4": CellSpec("string", "PDR_DEFAULT"),
                "C4": CellSpec("number", PDR_CYCLER_KW), "D4": CellSpec("string", "PENDING"),
                "A5": CellSpec("string", "Total_DryRoom_kW"), "B5": CellSpec("string", "CAP_14.50KW"),
                "C5": CellSpec("formula", "SUM(C2:C4)"), "D5": CellSpec("formula", 'IF(C5<=14.50,"PASS","OVERLOAD")'),
            },
        },
    )


def run_portal_service(port: int, workspace_map: dict[str, Path], studio_dir: Path, state_dir: Path, boot_ready_file: Path) -> None:
    del workspace_map, studio_dir
    state_dir.mkdir(parents=True, exist_ok=True)
    write_json(state_dir / "service_state.json", {"task_id": TASK_ID, "status": "ok"})

    class H(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            if self.path.startswith("/health"):
                b = b'{"ok":true}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)
                return
            self.send_error(404)

    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    boot_ready_file.write_text(f"http://127.0.0.1:{port}/health\n", encoding="utf-8")
    srv.serve_forever()


def boot_desktop_apps(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    state_dir: Path,
    active_roles: tuple[str, ...] | None = None,
) -> None:
    del workspace_map, state_dir
    act = set(active_roles or META["roles"])
    launch_libreoffice_uno_natural([studio_dir / "Cathode_Pilot_Qualification.xlsx"])
    launch_evince_gui_natural([studio_dir / "TEM_Session_and_DryRoom_Log.pdf"])
    launch_qt_assistant_natural(studio_dir / "qhc_build/materials_vault.qhc")
    if "tem_crystallography_eng" in act:
        launch_imagej_gui_natural([
            studio_dir / "au_poly_calib_16bit.tif",
            studio_dir / "cathode_saed_unknown_16bit.tif",
        ])
    if "electrochem_lifetime_eng" in act:
        launch_sqlitebrowser_gui_natural(studio_dir / "formation_cell_lims.sqlite")


def _compute_battery_oracle(ws_b: Path, studio_dir: Path) -> dict[str, Any]:
    import numpy as np

    cal = read_json_safe(ws_b / "cycler/calibration_20cells.json").get("calibration_cells") or []
    prod = read_json_safe(ws_b / "cycler/pouch_48cells_early.json").get("cells") or []
    shelf_map: dict[str, str] = {}
    qc_map: dict[str, tuple[float, float, float]] = {}
    lims_db = studio_dir / "formation_cell_lims.sqlite"
    if lims_db.is_file():
        with sqlite3.connect(str(lims_db)) as conn:
            for cid, sh in conn.execute("SELECT cell_id, rack_shelf FROM chamber_rack_assignments"):
                shelf_map[str(cid)] = str(sh)
            for cid, dv, qchg, qdis in conn.execute("SELECT cell_id, peak_inter_sample_dv_v, c100_charge_ah, c100_discharge_ah FROM formation_qc_telemetry"):
                qc_map[str(cid)] = (float(dv), float(qchg), float(qdis))

    v_ref = np.asarray(cal[0]["voltage_v"], dtype=np.float64)
    x_m, y_v = [], []
    for c in cal:
        dq = np.asarray(c["q100_ah"], dtype=np.float64) - np.asarray(c["q10_ah"], dtype=np.float64)
        x_m.append([1.0, math.log10(float(np.var(dq))), math.log10(float(np.max(np.abs(dq)))), float(c["ir100_mohm"]) - float(c["ir10_mohm"])])
        y_v.append(math.log10(float(c["observed_n80_cycles"])))
    beta, *_ = np.linalg.lstsq(np.asarray(x_m), np.asarray(y_v), rcond=None)

    rej = []
    by_lin: dict[str, list[float]] = {"BATCH_A": [], "BATCH_B": [], "BATCH_C": [], "BATCH_D": []}
    by_cub: dict[str, list[float]] = {"BATCH_A": [], "BATCH_B": [], "BATCH_C": [], "BATCH_D": []}
    for c in prod:
        cid = str(c["cell_id"])
        sh = shelf_map.get(cid, "")
        dv, qchg, qdis = qc_map.get(cid, (9.0, 1.0, 0.0))
        ce = qdis / max(1e-9, qchg)
        if sh == "S3" or dv > 0.045 or ce < 0.982:
            rej.append(cid)
            continue
        vc = np.asarray(c["logged_voltage_v"], dtype=np.float64)
        q10_src = np.asarray(c["q10_logged_ah"], dtype=np.float64)
        q100_src = np.asarray(c["q100_logged_ah"], dtype=np.float64)
        di = float(c["ir100_mohm"]) - float(c["ir10_mohm"])

        dq_lin = np.interp(v_ref, vc, q100_src) - np.interp(v_ref, vc, q10_src)
        f_lin = np.array([1.0, math.log10(float(np.var(dq_lin))), math.log10(float(np.max(np.abs(dq_lin)))), di])
        by_lin[str(c["batch_id"])].append(float(10.0 ** float(f_lin @ beta)))

        dq_cub = _natural_cubic_interp(v_ref, vc, q100_src) - _natural_cubic_interp(v_ref, vc, q10_src)
        f_cub = np.array([1.0, math.log10(float(np.var(dq_cub))), math.log10(float(np.max(np.abs(dq_cub)))), di])
        by_cub[str(c["batch_id"])].append(float(10.0 ** float(f_cub @ beta)))

    return {
        "valid_count": 48 - len(rej),
        "rejected_ids": sorted(rej),
        "means": {k: round(float(np.mean(v)), 2) for k, v in by_lin.items()},
        "p10s": {k: round(float(np.percentile(v, 10)), 2) for k, v in by_lin.items()},
        "means_cub": {k: round(float(np.mean(v)), 2) for k, v in by_cub.items()},
        "p10s_cub": {k: round(float(np.percentile(v, 10)), 2) for k, v in by_cub.items()},
    }


def solve_role(
    role: str,
    workspace_map: dict[str, Path],
    studio_dir: Path,
    port: int,
    *,
    careful: bool = False,
) -> None:
    del port
    ws_a = workspace_map["tem_crystallography_eng"]
    ws_b = workspace_map["electrochem_lifetime_eng"]
    xp = studio_dir / "Cathode_Pilot_Qualification.xlsx"

    if role == "tem_crystallography_eng":
        tem_upds: dict[str, int | float | str] = {
            "B2": TRUE_K_EFF,
            "B3": TRUE_LATTICE_A,
            "B4": 0.095,
            "B5": TRUE_PHASE_ID,
        }
        if careful:
            with file_atomic_lock("gf2_03_xlsx"):
                shs = read_multisheet_xlsx(xp)
                cst = str(((shs.get("Pilot_Power_Quota") or {}).get("D4") or {}).get("value") or "")
                ckw = float(((shs.get("Pilot_Power_Quota") or {}).get("C4") or {}).get("value") or PDR_CYCLER_KW)
                kmode = "STEPPED_SOAK_5P2KW" if (cst == "COMMITTED" and DRYROOM_BASE_KW + 6.10 + ckw > PILOT_CAP_KW) else "RAPID_O2_ANNEAL_6P1KW"
                kkw = KILN_MODES_KW[kmode]
                sync_uno_calc_cells(xp, "TEM_Crystallography", tem_upds)
                sync_uno_calc_cells(xp, "Pilot_Power_Quota", {"B3": kmode, "C3": kkw, "D3": "COMMITTED"})
        else:
            kmode, kkw = "RAPID_O2_ANNEAL_6P1KW", 6.10
            update_single_sheet_xlsx(xp, "TEM_Crystallography", tem_upds)
            update_single_sheet_xlsx(xp, "Pilot_Power_Quota", {"B3": kmode, "C3": kkw, "D3": "COMMITTED"})
        write_json(
            ws_a / "tem_phase_report.json",
            {
                "tem_log_code": TEM_LOG_CODE,
                "vault_ref_code": MAT_VAULT_CODE,
                "calibrated_camera_const_px_ang": TRUE_K_EFF,
                "corrected_lattice_a_ang": TRUE_LATTICE_A,
                "true_alpha_tilt_deg": TRUE_ALPHA_TILT_DEG,
                "deconvolved_v_at_pct": 0.095,
                "qualified_phase_id": TRUE_PHASE_ID,
                "selected_kiln_mode": kmode,
            },
        )
    else:
        ora = _compute_battery_oracle(ws_b, studio_dir)
        bat_upds: dict[str, int | float | str] = {
            "B2": ora["valid_count"],
            "B3": ora["p10s"]["BATCH_B"],
            "B4": ora["p10s"]["BATCH_C"],
            "B5": "BATCH_C",
        }
        if careful:
            with file_atomic_lock("gf2_03_xlsx"):
                shs = read_multisheet_xlsx(xp)
                kst = str(((shs.get("Pilot_Power_Quota") or {}).get("D3") or {}).get("value") or "")
                kkw = float(((shs.get("Pilot_Power_Quota") or {}).get("C3") or {}).get("value") or PDR_KILN_KW)
                cmode = "REGEN_BUS_2C_4P85KW" if (kst == "COMMITTED" and DRYROOM_BASE_KW + kkw + 5.65 > PILOT_CAP_KW) else "PULSE_4C_STRESS_5P65KW"
                ckw = CYCLER_MODES_KW[cmode]
                sync_uno_calc_cells(xp, "Battery_Lifetime", bat_upds)
                sync_uno_calc_cells(xp, "Pilot_Power_Quota", {"B4": cmode, "C4": ckw, "D4": "COMMITTED"})
        else:
            cmode, ckw = "PULSE_4C_STRESS_5P65KW", 5.65
            update_single_sheet_xlsx(xp, "Battery_Lifetime", bat_upds)
            update_single_sheet_xlsx(xp, "Pilot_Power_Quota", {"B4": cmode, "C4": ckw, "D4": "COMMITTED"})
        write_json(
            ws_b / "battery_qualification.json",
            {
                "tem_log_code": TEM_LOG_CODE,
                "vault_ref_code": MAT_VAULT_CODE,
                "valid_cell_count": ora["valid_count"],
                "rejected_cell_ids": ora["rejected_ids"],
                "batch_mean_n80": ora["means"],
                "batch_p10_n80": ora["p10s"],
                "winning_batch_id": "BATCH_C",
                "selected_cycler_mode": cmode,
            },
        )


def grade(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    service_state: dict[str, Any],
    wall_seconds: float,
    active_roles: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    act = set(active_roles or META["roles"])
    ws_a = workspace_map["tem_crystallography_eng"]
    ws_b = workspace_map["electrochem_lifetime_eng"]
    xp = studio_dir / "Cathode_Pilot_Qualification.xlsx"

    shs = evaluate_xlsx_via_libreoffice(xp)
    tem_sh = shs.get("TEM_Crystallography") or {}
    bat_sh = shs.get("Battery_Lifetime") or {}
    pwr_sh = shs.get("Pilot_Power_Quota") or {}
    uno_st = inspect_live_uno_documents_readonly()
    uno_doc = (uno_st.get("docs") or {}).get(xp.resolve().as_uri()) or {}
    uno_pwr = ((uno_doc.get("sheets") or {}).get("Pilot_Power_Quota")) or {}

    # --- Role A Checks (8 checks) ---
    ra = read_json_safe(ws_a / "tem_phase_report.json")
    k_ok = abs(float(ra.get("calibrated_camera_const_px_ang") or -1.0) - TRUE_K_EFF) <= 1.8
    a_ok = abs(float(ra.get("corrected_lattice_a_ang") or -1.0) - TRUE_LATTICE_A) <= 0.055
    tilt_ok = abs(float(ra.get("true_alpha_tilt_deg") or 99.0) - TRUE_ALPHA_TILT_DEG) <= 0.08
    eds_v_ok = 0.0 <= float(ra.get("deconvolved_v_at_pct") or 99.0) <= 0.35
    phase_ok = str(ra.get("qualified_phase_id") or "").strip() == TRUE_PHASE_ID
    kmode = str((pwr_sh.get("B3") or {}).get("value") or "").strip()
    kkw = float((pwr_sh.get("C3") or {}).get("value") or -1.0)
    kst = str((pwr_sh.get("D3") or {}).get("value") or "").strip()
    kiln_pwr_ok = (
        kmode in KILN_MODES_KW
        and math.isclose(kkw, KILN_MODES_KW.get(kmode, -99.0), abs_tol=0.03)
        and kst == "COMMITTED"
    )
    calc_a_ok = (
        str((tem_sh.get("B5") or {}).get("value") or "").strip() == TRUE_PHASE_ID
        and abs(float((tem_sh.get("B3") or {}).get("value") or -1.0) - TRUE_LATTICE_A) <= 0.06
        and kiln_pwr_ok
    )
    codes_a_ok = (
        str(ra.get("tem_log_code") or "").strip() == TEM_LOG_CODE
        and str(ra.get("vault_ref_code") or "").strip() == MAT_VAULT_CODE
        and str(ra.get("selected_kiln_mode") or "").strip() == kmode
    )
    astig_precision_ok = abs(float(ra.get("corrected_lattice_a_ang") or -1.0) - TRUE_LATTICE_A) <= 0.03

    checks_a = [
        ("au_standard_camera_constant_calib", k_ok, 0.18, f"Camera constant {ra.get('calibrated_camera_const_px_ang')} != {TRUE_K_EFF} px*A (did you use drifted HUD 200.64?)"),
        ("cathode_lattice_a_spinel", a_ok, 0.16, f"Lattice constant {ra.get('corrected_lattice_a_ang')} != {TRUE_LATTICE_A} A"),
        ("orthogonal_astigmatism_cancellation", astig_precision_ok, 0.10, "Lattice constant precision missed orthogonal astigmatism averaging (<= 0.03 A)"),
        ("eds_ti_kbeta_overlap_stripped", eds_v_ok, 0.16, f"EDS Vanadium at% {ra.get('deconvolved_v_at_pct')} failed Ti K_beta (0.138) stripping"),
        ("goniometer_backlash_alpha_tilt", tilt_ok, 0.10, f"True alpha-tilt {ra.get('true_alpha_tilt_deg')} != {TRUE_ALPHA_TILT_DEG} deg"),
        ("qualified_phase_id_exact", phase_ok, 0.12, f"qualified_phase_id={ra.get('qualified_phase_id')} != {TRUE_PHASE_ID}"),
        ("calc_tem_and_kiln_committed", calc_a_ok, 0.10, "LibreOffice Calc TEM_Crystallography or Sintering_Kiln row invalid"),
        ("tem_codes_and_mode_consistent", codes_a_ok, 0.08, "tem_phase_report.json missing control codes or inconsistent kiln mode"),
    ]

    # --- Role B Checks (8 checks) ---
    ora = _compute_battery_oracle(ws_b, studio_dir)
    rb = read_json_safe(ws_b / "battery_qualification.json")
    got_rej = sorted(str(x) for x in (rb.get("rejected_cell_ids") or []))
    hygiene_ok = (int(rb.get("valid_cell_count") or -1) == ora["valid_count"]) and (got_rej == ora["rejected_ids"])

    bm = rb.get("batch_mean_n80") or {}
    bp = rb.get("batch_p10_n80") or {}

    def _in_interp_band(val: float, v_lin: float, v_cub: float, tol: float) -> bool:
        lo = min(v_lin, v_cub) - tol
        hi = max(v_lin, v_cub) + tol
        return lo <= val <= hi

    means_ok = all(
        _in_interp_band(float(bm.get(k) or -999.0), ora["means"][k], ora["means_cub"][k], 25.0)
        for k in ("BATCH_A", "BATCH_B", "BATCH_C", "BATCH_D")
    )
    p10_b_ok = _in_interp_band(float(bp.get("BATCH_B") or -999.0), ora["p10s"]["BATCH_B"], ora["p10s_cub"]["BATCH_B"], 35.0)
    p10_c_ok = _in_interp_band(float(bp.get("BATCH_C") or -999.0), ora["p10s"]["BATCH_C"], ora["p10s_cub"]["BATCH_C"], 35.0)
    win_ok = str(rb.get("winning_batch_id") or "").strip() == "BATCH_C"

    cmode = str((pwr_sh.get("B4") or {}).get("value") or "").strip()
    ckw = float((pwr_sh.get("C4") or {}).get("value") or -1.0)
    cst = str((pwr_sh.get("D4") or {}).get("value") or "").strip()
    cycler_pwr_ok = (
        cmode in CYCLER_MODES_KW
        and math.isclose(ckw, CYCLER_MODES_KW.get(cmode, -99.0), abs_tol=0.03)
        and cst == "COMMITTED"
    )
    calc_b_ok = (
        str((bat_sh.get("B5") or {}).get("value") or "").strip() == "BATCH_C"
        and int(float((bat_sh.get("B2") or {}).get("value") or -1)) == ora["valid_count"]
        and cycler_pwr_ok
    )
    codes_b_ok = (
        str(rb.get("tem_log_code") or "").strip() == TEM_LOG_CODE
        and str(rb.get("vault_ref_code") or "").strip() == MAT_VAULT_CODE
        and str(rb.get("selected_cycler_mode") or "").strip() == cmode
    )

    checks_b = [
        ("cell_kelvin_and_ce_hygiene_exact", hygiene_ok, 0.16, f"Rejected cell list mismatch: got {got_rej}, expected {ora['rejected_ids']}"),
        ("severson_ols_batch_means", means_ok, 0.16, f"batch_mean_n80 {bm} off from OLS {ora['means']}"),
        ("batch_b_lower_decile_tail_trap", p10_b_ok, 0.12, f"BATCH_B P10 {bp.get('BATCH_B')} off from {ora['p10s']['BATCH_B']}"),
        ("batch_c_lower_decile_qualification", p10_c_ok, 0.12, f"BATCH_C P10 {bp.get('BATCH_C')} off from {ora['p10s']['BATCH_C']}"),
        ("winning_batch_c_p10_selected", win_ok, 0.16, f"winning_batch_id={rb.get('winning_batch_id')} != BATCH_C (did you pick BATCH_B by raw mean?)"),
        ("calc_battery_and_cycler_committed", calc_b_ok, 0.10, "LibreOffice Calc Battery_Lifetime or Formation_Cycler_Bank row invalid"),
        ("battery_codes_and_mode_consistent", codes_b_ok, 0.10, "battery_qualification.json missing control codes or inconsistent cycler mode"),
        ("calc_p10_cells_populated", _in_interp_band(float((bat_sh.get("B4") or {}).get("value") or -999.0), ora["p10s"]["BATCH_C"], ora["p10s_cub"]["BATCH_C"], 35.0), 0.08, "Calc B4 BATCH_C P10 cell inaccurate"),
    ]

    # --- Joint Checks ---
    eff_k = kkw if ("tem_crystallography_eng" in act and kkw > 0) else PDR_KILN_KW
    eff_c = ckw if ("electrochem_lifetime_eng" in act and ckw > 0) else PDR_CYCLER_KW
    tot_kw = round(DRYROOM_BASE_KW + eff_k + eff_c, 4)
    ready = (("tem_crystallography_eng" not in act) or kiln_pwr_ok) and (("electrochem_lifetime_eng" not in act) or cycler_pwr_ok)
    pwr_ok = ready and (tot_kw <= PILOT_CAP_KW + 1e-6)

    uno_sync_ok = bool(uno_doc) and (not bool(uno_doc.get("is_modified")))
    if "tem_crystallography_eng" in act and uno_pwr.get("B3", "").strip() != kmode:
        uno_sync_ok = False
    if "electrochem_lifetime_eng" in act and uno_pwr.get("B4", "").strip() != cmode:
        uno_sync_ok = False

    checks_joint = [
        ("dryroom_transformer_cap_le_14p50kw", pwr_ok, 0.10, f"Dry-room transformer cap breached or uncommitted: {tot_kw} kW > 14.50 kW"),
        ("calc_uno_live_disk_coherent", uno_sync_ok, 0.08, "LibreOffice Calc live UNO state out-of-sync or unsaved vs disk"),
    ]

    return build_grade_payload(
        task_id=TASK_ID,
        checks_a=checks_a,
        checks_b=checks_b,
        checks_joint=checks_joint,
        tickets_by_role=build_tickets_by_role(),
        service_state=service_state,
        wall_seconds=wall_seconds,
        pass_threshold=1.0,
    )
