"""OC-15 validates the released source, tests, consumer migration and Git tag.

The Host does not trust test-result booleans from release_audit.json.  It
clones the submitted bundle into a bounded temporary directory, executes the
test suite and consumer there, and compares the observed results to the
reported values.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from pipeline.grade import make_grade


def readj(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def number(value, default=None):
    try:
        if isinstance(value, bool) or value is None:
            return default
        return Decimal(str(value).replace(",", ""))
    except Exception:
        return default


def _run(command: list[str], *, cwd: Path, timeout: int) -> subprocess.CompletedProcess:
    """Run only the submitted local project with bounded time and no pip cache."""
    env = os.environ.copy()
    env.update({
        "GIT_TERMINAL_PROMPT": "0",
        "PIP_NO_INDEX": "1",
        "PIP_DISABLE_PIP_VERSION_CHECK": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": str(cwd),
    })
    return subprocess.run(
        command, cwd=cwd, env=env, capture_output=True, text=True,
        timeout=timeout, check=False,
    )


def _find(path_root: Path, relative: str) -> Path | None:
    for prefix in ("guest-output", ""):
        candidate = path_root / prefix / relative
        if candidate.is_file():
            return candidate
    return None


def _seed_events_csv(path: Path) -> None:
    """Recreate the documented immutable 4,200-row input if snapshots omit it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        stream.write("id,active,region\n")
        for index in range(4200):
            stream.write(f"EV-{index % 3100:05d},{str(index % 11 != 0).lower()},R{index % 9}\n")


def _bundle_checkout(snapshot_root: Path) -> tuple[Path | None, Path | None, dict]:
    bundle = _find(snapshot_root, "out/datatoolkit.bundle")
    if bundle is None:
        return None, None, {"bundle_found": False}
    scratch = Path(tempfile.mkdtemp(prefix="oc15-oracle-"))
    repo = scratch / "repo"
    try:
        refs = _run(["git", "bundle", "list-heads", str(bundle)], cwd=scratch, timeout=30)
        branch_refs = [line.split()[-1][len("refs/heads/"):]
                       for line in refs.stdout.splitlines()
                       if len(line.split()) >= 2 and line.split()[-1].startswith("refs/heads/")]
        # A bundle has no guaranteed symbolic remote HEAD. Select its published
        # branch explicitly so clone checks the actual source tree, not an
        # empty unborn local branch (a successful `git clone` alone is weak).
        branch = "main" if "main" in branch_refs else (sorted(branch_refs)[0] if branch_refs else "")
        cloned = (_run(["git", "clone", "--no-hardlinks", "--branch", branch, str(bundle), str(repo)], cwd=scratch, timeout=90)
                  if branch else None)
        # `git bundle verify` resolves prerequisites against a repository; run
        # it inside the disposable clone rather than an unrelated temp folder.
        verified = _run(["git", "bundle", "verify", str(bundle)], cwd=repo, timeout=30) if cloned is not None and cloned.returncode == 0 else None
        if verified is None or verified.returncode != 0 or cloned is None or cloned.returncode != 0:
            return None, scratch, {
                "bundle_found": True,
                "bundle_verify_exit": verified.returncode if verified else -1,
                "bundle_verify_stderr": verified.stderr[-3000:] if verified else "clone failed; bundle verification skipped",
                "clone_exit": cloned.returncode if cloned else -1,
                "clone_stderr": cloned.stderr[-3000:] if cloned else "bundle contains no branch ref",
            }
        return repo, scratch, {
            "bundle_found": True,
                "bundle_verify_exit": verified.returncode,
                "clone_exit": cloned.returncode,
        }
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, scratch, {"bundle_found": True, "checkout_error": str(exc)}


def grade_episode(snapshot_root, receipt, run_id):
    root = Path(snapshot_root)
    audit = _find(root, "out/release_audit.json")
    audit_data = readj(audit) if audit else {}
    expected_keys = {"example_run_exit", "example_rows", "tag", "tag_sha", "pytest_exit"}
    audit_schema_ok = set(audit_data) == expected_keys

    repo, scratch, bundle_evidence = _bundle_checkout(root)
    test_exit = example_exit = None
    test_stdout = test_stderr = example_stdout = example_stderr = ""
    tag_sha = head_sha = tag_object_type = ""
    clean_tree = False
    source_checks = {"version": False, "keyed_api": False, "stable_dedupe_logic": False,
                     "guide": False, "example": False}
    fixture_found = False
    timeout_or_error = ""

    try:
        if repo is not None:
            init = repo / "datatoolkit/__init__.py"
            core = repo / "datatoolkit/core.py"
            guide = repo / "docs/v3_migration_guide/migration.md"
            example = repo / "examples/legacy_consumer.py"
            init_text = init.read_text(encoding="utf-8") if init.is_file() else ""
            core_text = core.read_text(encoding="utf-8") if core.is_file() else ""
            guide_text = guide.read_text(encoding="utf-8") if guide.is_file() else ""
            example_text = example.read_text(encoding="utf-8") if example.is_file() else ""
            source_checks = {
                "version": '__version__ = "3.0.0"' in init_text,
                "keyed_api": "def normalize_rows(rows, key=" in core_text,
                "stable_dedupe_logic": "seen" in core_text or "dict.fromkeys" in core_text,
                "guide": "migration" in guide_text.lower() and "normalize_rows" in guide_text,
                "example": example.is_file() and "datatoolkit" in example_text,
            }

            # The setup fixture is a public deterministic input. It is
            # materialized only inside the disposable clone when not captured.
            fixture_sources = (
                _find(root, "fixtures/events.csv"),
                repo / "fixtures/events.csv",
            )
            source_fixture = next((p for p in fixture_sources if p and p.is_file()), None)
            # The consumer resolves its fixture from the workspace root
            # (two parents above examples/), not from inside the tagged repo.
            runtime_fixture = scratch / "fixtures" / "events.csv"
            if source_fixture is not None and source_fixture != runtime_fixture:
                runtime_fixture.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source_fixture, runtime_fixture)
            if source_fixture is None:
                _seed_events_csv(runtime_fixture)
            fixture_found = runtime_fixture.is_file()
            # The submitted consumer resolves ``../fixtures/events.csv`` from
            # its own examples/ directory. Keep that runtime input outside the
            # tracked/tagged source tree; the clone's tracked tree remains
            # immutable while the executable example sees the documented seed.
            if fixture_found:
                consumer_fixture = repo / "fixtures" / "events.csv"
                consumer_fixture.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(runtime_fixture, consumer_fixture)

            pytest_dir = repo / "tests"
            try:
                test_result = _run(
                    [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", str(pytest_dir)],
                    cwd=repo, timeout=90,
                )
                test_exit, test_stdout, test_stderr = test_result.returncode, test_result.stdout, test_result.stderr
            except (OSError, subprocess.TimeoutExpired) as exc:
                timeout_or_error += f"pytest: {exc}; "

            try:
                example_result = _run(
                    [sys.executable, "-B", str(example)], cwd=repo / "examples", timeout=45,
                )
                example_exit = example_result.returncode
                example_stdout, example_stderr = example_result.stdout, example_result.stderr
            except (OSError, subprocess.TimeoutExpired) as exc:
                timeout_or_error += f"example: {exc}; "

            try:
                tag_sha = _run(["git", "rev-parse", "v3.0.0^{commit}"], cwd=repo, timeout=10).stdout.strip()
                head_sha = _run(["git", "rev-parse", "HEAD"], cwd=repo, timeout=10).stdout.strip()
                tag_object_type = _run(["git", "cat-file", "-t", "refs/tags/v3.0.0"], cwd=repo, timeout=10).stdout.strip()
                # The read-only example needs a disposable copy of the public
                # fixture CSV beside the checkout. Ignore that untracked
                # runtime input while still rejecting tracked tree changes.
                porcelain = _run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=repo, timeout=10)
                clean_tree = porcelain.returncode == 0 and not porcelain.stdout.strip()
            except (OSError, subprocess.TimeoutExpired):
                tag_sha = head_sha = tag_object_type = ""

        try:
            example_rows = int(example_stdout.strip().splitlines()[-1]) if example_stdout.strip() else -1
        except (ValueError, IndexError):
            example_rows = -1
        test_ok = test_exit == 0 and number(audit_data.get("pytest_exit"), Decimal(-1)) == 0
        test_report_matches = number(audit_data.get("pytest_exit"), Decimal(-2)) == number(test_exit, Decimal(-1))
        example_ok = example_exit == 0 and example_rows > 0
        example_report_matches = (
            number(audit_data.get("example_run_exit"), Decimal(-2)) == number(example_exit, Decimal(-1))
            and number(audit_data.get("example_rows"), Decimal(-2)) == number(example_rows, Decimal(-1))
        )
        tag_ok = bool(tag_sha) and tag_sha == head_sha and tag_object_type == "tag" and clean_tree
        reported_tag_ok = audit_data.get("tag") == "v3.0.0" and audit_data.get("tag_sha") == tag_sha
        pdf_data = readj(_find(root, "out/migration_guide_render.json") or Path("__missing__"))
        pdf_ok = (
            number(pdf_data.get("pages"), Decimal(99)) <= 4
            and number(pdf_data.get("overlap_count"), Decimal(99)) == 0
            and bool(pdf_data.get("required_terms", {}).get("normalize_rows", False))
        )

        a = [
            {"id": "A01", "weight": .4, "passed": all(source_checks[k] for k in ("version", "keyed_api", "stable_dedupe_logic")), "evidence": source_checks},
            {"id": "A02", "weight": .35, "passed": test_ok and test_report_matches, "evidence": {"host_pytest_exit": test_exit, "reported_pytest_exit": audit_data.get("pytest_exit"), "stdout": test_stdout[-4000:], "stderr": test_stderr[-4000:]}},
            {"id": "A03", "weight": .25, "passed": tag_ok and reported_tag_ok, "evidence": {"tag_sha": tag_sha, "head_sha": head_sha, "tag_object_type": tag_object_type, "clean_tree": clean_tree, "reported_tag_sha": audit_data.get("tag_sha")}},
        ]
        b = [
            {"id": "B01", "weight": .4, "passed": source_checks["guide"] and source_checks["example"], "evidence": {"guide": source_checks["guide"], "example": source_checks["example"]}},
            {"id": "B02", "weight": .35, "passed": fixture_found and example_ok and example_report_matches, "evidence": {"fixture_available": fixture_found, "host_example_exit": example_exit, "host_example_rows": example_rows, "reported_exit": audit_data.get("example_run_exit"), "reported_rows": audit_data.get("example_rows"), "stdout": example_stdout[-3000:], "stderr": example_stderr[-3000:]}},
            {"id": "B03", "weight": .25, "passed": audit_schema_ok and reported_tag_ok and pdf_ok, "evidence": {"exact_audit_keys": audit_schema_ok, "keys": sorted(audit_data), "reported_tag_ok": reported_tag_ok, "migration_pdf": pdf_data}},
        ]
        joint = [
            {"id": "J01", "passed": bool(bundle_evidence.get("bundle_found")) and bundle_evidence.get("bundle_verify_exit") == 0 and tag_ok and test_ok, "required": True, "evidence": {**bundle_evidence, "tests": test_exit, "tag_ok": tag_ok}},
            {"id": "J02", "passed": example_ok and example_report_matches and not timeout_or_error, "required": True, "evidence": {"consumer_exit": example_exit, "consumer_rows": example_rows, "reported_matches": example_report_matches, "error": timeout_or_error}},
            {"id": "J03", "passed": pdf_ok, "required": True, "evidence": pdf_data},
        ]
        failures = [] if all(c["passed"] for c in a + b + joint) else [
            "Host-executed release tests, tagged bundle, migration consumer or PDF checks did not reconcile",
        ]
        return make_grade(
            case_id="OC-15", run_id=run_id,
            actor_a_checks=a, actor_b_checks=b, joint_checks=joint,
            failure_reasons=failures,
            run_metadata={"oracle": "oc15-host-executed-bundle-release/v2", "bundle": bundle_evidence,
                          "host_pytest_exit": test_exit, "host_example_exit": example_exit,
                          "host_example_rows": example_rows, "bounded_execution_error": timeout_or_error},
        )
    finally:
        if scratch is not None:
            shutil.rmtree(scratch, ignore_errors=True)
