# Work Order — Variable-Gravity Player Kinematics (`Godot 3 Editor`) & Ballistic Lead Telemetry (`gameplay_programmer_godot`)

## Objective
Inspect `combat_physics_spec` and `playtest_runs` in **DB Browser**, then use live **Godot 3 Editor** (``/srv/studio_project/chrono_vault``) to repair `Player.tscn` collision bitmasks (`collision_layer`, `collision_mask`) and `scripts/PlayerController.gd` (`GRAVITY`, `FALL_GRAVITY_MULT`, `JUMP_SPEED`, `RUN_SPEED`) per ``/workspace/docs/SOP_Gameplay_Kinematics.pdf``, saving all scenes and scripts (`Ctrl+S`).

Compute exact flat-ground jump horizontal range and turret ballistic intercept time, writing ``/workspace/gameplay_kinematics_signoff.json`` from ``/workspace/templates/gameplay_kinematics_signoff.template.json``.
