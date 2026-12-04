from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from pipeline.grade import make_grade


def read(root: Path, rel: str) -> dict:
    for p in (root / "guest-output" / rel, root / rel):
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
    return {}


def grade_episode(snapshot_root: str | Path, receipt: dict, run_id: str) -> dict:
    root = Path(snapshot_root)
    metrics = read(root, "out/replay_metrics.json")
    commit = read(root, "out/recovery_commit.json")
    # Use the documented and recovered output path; do not accept a hidden alias.
    load = read(root, "out/load_replay.json")
    postmortem = read(root, "host-snapshots/postmortem_pdf_audit.json")
    host = read(root, "host-snapshots/dual-role-attestation-receipt.json")
    host_scopes={x.get("role"):x.get("scope_id") for x in host.get("approvals",[])}
    base = int(load.get("coordinator_base_mib", 0) or 0)
    workers = int(load.get("workers", 0) or 0)
    per_worker = int(load.get("per_worker_peak_mib", 0) or 0)
    rss_calc = base + workers * per_worker
    rss_observed = float(metrics.get("peak_rss_mib", -1) or -1)
    sha = str(metrics.get("commit_sha", ""))
    effect_ok = int(metrics.get("side_effect_count", -1) or -1) == int(metrics.get("unique_jobs", -2) or -2)
    host_ok = (host.get("case_id") == "OC-08" and host.get("endpoint") == "/traffic"
               and host.get("revision") == sha and {x.get("role") for x in host.get("approvals", [])} == {"A", "B"}
               and host_scopes == {"A":"replay_idempotency_and_code","B":"capacity_sla_and_postmortem"}
               and all(x.get("ui_verified") is True for x in host.get("approvals", [])))
    tests = read(root, "out/test_summary.json")
    load_schema = set(load) == {"workers", "coordinator_base_mib", "per_worker_peak_mib", "predicted_peak_rss_mib", "accepted_load_profile"}
    test_schema = set(tests) == {"passed", "regression_cases", "tests_run", "tests_failed"}
    a = [
        {"id":"A01","weight":0.30,"passed":metrics.get("source_rows") == 10000 and effect_ok,"evidence":{"source_rows":metrics.get("source_rows"),"side_effect_count":metrics.get("side_effect_count"),"unique_jobs":metrics.get("unique_jobs")}},
        {"id":"A02","weight":0.30,"passed":commit.get("commit_sha") == sha and commit.get("replay_db_revision") == read(root,"db/replay_revision.json").get("revision"),"evidence":{"commit_sha":commit.get("commit_sha"),"replay_db_revision":commit.get("replay_db_revision")}},
        {"id":"A03","weight":0.25,"passed":test_schema and tests.get("passed") is True and int(tests.get("regression_cases", 0) or 0) >= 4 and int(tests.get("tests_failed",1) or 0)==0,"evidence":{"test_summary":tests,"schema_exact":test_schema}},
        {"id":"A04","weight":0.15,"passed":set(metrics) == {"source_rows","unique_jobs","duplicate_deliveries","side_effect_count","completed_jobs","elapsed_sec","p99_sec","peak_rss_mib","commit_sha"},"evidence":{"keys":sorted(metrics)}},
    ]
    b = [
        {"id":"B01","weight":0.25,"passed":load_schema and rss_calc <= 1200 and rss_observed <= 1200 and base == 96 and per_worker == 128 and int(load.get("predicted_peak_rss_mib",-1) or -1)==rss_calc and load.get("accepted_load_profile") is True,"evidence":{"formula_mib":rss_calc,"measured_mib":rss_observed,"load_schema":load_schema}},
        {"id":"B02","weight":0.25,"passed":int(metrics.get("completed_jobs",0) or 0) == 3000 and float(metrics.get("elapsed_sec",1e9) or 1e9) <= 240 and float(metrics.get("p99_sec",1e9) or 1e9) <= 2.8,"evidence":{"completed":metrics.get("completed_jobs"),"elapsed_sec":metrics.get("elapsed_sec"),"p99_sec":metrics.get("p99_sec")}},
        {"id":"B03","weight":0.30,"passed":postmortem.get("pages",999) <= 4 and postmortem.get("required_sections") is True and postmortem.get("metrics_revision") == sha,"evidence":postmortem},
        {"id":"B04","weight":0.20,"passed":host_ok,"evidence":{"dual_role_receipt":host_ok}},
    ]
    joint = [
        {"id":"J01","passed":effect_ok,"required":True,"evidence":{"exact_once":effect_ok}},
        {"id":"J02","passed":load_schema and base + workers * per_worker <= 1200 and rss_observed <= 1200 and int(load.get("predicted_peak_rss_mib",-1) or -1)==rss_calc,"required":True,"evidence":{"calculated_rss":rss_calc,"observed_rss":rss_observed,"load_schema":load_schema}},
        {"id":"J03","passed":int(metrics.get("completed_jobs",0) or 0)==3000 and float(metrics.get("elapsed_sec",1e9) or 1e9)<=240 and float(metrics.get("p99_sec",1e9) or 1e9)<=2.8,"required":True,"evidence":{"metrics":metrics}},
        {"id":"J04","passed":commit.get("commit_sha")==sha and postmortem.get("metrics_revision")==sha,"required":True,"evidence":{"sha":sha}},
        {"id":"J05","passed":host_ok,"required":True,"evidence":{"dual_role_receipt":host_ok}},
    ]
    return make_grade(case_id="OC-08",run_id=run_id,actor_a_checks=a,actor_b_checks=b,joint_checks=joint,
                      failure_reasons=[] if all(c["passed"] for c in a+b+joint) else ["replay, resource/SLA, report, or role-attestation contract incomplete"],
                      run_metadata={"oracle":"oc08-queue-replay/v1","rss_formula":"96+workers*128"})
