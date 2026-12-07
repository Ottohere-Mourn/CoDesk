"""Integrity tests verifying that this branch tracks ONLY the 38 selected cases (23 dual-model + 5 NF3 + 6 GDPx + 4 Explicit-Collab), strict 1.0 grading, clean imports, and complete trajectories."""
from __future__ import annotations

import importlib
import json
from pathlib import Path
import re
import subprocess

from tasks.curated_23cases_v1.registry import (
    SELECTED_23_CATALOG,
    SELECTED_23_IDS,
    SELECTED_23_MODULES,
    SELECTED_29_CATALOG,
    SELECTED_29_IDS,
    SELECTED_29_MODULES,
    SELECTED_33_CATALOG,
    SELECTED_33_IDS,
    SELECTED_33_MODULES,
    SELECTED_38_CATALOG,
    SELECTED_38_IDS,
    SELECTED_38_MODULES,
    SELECTED_45_CATALOG,
    SELECTED_45_IDS,
    SELECTED_45_MODULES,
    SELECTED_47_CATALOG,
    SELECTED_47_IDS,
    SELECTED_47_MODULES,
    SELECTED_COLLAB_CATALOG,
    SELECTED_COLLAB_IDS,
    SELECTED_COLLAB_MODULES,
    SELECTED_DE_CATALOG,
    SELECTED_DE_IDS,
    SELECTED_DE_MODULES,
    SELECTED_GDPX_CATALOG,
    SELECTED_GDPX_IDS,
    SELECTED_GDPX_MODULES,
    SELECTED_NF3_CATALOG,
    SELECTED_NF3_IDS,
    SELECTED_NF3_MODULES,
    SELECTED_OMNI_CATALOG,
    SELECTED_OMNI_IDS,
    SELECTED_OMNI_MODULES,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_exact_23_selected_cases_and_zero_unselected_task_files() -> None:
    assert len(SELECTED_23_IDS) == 23
    assert len(SELECTED_23_CATALOG) == 23
    assert len(SELECTED_23_MODULES) == 23
    assert len(SELECTED_GDPX_IDS) == 6
    assert len(SELECTED_GDPX_CATALOG) == 6
    assert len(SELECTED_GDPX_MODULES) == 6
    assert len(SELECTED_29_IDS) == 29
    assert len(SELECTED_29_CATALOG) == 29
    assert len(SELECTED_29_MODULES) == 29
    assert len(SELECTED_COLLAB_IDS) == 4
    assert len(SELECTED_COLLAB_CATALOG) == 4
    assert len(SELECTED_COLLAB_MODULES) == 4
    assert len(SELECTED_33_IDS) == 33
    assert len(SELECTED_33_CATALOG) == 33
    assert len(SELECTED_33_MODULES) == 33
    assert len(SELECTED_NF3_IDS) == 5
    assert len(SELECTED_NF3_CATALOG) == 5
    assert len(SELECTED_NF3_MODULES) == 5
    assert len(SELECTED_38_IDS) == 38
    assert len(SELECTED_38_CATALOG) == 38
    assert len(SELECTED_38_MODULES) == 38
    assert len(SELECTED_DE_IDS) == 7
    assert len(SELECTED_DE_CATALOG) == 7
    assert len(SELECTED_DE_MODULES) == 7
    assert len(SELECTED_45_IDS) == 45
    assert len(SELECTED_45_CATALOG) == 45
    assert len(SELECTED_45_MODULES) == 45
    assert len(SELECTED_OMNI_IDS) == 2
    assert len(SELECTED_OMNI_CATALOG) == 2
    assert len(SELECTED_OMNI_MODULES) == 2
    assert len(SELECTED_47_IDS) == 47
    assert len(SELECTED_47_CATALOG) == 47
    assert len(SELECTED_47_MODULES) == 47

    manifest = json.loads((REPO_ROOT / "lists/curated_23cases_and_trajectories_20261125.json").read_text(encoding="utf-8"))
    expected_source_files = {c["source_file"] for c in manifest["cases"]}
    assert len(expected_source_files) == 23

    gdpx_manifest = json.loads((REPO_ROOT / "lists/selected_gdpx_6cases_and_trajectories_20261202.json").read_text(encoding="utf-8"))
    expected_gdpx_files = {c["source_file"] for c in gdpx_manifest["cases"]}
    assert len(expected_gdpx_files) == 6

    collab_manifest = json.loads((REPO_ROOT / "lists/selected_collab_4cases_and_trajectories_20261203.json").read_text(encoding="utf-8"))
    expected_collab_files = {c["source_file"] for c in collab_manifest["cases"]}
    assert len(expected_collab_files) == 4

    nf3_manifest = json.loads((REPO_ROOT / "lists/selected_nf3_5cases_and_trajectories_20261203.json").read_text(encoding="utf-8"))
    expected_nf3_files = {c["source_file"] for c in nf3_manifest["cases"]}
    assert len(expected_nf3_files) == 5

    de_manifest = json.loads((REPO_ROOT / "lists/selected_de_7cases_and_trajectories_20261203.json").read_text(encoding="utf-8"))
    expected_de_files = {c["source_file"] for c in de_manifest["cases"]}
    assert len(expected_de_files) == 7

    omni_manifest = json.loads((REPO_ROOT / "lists/selected_og_om_2cases_and_trajectories_20261203.json").read_text(encoding="utf-8"))
    expected_omni_files = {c["source_file"] for c in omni_manifest["cases"]}
    assert len(expected_omni_files) == 2

    # Verify tracked tasks/ contains ONLY the 47 selected case modules
    cp = subprocess.run(["git", "-C", str(REPO_ROOT), "ls-files", "tasks"], capture_output=True, text=True, check=True)
    support_names = {
        "__init__.py", "common.py", "registry.py", "xlsx_utils.py",
        "peer_dispatch_policy.py", "oai_case_mapping.py",
        "dispatch_policy.py", "pptx_eval.py", "web_eval.py", "gameatlas_eval.py",
        "c06_impress_calc_actuarial.py",
    }
    tracked_case_files = {
        rel
        for rel in cp.stdout.splitlines()
        if rel.endswith(".py") and Path(rel).name not in support_names and not rel.startswith("tasks/selected_next_v1/")
    }
    expected_all = expected_source_files | expected_gdpx_files | expected_collab_files | expected_nf3_files | expected_de_files | expected_omni_files
    assert tracked_case_files == expected_all


def test_strict_zero_error_pass_standard() -> None:
    for py_f in sorted((REPO_ROOT / "tasks").rglob("*.py")):
        if py_f.name == "c06_impress_calc_actuarial.py":
            continue
        no_comm = chr(10).join(ln for ln in py_f.read_text(encoding="utf-8").splitlines() if not ln.lstrip().startswith("#"))
        for m in re.finditer(r"pass_threshold\s*(?::\s*float\s*)?=\s*(0\.\d+)", no_comm):
            assert float(m.group(1)) >= 0.999, f"{py_f} still has lax pass_threshold={m.group(1)}"

    for troot, ids in (
        (REPO_ROOT / "trajectories/curated_23cases_20261125", SELECTED_23_IDS),
        (REPO_ROOT / "trajectories/selected_nf3_5cases_20261203", SELECTED_NF3_IDS),
        (REPO_ROOT / "trajectories/selected_de_7cases_20261203", SELECTED_DE_IDS),
        (REPO_ROOT / "trajectories/selected_og_om_2cases_20261203", SELECTED_OMNI_IDS),
        (REPO_ROOT / "trajectories/selected_gdpx_6cases_20261202", SELECTED_GDPX_IDS),
        (REPO_ROOT / "trajectories/selected_collab_4cases_20261203", SELECTED_COLLAB_IDS),
    ):
        for tid in ids:
            for ep in (troot / tid).iterdir():
                if not ep.is_dir():
                    continue
                rep = json.loads((ep / "report.json").read_text(encoding="utf-8"))
                g = rep.get("grade") or rep
                zero_err = (len(g.get("errors_a") or []) == 0 and len(g.get("errors_b") or []) == 0 and len(g.get("errors_joint") or []) == 0)
                if rep["joint_pass"]:
                    assert zero_err, f"{tid}/{ep.name} marked joint_pass=True despite errors"
                    assert abs(float(rep["mean_score"]) - 1.0) < 1e-6, f"{tid}/{ep.name} joint_pass=True with mean_score={rep['mean_score']}"
                else:
                    assert (not zero_err) or float(rep["mean_score"]) < 0.9999


def test_all_runners_import_cleanly_without_legacy_packages() -> None:
    for runner_mod in (
        "experiments.curated_8cases_v1",
        "experiments.authentic_workstation_v1",
        "experiments.novel_frontier_v1",
        "experiments.novel_frontier_v2",
        "experiments.novel_frontier_v3",
        "experiments.domain_expansion_v1",
        "experiments.omni_games_v1",
        "experiments.gdpx_frontier_v1",
        "experiments.gdpx_frontier_v2",
        "experiments.authentic_collab_v1",
    ):
        mod = importlib.import_module(runner_mod)
        assert mod is not None


def test_all_92_episodes_and_184_actor_trajectories_present() -> None:
    troot = REPO_ROOT / "trajectories/curated_23cases_20261125"
    case_dirs = {d.name for d in troot.iterdir() if d.is_dir()}
    assert case_dirs == set(SELECTED_23_IDS)
    episodes = 0
    actors = 0
    for tid in SELECTED_23_IDS:
        eps = [d for d in (troot / tid).iterdir() if d.is_dir()]
        assert len(eps) == 4, f"{tid} has {len(eps)} episodes"
        episodes += len(eps)
        for ep in eps:
            acts = [d for d in ep.iterdir() if d.is_dir() and d.name.startswith("actor_")]
            assert len(acts) == 2, f"{tid}/{ep.name} has {len(acts)} actors"
            actors += len(acts)
            for ad in acts:
                assert (ad / "actions.jsonl").stat().st_size > 10
                assert (ad / "codex_events.jsonl").stat().st_size > 10
    assert episodes == 92
    assert actors == 184
