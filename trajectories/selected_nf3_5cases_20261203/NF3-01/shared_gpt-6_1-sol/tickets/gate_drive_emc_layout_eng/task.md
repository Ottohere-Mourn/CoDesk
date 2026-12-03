# Work Order — Isolated Gate-Drive LV PCB Placement, 3200m Creepage & CMTI Snubber Design (`gate_drive_emc_layout_eng`)

## Objective
In the live **KiCad PCB Editor (`pcbnew`)** window open on ``/srv/studio_project/traction_gate_board.kicad_pcb`` (mounted read-only in ``guest_bash`` for post-save DRC inspection), relocate and orient the LV gate-drive & telemetry footprints (`U1`, `U2`, `J_CAN1`) into the LV control zone while enforcing reinforced isolation clearance per ``/workspace/docs/SOP_LV_Isolation_EMC.pdf``, ``/workspace/drawings/isolation_barrier_spec.png``, and the **AQG-324 / IEC 60664 Engineering Portal** (`http://127.0.0.1:19701`), then save (`Ctrl+S`).

Analyze ``/workspace/emc/cmti_transients.sqlite`` to compute altitude-corrected reinforced creepage, peak common-mode barrier displacement current, and the optimal compliant RC snubber, writing ``/workspace/emc_isolation_audit.json`` with keys: `valid_transient_count` (int), `min_reinforced_creepage_mm` (float, 2 dec), `peak_barrier_cm_current_a` (float, 4 dec), `selected_snubber_id` (str), `worst_case_clamped_vpeak_v` (float, 2 dec), and `lv_emc_code` (str).
