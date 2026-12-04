"""Open-Source Games & OS-Omni Long-Horizon Shared-Desktop Benchmark Suite (`omni_games_v1`).

Module ownership & collision-free convention:
  - `og01_*.py` .. `og04_*.py`: Track A (Open-Source Games & Game-Engine/Playtest cases, owned by `author-games`)
  - `om01_*.py` .. `om04_*.py`: Track B (OS-Omni Long-Horizon Multi-Surface cases, owned by `author-omni`)
  - `common.py` & `registry.py`: Shared helpers & dynamic auto-discovery registry (managed by `branch-infra`)

Each `og*.py` / `om*.py` module is auto-discovered by `tasks.omni_games_v1.registry` as long as it
exposes `TASK_ID`, `META`, `build_pristine`, `run_portal_service`, `boot_desktop_apps`, `solve_role`,
and `grade` (plus optional `sim_naive_shared` / `careful_shared` for explicit collaborative cases).
"""
from __future__ import annotations

__all__: list[str] = []
