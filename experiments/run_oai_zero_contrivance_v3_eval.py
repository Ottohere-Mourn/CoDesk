"""Live dual-model (`gpt-6.1-sol` + `gpt-6-astra`, `--effort high`) evaluation of zero-contrivance OAI v3 cases (`AW-19`, `GF2-05`, `NF3-01`, `AC-18`)."""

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


@dataclass(frozen=True)
class ZeroContrivanceJob:
    model: str
    api_json: Path
    task_id: str
    runner_mod: str
    desktop_image: str
    mode: str  # "isolated" / "shared" or "dual_desktop" / "shared_desktop"
    arm_label: str  # "base" or "shared"
    oai_v1_sol_score: float | None

    @property
    def key(self) -> str:
        return f"{self.model}/{self.task_id}/{self.mode}"

    @property
    def slug(self) -> str:
        return self.model.replace(".", "_")


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def write_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def find_rep(ep_root: Path, task_id: str, mode: str, slug: str) -> Path | None:
    for rname in ("report.json", "episode_report.json"):
        p = ep_root / task_id / f"{mode}_{slug}" / rname
        if p.is_file():
            return p
    for cand in sorted((ep_root / task_id).glob(f"{mode}_{slug}*/*report*.json")) if (ep_root / task_id).is_dir() else []:
        if cand.is_file():
            return cand
    return None


def render_md(status: dict[str, Any], jobs: list[ZeroContrivanceJob]) -> str:
    lines = [
        "# Zero-Contrivance OAI v3 Dual-Model Evaluation (`AW-19`, `GF2-05`, `NF3-01`, `AC-18`, `--effort high`)",
        "",
        f"- Updated: `{status['updated_at']}`",
        f"- Completed: `{status['completed_count']} / {status['total_jobs']}` (running: `{len(status['running_jobs'])}`, failed: `{len(status['failed_jobs'])}`)",
        "",
        "| Model | Case | Mode | OAI-v1 Sol | Zero-Contrivance v3 | Role A / B | GUI / OAI(Locks) / CLI | Flips / Miskey / Overlap | Wall |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    comp = status.get("completed_episodes") or {}
    for jb in jobs:
        v1_txt = f"{jb.oai_v1_sol_score:.4f}" if jb.oai_v1_sol_score is not None else "—"
        rec = comp.get(jb.key)
        if not rec:
            st = "RUNNING" if jb.key in status.get("running_jobs", []) else "PENDING"
            lines.append(f"| `{jb.model}` | `{jb.task_id}` | `{jb.mode}` | {v1_txt} | _{st}_ | — | — | — | — |")
        else:
            p_ch = "P" if rec["joint_pass"] else "F"
            lines.append(
                f"| `{jb.model}` | `{jb.task_id}` | `{jb.mode}` | {v1_txt} | **{rec['mean_score']:.4f} ({p_ch})** | "
                f"`{rec['score_a']:.4f} / {rec['score_b']:.4f}` | `{rec['gui_calls']} / {rec['oai_calls']}({rec['oai_live_lock_hits']}) / {rec['cli_calls']}` | "
                f"`{rec['focus_flips']} / {rec['misrouted_keystrokes']} / {rec['overlap_seconds']:.0f}s` | `{rec['wall_seconds']:.0f}s` |"
            )
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--code-root", type=Path, required=True)
    ap.add_argument("--sol-api-json", type=Path, required=True)
    ap.add_argument("--astra-api-json", type=Path, required=True)
    ap.add_argument("--codex-bin", type=Path, default=Path("/home/yuke/data/paraGUI/runtime/codex/codex"))
    ap.add_argument("--python-bin", type=Path, default=Path(sys.executable))
    ap.add_argument("--effort", default="high")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args(argv)

    out_dir = args.out.resolve()
    code_root = args.code_root.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    logs_dir = out_dir / "job_logs"
    logs_dir.mkdir(parents=True, exist_ok=True)

    case_specs = [
        ("AW-19", "experiments.authentic_workstation_v1", "paragui/qwen-cua-desktop:20261120", "isolated", "shared", 1.0000, 1.0000),
        ("GF2-05", "experiments.gdpx_frontier_v2", "paragui/gdpx-frontier-desktop:20261127-v2", "isolated", "shared", 1.0000, 0.9224),
        ("NF3-01", "experiments.novel_frontier_v3", "paragui/qwen-cua-desktop:20261128-pro", "isolated", "shared", 1.0000, 1.0000),
        ("AC-18", "experiments.authentic_collab_v1", "paragui/qwen-cua-desktop:20261120", "dual_desktop", "shared_desktop", 1.0000, 1.0000),
    ]
    jobs: list[ZeroContrivanceJob] = []
    for model_nm, api_p, use_v1 in (("gpt-6.1-sol", args.sol_api_json, True), ("gpt-6-astra", args.astra_api_json, False)):
        for tid, rmod, dimg, bmode, smode, v1_b, v1_s in case_specs:
            jobs.append(ZeroContrivanceJob(model_nm, api_p, tid, rmod, dimg, bmode, "base", v1_b if use_v1 else None))
            jobs.append(ZeroContrivanceJob(model_nm, api_p, tid, rmod, dimg, smode, "shared", v1_s if use_v1 else None))

    lock = threading.Lock()
    running_jobs: set[str] = set()
    completed_episodes: dict[str, dict[str, Any]] = {}
    failed_jobs: dict[str, str] = {}

    def sync() -> None:
        with lock:
            st = {
                "updated_at": utc_now(),
                "total_jobs": len(jobs),
                "completed_count": len(completed_episodes),
                "running_jobs": sorted(running_jobs),
                "failed_jobs": dict(sorted(failed_jobs.items())),
                "completed_episodes": dict(sorted(completed_episodes.items())),
            }
            write_json_atomic(out_dir / "LIVE_ZERO_CONTRIVANCE_V3_STATUS.json", st)
            (out_dir / "LIVE_ZERO_CONTRIVANCE_V3_TABLE.md").write_text(render_md(st, jobs), encoding="utf-8")

    def summarize(rep: dict[str, Any], jb: ZeroContrivanceJob, rpath: Path) -> dict[str, Any]:
        ct = rep.get("contention_telemetry") or {}
        dc = rep.get("dual_check_attribution") or rep.get("dual_check_snapshot") or {}
        g = rep.get("grade") or {}
        return {
            "model": jb.model,
            "task_id": jb.task_id,
            "mode": jb.mode,
            "arm_label": jb.arm_label,
            "mean_score": float(rep["mean_score"]),
            "score_a": float(rep["score_a"]),
            "score_b": float(rep["score_b"]),
            "joint_pass": bool(rep["joint_pass"]),
            "oai_v1_sol_score": jb.oai_v1_sol_score,
            "gui_action_calls": int(rep.get("gui_action_calls", 0)),
            "gui_observation_calls": int(rep.get("gui_observation_calls", 0)),
            "gui_calls": int(rep.get("gui_action_calls", 0)) + int(rep.get("gui_observation_calls", 0)),
            "oai_calls": int(rep.get("oai_calls", 0)),
            "oai_live_lock_hits": int(rep.get("oai_live_lock_hits", 0)),
            "cli_calls": int(rep.get("cli_calls", 0)),
            "focus_flips": int(ct.get("focus_flips", 0)),
            "misrouted_keystrokes": int(ct.get("misrouted_keystrokes", 0)),
            "overlap_seconds": float(ct.get("overlap_seconds", 0.0)),
            "wall_seconds": float(rep.get("wall_seconds", 0.0)),
            "input_tokens_total": int(rep.get("input_tokens_total", 0)),
            "output_tokens_total": int(rep.get("output_tokens_total", 0)),
            "first_submit_mean_score": dc.get("first_submit_mean_score"),
            "clobbered_after_first_submit": dc.get("clobbered_after_first_submit"),
            "errors_a": g.get("errors_a", []),
            "errors_b": g.get("errors_b", []),
            "errors_joint": g.get("errors_joint", []),
            "report_path": str(rpath),
        }

    def run_job(jb: ZeroContrivanceJob) -> None:
        ep_out = out_dir / "episodes"
        ep_out.mkdir(parents=True, exist_ok=True)
        ex = find_rep(ep_out, jb.task_id, jb.mode, jb.slug)
        if ex is not None:
            rep = json.loads(ex.read_text(encoding="utf-8"))
            with lock:
                completed_episodes[jb.key] = summarize(rep, jb, ex)
            sync()
            return

        with lock:
            running_jobs.add(jb.key)
        sync()

        log_f = logs_dir / f"{jb.slug}_{jb.task_id}_{jb.mode}.log"
        env = os.environ.copy()
        env["PYTHONPATH"] = str(code_root)
        cmd = [
            str(args.python_bin), "-m", jb.runner_mod,
            "--mode", jb.mode,
            "--gui-driver", "qwen_cua",
            "--out", str(ep_out),
            "--code-root", str(code_root),
            "--api-json", str(jb.api_json.resolve()),
            "--codex-bin", str(args.codex_bin.resolve()),
            "--effort", args.effort,
            "--workers", "1",
            "--tasks", jb.task_id,
        ]
        last_err = ""
        for att in (1, 2):
            with log_f.open("a", encoding="utf-8") as fh:
                fh.write(f"\n=== [{utc_now()}] Attempt {att}: {' '.join(cmd)} ===\n")
                fh.flush()
                cp = subprocess.run(cmd, cwd=str(code_root), env=env, stdout=fh, stderr=subprocess.STDOUT, timeout=7800)
            rp = find_rep(ep_out, jb.task_id, jb.mode, jb.slug)
            if cp.returncode == 0 and rp is not None:
                rep = json.loads(rp.read_text(encoding="utf-8"))
                with lock:
                    running_jobs.discard(jb.key)
                    failed_jobs.pop(jb.key, None)
                    completed_episodes[jb.key] = summarize(rep, jb, rp)
                sync()
                return
            last_err = f"rc={cp.returncode} on attempt {att}"
            subprocess.run(
                ["docker", "run", "--rm", "-v", f"{ep_out}:/ep", jb.desktop_image, "bash", "-lc", f"rm -rf /ep/{jb.task_id}/{jb.mode}_{jb.slug}*"],
                capture_output=True,
                timeout=30,
            )
            time.sleep(5.0)

        with lock:
            running_jobs.discard(jb.key)
            failed_jobs[jb.key] = last_err
        sync()

    sync()
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = [pool.submit(run_job, jb) for jb in jobs]
        for f in as_completed(futs):
            f.result()
    sync()
    return 0 if not failed_jobs else 1


if __name__ == "__main__":
    raise SystemExit(main())
