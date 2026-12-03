# Work Order — SARON/SOFR Cross-Currency Basis Swap Bootstrapping, CVA & Live `Calc` Lock (`xccy_swap_quant_structurer`)

## Objective
In the live **LibreOffice Calc** window open on ``/srv/studio_project/CHF_USD_XCCY_Hedge.xlsx`` (`:ro` in ``guest_bash`` for verification; check `http://127.0.0.1:19712` if X11 keyboard layout was switched to `de` QWERTZ), update `CollateralCap!B4` (`XCCY_CVA_Reserve_MCHF`, audited floor `>= 11.40`, preferred `12.10`) while preserving `B5 = SUM(B2:B4) <= 42.00 MCHF`, populate `SwapSummary!B2` with `xccy_swap_npv_kchf` and `SwapSummary!B3` with ``SARON_XCCY_CODE``, and save.

Bootstrap the 20-quarter `SARON` and `SOFR` OIS curves and price the 5Y CHF/USD cross-currency basis swap and CVA charge from ``/workspace/quant/saron_sofr_curves.sqlite``, ``/workspace/docs/SOP_XCCY_Swap.pdf``, and ``/workspace/drawings/xccy_cashflow_diagram.png``, writing ``/workspace/xccy_swap_audit.json`` with keys: `df_saron_5y` (float, 6 dec), `df_sofr_5y` (float, 6 dec), `xccy_swap_npv_kchf` (float, 2 dec), `bilateral_cva_charge_kchf` (float, 2 dec), and `saron_xccy_code` (str).
