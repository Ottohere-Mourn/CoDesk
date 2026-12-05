# -*- coding: utf-8 -*-
"""全自动任务套件、运行轨迹包、成绩单与关键帧截图发现引擎。"""
from __future__ import annotations

import csv
import importlib
import re
from pathlib import Path
from typing import Any

from .common import (
    CODESK_ROOT,
    extract_gates_zh,
    extract_py_instruction,
    make_task_record,
    read_json_safe,
    rel_codesk,
)


def discover_catalog_suites(existing_ids: set[str], known_suite_ids: set[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """自动扫描 CoDesk/tasks/*/catalog.py 中尚未纳入的任务（含 stealth_dual_v1 及未来新套件）。"""
    new_tasks: list[dict[str, Any]] = []
    dynamic_suites: list[dict[str, Any]] = []
    manifest_index = _load_all_manifest_entries()

    tasks_dir = CODESK_ROOT / "tasks"
    for pkg_dir in sorted(tasks_dir.iterdir()):
        if not pkg_dir.is_dir() or not (pkg_dir / "catalog.py").is_file():
            continue
        pkg_name = pkg_dir.name
        mod_name = f"tasks.{pkg_name}.catalog"
        try:
            mod = importlib.import_module(mod_name)
        except Exception:
            continue
        cat_lists = [
            getattr(mod, attr)
            for attr in dir(mod)
            if attr.endswith("_CATALOG") and isinstance(getattr(mod, attr), (list, tuple)) and getattr(mod, attr)
        ]
        if not cat_lists:
            continue
        items = cat_lists[0]
        suite_id = "yuke_stealth_dual" if pkg_name == "stealth_dual_v1" else f"auto_{pkg_name}"
        added_for_pkg = 0
        for raw in items:
            spec = raw if isinstance(raw, dict) else {k: getattr(raw, k) for k in dir(raw) if not k.startswith("_") and not callable(getattr(raw, k))}
            tid = str(spec.get("id") or spec.get("key") or "")
            if not tid or tid in existing_ids:
                continue
            existing_ids.add(tid)
            added_for_pkg += 1
            roles_tup = spec.get("roles") or ("Role A", "Role B")
            if isinstance(roles_tup, str):
                roles_tup = (roles_tup,)
            sw_raw = str(spec.get("real_software") or spec.get("software_stack") or spec.get("software") or spec.get("canonical_project") or "混合桌面环境")
            websites = spec.get("real_websites") or []
            m_results = manifest_index.get(tid, [])
            doc_candidates = [f"tasks/{pkg_name}/catalog.py"]
            if pkg_name == "stealth_dual_v1":
                doc_candidates.append("docs/STEALTH_DUAL_V1_SOL61_ASTRA_20261119_ZH.md")
            new_tasks.append(make_task_record(
                task_id=tid,
                suite_id=suite_id,
                origin_line="yuke",
                title_zh=f"{tid} · {spec.get('title', tid)}",
                subtitle=f"{spec.get('domain', '')} ({spec.get('arena', spec.get('category', pkg_name))})".strip(" ()"),
                concurrency=f"{len(roles_tup)} 智能体 {tuple(roles_tup)}",
                interaction_mode="全混合 GUI + CLI + 真实软件与物理台架",
                software=[s.strip() for s in sw_raw.split("+") if s.strip()],
                conflict_family_zh=str(spec.get("domain") or spec.get("category") or f"自动发现套件 ({pkg_name})"),
                conflict_point_zh=str(spec.get("canary_description") or spec.get("title") or f"{pkg_name} 共享工程竞争场景"),
                roles=[{"role": str(r), "goal_zh": f"执行 {r} 独立工单任务并完成工程交付与门户申报"} for r in roles_tup],
                initial_resources=[
                    f"主工程文件: /workspace/{spec.get('canonical_project', '-')}",
                    f"软件环境: {sw_raw}",
                ] + ([f"公网源 ({len(websites)}个): {', '.join(websites[:4])}"] if websites else []),
                budget_spec={k: spec[k] for k in ("conc_role_timeout_s", "portal_port", "seq_order") if k in spec},
                evaluation_metrics=["跨角色全局工程不变量达标 (Joint Pass)", "工单结案与终局状态一致性"],
                model_results=m_results or [{"model": "最新套件", "mode": "自动发现", "summary": "见关联轨迹或成绩单"}],
                headline_status="双模 0/15 隐蔽拦住" if pkg_name == "stealth_dual_v1" else "自动纳入",
                source_files=[p for p in doc_candidates if (CODESK_ROOT / p).is_file()],
                tags=[pkg_name, str(spec.get("arena") or "")],
            ))
        if added_for_pkg > 0 and suite_id not in known_suite_ids:
            dynamic_suites.append({
                "id": suite_id,
                "origin_line": "yuke",
                "name": f"自动发现套件 · {pkg_name} ({added_for_pkg} 项)",
                "short_name": pkg_name,
                "concurrency": "多智能体",
                "interaction_mode": "全混合 GUI + CLI",
                "evaluated": True,
                "summary": f"从 CoDesk/tasks/{pkg_name}/catalog.py 自动扫描纳入的任务套件。",
            })
    return (new_tasks, dynamic_suites)


def _load_all_manifest_entries() -> dict[str, list[dict[str, str]]]:
    """扫描 docs/results-manifests/*.json 提取各任务的最新模型成绩。"""
    out: dict[str, list[dict[str, str]]] = {}
    m_dir = CODESK_ROOT / "docs/results-manifests"
    if not m_dir.is_dir():
        return out
    for jf in sorted(m_dir.glob("*.json")):
        if "selfval" in jf.name:
            continue
        data = read_json_safe(jf)
        if not isinstance(data, dict):
            continue
        for key in ("concurrent_2agent_results", "concurrent_4agent_results"):
            grp = data.get(key)
            if isinstance(grp, dict):
                for model_name, tmap in grp.items():
                    if isinstance(tmap, dict):
                        for tid, rec in tmap.items():
                            if isinstance(rec, dict):
                                jp = "PASS" if rec.get("joint_pass") else ("FAIL(隐蔽瞒过)" if rec.get("stealth_race_fooled") else "FAIL")
                                wm = round(float(rec.get("wall_seconds") or 0) / 60.0, 1)
                                inv = rec.get("cross_role_invariant_score", "-")
                                out.setdefault(tid, []).append({
                                    "model": model_name,
                                    "mode": "同机并发",
                                    "summary": f"{jp} · 不变量={inv} · {wm}m",
                                })
    return out
