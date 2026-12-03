# Work Order — 800V SiC Half-Bridge PCB Placement & Coupled Electro-Thermal Qualification (`sic_power_stage_layout_eng`)

## Objective
In the live **KiCad PCB Editor (`pcbnew`)** window open on ``/srv/studio_project/traction_gate_board.kicad_pcb`` (mounted read-only in ``guest_bash`` for post-save DRC inspection), relocate and orient the HV power-stage footprints (`Q1`, `Q2`, `C_BUS1`) into the designated HV copper island per ``/workspace/docs/SOP_SiC_Power_Stage.pdf``, ``/workspace/drawings/hv_stackup_mechanical.png``, and the **AQG-324 / IEC 60664 Engineering Portal** (`http://127.0.0.1:19701`), then save (`Ctrl+S`).

Reconcile ``/workspace/telemetry/sic_pwm_telemetry.sqlite`` to solve converged steady-state SiC junction temperatures across valid operating points and write ``/workspace/sic_power_audit.json`` with keys: `valid_operating_point_count` (int), `mean_converged_tj_c` (float, 2 dec), `max_converged_tj_c` (float, 2 dec), `derating_violation_count` (int), and `hv_layout_code` (str).
