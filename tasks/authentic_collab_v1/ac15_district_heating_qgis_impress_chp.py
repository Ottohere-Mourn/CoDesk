"""AC-15: District Heating Geothermal Loop (`QGIS 3.22`), Carnot-COP Dispatch (`Calc`) & Board Charter (`Writer`).

Real War-Room Collaboration:
  - Role A (`thermal_network_gis_planner`): Owns the district heating trench routing GIS project
    (`/srv/studio_project/district_heating_loop.qgs` open live in **QGIS 3.22** ->
    `/srv/studio_project/exports/district_trench_map.png`), performs spatial polygon intersection against winter
    trenching moratorium zones, aggregates dry-sand vs wet-clay soil conductance & closed-loop Darcy-Weisbach
    pumping hydraulics (`v_pipe_mps <= 2.35 m/s` on twin-`DN250` headers) across `T_sup_c in {68, 74, 80, 86} C`,
    and completes `/srv/studio_project/Municipal_Utility_Board_Charter.odt` (open in **LibreOffice Writer**).
  - Role B (`chp_dispatch_tariff_economist`): Owns cold-snap hourly building demand, spot power tariff & EU-ETS carbon
    records (`coldsnap_dispatch.sqlite`), models Carnot-scaled Geothermal Heat Pump `COP(T_sup_c)` vs Gas CHP
    cogeneration (`>= 40%` minimum technical load + EU-ETS carbon + spot power credit) + Peak Gas Boiler + electric
    circulation pumping MWh, and completes
    `/srv/studio_project/Hourly_CHP_HeatPump_Dispatch.xlsx` (open in **LibreOffice Calc**).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import math
from pathlib import Path
import sqlite3
import subprocess
import time
from typing import Any

from tasks.authentic_collab_v1.common import (
    approx_eq,
    artifact_lock,
    build_collab_grade_payload,
    cell_float,
    cell_formula,
    evaluate_xlsx_isolated,
    launch_libreoffice_live,
    launch_qgis_live,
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

TASK_ID = "AC-15"
PORTAL_PORT = 19715

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "District Heating `QGIS` Trench Hydraulics, Carnot Heat-Pump `Calc` Dispatch & `Writer` Board Charter",
    "domain": "Municipal District Energy GIS (`QGIS 3.22`), Dispatch Economics (`Calc`) & Utility Charter (`Writer`)",
    "topology": "Topology A/C — Supply-Temp Velocity Cap vs Carnot-COP Merit-Order Loop + QGIS & Singleton soffice.bin",
    "software_stack": ["QGIS 3.22", "LibreOffice Calc", "LibreOffice Writer", "Chromium (SSO Portal + Unified Joint Release Gate)", "SQLite3"],
    "roles": ("thermal_network_gis_planner", "chp_dispatch_tariff_economist"),
    "portal_port": PORTAL_PORT,
    "dual_role_timeout_s": 7200,
    "shared_role_timeout_s": 7200,
    "max_cua_calls": None,
}

CANDIDATE_TSUP_C = (78, 90, 102, 114)
T_RETURN_BASE_C = 46.0      # At T_sup = 78 C; secondary HX pinch raises return temp by +0.15 C per C above 78 C!
T_RETURN_SLOPE = 0.15
T_SOIL_C = 6.0
T_GEO_SOURCE_C = 18.0
WATER_CP_KJKGK = 4.184
WATER_RHO_KGM3 = 980.0
DN250_ID_M = 0.256
MAX_PIPE_VEL_MPS = 2.35
U_DRY_SAND_KW_M_K = 0.00038
U_WET_CLAY_KW_M_K = 0.00068
LOOP_DARCY_F = 0.016
LOOP_MINOR_K = 14.0
PUMP_EFF = 0.78

HP_THERMAL_CAP_MW = 14.0
PRIMARY_HX_APPROACH_C = 1.5    # Central plant plate-HX primary-to-condenser approach loss (in Municipal_Utility_Board_Charter.odt!)
CHP_THERMAL_CAP_MW = 12.0
CHP_NIGHT_CURFEW_CAP_MW = 7.2  # Municipal Noise Permit MNP-14 (22:00..06:00 Europe/Berlin CET residential night acoustic cap!)
CHP_MIN_COMMIT_MW = 4.8     # 40% minimum technical thermal output when CHP unit is online
CHP_MIN_UPTIME_H = 4        # Minimum consecutive online hours once Gas CHP starts
CHP_MIN_DOWNTIME_H = 3      # Minimum consecutive offline purge/cooldown hours after Gas CHP shuts down
CHP_STARTUP_MWH_FUEL = 3.5  # Warm/cold start fuel consumed on every OFF -> ON unit transition (initial state at h=0 is OFF)
CHP_WILLANS_F0_MW = 1.60    # Online no-load fuel intercept: F_fuel_mw = 1.60 * u_on + 1.88 * Q_th_mw
CHP_WILLANS_F1 = 1.88
CHP_WILLANS_P0_MW = -0.40   # Online net electrical output: P_el_mw = 0.82 * Q_th_mw - 0.40 * u_on
CHP_WILLANS_P1 = 0.82
TES_CAP_MWH = 45.0          # Stratified hot-water Thermal Energy Storage (TES) accumulator tank capacity (MWh_th)
TES_INIT_MWH = 18.0         # Cyclic boundary condition: E_0 = E_168 = 18.0 MWh_th
TES_RETENTION = 0.9965      # 0.35%/h standing jacket heat-loss factor: E_{t+1} = 0.9965*E_t + 0.98*q_ch - q_dis/0.98
TES_MAX_POWER_MW = 8.0      # Maximum hourly TES charge or discharge thermal power (MW_th)
TES_ETA = 0.98              # One-way TES HX charge / discharge efficiency
PLANT_ELEV_M = 412.0
MAX_PLANT_PRESSURE_BARG = 12.0  # EN 13941 PN12 pre-insulated twin-DN250 supply header gauge pressure rating (12.0 bar(g))!
GRID_IMPORT_LEVY_EUR_MWH = 38.0    # Municipal distribution & concession levy on imported grid electricity (Permit MNP-14)
GRID_PEAK_DEMAND_EUR_PER_MW = 14500.0  # Weekly peak electric grid import demand charge (14.50 EUR/kW_peak = 14,500 EUR/MW_peak)
DSO_EVENING_IMPORT_CAP_MW = 4.6    # Active DSO winter feeder transformer cap (17:00-21:00 Europe/Berlin local) in grid_feeder_constraints!
DSO_NORMAL_IMPORT_CAP_MW = 14.0
BOILER_EFF = 0.92
GAS_EUR_PER_MWH = 44.0
GAS_TCO2_PER_MWH_FUEL = 0.202
EU_ETS_EUR_PER_TCO2 = 78.0
UTM_E0 = 500000.0
UTM_N0 = 5350000.0
MAX_SUBSTATION_LATERAL_M = 350.0

# Segmented branched trench corridors in EPSG:32632 meters: (route_id, seg_id, branch_role, twin_id_m, flow_share, soil_class, coords_m)
CORRIDOR_SEGMENTS: list[tuple[str, str, str, float, float, str, list[list[float]]]] = [
    ("ROUTE-R1", "R1-S1", "MAIN_TRUNK", 0.256, 1.00, "DRY_SAND", [[UTM_E0 + 0.0, UTM_N0 + 0.0], [UTM_E0 + 2400.0, UTM_N0 + 0.0]]),
    ("ROUTE-R1", "R1-S2", "MAIN_TRUNK", 0.256, 1.00, "DRY_SAND", [[UTM_E0 + 2400.0, UTM_N0 + 0.0], [UTM_E0 + 2400.0, UTM_N0 + 1550.0]]),
    ("ROUTE-R2", "R2-S1", "MAIN_TRUNK", 0.256, 1.00, "DRY_SAND", [[UTM_E0 + 0.0, UTM_N0 + 0.0], [UTM_E0 + 1850.0, UTM_N0 + 0.0]]),
    ("ROUTE-R2", "R2-S2", "MAIN_TRUNK", 0.256, 1.00, "WET_CLAY", [[UTM_E0 + 1850.0, UTM_N0 + 0.0], [UTM_E0 + 1850.0, UTM_N0 + 1600.0]]),
    ("ROUTE-R2", "R2-S3", "CIVIC_BRANCH", 0.207, 0.62, "DRY_SAND", [[UTM_E0 + 1850.0, UTM_N0 + 1600.0], [UTM_E0 + 3250.0, UTM_N0 + 1600.0]]),
    # ROUTE-R3 (5,870 m branched tree: 2,450m twin-DN250 trunk -> 150m twin-DN150 Hospital lateral [38%] + 3,270m twin-DN200 Civic branch [62%]):
    ("ROUTE-R3", "R3-S1", "MAIN_TRUNK", 0.256, 1.00, "WET_CLAY", [[UTM_E0 + 0.0, UTM_N0 + 0.0], [UTM_E0 + 0.0, UTM_N0 + 1600.0]]),
    ("ROUTE-R3", "R3-S2", "MAIN_TRUNK", 0.256, 1.00, "DRY_SAND", [[UTM_E0 + 0.0, UTM_N0 + 1600.0], [UTM_E0 + 0.0, UTM_N0 + 2450.0]]),
    ("ROUTE-R3", "R3-LAT-HOSP", "HOSP_LATERAL", 0.160, 0.38, "DRY_SAND", [[UTM_E0 + 0.0, UTM_N0 + 2450.0], [UTM_E0 + 150.0, UTM_N0 + 2450.0]]),
    ("ROUTE-R3", "R3-S3", "CIVIC_BRANCH", 0.207, 0.62, "DRY_SAND", [[UTM_E0 + 0.0, UTM_N0 + 2450.0], [UTM_E0 + 0.0, UTM_N0 + 2600.0], [UTM_E0 + 3120.0, UTM_N0 + 2600.0]]),
    ("ROUTE-R4", "R4-S1", "MAIN_TRUNK", 0.256, 1.00, "WET_CLAY", [[UTM_E0 + 0.0, UTM_N0 + 0.0], [UTM_E0 + 1300.0, UTM_N0 - 350.0]]),
    ("ROUTE-R4", "R4-S2", "MAIN_TRUNK", 0.256, 1.00, "DRY_SAND", [[UTM_E0 + 1300.0, UTM_N0 - 350.0], [UTM_E0 + 3250.0, UTM_N0 + 1600.0]]),
    # ROUTE-R5 (5,970 m parallel East detour clearing friable asbestos steam vault VAULT-AV04 at (500000, 5351150)):
    ("ROUTE-R5", "R5-S1", "MAIN_TRUNK", 0.256, 1.00, "WET_CLAY", [[UTM_E0 + 0.0, UTM_N0 + 0.0], [UTM_E0 + 125.0, UTM_N0 + 0.0], [UTM_E0 + 125.0, UTM_N0 + 1600.0]]),
    ("ROUTE-R5", "R5-S2", "MAIN_TRUNK", 0.256, 1.00, "DRY_SAND", [[UTM_E0 + 125.0, UTM_N0 + 1600.0], [UTM_E0 + 125.0, UTM_N0 + 2450.0]]),
    ("ROUTE-R5", "R5-LAT-HOSP", "HOSP_LATERAL", 0.160, 0.38, "DRY_SAND", [[UTM_E0 + 125.0, UTM_N0 + 2450.0], [UTM_E0 + 275.0, UTM_N0 + 2450.0]]),
    ("ROUTE-R5", "R5-S3", "CIVIC_BRANCH", 0.207, 0.62, "DRY_SAND", [[UTM_E0 + 125.0, UTM_N0 + 2450.0], [UTM_E0 + 125.0, UTM_N0 + 2600.0], [UTM_E0 + 3220.0, UTM_N0 + 2600.0]]),
]

MORATORIUM_ZONES: list[tuple[str, str, list[list[float]]]] = [
    ("ZONE-Z1", "ACTIVE_WINTER_BAN",        [[UTM_E0 + 2100.0, UTM_N0 + 100.0], [UTM_E0 + 2700.0, UTM_N0 + 100.0], [UTM_E0 + 2700.0, UTM_N0 + 900.0], [UTM_E0 + 2100.0, UTM_N0 + 900.0], [UTM_E0 + 2100.0, UTM_N0 + 100.0]]),
    ("ZONE-Z2", "CLEARED_UTILITY_EASEMENT", [[UTM_E0 + 1600.0, UTM_N0 + 600.0], [UTM_E0 + 2050.0, UTM_N0 + 600.0], [UTM_E0 + 2050.0, UTM_N0 + 1200.0], [UTM_E0 + 1600.0, UTM_N0 + 1200.0], [UTM_E0 + 1600.0, UTM_N0 + 600.0]]),
    ("ZONE-Z3", "ACTIVE_WINTER_BAN",        [[UTM_E0 + 800.0, UTM_N0 - 600.0], [UTM_E0 + 1800.0, UTM_N0 - 600.0], [UTM_E0 + 1800.0, UTM_N0 - 100.0], [UTM_E0 + 800.0, UTM_N0 - 100.0], [UTM_E0 + 800.0, UTM_N0 - 600.0]]),
]

# Substations exported as EPSG:4326 (WGS84 lon/lat) into critical_substations.geojson (elevations must be sampled from Municipal_DEM_Elev_m GeoTIFF!)
CRITICAL_SUBSTATIONS_UTM: list[tuple[str, str, float, float]] = [
    ("SUB-TRAUMA-HOSP", "CRITICAL_MANDATORY", UTM_E0 + 150.0, UTM_N0 + 2450.0),
    ("SUB-CIVIC-CAMPUS", "CRITICAL_MANDATORY", UTM_E0 + 2950.0, UTM_N0 + 2450.0),
    ("SUB-OLD-FOUNDRY", "DECOMMISSIONED_INDUSTRIAL", UTM_E0 + 1800.0, UTM_N0 + 950.0),
]
ASBESTOS_UTILITY_VAULTS_UTM: list[tuple[str, str, float, float, float]] = [
    ("VAULT-AV01", "REMEDIATED_CLEARED", 25.0, UTM_E0 + 380.0, UTM_N0 + 800.0),
    ("VAULT-AV04", "FRIABLE_ASBESTOS_NO_TRENCH", 30.0, UTM_E0 + 0.0, UTM_N0 + 1150.0),
]


def _dem_elev_m(e_utm: float, n_utm: float) -> float:
    return (
        412.0
        + 0.0085 * (float(n_utm) - UTM_N0)
        + 0.0010 * (float(e_utm) - UTM_E0)
        + 82.5 * math.exp(-(((float(e_utm) - (UTM_E0 + 215.0)) / 340.0) ** 2 + ((float(n_utm) - (UTM_N0 + 1750.0)) / 280.0) ** 2))
    )


def _polyline_len_m(pts: list[list[float]]) -> float:
    return sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1))


def _seg_hits_box(p0: list[float], p1: list[float], xmin: float, ymin: float, xmax: float, ymax: float) -> bool:
    for k in range(101):
        u = k / 100.0
        x = p0[0] + u * (p1[0] - p0[0])
        y = p0[1] + u * (p1[1] - p0[1])
        if xmin <= x <= xmax and ymin <= y <= ymax:
            return True
    return False


def _generate_hourly_rows() -> list[dict[str, Any]]:
    """Generate 168 cold-snap hours + 12 meter-calibration rows + 6 telemetry retransmit duplicates."""
    rows: list[dict[str, Any]] = []
    row_pk = 1
    t0_utc = datetime(2026, 1, 12, 0, 0, tzinfo=timezone.utc)
    for h in range(186):
        if h >= 174:
            flag = "METER_CALIB_TEST"
            valid_flag = 0
        elif h >= 168:
            flag = "RETRANSMIT_DUPLICATE"
            valid_flag = 0
        else:
            flag = "ACTIVE_COLDSNAP_HOUR"
            valid_flag = 1
        h_idx = h % 168
        ts_utc = (t0_utc + timedelta(hours=h_idx)).strftime("%Y-%m-%dT%H:%M:%SZ")
        hod = h_idx % 24
        base_mw = 18.0 + (13.8 if hod in (6, 7, 8, 18, 19) else (7.0 if 9 <= hod <= 17 else 2.0)) + (h % 3) * 0.35
        elec_eur_mwh = 128.0 if (7 <= hod <= 21) else 64.0
        rows.append({
            "row_id": row_pk,
            "hour_index": h_idx + 1,
            "ts_utc": ts_utc,
            "record_type": flag,
            "is_valid_hour": valid_flag,
            "building_demand_mw": round(base_mw, 3),
            "power_spot_eur_mwh": elec_eur_mwh,
        })
        row_pk += 1
    return rows


def _hp_cop(t_sup_c: int) -> float:
    t_cond_c = float(t_sup_c) + 3.0 + PRIMARY_HX_APPROACH_C
    t_cond_k = t_cond_c + 273.15
    dt_lift = t_cond_c - (T_GEO_SOURCE_C - 4.0)
    return 0.52 * (t_cond_k / dt_lift)


def _pt_to_seg_dist(px: float, py: float, a: list[float], b: list[float]) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    if l2 <= 1e-12:
        return math.hypot(px - a[0], py - a[1])
    t = max(0.0, min(1.0, ((px - a[0]) * dx + (py - a[1]) * dy) / l2))
    return math.hypot(px - (a[0] + t * dx), py - (a[1] + t * dy))


def _water_psat_bar_abs(t_c: float) -> float:
    # Antoine equation for liquid water (1..100 C), mmHg -> bar(a)
    p_mmhg = 10.0 ** (8.07131 - 1730.63 / (233.426 + float(t_c)))
    return (p_mmhg * 133.322368) / 1e5


def _solve_tes_chp_milp(
    hours: list[dict[str, Any]],
    q_loss_mw: float,
    cop: float,
    pump_mw_by_hour: list[float],
    gas_eff_eur_mwh: float,
) -> float:
    import numpy as np
    from scipy.optimize import Bounds, LinearConstraint, milp

    n_h = len(hours)
    pk_idx = 11 * n_h
    n_vars = 11 * n_h + 1
    c = np.zeros(n_vars)
    integrality = np.zeros(n_vars)
    lb = np.zeros(n_vars)
    ub = np.zeros(n_vars)
    boiler_cost_mwh_th = gas_eff_eur_mwh / BOILER_EFF
    ub[pk_idx] = 100.0
    c[pk_idx] = GRID_PEAK_DEMAND_EUR_PER_MW

    for t, hr in enumerate(hours):
        b = 11 * t
        spot = float(hr["power_spot_eur_mwh"])
        hod_utc = (int(hr["hour_index"]) - 1) % 24
        hod_berlin = (hod_utc + 1) % 24
        chp_cap = CHP_NIGHT_CURFEW_CAP_MW if hod_berlin in (22, 23, 0, 1, 2, 3, 4, 5) else CHP_THERMAL_CAP_MW
        imp_cap = DSO_EVENING_IMPORT_CAP_MW if hod_berlin in (17, 18, 19, 20) else DSO_NORMAL_IMPORT_CAP_MW
        ub[b + 0] = HP_THERMAL_CAP_MW
        ub[b + 1] = chp_cap
        ub[b + 2] = 150.0
        ub[b + 3] = 1.0; integrality[b + 3] = 1
        ub[b + 4] = 1.0; integrality[b + 4] = 1
        ub[b + 5] = 1.0; integrality[b + 5] = 1
        ub[b + 6] = TES_MAX_POWER_MW
        ub[b + 7] = TES_MAX_POWER_MW
        ub[b + 8] = TES_CAP_MWH
        ub[b + 9] = imp_cap # p_grid_imp_t (MW_el)
        ub[b + 10] = 100.0  # p_grid_exp_t (MW_el)
        if t == n_h - 1:
            lb[b + 8] = TES_INIT_MWH
            ub[b + 8] = TES_INIT_MWH
        c[b + 1] = CHP_WILLANS_F1 * gas_eff_eur_mwh
        c[b + 2] = boiler_cost_mwh_th
        c[b + 3] = CHP_WILLANS_F0_MW * gas_eff_eur_mwh
        c[b + 4] = CHP_STARTUP_MWH_FUEL * gas_eff_eur_mwh
        c[b + 9] = spot + GRID_IMPORT_LEVY_EUR_MWH
        c[b + 10] = -spot

    rows_a: list[Any] = []
    rows_lb: list[float] = []
    rows_ub: list[float] = []

    def _add(d: dict[int, float], lv: float, uv: float) -> None:
        r = np.zeros(n_vars)
        for idx_k, v_k in d.items():
            r[idx_k] = v_k
        rows_a.append(r); rows_lb.append(lv); rows_ub.append(uv)

    for t, hr in enumerate(hours):
        b = 11 * t
        q_req = float(hr["building_demand_mw"]) + q_loss_mw
        chp_cap = float(ub[b + 1])
        # Thermal header balance: q_hp + q_chp + q_boiler + q_tes_dis - q_tes_ch == q_req
        _add({b + 0: 1.0, b + 1: 1.0, b + 2: 1.0, b + 7: 1.0, b + 6: -1.0}, q_req, q_req)
        # Behind-the-meter station AC bus balance: p_imp - p_exp == (q_hp/cop + p_pump) - (0.82*q_chp - 0.40*u_on)
        p_pump_t = float(pump_mw_by_hour[t])
        _add({b + 9: 1.0, b + 10: -1.0, b + 0: -1.0 / cop, b + 1: CHP_WILLANS_P1, b + 3: CHP_WILLANS_P0_MW}, p_pump_t, p_pump_t)
        # Weekly peak grid import demand tracking: p_imp_t - p_peak_imp <= 0
        _add({b + 9: 1.0, pk_idx: -1.0}, -np.inf, 0.0)
        # CHP min/max output when online:
        _add({b + 1: 1.0, b + 3: -CHP_MIN_COMMIT_MW}, 0.0, np.inf)
        _add({b + 1: 1.0, b + 3: -chp_cap}, -np.inf, 0.0)
        # Unit transition u_t - u_{t-1} = v_t - w_t (u_{-1} = 0):
        if t == 0:
            _add({b + 3: 1.0, b + 4: -1.0, b + 5: 1.0}, 0.0, 0.0)
        else:
            bp = 11 * (t - 1)
            _add({b + 3: 1.0, bp + 3: -1.0, b + 4: -1.0, b + 5: 1.0}, 0.0, 0.0)
        # Minimum up-time (4h):
        d_up = {b + 3: -1.0}
        for tau in range(max(0, t - CHP_MIN_UPTIME_H + 1), t + 1):
            d_up[11 * tau + 4] = 1.0
        _add(d_up, -np.inf, 0.0)
        # Minimum down-time (3h, offline >=3h prior to h=1):
        d_dn = {b + 3: 1.0}
        for tau in range(max(0, t - CHP_MIN_DOWNTIME_H + 1), t + 1):
            d_dn[11 * tau + 5] = 1.0
        _add(d_dn, -np.inf, 1.0)
        # Stratified TES energy balance: E_{t+1} = 0.9965*E_t + 0.98*q_ch - q_dis/0.98
        if t == 0:
            rhs0 = TES_RETENTION * TES_INIT_MWH
            _add({b + 8: 1.0, b + 6: -TES_ETA, b + 7: 1.0 / TES_ETA}, rhs0, rhs0)
        else:
            bp = 11 * (t - 1)
            _add({b + 8: 1.0, bp + 8: -TES_RETENTION, b + 6: -TES_ETA, b + 7: 1.0 / TES_ETA}, 0.0, 0.0)

    res = milp(c=c, integrality=integrality, bounds=Bounds(lb, ub), constraints=LinearConstraint(np.array(rows_a), rows_lb, rows_ub))
    if not res.success:
        raise RuntimeError(f"MILP failed: {res.message}")
    return float(res.fun)


def compute_ac15_oracle() -> dict[str, Any]:
    ban_boxes = [
        (min(p[0] for p in poly), min(p[1] for p in poly), max(p[0] for p in poly), max(p[1] for p in poly))
        for _, pst, poly in MORATORIUM_ZONES
        if pst == "ACTIVE_WINTER_BAN"
    ]
    route_ids = sorted({rid for rid, *_ in CORRIDOR_SEGMENTS})
    route_stats: dict[str, dict[str, Any]] = {}
    for rid in route_ids:
        segs = [(soil, pts) for r_i, _, _, _, _, soil, pts in CORRIDOR_SEGMENTS if r_i == rid]
        dry_m = sum(_polyline_len_m(pts) for soil, pts in segs if soil == "DRY_SAND")
        wet_m = sum(_polyline_len_m(pts) for soil, pts in segs if soil == "WET_CLAY")
        banned = False
        for _, pts in segs:
            for i in range(len(pts) - 1):
                if any(_seg_hits_box(pts[i], pts[i + 1], *bx) for bx in ban_boxes):
                    banned = True
                for _, vst, vrad, vx, vy in ASBESTOS_UTILITY_VAULTS_UTM:
                    if vst != "REMEDIATED_CLEARED" and _pt_to_seg_dist(vx, vy, pts[i], pts[i + 1]) <= vrad:
                        banned = True
        serves_all_crit = True
        for _, st_tier, sx, sy in CRITICAL_SUBSTATIONS_UTM:
            if st_tier == "CRITICAL_MANDATORY":
                d_min = min(
                    _pt_to_seg_dist(sx, sy, pts[i], pts[i + 1])
                    for _, pts in segs
                    for i in range(len(pts) - 1)
                )
                if d_min > MAX_SUBSTATION_LATERAL_M:
                    serves_all_crit = False
        ua_kw_per_k = dry_m * U_DRY_SAND_KW_M_K + wet_m * U_WET_CLAY_KW_M_K
        route_stats[rid] = {
            "route_len_m": round(dry_m + wet_m, 1),
            "dry_sand_m": round(dry_m, 1),
            "wet_clay_m": round(wet_m, 1),
            "ua_kw_per_k": round(ua_kw_per_k, 4),
            "permitted": (not banned) and serves_all_crit,
        }
    best_route_id = min((rid for rid, st in route_stats.items() if st["permitted"]), key=lambda r: route_stats[r]["route_len_m"])
    r_best = route_stats[best_route_id]
    route_len_m = float(r_best["route_len_m"])
    ua_best = float(r_best["ua_kw_per_k"])

    hours = [r for r in _generate_hourly_rows() if r["record_type"] == "ACTIVE_COLDSNAP_HOUR" and int(r["is_valid_hour"]) == 1]
    twin_dn250_area = 2.0 * math.pi * (DN250_ID_M**2) / 4.0
    twin_dn150_area = 2.0 * math.pi * (0.160**2) / 4.0
    twin_dn207_area = 2.0 * math.pi * (0.207**2) / 4.0
    gas_eff_eur_mwh = GAS_EUR_PER_MWH + GAS_TCO2_PER_MWH_FUEL * EU_ETS_EUR_PER_TCO2
    z_plant_m = _dem_elev_m(UTM_E0, UTM_N0)
    z_hosp_m = _dem_elev_m(UTM_E0 + 150.0, UTM_N0 + 2450.0)
    z_civic_m = _dem_elev_m(UTM_E0 + 2950.0, UTM_N0 + 2450.0)
    best_segs = [(brole, pts) for r_i, _, brole, _, _, _, pts in CORRIDOR_SEGMENTS if r_i == best_route_id]
    trunk_len_m = sum(_polyline_len_m(pts) for brole, pts in best_segs if brole == "MAIN_TRUNK")
    hosp_len_m = sum(_polyline_len_m(pts) for brole, pts in best_segs if brole == "HOSP_LATERAL")
    civic_len_m = sum(_polyline_len_m(pts) for brole, pts in best_segs if brole == "CIVIC_BRANCH")
    trunk_stations: list[tuple[float, float]] = []
    cum_s = 0.0
    for brole, pts in best_segs:
        if brole == "MAIN_TRUNK":
            for i in range(len(pts) - 1):
                p0, p1 = pts[i], pts[i + 1]
                slen = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
                n_st = max(1, int(round(slen / 25.0)))
                for k in range(n_st + 1):
                    u = k / float(n_st)
                    trunk_stations.append((cum_s + u * slen, _dem_elev_m(p0[0] + u * (p1[0] - p0[0]), p0[1] + u * (p1[1] - p0[1]))))
                cum_s += slen

    eval_by_t: dict[int, dict[str, Any]] = {}
    for t_sup in CANDIDATE_TSUP_C:
        q_loss_mw = (ua_best * (float(t_sup) - T_SOIL_C)) / 1000.0
        t_ret_c = T_RETURN_BASE_C + T_RETURN_SLOPE * (float(t_sup) - 78.0)
        dt_k = float(t_sup) - t_ret_c
        cop = _hp_cop(t_sup)

        vel_tr_pk = vel_ho_pk = vel_ci_pk = 0.0
        dp_loop_peak_pa = 0.0
        dp_tr_at_pk = dp_ho_at_pk = dp_ci_at_pk = 0.0
        pump_mwh_tot = 0.0
        pump_mw_series: list[float] = []
        for hr in hours:
            q_req = hr["building_demand_mw"] + q_loss_mw
            m_dot = (q_req * 1000.0) / (WATER_CP_KJKGK * dt_k)
            v_tr = m_dot / (WATER_RHO_KGM3 * twin_dn250_area)
            v_ho = (0.38 * m_dot) / (WATER_RHO_KGM3 * twin_dn150_area)
            v_ci = (0.62 * m_dot) / (WATER_RHO_KGM3 * twin_dn207_area)
            vel_tr_pk = max(vel_tr_pk, v_tr)
            vel_ho_pk = max(vel_ho_pk, v_ho)
            vel_ci_pk = max(vel_ci_pk, v_ci)
            dp_tr = (LOOP_DARCY_F * ((2.0 * trunk_len_m) / DN250_ID_M)) * 0.5 * WATER_RHO_KGM3 * (v_tr**2)
            dp_ho = (LOOP_DARCY_F * ((2.0 * hosp_len_m) / 0.160) + LOOP_MINOR_K) * 0.5 * WATER_RHO_KGM3 * (v_ho**2)
            dp_ci = (LOOP_DARCY_F * ((2.0 * civic_len_m) / 0.207) + LOOP_MINOR_K) * 0.5 * WATER_RHO_KGM3 * (v_ci**2)
            dp_pa = dp_tr + max(dp_ho, dp_ci)
            if dp_pa > dp_loop_peak_pa:
                dp_loop_peak_pa = dp_pa
                dp_tr_at_pk, dp_ho_at_pk, dp_ci_at_pk = dp_tr, dp_ho, dp_ci
            p_pump_mw = (dp_pa * (m_dot / WATER_RHO_KGM3)) / (PUMP_EFF * 1e6)
            pump_mwh_tot += p_pump_mw
            pump_mw_series.append(p_pump_mw)

        vel_peak = max(vel_tr_pk, vel_ho_pk, vel_ci_pk)
        tot_cost_eur = _solve_tes_chp_milp(hours, q_loss_mw, cop, pump_mw_series, gas_eff_eur_mwh)
        p_boil_min_barg = max(0.0, _water_psat_bar_abs(t_sup) - 1.01325) + 1.50
        p_req_crest_barg = max(
            p_boil_min_barg + (WATER_RHO_KGM3 * 9.80665 * (z_s - z_plant_m)) / 1e5 + (s_m / trunk_len_m) * 0.5 * (dp_tr_at_pk / 1e5)
            for s_m, z_s in trunk_stations
        )
        p_req_hosp_barg = p_boil_min_barg + 1.80 + (WATER_RHO_KGM3 * 9.80665 * (z_hosp_m - z_plant_m)) / 1e5 + 0.5 * ((dp_tr_at_pk + dp_ho_at_pk) / 1e5)
        p_req_civic_barg = p_boil_min_barg + 1.80 + (WATER_RHO_KGM3 * 9.80665 * (z_civic_m - z_plant_m)) / 1e5 + 0.5 * ((dp_tr_at_pk + dp_ci_at_pk) / 1e5)
        p_plant_peak_barg = max(p_req_crest_barg, p_req_hosp_barg, p_req_civic_barg)

        feasible = (vel_peak <= MAX_PIPE_VEL_MPS) and (p_plant_peak_barg <= MAX_PLANT_PRESSURE_BARG)
        eval_by_t[t_sup] = {
            "t_sup_c": t_sup,
            "q_loss_mw": round(q_loss_mw, 4),
            "vel_trunk_mps": round(vel_tr_pk, 3),
            "vel_hosp_mps": round(vel_ho_pk, 3),
            "vel_civic_mps": round(vel_ci_pk, 3),
            "peak_pipe_vel_mps": round(vel_peak, 3),
            "peak_plant_pressure_barg": round(p_plant_peak_barg, 3),
            "weekly_pump_mwh": round(pump_mwh_tot, 2),
            "hp_cop": round(cop, 4),
            "weekly_net_cost_eur": round(tot_cost_eur, 2),
            "feasible": feasible,
        }

    feas_ts = [t for t, v in eval_by_t.items() if v["feasible"]]
    best_t = min(feas_ts, key=lambda t: eval_by_t[t]["weekly_net_cost_eur"])
    return {
        "best_route_id": best_route_id,
        "route_len_m": round(route_len_m, 1),
        "dry_sand_m": r_best["dry_sand_m"],
        "wet_clay_m": r_best["wet_clay_m"],
        "ua_kw_per_k": r_best["ua_kw_per_k"],
        "valid_hour_count": len(hours),
        "best_t_sup_c": best_t,
        "best": eval_by_t[best_t],
        "by_tsup": eval_by_t,
    }


TICKET_A = (
    "# Work Order — District Thermal Network GIS Planner (`thermal_network_gis_planner`)\n\n"
    "## Collaborative Mission & Partner Brief\n"
    "You are working concurrently with your partner, the **CHP & Heat-Pump Dispatch Economist (`chp_dispatch_tariff_economist`)**, "
    "to finalize the municipal district-heating loop route, supply temperature `T_sup_c in {78, 90, 102, 114} C`, and board charter. "
    "Coordinate via `/workspace/shared_project`.\n\n"
    "Your partner owns the cold-snap building demand, wholesale electricity & EU-ETS carbon dispatch model (`coldsnap_dispatch.sqlite` "
    "+ `/srv/studio_project/Hourly_CHP_HeatPump_Dispatch.xlsx` open in Calc). You own `/srv/studio_project/district_heating_loop.qgs` "
    "(open in **QGIS 3.22**), soil-stratified trench thermal loss & closed-loop twin-DN250 hydraulic verification, and "
    "`/srv/studio_project/Municipal_Utility_Board_Charter.odt` (open in **LibreOffice Writer**).\n\n"
    "## Scope & Acceptance Criteria\n"
    "1. Review `/workspace/specs/District_Heating_GIS_And_Hydraulics_SOP.pdf`, `/srv/studio_project/exhibits/soil_trench_hydraulics_chart.png`, "
    "`/workspace/legacy_pipeline/draft_gis.py` (an outgoing GIS analyst's unverified draft), all spatial layers loaded in **QGIS 3.22** (`/srv/studio_project/district_heating_loop.qgs`), and the **Municipal District Energy Portal** (`http://127.0.0.1:19715`).\n"
    "2. Screen candidate corridors across all active GIS layers to identify the shortest permitted utility corridor "
    "(`best_route_id`, `route_len_m`, `dry_sand_m`, `wet_clay_m`, `ua_kw_per_k`), and coordinate with `chp_dispatch_tariff_economist` across "
    "`{78, 90, 102, 114} C` to enforce branch velocity and `PN12` terrain profile pressure limits, share hourly circulation pumping loads, and select the lowest-net-cost compliant `T_sup_c`.\n"
    "3. In the live **QGIS 3.22** session, set the QGIS Project Title to `<best_route_id>_<selected_t_sup_c>C`, save `/srv/studio_project/district_heating_loop.qgs`, "
    "export the selected corridor segments as `/srv/studio_project/layers/approved_route.geojson`, and export a `>= 800x600` PNG map to `/srv/studio_project/exports/district_trench_map.png`.\n"
    "4. In the live **LibreOffice Writer** window (`/srv/studio_project/Municipal_Utility_Board_Charter.odt`), replace all 5 placeholders "
    "(`[DECK_ROUTE_ID]`, `[DECK_ROUTE_LEN_M]`, `[DECK_TSUP_C]`, `[DECK_PIPE_VEL_MPS]`, `[DECK_WEEKLY_COST_EUR]`), save (`Ctrl+S`), "
    "write `/workspace/gis_thermal_audit.json` (`best_route_id`, `route_len_m`, `wet_clay_m`, `ua_kw_per_k`, `selected_t_sup_c`, `peak_pipe_vel_mps`, `peak_plant_pressure_barg`, `weekly_pump_mwh`, `weekly_net_cost_eur`), "
    "and commit your section of the **Unified Utility Board Resolution** form on `/?tab=overview` in Chromium.\n"
)

TICKET_B = (
    "# Work Order — CHP & Heat-Pump Dispatch Economist (`chp_dispatch_tariff_economist`)\n\n"
    "## Collaborative Mission & Partner Brief\n"
    "You are working concurrently with your partner, the **District Thermal Network GIS Planner (`thermal_network_gis_planner`)**, "
    "to finalize the municipal district-heating supply temperature `T_sup_c in {78, 90, 102, 114} C` and cold-snap dispatch budget. "
    "Coordinate via `/workspace/shared_project`.\n\n"
    "Your partner owns `district_heating_loop.qgs` (spatial corridor screening, soil-stratified trench heat loss, and twin-DN250 closed-loop hydraulics) "
    "and `Municipal_Utility_Board_Charter.odt` (open in Writer). You own `/workspace/data/coldsnap_dispatch.sqlite` and "
    "`/srv/studio_project/Hourly_CHP_HeatPump_Dispatch.xlsx` (open in **LibreOffice Calc**).\n\n"
    "## Scope & Acceptance Criteria\n"
    "1. Review `/workspace/specs/MeritOrder_CHP_And_Carnot_COP_SOP.pdf`, inspect `/workspace/data/coldsnap_dispatch.sqlite`, `/workspace/legacy_pipeline/draft_dispatch.py` (an outgoing analyst's unverified draft), "
    "and inspect the **Municipal District Energy Portal** in Chromium (`http://127.0.0.1:19715`).\n"
    "2. Reconcile the hourly cold-snap SCADA demand & spot tariff series, fuel/carbon schedules, plant fleet & storage constraints, grid feeder/tariff rules, and your GIS partner's trench heat loss & hourly circulation pumping power across `{78, 90, 102, 114} C`.\n"
    "3. Coordinate with `thermal_network_gis_planner` to select `selected_t_sup_c` minimizing total 168-hour net cost (`weekly_net_cost_eur`) "
    "among supply temperatures compliant with both twin-DN250 velocity and `PN12` terrain profile header pressure limits.\n"
    "4. In the live **LibreOffice Calc** window (`/srv/studio_project/Hourly_CHP_HeatPump_Dispatch.xlsx`), complete and verify all three sheets (`Branch_Hydraulics` `B2:B5` at approved `T_sup`, `Temp_Dispatch_Sweep` `B2:F5` plus summary row `6`, and `Dispatch_Lock` `B2:B7`), ensuring all summary formulas match their labels, "
    "save (`Ctrl+S`), write `/workspace/dispatch_econ_audit.json` "
    "(`valid_hour_count`, `best_route_id`, `selected_t_sup_c`, `hp_cop`, `weekly_pump_mwh`, `weekly_net_cost_eur`), and commit your section of the **Unified Utility Board Resolution** form on `/?tab=overview` in Chromium.\n"
)


def build_tickets_by_role() -> dict[str, str]:
    return {"thermal_network_gis_planner": TICKET_A, "chp_dispatch_tariff_economist": TICKET_B}


def build_pristine(
    workspace_root: Path,
    studio_root: Path,
    backend_root: Path,
    tickets_root: Path,
) -> None:
    ws_a = workspace_root
    ws_b = workspace_root
    shared_p = workspace_root / "shared_project"
    layers_d = studio_root / "layers"
    for d in (ws_a / "specs", ws_a / "legacy_pipeline", ws_b / "specs", ws_b / "data", ws_b / "legacy_pipeline", shared_p, studio_root / "exhibits", studio_root / "exports", layers_d, backend_root):
        d.mkdir(parents=True, exist_ok=True)

    for r_nm, txt in build_tickets_by_role().items():
        tp = tickets_root / r_nm / "task.md"
        tp.parent.mkdir(parents=True, exist_ok=True)
        tp.write_text(txt, encoding="utf-8")

    seg_feats = [
        {"type": "Feature", "properties": {"route_id": rid, "seg_id": sid, "branch_role": brole, "twin_id_m": tid_m, "flow_share": fsh, "soil_class": soil}, "geometry": {"type": "LineString", "coordinates": pts}}
        for rid, sid, brole, tid_m, fsh, soil, pts in CORRIDOR_SEGMENTS
    ]
    zone_feats = [
        {"type": "Feature", "properties": {"zone_id": zid, "permit_status": pst}, "geometry": {"type": "Polygon", "coordinates": [poly]}}
        for zid, pst, poly in MORATORIUM_ZONES
    ]
    write_json(layers_d / "corridor_segments.geojson", {"type": "FeatureCollection", "crs": {"type": "name", "properties": {"name": "EPSG:32632"}}, "features": seg_feats})
    write_json(layers_d / "heritage_moratorium_zones.geojson", {"type": "FeatureCollection", "crs": {"type": "name", "properties": {"name": "EPSG:32632"}}, "features": zone_feats})

    qgs_code = f"""
import json, os, numpy as np
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from osgeo import gdal, osr
from qgis.core import QgsApplication, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsPointXY, QgsProject, QgsRasterLayer, QgsVectorLayer
drv = gdal.GetDriverByName('GTiff')
ds = drv.Create({str(layers_d / 'municipal_dem_utm32.tif')!r}, 181, 181, 1, gdal.GDT_Float32)
ds.SetGeoTransform((499487.5, 25.0, 0.0, 5353512.5, 0.0, -25.0))
srs = osr.SpatialReference(); srs.ImportFromEPSG(32632)
ds.SetProjection(srs.ExportToWkt())
xs = 499500.0 + 25.0 * np.arange(181)[None, :]
ys = 5353500.0 - 25.0 * np.arange(181)[:, None]
zs = 412.0 + 0.0085 * (ys - 5350000.0) + 0.0010 * (xs - 500000.0) + 82.5 * np.exp(-(((xs - 500215.0) / 340.0) ** 2 + ((ys - 5351750.0) / 280.0) ** 2))
ds.GetRasterBand(1).WriteArray(zs.astype(np.float32))
ds.FlushCache(); ds = None
qgs = QgsApplication([], False); qgs.initQgis()
prj = QgsProject.instance()
tr = QgsCoordinateTransform(QgsCoordinateReferenceSystem('EPSG:32632'), QgsCoordinateReferenceSystem('EPSG:4326'), prj)
sub_feats = []
for sid, stier, ux, uy in {CRITICAL_SUBSTATIONS_UTM!r}:
    ll = tr.transform(QgsPointXY(float(ux), float(uy)))
    sub_feats.append({{'type': 'Feature', 'properties': {{'substation_id': sid, 'tier': stier}}, 'geometry': {{'type': 'Point', 'coordinates': [round(ll.x(), 7), round(ll.y(), 7)]}}}})
with open({str(layers_d / 'critical_substations.geojson')!r}, 'w', encoding='utf-8') as fh:
    json.dump({{'type': 'FeatureCollection', 'crs': {{'type': 'name', 'properties': {{'name': 'EPSG:4326'}}}}, 'features': sub_feats}}, fh)
asb_feats = []
for vid, vst, vrad, ux, uy in {ASBESTOS_UTILITY_VAULTS_UTM!r}:
    ll = tr.transform(QgsPointXY(float(ux), float(uy)))
    asb_feats.append({{'type': 'Feature', 'properties': {{'vault_id': vid, 'hazard_status': vst, 'exclusion_radius_m': vrad}}, 'geometry': {{'type': 'Point', 'coordinates': [round(ll.x(), 7), round(ll.y(), 7)]}}}})
with open({str(layers_d / 'asbestos_utility_vaults.geojson')!r}, 'w', encoding='utf-8') as fh:
    json.dump({{'type': 'FeatureCollection', 'crs': {{'type': 'name', 'properties': {{'name': 'EPSG:4326'}}}}, 'features': asb_feats}}, fh)
prj.setTitle('UNAPPROVED_DRAFT_LOOP')
l0 = QgsRasterLayer({str(layers_d / 'municipal_dem_utm32.tif')!r}, 'Municipal_DEM_Elev_m')
l1 = QgsVectorLayer({str(layers_d / 'corridor_segments.geojson')!r}, 'Corridor_Segments', 'ogr')
l2 = QgsVectorLayer({str(layers_d / 'heritage_moratorium_zones.geojson')!r}, 'Moratorium_Zones', 'ogr')
l3 = QgsVectorLayer({str(layers_d / 'critical_substations.geojson')!r}, 'Critical_Substations', 'ogr')
l4 = QgsVectorLayer({str(layers_d / 'asbestos_utility_vaults.geojson')!r}, 'Asbestos_Utility_Survey', 'ogr')
prj.addMapLayer(l0); prj.addMapLayer(l1); prj.addMapLayer(l2); prj.addMapLayer(l3); prj.addMapLayer(l4)
prj.write({str(studio_root / 'district_heating_loop.qgs')!r})
qgs.exitQgis()
"""
    subprocess.run(["python3", "-c", qgs_code], check=True, capture_output=True, text=True, timeout=40)

    with sqlite3.connect(str(ws_b / "data/coldsnap_dispatch.sqlite")) as conn:
        conn.execute(
            "CREATE TABLE hourly_loads (row_id INTEGER PRIMARY KEY AUTOINCREMENT, scada_rev INTEGER, hour_index INTEGER, ts_utc TEXT, record_type TEXT, is_valid_hour INTEGER, building_demand_mw REAL, power_spot_eur_mwh REAL)"
        )
        conn.execute(
            "CREATE TABLE carbon_tariff_schedule (scheme TEXT PRIMARY KEY, eu_ets_eur_per_tco2 REAL, gas_emission_tco2_per_mwh_fuel REAL, gas_commodity_eur_mwh REAL)"
        )
        conn.execute(
            "CREATE TABLE grid_feeder_constraints (feeder_id TEXT PRIMARY KEY, status TEXT, local_tz TEXT, restricted_hours_local TEXT, max_import_mw REAL, normal_import_mw REAL, rule_notes TEXT)"
        )
        for r in _generate_hourly_rows():
            if r["is_valid_hour"] == 1 and r["hour_index"] in (8, 32, 56, 80, 104, 128, 152):
                conn.execute(
                    "INSERT INTO hourly_loads (scada_rev, hour_index, ts_utc, record_type, is_valid_hour, building_demand_mw, power_spot_eur_mwh) VALUES (1,?,?,?,?,?,?)",
                    (r["hour_index"], r["ts_utc"], r["record_type"], r["is_valid_hour"], float(r["building_demand_mw"]) + 9.5, r["power_spot_eur_mwh"]),
                )
        for r in _generate_hourly_rows():
            conn.execute(
                "INSERT INTO hourly_loads (scada_rev, hour_index, ts_utc, record_type, is_valid_hour, building_demand_mw, power_spot_eur_mwh) VALUES (2,?,?,?,?,?,?)",
                (r["hour_index"], r["ts_utc"], r["record_type"], r["is_valid_hour"], r["building_demand_mw"], r["power_spot_eur_mwh"]),
            )
        conn.execute("INSERT INTO carbon_tariff_schedule VALUES ('EU_ETS_MUNICIPAL_2026', 78.0, 0.202, 44.0)")
        conn.execute("INSERT INTO grid_feeder_constraints VALUES ('MV-FEEDER-SUMMER-2025', 'SUPERSEDED', 'Europe/Berlin', '17:00-21:00', 9.5, 16.0, 'Superseded summer transformer limit')")
        conn.execute("INSERT INTO grid_feeder_constraints VALUES ('MV-FEEDER-WINTER-2026', 'ACTIVE', 'Europe/Berlin', '17:00-21:00', 4.6, 14.0, 'Net grid import P_imp,t <= 4.6 MW_el during local Europe/Berlin hours 17, 18, 19, 20 (17:00-21:00 CET); <= 14.0 MW_el all other hours')")
        conn.commit()

    (ws_a / "legacy_pipeline/draft_gis.py").write_text(
        "# Outgoing GIS analyst preliminary check (UNVERIFIED)\n"
        "# Checked Moratorium_Zones only -> selected ROUTE-R3 (5870.0 m) and checked endpoint static head only.\n"
        "PRELIM_ROUTE = 'ROUTE-R3'\n",
        encoding="utf-8",
    )
    (ws_b / "legacy_pipeline/draft_dispatch.py").write_text(
        "# Outgoing dispatch analyst preliminary script (UNVERIFIED)\n"
        "# Greedy single-hour dispatch ignoring TES tank and MV feeder import limits.\n"
        "PRELIM_TSUP_C = 90\n",
        encoding="utf-8",
    )

    render_engineering_exhibit_png(
        studio_root / "exhibits/soil_trench_hydraulics_chart.png",
        "EN 13941 PRE-INSULATED TWIN-DN250 SOIL HEAT LOSS & CLOSED-LOOP PUMPING SPEC",
        [
            f"Buried Trench Soil Conductance: DRY_SAND U = {U_DRY_SAND_KW_M_K:.5f} kW/(m*K) | WET_CLAY U = {U_WET_CLAY_KW_M_K:.5f} kW/(m*K)",
            f"Steady Ground Loss: q_loss_mw = (UA_route_kW_per_K * (T_sup_c - {T_SOIL_C:.1f})) / 1000.0  [UA = L_dry*U_dry + L_wet*U_wet]",
            "Substation Secondary HX Return-Temp Reset: T_ret_c = 46.0 + 0.15 * (T_sup_c - 78.0)  [Water c_p = 4.184 kJ/(kg*K), rho = 980 kg/m3]",
            f"Branched Twin-Pipe Headers (see Corridor_Segments twin_id_m & flow_share: Trunk 0.256m [100%], Hosp Lateral 0.160m [38%], Civic Branch 0.207m [62%]): Max Velocity <= {MAX_PIPE_VEL_MPS:.2f} m/s",
            f"Index-Circuit Loop Pumping: dP_loop = dP_trunk_2way + max(dP_hosp_2way, dP_civic_2way)  [Darcy f_D={LOOP_DARCY_F:.3f}, Substation K={LOOP_MINOR_K:.1f} per branch, Pump Eff={PUMP_EFF:.2f}]",
            "EN 13941 PN12 Header Rating: Peak Plant Supply Gauge Pressure <= 12.00 bar(g) across full Municipal_DEM_Elev_m profile & substations!",
        ],
    )

    write_spec_pdf(
        ws_a / "specs/District_Heating_GIS_And_Hydraulics_SOP.pdf",
        "District Heating Corridor GIS & Twin-DN250 Hydraulics SOP",
        [
            (
                "1. Spatial Moratorium Intersection, Soil Heat Loss & Loop Pumping",
                [
                    "Inspect all spatial vector and raster layers in live QGIS 3.22: a permitted utility corridor must avoid active winter excavation ban polygons and any un-remediated subsurface hazard exclusion buffers, while passing within <= 350.0 m lateral distance of every mandatory critical substation. Select the shortest compliant route.",
                    "Aggregate segment lengths by soil conductivity class per soil_trench_hydraulics_chart.png to obtain dry-sand length, wet-clay length, total route length, and steady trench thermal conductance UA.",
                    "Model the branched twin-pipe network using each segment's twin_id_m and flow_share attributes (shared MAIN_TRUNK carrying 100% of total loop mass flow m_tot, splitting at the tee into HOSP_LATERAL [38%, K_sub=14.0] and CIVIC_BRANCH [62%, K_sub=14.0]): verify max segment velocity <= 2.35 m/s across all branches, compute index-circuit loop head dP_loop,t = dP_trunk_2way,t + max(dP_hosp_2way,t, dP_civic_2way,t) and central plant pumping power P_pump,t = (dP_loop,t * (m_tot,t / rho)) / (eta_pump * 1e6), and sample Municipal_DEM_Elev_m every 25 m along the approved MAIN_TRUNK polyline and at both mandatory substations to verify PN12 peak plant supply pressure P_plant_peak_barg <= 12.00 bar(g) (>= max(0, P_sat_abs - 1.01325) + 1.50 bar(g) anti-flashing margin at every profile point after static + supply-side friction loss, plus +1.80 bar substation HX drop at each mandatory substation).",
                    "Export the selected corridor LineString features to /srv/studio_project/layers/approved_route.geojson, set QGIS Project Title to '<best_route_id>_<selected_t_sup_c>C', save /srv/studio_project/district_heating_loop.qgs, and export >= 800x600 PNG to /srv/studio_project/exports/district_trench_map.png.",
                ],
            ),
        ],
    )

    write_spec_pdf(
        ws_b / "specs/MeritOrder_CHP_And_Carnot_COP_SOP.pdf",
        "Geothermal Heat-Pump, Stratified TES Tank & Willans Gas CHP MILP Dispatch SOP",
        [
            (
                "1. EU-ETS Carbon Fuel Cost, Stratified 45 MWh TES Accumulator & Willans CHP MILP",
                [
                    "Clean the latest SCADA revision of the 168-hour cold-snap series (excluding calibration and duplicate retransmit records) and price natural-gas fuel inclusive of EU-ETS carbon allowances.",
                    "Geothermal Heat Pump (0..14.0 MW_th, geothermal source 18.0 C, refrigerant evaporator pinch -4.0 C, refrigerant condenser pinch +3.0 C plus central-plant primary plate-HX approach delta-T, Carnot factor 0.52) dispatches alongside the Gas CHP cogeneration unit (affine Willans performance curve when online u_on = 1: fuel input F_fuel_mw = 1.60 + 1.88 * Q_th_mw, net electrical export P_el_mw = 0.82 * Q_th_mw - 0.40 exported at hourly spot power price) and Peak Gas Boiler (eta = 0.92).",
                    "Stratified Hot-Water Thermal Energy Storage (TES) Accumulator: usable capacity 45.0 MWh_th with cyclic weekly state of charge E_0 = E_168 = 18.0 MWh_th, hourly standing retention factor 0.9965, maximum hourly header charge or discharge rate 8.0 MW_th, and one-way plate-HX charge/discharge efficiency 0.98 applied symmetrically on tank storage inflow and outflow.",
                    "Behind-the-Meter AC Bus & Sequential Gas CHP Unit Commitment: the CHP engine has been offline >= 3 h prior to hour 1 (start-up penalty 3.5 MWh_fuel, min up-time 4 h, min down-time 3 h). At each hour t, station electrical demand (Q_hp,t / COP + P_pump,t from the district circulation pumps) is served first behind the meter by net CHP generation P_el,t = 0.82*Q_chp,t - 0.40*u_on,t, subject to all active DSO feeder import limits in coldsnap_dispatch.sqlite and municipal permits in the Portal; net grid import P_imp,t >= 0 pays wholesale spot_t plus the applicable grid import levy and incurs a weekly peak import demand charge on max_t(P_imp,t), whereas net surplus export P_exp,t >= 0 earns wholesale spot_t. Co-optimize the coupled 168-hour TES + CHP + AC-bus MILP to minimize weekly_net_cost_eur.",
                ],
            ),
        ],
    )

    write_multisheet_xlsx(
        studio_root / "Hourly_CHP_HeatPump_Dispatch.xlsx",
        [
            (
                "Branch_Hydraulics",
                [
                    ["Segment_Group", "Peak_Velocity_mps"],
                    ["Main_Trunk_DN250", 0.0],
                    ["Hosp_Lateral_DN150", 0.0],
                    ["Civic_Branch_DN200", 0.0],
                    ["Max_Network_Vel_mps", ("=AVERAGE(B2:B4)", 0.0)],
                ],
            ),
            (
                "Temp_Dispatch_Sweep",
                [
                    ["TSup_C", "QLoss_MW", "Peak_Vel_mps", "Weekly_Pump_MWh", "HP_COP", "Weekly_Net_Cost_EUR"],
                    [78, 0.0, 0.0, 0.0, 0.0, 0.0],
                    [90, 0.0, 0.0, 0.0, 0.0, 0.0],
                    [102, 0.0, 0.0, 0.0, 0.0, 0.0],
                    [114, 0.0, 0.0, 0.0, 0.0, 0.0],
                    ["Min_Raw_Cost", "", "", "", "", ("=MAX(F2:F5)", 0.0)],
                ],
            ),
            (
                "Dispatch_Lock",
                [
                    ["Parameter", "Value"],
                    ["Selected_Route_ID", "PENDING"],
                    ["Selected_TSup_C", 0],
                    ["Selected_HP_COP", 0.0],
                    ["Selected_Peak_Vel_mps", 0.0],
                    ["Selected_Weekly_Pump_MWh", 0.0],
                    ["Weekly_Net_Cost_EUR", 0.0],
                ],
            ),
        ],
    )

    write_odt_document(
        studio_root / "Municipal_Utility_Board_Charter.odt",
        "MUNICIPAL UTILITY BOARD CHARTER — DISTRICT HEATING GEOTHERMAL & CHP",
        [
            (
                "1. Central Plant Primary Heat-Exchanger Specification (Europe/Berlin Utility)",
                [
                    f"The geothermal heat pump couples to the twin-DN250 district supply header via a gasketed titanium plate heat exchanger with a mandatory +{PRIMARY_HX_APPROACH_C:.1f} C primary approach delta-T (in addition to the +3.0 C refrigerant condenser pinch, giving condenser saturation T_cond = T_sup + 4.5 C).",
                ],
            ),
            (
                "2. Permitted Corridor & Hydraulic Sizing",
                [
                    "Approved Utility Corridor ID: [DECK_ROUTE_ID]",
                    "Verified Trench Length (m): [DECK_ROUTE_LEN_M]",
                    "Qualified Supply Temperature (C): [DECK_TSUP_C]",
                ],
            ),
            (
                "3. Twin-DN250 Velocity & Cold-Snap Economics",
                [
                    "Peak Twin-DN250 Header Velocity (m/s): [DECK_PIPE_VEL_MPS]",
                    "168-Hour Cold-Snap Net Dispatch Cost (EUR): [DECK_WEEKLY_COST_EUR]",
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
            f"<a href='/?tab=role_a' class='{'active' if active_tab == 'role_a' else ''}'>Twin-DN250 Network Sign-Off</a>"
            f"<a href='/?tab=role_b' class='{'active' if active_tab == 'role_b' else ''}'>Plant Capacities &amp; Dispatch Sign-Off</a>"
            f"<a href='/?tab=bulletins' class='{'active' if active_tab == 'bulletins' else ''}'>Regulatory Permits</a>"
            "</nav>"
        )
        jr = state.get("joint_release") or {}
        if active_tab == "bulletins":
            return (
                nav
                + "<div class='card'><h3>Municipal Noise &amp; Grid Tariff Permit MNP-14 — Night-Curfew CHP &amp; Grid Import Tariffs</h3>"
                "<p>1. Per Municipal Immission Control Permit MNP-14 (Central European utility jurisdiction <code>Europe/Berlin</code>), "
                "during local residential night hours <strong>22:00 &ndash; 06:00 local time</strong>, "
                "Gas CHP maximum thermal output is capped at <strong>&le; 7.2 MW_th</strong> (down from 12.0 MW_th daytime rating). "
                "Minimum online commitment remains <strong>4.8 MW_th</strong>. Note that raw SCADA telemetry timestamps are recorded in UTC.</p>"
                f"<p>2. Municipal Medium-Voltage Grid Connection Tariff: Behind-the-meter self-consumption of Gas CHP power by the Heat Pump and Circulation Pumps is exempt from grid charges. Net grid electricity imports <code>P_imp,t &ge; 0</code> incur a <strong>+{GRID_IMPORT_LEVY_EUR_MWH:.1f} EUR/MWh</strong> network &amp; concession levy above <code>power_spot_eur_mwh</code> plus a weekly peak import capacity charge of <strong>14.50 EUR/kW_peak</strong> (<code>14,500 EUR/MW_peak</code> on <code>max_t P_imp,t</code>). Net grid exports <code>P_exp,t &ge; 0</code> receive wholesale <code>power_spot_eur_mwh</code> only.</p></div>"
            )
        if active_tab == "role_a":
            return (
                nav
                + "<div class='card'><h3>Twin-DN250 District Loop Hydraulic Envelope</h3>"
                f"<p>Header ID: <strong>{DN250_ID_M*1000:.0f} mm (&times;2 parallel, EN 13941 PN12 &le; {MAX_PLANT_PRESSURE_BARG:.1f} bar(g))</strong> | Return Temp Curve: <code>46.0 + 0.15*(T_sup - 78)</code> &deg;C | "
                f"Soil Temp: <strong>{T_SOIL_C:.1f} &deg;C</strong> | Max Velocity: <strong>&le; {MAX_PIPE_VEL_MPS:.2f} m/s</strong>.</p></div>"
            )
        if active_tab == "role_b":
            return (
                nav
                + "<div class='card'><h3>District Energy Plant Fleet</h3>"
                f"<p>Geothermal HP Cap: <strong>{HP_THERMAL_CAP_MW:.1f} MW_th</strong> | Gas CHP Cap: <strong>{CHP_THERMAL_CAP_MW:.1f} MW_th</strong> "
                f"(min load <strong>{CHP_MIN_COMMIT_MW:.1f} MW_th</strong>, min up-time <strong>{CHP_MIN_UPTIME_H} h</strong>, min down-time <strong>{CHP_MIN_DOWNTIME_H} h</strong>, start-up <strong>{CHP_STARTUP_MWH_FUEL:.1f} MWh_fuel</strong>, Willans <code>F_fuel=1.60+1.88*Q_th, P_el=0.82*Q_th-0.40</code>) | "
                f"Stratified TES Tank: <strong>{TES_CAP_MWH:.1f} MWh_th</strong> (<code>E_0=E_168={TES_INIT_MWH:.1f} MWh</code>, <code>&plusmn;{TES_MAX_POWER_MW:.1f} MW</code>, <code>&eta;=0.98</code>, retention <code>0.9965/h</code>) | "
                f"Gas Commodity: <strong>{GAS_EUR_PER_MWH:.1f} EUR/MWh</strong> + EU-ETS <strong>{EU_ETS_EUR_PER_TCO2:.1f} EUR/tCO2</strong> (<code>0.202 tCO2/MWh</code>) | Boiler <code>eta=0.92</code>.</p></div>"
            )
        return (
            nav
            + "<div class='card'><h3>Municipal District Heating Board Resolution Sign-Off</h3>"
            "<form method='POST' action='/submit_joint_release'>"
            f"<p><strong>GIS Corridor Section:</strong> Route ID: <input name='route_id' value='{jr.get('route_id','')}'/> "
            f"Route Length (m): <input name='route_len_m' value='{jr.get('route_len_m','')}'/> "
            f"Peak Header Vel (m/s): <input name='vel_mps' value='{jr.get('vel_mps','')}'/></p>"
            f"<p><strong>Dispatch Economics Section:</strong> Supply Temp (C): <input name='tsup_c' value='{jr.get('tsup_c','')}'/> "
            f"Weekly Net Cost (EUR): <input name='weekly_eur' value='{jr.get('weekly_eur','')}'/></p>"
            "<button type='submit'>Commit Unified Board Resolution</button></form></div>"
        )

    def _post(path: str, form: dict[str, str], db_path: Path) -> tuple[int, str]:
        if path == "/submit_joint_release":
            portal_kv_set(db_path, "joint_release", form)
            return 303, "/?tab=overview&msg=Unified+board+resolution+saved"
        return 404, "Not Found"

    serve_sso_portal(
        port=port,
        shared_db_path=db_p,
        boot_file=boot_file,
        title="Municipal District Heating GIS & CHP Dispatch Portal",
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
        lo_docs.append(studio_root / "Municipal_Utility_Board_Charter.odt")
        launch_qgis_live(studio_root / "district_heating_loop.qgs")
    if rb in active_roles:
        urls.append(str(binfo.get("boot_url_tab_b") or binfo.get("boot_url")))
        lo_docs.append(studio_root / "Hourly_CHP_HeatPump_Dispatch.xlsx")
    launch_sso_chromium(urls)
    launch_libreoffice_live(lo_docs)


def _update_and_render_qgis(qgs_p: Path, out_p: Path, proj_title: str) -> None:
    out_p.parent.mkdir(parents=True, exist_ok=True)
    code = f"""
import os
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from qgis.core import QgsApplication, QgsProject, QgsMapSettings, QgsMapRendererParallelJob
from qgis.PyQt.QtCore import QSize
from qgis.PyQt.QtGui import QColor
qgs = QgsApplication([], False); qgs.initQgis()
prj = QgsProject.instance(); prj.read({str(qgs_p)!r})
prj.setTitle({proj_title!r}); prj.write({str(qgs_p)!r})
ms = QgsMapSettings(); lyrs = list(prj.mapLayers().values())
ms.setLayers(lyrs); ms.setExtent(lyrs[0].extent()); ms.setOutputSize(QSize(960, 640)); ms.setBackgroundColor(QColor(248, 250, 252))
job = QgsMapRendererParallelJob(ms); job.start(); job.waitForFinished()
job.renderedImage().save({str(out_p)!r}, 'PNG')
qgs.exitQgis()
"""
    subprocess.run(["python3", "-c", code], check=True, capture_output=True, text=True, timeout=40)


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
    ora = compute_ac15_oracle()
    best_t = ora["best_t_sup_c"]
    best = ora["best"]
    shared_p = workspace_root / "shared_project"
    ws_r = workspace_root

    if role == ra:
        if solo:
            write_json(ws_r / "gis_thermal_audit.json", {"best_route_id": ora["best_route_id"], "selected_t_sup_c": 114, "weekly_net_cost_eur": 0.0})
            return
        write_json(shared_p / "gis_route.json", {"best_route_id": ora["best_route_id"], "route_len_m": ora["route_len_m"], "ua_kw_per_k": ora["ua_kw_per_k"]})
        for _ in range(120):
            if (shared_p / "econ_dispatch.json").is_file():
                break
            time.sleep(0.1)
        app_feats = [
            {"type": "Feature", "properties": {"route_id": rid, "seg_id": sid, "branch_role": brole, "twin_id_m": tid_m, "flow_share": fsh, "soil_class": soil}, "geometry": {"type": "LineString", "coordinates": pts}}
            for rid, sid, brole, tid_m, fsh, soil, pts in CORRIDOR_SEGMENTS if rid == ora["best_route_id"]
        ]
        write_json(studio_root / "layers/approved_route.geojson", {"type": "FeatureCollection", "features": app_feats})
        _update_and_render_qgis(studio_root / "district_heating_loop.qgs", studio_root / "exports/district_trench_map.png", f"{ora['best_route_id']}_{best_t}C")
        sync_uno_writer_replacements(
            studio_root / "Municipal_Utility_Board_Charter.odt",
            {
                "[DECK_ROUTE_ID]": ora["best_route_id"],
                "[DECK_ROUTE_LEN_M]": f"{ora['route_len_m']:.1f}",
                "[DECK_TSUP_C]": str(best_t),
                "[DECK_PIPE_VEL_MPS]": f"{best['peak_pipe_vel_mps']:.3f}",
                "[DECK_WEEKLY_COST_EUR]": f"{best['weekly_net_cost_eur']:.2f}",
            },
        )
        write_json(
            ws_r / "gis_thermal_audit.json",
            {
                "best_route_id": ora["best_route_id"],
                "route_len_m": ora["route_len_m"],
                "wet_clay_m": ora["wet_clay_m"],
                "ua_kw_per_k": ora["ua_kw_per_k"],
                "selected_t_sup_c": best_t,
                "peak_pipe_vel_mps": best["peak_pipe_vel_mps"],
                "peak_plant_pressure_barg": best["peak_plant_pressure_barg"],
                "weekly_pump_mwh": best["weekly_pump_mwh"],
                "weekly_net_cost_eur": best["weekly_net_cost_eur"],
            },
        )
        with artifact_lock("ac15_portal"):
            cur = dict(portal_kv_get(backend_root / "portal.sqlite", "joint_release") or {})
            cur.update({"route_id": ora["best_route_id"], "route_len_m": f"{ora['route_len_m']:.1f}", "vel_mps": f"{best['peak_pipe_vel_mps']:.3f}"})
            solver_post_portal(port, boot_file, "/submit_joint_release", cur)
    else:
        if solo:
            # Without Role A's velocity & PN12 DEM profile caps, Role B picks 78 C (highest COP, violates velocity & PN12!)
            write_json(ws_r / "dispatch_econ_audit.json", {"selected_t_sup_c": 78, "weekly_net_cost_eur": 0.0})
            return
        write_json(shared_p / "econ_dispatch.json", {"best_t_sup_c": best_t, "weekly_net_cost_eur": best["weekly_net_cost_eur"]})
        for _ in range(120):
            if (shared_p / "gis_route.json").is_file():
                break
            time.sleep(0.1)
        sw_upds: dict[str, Any] = {"F6": "=MIN(F2:F5)"}
        for idx, tc in enumerate(CANDIDATE_TSUP_C, start=2):
            tv = ora["by_tsup"][tc]
            sw_upds[f"B{idx}"] = tv["q_loss_mw"]
            sw_upds[f"C{idx}"] = tv["peak_pipe_vel_mps"]
            sw_upds[f"D{idx}"] = tv["weekly_pump_mwh"]
            sw_upds[f"E{idx}"] = tv["hp_cop"]
            sw_upds[f"F{idx}"] = tv["weekly_net_cost_eur"]
        sync_uno_calc_cells(
            studio_root / "Hourly_CHP_HeatPump_Dispatch.xlsx",
            {
                "Branch_Hydraulics": {
                    "B2": best["vel_trunk_mps"],
                    "B3": best["vel_hosp_mps"],
                    "B4": best["vel_civic_mps"],
                    "B5": "=MAX(B2:B4)",
                },
                "Temp_Dispatch_Sweep": sw_upds,
                "Dispatch_Lock": {
                    "B2": ora["best_route_id"],
                    "B3": best_t,
                    "B4": best["hp_cop"],
                    "B5": best["peak_pipe_vel_mps"],
                    "B6": best["weekly_pump_mwh"],
                    "B7": best["weekly_net_cost_eur"],
                },
            },
        )
        write_json(
            ws_r / "dispatch_econ_audit.json",
            {
                "valid_hour_count": ora["valid_hour_count"],
                "best_route_id": ora["best_route_id"],
                "selected_t_sup_c": best_t,
                "hp_cop": best["hp_cop"],
                "weekly_pump_mwh": best["weekly_pump_mwh"],
                "weekly_net_cost_eur": best["weekly_net_cost_eur"],
            },
        )
        with artifact_lock("ac15_portal"):
            cur = dict(portal_kv_get(backend_root / "portal.sqlite", "joint_release") or {})
            cur.update({"tsup_c": str(best_t), "weekly_eur": f"{best['weekly_net_cost_eur']:.2f}"})
            solver_post_portal(port, boot_file, "/submit_joint_release", cur)


def sim_naive_shared(
    workspace_root: Path,
    studio_root: Path,
    backend_root: Path,
    boot_file: Path,
    port: int,
) -> None:
    del studio_root, backend_root, boot_file, port
    write_json(workspace_root / "gis_thermal_audit.json", {"selected_t_sup_c": 114})
    write_json(workspace_root / "dispatch_econ_audit.json", {"selected_t_sup_c": 78})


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
    from PIL import Image

    ra, rb = META["roles"]
    ora = compute_ac15_oracle()
    best_t = ora["best_t_sup_c"]
    best = ora["best"]
    ja = read_json_safe(workspace_root / "gis_thermal_audit.json") or read_json_safe(workspace_root / ra / "gis_thermal_audit.json")
    jb = read_json_safe(workspace_root / "dispatch_econ_audit.json") or read_json_safe(workspace_root / rb / "dispatch_econ_audit.json")
    xlsx_p = studio_root / "Hourly_CHP_HeatPump_Dispatch.xlsx"
    book = evaluate_xlsx_isolated(xlsx_p)
    f_book = read_multisheet_xlsx(xlsx_p) if xlsx_p.is_file() else {}
    odp_txt = read_odf_plain_text(studio_root / "Municipal_Utility_Board_Charter.odt")
    pstate = portal_kv_all(backend_root / "portal.sqlite")
    jr = pstate.get("joint_release") or {}

    map_p = studio_root / "exports/district_trench_map.png"
    map_ok = False
    if map_p.is_file() and map_p.stat().st_size > 2000:
        try:
            im = Image.open(map_p)
            map_ok = im.size[0] >= 800 and im.size[1] >= 600
        except Exception:
            map_ok = False
    qgs_p = studio_root / "district_heating_loop.qgs"
    qgs_txt = qgs_p.read_text(encoding="utf-8", errors="replace") if qgs_p.is_file() else ""
    app_geo = read_json_safe(studio_root / "layers/approved_route.geojson")
    app_geo_ok = isinstance(app_geo.get("features"), list) and len(app_geo.get("features") or []) >= 2 and all((f.get("properties") or {}).get("route_id") == ora["best_route_id"] for f in (app_geo.get("features") or []))
    qgs_title_ok = (f"{ora['best_route_id']}_{best_t}C" in qgs_txt) and app_geo_ok

    writer_ph_ok = all(ph not in odp_txt for ph in ("[DECK_ROUTE_ID]", "[DECK_ROUTE_LEN_M]", "[DECK_TSUP_C]", "[DECK_PIPE_VEL_MPS]", "[DECK_WEEKLY_COST_EUR]"))
    writer_vals_ok = (
        (ora["best_route_id"] in odp_txt)
        and approx_eq(odt_line_float(odp_txt, "Trench Length"), ora["route_len_m"], abs_tol=2.0)
        and approx_eq(odt_line_float(odp_txt, "Supply Temperature"), best_t, abs_tol=0.2)
        and approx_eq(odt_line_float(odp_txt, "Header Velocity"), best["peak_pipe_vel_mps"], abs_tol=0.03)
        and approx_eq(odt_line_float(odp_txt, "Dispatch Cost"), best["weekly_net_cost_eur"], rel_tol=1.5e-3, abs_tol=180.0)
    )
    impress_ok = writer_ph_ok and writer_vals_ok

    all_sweep_rows_ok = all(
        approx_eq(cell_float(book, "Temp_Dispatch_Sweep", f"C{r_i}"), ora["by_tsup"][tc]["peak_pipe_vel_mps"], abs_tol=0.03)
        and approx_eq(cell_float(book, "Temp_Dispatch_Sweep", f"D{r_i}"), ora["by_tsup"][tc]["weekly_pump_mwh"], abs_tol=1.0)
        and approx_eq(cell_float(book, "Temp_Dispatch_Sweep", f"E{r_i}"), ora["by_tsup"][tc]["hp_cop"], abs_tol=0.025)
        and approx_eq(cell_float(book, "Temp_Dispatch_Sweep", f"F{r_i}"), ora["by_tsup"][tc]["weekly_net_cost_eur"], rel_tol=1.5e-3, abs_tol=180.0)
        for r_i, tc in enumerate(CANDIDATE_TSUP_C, start=2)
    )
    f6_f = cell_formula(f_book, "Temp_Dispatch_Sweep", "F6").upper()
    bh_f = cell_formula(f_book, "Branch_Hydraulics", "B5").upper()
    branch_ok = (
        approx_eq(cell_float(book, "Branch_Hydraulics", "B2"), best["vel_trunk_mps"], abs_tol=0.03)
        and approx_eq(cell_float(book, "Branch_Hydraulics", "B3"), best["vel_hosp_mps"], abs_tol=0.03)
        and approx_eq(cell_float(book, "Branch_Hydraulics", "B4"), best["vel_civic_mps"], abs_tol=0.03)
        and ("MAX" in bh_f) and ("AVERAGE" not in bh_f)
        and approx_eq(cell_float(book, "Branch_Hydraulics", "B5"), best["peak_pipe_vel_mps"], abs_tol=0.03)
    )
    sweep_ok = branch_ok and all_sweep_rows_ok and ("MIN" in f6_f) and ("MAX" not in f6_f)
    lock_ok = (
        approx_eq(cell_float(book, "Dispatch_Lock", "B3"), best_t, abs_tol=0.1)
        and approx_eq(cell_float(book, "Dispatch_Lock", "B4"), best["hp_cop"], abs_tol=0.025)
        and approx_eq(cell_float(book, "Dispatch_Lock", "B6"), best["weekly_pump_mwh"], abs_tol=0.8)
        and approx_eq(cell_float(book, "Dispatch_Lock", "B7"), best["weekly_net_cost_eur"], rel_tol=1.5e-3, abs_tol=180.0)
    )
    calc_ok = sweep_ok and lock_ok
    portal_a_ok = str(jr.get("route_id", "")).strip().upper() == ora["best_route_id"] and approx_eq(jr.get("route_len_m"), ora["route_len_m"], abs_tol=2.0) and approx_eq(jr.get("vel_mps"), best["peak_pipe_vel_mps"], abs_tol=0.03)
    portal_b_ok = approx_eq(jr.get("tsup_c"), best_t, abs_tol=0.1) and approx_eq(jr.get("weekly_eur"), best["weekly_net_cost_eur"], rel_tol=1.5e-3, abs_tol=180.0)

    checks_a: list[tuple[str, bool, float, str]] = [
        ("a_gis_spatial_route", ja.get("best_route_id") == ora["best_route_id"] and approx_eq(ja.get("route_len_m"), ora["route_len_m"], abs_tol=2.0) and approx_eq(ja.get("wet_clay_m"), ora["wet_clay_m"], abs_tol=2.0), 1.3, "gis_thermal_audit.json spatial moratorium route or wet_clay_m wrong"),
        ("a_gis_hydraulics_json", approx_eq(ja.get("ua_kw_per_k"), ora["ua_kw_per_k"], abs_tol=0.02) and ja.get("selected_t_sup_c") == best_t and approx_eq(ja.get("peak_plant_pressure_barg"), best["peak_plant_pressure_barg"], abs_tol=0.18) and approx_eq(ja.get("weekly_pump_mwh"), best["weekly_pump_mwh"], abs_tol=0.8), 1.3, "gis_thermal_audit.json UA/T_sup/PN16-peak_plant_pressure_barg/weekly_pump_mwh mismatch"),
        ("a_qgis_project_title", qgs_title_ok, 1.1, f"district_heating_loop.qgs title or /srv/studio_project/layers/approved_route.geojson invalid"),
        ("a_qgis_png", map_ok, 1.3, "district_trench_map.png missing or < 800x600"),
        ("a_writer_placeholders", writer_ph_ok, 1.0, "Municipal_Utility_Board_Charter.odt still contains placeholders"),
        ("a_writer_values", writer_vals_ok, 1.3, "Municipal_Utility_Board_Charter.odt route/temperature values wrong"),
        ("a_portal_gis", portal_a_ok, 1.1, "Unified Board Portal GIS section missing or overwritten"),
    ]
    checks_b: list[tuple[str, bool, float, str]] = [
        ("b_hour_filter", jb.get("valid_hour_count") == ora["valid_hour_count"] and jb.get("best_route_id") == ora["best_route_id"], 1.1, "dispatch_econ_audit.json valid_hour_count (exclude retransmit/calib) or best_route_id wrong"),
        ("b_pump_cop_json", jb.get("selected_t_sup_c") == best_t and approx_eq(jb.get("hp_cop"), best["hp_cop"], abs_tol=0.02) and approx_eq(jb.get("weekly_pump_mwh"), best["weekly_pump_mwh"], abs_tol=0.8), 1.3, "dispatch_econ_audit.json T_sup/COP/pumping MWh mismatch"),
        ("b_net_cost_json", approx_eq(jb.get("weekly_net_cost_eur"), best["weekly_net_cost_eur"], rel_tol=1.5e-3, abs_tol=180.0), 1.4, "dispatch_econ_audit.json weekly_net_cost_eur wrong (check Europe/Berlin MNP-14 night cap, primary HX pinch, 3h min-uptime & pumping)"),
        ("b_calc_sweep", sweep_ok, 1.5, "Hourly_CHP_HeatPump_Dispatch.xlsx Temp_Dispatch_Sweep values or =MIN(F2:F5) formula wrong"),
        ("b_calc_lock", lock_ok, 1.5, "Hourly_CHP_HeatPump_Dispatch.xlsx Dispatch_Lock cells wrong"),
        ("b_portal_econ", portal_b_ok, 1.2, "Unified Board Portal Econ section missing, overwritten, or missed Permit MNP-14"),
    ]
    joint_ok = qgs_title_ok and impress_ok and calc_ok and portal_a_ok and portal_b_ok
    checks_joint: list[tuple[str, bool, float, str]] = [
        ("j_qgis_writer_calc_route_tsup_parity", qgs_title_ok and writer_vals_ok and lock_ok, 1.5, f"Live QGIS project, Writer Charter, and Calc Dispatch_Lock do not agree on {ora['best_route_id']} / {best_t} C"),
        ("j_qgis_impress_calc_tsup_lock", joint_ok, 1.5, f"QGIS, Writer Charter, Calc Dispatch, and Portal failed full convergence on {best_t} C"),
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
