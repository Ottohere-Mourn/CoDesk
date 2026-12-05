# -*- coding: utf-8 -*-
"""构建 yuke 专业软件双智能体竞态 (PR/AR 14项)、混合编辑 Pilot (p1..p12) 与超长程物理耦合 (LH 4项)。"""
from __future__ import annotations

import re
from typing import Any

from .common import (
    CODESK_ROOT,
    extract_gates_zh,
    find_mp4s_matching,
    load_manifest,
    make_task_record,
    read_json_safe,
    rel_codesk,
)

BT = chr(96)


def _parse_handoff_map() -> dict[str, str]:
    handoff = (CODESK_ROOT / "docs/ALL_CASES_HANDOFF_20261113_ZH.md").read_text(encoding="utf-8")
    res: dict[str, str] = {}
    pat = re.compile(r"^\|\s*[^|]+\|\s*\x60((?:PR-[A-Z0-9-]+|AR-\d+))\x60\s*\|\s*([^|]+)\|")
    lh_pat = re.compile(r"^\|\s*\x60(LH-\d+)\x60\s*\|\s*([^|]+)\|")
    for line in handoff.splitlines():
        m = pat.match(line.strip()) or lh_pat.match(line.strip())
        if m:
            res[m.group(1)] = m.group(2).strip().replace(BT, "")
    return res


def build_yuke_prof_races() -> list[dict[str, Any]]:
    from tasks.astra_races_v2.catalog import ASTRA_RACE_CATALOG

    zh_desc = _parse_handoff_map()
    pr_manifest = (load_manifest("professional-races-v1-sol61-20261111.json").get("tasks") or {})
    ar_manifest = (load_manifest("astra-races-v2-10task-astra-20261111.json").get("tasks") or {})
    ds_manifest = (load_manifest("deepseek-v41-8task-20261116.json").get("tasks") or {})
    out: list[dict[str, Any]] = []

    for tid, m in pr_manifest.items():
        run_root = CODESK_ROOT / "runs/comparisons/professional-races-v1-sol61-20261111-r4" / tid
        trajs = []
        gates = []
        for sub, lbl in (("ma_sd_full_cli", "同机并发 (Full-CLI)"), ("seq_ba_full_cli", "串行对照 (B→A)"), ("ma_id", "双机隔离 (MA-ID)")):
            d = run_root / sub
            if d.is_dir():
                trajs.append({"label": f"{tid} · gpt-6.1-sol {lbl}", "kind": "actor_dir", "path": rel_codesk(d)})
                if not gates and (d / "grade_shared.json").is_file():
                    gates = extract_gates_zh(read_json_safe(d / "grade_shared.json") or {})
        zh_t = zh_desc.get(tid, m.get("title", tid))
        out.append(make_task_record(
            task_id=tid,
            suite_id="yuke_prof_races",
            origin_line="yuke",
            title_zh=f"{tid} · {zh_t}",
            subtitle=m.get("title", ""),
            concurrency="2 智能体",
            interaction_mode="全混合 GUI + CLI",
            software=[m.get("software", "专业工程软件")],
            conflict_family_zh="长耗时渲染/几何/空间计算临界区竞争",
            conflict_point_zh=zh_t,
            roles=[
                {"role": "Role A", "goal_zh": zh_t.split("vs")[0].strip()},
                {"role": "Role B", "goal_zh": zh_t.split("vs")[-1].strip()},
            ],
            initial_resources=[f"共享工程项目 ({m.get('software', '')})", "X11 桌面与全权限 Bash/Python 环境"],
            budget_spec={"concurrent_overlap_s": m.get("concurrent_overlap_s"), "arms": "MA-ID / Seq / Concurrent Full-CLI"},
            evaluation_metrics=["双角色全部工程与像素/几何一致性门限全绿 (Joint PASS)", "保存工程哈希与签收渲染物严格一致"],
            gate_items=gates,
            model_results=[
                {"model": "gpt-6.1-sol (high)", "mode": "MA-ID / 串行", "summary": f"{m.get('ma_id')} / {m.get('seq_ba_full_cli')}"},
                {"model": "gpt-6.1-sol (high)", "mode": "并发 Full-CLI", "summary": f"{m.get('ma_sd_full_cli')} (重叠 {m.get('concurrent_overlap_s')}s)"},
            ],
            headline_status="并发必现竞态",
            trajectories=trajs,
            source_files=["tasks/professional_races_v1/suite.py", "docs/PROFESSIONAL_RACES_FULL_CLI_V1_20261111.md"],
            tags=["专业软件临界区", m.get("software", "").split()[0]],
        ))

    for spec in ASTRA_RACE_CATALOG:
        tid = spec["id"]
        zh_t = zh_desc.get(tid, spec["title"])
        am = ar_manifest.get(tid) if isinstance(ar_manifest.get(tid), dict) else {}
        trajs = []
        gates = []
        vids = find_mp4s_matching("runs/videos/cpu15-real-rollouts-20261113", tid) + find_mp4s_matching("runs/videos/astra-concurrent-examples-20261113", tid)
        for root_rel, tag in (
            (f"runs/comparisons/astra-races-v2-high-20261111-r1/{tid}/ma_sd_full_cli", "gpt-6-astra 并发"),
            (f"runs/comparisons/astra-races-v2-high-20261111-r1/{tid}/seq_ba_full_cli", "gpt-6-astra 串行"),
            (f"runs/comparisons/sol61-ar-head2head-20261116/{tid}/concurrent", "gpt-6.1-sol 并发复测"),
            (f"runs/comparisons/deepseek-v41-eval-20261116-r1/{tid}/concurrent", "DeepSeek V4.1 并发"),
        ):
            d = CODESK_ROOT / root_rel
            if d.is_dir():
                trajs.append({"label": f"{tid} · {tag}", "kind": "actor_dir", "path": root_rel, "videos": vids if "并发" in tag else []})
                if not gates and (d / "grade.json").is_file():
                    gates = extract_gates_zh(read_json_safe(d / "grade.json") or {})
        res = [
            {"model": "gpt-6-astra (high)", "mode": "串行 vs 并发", "summary": f"串行 PASS / 并发 FAIL ({am.get('concurrent_outcome', '0/1')})"},
        ]
        if tid in ds_manifest:
            res.append({"model": "gpt-6.1-sol & DS-V4.1", "mode": "同口径并发", "summary": "双模型并发均为 FAIL"})
        out.append(make_task_record(
            task_id=tid,
            suite_id="yuke_prof_races",
            origin_line="yuke",
            title_zh=f"{tid} · {zh_t}",
            subtitle=spec["title"],
            concurrency="2 智能体",
            interaction_mode="全混合 GUI + CLI",
            software=[s.strip() for s in spec["software"].split("+")],
            conflict_family_zh=f"工程计算临界区 / 门户会话竞争 ({spec['category']})",
            conflict_point_zh=zh_t,
            roles=[
                {"role": "Role A", "goal_zh": zh_t.split("vs")[0].strip()},
                {"role": "Role B", "goal_zh": zh_t.split("vs")[-1].strip()},
            ],
            initial_resources=[f"主工程文件: /workspace/{spec['canonical_project']}", f"软件环境: {spec['software']}"],
            budget_spec={"portal_kind": spec.get("portal_kind"), "window_match": spec.get("window_match")},
            evaluation_metrics=["双角色各 5–6 项物理/像素/数据库硬门限全绿", "共享主工程无丢失更新与实体干涉"],
            gate_items=gates,
            model_results=res,
            headline_status="并发必现竞态",
            trajectories=trajs,
            source_files=["tasks/astra_races_v2/catalog.py", "docs/ASTRA_HIGH_10TASK_RACE_SUITE_20261111.md"],
            tags=["Astra竞态", spec["category"]],
        ))
    return out


def build_yuke_pilots_and_lh() -> list[dict[str, Any]]:
    from tasks.long_horizon_v1.catalog import LONG_HORIZON_CATALOG

    zh_desc = _parse_handoff_map()
    out: list[dict[str, Any]] = []
    pilots = [
        ("p1", "Blender 3.4 双角色共享三维场景混合编辑", "Blender 3.4", "Codex 6/6,6/6 · Freehand 6/6,6/6", "已实测"),
        ("p2", "QGIS 3.22 双角色共享工程与矢量图层混合编辑", "QGIS 3.22", "Codex 6/6,5/6 · Freehand 6/6,5/6", "已实测"),
        ("p3", "FreeCAD 0.20 双角色参数化零件与工程图协同", "FreeCAD 0.20", "Codex 5/6,6/6 · Freehand 5/6,6/6", "已实测"),
        ("p4", "Blender 铰链机构运动包络与独立仪表材质外观", "Blender 3.4", "容器正负参考解 12/12 通过", "作者验证"),
        ("p5", "Blender 支架 UV 展开与灯光材质并行改版", "Blender 3.4", "catalog.json 规格已定义", "规格储备"),
        ("p6", "FreeCAD 压板与衬套公差配合双角色建模", "FreeCAD 0.20", "catalog.json 规格已定义", "规格储备"),
        ("p7", "QGIS 洪泛区高程勘测与撤离路线专题制图", "QGIS 3.22", "catalog.json 规格已定义", "规格储备"),
        ("p8", "KiCad 双层传感器 PCB 布局与丝印 DRC 协同", "KiCad", "catalog.json 规格已定义", "规格储备"),
        ("p9", "CloudCompare / MeshLab 三维点云配准与网格修复", "MeshLab", "catalog.json 规格已定义", "规格储备"),
        ("p10", "QGIS 36 地块多源 DEM 暴露分析与有向路网容量分配", "QGIS 3.22 + SpatiaLite", "正负参考验证全部通过", "作者验证"),
        ("p11", "Blender 多阶段四连杆机构动画与烘焙贴图协同", "Blender 3.4", "任务协议与提示已编写", "规格储备"),
        ("p12", "FreeCAD 参数化双 Body 装配与工程 BOM 对账", "FreeCAD 0.20 + Calc", "任务协议与提示已编写", "规格储备"),
    ]
    p3_traj_dir = CODESK_ROOT / "runs/trajectories/professional-shared-p3-parallel-20261102T061307Z"
    for pid, title_zh, sw, res_txt, st in pilots:
        trajs = []
        if pid == "p3" and p3_traj_dir.is_dir():
            trajs.append({"label": "p3 · FreeCAD 双智能体并发共享轨迹", "kind": "weave_or_shared", "path": rel_codesk(p3_traj_dir)})
        out.append(make_task_record(
            task_id=pid,
            suite_id="yuke_prof_pilots",
            origin_line="yuke",
            title_zh=f"{pid} · {title_zh}",
            subtitle="专业软件混合编辑早期验证与进阶储备",
            concurrency="2 智能体",
            interaction_mode="全混合 GUI + CLI",
            software=[sw],
            conflict_family_zh="原生专业工程文件共享编辑",
            conflict_point_zh="双角色共享同一原生工程文件（.blend / .qgz / .FCStd），验证亚秒级脚本绕过现象与深层结构耦合需求。",
            roles=[{"role": "Role A", "goal_zh": "主几何/空间结构建模与导出"}, {"role": "Role B", "goal_zh": "材质/符号化/BOM 标注与联合校验"}],
            initial_resources=[f"{sw} 初始工程与测试数据"],
            budget_spec={"checks": "每角色 6 项确定性结构检查"},
            evaluation_metrics=["12 项跨角色几何/图层/渲染属性检查"],
            model_results=[{"model": "gpt-6-astra / 作者验证", "mode": "Codex & Freehand", "summary": res_txt}],
            headline_status=st,
            trajectories=trajs,
            source_files=["experiments/PROFESSIONAL_NATIVE.md", "tasks/professional_v2/catalog.json"],
            tags=["Pilot", sw.split()[0]],
        ))

    lh_m = (load_manifest("long-horizon-v1-sol61-20261113.json").get("tasks") or {})
    for spec in LONG_HORIZON_CATALOG:
        tid = spec["id"]
        zh_t = zh_desc.get(tid, spec["title"])
        lm = lh_m.get(tid) if isinstance(lh_m.get(tid), dict) else {}
        trajs = []
        gates = []
        for root_rel, lbl in (
            (f"runs/comparisons/long-horizon-v1-sol61-20261113-r1/{tid}/ma_sd_full_cli", "gpt-6.1-sol 并发 (40m级)"),
            (f"runs/comparisons/long-horizon-v1-sol61-20261113-r1/{tid}/seq_ba_full_cli", "gpt-6.1-sol 串行 (B→A)"),
            (f"runs/comparisons/deepseek-v41-eval-20261116-r1/{tid}/concurrent", "DeepSeek V4.1 并发"),
        ):
            d = CODESK_ROOT / root_rel
            if d.is_dir():
                trajs.append({"label": f"{tid} · {lbl}", "kind": "actor_dir", "path": root_rel})
                if not gates and (d / "grade.json").is_file():
                    gates = extract_gates_zh(read_json_safe(d / "grade.json") or {})
        conc = lm.get("ma_sd_full_cli")
        seq = lm.get("seq_ba_full_cli")
        ws_map = lm.get("wall_seconds") if isinstance(lm.get("wall_seconds"), dict) else {}
        seq_s = f"{'PASS' if seq.get('joint_pass') else 'FAIL'} ({seq.get('wall_seconds', '-')}s)" if isinstance(seq, dict) else f"{seq or '-'} ({ws_map.get('seq_ba_full_cli', '-')}s)"
        conc_s = f"{'PASS' if conc.get('joint_pass') else 'FAIL'} ({conc.get('wall_seconds', '-')}s)" if isinstance(conc, dict) else f"{conc or '-'} ({ws_map.get('ma_sd_full_cli', '-')}s)"
        out.append(make_task_record(
            task_id=tid,
            suite_id="yuke_long_horizon",
            origin_line="yuke",
            title_zh=f"{tid} · {zh_t}",
            subtitle=spec["title"],
            concurrency="2 智能体（单局 35–45 分钟）",
            interaction_mode="全混合 GUI + CLI + 多物理场 DRC",
            software=[s.strip() for s in spec["software"].split("+")],
            conflict_family_zh="超长程跨软件物理帕累托耦合 + 门户签收哈希",
            conflict_point_zh="两个角色分别优化相互制衡的物理/财务指标（如采光 vs 眩光、排洪 vs 债券 DSCR、刚度 vs 总重、响度 vs 动态范围），并在门户签收同一最终文件 SHA-256。",
            roles=[
                {"role": "Role A", "goal_zh": "主物理场/成片指标收敛 + 门户 SHA-256 签收"},
                {"role": "Role B", "goal_zh": "耦合对偶约束调优 + 工程导出与哈希签收"},
            ],
            initial_resources=[f"核心工程: /workspace/{spec['canonical_project']}", f"技术栈: {spec['software']}", f"本地 DRC 与签收门户 (:{spec['portal_port']})"],
            budget_spec={"seq_role_timeout_s": spec["seq_role_timeout_s"], "conc_role_timeout_s": spec["conc_role_timeout_s"]},
            evaluation_metrics=["11–12 项多物理场 DRC 硬门限全部达标", "双角色门户签收哈希与磁盘最终工程字节一致"],
            gate_items=gates,
            model_results=[
                {"model": "gpt-6.1-sol (high)", "mode": "串行 B→A", "summary": seq_s},
                {"model": "gpt-6.1-sol (high)", "mode": "同机并发", "summary": conc_s},
            ],
            headline_status="并发收敛 PASS" if tid == "LH-01" else "耦合失配 FAIL",
            trajectories=trajs,
            source_files=["tasks/long_horizon_v1/catalog.py", "docs/LONG_HORIZON_V1_SOL61_20261113.md"],
            tags=["超长程40m+", "物理DRC"],
        ))
    return out
