"""Contract, prompt-hygiene, static-auditor, 5-gate manifest, 8-episode trajectory, and dashboard tests for the 2 selected Omni-Games Wave-3 cases (`OG-16`, `OM-12`)."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

from dashboard.data_loader import (
    get_actor_trajectory,
    get_case_detail,
    get_episode_context,
    get_episode_timeline,
    get_overview_payload,
)
from tasks.curated_23cases_v1.registry import (
    SELECTED_OMNI_BY_ID,
    SELECTED_OMNI_CATALOG,
    SELECTED_OMNI_IDS,
    SELECTED_OMNI_MODULES,
)
from tasks.omni_games_v1.common import verify_prompt_hygiene

REPO_ROOT = Path(__file__).resolve().parents[1]
REPO_AUDITOR = REPO_ROOT / ".agents/skills/paragui-case-design/scripts/audit_case_module.py"


def test_selected_og_om_2cases_exact_ids_and_de_spoonfed_tickets() -> None:
    expected = ("OG-16", "OM-12")
    assert SELECTED_OMNI_IDS == expected
    assert [m["id"] for m in SELECTED_OMNI_CATALOG] == list(expected)

    omni_files = {p.name for p in (REPO_ROOT / "tasks/omni_games_v1").glob("*.py")}
    assert omni_files == {
        "__init__.py",
        "common.py",
        "registry.py",
        "og16_minetest_blind_twin_chambers.py",
        "om12_blind_forensic_wireshark_imagej_audit.py",
    }

    for cid in expected:
        meta = SELECTED_OMNI_BY_ID[cid]
        assert meta["protocol"] == "blind_cotenant"
        assert meta["workspace_mode"] == "isolated"
        assert meta["max_cua_calls"] is None
        assert int(meta["conc_role_timeout_s"]) >= 7200
        assert int(meta["iso_role_timeout_s"]) >= 7200
        assert len(meta["roles"]) == 2

    # Verify OM-12 task.md no longer spoon-feeds ROI pixel coords or STD_DUPLEX_11/12SLOTS
    om12_tickets = "\n".join(SELECTED_OMNI_MODULES["OM-12"].build_tickets_by_role().values())
    assert "STD_DUPLEX_11SLOTS" not in om12_tickets
    assert "STD_DUPLEX_12SLOTS" not in om12_tickets
    assert "x=80..180" not in om12_tickets


def test_selected_og_om_prompt_hygiene_and_static_auditor() -> None:
    for cid, mod in SELECTED_OMNI_MODULES.items():
        tickets = mod.build_tickets_by_role()
        assert set(tickets.keys()) == set(mod.META["roles"])
        hyg = verify_prompt_hygiene(tickets, explicit_collab=False)
        assert hyg["ok"], f"{cid} failed prompt hygiene: {hyg}"

    for target in (
        REPO_ROOT / "tasks/omni_games_v1",
        REPO_ROOT / "experiments/omni_games_v1.py",
    ):
        cp = subprocess.run(
            [sys.executable, str(REPO_AUDITOR), "--json", str(target)],
            check=True,
            capture_output=True,
            text=True,
        )
        rows = json.loads(cp.stdout)
        for row in rows:
            assert row["status"] == "PASS", row
            assert row["fails"] == [], row
            assert row["warns"] == [], row


def test_selected_og_om_5gate_and_8_episodes_16_trajectories_strict_drop() -> None:
    res_manifest = json.loads(
        (REPO_ROOT / "docs/results-manifests/selected_og_om_2cases_5gate_and_dualmodel_20261203.json").read_text(encoding="utf-8")
    )
    assert res_manifest["all_5_gates_valid"] is True
    for cid in SELECTED_OMNI_IDS:
        g5 = res_manifest["five_gate_cases"][cid]
        assert g5["all_5_gates_valid"] is True
        assert g5["gate1_pristine_score"] == 0.0
        assert g5["gate2_seq_ab_score"] == 1.0
        assert g5["gate3_seq_ba_score"] == 1.0
        assert g5["gate4_contention_pass"] is False
        assert g5["gate5_careful_conc_score"] == 1.0

    troot = REPO_ROOT / "trajectories/selected_og_om_2cases_20261203"
    assert {d.name for d in troot.iterdir() if d.is_dir()} == set(SELECTED_OMNI_IDS)
    episodes = 0
    actors = 0
    for cid in SELECTED_OMNI_IDS:
        eps = sorted(d.name for d in (troot / cid).iterdir() if d.is_dir())
        assert eps == [
            "isolated_gpt-6-astra",
            "isolated_gpt-6_1-sol",
            "shared_gpt-6-astra",
            "shared_gpt-6_1-sol",
        ]
        for m_slug in ("gpt-6_1-sol", "gpt-6-astra"):
            iso_sc = json.loads((troot / cid / f"isolated_{m_slug}/grade.json").read_text(encoding="utf-8"))["mean_score"]
            sha_sc = json.loads((troot / cid / f"shared_{m_slug}/grade.json").read_text(encoding="utf-8"))["mean_score"]
            assert sha_sc < iso_sc, f"{cid} {m_slug} did not drop strictly: {iso_sc} -> {sha_sc}"
        for ep_name in eps:
            ep = troot / cid / ep_name
            episodes += 1
            acts = sorted(d for d in ep.iterdir() if d.is_dir() and d.name.startswith("actor_"))
            assert len(acts) == 2
            for ad in acts:
                actors += 1
                assert (ad / "actions.jsonl").stat().st_size > 10
                assert (ad / "codex_events.jsonl").stat().st_size > 10
                audit = json.loads((ad / "permission-audit-verified.json").read_text(encoding="utf-8"))
                assert audit.get("verified", True) is True
    assert episodes == 8
    assert actors == 16


def test_dashboard_loads_both_og_om_cases_end_to_end() -> None:
    ov = get_overview_payload()
    assert ov["omni_cases_count"] == 2
    assert ov["de_cases_count"] == 7
    assert ov["nf3_cases_count"] == 5
    assert ov["dual_model_cases"] == 37
    assert ov["selected_cases_count"] == 47
    assert ov["total_cases"] == 55
    assert ov["total_episodes"] == 192
    assert ov["total_agent_trajectories"] == 384

    for cid in SELECTED_OMNI_IDS:
        detail = get_case_detail(cid)
        assert detail is not None
        assert detail["case"]["is_omni_case"] is True
        assert detail["case"]["has_judge_fix"] is True
        assert len(detail["episodes"]) == 4
        for ep in detail["episodes"]:
            ep_name = ep["ep_name"]
            ctx = get_episode_context(cid, ep_name)
            assert ctx is not None and len(ctx["roles"]) == 2
            assert all(len(r["ticket_markdown"]) > 100 for r in ctx["roles"])
            tl = get_episode_timeline(cid, ep_name)
            assert tl is not None and tl["total_events"] > 10
            for actor in ep["actors"]:
                traj = get_actor_trajectory(cid, ep_name, actor["role"])
                assert traj is not None and traj["total_steps"] > 5
