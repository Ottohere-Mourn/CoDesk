# Work Order — 5-Axis CAM Machining Dynamics & Costing Engineer (`cam_machining_cost_eng`)

## Collaborative Mission & Partner Brief
You are working concurrently with your partner, the **Aerospace Fixture & Thin-Wall CAD Engineer (`aerospace_fixture_cad_eng`)**, to release a 200-unit `Ti-6Al-4V` actuator bracket lot. Coordinate via `/workspace/shared_project`.

Your partner owns `ti64_actuator_bracket.FCStd` (exact B-Rep flange/bracket volume, flight-mass cap, hydraulic toe-clamp slip check, and thin-wall deflection limit) and `Bracket_GDandT_Sheet.svg` (open in Inkscape). You own `/workspace/data/ti64_dynamometer.sqlite`, `/srv/studio_project/exhibits/spindle_frf_lobes.png`, and `/srv/studio_project/CAM_Chatter_And_Lot_Quote.xlsx` (open in **LibreOffice Calc**).

## Scope & Acceptance Criteria
1. Review `/workspace/specs/CAM_Chatter_And_Taylor_Costing_SOP.pdf`, `/srv/studio_project/exhibits/spindle_frf_lobes.png`, `/workspace/data/ti64_dynamometer.sqlite`, `/workspace/legacy_pipeline/draft_cam.py` (an outgoing CAM programmer's unverified draft), and the **Shop-Floor FRF & Tooling Portal** in Chromium (`http://127.0.0.1:19718`).
2. Reconcile calibrated dynamometer cutting-force coefficients, shop-floor toolholder metrology & FRF stability limits, and production tooling crib schedules, evaluate roughing (`ROUGH-A..ROUGH-C`) and finishing (`FIN-R1..FIN-R5`) recipes, and coordinate with `aerospace_fixture_cad_eng` to choose the minimum-cost compliant `(t_wall_mm, rough_id, recipe_id)` for the 200-unit lot.
3. In the live **LibreOffice Calc** window (`/srv/studio_project/CAM_Chatter_And_Lot_Quote.xlsx`), complete and verify all three sheets (`Clamp_Audit` `B2:C4` plus summary row `5`, `Recipe_Forces` `B2:C6` plus summary row `7`, and `Quote_Lock` `B2:B8`), ensuring all summary formulas and ranges match their labels, save (`Ctrl+S`), write `/workspace/cam_quote_audit.json` (`steady_trial_count`, `mean_krc_n_mm2`, `selected_rough_id`, `rough_planar_force_n`, `selected_t_wall_mm`, `selected_recipe_id`, `chip_vol_cm3`, `lot_cost_usd`), and commit your section of the **Unified Aerospace Lot Release** form on `/?tab=overview` in Chromium.
