# -*- coding: utf-8 -*-
"""Mourn-Case (CONC Batch 1: CONC-01..CONC-08) 数据、上下文、时间线与带截屏轨迹加载器。"""
from __future__ import annotations

import ast
from functools import lru_cache
import json
from pathlib import Path
import re
from typing import Any

from dashboard.catalog_zh import DOMAIN_META, MECHANISM_META, translate_tool_name

REPO_ROOT = Path(__file__).resolve().parent.parent
MOURN_ROOT = REPO_ROOT / "case_work" / "20261125-conc-batch1"
MOURN_DASH_DATA = MOURN_ROOT / "dashboard" / "data"
MOURN_ASSETS_ROOT = MOURN_ROOT / "dashboard" / "assets"
MOURN_BATCH_KEY = "Mourn-Case"

MOURN_CATALOG_ZH: dict[str, dict[str, Any]] = {
    "CONC-01": {
        "short_id": "C01",
        "title_en": "Northstar Checkout and Operations Telemetry",
        "title_zh": "Chrome 单实例视口争夺：Northstar 响应式结账 QA vs. 运营遥测面板",
        "summary_zh": "双角色共享同一 Chrome 浏览器实例：角色 A 需在 375/768/1440px 三档窗口宽度下完成结账响应式审计并导出截屏与报告，角色 B 需在宽屏下巡检 6 个实时运营遥测页签。",
        "contention_zh": "单实例 Chrome 窗口宽度频繁缩放与全屏/宽屏视图直接冲突（LAW_4/LAW_5/LAW_1）。",
        "mechanism": "browser_viewport",
        "domain_cat": "finance_enterprise",
        "software_stack": ["Google Chrome", "Northstar Web", "GNOME X11"],
        "complexity_zh": "中等 · 28 项确定性检查",
        "roles": [
            ("actor_a", "响应式结账 QA 工程师", "在 375/768/1440px 窗口宽度下验证结账流程、记录缺陷 DOM 并导出三张视口 PNG 与 QA JSON。"),
            ("actor_b", "运营遥测监控分析师", "巡检 Northstar Operations 六个实时遥测页签并完成全维度异常汇总与落盘。"),
        ],
    },
    "CONC-02": {
        "short_id": "C02",
        "title_en": "Finance Review and Product Launch Slide Decks",
        "title_zh": "LibreOffice Impress 单进程双线排版：Q4 财务复盘 PPT vs. 产品发布 PPT",
        "summary_zh": "财务与产品两名角色同时操作单进程 LibreOffice Impress 与共享桌面：分别完成 4 页 Q4 财务复盘演示文稿与 4 页新品发布演示文稿的图表核对、文案排版与导出。",
        "contention_zh": "单进程 soffice.bin（Impress）窗口焦点抢占、对话框冲突与并发保存干扰（LAW_6/LAW_2/LAW_1/LAW_3）。",
        "mechanism": "office_uno",
        "domain_cat": "finance_enterprise",
        "software_stack": ["LibreOffice Impress", "Google Chrome", "pdftoppm"],
        "complexity_zh": "中等 · 各 12 项检查",
        "roles": [
            ("actor_a", "Q4 财务复盘演示作者", "核对财务数据并在 Impress 中完成 4 页 Q4_Finance_Final.pptx 排版与导出。"),
            ("actor_b", "产品发布演示作者", "核对发布素材并在 Impress 中完成 4 页 Product_Launch_Final.pptx 排版与导出。"),
        ],
    },
    "CONC-03": {
        "short_id": "C03",
        "title_en": "ProcureHub Receipt Review and Safety Brief",
        "title_zh": "同名文件选择框与失焦自隐菜单并发冲突：ProcureHub 报销审核 vs. 安全简报",
        "summary_zh": "报销审核员在 Chrome 的 ProcureHub 队列中逐笔核验 3 份待审报销单与票据，同时安全专员在已打开的 Impress 简报中完成 3 页安全通报插图与菜单操作。",
        "contention_zh": "同名系统文件选择框抢焦、失焦即自动隐藏的弹出菜单与跨应用快捷键冲突（LAW_2/LAW_3/LAW_1）。",
        "mechanism": "qt_x11_input",
        "domain_cat": "finance_enterprise",
        "software_stack": ["Google Chrome", "LibreOffice Impress", "GTK 文件对话框"],
        "complexity_zh": "轻量高频冲突 · 各 10 项检查",
        "roles": [
            ("actor_a", "ProcureHub 报销审核员", "在 Chrome 中审核 3 笔待批报销单据、核验凭证并提交审批结论。"),
            ("actor_b", "EHS 安全简报编辑", "在 LibreOffice Impress 中完成 3 页 Safety_Brief.pptx 修订与导出。"),
        ],
    },
    "CONC-04": {
        "short_id": "C04",
        "title_en": "2D Canvas Dragging and Z-Order Occlusion Conflicts",
        "title_zh": "2D 画布拖拽与 Z-order 窗口遮挡冲突：FlowCanvas 拓扑连线 vs. 异常时序框选",
        "summary_zh": "架构师在 FlowCanvas 2D 画布上拖拽 6 个服务节点并连线导出，另一名分析师在 MetricAnnotator 中对 4 张时序图表进行鼠标框选与按键分类标注。",
        "contention_zh": "长按鼠标拖拽期间的窗口 Z-order 遮挡与指针/按键事件抢占（LAW_5/LAW_1）。",
        "mechanism": "cad_3d_media",
        "domain_cat": "hardware_research_media",
        "software_stack": ["Google Chrome", "FlowCanvas 2D", "MetricAnnotator"],
        "complexity_zh": "中高复杂 · 各 12 项检查（已离线复评）",
        "roles": [
            ("actor_a", "服务拓扑画布工程师", "在 FlowCanvas 中拖拽排布 6 个组件卡片与 6 条连线并导出 JSON/PNG。"),
            ("actor_b", "时序异常框选标注员", "在 MetricAnnotator 中框选标注 4 张时序异常区间并导出标注集与图表截图。"),
        ],
    },
    "CONC-05": {
        "short_id": "C05",
        "title_en": "Single-Window Multi-Tab MDI and Shared Clipboard Cross-Talk",
        "title_zh": "单窗多标签 MDI 与全局剪贴板串台冲突：MiniCRM 客户录入 vs. TechWiki SOP 迁移",
        "summary_zh": "两名角色共用单个 Chrome 窗口内的 4 个标签页：角色 A 在前两个标签页录入 4 条 MiniCRM 客户建档记录，角色 B 在后两个标签页迁移 4 篇 TechWiki 运维 SOP。",
        "contention_zh": "单浏览器窗口多标签页频繁切换抢焦，叠加 X11 全局剪贴板复制粘贴串台污染（LAW_6/LAW_1/LAW_3）。",
        "mechanism": "browser_viewport",
        "domain_cat": "finance_enterprise",
        "software_stack": ["Google Chrome (MDI)", "MiniCRM", "TechWiki", "X11 剪贴板"],
        "complexity_zh": "轻中量 · 各 11 项检查",
        "roles": [
            ("actor_a", "MiniCRM 客户建档专员", "通过前两个浏览器页签录入 4 条新客户开户单并导出 crm_records.json。"),
            ("actor_b", "TechWiki 知识库迁移专员", "通过后两个浏览器页签迁移 4 篇遗留 SOP 至新版发布台并导出 wiki_migrated.json。"),
        ],
    },
    "CONC-06": {
        "short_id": "C06",
        "title_en": "Shared Downloads Collision Across BI Export and Summit Presentation",
        "title_zh": "共享下载目录撞名与网页/Impress 双线混战：MetricPulse BI 审计 vs. 峰会宣传册",
        "summary_zh": "BI 分析师从 MetricPulse 批量导出 4 份区域报表并汇总审计包，同时活动设计师在 AssetHub 下载素材并修订已打开的 5 页峰会宣传册 PPT 与 PDF。",
        "contention_zh": "共享 Downloads 目录导出撞名覆盖，叠加浏览器与 Impress 双线焦点切换（LAW_2/LAW_3/LAW_6/LAW_1/LAW_5）。",
        "mechanism": "office_uno",
        "domain_cat": "finance_enterprise",
        "software_stack": ["Google Chrome", "LibreOffice Impress", "共享 Downloads", "pdftoppm"],
        "complexity_zh": "中高复杂 · 各 13 项检查",
        "roles": [
            ("actor_a", "MetricPulse BI 审计分析师", "完成 4 个区域 BI 报表核查、文件归集并输出 bi_audit.json 与 bi_pack。"),
            ("actor_b", "峰会宣传册视觉编辑", "在 Impress 中依据勘误表与素材更新 5 页 Summit_Brochure.pptx 并导出 PDF。"),
        ],
    },
    "CONC-07": {
        "short_id": "C07",
        "title_en": "Shared SQLite Close and Concurrent Seven-Slide Operating Reviews",
        "title_zh": "企业双部门月结端到端闭环（2.5x 重型）：供应商结算审计 vs. 营销活动 ROI 复盘",
        "summary_zh": "采购结算与营销增长双部门长程并发月结：双方共用 Chrome 门户、SQLite 业务库与 LibreOffice Impress，分别输出结算/活动 JSON 及 7 页经营复盘 PPT 与 PDF。",
        "contention_zh": "LAW_1 至 LAW_6 全定律复合触发：共享 SQLite、浏览器多页签、单实例 Impress 与长程桌面焦点交织。",
        "mechanism": "kernel_gis_schedule",
        "domain_cat": "finance_enterprise",
        "software_stack": ["SQLite3", "Google Chrome", "LibreOffice Impress", "pdftoppm"],
        "complexity_zh": "2.5x 重型长程 · A 11 项 / B 22 项检查",
        "roles": [
            ("actor_a", "Q4 供应商结算审计官", "核验质检单与主数据，完成 settlement_audit.json 与 7 页 Q4_Supplier_Review 演示导出。"),
            ("actor_b", "Q4 营销活动复盘分析师", "核对渠道 ROI 与补贴凭证，完成 campaign_summary.json 与 7 页 Promo_Postmortem 导出。"),
        ],
    },
    "CONC-08": {
        "short_id": "C08",
        "title_en": "Shared Annual Workbook Close and Parallel Finance/People Deliverables",
        "title_zh": "年度共享总账多部门联编与封账闭环（2.5x 压轴）：财务收入结账 vs. HR 薪酬结账",
        "summary_zh": "财务与 HR 年度封账压轴任务：双方同时操作已打开的共享 Calc 年度总账 Corp_Annual_2026.xlsx、浏览器审核页与 Impress 双线报告，分别输出总账 PDF、复盘 PPT/PDF 与结账 JSON。",
        "contention_zh": "共享 Calc 年度总账多页签并发写入、单进程 Impress 排版与浏览器凭证核验三重耦合（LAW_6/LAW_2/LAW_3/LAW_1/LAW_5）。",
        "mechanism": "office_uno",
        "domain_cat": "finance_enterprise",
        "software_stack": ["LibreOffice Calc", "LibreOffice Impress", "Google Chrome", "pdftoppm"],
        "complexity_zh": "2.5x 重型压轴 · 各 23 项检查（已离线复评）",
        "roles": [
            ("actor_a", "年度财务收入结账主管", "核对贷项凭证与季度营收流水，更新共享总账并交付 Finance_Close 全套文档。"),
            ("actor_b", "年度 HR 薪酬成本结账主管", "核对津贴批文与季度薪资流水，更新共享总账并交付 HR_Close 全套文档。"),
        ],
    },
}


def _safe_json(path: Path) -> Any:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return None


@lru_cache(maxsize=1)
def _load_conc_dashboard_items() -> dict[str, dict[str, Any]]:
    p = MOURN_ROOT / "dashboard" / "dashboard-data.js"
    if not p.exists():
        return {}
    raw = p.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"window\.CONC_DASHBOARD_CASES\s*=\s*(\[.*\])\s*;?\s*$", raw, re.S)
    if not m:
        return {}
    arr = json.loads(m.group(1))
    return {item["id"]: item for item in arr}


@lru_cache(maxsize=1)
def _load_offline_reeval() -> dict[str, Any]:
    return _safe_json(MOURN_DASH_DATA / "offline-reeval-results.json") or {}


def _extract_task_instruction(case_id: str, side: str) -> str:
    num = case_id.split("-")[1]
    p = MOURN_ROOT / case_id / "integration" / f"task_conc{num}{side.lower()}.py"
    if not p.exists():
        return ""
    try:
        tree = ast.parse(p.read_text(encoding="utf-8", errors="replace"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for t in node.targets:
                    if isinstance(t, ast.Name) and t.id == "instruction":
                        val = ast.literal_eval(node.value)
                        if isinstance(val, str):
                            return val
    except Exception:
        pass
    return ""


def _classify_mourn_channel(tool: str) -> str:
    low = (tool or "").lower()
    if "cli" in low or "bash" in low or "shell" in low:
        return "cli"
    if low in ("screenshot", "get_state", "get_screenshot", "observe"):
        return "gui_obs"
    if low in ("declare_infeasible", "done", "finish"):
        return "other"
    return "gui_act"


def is_mourn_case(case_id: str) -> bool:
    return case_id in MOURN_CATALOG_ZH


def _build_mourn_grade(case_id: str, dash_item: dict[str, Any]) -> dict[str, Any]:
    scores = dash_item.get("scores") or {}
    sa = scores.get("A")
    sb = scores.get("B")
    mean_score = None
    if sa is not None and sb is not None:
        mean_score = round((float(sa) + float(sb)) / 2.0, 4)
    elif sa is not None:
        mean_score = round(float(sa), 4)
    elif sb is not None:
        mean_score = round(float(sb), 4)

    pass_a = bool(sa is not None and float(sa) >= 0.9999)
    pass_b = bool(sb is not None and float(sb) >= 0.9999)
    joint_pass = pass_a and pass_b

    sub_a: list[dict[str, Any]] = []
    sub_b: list[dict[str, Any]] = []
    err_a: list[str] = []
    err_b: list[str] = []

    off = _load_offline_reeval().get(case_id)
    if isinstance(off, dict):
        a_blk = off.get("actor_a") or {}
        b_blk = off.get("actor_b") or {}
        ca = (a_blk.get("checks") or {}).get("actor_a") or []
        cb = (b_blk.get("checks") or {}).get("actor_b") or []
        for idx, ok in enumerate(ca, 1):
            sub_a.append({"key": f"A{idx}", "label_zh": f"Actor A 检查点 A{idx}", "passed": bool(ok), "raw_value": ok})
        for idx, ok in enumerate(cb, 1):
            sub_b.append({"key": f"B{idx}", "label_zh": f"Actor B 检查点 B{idx}", "passed": bool(ok), "raw_value": ok})
        if a_blk.get("flags"):
            a_flags = [f for f in a_blk["flags"] if str(f).startswith("A")]
            if a_flags:
                err_a.append("未通过项：" + ", ".join(a_flags))
        if b_blk.get("flags"):
            b_flags = [f for f in b_blk["flags"] if str(f).startswith("B")]
            if b_flags:
                err_b.append("未通过项：" + ", ".join(b_flags))

    score_note = dash_item.get("scoreNote") or ""
    end_reason = dash_item.get("endReason") or ""
    if score_note and not err_a:
        err_a.append(score_note)
    if end_reason and not err_b:
        err_b.append(end_reason)

    return {
        "score_a": round(float(sa), 4) if sa is not None else None,
        "score_b": round(float(sb), 4) if sb is not None else None,
        "score_joint": None,
        "mean_score": mean_score,
        "pass_a": pass_a,
        "pass_b": pass_b,
        "joint_pass": joint_pass,
        "pass_threshold": 1.0,
        "prompt_hygiene": None,
        "grade_telemetry": {
            "run_id": dash_item.get("runId"),
            "score_note": score_note,
            "end_reason": end_reason,
            "declares": dash_item.get("declares"),
            "actor_statuses": dash_item.get("actorStatuses"),
        },
        "subchecks_a": sub_a,
        "subchecks_b": sub_b,
        "subchecks_joint": [],
        "errors_a": err_a,
        "errors_b": err_b,
        "errors_joint": [],
    }


@lru_cache(maxsize=1)
def get_mourn_overview_cases() -> list[dict[str, Any]]:
    if not MOURN_ROOT.exists():
        return []
    dash_map = _load_conc_dashboard_items()
    out: list[dict[str, Any]] = []

    for cid, meta in MOURN_CATALOG_ZH.items():
        sc = meta["short_id"]
        ditem = dash_map.get(sc, {})
        grade = _build_mourn_grade(cid, ditem)
        steps = ditem.get("steps") or {}
        shots_a = len(_safe_json(MOURN_DASH_DATA / sc / "screenshots-A.json") or [])
        shots_b = len(_safe_json(MOURN_DASH_DATA / sc / "screenshots-B.json") or [])
        ep_name = f"shared_gpt-6-sol_{sc}"
        roles_meta = [{"role": r[0], "name_zh": r[1], "brief_zh": r[2]} for r in meta["roles"]]
        mech_id = meta["mechanism"]
        dom_id = meta["domain_cat"]

        out.append({
            "id": cid,
            "short_id": sc,
            "batch": MOURN_BATCH_KEY,
            "batch_short": "Mourn-Case",
            "batch_label": "Mourn-Case · CONC Batch 1 (8 题)",
            "source_tag": "Mourn-Case",
            "is_mourn_case": True,
            "title_en": meta["title_en"],
            "title_zh": meta["title_zh"],
            "summary_zh": meta["summary_zh"],
            "contention_zh": meta["contention_zh"],
            "complexity_zh": meta["complexity_zh"],
            "domain_en": meta["title_en"],
            "domain_cat": dom_id,
            "domain_label": DOMAIN_META.get(dom_id, {}).get("label", dom_id),
            "mechanism": mech_id,
            "mechanism_label": MECHANISM_META.get(mech_id, {}).get("label", mech_id),
            "mechanism_short": MECHANISM_META.get(mech_id, {}).get("short", mech_id),
            "software_stack": list(meta["software_stack"]),
            "roles": roles_meta,
            "source_file": f"case_work/20261125-conc-batch1/{cid}/SPEC.zh.md",
            "runner_file": "case_work/20261125-conc-batch1/common/run_batch_queue.py",
            "trajectory_dir": f"case_work/20261125-conc-batch1/dashboard/data/{sc}",
            "episode_dirs": [ep_name],
            "sensitivity_cat": "mourn_shared",
            "sensitivity_zh": "Mourn-Case · 共享压测",
            "is_core_15": False,
            "has_judge_fix": cid in ("CONC-04", "CONC-08"),
            "judge_audit_fixes": (
                [{"id": 8, "cases": [cid], "checks": ["offline_reeval"], "title_zh": f"{cid} 离线桥接与归一化复评", "detail_zh": ditem.get("scoreNote", "")}]
                if cid in ("CONC-04", "CONC-08")
                else []
            ),
            "mourn_run": {
                "run_id": ditem.get("runId"),
                "model": "gpt-6-sol",
                "score_a": grade["score_a"],
                "score_b": grade["score_b"],
                "mean_score": grade["mean_score"],
                "joint_pass": grade["joint_pass"],
                "steps_a": steps.get("A", 0),
                "steps_b": steps.get("B", 0),
                "screenshots_total": shots_a + shots_b,
                "score_note": ditem.get("scoreNote", ""),
                "end_reason": ditem.get("endReason", ""),
            },
            "sol": {
                "baseline": {"mean_score": None, "joint_pass": False},
                "shared": {"mean_score": grade["mean_score"], "joint_pass": grade["joint_pass"]},
                "delta": None,
            },
            "astra": {
                "baseline": {"mean_score": None, "joint_pass": False},
                "shared": {"mean_score": None, "joint_pass": False},
                "delta": None,
            },
            "worst_drop": 0.0,
            "model_gap_shared": 0.0,
            "shared_metrics": {},
        })
    return out


def get_mourn_summary() -> dict[str, Any]:
    items = get_mourn_overview_cases()
    scored = [x["mourn_run"]["mean_score"] for x in items if x["mourn_run"]["mean_score"] is not None]
    shots = sum(x["mourn_run"]["screenshots_total"] for x in items)
    steps = sum((x["mourn_run"]["steps_a"] or 0) + (x["mourn_run"]["steps_b"] or 0) for x in items)
    return {
        "count": len(items),
        "scored_count": len(scored),
        "model": "gpt-6-sol (Shared-Only)",
        "mean_score_scored": round(sum(scored) / max(len(scored), 1), 4) if scored else None,
        "joint_pass": f"{sum(1 for x in items if x['mourn_run']['joint_pass'])}/{len(items)}",
        "total_screenshots": shots,
        "total_steps": steps,
    }


@lru_cache(maxsize=16)
def get_mourn_case_detail(case_id: str) -> dict[str, Any] | None:
    case_summary = next((c for c in get_mourn_overview_cases() if c["id"] == case_id), None)
    if not case_summary:
        return None
    sc = case_summary["short_id"]
    ditem = _load_conc_dashboard_items().get(sc, {})
    grade = _build_mourn_grade(case_id, ditem)
    ep_name = case_summary["episode_dirs"][0]
    steps = ditem.get("steps") or {}

    def _count_channels(side: str) -> tuple[int, int, int, float | None]:
        ap = MOURN_DASH_DATA / sc / f"actions-{side}.jsonl"
        if not ap.exists():
            return 0, 0, 0, None
        ga = go = cl = 0
        ts_list = []
        for ln in ap.read_text(encoding="utf-8", errors="replace").splitlines():
            if not ln.strip():
                continue
            try:
                obj = json.loads(ln)
            except Exception:
                continue
            if obj.get("t") is not None:
                ts_list.append(float(obj["t"]))
            ch = _classify_mourn_channel(str(obj.get("tool") or ""))
            if ch == "gui_act":
                ga += 1
            elif ch == "gui_obs":
                go += 1
            elif ch == "cli":
                cl += 1
        wall = round(max(ts_list) - min(ts_list), 2) if len(ts_list) >= 2 else None
        return ga, go, cl, wall

    ga_a, go_a, cl_a, wall_a = _count_channels("A")
    ga_b, go_b, cl_b, wall_b = _count_channels("B")
    wall_all = max([w for w in (wall_a, wall_b) if w is not None], default=None)
    meta_roles = MOURN_CATALOG_ZH[case_id]["roles"]

    actors = [
        {
            "role": "actor_a",
            "name_zh": meta_roles[0][1],
            "brief_zh": meta_roles[0][2],
            "status": ((ditem.get("actorStatuses") or {}).get("A") or "done"),
            "wall_seconds": wall_a,
            "permission_audit_ok": True,
            "gui_driver": "codex_desktop_mcp",
            "gui_action_calls": ga_a,
            "gui_observation_calls": go_a,
            "cli_calls": cl_a,
            "steps_count": steps.get("A", 0),
            "input_tokens": None,
            "output_tokens": None,
            "has_actions": True,
            "has_codex_events": True,
        },
        {
            "role": "actor_b",
            "name_zh": meta_roles[1][1],
            "brief_zh": meta_roles[1][2],
            "status": ((ditem.get("actorStatuses") or {}).get("B") or "done"),
            "wall_seconds": wall_b,
            "permission_audit_ok": True,
            "gui_driver": "codex_desktop_mcp",
            "gui_action_calls": ga_b,
            "gui_observation_calls": go_b,
            "cli_calls": cl_b,
            "steps_count": steps.get("B", 0),
            "input_tokens": None,
            "output_tokens": None,
            "has_actions": True,
            "has_codex_events": True,
        },
    ]

    episode = {
        "ep_name": ep_name,
        "mode": "shared",
        "mode_zh": "共享桌面并发 (Shared · Mourn-Case)",
        "model": "gpt-6-sol",
        "model_zh": "GPT-6-Sol (Mourn-Case)",
        "gui_driver": "codex_desktop_mcp",
        "wall_seconds": wall_all,
        "score_a": grade["score_a"],
        "score_b": grade["score_b"],
        "mean_score": grade["mean_score"],
        "pass_a": grade["pass_a"],
        "pass_b": grade["pass_b"],
        "joint_pass": grade["joint_pass"],
        "gui_action_calls": ga_a + ga_b,
        "gui_observation_calls": go_a + go_b,
        "cli_calls": cl_a + cl_b,
        "input_tokens_total": None,
        "output_tokens_total": None,
        "has_shared_timeline": True,
        "contention_telemetry": None,
        "race_awareness": None,
        "actors": actors,
        "grade": grade,
    }
    return {"case": case_summary, "episodes": [episode]}


@lru_cache(maxsize=16)
def get_mourn_context(case_id: str, ep_name: str) -> dict[str, Any] | None:
    detail = get_mourn_case_detail(case_id)
    if not detail:
        return None
    spec_path = MOURN_ROOT / case_id / "SPEC.zh.md"
    spec_md = spec_path.read_text(encoding="utf-8", errors="replace") if spec_path.exists() else ""
    design_path = MOURN_ROOT / case_id / "case_design.yaml"
    design_yaml = design_path.read_text(encoding="utf-8", errors="replace") if design_path.exists() else ""
    prefix = (
        "Codex CLI Harness (Ubuntu 22.04 GNOME X11 1920x1080 Guest, model: gpt-6-sol, shared concurrent A+B):\n"
        "- MCP servers: `desktop` (9 GUI actions/screenshots) + `guest_cli` (read-only allowlisted file inspection).\n"
        "- Step limit: uncapped (`--max-steps 0`), wall timeout: 7200s per role.\n"
    )

    roles_ctx = []
    for side, actor in (("a", detail["episodes"][0]["actors"][0]), ("b", detail["episodes"][0]["actors"][1])):
        instr = _extract_task_instruction(case_id, side)
        roles_ctx.append({
            "role": actor["role"],
            "name_zh": actor["name_zh"],
            "brief_zh": actor["brief_zh"],
            "ticket_source_episode": f"task_conc{case_id.split('-')[1]}{side}.py",
            "ticket_char_count": len(instr),
            "prompt_char_count": len(prefix) + len(instr),
            "permission_audit": None,
            "system_prefix": prefix.strip(),
            "ticket_markdown": instr,
            "full_prompt": f"{prefix}\n{instr}\n",
            "runner_note_zh": "Mourn-Case (CONC Batch 1) 正式 Codex CLI Harness（desktop MCP + 只读 guest_cli MCP + 单帧图像中继）",
            "gui_driver": "codex_desktop_mcp",
            "session_id": f"{case_id}_{side.upper()}",
            "mcp_servers": ["desktop", "guest_cli"],
        })

    return {
        "case_id": case_id,
        "ep_name": ep_name,
        "mode": "shared",
        "mode_zh": "共享桌面并发 (Shared · Mourn-Case)",
        "model": "gpt-6-sol",
        "model_zh": "GPT-6-Sol (Mourn-Case)",
        "spec_zh_markdown": spec_md,
        "case_design_yaml": design_yaml,
        "service_state": None,
        "roles": roles_ctx,
    }


@lru_cache(maxsize=16)
def get_mourn_timeline(case_id: str, ep_name: str) -> dict[str, Any] | None:
    detail = get_mourn_case_detail(case_id)
    if not detail:
        return None
    sc = detail["case"]["short_id"]
    actors = detail["episodes"][0]["actors"]
    role_zh = {a["role"]: a["name_zh"] for a in actors}
    raw_rows: list[dict[str, Any]] = []
    for side, role_key in (("A", "actor_a"), ("B", "actor_b")):
        ap = MOURN_DASH_DATA / sc / f"actions-{side}.jsonl"
        if not ap.exists():
            continue
        for ln in ap.read_text(encoding="utf-8", errors="replace").splitlines():
            if not ln.strip():
                continue
            try:
                obj = json.loads(ln)
            except Exception:
                continue
            obj["_role"] = role_key
            raw_rows.append(obj)
    raw_rows.sort(key=lambda x: float(x.get("t") or 0.0))
    t0 = float(raw_rows[0]["t"]) if raw_rows and raw_rows[0].get("t") is not None else 0.0

    events_out = []
    prev_role = None
    prev_win = None
    switches = flips = 0
    max_rel = 0.0
    for idx, ev in enumerate(raw_rows, 1):
        role = ev["_role"]
        tool = str(ev.get("tool") or "")
        rel_s = round(max(0.0, float(ev.get("t") or t0) - t0), 2)
        dur_s = round(float(ev.get("tool_elapsed_s") or 0.0), 3)
        max_rel = max(max_rel, rel_s + dur_s)
        win = ev.get("window_before") or ""
        is_sw = prev_role is not None and role != prev_role
        if is_sw:
            switches += 1
        is_fl = bool(prev_win and win and prev_win != win)
        if is_fl:
            flips += 1
        args = ev.get("args") or {}
        preview = str(ev.get("code") or json.dumps(args, ensure_ascii=False))[:180]
        events_out.append({
            "idx": idx,
            "role": role,
            "role_zh": role_zh.get(role, role),
            "rel_s": rel_s,
            "duration_s": dur_s,
            "tool": tool,
            "tool_zh": translate_tool_name(tool),
            "channel": _classify_mourn_channel(tool),
            "win_before": win,
            "win_after": win,
            "is_role_switch": is_sw,
            "is_focus_flip": is_fl,
            "clipboard_changed": False,
            "pointer_moved": tool in ("click", "drag", "move", "scroll"),
            "args_preview": preview,
            "args": {"args": args, "code": ev.get("code"), "executed": ev.get("executed")},
        })
        prev_role = role
        if win:
            prev_win = win

    return {
        "case_id": case_id,
        "ep_name": ep_name,
        "source": f"dashboard/data/{sc}/actions-A+B.jsonl",
        "roles": [{"role": a["role"], "name_zh": a["name_zh"]} for a in actors],
        "total_events": len(events_out),
        "duration_span_s": round(max_rel, 2),
        "computed_stats": {"role_switches": switches, "focus_flips": flips, "clipboard_changes": 0, "pointer_moves": 0},
        "telemetry": None,
        "race_awareness": None,
        "events": events_out,
    }


@lru_cache(maxsize=32)
def get_mourn_trajectory(case_id: str, ep_name: str, role: str) -> dict[str, Any] | None:
    detail = get_mourn_case_detail(case_id)
    if not detail:
        return None
    actor = next((a for a in detail["episodes"][0]["actors"] if a["role"] == role), None)
    if not actor:
        return None
    sc = detail["case"]["short_id"]
    side = "A" if role == "actor_a" else "B"

    shots_list = _safe_json(MOURN_DASH_DATA / sc / f"screenshots-{side}.json") or []
    shot_by_n: dict[int, str] = {}
    for s in shots_list:
        m = re.match(r"(\d+)\.png$", str(s.get("name") or ""))
        if m and s.get("path"):
            rel = str(s["path"]).removeprefix("assets/")
            shot_by_n[int(m.group(1))] = f"/api/mourn-assets/{rel}"

    ap = MOURN_DASH_DATA / sc / f"actions-{side}.jsonl"
    raw_actions = []
    if ap.exists():
        for ln in ap.read_text(encoding="utf-8", errors="replace").splitlines():
            if ln.strip():
                try:
                    raw_actions.append(json.loads(ln))
                except Exception:
                    pass

    t0 = float(raw_actions[0]["t"]) if raw_actions and raw_actions[0].get("t") is not None else 0.0
    steps = []
    counts = {"reasoning": 0, "agent_message": 0, "cli": 0, "gui_obs": 0, "gui_act": 0, "other": 0}

    for idx, act in enumerate(raw_actions, 1):
        n = int(act.get("n") or idx)
        tool = str(act.get("tool") or "")
        ch = _classify_mourn_channel(tool)
        counts[ch] = counts.get(ch, 0) + 1
        rel_s = round(max(0.0, float(act.get("t") or t0) - t0), 2)
        dur_s = round(float(act.get("tool_elapsed_s") or 0.0), 3)
        kind_zh = {"cli": "只读终端 (guest_cli)", "gui_obs": "桌面截屏/观察", "gui_act": "桌面 GUI 动作", "other": "状态/不可行声明"}.get(ch, ch)
        res_parts = []
        if act.get("code"):
            res_parts.append(f"执行代码: {act['code']}")
        if act.get("result_summary"):
            res_parts.append(str(act["result_summary"]))
        elif act.get("output"):
            res_parts.append(str(act["output"]))
        steps.append({
            "step_no": len(steps) + 1,
            "item_id": f"{side}_{n}",
            "kind": ch,
            "kind_zh": kind_zh,
            "tool": tool,
            "tool_zh": translate_tool_name(tool),
            "title": f"{translate_tool_name(tool)} · {tool} (Action #{n})",
            "rel_s": rel_s,
            "duration_s": dur_s,
            "win_before": act.get("window_before") or "",
            "win_after": act.get("window_before") or "",
            "arguments": act.get("args"),
            "result_text": "\n".join(res_parts),
            "screenshot_url": shot_by_n.get(n),
            "base64_omitted": [],
            "status": "completed" if act.get("executed", True) or ch == "gui_obs" else "recorded",
        })

    msgs = _safe_json(MOURN_DASH_DATA / sc / f"messages-{side}.json") or []
    for m_item in msgs:
        txt = str(m_item.get("text") or "").strip()
        if not txt:
            continue
        counts["agent_message"] += 1
        steps.append({
            "step_no": len(steps) + 1,
            "item_id": f"{side}_msg_{m_item.get('ordinal', len(steps))}",
            "kind": "agent_message",
            "kind_zh": "智能体文本消息",
            "title": f"智能体回复 #{m_item.get('ordinal', '')}",
            "text": txt,
            "status": "completed",
        })

    return {
        "case_id": case_id,
        "ep_name": ep_name,
        "role": role,
        "name_zh": actor["name_zh"],
        "brief_zh": actor["brief_zh"],
        "actor_meta": actor,
        "usage": {"turns": len(raw_actions), "input_tokens": None, "cached_input_tokens": None, "output_tokens": None, "reasoning_output_tokens": None},
        "counts": counts,
        "total_steps": len(steps),
        "actions_count": len(raw_actions),
        "screenshots_count": len(shot_by_n),
        "steps": steps,
    }
