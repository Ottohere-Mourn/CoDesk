# Work Order — 20 K LH2 Valve Core Coaxial B-Rep Sizing in FreeCAD 0.20 & Lamé Bore Stress (`cryo_valve_body_cad_eng`)

## Objective
In the live **FreeCAD 0.20** window open on ``/srv/studio_project/lh2_manifold_assy.FCStd`` (mounted read-only in ``guest_bash``), rebuild/recenter `LH2_Valve_Core` coaxially at `(0, 0, 0)` along `Z = 0..220 mm` with inner radius `30.0 mm` and outer radius `48.0 mm` (`Shape.Volume` around `970,124 mm^3`), preserving `MLI_Radiation_Shield` and saving cleanly (`Ctrl+S`).

Analyze ``/workspace/stress/lh2_surge_tests.sqlite`` per ``/workspace/docs/SOP_LH2_Valve.pdf``, ``/workspace/drawings/lh2_valve_section.png``, and `http://127.0.0.1:19708`, writing ``/workspace/lh2_valve_audit.json`` with keys: `valid_surge_shot_count` (int), `axial_contraction_293_to_20k_mm` (float, 3 dec), `max_bore_von_mises_mpa` (float, 2 dec), `mean_bore_von_mises_mpa` (float, 2 dec), and `asme_valve_code` (str).
