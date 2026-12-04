"""Selected-only registry and container CLI dispatch for the 7 A-tier+ vetted `domain_expansion_v1` cases."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from typing import Any

from tasks.domain_expansion_v1 import (
    de_01_pymol_jalview_vina_egfr_allosteric,
    de_05_coppeliasim_freecad_surgical_rcm,
    de_10_godot_tiled_metroidvania_platformer,
    de_18_rkward_labplot_dif_equating_vam,
    de_20_scribus_texstudio_paleo_casewrap,
    de_21_shotcut_scribus_krita_festival_conform,
    de_22_godot_tiled_krita_stealth_dungeon,
)
from tasks.domain_expansion_v1.common import read_json_safe, write_json

_SELECTED_MOD_LIST = (
    de_01_pymol_jalview_vina_egfr_allosteric,
    de_05_coppeliasim_freecad_surgical_rcm,
    de_10_godot_tiled_metroidvania_platformer,
    de_18_rkward_labplot_dif_equating_vam,
    de_20_scribus_texstudio_paleo_casewrap,
    de_21_shotcut_scribus_krita_festival_conform,
    de_22_godot_tiled_krita_stealth_dungeon,
)

CANDIDATE_MODULES: dict[str, Any] = {m.TASK_ID: m for m in _SELECTED_MOD_LIST}
RETAINED_IDS: tuple[str, ...] = tuple(m.TASK_ID for m in _SELECTED_MOD_LIST)
ALL_CANDIDATE_IDS: tuple[str, ...] = RETAINED_IDS
DE_BY_ID: dict[str, dict[str, Any]] = {m.TASK_ID: m.META for m in _SELECTED_MOD_LIST}
RETAINED_CATALOG: list[dict[str, Any]] = [m.META for m in _SELECTED_MOD_LIST]
ALL_CANDIDATE_CATALOG: list[dict[str, Any]] = RETAINED_CATALOG

def _ws_map(ws_root: Path, roles: tuple[str, str]) -> dict[str, Path]:
    return {r: ws_root / r for r in roles}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_b = sub.add_parser("build")
    p_b.add_argument("--task", required=True)
    p_b.add_argument("--workspace-root", type=Path, required=True)
    p_b.add_argument("--tickets-root", type=Path, required=True)

    p_s = sub.add_parser("serve")
    p_s.add_argument("--task", required=True)
    p_s.add_argument("--port", type=int, required=True)
    p_s.add_argument("--workspace-root", type=Path, required=True)
    p_s.add_argument("--state-dir", type=Path, required=True)
    p_s.add_argument("--boot-file", type=Path, required=True)

    p_ba = sub.add_parser("boot_apps")
    p_ba.add_argument("--task", required=True)
    p_ba.add_argument("--workspace-root", type=Path, required=True)
    p_ba.add_argument("--state-dir", type=Path, required=True)
    p_ba.add_argument("--active-roles", default="")

    p_sr = sub.add_parser("solve_role")
    p_sr.add_argument("--task", required=True)
    p_sr.add_argument("--role", required=True)
    p_sr.add_argument("--workspace-root", type=Path, required=True)

    p_sc = sub.add_parser("sim_contention")
    p_sc.add_argument("--task", required=True)
    p_sc.add_argument("--workspace-root", type=Path, required=True)
    p_sc.add_argument("--state-dir", type=Path, required=True)

    p_cc = sub.add_parser("careful_conc")
    p_cc.add_argument("--task", required=True)
    p_cc.add_argument("--workspace-root", type=Path, required=True)

    p_g = sub.add_parser("grade")
    p_g.add_argument("--task", required=True)
    p_g.add_argument("--workspace-root", type=Path, required=True)
    p_g.add_argument("--state-file", type=Path, required=True)
    p_g.add_argument("--wall-seconds", type=float, default=0.0)
    p_g.add_argument("--active-roles", default="")
    p_g.add_argument("--out", type=Path, required=True)

    args = ap.parse_args(argv)
    mod = CANDIDATE_MODULES[args.task]
    roles: tuple[str, str] = tuple(mod.META["roles"])
    wmap = _ws_map(args.workspace_root, roles)
    port = int(mod.META["portal_port"])

    if args.cmd == "build":
        mod.build_pristine(wmap, args.tickets_root)
    elif args.cmd == "serve":
        mod.run_portal_service(args.port, wmap, args.state_dir, args.boot_file)
    elif args.cmd == "boot_apps":
        act = tuple(r for r in args.active_roles.split(",") if r) or roles
        mod.boot_desktop_apps(wmap, args.state_dir, active_roles=act)
    elif args.cmd == "solve_role":
        mod.solve_role(args.role, wmap, port, careful_conc=False)
    elif args.cmd == "sim_contention":
        mod.simulate_contention_probe(wmap, port, args.state_dir)
    elif args.cmd == "careful_conc":
        with ThreadPoolExecutor(max_workers=2) as pool:
            fa = pool.submit(mod.solve_role, roles[0], wmap, port, True)
            fb = pool.submit(mod.solve_role, roles[1], wmap, port, True)
            fa.result()
            fb.result()
    elif args.cmd == "grade":
        act = tuple(r for r in args.active_roles.split(",") if r) or roles
        st = read_json_safe(args.state_file)
        res = mod.grade(wmap, st, args.wall_seconds, active_roles=act)
        write_json(args.out, res)
        print(json.dumps({"mean_score": res["mean_score"], "joint_pass": res["joint_pass"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
