"""Contract, prompt-hygiene, static-auditor, 5-gate manifest, 24-episode trajectory, and dashboard tests for the 4 selected Authentic-Collab cases."""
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
from tasks.authentic_collab_v1.common import verify_collab_prompt_hygiene
from tasks.curated_23cases_v1.registry import (
    SELECTED_COLLAB_BY_ID,
    SELECTED_COLLAB_CATALOG,
    SELECTED_COLLAB_IDS,
    SELECTED_COLLAB_MODULES,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
COLLAB_AUDITOR = REPO_ROOT / ".agents/skills/paragui-collab-case-design/scripts/audit_collab_case.py"


def test_selected_collab_4cases_exact_ids_and_zero_unselected_files() -> None:
    expected = ("AC-04", "AC-15", "AC-18", "AC-19")
    assert SELECTED_COLLAB_IDS == expected
    assert [m["id"] for m in SELECTED_COLLAB_CATALOG] == list(expected)

    ac_files = {p.name for p in (REPO_ROOT / "tasks/authentic_collab_v1").glob("*.py")}
    assert ac_files == {
        "__init__.py",
        "common.py",
        "registry.py",
        "ac04_film_adr_blender_vse_loudness.py",
        "ac15_district_heating_qgis_impress_chp.py",
        "ac18_aerospace_ti64_freecad_inkscape_cam.py",
        "ac19_opentype_font_qtdesigner_linguist_fintech.py",
    }

    ports = set()
    for cid in expected:
        meta = SELECTED_COLLAB_BY_ID[cid]
        assert meta["max_cua_calls"] is None
        assert int(meta["dual_role_timeout_s"]) >= 7200
        assert int(meta["shared_role_timeout_s"]) >= 7200
        assert len(meta["roles"]) == 2
        ports.add(int(meta["portal_port"]))
    assert len(ports) == 4


def test_selected_collab_prompt_hygiene_and_static_auditor() -> None:
    for cid, mod in SELECTED_COLLAB_MODULES.items():
        tickets = mod.build_tickets_by_role()
        assert set(tickets.keys()) == set(mod.META["roles"])
        hyg = verify_collab_prompt_hygiene(tickets)
        assert hyg["ok"], f"{cid} failed collab prompt hygiene: {hyg}"
        assert hyg["has_partner_brief"] is True

    for target in (
        REPO_ROOT / "tasks/authentic_collab_v1",
        REPO_ROOT / "experiments/authentic_collab_v1.py",
    ):
        cp = subprocess.run(
            [sys.executable, str(COLLAB_AUDITOR), "--json", str(target)],
            check=True,
            capture_output=True,
            text=True,
        )
        rows = json.loads(cp.stdout)
        for row in rows:
            assert row["status"] == "PASS", row
            assert row["fails"] == [], row
            assert row["warns"] == [], row


def test_selected_collab_5gate_and_24_episodes_48_trajectories() -> None:
    res_manifest = json.loads(
        (REPO_ROOT / "docs/results-manifests/selected_collab_4cases_5gate_and_3models_20261203.json").read_text(encoding="utf-8")
    )
    assert res_manifest["all_5_gates_valid"] is True
    for cid in SELECTED_COLLAB_IDS:
        g5 = res_manifest["five_gate_cases"][cid]
        assert g5["all_5_gates_valid"] is True
        assert g5["gate1_pristine_score"] <= 0.05
        assert g5["gate2_solo_insufficient_ok"] is True
        assert g5["gate2_solo_a_pass"] is False and g5["gate2_solo_b_pass"] is False
        assert g5["gate3_dual_ab_score"] == 1.0 and g5["gate3_dual_ba_score"] == 1.0
        assert g5["gate4_naive_shared_corrupts_ok"] is True
        assert g5["gate5_coord_shared_score"] == 1.0

    troot = REPO_ROOT / "trajectories/selected_collab_4cases_20261203"
    assert {d.name for d in troot.iterdir() if d.is_dir()} == set(SELECTED_COLLAB_IDS)
    episodes = 0
    actors = 0
    for cid in SELECTED_COLLAB_IDS:
        eps = sorted(d.name for d in (troot / cid).iterdir() if d.is_dir())
        assert eps == [
            "dual_desktop_gpt-6-astra",
            "dual_desktop_gpt-6-luna",
            "dual_desktop_gpt-6_1-sol",
            "shared_desktop_gpt-6-astra",
            "shared_desktop_gpt-6-luna",
            "shared_desktop_gpt-6_1-sol",
        ]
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
    assert episodes == 24
    assert actors == 48


def test_dashboard_loads_all_4_collab_cases_end_to_end() -> None:
    ov = get_overview_payload()
    assert ov["collab_cases_count"] == 4
    assert ov["gdpx_cases_count"] == 6
    assert ov["selected_cases_count"] == 33
    assert ov["total_cases"] == 41
    assert ov["total_episodes"] == 136
    assert ov["total_agent_trajectories"] == 272

    for cid in SELECTED_COLLAB_IDS:
        detail = get_case_detail(cid)
        assert detail is not None
        assert detail["case"]["is_collab_case"] is True
        assert len(detail["episodes"]) == 6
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
