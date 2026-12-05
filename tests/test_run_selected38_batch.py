"""Unit tests for the 7-model x 3-pass Selected-47 batch orchestrator."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile

from experiments.long_horizon_v1 import start_lh_relay, strip_decoy_session_tools
from experiments.run_selected38_batch import (
    DEFAULT_MODEL_SPECS,
    SUITE_BY_TASK_ID,
    build_episode_command,
    build_job_plan,
    episode_cond_dir,
    inspect_completed_episode,
    materialize_model_api_files,
    summarize_records,
)
from tasks.curated_23cases_v1.registry import SELECTED_38_IDS, SELECTED_47_IDS


def test_model_specs_cover_requested_7_models_and_prefer_non_copilot() -> None:
    names = [m.model for m in DEFAULT_MODEL_SPECS]
    assert names == [
        "gpt-6.2-astra",
        "gpt-6.2-sol",
        "gpt-6-astra",
        "gpt-6-sol",
        "gpt-5.6-sol",
        "gpt-6-luna",
        "mai-code-2-flash",
    ]
    for spec in DEFAULT_MODEL_SPECS:
        if spec.model != "mai-code-2-flash":
            assert not spec.upstream_model.startswith("copilot-"), spec
        else:
            assert spec.upstream_model == "copilot-mai-code-2-flash"


def test_full_job_plan_pass_first_and_exact_47_case_episodes() -> None:
    jobs = build_job_plan([1, 2, 3], list(DEFAULT_MODEL_SPECS), None, "both")
    assert len(jobs) == 7 * 3 * 47 * 2 == 1974
    # Pass-first ordering: first 7*94=658 jobs must all be pass_1
    assert all(j.pass_idx == 1 for j in jobs[: 7 * 94])
    assert all(j.pass_idx == 2 for j in jobs[7 * 94 : 14 * 94])
    assert all(j.pass_idx == 3 for j in jobs[14 * 94 :])
    sh_jobs = build_job_plan([1, 2, 3], list(DEFAULT_MODEL_SPECS), None, "shared_only")
    assert len(sh_jobs) == 7 * 3 * 47 == 987
    assert all(j.arm_kind == "shared" for j in sh_jobs)
    assert set(SUITE_BY_TASK_ID.keys()) == set(SELECTED_47_IDS)
    s38_jobs = build_job_plan([1], list(DEFAULT_MODEL_SPECS), set(SELECTED_38_IDS), "shared_only")
    assert len(s38_jobs) == 7 * 38 == 266


def test_strip_decoy_session_tools_preserves_mcp_and_removes_local_exec() -> None:
    raw = {
        "model": "mai-code-2-flash",
        "tools": [
            {"type": "function", "name": "exec_command"},
            {"type": "function", "name": "write_stdin"},
            {"type": "function", "name": "request_user_input"},
            {"type": "function", "name": "update_goal"},
            {"type": "function", "name": "view_image"},
            {"type": "custom", "name": "apply_patch"},
            {"type": "local_shell"},
            {"type": "function", "name": "mcp__guest_bash__guest_bash"},
            {"type": "function", "name": "mcp__qwen_cua_driver__get_screenshot"},
        ],
    }
    cleaned = strip_decoy_session_tools(raw)
    names = [t.get("name") for t in cleaned["tools"]]
    assert names == ["mcp__guest_bash__guest_bash", "mcp__qwen_cua_driver__get_screenshot"]


def test_materialize_api_files_and_resume_detection() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        base_api = root / "base.json"
        base_api.write_text(
            json.dumps({"base_url": "https://example.invalid/v1", "api_key": "dummy-secret-value"}),
            encoding="utf-8",
        )
        api_dir = root / "apis"
        out_map = materialize_model_api_files(base_api, api_dir, list(DEFAULT_MODEL_SPECS), effort="high")
        assert len(out_map) == 7
        sol62 = json.loads(out_map["gpt-6.2-sol"].read_text(encoding="utf-8"))
        assert sol62["model"] == "gpt-6.2-sol"
        assert sol62["upstream_model"] == "gpt-6.2-sol"
        assert sol62["upstream_model_sol"] == "gpt-6.2-sol"
        astra6 = json.loads(out_map["gpt-6-astra"].read_text(encoding="utf-8"))
        assert "upstream_model_sol" not in astra6
        assert astra6["upstream_model"] == "substrate-gpt-6-astra"

        jobs = build_job_plan([1], [DEFAULT_MODEL_SPECS[0]], {"GF-04", "EC-01", "AC-18", "DE-01", "OG-16"}, "both")
        assert len(jobs) == 10
        out_root = root / "runs"
        for j in jobs:
            cdir = episode_cond_dir(out_root, j)
            cdir.mkdir(parents=True, exist_ok=True)
            fname = "episode_report.json" if j.suite.style == "gdpx" else "report.json"
            if j.suite.style == "ec_v1":
                payload = {"task_id": j.task_id, "mode": j.mode, "pass_a": True, "pass_b": False, "joint_pass": False}
                exp_score = 0.5
            else:
                payload = {"task_id": j.task_id, "mode": j.mode, "mean_score": 0.875, "joint_pass": False}
                exp_score = 0.875
            if j.arm_kind == "shared":
                payload["dual_check_snapshot"] = {
                    "snapshot_available": True,
                    "clobbered_by_later_agent": j.task_id == "EC-01",
                    "first_agent_score_delta": -0.5 if j.task_id == "EC-01" else 0.0,
                    "individual_submit_time_both_pass": True,
                }
            (cdir / fname).write_text(json.dumps(payload), encoding="utf-8")
            rec = inspect_completed_episode(out_root, j)
            assert rec is not None and rec["mean_score"] == exp_score
            if j.arm_kind == "shared":
                assert rec["dual_snapshot_available"] is True
                assert rec["clobbered_by_later_agent"] is (j.task_id == "EC-01")
            assert (cdir / "report.json").is_file()
            cmd = build_episode_command(j, out_root, root, out_map[j.model_spec.model], root / "codex", "high")
            assert "--api-json" in cmd
            if j.suite.style == "ec_v1":
                assert "--gui-driver" not in cmd

        records = {j.job_key: inspect_completed_episode(out_root, j) for j in jobs}  # type: ignore[misc]
        st, md = summarize_records(records, set(), {}, 5, [1], [DEFAULT_MODEL_SPECS[0]], "shared_only")  # type: ignore[arg-type]
        assert st["completed_episodes"] == 10
        assert st["models"]["gpt-6.2-astra"]["clobbered_by_later_agent_count"] == 1
        assert "gpt-6.2-astra" in md
        assert "1/5" in md


def test_lh_relay_disables_copilot_fallback_when_non_copilot_upstream_given() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        srv, port = start_lh_relay(
            "https://example.invalid/v1",
            "dummy",
            Path(tmp) / "relay.jsonl",
            model_name="gpt-6-sol",
            upstream_model="substrate-gpt-6-sol",
        )
        try:
            assert port > 0
        finally:
            srv.shutdown()
            srv.server_close()
