# -*- coding: utf-8 -*-
"""汇总构建全量分类任务目录与统计指标，落盘至 workbench/data/catalog.json。"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from zh_dictionary import ORIGIN_LINES, SUITES_META
from .auto_discover import discover_catalog_suites
from .auto_runs_csv import auto_attach_all_trajectories, ingest_csv_and_pair_files
from .common import WORKBENCH_ROOT, read_json_safe
from .external_suites import build_external_suites
from .mourn_suites import build_mourn_19case, build_mourn_human_agent_and_collab, build_mourn_vseries
from .yuke_arenas import build_yuke_quad_and_thematic, build_yuke_ultra_and_stealth
from .yuke_preempt_base import build_yuke_paragui_base, build_yuke_real_preemption
from .yuke_races_lh import build_yuke_pilots_and_lh, build_yuke_prof_races

CATALOG_PATH = WORKBENCH_ROOT / "data" / "catalog.json"
OVERRIDES_PATH = WORKBENCH_ROOT / "data" / "task_overrides.json"


def load_overrides() -> dict[str, dict[str, Any]]:
    data = read_json_safe(OVERRIDES_PATH)
    return data if isinstance(data, dict) else {}


def save_task_override(task_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    OVERRIDES_PATH.parent.mkdir(parents=True, exist_ok=True)
    all_ov = load_overrides()
    entry = {
        "tuning_status": str(payload.get("tuning_status") or "待评估"),
        "priority": str(payload.get("priority") or "常规"),
        "proposed_timeout_s": str(payload.get("proposed_timeout_s") or ""),
        "proposed_step_budget": str(payload.get("proposed_step_budget") or ""),
        "conflict_adjustment": str(payload.get("conflict_adjustment") or ""),
        "oracle_adjustment": str(payload.get("oracle_adjustment") or ""),
        "notes": str(payload.get("notes") or ""),
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
    }
    all_ov[task_id] = entry
    OVERRIDES_PATH.write_text(json.dumps(all_ov, ensure_ascii=False, indent=2), encoding="utf-8")
    return entry


def build_full_catalog() -> dict[str, Any]:
    tasks: list[dict[str, Any]] = []
    tasks.extend(build_mourn_19case())
    tasks.extend(build_mourn_vseries())
    tasks.extend(build_mourn_human_agent_and_collab())
    tasks.extend(build_yuke_prof_races())
    tasks.extend(build_yuke_pilots_and_lh())
    tasks.extend(build_yuke_quad_and_thematic())
    tasks.extend(build_yuke_ultra_and_stealth())
    tasks.extend(build_yuke_real_preemption())
    tasks.extend(build_yuke_paragui_base())
    tasks.extend(build_external_suites())

    existing_ids = {t["id"] for t in tasks}
    known_suite_ids = set(SUITES_META.keys())
    auto_tasks, dynamic_suites = discover_catalog_suites(existing_ids, known_suite_ids)
    tasks.extend(auto_tasks)
    ingest_csv_and_pair_files(tasks, existing_ids)
    auto_attach_all_trajectories(tasks)

    suite_counts: dict[str, dict[str, int]] = {}
    for t in tasks:
        sid = t["suite_id"]
        sc = suite_counts.setdefault(sid, {"task_count": 0, "traj_task_count": 0, "traj_bundle_count": 0, "video_task_count": 0})
        sc["task_count"] += 1
        if t["trajectory_count"] > 0:
            sc["traj_task_count"] += 1
            sc["traj_bundle_count"] += t["trajectory_count"]
        if t["has_video"]:
            sc["video_task_count"] += 1

    suites_out = []
    all_suites_meta = list(SUITES_META.items()) + [(ds["id"], ds) for ds in dynamic_suites]
    for sid, meta in all_suites_meta:
        st = suite_counts.get(sid, {"task_count": 0, "traj_task_count": 0, "traj_bundle_count": 0, "video_task_count": 0})
        suites_out.append({**meta, **st})

    origin_out = []
    for orig in ORIGIN_LINES:
        oid = orig["id"]
        o_tasks = [t for t in tasks if t["origin_line"] == oid]
        origin_out.append({
            **orig,
            "task_count": len(o_tasks),
            "suite_count": sum(1 for s in suites_out if s["origin_line"] == oid),
            "traj_bundle_count": sum(t["trajectory_count"] for t in o_tasks),
        })

    catalog = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "summary": {
            "total_tasks": len(tasks),
            "total_suites": len(suites_out),
            "tasks_with_trajectories": sum(1 for t in tasks if t["trajectory_count"] > 0),
            "total_trajectory_bundles": sum(t["trajectory_count"] for t in tasks),
            "tasks_with_videos": sum(1 for t in tasks if t["has_video"]),
            "evaluated_tasks": sum(1 for t in tasks if SUITES_META.get(t["suite_id"], {}).get("evaluated")),
        },
        "origin_lines": origin_out,
        "suites": suites_out,
        "tasks": tasks,
    }
    CATALOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CATALOG_PATH.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
    return catalog


if __name__ == "__main__":
    cat = build_full_catalog()
    print("Built catalog:", json.dumps(cat["summary"], ensure_ascii=False))
    for s in cat["suites"]:
        print(f"  {s['id']:24s} tasks={s['task_count']:3d} trajs={s['traj_bundle_count']:3d} videos={s['video_task_count']:2d} | {s['short_name']}")
