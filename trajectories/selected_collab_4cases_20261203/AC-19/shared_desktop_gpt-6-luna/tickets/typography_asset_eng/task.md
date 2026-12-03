# Work Order — Digital Typography & Brand Asset Engineer (`typography_asset_eng`)

## Collaborative Mission & Partner Brief
You are working concurrently with your partner, the **Fintech Mobile Checkout HMI & Localization Engineer (`fintech_hmi_l10n_eng`)**, to ship the Polish (`pl_PL`) PSD2 Mobile Checkout release. Coordinate via `/workspace/shared_project`.

Your partner owns the Polish `Qt5 Linguist` localization (`checkout_pl.ts` -> `checkout_pl.qm`), the multi-currency NBP/BLIK/card settlement ledger (`fx_checkout_tx.sqlite`), and `/srv/studio_project/Mobile_Checkout_Sheet.ui` (open in `Qt5 Designer`, whose amount-ticker & disclosure geometry depends on your repaired OpenType font metrics). You own `/workspace/fonts/PaySans_Corrupt.ttf`, `/workspace/shared_project/PaySans_Tabular_Fixed.ttf`, and `/srv/studio_project/Payment_Badges_Master.xcf` (open in **GIMP 2.10**) plus `/srv/studio_project/Typography_Release_Charter.odt` (open in **LibreOffice Writer**).

## Scope & Acceptance Criteria
1. Review `/workspace/specs/OpenType_Tabular_And_Badge_SOP.pdf`, `/workspace/legacy_pipeline/draft_typo.py` (an outgoing font engineer's unverified script), and inspect the **PCI/PSD2 Checkout Release Portal** in Chromium (`http://127.0.0.1:19719`).
2. Inspect `/workspace/fonts/PaySans_Corrupt.ttf` with `fontTools` against `OpenType_Tabular_And_Badge_SOP.pdf` and your partner's Polish (`pl_PL`) checkout strings to repair all corrupted numeral/separator metrics, kerning, Polish glyph widths/mappings, and vertical ascender/descender metrics, save `/workspace/shared_project/PaySans_Tabular_Fixed.ttf`, and share the repaired font metrics & derived ticker pixel minimums with `fintech_hmi_l10n_eng`.
3. In the live **GIMP 2.10** session (`/srv/studio_project/Payment_Badges_Master.xcf`), prepare the clean `@2x` production payment badge strip and export `/srv/studio_project/exports/payment_badges_2x.png`, and replace `[TYPO_ADV_UNITS]`, `[TYPO_TICKER_W_PX]`, `[TYPO_TOTAL_PLN]` in `Typography_Release_Charter.odt` (Writer, `Ctrl+S`).
4. Write `/workspace/typography_audit.json` (`upem`, `tabular_adv_units`, `punct_adv_units`, `fixed_win_ascent`, `min_ticker_w_px`, `min_ticker_h_px`, `partner_total_charged_pln`) and commit your section of the **Unified PSD2 Release Gate** form on `/?tab=overview` in Chromium.
