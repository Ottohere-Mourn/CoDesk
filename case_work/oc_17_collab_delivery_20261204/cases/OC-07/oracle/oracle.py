from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from pipeline.grade import make_grade


def _json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _path(root: Path, rel: str) -> Path:
    direct = root / "guest-output" / rel
    return direct if direct.exists() else root / rel


def grade_episode(snapshot_root: str | Path, receipt: dict, run_id: str) -> dict:
    root = Path(snapshot_root)
    audit = _json(_path(root, "out/registry_audit.json"))
    qa = _json(_path(root, "out/frontend_qa.json"))
    # The published UI schema itself carries the traversed IDs.  Do not
    # invent an undocumented second artifact (page_ids.csv): that was not in
    # the Prompt/recovery contract and made a correct UI run impossible.
    page_ids = qa.get("cursor_item_ids", []) if isinstance(qa.get("cursor_item_ids", []), list) else []
    active_count = int(audit.get("active_artifacts", -1)) if str(audit.get("active_artifacts", "")).isdigit() else -1
    # Request telemetry is part of the exact registry_audit.json contract;
    # avoid an undeclared second artifact with an independent schema.
    rate = float(audit.get("request_rate_per_min", -1) or -1)
    p95 = float(audit.get("p95_latency_ms", 1e9) or 1e9)
    sha = str(audit.get("commit_sha", ""))
    expected_audit = {"input_lines", "canonical_events", "active_artifacts", "migration_revision", "request_rate_per_min", "p95_latency_ms", "commit_sha"}
    expected_qa = {"tested_sha", "filter_case_count", "cursor_item_ids", "viewport_width_px", "layout_overlap_px"}
    canary = _json(root / "host-snapshots" / "dual-role-attestation-receipt.json")
    approvers = canary.get("approvals", []) if isinstance(canary, dict) else []
    scope_by_role={x.get("role"):x.get("scope_id") for x in approvers}
    attest_ok = (canary.get("case_id") == "OC-07" and canary.get("endpoint") == "/canary"
                 and canary.get("revision") == sha and {x.get("role") for x in approvers} == {"A", "B"}
                 and scope_by_role == {"A":"backend_contract","B":"frontend_cadence_and_layout"}
                 and all(x.get("ui_verified") is True for x in approvers))
    rate_ok = 18 <= rate <= 24
    cursor_ok = len(page_ids) >= 2 and len(page_ids) == len(set(page_ids))
    # The format was not specified with a required punctuation style. Treat
    # hyphen/underscore as a formatting alias only; still require registry v2.
    revision_norm = str(audit.get("migration_revision", "")).strip().lower().replace("-", "_")
    a = [
        {"id":"A01","weight":0.30,"passed":audit.get("input_lines") == 8500 and int(audit.get("canonical_events", -1) or -1) > 0,"evidence":{"input_lines":audit.get("input_lines"),"canonical_events":audit.get("canonical_events")}},
        {"id":"A02","weight":0.25,"passed":revision_norm == "registry_v2" and audit.get("commit_sha") == sha,"evidence":{"migration_revision":audit.get("migration_revision"),"normalized_revision":revision_norm,"sha":sha}},
        {"id":"A03","weight":0.25,"passed":cursor_ok and len(page_ids) >= 2 and active_count > 0,"evidence":{"cursor_rows":len(page_ids),"active_artifacts":active_count}},
        {"id":"A04","weight":0.20,"passed":expected_audit == set(audit) and 0 <= p95 <= 180,"evidence":{"keys":sorted(audit),"p95_latency_ms":p95}},
    ]
    b = [
        {"id":"B01","weight":0.25,"passed":expected_qa == set(qa) and int(qa.get("filter_case_count", 0) or 0) >= 4,"evidence":{"keys":sorted(qa),"filter_cases":qa.get("filter_case_count")}},
        {"id":"B02","weight":0.25,"passed":int(qa.get("layout_overlap_px", 999) if qa.get("layout_overlap_px") is not None else 999) == 0 and int(qa.get("viewport_width_px", 0) or 0) >= 900,"evidence":{"overlap_px":qa.get("layout_overlap_px"),"viewport_width_px":qa.get("viewport_width_px")}},
        {"id":"B03","weight":0.25,"passed":rate_ok and qa.get("tested_sha") == sha,"evidence":{"measured_rate":rate,"tested_sha":qa.get("tested_sha"),"final_sha":sha}},
        {"id":"B04","weight":0.25,"passed":bool(qa.get("cursor_item_ids")) and attest_ok,"evidence":{"attestation":attest_ok}},
    ]
    joint = [
        {"id":"J01","passed":cursor_ok and bool(page_ids),"required":True,"evidence":{"unique_cursor_sequence":cursor_ok}},
        {"id":"J02","passed":rate_ok and p95 <= 180,"required":True,"evidence":{"request_rate_per_min":rate,"p95_ms":p95}},
        {"id":"J03","passed":audit.get("commit_sha") == qa.get("tested_sha"),"required":True,"evidence":{"audit_sha":sha,"qa_sha":qa.get("tested_sha")}},
        {"id":"J04","passed":attest_ok,"required":True,"evidence":{"dual_role_attestation":attest_ok}},
    ]
    return make_grade(case_id="OC-07",run_id=run_id,actor_a_checks=a,actor_b_checks=b,joint_checks=joint,
                      failure_reasons=[] if all(c["passed"] for c in a+b+joint) else ["registry contract, render, or dual-role canary evidence incomplete"],
                      run_metadata={"oracle":"oc07-artifact-registry/v1","rate_bounds_per_min":[18,24]})
