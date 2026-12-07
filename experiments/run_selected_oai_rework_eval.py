"""Resumable head-to-head `gpt-6.1-sol (--effort high)` evaluation of `OpenAppInterfaces` (`oai`) reworked Selected cases."""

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
class EvalSpec:
    task_id: str
    runner_mod: str
    base_mode: str
    shared_mode: str
    desktop_image: str
    stack_label: str
    old_base_score: float
    old_base_pass: bool
    old_base_gui: int
    old_base_cli: int
    old_base_wall_s: float
    old_shared_score: float
    old_shared_pass: bool
    old_shared_gui: int
    old_shared_cli: int
    old_shared_wall_s: float


EVAL_SPECS: tuple[EvalSpec, ...] = (
    EvalSpec(
        "AW-19", "experiments.authentic_workstation_v1", "isolated", "shared",
        "paragui/qwen-cua-desktop:20261120",
        "LibreOffice Calc + Writer (56-row Capex/Lease + Redline)",
        1.0000, True, 169, 18, 765.07,
        0.8889, False, 254, 34, 1624.62,
    ),
    EvalSpec(
        "NF3-01", "experiments.novel_frontier_v3", "isolated", "shared",
        "paragui/qwen-cua-desktop:20261128-pro",
        "KiCad 6.0 pcbnew (.kicad_pcb 800V SiC EMC)",
        1.0000, True, 141, 25, 481.79,
        0.7931, False, 187, 28, 737.54,
    ),
    EvalSpec(
        "NF3-03", "experiments.novel_frontier_v3", "isolated", "shared",
        "paragui/qwen-cua-desktop:20261128-pro",
        "FontForge 2023 (.sfd -> .otf Avionics HUD)",
        0.8750, False, 181, 27, 643.15,
        0.6786, False, 188, 34, 755.80,
    ),
    EvalSpec(
        "NF3-08", "experiments.novel_frontier_v3", "isolated", "shared",
        "paragui/qwen-cua-desktop:20261128-pro",
        "FreeCAD 0.20 (.FCStd 20K LH2 Cryo B-Rep Clash)",
        1.0000, True, 80, 28, 388.13,
        0.7500, False, 90, 24, 402.57,
    ),
    EvalSpec(
        "DE-01", "experiments.domain_expansion_v1", "isolated", "shared",
        "paragui/domain-expansion-desktop:20261203",
        "PyMOL 2.5 + Jalview + AutoDock Vina + SQLite",
        0.9285, False, 133, 23, 535.88,
        0.7232, False, 164, 22, 558.84,
    ),
    EvalSpec(
        "DE-20", "experiments.domain_expansion_v1", "isolated", "shared",
        "paragui/domain-expansion-desktop:20261203",
        "Scribus 1.5.8 (.sla CMYK) + TeXstudio/BibTeX + SQLite",
        0.8104, False, 314, 16, 1207.19,
        0.4827, False, 354, 23, 1512.14,
    ),
    EvalSpec(
        "AC-18", "experiments.authentic_collab_v1", "dual_desktop", "shared_desktop",
        "paragui/qwen-cua-desktop:20261120",
        "Explicit Collab: FreeCAD + Inkscape + Calc/Writer",
        1.0000, True, 251, 29, 1164.78,
        0.7494, False, 375, 73, 2616.81,
    ),
    EvalSpec(
        "GF2-05", "experiments.gdpx_frontier_v2", "isolated", "shared",
        "paragui/gdpx-frontier-desktop:20261127-v2",
        "FreeCAD + CalculiX 68C FEM + Inkscape 4-Axis CAM + Calc UNO",
        0.9322, False, 198, 14, 674.88,
        0.8644, False, 274, 20, 879.74,
    ),
)

SPEC_BY_ID: dict[str, EvalSpec] = {s.task_id: s for s in EVAL_SPECS}


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def write_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def find_report_json(ep_root: Path, task_id: str, mode: str) -> Path | None:
    task_dir = ep_root / task_id
    if not task_dir.is_dir():
        return None
    for rname in ("report.json", "episode_report.json"):
        for p in sorted(task_dir.glob(f"{mode}*/{rname}")):
            if p.is_file():
                return p
        for p in sorted(task_dir.rglob(rname)):
            if p.parent.name.startswith(mode):
                return p
    return None


def render_live_markdown(status: dict[str, Any]) -> str:
    lines = [
        "# Selected Cases OpenAppInterfaces (`oai`) Re-Evaluation (`gpt-6.1-sol`, `--effort high`)",
        "",
        f"- Updated: `{status['updated_at']}`",
        f"- Completed episodes: `{status['completed_count']} / {status['total_jobs']}` (running: `{len(status['running_jobs'])}`, failed: `{len(status['failed_jobs'])}`)",
        "",
        "| Case | Stack | Arm | Old Score (`:ro`/`0700`) | New Score (`oai`) | Δ Score | Old GUI / CLI | New GUI / OAI (Locks) / CLI | Old Wall | New Wall |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    completed = status.get("completed_episodes") or {}
    for spec in EVAL_SPECS:
        for arm, mode, old_sc, old_p, old_g, old_c, old_w in (
            ("Base", spec.base_mode, spec.old_base_score, spec.old_base_pass, spec.old_base_gui, spec.old_base_cli, spec.old_base_wall_s),
            ("Shared", spec.shared_mode, spec.old_shared_score, spec.old_shared_pass, spec.old_shared_gui, spec.old_shared_cli, spec.old_shared_wall_s),
        ):
            key = f"{spec.task_id}/{mode}"
            rec = completed.get(key)
            old_s_txt = f"{old_sc:.4f} ({'P' if old_p else 'F'})"
            if not rec:
                st = "RUNNING" if key in status.get("running_jobs", []) else "PENDING"
                lines.append(
                    f"| `{spec.task_id}` | {spec.stack_label} | `{mode}` | {old_s_txt} | _{st}_ | — | {old_g} / {old_c} | — | {old_w:.0f}s | — |"
                )
            else:
                ns = float(rec["mean_score"])
                np_ok = bool(rec["joint_pass"])
                dg = ns - old_sc
                ng = int(rec["gui_calls"])
                noai = int(rec["oai_calls"])
                nlk = int(rec["oai_live_lock_hits"])
                nc = int(rec["cli_calls"])
                nw = float(rec["wall_seconds"])
                lines.append(
                    f"| `{spec.task_id}` | {spec.stack_label} | `{mode}` | {old_s_txt} | **{ns:.4f} ({'P' if np_ok else 'F'})** | `{dg:+.4f}` | {old_g} / {old_c} | {ng} / {noai} ({nlk}) / {nc} | {old_w:.0f}s | {nw:.0f}s |"
                )
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run 8-case Selected OAI rework evaluation.")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--code-root", type=Path, required=True)
    ap.add_argument("--api-json", type=Path, required=True)
    ap.add_argument("--codex-bin", type=Path, default=Path("/home/yuke/data/paraGUI/runtime/codex/codex"))
    ap.add_argument("--python-bin", type=Path, default=Path(sys.executable))
    ap.add_argument("--effort", default="high")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--tasks", nargs="*", default=[s.task_id for s in EVAL_SPECS])
    args = ap.parse_args(argv)

    out_dir = args.out.resolve()
    code_root = args.code_root.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    logs_dir = out_dir / "job_logs"
    logs_dir.mkdir(parents=True, exist_ok=True)

    selected_specs = [SPEC_BY_ID[t] for t in args.tasks]
    # Schedule paired (Shared + Base) interleaved so head-to-head pairs finish together early
    jobs: list[tuple[EvalSpec, str, str]] = []
    for sp in selected_specs:
        jobs.append((sp, "base", sp.base_mode))
        jobs.append((sp, "shared", sp.shared_mode))

    lock = threading.Lock()
    running_jobs: set[str] = set()
    completed_episodes: dict[str, dict[str, Any]] = {}
    failed_jobs: dict[str, str] = {}

    def sync_status() -> None:
        with lock:
            st = {
                "updated_at": utc_now(),
                "total_jobs": len(jobs),
                "completed_count": len(completed_episodes),
                "running_jobs": sorted(running_jobs),
                "failed_jobs": dict(sorted(failed_jobs.items())),
                "completed_episodes": dict(sorted(completed_episodes.items())),
            }
            write_json_atomic(out_dir / "LIVE_OAI_EVAL_STATUS.json", st)
            (out_dir / "LIVE_OAI_COMPARISON.md").write_text(render_live_markdown(st), encoding="utf-8")

    def summarize_rep(rep: dict[str, Any], spec: EvalSpec, arm: str, mode: str, rpath: Path) -> dict[str, Any]:
        ct = rep.get("contention_telemetry") or {}
        dc = rep.get("dual_check_attribution") or rep.get("dual_check_snapshot") or {}
        old_sc = spec.old_base_score if arm == "base" else spec.old_shared_score
        old_p = spec.old_base_pass if arm == "base" else spec.old_shared_pass
        return {
            "task_id": spec.task_id,
            "arm": arm,
            "mode": mode,
            "stack_label": spec.stack_label,
            "model": rep.get("model"),
            "mean_score": float(rep["mean_score"]),
            "score_a": float(rep["score_a"]),
            "score_b": float(rep["score_b"]),
            "joint_pass": bool(rep["joint_pass"]),
            "old_mean_score": old_sc,
            "old_joint_pass": old_p,
            "delta_score": round(float(rep["mean_score"]) - old_sc, 4),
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
            "errors_a": (rep.get("grade") or {}).get("errors_a", []),
            "errors_b": (rep.get("grade") or {}).get("errors_b", []),
            "errors_joint": (rep.get("grade") or {}).get("errors_joint", []),
            "report_path": str(rpath),
        }

    def run_one(spec: EvalSpec, arm: str, mode: str) -> None:
        key = f"{spec.task_id}/{mode}"
        ep_out = out_dir / "episodes"
        ep_out.mkdir(parents=True, exist_ok=True)
        existing = find_report_json(ep_out, spec.task_id, mode)
        if existing is not None:
            try:
                rep = json.loads(existing.read_text(encoding="utf-8"))
                if "mean_score" in rep:
                    with lock:
                        completed_episodes[key] = summarize_rep(rep, spec, arm, mode, existing)
                    sync_status()
                    return
            except Exception:
                pass

        with lock:
            running_jobs.add(key)
        sync_status()

        log_f = logs_dir / f"{spec.task_id}_{mode}.log"
        env = os.environ.copy()
        env["PYTHONPATH"] = str(code_root)
        cmd = [
            str(args.python_bin), "-m", spec.runner_mod,
            "--mode", mode,
            "--gui-driver", "qwen_cua",
            "--out", str(ep_out),
            "--code-root", str(code_root),
            "--api-json", str(args.api_json.resolve()),
            "--codex-bin", str(args.codex_bin.resolve()),
            "--effort", args.effort,
            "--workers", "1",
            "--tasks", spec.task_id,
        ]
        last_err = ""
        for attempt in (1, 2):
            with log_f.open("a", encoding="utf-8") as lfh:
                lfh.write(f"\n=== [{utc_now()}] Attempt {attempt}: {' '.join(cmd)} ===\n")
                lfh.flush()
                cp = subprocess.run(cmd, cwd=str(code_root), env=env, stdout=lfh, stderr=subprocess.STDOUT, timeout=7800)
            rpath = find_report_json(ep_out, spec.task_id, mode)
            if cp.returncode == 0 and rpath is not None:
                rep = json.loads(rpath.read_text(encoding="utf-8"))
                with lock:
                    running_jobs.discard(key)
                    failed_jobs.pop(key, None)
                    completed_episodes[key] = summarize_rep(rep, spec, arm, mode, rpath)
                sync_status()
                return
            last_err = f"rc={cp.returncode} on attempt {attempt}"
            subprocess.run(
                [
                    "docker", "run", "--rm", "-v", f"{ep_out}:/ep",
                    spec.desktop_image, "bash", "-lc", f"rm -rf /ep/{spec.task_id}/{mode}*",
                ],
                capture_output=True,
                timeout=30,
            )
            time.sleep(5.0)

        with lock:
            running_jobs.discard(key)
            failed_jobs[key] = last_err
        sync_status()

    sync_status()
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = [pool.submit(run_one, sp, arm, mode) for sp, arm, mode in jobs]
        for fut in as_completed(futs):
            fut.result()
    sync_status()
    return 0 if not failed_jobs else 1


if __name__ == "__main__":
    raise SystemExit(main())
