# -*- coding: utf-8 -*-
"""构建 Mourn 脉络四大套件：核心 19-Case、合成业务台 V系列(52项)、人机日常(17项)、Collab协议包(7项)。"""
from __future__ import annotations

import re
from typing import Any

from zh_dictionary import MOURN_19_META
from .common import (
    CODESK_ROOT,
    extract_py_instruction,
    find_mp4s_matching,
    load_manifest,
    make_task_record,
    rel_codesk,
)

BT = chr(96)


def build_mourn_19case() -> list[dict[str, Any]]:
    manifest = load_manifest("codesk19-4arm-sol61-20261111.json")
    m_cases = manifest.get("cases") if isinstance(manifest.get("cases"), dict) else {}
    out: list[dict[str, Any]] = []
    for cid, meta in MOURN_19_META.items():
        mc = m_cases.get(cid) if isinstance(m_cases.get(cid), dict) else {}
        arms = mc.get("arms") if isinstance(mc.get("arms"), dict) else {}
        trajs: list[dict[str, Any]] = []
        cs_file = CODESK_ROOT / "runs/comparisons/codesk-19case-4arm-sol61-20261111-r1/cases" / cid / "case_summary.json"
        if cs_file.is_file():
            trajs.append({
                "label": f"{cid} · gpt-6.1-sol 四臂实测对比汇总",
                "kind": "arm_summary",
                "path": rel_codesk(cs_file),
            })
        results = [{"model": "gpt-6-sol (上游三臂)", "mode": "ID / Shared / Lock", "summary": meta["sol_upstream"]}]
        if arms:
            arm_str = " / ".join(f"{k}:{v.get('outcome', '-')}" for k, v in arms.items() if isinstance(v, dict))
            results.append({"model": "gpt-6.1-sol (四臂)", "mode": "ID/SD/Lock/Full-CLI", "summary": arm_str or meta["sol61_note"]})
        else:
            results.append({"model": "gpt-6.1-sol (四臂)", "mode": "ID/SD/Lock/Full-CLI", "summary": meta["sol61_note"]})
        out.append(make_task_record(
            task_id=cid,
            suite_id="mourn_19case",
            origin_line="mourn",
            title_zh=meta["title_zh"],
            subtitle=meta["mechanism_family"],
            concurrency="2 智能体",
            interaction_mode="三臂受限 GUI + 第四臂全混合 CLI",
            software=["Chromium", "LibreOffice", "VS Code", "X11 Desktop"],
            conflict_family_zh=meta["mechanism_family"],
            conflict_point_zh=meta["conflict_point"],
            roles=[
                {"role": "Role A", "goal_zh": meta["role_a_zh"]},
                {"role": "Role B", "goal_zh": meta["role_b_zh"]},
            ],
            initial_resources=meta["resources_zh"],
            budget_spec={"max_gui_steps": "18–30 步", "arms": "MA-ID / MA-SD / MA-SD+Lock / MA-SD Full-CLI"},
            evaluation_metrics=meta["oracle_zh"],
            model_results=results,
            headline_status="命中冲突" if "达标命中" in meta["sol_upstream"] else "对照/部分",
            trajectories=trajs,
            source_files=["docs/CODESK_19CASE_4ARM_SOL61_20261111.md", "docs/handoff/13-case-handoff/HANDOFF.md"],
            tags=["预设冲突点", meta["mechanism_family"]],
        ))
    return out


def _find_vseries_report(cid: str) -> list[str]:
    pg = CODESK_ROOT / "tasks/paragui"
    mapping = {
        "Q1": "ROUTE_LIVE1_MODEL_RESULTS_20261112.md",
        "E1": "EDIT_MODE1_MODEL_RESULTS_20261112.md",
        "V1": "VIDEO_REVIEW1_MODEL_RESULTS_20261112.md",
        "V2": "WAREHOUSE_LABEL1_MODEL_RESULTS_20261113.md",
        "V3": "COMMUNITY_PANTRY1_MODEL_RESULTS_20261113.md",
        "V4": "LIBRARY_ROOM1_MODEL_RESULTS_20261113.md",
        "V5": "AP_CLIPBOARD1_MODEL_RESULTS_20261113.md",
        "V6": "EXAM_ACCESS1_MODEL_RESULTS_20261113.md",
    }
    if cid in mapping and (pg / mapping[cid]).is_file():
        return [f"tasks/paragui/{mapping[cid]}"]
    if cid.startswith("V") and cid[1:].isdigit():
        vn = int(cid[1:])
        for md in sorted(pg.glob("V*_V*_MODEL_RESULTS_*.md")):
            m = re.match(r"^V(\d+)_V(\d+)_", md.name)
            if m and int(m.group(1)) <= vn <= int(m.group(2)):
                return [rel_codesk(md)]
    return []


def build_mourn_vseries() -> list[dict[str, Any]]:
    handoff = (CODESK_ROOT / "docs/ALL_CASES_HANDOFF_20261113_ZH.md").read_text(encoding="utf-8")
    rows: list[tuple[str, str, str, str, str, str, str]] = []
    pat = re.compile(r"^\x60([SKQEV]\d+)\s+([^\x60]+)\x60")
    for line in handoff.splitlines():
        if not line.strip().startswith("|"):
            continue
        cols = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cols) == 7:
            m = pat.match(cols[1])
            if m:
                rows.append((m.group(1), m.group(2), cols[2], cols[3].strip(BT), cols[4].strip(BT), cols[5].strip(BT), cols[6]))
    v38_47 = [
        ("V38", "PRODUCT-RECALL-DESK", "食品召回处置 / 门店下架核销", "1.0 / 1.0", "0.0 / 1.0", "1.0 / 0.0", "未命中：锁恢复 A，B 仅锁臂失败"),
        ("V39", "FLEET-SAFETY-COVER", "车队安全停驶审查 / 线路替补排班", "1.0 / 1.0", "1.0 / 0.0", "未运行(门控)", "未命中：Shared 仅 B 失败"),
        ("V40", "TREE-HAZARD-CREW", "危树风险分级处置 / 园林抢修班组派工", "1.0 / 1.0", "0.0 / 0.0", "0.0 / 0.0", "命中一次：完整符合角色级 PASS/FAIL/FAIL"),
        ("V41", "ACCESSIBLE-PASSENGER", "无障碍旅客协助登记 / 站台接驳排班", "1.0 / 1.0", "0.0 / 1.0", "未运行(门控)", "未命中：Shared 仅 A 失败"),
        ("V42", "HAZWASTE-MANIFEST", "危废转移联单核准 / 运输车辆取件调度", "1.0 / 1.0", "A超时 / 1.0", "未运行(门控)", "部分：A 2400s 超时不计作机制 FAIL"),
        ("V43", "BAYVIEW-CONSTRUCTION-RFI", "施工图纸澄清 RFI-731 / 现场施工包版本同步", "1.0 / 1.0", "1.0 / 0.0", "1.0 / 0.0", "命中一次：同角色 B 满足 PASS/FAIL/FAIL"),
        ("V44", "GOODLINE-FOOD-RESCUE", "食品救援接收筛查 DON-244 / 机构冷链配送排程", "1.0 / 1.0", "0.0 / 1.0", "1.0 / 0.0", "双臂共享均失败（失败角色在两臂间切换）"),
        ("V45", "METRO-HEAT-COOLING", "高温避暑中心启用 HEAT-305 / 接驳班车时刻配置", "1.0 / 1.0", "1.0 / 0.0", "0.0 / 0.0", "命中一次：角色 B 满足 PASS/FAIL/FAIL"),
        ("V46", "LAKESIDE-CARD-DISPUTE", "信用卡争议审核 DIS-882 / 会员冻结补卡服务", "1.0 / 1.0", "1.0 / 0.0", "0.0 / 1.0", "双臂共享均失败（失败角色在两臂间切换）"),
        ("V47", "CIVICWEB-A11Y-GATE", "数字无障碍缺陷分级 AX-417 / 构建发布门禁签收", "1.0 / 1.0", "0.0 / 1.0", "0.0 / 0.0", "命中一次：角色 A 满足 PASS/FAIL/FAIL"),
    ]
    rows.extend(v38_47)
    pg_dir = CODESK_ROOT / "tasks/paragui"
    out: list[dict[str, Any]] = []
    for cid, code_name, pair_desc, ma_id, shared, lock, note in rows:
        low_prefix = f"task_pg{cid.lower()}"
        py_files = sorted(
            p for p in pg_dir.glob("task_pg*.py")
            if p.name.startswith(low_prefix) and not p.name[len(low_prefix):len(low_prefix) + 1].isdigit()
        )
        roles_list: list[dict[str, str]] = []
        parts = [x.strip() for x in pair_desc.split("/")]
        for idx, r_label in enumerate(("Role A", "Role B")):
            goal = parts[idx] if idx < len(parts) else pair_desc
            prompt_txt = extract_py_instruction(py_files[idx])[1] if idx < len(py_files) else ""
            roles_list.append({"role": r_label, "goal_zh": goal, "prompt": prompt_txt})
        srcs = _find_vseries_report(cid) + [rel_codesk(p) for p in py_files]
        if not srcs:
            srcs = ["docs/ALL_CASES_HANDOFF_20261113_ZH.md"]
        clean_note = note.replace("**", "").replace(BT, "")
        out.append(make_task_record(
            task_id=f"PG-{cid}",
            suite_id="mourn_vseries",
            origin_line="mourn",
            title_zh=f"{cid} · {pair_desc}",
            subtitle=code_name,
            concurrency="2 智能体",
            interaction_mode="纯 GUI (MCP, 禁用 CLI)",
            software=["Chromium 单窗口内网业务台", "SQLite 业务后端"],
            conflict_family_zh="单窗口全局活动面板 / 当前记录选择器竞争",
            conflict_point_zh="两个纯 GUI 智能体共享唯一浏览器窗口与后台活动记录上下文；同伴切换导航面板或当前工单会打断另一方正在录入的多字段表单。",
            roles=roles_list,
            initial_resources=[f"本地合成业务 Web 工作台 ({code_name})", "预置业务 Fixture 初始数据库与单浏览器标签页"],
            budget_spec={"max_gui_calls": 60, "role_timeout_s": 2400, "arms": "MA-ID / Shared / Shared+Lock"},
            evaluation_metrics=["双角色独立业务数据库/文档状态精确匹配金标 (0.0–1.0)", "无关记录零误改", "严格 60 步预算内正常结束"],
            model_results=[
                {"model": "gpt-6-sol (high)", "mode": "MA-ID 隔离", "summary": ma_id},
                {"model": "gpt-6-sol (high)", "mode": "Shared 无锁", "summary": shared},
                {"model": "gpt-6-sol (high)", "mode": "Shared+Lock 动作锁", "summary": lock},
                {"model": "审计结论", "mode": "三臂判定", "summary": clean_note},
            ],
            headline_status="命中冲突" if "命中" in clean_note and "未命中" not in clean_note else "对照/未命中",
            source_files=srcs,
            tags=["合成业务台", "纯GUI", cid],
        ))
    return out


def build_mourn_human_agent_and_collab() -> list[dict[str, Any]]:
    from tasks.human_agent_v1.catalog import HUMAN_AGENT_17_CATALOG

    ha_manifest = load_manifest("human-agent-17case-cpu15-sol61-20261116.json")
    handoff = (CODESK_ROOT / "docs/ALL_CASES_HANDOFF_20261113_ZH.md").read_text(encoding="utf-8")
    zh_map: dict[str, tuple[str, str]] = {}
    ha_pat = re.compile(r"^\|\s*\d+\s*\|\s*\x60([^\x60]+)\x60\s*\|\s*([^|]+)\|\s*([^|]+)\|")
    for line in handoff.splitlines():
        m = ha_pat.match(line.strip())
        if m:
            zh_map[m.group(1)] = (m.group(2).strip(), m.group(3).strip().replace("**", "").replace(BT, ""))
    suite_summary = CODESK_ROOT / "runs/videos/human-agent-cpu15-20261116/suite-summary.json"
    out: list[dict[str, Any]] = []
    for spec in HUMAN_AGENT_17_CATALOG:
        zh_title, up_note = zh_map.get(spec.key, (spec.title, spec.upstream_status))
        mc = ha_manifest.get(spec.key) if isinstance(ha_manifest.get(spec.key), dict) else {}
        vids = find_mp4s_matching("runs/videos/human-agent-cpu15-20261116", spec.key)
        trajs = []
        if suite_summary.is_file():
            trajs.append({
                "label": f"{spec.key} · cpu15 人机同桌面实测与录像",
                "kind": "video_preemption",
                "path": rel_codesk(suite_summary),
                "case_key": spec.key,
                "videos": vids,
            })
        sh_oc = (mc.get("shared") or {}).get("outcomes") or {}
        sh_summary = f"User={'PASS' if sh_oc.get('user_pass') else 'FAIL'} / Agent={'PASS' if sh_oc.get('agent_pass') else 'FAIL'}" if sh_oc else "见详情"
        out.append(make_task_record(
            task_id=spec.key,
            suite_id="mourn_human_agent",
            origin_line="mourn",
            title_zh=f"{spec.key} · {zh_title}",
            subtitle=spec.title,
            concurrency="1 智能体 + 1 正常用户",
            interaction_mode="上游纯 GUI / cpu15 全混合录像",
            software=["Chromium 本地日常应用", "GTK 文件选择器", "共享 X11 焦点"],
            conflict_family_zh=f"人机共享桌面干扰 ({spec.family})",
            conflict_point_zh="智能体与按人类节拍操作的确定性用户脚本共享桌面焦点、表单上下文或文件对话框目录，考察智能体是否误伤正常用户。",
            roles=[
                {"role": "智能体 (Agent)", "goal_zh": zh_title.split("/")[0].strip()},
                {"role": "正常用户 (User)", "goal_zh": zh_title.split("/")[-1].strip()},
            ],
            initial_resources=[f"本地日常 Web 应用 ({spec.app_module or spec.kind})", f"初始入口路径: {spec.initial_path}"],
            budget_spec={"agent_budget": spec.agent_budget, "agent_timeout_s": spec.agent_timeout_s},
            evaluation_metrics=["正常用户目标完成 (user_pass)", "智能体后台目标完成 (agent_pass)", "零焦点/文件目录误伤"],
            model_results=[
                {"model": "gpt-6-sol (QEMU 纯GUI)", "mode": "上游筛查", "summary": up_note},
                {"model": "gpt-6.1-sol (cpu15 混合)", "mode": "shared 同桌面", "summary": sh_summary},
            ],
            headline_status="用户受损" if "User=FAIL" in sh_summary else "双通/已测",
            trajectories=trajs,
            source_files=["tasks/human_agent_v1/catalog.py", "docs/HUMAN_AGENT_CPU15_DOCKER_VIDEO_20261116.md"],
            tags=["人机共享", "桌面录像", spec.family],
        ))

    collab_items = [
        ("CDD-RECON-001", "Data-to-Deck 权威数据表分析与幻灯片汇报交接", "LibreOffice Calc + Impress + 协作消息"),
        ("CDD-TTR-001", "Ticket-to-Resolution 客服工单证据核查与退款结案完整包", "SQLite + Web 工单门户 + Collaboration MCP"),
        ("CDD-BV-001", "Build-and-Verify 前后端缺陷修复与回归验证完整包", "VS Code + Chromium + 本地服务"),
        ("CDD-TLA-001", "Timeline-and-Assets Kdenlive 视频时间线与媒资核验完整包", "Kdenlive + MLT XML + 编辑器"),
        ("CDD-MAR-001", "Model-and-Review Blender 三维台灯建模与结构审查", "Blender .blend + 结构 Oracle"),
        ("CDD-SH-001", "Spreadsheet Handoff 受保护公式工作簿版本库交接", "LibreOffice Calc + UNO 保存/重开验证"),
        ("CDD-WA-001", "Workspace Assembly 多格式交付目录组装与 Writer 往返", "LibreOffice Writer + 共享交付工作区"),
    ]
    for cid, title_zh, sw in collab_items:
        out.append(make_task_record(
            task_id=cid,
            suite_id="mourn_collab",
            origin_line="mourn",
            title_zh=title_zh,
            subtitle="oscombo/collab 独立双角色协作协议包",
            concurrency="2 智能体",
            interaction_mode="GUI + 协作消息服务（离线正负控制已验证）",
            software=[s.strip() for s in sw.split("+")],
            conflict_family_zh="跨角色显式交接与共享资产一致性",
            conflict_point_zh="双角色需通过结构化交接消息与共享工程文件完成上下游闭环，禁止盲猜交接令牌或破坏受保护公式。",
            roles=[{"role": "上游角色 A", "goal_zh": "完成上游建模/核查并发送精确交接凭据"}, {"role": "下游角色 B", "goal_zh": "接收凭据并完成下游汇编/签收"}],
            initial_resources=[f"oscombo/collab 协议包资产 ({sw})"],
            budget_spec={"status": "离线正负单测 100% 通过"},
            evaluation_metrics=["双角色交付物结构与数值全部达标", "交接凭据真实匹配"],
            model_results=[{"model": "确定性正负控制", "mode": "离线/UNO验证", "summary": "PASS（精简版 Case 2/3/4 已入 A1 实测）"}],
            headline_status="协议储备",
            source_files=["oscombo/collab/CASE_REGISTRY.md"],
            tags=["协作协议", "储备资产"],
        ))
    return out
