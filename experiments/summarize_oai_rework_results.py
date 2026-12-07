"""Compile structured manifest & Markdown evaluation tables from `LIVE_OAI_EVAL_STATUS.json`."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from experiments.run_selected_oai_rework_eval import EVAL_SPECS


def build_summary_payload(status: dict[str, Any]) -> dict[str, Any]:
    completed = status.get("completed_episodes") or {}
    case_rows: list[dict[str, Any]] = []
    old_base_sum = 0.0
    new_base_sum = 0.0
    old_sh_sum = 0.0
    new_sh_sum = 0.0
    old_base_p = 0
    new_base_p = 0
    old_sh_p = 0
    new_sh_p = 0
    paired_n = 0

    for sp in EVAL_SPECS:
        b_rec = completed.get(f"{sp.task_id}/{sp.base_mode}")
        s_rec = completed.get(f"{sp.task_id}/{sp.shared_mode}")
        row: dict[str, Any] = {
            "task_id": sp.task_id,
            "stack_label": sp.stack_label,
            "base_mode": sp.base_mode,
            "shared_mode": sp.shared_mode,
            "historical_before": {
                "base_score": sp.old_base_score,
                "base_pass": sp.old_base_pass,
                "base_gui_calls": sp.old_base_gui,
                "base_cli_calls": sp.old_base_cli,
                "base_wall_s": sp.old_base_wall_s,
                "shared_score": sp.old_shared_score,
                "shared_pass": sp.old_shared_pass,
                "shared_gui_calls": sp.old_shared_gui,
                "shared_cli_calls": sp.old_shared_cli,
                "shared_wall_s": sp.old_shared_wall_s,
                "shared_minus_base": round(sp.old_shared_score - sp.old_base_score, 4),
            },
            "oai_after_base": b_rec,
            "oai_after_shared": s_rec,
        }
        if b_rec and s_rec:
            paired_n += 1
            old_base_sum += sp.old_base_score
            new_base_sum += float(b_rec["mean_score"])
            old_sh_sum += sp.old_shared_score
            new_sh_sum += float(s_rec["mean_score"])
            old_base_p += int(sp.old_base_pass)
            new_base_p += int(bool(b_rec["joint_pass"]))
            old_sh_p += int(sp.old_shared_pass)
            new_sh_p += int(bool(s_rec["joint_pass"]))
            row["oai_shared_minus_base"] = round(float(s_rec["mean_score"]) - float(b_rec["mean_score"]), 4)
        case_rows.append(row)

    denom = max(1, paired_n)
    return {
        "schema": "selected_oai_rework_8cases_sol61_v1",
        "model": "gpt-6.1-sol",
        "reasoning_effort": "high",
        "updated_at": status.get("updated_at"),
        "paired_cases_completed": paired_n,
        "aggregate": {
            "old_base_mean_score": round(old_base_sum / denom, 4),
            "new_base_mean_score": round(new_base_sum / denom, 4),
            "delta_base_mean_score": round((new_base_sum - old_base_sum) / denom, 4),
            "old_base_pass_count": old_base_p,
            "new_base_pass_count": new_base_p,
            "old_shared_mean_score": round(old_sh_sum / denom, 4),
            "new_shared_mean_score": round(new_sh_sum / denom, 4),
            "delta_shared_mean_score": round((new_sh_sum - old_sh_sum) / denom, 4),
            "old_shared_pass_count": old_sh_p,
            "new_shared_pass_count": new_sh_p,
            "old_contention_drop": round((old_sh_sum - old_base_sum) / denom, 4),
            "new_contention_drop": round((new_sh_sum - new_base_sum) / denom, 4),
        },
        "cases": case_rows,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--status-json", type=Path, required=True)
    ap.add_argument("--out-manifest", type=Path, required=True)
    args = ap.parse_args()
    st = json.loads(args.status_json.read_text(encoding="utf-8"))
    summary = build_summary_payload(st)
    args.out_manifest.parent.mkdir(parents=True, exist_ok=True)
    args.out_manifest.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary["aggregate"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
