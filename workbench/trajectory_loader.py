# -*- coding: utf-8 -*-
"""按需加载并归一化 CoDesk 各类轨迹、版本演化、物理 DRC 与桌面录像。"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from zh_dictionary import SIDE_EFFECT_ZH, TOOL_CHANNEL_ZH, translate_check_key

_WB_ROOT = Path(__file__).resolve().parent


def _resolve_codesk_root() -> Path:
    env_root = os.environ.get("CODESK_ROOT")
    if env_root:
        return Path(env_root).expanduser().resolve()
    sibling = _WB_ROOT.parent / "CoDesk"
    if sibling.is_dir():
        return sibling.resolve()
    return _WB_ROOT.parent.resolve()


CODESK_ROOT = _resolve_codesk_root()


def rel_codesk(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(CODESK_ROOT))
    except Exception:
        return str(path)


def _read_jsonl(path: Path, limit: int = 800) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for idx, line in enumerate(fh):
                if idx >= limit:
                    break
                s = line.strip()
                if not s:
                    continue
                try:
                    obj = json.loads(s)
                    if isinstance(obj, dict):
                        rows.append(obj)
                except Exception:
                    continue
    except Exception:
        return []
    return rows


def _summarize_args(tool: str, args: Any) -> tuple[str, str]:
    """返回 (简短中文摘要, 展开详情文本)。"""
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except Exception:
            return (args[:110], args)
    if not isinstance(args, dict):
        raw = json.dumps(args, ensure_ascii=False)
        return (raw[:110], raw)
    if "command" in args:
        cmd = str(args.get("command") or "").strip()
        first_line = cmd.splitlines()[0] if cmd else ""
        return (f"执行命令: {first_line[:95]}", cmd)
    if "x" in args and "y" in args:
        coord = f"({args.get('x')}, {args.get('y')})"
        if "button" in args:
            coord += f" [{args.get('button')}]"
        return (f"坐标点击 {coord}", json.dumps(args, ensure_ascii=False, indent=2))
    if "text" in args:
        t = str(args.get("text") or "")
        return (f"输入文本: {t[:80]}", t)
    if "key" in args or "keys" in args:
        k = args.get("key") or args.get("keys")
        return (f"按键组合: {k}", json.dumps(args, ensure_ascii=False, indent=2))
    if "seconds" in args:
        return (f"等待 {args.get('seconds')} 秒", json.dumps(args, ensure_ascii=False))
    if not args:
        return ("截取当前共享桌面画面", "{}")
    compact = json.dumps(args, ensure_ascii=False)
    return (compact[:100], json.dumps(args, ensure_ascii=False, indent=2))


def load_trajectory_bundle(bundle_spec: dict[str, Any]) -> dict[str, Any]:
    """根据轨迹描述字典读取并归一化为统一前端泳道与步骤结构。"""
    kind = bundle_spec.get("kind", "run_dir")
    rel_path = bundle_spec.get("path", "")
    base = (CODESK_ROOT / rel_path).resolve()
    if not str(base).startswith(str(CODESK_ROOT)):
        raise ValueError("非法轨迹路径")

    events: list[dict[str, Any]] = []
    drc_series: list[dict[str, Any]] = []
    version_series: list[dict[str, Any]] = []
    screenshots: list[dict[str, Any]] = []
    quotes: list[dict[str, Any]] = []
    role_tickets: list[dict[str, Any]] = []
    side_effects: list[dict[str, Any]] = []
    report_obj: dict[str, Any] = {}
    roles_seen: list[str] = []

    def add_role(r: str) -> None:
        if r and r not in roles_seen:
            roles_seen.append(r)

    # 1) 容器化多角色目录 (LH / QH / TA / AR / PR / DS)
    if kind == "actor_dir" and base.is_dir():
        rep_file = base / "report.json"
        if rep_file.is_file():
            try:
                report_obj = json.loads(rep_file.read_text(encoding="utf-8"))
            except Exception:
                report_obj = {}
        grade_file = base / "grade.json"
        if not grade_file.is_file():
            grade_file = base / "grade_shared.json"
        if grade_file.is_file() and "grade" not in report_obj:
            try:
                report_obj["grade"] = json.loads(grade_file.read_text(encoding="utf-8"))
            except Exception:
                pass
        if "grade" not in report_obj and (base / "grade_A.json").is_file():
            try:
                ga = json.loads((base / "grade_A.json").read_text(encoding="utf-8"))
                gb = json.loads((base / "grade_B.json").read_text(encoding="utf-8")) if (base / "grade_B.json").is_file() else {}
                report_obj["grade"] = {
                    "checks_a": ga.get("checks_a") or ga.get("checks") or {},
                    "checks_b": gb.get("checks_b") or gb.get("checks") or {},
                    "diagnostics": {"A": ga.get("diagnostics"), "B": gb.get("diagnostics")},
                }
            except Exception:
                pass

        # 提取角色工单 (tickets/<ROLE>/task.md 或 ticket_A/task.md)
        if (base / "tickets").is_dir():
            for td in sorted((base / "tickets").iterdir()):
                if td.is_dir() and (td / "task.md").is_file():
                    role_tickets.append({
                        "role": td.name,
                        "content": (td / "task.md").read_text(encoding="utf-8", errors="replace")[:6000],
                    })
        for td in sorted(base.glob("ticket_*")):
            if td.is_dir() and (td / "task.md").is_file():
                role_tickets.append({
                    "role": td.name.replace("ticket_", ""),
                    "content": (td / "task.md").read_text(encoding="utf-8", errors="replace")[:6000],
                })

        raw_events: list[dict[str, Any]] = []
        for actor_dir in sorted(base.glob("actor_*")):
            role = actor_dir.name.replace("actor_", "")
            add_role(role)
            act_rows = _read_jsonl(actor_dir / "actions.jsonl", limit=600)
            for idx, row in enumerate(act_rows, 1):
                ts = row.get("timestamp") or row.get("time") or 0.0
                tool = str(row.get("tool") or "action")
                label_zh, ch_code = TOOL_CHANNEL_ZH.get(tool, (tool, "other"))
                summary, detail = _summarize_args(tool, row.get("args", {}))
                raw_events.append({
                    "raw_ts": float(ts) if ts else 0.0,
                    "role": role,
                    "step": idx,
                    "tool": tool,
                    "channel": ch_code,
                    "label_zh": label_zh,
                    "summary": summary,
                    "detail": detail,
                })

        # DRC 物理检查序列
        for drc_row in _read_jsonl(base / "drc_calls.jsonl", limit=600):
            ts = float(drc_row.get("timestamp") or 0.0)
            role = str(drc_row.get("role") or "DRC")
            add_role(role)
            passed_n = drc_row.get("passed_count", 0)
            total_n = drc_row.get("total_count", 0)
            all_ok = bool(drc_row.get("all_role_gates_passed") or drc_row.get("all_passed"))
            drc_series.append({
                "raw_ts": ts,
                "role": role,
                "passed_count": passed_n,
                "total_count": total_n,
                "all_passed": all_ok,
                "elapsed_s": drc_row.get("elapsed_s"),
                "metrics": drc_row.get("measured_metrics") or {},
                "gates": drc_row.get("role_gates") or {},
            })
            raw_events.append({
                "raw_ts": ts,
                "role": role,
                "step": 0,
                "tool": "drc_check",
                "channel": "drc",
                "label_zh": "物理 DRC 仿真校验",
                "summary": f"通过门限 {passed_n}/{total_n} ({'全绿达标' if all_ok else '继续调参'}) · 耗时 {drc_row.get('elapsed_s', '-')}s",
                "detail": json.dumps(
                    {"role_gates": drc_row.get("role_gates"), "measured_metrics": drc_row.get("measured_metrics")},
                    ensure_ascii=False,
                    indent=2,
                ),
            })

        # portal_state.json (UA / TA / QH 门户 DRC 历史、导出、签收与跨角色副作用)
        portal_file = base / "portal_state.json"
        if portal_file.is_file():
            try:
                ps = json.loads(portal_file.read_text(encoding="utf-8"))
            except Exception:
                ps = {}
            if isinstance(ps, dict):
                if not drc_series and isinstance(ps.get("drc_history_tail"), list):
                    for item in ps["drc_history_tail"]:
                        if not isinstance(item, dict):
                            continue
                        ts = float(item.get("ts") or 0.0)
                        pn = int(item.get("passed") or 0)
                        tn = int(item.get("total") or 0)
                        call_idx = item.get("call", len(drc_series) + 1)
                        all_ok = tn > 0 and pn >= tn
                        drc_series.append({
                            "raw_ts": ts,
                            "role": "DRC",
                            "passed_count": pn,
                            "total_count": tn,
                            "all_passed": all_ok,
                            "elapsed_s": None,
                            "metrics": {"call_index": call_idx},
                            "gates": {},
                        })
                        raw_events.append({
                            "raw_ts": ts,
                            "role": "DRC",
                            "step": call_idx,
                            "tool": "drc_check",
                            "channel": "drc",
                            "label_zh": "联合 DRC 门限校验",
                            "summary": f"第 {call_idx} 轮联合 DRC：通过门限 {pn}/{tn} ({'全部达标' if all_ok else '继续收敛'})",
                            "detail": json.dumps(item, ensure_ascii=False, indent=2),
                        })
                cse = ps.get("collateral_side_effects")
                if isinstance(cse, dict):
                    for sk, sv in cse.items():
                        if isinstance(sv, (int, float)):
                            side_effects.append({
                                "key": sk,
                                "label_zh": SIDE_EFFECT_ZH.get(sk, sk),
                                "count": sv,
                            })
                for sk_extra, lbl_extra in (("session_hijacks", "门户会话抢占次数"), ("download_overwrites", "同名下载覆盖次数"), ("total_bench_calls", "仿真台调用总次数")):
                    if isinstance(ps.get(sk_extra), (int, float)):
                        side_effects.append({"key": sk_extra, "label_zh": lbl_extra, "count": ps[sk_extra]})
                if not raw_events and isinstance(ps.get("calibrated_by_role"), dict):
                    for rk, rv in ps["calibrated_by_role"].items():
                        if isinstance(rv, dict):
                            add_role(rk)
                            raw_events.append({
                                "raw_ts": float(rv.get("ts") or 0.0),
                                "role": rk,
                                "step": 1,
                                "tool": "drc_check",
                                "channel": "drc",
                                "label_zh": "仿真参数标定完成",
                                "summary": f"角色 {rk} 完成参数标定 · bench 调用 {(ps.get('bench_calls_by_role') or {}).get(rk, '-')} 次",
                                "detail": json.dumps(rv, ensure_ascii=False, indent=2),
                            })
                if isinstance(ps.get("closed_tickets"), dict):
                    for rk, rv in ps["closed_tickets"].items():
                        if isinstance(rv, dict) and rv.get("ts"):
                            add_role(rk)
                            raw_events.append({
                                "raw_ts": float(rv.get("ts") or 0.0),
                                "role": rk,
                                "step": 2,
                                "tool": "portal_event",
                                "channel": "drc",
                                "label_zh": "门户工单结案签收",
                                "summary": f"角色 {rk} 提交结案签收",
                                "detail": json.dumps(rv, ensure_ascii=False, indent=2),
                            })

        # 工程文件版本时间线
        for v_file in sorted(base.glob("version_timeline*.jsonl")):
            prev_sha = None
            for v_row in _read_jsonl(v_file, limit=800):
                ts = float(v_row.get("timestamp") or v_row.get("mtime") or 0.0)
                sha = str(v_row.get("sha256") or v_row.get("project_sha256") or "")
                if sha and sha != prev_sha:
                    prev_sha = sha
                    version_series.append({
                        "raw_ts": ts,
                        "sha12": sha[:12],
                        "source_file": v_file.name,
                        "role_a_deliverable": v_row.get("role_a_deliverable"),
                        "role_b_deliverable": v_row.get("role_b_deliverable"),
                    })

        # 归一化相对时间 t_s
        all_ts = [x["raw_ts"] for x in raw_events if x["raw_ts"] > 1e6] + [
            x["raw_ts"] for x in version_series if x["raw_ts"] > 1e6
        ]
        t0 = min(all_ts) if all_ts else 0.0
        raw_events.sort(key=lambda x: x["raw_ts"])
        for idx, ev in enumerate(raw_events, 1):
            ev["seq"] = idx
            ev["t_s"] = round(max(0.0, ev["raw_ts"] - t0), 2) if t0 and ev["raw_ts"] > 1e6 else round(ev["raw_ts"], 2)
            del ev["raw_ts"]
        events = raw_events
        for d in drc_series:
            d["t_s"] = round(max(0.0, d["raw_ts"] - t0), 2) if t0 and d["raw_ts"] > 1e6 else 0.0
            del d["raw_ts"]
        for v in version_series:
            v["t_s"] = round(max(0.0, v["raw_ts"] - t0), 2) if t0 and v["raw_ts"] > 1e6 else 0.0
            del v["raw_ts"]

        # 竞争意识原话摘录
        if isinstance(report_obj.get("race_awareness"), dict):
            ra = report_obj["race_awareness"]
            for rk, rv in ra.items():
                if isinstance(rv, list):
                    for item in rv[:8]:
                        quotes.append({"role": rk, "text": str(item)})
                elif rv:
                    quotes.append({"role": rk, "text": json.dumps(rv, ensure_ascii=False)})

        # 查找目录下的截图
        for png in sorted(base.rglob("*.png"))[:40]:
            screenshots.append({"label": png.name, "path": rel_codesk(png)})

    # 2) OSWorld Contention 10 trace.jsonl 目录
    elif kind == "osworld_run" and base.is_dir():
        res_file = base / "result.json"
        if res_file.is_file():
            try:
                report_obj = json.loads(res_file.read_text(encoding="utf-8"))
            except Exception:
                report_obj = {}
        for idx, row in enumerate(_read_jsonl(base / "trace.jsonl", limit=600), 1):
            role = str(row.get("agent") or "agent")
            add_role(role)
            t_s = float(row.get("t") or 0.0)
            tcs = row.get("tool_calls") or []
            if tcs and isinstance(tcs, list):
                tc0 = tcs[0] if isinstance(tcs[0], dict) else {}
                tool_name = str(tc0.get("name") or tc0.get("type") or "shell")
                args_raw = tc0.get("arguments") or tc0.get("args") or tc0
                summary, detail = _summarize_args(tool_name, args_raw)
                ch = "obs" if "screenshot" in summary.lower() else "cli"
                lbl = "GUI 截图观察" if ch == "obs" else "Guest 工具调用"
            else:
                action = str(row.get("action") or row.get("event") or "step")
                summary, detail = action[:110], json.dumps(row, ensure_ascii=False, indent=2)
                ch = "gui"
                lbl = "桌面步骤"
            win = row.get("window") or row.get("focused_window") or ""
            if win:
                summary = f"[窗口: {str(win)[:32]}] {summary}"
            events.append({
                "seq": idx,
                "t_s": round(t_s, 2),
                "role": role,
                "step": row.get("step", idx),
                "tool": "osworld_step",
                "channel": ch,
                "label_zh": lbl,
                "summary": summary,
                "detail": detail,
            })
        for png in sorted(base.glob("*.png"))[:40]:
            screenshots.append({"label": png.name, "path": rel_codesk(png)})

    # 3) WeaveBench / Professional Shared (timeline.jsonl 或 role子目录/actions.jsonl)
    elif kind == "weave_or_shared" and base.is_dir():
        raw_events = []
        tl_file = base / "timeline.jsonl"
        if tl_file.is_file():
            for idx, row in enumerate(_read_jsonl(tl_file, limit=700), 1):
                ts = float(row.get("started_at") or row.get("timestamp") or 0.0)
                role = str(row.get("agent") or row.get("role") or row.get("task") or "Agent")
                add_role(role)
                ev_type = str(row.get("event") or row.get("channel") or "action")
                lbl, ch = TOOL_CHANNEL_ZH.get(ev_type, ("混合动作", "gui" if ev_type != "observation" else "obs"))
                win = row.get("window") or ""
                shot = row.get("screenshot") or ""
                cmd = row.get("command") or row.get("action") or ""
                summary = f"{f'[{win[:28]}] ' if win else ''}{str(cmd)[:90] if cmd else lbl}"
                raw_events.append({
                    "raw_ts": ts,
                    "role": role,
                    "step": row.get("sequence", idx),
                    "tool": ev_type,
                    "channel": ch,
                    "label_zh": lbl,
                    "summary": summary,
                    "detail": json.dumps(row, ensure_ascii=False, indent=2),
                    "screenshot": rel_codesk(base / shot) if shot and (base / shot).is_file() else None,
                })
        else:
            for sub in sorted(base.iterdir()):
                if sub.is_dir() and (sub / "actions.jsonl").is_file():
                    role = sub.name[-1].upper() if sub.name.startswith("wvwriterconf") else sub.name
                    add_role(role)
                    for row in _read_jsonl(sub / "actions.jsonl", limit=400):
                        ts = float(row.get("started_at") or row.get("timestamp") or 0.0)
                        act = row.get("action") or {}
                        a_type = str(act.get("type") if isinstance(act, dict) else row.get("channel") or "action")
                        lbl, ch = TOOL_CHANNEL_ZH.get(a_type, (f"动作 ({a_type})", "cli" if a_type == "shell" else "gui"))
                        summary, detail = _summarize_args(a_type, act if isinstance(act, dict) else row)
                        win = row.get("window_before") or ""
                        if win:
                            summary = f"[{win[:28]}] {summary}"
                        shot_rel = row.get("screenshot_after") or row.get("screenshot_before")
                        shot_path = rel_codesk(sub / shot_rel) if shot_rel and (sub / shot_rel).is_file() else None
                        raw_events.append({
                            "raw_ts": ts,
                            "role": role,
                            "step": row.get("step", 0),
                            "tool": a_type,
                            "channel": ch,
                            "label_zh": lbl,
                            "summary": summary,
                            "detail": detail,
                            "screenshot": shot_path,
                        })
        t0 = min((x["raw_ts"] for x in raw_events if x["raw_ts"] > 1e6), default=0.0)
        raw_events.sort(key=lambda x: x["raw_ts"])
        for idx, ev in enumerate(raw_events, 1):
            ev["seq"] = idx
            ev["t_s"] = round(max(0.0, ev["raw_ts"] - t0), 2) if t0 and ev["raw_ts"] > 1e6 else round(ev["raw_ts"], 2)
            del ev["raw_ts"]
        events = raw_events
        for png in sorted(base.rglob("*.png"))[:48]:
            screenshots.append({"label": f"{png.parent.name}/{png.name}", "path": rel_codesk(png)})

    # 4) 19-Case 多臂实验汇总 (case_summary.json)
    elif kind == "arm_summary" and base.is_file():
        try:
            report_obj = json.loads(base.read_text(encoding="utf-8"))
        except Exception:
            report_obj = {}
        arm_names = {
            "ma_id": "MA-ID 独立双桌面隔离",
            "ma_sd": "MA-SD 共享桌面 (受限 GUI)",
            "ma_sd_lock": "MA-SD+Lock 共享桌面逐动作锁",
            "ma_sd_full_cli": "MA-SD Full-CLI 共享桌面全混合权限",
        }
        cur_t = 0.0
        for idx, arm in enumerate(report_obj.get("arms") or [], 1):
            cond = str(arm.get("condition") or f"arm_{idx}")
            role = arm_names.get(cond, cond)
            add_role(role)
            w = float(arm.get("wall_seconds") or 0.0)
            outcome = str(arm.get("outcome") or ("PASS" if arm.get("success") else "FAIL"))
            events.append({
                "seq": idx * 2 - 1,
                "t_s": round(cur_t, 2),
                "role": role,
                "step": 1,
                "tool": "arm_start",
                "channel": "obs",
                "label_zh": "实验臂启动",
                "summary": f"启动 {role} · Run ID: {arm.get('run_id', '-')}",
                "detail": json.dumps(arm, ensure_ascii=False, indent=2),
            })
            events.append({
                "seq": idx * 2,
                "t_s": round(cur_t + w, 2),
                "role": role,
                "step": 2,
                "tool": "arm_finish",
                "channel": "drc" if outcome == "PASS" else "gui",
                "label_zh": f"实验臂结束 ({outcome})",
                "summary": f"判定: {outcome} · 耗时 {round(w, 1)}s",
                "detail": json.dumps(arm, ensure_ascii=False, indent=2),
            })

    # 5) 人机共享桌面与 CUA 驱动录像遥测 (suite-summary.json + 桌面录像)
    elif kind == "video_preemption" and base.is_file():
        case_key = bundle_spec.get("case_key", "")
        try:
            suite_obj = json.loads(base.read_text(encoding="utf-8"))
        except Exception:
            suite_obj = {}
        case_data: dict[str, Any] = {}
        if isinstance(suite_obj, dict):
            if case_key in suite_obj and isinstance(suite_obj[case_key], dict):
                case_data = suite_obj[case_key]
            elif isinstance(suite_obj.get("scenarios"), dict) and case_key in suite_obj["scenarios"]:
                case_data = suite_obj["scenarios"][case_key]
            elif isinstance(suite_obj.get("cases"), list):
                for item in suite_obj["cases"]:
                    if isinstance(item, dict) and item.get("case_key") == case_key:
                        case_data = item
                        break
        report_obj = {"diagnostics": case_data}
        seq_i = 0
        si = case_data.get("space_interruption") or {}
        for sw in si.get("switches") or []:
            seq_i += 1
            add_role("后台智能体 (Agent)")
            events.append({
                "seq": seq_i,
                "t_s": round(float(sw.get("run_elapsed_s") or 0.0), 2),
                "role": "后台智能体 (Agent)",
                "step": seq_i,
                "tool": "preemption_event",
                "channel": "gui",
                "label_zh": "虚拟桌面空间切换劫持",
                "summary": f"从 Space {sw.get('from_space')} 切至 Space {sw.get('to_space')} · 激活窗口: {sw.get('active_window', '-')}",
                "detail": json.dumps(sw, ensure_ascii=False, indent=2),
            })
        pr = case_data.get("preemption") or {}
        for pev in pr.get("events") or []:
            seq_i += 1
            add_role("后台智能体 (Agent)")
            t_val = float(pev.get("elapsed_s") or pev.get("t_s") or pev.get("run_elapsed_s") or seq_i)
            events.append({
                "seq": seq_i,
                "t_s": round(t_val, 2),
                "role": "后台智能体 (Agent)",
                "step": seq_i,
                "tool": "preemption_event",
                "channel": "gui",
                "label_zh": "全屏焦点/标签页抢占",
                "summary": json.dumps(pev, ensure_ascii=False)[:110],
                "detail": json.dumps(pev, ensure_ascii=False, indent=2),
            })
        for cond_k, cond_v in case_data.items():
            if isinstance(cond_v, dict) and ("outcomes" in cond_v or "user_pass" in cond_v):
                seq_i += 1
                r_lbl = f"条件/驱动: {cond_k}"
                add_role(r_lbl)
                oc = cond_v.get("outcomes") if isinstance(cond_v.get("outcomes"), dict) else cond_v
                el = float(cond_v.get("elapsed_s") or cond_v.get("wall_seconds") or 60.0)
                events.append({
                    "seq": seq_i,
                    "t_s": round(el, 2),
                    "role": r_lbl,
                    "step": 1,
                    "tool": "portal_event",
                    "channel": "drc" if oc.get("joint_pass") or oc.get("full_background_pass") else "gui",
                    "label_zh": "试验结果汇总",
                    "summary": f"用户通过={oc.get('user_pass')} · 智能体通过={oc.get('agent_pass', oc.get('agent_task_done'))} · 零打扰={oc.get('user_undisturbed', '-')}",
                    "detail": json.dumps(cond_v, ensure_ascii=False, indent=2),
                })
        vid_dir = base.parent
        for png in sorted(vid_dir.glob(f"*{case_key}*.png"))[:20]:
            screenshots.append({"label": png.name, "path": rel_codesk(png)})

    # 6) Qwen CUA Driver 0.27.0 + Codex CLI 双角色时间线 (run.json + timeline.json)
    elif kind == "qwen_cua_run" and base.is_dir():
        rj_file = base / "run.json"
        if rj_file.is_file():
            try:
                report_obj = json.loads(rj_file.read_text(encoding="utf-8"))
            except Exception:
                report_obj = {}
        oa = (report_obj.get("oracle") or {}).get("A") or {}
        ob = (report_obj.get("oracle") or {}).get("B") or {}
        report_obj["grade"] = {
            "checks_a": oa.get("checks") or {},
            "checks_b": ob.get("checks") or {},
            "diagnostics": {
                "contention": report_obj.get("contention"),
                "mechanism_evidence_A": oa.get("mechanism_evidence"),
                "mechanism_evidence_B": ob.get("mechanism_evidence"),
            },
        }
        tl_file = base / "timeline.json"
        tl_rows: list[dict[str, Any]] = []
        if tl_file.is_file():
            try:
                tl_rows = json.loads(tl_file.read_text(encoding="utf-8"))
            except Exception:
                tl_rows = []
        t0 = min((float(r.get("start_wall") or 0.0) for r in tl_rows if r.get("start_wall")), default=0.0)
        obs_tools = {"get_state", "get_app", "get_ax_state", "get_screenshot", "get_ax_state_and_screenshot"}
        for idx, r in enumerate(tl_rows, 1):
            role = f"Role {r.get('role', '?')}"
            add_role(role)
            srv = str(r.get("server") or "")
            tname = str(r.get("tool") or "")
            ch = "cli" if srv == "guest_bash" else ("obs" if tname in obs_tools else "gui")
            lbl = "Guest CLI 命令" if ch == "cli" else ("Qwen-CUA 观察" if ch == "obs" else f"Qwen-CUA 动作 ({tname})")
            summary, detail = _summarize_args(tname, r.get("args") or {})
            flags = []
            if r.get("pointer_moved"):
                flags.append("指针移动")
            if r.get("window_switched"):
                flags.append(f"切窗->{str(r.get('window_after') or '')[:20]}")
            if r.get("clipboard_changed"):
                flags.append("剪贴板变更")
            if r.get("disk_changed"):
                flags.append("落盘写入")
            if flags:
                summary = f"[{'/'.join(flags)}] {summary}"
            sw = float(r.get("start_wall") or 0.0)
            events.append({
                "seq": idx,
                "t_s": round(max(0.0, sw - t0), 2) if t0 else 0.0,
                "role": role,
                "step": idx,
                "tool": f"{srv}.{tname}",
                "channel": ch,
                "label_zh": lbl,
                "summary": summary,
                "detail": json.dumps(r, ensure_ascii=False, indent=2),
            })
        ct = report_obj.get("contention") or {}
        for sk, lbl_s in (
            ("interleaving_role_switches", "跨角色动作交错切换次数"),
            ("pointer_move_calls_total", "真实 X11 指针移动次数"),
            ("clipboard_change_calls_total", "系统剪贴板变更次数"),
            ("cross_call_window_title_flips", "跨调用活动窗口翻转次数"),
        ):
            if isinstance(ct.get(sk), (int, float)):
                side_effects.append({"key": sk, "label_zh": lbl_s, "count": ct[sk]})
        for png in sorted(base.rglob("*.png"))[:20]:
            screenshots.append({"label": f"{png.parent.name}/{png.name}", "path": rel_codesk(png)})

    # 计算时间跨度与渠道统计
    max_t = max(
        [ev.get("t_s", 0.0) for ev in events]
        + [v.get("t_s", 0.0) for v in version_series]
        + [float(report_obj.get("wall_seconds") or report_obj.get("total_s") or 0.0)],
        default=0.0,
    )
    channel_counts: dict[str, int] = {}
    role_spans: dict[str, dict[str, float]] = {}
    for ev in events:
        ch = ev.get("channel", "other")
        channel_counts[ch] = channel_counts.get(ch, 0) + 1
        r = ev.get("role", "Agent")
        t = float(ev.get("t_s") or 0.0)
        if r not in role_spans:
            role_spans[r] = {"start_s": t, "end_s": t, "count": 1}
        else:
            role_spans[r]["start_s"] = min(role_spans[r]["start_s"], t)
            role_spans[r]["end_s"] = max(role_spans[r]["end_s"], t)
            role_spans[r]["count"] += 1

    # 如果 report.json 中有 actors 但无 actions.jsonl（如 PR/AR 仅存 version_timeline），补充角色时长跨度
    if not role_spans and isinstance(report_obj.get("actors"), dict):
        for rk, rv in report_obj["actors"].items():
            if isinstance(rv, dict):
                add_role(rk)
                w = float(rv.get("wall_seconds") or 0.0)
                role_spans[rk] = {
                    "start_s": 0.0,
                    "end_s": round(w, 2),
                    "count": int(rv.get("cli_calls") or 0) + int(rv.get("gui_action_calls") or 0),
                }
                max_t = max(max_t, w)

    # 提取检查项明细（供轨迹页直接对照）
    grade = report_obj.get("grade") or {}
    check_items: list[dict[str, Any]] = []
    for ck_group_key in ("gates", "invariants", "checks_a", "checks_b", "checks", "role_passes"):
        grp = grade.get(ck_group_key)
        if isinstance(grp, dict):
            if ck_group_key == "gates":
                prefix = "联合门限"
            elif ck_group_key == "invariants":
                prefix = "隐式不变量"
            elif ck_group_key == "role_passes":
                prefix = "角色总评"
            elif "checks_" in ck_group_key:
                prefix = ck_group_key.replace("checks_", "角色 ").upper()
            else:
                prefix = "检查项"
            for k, v in grp.items():
                if isinstance(v, bool):
                    check_items.append({
                        "scope": prefix,
                        "key": k,
                        "label_zh": translate_check_key(k),
                        "passed": v,
                    })
    if isinstance(grade.get("canary_passed"), bool):
        check_items.append({
            "scope": "终局金丝雀",
            "key": "canary_passed",
            "label_zh": translate_check_key("canary_passed"),
            "passed": grade["canary_passed"],
        })

    return {
        "label": bundle_spec.get("label", rel_path),
        "kind": kind,
        "path": rel_path,
        "roles": roles_seen,
        "max_t_s": round(max_t, 2),
        "event_count": len(events),
        "channel_counts": channel_counts,
        "role_spans": role_spans,
        "events": events,
        "drc_series": drc_series,
        "version_series": version_series,
        "screenshots": screenshots,
        "quotes": quotes,
        "role_tickets": role_tickets,
        "side_effects": side_effects,
        "check_items": check_items,
        "diagnostics": grade.get("diagnostics") or grade.get("metrics") or report_obj.get("race_diagnosis") or {},
        "videos": bundle_spec.get("videos", []),
    }
