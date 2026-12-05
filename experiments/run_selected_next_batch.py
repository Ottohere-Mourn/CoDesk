"""Resumable `gpt-6-sol` + `gpt-6-astra` (`Base -> Shared`) CPU15 batch orchestrator for `selected_next_v1` (`SN-01..SN-12`).

Features:
  - Wave-interleaved scheduling across all 4 tracks (`PPT`, `Web/HTML`, `GameAtlas`, `2P Gameplay`) so
    paired `Base -> Shared` results across every track materialize early while running to full 12-case completion.
  - Per-episode idempotent checkpointing, automatic 1x retry on transient infra errors, Dual-Check
    First-Submit Snapshot clobber tracking, and live `LIVE_BATCH_STATUS.json` + `LIVE_LEADERBOARD.md`.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
import datetime as dt
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from typing import Any

from tasks.selected_next_v1.registry import ALL_SN_IDS, SN_BY_ID, SN_DISPATCH_POLICY_BY_ID

WAVE_ORDERED_IDS: tuple[str, ...] = (
    # Wave 1: 1 representative per track (PPT, Web, GameAtlas, 2P Gameplay)
    "SN-01", "SN-04", "SN-08", "SN-11",
    # Wave 2: 2nd case per track
    "SN-02", "SN-05", "SN-07", "SN-10",
    # Wave 3: 3rd case per track
    "SN-03", "SN-06", "SN-09", "SN-12",
)


@dataclass(frozen=True)
class BatchJob:
    model: str
    api_json: Path
    task_id: str
    mode: str       # "isolated"/"dual_desktop" or "shared"/"shared_desktop"
    arm_kind: str   # "base" or "shared"

    @property
    def slug(self) -> str:
        return self.model.replace(".", "_")

    @property
    def key(self) -> str:
        return f"{self.model}/{self.task_id}/{self.mode}"


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def load_json_dict(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except Exception:
        return None


def build_jobs(models: list[tuple[str, Path]], task_ids: list[str], modes_arg: str) -> list[BatchJob]:
    jobs: list[BatchJob] = []
    for tid in task_ids:
        explicit = SN_BY_ID[tid]["protocol"] == "explicit_collab"
        b_mode = "dual_desktop" if explicit else "isolated"
        s_mode = "shared_desktop" if explicit else "shared"
        arms: list[tuple[str, str]] = []
        if modes_arg in ("both", "base_only"):
            arms.append(("base", b_mode))
        if modes_arg in ("both", "shared_only"):
            arms.append(("shared", s_mode))
        for arm_kind, m_str in arms:
            for m_name, api_p in models:
                jobs.append(BatchJob(model=m_name, api_json=api_p, task_id=tid, mode=m_str, arm_kind=arm_kind))
    return jobs


def inspect_done(out_root: Path, job: BatchJob) -> dict[str, Any] | None:
    cdir = out_root / job.slug / job.task_id / f"{job.mode}_{job.slug}"
    rep = load_json_dict(cdir / "episode_report.json") or load_json_dict(cdir / "report.json")
    if not rep or "joint_pass" not in rep or "mean_score" not in rep:
        return None
    dual = rep.get("dual_check_snapshot") or {}
    pol = SN_DISPATCH_POLICY_BY_ID[job.task_id]
    return {
        "model": job.model,
        "task_id": job.task_id,
        "track": SN_BY_ID[job.task_id]["track"],
        "conflict_tier": pol.conflict_tier,
        "peer_aware": pol.peer_aware_in_shared,
        "arm_kind": job.arm_kind,
        "mode": job.mode,
        "score_a": float(rep["score_a"]),
        "score_b": float(rep["score_b"]),
        "mean_score": float(rep["mean_score"]),
        "pass_a": bool(rep["pass_a"]),
        "pass_b": bool(rep["pass_b"]),
        "joint_pass": bool(rep["joint_pass"]),
        "wall_seconds": float(rep.get("wall_seconds", 0.0)),
        "gui_calls": int(rep.get("gui_action_calls", 0)) + int(rep.get("gui_observation_calls", 0)),
        "cli_calls": int(rep.get("cli_calls", 0)),
        "input_tokens": int(rep.get("input_tokens_total", 0)),
        "clobbered_by_later_agent": dual.get("clobbered_by_later_agent") if isinstance(dual, dict) else None,
        "submit_time_both_pass": dual.get("individual_submit_time_both_pass") if isinstance(dual, dict) else None,
    }


def render_status_and_board(
    out_root: Path,
    models: list[tuple[str, Path]],
    total_jobs: int,
    records: dict[str, dict[str, Any]],
    active: set[str],
    failed: dict[str, str],
) -> None:
    by_model: dict[str, Any] = {}
    md = [
        "# Selected-Next v1 (`SN-01..SN-12`) Live CPU15 Leaderboard (`gpt-6-sol` & `gpt-6-astra`)",
        "",
        f"- Updated UTC: `{utc_now()}` | Completed: `{len(records)}/{total_jobs}` | Active: `{len(active)}` | Failed: `{len(failed)}`",
        "",
        "## Overall Model Summary (`Base -> Shared`, strict `pass_threshold = 1.0`)",
        "",
        "| Model | Base Done | Shared Done | Base Mean Score | Shared Mean Score | Score Delta | Base Joint Pass | Shared Joint Pass | Clobbered (Shared) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for m_name, _ in models:
        b_rows = [r for r in records.values() if r["model"] == m_name and r["arm_kind"] == "base"]
        s_rows = [r for r in records.values() if r["model"] == m_name and r["arm_kind"] == "shared"]
        b_sc = round(sum(r["mean_score"] for r in b_rows) / len(b_rows), 4) if b_rows else None
        s_sc = round(sum(r["mean_score"] for r in s_rows) / len(s_rows), 4) if s_rows else None
        delta = round(s_sc - b_sc, 4) if (b_sc is not None and s_sc is not None) else None
        b_jp = round(100.0 * sum(1 for r in b_rows if r["joint_pass"]) / len(b_rows), 1) if b_rows else None
        s_jp = round(100.0 * sum(1 for r in s_rows if r["joint_pass"]) / len(s_rows), 1) if s_rows else None
        clob = sum(1 for r in s_rows if r.get("clobbered_by_later_agent") is True)
        by_model[m_name] = {
            "base_done": len(b_rows),
            "shared_done": len(s_rows),
            "base_mean_score": b_sc,
            "shared_mean_score": s_sc,
            "score_delta": delta,
            "base_joint_pass_pct": b_jp,
            "shared_joint_pass_pct": s_jp,
            "clobbered_count": clob,
        }
        md.append(
            f"| `{m_name}` | `{len(b_rows)}` | `{len(s_rows)}` | "
            f"`{b_sc if b_sc is not None else '—'}` | `{s_sc if s_sc is not None else '—'}` | "
            f"`{delta if delta is not None else '—'}` | "
            f"`{f'{b_jp}%' if b_jp is not None else '—'}` | `{f'{s_jp}%' if s_jp is not None else '—'}` | `{clob}` |"
        )

    md.extend([
        "",
        "## Per-Case Progress Table",
        "",
        "| Task | Track | Model | Base Score (`Pass`) | Shared Score (`Pass`) | Wall (`Base -> Shared`) | GUI / CLI (`Shared`) | Clobbered |",
        "|---|---|---|---|---|---|---|---|",
    ])
    for tid in WAVE_ORDERED_IDS:
        for m_name, _ in models:
            br = next((r for r in records.values() if r["task_id"] == tid and r["model"] == m_name and r["arm_kind"] == "base"), None)
            sr = next((r for r in records.values() if r["task_id"] == tid and r["model"] == m_name and r["arm_kind"] == "shared"), None)
            if not br and not sr:
                continue
            bs_s = f"`{br['mean_score']:.4f}` (`{'PASS' if br['joint_pass'] else 'FAIL'}`)" if br else "pending"
            ss_s = f"`{sr['mean_score']:.4f}` (`{'PASS' if sr['joint_pass'] else 'FAIL'}`)" if sr else "pending"
            w_s = f"`{br['wall_seconds']:.0f}s`" if br else "—"
            w_s += f" -> `{sr['wall_seconds']:.0f}s`" if sr else " -> —"
            gc_s = f"`{sr['gui_calls']}` / `{sr['cli_calls']}`" if sr else "—"
            cl_s = str(sr.get("clobbered_by_later_agent")) if sr else "—"
            md.append(f"| `{tid}` | `{SN_BY_ID[tid]['track']}` | `{m_name}` | {bs_s} | {ss_s} | {w_s} | {gc_s} | `{cl_s}` |")

    status = {
        "updated_utc": utc_now(),
        "completed": len(records),
        "total": total_jobs,
        "active_count": len(active),
        "active_jobs": sorted(active),
        "failed": failed,
        "models": by_model,
        "records": list(records.values()),
    }
    write_atomic(out_root / "LIVE_BATCH_STATUS.json", json.dumps(status, indent=2, ensure_ascii=False) + "\n")
    write_atomic(out_root / "LIVE_LEADERBOARD.md", "\n".join(md) + "\n")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out-root", type=Path, required=True)
    ap.add_argument("--code-root", type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument("--api-dir", type=Path, default=Path("/data-premium/users/yuke/paraGUI/private/selected47-apis"))
    ap.add_argument("--codex-bin", type=Path, default=Path("/data-premium/users/yuke/paraGUI/runtime/codex/codex"))
    ap.add_argument("--models", default="gpt-6-sol,gpt-6-astra")
    ap.add_argument("--tasks", default="all")
    ap.add_argument("--modes", choices=("both", "shared_only", "base_only"), default="both")
    ap.add_argument("--effort", default="high")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args(argv)

    out_root = args.out_root.resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    code_root = args.code_root.resolve()

    models: list[tuple[str, Path]] = []
    for m in (x.strip() for x in args.models.split(",") if x.strip()):
        slug = m.replace(".", "_")
        api_p = args.api_dir / f"{slug}-api.json"
        if not api_p.is_file():
            raise FileNotFoundError(f"Missing API JSON for {m}: {api_p}")
        models.append((m, api_p))

    if args.tasks.strip().lower() == "all":
        tids = [t for t in WAVE_ORDERED_IDS if t in ALL_SN_IDS]
    else:
        tids = [t.strip() for t in args.tasks.split(",") if t.strip()]

    jobs = build_jobs(models, tids, args.modes)
    records: dict[str, dict[str, Any]] = {}
    pending: list[BatchJob] = []
    for j in jobs:
        d = inspect_done(out_root, j)
        if d is not None:
            records[j.key] = d
        else:
            pending.append(j)

    active: set[str] = set()
    failed: dict[str, str] = {}
    lk = threading.Lock()
    render_status_and_board(out_root, models, len(jobs), records, active, failed)

    def _run_one(j: BatchJob) -> None:
        with lk:
            active.add(j.key)
            render_status_and_board(out_root, models, len(jobs), records, active, failed)
        log_dir = out_root / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_p = log_dir / f"{j.slug}_{j.task_id}_{j.mode}.log"
        cmd = [
            sys.executable, "-u", "-m", "experiments.selected_next_v1",
            "--mode", j.mode,
            "--gui-driver", "qwen_cua",
            "--effort", args.effort,
            "--api-json", str(j.api_json),
            "--codex-bin", str(args.codex_bin),
            "--code-root", str(code_root),
            "--out", str(out_root / j.slug),
            "--workers", "1",
            "--tasks", j.task_id,
        ]
        env = dict(os.environ, PYTHONPATH=str(code_root))
        last_err = ""
        for attempt in (1, 2):
            with log_p.open("a", encoding="utf-8") as lf:
                lf.write(f"\n=== [{utc_now()}] attempt={attempt} job={j.key} ===\n")
                lf.flush()
                cp = subprocess.run(cmd, stdout=lf, stderr=subprocess.STDOUT, env=env, timeout=15000)
            rec = inspect_done(out_root, j)
            if cp.returncode == 0 and rec is not None:
                with lk:
                    active.discard(j.key)
                    failed.pop(j.key, None)
                    records[j.key] = rec
                    render_status_and_board(out_root, models, len(jobs), records, active, failed)
                print(f"[BATCH-OK] {j.key}: mean={rec['mean_score']} joint_pass={rec['joint_pass']} wall={rec['wall_seconds']}s", flush=True)
                return
            last_err = f"rc={cp.returncode} on attempt {attempt}"
            time.sleep(2.0)
        with lk:
            active.discard(j.key)
            failed[j.key] = last_err
            render_status_and_board(out_root, models, len(jobs), records, active, failed)
        print(f"[BATCH-FAIL] {j.key}: {last_err}", flush=True)

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = [pool.submit(_run_one, j) for j in pending]
        for f in as_completed(futs):
            f.result()

    render_status_and_board(out_root, models, len(jobs), records, active, failed)
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
