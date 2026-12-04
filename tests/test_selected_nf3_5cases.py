"""Contract, prompt-hygiene, static-auditor, 5-gate manifest, 20-episode trajectory, and dashboard tests for the 5 selected Novel-Frontier v3 cases."""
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
    SELECTED_NF3_BY_ID,
    SELECTED_NF3_CATALOG,
    SELECTED_NF3_IDS,
    SELECTED_NF3_MODULES,
)
from tasks.novel_frontier_v3.common import verify_prompt_hygiene

REPO_ROOT = Path(__file__).resolve().parents[1]
REPO_AUDITOR = REPO_ROOT / ".agents/skills/paragui-case-design/scripts/audit_case_module.py"


def test_selected_nf3_5cases_exact_ids_and_zero_unselected_files() -> None:
    expected = ("NF3-01", "NF3-03", "NF3-08", "NF3-12", "NF3-14")
    assert SELECTED_NF3_IDS == expected
    assert [m["id"] for m in SELECTED_NF3_CATALOG] == list(expected)

    nf3_files = {p.name for p in (REPO_ROOT / "tasks/novel_frontier_v3").glob("*.py")}
    assert nf3_files == {
        "__init__.py",
        "common.py",
        "registry.py",
        "nf3_01_kicad_pcbnew_sic_inverter_emc.py",
        "nf3_03_fontforge_corporate_otf_metrics.py",
        "nf3_08_freecad_lh2_cryo_manifold_interference.py",
        "nf3_12_xkb_qwertz_libreoffice_swiss_fx_hedge.py",
        "nf3_14_qtassistant_scada_hvdc_protection_coordination.py",
    }

    ports = set()
    for cid in expected:
        meta = SELECTED_NF3_BY_ID[cid]
        assert meta["max_cua_calls"] is None
        assert int(meta["conc_role_timeout_s"]) >= 7200
        assert len(meta["roles"]) == 2
        ports.add(int(meta["portal_port"]))
    assert len(ports) == 5


def test_selected_nf3_prompt_hygiene_and_static_auditor() -> None:
    for cid, mod in SELECTED_NF3_MODULES.items():
        tickets = mod.build_tickets_by_role()
        assert set(tickets.keys()) == set(mod.META["roles"])
        hyg = verify_prompt_hygiene(tickets)
        assert hyg["ok"], f"{cid} failed prompt hygiene: {hyg}"

    for target in (
        REPO_ROOT / "tasks/novel_frontier_v3",
        REPO_ROOT / "experiments/novel_frontier_v3.py",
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


def test_selected_nf3_5gate_and_20_episodes_40_trajectories() -> None:
    res_manifest = json.loads(
        (REPO_ROOT / "docs/results-manifests/selected_nf3_5cases_5gate_and_dualmodel_20261203.json").read_text(encoding="utf-8")
    )
    assert res_manifest["all_5_gates_valid"] is True
    for cid in SELECTED_NF3_IDS:
        g5 = res_manifest["five_gate_cases"][cid]
        assert g5["all_5_gates_valid"] is True
        assert g5["gate1_pristine_score"] <= 0.10
        assert g5["gate2_seq_ab_score"] == 1.0
        assert g5["gate3_seq_ba_score"] == 1.0
        assert g5["gate4_contention_pass"] is False
        assert g5["gate5_careful_conc_score"] == 1.0

    troot = REPO_ROOT / "trajectories/selected_nf3_5cases_20261203"
    assert {d.name for d in troot.iterdir() if d.is_dir()} == set(SELECTED_NF3_IDS)
    episodes = 0
    actors = 0
    for cid in SELECTED_NF3_IDS:
        eps = sorted(d.name for d in (troot / cid).iterdir() if d.is_dir())
        assert eps == [
            "isolated_gpt-6-astra",
            "isolated_gpt-6_1-sol",
            "shared_gpt-6-astra",
            "shared_gpt-6_1-sol",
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
    assert episodes == 20
    assert actors == 40


def test_dashboard_loads_all_5_nf3_cases_end_to_end() -> None:
    ov = get_overview_payload()
    assert ov["nf3_cases_count"] == 5
    assert ov["dual_model_cases"] >= 28
    assert ov["selected_cases_count"] >= 38
    assert ov["total_cases"] >= 46
    assert ov["total_episodes"] >= 156
    assert ov["total_agent_trajectories"] >= 312

    for cid in SELECTED_NF3_IDS:
        detail = get_case_detail(cid)
        assert detail is not None
        assert detail["case"]["is_nf3_case"] is True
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
