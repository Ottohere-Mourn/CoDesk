# Work Order — Parametric Trocar Clevis (`FreeCAD`) & RCM Fulcrum Alignment (`CoppeliaSim`) (`rcm_kinematics_cad_eng`)

## Objective
In live **FreeCAD** (``/srv/studio_project/trocar_clevis_mount.FCStd``), bind `ClevisBlock` and centered `CannulaBore` dimensions/placements to the `Params` spreadsheet aliases per ``/workspace/docs/SOP_RCM_Kinematics.pdf`` and save (`Ctrl+S`).

In live **CoppeliaSim** (``/srv/studio_project/surgical_rcm_cell.ttt``), align `/TrocarRCM_Fulcrum` to its calibrated port entry coordinates and save the scene, audit peak lateral abdominal-wall shear force in **DB Browser**, commit a compliant brake mode in ``/srv/studio_project/Surgical_Cell_Safety.xlsx``, and write ``/workspace/rcm_clevis_audit.json`` from ``/workspace/templates/rcm_clevis_audit.template.json``.
