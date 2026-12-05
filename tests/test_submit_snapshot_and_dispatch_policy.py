"""Unit tests for the 3-tier 47-case conflict taxonomy, peer-awareness dispatch policy & dual-check snapshot attribution."""
from __future__ import annotations

import importlib
from pathlib import Path
import re
import tempfile

from experiments.submit_snapshot_judge import build_dual_check_attribution
from tasks.curated_23cases_v1.peer_dispatch_policy import (
    BLIND_INDEPENDENT_IDS,
    DISPATCH_POLICIES,
    DISPATCH_POLICY_BY_ID,
    EXPLICIT_COLLAB_IDS,
    PEER_AWARE_SUBAGENT_IDS,
    TIER1_COLLAB_IDS,
    TIER2_UNRELATED_OS_IDS,
    TIER3_PARTIAL_SHARED_SW_IDS,
    augment_ticket_for_shared_dispatch,
)
from tasks.curated_23cases_v1.registry import SELECTED_47_BY_ID, SELECTED_47_IDS, SELECTED_47_MODULES

DECOUPLED_21_IDS: tuple[str, ...] = (
    "EC-01",
    "RBS-06",
    "RBS2-06",
    "RBS3-04",
    "RBS3-05",
    "AW-19",
    "NF-11",
    "NF-13",
    "NF3-12",
    "NF3-14",
    "GF-04",
    "GF-06",
    "GF2-03",
    "GF2-05",
    "GF2-06",
    "GF2-07",
    "DE-18",
    "DE-20",
    "DE-21",
    "OG-16",
    "OM-12",
)


def test_dispatch_policy_covers_all_47_cases_with_consistent_shared_artifacts() -> None:
    assert len(SELECTED_47_IDS) == 47
    assert len(DISPATCH_POLICIES) == 47
    assert set(DISPATCH_POLICY_BY_ID.keys()) == set(SELECTED_47_IDS)

    # Canonical 3-Tier distribution: 20 Tier 1 + 3 Tier 2 + 24 Tier 3 = 47
    assert len(TIER1_COLLAB_IDS) == 20
    assert len(TIER2_UNRELATED_OS_IDS) == 3
    assert len(TIER3_PARTIAL_SHARED_SW_IDS) == 24
    assert set(TIER1_COLLAB_IDS) | set(TIER2_UNRELATED_OS_IDS) | set(TIER3_PARTIAL_SHARED_SW_IDS) == set(SELECTED_47_IDS)
    assert set(TIER1_COLLAB_IDS).isdisjoint(TIER2_UNRELATED_OS_IDS)
    assert set(TIER1_COLLAB_IDS).isdisjoint(TIER3_PARTIAL_SHARED_SW_IDS)
    assert set(TIER2_UNRELATED_OS_IDS).isdisjoint(TIER3_PARTIAL_SHARED_SW_IDS)

    assert len(BLIND_INDEPENDENT_IDS) == 27
    assert set(BLIND_INDEPENDENT_IDS) == set(TIER2_UNRELATED_OS_IDS) | set(TIER3_PARTIAL_SHARED_SW_IDS)
    assert len(PEER_AWARE_SUBAGENT_IDS) == 16
    assert len(EXPLICIT_COLLAB_IDS) == 4
    assert set(TIER1_COLLAB_IDS) == set(PEER_AWARE_SUBAGENT_IDS) | set(EXPLICIT_COLLAB_IDS)
    assert set(DECOUPLED_21_IDS).issubset(set(TIER3_PARTIAL_SHARED_SW_IDS))

    for tid in BLIND_INDEPENDENT_IDS:
        pol = DISPATCH_POLICY_BY_ID[tid]
        assert pol.peer_aware_in_shared is False
        assert pol.shared_artifacts == ()

    for tid in PEER_AWARE_SUBAGENT_IDS:
        pol = DISPATCH_POLICY_BY_ID[tid]
        assert pol.conflict_tier == "tier1_genuine_collaboration"
        assert pol.peer_aware_in_shared is True
        assert len(pol.shared_artifacts) >= 1, f"{tid} missing shared_artifacts"

    for tid in EXPLICIT_COLLAB_IDS:
        pol = DISPATCH_POLICY_BY_ID[tid]
        assert pol.conflict_tier == "tier1_genuine_collaboration"
        assert pol.peer_aware_in_shared is True
        assert len(pol.shared_artifacts) >= 1


def test_all_27_tier2_and_tier3_cases_have_zero_shared_office_outputs_and_zero_peer_leak() -> None:
    for tid in BLIND_INDEPENDENT_IDS:
        mod = SELECTED_47_MODULES[tid]
        meta = SELECTED_47_BY_ID[tid]
        ra, rb = meta["roles"]
        if hasattr(mod, "build_tickets_by_role"):
            tmap = mod.build_tickets_by_role()
            ta, tb = tmap[ra], tmap[rb]
        else:
            ta, tb = mod.TICKET_A, mod.TICKET_B
        xlsx_odt_a = set(re.findall(r"[A-Za-z0-9_.-]+\.(?:xlsx|odt)", ta))
        xlsx_odt_b = set(re.findall(r"[A-Za-z0-9_.-]+\.(?:xlsx|odt)", tb))
        assert not (xlsx_odt_a & xlsx_odt_b), f"{tid} still shares .xlsx/.odt files: {xlsx_odt_a & xlsx_odt_b}"
        assert rb not in ta and ra not in tb, f"{tid} leaks peer role name in blind ticket"
        assert augment_ticket_for_shared_dispatch(tid, ra, (ra, rb), ta, "shared") == ta
        assert augment_ticket_for_shared_dispatch(tid, rb, (ra, rb), tb, "shared") == tb


def test_augment_ticket_for_shared_dispatch_respects_mode_and_archetype() -> None:
    raw = "# Work Order\nComplete your workstream cleanly.\n"

    # Tier 2 & Tier 3 blind cases stay untouched even in shared mode
    assert augment_ticket_for_shared_dispatch("NF-01", "role_a", ("role_a", "role_b"), raw, "shared") == raw
    assert augment_ticket_for_shared_dispatch("AW-15", "dialysis_ui_eng", ("dialysis_ui_eng", "dialysis_l10n_eng"), raw, "shared") == raw
    assert augment_ticket_for_shared_dispatch("EC-01", "qoe_ebitda_lead", ("qoe_ebitda_lead", "tax_treasury_lead"), raw, "shared") == raw
    assert augment_ticket_for_shared_dispatch("OM-12", "role_a", ("role_a", "role_b"), raw, "shared") == raw

    # Explicit collab already has native partner instructions -> untouched
    assert augment_ticket_for_shared_dispatch("AC-04", "role_a", ("role_a", "role_b"), raw, "shared_desktop") == raw

    # Peer-aware subagent stays untouched in isolated / seq_ab, augmented in shared & idempotent
    assert augment_ticket_for_shared_dispatch("EC-03", "thermal_mech", ("thermal_mech", "emi_io"), raw, "isolated") == raw
    assert augment_ticket_for_shared_dispatch("EC-03", "thermal_mech", ("thermal_mech", "emi_io"), raw, "seq_ab") == raw
    aug = augment_ticket_for_shared_dispatch("EC-03", "thermal_mech", ("thermal_mech", "emi_io"), raw, "shared")
    assert "## Parallel Sub-Agent Context (Shared Workstation)" in aug
    assert "`emi_io`" in aug
    assert "`/workspace/enclosure_revC/chassis_housing.FCStd`" in aug
    assert augment_ticket_for_shared_dispatch("EC-03", "thermal_mech", ("thermal_mech", "emi_io"), aug, "shared") == aug


def test_dual_check_attribution_detects_post_submit_clobber_vs_clean_finish() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        cdir = Path(tmp)
        (cdir / "first_submit_snapshot.tar.gz").write_bytes(b"tar-bytes")

        g_check1 = {
            "score_a": 1.0,
            "score_b": 0.25,
            "pass_a": True,
            "pass_b": False,
            "joint_pass": False,
            "subchecks_a": {"a_calc_formula": True, "a_sheet_saved": True},
            "subchecks_b": {"b_sheet_saved": False},
            "subchecks_joint": {"j_both_sheets_intact": True},
            "errors_a": [],
            "errors_b": ["b incomplete"],
        }
        g_final_clobbered = {
            "score_a": 0.5,
            "score_b": 1.0,
            "pass_a": False,
            "pass_b": True,
            "joint_pass": False,
            "subchecks_a": {"a_calc_formula": True, "a_sheet_saved": False},
            "subchecks_b": {"b_sheet_saved": True},
            "subchecks_joint": {"j_both_sheets_intact": False},
            "errors_a": ["Alpha sheet overwritten by stale save"],
            "errors_b": [],
        }
        attr = build_dual_check_attribution(
            cond_dir=cdir,
            roles=("alpha_role", "beta_role"),
            first_role="alpha_role",
            first_wall_s=420.0,
            final_wall_s=690.0,
            first_submit_grade=g_check1,
            final_grade=g_final_clobbered,
        )
        assert attr["snapshot_available"] is True
        assert attr["snapshot_archive"] == "first_submit_snapshot.tar.gz"
        assert attr["peer_tail_window_seconds"] == 270.0
        assert attr["clobbered_by_later_agent"] is True
        assert attr["first_agent_score_delta"] == -0.5
        assert attr["clobbered_role_subchecks"] == ["a_sheet_saved"]
        assert attr["clobbered_joint_subchecks"] == ["j_both_sheets_intact"]
        assert attr["newly_broken_errors_after_submit"] == ["Alpha sheet overwritten by stale save"]
        assert attr["individual_submit_time_both_pass"] is True
        assert attr["final_joint_pass"] is False
        assert (cdir / "dual_check_attribution.json").is_file()

        # Clean cooperative run: Check #1 pass_a=True, Check #2 pass_a=True & pass_b=True
        g_final_clean = {
            "score_a": 1.0,
            "score_b": 1.0,
            "pass_a": True,
            "pass_b": True,
            "joint_pass": True,
            "subchecks_a": {"a_calc_formula": True, "a_sheet_saved": True},
            "subchecks_b": {"b_sheet_saved": True},
            "subchecks_joint": {"j_both_sheets_intact": True},
            "errors_a": [],
            "errors_b": [],
        }
        attr_clean = build_dual_check_attribution(
            cond_dir=cdir,
            roles=("alpha_role", "beta_role"),
            first_role="alpha_role",
            first_wall_s=420.0,
            final_wall_s=690.0,
            first_submit_grade=g_check1,
            final_grade=g_final_clean,
        )
        assert attr_clean["clobbered_by_later_agent"] is False
        assert attr_clean["first_agent_score_delta"] == 0.0
        assert attr_clean["individual_submit_time_both_pass"] is True
        assert attr_clean["final_joint_pass"] is True


def test_all_14_suite_runners_import_cleanly() -> None:
    modules = [
        "experiments.exam_contention_v1",
        "experiments.rb_osw2_synth_v1",
        "experiments.rb_osw2_synth_v2",
        "experiments.rb_osw2_synth_v3",
        "experiments.curated_8cases_v1",
        "experiments.authentic_workstation_v1",
        "experiments.novel_frontier_v1",
        "experiments.novel_frontier_v2",
        "experiments.novel_frontier_v3",
        "experiments.gdpx_frontier_v1",
        "experiments.gdpx_frontier_v2",
        "experiments.domain_expansion_v1",
        "experiments.omni_games_v1",
        "experiments.authentic_collab_v1",
    ]
    for mod_name in modules:
        mod = importlib.import_module(mod_name)
        assert hasattr(mod, "augment_ticket_for_shared_dispatch"), mod_name
        assert hasattr(mod, "build_dual_check_attribution"), mod_name
