# Work Order — ±320kV Bipolar HVDC Modal Surge Impedance & Hybrid Breaker MOV Energy (`Qt5 Assistant` + `Calc`) (`dc_pole_protection_eng`)

## Objective
In the live **Qt5 Assistant** window (`hvdc_protection_manuals.qhc`), select the production filter **`HVDC_320KV_POLE_TWAVE_FW30`** in the Filter toolbar (do NOT use retired `FW_2_1_PROTOTYPE_BENCH` constants!) to retrieve the ±320kV coupled bipolar cable L/C matrices, hybrid breaker MOV clamping voltage `V_clamp`, and `HVDC_TW_FW30_CODE`.
In **LibreOffice Calc** (``/srv/studio_project/HVDC_Breaker_Coordination.xlsx``, `:ro` in ``guest_bash``), set `Selectivity!B4` (`DC_Converter_Block_Buffer_ms`, audited floor `>= 76.0`, preferred `83.0`) keeping `Selectivity!B5 = SUM(B2:B4) <= 195.0 ms`, and save.

Analyze ``/workspace/dc_prot/pole_twave_shots.sqlite`` per ``/workspace/docs/SOP_DC_Pole_MOV.pdf`` and ``/workspace/drawings/hybrid_breaker_mov.png``, writing ``/workspace/dc_mov_audit.json`` with keys: `valid_tw_shot_count` (int), `aerial_mode_surge_z_ohm` (float, 3 dec), `ground_mode_surge_z_ohm` (float, 3 dec), `mean_mov_energy_mj` (float, 4 dec), `max_mov_energy_mj` (float, 4 dec), and `hvdc_tw_fw30_code` (str).
