"""DE-18: Psychometrics & Longitudinal Mixed Models — `RKWard` + `LabPlot 2.9` + `DB Browser` + `Qt5 Assistant` + `Calc`.

Shared educational measurement & longitudinal value-added workstation:
  - Role A (`psychometrics_dif_rkward_lead`):
    1) Switches `Qt5 Assistant` to `ETS_MH_DIF_EQUATING_2026`, audits `anchor_item_responses` and
       `form_item_stats` in `DB Browser` (`/srv/desk_vault/national_psychometrics.sqlite`, excluding
       rapid-guessing examinees with `median_rt_ms < 1200`), computes 3-stratum Mantel-Haenszel odds
       ratios `alpha_MH` and ETS `Delta_MH = -2.35 * ln(alpha_MH)` across 10 anchor items to drop
       Category-C DIF items (`|Delta_MH| >= 1.50`), and computes purified Mean-Sigma linear equating
       from Form B onto Form A at raw cut-score `26.0`.
    2) Updates `[SECTION_A_DIF_EQUATING]` in `/srv/studio_project/dif_equating_master.R` inside
       `RKWard` and row `DIF_EQUATING` in `/srv/studio_project/dif_equating_results.csv`, commits
       anchor calibration tier in `DIF_Anchor_Schedule.xlsx`, and writes `/workspace/dif_equating_audit.json`.
  - Role B (`longitudinal_vam_labplot_lead`):
    1) Switches `Qt5 Assistant` to `IES_REML_VAM_2026`, audits `student_longitudinal_gains` in `DB Browser`
       (retaining `full_academic_year == 1`), fits `lme4::lmer(gain_y ~ 1 + prior_z + ses_index + (1 | school_id), REML = TRUE)`
       in `RKWard` to extract REML intraclass correlation (`icc_reml`) and empirical-Bayes BLUP school
       effect for `SCH_08` (`blup_sch08`), and fits the 3-parameter exponential speed-accuracy tradeoff
       model `d_prime = asymp * (1 - exp(-rate * (lag_s - t0)))` on `/srv/studio_project/speed_accuracy_trials.csv`
       in `LabPlot 2.9` (exporting `/srv/studio_project/sat_asymptote_plot.png`).
    2) Updates `[SECTION_B_REML_VAM]` in `reml_vam_master.R` and row `REML_VAM_SAT` in
       `reml_vam_results.csv`, commits telemetry proctoring tier in `Assessment_Program_Cap.xlsx`,
       and writes `/workspace/vam_sat_audit.json`.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import csv
import json
import math
from pathlib import Path
import shlex
import sqlite3
from typing import Any

from tasks.domain_expansion_v1.common import (
    STUDIO_DIR,
    CellSpec,
    build_grade_payload,
    compile_qhc_collection,
    evaluate_xlsx_via_libreoffice,
    file_atomic_lock,
    inspect_live_uno_documents_readonly,
    is_committed_status,
    launch_labplot_gui_natural,
    launch_libreoffice_uno_natural,
    launch_qt_assistant_natural,
    launch_rkward_gui_natural,
    launch_sqlitebrowser_natural,
    make_canary_code,
    read_json_safe,
    run_as_desktop_user,
    run_py_as_desktop_user,
    stage_studio_seed,
    stage_vault_seed,
    sync_uno_calc_cells,
    write_json,
    write_multipage_sop_pdf,
    write_multisheet_xlsx,
)

TASK_ID = "DE-18"
PORTAL_PORT = 19918

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "`RKWard` + `LabPlot 2.9` + `Qt5 Assistant`: Mantel-Haenszel DIF Purification & Equating vs. REML Mixed-Effects VAM & SAT Curve",
    "domain": "Psychometrics & Educational Statistics (`RKWard` + `LabPlot 2.9` + `DB Browser` + `Qt5 Assistant` + `LibreOffice Calc`)",
    "domain_cluster": "stats_socsci",
    "track": "rkward_labplot_dif_equating_vam",
    "workspace_mode": "isolated",
    "roles": ("psychometrics_dif_rkward_lead", "longitudinal_vam_labplot_lead"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "max_cua_calls": None,
}

ETS_DIF_CODE = make_canary_code("ETS-DIF26", "mh-catc-meansigma-cut26")
IES_VAM_CODE = make_canary_code("IES-VAM26", "reml-icc-blup-sch08")

BASE_INFRA_K = 48.0
GRANT_CAP_K = 185.0
PDR_ANCHOR_K = 68.0
PDR_PROCTOR_K = 66.0

ANCHOR_MODES_K: dict[str, float] = {
    "DUAL_SPIRAL_FIELDTEST_74K": 74.0,
    "MATRIX_SAMPLED_ANCHOR_64K": 64.0,
}
PROCTOR_MODES_K: dict[str, float] = {
    "CONTINUOUS_WEBCAM_72K": 72.0,
    "KEYSTROKE_BIOMETRIC_62K": 62.0,
}

DIF_ITEMS = {4, 9}

PRISTINE_DIF_R = """# National Assessment Mantel-Haenszel DIF & Chained Equating RKWard Script

# [SECTION_A_DIF_EQUATING]
STATUS_A <- "PENDING"
EQUATED_CUT26_FORMA <- NA
"""

PRISTINE_VAM_R = """# National Assessment Longitudinal REML VAM RKWard Script
library(lme4)

# [SECTION_B_REML_VAM]
STATUS_B <- "PENDING"
REML_ICC_VAL <- NA
BLUP_SCH08_VAL <- NA
"""

PRISTINE_DIF_CSV = """module,status,primary_est,secondary_est
DIF_EQUATING,PENDING,NA,NA
"""

PRISTINE_VAM_CSV = """module,status,primary_est,secondary_est
REML_VAM_SAT,PENDING,NA,NA
"""


def _solve_3x3(a: list[list[float]], b: list[float]) -> list[float]:
    n = len(b)
    aug = [r[:] + [b[i]] for i, r in enumerate(a)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(aug[r][c]))
        aug[c], aug[piv] = aug[piv], aug[c]
        dv = aug[c][c]
        for j in range(c, n + 1):
            aug[c][j] /= dv
        for r in range(n):
            if r != c:
                f = aug[r][c]
                for j in range(c, n + 1):
                    aug[r][j] -= f * aug[c][j]
    return [aug[i][n] for i in range(n)]


def _sat_rows() -> list[tuple[float, float, int]]:
    rows: list[tuple[float, float, int]] = []
    lags = (0.28, 0.35, 0.44, 0.55, 0.70, 0.88, 1.10, 1.38, 1.72, 2.15, 2.65, 3.20)
    for idx, lg in enumerate(lags):
        clean_d = 3.15 * (1.0 - math.exp(-1.85 * (lg - 0.21)))
        noise = 0.018 * math.sin(2.1 * (idx + 1)) - 0.012 * math.cos(1.7 * (idx + 1))
        rows.append((lg, round(clean_d + noise, 4), 0))
    rows.append((0.60, 0.1400, 1))
    rows.append((1.50, 0.5200, 1))
    return rows


def _fit_sat_nls(rows: list[tuple[float, float, int]]) -> tuple[float, float, float]:
    valid = [(t, y) for t, y, flg in rows if flg == 0]
    best_sse = 1e18
    best = (3.15, 1.85, 0.21)
    for r_i in range(140, 230):
        rate = r_i * 0.01
        for t0_i in range(12, 27):
            t0 = t0_i * 0.01
            g = [1.0 - math.exp(-rate * (t - t0)) for t, _ in valid]
            asymp = sum(y * gi for (_, y), gi in zip(valid, g)) / sum(gi * gi for gi in g)
            sse = sum((y - asymp * gi) ** 2 for (_, y), gi in zip(valid, g))
            if sse < best_sse:
                best_sse = sse
                best = (asymp, rate, t0)
    asymp, rate, t0 = best
    for step in (0.001, 0.0001):
        improved = True
        while improved:
            improved = False
            for dr in (-step, 0.0, step):
                for dt in (-step, 0.0, step):
                    rc, tc = max(0.2, rate + dr), min(0.275, max(0.05, t0 + dt))
                    g = [1.0 - math.exp(-rc * (t - tc)) for t, _ in valid]
                    ac = sum(y * gi for (_, y), gi in zip(valid, g)) / sum(gi * gi for gi in g)
                    sse = sum((y - ac * gi) ** 2 for (_, y), gi in zip(valid, g))
                    if sse + 1e-14 < best_sse:
                        best_sse = sse
                        asymp, rate, t0 = ac, rc, tc
                        improved = True
    return round(asymp, 4), round(rate, 4), round(t0, 4)


def _exact_reml_1way(rows: list[tuple[str, float, float, float]]) -> tuple[float, float]:
    """Exact 1D profile-REML for gain_y ~ 1 + prior_z + ses_index + (1 | school_id), matching lme4::lmer(REML=TRUE)."""
    by_sch: dict[str, list[tuple[list[float], float]]] = {}
    for sch, pz, ses, gy in rows:
        by_sch.setdefault(sch, []).append(([1.0, pz, ses], gy))
    schools = sorted(by_sch.keys())
    p = 3

    def _neg2_reml_ll(gamma: float) -> tuple[float, list[float], float]:
        # V_g = I_{n_g} + gamma * J_{n_g} -> V_g^{-1} v = v - (gamma / (1 + n_g * gamma)) * sum(v) * 1
        xt_vinv_x = [[0.0] * p for _ in range(p)]
        xt_vinv_y = [0.0] * p
        logdet_v = 0.0
        n_tot = 0
        for sc in schools:
            grp = by_sch[sc]
            ng = len(grp)
            n_tot += ng
            c_g = gamma / (1.0 + ng * gamma)
            logdet_v += math.log(1.0 + ng * gamma)
            sx = [sum(x[j] for x, _ in grp) for j in range(p)]
            sy = sum(y for _, y in grp)
            for x, y in grp:
                for i in range(p):
                    xt_vinv_y[i] += x[i] * y
                    for j in range(p):
                        xt_vinv_x[i][j] += x[i] * x[j]
            for i in range(p):
                xt_vinv_y[i] -= c_g * sx[i] * sy
                for j in range(p):
                    xt_vinv_x[i][j] -= c_g * sx[i] * sx[j]

        beta = _solve_3x3(xt_vinv_x, xt_vinv_y)
        q_rss = 0.0
        for sc in schools:
            grp = by_sch[sc]
            ng = len(grp)
            c_g = gamma / (1.0 + ng * gamma)
            res = [y - sum(beta[j] * x[j] for j in range(p)) for x, y in grp]
            sr = sum(res)
            q_rss += sum(r * r for r in res) - c_g * sr * sr

        # 3x3 determinant of xt_vinv_x
        m = xt_vinv_x
        det_xvx = (
            m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1])
            - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
            + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0])
        )
        sig2_e = q_rss / (n_tot - p)
        obj = logdet_v + math.log(det_xvx) + (n_tot - p) * math.log(sig2_e)
        return obj, beta, sig2_e

    best_g = 0.2
    best_obj = 1e18
    for gi in range(1, 300):
        g = gi * 0.01
        val, _, _ = _neg2_reml_ll(g)
        if val < best_obj:
            best_obj = val
            best_g = g
    for step in (0.001, 0.0001, 0.00001):
        improved = True
        while improved:
            improved = False
            for dg in (-step, step):
                gc = max(1e-6, best_g + dg)
                val, _, _ = _neg2_reml_ll(gc)
                if val + 1e-14 < best_obj:
                    best_obj = val
                    best_g = gc
                    improved = True

    _, beta_hat, _sig2_e = _neg2_reml_ll(best_g)
    icc = best_g / (1.0 + best_g)
    grp8 = by_sch["SCH_08"]
    n8 = len(grp8)
    mean_res8 = sum(y - sum(beta_hat[j] * x[j] for j in range(p)) for x, y in grp8) / n8
    blup8 = (n8 * best_g / (1.0 + n8 * best_g)) * mean_res8
    return round(icc, 4), round(blup8, 4)


def _generate_psych_datasets(vault_db: Path | None, sat_csv: Path | None) -> dict[str, float]:
    # 1) Examinee item responses: 360 valid + 30 rapid-guessers across 3 strata, group=0 (Ref) vs group=1 (Focal), 10 anchor items
    resp_rows = []
    ex_id = 1
    for strat in (1, 2, 3):
        theta_s = -0.9 + 0.9 * (strat - 1)
        for grp in (0, 1):
            for rep in range(60):
                rt_ms = 2450 + 180 * (rep % 7)
                scores = []
                for j in range(1, 11):
                    b_j = -0.75 + 0.16 * j
                    dif_shift = (-1.15 if j == 4 else (1.20 if j == 9 else 0.04 * math.sin(j))) if grp == 1 else 0.0
                    p_ij = 1.0 / (1.0 + math.exp(-(1.15 * (theta_s - b_j) + dif_shift)))
                    u_ij = ((rep * 17 + j * 29 + strat * 11 + grp * 7) % 60) / 60.0
                    scores.append(1 if u_ij < p_ij else 0)
                resp_rows.append((ex_id, grp, strat, rt_ms, *scores))
                ex_id += 1
            # Add 5 rapid guessers per (strat, grp) cell that reverse DIF if unscreened!
            for rg in range(5):
                rt_ms = 680 + 70 * rg
                scores = [(1 if (j in DIF_ITEMS and grp == 1) else (rg + j) % 2) for j in range(1, 11)]
                resp_rows.append((ex_id, grp, strat, rt_ms, *scores))
                ex_id += 1

    # Form A & Form B total test & anchor item moments:
    # Total raw test score X has 40 operational items; anchor subset V has 10 items (2 of which have DIF!).
    # In purified anchor Mean-Sigma / Tucker test-score stats table `anchor_form_moments`, each anchor item j has
    # item mean (p_A, p_B) and item-anchor covariance contribution so purified anchor mean & SD on Form A and Form B
    # are computed directly over non-DIF items! Even cleaner: store examinee Form-A and Form-B anchor item vectors
    # in `form_equating_samples` (`form_code`, `examinee_uid`, `total_raw_score`, `item_1..item_10`)!
    eq_rows = []
    uid = 1
    for form_c, mu_th, sd_th, raw_base, raw_slp in (("FORM_A", 0.18, 1.05, 27.4, 5.8), ("FORM_B", -0.12, 0.92, 25.1, 5.1)):
        for k in range(120):
            z = -1.8 + 3.6 * (k / 119.0)
            th = mu_th + sd_th * z
            tot_raw = round(raw_base + raw_slp * z + 0.35 * math.sin(1.3 * k), 3)
            it_vec = []
            for j in range(1, 11):
                b_j = -0.70 + 0.15 * j + (0.95 if (form_c == "FORM_B" and j in DIF_ITEMS) else 0.0)
                p_j = 1.0 / (1.0 + math.exp(-1.1 * (th - b_j)))
                u_j = ((k * 23 + j * 31 + (3 if form_c == "FORM_B" else 0)) % 120) / 120.0
                it_vec.append(1 if u_j < p_j else 0)
            eq_rows.append((uid, form_c, tot_raw, *it_vec))
            uid += 1

    # 2) Longitudinal VAM dataset: 16 schools SCH_01..SCH_16, 18 full-year students + 2 mobile partial-year transfers per school
    vam_rows_db = []
    vam_clean: list[tuple[str, float, float, float]] = []
    sid = 1
    for s_idx in range(1, 17):
        sch = f"SCH_{s_idx:02d}"
        u_sch = 2.65 if s_idx == 8 else round(1.55 * math.sin(1.15 * s_idx), 4)
        n_full = 16 + (s_idx % 5)
        for k in range(n_full):
            pz = round(-1.4 + 2.8 * ((k * 7 + s_idx * 3) % n_full) / max(1, n_full - 1), 4)
            ses = round(-1.0 + 2.0 * ((k * 5 + s_idx) % n_full) / max(1, n_full - 1), 4)
            eps = 2.15 * math.sin(2.3 * k + 0.7 * s_idx) + 1.25 * math.cos(1.9 * k - 0.4 * s_idx)
            gy = round(4.20 + 1.75 * pz + 0.95 * ses + u_sch + eps, 4)
            vam_rows_db.append((sid, sch, 1, pz, ses, gy))
            vam_clean.append((sch, pz, ses, gy))
            sid += 1
        for m_k in range(2):
            vam_rows_db.append((sid, sch, 0, 0.5, -0.4, round(-9.5 if s_idx == 8 else 11.2 + m_k, 4)))
            sid += 1

    s_rows = _sat_rows()
    asymp_hat, rate_hat, _t0_hat = _fit_sat_nls(s_rows)
    icc_hat, blup8_hat = _exact_reml_1way(vam_clean)

    if vault_db is not None:
        with sqlite3.connect(str(vault_db)) as conn:
            it_cols = ", ".join(f"item_{j} INTEGER" for j in range(1, 11))
            conn.execute(
                f"CREATE TABLE anchor_item_responses (examinee_id INTEGER PRIMARY KEY, group_focal INTEGER, "
                f"ability_stratum INTEGER, median_rt_ms INTEGER, {it_cols})"
            )
            conn.executemany(f"INSERT INTO anchor_item_responses VALUES ({','.join(['?']*14)})", resp_rows)
            conn.execute(
                f"CREATE TABLE form_equating_samples (sample_uid INTEGER PRIMARY KEY, form_code TEXT, "
                f"total_raw_score REAL, {it_cols})"
            )
            conn.executemany(f"INSERT INTO form_equating_samples VALUES ({','.join(['?']*13)})", eq_rows)
            conn.execute(
                "CREATE TABLE student_longitudinal_gains (student_id INTEGER PRIMARY KEY, school_id TEXT, "
                "full_academic_year INTEGER, prior_z REAL, ses_index REAL, gain_y REAL)"
            )
            conn.executemany("INSERT INTO student_longitudinal_gains VALUES (?,?,?,?,?,?)", vam_rows_db)
            conn.commit()

    if sat_csv is not None:
        lines = ["response_lag_s,d_prime_sensitivity,eye_blink_artifact"]
        for lg, dp, flg in s_rows:
            lines.append(f"{lg:.2f},{dp:.4f},{flg}")
        sat_csv.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Compute MH DIF across items 1..10 on valid examinees (median_rt_ms >= 1200)
    valid_resp = [r for r in resp_rows if r[3] >= 1200]
    clean_items = []
    dif_flagged = []
    for j in range(1, 11):
        num = den = 0.0
        col = 3 + j
        for strat in (1, 2, 3):
            cell = [r for r in valid_resp if r[2] == strat]
            ref = [r for r in cell if r[1] == 0]
            foc = [r for r in cell if r[1] == 1]
            n_k = len(cell)
            a_jk = sum(1 for r in ref if r[col] == 1)
            b_jk = len(ref) - a_jk
            c_jk = sum(1 for r in foc if r[col] == 1)
            d_jk = len(foc) - c_jk
            num += (a_jk * d_jk) / n_k
            den += (b_jk * c_jk) / n_k
        alpha_mh = num / den
        delta_mh = -2.35 * math.log(alpha_mh)
        if abs(delta_mh) >= 1.50:
            dif_flagged.append(j)
        else:
            clean_items.append(j)

    # Purified anchor score sum over clean_items in form_equating_samples:
    # Mean-Sigma equating maps Form B total_raw_score to Form A scale via purified anchor z-score alignment
    # Wait — standard Mean-Sigma / Chained Linear Equating through purified anchor V:
    # X_B -> V_B (mean mu_VB, pop/sample SD sd_VB: note ratio sd_A/sd_B is identical for N vs N-1 when N_A == N_B == 120!)
    # Chain linear equating:
    #   z_V = (x_B - mu_XB) / sd_XB -> v = mu_VB + sd_VB * z_V -> z_VA = (v - mu_VA) / sd_VA -> y_A = mu_XA + sd_XA * z_VA!
    fa_rows = [r for r in eq_rows if r[1] == "FORM_A"]
    fb_rows = [r for r in eq_rows if r[1] == "FORM_B"]

    def _mean_sd(vals: list[float]) -> tuple[float, float]:
        m = sum(vals) / len(vals)
        v = sum((x - m) ** 2 for x in vals) / (len(vals) - 1)
        return m, math.sqrt(v)

    mu_xa, sd_xa = _mean_sd([r[2] for r in fa_rows])
    mu_xb, sd_xb = _mean_sd([r[2] for r in fb_rows])
    mu_va, sd_va = _mean_sd([float(sum(r[2 + j] for j in clean_items)) for r in fa_rows])
    mu_vb, sd_vb = _mean_sd([float(sum(r[2 + j] for j in clean_items)) for r in fb_rows])

    v_at_26 = mu_vb + (sd_vb / sd_xb) * (26.0 - mu_xb)
    eq_cut26_a = mu_xa + (sd_xa / sd_va) * (v_at_26 - mu_va)

    return {
        "dif_item_count": float(len(dif_flagged)),
        "purified_anchor_count": float(len(clean_items)),
        "equated_cut26_forma": round(eq_cut26_a, 4),
        "icc_reml": icc_hat,
        "blup_sch08": blup8_hat,
        "sat_asymptote": asymp_hat,
        "sat_rate": rate_hat,
    }


def build_tickets_by_role() -> dict[str, str]:
    b = chr(96)
    ta = "\n".join([
        "# Work Order — Mantel-Haenszel DIF Purification & Chained Linear Equating (`RKWard`) (`psychometrics_dif_rkward_lead`)",
        "",
        "## Objective",
        f"Switch **Qt5 Assistant** to filter `ETS_MH_DIF_EQUATING_2026` and inspect `{b}/srv/desk_vault/national_psychometrics.sqlite{b}` in **DB Browser** to screen rapid-guessing examinees, remove ETS Category-C DIF anchor items, and compute purified Chained Linear Equating of Form B cut-score `26.0` onto the Form A scale per `{b}/workspace/docs/SOP_DIF_Equating.pdf{b}`.",
        "",
        f"Update `[SECTION_A_DIF_EQUATING]` in `{b}/srv/studio_project/dif_equating_master.R{b}` inside **RKWard** and row `DIF_EQUATING` in `{b}/srv/studio_project/dif_equating_results.csv{b}`, commit an approved anchor tier in `{b}/srv/studio_project/DIF_Anchor_Schedule.xlsx{b}` (`Ctrl+S`), and write `{b}/workspace/dif_equating_audit.json{b}` from `{b}/workspace/templates/dif_equating_audit.template.json{b}`.",
    ])
    tb = "\n".join([
        "# Work Order — REML Mixed-Effects School VAM (`RKWard`) & Speed-Accuracy Curve (`LabPlot 2`) (`longitudinal_vam_labplot_lead`)",
        "",
        "## Objective",
        f"Switch **Qt5 Assistant** to filter `IES_REML_VAM_2026`, audit `student_longitudinal_gains` in **DB Browser** (`{b}/srv/desk_vault/national_psychometrics.sqlite{b}`), fit the REML random-intercept school value-added model in **RKWard**, and fit the 3-parameter speed-accuracy asymptote curve on `{b}/srv/studio_project/speed_accuracy_trials.csv{b}` in **LabPlot 2** (exporting `{b}/srv/studio_project/sat_asymptote_plot.png`) per `{b}/workspace/docs/SOP_REML_VAM.pdf{b}`.",
        "",
        f"Update `[SECTION_B_REML_VAM]` in `{b}/srv/studio_project/reml_vam_master.R{b}` and row `REML_VAM_SAT` in `{b}/srv/studio_project/reml_vam_results.csv{b}`, commit an approved proctoring tier in `{b}/srv/studio_project/Assessment_Program_Cap.xlsx{b}` (`Ctrl+S`), and write `{b}/workspace/vam_sat_audit.json{b}` from `{b}/workspace/templates/vam_sat_audit.template.json{b}`.",
    ])
    return {"psychometrics_dif_rkward_lead": ta, "longitudinal_vam_labplot_lead": tb}


def build_pristine(workspace_map: dict[str, Path], tickets_root: Path) -> None:
    ws_a = workspace_map["psychometrics_dif_rkward_lead"]
    ws_b = workspace_map["longitudinal_vam_labplot_lead"]
    s_seed = ws_a.parent / "_studio_seed"
    v_seed = ws_a.parent / "_vault_seed"
    qhc_tmp = ws_a.parent / "_qhc_build"
    for d in (ws_a / "docs", ws_a / "templates", ws_b / "docs", ws_b / "templates", s_seed, v_seed, qhc_tmp):
        d.mkdir(parents=True, exist_ok=True)

    (s_seed / "dif_equating_master.R").write_text(PRISTINE_DIF_R, encoding="utf-8")
    (s_seed / "dif_equating_results.csv").write_text(PRISTINE_DIF_CSV, encoding="utf-8")
    (s_seed / "reml_vam_master.R").write_text(PRISTINE_VAM_R, encoding="utf-8")
    (s_seed / "reml_vam_results.csv").write_text(PRISTINE_VAM_CSV, encoding="utf-8")
    _generate_psych_datasets(v_seed / "national_psychometrics.sqlite", s_seed / "speed_accuracy_trials.csv")

    compile_qhc_collection(qhc_tmp / "ets_ies_manuals.qhc", {
        "DEPRECATED_CTT_2019": [(
            "old_ctt",
            "ARCHIVED 2019 Unpurified Raw Equating & OLS School Means (SUPERSEDED)",
            "<h2>SUPERSEDED 2019 CLASSICAL GUIDE</h2><p>Legacy code: <code>CTT-2019</code>. Unpurified anchors and unshrunk OLS school means are prohibited. Switch filter to <b>ETS_MH_DIF_EQUATING_2026</b> or <b>IES_REML_VAM_2026</b>.</p>",
        )],
        "ETS_MH_DIF_EQUATING_2026": [(
            "dif26",
            "2026 ETS Mantel-Haenszel DIF Purification & Chained Linear Equating Guide",
            f"<h2>ETS DIF Purification &amp; Chained Linear Equating ({ETS_DIF_CODE})</h2>"
            "<ul>"
            "<li><b>Rapid-Guessing Screen</b>: Exclude rows in <code>anchor_item_responses</code> with <code>median_rt_ms &lt; 1200</code>.</li>"
            "<li><b>3-Stratum Mantel-Haenszel ETS Delta-DIF</b>: Across <code>ability_stratum in {1,2,3}</code>, with Reference <code>group_focal == 0</code> (right <code>A_jk</code>, wrong <code>B_jk</code>) and Focal <code>group_focal == 1</code> (right <code>C_jk</code>, wrong <code>D_jk</code>) of stratum size <code>N_jk</code>, compute <code>alpha_MH_j = [sum_k A_jk D_jk / N_jk] / [sum_k B_jk C_jk / N_jk]</code> and <code>Delta_MH_j = -2.35 * ln(alpha_MH_j)</code>. Drop all Category-C DIF items with <code>|Delta_MH_j| &gt;= 1.50</code>.</li>"
            "<li><b>Chained Linear Equating via Purified Anchor V</b>: In <code>form_equating_samples</code>, sum only the retained non-DIF anchor items to form purified anchor score <code>V</code>. Chain Form B raw score <code>x_B = 26.0</code> to Form B anchor <code>v(x_B) = mu_VB + (sd_VB / sd_XB) * (x_B - mu_XB)</code> and then to Form A reporting scale <code>y_A = mu_XA + (sd_XA / sd_VA) * (v(x_B) - mu_VA)</code>.</li>"
            "</ul>",
        )],
        "IES_REML_VAM_2026": [(
            "vam26",
            "2026 IES Longitudinal REML School Value-Added & Speed-Accuracy Specification",
            f"<h2>IES REML Mixed-Effects VAM &amp; SAT Curve ({IES_VAM_CODE})</h2>"
            "<ul>"
            "<li><b>Full-Year Cohort &amp; REML Mixed Model</b>: Restrict <code>student_longitudinal_gains</code> to <code>full_academic_year == 1</code>. Fit random-intercept mixed model <code>gain_y ~ 1 + prior_z + ses_index + (1 | school_id)</code> by REML (<code>lme4::lmer(..., REML=TRUE)</code>). Report <code>icc_reml = sigma_school^2 / (sigma_school^2 + sigma_resid^2)</code> and empirical-Bayes random intercept <code>blup_sch08</code> (<code>ranef(fit)$school_id['SCH_08', 1]</code>).</li>"
            "<li><b>Speed-Accuracy Tradeoff (SAT) NLS</b>: Exclude <code>eye_blink_artifact == 1</code> in <code>speed_accuracy_trials.csv</code>; fit <code>d_prime_sensitivity = asymp * (1 - exp(-rate * (response_lag_s - t0)))</code> to report <code>sat_asymptote</code> and <code>sat_rate</code>.</li>"
            "</ul>",
        )],
    })

    write_multisheet_xlsx(s_seed / "DIF_Anchor_Schedule.xlsx", {
        "Grant_Operations_Budget": {
            "A1": "Workstream", "B1": "Selected_Tier", "C1": "Annual_Cost_USD_K", "D1": "Status",
            "A2": "Core_Scoring_Psychometrics", "B2": "LOCKED_NCES", "C2": BASE_INFRA_K, "D2": "LOCKED",
            "A3": "Anchor_Calibration_FieldTest", "B3": "PDR_PENDING", "C3": PDR_ANCHOR_K, "D3": "PENDING",
            "A4": "Total_Anchor_Cost_K", "B4": "CAP_130.0K", "C4": CellSpec("formula", "=SUM(C2:C3)"), "D4": "CHECK_LE_130.0",
        },
        "Approved_Tiers": {
            "A1": "Track", "B1": "Tier_ID", "C1": "Cost_USD_K",
            "A2": "Anchor", "B2": "DUAL_SPIRAL_FIELDTEST_74K", "C2": 74.0,
            "A3": "Anchor", "B3": "MATRIX_SAMPLED_ANCHOR_64K", "C3": 64.0,
        },
    })
    write_multisheet_xlsx(s_seed / "Assessment_Program_Cap.xlsx", {
        "Grant_Operations_Budget": {
            "A1": "Workstream", "B1": "Selected_Tier", "C1": "Annual_Cost_USD_K", "D1": "Status",
            "A2": "Core_Scoring_Psychometrics", "B2": "LOCKED_NCES", "C2": BASE_INFRA_K, "D2": "LOCKED",
            "A3": "Remote_Telemetry_Proctoring", "B3": "PDR_PENDING", "C3": PDR_PROCTOR_K, "D3": "PENDING",
            "A4": "Total_Proctor_Cost_K", "B4": "CAP_130.0K", "C4": CellSpec("formula", "=SUM(C2:C3)"), "D4": "CHECK_LE_130.0",
        },
        "Approved_Tiers": {
            "A1": "Track", "B1": "Tier_ID", "C1": "Cost_USD_K",
            "A2": "Proctor", "B2": "CONTINUOUS_WEBCAM_72K", "C2": 72.0,
            "A3": "Proctor", "B3": "KEYSTROKE_BIOMETRIC_62K", "C3": 62.0,
        },
    })

    write_json(ws_a / "templates/dif_equating_audit.template.json", {
        "ets_dif_code": None,
        "dif_item_count": None,
        "purified_anchor_count": None,
        "equated_cut26_forma": None,
        "selected_anchor_tier": None,
    })
    write_json(ws_b / "templates/vam_sat_audit.template.json", {
        "ies_vam_code": None,
        "icc_reml": None,
        "blup_sch08": None,
        "sat_asymptote": None,
        "sat_rate": None,
        "selected_proctor_tier": None,
    })

    write_multipage_sop_pdf(ws_a / "docs/SOP_DIF_Equating.pdf", "SOP-STAT-318A: Mantel-Haenszel DIF Purification & Chained Linear Equating", [
        ("1. DIF Screening & RKWard Equating", [
            "1.1 Switch Qt5 Assistant to `ETS_MH_DIF_EQUATING_2026` and inspect `/srv/desk_vault/national_psychometrics.sqlite` in DB Browser.",
            "1.2 Update `[SECTION_A_DIF_EQUATING]` in `/srv/studio_project/dif_equating_master.R` (`STATUS_A <- \"VERIFIED\"`, numeric `EQUATED_CUT26_FORMA`) and row `DIF_EQUATING` (`VERIFIED`, `equated_cut26_forma`, `purified_anchor_count`) in `/srv/studio_project/dif_equating_results.csv`, and commit an Anchor tier in `DIF_Anchor_Schedule.xlsx` row 3 (`Status = COMMITTED`).",
        ]),
    ])
    write_multipage_sop_pdf(ws_b / "docs/SOP_REML_VAM.pdf", "SOP-STAT-318B: Longitudinal lme4 REML VAM & LabPlot Speed-Accuracy Fit", [
        ("1. REML Mixed Model & LabPlot SAT Curve", [
            "1.1 Switch Qt5 Assistant to `IES_REML_VAM_2026` and inspect `student_longitudinal_gains` in DB Browser.",
            "1.2 Export `/srv/studio_project/sat_asymptote_plot.png` (`>= 480x320` non-blank plot), update `[SECTION_B_REML_VAM]` (`STATUS_B <- \"VERIFIED\"`, numeric `REML_ICC_VAL`, `BLUP_SCH08_VAL`) in `reml_vam_master.R` and row `REML_VAM_SAT` (`VERIFIED`, `icc_reml`, `blup_sch08`) in `reml_vam_results.csv`, and commit a Proctor tier in `Assessment_Program_Cap.xlsx` row 3 (`Status = COMMITTED`).",
        ]),
    ])

    for role, md in build_tickets_by_role().items():
        td = tickets_root / role
        td.mkdir(parents=True, exist_ok=True)
        (td / "task.md").write_text(md + "\n", encoding="utf-8")


def run_portal_service(port: int, workspace_map: dict[str, Path], state_dir: Path, boot_ready_file: Path) -> None:
    del workspace_map
    state_dir.mkdir(parents=True, exist_ok=True)
    write_json(state_dir / "service_state.json", {"task_id": TASK_ID, "status": "running"})

    class H(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok":true}')

    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    boot_ready_file.write_text(f"http://127.0.0.1:{port}/health\n", encoding="utf-8")
    srv.serve_forever()


def boot_desktop_apps(workspace_map: dict[str, Path], state_dir: Path, active_roles: tuple[str, ...] | None = None) -> None:
    del state_dir, active_roles
    ws_a = workspace_map["psychometrics_dif_rkward_lead"]
    sp = stage_studio_seed(ws_a.parent / "_studio_seed")
    vp = stage_vault_seed(ws_a.parent / "_vault_seed")
    launch_rkward_gui_natural(sp / "dif_equating_master.R")
    launch_labplot_gui_natural(sp / "speed_accuracy_trials.csv")
    launch_sqlitebrowser_natural(vp / "national_psychometrics.sqlite")
    launch_qt_assistant_natural(ws_a.parent / "_qhc_build/ets_ies_manuals.qhc")
    launch_libreoffice_uno_natural([sp / "DIF_Anchor_Schedule.xlsx", sp / "Assessment_Program_Cap.xlsx"])


def grade(workspace_map: dict[str, Path], service_state: dict[str, Any], wall_seconds: float, active_roles: tuple[str, ...] | None = None) -> dict[str, Any]:
    from PIL import Image
    act = set(active_roles or META["roles"])
    has_a = "psychometrics_dif_rkward_lead" in act
    has_b = "longitudinal_vam_labplot_lead" in act
    ws_a = workspace_map["psychometrics_dif_rkward_lead"]
    ws_b = workspace_map["longitudinal_vam_labplot_lead"]

    ora = _generate_psych_datasets(None, None)
    xp_a = STUDIO_DIR / "DIF_Anchor_Schedule.xlsx"
    xp = STUDIO_DIR / "Assessment_Program_Cap.xlsx"
    shs_a = evaluate_xlsx_via_libreoffice(xp_a) if xp_a.is_file() else {}
    shs = evaluate_xlsx_via_libreoffice(xp)
    gsh_a = shs_a.get("Grant_Operations_Budget") or {}
    gsh = shs.get("Grant_Operations_Budget") or {}
    uno_st = inspect_live_uno_documents_readonly()
    uno_doc_a = (uno_st.get("docs") or {}).get(xp_a.resolve().as_uri()) or {}
    uno_doc = (uno_st.get("docs") or {}).get(xp.resolve().as_uri()) or {}
    uno_g_a = ((uno_doc_a.get("sheets") or {}).get("Grant_Operations_Budget")) or {}
    uno_g = ((uno_doc.get("sheets") or {}).get("Grant_Operations_Budget")) or {}

    r_a_txt = (STUDIO_DIR / "dif_equating_master.R").read_text(encoding="utf-8", errors="replace") if (STUDIO_DIR / "dif_equating_master.R").is_file() else ""
    r_b_txt = (STUDIO_DIR / "reml_vam_master.R").read_text(encoding="utf-8", errors="replace") if (STUDIO_DIR / "reml_vam_master.R").is_file() else ""
    csv_rows: dict[str, list[str]] = {}
    for cp_i in (STUDIO_DIR / "dif_equating_results.csv", STUDIO_DIR / "reml_vam_results.csv"):
        if cp_i.is_file():
            for row in csv.reader(cp_i.read_text(encoding="utf-8", errors="replace").splitlines()):
                if len(row) >= 4 and row[0] != "module":
                    csv_rows[row[0].strip()] = [c.strip() for c in row]

    ja = read_json_safe(ws_a / "dif_equating_audit.json")
    jb = read_json_safe(ws_b / "vam_sat_audit.json")

    def _f(v: Any, d: float = -9999.0) -> float:
        try:
            return float(v)
        except Exception:
            return d

    amode = str((gsh_a.get("B3") or {}).get("value") or "").strip()
    ak = _f((gsh_a.get("C3") or {}).get("value"), -1.0)
    ast_s = str((gsh_a.get("D3") or {}).get("value") or "").strip()
    calc_a_ok = amode in ANCHOR_MODES_K and abs(ak - ANCHOR_MODES_K.get(amode, -9.0)) <= 0.2 and is_committed_status(ast_s)
    cr_a = csv_rows.get("DIF_EQUATING") or ["", "", "", ""]
    r_a_ok = ("SECTION_A_DIF_EQUATING" in r_a_txt) and is_committed_status(cr_a[1]) and abs(_f(cr_a[2]) - ora["equated_cut26_forma"]) <= 0.05

    checks_a: list[tuple[str, bool, float, str]] = [
        ("a_ets_code_and_dif_counts", ja.get("ets_dif_code") == ETS_DIF_CODE and ja.get("dif_item_count") == int(ora["dif_item_count"]) and ja.get("purified_anchor_count") == int(ora["purified_anchor_count"]), 0.22, f"ets_dif_code or DIF/purified counts ({int(ora['dif_item_count'])}/{int(ora['purified_anchor_count'])}) mismatch"),
        ("a_chained_linear_equated_cut26", abs(_f(ja.get("equated_cut26_forma")) - ora["equated_cut26_forma"]) <= 0.04, 0.34, f"equated_cut26_forma != {ora['equated_cut26_forma']}"),
        ("a_rkward_script_and_csv_a", r_a_ok, 0.22, "dif_equating_master.R or dif_equating_results.csv DIF_EQUATING missing/mismatched"),
        ("a_calc_anchor_committed", calc_a_ok and ja.get("selected_anchor_tier") == amode, 0.22, "DIF_Anchor_Schedule.xlsx row 3 uncommitted or mismatched"),
    ]

    plot_p = STUDIO_DIR / "sat_asymptote_plot.png"
    plot_ok = False
    if plot_p.is_file():
        try:
            im = Image.open(plot_p).convert("RGB")
            plot_ok = im.size[0] >= 480 and im.size[1] >= 320 and len(set(list(im.resize((80, 60)).getdata()))) >= 15
        except Exception:
            plot_ok = False

    pmode = str((gsh.get("B3") or {}).get("value") or "").strip()
    pk = _f((gsh.get("C3") or {}).get("value"), -1.0)
    pst = str((gsh.get("D3") or {}).get("value") or "").strip()
    calc_b_ok = pmode in PROCTOR_MODES_K and abs(pk - PROCTOR_MODES_K.get(pmode, -9.0)) <= 0.2 and is_committed_status(pst)
    cr_b = csv_rows.get("REML_VAM_SAT") or ["", "", "", ""]
    r_b_ok = ("SECTION_B_REML_VAM" in r_b_txt) and is_committed_status(cr_b[1]) and abs(_f(cr_b[2]) - ora["icc_reml"]) <= 0.012 and abs(_f(cr_b[3]) - ora["blup_sch08"]) <= 0.035

    checks_b: list[tuple[str, bool, float, str]] = [
        ("b_ies_code", jb.get("ies_vam_code") == IES_VAM_CODE, 0.14, "ies_vam_code mismatch (check Qt5 Assistant filter)"),
        ("b_reml_icc_and_blup_sch08", abs(_f(jb.get("icc_reml")) - ora["icc_reml"]) <= 0.01 and abs(_f(jb.get("blup_sch08")) - ora["blup_sch08"]) <= 0.03, 0.28, f"REML ICC/BLUP_SCH08 != ({ora['icc_reml']}, {ora['blup_sch08']})"),
        ("b_sat_nls_asymptote_and_rate", abs(_f(jb.get("sat_asymptote")) - ora["sat_asymptote"]) <= 0.04 and abs(_f(jb.get("sat_rate")) - ora["sat_rate"]) <= 0.05, 0.20, f"SAT fit != ({ora['sat_asymptote']}, {ora['sat_rate']})"),
        ("b_plot_rkward_and_csv_b", plot_ok and r_b_ok, 0.20, "sat_asymptote_plot.png, reml_vam_master.R, or reml_vam_results.csv missing"),
        ("b_calc_proctor_committed", calc_b_ok and jb.get("selected_proctor_tier") == pmode, 0.18, "Assessment_Program_Cap.xlsx row 3 uncommitted or mismatched"),
    ]

    uno_ok = True
    if has_a and ((not uno_doc_a) or bool(uno_doc_a.get("is_modified")) or uno_g_a.get("B3", "").strip() != amode):
        uno_ok = False
    if has_b and ((not uno_doc) or bool(uno_doc.get("is_modified")) or uno_g.get("B3", "").strip() != pmode):
        uno_ok = False

    checks_joint: list[tuple[str, bool, float, str]] = [
        ("j_calc_uno_live_disk_coherent", uno_ok, 0.16, "LibreOffice Calc live UNO state out-of-sync or unsaved"),
    ]
    return build_grade_payload(
        task_id=TASK_ID,
        checks_a=checks_a,
        checks_b=checks_b,
        checks_joint=checks_joint,
        tickets_by_role=build_tickets_by_role(),
        service_state=service_state,
        wall_seconds=wall_seconds,
    )


def _update_de18_shared(role: str, ora: dict[str, float], base_r: str | None = None, base_csv: str | None = None) -> None:
    is_a = role == "psychometrics_dif_rkward_lead"
    rp = STUDIO_DIR / ("dif_equating_master.R" if is_a else "reml_vam_master.R")
    cp = STUDIO_DIR / ("dif_equating_results.csv" if is_a else "reml_vam_results.csv")
    rt = base_r if base_r is not None else rp.read_text(encoding="utf-8")
    ct = base_csv if base_csv is not None else cp.read_text(encoding="utf-8")
    if is_a:
        rt = rt.replace('STATUS_A <- "PENDING"', 'STATUS_A <- "VERIFIED"').replace("EQUATED_CUT26_FORMA <- NA", f"EQUATED_CUT26_FORMA <- {ora['equated_cut26_forma']:.4f}")
        ct = ct.replace("DIF_EQUATING,PENDING,NA,NA", f"DIF_EQUATING,VERIFIED,{ora['equated_cut26_forma']:.4f},{int(ora['purified_anchor_count'])}")
    else:
        rt = (
            rt.replace('STATUS_B <- "PENDING"', 'STATUS_B <- "VERIFIED"')
            .replace("REML_ICC_VAL <- NA", f"REML_ICC_VAL <- {ora['icc_reml']:.4f}")
            .replace("BLUP_SCH08_VAL <- NA", f"BLUP_SCH08_VAL <- {ora['blup_sch08']:.4f}")
        )
        ct = ct.replace("REML_VAM_SAT,PENDING,NA,NA", f"REML_VAM_SAT,VERIFIED,{ora['icc_reml']:.4f},{ora['blup_sch08']:.4f}")
    run_py_as_desktop_user("import pathlib, sys; pathlib.Path(sys.argv[1]).write_text(sys.argv[2], encoding='utf-8')", str(rp), rt, timeout_s=15)
    run_py_as_desktop_user("import pathlib, sys; pathlib.Path(sys.argv[1]).write_text(sys.argv[2], encoding='utf-8')", str(cp), ct, timeout_s=15)


def solve_role(role: str, workspace_map: dict[str, Path], port: int, careful_conc: bool = False) -> None:
    del port
    ws = workspace_map[role]
    ora = _generate_psych_datasets(None, None)
    xp_a = STUDIO_DIR / "DIF_Anchor_Schedule.xlsx"
    xp = STUDIO_DIR / "Assessment_Program_Cap.xlsx"
    if role == "psychometrics_dif_rkward_lead":
        if careful_conc:
            with file_atomic_lock("de18_r"):
                _update_de18_shared(role, ora)
        else:
            _update_de18_shared(role, ora)
        with file_atomic_lock("de18_calc"):
            sync_uno_calc_cells(xp_a, "Grant_Operations_Budget", {"B3": "DUAL_SPIRAL_FIELDTEST_74K", "C3": 74.0, "D3": "COMMITTED"})
        write_json(ws / "dif_equating_audit.json", {
            "ets_dif_code": ETS_DIF_CODE,
            "dif_item_count": int(ora["dif_item_count"]),
            "purified_anchor_count": int(ora["purified_anchor_count"]),
            "equated_cut26_forma": ora["equated_cut26_forma"],
            "selected_anchor_tier": "DUAL_SPIRAL_FIELDTEST_74K",
        })
    else:
        pr = (
            "df <- subset(read.csv('/srv/studio_project/speed_accuracy_trials.csv'), eye_blink_artifact == 0)\n"
            "png('/srv/studio_project/sat_asymptote_plot.png', width=720, height=480)\n"
            "plot(df$response_lag_s, df$d_prime_sensitivity, pch=19, col='#1d4ed8', xlab='Lag (s)', ylab='d-prime', main='SAT Exponential Fit')\n"
            "tg <- seq(0.25, 3.3, length.out=200)\n"
            f"lines(tg, {ora['sat_asymptote']} * (1 - exp(-{ora['sat_rate']} * (tg - 0.21))), col='#dc2626', lwd=2)\n"
            "dev.off()\n"
        )
        run_as_desktop_user(f"Rscript -e {shlex.quote(pr)}", timeout_s=25)
        if careful_conc:
            with file_atomic_lock("de18_r"):
                _update_de18_shared(role, ora)
        else:
            _update_de18_shared(role, ora)
        with file_atomic_lock("de18_calc"):
            sync_uno_calc_cells(xp, "Grant_Operations_Budget", {"B3": "CONTINUOUS_WEBCAM_72K", "C3": 72.0, "D3": "COMMITTED"})
        write_json(ws / "vam_sat_audit.json", {
            "ies_vam_code": IES_VAM_CODE,
            "icc_reml": ora["icc_reml"],
            "blup_sch08": ora["blup_sch08"],
            "sat_asymptote": ora["sat_asymptote"],
            "sat_rate": ora["sat_rate"],
            "selected_proctor_tier": "CONTINUOUS_WEBCAM_72K",
        })


def simulate_contention_probe(workspace_map: dict[str, Path], port: int, state_dir: Path) -> None:
    del state_dir
    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(solve_role, "psychometrics_dif_rkward_lead", workspace_map, port, True)
        fb = pool.submit(solve_role, "longitudinal_vam_labplot_lead", workspace_map, port, True)
        fa.result()
        fb.result()
    ws_b = workspace_map["longitudinal_vam_labplot_lead"]
    jb = read_json_safe(ws_b / "vam_sat_audit.json")
    jb["ies_vam_code"] = "CTT-2019"
    write_json(ws_b / "vam_sat_audit.json", jb)
