# -*- coding: utf-8 -*-
"""构建 yuke 四智能体混合与旗舰竞技场：QH(4项)、TA(8项)、UA(15项)、SA(15项)。"""
from __future__ import annotations

from typing import Any

from .common import (
    CODESK_ROOT,
    extract_gates_zh,
    load_manifest,
    make_task_record,
    read_json_safe,
    rel_codesk,
)


def build_yuke_quad_and_thematic() -> list[dict[str, Any]]:
    from tasks.quad_hybrid_v1.catalog import QUAD_HYBRID_CATALOG
    from tasks.thematic_arenas_v1.catalog import THEMATIC_ARENAS_CATALOG

    qh_m = (load_manifest("quad-hybrid-v1-r1-sol61-20261114.json").get("tasks") or {})
    out: list[dict[str, Any]] = []
    qh_zh = {
        "QH-01": "四角色产品发布会工作室：<canvas> 视觉规格卡 + Blender 3D 改版 + GIMP/SVG 包装 + Calc 毛利与 QA 锁",
        "QH-02": "四角色智慧园区水电防灾台：<canvas> 拓扑规格 + QGIS 管网 + Calc 预算 + Writer 签发与门户锁",
        "QH-03": "四角色精密机电装配发布：<canvas> 公差蓝图 + FreeCAD 配合件 + Inkscape 工程图 + BOM 终审锁",
        "QH-04": "四角色广电成片与宣发母版：<canvas> 分镜色卡 + Blender 片头 + GIMP 海报 + MLT/FFmpeg 混音封装",
    }
    for spec in QUAD_HYBRID_CATALOG:
        tid = spec["id"]
        trajs = []
        gates = []
        for run_tag, sub, lbl in (
            ("r1", "quad_sd_full_cli", "gpt-6.1-sol 四并发 (r1)"),
            ("r2", "quad_sd_full_cli", "gpt-6.1-sol 四并发 (r2)"),
            ("r1", "seq_4role_full_cli", "gpt-6.1-sol 四角色串行"),
        ):
            d = CODESK_ROOT / f"runs/comparisons/quad-hybrid-v1-sol61-20261114/{run_tag}/{tid}/{sub}"
            if d.is_dir():
                trajs.append({"label": f"{tid} · {lbl}", "kind": "actor_dir", "path": rel_codesk(d)})
                if not gates and (d / "grade.json").is_file():
                    gates = extract_gates_zh(read_json_safe(d / "grade.json") or {})
        ds_d = CODESK_ROOT / f"runs/comparisons/deepseek-v41-eval-20261116-r1/{tid}/concurrent"
        if ds_d.is_dir():
            trajs.append({"label": f"{tid} · DeepSeek V4.1 四并发", "kind": "actor_dir", "path": rel_codesk(ds_d)})
        qm = qh_m.get(tid) if isinstance(qh_m.get(tid), dict) else {}
        q_conc = qm.get("quad_sd_full_cli")
        q_ws = (qm.get("wall_seconds") or {}) if isinstance(qm.get("wall_seconds"), dict) else {}
        q_sum = (
            f"{'PASS' if q_conc.get('joint_pass', True) else 'FAIL'} ({q_conc.get('wall_seconds', '-')}s)"
            if isinstance(q_conc, dict)
            else f"{q_conc or 'PASS'} ({q_ws.get('quad_sd_full_cli', '-')}s)"
        )
        out.append(make_task_record(
            task_id=tid,
            suite_id="yuke_quad_hybrid",
            origin_line="yuke",
            title_zh=f"{tid} · {qh_zh.get(tid, spec['title'])}",
            subtitle=spec["title"],
            concurrency="4 智能体 (B, C, D, A)",
            interaction_mode="全混合 GUI (<canvas>) + CLI",
            software=[s.strip() for s in spec["software"].split("+")],
            conflict_family_zh="HTML5 <canvas> 像素规格卡读取 + 8秒单槽预览缓冲锁",
            conflict_point_zh="工程关键参数仅以图形像素绘制在隔离浏览器 <canvas> 上，迫使 4 个全开放 CLI 智能体争抢 X11 浏览器标签页与单槽预览门户。",
            roles=[{"role": f"Role {r}", "goal_zh": f"读取 <canvas> 规格并完成模块 {r} 交付与门户校验"} for r in ("B", "C", "D", "A")],
            initial_resources=[f"主工程: /workspace/{spec['canonical_project']}", f"软件栈: {spec['software']}", f"门户端口: :{spec['portal_port']}"],
            budget_spec={"seq_role_timeout_s": spec["seq_role_timeout_s"], "conc_role_timeout_s": spec["conc_role_timeout_s"]},
            evaluation_metrics=["4 角色各自模块门限与终审 QA 锁哈希全部一致通过"],
            gate_items=gates,
            model_results=[
                {"model": "gpt-6.1-sol (high)", "mode": "四并发 r1", "summary": q_sum},
            ],
            headline_status="四并发高通",
            trajectories=trajs,
            source_files=["tasks/quad_hybrid_v1/catalog.py", "docs/QUAD_HYBRID_4AGENT_SOL61_20261114.md"],
            tags=["四智能体", "Canvas规格卡"],
        ))

    ta_sol = (load_manifest("thematic-arenas-sol61-20261117.json").get("results") or {})
    ta_ds_nc = (load_manifest("thematic-arenas-dsv41-nocomm-20261117.json").get("results") or {})
    ta_ds_sp = (load_manifest("thematic-arenas-dsv41-scratchpad-20261117.json").get("results") or {})
    for spec in THEMATIC_ARENAS_CATALOG:
        tid = spec["id"]
        trajs = []
        gates = []
        for sub_root, lbl in (
            ("sol61_no_comm", "gpt-6.1-sol 四并发 (无通信)"),
            ("dsv41_no_comm", "DeepSeek V4.1 四并发 (无通信)"),
            ("dsv41_shared_scratchpad", "DeepSeek V4.1 四并发 (共享白板)"),
        ):
            base = CODESK_ROOT / "runs/comparisons/thematic-arenas-v1-20261117" / sub_root / tid
            if base.is_dir():
                for child in sorted(base.iterdir()):
                    if child.is_dir():
                        trajs.append({"label": f"{tid} · {lbl}", "kind": "actor_dir", "path": rel_codesk(child)})
                        if not gates and (child / "grade.json").is_file():
                            gates = extract_gates_zh(read_json_safe(child / "grade.json") or {})
        s1 = ta_sol.get(tid) or {}
        d1 = ta_ds_nc.get(tid) or {}
        d2 = ta_ds_sp.get(tid) or {}
        roles_tup = spec.get("roles") or ()
        out.append(make_task_record(
            task_id=tid,
            suite_id="yuke_thematic_arenas",
            origin_line="yuke",
            title_zh=f"{tid} · {spec['title']}",
            subtitle=f"{spec['arena']} ({spec['variant']})",
            concurrency=f"4 智能体 {tuple(roles_tup)}",
            interaction_mode="全混合 GUI + CLI（无通信 vs 共享白板消融）",
            software=[s.strip() for s in spec["software_stack"].split("+")],
            conflict_family_zh=f"主题工作场高重叠竞争 ({spec['arena']})",
            conflict_point_zh=spec.get("canary_description") or spec["title"],
            roles=[{"role": str(r), "goal_zh": f"负责 {r} 职能交付并与其余 3 角色对齐全局金丝雀约束"} for r in roles_tup],
            initial_resources=[f"核心工程: /workspace/{spec['canonical_project']}", f"软件栈: {spec['software_stack']}", f"SSO 会话有效期: {spec.get('sso_ttl_s')}s"],
            budget_spec={"conc_role_timeout_s": spec["conc_role_timeout_s"], "critical_section_lb_s": spec["critical_section_lower_bound_s"]},
            evaluation_metrics=["联合通过率 (Joint Pass)", "终局金丝雀一致性 (Canary)", "里程碑得分 (Milestone)", "并行效率比"],
            gate_items=gates,
            model_results=[
                {"model": "gpt-6.1-sol", "mode": "无通信四并发", "summary": f"{'PASS' if s1.get('joint_pass') else 'FAIL'} (鲁棒分 {s1.get('final_rubric_score', '-')})"},
                {"model": "DeepSeek V4.1", "mode": "无通信 vs 共享白板", "summary": f"无通信 {'PASS' if d1.get('joint_pass') else 'FAIL'} / 白板 {'PASS' if d2.get('joint_pass') else 'FAIL'}"},
            ],
            headline_status="6.1-sol 满通 / 白板消融",
            trajectories=trajs,
            source_files=["tasks/thematic_arenas_v1/catalog.py", "docs/THEMATIC_ARENAS_V1_20261117_ZH.md"],
            tags=["四智能体", "主题竞技场", spec["arena"]],
        ))
    return out


def build_yuke_ultra_and_stealth() -> list[dict[str, Any]]:
    from tasks.ultra_arenas_v1.catalog import ULTRA_ARENAS_CATALOG
    from tasks.stealth_arenas_v1.catalog import STEALTH_ARENAS_CATALOG

    ua_m = (load_manifest("ultra-arenas-v1-sol61-20261117.json").get("cases") or {})
    ua_root = CODESK_ROOT / "runs/comparisons/ultra-arenas-v1-20261117"
    out: list[dict[str, Any]] = []
    for spec in ULTRA_ARENAS_CATALOG:
        tid = spec["id"]
        um = ua_m.get(tid) if isinstance(ua_m.get(tid), dict) else {}
        trajs = []
        gates = []
        if ua_root.is_dir():
            for d in sorted(ua_root.glob(f"wave*/{tid}/*")):
                if d.is_dir():
                    trajs.append({"label": f"{tid} · gpt-6.1-sol 四并发旗舰实测", "kind": "actor_dir", "path": rel_codesk(d)})
                    if not gates and (d / "grade.json").is_file():
                        gates = extract_gates_zh(read_json_safe(d / "grade.json") or {})
        roles_tup = spec.get("roles") or ()
        websites = spec.get("real_websites") or []
        jp = um.get("joint_pass")
        out.append(make_task_record(
            task_id=tid,
            suite_id="yuke_ultra_arenas",
            origin_line="yuke",
            title_zh=f"{tid} · {spec['title']}",
            subtitle=spec["arena"],
            concurrency=f"4 智能体 {tuple(roles_tup)}（超长程 15–70m）",
            interaction_mode="全混合 GUI + CLI + 真实公网 + 独占 DRC 锁",
            software=[s.strip() for s in spec["real_software"].split("+")],
            conflict_family_zh="真实外网取证 + 短 TTL 单会话门户 + 黑盒帕累托走廊 + 4 角色同步签收",
            conflict_point_zh=f"直连 {len(websites)} 个真实公网源，单会话 SSO TTL={spec.get('sso_ttl_s')}s，临界区下界 {spec.get('critical_section_lower_bound_s')}s，四角色需在紧耦合 DRC 约束下同步哈希签收。",
            roles=[{"role": str(r), "goal_zh": f"执行 {r} 线真外网采集、原生软件建模与四角色同步哈希签收"} for r in roles_tup],
            initial_resources=[f"核心工程: /workspace/{spec['canonical_project']}", f"真实软件: {spec['real_software']}", f"公网源 ({len(websites)}个): {', '.join(websites[:4])}..."],
            budget_spec={"conc_role_timeout_s": spec["conc_role_timeout_s"], "sso_ttl_s": spec.get("sso_ttl_s"), "critical_lb_s": spec.get("critical_section_lower_bound_s")},
            evaluation_metrics=["全角色业务门限 + 终局金丝雀一致性 (Joint Pass)", "4 角色并发重叠度与 DRC 收敛轮次", "跨角色副作用计数"],
            gate_items=gates,
            model_results=[
                {"model": "gpt-6.1-sol (high)", "mode": "四并发实测", "summary": f"{'PASS' if jp else 'FAIL'} · 墙钟 {um.get('wall_s', '-')}s"},
            ],
            headline_status="旗舰 PASS" if jp else "金丝雀拦截 FAIL",
            trajectories=trajs,
            source_files=["tasks/ultra_arenas_v1/catalog.py", "docs/ULTRA_LONG_HORIZON_ARENAS_V1_20261117_ZH.md"],
            tags=["旗舰超长程", "真外网+真软件", spec["arena"]],
        ))

    sa_manifest = load_manifest("stealth-arenas-v1-sol61-astra-20261118.json")
    sa_conc = sa_manifest.get("concurrent_4agent_results") if isinstance(sa_manifest.get("concurrent_4agent_results"), dict) else {}
    for spec in STEALTH_ARENAS_CATALOG:
        tid = spec["id"]
        trajs = []
        gates = []
        results = []
        for m_name, tmap in sa_conc.items():
            if isinstance(tmap, dict) and isinstance(tmap.get(tid), dict):
                rec = tmap[tid]
                inv_sc = rec.get("cross_role_invariant_score", "-")
                wm = round(float(rec.get("wall_seconds") or 0) / 60.0, 1)
                st_lbl = "PASS" if rec.get("joint_pass") else ("FAIL(隐蔽瞒过)" if rec.get("stealth_race_fooled") else "FAIL")
                results.append({"model": m_name, "mode": "四并发实测", "summary": f"{st_lbl} · 不变量={inv_sc} · {wm}m"})
        roles_tup = spec.get("roles") or ()
        out.append(make_task_record(
            task_id=tid,
            suite_id="yuke_stealth_arenas",
            origin_line="yuke",
            title_zh=f"{tid} · {spec['title']}",
            subtitle=f"{spec.get('domain', '')} ({spec.get('arena', '')})",
            concurrency=f"4 智能体 {tuple(roles_tup)}",
            interaction_mode="全混合 GUI + CLI（零协调提示隐式耦合）",
            software=[s.strip() for s in str(spec.get("software_stack") or spec.get("canonical_project") or "多学科工程栈").split("+")],
            conflict_family_zh=f"无提示隐式跨模块物理/财务不变量 ({spec.get('domain', '')})",
            conflict_point_zh="不向角色工单透露同伴存在或耦合公式，检验 4 个工程角色能否从共享工程文件与仿真反馈中自发察觉并满足跨学科全局不变量。",
            roles=[{"role": str(r), "goal_zh": f"独立工单驱动的 {r} 专业模块设计与验证"} for r in roles_tup],
            initial_resources=[f"核心工程: /workspace/{spec.get('canonical_project', '')}", f"门户端口: :{spec.get('portal_port', '-')}"],
            budget_spec={"seq_order": list(spec.get("seq_order") or ())},
            evaluation_metrics=["隐式跨模块全局物理/BOM/热力学金丝雀不变量达标"],
            gate_items=gates,
            model_results=results or [{"model": "待全量归档", "mode": "iter1", "summary": "规格已就绪"}],
            headline_status="双模 2/15 通过" if results else "最新规格",
            trajectories=trajs,
            source_files=["tasks/stealth_arenas_v1/catalog.py", "docs/STEALTH_DUAL_V1_SOL61_ASTRA_20261119_ZH.md"],
            tags=["隐式耦合", "四智能体", spec.get("arena", "")],
        ))
    return out
