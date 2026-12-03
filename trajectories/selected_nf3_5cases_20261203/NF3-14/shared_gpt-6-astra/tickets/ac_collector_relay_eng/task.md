# Work Order — 66kV Offshore Collector SLG Symmetrical-Component IDMT (`Qt5 Assistant` + `Calc`) (`ac_collector_relay_eng`)

## Objective
In the live **Qt5 Assistant** window (`hvdc_protection_manuals.qhc`), select the production filter **`AC_66KV_COLLECTOR_IEC60255_FW30`** in the Filter toolbar (do NOT use retired `FW_2_1_PROTOTYPE_BENCH` constants!) to retrieve the North Sea 66kV submarine XLPE sequence impedances, relay processing delay, and `IEC60255_FW30_CODE`.
In **LibreOffice Calc** (``/srv/studio_project/HVDC_Breaker_Coordination.xlsx``, `:ro` in ``guest_bash``), set `Selectivity!B3` (`AC_Primary_Trip_Budget_ms`, floor `>= 74.0`, preferred `84.0`) keeping `Selectivity!B5 = SUM(B2:B4) <= 195.0 ms`, and save.

Analyze ``/workspace/ac_prot/array_66kv_faults.sqlite`` per ``/workspace/docs/SOP_AC_Collector.pdf`` and ``/workspace/drawings/slg_sequence_network.png``, writing ``/workspace/ac_relay_audit.json`` with keys: `valid_fault_case_count` (int), `mean_slg_fault_current_a` (float, 2 dec), `max_slg_fault_current_a` (float, 2 dec), `mean_idmt_trip_time_ms` (float, 2 dec), and `iec60255_fw30_code` (str).
