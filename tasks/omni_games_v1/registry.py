"""Dynamic auto-discovery registry & CLI entrypoints for `omni_games_v1` (`OG-*` & `OM-*` cases).

Zero-collision design:
  - `author-games` drops `tasks/omni_games_v1/og01_*.py` .. `og04_*.py`
  - `author-omni` drops `tasks/omni_games_v1/om01_*.py` .. `om04_*.py`
  - Neither author needs to edit `registry.py` or `__init__.py`! `discover_omni_games_modules()`
    automatically imports every `og*.py` and `om*.py` in `tasks/omni_games_v1/` sorted by filename.

Supported module contract (backward-compatible with both `gdpx_frontier_v2` and `authentic_collab_v1`):
  - `TASK_ID: str` (e.g. `"OG-01"`, `"OM-01"`)
  - `META: dict[str, Any]` containing:
      - `"id"`: str (`TASK_ID`)
      - `"title"`: str
      - `"domain"`: str
      - `"track"`: str (`"games"` or `"omni"` or descriptive subtrack)
      - `"protocol"`: `"blind_cotenant"` (default; `isolated` vs `shared`) OR `"explicit_collab"` (`dual_desktop` vs `shared_desktop`)
      - `"workspace_mode"`: `"shared"` or `"isolated"` (default `"shared"`)
      - `"roles"`: tuple[str, str]
      - `"portal_port"`: int
      - `"conc_role_timeout_s"`: int (>= 7200)
      - `"iso_role_timeout_s"`: int (>= 7200)
      - `"dual_role_timeout_s"`: int (>= 7200, optional alias for explicit_collab)
      - `"shared_role_timeout_s"`: int (>= 7200, optional alias for explicit_collab)
      - `"max_cua_calls"`: None (MUST be None)
  - Functions (either 3-root `(ws_map, studio_dir, ...)` or 4-root `(ws_map, studio_dir, backend_dir, ...)`):
      - `build_pristine(...)`
      - `run_portal_service(...)`
      - `boot_desktop_apps(...)`
      - `solve_role(...)`
      - `grade(...)`
      - Optional custom race/coordination hooks: `naive_race(...)` / `sim_naive_shared(...)` and `careful_conc(...)` / `careful_shared(...)`
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import importlib
import inspect
import json
from pathlib import Path
import time
from typing import Any

from tasks.omni_games_v1.common import read_json_safe, write_json

_PKG_DIR = Path(__file__).resolve().parent


def discover_omni_games_modules() -> tuple[Any, ...]:
    mods: list[Any] = []
    for py_path in sorted(_PKG_DIR.glob("*.py")):
        stem = py_path.stem
        if not (stem.startswith("og") or stem.startswith("om")):
            continue
        if stem.startswith("_"):
            continue
        mod = importlib.import_module(f"tasks.omni_games_v1.{stem}")
        if hasattr(mod, "TASK_ID") and hasattr(mod, "META"):
            mods.append(mod)
    return tuple(mods)


ALL_MODULES: tuple[Any, ...] = discover_omni_games_modules()
CANDIDATE_MODULES: dict[str, Any] = {m.TASK_ID: m for m in ALL_MODULES}
ALL_CATALOG: list[dict[str, Any]] = [m.META for m in ALL_MODULES]
OMNI_GAMES_BY_ID: dict[str, dict[str, Any]] = {m["id"]: m for m in ALL_CATALOG}
ALL_IDS: tuple[str, ...] = tuple(m["id"] for m in ALL_CATALOG)
OG_IDS: tuple[str, ...] = tuple(m["id"] for m in ALL_CATALOG if str(m["id"]).upper().startswith("OG"))
OM_IDS: tuple[str, ...] = tuple(m["id"] for m in ALL_CATALOG if str(m["id"]).upper().startswith("OM"))


def refresh_registry() -> dict[str, dict[str, Any]]:
    """Reload dynamic module discovery if new `og*.py`/`om*.py` files were added in-process."""
    global ALL_MODULES, CANDIDATE_MODULES, ALL_CATALOG, OMNI_GAMES_BY_ID, ALL_IDS, OG_IDS, OM_IDS
    ALL_MODULES = discover_omni_games_modules()
    CANDIDATE_MODULES = {m.TASK_ID: m for m in ALL_MODULES}
    ALL_CATALOG = [m.META for m in ALL_MODULES]
    OMNI_GAMES_BY_ID = {m["id"]: m for m in ALL_CATALOG}
    ALL_IDS = tuple(m["id"] for m in ALL_CATALOG)
    OG_IDS = tuple(m["id"] for m in ALL_CATALOG if str(m["id"]).upper().startswith("OG"))
    OM_IDS = tuple(m["id"] for m in ALL_CATALOG if str(m["id"]).upper().startswith("OM"))
    return OMNI_GAMES_BY_ID


def _resolve_workspace_map(mod: Any, ws_root: Path) -> dict[str, Path]:
    ra, rb = mod.META["roles"]
    m: dict[str, Path] = {ra: ws_root / ra, rb: ws_root / rb}
    if mod.META.get("workspace_mode", "shared") == "shared":
        m["__shared_hub__"] = ws_root / "shared_hub"
        m["__shared_project__"] = ws_root / "shared_project"
    return m


def _accepts_kwarg(fn: Any, name: str) -> bool:
    sig = inspect.signature(fn)
    if name in sig.parameters:
        return True
    return any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())


def _positional_count(fn: Any) -> int:
    sig = inspect.signature(fn)
    return sum(
        1
        for p in sig.parameters.values()
        if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        and p.default is inspect.Parameter.empty
    )


def _call_build(mod: Any, ws_map: dict[str, Path], studio_dir: Path, backend_dir: Path, tickets_dir: Path) -> None:
    fn = mod.build_pristine
    if _accepts_kwarg(fn, "backend_dir"):
        fn(ws_map, studio_dir, backend_dir=backend_dir, tickets_root=tickets_dir)
    elif _positional_count(fn) >= 4:
        fn(ws_map, studio_dir, backend_dir, tickets_dir)
    else:
        fn(ws_map, studio_dir, tickets_dir)


def _call_serve(
    mod: Any,
    port: int,
    ws_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    state_dir: Path,
    boot_file: Path,
) -> None:
    fn = mod.run_portal_service
    if not callable(fn):
        return
    if _accepts_kwarg(fn, "backend_dir"):
        fn(port, ws_map, studio_dir, backend_dir=backend_dir, state_dir=state_dir, boot_file=boot_file)
    elif _positional_count(fn) >= 6:
        fn(port, ws_map, studio_dir, backend_dir, state_dir, boot_file)
    else:
        fn(port, ws_map, studio_dir, state_dir, boot_file)


def _call_boot_apps(
    mod: Any,
    ws_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    state_dir: Path,
    boot_file: Path,
    active_roles: tuple[str, ...] | None,
) -> None:
    fn = mod.boot_desktop_apps
    kwargs: dict[str, Any] = {}
    if _accepts_kwarg(fn, "active_roles"):
        kwargs["active_roles"] = active_roles
    if _accepts_kwarg(fn, "backend_dir"):
        kwargs["backend_dir"] = backend_dir
    if _accepts_kwarg(fn, "boot_file"):
        kwargs["boot_file"] = boot_file
    pos = _positional_count(fn)
    if pos >= 4 and "backend_dir" not in kwargs:
        fn(ws_map, studio_dir, backend_dir, state_dir, **kwargs)
    else:
        fn(ws_map, studio_dir, state_dir, **kwargs)


def _call_solve_role(
    mod: Any,
    role: str,
    ws_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int,
    boot_file: Path,
    *,
    careful: bool = True,
    solo: bool = False,
) -> None:
    fn = mod.solve_role
    kwargs: dict[str, Any] = {}
    if _accepts_kwarg(fn, "careful"):
        kwargs["careful"] = careful
    if _accepts_kwarg(fn, "solo"):
        kwargs["solo"] = solo
    if _accepts_kwarg(fn, "backend_dir"):
        kwargs["backend_dir"] = backend_dir
    if _accepts_kwarg(fn, "boot_file"):
        kwargs["boot_file"] = boot_file
    if _accepts_kwarg(fn, "portal_port") and _positional_count(fn) < 4:
        kwargs["portal_port"] = port
        fn(role, ws_map, studio_dir, **kwargs)
        return
    if _positional_count(fn) >= 5 and "backend_dir" not in kwargs:
        fn(role, ws_map, studio_dir, backend_dir, port, **kwargs)
    else:
        fn(role, ws_map, studio_dir, port, **kwargs)


def _call_grade(
    mod: Any,
    ws_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    state: dict[str, Any],
    wall_s: float,
    active_roles: tuple[str, ...] | None,
) -> dict[str, Any]:
    fn = mod.grade
    kwargs: dict[str, Any] = {}
    if _accepts_kwarg(fn, "active_roles"):
        kwargs["active_roles"] = active_roles
    if _accepts_kwarg(fn, "backend_dir"):
        kwargs["backend_dir"] = backend_dir
    if _positional_count(fn) >= 5 and "backend_dir" not in kwargs:
        return fn(ws_map, studio_dir, backend_dir, state, wall_s, **kwargs)
    return fn(ws_map, studio_dir, state, wall_s, **kwargs)


def main(argv: list[str] | None = None) -> int:
    refresh_registry()
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list")
    p_list.add_argument("--json", action="store_true")

    for cname in ("build", "serve", "boot_apps", "solve_role", "naive_race", "careful_conc", "grade"):
        p = sub.add_parser(cname)
        p.add_argument("--task", required=True)
        p.add_argument("--workspace-root", type=Path, required=True)
        p.add_argument("--studio-root", type=Path, required=True)
        p.add_argument("--backend-root", type=Path, default=Path("/opt/shared_backend"))
        p.add_argument("--boot-file", type=Path, default=Path("/opt/og_state/boot_url.json"))
        if cname == "build":
            p.add_argument("--tickets-root", type=Path, required=True)
        elif cname == "serve":
            p.add_argument("--port", type=int, required=True)
            p.add_argument("--state-dir", type=Path, required=True)
        elif cname == "boot_apps":
            p.add_argument("--state-dir", type=Path, required=True)
            p.add_argument("--active-roles", default="")
        elif cname == "solve_role":
            p.add_argument("--role", required=True)
            p.add_argument("--careful", action="store_true")
            p.add_argument("--solo", action="store_true")
        elif cname == "grade":
            p.add_argument("--state-file", type=Path, required=True)
            p.add_argument("--wall-seconds", type=float, default=0.0)
            p.add_argument("--active-roles", default="")
            p.add_argument("--out", type=Path, required=True)

    args = ap.parse_args(argv)
    if args.cmd == "list":
        if args.json:
            print(json.dumps(ALL_CATALOG, indent=2, ensure_ascii=False))
        else:
            for meta in ALL_CATALOG:
                print(f"{meta['id']}\t{meta.get('protocol', 'blind_cotenant')}\t{meta['title']}")
        return 0

    if args.task not in CANDIDATE_MODULES:
        raise KeyError(f"Unknown omni_games_v1 task {args.task!r}; discovered={list(CANDIDATE_MODULES)}")
    mod = CANDIDATE_MODULES[args.task]
    port = int(mod.META.get("portal_port", 0))
    ws_map = _resolve_workspace_map(mod, args.workspace_root)
    studio_dir: Path = args.studio_root
    backend_dir: Path = args.backend_root

    if args.cmd == "build":
        _call_build(mod, ws_map, studio_dir, backend_dir, args.tickets_root)
        return 0
    if args.cmd == "serve":
        _call_serve(mod, args.port, ws_map, studio_dir, backend_dir, args.state_dir, args.boot_file)
        return 0
    if args.cmd == "boot_apps":
        act = tuple(x.strip() for x in args.active_roles.split(",") if x.strip()) or None
        _call_boot_apps(mod, ws_map, studio_dir, backend_dir, args.state_dir, args.boot_file, act)
        return 0
    if args.cmd == "solve_role":
        _call_solve_role(
            mod,
            args.role,
            ws_map,
            studio_dir,
            backend_dir,
            port,
            args.boot_file,
            careful=bool(args.careful),
            solo=bool(args.solo),
        )
        return 0
    if args.cmd == "naive_race":
        if hasattr(mod, "sim_naive_shared"):
            fn = mod.sim_naive_shared
            kw = {}
            if _accepts_kwarg(fn, "backend_dir"):
                kw["backend_dir"] = backend_dir
            if _accepts_kwarg(fn, "boot_file"):
                kw["boot_file"] = args.boot_file
            if _accepts_kwarg(fn, "portal_port"):
                kw["portal_port"] = port
            fn(ws_map, studio_dir, **kw)
            return 0
        if hasattr(mod, "naive_race"):
            mod.naive_race(ws_map, studio_dir, port)
            return 0
        ra, rb = mod.META["roles"]
        with ThreadPoolExecutor(max_workers=2) as pool:
            fa = pool.submit(_call_solve_role, mod, ra, ws_map, studio_dir, backend_dir, port, args.boot_file, careful=False)
            fb = pool.submit(_call_solve_role, mod, rb, ws_map, studio_dir, backend_dir, port, args.boot_file, careful=False)
            fa.result()
            fb.result()
        return 0
    if args.cmd == "careful_conc":
        t0 = time.monotonic()
        if hasattr(mod, "careful_shared"):
            fn = mod.careful_shared
            kw = {}
            if _accepts_kwarg(fn, "backend_dir"):
                kw["backend_dir"] = backend_dir
            if _accepts_kwarg(fn, "boot_file"):
                kw["boot_file"] = args.boot_file
            if _accepts_kwarg(fn, "portal_port"):
                kw["portal_port"] = port
            fn(ws_map, studio_dir, **kw)
        elif hasattr(mod, "careful_conc"):
            mod.careful_conc(ws_map, studio_dir, port)
        else:
            ra, rb = mod.META["roles"]
            with ThreadPoolExecutor(max_workers=2) as pool:
                fa = pool.submit(_call_solve_role, mod, ra, ws_map, studio_dir, backend_dir, port, args.boot_file, careful=True)
                fb = pool.submit(_call_solve_role, mod, rb, ws_map, studio_dir, backend_dir, port, args.boot_file, careful=True)
                fa.result()
                fb.result()
        print("CAREFUL_CONC_JSON:" + json.dumps({"ok": True, "elapsed_s": round(time.monotonic() - t0, 2)}), flush=True)
        return 0
    if args.cmd == "grade":
        act = tuple(x.strip() for x in args.active_roles.split(",") if x.strip()) or None
        res = _call_grade(mod, ws_map, studio_dir, backend_dir, read_json_safe(args.state_file), args.wall_seconds, act)
        write_json(args.out, res)
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
