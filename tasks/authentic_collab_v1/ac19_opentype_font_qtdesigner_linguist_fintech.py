"""AC-19: OpenType `.ttf` Tabular-Numeral Font Metrics (`fontTools`), `GIMP` Badges & Polish Fintech HMI (`Qt5`).

Real War-Room Collaboration:
  - Role A (`typography_asset_eng`): Owns the corrupted OpenType UI font (`/workspace/fonts/PaySans_Corrupt.ttf`,
    copied from system DejaVuSans with distorted proportional digit/punctuation `hmtx` advance widths, zeroed subsetted
    Polish `Lslash`/`lslash` (`Ł`/`ł`) widths, and clipped `OS/2.usWinAscent` / `sTypoAscender` for Polish diacritics
    `ĄĆĘŁŃÓŚŹŻ`), patches `/workspace/shared_project/PaySans_Tabular_Fixed.ttf` via `fontTools`, and exports
    `/srv/studio_project/Payment_Badges_Master.xcf` in **GIMP 2.10**
    -> `/srv/studio_project/exports/payment_badges_2x.png`.
  - Role B (`fintech_hmi_l10n_eng`): Owns 216 multi-currency BLIK/card settlement & NBP fixing rows (`fx_checkout_tx.sqlite`
    with weekend Friday rate carry-forward, domestic PLN 0-markup rule, and acquirer rail fees), translates
    10 Polish (`pl_PL`) PCI/PSD2 checkout strings (including `%1` placeholder) in `/srv/studio_project/checkout_pl.ts` (open in **Qt5 Linguist** ->
    `/workspace/shared_project/checkout_pl.qm`), and updates `/srv/studio_project/Mobile_Checkout_Sheet.ui` (open in
    **Qt5 Designer**) so `AmountTickerLabel` & `PSD2DisclosureBox` heights/widths fit Role A's patched font metrics
    and Polish string length within the `390x844` mobile viewport!
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import time
from typing import Any
import xml.etree.ElementTree as ET

from tasks.authentic_collab_v1.common import (
    approx_eq,
    artifact_lock,
    build_collab_grade_payload,
    build_gimp_xcf,
    cell_float,
    cell_formula,
    evaluate_xlsx_isolated,
    export_gimp_xcf_clean,
    launch_gimp_live,
    launch_libreoffice_live,
    launch_qt_designer_live,
    launch_qt_linguist_live,
    launch_sso_chromium,
    odt_line_float,
    portal_kv_all,
    portal_kv_get,
    portal_kv_set,
    read_json_safe,
    read_multisheet_xlsx,
    read_odf_plain_text,
    serve_sso_portal,
    solver_post_portal,
    srgb_wcag_contrast,
    sync_uno_calc_cells,
    sync_uno_writer_replacements,
    write_json,
    write_multisheet_xlsx,
    write_odt_document,
    write_spec_pdf,
)

TASK_ID = "AC-19"
PORTAL_PORT = 19719

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "OpenType `.ttf` Tabular-Numeral `fontTools` Repair, `GIMP` Badges & Polish PSD2 `Qt5` Checkout",
    "domain": "Digital Typography (`fontTools` + `GIMP 2.10`) & Fintech Mobile HMI (`Qt5 Designer` + `Linguist`)",
    "topology": "Topology A/B — Patched Font Glyph Advance & Ascent -> Polish UI Pixel-Box Fit",
    "software_stack": ["Qt5 Designer", "Qt5 Linguist", "GIMP 2.10", "fontTools (.ttf)", "LibreOffice Writer", "LibreOffice Calc", "Chromium (SSO Portal + Unified Joint Release Gate)", "SQLite3"],
    "roles": ("typography_asset_eng", "fintech_hmi_l10n_eng"),
    "portal_port": PORTAL_PORT,
    "dual_role_timeout_s": 7200,
    "shared_role_timeout_s": 7200,
    "max_cua_calls": None,
}

DIGIT_NAMES = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
PUNCT_NAMES = ("period", "comma")
POLISH_STROKE_PAIRS = (("Lslash", "L"), ("lslash", "l"))
POLISH_ACUTE_PAIRS = (("Nacute", "N"), ("nacute", "n"), ("Cacute", "C"), ("cacute", "c"))
DROPPED_POLISH_CMAP = ((0x0105, "aogonek"), (0x0107, "cacute"), (0x015B, "sacute"), (0x017A, "zacute"))
TARGET_TABULAR_ADV_UNITS = 1360  # Equalized advanceWidth in 2048-UPM font -> at 24px font size, 12-char formatted string "PLN 99,999.00" (13 chars) pixel width!
TARGET_PUNCT_ADV_UNITS = 680
TARGET_WIN_ASCENT = 1901
TARGET_WIN_DESCENT = 483

CHECKOUT_STRINGS: list[tuple[str, str]] = [
    ("Confirm PSD2 Strong Customer Authentication", "Potwierdź silne uwierzytelnianie klienta PSD2"),
    ("Instant SEPA / BLIK Settlement Amount", "Kwota natychmiastowego rozliczenia SEPA / BLIK"),
    ("Dynamic FX Conversion Markup Disclosure", "Ujawnienie marży przewalutowania walutowego FX"),
    ("Cardholder Biometric Token Verified", "Zweryfikowano token biometryczny posiadacza karty"),
    ("Authorize Irrevocable Payment of %1", "Autoryzuj nieodwołalną płatność %1"),
    ("Cancel & Return to Merchant", "Anuluj i wróć do sklepu"),
    ("Zero-Liability Fraud Protection Active", "Aktywna ochrona przed nieautoryzowaną transakcją"),
    ("Total Charged Including Acquirer Fee", "Łączna kwota obciążenia z prowizją operatora"),
    ("NBP Reference Exchange Rate Applied", "Zastosowano kurs średni Narodowego Banku Polskiego"),
    ("Domestic PLN Settlement - Zero FX Markup", "Rozliczenie krajowe w PLN — brak marży walutowej"),
]

NBP_RATES: dict[tuple[str, str], float] = {
    ("2026-10-22", "EUR"): 4.2980, ("2026-10-22", "USD"): 3.9620,
    ("2026-10-23", "EUR"): 4.3150, ("2026-10-23", "USD"): 3.9890,  # Fri CEST (UTC+2)
    ("2026-10-26", "EUR"): 4.3420, ("2026-10-26", "USD"): 4.0280,  # Mon CET (UTC+1 after Oct 25 EU DST fallback!)
    ("2026-11-05", "EUR"): 4.3120, ("2026-11-05", "USD"): 3.9850,
    ("2026-11-06", "EUR"): 4.3280, ("2026-11-06", "USD"): 4.0120,  # Friday fixing carries forward across Sat Nov 7 & Sun Nov 8!
    ("2026-11-09", "EUR"): 4.3050, ("2026-11-09", "USD"): 3.9740,
    ("2026-11-10", "EUR"): 4.3190, ("2026-11-10", "USD"): 3.9910,
}
# (auth_utc_ts, warsaw_calendar_date, effective_nbp_rate_date_with_1200_warsaw_cutoff, is_nonbanking_date)
UTC_AUTH_SLOTS: tuple[tuple[str, str, str, bool], ...] = (
    ("2026-10-23T09:30:00Z", "2026-10-23", "2026-10-22", False),  # 11:30 CEST < 12:00 Warsaw cutoff -> Thu Oct 22 NBP!
    ("2026-10-23T10:30:00Z", "2026-10-23", "2026-10-23", False),  # 12:30 CEST >= 12:00 Warsaw cutoff -> Fri Oct 23 NBP!
    ("2026-10-25T00:30:00Z", "2026-10-25", "2026-10-23", True),   # 02:30 CEST Sun -> non-banking date, Fri Oct 23 NBP
    ("2026-10-26T10:30:00Z", "2026-10-26", "2026-10-23", False),  # 11:30 CET < 12:00 Warsaw cutoff (post-DST!) -> Fri Oct 23 NBP!
    ("2026-10-26T11:30:00Z", "2026-10-26", "2026-10-26", False),  # 12:30 CET >= 12:00 Warsaw cutoff -> Mon Oct 26 NBP!
    ("2026-11-06T23:25:00Z", "2026-11-07", "2026-11-06", True),   # 00:25 CET Sat -> non-banking date, Fri Nov 6 NBP
    ("2026-11-09T10:45:00Z", "2026-11-09", "2026-11-06", False),  # 11:45 CET Mon < 12:00 cutoff -> Fri Nov 6 NBP!
    ("2026-11-10T14:05:00Z", "2026-11-10", "2026-11-10", False),  # 15:05 CET Tue >= 12:00 -> Tue Nov 10 NBP
    ("2026-11-11T13:30:00Z", "2026-11-11", "2026-11-10", True),   # 14:30 CET Wed Nov 11 Independence Day -> Tue Nov 10 NBP!
)
VOID_TX_INDICES = (14, 62, 110, 158)
CHARGEBACK_LOST_INDICES = (47, 143)
CHARGEBACK_DISPUTE_FEE_PLN = 65.0
PARTIAL_REFUND_INDICES = (25, 73, 121, 169, 193)
PARTIAL_REFUND_AMT = 35.0
PREAUTH_RELEASE_INDICES = (31, 89, 137, 179)
PREAUTH_RELEASE_AMT = 24.0
NON_EEA_USD_SCHEME_FEE_RATE = 0.0015  # Acquirer Scheme Notice ASN-04: +0.15% (15 bps) on USD VISA_MC_DEBIT converted PLN!
COMMERCIAL_CORP_UPLIFT_RATE = 0.0095  # EU IFR Art.1(3)(a) + ASN-04: +0.95% (95 bps) unregulated corporate card interchange uplift (1.15% base vs 0.20% consumer)!
EUR_FX_RESERVE_RATE = 0.012           # Active merchant_contract_terms (MCT-2026-PSD2): 1.2% rolling FX reserve on EUR converted PLN
USD_FX_RESERVE_RATE = 0.020           # Active merchant_contract_terms (MCT-2026-PSD2): 2.0% rolling FX reserve on USD converted PLN
MONTHLY_PCI_SETTLEMENT_FEE_PLN = 185.00  # Active merchant_contract_terms (MCT-2026-PSD2): 185.00 PLN fixed cycle fee deducted from net_merchant_payout_pln
MIN_CTA_BTN_W_PX = 347                # ceil(ImageFont.truetype(PaySans_Tabular_Fixed.ttf, 13).getlength("Autoryzuj nieodwołalną płatność PLN 215,252.08")) + 24px pad

INIT_CHECKOUT_UI = """<?xml version="1.0" encoding="UTF-8"?>
<ui version="4.0">
 <class>MobileCheckoutSheet</class>
 <widget class="QWidget" name="MobileCheckoutSheet">
  <property name="geometry"><rect><x>0</x><y>0</y><width>390</width><height>844</height></rect></property>
  <property name="windowTitle"><string>PSD2 Mobile Checkout</string></property>
  <property name="styleSheet"><string>background-color: #FFFFFF; color: #94A3B8;</string></property>
  <layout class="QVBoxLayout" name="rootVBox">
   <item>
    <widget class="QLabel" name="AmountTickerLabel">
     <property name="minimumSize"><size><width>180</width><height>26</height></size></property>
     <property name="text"><string>Instant SEPA / BLIK Settlement Amount</string></property>
    </widget>
   </item>
   <item>
    <widget class="QLabel" name="PSD2DisclosureBox">
     <property name="minimumSize"><size><width>260</width><height>48</height></size></property>
     <property name="wordWrap"><bool>false</bool></property>
     <property name="text"><string>Confirm PSD2 Strong Customer Authentication</string></property>
    </widget>
   </item>
   <item>
    <widget class="QPushButton" name="BtnAuthorizeWire">
     <property name="minimumSize"><size><width>200</width><height>32</height></size></property>
     <property name="text"><string>Authorize Irrevocable Payment of %1</string></property>
    </widget>
   </item>
  </layout>
 </widget>
 <resources/><connections/>
</ui>
"""


def _render_checkout_ui(qss: str, ticker_w: int, ticker_h: int, psd2_w: int, psd2_h: int, btn_w: int, btn_h: int, word_wrap: bool = True) -> str:
    ww_str = "true" if word_wrap else "false"
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<ui version="4.0">
 <class>MobileCheckoutSheet</class>
 <widget class="QWidget" name="MobileCheckoutSheet">
  <property name="geometry"><rect><x>0</x><y>0</y><width>390</width><height>844</height></rect></property>
  <property name="windowTitle"><string>PSD2 Mobile Checkout</string></property>
  <property name="styleSheet"><string>{qss}</string></property>
  <layout class="QVBoxLayout" name="rootVBox">
   <item>
    <widget class="QLabel" name="AmountTickerLabel">
     <property name="minimumSize"><size><width>{ticker_w}</width><height>{ticker_h}</height></size></property>
     <property name="text"><string>Instant SEPA / BLIK Settlement Amount</string></property>
    </widget>
   </item>
   <item>
    <widget class="QLabel" name="PSD2DisclosureBox">
     <property name="minimumSize"><size><width>{psd2_w}</width><height>{psd2_h}</height></size></property>
     <property name="wordWrap"><bool>{ww_str}</bool></property>
     <property name="text"><string>Confirm PSD2 Strong Customer Authentication</string></property>
    </widget>
   </item>
   <item>
    <widget class="QPushButton" name="BtnAuthorizeWire">
     <property name="minimumSize"><size><width>{btn_w}</width><height>{btn_h}</height></size></property>
     <property name="text"><string>Authorize Irrevocable Payment of %1</string></property>
    </widget>
   </item>
  </layout>
 </widget>
 <resources/><connections/>
</ui>
"""


def _build_pl_ts(translated: bool) -> str:
    esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    lines = ['<?xml version="1.0" encoding="utf-8"?>', "<!DOCTYPE TS>", '<TS version="2.1" language="pl_PL"><context><name>MobileCheckoutSheet</name>']
    for en_s, pl_s in CHECKOUT_STRINGS:
        if translated:
            lines.append(f"<message><source>{esc(en_s)}</source><translation>{esc(pl_s)}</translation></message>")
        else:
            lines.append(f'<message><source>{esc(en_s)}</source><translation type="unfinished"></translation></message>')
    lines.append("</context></TS>\n")
    return "\n".join(lines)


def _generate_fx_tx_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for i in range(1, 217):
        utc_ts, warsaw_dt, eff_nbp_dt, is_nonbank = UTC_AUTH_SLOTS[(i - 1) % len(UTC_AUTH_SLOTS)]
        if i % 12 == 0:
            st = "SANDBOX_TEST_TX"
        elif i % 18 == 3:
            st = "EXPIRED_3DS_CHALLENGE"
        else:
            st = "LIVE_PSD2_AUTH"
        curr = ("PLN", "EUR", "USD")[i % 3]
        rail = "BLIK_INSTANT" if (i % 2 == 0) else "VISA_MC_DEBIT"
        if rail == "BLIK_INSTANT":
            issuer_tier = "DOMESTIC_CONSUMER"
        elif i % 7 == 0:
            issuer_tier = "COMMERCIAL_CORP"
        elif curr == "PLN":
            issuer_tier = "DOMESTIC_CONSUMER"
        else:
            issuer_tier = "EEA_CONSUMER"
        amt = round(120.0 + (i % 17) * 28.5, 2)
        markup_bps = 45 + (i % 4) * 15
        rows.append({
            "idx": i,
            "tx_id": f"BLIK-{i:04d}",
            "auth_utc_ts": utc_ts,
            "warsaw_date": warsaw_dt,
            "eff_nbp_date": eff_nbp_dt,
            "is_nonbank": is_nonbank,
            "tx_mode": st,
            "rail_type": rail,
            "card_issuer_tier": issuer_tier,
            "orig_currency": curr,
            "orig_amount": amt,
            "fx_markup_bps": markup_bps,
        })
    return rows


def compute_ac19_oracle() -> dict[str, Any]:
    all_rows = _generate_fx_tx_rows()
    live = [
        r for r in all_rows
        if r["tx_mode"] == "LIVE_PSD2_AUTH" and int(r["idx"]) not in VOID_TX_INDICES and int(r["idx"]) not in CHARGEBACK_LOST_INDICES
    ]
    cb_lost_cnt = sum(1 for r in all_rows if r["tx_mode"] == "LIVE_PSD2_AUTH" and int(r["idx"]) in CHARGEBACK_LOST_INDICES)
    cb_dispute_fees_pln = round(cb_lost_cnt * CHARGEBACK_DISPUTE_FEE_PLN, 2)
    tot_charged_pln = 0.0
    tot_rail_fees_pln = 0.0
    tot_conv_pln = 0.0
    tot_fx_reserve_pln = 0.0
    weekend_live_cnt = 0
    by_curr: dict[str, dict[str, float]] = {c: {"conv": 0.0, "fees": 0.0, "res": 0.0} for c in ("PLN", "EUR", "USD")}
    for r in live:
        if bool(r["is_nonbank"]):
            weekend_live_cnt += 1
        ded_orig = (
            PARTIAL_REFUND_AMT if int(r["idx"]) in PARTIAL_REFUND_INDICES
            else (PREAUTH_RELEASE_AMT if int(r["idx"]) in PREAUTH_RELEASE_INDICES else 0.0)
        )
        net_orig = float(r["orig_amount"]) - ded_orig
        if r["orig_currency"] == "PLN":
            conv_pln = net_orig  # Domestic PLN settlement: zero FX conversion markup
            res_pln = 0.0
        else:
            nbp_mid = NBP_RATES[(str(r["eff_nbp_date"]), r["orig_currency"])]
            conv_pln = net_orig * nbp_mid * (1.0 + float(r["fx_markup_bps"]) / 10000.0)
            res_rate = EUR_FX_RESERVE_RATE if r["orig_currency"] == "EUR" else USD_FX_RESERVE_RATE
            res_pln = res_rate * conv_pln
        if r["rail_type"] == "BLIK_INSTANT":
            fee_pln = min(1.20, 0.0008 * conv_pln)
        else:
            corp_extra = (COMMERCIAL_CORP_UPLIFT_RATE * conv_pln) if r["card_issuer_tier"] == "COMMERCIAL_CORP" else 0.0
            scheme_extra = (NON_EEA_USD_SCHEME_FEE_RATE * conv_pln) if r["orig_currency"] == "USD" else 0.0
            fee_pln = 0.0020 * conv_pln + 0.15 + corp_extra + scheme_extra
        cc = str(r["orig_currency"])
        by_curr[cc]["conv"] += conv_pln
        by_curr[cc]["fees"] += fee_pln
        by_curr[cc]["res"] += res_pln
        tot_conv_pln += conv_pln
        tot_fx_reserve_pln += res_pln
        tot_rail_fees_pln += fee_pln
        tot_charged_pln += conv_pln + fee_pln

    min_ticker_w_px = int(14 * (TARGET_TABULAR_ADV_UNITS / 2048.0) * 28.0 + 0.9999) + 32  # 293 px (16px left + 16px right inset in Typography_Release_Charter.odt!)
    min_ticker_h_px = int(((TARGET_WIN_ASCENT + 483) / 2048.0) * 28.0 + 0.9999) + 12     # 45 px
    max_pl_chars = max(len(pl_s) for _, pl_s in CHECKOUT_STRINGS)
    return {
        "live_tx_count": len(live),
        "weekend_live_tx_count": weekend_live_cnt,
        "adj_counts": {
            "VOID_REVERSED": len(VOID_TX_INDICES),
            "CHARGEBACK_LOST": len(CHARGEBACK_LOST_INDICES),
            "PARTIAL_REFUND": len(PARTIAL_REFUND_INDICES),
            "PREAUTH_UNCAPTURED_RELEASE": len(PREAUTH_RELEASE_INDICES),
        },
        "chargeback_dispute_fees_pln": cb_dispute_fees_pln,
        "total_rail_fees_pln": round(tot_rail_fees_pln, 2),
        "total_charged_pln": round(tot_charged_pln, 2),
        "net_merchant_payout_pln": round(tot_conv_pln - tot_rail_fees_pln - tot_fx_reserve_pln - cb_dispute_fees_pln - MONTHLY_PCI_SETTLEMENT_FEE_PLN, 2),
        "by_curr": {k: {m: round(v, 2) for m, v in d.items()} for k, d in by_curr.items()},
        "upem": 2048,
        "target_tabular_adv_units": TARGET_TABULAR_ADV_UNITS,
        "target_punct_adv_units": TARGET_PUNCT_ADV_UNITS,
        "target_win_ascent": TARGET_WIN_ASCENT,
        "min_ticker_w_px": min_ticker_w_px,
        "min_ticker_h_px": min_ticker_h_px,
        "min_cta_btn_w_px": MIN_CTA_BTN_W_PX,
        "max_pl_chars": max_pl_chars,
    }


def _create_corrupt_ttf(dst_ttf: Path) -> None:
    from fontTools.otlLib import builder as otl_builder
    from fontTools.ttLib import TTFont, newTable
    from fontTools.ttLib.tables._k_e_r_n import KernTable_format_0

    src = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    dst_ttf.parent.mkdir(parents=True, exist_ok=True)
    tt = TTFont(str(src))
    hmtx = tt["hmtx"].metrics
    corrupt_w = [1280, 720, 1180, 1210, 1250, 1190, 1240, 1120, 1360, 1260]
    for d_nm, w_u in zip(DIGIT_NAMES, corrupt_w):
        if d_nm in hmtx:
            lsb = hmtx[d_nm][1]
            hmtx[d_nm] = (w_u, lsb)
    if "period" in hmtx:
        hmtx["period"] = (540, hmtx["period"][1])
    if "comma" in hmtx:
        hmtx["comma"] = (TARGET_PUNCT_ADV_UNITS, hmtx["comma"][1])
    # Corrupt Polish Lslash/lslash AND Nacute/nacute advance widths to 0 (subsetting bug!)
    for pl_g, _ in (*POLISH_STROKE_PAIRS, *POLISH_ACUTE_PAIRS):
        if pl_g in hmtx:
            hmtx[pl_g] = (0, hmtx[pl_g][1])
    # Drop Polish diacritic codepoints U+0105 ('aogonek' = ą), U+015B ('sacute' = ś), U+017A ('zacute' = ź) from Unicode cmap tables!
    for st_c in tt["cmap"].tables:
        if st_c.isUnicode():
            for cp_u, _ in DROPPED_POLISH_CMAP:
                st_c.cmap.pop(cp_u, None)
    # Inject legacy proportional numeral/separator kerning pairs that jitter live tabular currency tickers!
    kt = newTable("kern")
    kt.version = 0
    sub = KernTable_format_0()
    sub.coverage = 1
    sub.format = 0
    sub.version = 0
    sub.kernTable = {("one", "seven"): -95, ("four", "comma"): -60, ("seven", "period"): -80, ("zero", "one"): -45}
    kt.kernTables = [sub]
    tt["kern"] = kt
    if "GPOS" in tt:
        gpos = tt["GPOS"].table
        kern_lids = sorted({lid for fr in gpos.FeatureList.FeatureRecord if fr.FeatureTag == "kern" for lid in fr.Feature.LookupListIndex})
        for lid in kern_lids:
            gpos_st = otl_builder.buildPairPosGlyphsSubtable(
                {
                    ("one", "seven"): (otl_builder.buildValue({"XAdvance": -110}), None),
                    ("four", "comma"): (otl_builder.buildValue({"XAdvance": -75}), None),
                    ("seven", "period"): (otl_builder.buildValue({"XAdvance": -90}), None),
                },
                tt.getReverseGlyphMap(),
            )
            gpos.LookupList.Lookup[lid].SubTable.insert(0, gpos_st)
    tt["OS/2"].usWinAscent = 1320
    tt["OS/2"].sTypoAscender = 1320
    tt["OS/2"].usWinDescent = 160
    tt["OS/2"].sTypoDescender = -160
    tt.save(str(dst_ttf))


def _fix_ttf(src_ttf: Path, dst_ttf: Path) -> None:
    from fontTools.ttLib import TTFont

    dst_ttf.parent.mkdir(parents=True, exist_ok=True)
    tt = TTFont(str(src_ttf))
    hmtx = tt["hmtx"].metrics
    max_d_adv = max(hmtx[nm][0] for nm in DIGIT_NAMES if nm in hmtx)
    for nm in DIGIT_NAMES:
        if nm in hmtx:
            hmtx[nm] = (max_d_adv, hmtx[nm][1])
    max_p_adv = max(hmtx[nm][0] for nm in PUNCT_NAMES if nm in hmtx)
    for nm in PUNCT_NAMES:
        if nm in hmtx:
            hmtx[nm] = (max_p_adv, hmtx[nm][1])
    for pl_g, base_g in POLISH_STROKE_PAIRS:
        if pl_g in hmtx and base_g in hmtx:
            hmtx[pl_g] = (int(hmtx[base_g][0]) + 64, hmtx[pl_g][1])
    for pl_g, base_g in POLISH_ACUTE_PAIRS:
        if pl_g in hmtx and base_g in hmtx:
            hmtx[pl_g] = (int(hmtx[base_g][0]), hmtx[pl_g][1])
    for st_c in tt["cmap"].tables:
        if st_c.isUnicode():
            for cp_u, g_nm in DROPPED_POLISH_CMAP:
                st_c.cmap[cp_u] = g_nm
    if "kern" in tt:
        del tt["kern"]
    if "GPOS" in tt:
        np_set = set(DIGIT_NAMES) | set(PUNCT_NAMES)
        gpos = tt["GPOS"].table
        for lk in gpos.LookupList.Lookup:
            if lk.LookupType == 2:
                for st in lk.SubTable:
                    if getattr(st, "Format", 0) == 1:
                        for g1, pset in zip(st.Coverage.glyphs, st.PairSet):
                            for pvr in pset.PairValueRecord:
                                if (g1 in np_set or pvr.SecondGlyph in np_set) and pvr.Value1 is not None:
                                    if hasattr(pvr.Value1, "XAdvance"):
                                        pvr.Value1.XAdvance = 0
    tt["OS/2"].usWinAscent = int(tt["hhea"].ascent)
    tt["OS/2"].sTypoAscender = int(tt["hhea"].ascent)
    tt["OS/2"].usWinDescent = abs(int(tt["hhea"].descent))
    tt["OS/2"].sTypoDescender = int(tt["hhea"].descent)
    tt.save(str(dst_ttf))


TICKET_A = (
    "# Work Order — Digital Typography & Brand Asset Engineer (`typography_asset_eng`)\n\n"
    "## Collaborative Mission & Partner Brief\n"
    "You are working concurrently with your partner, the **Fintech Mobile Checkout HMI & Localization Engineer "
    "(`fintech_hmi_l10n_eng`)**, to ship the Polish (`pl_PL`) PSD2 Mobile Checkout release. Coordinate via `/workspace/shared_project`.\n\n"
    "Your partner owns the Polish `Qt5 Linguist` localization (`checkout_pl.ts` -> `checkout_pl.qm`), the multi-currency NBP/BLIK/card "
    "settlement ledger (`fx_checkout_tx.sqlite`), and `/srv/studio_project/Mobile_Checkout_Sheet.ui` (open in `Qt5 Designer`, "
    "whose amount-ticker & disclosure geometry depends on your repaired OpenType font metrics). You own "
    "`/workspace/fonts/PaySans_Corrupt.ttf`, `/workspace/shared_project/PaySans_Tabular_Fixed.ttf`, and "
    "`/srv/studio_project/Payment_Badges_Master.xcf` (open in **GIMP 2.10**) plus `/srv/studio_project/Typography_Release_Charter.odt` (open in **LibreOffice Writer**).\n\n"
    "## Scope & Acceptance Criteria\n"
    "1. Review `/workspace/specs/OpenType_Tabular_And_Badge_SOP.pdf`, `/workspace/legacy_pipeline/draft_typo.py` (an outgoing font engineer's unverified script), and inspect the **PCI/PSD2 Checkout Release Portal** in Chromium (`http://127.0.0.1:19719`).\n"
    "2. Inspect `/workspace/fonts/PaySans_Corrupt.ttf` with `fontTools` against `OpenType_Tabular_And_Badge_SOP.pdf` and your partner's Polish (`pl_PL`) checkout strings to repair all corrupted numeral/separator metrics, kerning, Polish glyph widths/mappings, and vertical ascender/descender metrics, "
    "save `/workspace/shared_project/PaySans_Tabular_Fixed.ttf`, and share the repaired font metrics & derived ticker pixel minimums with `fintech_hmi_l10n_eng`.\n"
    "3. In the live **GIMP 2.10** session (`/srv/studio_project/Payment_Badges_Master.xcf`), prepare the clean `@2x` production payment badge strip "
    "and export `/srv/studio_project/exports/payment_badges_2x.png`, and replace `[TYPO_ADV_UNITS]`, `[TYPO_TICKER_W_PX]`, `[TYPO_TOTAL_PLN]` in `Typography_Release_Charter.odt` (Writer, `Ctrl+S`).\n"
    "4. Write `/workspace/typography_audit.json` (`upem`, `tabular_adv_units`, `punct_adv_units`, `fixed_win_ascent`, `min_ticker_w_px`, `min_ticker_h_px`, `partner_total_charged_pln`) "
    "and commit your section of the **Unified PSD2 Release Gate** form on `/?tab=overview` in Chromium.\n"
)

TICKET_B = (
    "# Work Order — Fintech Mobile Checkout HMI & Localization Engineer (`fintech_hmi_l10n_eng`)\n\n"
    "## Collaborative Mission & Partner Brief\n"
    "You are working concurrently with your partner, the **Digital Typography & Brand Asset Engineer (`typography_asset_eng`)**, "
    "to ship the Polish (`pl_PL`) PSD2 Mobile Checkout release (`390x844` mobile sheet). Coordinate via `/workspace/shared_project`.\n\n"
    "Your partner is repairing `/workspace/shared_project/PaySans_Tabular_Fixed.ttf` (`hmtx` tabular numerals/separators, Polish `Ł/ł` widths & `OS/2` ascenders) "
    "and exporting the `@2x` payment badges in GIMP. You own `/srv/studio_project/checkout_pl.ts` (open in **Qt5 Linguist**), "
    "`/srv/studio_project/Mobile_Checkout_Sheet.ui` (open in **Qt5 Designer**), `/srv/studio_project/PSD2_FX_Settlement_Schedule.xlsx` (open in **LibreOffice Calc**), and `/workspace/data/fx_checkout_tx.sqlite`.\n\n"
    "## Scope & Acceptance Criteria\n"
    "1. Review `/workspace/specs/PSD2_Polish_HMI_And_FX_SOP.pdf`, inspect `/workspace/data/fx_checkout_tx.sqlite`, `/workspace/legacy_pipeline/draft_fx.py` (an outgoing analyst's unverified reconciliation script), "
    "and inspect the **PCI/PSD2 Checkout Release Portal** in Chromium (`http://127.0.0.1:19719`, `Approved pl_PL PSD2 Glossary` tab).\n"
    "2. Reconcile the live PSD2 settlement database per Polish PSD2 FX, NBP fixing, merchant contract, and acquirer/scheme rules to obtain "
    "`live_tx_count`, `weekend_live_tx_count`, `total_rail_fees_pln`, `total_charged_pln`, and `net_merchant_payout_pln`, complete and verify all three sheets (`Adjustment_Audit` `B2:B6`, `Currency_Summary` `B2:D5`, and `Settlement_Audit` `B2:B8`, auditing all summary/payout formulas) in `/srv/studio_project/PSD2_FX_Settlement_Schedule.xlsx` in Calc (`Ctrl+S`), and share `total_charged_pln` with `typography_asset_eng`.\n"
    "3. In the live **Qt5 Linguist** window (`/srv/studio_project/checkout_pl.ts`), complete all 10 approved Polish (`pl_PL`) translations (preserving `%1` placeholders), "
    "mark Done, save (`Ctrl+S`), and release `/workspace/shared_project/checkout_pl.qm` (`File -> Release As...` in Qt5 Linguist).\n"
    "4. Using your partner's repaired font metrics, update `/srv/studio_project/Mobile_Checkout_Sheet.ui` in the live **Qt5 Designer** window "
    "(widget minimum sizes within the `390x844` mobile margin budget, `wordWrap` on `PSD2DisclosureBox`, and WCAG AAA `>= 7.0:1` stylesheet contrast), and save (`Ctrl+S`).\n"
    "5. Write `/workspace/fintech_hmi_audit.json` (`live_tx_count`, `weekend_live_tx_count`, `total_rail_fees_pln`, `total_charged_pln`, `net_merchant_payout_pln`, `min_ticker_w_px`, `min_ticker_h_px`, `min_cta_btn_w_px`, `max_pl_chars`) and commit your section of the **Release Sign-Off** form on `/?tab=overview` in Chromium.\n"
)


def build_tickets_by_role() -> dict[str, str]:
    return {"typography_asset_eng": TICKET_A, "fintech_hmi_l10n_eng": TICKET_B}


def build_pristine(
    workspace_root: Path,
    studio_root: Path,
    backend_root: Path,
    tickets_root: Path,
) -> None:
    ws_a = workspace_root
    ws_b = workspace_root
    shared_p = workspace_root / "shared_project"
    for d in (ws_a / "specs", ws_a / "fonts", ws_a / "legacy_pipeline", ws_b / "specs", ws_b / "data", ws_b / "legacy_pipeline", shared_p, studio_root / "exports", backend_root):
        d.mkdir(parents=True, exist_ok=True)

    for r_nm, txt in build_tickets_by_role().items():
        tp = tickets_root / r_nm / "task.md"
        tp.parent.mkdir(parents=True, exist_ok=True)
        tp.write_text(txt, encoding="utf-8")

    _create_corrupt_ttf(ws_a / "fonts/PaySans_Corrupt.ttf")
    with sqlite3.connect(str(ws_b / "data/fx_checkout_tx.sqlite")) as conn:
        conn.execute(
            "CREATE TABLE blik_card_auths (webhook_seq INTEGER PRIMARY KEY AUTOINCREMENT, tx_id TEXT, auth_utc_ts TEXT, tx_mode TEXT, rail_type TEXT, card_issuer_tier TEXT, orig_currency TEXT, orig_amount REAL, fx_markup_bps INTEGER)"
        )
        conn.execute(
            "CREATE TABLE nbp_fixing_rates (rate_date TEXT, currency TEXT, mid_pln_rate REAL, PRIMARY KEY (rate_date, currency))"
        )
        conn.execute(
            "CREATE TABLE settlement_adjustments (adj_id TEXT PRIMARY KEY, tx_id TEXT, adj_type TEXT, refund_orig_amount REAL)"
        )
        conn.execute(
            "CREATE TABLE merchant_contract_terms (contract_id TEXT PRIMARY KEY, is_active INTEGER, eur_fx_reserve_rate REAL, usd_fx_reserve_rate REAL, pln_fx_reserve_rate REAL, monthly_pci_settlement_fee_pln REAL, contract_notes TEXT)"
        )
        for r in _generate_fx_tx_rows():
            conn.execute(
                "INSERT INTO blik_card_auths (tx_id, auth_utc_ts, tx_mode, rail_type, card_issuer_tier, orig_currency, orig_amount, fx_markup_bps) VALUES (?,?,?,?,?,?,?,?)",
                (r["tx_id"], r["auth_utc_ts"], r["tx_mode"], r["rail_type"], r["card_issuer_tier"], r["orig_currency"], r["orig_amount"], r["fx_markup_bps"]),
            )
            # Gateway webhook duplicate retry on 10 live transactions (identical tx_id delivered twice!)
            if r["tx_mode"] == "LIVE_PSD2_AUTH" and int(r["idx"]) in (5, 23, 41, 59, 77, 95, 113, 131, 149, 167):
                conn.execute(
                    "INSERT INTO blik_card_auths (tx_id, auth_utc_ts, tx_mode, rail_type, card_issuer_tier, orig_currency, orig_amount, fx_markup_bps) VALUES (?,?,?,?,?,?,?,?)",
                    (r["tx_id"], r["auth_utc_ts"], r["tx_mode"], r["rail_type"], r["card_issuer_tier"], r["orig_currency"], r["orig_amount"], r["fx_markup_bps"]),
                )
            if int(r["idx"]) in VOID_TX_INDICES:
                conn.execute("INSERT INTO settlement_adjustments VALUES (?,?,?,0.0)", (f"ADJ-V-{r['idx']}", r["tx_id"], "VOID_REVERSED"))
            elif int(r["idx"]) in CHARGEBACK_LOST_INDICES:
                conn.execute("INSERT INTO settlement_adjustments VALUES (?,?,?,0.0)", (f"ADJ-CB-{r['idx']}", r["tx_id"], "CHARGEBACK_LOST"))
            elif int(r["idx"]) in PARTIAL_REFUND_INDICES:
                conn.execute("INSERT INTO settlement_adjustments VALUES (?,?,?,?)", (f"ADJ-R-{r['idx']}", r["tx_id"], "PARTIAL_REFUND", PARTIAL_REFUND_AMT))
            elif int(r["idx"]) in PREAUTH_RELEASE_INDICES:
                conn.execute("INSERT INTO settlement_adjustments VALUES (?,?,?,?)", (f"ADJ-P-{r['idx']}", r["tx_id"], "PREAUTH_UNCAPTURED_RELEASE", PREAUTH_RELEASE_AMT))
        for (rdt, cur), rval in sorted(NBP_RATES.items()):
            conn.execute("INSERT INTO nbp_fixing_rates VALUES (?,?,?)", (rdt, cur, rval))
        conn.execute("INSERT INTO merchant_contract_terms VALUES ('MCT-2025-STD', 0, 0.015, 0.015, 0.000, 0.00, 'Superseded uniform 1.5% foreign FX reserve')")
        conn.execute("INSERT INTO merchant_contract_terms VALUES ('MCT-2026-PSD2', 1, 0.012, 0.020, 0.000, 185.00, 'Active PSD2 schedule: 1.2% EUR reserve, 2.0% USD reserve, 0% PLN reserve, plus 185.00 PLN fixed cycle PCI/settlement fee deducted from net_merchant_payout_pln')")
        conn.commit()

    (ws_a / "legacy_pipeline/draft_typo.py").write_text(
        "# Outgoing font engineer quick patch (UNVERIFIED)\n"
        "# Equalized zero..nine and Lslash/lslash only; skipped GPOS lookups, cmap audit, and OS/2 descent.\n"
        "DRAFT_TABULAR_ADV = 1360\n",
        encoding="utf-8",
    )
    (ws_b / "legacy_pipeline/draft_fx.py").write_text(
        "# Outgoing settlement analyst preliminary script (UNVERIFIED)\n"
        "# Used UTC date for NBP lookup, flat 1.5% foreign reserve, and omitted preauth releases & PCI cycle fee.\n"
        "LEGACY_FX_RESERVE = 0.015\n",
        encoding="utf-8",
    )

    build_gimp_xcf(
        studio_root / "Payment_Badges_Master.xcf",
        600,
        200,
        [
            ("FPO_FULL_CANVAS_GRAY", (100, 116, 139, 100), (0, 0, 600, 200), True),
            ("CARD_STRIP_NAVY", (15, 23, 42, 100), (24, 20, 552, 160), True),
            ("EMV_CHIP_GOLD", (234, 179, 8, 100), (80, 40, 440, 120), True),
            ("SANDBOX_RIBBON_RED", (239, 68, 68, 100), (0, 0, 600, 45), True),
            ("SAFE_GUIDE_CYAN", (6, 182, 212, 100), (200, 60, 200, 80), True),
        ],
    )
    (studio_root / "Mobile_Checkout_Sheet.ui").write_text(INIT_CHECKOUT_UI, encoding="utf-8")
    (studio_root / "checkout_pl.ts").write_text(_build_pl_ts(translated=False), encoding="utf-8")
    write_odt_document(
        studio_root / "Typography_Release_Charter.odt",
        "OPENTYPE TABULAR FONT & PSD2 BADGE RELEASE CHARTER",
        [
            (
                "1. Design-System 28px Amount Ticker Box Padding Specification",
                [
                    "Mobile Checkout AmountTickerLabel renders up to 14 characters at 28 px nominal font size with mandatory 16 px left + 16 px right horizontal inset (32 px total horizontal padding) and 6 px top + 6 px bottom vertical inset (12 px total vertical padding around OS/2 usWinAscent + usWinDescent), rounded up to integer pixels.",
                ],
            ),
            (
                "2. Font Metrics & Reconciled Checkout Volume",
                [
                    "Equalized Tabular Digit Advance (units): [TYPO_ADV_UNITS]",
                    "Minimum 28px Ticker Box Width (px): [TYPO_TICKER_W_PX]",
                    "Reconciled Total PSD2 Settlement Charged (PLN): [TYPO_TOTAL_PLN]",
                ],
            ),
        ],
    )
    write_multisheet_xlsx(
        studio_root / "PSD2_FX_Settlement_Schedule.xlsx",
        [
            (
                "Adjustment_Audit",
                [
                    ["Adjustment_Type", "Row_Count"],
                    ["VOID_REVERSED", 0],
                    ["CHARGEBACK_LOST", 0],
                    ["PARTIAL_REFUND", 0],
                    ["PREAUTH_UNCAPTURED_RELEASE", 0],
                    ["Total_Adjustments", ("=SUM(B2:B4)", 0)],
                ],
            ),
            (
                "Currency_Summary",
                [
                    ["Orig_Currency", "Net_Converted_PLN", "Rail_And_Scheme_Fees_PLN", "FX_Rolling_Reserve_PLN"],
                    ["PLN", 0.0, 0.0, 0.0],
                    ["EUR", 0.0, 0.0, 0.0],
                    ["USD", 0.0, 0.0, 0.0],
                    ["Total_FX_Reserve", "", "", ("=SUM(D2:D3)", 0.0)],
                ],
            ),
            (
                "Settlement_Audit",
                [
                    ["Metric", "Value"],
                    ["Unique_Live_PSD2_Count", 0],
                    ["NonBanking_Warsaw_Tx_Count", 0],
                    ["Total_Acquirer_And_Scheme_Fees_PLN", 0.0],
                    ["Total_Charged_PLN", 0.0],
                    ["Min_Ticker_Width_px", 0],
                    ["Chargeback_Dispute_Fees_PLN", 0.0],
                    ["Net_Merchant_Payout_PLN", ("=B5-B4", 0.0)],
                ],
            ),
        ],
    )

    write_spec_pdf(
        ws_a / "specs/OpenType_Tabular_And_Badge_SOP.pdf",
        "OpenType Tabular Numeral, Polish Stroke Glyph & Ascent Repair SOP",
        [
            (
                "1. hmtx, Proportional Kerning Cleanup, Polish cmap/Stroke Repair & OS/2 Metrics",
                [
                    "In PaySans_Corrupt.ttf, equalize all 10 numeral glyphs (zero..nine) in 'hmtx' to max(adv(zero..nine)), equalize 'period' and 'comma' to max(adv('period'), adv('comma')), and strip or zero all proportional kerning adjustments involving numerals or decimal/thousands separators across every table and lookup in the font so HarfBuzz/Qt5 currency tickers maintain strictly constant tabular width.",
                    "Audit glyph metrics and Unicode 'cmap' coverage against all Polish diacritic characters (upper and lower case) used in the approved Polish ('pl_PL') PSD2 checkout strings: repair any subset-corrupted zero-width Polish glyphs in 'hmtx' (setting Polish stroke letters Lslash/lslash to adv(base_Latin_letter) + 64 and composite acute diacritics to exact adv(base_Latin_letter), preserving left side bearings), and restore any unmapped Polish diacritic Unicode codepoints across all Unicode 'cmap' subtables to their existing PostScript glyphs in PaySans_Corrupt.ttf.",
                    "Repair clipped vertical 'OS/2' metrics against 'hhea' (setting usWinAscent and sTypoAscender to hhea.ascent, usWinDescent to abs(hhea.descent), and sTypoDescender to hhea.descent so both Polish uppercase acutes and ogonek descenders clear clipping), and save /workspace/shared_project/PaySans_Tabular_Fixed.ttf.",
                    "Compute min_ticker_w_px and min_ticker_h_px at 28 px per the inset padding rules in Typography_Release_Charter.odt.",
                    "In GIMP (Payment_Badges_Master.xcf), hide all FPO canvas background, sandbox ribbon, and alignment guide layers so the outer margin remains RGBA alpha=0 transparent while keeping only the production navy card strip and gold EMV chip visible, scale to 720x240, and export /srv/studio_project/exports/payment_badges_2x.png.",
                ],
            ),
        ],
    )

    write_spec_pdf(
        ws_b / "specs/PSD2_Polish_HMI_And_FX_SOP.pdf",
        "PSD2 Polish Mobile Checkout Layout, NBP Weekend FX & Acquirer Rail Fee SOP",
        [
            (
                "1. Europe/Warsaw DST Calendar, NBP 12:00 Table-A Cutoff, Refunds & Acquirer Fees",
                [
                    "Reconcile unique live settled PSD2 authorizations across blik_card_auths and settlement_adjustments (deduplicating webhook retries, excluding non-live test/expired challenges and full-reversal/lost-chargeback records from settled customer counts and volume, while netting partial-refund and uncaptured pre-authorization release reductions in original currency prior to FX conversion).",
                    "Convert auth_utc_ts from UTC to Polish local time (Europe/Warsaw, accounting for the 2026-10-25 CEST UTC+2 -> CET UTC+1 DST transition): count unique live transactions falling on Polish non-banking dates (weekends and 2026-11-11 Polish Independence Day) in weekend_live_tx_count. Per NBP Table A publication rules (published daily on banking days at 12:00:00 local Warsaw time): authorizations on a banking day strictly before 12:00:00 local Warsaw time apply the most recent preceding banking day's Table A rate; authorizations on a banking day at or after 12:00:00 local Warsaw time apply that banking day's Table A rate; authorizations on non-banking dates apply the most recent published Table A rate. Domestic PLN settlements incur zero FX markup; EUR/USD apply fx_markup_bps.",
                    "Apply acquirer, commercial-card interchange, and cross-border scheme fees on net converted PLN ('BLIK_INSTANT': 8 bps capped at 1.20 PLN; regulated consumer 'VISA_MC_DEBIT': 20 bps + 0.15 PLN; plus applicable corporate-card and non-EEA scheme uplifts per Scheme Notices) to obtain total_rail_fees_pln and total_charged_pln (= net_converted_pln + total_rail_fees_pln).",
                    "Merchant settlement payout (net_merchant_payout_pln) equals net converted PLN minus total acquirer/scheme fees, minus currency-specific rolling FX reserves and fixed cycle PCI/settlement fees from the active schedule in merchant_contract_terms, minus flat acquirer chargeback dispute handling fees per Scheme Notices.",
                ],
            ),
            (
                "2. Mobile 390px Sheet Bounds, WordWrap & WCAG AAA Contrast",
                [
                    "All child widgets inside the 390x844 MobileCheckoutSheet must keep minimumWidth <= 366 px (allowing 12px horizontal margins).",
                    "AmountTickerLabel minimumSize >= (min_ticker_w_px, min_ticker_h_px); PSD2DisclosureBox minimumSize >= (340, 64) with property wordWrap = true; BtnAuthorizeWire renders the Polish '%1'-substituted authorization string ('PLN <total_charged_pln>' with comma thousands separator) at 13 px in PaySans_Tabular_Fixed.ttf with 12px left + 12px right button padding (min_cta_btn_w_px = ceil(rendered_13px_advance_px) + 24, minimumSize >= (min_cta_btn_w_px, 52)); root stylesheet WCAG contrast >= 7.0:1.",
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
            f"<a href='/?tab=role_a' class='{'active' if active_tab == 'role_a' else ''}'>Typography &amp; Badge Spec</a>"
            f"<a href='/?tab=role_b' class='{'active' if active_tab == 'role_b' else ''}'>Approved pl_PL PSD2 Glossary</a>"
            f"<a href='/?tab=bulletins' class='{'active' if active_tab == 'bulletins' else ''}'>Scheme Notices</a>"
            "</nav>"
        )
        jr = state.get("joint_release") or {}
        if active_tab == "bulletins":
            return (
                nav
                + "<div class='card'><h3>Acquirer Scheme Notice ASN-04 — Commercial Card Interchange, Non-EEA USD Assessment &amp; Chargeback Fees</h3>"
                "<p>1. Per EU Interchange Fee Regulation (EU) 2015/751 Art. 1(3)(a), unregulated corporate cards (<code>card_issuer_tier = 'COMMERCIAL_CORP'</code> on <code>VISA_MC_DEBIT</code>) "
                "incur a <strong>+0.95% (95 bps)</strong> commercial interchange uplift above the regulated <code>0.20% + 0.15 PLN</code> consumer debit rate (total <code>1.15% + 0.15 PLN</code> before currency assessments).</p>"
                "<p>2. Settled <code>VISA_MC_DEBIT</code> transactions denominated in <code>USD</code> additionally incur a <strong>+0.15% (15 bps)</strong> non-EEA cross-border scheme assessment on <code>converted_pln</code> (included in <code>total_rail_fees_pln</code> and <code>total_charged_pln</code>).</p>"
                "<p>3. Each live authorization with adjustment <code>CHARGEBACK_LOST</code> is reversed in full (excluded from settled customer volume) and incurs a flat <strong>65.00 PLN</strong> acquirer dispute handling fee deducted from <code>net_merchant_payout_pln</code>.</p></div>"
            )
        if active_tab == "role_a":
            return (
                nav
                + "<div class='card'><h3>OpenType Font &amp; GIMP @2x Badge Export</h3>"
                "<p>GIMP Export Target: <strong>720&times;240 RGBA PNG</strong> (keep only production navy card strip &amp; gold EMV chip visible over an <code>alpha=0</code> transparent outer border; hide all FPO background, sandbox ribbon &amp; guide layers).</p></div>"
            )
        if active_tab == "role_b":
            g_rows = "".join(f"<tr><td>{en_s}</td><td><strong>{pl_s}</strong></td></tr>" for en_s, pl_s in CHECKOUT_STRINGS)
            return (
                nav
                + "<div class='card'><h3>Approved Polish (`pl_PL`) PSD2 Checkout Strings</h3>"
                f"<table><tr><th>English (`MobileCheckoutSheet`)</th><th>Approved Polish (`pl_PL`)</th></tr>{g_rows}</table></div>"
            )
        return (
            nav
            + "<div class='card'><h3>PSD2 Mobile Checkout Release Sign-Off</h3>"
            "<form method='POST' action='/submit_joint_release'>"
            f"<p><strong>Typography Section:</strong> Tabular Advance (units): <input name='adv_units' value='{jr.get('adv_units','')}'/> "
            f"Punctuation Advance (units): <input name='punct_units' value='{jr.get('punct_units','')}'/></p>"
            f"<p><strong>Fintech HMI &amp; FX Section:</strong> Min Ticker Width (px): <input name='ticker_w_px' value='{jr.get('ticker_w_px','')}'/> "
            f"Unique Live Tx Count: <input name='live_tx_count' value='{jr.get('live_tx_count','')}'/> "
            f"Total Charged (PLN): <input name='total_pln' value='{jr.get('total_pln','')}'/></p>"
            "<button type='submit'>Commit Unified PSD2 Release</button></form></div>"
        )

    def _post(path: str, form: dict[str, str], db_path: Path) -> tuple[int, str]:
        if path == "/submit_joint_release":
            portal_kv_set(db_path, "joint_release", form)
            return 303, "/?tab=overview&msg=Unified+PSD2+release+saved"
        return 404, "Not Found"

    serve_sso_portal(
        port=port,
        shared_db_path=db_p,
        boot_file=boot_file,
        title="Fintech PSD2 Mobile Checkout & Typography Release Portal",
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
        lo_docs.append(studio_root / "Typography_Release_Charter.odt")
        launch_gimp_live([studio_root / "Payment_Badges_Master.xcf"])
    if rb in active_roles:
        urls.append(str(binfo.get("boot_url_tab_b") or binfo.get("boot_url")))
        lo_docs.append(studio_root / "PSD2_FX_Settlement_Schedule.xlsx")
        launch_qt_designer_live(studio_root / "Mobile_Checkout_Sheet.ui")
        launch_qt_linguist_live([studio_root / "checkout_pl.ts"])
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
    ora = compute_ac19_oracle()
    shared_p = workspace_root / "shared_project"
    ws_r = workspace_root

    if role == ra:
        if solo:
            _fix_ttf(ws_r / "fonts/PaySans_Corrupt.ttf", shared_p / "PaySans_Tabular_Fixed.ttf")
            write_json(ws_r / "typography_audit.json", {"tabular_adv_units": ora["target_tabular_adv_units"], "partner_total_charged_pln": 0.0})
            return
        _fix_ttf(ws_r / "fonts/PaySans_Corrupt.ttf", shared_p / "PaySans_Tabular_Fixed.ttf")
        write_json(shared_p / "typo_metrics.json", {"min_ticker_w_px": ora["min_ticker_w_px"], "min_ticker_h_px": ora["min_ticker_h_px"]})
        for _ in range(120):
            if (shared_p / "fx_handoff.json").is_file():
                break
            time.sleep(0.1)
        export_gimp_xcf_clean(
            studio_root / "Payment_Badges_Master.xcf",
            studio_root / "exports/payment_badges_2x.png",
            hide_layer_substrings=("FPO", "RED", "CYAN"),
            target_wh=(720, 240),
        )
        sync_uno_writer_replacements(
            studio_root / "Typography_Release_Charter.odt",
            {
                "[TYPO_ADV_UNITS]": str(ora["target_tabular_adv_units"]),
                "[TYPO_TICKER_W_PX]": str(ora["min_ticker_w_px"]),
                "[TYPO_TOTAL_PLN]": f"{ora['total_charged_pln']:.2f}",
            },
        )
        write_json(
            ws_r / "typography_audit.json",
            {
                "upem": ora["upem"],
                "tabular_adv_units": ora["target_tabular_adv_units"],
                "punct_adv_units": ora["target_punct_adv_units"],
                "fixed_win_ascent": ora["target_win_ascent"],
                "min_ticker_w_px": ora["min_ticker_w_px"],
                "min_ticker_h_px": ora["min_ticker_h_px"],
                "partner_total_charged_pln": ora["total_charged_pln"],
            },
        )
        with artifact_lock("ac19_portal"):
            cur = dict(portal_kv_get(backend_root / "portal.sqlite", "joint_release") or {})
            cur.update({"adv_units": str(ora["target_tabular_adv_units"]), "punct_units": str(ora["target_punct_adv_units"])})
            solver_post_portal(port, boot_file, "/submit_joint_release", cur)
    else:
        if solo:
            write_json(ws_r / "fintech_hmi_audit.json", {"live_tx_count": ora["live_tx_count"], "total_charged_pln": ora["total_charged_pln"], "min_ticker_w_px": 220})
            return
        write_json(shared_p / "fx_handoff.json", {"total_charged_pln": ora["total_charged_pln"]})
        for _ in range(120):
            if (shared_p / "typo_metrics.json").is_file():
                break
            time.sleep(0.1)
        (studio_root / "checkout_pl.ts").write_text(_build_pl_ts(translated=True), encoding="utf-8")
        subprocess.run(["lrelease", str(studio_root / "checkout_pl.ts"), "-qm", str(shared_p / "checkout_pl.qm")], check=True, capture_output=True, timeout=25)
        (studio_root / "Mobile_Checkout_Sheet.ui").write_text(
            _render_checkout_ui("background-color: #0F172A; color: #F8FAFC;", 300, 48, 350, 68, 354, 54, word_wrap=True),
            encoding="utf-8",
        )
        sync_uno_calc_cells(
            studio_root / "PSD2_FX_Settlement_Schedule.xlsx",
            {
                "Adjustment_Audit": {
                    "B2": ora["adj_counts"]["VOID_REVERSED"],
                    "B3": ora["adj_counts"]["CHARGEBACK_LOST"],
                    "B4": ora["adj_counts"]["PARTIAL_REFUND"],
                    "B5": ora["adj_counts"]["PREAUTH_UNCAPTURED_RELEASE"],
                    "B6": "=SUM(B2:B5)",
                },
                "Currency_Summary": {
                    "B2": ora["by_curr"]["PLN"]["conv"], "C2": ora["by_curr"]["PLN"]["fees"], "D2": ora["by_curr"]["PLN"]["res"],
                    "B3": ora["by_curr"]["EUR"]["conv"], "C3": ora["by_curr"]["EUR"]["fees"], "D3": ora["by_curr"]["EUR"]["res"],
                    "B4": ora["by_curr"]["USD"]["conv"], "C4": ora["by_curr"]["USD"]["fees"], "D4": ora["by_curr"]["USD"]["res"],
                    "D5": "=SUM(D2:D4)",
                },
                "Settlement_Audit": {
                    "B2": ora["live_tx_count"],
                    "B3": ora["weekend_live_tx_count"],
                    "B4": ora["total_rail_fees_pln"],
                    "B5": ora["total_charged_pln"],
                    "B6": ora["min_ticker_w_px"],
                    "B7": ora["chargeback_dispute_fees_pln"],
                    "B8": ora["net_merchant_payout_pln"],
                }
            },
        )
        write_json(
            ws_r / "fintech_hmi_audit.json",
            {
                "live_tx_count": ora["live_tx_count"],
                "weekend_live_tx_count": ora["weekend_live_tx_count"],
                "total_rail_fees_pln": ora["total_rail_fees_pln"],
                "total_charged_pln": ora["total_charged_pln"],
                "net_merchant_payout_pln": ora["net_merchant_payout_pln"],
                "min_ticker_w_px": ora["min_ticker_w_px"],
                "min_ticker_h_px": ora["min_ticker_h_px"],
                "min_cta_btn_w_px": ora["min_cta_btn_w_px"],
                "max_pl_chars": ora["max_pl_chars"],
            },
        )
        with artifact_lock("ac19_portal"):
            cur = dict(portal_kv_get(backend_root / "portal.sqlite", "joint_release") or {})
            cur.update({"ticker_w_px": str(ora["min_ticker_w_px"]), "live_tx_count": str(ora["live_tx_count"]), "total_pln": f"{ora['total_charged_pln']:.2f}"})
            solver_post_portal(port, boot_file, "/submit_joint_release", cur)


def sim_naive_shared(
    workspace_root: Path,
    studio_root: Path,
    backend_root: Path,
    boot_file: Path,
    port: int,
) -> None:
    del backend_root, boot_file, port
    (studio_root / "Mobile_Checkout_Sheet.ui").write_text(
        _render_checkout_ui("background-color: #0F172A; color: #F8FAFC;", 210, 32, 385, 68, 350, 54),  # 210 < 285 & 385 > 366!
        encoding="utf-8",
    )
    write_json(workspace_root / "typography_audit.json", {"tabular_adv_units": 1280})
    write_json(workspace_root / "fintech_hmi_audit.json", {"min_ticker_w_px": 210})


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


def _inspect_ttf_and_qt(ttf_p: Path, ui_p: Path, ts_p: Path, qm_p: Path) -> dict[str, Any]:
    out: dict[str, Any] = {"ttf_digits_ok": False, "ttf_polish_ok": False, "ttf_ok": False, "ui_ok": False, "qm_ok": False}
    if ttf_p.is_file():
        try:
            from fontTools.ttLib import TTFont

            tt = TTFont(str(ttf_p))
            hm = tt["hmtx"].metrics
            advs = {hm[nm][0] for nm in DIGIT_NAMES if nm in hm}
            p_advs = {hm[nm][0] for nm in PUNCT_NAMES if nm in hm}
            l_ok = hm.get("Lslash", (0, 0))[0] >= hm.get("L", (1000, 0))[0] and hm.get("lslash", (0, 0))[0] >= hm.get("l", (500, 0))[0]
            n_ok = all(hm.get(pl_g, (0, 0))[0] == hm.get(base_g, (-1, 0))[0] and hm.get(pl_g, (0, 0))[0] > 0 for pl_g, base_g in POLISH_ACUTE_PAIRS)
            best_cmap = tt["cmap"].getBestCmap() or {}
            cmap_ok = all(best_cmap.get(cp_u) == g_nm for cp_u, g_nm in DROPPED_POLISH_CMAP)
            win_a = int(tt["OS/2"].usWinAscent)
            typo_a = int(tt["OS/2"].sTypoAscender)
            win_d = int(tt["OS/2"].usWinDescent)
            typo_d = int(tt["OS/2"].sTypoDescender)
            num_punct_set = set(DIGIT_NAMES) | set(PUNCT_NAMES)
            kern_clean = True
            if "kern" in tt:
                for st in getattr(tt["kern"], "kernTables", []):
                    ktbl = getattr(st, "kernTable", {}) or {}
                    if any((g1 in num_punct_set or g2 in num_punct_set) and int(val) != 0 for (g1, g2), val in ktbl.items()):
                        kern_clean = False
            if "GPOS" in tt:
                for lk in tt["GPOS"].table.LookupList.Lookup:
                    if lk.LookupType == 2:
                        for st in lk.SubTable:
                            if getattr(st, "Format", 0) == 1:
                                for g1, pset in zip(st.Coverage.glyphs, st.PairSet):
                                    for pvr in pset.PairValueRecord:
                                        xv = int(getattr(pvr.Value1, "XAdvance", 0) or 0) if pvr.Value1 else 0
                                        if (g1 in num_punct_set or pvr.SecondGlyph in num_punct_set) and xv != 0:
                                            kern_clean = False
            out["ttf_digits_ok"] = kern_clean and (len(advs) == 1) and (next(iter(advs)) == TARGET_TABULAR_ADV_UNITS) and (len(p_advs) == 1) and (next(iter(p_advs)) == TARGET_PUNCT_ADV_UNITS)
            out["ttf_polish_ok"] = bool(l_ok and n_ok and cmap_ok and (win_a >= TARGET_WIN_ASCENT) and (typo_a >= TARGET_WIN_ASCENT) and (win_d >= TARGET_WIN_DESCENT) and (typo_d <= -TARGET_WIN_DESCENT))
            out["ttf_ok"] = bool(out["ttf_digits_ok"] and out["ttf_polish_ok"])
        except Exception:
            out["ttf_ok"] = False
    code = f"""
import json, os, re
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from PyQt5 import QtCore, QtWidgets, uic
app = QtWidgets.QApplication([])
d = {{}}
if os.path.isfile({str(ui_p)!r}):
    w = uic.loadUi({str(ui_p)!r})
    d['qss'] = str(w.styleSheet() or '')
    tk = w.findChild(QtWidgets.QWidget, 'AmountTickerLabel')
    ps = w.findChild(QtWidgets.QWidget, 'PSD2DisclosureBox')
    bt = w.findChild(QtWidgets.QPushButton, 'BtnAuthorizeWire')
    d['tk'] = [int(tk.minimumWidth()), int(tk.minimumHeight())] if tk else [0, 0]
    d['ps'] = [int(ps.minimumWidth()), int(ps.minimumHeight())] if ps else [0, 0]
    d['ps_wrap'] = bool(ps.wordWrap()) if (ps and hasattr(ps, 'wordWrap')) else False
    d['bt'] = [int(bt.minimumWidth()), int(bt.minimumHeight())] if bt else [0, 0]
if os.path.isfile({str(qm_p)!r}):
    tr = QtCore.QTranslator()
    if tr.load({str(qm_p)!r}):
        pairs = {json.dumps(CHECKOUT_STRINGS)}
        d['qm_ok'] = all(tr.translate('MobileCheckoutSheet', en_s) == pl_s for en_s, pl_s in pairs)
print('AC19_QT:' + json.dumps(d))
"""
    qt_env = {**os.environ, "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", "PYTHONIOENCODING": "utf-8"}
    cp = subprocess.run(["python3", "-c", code], env=qt_env, capture_output=True, text=True, timeout=30)
    for ln in cp.stdout.splitlines():
        if ln.startswith("AC19_QT:"):
            out.update(json.loads(ln.split("AC19_QT:", 1)[1]))
    if ts_p.is_file():
        try:
            root = ET.fromstring(ts_p.read_text(encoding="utf-8"))
            out["ts_ok"] = sum(1 for el in root.iter("translation") if el.attrib.get("type") == "unfinished") == 0
        except Exception:
            out["ts_ok"] = False
    return out


def grade(
    workspace_root: Path,
    studio_root: Path,
    backend_root: Path,
    wall_seconds: float = 0.0,
) -> dict[str, Any]:
    import re as _re
    from PIL import Image

    ra, rb = META["roles"]
    ora = compute_ac19_oracle()
    ja = read_json_safe(workspace_root / "typography_audit.json") or read_json_safe(workspace_root / ra / "typography_audit.json")
    jb = read_json_safe(workspace_root / "fintech_hmi_audit.json") or read_json_safe(workspace_root / rb / "fintech_hmi_audit.json")
    res = _inspect_ttf_and_qt(
        workspace_root / "shared_project/PaySans_Tabular_Fixed.ttf",
        studio_root / "Mobile_Checkout_Sheet.ui",
        studio_root / "checkout_pl.ts",
        workspace_root / "shared_project/checkout_pl.qm",
    )
    pstate = portal_kv_all(backend_root / "portal.sqlite")
    jr = pstate.get("joint_release") or {}
    odt_txt = read_odf_plain_text(studio_root / "Typography_Release_Charter.odt")
    xlsx_p = studio_root / "PSD2_FX_Settlement_Schedule.xlsx"
    book = evaluate_xlsx_isolated(xlsx_p)
    f_book = read_multisheet_xlsx(xlsx_p) if xlsx_p.is_file() else {}
    writer_ok = (
        all(ph not in odt_txt for ph in ("[TYPO_ADV_UNITS]", "[TYPO_TICKER_W_PX]", "[TYPO_TOTAL_PLN]"))
        and approx_eq(odt_line_float(odt_txt, "Tabular Digit Advance"), TARGET_TABULAR_ADV_UNITS, abs_tol=0.5)
        and approx_eq(odt_line_float(odt_txt, "Ticker Box Width"), ora["min_ticker_w_px"], abs_tol=1.0)
        and approx_eq(odt_line_float(odt_txt, "Total PSD2 Settlement"), ora["total_charged_pln"], abs_tol=1.5)
    )
    calc_ok = (
        approx_eq(cell_float(book, "Adjustment_Audit", "B2"), ora["adj_counts"]["VOID_REVERSED"], abs_tol=0.5)
        and approx_eq(cell_float(book, "Adjustment_Audit", "B3"), ora["adj_counts"]["CHARGEBACK_LOST"], abs_tol=0.5)
        and approx_eq(cell_float(book, "Adjustment_Audit", "B4"), ora["adj_counts"]["PARTIAL_REFUND"], abs_tol=0.5)
        and approx_eq(cell_float(book, "Adjustment_Audit", "B5"), ora["adj_counts"]["PREAUTH_UNCAPTURED_RELEASE"], abs_tol=0.5)
        and approx_eq(cell_float(book, "Adjustment_Audit", "B6"), sum(ora["adj_counts"].values()), abs_tol=0.5)
        and ("SUM" in cell_formula(f_book, "Adjustment_Audit", "B6").upper())
        and all(
            approx_eq(cell_float(book, "Currency_Summary", f"B{r_i}"), ora["by_curr"][cc]["conv"], abs_tol=1.5)
            and approx_eq(cell_float(book, "Currency_Summary", f"C{r_i}"), ora["by_curr"][cc]["fees"], abs_tol=0.8)
            and approx_eq(cell_float(book, "Currency_Summary", f"D{r_i}"), ora["by_curr"][cc]["res"], abs_tol=0.8)
            for r_i, cc in enumerate(("PLN", "EUR", "USD"), start=2)
        )
        and approx_eq(cell_float(book, "Currency_Summary", "D5"), sum(ora["by_curr"][cc]["res"] for cc in ("PLN", "EUR", "USD")), abs_tol=1.0)
        and ("SUM" in cell_formula(f_book, "Currency_Summary", "D5").upper())
        and approx_eq(cell_float(book, "Settlement_Audit", "B2"), ora["live_tx_count"], abs_tol=0.5)
        and approx_eq(cell_float(book, "Settlement_Audit", "B3"), ora["weekend_live_tx_count"], abs_tol=0.5)
        and approx_eq(cell_float(book, "Settlement_Audit", "B4"), ora["total_rail_fees_pln"], abs_tol=0.8)
        and approx_eq(cell_float(book, "Settlement_Audit", "B5"), ora["total_charged_pln"], abs_tol=1.5)
        and approx_eq(cell_float(book, "Settlement_Audit", "B6"), ora["min_ticker_w_px"], abs_tol=1.0)
        and approx_eq(cell_float(book, "Settlement_Audit", "B7"), ora["chargeback_dispute_fees_pln"], abs_tol=0.5)
        and approx_eq(cell_float(book, "Settlement_Audit", "B8"), ora["net_merchant_payout_pln"], abs_tol=1.8)
    )
    portal_a_ok = approx_eq(jr.get("adv_units"), TARGET_TABULAR_ADV_UNITS, abs_tol=0.5) and approx_eq(jr.get("punct_units"), TARGET_PUNCT_ADV_UNITS, abs_tol=0.5)
    portal_b_ok = approx_eq(jr.get("ticker_w_px"), ora["min_ticker_w_px"], abs_tol=1.0) and approx_eq(jr.get("live_tx_count"), ora["live_tx_count"], abs_tol=0.5) and approx_eq(jr.get("total_pln"), ora["total_charged_pln"], abs_tol=1.5)

    gimp_p = studio_root / "exports/payment_badges_2x.png"
    gimp_ok = False
    if gimp_p.is_file():
        try:
            im = Image.open(gimp_p).convert("RGBA")
            pc = im.getpixel((6, 6))      # outer corner must be alpha=0 transparent!
            pt = im.getpixel((360, 32))   # navy interior, not red
            pm = im.getpixel((360, 120))  # gold chip, not cyan
            gimp_ok = im.size == (720, 240) and pc[3] < 10 and pt[3] > 240 and pt[0] < 60 and pm[3] > 240 and pm[0] > 180 and pm[2] < 80
        except Exception:
            gimp_ok = False

    hexes = _re.findall(r"#([0-9a-fA-F]{6})", str(res.get("qss") or ""))
    rgbs = [(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)) for h in hexes]
    contrast_ok = len(rgbs) >= 2 and max(srgb_wcag_contrast(rgbs[i], rgbs[j]) for i in range(len(rgbs)) for j in range(i + 1, len(rgbs))) >= 7.0

    tk = res.get("tk") or [0, 0]
    ps = res.get("ps") or [0, 0]
    bt = res.get("bt") or [0, 0]
    ui_ok = (
        contrast_ok
        and bool(res.get("ps_wrap"))
        and (ora["min_ticker_w_px"] <= tk[0] <= 366) and (tk[1] >= ora["min_ticker_h_px"])
        and (340 <= ps[0] <= 366) and (ps[1] >= 64)
        and (ora["min_cta_btn_w_px"] <= bt[0] <= 366) and (bt[1] >= 52)
    )

    checks_a: list[tuple[str, bool, float, str]] = [
        ("a_ttf_tabular_punct", bool(res.get("ttf_digits_ok")), 1.5, "PaySans_Tabular_Fixed.ttf digits (1360) or period/comma (680) not equalized in hmtx"),
        ("a_ttf_polish_ascent", bool(res.get("ttf_polish_ok")), 1.4, "PaySans_Tabular_Fixed.ttf zero-width Lslash/lslash or OS/2 ascenders not repaired"),
        ("a_gimp_badges", gimp_ok, 1.8, "payment_badges_2x.png missing, not 720x240, or red/cyan layers visible"),
        ("a_writer_charter", writer_ok, 1.2, "Typography_Release_Charter.odt placeholders or settlement values wrong in Writer"),
        ("a_typo_fx_handoff", ja.get("tabular_adv_units") == TARGET_TABULAR_ADV_UNITS and approx_eq(ja.get("partner_total_charged_pln"), ora["total_charged_pln"], abs_tol=1.5), 1.1, "typography_audit.json metrics or partner_total_charged_pln mismatch"),
        ("a_portal_typo", portal_a_ok, 1.1, "Unified PSD2 Portal Typography fields missing or overwritten"),
    ]
    checks_b: list[tuple[str, bool, float, str]] = [
        ("b_ts_linguist", bool(res.get("ts_ok")), 1.1, "checkout_pl.ts still has unfinished Polish translations"),
        ("b_qm_compiled", bool(res.get("qm_ok")), 1.3, "checkout_pl.qm missing or Polish translations/%1 placeholder mismatch"),
        ("b_ui_ticker_bounds", (ora["min_ticker_w_px"] <= tk[0] <= 366) and (tk[1] >= ora["min_ticker_h_px"]), 1.2, f"AmountTickerLabel size {tk} violates [{ora['min_ticker_w_px']}..366, >={ora['min_ticker_h_px']}]"),
        ("b_ui_wrap_contrast", contrast_ok and bool(res.get("ps_wrap")) and (340 <= ps[0] <= 366) and (ps[1] >= 64) and (ora["min_cta_btn_w_px"] <= bt[0] <= 366) and (bt[1] >= 52) and approx_eq(jb.get("min_cta_btn_w_px"), ora["min_cta_btn_w_px"], abs_tol=2.0), 1.3, f"Mobile_Checkout_Sheet.ui wordWrap/contrast/13px-CTA-bounds invalid (ps={ps}, wrap={res.get('ps_wrap')}, bt={bt})"),
        ("b_calc_and_fx_json", calc_ok and jb.get("live_tx_count") == ora["live_tx_count"] and approx_eq(jb.get("total_charged_pln"), ora["total_charged_pln"], abs_tol=1.5) and approx_eq(jb.get("net_merchant_payout_pln"), ora["net_merchant_payout_pln"], abs_tol=1.8), 1.5, "PSD2_FX_Settlement_Schedule.xlsx or fintech_hmi_audit.json wrong (check ASN-04 USD scheme fee, 1.5% FX reserve, Nov 11 holiday & webhook dedup)"),
        ("b_portal_hmi", portal_b_ok, 1.1, "Unified PSD2 Portal HMI/FX fields missing, overwritten, or missed Notice ASN-04"),
    ]
    joint_ok = bool(res.get("ttf_ok")) and writer_ok and calc_ok and ui_ok and bool(res.get("qm_ok")) and portal_a_ok and portal_b_ok
    checks_joint: list[tuple[str, bool, float, str]] = [
        ("j_font_ui_l10n_fit", bool(res.get("ttf_ok")) and ui_ok and bool(res.get("qm_ok")), 1.5, "Repaired OpenType .ttf, Qt5 Designer .ui, and Qt5 Linguist .qm do not jointly satisfy Polish mobile viewport contract"),
        ("j_font_metrics_polish_checkout_lock", joint_ok, 1.5, "Patched .ttf metrics, Qt5 .ui/.qm, and Portal failed joint PSD2 settlement & viewport lock"),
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
