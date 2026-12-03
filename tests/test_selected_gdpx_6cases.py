"""Contract, prompt-hygiene, static-auditor, 5-gate manifest, trajectory, and dashboard tests for the 6 selected GDPx-Frontier cases."""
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
    SELECTED_GDPX_BY_ID,
    SELECTED_GDPX_CATALOG,
    SELECTED_GDPX_IDS,
    SELECTED_GDPX_MODULES,
)
from tasks.gdpx_frontier_v1.common import verify_prompt_hygiene as verify_hygiene_v1
from tasks.gdpx_frontier_v2.common import verify_prompt_hygiene as verify_hygiene_v2

REPO_ROOT = Path(__file__).resolve().parents[1]
REPO_AUDITOR = REPO_ROOT / ".agents/skills/paragui-case-design/scripts/audit_case_module.py"


def test_selected_gdpx_6cases_exact_ids_and_zero_unselected_files() -> None:
    expected = ("GF-04", "GF-06", "GF2-03", "GF2-05", "GF2-06", "GF2-07")
    assert SELECTED_GDPX_IDS == expected
    assert [m["id"] for m in SELECTED_GDPX_CATALOG] == list(expected)

    v1_files = {p.name for p in (REPO_ROOT / "tasks/gdpx_frontier_v1").glob("*.py")}
    assert v1_files == {
        "__init__.py",
        "common.py",
        "registry.py",
        "gf04_ma_vdr360_qoe_spa_redline.py",
        "gf06_goldi_gimp_audacity_musescore.py",
    }
    v2_files = {p.name for p in (REPO_ROOT / "tasks/gdpx_frontier_v2").glob("*.py")}
    assert v2_files == {
        "__init__.py",
        "common.py",
        "registry.py",
        "gf2_03_materials_tem_saed_battery_severson.py",
        "gf2_05_cad_rotary4ax_thermo_ccx_inkscape.py",
        "gf2_06_goldi_blender_pnp_gimp_audacity_lufs.py",
        "gf2_07_cyber_55flow_tls_jwt_graphql_roe.py",
    }

    ports = set()
    for cid in expected:
        meta = SELECTED_GDPX_BY_ID[cid]
        assert meta["max_cua_calls"] is None
        assert int(meta["conc_role_timeout_s"]) >= 7200
        assert int(meta["iso_role_timeout_s"]) >= 7200
        assert len(meta["roles"]) == 2
        ports.add(int(meta["portal_port"]))
    assert len(ports) == 6


def test_selected_gdpx_prompt_hygiene_and_static_auditor() -> None:
    for cid, mod in SELECTED_GDPX_MODULES.items():
        tickets = mod.build_tickets_by_role()
        assert set(tickets.keys()) == set(mod.META["roles"])
        hyg = verify_hygiene_v1(tickets) if cid.startswith("GF-") else verify_hygiene_v2(tickets)
        assert hyg["ok"], f"{cid} failed prompt hygiene: {hyg}"

    for target in (
        REPO_ROOT / "tasks/gdpx_frontier_v1",
        REPO_ROOT / "tasks/gdpx_frontier_v2",
        REPO_ROOT / "experiments/gdpx_frontier_v1.py",
        REPO_ROOT / "experiments/gdpx_frontier_v2.py",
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


def test_selected_gdpx_5gate_and_12_episodes_24_trajectories() -> None:
    res_manifest = json.loads(
        (REPO_ROOT / "docs/results-manifests/selected_gdpx_6cases_5gate_and_sol61_20261202.json").read_text(encoding="utf-8")
    )
    assert res_manifest["all_5_gates_valid"] is True
    for cid in SELECTED_GDPX_IDS:
        g5 = res_manifest["five_gate_cases"][cid]
        assert g5["all_5_gates_valid"] is True
        assert g5["gate1_pristine_score"] <= 0.15
        assert g5["gate2_seq_ab_score"] == 1.0
        assert g5["gate3_seq_ba_score"] == 1.0
        assert g5["gate4_naive_race_score"] < 1.0
        assert g5["gate5_careful_conc_score"] == 1.0

    troot = REPO_ROOT / "trajectories/selected_gdpx_6cases_20261202"
    assert {d.name for d in troot.iterdir() if d.is_dir()} == set(SELECTED_GDPX_IDS)
    episodes = 0
    actors = 0
    for cid in SELECTED_GDPX_IDS:
        eps = sorted(d for d in (troot / cid).iterdir() if d.is_dir())
        assert [d.name for d in eps] == ["isolated_gpt-6_1-sol", "shared_gpt-6_1-sol"]
        iso_rep = json.loads((troot / cid / "isolated_gpt-6_1-sol/report.json").read_text(encoding="utf-8"))
        sha_rep = json.loads((troot / cid / "shared_gpt-6_1-sol/report.json").read_text(encoding="utf-8"))
        assert float(sha_rep["mean_score"]) <= float(iso_rep["mean_score"]) + 1e-6, f"{cid} reverse score anomaly"
        for ep in eps:
            episodes += 1
            acts = sorted(d for d in ep.iterdir() if d.is_dir() and d.name.startswith("actor_"))
            assert len(acts) == 2
            for ad in acts:
                actors += 1
                assert (ad / "actions.jsonl").stat().st_size > 10
                assert (ad / "codex_events.jsonl").stat().st_size > 10
                audit = json.loads((ad / "permission-audit-verified.json").read_text(encoding="utf-8"))
                assert audit.get("verified", True) is True
    assert episodes == 12
    assert actors == 24


def test_dashboard_loads_all_6_gdpx_cases_end_to_end() -> None:
    ov = get_overview_payload()
    assert ov["gdpx_cases_count"] == 6
    assert ov["selected_cases_count"] >= 29
    assert ov["total_cases"] >= 37
    assert ov["total_episodes"] >= 112
    assert ov["total_agent_trajectories"] >= 224

    for cid in SELECTED_GDPX_IDS:
        detail = get_case_detail(cid)
        assert detail is not None
        assert detail["case"]["is_gdpx_case"] is True
        assert len(detail["episodes"]) == 2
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
