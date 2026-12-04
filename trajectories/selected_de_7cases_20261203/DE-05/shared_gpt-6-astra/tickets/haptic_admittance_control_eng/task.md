# Work Order — Organ Keepout Alignment (`CoppeliaSim`), ZOH Haptic Passivity & IEC 60601 VA Budget (`haptic_admittance_control_eng`)

## Objective
In live **CoppeliaSim** (``/srv/studio_project/surgical_rcm_cell.ttt``), position `/OrganKeepout_Sphere` at the anatomical safety centroid per ``/workspace/docs/SOP_Haptic_Passivity.pdf`` while preserving `/TrocarRCM_Fulcrum`, and save the scene.

Using **DB Browser** on the surgical force-torque trial database, compute minimum ZOH passivity virtual damping and mean valid tissue strain energy, commit an isolation-transformer-compliant haptic servo mode in ``/srv/studio_project/Surgical_Cell_Safety.xlsx`` (`Ctrl+S`), and write ``/workspace/haptic_passivity_audit.json`` from ``/workspace/templates/haptic_passivity_audit.template.json``.
