# Work Order — Tilemap Chasm Layout (`Tiled`) & Arena Scene Wiring (`Godot 3 Editor`) (`level_designer_tiled_godot`)

## Objective
In live **Tiled** (``/srv/studio_project/chrono_vault/maps/foundry_sector.tmx``), add the mid-chasm stepping platform and clear the East ledge blocker pillar so the player can traverse from `(col=2, row=9)` to `(col=18, row=9)` within the kinematic jump reach specified in ``/workspace/docs/SOP_Level_Design_Tiled.pdf``, and save (`Ctrl+S`).

In live **Godot 3 Editor** (``/srv/studio_project/chrono_vault/MainArena.tscn``), set `ArenaCamera` bounds and `ExitPortal` transform/collision layer per SOP while preserving `Player` scene configuration, save (`Ctrl+S`), and complete ``/workspace/level_design_signoff.json`` from ``/workspace/templates/level_design_signoff.template.json``.
