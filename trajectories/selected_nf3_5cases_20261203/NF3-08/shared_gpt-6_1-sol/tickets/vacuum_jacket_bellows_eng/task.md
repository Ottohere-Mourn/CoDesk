# Work Order — Coaxial MLI Radiation Shield Sizing in FreeCAD 0.20 & Nonlinear Shield Equilibrium (`vacuum_jacket_bellows_eng`)

## Objective
In the live **FreeCAD 0.20** window open on ``/srv/studio_project/lh2_manifold_assy.FCStd`` (mounted read-only in ``guest_bash``), rebuild/recenter `MLI_Radiation_Shield` coaxially at `(0, 0, 0)` along `Z = 0..220 mm` with inner radius `62.0 mm` and outer radius `66.0 mm` (providing a `14.0 mm` radial vacuum gap outside `LH2_Valve_Core` with zero boolean intersection), preserving `LH2_Valve_Core` and saving cleanly (`Ctrl+S`).

Solve the coupled radiative + G10 conductive floating shield energy balance from ``/workspace/cryo/vacuum_shield_network.sqlite``, ``/workspace/docs/SOP_Vac_Shield.pdf``, ``/workspace/drawings/vac_annulus_spec.png``, and `http://127.0.0.1:19708`, writing ``/workspace/vac_shield_audit.json`` with keys: `shield_equilibrium_temp_k` (float, 2 dec), `cold_mass_heat_leak_w` (float, 4 dec), `lh2_boiloff_rate_g_per_h` (float, 3 dec), and `vac_shield_code` (str).
