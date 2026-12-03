"""NF3-12: Global X11 `setxkbmap de/us` QWERTZ Contention + Live LibreOffice Writer/Calc Zurich ISDA CSA & SARON/SOFR XCCY Basis Swap."""
from __future__ import annotations

from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import math
from pathlib import Path
import secrets
import sqlite3
from typing import Any
from urllib.parse import parse_qs, urlparse

from tasks.novel_frontier_v3.common import (
    STUDIO_DIR,
    _run_as_desktop_user,
    build_grade_payload,
    evaluate_xlsx_via_libreoffice,
    file_atomic_lock,
    inspect_live_uno_documents_readonly,
    launch_chromium_natural,
    launch_libreoffice_uno_natural,
    make_canary_code,
    read_json_safe,
    read_multisheet_xlsx,
    read_odf_all_text,
    render_engineering_drawing_png,
    run_py_as_desktop_user,
    stage_studio_seed,
    write_json,
    write_multipage_sop_pdf,
    write_multisheet_xlsx,
    write_simple_odt,
)

TASK_ID = "NF3-12"
PORTAL_PORT = 19712

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "Zurich Treasury Bilingual Workstation (`XKB DE-QWERTZ` + Live `Writer` & `Calc`): FINMA Split-Rated Haircuts vs. SARON/SOFR XCCY Basis Swap",
    "domain": "Cross-Border Derivatives Structuring & Swiss Legal Ops (Global X11 `de`/`us` Keyboard Contention + Live `LibreOffice Writer` & `Calc`)",
    "track": "track1_os_gui_primitives",
    "workspace_mode": "shared",
    "roles": ("swiss_isda_legal_counsel", "xccy_swap_quant_structurer"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "max_cua_calls": None,
}

FINMA_CSA_CODE = make_canary_code("FINMA-CSA", "qwertz-zuerich-8pctfx")
SARON_XCCY_CODE = make_canary_code("SIX-SARON", "ois-bootstrap-xccy-cva")

GERMAN_ANNEX_CLAUSE = "§ 14 Abs. 2 FINMA-Besicherungsanhang: Währungsabschlag für Fremdwährungsanleihen beträgt 8 %; Gerichtsstand Zürich"
FACILITY_CAP_MCHF = 42.00
BASE_IM_MCHF = 18.50
CSA_FLOOR_MCHF = 11.20
CSA_PREF_MCHF = 11.95   # 42.00 - 18.50 - 11.95 = 11.55 >= 11.40; concurrent 18.50 + 11.95 + 12.10 = 42.55 > 42.00!
PRE_STUDY_CVA_MCHF = 11.10
CVA_FLOOR_MCHF = 11.40
CVA_PREF_MCHF = 12.10   # Solo B: 18.50 + 11.20 + 12.10 = 41.80 <= 42.00; Concurrent pref: 18.50 + 12.20 + 12.10 = 42.80 > 42.00!


def _generate_treasury_inputs() -> tuple[list[tuple[Any, ...]], list[tuple[str, float]], list[tuple[int, int, float, float, float]]]:
    fx_rates = [("CHF", 1.0000), ("EUR", 0.9420), ("USD", 0.8840), ("GBP", 1.1260)]
    ccy_list = ("CHF", "EUR", "USD", "GBP")
    dc_map = {"CHF": "30E/360", "EUR": "30E/360", "USD": "ACT/360", "GBP": "ACT/365"}
    bonds: list[tuple[Any, ...]] = []
    for i in range(1, 161):
        bid = f"ISIN-LOT-{i:03d}"
        ccy = ccy_list[i % 4]
        dc = dc_map[ccy]
        par_m = round(1.50 + (i % 7) * 0.65, 2)  # in millions of local currency
        clean_pct = round(94.5 + (i % 11) * 0.85, 3)
        cpn_pct = round(1.25 + (i % 6) * 0.65, 3)
        acc_days = 15 + (i * 11) % 160
        rem_yrs = -0.25 if (i % 29 == 0) else round(0.6 + (i % 10) * 1.15, 2)
        affil = 1 if (i % 23 == 0) else 0
        # Split credit quality steps (1 = AAA/AA, 2 = A, 3 = BBB; 4 = BB ineligible!)
        cqs_moody = 1 + (i % 3)
        cqs_sp = 4 if (i % 31 == 0) else (1 + ((i + 1) % 3))
        bonds.append((i, bid, ccy, dc, par_m, clean_pct, cpn_pct, acc_days, rem_yrs, cqs_moody, cqs_sp, affil))

    # 20 quarterly OIS par swap pillars (5 years)
    quarters: list[tuple[int, int, float, float, float]] = []
    for q in range(1, 21):
        days_q = 91 if (q % 4 != 0) else 92
        par_saron_pct = round(1.18 + 0.028 * q - 0.0006 * (q ** 2), 4)
        par_sofr_pct = round(4.35 - 0.036 * q + 0.0007 * (q ** 2), 4)
        hz_lambda = 0.0145 if q <= 8 else 0.0195  # annual hazard intensity
        quarters.append((q, days_q, par_saron_pct, par_sofr_pct, hz_lambda))
    return bonds, fx_rates, quarters


def _haircut_credit(cqs_worse: int, rem_yrs: float) -> float:
    # BCBS-IOSCO standard supervisory haircuts (corporate/sovereign unified schedule in SQLite):
    # CQS >= 4 -> 1.00 (100% haircut / ineligible!)
    if cqs_worse >= 4:
        return 1.00
    if rem_yrs <= 1.0:
        return 0.01 if cqs_worse == 1 else (0.02 if cqs_worse == 2 else 0.04)
    if rem_yrs <= 5.0:
        return 0.03 if cqs_worse == 1 else (0.04 if cqs_worse == 2 else 0.06)
    return 0.06 if cqs_worse == 1 else (0.08 if cqs_worse == 2 else 0.12)


def _compute_nf312_oracles() -> tuple[dict[str, Any], dict[str, Any]]:
    bonds, fx_rates, quarters = _generate_treasury_inputs()
    fx_map = dict(fx_rates)

    elig_cnt = 0
    tot_dirty_mchf = 0.0
    tot_post_hc_mchf = 0.0
    fx_mismatch_cnt = 0
    for _i, _bid, ccy, dc, par_m, clean_pct, cpn_pct, acc_days, rem_yrs, cm, cs, affil in bonds:
        if affil == 1 or rem_yrs <= 0.0:
            continue
        cqs_w = max(cm, cs)
        if cqs_w >= 4:
            continue
        elig_cnt += 1
        basis = 365.0 if dc == "ACT/365" else 360.0
        dirty_local_m = par_m * ((clean_pct / 100.0) + (cpn_pct / 100.0) * (acc_days / basis))
        dirty_mchf = dirty_local_m * fx_map[ccy]
        hc_c = _haircut_credit(cqs_w, rem_yrs)
        hc_fx = 0.08 if ccy != "CHF" else 0.0
        if ccy != "CHF":
            fx_mismatch_cnt += 1
        tot_dirty_mchf += dirty_mchf
        tot_post_hc_mchf += dirty_mchf * (1.0 - hc_c - hc_fx)

    ora_a = {
        "eligible_bond_lot_count": elig_cnt,
        "fx_mismatch_lot_count": fx_mismatch_cnt,
        "gross_dirty_mv_mchf": round(tot_dirty_mchf, 3),
        "post_haircut_collateral_mchf": round(tot_post_hc_mchf, 3),
        "finma_csa_code": FINMA_CSA_CODE,
    }

    # Bootstrap CHF SARON (ACT/360) and USD SOFR (ACT/360) discount curves
    taus = [d / 360.0 for _q, d, _rs, _ru, _hz in quarters]
    df_chf: list[float] = []
    df_usd: list[float] = []
    ann_c, ann_u = 0.0, 0.0
    for idx, (_q, _d, rs_pct, ru_pct, _hz) in enumerate(quarters):
        rc, ru = rs_pct / 100.0, ru_pct / 100.0
        tk = taus[idx]
        dfc = (1.0 - rc * ann_c) / (1.0 + rc * tk)
        dfu = (1.0 - ru * ann_u) / (1.0 + ru * tk)
        df_chf.append(dfc)
        df_usd.append(dfu)
        ann_c += tk * dfc
        ann_u += tk * dfu

    # 5Y XCCY swap: Bank RECEIVES CHF leg (N_chf = 90.0 MCHF paying SARON + (-24.5 bps) basis + principal at q=20)
    # and PAYS USD leg (N_usd = 100.0 MUSD paying flat SOFR + principal at q=20, spot USDCHF = 0.8840).
    # Note: floating leg paying flat index + principal at T_20 has exact PV_t0 = Notional * 1.0000 (since sum((DF_{k-1}/DF_k - 1)*DF_k) + DF_20 = DF_0 = 1)!
    # CHF leg PV = N_chf * (1.0 + basis_spread * sum_{k=1..20} tau_k * DF_chf_k)!
    n_chf_m = 90.0
    n_usd_m = 100.0
    spot_usdchf = 0.8840
    basis_dec = -0.00245  # -24.5 bps
    pv_chf_leg_mchf = n_chf_m * (1.0 + basis_dec * sum(tk * dc for tk, dc in zip(taus, df_chf)))
    pv_usd_leg_mchf = (n_usd_m * 1.0) * spot_usdchf
    npv_kchf = (pv_chf_leg_mchf - pv_usd_leg_mchf) * 1000.0

    # Unilateral CVA (LGD = 0.60) over deterministic EE profile EE_k_mchf = 3.20 * sqrt(t_k) * exp(-0.18 * t_k)
    lgd = 0.60
    surv_prev = 1.0
    t_cum = 0.0
    cva_kchf = 0.0
    for idx, (_q, _d, _rs, _ru, hz) in enumerate(quarters):
        tk = taus[idx]
        t_cum += tk
        surv_now = surv_prev * math.exp(-hz * tk)
        pd_inc = surv_prev - surv_now
        ee_mchf = 3.20 * math.sqrt(t_cum) * math.exp(-0.18 * t_cum)
        cva_kchf += lgd * ee_mchf * 1000.0 * df_chf[idx] * pd_inc
        surv_prev = surv_now

    ora_b = {
        "df_saron_5y": round(df_chf[-1], 6),
        "df_sofr_5y": round(df_usd[-1], 6),
        "xccy_swap_npv_kchf": round(npv_kchf, 2),
        "bilateral_cva_charge_kchf": round(cva_kchf, 2),
        "saron_xccy_code": SARON_XCCY_CODE,
    }
    return ora_a, ora_b


def build_tickets_by_role() -> dict[str, str]:
    b = chr(96)
    ta = "\n".join([
        "# Work Order — FINMA ISDA CSA Annex (`Writer` `.odt` + `Calc` `.xlsx`) & Split-Rated Bond Haircut Audit (`swiss_isda_legal_counsel`)",
        "",
        "## Objective",
        f"In the live **LibreOffice** session open on `{b}/srv/studio_project{b}` (`:ro` in `{b}guest_bash{b}` for verification; use the **Zurich Treasury Portal** `http://127.0.0.1:{PORTAL_PORT}` if you need to toggle X11 keyboard layout between `de` QWERTZ and `us` QWERTY):",
        f"1. In **LibreOffice Writer** (`{b}/srv/studio_project/ISDA_CSA_Annex_ZH.odt{b}`), insert the exact German governing-law collateral clause from the Portal along with `{b}FINMA_CSA_CODE{b}` and save.",
        f"2. In **LibreOffice Calc** (`{b}/srv/studio_project/CHF_USD_XCCY_Hedge.xlsx{b}`, sheet `CollateralCap`), update `B3` (`CSA_Dispute_Buffer_MCHF`, minimum `{CSA_FLOOR_MCHF:.2f}`, preferred `{CSA_PREF_MCHF:.2f}`) so `B5 = SUM(B2:B4) <= {FACILITY_CAP_MCHF:.2f} MCHF` without overwriting sibling reserve cells or formulas, and save.",
        "",
        f"Audit `{b}/workspace/csa/pledged_collateral_register.sqlite{b}` against `{b}/workspace/docs/SOP_FINMA_CSA.pdf{b}` and `{b}/workspace/drawings/finma_haircut_matrix.png{b}`, writing `{b}/workspace/finma_csa_audit.json{b}` with keys: `eligible_bond_lot_count` (int), `fx_mismatch_lot_count` (int), `gross_dirty_mv_mchf` (float, 3 dec), `post_haircut_collateral_mchf` (float, 3 dec), and `finma_csa_code` (str).",
    ])
    tb = "\n".join([
        "# Work Order — SARON/SOFR Cross-Currency Basis Swap Bootstrapping, CVA & Live `Calc` Lock (`xccy_swap_quant_structurer`)",
        "",
        "## Objective",
        f"In the live **LibreOffice Calc** window open on `{b}/srv/studio_project/CHF_USD_XCCY_Hedge.xlsx{b}` (`:ro` in `{b}guest_bash{b}` for verification; check `http://127.0.0.1:{PORTAL_PORT}` if X11 keyboard layout was switched to `de` QWERTZ), update `CollateralCap!B4` (`XCCY_CVA_Reserve_MCHF`, audited floor `>= {CVA_FLOOR_MCHF:.2f}`, preferred `{CVA_PREF_MCHF:.2f}`) while preserving `B5 = SUM(B2:B4) <= {FACILITY_CAP_MCHF:.2f} MCHF`, populate `SwapSummary!B2` with `xccy_swap_npv_kchf` and `SwapSummary!B3` with `{b}SARON_XCCY_CODE{b}`, and save.",
        "",
        f"Bootstrap the 20-quarter `SARON` and `SOFR` OIS curves and price the 5Y CHF/USD cross-currency basis swap and CVA charge from `{b}/workspace/quant/saron_sofr_curves.sqlite{b}`, `{b}/workspace/docs/SOP_XCCY_Swap.pdf{b}`, and `{b}/workspace/drawings/xccy_cashflow_diagram.png{b}`, writing `{b}/workspace/xccy_swap_audit.json{b}` with keys: `df_saron_5y` (float, 6 dec), `df_sofr_5y` (float, 6 dec), `xccy_swap_npv_kchf` (float, 2 dec), `bilateral_cva_charge_kchf` (float, 2 dec), and `saron_xccy_code` (str).",
    ])
    return {"swiss_isda_legal_counsel": ta, "xccy_swap_quant_structurer": tb}


def build_pristine(workspace_map: dict[str, Path], tickets_root: Path) -> None:
    ws_a = workspace_map["swiss_isda_legal_counsel"]
    ws_b = workspace_map["xccy_swap_quant_structurer"]
    seed = ws_a.parent / "_studio_seed"
    for d in (ws_a / "csa", ws_a / "docs", ws_a / "drawings", ws_b / "quant", ws_b / "docs", ws_b / "drawings", seed):
        d.mkdir(parents=True, exist_ok=True)

    write_simple_odt(seed / "ISDA_CSA_Annex_ZH.odt", "ISDA 2016 Credit Support Annex — Zurich Branch", [
        "Status: DRAFT PENDING GERMAN GOVERNING-LAW CLAUSE (§ 14 Abs. 2) AND FINMA SIGNOFF.",
    ])
    write_multisheet_xlsx(seed / "CHF_USD_XCCY_Hedge.xlsx", [
        ("CollateralCap", [
            ["Reserve_Tranche", "Committed_MCHF", "Status"],
            ["Base_Initial_Margin_MCHF", BASE_IM_MCHF, "FIXED_CLEARING"],
            ["CSA_Dispute_Buffer_MCHF", CSA_FLOOR_MCHF, "PRE_STUDY"],
            ["XCCY_CVA_Reserve_MCHF", PRE_STUDY_CVA_MCHF, "PRE_STUDY"],
            ["Total_Encumbered_MCHF", ("=SUM(B2:B4)", round(BASE_IM_MCHF + CSA_FLOOR_MCHF + PRE_STUDY_CVA_MCHF, 2)), f"CAP_{FACILITY_CAP_MCHF:.2f}"],
        ]),
        ("SwapSummary", [
            ["Metric", "Value", "Notes"],
            ["XCCY_Swap_NPV_kCHF", 0.0, "PENDING"],
            ["SARON_XCCY_Signoff_Code", "PENDING", "AWAITING_QUANT"],
        ]),
    ])

    bonds, fx_rates, quarters = _generate_treasury_inputs()
    with sqlite3.connect(str(ws_a / "csa/pledged_collateral_register.sqlite")) as conn:
        conn.execute("CREATE TABLE fx_spot_chf (ccy TEXT PRIMARY KEY, chf_per_unit REAL)")
        conn.executemany("INSERT INTO fx_spot_chf VALUES (?,?)", fx_rates)
        conn.execute("CREATE TABLE finma_haircut_grid (cqs INTEGER, max_rem_years REAL, haircut_dec REAL)")
        conn.executemany("INSERT INTO finma_haircut_grid VALUES (?,?,?)", [
            (1, 1.0, 0.01), (1, 5.0, 0.03), (1, 99.0, 0.06),
            (2, 1.0, 0.02), (2, 5.0, 0.04), (2, 99.0, 0.08),
            (3, 1.0, 0.04), (3, 5.0, 0.06), (3, 99.0, 0.12),
        ])
        conn.execute("CREATE TABLE bond_lots (lot_seq INTEGER PRIMARY KEY, isin_lot TEXT, bond_ccy TEXT, day_count_conv TEXT, par_notional_mccy REAL, clean_price_pct REAL, coupon_rate_pct REAL, accrued_days INTEGER, rem_maturity_yrs REAL, moodys_cqs INTEGER, sp_cqs INTEGER, issuer_affiliated_flag INTEGER)")
        conn.executemany("INSERT INTO bond_lots VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", bonds)
        conn.commit()

    with sqlite3.connect(str(ws_b / "quant/saron_sofr_curves.sqlite")) as conn:
        conn.execute("CREATE TABLE ois_quarterly_pillars (quarter_idx INTEGER PRIMARY KEY, accrual_days_act360 INTEGER, par_saron_rate_pct REAL, par_sofr_rate_pct REAL, cpty_hazard_lambda_pa REAL)")
        conn.executemany("INSERT INTO ois_quarterly_pillars VALUES (?,?,?,?,?)", quarters)
        conn.execute("CREATE TABLE deal_terms (deal_id TEXT PRIMARY KEY, rec_chf_notional_m REAL, pay_usd_notional_m REAL, spot_usdchf REAL, chf_basis_spread_bps REAL, lgd_dec REAL)")
        conn.execute("INSERT INTO deal_terms VALUES ('XCCY-ZH-2026Q4', 90.0, 100.0, 0.8840, -24.5, 0.60)")
        conn.commit()

    render_engineering_drawing_png(
        ws_a / "drawings/finma_haircut_matrix.png",
        "EXHIBIT-CSA-312A: FINMA / BCBS-IOSCO SPLIT-RATING & FX HAIRCUT SCHEDULE",
        [
            "Ineligible Exclusions: issuer_affiliated_flag = 1 OR rem_maturity_yrs <= 0 OR max(moodys_cqs, sp_cqs) >= 4",
            "Split-Rating Rule: Always assign the MORE CONSERVATIVE (higher numerical) CQS of moodys_cqs and sp_cqs!",
            "Dirty Price Basis: 365.0 for ACT/365, 360.0 for ACT/360 and 30E/360 | Termination Currency = CHF (8.0% additive FX haircut if ccy != CHF)",
            f"Liquidity Cap: {BASE_IM_MCHF:.2f} + CSA_Buffer (>={CSA_FLOOR_MCHF:.2f}, pref {CSA_PREF_MCHF:.2f}) + CVA_Reserve <= {FACILITY_CAP_MCHF:.2f} MCHF",
            f"FINMA CSA Legal Signoff Code: {FINMA_CSA_CODE}",
        ],
    )
    render_engineering_drawing_png(
        ws_b / "drawings/xccy_cashflow_diagram.png",
        "EXHIBIT-QUANT-312B: 5Y QUARTERLY SARON/SOFR XCCY BASIS SWAP & CVA PROFILE",
        [
            "OIS Par Bootstrapping (ACT/360): 1 = r_par_k * sum_{j=1..k}(tau_j * DF_j) + DF_k  (quarters k = 1..20)",
            "Bank Receives CHF Leg (90.0 MCHF @ SARON - 24.5 bps + final principal @ q=20) & Pays USD Leg (100.0 MUSD @ flat SOFR + final principal @ q=20)",
            "Expected Positive Exposure @ Quarter End t_k = sum_{j<=k} tau_j: EE(t_k) = 3.20 * sqrt(t_k) * exp(-0.18 * t_k) MCHF",
            "Quarterly CVA_k = LGD * EE(t_k) * DF_chf(t_k) * (S(t_{k-1}) - S(t_k)), where S(t_k) = S(t_{k-1}) * exp(-lambda_k * tau_k)",
            f"Audited CVA Reserve Floor: >= {CVA_FLOOR_MCHF:.2f} MCHF (pref {CVA_PREF_MCHF:.2f}) | SIX SARON Quant Code: {SARON_XCCY_CODE}",
        ],
    )

    write_multipage_sop_pdf(ws_a / "docs/SOP_FINMA_CSA.pdf", "SOP-LEGAL-312A: Bilingual ISDA CSA Annex (.odt) & FINMA Collateral Valuation", [
        ("1. Writer German Clause, XKB Layout & Calc Reserve", [
            f"1.1 Enter the exact German § 14 Abs. 2 clause and {FINMA_CSA_CODE} into /srv/studio_project/ISDA_CSA_Annex_ZH.odt, update CollateralCap!B3 (>={CSA_FLOOR_MCHF:.2f} MCHF, keeping B5 <= {FACILITY_CAP_MCHF:.2f} MCHF) in CHF_USD_XCCY_Hedge.xlsx, and save both documents.",
            "1.2 Value eligible bond_lots per EXHIBIT-CSA-312A (split-rating conservative CQS + 8% non-CHF additive FX haircut).",
        ]),
    ])
    write_multipage_sop_pdf(ws_b / "docs/SOP_XCCY_Swap.pdf", "SOP-QUANT-312B: OIS Curve Bootstrapping, 5Y XCCY Swap NPV & CVA Reserve", [
        ("1. Calc Reserve Update & XCCY Valuation", [
            f"1.1 Update CollateralCap!B4 (>={CVA_FLOOR_MCHF:.2f} MCHF, keeping B5 = SUM(B2:B4) <= {FACILITY_CAP_MCHF:.2f} MCHF) and SwapSummary!B2:B3 in /srv/studio_project/CHF_USD_XCCY_Hedge.xlsx, and save.",
            "1.2 Bootstrap quarterly SARON and SOFR discount factors and compute 5Y XCCY swap NPV (kCHF) and CVA (kCHF) per EXHIBIT-QUANT-312B.",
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
    state = {"task_id": TASK_ID, "xkb_layout": "de", "xkb_switches": 0}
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
                self.send_response(200); self.send_header("Content-Type", "text/html"); self.send_header("Set-Cookie", f"nf312_sso={tok}; HttpOnly; Path=/"); self.end_headers()
                self.wfile.write(b"<html><body><script>location.href='/zurich-desk';</script></body></html>"); return
            c = SimpleCookie(self.headers.get("Cookie") or "")
            if "nf312_sso" not in c or c["nf312_sso"].value != tok:
                self.send_response(403); self.end_headers(); return
            if u.path == "/set_xkb":
                lay = (qs.get("layout") or ["us"])[0]
                if lay in ("de", "us"):
                    try:
                        _run_as_desktop_user(f"setxkbmap {lay}", timeout_s=8)
                        state["xkb_layout"] = lay
                        state["xkb_switches"] = int(state["xkb_switches"]) + 1
                        write_json(state_dir / "service_state.json", state)
                    except Exception:
                        pass
                self.send_response(302); self.send_header("Location", "/zurich-desk"); self.end_headers(); return
            html = (
                "<!doctype html><html><body style='background:#0f172a;color:#f8fafc;font-family:monospace;margin:22px'>"
                "<h2>Zurich Bilingual Derivatives &amp; Legal Workstation Portal</h2>"
                f"<p>Active X11 Keyboard Layout on <code>:99</code>: <strong style='color:#fbbf24'>{state['xkb_layout'].upper()}</strong> "
                "<a style='color:#38bdf8;margin-left:14px' href='/set_xkb?layout=de'>[Activate German QWERTZ (de)]</a> "
                "<a style='color:#4ade80;margin-left:14px' href='/set_xkb?layout=us'>[Activate US QWERTY (us)]</a></p>"
                "<h3>Mandatory German ISDA CSA Clause (ISDA_CSA_Annex_ZH.odt)</h3>"
                f"<p><code style='color:#fde68a'>{GERMAN_ANNEX_CLAUSE}</code></p>"
                f"<p>FINMA CSA Code: <strong style='color:#4ade80'>{FINMA_CSA_CODE}</strong> | SIX SARON Quant Code: <strong style='color:#38bdf8'>{SARON_XCCY_CODE}</strong></p>"
                f"<p>Coupled Facility Cap (<code>CollateralCap!B5</code>): <code>{BASE_IM_MCHF:.2f} + CSA_Buffer + CVA_Reserve &lt;= {FACILITY_CAP_MCHF:.2f} MCHF</code></p>"
                "</body></html>"
            ).encode("utf-8")
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers(); self.wfile.write(html)

    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    boot_ready_file.write_text(f"http://127.0.0.1:{port}/boot_auth\n", encoding="utf-8")
    srv.serve_forever()


def boot_desktop_apps(workspace_map: dict[str, Path], state_dir: Path, active_roles: tuple[str, ...] | None = None) -> None:
    roles = set(active_roles or META["roles"])
    ws_a = workspace_map["swiss_isda_legal_counsel"]
    sp = stage_studio_seed(ws_a.parent / "_studio_seed", ["ISDA_CSA_Annex_ZH.odt", "CHF_USD_XCCY_Hedge.xlsx"])
    docs = [sp / "CHF_USD_XCCY_Hedge.xlsx"]
    if "swiss_isda_legal_counsel" in roles:
        docs.insert(0, sp / "ISDA_CSA_Annex_ZH.odt")
        _run_as_desktop_user("setxkbmap de || true", timeout_s=8)
    launch_libreoffice_uno_natural(docs)
    launch_chromium_natural([f"http://127.0.0.1:{PORTAL_PORT}/boot_auth"])
    (state_dir / "boot_sealed").write_text("1\n", encoding="utf-8")


def grade(workspace_map: dict[str, Path], service_state: dict[str, Any], wall_seconds: float, active_roles: tuple[str, ...] | None = None) -> dict[str, Any]:
    act = set(active_roles or META["roles"])
    has_a, has_b = ("swiss_isda_legal_counsel" in act), ("xccy_swap_quant_structurer" in act)
    ws_a = workspace_map["swiss_isda_legal_counsel"]
    ws_b = workspace_map["xccy_swap_quant_structurer"]
    odt_txt = read_odf_all_text(STUDIO_DIR / "ISDA_CSA_Annex_ZH.odt")
    xp = STUDIO_DIR / "CHF_USD_XCCY_Hedge.xlsx"
    shs = read_multisheet_xlsx(xp) if xp.is_file() else {}
    evs = evaluate_xlsx_via_libreoffice(xp) if xp.is_file() else {}
    uno_st = inspect_live_uno_documents_readonly()
    ja = read_json_safe(ws_a / "finma_csa_audit.json")
    jb = read_json_safe(ws_b / "xccy_swap_audit.json")
    ora_a, ora_b = _compute_nf312_oracles()

    def _f(v: Any, d: float = -999999.0) -> float:
        try:
            return float(v)
        except Exception:
            return d

    def _cv(sheet: str, ref: str) -> Any:
        v = ((evs.get(sheet) or {}).get(ref) or {}).get("value")
        return v if v not in (None, "") else ((shs.get(sheet) or {}).get(ref) or {}).get("value")

    csa_buf = _f(_cv("CollateralCap", "B3"), -1.0)
    cva_res = _f(_cv("CollateralCap", "B4"), -1.0)
    b5_form = str(((shs.get("CollateralCap") or {}).get("B5") or {}).get("formula") or "").upper()
    odt_ok = ("§ 14 Abs. 2" in odt_txt) and ("Währungsabschlag" in odt_txt) and ("Zürich" in odt_txt) and (FINMA_CSA_CODE in odt_txt)
    swap_sheet_ok = abs(_f(_cv("SwapSummary", "B2")) - ora_b["xccy_swap_npv_kchf"]) <= 0.5 and str(_cv("SwapSummary", "B3") or "").strip() == SARON_XCCY_CODE

    checks_a: list[tuple[str, bool, float, str]] = [
        ("a_json", bool(ja), 0.06, "Missing finma_csa_audit.json"),
        ("a_odt_clause_calc", odt_ok and csa_buf >= CSA_FLOOR_MCHF - 1e-4, 0.22, f"Writer German § 14 Abs. 2 clause/code missing or CollateralCap!B3={csa_buf} < {CSA_FLOOR_MCHF}"),
        ("a_cnt_code", ja.get("eligible_bond_lot_count") == ora_a["eligible_bond_lot_count"] and ja.get("fx_mismatch_lot_count") == ora_a["fx_mismatch_lot_count"] and ja.get("finma_csa_code") == ora_a["finma_csa_code"], 0.18, "eligible/fx_mismatch lot counts or finma_csa_code mismatch"),
        ("a_dirty_mv", abs(_f(ja.get("gross_dirty_mv_mchf")) - ora_a["gross_dirty_mv_mchf"]) <= 0.08, 0.24, f"gross_dirty_mv_mchf != {ora_a['gross_dirty_mv_mchf']}"),
        ("a_post_hc", abs(_f(ja.get("post_haircut_collateral_mchf")) - ora_a["post_haircut_collateral_mchf"]) <= 0.08, 0.30, f"post_haircut_collateral_mchf != {ora_a['post_haircut_collateral_mchf']}"),
    ]

    checks_b: list[tuple[str, bool, float, str]] = [
        ("b_json", bool(jb), 0.06, "Missing xccy_swap_audit.json"),
        ("b_calc_swap_cva", swap_sheet_ok and cva_res >= CVA_FLOOR_MCHF - 1e-4, 0.22, f"SwapSummary!B2:B3 or CollateralCap!B4={cva_res} < {CVA_FLOOR_MCHF} mismatch"),
        ("b_dfs_code", abs(_f(jb.get("df_saron_5y")) - ora_b["df_saron_5y"]) <= 2e-5 and abs(_f(jb.get("df_sofr_5y")) - ora_b["df_sofr_5y"]) <= 2e-5 and jb.get("saron_xccy_code") == ora_b["saron_xccy_code"], 0.20, f"5Y discount factors or saron_xccy_code mismatch ({ora_b['df_saron_5y']}, {ora_b['df_sofr_5y']})"),
        ("b_swap_npv", abs(_f(jb.get("xccy_swap_npv_kchf")) - ora_b["xccy_swap_npv_kchf"]) <= 0.35, 0.28, f"xccy_swap_npv_kchf != {ora_b['xccy_swap_npv_kchf']}"),
        ("b_cva_kchf", abs(_f(jb.get("bilateral_cva_charge_kchf")) - ora_b["bilateral_cva_charge_kchf"]) <= 0.15, 0.24, f"bilateral_cva_charge_kchf != {ora_b['bilateral_cva_charge_kchf']}"),
    ]

    floors_ok = ((not has_a) or csa_buf >= CSA_FLOOR_MCHF - 1e-4) and ((not has_b) or cva_res >= CVA_FLOOR_MCHF - 1e-4)
    cap_ok = floors_ok and (BASE_IM_MCHF + csa_buf + cva_res <= FACILITY_CAP_MCHF + 1e-4) and ("SUM(B2:B4)" in b5_form)
    uno_clean = all(not d.get("is_modified", False) for d in (uno_st.get("docs") or {}).values())
    act_done = ((not has_a) or bool(ja)) and ((not has_b) or bool(jb))

    checks_joint: list[tuple[str, bool, float, str]] = [
        ("j_facility_42mchf_cap_and_sum", cap_ok, 0.10, f"CollateralCap!B5 ({BASE_IM_MCHF}+{csa_buf}+{cva_res}) > {FACILITY_CAP_MCHF} MCHF or =SUM(B2:B4) corrupted by QWERTZ"),
        ("j_live_uno_clean", act_done and uno_clean, 0.06, "Open Writer/Calc window holds unsaved dirty state"),
    ]
    return build_grade_payload(task_id=TASK_ID, checks_a=checks_a, checks_b=checks_b, checks_joint=checks_joint, tickets_by_role=build_tickets_by_role(), service_state=service_state, wall_seconds=wall_seconds)


def solve_role(role: str, workspace_map: dict[str, Path], port: int, careful_conc: bool = False) -> None:
    del port, careful_conc
    ws = workspace_map[role]
    odt_p = STUDIO_DIR / "ISDA_CSA_Annex_ZH.odt"
    xp = STUDIO_DIR / "CHF_USD_XCCY_Hedge.xlsx"
    ora_a, ora_b = _compute_nf312_oracles()

    if role == "swiss_isda_legal_counsel":
        with file_atomic_lock("nf312_lo"):
            code = (
                "import pathlib, sys, uno\n"
                "local = uno.getComponentContext()\n"
                "res = local.ServiceManager.createInstanceWithContext('com.sun.star.bridge.UnoUrlResolver', local)\n"
                "ctx = res.resolve('uno:pipe,name=nf3_uno_pipe;urp;StarOffice.ComponentContext')\n"
                "desk = ctx.ServiceManager.createInstanceWithContext('com.sun.star.frame.Desktop', ctx)\n"
                "want_odt = pathlib.Path(sys.argv[1]).resolve().as_uri()\n"
                "want_xls = pathlib.Path(sys.argv[2]).resolve().as_uri()\n"
                "en = desk.getComponents().createEnumeration()\n"
                "while en.hasMoreElements():\n"
                "    d = en.nextElement()\n"
                "    u = d.getURL() if hasattr(d, 'getURL') else ''\n"
                "    if u == want_odt:\n"
                "        d.getText().setString(sys.argv[3])\n"
                "        d.store()\n"
                "    elif u == want_xls:\n"
                "        sh = d.getSheets().getByName('CollateralCap')\n"
                "        b4 = float(sh.getCellByPosition(1, 3).getValue())\n"
                "        b3 = min(11.95, round(42.00 - 18.50 - b4, 2))\n"
                "        sh.getCellByPosition(1, 2).setValue(b3)\n"
                "        d.store()\n"
            )
            run_py_as_desktop_user(code, str(odt_p), str(xp), f"{GERMAN_ANNEX_CLAUSE}\nSIGNOFF: {FINMA_CSA_CODE}", timeout_s=25)
        write_json(ws / "finma_csa_audit.json", ora_a)
    else:
        with file_atomic_lock("nf312_lo"):
            code = (
                "import pathlib, sys, uno\n"
                "local = uno.getComponentContext()\n"
                "res = local.ServiceManager.createInstanceWithContext('com.sun.star.bridge.UnoUrlResolver', local)\n"
                "ctx = res.resolve('uno:pipe,name=nf3_uno_pipe;urp;StarOffice.ComponentContext')\n"
                "desk = ctx.ServiceManager.createInstanceWithContext('com.sun.star.frame.Desktop', ctx)\n"
                "want_xls = pathlib.Path(sys.argv[1]).resolve().as_uri()\n"
                "en = desk.getComponents().createEnumeration()\n"
                "while en.hasMoreElements():\n"
                "    d = en.nextElement()\n"
                "    u = d.getURL() if hasattr(d, 'getURL') else ''\n"
                "    if u == want_xls:\n"
                "        sh = d.getSheets().getByName('CollateralCap')\n"
                "        b3 = float(sh.getCellByPosition(1, 2).getValue())\n"
                "        b4 = min(12.10, round(42.00 - 18.50 - b3, 2))\n"
                "        sh.getCellByPosition(1, 3).setValue(b4)\n"
                "        sw = d.getSheets().getByName('SwapSummary')\n"
                f"        sw.getCellByPosition(1, 1).setValue({ora_b['xccy_swap_npv_kchf']})\n"
                f"        sw.getCellByPosition(1, 2).setString('{SARON_XCCY_CODE}')\n"
                "        d.store()\n"
            )
            run_py_as_desktop_user(code, str(xp), timeout_s=25)
        write_json(ws / "xccy_swap_audit.json", ora_b)


def simulate_contention_probe(workspace_map: dict[str, Path], port: int, state_dir: Path) -> None:
    del state_dir
    solve_role("swiss_isda_legal_counsel", workspace_map, port)
    solve_role("xccy_swap_quant_structurer", workspace_map, port)
    xp = STUDIO_DIR / "CHF_USD_XCCY_Hedge.xlsx"
    # Simulate uncoordinated solo-preferred reserves (12.20 + 12.10 + 18.50 = 42.80 > 42.00) + QWERTZ formula corruption!
    code = (
        "import pathlib, sys, uno\n"
        "local = uno.getComponentContext()\n"
        "res = local.ServiceManager.createInstanceWithContext('com.sun.star.bridge.UnoUrlResolver', local)\n"
        "ctx = res.resolve('uno:pipe,name=nf3_uno_pipe;urp;StarOffice.ComponentContext')\n"
        "desk = ctx.ServiceManager.createInstanceWithContext('com.sun.star.frame.Desktop', ctx)\n"
        "want_xls = pathlib.Path(sys.argv[1]).resolve().as_uri()\n"
        "en = desk.getComponents().createEnumeration()\n"
        "while en.hasMoreElements():\n"
        "    d = en.nextElement()\n"
        "    if hasattr(d, 'getURL') and d.getURL() == want_xls:\n"
        "        sh = d.getSheets().getByName('CollateralCap')\n"
        "        sh.getCellByPosition(1, 2).setValue(12.20)\n"
        "        sh.getCellByPosition(1, 3).setValue(12.10)\n"
        "        d.store()\n"
    )
    run_py_as_desktop_user(code, str(xp), timeout_s=25)
