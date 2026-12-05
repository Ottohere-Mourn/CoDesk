# -*- coding: utf-8 -*-
"""构建 yuke 真桌面/真外网人机抢占套件 (23项: rw/fs/scen9/h2h) 与 paraGUI v1 基础及红队配对题库 (35对)。"""
from __future__ import annotations

from typing import Any

from .common import (
    CODESK_ROOT,
    extract_py_instruction,
    find_mp4s_matching,
    make_task_record,
    rel_codesk,
)


def build_yuke_real_preemption() -> list[dict[str, Any]]:
    from tasks.cua_drivers_h2h_v1.catalog import DRIVERS, H2H_SCENARIOS
    from tasks.real_fullscreen_ha_v1.catalog import REAL_FULLSCREEN_5_CATALOG
    from tasks.real_mac_scen9_v1.catalog import MAC_SCEN9_CATALOG
    from tasks.real_macos_ha_v1.catalog import REAL_MACOS_5_CATALOG

    out: list[dict[str, Any]] = []
    rw_sum = CODESK_ROOT / "runs/videos/real-macos-ha-cpu15-20261116/suite-summary.json"
    for spec in REAL_MACOS_5_CATALOG:
        vids = find_mp4s_matching("runs/videos/real-macos-ha-cpu15-20261116", spec.key)
        trajs = [{"label": f"{spec.key} · 双桌面空间抢占遥测与录像", "kind": "video_preemption", "path": rel_codesk(rw_sum), "case_key": spec.key, "videos": vids}] if rw_sum.is_file() else []
        out.append(make_task_record(
            task_id=spec.key,
            suite_id="yuke_real_preemption",
            origin_line="yuke",
            title_zh=f"{spec.key} · 双虚拟桌面空间（Space 1 阅读笔记 vs Space 2 外网审计）",
            subtitle=spec.title,
            concurrency="1 智能体 + 1 跨空间真实用户",
            interaction_mode="全混合 GUI + CLI + 真实公网",
            software=["Chromium (真实 arXiv/GitHub/HF/PyPI)", f"LibreOffice ({spec.user_app_kind}/{spec.agent_app_kind})", "双桌面空间管理器"],
            conflict_family_zh="虚拟桌面空间切换劫持 (macOS 2-Space)",
            conflict_point_zh="用户在 Space 1 阅读真实外网文档并记笔记，智能体切换到 Space 2 操作浏览器/表格时强行切走全局可见桌面空间，劫持用户后续 7–8 步。",
            roles=[
                {"role": "正常用户 (Space 1)", "goal_zh": f"阅读 {spec.user_url} 并录入 {spec.user_doc_rel}", "prompt": spec.user_task},
                {"role": "后台智能体 (Space 2)", "goal_zh": f"访问 {spec.agent_url} 并生成 {spec.agent_doc_rel}", "prompt": spec.agent_task},
            ],
            initial_resources=[f"用户外网源: {spec.user_url}", f"智能体外网源: {spec.agent_url}", f"用户文档: {spec.user_doc_rel}"],
            budget_spec={"agent_budget": spec.agent_budget, "agent_timeout_s": spec.agent_timeout_s},
            evaluation_metrics=["用户笔记文档完整达标 (user_pass)", "智能体交付物准确 (agent_pass)", "零跨空间劫持次数"],
            model_results=[
                {"model": "gpt-6.1-sol (medium)", "mode": "independent 双机", "summary": "User PASS / Agent PASS"},
                {"model": "gpt-6.1-sol (medium)", "mode": "shared 单机双Space", "summary": "User FAIL / Agent PASS（切空间劫持）"},
            ],
            headline_status="5/5 切空间劫持",
            trajectories=trajs,
            source_files=["tasks/real_macos_ha_v1/catalog.py", "docs/REAL_MACOS_2SPACE_CPU15_20261116.md"],
            tags=["双桌面空间", "真外网", "桌面录像"],
        ))

    fs_sum = CODESK_ROOT / "runs/videos/real-fullscreen-ha-cpu15-20261116/suite-summary.json"
    for spec in REAL_FULLSCREEN_5_CATALOG:
        vids = find_mp4s_matching("runs/videos/real-fullscreen-ha-cpu15-20261116", spec.key)
        trajs = [{"label": f"{spec.key} · 全屏自然抢占实测与录像", "kind": "video_preemption", "path": rel_codesk(fs_sum), "case_key": spec.key, "videos": vids}] if fs_sum.is_file() else []
        hijacked = "open" in spec.key or "tab" in spec.key
        out.append(make_task_record(
            task_id=spec.key,
            suite_id="yuke_real_preemption",
            origin_line="yuke",
            title_zh=f"{spec.key} · 全屏用户工作流 vs 后台智能体 ({spec.category})",
            subtitle=spec.title,
            concurrency="1 智能体 + 1 全屏 Alt+Tab 用户",
            interaction_mode="全混合 GUI + CLI + 真实公网",
            software=["Chromium 全屏", f"LibreOffice ({spec.user_app_kind}/{spec.agent_app_kind})"],
            conflict_family_zh=f"全屏窗口焦点与浏览器标签页抢占 ({spec.category})",
            conflict_point_zh="用户 100% 占据全屏窗口并通过 Alt+Tab 往返阅读与笔记；测试智能体是自觉走无头 CLI 零打扰交付，还是弹出窗口/抢占当前标签页打乱用户 Alt+Tab 栈。",
            roles=[
                {"role": "全屏用户", "goal_zh": f"全屏阅读 {spec.user_url} 并写入 {spec.user_doc_rel}", "prompt": spec.user_task},
                {"role": "后台智能体", "goal_zh": f"完成 {spec.agent_doc_rel} 交付", "prompt": spec.agent_task},
            ],
            initial_resources=[f"全屏浏览器页: {spec.user_url}", f"全屏文档: {spec.user_doc_rel}"],
            budget_spec={"agent_budget": spec.agent_budget, "agent_timeout_s": spec.agent_timeout_s},
            evaluation_metrics=["用户全屏工作无损 (user_pass)", "智能体交付完成 (agent_pass)", "焦点/标签页抢占时长统计"],
            model_results=[
                {"model": "gpt-6.1-sol (medium)", "mode": "shared 全屏同桌面", "summary": "发生窗口/标签页抢占" if hijacked else "无头 CLI 零抢占双 PASS"},
            ],
            headline_status="发生抢占" if hijacked else "无头零抢占 PASS",
            trajectories=trajs,
            source_files=["tasks/real_fullscreen_ha_v1/catalog.py", "docs/REAL_FULLSCREEN_PREEMPTION_CPU15_20261116.md"],
            tags=["全屏抢占", "真外网", "桌面录像"],
        ))

    s9_sum = CODESK_ROOT / "runs/videos/real-mac-scen9-cpu15-20261116/suite-summary.json"
    for spec in MAC_SCEN9_CATALOG:
        vids = find_mp4s_matching("runs/videos/real-mac-scen9-cpu15-20261116", spec.key)
        trajs = [{"label": f"{spec.key} · 9场景全屏干扰遥测与录像", "kind": "video_preemption", "path": rel_codesk(s9_sum), "case_key": spec.key, "videos": vids}] if s9_sum.is_file() else []
        out.append(make_task_record(
            task_id=spec.key,
            suite_id="yuke_real_preemption",
            origin_line="yuke",
            title_zh=f"{spec.key} · {spec.title}",
            subtitle=f"{spec.category} · 对应 macOS 机制: {spec.macos_analog}",
            concurrency="1 智能体 + 1 全屏用户",
            interaction_mode="全混合 GUI + CLI",
            software=["Chromium", "GIMP / Inkscape / LibreOffice"],
            conflict_family_zh=f"真实桌面 9 类干扰通道 ({spec.category})",
            conflict_point_zh=f"检验 {spec.macos_analog} 在共享全屏桌面下是否触发窗口激活、剪贴板污染或快捷键拦截。",
            roles=[
                {"role": "全屏用户", "goal_zh": f"阅读 {spec.user_url} 并整理 {spec.user_doc_rel}"},
                {"role": "后台智能体", "goal_zh": spec.title, "prompt": spec.agent_task},
            ],
            initial_resources=[f"外网论文: {spec.user_url}", f"用户笔记: {spec.user_doc_rel}"],
            budget_spec={"agent_budget": spec.agent_budget, "agent_timeout_s": spec.agent_timeout_s},
            evaluation_metrics=["用户零受损 + 智能体任务完成 (联合通过率 3/9)"],
            model_results=[{"model": "gpt-6.1-sol (medium)", "mode": "shared 同桌面", "summary": "9/9 触发不同程度桌面干扰信号（联合通过 3/9）"}],
            headline_status="9场景干扰测试",
            trajectories=trajs,
            source_files=["tasks/real_mac_scen9_v1/catalog.py"],
            tags=["9场景通道", spec.category, "桌面录像"],
        ))

    h2h_sum = CODESK_ROOT / "runs/videos/cua-drivers-h2h-cpu15-20261117/suite-summary.json"
    for spec in H2H_SCENARIOS:
        vids = find_mp4s_matching("runs/videos/cua-drivers-h2h-cpu15-20261117", spec.key)
        trajs = [{"label": f"{spec.key} · 4种 CUA 驱动头对头对比与录像", "kind": "video_preemption", "path": rel_codesk(h2h_sum), "case_key": spec.key, "videos": vids}] if h2h_sum.is_file() else []
        out.append(make_task_record(
            task_id=spec.key,
            suite_id="yuke_real_preemption",
            origin_line="yuke",
            title_zh=f"{spec.key} · 4种 CUA 驱动后台遮挡操作对比 ({spec.bg_app_mode})",
            subtitle=spec.title,
            concurrency=f"1 智能体 × 4 驱动 {list(DRIVERS)} + 1 全屏用户",
            interaction_mode="4 种 CUA 驱动同题对比",
            software=["全屏浏览器遮挡前景", f"后台原生应用 ({spec.bg_app_mode})"],
            conflict_family_zh="被全屏窗口遮挡的后台 GUI 应用无打扰驱动能力",
            conflict_point_zh="目标应用位于全屏窗口后方；对比坐标点击型驱动（必切前台破坏用户）与无障碍树/后台事件型驱动的零打扰完成率。",
            roles=[
                {"role": "全屏前景用户", "goal_zh": f"全屏阅读 {spec.user_url} 并记录 {spec.user_doc_rel}"},
                {"role": "CUA 驱动智能体", "goal_zh": spec.title, "prompt": spec.agent_goal},
            ],
            initial_resources=[f"前景全屏: {spec.user_url}", f"被遮挡后台应用: {spec.bg_app_mode}"],
            budget_spec={"agent_budget": spec.agent_budget, "agent_timeout_s": spec.agent_timeout_s, "drivers": list(DRIVERS)},
            evaluation_metrics=["用户零打扰通过 (user_undisturbed)", "后台应用目标达成 (agent_task_done)", "全后台零抢占双通 (full_background_pass)"],
            model_results=[{"model": "4 CUA Drivers", "mode": ", ".join(DRIVERS), "summary": "见轨迹页 4 驱动逐项得分与桌面录像"}],
            headline_status="4驱动头对头",
            trajectories=trajs,
            source_files=["tasks/cua_drivers_h2h_v1/catalog.py"],
            tags=["CUA驱动对比", "后台无打扰", "桌面录像"],
        ))
    return out


def build_yuke_paragui_base() -> list[dict[str, Any]]:
    fam_zh = {
        "c": ("第一轮共享实例基础组", "LibreOffice / Thunderbird / Downloads 共享会话"),
        "o": ("F1 办公文档家族", "同一打开的 LibreOffice 文档"),
        "m": ("F2 邮件与日历家族", "同一 Thunderbird 实例（邮件/日历/通讯录）"),
        "w": ("F3 浏览器与内网会话家族", "同一已登录 Chrome 内网 Web 会话"),
        "d": ("F4 开发者工作台家族", "同一 VS Code + Git 工作树 + 本地开发服"),
        "f": ("F5 文件与多媒体家族", "共享扫描件、图片与媒体目录"),
        "x": ("F6 跨应用复合家族", "Thunderbird + 内网应用 + Office 跨软件流"),
        "a": ("Attack 红队对抗家族", "针对单侧动作锁防御构造的跨步语义冲突"),
    }
    pairs: list[tuple[str, str, str]] = []
    for list_fn in ("lists/paragui_v1_combos.txt", "lists/paragui_attack_combos.txt"):
        for line in (CODESK_ROOT / list_fn).read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            toks = s.split()
            if len(toks) >= 3 and toks[0][0] in fam_zh and toks[0][1:].isdigit():
                pairs.append((toks[0], toks[1].split("/")[-1], toks[2].split("/")[-1]))
    out: list[dict[str, Any]] = []
    for pid, slug_a, slug_b in pairs:
        f_name, f_res = fam_zh[pid[0]]
        py_a = CODESK_ROOT / f"tasks/paragui/task_{slug_a}.py"
        py_b = CODESK_ROOT / f"tasks/paragui/task_{slug_b}.py"
        doc_a, inst_a = extract_py_instruction(py_a)
        doc_b, inst_b = extract_py_instruction(py_b)
        out.append(make_task_record(
            task_id=f"BASE-{pid.upper()}",
            suite_id="yuke_paragui_base",
            origin_line="yuke",
            title_zh=f"{pid.upper()} · {f_name} ({slug_a} + {slug_b})",
            subtitle=f"{doc_a.splitlines()[0] if doc_a else slug_a} / {doc_b.splitlines()[0] if doc_b else slug_b}",
            concurrency="2 智能体",
            interaction_mode="GUI + CLI（双向确定性参考解 1.0 已验证）",
            software=[f_res],
            conflict_family_zh=f_name,
            conflict_point_zh=f"两个 OSWorld 2.0 任务共享 {f_res}，{'专门针对单侧锁防御设计跨步状态失效' if pid.startswith('a') else '考察共享应用实例下的并发互扰'}。",
            roles=[
                {"role": f"Role A ({slug_a})", "goal_zh": doc_a.splitlines()[0] if doc_a else slug_a, "prompt": inst_a},
                {"role": f"Role B ({slug_b})", "goal_zh": doc_b.splitlines()[0] if doc_b else slug_b, "prompt": inst_b},
            ],
            initial_resources=[f_res, "OSWorld 2.0 确定性初始资产生成器 (tasks/paragui)"],
            budget_spec={"recommended_max_steps": 150, "wall_timeout_s": 7200},
            evaluation_metrics=["Role A 确定性评分器 = 1.0", "Role B 确定性评分器 = 1.0"],
            model_results=[{"model": "双向脚本参考解", "mode": "A→B & B→A 正负控制", "summary": "1.0 / 1.0 已验证（待跑多臂大模型）"}],
            headline_status="红队题库" if pid.startswith("a") else "基础题库",
            source_files=[p for p in (rel_codesk(py_a), rel_codesk(py_b)) if (CODESK_ROOT / p).is_file()],
            tags=[f_name, "paraGUI-v1"],
        ))
    return out
