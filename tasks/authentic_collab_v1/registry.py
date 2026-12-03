"""Curated Authentic-Collab v1 explicit peer-aware benchmark registry & CLI entrypoints (retained Top-4: AC-04, AC-15, AC-18, AC-19)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import time
from typing import Any

from tasks.authentic_collab_v1 import (
    ac04_film_adr_blender_vse_loudness,
    ac15_district_heating_qgis_impress_chp,
    ac18_aerospace_ti64_freecad_inkscape_cam,
    ac19_opentype_font_qtdesigner_linguist_fintech,
)
from tasks.authentic_collab_v1.common import write_json

RETAINED_MODULES = (
    ac04_film_adr_blender_vse_loudness,
    ac15_district_heating_qgis_impress_chp,
    ac18_aerospace_ti64_freecad_inkscape_cam,
    ac19_opentype_font_qtdesigner_linguist_fintech,
)

CANDIDATE_MODULES: dict[str, Any] = {m.TASK_ID: m for m in RETAINED_MODULES}
RETAINED_CATALOG: list[dict[str, Any]] = [m.META for m in RETAINED_MODULES]
AC_BY_ID: dict[str, dict[str, Any]] = {m["id"]: m for m in RETAINED_CATALOG}
RETAINED_IDS: tuple[str, ...] = ("AC-04", "AC-15", "AC-18", "AC-19")

# Backward-compatible aliases used by experiments/authentic_collab_v1.py
ALL_20_MODULES = RETAINED_MODULES
ALL_20_CATALOG = RETAINED_CATALOG
RETAINED_TOP5_IDS = RETAINED_IDS
RETAINED_TOP5_CATALOG = RETAINED_CATALOG


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    for cname in ("build", "serve", "boot_apps", "solve_role", "sim_naive_shared", "careful_shared", "grade"):
        p = sub.add_parser(cname)
        p.add_argument("--task", required=True)
        p.add_argument("--workspace-root", type=Path, required=True)
        p.add_argument("--studio-root", type=Path, required=True)
        p.add_argument("--backend-root", type=Path, required=True)
        if cname == "build":
            p.add_argument("--tickets-root", type=Path, required=True)
        elif cname == "serve":
            p.add_argument("--port", type=int, required=True)
            p.add_argument("--state-dir", type=Path, required=True)
            p.add_argument("--boot-file", type=Path, required=True)
        elif cname == "boot_apps":
            p.add_argument("--state-dir", type=Path, required=True)
            p.add_argument("--boot-file", type=Path, required=True)
            p.add_argument("--active-roles", default="")
        elif cname == "solve_role":
            p.add_argument("--role", required=True)
            p.add_argument("--boot-file", type=Path, required=True)
            p.add_argument("--solo", action="store_true")
        elif cname in ("sim_naive_shared", "careful_shared"):
            p.add_argument("--boot-file", type=Path, required=True)
        elif cname == "grade":
            p.add_argument("--wall-seconds", type=float, default=0.0)
            p.add_argument("--out", type=Path, required=True)

    args = ap.parse_args(argv)
    mod = CANDIDATE_MODULES[args.task]
    port = int(mod.META["portal_port"])

    if args.cmd == "build":
        mod.build_pristine(args.workspace_root, args.studio_root, args.backend_root, args.tickets_root)
        return 0
    if args.cmd == "serve":
        mod.run_portal_service(args.port, args.workspace_root, args.studio_root, args.backend_root, args.state_dir, args.boot_file)
        return 0
    if args.cmd == "boot_apps":
        act = tuple(x.strip() for x in args.active_roles.split(",") if x.strip()) or tuple(mod.META["roles"])
        mod.boot_desktop_apps(args.workspace_root, args.studio_root, args.backend_root, args.state_dir, args.boot_file, act)
        return 0
    if args.cmd == "solve_role":
        mod.solve_role(args.role, args.workspace_root, args.studio_root, args.backend_root, args.boot_file, port, solo=bool(args.solo))
        return 0
    if args.cmd == "sim_naive_shared":
        mod.sim_naive_shared(args.workspace_root, args.studio_root, args.backend_root, args.boot_file, port)
        return 0
    if args.cmd == "careful_shared":
        t0 = time.monotonic()
        mod.careful_shared(args.workspace_root, args.studio_root, args.backend_root, args.boot_file, port)
        print("CAREFUL_SHARED_JSON:" + json.dumps({"ok": True, "elapsed_s": round(time.monotonic() - t0, 2)}), flush=True)
        return 0
    if args.cmd == "grade":
        res = mod.grade(args.workspace_root, args.studio_root, args.backend_root, args.wall_seconds)
        write_json(args.out, res)
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
