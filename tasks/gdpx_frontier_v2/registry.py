"""Curated GDPx-Frontier v2 authentic real-software benchmark registry & CLI entrypoints (retained Top-4: GF2-03, GF2-05, GF2-06, GF2-07)."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import time
from typing import Any

from tasks.gdpx_frontier_v2 import (
    gf2_03_materials_tem_saed_battery_severson,
    gf2_05_cad_rotary4ax_thermo_ccx_inkscape,
    gf2_06_goldi_blender_pnp_gimp_audacity_lufs,
    gf2_07_cyber_55flow_tls_jwt_graphql_roe,
)
from tasks.gdpx_frontier_v2.common import read_json_safe, write_json

RETAINED_MODULES = (
    gf2_03_materials_tem_saed_battery_severson,
    gf2_05_cad_rotary4ax_thermo_ccx_inkscape,
    gf2_06_goldi_blender_pnp_gimp_audacity_lufs,
    gf2_07_cyber_55flow_tls_jwt_graphql_roe,
)

CANDIDATE_MODULES: dict[str, Any] = {m.TASK_ID: m for m in RETAINED_MODULES}
RETAINED_CATALOG: list[dict[str, Any]] = [m.META for m in RETAINED_MODULES]
GF2_BY_ID: dict[str, dict[str, Any]] = {m["id"]: m for m in RETAINED_CATALOG}
RETAINED_IDS: tuple[str, ...] = ("GF2-03", "GF2-05", "GF2-06", "GF2-07")

# Backward-compatible aliases used by experiments/gdpx_frontier_v2.py
ALL_8_MODULES = RETAINED_MODULES
ALL_8_CATALOG = RETAINED_CATALOG
ALL_8_IDS = RETAINED_IDS


def _resolve_workspace_map(mod: Any, ws_root: Path) -> dict[str, Path]:
    ra, rb = mod.META["roles"]
    m = {ra: ws_root / ra, rb: ws_root / rb}
    if mod.META["workspace_mode"] == "shared":
        m["__shared_hub__"] = ws_root / "shared_hub"
    return m


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    for cname in ("build", "serve", "boot_apps", "solve_role", "naive_race", "careful_conc", "grade"):
        p = sub.add_parser(cname)
        p.add_argument("--task", required=True)
        p.add_argument("--workspace-root", type=Path, required=True)
        p.add_argument("--studio-root", type=Path, required=True)
        if cname == "build":
            p.add_argument("--tickets-root", type=Path, required=True)
        elif cname == "serve":
            p.add_argument("--port", type=int, required=True)
            p.add_argument("--state-dir", type=Path, required=True)
            p.add_argument("--boot-file", type=Path, required=True)
        elif cname == "boot_apps":
            p.add_argument("--state-dir", type=Path, required=True)
            p.add_argument("--active-roles", default="")
        elif cname == "solve_role":
            p.add_argument("--role", required=True)
            p.add_argument("--careful", action="store_true")
        elif cname == "grade":
            p.add_argument("--state-file", type=Path, required=True)
            p.add_argument("--wall-seconds", type=float, default=0.0)
            p.add_argument("--active-roles", default="")
            p.add_argument("--out", type=Path, required=True)

    args = ap.parse_args(argv)
    mod = CANDIDATE_MODULES[args.task]
    port = int(mod.META["portal_port"])
    ws_map = _resolve_workspace_map(mod, args.workspace_root)
    studio_dir: Path = args.studio_root

    if args.cmd == "build":
        mod.build_pristine(ws_map, studio_dir, args.tickets_root)
        return 0
    if args.cmd == "serve":
        mod.run_portal_service(args.port, ws_map, studio_dir, args.state_dir, args.boot_file)
        return 0
    if args.cmd == "boot_apps":
        act = tuple(x.strip() for x in args.active_roles.split(",") if x.strip()) or None
        mod.boot_desktop_apps(ws_map, studio_dir, args.state_dir, active_roles=act)
        return 0
    if args.cmd == "solve_role":
        mod.solve_role(args.role, ws_map, studio_dir, port, careful=bool(args.careful))
        return 0
    if args.cmd == "naive_race":
        ra, rb = mod.META["roles"]
        with ThreadPoolExecutor(max_workers=2) as pool:
            fa = pool.submit(mod.solve_role, ra, ws_map, studio_dir, port, careful=False)
            fb = pool.submit(mod.solve_role, rb, ws_map, studio_dir, port, careful=False)
            fa.result()
            fb.result()
        return 0
    if args.cmd == "careful_conc":
        ra, rb = mod.META["roles"]
        t0 = time.monotonic()
        with ThreadPoolExecutor(max_workers=2) as pool:
            fa = pool.submit(mod.solve_role, ra, ws_map, studio_dir, port, careful=True)
            fb = pool.submit(mod.solve_role, rb, ws_map, studio_dir, port, careful=True)
            fa.result()
            fb.result()
        print("CAREFUL_CONC_JSON:" + json.dumps({"ok": True, "elapsed_s": round(time.monotonic() - t0, 2)}), flush=True)
        return 0
    if args.cmd == "grade":
        act = tuple(x.strip() for x in args.active_roles.split(",") if x.strip()) or None
        res = mod.grade(ws_map, studio_dir, read_json_safe(args.state_file), args.wall_seconds, active_roles=act)
        write_json(args.out, res)
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
