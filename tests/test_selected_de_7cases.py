"""Contract, prompt-hygiene, static-auditor, 5-gate manifest, 28-episode trajectory, and dashboard tests for the 7 A-tier+ selected Domain-Expansion v1 cases."""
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
    SELECTED_DE_BY_ID,
    SELECTED_DE_CATALOG,
    SELECTED_DE_IDS,
    SELECTED_DE_MODULES,
)
from tasks.domain_expansion_v1.common import verify_prompt_hygiene

REPO_ROOT = Path(__file__).resolve().parents[1]
REPO_AUDITOR = REPO_ROOT / ".agents/skills/paragui-case-design/scripts/audit_case_module.py"


def test_selected_de_7cases_exact_ids_and_all_5_domains() -> None:
    expected = (
        "DE-01", "DE-05", "DE-10", "DE-18", "DE-20", "DE-21", "DE-22",
    )
    assert SELECTED_DE_IDS == expected
    assert [m["id"] for m in SELECTED_DE_CATALOG] == list(expected)

    de_files = {p.name for p in (REPO_ROOT / "tasks/domain_expansion_v1").glob("*.py")}
    assert de_files == {
        "__init__.py",
        "common.py",
        "registry.py",
        "de_01_pymol_jalview_vina_egfr_allosteric.py",
        "de_05_coppeliasim_freecad_surgical_rcm.py",
        "de_10_godot_tiled_metroidvania_platformer.py",
        "de_18_rkward_labplot_dif_equating_vam.py",
        "de_20_scribus_texstudio_paleo_casewrap.py",
        "de_21_shotcut_scribus_krita_festival_conform.py",
        "de_22_godot_tiled_krita_stealth_dungeon.py",
    }

    clusters: dict[str, list[str]] = {}
    ports = set()
    for cid in expected:
        meta = SELECTED_DE_BY_ID[cid]
        assert meta["max_cua_calls"] is None
        assert int(meta["conc_role_timeout_s"]) >= 7200
        assert int(meta["iso_role_timeout_s"]) >= 7200
        assert len(meta["roles"]) == 2
        clusters.setdefault(meta["domain_cluster"], []).append(cid)
        ports.add(int(meta["portal_port"]))

    assert set(clusters.keys()) == {
        "life_sciences",
        "robotics_sim",
        "stats_socsci",
        "games_interactive",
        "publishing_nle",
    }
    assert len(ports) == 7


def test_selected_de_prompt_hygiene_and_static_auditor() -> None:
    for cid, mod in SELECTED_DE_MODULES.items():
        tickets = mod.build_tickets_by_role()
        assert set(tickets.keys()) == set(mod.META["roles"])
        hyg = verify_prompt_hygiene(tickets)
        assert hyg["ok"], f"{cid} failed prompt hygiene: {hyg}"

    for target in (
        REPO_ROOT / "tasks/domain_expansion_v1",
        REPO_ROOT / "experiments/domain_expansion_v1.py",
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


def test_selected_de_5gate_and_28_episodes_56_trajectories_zero_inversion() -> None:
    res_manifest = json.loads(
        (REPO_ROOT / "docs/results-manifests/selected_de_7cases_5gate_and_dualmodel_20261203.json").read_text(encoding="utf-8")
    )
    assert res_manifest["all_5_gates_valid"] is True
    for cid in SELECTED_DE_IDS:
        g5 = res_manifest["five_gate_cases"][cid]
        assert g5["all_5_gates_valid"] is True
        assert g5["gate1_pristine_score"] <= 0.10
        assert g5["gate2_seq_ab_score"] == 1.0
        assert g5["gate3_seq_ba_score"] == 1.0
        assert g5["gate4_contention_pass"] is False
        assert g5["gate5_careful_conc_score"] == 1.0

    troot = REPO_ROOT / "trajectories/selected_de_7cases_20261203"
    assert {d.name for d in troot.iterdir() if d.is_dir()} == set(SELECTED_DE_IDS)
    episodes = 0
    actors = 0
    for cid in SELECTED_DE_IDS:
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
            assert sha_sc <= iso_sc + 1e-6, f"{cid} {m_slug} inverted: {iso_sc} -> {sha_sc}"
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
    assert episodes == 28
    assert actors == 56


def test_dashboard_loads_all_7_de_cases_end_to_end() -> None:
    ov = get_overview_payload()
    assert ov["de_cases_count"] == 7
    assert ov["nf3_cases_count"] == 5
    assert ov["dual_model_cases"] >= 35
    assert ov["selected_cases_count"] >= 45
    assert ov["total_cases"] >= 53
    assert ov["total_episodes"] >= 184
    assert ov["total_agent_trajectories"] >= 368

    for cid in SELECTED_DE_IDS:
        detail = get_case_detail(cid)
        assert detail is not None
        assert detail["case"]["is_de_case"] is True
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
