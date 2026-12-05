# -*- coding: utf-8 -*-
"""任务目录构建器的公共工具函数与统一任务卡片结构。"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

WORKBENCH_ROOT = Path(__file__).resolve().parent.parent


def _resolve_codesk_root() -> Path:
    env_root = os.environ.get("CODESK_ROOT")
    if env_root:
        return Path(env_root).expanduser().resolve()
    sibling = WORKBENCH_ROOT.parent / "CoDesk"
    if sibling.is_dir():
        return sibling.resolve()
    return WORKBENCH_ROOT.parent.resolve()


CODESK_ROOT = _resolve_codesk_root()

if str(CODESK_ROOT) not in sys.path:
    sys.path.insert(0, str(CODESK_ROOT))
if str(WORKBENCH_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKBENCH_ROOT))

from zh_dictionary import translate_check_key  # noqa: E402


def rel_codesk(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(CODESK_ROOT))
    except Exception:
        return str(path)


def load_manifest(filename: str) -> dict[str, Any]:
    p = CODESK_ROOT / "docs" / "results-manifests" / filename
    if not p.is_file():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def read_json_safe(path: Path) -> Any:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def find_mp4s_matching(subdir: str, token: str) -> list[dict[str, str]]:
    base = CODESK_ROOT / subdir
    if not base.is_dir():
        return []
    out: list[dict[str, str]] = []
    low = token.lower()
    for mp4 in sorted(base.rglob("*.mp4")):
        rel = rel_codesk(mp4)
        if low in rel.lower():
            out.append({"label": f"{mp4.parent.name}/{mp4.name}", "path": rel})
    return out[:12]


def extract_gates_zh(grade_obj: dict[str, Any]) -> list[dict[str, Any]]:
    """从实测 grade 对象中提取中文门限指标说明。"""
    metrics: list[dict[str, Any]] = []
    if not isinstance(grade_obj, dict):
        return metrics
    for grp_key, scope_zh in (
        ("gates", "联合门限"),
        ("invariants", "跨角色隐式不变量"),
        ("checks_a", "角色 A 门限"),
        ("checks_b", "角色 B 门限"),
        ("checks", "评分检查项"),
        ("role_passes", "角色总评"),
    ):
        grp = grade_obj.get(grp_key)
        if isinstance(grp, dict):
            for k, v in grp.items():
                if isinstance(v, bool):
                    metrics.append({
                        "key": k,
                        "scope": scope_zh,
                        "label_zh": translate_check_key(k),
                        "sample_passed": v,
                    })
    return metrics


def extract_py_instruction(py_path: Path) -> tuple[str, str]:
    """从 OSWorld/paraGUI 任务适配脚本提取 docstring 与 instruction 文本。"""
    if not py_path.is_file():
        return ("", "")
    txt = py_path.read_text(encoding="utf-8", errors="replace")
    doc_m = re.search(r'"""(.*?)"""', txt, re.S)
    doc = doc_m.group(1).strip() if doc_m else ""
    inst_m = re.search(r'"instruction"\s*:\s*\((.*?)\)\s*,', txt, re.S)
    if not inst_m:
        inst_m = re.search(r'"instruction"\s*:\s*"([^"]+)"', txt)
    inst = ""
    if inst_m:
        raw = inst_m.group(1)
        parts = re.findall(r'"((?:[^"\\]|\\.)*)"', raw)
        inst = "".join(parts) if parts else raw.strip()
        inst = inst.replace("\\n", "\n")
    return (doc, inst[:2500])


def make_task_record(
    *,
    task_id: str,
    suite_id: str,
    origin_line: str,
    title_zh: str,
    subtitle: str = "",
    concurrency: str = "2 智能体",
    interaction_mode: str = "全混合 GUI + CLI",
    software: list[str] | None = None,
    conflict_family_zh: str = "",
    conflict_point_zh: str = "",
    roles: list[dict[str, str]] | None = None,
    initial_resources: list[str] | None = None,
    budget_spec: dict[str, Any] | None = None,
    evaluation_metrics: list[str] | None = None,
    gate_items: list[dict[str, Any]] | None = None,
    model_results: list[dict[str, Any]] | None = None,
    headline_status: str = "已评测",
    trajectories: list[dict[str, Any]] | None = None,
    source_files: list[str] | None = None,
    tags: list[str] | None = None,
) -> dict[str, Any]:
    trajs = trajectories or []
    return {
        "id": task_id,
        "suite_id": suite_id,
        "origin_line": origin_line,
        "title_zh": title_zh,
        "subtitle": subtitle,
        "concurrency": concurrency,
        "interaction_mode": interaction_mode,
        "software": software or [],
        "conflict_family_zh": conflict_family_zh,
        "conflict_point_zh": conflict_point_zh,
        "roles": roles or [],
        "initial_resources": initial_resources or [],
        "budget_spec": budget_spec or {},
        "evaluation_metrics": evaluation_metrics or [],
        "gate_items": gate_items or [],
        "model_results": model_results or [],
        "headline_status": headline_status,
        "trajectories": trajs,
        "trajectory_count": len(trajs),
        "has_video": any(bool(t.get("videos")) for t in trajs),
        "source_files": source_files or [],
        "tags": tags or [],
    }
