# -*- coding: utf-8 -*-
"""自动扫描 case-catalog.csv、新增 task_*.py 配对、关键帧截图以及全量 runs/ 轨迹目录。"""
from __future__ import annotations

import csv
import os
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


def _norm_csv_id(cid: str, by_id: dict[str, dict[str, Any]]) -> str | None:
    if cid in by_id:
        return cid
    if cid == "pg_e1" and "PG-E1" in by_id:
        return "PG-E1"
    m = re.match(r"^V0*(\d+)$", cid)
    if m and f"PG-V{m.group(1)}" in by_id:
        return f"PG-V{m.group(1)}"
    return None


def ingest_csv_and_pair_files(tasks: list[dict[str, Any]], existing_ids: set[str]) -> None:
    by_id = {t["id"]: t for t in tasks}
    csv_path = CODESK_ROOT / "docs/our_cases/case-catalog.csv"
    if csv_path.is_file():
        with csv_path.open("r", encoding="utf-8-sig", errors="replace") as fh:
            for row in csv.DictReader(fh):
                raw_id = (row.get("case_id") or "").strip()
                if not raw_id:
                    continue
                shot_rel = (row.get("screenshot_file") or "").strip()
                shot_full = f"docs/our_cases/{shot_rel}" if shot_rel and (CODESK_ROOT / "docs/our_cases" / shot_rel).is_file() else ""
                matched = _norm_csv_id(raw_id, by_id)
                if matched:
                    if shot_full:
                        by_id[matched]["key_screenshot"] = shot_full
                    continue
                if raw_id in existing_ids:
                    continue
                existing_ids.add(raw_id)
                is_mech = raw_id.upper().startswith("MECH")
                suite_id = "mourn_mech_expansion" if is_mech else "mourn_vseries"
                roles_list = _extract_mech_or_pg_roles(raw_id)
                src_doc = (row.get("source_doc") or "").split("§")[0].split("；")[0].strip()
                srcs = [p for p in [src_doc] + _find_task_py_rels(raw_id) if p and (CODESK_ROOT / p).is_file()]
                ev_state = (row.get("evidence_state") or "").strip()
                rec = make_task_record(
                    task_id=raw_id,
                    suite_id=suite_id,
                    origin_line="mourn",
                    title_zh=f"{raw_id} · {(row.get('text_summary') or raw_id).strip()}",
                    subtitle=(row.get("family") or "").strip(),
                    concurrency="2 智能体",
                    interaction_mode="纯 GUI 三臂 (MA-ID / Shared / Shared+Lock)",
                    software=["LibreOffice Calc / Writer", "Chromium", "X11 Desktop"],
                    conflict_family_zh=(row.get("family") or "桌面共享状态冲突").strip(),
                    conflict_point_zh=(row.get("text_summary") or "").strip(),
                    roles=roles_list,
                    initial_resources=["OSWorld Ubuntu Guest 预置工作簿/文档与夹具 (build_*_assets.py)"],
                    budget_spec={"arms": "MA-ID / Shared / Shared+PerActionLock"},
                    evaluation_metrics=["双角色业务记录与文档终态全部匹配 Oracle 金标", "临时编辑已按预期回退且无关行零污染"],
                    model_results=[{"model": "GPT-6-Sol / 控制验证", "mode": "三臂审计", "summary": ev_state or "见关联报告"}],
                    headline_status="满足三臂命中" if "满足" in ev_state else "机制扩展验证",
                    source_files=srcs,
                    tags=["机制扩展", raw_id],
                )
                if shot_full:
                    rec["key_screenshot"] = shot_full
                tasks.append(rec)
                by_id[raw_id] = rec

    # 自动兜底扫描 tasks/mechanism_expansion_v1/task_mechXXa.py 及 tasks/paragui/task_pgvXX*.py 新增未入表文件
    mech_dir = CODESK_ROOT / "tasks/mechanism_expansion_v1"
    if mech_dir.is_dir():
        for pa in sorted(mech_dir.glob("task_*a.py")):
            stem = pa.stem[len("task_"):-1].upper()
            if stem in existing_ids:
                continue
            existing_ids.add(stem)
            tasks.append(make_task_record(
                task_id=stem,
                suite_id="mourn_mech_expansion",
                origin_line="mourn",
                title_zh=f"{stem} · 自动发现机制扩展任务对",
                concurrency="2 智能体",
                interaction_mode="纯 GUI 三臂",
                software=["LibreOffice / Chromium"],
                conflict_family_zh="机制扩展自动发现",
                conflict_point_zh="从 tasks/mechanism_expansion_v1 自动扫描发现的新增双角色任务。",
                roles=_extract_mech_or_pg_roles(stem),
                initial_resources=["tasks/mechanism_expansion_v1 资产生成器"],
                evaluation_metrics=["确定性 Oracle 双角色判分"],
                model_results=[{"model": "待归档", "mode": "自动发现", "summary": "新落盘任务代码"}],
                headline_status="新增任务",
                source_files=_find_task_py_rels(stem),
            ))


def _find_task_py_rels(raw_id: str) -> list[str]:
    low = raw_id.lower().replace("-", "")
    hits: list[str] = []
    for sub in ("tasks/mechanism_expansion_v1", "tasks/paragui"):
        d = CODESK_ROOT / sub
        if d.is_dir():
            for p in sorted(d.glob(f"*{low}*.py")):
                hits.append(rel_codesk(p))
    return hits[:4]


def _extract_mech_or_pg_roles(raw_id: str) -> list[dict[str, str]]:
    rels = _find_task_py_rels(raw_id)
    task_pys = [CODESK_ROOT / r for r in rels if Path(r).name.startswith("task_")]
    if len(task_pys) >= 2:
        da, ia = extract_py_instruction(task_pys[0])
        db, ib = extract_py_instruction(task_pys[1])
        return [
            {"role": f"Role A ({task_pys[0].stem})", "goal_zh": da or task_pys[0].stem, "prompt": ia},
            {"role": f"Role B ({task_pys[1].stem})", "goal_zh": db or task_pys[1].stem, "prompt": ib},
        ]
    return [{"role": "Role A", "goal_zh": "见任务卡说明"}, {"role": "Role B", "goal_zh": "见任务卡说明"}]


def auto_attach_all_trajectories(tasks: list[dict[str, Any]]) -> None:
    """通用扫描 CoDesk/runs/comparisons 与 trajectories 下所有轨迹目录并自动挂载到对应任务。"""
    by_id = {t["id"]: t for t in tasks}
    # 挂载 MECH01..09 Qwen CUA Driver 0.27.0 + Codex CLI 实测三臂与桌面录像
    qwen_cua_root = CODESK_ROOT / "runs/comparisons/mech-qwen-cua-sol61-20261120"
    qwen_vid_root = CODESK_ROOT / "runs/videos/mech-qwen-cua-cpu15-20261120/raw"
    if qwen_cua_root.is_dir():
        for idx in range(1, 10):
            tid = f"MECH0{idx}"
            cid = f"MECH-0{idx}"
            task = by_id.get(tid)
            cdir = qwen_cua_root / cid
            if not task or not cdir.is_dir():
                continue
            mode_summaries = []
            for mode, m_zh in (
                ("isolated", "Isolated 独立双桌面 (+CLI)"),
                ("shared-full-cli", "Shared Qwen-CUA + Full CLI"),
                ("shared-cua-mcp", "Shared Qwen-CUA 纯驱动 MCP"),
            ):
                mdir = cdir / mode
                rj = read_json_safe(mdir / "run.json")
                if not isinstance(rj, dict):
                    continue
                sc = rj.get("scores") or {}
                a_s, b_s, jp = sc.get("A", 0.0), sc.get("B", 0.0), bool(sc.get("joint_pass"))
                mode_summaries.append(f"{mode}: {'PASS' if jp else 'FAIL'} ({a_s}/{b_s})")
                vids = []
                mp4_file = qwen_vid_root / f"{cid.lower()}-{mode}.mp4"
                if mp4_file.is_file():
                    vids.append({"label": f"{cid} · {m_zh} 1x X11 桌面录像", "path": rel_codesk(mp4_file)})
                    task["has_video"] = True
                rel_m = rel_codesk(mdir)
                if rel_m not in {tr["path"] for tr in task["trajectories"]}:
                    task["trajectories"].append({
                        "label": f"{cid} · Qwen CUA Driver · {m_zh} ({'PASS' if jp else 'FAIL'} {a_s}/{b_s})",
                        "kind": "qwen_cua_run",
                        "path": rel_m,
                        "videos": vids,
                    })
            if mode_summaries:
                task["interaction_mode"] = "上游纯 GUI 三臂 + cpu15 Qwen-CUA + Codex CLI 三臂"
                task["model_results"].append({
                    "model": "gpt-6.1-sol (Qwen CUA Driver 0.27.0 + Codex)",
                    "mode": "Isolated / Shared+CLI / Shared-MCP",
                    "summary": " ｜ ".join(mode_summaries),
                })
                src_md = "docs/MECH01_09_QWEN_CUA_CODEX_CLI_20261120_ZH.md"
                if src_md not in task["source_files"]:
                    task["source_files"].append(src_md)
            task["trajectory_count"] = len(task["trajectories"])

    # 挂载 MECH01..09 Natural v2（去凑步数、零禁令真实场景版）三臂实测与桌面录像
    nat_v2_root = CODESK_ROOT / "runs/comparisons/mech-natural-v2-sol61-20261120"
    nat_v2_vid_root = CODESK_ROOT / "runs/videos/mech-natural-v2-cpu15-20261120/raw"
    if nat_v2_root.is_dir():
        for idx in range(1, 10):
            tid = f"MECH0{idx}"
            cid = f"MECH-0{idx}"
            task = by_id.get(tid)
            cdir = nat_v2_root / cid
            if not task or not cdir.is_dir():
                continue
            v2_summaries = []
            for mode, m_zh in (
                ("isolated", "Natural-v2 Isolated (+CLI)"),
                ("shared-full-cli", "Natural-v2 Shared Qwen-CUA + CLI"),
                ("shared-cua-mcp", "Natural-v2 Shared 纯 Qwen-CUA"),
            ):
                mdir = cdir / mode
                rj = read_json_safe(mdir / "run.json")
                if not isinstance(rj, dict):
                    continue
                sc = rj.get("scores") or {}
                a_s, b_s, jp = sc.get("A", 0.0), sc.get("B", 0.0), bool(sc.get("joint_pass"))
                v2_summaries.append(f"{mode}: {'PASS' if jp else 'FAIL'} ({a_s}/{b_s})")
                vids = []
                mp4_file = nat_v2_vid_root / f"{cid.lower()}-{mode}.mp4"
                if mp4_file.is_file():
                    vids.append({"label": f"{cid} · {m_zh} 1x X11 桌面录像", "path": rel_codesk(mp4_file)})
                    task["has_video"] = True
                rel_m = rel_codesk(mdir)
                if rel_m not in {tr["path"] for tr in task["trajectories"]}:
                    task["trajectories"].append({
                        "label": f"{cid} · {m_zh} ({'PASS' if jp else 'FAIL'} {a_s}/{b_s})",
                        "kind": "qwen_cua_run",
                        "path": rel_m,
                        "videos": vids,
                    })
            if v2_summaries:
                task["model_results"].append({
                    "model": "gpt-6.1-sol (Natural v2 去人工禁令版 + Qwen CUA)",
                    "mode": "Isolated / Shared+CLI / Shared-MCP",
                    "summary": " ｜ ".join(v2_summaries),
                })
                src_md2 = "docs/MECH01_09_NATURAL_V2_SOL61_20261120_ZH.md"
                if src_md2 not in task["source_files"]:
                    task["source_files"].append(src_md2)
            for m_tag, m_title in (
                ("gpt55-high", "gpt-5.5 (high)"),
                ("mai-code-2-flash", "copilot-mai-code-2-flash"),
                ("gemini-38-flash", "copilot-gemini-3.8-flash"),
            ):
                m_root = CODESK_ROOT / f"runs/comparisons/mech-natural-v2-{m_tag}-20261120" / cid
                m_vroot = CODESK_ROOT / f"runs/videos/mech-natural-v2-{m_tag}-20261120/raw"
                if not m_root.is_dir():
                    continue
                msums = []
                for mode in ("isolated", "shared-full-cli"):
                    mdir = m_root / mode
                    rj = read_json_safe(mdir / "run.json")
                    if not isinstance(rj, dict):
                        continue
                    sc = rj.get("scores") or {}
                    a_s, b_s, jp = sc.get("A", 0.0), sc.get("B", 0.0), bool(sc.get("joint_pass"))
                    msums.append(f"{mode}: {'PASS' if jp else 'FAIL'} ({a_s}/{b_s})")
                    vids = []
                    mp4_f = m_vroot / f"{cid.lower()}-{mode}.mp4"
                    if mp4_f.is_file():
                        vids.append({"label": f"{cid} · {m_title} · {mode} 录像", "path": rel_codesk(mp4_f)})
                        task["has_video"] = True
                    rel_m = rel_codesk(mdir)
                    if rel_m not in {tr["path"] for tr in task["trajectories"]}:
                        task["trajectories"].append({
                            "label": f"{cid} · Natural-v2 · {m_title} · {mode} ({'PASS' if jp else 'FAIL'} {a_s}/{b_s})",
                            "kind": "qwen_cua_run",
                            "path": rel_m,
                            "videos": vids,
                        })
                if msums:
                    task["model_results"].append({
                        "model": f"{m_title} (Natural v2 + Qwen CUA + CLI)",
                        "mode": "Isolated / Shared+CLI",
                        "summary": " ｜ ".join(msums),
                    })
                    mm_doc = "docs/MECH01_09_NATURAL_V2_MULTIMODEL_20261120_ZH.md"
                    if mm_doc not in task["source_files"]:
                        task["source_files"].append(mm_doc)
            task["trajectory_count"] = len(task["trajectories"])

    comp_root = CODESK_ROOT / "runs/comparisons"
    if not comp_root.is_dir():
        return
    for root, dirs, files in os.walk(comp_root):
        fset = set(files)
        is_actor_bundle = bool({"grade.json", "grade_shared.json", "grade_A.json", "report.json"} & fset)
        is_osworld = "trace.jsonl" in fset
        is_timeline = "timeline.jsonl" in fset
        if not (is_actor_bundle or is_osworld or is_timeline):
            continue
        p = Path(root)
        rel = rel_codesk(p)
        parts = rel.split("/")
        matched_tid = None
        for seg in reversed(parts):
            if seg in by_id:
                matched_tid = seg
                break
        if not matched_tid and "grade.json" in fset:
            g = read_json_safe(p / "grade.json")
            if isinstance(g, dict) and str(g.get("task_id")) in by_id:
                matched_tid = str(g["task_id"])
        if not matched_tid:
            continue
        task = by_id[matched_tid]
        existing_paths = {tr["path"] for tr in task["trajectories"]}
        if rel in existing_paths:
            continue
        kind = "osworld_run" if is_osworld else ("weave_or_shared" if is_timeline else "actor_dir")
        ctx_parts = [x for x in parts[2:] if x != matched_tid]
        label = f"{matched_tid} · {' / '.join(ctx_parts[-2:])}" if ctx_parts else f"{matched_tid} · 自动发现轨迹"
        task["trajectories"].append({"label": label, "kind": kind, "path": rel})
        task["trajectory_count"] = len(task["trajectories"])
        if not task["gate_items"] and "grade.json" in fset:
            g_obj = read_json_safe(p / "grade.json")
            if isinstance(g_obj, dict):
                task["gate_items"] = extract_gates_zh(g_obj)
