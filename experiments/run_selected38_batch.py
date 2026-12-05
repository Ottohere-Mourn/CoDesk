"""Master 3-pass x 47-case multi-model batch orchestrator for codex/selected-23-cases on CPU15.

Features:
  - Strict non-copilot upstream route pinning for all 6 GPT models (`gpt-6.2-astra`,
    `gpt-6.2-sol`, `gpt-6-astra`, `gpt-6-sol`, `gpt-5.6-sol`, `gpt-6-luna`), plus
    `mai-code-2-flash` (`copilot-mai-code-2-flash`, the sole MAI route on the proxy).
  - Covers all 47 vetted benchmark cases across the canonical 3-Tier taxonomy (`SELECTED_47_IDS` =
    20 Tier-1 genuine collaboration cases + 3 Tier-2 unrelated OS contention cases + 24 Tier-3
    shared-software independent-output cases = 47 shared episodes per model per pass, or 987
    shared episodes across 7 models x 3 passes).
  - Integrates Dual-Check First-Submit Snapshot attribution (`first_submit_snapshot.tar.gz`,
    `first_submit_grade.json`, `dual_check_attribution.json`) to separate genuine final joint
    success from post-submit clobbering by the slower peer agent.
  - Pass-first scheduling (`pass_1` across all models -> `pass_2` -> `pass_3`) so a full
    cross-model comparison table is available after every pass.
  - Per-episode idempotent checkpointing & resume, automatic 1x retry on infrastructure
    failures, secret-free telemetry, and live `LIVE_BATCH_STATUS.json` + `LIVE_LEADERBOARD.md`.
"""
from __future__ import annotations

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
import datetime as dt
import json
import math
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import threading
import time
from typing import Any
import urllib.error
import urllib.request

from tasks.curated_23cases_v1.registry import (
    AC_IDS,
    AW_IDS,
    CURATED_8_IDS,
    DE_IDS,
    DISPATCH_POLICY_BY_ID,
    GF1_IDS,
    GF2_IDS,
    NF1_IDS,
    NF2_IDS,
    NF3_IDS,
    OMNI_IDS,
    SELECTED_38_IDS,
    SELECTED_47_IDS,
)


@dataclass(frozen=True)
class ModelSpec:
    model: str
    upstream_model: str
    route_tier: str
    is_sol_family: bool = False

    @property
    def slug(self) -> str:
        return self.model.replace(".", "_")


DEFAULT_MODEL_SPECS: tuple[ModelSpec, ...] = (
    ModelSpec("gpt-6.2-astra", "gpt-6.2-astra", "non-copilot-standard", False),
    ModelSpec("gpt-6.2-sol", "gpt-6.2-sol", "non-copilot-standard", True),
    ModelSpec("gpt-6-astra", "substrate-gpt-6-astra", "non-copilot-substrate", False),
    ModelSpec("gpt-6-sol", "substrate-gpt-6-sol", "non-copilot-substrate", True),
    ModelSpec("gpt-5.6-sol", "gpt-5.6-sol", "non-copilot-standard", True),
    ModelSpec("gpt-6-luna", "substrate-gpt-6-luna", "non-copilot-substrate", False),
    ModelSpec("mai-code-2-flash", "copilot-mai-code-2-flash", "copilot-only-mai", False),
)

MODEL_SPEC_BY_NAME: dict[str, ModelSpec] = {m.model: m for m in DEFAULT_MODEL_SPECS}


@dataclass(frozen=True)
class SuiteSpec:
    key: str
    module: str
    task_ids: tuple[str, ...]
    base_mode: str
    shared_mode: str
    desktop_image: str
    style: str  # "curated8", "standard", "gdpx"


SUITE_SPECS: tuple[SuiteSpec, ...] = (
    SuiteSpec(
        key="ec_v1",
        module="experiments.exam_contention_v1",
        task_ids=("EC-01", "EC-03"),
        base_mode="seq_ab",
        shared_mode="shared",
        desktop_image="paragui/astra-recording-desktop:20261113",
        style="ec_v1",
    ),
    SuiteSpec(
        key="rbs_v1",
        module="experiments.rb_osw2_synth_v1",
        task_ids=("RBS-06",),
        base_mode="isolated",
        shared_mode="shared",
        desktop_image="paragui/qwen-cua-desktop:20261120",
        style="standard",
    ),
    SuiteSpec(
        key="rbs_v2",
        module="experiments.rb_osw2_synth_v2",
        task_ids=("RBS2-06",),
        base_mode="isolated",
        shared_mode="shared",
        desktop_image="paragui/qwen-cua-desktop:20261120",
        style="standard",
    ),
    SuiteSpec(
        key="rbs_v3",
        module="experiments.rb_osw2_synth_v3",
        task_ids=("RBS3-04", "RBS3-05", "RBS3-02", "RBS3-01"),
        base_mode="isolated",
        shared_mode="shared",
        desktop_image="paragui/qwen-cua-desktop:20261120",
        style="standard",
    ),
    SuiteSpec(
        key="aw_v1",
        module="experiments.authentic_workstation_v1",
        task_ids=AW_IDS,
        base_mode="isolated",
        shared_mode="shared",
        desktop_image="paragui/qwen-cua-desktop:20261120",
        style="standard",
    ),
    SuiteSpec(
        key="nf_v1",
        module="experiments.novel_frontier_v1",
        task_ids=NF1_IDS,
        base_mode="isolated",
        shared_mode="shared",
        desktop_image="paragui/qwen-cua-desktop:20261120",
        style="standard",
    ),
    SuiteSpec(
        key="nf_v2",
        module="experiments.novel_frontier_v2",
        task_ids=NF2_IDS,
        base_mode="isolated",
        shared_mode="shared",
        desktop_image="paragui/qwen-cua-desktop:20261120",
        style="standard",
    ),
    SuiteSpec(
        key="nf_v3",
        module="experiments.novel_frontier_v3",
        task_ids=NF3_IDS,
        base_mode="isolated",
        shared_mode="shared",
        desktop_image="paragui/qwen-cua-desktop:20261128-pro",
        style="standard",
    ),
    SuiteSpec(
        key="gdpx_v1",
        module="experiments.gdpx_frontier_v1",
        task_ids=GF1_IDS,
        base_mode="isolated",
        shared_mode="shared",
        desktop_image="paragui/gdpx-frontier-desktop:20261127",
        style="gdpx",
    ),
    SuiteSpec(
        key="gdpx_v2",
        module="experiments.gdpx_frontier_v2",
        task_ids=GF2_IDS,
        base_mode="isolated",
        shared_mode="shared",
        desktop_image="paragui/gdpx-frontier-desktop:20261127-v2",
        style="gdpx",
    ),
    SuiteSpec(
        key="ac_v1",
        module="experiments.authentic_collab_v1",
        task_ids=AC_IDS,
        base_mode="dual_desktop",
        shared_mode="shared_desktop",
        desktop_image="paragui/qwen-cua-desktop:20261120",
        style="standard",
    ),
    SuiteSpec(
        key="de_v1",
        module="experiments.domain_expansion_v1",
        task_ids=DE_IDS,
        base_mode="isolated",
        shared_mode="shared",
        desktop_image="paragui/domain-expansion-desktop:20261203",
        style="standard",
    ),
    SuiteSpec(
        key="omni_w3",
        module="experiments.omni_games_v1",
        task_ids=OMNI_IDS,
        base_mode="isolated",
        shared_mode="shared",
        desktop_image="paragui/omni-games-desktop:20261201",
        style="standard",
    ),
)

REQUIRED_DOCKER_IMAGES: tuple[str, ...] = (
    "paragui/codex-sandbox:20261113",
    "paragui/astra-recording-desktop:20261113",
    "paragui/qwen-cua-desktop:20261120",
    "paragui/qwen-cua-desktop:20261128-pro",
    "paragui/gdpx-frontier-desktop:20261127",
    "paragui/gdpx-frontier-desktop:20261127-v2",
    "paragui/domain-expansion-desktop:20261203",
    "paragui/omni-games-desktop:20261201",
)

SUITE_BY_TASK_ID: dict[str, SuiteSpec] = {
    tid: suite for suite in SUITE_SPECS for tid in suite.task_ids
}
assert set(SUITE_BY_TASK_ID.keys()) == set(SELECTED_47_IDS), "Suite map must cover all 47 selected cases"


@dataclass(frozen=True)
class EpisodeJob:
    pass_idx: int
    model_spec: ModelSpec
    suite: SuiteSpec
    task_id: str
    mode: str
    arm_kind: str  # "base" or "shared"

    @property
    def job_key(self) -> str:
        return f"pass_{self.pass_idx}/{self.model_spec.model}/{self.task_id}/{self.mode}"


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def write_json_atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def read_json_safe(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        val = json.loads(path.read_text(encoding="utf-8"))
        return val if isinstance(val, dict) else None
    except Exception:
        return None


def materialize_model_api_files(
    base_api_json: Path,
    api_out_dir: Path,
    models: list[ModelSpec],
    effort: str = "high",
) -> dict[str, Path]:
    raw = json.loads(base_api_json.read_text(encoding="utf-8"))
    base_url = str(raw["base_url"]).strip()
    api_key = str(raw["api_key"]).strip()
    if not base_url or not api_key:
        raise ValueError("base_api_json must contain non-empty base_url and api_key")

    api_out_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(api_out_dir, 0o700)
    out_map: dict[str, Path] = {}
    for spec in models:
        doc: dict[str, Any] = {
            "base_url": base_url,
            "api_key": api_key,
            "model": spec.model,
            "reasoning_effort": effort,
            "upstream_model": spec.upstream_model,
        }
        if spec.is_sol_family:
            doc["upstream_model_sol"] = spec.upstream_model
        target = api_out_dir / f"{spec.slug}-api.json"
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(target)
        out_map[spec.model] = target
    return out_map


def suite_out_dir(out_root: Path, job: EpisodeJob) -> Path:
    return out_root / f"pass_{job.pass_idx}" / job.model_spec.slug


def episode_cond_dir(out_root: Path, job: EpisodeJob) -> Path:
    s_out = suite_out_dir(out_root, job)
    return s_out / job.task_id / f"{job.mode}_{job.model_spec.slug}"


def inspect_completed_episode(out_root: Path, job: EpisodeJob) -> dict[str, Any] | None:
    cdir = episode_cond_dir(out_root, job)
    if not cdir.is_dir():
        return None
    candidates = ["report.json", "episode_report.json", "episode_result.json"]
    rep: dict[str, Any] | None = None
    used_file: Path | None = None
    for name in candidates:
        cand = cdir / name
        data = read_json_safe(cand)
        if data is not None and "joint_pass" in data and (
            "mean_score" in data
            or ("pass_a" in data and "pass_b" in data)
            or "mean_score" in (data.get("grade") or {})
        ):
            rep = data
            used_file = cand
            break
    if rep is None or used_file is None:
        return None

    # Ensure report.json mirror exists for uniform downstream loading
    canonical = cdir / "report.json"
    if not canonical.is_file() and used_file != canonical:
        try:
            shutil.copyfile(used_file, canonical)
        except OSError:
            pass

    grade = rep.get("grade") or {}
    score_a = rep.get("score_a", grade.get("score_a"))
    score_b = rep.get("score_b", grade.get("score_b"))
    if score_a is None and "pass_a" in rep:
        score_a = 1.0 if rep["pass_a"] else 0.0
    if score_b is None and "pass_b" in rep:
        score_b = 1.0 if rep["pass_b"] else 0.0
    raw_mean = rep.get("mean_score", grade.get("mean_score"))
    if raw_mean is None:
        raw_mean = round(0.5 * (float(score_a or 0.0) + float(score_b or 0.0)), 4)
    dual_check = rep.get("dual_check_snapshot")
    if not isinstance(dual_check, dict):
        dual_check = read_json_safe(cdir / "dual_check_attribution.json")
    pol = DISPATCH_POLICY_BY_ID.get(job.task_id)
    snap_ok = bool(isinstance(dual_check, dict) and dual_check.get("snapshot_available"))
    return {
        "pass_idx": job.pass_idx,
        "model": job.model_spec.model,
        "upstream_model": job.model_spec.upstream_model,
        "route_tier": job.model_spec.route_tier,
        "suite": job.suite.key,
        "task_id": job.task_id,
        "conflict_tier": rep.get("conflict_tier") or (pol.conflict_tier if pol else "unknown"),
        "dispatch_archetype": rep.get("dispatch_archetype") or (pol.dispatch_archetype if pol else "unknown"),
        "mode": job.mode,
        "arm_kind": job.arm_kind,
        "mean_score": float(raw_mean),
        "score_a": float(score_a) if score_a is not None else None,
        "score_b": float(score_b) if score_b is not None else None,
        "joint_pass": bool(rep["joint_pass"]),
        "dual_snapshot_available": snap_ok,
        "clobbered_by_later_agent": bool(dual_check.get("clobbered_by_later_agent")) if snap_ok and isinstance(dual_check, dict) else None,
        "first_agent_score_delta": float(dual_check.get("first_agent_score_delta", 0.0)) if snap_ok and isinstance(dual_check, dict) else None,
        "individual_submit_time_both_pass": bool(dual_check.get("individual_submit_time_both_pass")) if snap_ok and isinstance(dual_check, dict) else None,
        "wall_seconds": rep.get("wall_seconds"),
        "cond_dir": str(cdir),
    }


def build_episode_command(
    job: EpisodeJob,
    out_root: Path,
    code_root: Path,
    api_json_path: Path,
    codex_bin: Path,
    effort: str,
    python_bin: str = sys.executable,
) -> list[str]:
    s_out = suite_out_dir(out_root, job)
    if job.suite.style == "ec_v1":
        return [
            python_bin, "-u", "-m", job.suite.module,
            "--mode", job.mode,
            "--effort", effort,
            "--api-json", str(api_json_path),
            "--codex-bin", str(codex_bin),
            "--code-root", str(code_root),
            "--out", str(s_out),
            "--workers", "1",
            "--tasks", job.task_id,
        ]
    return [
        python_bin, "-u", "-m", job.suite.module,
        "--mode", job.mode,
        "--gui-driver", "qwen_cua",
        "--effort", effort,
        "--api-json", str(api_json_path),
        "--codex-bin", str(codex_bin),
        "--code-root", str(code_root),
        "--out", str(s_out),
        "--workers", "1",
        "--tasks", job.task_id,
    ]


def build_job_plan(
    passes: list[int],
    models: list[ModelSpec],
    task_filter: set[str] | None,
    modes_choice: str,
) -> list[EpisodeJob]:
    jobs: list[EpisodeJob] = []
    for p_idx in passes:
        for suite in SUITE_SPECS:
            for tid in suite.task_ids:
                if task_filter is not None and tid not in task_filter:
                    continue
                if modes_choice in ("both", "base_only"):
                    for m_spec in models:
                        jobs.append(EpisodeJob(p_idx, m_spec, suite, tid, suite.base_mode, "base"))
                if modes_choice in ("both", "shared_only"):
                    for m_spec in models:
                        jobs.append(EpisodeJob(p_idx, m_spec, suite, tid, suite.shared_mode, "shared"))
    return jobs


def run_preflight(
    api_files: dict[str, Path],
    models: list[ModelSpec],
    codex_bin: Path,
    skip_docker_check: bool = False,
) -> dict[str, Any]:
    if not codex_bin.is_file():
        raise RuntimeError(f"Missing codex binary: {codex_bin}")

    missing_images: list[str] = []
    if not skip_docker_check:
        cp = subprocess.run(
            ["docker", "images", "--format", "{{.Repository}}:{{.Tag}}"],
            check=True,
            capture_output=True,
            text=True,
            timeout=25,
        )
        present = set(cp.stdout.splitlines())
        missing_images = [img for img in REQUIRED_DOCKER_IMAGES if img not in present]
        if missing_images:
            raise RuntimeError(f"Missing required Docker images on host: {missing_images}")

    png_1x1 = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    probe_results: dict[str, Any] = {}

    def _probe_one(spec: ModelSpec) -> tuple[str, dict[str, Any]]:
        cfg = json.loads(api_files[spec.model].read_text(encoding="utf-8"))
        url = cfg["base_url"].rstrip("/") + "/responses"
        payload = {
            "model": spec.upstream_model,
            "stream": True,
            "reasoning": {"effort": cfg.get("reasoning_effort", "high")},
            "input": [
                {
                    "role": "user",
                    "content": [
                        {"type": "input_text", "text": "Reply with OK."},
                        {"type": "input_image", "image_url": png_1x1},
                    ],
                }
            ],
            "tools": [
                {
                    "type": "function",
                    "name": "noop",
                    "description": "no-op",
                    "parameters": {"type": "object", "properties": {}},
                }
            ],
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {cfg['api_key']}",
                "Content-Type": "application/json",
                "Accept": "text/event-stream",
            },
        )
        t0 = time.monotonic()
        with urllib.request.urlopen(req, timeout=45) as resp:
            seen_model = None
            got_event = False
            for raw_ln in resp:
                ln = raw_ln.decode("utf-8", errors="replace").strip()
                if not ln.startswith("data:"):
                    continue
                data_str = ln[5:].strip()
                if not data_str or data_str == "[DONE]":
                    continue
                ev = json.loads(data_str)
                if ev.get("type") == "error" or ev.get("error"):
                    raise RuntimeError(f"SSE error for {spec.model} ({spec.upstream_model}): {ev.get('error') or ev}")
                if (ev.get("response") or {}).get("model"):
                    seen_model = ev["response"]["model"]
                if ev.get("type") in ("response.output_item.done", "response.completed"):
                    got_event = True
                    break
        return spec.model, {
            "ok": True,
            "logical_model": spec.model,
            "upstream_model": spec.upstream_model,
            "route_tier": spec.route_tier,
            "upstream_reported_model": seen_model,
            "got_terminal_or_item": got_event,
            "latency_seconds": round(time.monotonic() - t0, 2),
        }

    with ThreadPoolExecutor(max_workers=min(7, max(1, len(models)))) as pool:
        for mod_name, info in pool.map(_probe_one, models):
            probe_results[mod_name] = info

    return {
        "checked_utc": utc_now_iso(),
        "codex_bin": str(codex_bin),
        "docker_images_verified": not skip_docker_check,
        "models": probe_results,
    }


def summarize_records(
    records: dict[str, dict[str, Any]],
    active_jobs: set[str],
    failed_jobs: dict[str, str],
    total_jobs: int,
    passes: list[int],
    models: list[ModelSpec],
    modes_choice: str = "shared_only",
) -> tuple[dict[str, Any], str]:
    by_model: dict[str, Any] = {}
    shared_only = modes_choice == "shared_only"
    n_cases = len(SUITE_BY_TASK_ID)
    per_model_target = total_jobs // max(1, len(models)) if total_jobs > 0 else len(passes) * (n_cases if shared_only else 2 * n_cases)
    md_lines = [
        f"# CoDesk Selected-{n_cases} Batch Evaluation — Live Leaderboard (Shared Only, Dual-Check Snapshot)"
        if shared_only
        else f"# CoDesk Selected-{n_cases} Batch Evaluation — Live Leaderboard",
        "",
        f"- **Updated (UTC)**: `{utc_now_iso()}`",
        f"- **Progress**: `{len(records)} / {total_jobs}` completed (`{round(100.0 * len(records) / max(1, total_jobs), 2)}%`), "
        f"`{len(active_jobs)}` active, `{len(failed_jobs)}` failed",
        "",
    ]
    if shared_only:
        md_lines.extend(
            [
                "| Model | Upstream Route | Shared Done | P1 / P2 / P3 | Shared Score (mean±sd) | Shared Pass% (1.0) | SubmitBothPass% | Clobbered / Snap |",
                "|---|---|---:|---:|---:|---:|---:|---:|",
            ]
        )
    else:
        md_lines.extend(
            [
                "| Model | Upstream Route | Pass Progress | Base Score (mean±sd) | Shared Score (mean±sd) | Base Pass% (1.0) | Shared Pass% (1.0) |",
                "|---|---|---:|---:|---:|---:|---:|",
            ]
        )

    for spec in models:
        pass_stats: dict[str, Any] = {}
        base_pass_means: list[float] = []
        shrd_pass_means: list[float] = []
        base_pass_rates: list[float] = []
        shrd_pass_rates: list[float] = []
        submit_both_rates: list[float] = []
        done_for_model = 0
        total_snap_eval = 0
        total_clobbered = 0
        pass_counts_str: list[str] = []

        for p_idx in passes:
            b_rows = [
                r for r in records.values()
                if r["model"] == spec.model and r["pass_idx"] == p_idx and r["arm_kind"] == "base"
            ]
            s_rows = [
                r for r in records.values()
                if r["model"] == spec.model and r["pass_idx"] == p_idx and r["arm_kind"] == "shared"
            ]
            snap_rows = [r for r in s_rows if r.get("dual_snapshot_available")]
            clob_cnt = sum(1 for r in snap_rows if r.get("clobbered_by_later_agent"))
            total_snap_eval += len(snap_rows)
            total_clobbered += clob_cnt
            done_for_model += len(s_rows) if shared_only else (len(b_rows) + len(s_rows))
            pass_counts_str.append(str(len(s_rows)))
            b_mean = round(sum(x["mean_score"] for x in b_rows) / len(b_rows), 4) if b_rows else None
            s_mean = round(sum(x["mean_score"] for x in s_rows) / len(s_rows), 4) if s_rows else None
            b_pr = round(100.0 * sum(1 for x in b_rows if x["joint_pass"]) / len(b_rows), 2) if b_rows else None
            s_pr = round(100.0 * sum(1 for x in s_rows if x["joint_pass"]) / len(s_rows), 2) if s_rows else None
            sub_pr = (
                round(100.0 * sum(1 for x in snap_rows if x.get("individual_submit_time_both_pass")) / len(snap_rows), 2)
                if snap_rows
                else None
            )
            if len(b_rows) > 0:
                base_pass_means.append(b_mean)  # type: ignore[arg-type]
                base_pass_rates.append(b_pr)  # type: ignore[arg-type]
            if len(s_rows) > 0:
                shrd_pass_means.append(s_mean)  # type: ignore[arg-type]
                shrd_pass_rates.append(s_pr)  # type: ignore[arg-type]
            if sub_pr is not None:
                submit_both_rates.append(sub_pr)
            pass_stats[f"pass_{p_idx}"] = {
                "base_done": len(b_rows),
                "shared_done": len(s_rows),
                "base_mean_score": b_mean,
                "shared_mean_score": s_mean,
                "base_joint_pass_pct": b_pr,
                "shared_joint_pass_pct": s_pr,
                "dual_snapshot_evaluated": len(snap_rows),
                "clobbered_by_later_agent_count": clob_cnt,
                "submit_time_both_pass_pct": sub_pr,
            }

        def _fmt_msd(vals: list[float], is_pct: bool = False) -> str:
            if not vals:
                return "—"
            m = statistics.mean(vals)
            sd = statistics.stdev(vals) if len(vals) >= 2 else 0.0
            if is_pct:
                return f"{m:.1f}% ± {sd:.1f}%"
            return f"{m:.4f} ± {sd:.4f}"

        all_shared_for_model = [
            r for r in records.values()
            if r["model"] == spec.model and r["arm_kind"] == "shared"
        ]
        tier_stats: dict[str, Any] = {}
        for t_key in (
            "tier1_genuine_collaboration",
            "tier2_unrelated_os_contention",
            "tier3_partial_shared_software",
        ):
            t_rows = [r for r in all_shared_for_model if r.get("conflict_tier") == t_key]
            tier_stats[t_key] = {
                "done": len(t_rows),
                "mean_score": round(sum(x["mean_score"] for x in t_rows) / len(t_rows), 4) if t_rows else None,
                "joint_pass_pct": round(100.0 * sum(1 for x in t_rows if x["joint_pass"]) / len(t_rows), 2) if t_rows else None,
            }

        by_model[spec.model] = {
            "upstream_model": spec.upstream_model,
            "route_tier": spec.route_tier,
            "episodes_done": done_for_model,
            "dual_snapshot_evaluated": total_snap_eval,
            "clobbered_by_later_agent_count": total_clobbered,
            "tiers": tier_stats,
            "passes": pass_stats,
        }
        if shared_only:
            md_lines.append(
                f"| `{spec.model}` | `{spec.upstream_model}` | `{done_for_model}/{per_model_target}` | "
                f"`{' / '.join(pass_counts_str)}` | `{_fmt_msd(shrd_pass_means)}` | `{_fmt_msd(shrd_pass_rates, True)}` | "
                f"`{_fmt_msd(submit_both_rates, True)}` | `{total_clobbered}/{total_snap_eval}` |"
            )
        else:
            md_lines.append(
                f"| `{spec.model}` | `{spec.upstream_model}` | `{done_for_model}/{per_model_target}` | "
                f"`{_fmt_msd(base_pass_means)}` | `{_fmt_msd(shrd_pass_means)}` | "
                f"`{_fmt_msd(base_pass_rates, True)}` | `{_fmt_msd(shrd_pass_rates, True)}` |"
            )

    status_doc = {
        "updated_utc": utc_now_iso(),
        "modes": modes_choice,
        "completed_episodes": len(records),
        "total_episodes": total_jobs,
        "active_count": len(active_jobs),
        "active_jobs": sorted(active_jobs),
        "failed_count": len(failed_jobs),
        "failed_jobs": dict(sorted(failed_jobs.items())),
        "models": by_model,
    }
    return status_doc, "\n".join(md_lines) + "\n"


def parse_models_arg(raw_models: str) -> list[ModelSpec]:
    if raw_models.strip().lower() == "all":
        return list(DEFAULT_MODEL_SPECS)
    out: list[ModelSpec] = []
    for tok in (x.strip() for x in raw_models.split(",") if x.strip()):
        if tok not in MODEL_SPEC_BY_NAME:
            raise ValueError(f"Unknown model {tok!r}; choices: {list(MODEL_SPEC_BY_NAME)}")
        out.append(MODEL_SPEC_BY_NAME[tok])
    if not out:
        raise ValueError("No models selected")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out-root", type=Path, required=True, help="Root output directory for the 3-pass batch")
    ap.add_argument("--code-root", type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument("--base-api-json", type=Path, required=True, help="Existing protected API JSON with base_url + api_key")
    ap.add_argument("--api-out-dir", type=Path, required=True, help="Protected directory for per-model API JSON files")
    ap.add_argument("--codex-bin", type=Path, default=Path("/home/yuke/data/paraGUI/runtime/codex/codex"))
    ap.add_argument("--models", default="all", help="Comma-separated model names or 'all'")
    ap.add_argument("--passes", default="1,2,3", help="Comma-separated pass numbers (default: 1,2,3)")
    ap.add_argument("--tasks", default="all", help="Comma-separated task IDs, 'selected38', or 'all' (47 selected cases)")
    ap.add_argument("--modes", choices=("both", "shared_only", "base_only"), default="shared_only")
    ap.add_argument("--effort", default="high")
    ap.add_argument("--workers", type=int, default=8, help="Max concurrent episodes on CPU15")
    ap.add_argument("--per-model-max-parallel", type=int, default=2, help="Max concurrent episodes per model")
    ap.add_argument("--gpt62sol-max-parallel", type=int, default=1, help="Max concurrent episodes for capacity-constrained gpt-6.2-sol")
    ap.add_argument("--episode-hard-timeout", type=int, default=16200, help="Outer subprocess anti-hang timeout (seconds)")
    ap.add_argument("--preflight-only", action="store_true")
    ap.add_argument("--skip-preflight", action="store_true")
    ap.add_argument("--status-only", action="store_true")
    ap.add_argument("--status-prefix", default="", help="Optional prefix for LIVE_BATCH_STATUS / LIVE_LEADERBOARD filenames")
    args = ap.parse_args(argv)

    out_root = args.out_root.resolve()
    code_root = args.code_root.resolve()
    models = parse_models_arg(args.models)
    passes = [int(x.strip()) for x in args.passes.split(",") if x.strip()]
    task_filter: set[str] | None = None
    raw_tasks = args.tasks.strip()
    if raw_tasks.lower() == "selected38":
        task_filter = set(SELECTED_38_IDS)
    elif raw_tasks.lower() != "all":
        task_filter = {t.strip() for t in args.tasks.split(",") if t.strip()}
        unknown = task_filter - set(SELECTED_47_IDS)
        if unknown:
            raise ValueError(f"Unknown task IDs outside SELECTED_47_IDS: {sorted(unknown)}")

    jobs = build_job_plan(passes, models, task_filter, args.modes)
    out_root.mkdir(parents=True, exist_ok=True)

    records: dict[str, dict[str, Any]] = {}
    pending_jobs: list[EpisodeJob] = []
    for j in jobs:
        done_rec = inspect_completed_episode(out_root, j)
        if done_rec is not None:
            records[j.job_key] = done_rec
        else:
            pending_jobs.append(j)

    status_json_name = f"{args.status_prefix}LIVE_BATCH_STATUS.json"
    board_md_name = f"{args.status_prefix}LIVE_LEADERBOARD.md"

    if args.status_only:
        st_doc, md_txt = summarize_records(records, set(), {}, len(jobs), passes, models, args.modes)
        write_json_atomic(out_root / status_json_name, st_doc)
        write_text_atomic(out_root / board_md_name, md_txt)
        print(md_txt, flush=True)
        return 0

    api_files = materialize_model_api_files(args.base_api_json.resolve(), args.api_out_dir.resolve(), models, effort=args.effort)
    if not args.skip_preflight:
        pf = run_preflight(api_files, models, args.codex_bin.resolve())
        write_json_atomic(out_root / "PREFLIGHT_VERIFIED.json", pf)
        print(f"PREFLIGHT_OK: verified {len(models)} models & all required Docker images.", flush=True)
        if args.preflight_only:
            return 0

    lock = threading.Lock()
    sched_cv = threading.Condition(lock)
    active_jobs: set[str] = set()
    active_by_model: dict[str, int] = {m.model: 0 for m in models}
    failed_jobs: dict[str, str] = {}
    log_dir = out_root / "job_logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    episodes_jsonl = out_root / "episodes.jsonl"

    def _model_cap(m_name: str) -> int:
        if m_name == "gpt-6.2-sol":
            return max(1, int(args.gpt62sol_max_parallel))
        return max(1, int(args.per_model_max_parallel))

    def _flush_live_status() -> None:
        st_doc, md_txt = summarize_records(records, active_jobs, failed_jobs, len(jobs), passes, models, args.modes)
        write_json_atomic(out_root / status_json_name, st_doc)
        write_text_atomic(out_root / board_md_name, md_txt)

    with lock:
        _flush_live_status()
    print(
        f"BATCH_START: modes={args.modes} total={len(jobs)} already_done={len(records)} "
        f"pending={len(pending_jobs)} workers={args.workers} "
        f"per_model_cap={args.per_model_max_parallel} gpt62sol_cap={args.gpt62sol_max_parallel}",
        flush=True,
    )

    def _run_job(job: EpisodeJob) -> None:
        already = inspect_completed_episode(out_root, job)
        if already is not None:
            with lock:
                active_jobs.discard(job.job_key)
                active_by_model[job.model_spec.model] = max(0, active_by_model.get(job.model_spec.model, 1) - 1)
                failed_jobs.pop(job.job_key, None)
                records[job.job_key] = already
                _flush_live_status()
                sched_cv.notify_all()
            return
        cmd = build_episode_command(
            job=job,
            out_root=out_root,
            code_root=code_root,
            api_json_path=api_files[job.model_spec.model],
            codex_bin=args.codex_bin.resolve(),
            effort=args.effort,
        )
        env = dict(os.environ)
        env["PYTHONPATH"] = str(code_root) + (":" + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        jlog = log_dir / f"p{job.pass_idx}_{job.model_spec.slug}_{job.task_id}_{job.mode}.log"
        cdir = episode_cond_dir(out_root, job)
        last_err = ""
        for attempt in (1, 2):
            if cdir.exists() and inspect_completed_episode(out_root, job) is None:
                subprocess.run(
                    ["docker", "run", "--rm", "--network", "none", "-v", f"{cdir.parent}:/clean", "alpine:latest", "rm", "-rf", f"/clean/{cdir.name}"],
                    capture_output=True,
                    timeout=30,
                )
                shutil.rmtree(cdir, ignore_errors=True)
            t0 = time.monotonic()
            try:
                with jlog.open("a", encoding="utf-8") as lf:
                    lf.write(f"\n=== ATTEMPT {attempt} @ {utc_now_iso()} ===\n")
                    lf.flush()
                    cp = subprocess.run(
                        cmd,
                        cwd=str(code_root),
                        env=env,
                        stdin=subprocess.DEVNULL,
                        stdout=lf,
                        stderr=subprocess.STDOUT,
                        timeout=args.episode_hard_timeout,
                    )
                rec = inspect_completed_episode(out_root, job)
                if rec is not None:
                    with lock:
                        active_jobs.discard(job.job_key)
                        active_by_model[job.model_spec.model] = max(0, active_by_model.get(job.model_spec.model, 1) - 1)
                        failed_jobs.pop(job.job_key, None)
                        records[job.job_key] = rec
                        with episodes_jsonl.open("a", encoding="utf-8") as ef:
                            ef.write(json.dumps({**rec, "finished_utc": utc_now_iso(), "attempt": attempt}) + "\n")
                        _flush_live_status()
                        sched_cv.notify_all()
                    print(
                        f"EPISODE_DONE [{len(records)}/{len(jobs)}] {job.job_key}: "
                        f"mean={rec['mean_score']:.4f} joint_pass={rec['joint_pass']} ({round(time.monotonic()-t0,1)}s)",
                        flush=True,
                    )
                    return
                last_err = f"rc={cp.returncode} without valid report"
            except subprocess.TimeoutExpired:
                last_err = f"hard_timeout_{args.episode_hard_timeout}s"
            except Exception as exc:
                last_err = f"{type(exc).__name__}: {exc}"
            time.sleep(5.0)

        with lock:
            active_jobs.discard(job.job_key)
            active_by_model[job.model_spec.model] = max(0, active_by_model.get(job.model_spec.model, 1) - 1)
            failed_jobs[job.job_key] = last_err
            _flush_live_status()
            sched_cv.notify_all()
        print(f"EPISODE_FAIL {job.job_key}: {last_err}", flush=True)

    queue_list = list(pending_jobs)

    def _worker_loop() -> None:
        while True:
            chosen: EpisodeJob | None = None
            with sched_cv:
                while True:
                    if not queue_list:
                        return
                    for idx, cand_job in enumerate(queue_list):
                        m_name = cand_job.model_spec.model
                        if active_by_model.get(m_name, 0) < _model_cap(m_name):
                            chosen = queue_list.pop(idx)
                            active_jobs.add(chosen.job_key)
                            active_by_model[m_name] = active_by_model.get(m_name, 0) + 1
                            _flush_live_status()
                            break
                    if chosen is not None:
                        break
                    sched_cv.wait(timeout=5.0)
            _run_job(chosen)

    workers = [threading.Thread(target=_worker_loop, daemon=True) for _ in range(max(1, args.workers))]
    for t in workers:
        t.start()
    for t in workers:
        t.join()

    with lock:
        _flush_live_status()
    print(f"BATCH_FINISHED: completed={len(records)}/{len(jobs)} failed={len(failed_jobs)}", flush=True)
    return 0 if not failed_jobs else 1


if __name__ == "__main__":
    raise SystemExit(main())
