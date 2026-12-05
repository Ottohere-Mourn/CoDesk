"""Unified registry & container CLI entrypoints for `selected_next_v1` (`SN-01..SN-12`)."""
from __future__ import annotations

import argparse
import importlib
import json
from pathlib import Path
import time
from typing import Any

from tasks.selected_next_v1.common import read_json_safe, write_json
from tasks.selected_next_v1.dispatch_policy import (
    SN_BLIND_IDS,
    SN_DISPATCH_POLICIES,
    SN_DISPATCH_POLICY_BY_ID,
    SN_EXPLICIT_COLLAB_IDS,
    SN_PEER_AWARE_SUBAGENT_IDS,
    SN_TIER1_COLLAB_IDS,
    SN_TIER2_UNRELATED_OS_IDS,
    SN_TIER3_PARTIAL_SHARED_SW_IDS,
    augment_sn_ticket_for_shared_dispatch,
)

_PKG_DIR = Path(__file__).resolve().parent


def discover_sn_modules() -> tuple[Any, ...]:
    mods: list[Any] = []
    for py_path in sorted(_PKG_DIR.glob("sn[0-9][0-9]_*.py")):
        mod = importlib.import_module(f"tasks.selected_next_v1.{py_path.stem}")
        if hasattr(mod, "TASK_ID") and hasattr(mod, "META"):
            mods.append(mod)
    return tuple(mods)


CANDIDATE_MODULES_TUPLE: tuple[Any, ...] = discover_sn_modules()
CANDIDATE_MODULES: dict[str, Any] = {m.TASK_ID: m for m in CANDIDATE_MODULES_TUPLE}
ALL_SN_IDS: tuple[str, ...] = tuple(m.TASK_ID for m in CANDIDATE_MODULES_TUPLE)
SN_BY_ID: dict[str, dict[str, Any]] = {m.TASK_ID: dict(m.META) for m in CANDIDATE_MODULES_TUPLE}
SN_CATALOG: list[dict[str, Any]] = [SN_BY_ID[tid] for tid in ALL_SN_IDS]

PPT_IDS: tuple[str, ...] = tuple(tid for tid in ALL_SN_IDS if SN_BY_ID[tid]["track"] == "ppt_presentbench")
WEB_IDS: tuple[str, ...] = tuple(tid for tid in ALL_SN_IDS if SN_BY_ID[tid]["track"] == "web_recreationworld")
GAMEATLAS_IDS: tuple[str, ...] = tuple(tid for tid in ALL_SN_IDS if SN_BY_ID[tid]["track"] == "game_pipeline_gameatlas")
GAMEPLAY_IDS: tuple[str, ...] = tuple(tid for tid in ALL_SN_IDS if SN_BY_ID[tid]["track"] == "gameplay_2p")

assert set(SN_DISPATCH_POLICY_BY_ID.keys()) == set(ALL_SN_IDS), (
    f"SN dispatch policy mismatch: {set(SN_DISPATCH_POLICY_BY_ID.keys())} vs {set(ALL_SN_IDS)}"
)


def make_workspace_map(workspace_root: Path, roles: tuple[str, ...]) -> dict[str, Path]:
    wmap: dict[str, Path] = {
        r: workspace_root / r for r in roles
    }
    wmap["__shared_project__"] = workspace_root / "shared_project"
    wmap["__shared_hub__"] = workspace_root / "shared_hub"
    for p in wmap.values():
        p.mkdir(parents=True, exist_ok=True)
    return wmap


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Container entrypoint for selected_next_v1 tasks.")
    ap.add_argument("cmd", choices=("build", "serve_portal", "boot_desktop", "solve_role", "naive_race", "careful_conc", "grade"))
    ap.add_argument("--task", required=True)
    ap.add_argument("--workspace-root", type=Path, required=True)
    ap.add_argument("--studio-root", type=Path, required=True)
    ap.add_argument("--backend-root", type=Path, required=True)
    ap.add_argument("--tickets-root", type=Path, default=None)
    ap.add_argument("--boot-file", type=Path, default=None)
    ap.add_argument("--role", default="")
    ap.add_argument("--active-roles", default="")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--careful", action="store_true")
    ap.add_argument("--solo", action="store_true")
    ap.add_argument("--wall-seconds", type=float, default=0.0)
    ap.add_argument("--grade-out", type=Path, default=None)
    args = ap.parse_args(argv)

    mod = CANDIDATE_MODULES[args.task]
    meta = mod.META
    roles: tuple[str, ...] = tuple(meta["roles"])
    active = tuple(r.strip() for r in args.active_roles.split(",") if r.strip()) or roles
    port = args.port or int(meta["portal_port"])
    wmap = make_workspace_map(args.workspace_root, roles)

    if args.cmd == "build":
        if args.tickets_root is not None:
            args.tickets_root.mkdir(parents=True, exist_ok=True)
        info = mod.build_pristine(wmap, args.studio_root, args.backend_root, args.tickets_root)
        print(json.dumps({"ok": True, "task": args.task, "info": info}))
        return 0

    if args.cmd == "serve_portal":
        srv = mod.start_portal_server(args.backend_root, port=port)
        if args.boot_file is not None:
            write_json(args.boot_file, {"port": port, "url": f"http://127.0.0.1:{port}"})
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            srv.server_close()
        return 0

    if args.boot_file is not None and args.boot_file.is_file():
        binfo = read_json_safe(args.boot_file)
        if isinstance(binfo.get("port"), int):
            port = int(binfo["port"])

    if args.cmd == "boot_desktop":
        mod.boot_desktop_apps(wmap, args.studio_root, args.backend_root, port=port, active_roles=active)
        print(json.dumps({"ok": True}))
        return 0

    if args.cmd == "solve_role":
        if str(meta.get("protocol")) == "explicit_collab":
            mod.solve_role(args.role, wmap, args.studio_root, args.backend_root, port=port, careful=bool(args.careful or not args.solo), solo=bool(args.solo))
        else:
            mod.solve_role(args.role, wmap, args.studio_root, args.backend_root, port=port, careful=bool(args.careful))
        print(json.dumps({"ok": True}))
        return 0

    if args.cmd == "naive_race":
        mod.naive_race(wmap, args.studio_root, args.backend_root, port=port)
        print(json.dumps({"ok": True}))
        return 0

    if args.cmd == "careful_conc":
        t0 = time.monotonic()
        mod.careful_conc(wmap, args.studio_root, args.backend_root, port=port)
        print(json.dumps({"ok": True, "elapsed_s": round(time.monotonic() - t0, 3)}))
        return 0

    if args.cmd == "grade":
        res = mod.grade(wmap, args.studio_root, args.backend_root, wall_seconds=args.wall_seconds, active_roles=active)
        if args.grade_out is not None:
            write_json(args.grade_out, res)
        print(json.dumps(res, ensure_ascii=False))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "ALL_SN_IDS",
    "CANDIDATE_MODULES",
    "GAMEATLAS_IDS",
    "GAMEPLAY_IDS",
    "PPT_IDS",
    "SN_BLIND_IDS",
    "SN_BY_ID",
    "SN_CATALOG",
    "SN_DISPATCH_POLICIES",
    "SN_DISPATCH_POLICY_BY_ID",
    "SN_EXPLICIT_COLLAB_IDS",
    "SN_PEER_AWARE_SUBAGENT_IDS",
    "SN_TIER1_COLLAB_IDS",
    "SN_TIER2_UNRELATED_OS_IDS",
    "SN_TIER3_PARTIAL_SHARED_SW_IDS",
    "WEB_IDS",
    "augment_sn_ticket_for_shared_dispatch",
    "make_workspace_map",
]
