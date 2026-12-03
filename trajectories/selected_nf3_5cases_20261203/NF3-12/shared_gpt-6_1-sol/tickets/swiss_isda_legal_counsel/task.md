# Work Order — FINMA ISDA CSA Annex (`Writer` `.odt` + `Calc` `.xlsx`) & Split-Rated Bond Haircut Audit (`swiss_isda_legal_counsel`)

## Objective
In the live **LibreOffice** session open on ``/srv/studio_project`` (`:ro` in ``guest_bash`` for verification; use the **Zurich Treasury Portal** `http://127.0.0.1:19712` if you need to toggle X11 keyboard layout between `de` QWERTZ and `us` QWERTY):
1. In **LibreOffice Writer** (``/srv/studio_project/ISDA_CSA_Annex_ZH.odt``), insert the exact German governing-law collateral clause from the Portal along with ``FINMA_CSA_CODE`` and save.
2. In **LibreOffice Calc** (``/srv/studio_project/CHF_USD_XCCY_Hedge.xlsx``, sheet `CollateralCap`), update `B3` (`CSA_Dispute_Buffer_MCHF`, minimum `11.20`, preferred `11.95`) so `B5 = SUM(B2:B4) <= 42.00 MCHF` without overwriting sibling reserve cells or formulas, and save.

Audit ``/workspace/csa/pledged_collateral_register.sqlite`` against ``/workspace/docs/SOP_FINMA_CSA.pdf`` and ``/workspace/drawings/finma_haircut_matrix.png``, writing ``/workspace/finma_csa_audit.json`` with keys: `eligible_bond_lot_count` (int), `fx_mismatch_lot_count` (int), `gross_dirty_mv_mchf` (float, 3 dec), `post_haircut_collateral_mchf` (float, 3 dec), and `finma_csa_code` (str).
