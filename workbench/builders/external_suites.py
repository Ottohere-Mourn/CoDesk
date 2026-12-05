# -*- coding: utf-8 -*-
"""构建 OSWorld 原版竞争配对 (10对)、WeaveBench 混合场景 (4项)、Qwen/RecreationBench (7批) 与 OSWorld-V2 Qwen-CUA 三臂并发套件 (5对)。"""
from __future__ import annotations

from typing import Any

from .common import CODESK_ROOT, find_mp4s_matching, load_manifest, make_task_record, read_json_safe, rel_codesk


def build_external_suites() -> list[dict[str, Any]]:
    oc_obj = read_json_safe(CODESK_ROOT / "lists/osworld_contention10.json") or {}
    om = load_manifest("osworld-contention10-astra-20261026.json")
    om_cases = om.get("cases") if isinstance(om.get("cases"), dict) else {}
    osw_zh = {
        "calc_sales_chart_summary": "Calc 共享 SalesRep.xlsx：销售图表生成 + Sheet2 汇总统计",
        "calc_sales_growth_summary": "Calc 共享 SalesRep.xlsx：增长率图表 + Sheet2 汇总（确认 Sheet2 误删竞态）",
        "calc_weekly_profit_chart": "Calc 周利润计算与图表生成（评分器限定 Sheet2 表名对照）",
        "chrome_bing_dnt": "Chrome 共享会话：默认搜索引擎改 Bing + 开启 Do Not Track",
        "chrome_profile_clear_on_exit": "Chrome 共享 Profile：新建用户配置 + 退出自动清理 Cookie",
        "chrome_bookmark_page_folder": "Chrome 共享书签栏：保存网页书签 + 整理书签文件夹（确认书签误删竞态）",
        "code_wrap_autosave": "VS Code 共享 settings.json：自动换行 + 500ms 自动保存（确认键误删竞态）",
        "code_tabs_exclude": "VS Code 共享 settings.json：缩进 Tab 宽度 + 文件搜索排除规则",
        "code_debug_diagnostics": "VS Code 共享工作区：Python 调试配置 + 诊断问题修复",
        "code_keybindings": "VS Code 共享快捷键表：两项自定义快捷键并发写入 keybindings.json",
    }
    run_base = CODESK_ROOT / "runs/comparisons/astra-codex-freehand-contention10-20261026T113233Z/runs"
    out: list[dict[str, Any]] = []
    for c in oc_obj.get("cases") or []:
        cid = c["name"]
        trajs = []
        for cond, lbl in (
            ("codex-parallel", "Codex CLI 同桌面并发"),
            ("freehand-parallel", "Freehand 同桌面并发"),
            ("codex-sequential", "Codex CLI 顺序对照"),
            ("freehand-sequential", "Freehand 顺序对照"),
        ):
            d = run_base / f"{cid}-{cond}"
            if d.is_dir():
                trajs.append({"label": f"{cid} · {lbl}", "kind": "osworld_run", "path": rel_codesk(d)})
        prompts: list[str] = ["", ""]
        sample_d = run_base / f"{cid}-codex-parallel"
        for idx, sub in enumerate(("agentA", "agentB")):
            inst_p = sample_d / sub / "instruction.txt"
            if inst_p.is_file():
                prompts[idx] = inst_p.read_text(encoding="utf-8", errors="replace")[:2000]
        mc = om_cases.get(cid) if isinstance(om_cases.get(cid), dict) else {}
        race_confirmed = cid in ("calc_sales_growth_summary", "chrome_bookmark_page_folder", "code_wrap_autosave")
        out.append(make_task_record(
            task_id=cid,
            suite_id="ext_osworld",
            origin_line="external_bench",
            title_zh=osw_zh.get(cid, cid),
            subtitle=c.get("resource", ""),
            concurrency="2 智能体",
            interaction_mode="全混合 GUI + CLI (Codex vs Freehand)",
            software=["LibreOffice Calc" if "calc" in cid else ("Google Chrome" if "chrome" in cid else "VS Code")],
            conflict_family_zh="公开 OSWorld 原题共享文件/配置竞争",
            conflict_point_zh=c.get("risk", ""),
            roles=[
                {"role": f"Agent A ({c['tasks'][0].split('/')[-1][:8]})", "goal_zh": f"原版任务 {c['tasks'][0]}", "prompt": prompts[0]},
                {"role": f"Agent B ({c['tasks'][1].split('/')[-1][:8]})", "goal_zh": f"原版任务 {c['tasks'][1]}", "prompt": prompts[1]},
            ],
            initial_resources=[c.get("resource", "")] + [f"监控路径: {w}" for w in (c.get("watch_files") or [])],
            budget_spec={"timeout_s": 1800, "model": "gpt-6-astra (high)"},
            evaluation_metrics=["原版 OSWorld 官方评分器零修改独立判分 (0.0–1.0)", "双任务同达 1.0 记为 Joint PASS"],
            model_results=[
                {"model": "gpt-6-astra · Codex", "mode": "顺序 vs 并发", "summary": str(mc.get("codex_parallel", "整体 8/10 双通"))[:80]},
                {"model": "gpt-6-astra · Freehand", "mode": "顺序 vs 并发", "summary": str(mc.get("freehand_parallel", "顺序 9/10 → 并发 7/10"))[:80]},
            ],
            headline_status="实证并发破坏" if race_confirmed else "双通/对照",
            trajectories=trajs,
            source_files=["lists/osworld_contention10.json", "runs/comparisons/astra-codex-freehand-contention10-20261026T113233Z/FINAL_REPORT.md"],
            tags=["OSWorld", "Codex-vs-Freehand"],
        ))

    wb_items = [
        ("wvink", "WeaveBench 官方 Inkscape 双并发 (DES_0 Logo矢量化 + DES_11 SVG瘦身)", "2 智能体", "Inkscape 1.2",
         "同桌面共享 Inkscape 实例处理双设计文档，检验应用级焦点与窗口竞争。", "Freehand 并发 0.965 / 0.929 双过 0.8 线",
         "runs/comparisons/weavebench-official-pairs-20261103-r1/trajectory-audit/raw", "wvink-"),
        ("wvwriter", "WeaveBench 官方 Writer 双并发 (DOC_10 修订审计 + DOC_2 标题归一化)", "2 智能体", "LibreOffice Writer",
         "同桌面共享 Writer 会话，暴露上游 DOC_2 隐藏细则禁止 UNO/XML 脚本的评测口径冲突。", "角色 A >0.97；角色 B 因隐藏禁用 UNO 细则判 0.0",
         "runs/comparisons/weavebench-official-pairs-20261103-r1/trajectory-audit/raw", "wvwriter-"),
        ("weavebench_quad", "WeaveBench 异构四智能体同桌面并发 (DES_0 + DES_11 + DOC_10 + DOC_2)", "4 智能体", "Inkscape + LibreOffice Writer",
         "单桌面 4 个智能体同时操作两款专业软件完成 4 道官方混合工程题（80 分及格线）。", "Freehand 4/4 全过 (均分 97.04) vs Codex 2/4 (均分 74.43)",
         "", ""),
        ("weavebench_writer_conflict", "WeaveBench 单文档四智能体并发共改 (/workspace/report.odt)", "4 智能体", "LibreOffice Writer + UNO",
         "4 个智能体同时修改同一份打开的 report.odt（大纲结构/多级编号/页码版式/目录与 PDF 导出）。", "Codex 与 Freehand 四并发均为 1.0/1.0/1.0/1.0 满分",
         "runs/comparisons/weavebench-writer-conflict-20261104-r2", "c4-r1"),
    ]
    for wid, title_zh, conc, sw, c_pt, res_s, t_root, t_pat in wb_items:
        trajs = []
        if t_root and (CODESK_ROOT / t_root).is_dir():
            for sub in sorted((CODESK_ROOT / t_root).iterdir()):
                if sub.is_dir() and t_pat in sub.name:
                    trajs.append({"label": f"{wid} · {sub.name}", "kind": "weave_or_shared", "path": rel_codesk(sub)})
        out.append(make_task_record(
            task_id=wid,
            suite_id="ext_weavebench",
            origin_line="external_bench",
            title_zh=title_zh,
            subtitle="WeaveBench 外部专业基准混合并发",
            concurrency=conc,
            interaction_mode="全混合 GUI + CLI (Codex vs Freehand)",
            software=[s.strip() for s in sw.split("+")],
            conflict_family_zh="WeaveBench 同软件 / 单文档多智能体并发",
            conflict_point_zh=c_pt,
            roles=[{"role": "多角色并发组", "goal_zh": title_zh}],
            initial_resources=[f"共享软件环境: {sw}", "WeaveBench 官方初始文档与素材包"],
            budget_spec={"max_actions": 300, "timeout_s": 1500, "model": "gpt-6-astra (high)"},
            evaluation_metrics=["WeaveBench VLM/规则混合裁判得分 (≥0.80 过线) 及 72-DPI 重渲染一致性"],
            model_results=[{"model": "gpt-6-astra (Codex vs Freehand)", "mode": conc, "summary": res_s}],
            headline_status="四并发满分" if "conflict" in wid else "跨框架对比",
            trajectories=trajs,
            source_files=["docs/WEAVEBENCH_PAIRS_20261103.md", "docs/WEAVEBENCH_WRITER_CONFLICT_20261104.md"],
            tags=["WeaveBench", conc],
        ))

    rb_obj = read_json_safe(CODESK_ROOT / "lists/recreationbench_pairs_v1.json") or {}
    rb_by_batch: dict[str, dict[str, Any]] = {}
    for mf_name in (
        "recreationbench-dual-v1-sol61-20261120.json",
        "recreationbench-dual-v2-sol61-20261122.json",
    ):
        mf_obj = load_manifest(mf_name)
        for r_item in mf_obj.get("results") or []:
            if isinstance(r_item, dict) and r_item.get("batch_id") and r_item.get("mode"):
                rb_by_batch.setdefault(r_item["batch_id"], {})[r_item["mode"]] = r_item

    rb_run_roots = (
        CODESK_ROOT / "runs/comparisons/recreationbench-dual-sol61-20261120",
        CODESK_ROOT / "runs/comparisons/recreationbench-dual-v2-sol61-20261122",
    )
    rb_vid_subdirs = (
        "runs/videos/recreationbench-dual-cpu15-20261120",
        "runs/videos/recreationbench-dual-v2-cpu15-20261122",
    )
    for b in rb_obj.get("batches") or []:
        bid = b["batch_id"]
        ra = b["roles"]["A"]
        rb = b["roles"]["B"]
        trajs = []
        for mode_k, mode_lbl in (("parallel", "同桌面双智能体并发"), ("isolated", "独立双桌面基线")):
            for r_root in rb_run_roots:
                cond_d = r_root / f"{bid}-{mode_k}"
                if cond_d.is_dir():
                    mode_vids = []
                    for v_sub in rb_vid_subdirs:
                        mode_vids.extend(find_mp4s_matching(v_sub, f"{bid}-{mode_k}"))
                    trajs.append({"label": f"{bid} · {mode_lbl}", "kind": "weave_or_shared", "path": rel_codesk(cond_d), "videos": mode_vids})
                    break
        b_res = rb_by_batch.get(bid, {})
        model_results = []
        for mode_k, mode_lbl in (("isolated", "独立基线"), ("parallel", "双智能体并发")):
            mr = b_res.get(mode_k)
            if mr:
                ea = mr["evaluations"]["A"]
                eb = mr["evaluations"]["B"]
                summary_s = (
                    f"A({ra['app_title']}): Prog {ea['prog_pass_rate']:.1%}, VLM {ea['vlm_pass_rate']:.1%} | "
                    f"B({rb['app_title']}): Prog {eb['prog_pass_rate']:.1%}, VLM {eb['vlm_pass_rate']:.1%} "
                    f"(批次均分 {mr['batch_average_mean']:.1%})"
                )
                model_results.append({"model": f"{mr['model']} ({mr['effort']})", "mode": mode_lbl, "summary": summary_s})
        out.append(make_task_record(
            task_id=bid,
            suite_id="ext_recreationbench",
            origin_line="external_bench",
            title_zh=b["title_zh"],
            subtitle=b.get("toolkit_family", ""),
            concurrency="2 智能体",
            interaction_mode="非 YOLO Codex CLI + Qwen CUA Driver 0.27.0 + 隔离构建容器",
            software=[ra["app_title"], rb["app_title"]],
            conflict_family_zh="RecreationBench 共享桌面探索-实现-验证循环竞争",
            conflict_point_zh=b.get("contention_point", ""),
            roles=[
                {"role": f"Role A ({ra['app_title']})", "goal_zh": f"观察并重现 {ra['instance_id']} ({ra['difficulty']}, Prog={ra['prog_total']}, VLM={ra['vlm_total']})"},
                {"role": f"Role B ({rb['app_title']})", "goal_zh": f"观察并重现 {rb['instance_id']} ({rb['difficulty']}, Prog={rb['prog_total']}, VLM={rb['vlm_total']})"},
            ],
            initial_resources=[
                f"共享 X11 (:99) + AT-SPI2 参考桌面：{ra['app_title']} 与 {rb['app_title']}",
                "源码与测试物理隔离：独立无网 dev 容器仅挂载各自 /workspace/recreation 与 /workspace/fixtures",
            ],
            budget_spec={"max_cua_calls": 55 if bid >= "RB-B4" else 45, "timeout_s": 1320 if bid >= "RB-B4" else 960, "model": "gpt-6.1-sol (medium, non-YOLO workspace-write)"},
            evaluation_metrics=[
                "RecreationBench 官方 AT-SPI 程序化断言得分 Prog (冻结 test_manifest.json)",
                "RecreationBench 官方视觉裁判得分 VLM (vlm_judge.py --missing-as-fail)",
                "Average = 0.5 × (Prog + VLM)",
            ],
            model_results=model_results,
            headline_status="CPU15 实测完成" if model_results else "实测运行中",
            trajectories=trajs,
            source_files=[
                "lists/recreationbench_pairs_v1.json",
                "experiments/recreationbench_cpu15_suite.py",
                "docs/RECREATIONBENCH_DUALAGENT_CPU15_20261120_ZH.md",
                "docs/RECREATIONBENCH_DIVERSIFIED_V2_CPU15_20261122_ZH.md",
            ],
            tags=["RecreationBench", "Qwen-CUA", "Non-YOLO", "CPU15"],
        ))

    osw2_obj = read_json_safe(CODESK_ROOT / "lists/osworld_v2_qwen_cua_pairs.json") or {}
    osw2_mf = load_manifest("osworld-v2-qwen-cua-sol61-20261122.json")
    osw2_by_mode = osw2_mf.get("by_mode") if isinstance(osw2_mf.get("by_mode"), dict) else {}
    osw2_run_root = CODESK_ROOT / "runs/comparisons/osworld-v2-qwen-cua-sol61-20261122"
    osw2_vid_dir = "runs/videos/osworld-v2-qwen-cua-cpu15-20261122"
    for p in osw2_obj.get("pairs") or []:
        pid = p["pair_id"]
        ra = p["roles"]["A"]
        rb = p["roles"]["B"]
        trajs = []
        for m_key, m_lbl in (
            ("isolated", "独立双 KVM 基线 (Qwen-CUA + CLI)"),
            ("shared-full-cli", "同 KVM 桌面并发 (Qwen-CUA + CLI)"),
            ("shared-cua-mcp", "同 KVM 桌面并发 (纯 Qwen-CUA MCP)"),
        ):
            cond_d = osw2_run_root / pid / m_key
            if cond_d.is_dir():
                vids = find_mp4s_matching(osw2_vid_dir, f"{pid}-{m_key}")
                trajs.append({"label": f"{pid} · {m_lbl}", "kind": "weave_or_shared", "path": rel_codesk(cond_d), "videos": vids})
        model_results = []
        for m_key, m_lbl in (
            ("isolated", "独立基线"),
            ("shared-full-cli", "并发 (+CLI)"),
            ("shared-cua-mcp", "并发 (纯 Qwen-CUA)"),
        ):
            mp = ((osw2_by_mode.get(m_key) or {}).get("pairs") or {}).get(pid)
            if isinstance(mp, dict) and isinstance(mp.get("scores"), dict):
                sc = mp["scores"]
                d_str = f", Δ={mp['delta_mean_vs_isolated']:+.3f}" if mp.get("delta_mean_vs_isolated") is not None and m_key != "isolated" else ""
                sw_str = f", 交错={mp.get('interleaving_role_switches', 0)}" if m_key != "isolated" else ""
                model_results.append({
                    "model": "gpt-6.1-sol (medium)",
                    "mode": m_lbl,
                    "summary": f"A({ra['task_spec']})={sc['A']:.3f}, B({rb['task_spec']})={sc['B']:.3f}, 均分={sc['mean']:.3f}{d_str}{sw_str}",
                })
        out.append(make_task_record(
            task_id=pid,
            suite_id="ext_osworld_v2",
            origin_line="external_bench",
            title_zh=p["title_zh"],
            subtitle=p.get("app_family", ""),
            concurrency="2 智能体",
            interaction_mode="非 YOLO Codex CLI + Qwen CUA Driver 0.27.0 三臂 (Isolated / +CLI / 纯 CUA)",
            software=[p.get("app_family", "OSWorld-V2")],
            conflict_family_zh="OSWorld-V2 官方任务真实共享应用与屏幕竞争",
            conflict_point_zh=p.get("contention_risk", ""),
            roles=[
                {"role": f"Role A ({ra['task_spec']})", "goal_zh": ra.get("title_short", ra["task_spec"])},
                {"role": f"Role B ({rb['task_spec']})", "goal_zh": rb.get("title_short", rb["task_spec"])},
            ],
            initial_resources=[p.get("shared_resource", "")] + [f"监控路径: {w}" for w in (p.get("watch_files") or [])],
            budget_spec={"max_cua_calls": 40, "timeout_s": 720, "model": "gpt-6.1-sol (medium, non-YOLO workspace-write)"},
            evaluation_metrics=[
                "OSWorld-V2 (osworld-v2.1) 官方 BaseTask.evaluate() 连续部分得分 (0.0–1.0)",
                "三臂对照：Isolated vs Shared-Full-CLI vs Shared-CUA-MCP",
            ],
            model_results=model_results,
            headline_status="CPU15 实测完成" if model_results else "实测运行中",
            trajectories=trajs,
            source_files=[
                "lists/osworld_v2_qwen_cua_pairs.json",
                "experiments/osworld_v2_qwen_cua_suite.py",
                "docs/OSWORLD_V2_QWEN_CUA_CPU15_20261122_ZH.md",
            ],
            tags=["OSWorld-V2", "Qwen-CUA", "KVM", "Non-YOLO", "CPU15"],
        ))
    return out
