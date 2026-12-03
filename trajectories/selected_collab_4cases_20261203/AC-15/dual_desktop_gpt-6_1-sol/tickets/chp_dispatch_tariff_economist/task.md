# Work Order — CHP & Heat-Pump Dispatch Economist (`chp_dispatch_tariff_economist`)

## Collaborative Mission & Partner Brief
You are working concurrently with your partner, the **District Thermal Network GIS Planner (`thermal_network_gis_planner`)**, to finalize the municipal district-heating supply temperature `T_sup_c in {78, 90, 102, 114} C` and cold-snap dispatch budget. Coordinate via `/workspace/shared_project`.

Your partner owns `district_heating_loop.qgs` (spatial corridor screening, soil-stratified trench heat loss, and twin-DN250 closed-loop hydraulics) and `Municipal_Utility_Board_Charter.odt` (open in Writer). You own `/workspace/data/coldsnap_dispatch.sqlite` and `/srv/studio_project/Hourly_CHP_HeatPump_Dispatch.xlsx` (open in **LibreOffice Calc**).

## Scope & Acceptance Criteria
1. Review `/workspace/specs/MeritOrder_CHP_And_Carnot_COP_SOP.pdf`, inspect `/workspace/data/coldsnap_dispatch.sqlite`, `/workspace/legacy_pipeline/draft_dispatch.py` (an outgoing analyst's unverified draft), and inspect the **Municipal District Energy Portal** in Chromium (`http://127.0.0.1:19715`).
2. Reconcile the hourly cold-snap SCADA demand & spot tariff series, fuel/carbon schedules, plant fleet & storage constraints, grid feeder/tariff rules, and your GIS partner's trench heat loss & hourly circulation pumping power across `{78, 90, 102, 114} C`.
3. Coordinate with `thermal_network_gis_planner` to select `selected_t_sup_c` minimizing total 168-hour net cost (`weekly_net_cost_eur`) among supply temperatures compliant with both twin-DN250 velocity and `PN12` terrain profile header pressure limits.
4. In the live **LibreOffice Calc** window (`/srv/studio_project/Hourly_CHP_HeatPump_Dispatch.xlsx`), complete and verify all three sheets (`Branch_Hydraulics` `B2:B5` at approved `T_sup`, `Temp_Dispatch_Sweep` `B2:F5` plus summary row `6`, and `Dispatch_Lock` `B2:B7`), ensuring all summary formulas match their labels, save (`Ctrl+S`), write `/workspace/dispatch_econ_audit.json` (`valid_hour_count`, `best_route_id`, `selected_t_sup_c`, `hp_cop`, `weekly_pump_mwh`, `weekly_net_cost_eur`), and commit your section of the **Unified Utility Board Resolution** form on `/?tab=overview` in Chromium.
