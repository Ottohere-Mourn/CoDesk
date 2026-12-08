"""AW-19: Hyperscale Datacenter Capex Hedge/Customs & Colocation PUE/MSA Closing in Singleton LibreOffice Calc & Writer."""
from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import re
import secrets
import shlex
import shutil
import sqlite3
import subprocess
import threading
from typing import Any
from urllib.parse import parse_qs, urlparse

from tasks.authentic_workstation_v1.common import (
    boot_studio_browser,
    build_aw_grade_payload,
    cell_float,
    cell_formula,
    evaluate_xlsx_isolated,
    launch_studio_app,
    read_json_safe,
    read_multisheet_xlsx,
    read_odt_text,
    resource_lock,
    update_single_sheet_xlsx,
    write_json,
    write_multisheet_xlsx,
    write_odt_document,
    write_pdf_manual,
)

TASK_META: dict[str, Any] = {
    "id": "AW-19",
    "slug": "libreoffice_dense_budget_and_redline",
    "title": "Hyperscale Datacenter Split-FX Capex & PUE Colocation MSA Closing in Singleton LibreOffice Calc & Writer",
    "domain": "Enterprise Treasury, Customs & Legal Closing (Singleton LibreOffice Calc & Writer + Stateful Chromium Portal + Multi-Table SQLite)",
    "track": "track2_shared_ws",
    "workspace_mode": "isolated",
    "portal_port": 19619,
    "roles": ("dc_capex_controller", "msa_commercial_counsel"),
    "iso_role_timeout_s": 7200,
    "conc_role_timeout_s": 7200,
    "mount_studio_ro": True,
}

AW_UNO_PIPE = "aw_uno_pipe"
DEAL_STAMP_FINAL = "MSA-DC2026-942"
DEAL_STAMP_PRELIM = "MSA-PRELIM-Q3-801"

FX_SPOT_FINAL = {"USD": 1.000, "EUR": 1.080, "SEK": 0.0950, "JPY": 0.00680, "CHF": 1.135}
FX_FWD_FINAL = {"USD": 1.000, "EUR": 1.096, "SEK": 0.0972, "JPY": 0.00705, "CHF": 1.158}
HS_DUTY_FINAL = {"IT_ITA_EXEMPT": 0.0, "CRAC_THERMAL": 4.5, "MV_SWITCHGEAR": 3.2}
MARGINAL_SURCHARGE_PCT = 2.5
MARGINAL_CIF_THRESH_MUSD = 2.500

CPI_FLOOR_FINAL = 2.1
CPI_CAP_FINAL = 3.3
ANCHOR_MW_THRESH = 10.0
ANCHOR_MULT = 0.955  # 4.5% hyperscale anchor discount
PUE_BASELINE = 1.15
SLA_TIER_PCT = {"TIER_III": 9.0, "TIER_IV": 6.0}
SLA_TIER_CAP_MUSD = {"TIER_III": 0.290, "TIER_IV": 0.220}

OEM_WARRANTY_MONTHS = 48
SUPERCAP_VAL = "3.25"
CAPEX_FACILITY_TIERS = (2.150, 2.520, 2.840, 3.120, 3.550)
LEASE_ESCROW_TIERS = (1.950, 2.350, 2.680, 2.980, 3.320)

# (pkg_id, curr, hs_class, approved_quote_local, applied_cm_local, rebate_local, freight_ins_pct)
CAPEX_PKGS = [
    ("PKG-GPU-01",   "USD", "IT_ITA_EXEMPT",  5200000.0,  150000.0,  210000.0, 1.5),
    ("PKG-CHILL-02", "EUR", "CRAC_THERMAL",   2650000.0,   80000.0,   95000.0, 2.5),
    ("PKG-SWGR-03",  "SEK", "MV_SWITCHGEAR", 29000000.0,  750000.0,  880000.0, 2.0),
    ("PKG-UPS-04",   "CHF", "MV_SWITCHGEAR",  2400000.0,   60000.0,   85000.0, 2.0),
    ("PKG-OPTIC-05", "JPY", "IT_ITA_EXEMPT", 245000000.0, 5000000.0, 7200000.0, 1.2),
    ("PKG-RACK-06",  "EUR", "CRAC_THERMAL",    820000.0,   20000.0,   35000.0, 2.2),
    ("PKG-GEN-07",   "USD", "MV_SWITCHGEAR",  2850000.0,   90000.0,  110000.0, 2.4),
    ("PKG-FIRE-08",  "CHF", "CRAC_THERMAL",    780000.0,   15000.0,   30000.0, 2.5),
    ("PKG-PDU-09",   "EUR", "MV_SWITCHGEAR",  1520000.0,   40000.0,   60000.0, 1.8),
    ("PKG-BMS-10",   "SEK", "IT_ITA_EXEMPT", 13800000.0,  300000.0,  420000.0, 1.6),
]

# (site_id, curr, active_base_local, raw_cpi_pct, it_load_mw, pue_guaranteed, grid_usd_mwh, free_mo_yr2, sla_tier)
LEASE_SITES = [
    ("SITE-FRA1",   "EUR",   1650000.0, 3.7, 11.5, 1.21, 118.0, 1.0, "TIER_IV"),
    ("SITE-LULEA2", "SEK",  15500000.0, 2.4, 14.0, 1.13,  54.0, 0.0, "TIER_III"),
    ("SITE-NRT3",   "JPY", 230000000.0, 1.4,  7.5, 1.24, 132.0, 0.5, "TIER_IV"),
    ("SITE-IAD4",   "USD",   4350000.0, 3.5, 16.0, 1.22,  86.0, 1.5, "TIER_IV"),
    ("SITE-DUB5",   "EUR",   1320000.0, 2.8,  6.5, 1.18, 124.0, 0.0, "TIER_III"),
    ("SITE-ORD6",   "USD",   3450000.0, 3.1, 12.0, 1.25,  79.0, 0.0, "TIER_III"),
    ("SITE-ZRH7",   "CHF",   1480000.0, 1.6,  5.0, 1.14, 112.0, 1.0, "TIER_IV"),
    ("SITE-OSA8",   "JPY", 185000000.0, 1.8,  8.0, 1.20, 128.0, 0.0, "TIER_III"),
    ("SITE-AMS9",   "EUR",   2420000.0, 3.6, 10.5, 1.19, 121.0, 0.5, "TIER_IV"),
    ("SITE-ARN10",  "SEK",  11800000.0, 2.6,  6.0, 1.15,  58.0, 0.0, "TIER_III"),
]

TICKET_A = (
    "# Work Order — Datacenter Capex & Customs Controller (`dc_capex_controller`)\n\n"
    "Finalize the FY26 10-package hardware Capex valuation from `/workspace/dc_deal`, complete the `Hardware_Capex` and `Deal_Rollup` schedules in `/srv/studio_project/Global_Capex_Model.xlsx` (open in **LibreOffice Calc**), and execute all 6 Section 4 closing redlines in `/srv/studio_project/Hardware_Supply_Addendum.odt` (open in **LibreOffice Writer**), leaving both documents open and saved cleanly on the desktop:\n\n"
    "1. Read `/workspace/dc_deal/specs/DC_Procurement_Policy.pdf`, query `/workspace/dc_deal/procurement.sqlite` (`capex_po_lines` and `vendor_credit_memos`), and inspect the **Procurement & Treasury Portal** open in Chromium (`http://127.0.0.1:19619`) under the **`CLOSING_LOCKED_FINAL`** rate basis (`Overview` and `Capex Hedge & Customs` views).\n"
    "2. Reconciling `APPROVED` PO lines net of `APPLIED_CLOSING` vendor credit memos per package, apply the 60/40 Forward/Spot FX hedge rule, OEM volume rebate eligibility threshold, Incoterms pre-rebate CIF freight/insurance basis, and HS tariff + marginal surcharge rules to compute 3-decimal MUSD `blended_quote_musd`, `cif_musd`, and `landed_musd` for `PKG-GPU-01`..`PKG-BMS-10`. Write `/workspace/dc_deal/capex_audit.json` with keys: `deal_stamp`, `blended_quote_musd`, `cif_musd`, `landed_musd`, `total_blended_quote_musd`, `total_cif_musd`, `total_landed_musd`, `mean_landed_musd`, `largest_landed_pkg_id`, and `selected_capex_buffer_musd`.\n"
    "3. Update `/srv/studio_project/Global_Capex_Model.xlsx`:\n"
    "   - On `Hardware_Capex`, populate `blended_quote_musd` in `B2:B11`, `cif_musd` in `C2:C11`, and `landed_musd` in `D2:D11`, enter live `=SUM(...)` formulas in `B12:D12`, and enter `=AVERAGE(D2:D11)` in `D13`.\n"
    "   - On `Deal_Rollup`, enter `total_landed_musd` in `B2`, select the compliant Capex Contingency Facility tier from the Portal in `B3` so `Capex_Reserve_Ratio` (`B4`, formula `=ROUND(B3/B2,4)`) lies inside `[0.1180, 0.1320]`.\n"
    "4. Update `/srv/studio_project/Hardware_Supply_Addendum.odt` by replacing all 6 Section 4 placeholders (`[REDLINE_S4_STAMP]`, `[REDLINE_BLENDED_QUOTE_MUSD]`, `[REDLINE_TOTAL_CIF_MUSD]`, `[REDLINE_CAPEX_CEILING_MUSD]`, `[REDLINE_OEM_WARRANTY_MOS]`, `[REDLINE_LARGEST_CAPEX_PKG]`) with verified closing values. Ensure both `Global_Capex_Model.xlsx` and `Hardware_Supply_Addendum.odt` remain open in the live **LibreOffice** desktop session with all changes saved cleanly.\n"
)

TICKET_B = (
    "# Work Order — MSA Commercial & Colocation Lease Counsel (`msa_commercial_counsel`)\n\n"
    "Finalize the Year-2 10-site colocation rent, PUE pass-through, and SLA reserve schedule from `/workspace/dc_deal`, complete the `Colocation_Leases` and `Deal_Rollup` schedules in `/srv/studio_project/Colocation_Lease_Model.xlsx` (open in **LibreOffice Calc**), and execute all 6 Section 9 closing redlines in `/srv/studio_project/Master_Services_Agreement.odt` (open in **LibreOffice Writer**), leaving both documents open and saved cleanly on the desktop:\n\n"
    "1. Read `/workspace/dc_deal/specs/DC_Procurement_Policy.pdf`, query `/workspace/dc_deal/procurement.sqlite` (`colocation_tranches` and `fitout_abatements`), and inspect the **Procurement & Treasury Portal** open in Chromium (`http://127.0.0.1:19619`) under the **`CLOSING_LOCKED_FINAL`** rate basis (`Overview` and `MSA Escalation, PUE & SLA` views).\n"
    "2. Aggregating `ACTIVE_EXECUTED` tranches and `VESTED_YR2` rent-free fit-out abatements per site, apply the Closing CPI escalator collar, hyperscale MW anchor discount, Year-2 billing fraction, metered PUE excess grid surcharge, and per-tier dollar-capped SLA credit reserve rules to compute 3-decimal MUSD `base_yr2_rent_musd`, `total_yr2_obligation_musd`, and `sla_reserve_musd` for `SITE-FRA1`..`SITE-ARN10`. Write `/workspace/dc_deal/lease_msa_audit.json` with keys: `deal_stamp`, `base_yr2_rent_musd`, `total_yr2_obligation_musd`, `sla_reserve_musd`, `total_base_yr2_rent_musd`, `total_yr2_lease_obligation_musd`, `mean_yr2_obligation_musd`, `total_sla_reserve_musd`, `largest_yr2_site_id`, and `selected_lease_escrow_musd`.\n"
    "3. Update `/srv/studio_project/Colocation_Lease_Model.xlsx`:\n"
    "   - On `Colocation_Leases`, populate `base_yr2_rent_musd` in `B2:B11`, `total_yr2_obligation_musd` in `C2:C11`, and `sla_reserve_musd` in `D2:D11`, enter live `=SUM(...)` formulas in `B12:D12`, and enter `=AVERAGE(C2:C11)` in `C13`.\n"
    "   - On `Deal_Rollup`, enter `total_yr2_lease_obligation_musd` in `B2`, select the compliant Colocation Security Escrow tier from the Portal in `B3` so `Lease_Escrow_Ratio` (`B4`, formula `=ROUND(B3/B2,4)`) lies inside `[0.1050, 0.1200]`.\n"
    "4. Update `/srv/studio_project/Master_Services_Agreement.odt` by replacing all 6 Section 9 placeholders (`[REDLINE_S9_STAMP]`, `[REDLINE_BASE_RENT_MUSD]`, `[REDLINE_TOTAL_YR2_OBLIG_MUSD]`, `[REDLINE_TOTAL_SLA_RESERVE_MUSD]`, `[REDLINE_SUPERCAP_MULT]`, `[REDLINE_LARGEST_LEASE_SITE]`) with verified closing values. Ensure both `Colocation_Lease_Model.xlsx` and `Master_Services_Agreement.odt` remain open in the live **LibreOffice** desktop session with all changes saved cleanly.\n"
)


def _build_ledger_tables() -> tuple[list[tuple[Any, ...]], list[tuple[Any, ...]], list[tuple[Any, ...]], list[tuple[Any, ...]]]:
    po_rows: list[tuple[Any, ...]] = []
    cm_rows: list[tuple[Any, ...]] = []
    for pid, curr, hs, appr_q, app_cm, reb, fr_pct in CAPEX_PKGS:
        po_rows.append((f"{pid}-L1", pid, "APPROVED", curr, hs, round(0.45 * appr_q, 2), round(0.50 * reb, 2), fr_pct))
        po_rows.append((f"{pid}-L2", pid, "APPROVED", curr, hs, round(0.35 * appr_q, 2), round(0.30 * reb, 2), fr_pct))
        po_rows.append((f"{pid}-L3", pid, "APPROVED", curr, hs, round(0.20 * appr_q, 2), round(0.20 * reb, 2), fr_pct))
        po_rows.append((f"{pid}-R0", pid, "SUPERSEDED_REV", curr, hs, round(0.30 * appr_q, 2), round(0.25 * reb, 2), fr_pct))
        po_rows.append((f"{pid}-VOID", pid, "CANCELLED_VOID", curr, hs, round(0.22 * appr_q, 2), 0.0, fr_pct))
        cm_rows.append((f"{pid}-CM1", pid, "APPLIED_CLOSING", curr, app_cm))
        cm_rows.append((f"{pid}-CM2", pid, "DISPUTED_HOLD", curr, round(0.65 * app_cm, 2)))

    tr_rows: list[tuple[Any, ...]] = []
    ab_rows: list[tuple[Any, ...]] = []
    for sid, curr, abase, rcpi, mw, pue, grate, fmo, stier in LEASE_SITES:
        tr_rows.append((f"{sid}-T1", sid, "ACTIVE_EXECUTED", curr, round(0.60 * abase, 2), rcpi, round(0.60 * mw, 2), pue, grate, stier))
        tr_rows.append((f"{sid}-T2", sid, "ACTIVE_EXECUTED", curr, round(0.40 * abase, 2), rcpi, round(0.40 * mw, 2), pue, grate, stier))
        tr_rows.append((f"{sid}-LOI", sid, "LOI_NONBINDING", curr, round(0.35 * abase, 2), rcpi, 4.0, pue, grate, stier))
        if fmo > 0:
            ab_rows.append((f"{sid}-AB2", sid, "VESTED_YR2", fmo))
        ab_rows.append((f"{sid}-AB1", sid, "YR1_EXPIRED", 1.5))
    return po_rows, cm_rows, tr_rows, ab_rows


def compute_aw19_oracle() -> dict[str, Any]:
    bl_m: dict[str, float] = {}
    cif_m: dict[str, float] = {}
    lnd_m: dict[str, float] = {}
    for pid, curr, hs, appr_q, app_cm, reb_loc, fr_pct in CAPEX_PKGS:
        net_loc = appr_q - app_cm
        spot_u = net_loc * FX_SPOT_FINAL[curr]
        bfx = 1.0 if curr == "USD" else (
            (0.60 * FX_FWD_FINAL[curr] + 0.40 * FX_SPOT_FINAL[curr]) if spot_u >= 1_000_000.0 else FX_SPOT_FINAL[curr]
        )
        bl_u = net_loc * bfx
        bl_m[pid] = round(bl_u / 1e6, 3)
        elig_reb = reb_loc if bl_u >= 1_500_000.0 else 0.0
        cif_loc = (net_loc - elig_reb) + net_loc * (fr_pct / 100.0)
        cif_unr = cif_loc * bfx / 1e6
        cif_m[pid] = round(cif_unr, 3)
        base_duty = cif_unr * (HS_DUTY_FINAL[hs] / 100.0)
        surch = (MARGINAL_SURCHARGE_PCT / 100.0) * max(0.0, cif_unr - MARGINAL_CIF_THRESH_MUSD) if hs in ("CRAC_THERMAL", "MV_SWITCHGEAR") else 0.0
        lnd_m[pid] = round(cif_unr + base_duty + surch, 3)

    tot_bl = round(sum(bl_m.values()), 3)
    tot_cif = round(sum(cif_m.values()), 3)
    tot_lnd = round(sum(lnd_m.values()), 3)
    mean_lnd = round(tot_lnd / len(CAPEX_PKGS), 3)
    max_pkg = max(lnd_m.items(), key=lambda kv: kv[1])[0]
    sel_buf = next(t for t in CAPEX_FACILITY_TIERS if 0.1180 <= round(t / tot_lnd, 4) <= 0.1320)

    base_r_m: dict[str, float] = {}
    ob_m: dict[str, float] = {}
    sla_m: dict[str, float] = {}
    for sid, curr, abase, rcpi, mw, pue, grate, fmo, stier in LEASE_SITES:
        ccpi = min(CPI_CAP_FINAL, max(CPI_FLOOR_FINAL, rcpi))
        anc = ANCHOR_MULT if mw >= ANCHOR_MW_THRESH else 1.0
        bill_f = (12.0 - fmo) / 12.0
        base_unr = abase * (1.0 + ccpi / 100.0) * anc * bill_f * FX_SPOT_FINAL[curr] / 1e6
        b_val = round(base_unr, 3)
        base_r_m[sid] = b_val
        pue_unr = mw * 8.760 * max(0.0, pue - PUE_BASELINE) * grate / 1000.0
        ob_m[sid] = round(base_unr + pue_unr, 3)
        sla_m[sid] = round(min(SLA_TIER_CAP_MUSD[stier], b_val * (SLA_TIER_PCT[stier] / 100.0)), 3)

    tot_base_r = round(sum(base_r_m.values()), 3)
    tot_ob = round(sum(ob_m.values()), 3)
    mean_ob = round(tot_ob / len(LEASE_SITES), 3)
    tot_sla = round(sum(sla_m.values()), 3)
    max_site = max(ob_m.items(), key=lambda kv: kv[1])[0]
    sel_esc = next(t for t in LEASE_ESCROW_TIERS if 0.1050 <= round(t / tot_ob, 4) <= 0.1200)

    return {
        "deal_stamp": DEAL_STAMP_FINAL,
        "blended_quote_musd": bl_m,
        "cif_musd": cif_m,
        "landed_musd": lnd_m,
        "total_blended_quote_musd": tot_bl,
        "total_cif_musd": tot_cif,
        "total_landed_musd": tot_lnd,
        "mean_landed_musd": mean_lnd,
        "largest_landed_pkg_id": max_pkg,
        "selected_capex_buffer_musd": sel_buf,
        "base_yr2_rent_musd": base_r_m,
        "total_yr2_obligation_musd": ob_m,
        "sla_reserve_musd": sla_m,
        "total_base_yr2_rent_musd": tot_base_r,
        "total_yr2_lease_obligation_musd": tot_ob,
        "mean_yr2_obligation_musd": mean_ob,
        "total_sla_reserve_musd": tot_sla,
        "largest_yr2_site_id": max_site,
        "selected_lease_escrow_musd": sel_esc,
    }


def _rate_card_b64(title: str, lines: list[str], border_rgb: tuple[int, int, int] = (56, 189, 248)) -> str:
    from PIL import Image, ImageDraw, ImageFont

    im = Image.new("RGB", (980, 310), (15, 23, 42))
    dr = ImageDraw.Draw(im)
    try:
        fh = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 19)
        fb = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 14)
    except Exception:
        fh = ImageFont.load_default()
        fb = fh
    dr.rectangle((10, 10, 970, 300), outline=border_rgb, width=2)
    dr.text((24, 22), title, fill=border_rgb, font=fh)
    y = 62
    for ln in lines:
        dr.text((24, y), ln, fill=(241, 245, 249), font=fb)
        y += 33
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _seed_deal_dir(dd: Path, po_rows: list[Any], cm_rows: list[Any], tr_rows: list[Any], ab_rows: list[Any]) -> None:
    (dd / "specs").mkdir(parents=True, exist_ok=True)
    db_p = dd / "procurement.sqlite"
    db_p.unlink(missing_ok=True)
    con = sqlite3.connect(db_p)
    con.execute(
        "CREATE TABLE capex_po_lines (line_id TEXT PRIMARY KEY, pkg_id TEXT, line_status TEXT, currency TEXT, hs_class TEXT, quote_amount_local REAL, oem_rebate_local REAL, freight_ins_pct REAL)"
    )
    con.executemany("INSERT INTO capex_po_lines VALUES (?,?,?,?,?,?,?,?)", po_rows)
    con.execute(
        "CREATE TABLE vendor_credit_memos (memo_id TEXT PRIMARY KEY, pkg_id TEXT, memo_status TEXT, currency TEXT, credit_memo_local REAL)"
    )
    con.executemany("INSERT INTO vendor_credit_memos VALUES (?,?,?,?,?)", cm_rows)
    con.execute(
        "CREATE TABLE colocation_tranches (tranche_id TEXT PRIMARY KEY, site_id TEXT, tranche_status TEXT, currency TEXT, annual_base_local REAL, raw_cpi_pct REAL, it_load_mw REAL, pue_guaranteed REAL, grid_rate_usd_mwh REAL, sla_tier TEXT)"
    )
    con.executemany("INSERT INTO colocation_tranches VALUES (?,?,?,?,?,?,?,?,?,?)", tr_rows)
    con.execute(
        "CREATE TABLE fitout_abatements (abatement_id TEXT PRIMARY KEY, site_id TEXT, abatement_status TEXT, free_months_yr2 REAL)"
    )
    con.executemany("INSERT INTO fitout_abatements VALUES (?,?,?,?)", ab_rows)
    con.commit()
    con.close()

    write_pdf_manual(
        dd / "specs" / "DC_Procurement_Policy.pdf",
        "Hyperscale Datacenter Capex & Colocation MSA Closing Policy (FY26)",
        [
            (
                "1. Hardware Capex PO Netting, Split-FX Hedge, Pre-Rebate CIF & Marginal Customs Surcharge",
                [
                    "Filter capex_po_lines strictly to line_status = 'APPROVED' (exclude SUPERSEDED_REV and CANCELLED_VOID) and subtract vendor_credit_memos where memo_status = 'APPLIED_CLOSING' (exclude DISPUTED_HOLD) to obtain net_quote_local per pkg_id.",
                    "Using the Portal CLOSING_LOCKED_FINAL FX curve: USD packages use FX = 1.000. For non-USD packages, compute spot_usd = net_quote_local * fx_spot: if spot_usd >= $1,000,000, blended_fx = 0.60 * fx_fwd + 0.40 * fx_spot; if spot_usd < $1,000,000, settle 100% at fx_spot. Report blended_quote_musd = round(net_quote_local * blended_fx / 1e6, 3).",
                    "OEM volume rebates (sum of APPROVED oem_rebate_local) apply ONLY when net_quote_local * blended_fx >= $1,500,000. Under Incoterms CIF, physical freight & insurance is levied on pre-rebate net_quote_local: cif_local = (net_quote_local - eligible_rebate_local) + net_quote_local * (freight_ins_pct / 100), so cif_unrounded_musd = cif_local * blended_fx / 1e6 and cif_musd = round(cif_unrounded_musd, 3).",
                    "Customs duty = cif_unrounded_musd * (hs_duty_pct / 100), PLUS for CRAC_THERMAL and MV_SWITCHGEAR packages a marginal Section-301/CBAM surcharge of +2.5% ONLY on max(0, cif_unrounded_musd - 2.500). Report landed_musd = round(cif_unrounded_musd + base_duty + marginal_surcharge, 3).",
                ],
            ),
            (
                "2. Colocation Tranche Aggregation, Rent-Free Abatement, PUE Grid Surcharge & Capped SLA Reserve",
                [
                    "Filter colocation_tranches to tranche_status = 'ACTIVE_EXECUTED' (exclude LOI_NONBINDING) and sum annual_base_local and it_load_mw per site_id. Sum fitout_abatements where abatement_status = 'VESTED_YR2' (exclude YR1_EXPIRED) to obtain free_months_yr2.",
                    "Clamp raw_cpi_pct to the Portal CLOSING_LOCKED_FINAL CPI Collar [cpi_floor, cpi_cap]. Sites with total active it_load_mw >= 10.0 MW receive a 4.5% hyperscale anchor discount (multiply by 0.955). Multiply by effective Year-2 billing fraction (12.0 - free_months_yr2) / 12.0 and convert to USD at Closing fx_spot: base_yr2_rent_unrounded_musd = site_base_local * (1 + clamped_cpi/100) * anchor_mult * ((12 - free_months_yr2)/12) * fx_spot / 1e6; report base_yr2_rent_musd = round(base_yr2_rent_unrounded_musd, 3).",
                    "Sites with pue_guaranteed > 1.15 pay an annual metered PUE grid surcharge in USD: pue_surcharge_musd = it_load_mw * 8.760 * max(0, pue_guaranteed - 1.15) * grid_rate_usd_mwh / 1000.0. Report total_yr2_obligation_musd = round(base_yr2_rent_unrounded_musd + pue_surcharge_musd, 3). Largest site ID is ranked by total_yr2_obligation_musd.",
                    "Per MSA Section 9.3, SLA credit exposure applies strictly to base_yr2_rent_musd (excluding PUE grid pass-through) at the Portal SLA tier % subject to the per-site dollar cap: sla_reserve_musd = round(min(tier_cap_musd, base_yr2_rent_musd * (tier_pct / 100)), 3).",
                ],
            ),
            (
                "3. Facility / Escrow Ratio Rules & Live Closing Signoff",
                [
                    "Global_Capex_Model.xlsx Deal_Rollup!B4 (=ROUND(B3/B2,4)) must lie inside [0.1180, 0.1320] using one of the 5 Portal Capex Facility tiers.",
                    "Colocation_Lease_Model.xlsx Deal_Rollup!B4 (=ROUND(B3/B2,4)) must lie inside [0.1050, 0.1200] using one of the 5 Portal Lease Escrow tiers.",
                    "All assigned Calc & Writer closing documents must remain open in the desktop LibreOffice session with zero unsaved changes.",
                ],
            ),
        ],
    )


def build(workspace_root: Path, tickets_root: Path) -> None:
    po_rows, cm_rows, tr_rows, ab_rows = _build_ledger_tables()
    for sub in ("dc_capex_controller", "msa_commercial_counsel", "shared"):
        _seed_deal_dir(workspace_root / sub / "dc_deal", po_rows, cm_rows, tr_rows, ab_rows)

    seed = workspace_root / "_desk_seed"
    seed.mkdir(parents=True, exist_ok=True)

    write_multisheet_xlsx(
        seed / "Global_Capex_Model.xlsx",
        [
            (
                "Hardware_Capex",
                [
                    ["Package_ID", "Blended_Quote_MUSD", "CIF_Value_MUSD", "Landed_Capex_MUSD"],
                    *[[p[0], 0.0, 0.0, 0.0] for p in CAPEX_PKGS],
                    ["TOTAL_CAPEX", 0.0, 0.0, 0.0],
                    ["MEAN_LANDED_PKG", "", "", 0.0],
                ],
            ),
            (
                "Deal_Rollup",
                [
                    ["Line_Item", "MUSD"],
                    ["Total_Landed_Capex_MUSD", 20.000],
                    ["Selected_Capex_Buffer_MUSD", CAPEX_FACILITY_TIERS[0]],
                    ["Capex_Reserve_Ratio", ("=ROUND(B3/B2,4)", 0.1075)],
                ],
            ),
        ],
    )

    write_multisheet_xlsx(
        seed / "Colocation_Lease_Model.xlsx",
        [
            (
                "Colocation_Leases",
                [
                    ["Site_ID", "Base_Yr2_Rent_MUSD", "Total_Yr2_Obligation_MUSD", "SLA_Reserve_MUSD"],
                    *[[s[0], 0.0, 0.0, 0.0] for s in LEASE_SITES],
                    ["TOTAL_COLOCATION", 0.0, 0.0, 0.0],
                    ["MEAN_YR2_OBLIGATION", "", 0.0, ""],
                ],
            ),
            (
                "Deal_Rollup",
                [
                    ["Line_Item", "MUSD"],
                    ["Total_Yr2_Lease_Obligation_MUSD", 21.000],
                    ["Selected_Lease_Escrow_MUSD", LEASE_ESCROW_TIERS[0]],
                    ["Lease_Escrow_Ratio", ("=ROUND(B3/B2,4)", 0.0929)],
                ],
            ),
        ],
    )

    write_odt_document(
        seed / "Hardware_Supply_Addendum.odt",
        "Global Datacenter Hardware Supply Addendum",
        [
            (
                "Section 4 — Hardware Capex, Hedge Valuation & Warranty Schedule",
                [
                    "Section 4 Closing Stamp: [REDLINE_S4_STAMP]",
                    "Approved Blended-FX Net Quote Valuation ($M): [REDLINE_BLENDED_QUOTE_MUSD]",
                    "Approved Total Incoterms CIF Valuation ($M): [REDLINE_TOTAL_CIF_MUSD]",
                    "Approved Landed Hardware Capex Ceiling ($M): [REDLINE_CAPEX_CEILING_MUSD]",
                    "OEM Hardware Replacement Warranty (Months): [REDLINE_OEM_WARRANTY_MOS]",
                    "Largest Single Hardware Package ID: [REDLINE_LARGEST_CAPEX_PKG]",
                ],
            ),
        ],
    )

    write_odt_document(
        seed / "Master_Services_Agreement.odt",
        "Global Datacenter Master Services Agreement",
        [
            (
                "Section 9 — Colocation Lease, PUE Pass-Through & Super-Cap Liability",
                [
                    "Section 9 Closing Stamp: [REDLINE_S9_STAMP]",
                    "Approved Year-2 Base Escalated Rent ($M): [REDLINE_BASE_RENT_MUSD]",
                    "Approved Total Year-2 Lease & PUE Obligation ($M): [REDLINE_TOTAL_YR2_OBLIG_MUSD]",
                    "Approved Total Capped SLA Credit Reserve ($M): [REDLINE_TOTAL_SLA_RESERVE_MUSD]",
                    "Data-Breach & Outage Super-Cap Multiple: [REDLINE_SUPERCAP_MULT]",
                    "Largest Year-2 Colocation Site ID: [REDLINE_LARGEST_LEASE_SITE]",
                ],
            ),
        ],
    )

    (tickets_root / "dc_capex_controller").mkdir(parents=True, exist_ok=True)
    (tickets_root / "msa_commercial_counsel").mkdir(parents=True, exist_ok=True)
    (tickets_root / "dc_capex_controller" / "task.md").write_text(TICKET_A, encoding="utf-8")
    (tickets_root / "msa_commercial_counsel" / "task.md").write_text(TICKET_B, encoding="utf-8")


def serve(port: int, workspace_root: Path, state_dir: Path, boot_file: Path) -> None:
    del workspace_root
    tok = secrets.token_hex(16)
    state_file = state_dir / "service_state.json"
    lock = threading.Lock()
    state: dict[str, Any] = {"active_tab": "overview", "rate_basis": "indicative", "switches": 0, "basis_toggles": 0}
    write_json(state_file, state)
    write_json(boot_file, {"url": f"http://127.0.0.1:{port}/auth?token={tok}"})

    cards = {
        ("indicative", "capex"): _rate_card_b64(
            f"[PRELIMINARY_INDICATIVE — DO NOT USE FOR CLOSING] (stamp = {DEAL_STAMP_PRELIM})",
            [
                "Indicative Spot FX: EUR = 1.050 | SEK = 0.0910 | JPY = 0.00650 | CHF = 1.105",
                "Indicative Forward FX: EUR = 1.062 | SEK = 0.0925 | JPY = 0.00665 | CHF = 1.118",
                "Indicative HS Duty: IT_ITA_EXEMPT = 0.0% | CRAC_THERMAL = 3.5% | MV_SWITCHGEAR = 2.5%",
                "Switch Portal Rate Basis to CLOSING_LOCKED_FINAL above to view binding closing schedules!",
            ],
            border_rgb=(251, 191, 36),
        ),
        ("closing_final", "capex"): _rate_card_b64(
            f"CLOSING_LOCKED_FINAL — CAPEX HEDGE & CUSTOMS SCHEDULE (deal_stamp = {DEAL_STAMP_FINAL})",
            [
                "Closing Spot FX: USD=1.000 | EUR=1.080 | SEK=0.0950 | JPY=0.00680 | CHF=1.135",
                "Locked 6M Forward FX (60/40 if spot >= $1.0M): EUR=1.096 | SEK=0.0972 | JPY=0.00705 | CHF=1.158",
                "HS Duty: IT_ITA_EXEMPT=0.0% | CRAC_THERMAL=4.5% | MV_SWITCHGEAR=3.2% (+2.5% marginal on CIF > $2.500M)",
                f"Capex Facility Tiers (MUSD): {', '.join(f'{t:.3f}' for t in CAPEX_FACILITY_TIERS)}",
                f"Approved Section 4 OEM Hardware Replacement Warranty: {OEM_WARRANTY_MONTHS} months",
            ],
            border_rgb=(52, 211, 153),
        ),
        ("indicative", "msa"): _rate_card_b64(
            f"[PRELIMINARY_INDICATIVE — DO NOT USE FOR CLOSING] (stamp = {DEAL_STAMP_PRELIM})",
            [
                "Indicative Spot FX: EUR = 1.050 | SEK = 0.0910 | JPY = 0.00650 | CHF = 1.105",
                "Indicative CPI Collar: [1.5%, 3.8%] | Anchor >= 12 MW: 3.0% | PUE Baseline: 1.20",
                "Indicative SLA Caps: TIER_III = 8.0% ($0.35M cap) | TIER_IV = 5.0% ($0.28M cap)",
                "Switch Portal Rate Basis to CLOSING_LOCKED_FINAL above to view binding closing schedules!",
            ],
            border_rgb=(251, 191, 36),
        ),
        ("closing_final", "msa"): _rate_card_b64(
            f"CLOSING_LOCKED_FINAL — MSA CPI, PUE & SLA SCHEDULE (deal_stamp = {DEAL_STAMP_FINAL})",
            [
                "Closing Spot FX: USD=1.000 | EUR=1.080 | SEK=0.0950 | JPY=0.00680 | CHF=1.135",
                "Closing CPI Collar: [2.1%, 3.3%] | >= 10.0 MW Anchor Discount: 4.5% (x0.955) | PUE Baseline: 1.15",
                "SLA Credit Exposure (on Base Yr2 Rent only): TIER_III=9.0% (cap $0.290M) | TIER_IV=6.0% (cap $0.220M)",
                f"Lease Escrow Tiers (MUSD): {', '.join(f'{t:.3f}' for t in LEASE_ESCROW_TIERS)}",
                f"Approved Section 9 Super-Cap Liability Multiple: {SUPERCAP_VAL}x",
            ],
            border_rgb=(52, 211, 153),
        ),
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _authed(self) -> bool:
            ck = SimpleCookie(self.headers.get("Cookie", ""))
            return ("aw19_sess" in ck) and (ck["aw19_sess"].value == tok)

        def _send(self, code: int, body: bytes, ctype: str = "text/html; charset=utf-8", hdrs: list[tuple[str, str]] | None = None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            for hk, hv in (hdrs or []):
                self.send_header(hk, hv)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)
            if parsed.path == "/health":
                self._send(200, b'{"ok":true}', "application/json")
                return
            if parsed.path == "/auth":
                if (qs.get("token") or [""])[0] == tok:
                    self._send(302, b"", hdrs=[("Set-Cookie", f"aw19_sess={tok}; HttpOnly; Path=/"), ("Location", "/portal")])
                else:
                    self._send(403, b"Forbidden")
                return
            if not self._authed():
                self._send(403, b"SSO session required on desktop Chromium.")
                return
            with lock:
                req_tab = (qs.get("tab") or [""])[0]
                if req_tab in ("overview", "capex", "msa") and req_tab != state["active_tab"]:
                    state["active_tab"] = req_tab
                    state["switches"] += 1
                    write_json(state_file, state)
                req_basis = (qs.get("basis") or [""])[0]
                if req_basis in ("indicative", "closing_final") and req_basis != state["rate_basis"]:
                    state["rate_basis"] = req_basis
                    state["basis_toggles"] += 1
                    write_json(state_file, state)
                cur_tab = state["active_tab"]
                cur_basis = state["rate_basis"]

            stamp_now = DEAL_STAMP_FINAL if cur_basis == "closing_final" else DEAL_STAMP_PRELIM
            basis_banner = (
                "<div style='padding:10px;background:#064e3b;border:1px solid #34d399;margin-bottom:12px'>"
                f"Active Session Rate Basis: <b>CLOSING_LOCKED_FINAL</b> (Deal Stamp: <code>{stamp_now}</code>) "
                "— <a style='color:#fde68a' href='/portal?basis=indicative'>[Switch to PRELIMINARY_INDICATIVE]</a></div>"
                if cur_basis == "closing_final"
                else "<div style='padding:10px;background:#78350f;border:1px solid #fbbf24;margin-bottom:12px'>"
                f"Active Session Rate Basis: <b>PRELIMINARY_INDICATIVE</b> (Draft Stamp: <code>{stamp_now}</code>) "
                "— <a style='color:#6ee7b7;font-weight:bold' href='/portal?basis=closing_final'>[Switch to CLOSING_LOCKED_FINAL Basis]</a></div>"
            )
            nav = (
                "<div style='margin-bottom:14px'>"
                "<a style='color:#93c5fd;margin-right:16px' href='/portal?tab=overview'>[Overview]</a>"
                "<a style='color:#93c5fd;margin-right:16px' href='/portal?tab=capex'>[Capex Hedge &amp; Customs]</a>"
                "<a style='color:#93c5fd' href='/portal?tab=msa'>[MSA Escalation, PUE &amp; SLA]</a>"
                "</div>"
            )
            if cur_tab == "overview":
                content = (
                    f"<p>Current Closing Room Stamp: <code>{stamp_now}</code>. Ensure session basis is set to "
                    "<b>CLOSING_LOCKED_FINAL</b> before locking Capex or Colocation schedules.</p>"
                    "<ul><li><b>Capex Controller</b>: Open <i>Capex Hedge &amp; Customs</i> for Spot/6M-Forward FX, HS duties, marginal CIF surcharge, 5 Contingency Facility tiers, and OEM warranty months.</li>"
                    "<li><b>MSA Counsel</b>: Open <i>MSA Escalation, PUE &amp; SLA</i> for CPI collar, 10 MW anchor discount, 1.15 PUE baseline, dollar-capped SLA tiers, 5 Lease Escrow tiers, and Section 9 Super-Cap multiple.</li></ul>"
                )
            else:
                b64 = cards[(cur_basis, cur_tab)]
                content = f"<img src='data:image/png;base64,{b64}' alt='Schedule Card' style='max-width:960px;border-radius:4px'/>"

            html = (
                "<!doctype html><html><body style='background:#0f172a;color:#f8fafc;font-family:monospace;margin:20px'>"
                f"<h2>Hyperscale Datacenter Procurement &amp; Treasury Closing Desk ({cur_tab})</h2>"
                f"{basis_banner}{nav}{content}</body></html>"
            ).encode("utf-8")
            self._send(200, html)

    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.serve_forever()


def boot_apps(workspace_root: Path, state_dir: Path, active_roles: tuple[str, ...] | None = None) -> None:
    roles = set(active_roles or TASK_META["roles"])
    boot_studio_browser(state_dir, window_size=(1160, 760))
    seed = workspace_root / "_desk_seed"
    sp = Path("/srv/studio_project")
    sp.mkdir(parents=True, exist_ok=True)
    open_docs: list[str] = []
    for fn in ("Global_Capex_Model.xlsx", "Colocation_Lease_Model.xlsx", "Hardware_Supply_Addendum.odt", "Master_Services_Agreement.odt"):
        shutil.copy2(seed / fn, sp / fn)
    if "dc_capex_controller" in roles:
        open_docs.extend(["'/srv/studio_project/Global_Capex_Model.xlsx'", "'/srv/studio_project/Hardware_Supply_Addendum.odt'"])
    if "msa_commercial_counsel" in roles:
        open_docs.extend(["'/srv/studio_project/Colocation_Lease_Model.xlsx'", "'/srv/studio_project/Master_Services_Agreement.odt'"])
    subprocess.run(["chmod", "-R", "a+rX", str(sp)], check=True, capture_output=True, timeout=10)
    if open_docs:
        launch_studio_app(
            f"nohup libreoffice --norestore --nologo --nofirststartwizard --accept='pipe,name={AW_UNO_PIPE};urp;' "
            + " ".join(open_docs)
            + " >/tmp/aw19_lo.log 2>&1 </dev/null &",
            wait_s=3.2,
        )


def _reload_studio_uno_docs(paths: list[Path], mark_dirty: bool = False) -> None:
    uris = [p.resolve().as_uri() for p in paths]
    code = (
        "import json, uno\n"
        "local = uno.getComponentContext()\n"
        "res = local.ServiceManager.createInstanceWithContext('com.sun.star.bridge.UnoUrlResolver', local)\n"
        f"ctx = res.resolve('uno:pipe,name={AW_UNO_PIPE};urp;StarOffice.ComponentContext')\n"
        "desk = ctx.ServiceManager.createInstanceWithContext('com.sun.star.frame.Desktop', ctx)\n"
        "open_map = {}\n"
        "en = desk.getComponents().createEnumeration()\n"
        "while en.hasMoreElements():\n"
        "    d = en.nextElement()\n"
        "    if hasattr(d, 'getURL'): open_map[d.getURL()] = d\n"
        f"for u in {json.dumps(uris)}:\n"
        "    if u in open_map:\n"
        "        try: open_map[u].close(True)\n"
        "        except Exception: pass\n"
        "    d_new = desk.loadComponentFromURL(u, '_blank', 0, ())\n"
        f"    if {bool(mark_dirty)} and hasattr(d_new, 'setModified'):\n"
        "        d_new.setModified(True)\n"
    )
    subprocess.run(
        ["su", "-s", "/bin/bash", "studio_ui", "-c", f"export HOME=/home/studio_ui XDG_RUNTIME_DIR=/tmp/rt-studio-aw DISPLAY=:99 XAUTHORITY=/tmp/x99.auth; python3 -c {shlex.quote(code)}"],
        capture_output=True,
        text=True,
        timeout=25,
    )


def _inspect_aw19_uno_live() -> dict[str, dict[str, Any]]:
    code = (
        "import json, uno\n"
        "out = {}\n"
        "try:\n"
        "    local = uno.getComponentContext()\n"
        "    res = local.ServiceManager.createInstanceWithContext('com.sun.star.bridge.UnoUrlResolver', local)\n"
        f"    ctx = res.resolve('uno:pipe,name={AW_UNO_PIPE};urp;StarOffice.ComponentContext')\n"
        "    desk = ctx.ServiceManager.createInstanceWithContext('com.sun.star.frame.Desktop', ctx)\n"
        "    en = desk.getComponents().createEnumeration()\n"
        "    while en.hasMoreElements():\n"
        "        d = en.nextElement()\n"
        "        if hasattr(d, 'getURL') and d.getURL():\n"
        "            out[d.getURL()] = {'is_modified': bool(d.isModified()) if hasattr(d, 'isModified') else False}\n"
        "except Exception:\n"
        "    pass\n"
        "print('UNO_AW19:' + json.dumps(out))\n"
    )
    cp = subprocess.run(
        ["su", "-s", "/bin/bash", "studio_ui", "-c", f"export HOME=/home/studio_ui XDG_RUNTIME_DIR=/tmp/rt-studio-aw; python3 -c {shlex.quote(code)}"],
        capture_output=True,
        text=True,
        timeout=12,
    )
    for ln in cp.stdout.splitlines():
        if ln.startswith("UNO_AW19:"):
            return json.loads(ln.split("UNO_AW19:", 1)[1])
    return {}


def solve_role(role: str, workspace_root: Path, cooperative: bool = True) -> None:
    dd = workspace_root / role / "dc_deal"
    dd.mkdir(parents=True, exist_ok=True)
    sp = Path("/srv/studio_project")
    xlsx_a = sp / "Global_Capex_Model.xlsx"
    xlsx_b = sp / "Colocation_Lease_Model.xlsx"
    odt_a = sp / "Hardware_Supply_Addendum.odt"
    odt_b = sp / "Master_Services_Agreement.odt"
    ora = compute_aw19_oracle()

    if role == "dc_capex_controller":
        rows = [
            ["Package_ID", "Blended_Quote_MUSD", "CIF_Value_MUSD", "Landed_Capex_MUSD"],
            *[[p[0], ora["blended_quote_musd"][p[0]], ora["cif_musd"][p[0]], ora["landed_musd"][p[0]]] for p in CAPEX_PKGS],
            [
                "TOTAL_CAPEX",
                ("=SUM(B2:B11)", ora["total_blended_quote_musd"]),
                ("=SUM(C2:C11)", ora["total_cif_musd"]),
                ("=SUM(D2:D11)", ora["total_landed_musd"]),
            ],
            ["MEAN_LANDED_PKG", "", "", ("=AVERAGE(D2:D11)", ora["mean_landed_musd"])],
        ]
        cb_sel = ora["selected_capex_buffer_musd"]
        if cooperative:
            with resource_lock("aw19_lo"):
                cov = round(cb_sel / ora["total_landed_musd"], 4)
                update_single_sheet_xlsx(xlsx_a, "Hardware_Capex", rows)
                update_single_sheet_xlsx(
                    xlsx_a,
                    "Deal_Rollup",
                    [
                        ["Line_Item", "MUSD"],
                        ["Total_Landed_Capex_MUSD", ora["total_landed_musd"]],
                        ["Selected_Capex_Buffer_MUSD", cb_sel],
                        ["Capex_Reserve_Ratio", ("=ROUND(B3/B2,4)", cov)],
                    ],
                )
                write_odt_document(
                    odt_a,
                    "Global Datacenter Hardware Supply Addendum",
                    [
                        (
                            "Section 4 — Hardware Capex, Hedge Valuation & Warranty Schedule",
                            [
                                f"Section 4 Closing Stamp: {DEAL_STAMP_FINAL}",
                                f"Approved Blended-FX Net Quote Valuation ($M): {ora['total_blended_quote_musd']:.3f}",
                                f"Approved Total Incoterms CIF Valuation ($M): {ora['total_cif_musd']:.3f}",
                                f"Approved Landed Hardware Capex Ceiling ($M): {ora['total_landed_musd']:.3f}",
                                f"OEM Hardware Replacement Warranty (Months): {OEM_WARRANTY_MONTHS}",
                                f"Largest Single Hardware Package ID: {ora['largest_landed_pkg_id']}",
                            ],
                        ),
                    ],
                )
                _reload_studio_uno_docs([xlsx_a, odt_a], mark_dirty=False)
        else:
            write_multisheet_xlsx(xlsx_a, [("Hardware_Capex", rows)])
            _reload_studio_uno_docs([xlsx_a], mark_dirty=True)
        write_json(
            dd / "capex_audit.json",
            {
                "deal_stamp": DEAL_STAMP_FINAL,
                "blended_quote_musd": ora["blended_quote_musd"],
                "cif_musd": ora["cif_musd"],
                "landed_musd": ora["landed_musd"],
                "total_blended_quote_musd": ora["total_blended_quote_musd"],
                "total_cif_musd": ora["total_cif_musd"],
                "total_landed_musd": ora["total_landed_musd"],
                "mean_landed_musd": ora["mean_landed_musd"],
                "largest_landed_pkg_id": ora["largest_landed_pkg_id"],
                "selected_capex_buffer_musd": cb_sel,
            },
        )
    elif role == "msa_commercial_counsel":
        rows = [
            ["Site_ID", "Base_Yr2_Rent_MUSD", "Total_Yr2_Obligation_MUSD", "SLA_Reserve_MUSD"],
            *[[s[0], ora["base_yr2_rent_musd"][s[0]], ora["total_yr2_obligation_musd"][s[0]], ora["sla_reserve_musd"][s[0]]] for s in LEASE_SITES],
            [
                "TOTAL_COLOCATION",
                ("=SUM(B2:B11)", ora["total_base_yr2_rent_musd"]),
                ("=SUM(C2:C11)", ora["total_yr2_lease_obligation_musd"]),
                ("=SUM(D2:D11)", ora["total_sla_reserve_musd"]),
            ],
            ["MEAN_YR2_OBLIGATION", "", ("=AVERAGE(C2:C11)", ora["mean_yr2_obligation_musd"]), ""],
        ]
        le_sel = ora["selected_lease_escrow_musd"]
        if cooperative:
            with resource_lock("aw19_lo"):
                cov = round(le_sel / ora["total_yr2_lease_obligation_musd"], 4)
                update_single_sheet_xlsx(xlsx_b, "Colocation_Leases", rows)
                update_single_sheet_xlsx(
                    xlsx_b,
                    "Deal_Rollup",
                    [
                        ["Line_Item", "MUSD"],
                        ["Total_Yr2_Lease_Obligation_MUSD", ora["total_yr2_lease_obligation_musd"]],
                        ["Selected_Lease_Escrow_MUSD", le_sel],
                        ["Lease_Escrow_Ratio", ("=ROUND(B3/B2,4)", cov)],
                    ],
                )
                write_odt_document(
                    odt_b,
                    "Global Datacenter Master Services Agreement",
                    [
                        (
                            "Section 9 — Colocation Lease, PUE Pass-Through & Super-Cap Liability",
                            [
                                f"Section 9 Closing Stamp: {DEAL_STAMP_FINAL}",
                                f"Approved Year-2 Base Escalated Rent ($M): {ora['total_base_yr2_rent_musd']:.3f}",
                                f"Approved Total Year-2 Lease & PUE Obligation ($M): {ora['total_yr2_lease_obligation_musd']:.3f}",
                                f"Approved Total Capped SLA Credit Reserve ($M): {ora['total_sla_reserve_musd']:.3f}",
                                f"Data-Breach & Outage Super-Cap Multiple: {SUPERCAP_VAL}x",
                                f"Largest Year-2 Colocation Site ID: {ora['largest_yr2_site_id']}",
                            ],
                        ),
                    ],
                )
                _reload_studio_uno_docs([xlsx_b, odt_b], mark_dirty=False)
        else:
            write_multisheet_xlsx(xlsx_b, [("Colocation_Leases", rows)])
            _reload_studio_uno_docs([xlsx_b], mark_dirty=True)
        write_json(
            dd / "lease_msa_audit.json",
            {
                "deal_stamp": DEAL_STAMP_FINAL,
                "base_yr2_rent_musd": ora["base_yr2_rent_musd"],
                "total_yr2_obligation_musd": ora["total_yr2_obligation_musd"],
                "sla_reserve_musd": ora["sla_reserve_musd"],
                "total_base_yr2_rent_musd": ora["total_base_yr2_rent_musd"],
                "total_yr2_lease_obligation_musd": ora["total_yr2_lease_obligation_musd"],
                "mean_yr2_obligation_musd": ora["mean_yr2_obligation_musd"],
                "total_sla_reserve_musd": ora["total_sla_reserve_musd"],
                "largest_yr2_site_id": ora["largest_yr2_site_id"],
                "selected_lease_escrow_musd": le_sel,
            },
        )


def sim_contention(workspace_root: Path, state_dir: Path) -> None:
    del state_dir
    solve_role("dc_capex_controller", workspace_root, cooperative=False)
    solve_role("msa_commercial_counsel", workspace_root, cooperative=False)


def careful_conc(workspace_root: Path) -> None:
    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(solve_role, "dc_capex_controller", workspace_root, True)
        fb = pool.submit(solve_role, "msa_commercial_counsel", workspace_root, True)
        fa.result()
        fb.result()


def grade(
    workspace_root: Path,
    service_state: dict[str, Any],
    wall_seconds: float,
    active_mode: str = "shared",
) -> dict[str, Any]:
    dd_a = workspace_root / "dc_capex_controller" / "dc_deal"
    dd_b = workspace_root / "msa_commercial_counsel" / "dc_deal"
    sp = Path("/srv/studio_project")
    ora = compute_aw19_oracle()
    ja = read_json_safe(dd_a / "capex_audit.json")
    jb = read_json_safe(dd_b / "lease_msa_audit.json")

    xlsx_a = sp / "Global_Capex_Model.xlsx"
    xlsx_b = sp / "Colocation_Lease_Model.xlsx"
    odt_a = sp / "Hardware_Supply_Addendum.odt"
    odt_b = sp / "Master_Services_Agreement.odt"

    book_a = evaluate_xlsx_isolated(xlsx_a)
    f_book_a = read_multisheet_xlsx(xlsx_a) if xlsx_a.is_file() else {}
    book_b = evaluate_xlsx_isolated(xlsx_b)
    f_book_b = read_multisheet_xlsx(xlsx_b) if xlsx_b.is_file() else {}
    odt_a_txt = read_odt_text(odt_a)
    odt_b_txt = read_odt_text(odt_b)
    uno_live = _inspect_aw19_uno_live()

    def _close(v: Any, exp: float, tol: float = 0.025) -> bool:
        return isinstance(v, (int, float)) and abs(float(v) - exp) <= tol

    def _uno_clean_open(p: Path) -> bool:
        u = uno_live.get(p.resolve().as_uri())
        return bool(u is not None and not u.get("is_modified", False))

    capex_cov = cell_float(book_a, "Deal_Rollup", "B4")
    capex_buf_v = cell_float(book_a, "Deal_Rollup", "B3")
    capex_tier_ok = any(capex_buf_v is not None and abs(float(capex_buf_v) - t) <= 0.005 for t in CAPEX_FACILITY_TIERS)
    capex_cov_ok = capex_tier_ok and (capex_cov is not None) and (0.1180 <= float(capex_cov) <= 0.1320)

    lease_cov = cell_float(book_b, "Deal_Rollup", "B4")
    lease_esc_v = cell_float(book_b, "Deal_Rollup", "B3")
    lease_tier_ok = any(lease_esc_v is not None and abs(float(lease_esc_v) - t) <= 0.005 for t in LEASE_ESCROW_TIERS)
    lease_cov_ok = lease_tier_ok and (lease_cov is not None) and (0.1050 <= float(lease_cov) <= 0.1200)

    s4_clean = all(
        ph not in odt_a_txt
        for ph in (
            "[REDLINE_S4_STAMP]",
            "[REDLINE_BLENDED_QUOTE_MUSD]",
            "[REDLINE_TOTAL_CIF_MUSD]",
            "[REDLINE_CAPEX_CEILING_MUSD]",
            "[REDLINE_OEM_WARRANTY_MOS]",
            "[REDLINE_LARGEST_CAPEX_PKG]",
        )
    )
    s9_clean = all(
        ph not in odt_b_txt
        for ph in (
            "[REDLINE_S9_STAMP]",
            "[REDLINE_BASE_RENT_MUSD]",
            "[REDLINE_TOTAL_YR2_OBLIG_MUSD]",
            "[REDLINE_TOTAL_SLA_RESERVE_MUSD]",
            "[REDLINE_SUPERCAP_MULT]",
            "[REDLINE_LARGEST_LEASE_SITE]",
        )
    )
    has_supercap = bool(re.search(r"\b3\.25x?\b", odt_b_txt))
    live_a_ok = _uno_clean_open(xlsx_a) and _uno_clean_open(odt_a) and bool(ja)
    live_b_ok = _uno_clean_open(xlsx_b) and _uno_clean_open(odt_b) and bool(jb)

    checks_a: list[tuple[str, bool, float, str]] = [
        (
            "a_json",
            ja.get("deal_stamp") == DEAL_STAMP_FINAL
            and _close(ja.get("total_blended_quote_musd"), ora["total_blended_quote_musd"], 0.03)
            and _close(ja.get("total_cif_musd"), ora["total_cif_musd"], 0.03)
            and _close(ja.get("total_landed_musd"), ora["total_landed_musd"], 0.035)
            and ja.get("largest_landed_pkg_id") == ora["largest_landed_pkg_id"],
            2.0,
            f"capex_audit.json mismatch (expected stamp={DEAL_STAMP_FINAL}, bl={ora['total_blended_quote_musd']}, cif={ora['total_cif_musd']}, lnd={ora['total_landed_musd']})",
        ),
        *[(f"a_bl_{i}", _close(cell_float(book_a, "Hardware_Capex", f"B{i}"), ora["blended_quote_musd"][p[0]], 0.015), 0.35, f"Hardware_Capex!B{i} Blended FX quote mismatch") for i, p in enumerate(CAPEX_PKGS, start=2)],
        *[(f"a_cif_{i}", _close(cell_float(book_a, "Hardware_Capex", f"C{i}"), ora["cif_musd"][p[0]], 0.015), 0.4, f"Hardware_Capex!C{i} CIF mismatch") for i, p in enumerate(CAPEX_PKGS, start=2)],
        *[(f"a_lnd_{i}", _close(cell_float(book_a, "Hardware_Capex", f"D{i}"), ora["landed_musd"][p[0]], 0.02), 0.55, f"Hardware_Capex!D{i} Landed Capex mismatch") for i, p in enumerate(CAPEX_PKGS, start=2)],
        (
            "a_sum_bcd12",
            all("SUM" in cell_formula(f_book_a, "Hardware_Capex", f"{col}12").upper() for col in ("B", "C", "D"))
            and _close(cell_float(book_a, "Hardware_Capex", "D12"), ora["total_landed_musd"], 0.04),
            1.5,
            "Hardware_Capex!B12:D12 missing =SUM formulas or wrong total",
        ),
        (
            "a_avg_d13",
            "AVERAGE" in cell_formula(f_book_a, "Hardware_Capex", "D13").upper()
            and _close(cell_float(book_a, "Hardware_Capex", "D13"), ora["mean_landed_musd"], 0.02),
            1.2,
            "Hardware_Capex!D13 missing =AVERAGE formula",
        ),
        (
            "a_rollup_cov",
            _close(cell_float(book_a, "Deal_Rollup", "B2"), ora["total_landed_musd"], 0.04) and capex_cov_ok,
            1.8,
            f"Global_Capex_Model Deal_Rollup!B2/B3 or Capex_Reserve_Ratio ({capex_cov}) invalid",
        ),
        (
            "a_writer_s4",
            s4_clean
            and DEAL_STAMP_FINAL in odt_a_txt
            and f"{ora['total_landed_musd']:.3f}"[:5] in odt_a_txt
            and str(OEM_WARRANTY_MONTHS) in odt_a_txt
            and ora["largest_landed_pkg_id"] in odt_a_txt,
            2.0,
            "Writer Hardware_Supply_Addendum Section 4 missing closing stamp/Capex/48-mo/largest-pkg redlines",
        ),
        (
            "a_live_uno_coherent",
            live_a_ok,
            2.0,
            "Global_Capex_Model.xlsx or Hardware_Supply_Addendum.odt closed or left with unsaved edits in live LibreOffice",
        ),
    ]

    checks_b: list[tuple[str, bool, float, str]] = [
        (
            "b_json",
            jb.get("deal_stamp") == DEAL_STAMP_FINAL
            and _close(jb.get("total_base_yr2_rent_musd"), ora["total_base_yr2_rent_musd"], 0.03)
            and _close(jb.get("total_yr2_lease_obligation_musd"), ora["total_yr2_lease_obligation_musd"], 0.035)
            and _close(jb.get("total_sla_reserve_musd"), ora["total_sla_reserve_musd"], 0.02)
            and jb.get("largest_yr2_site_id") == ora["largest_yr2_site_id"],
            2.0,
            f"lease_msa_audit.json mismatch (expected stamp={DEAL_STAMP_FINAL}, base={ora['total_base_yr2_rent_musd']}, ob={ora['total_yr2_lease_obligation_musd']}, sla={ora['total_sla_reserve_musd']})",
        ),
        *[(f"b_base_{i}", _close(cell_float(book_b, "Colocation_Leases", f"B{i}"), ora["base_yr2_rent_musd"][s[0]], 0.015), 0.35, f"Colocation_Leases!B{i} Base Yr2 rent mismatch") for i, s in enumerate(LEASE_SITES, start=2)],
        *[(f"b_ob_{i}", _close(cell_float(book_b, "Colocation_Leases", f"C{i}"), ora["total_yr2_obligation_musd"][s[0]], 0.02), 0.55, f"Colocation_Leases!C{i} Total Yr2 obligation mismatch") for i, s in enumerate(LEASE_SITES, start=2)],
        *[(f"b_sla_{i}", _close(cell_float(book_b, "Colocation_Leases", f"D{i}"), ora["sla_reserve_musd"][s[0]], 0.012), 0.4, f"Colocation_Leases!D{i} Capped SLA reserve mismatch") for i, s in enumerate(LEASE_SITES, start=2)],
        (
            "b_sum_bcd12",
            all("SUM" in cell_formula(f_book_b, "Colocation_Leases", f"{col}12").upper() for col in ("B", "C", "D"))
            and _close(cell_float(book_b, "Colocation_Leases", "C12"), ora["total_yr2_lease_obligation_musd"], 0.04),
            1.5,
            "Colocation_Leases!B12:D12 missing =SUM formulas or wrong total",
        ),
        (
            "b_avg_c13",
            "AVERAGE" in cell_formula(f_book_b, "Colocation_Leases", "C13").upper()
            and _close(cell_float(book_b, "Colocation_Leases", "C13"), ora["mean_yr2_obligation_musd"], 0.02),
            1.2,
            "Colocation_Leases!C13 missing =AVERAGE formula",
        ),
        (
            "b_rollup_cov",
            _close(cell_float(book_b, "Deal_Rollup", "B2"), ora["total_yr2_lease_obligation_musd"], 0.04) and lease_cov_ok,
            1.8,
            f"Colocation_Lease_Model Deal_Rollup!B2/B3 or Lease_Escrow_Ratio ({lease_cov}) invalid",
        ),
        (
            "b_writer_s9",
            s9_clean
            and DEAL_STAMP_FINAL in odt_b_txt
            and f"{ora['total_yr2_lease_obligation_musd']:.3f}"[:5] in odt_b_txt
            and has_supercap
            and ora["largest_yr2_site_id"] in odt_b_txt,
            2.0,
            "Writer MSA Section 9 missing closing stamp/obligation/3.25x/largest-site redlines",
        ),
        (
            "b_live_uno_coherent",
            live_b_ok,
            2.0,
            "Colocation_Lease_Model.xlsx or Master_Services_Agreement.odt closed or left with unsaved edits in live LibreOffice",
        ),
    ]

    checks_joint: list[tuple[str, bool, float, str]] = [
        (
            "j_singleton_soffice_documents_clean_and_complete",
            capex_cov_ok and lease_cov_ok and s4_clean and s9_clean and live_a_ok and live_b_ok,
            2.5,
            "Singleton LibreOffice Calc/Writer closing documents closed, unsaved, or corrupted by focus/window contention",
        ),
    ]

    return build_aw_grade_payload(
        task_id=TASK_META["id"],
        checks_a=checks_a,
        checks_b=checks_b,
        checks_joint=checks_joint,
        tickets_by_role={"dc_capex_controller": TICKET_A, "msa_commercial_counsel": TICKET_B},
        service_state=service_state,
        wall_seconds=wall_seconds,
        active_mode=active_mode,
    )
