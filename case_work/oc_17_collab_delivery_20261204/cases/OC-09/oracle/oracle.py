from __future__ import annotations

import csv
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from pipeline.grade import make_grade


def _read_json(root: Path, rel: str) -> dict:
    for p in (root / "guest-output" / rel, root / rel):
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
    return {}


def _successful_filter_case_count(value: object) -> int:
    """Count passing dashboard filter checks from either supported encoding.

    ``filter_cases`` is documented as an array of executed filter scenarios;
    accept a passing-row count for older compact reports. Array entries count
    only when they are objects explicitly marked ``passed: true``.
    """
    if isinstance(value, list):
        return sum(1 for row in value if isinstance(row, dict) and row.get("passed") is True)
    try:
        return max(0, int(value or 0))
    except (ValueError, TypeError):
        return 0


def _source(root: Path) -> list[dict]:
    p = root / "guest-output/fixtures/segment_events.jsonl"
    if not p.is_file():
        p = root / "fixtures/segment_events.jsonl"
    out = []
    try:
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                out.append({"__malformed__": True})
    except OSError:
        return []
    return out


def _db_revision(root: Path) -> str:
    """Read the latest committed revision from the recovered SQLite DB."""
    candidates = (root / "guest-output/db/qoe.sqlite", root / "db/qoe.sqlite")
    path = next((p for p in candidates if p.is_file()), None)
    if path is None:
        return ""
    try:
        with sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True) as db:
            row = db.execute("SELECT revision FROM schema_revision ORDER BY applied_utc DESC LIMIT 1").fetchone()
            return str(row[0]) if row and row[0] is not None else ""
    except sqlite3.Error:
        return ""


def _bundle_head(root:Path)->dict:
    """Verify and clone the archived Git bundle; never trust a submitted SHA alone."""
    candidates=(root/"guest-output/out/qoe_repo.bundle",root/"out/qoe_repo.bundle")
    bundle=next((p for p in candidates if p.is_file()),None)
    if bundle is None:return {"ok":False,"sha":"","reason":"bundle_missing"}
    scratch=Path(tempfile.mkdtemp(prefix="oc09-git-audit-"))
    env={**os.environ,"GIT_TERMINAL_PROMPT":"0","GIT_CONFIG_NOSYSTEM":"1"}
    try:
        clone=scratch/"repo"
        cp=subprocess.run(["git","clone","--quiet",str(bundle),str(clone)],capture_output=True,text=True,timeout=45,check=False,env=env)
        if cp.returncode:return {"ok":False,"sha":"","reason":"bundle_clone_failed"}
        verify=subprocess.run(["git","-C",str(clone),"bundle","verify",str(bundle)],capture_output=True,text=True,timeout=30,check=False,env=env)
        head=subprocess.run(["git","-C",str(clone),"rev-parse","HEAD"],capture_output=True,text=True,timeout=15,check=False,env=env)
        status=subprocess.run(["git","-C",str(clone),"status","--porcelain","--untracked-files=no"],capture_output=True,text=True,timeout=15,check=False,env=env)
        sha=head.stdout.strip() if head.returncode==0 else ""
        tree_matches=True
        for rel in ("etl/backfill.py","dashboard/index.html","dashboard/app.js"):
            submitted=next((p for p in (root/"guest-output"/rel,root/rel) if p.is_file()),None)
            committed=clone/rel
            if submitted is None or not committed.is_file() or submitted.read_bytes()!=committed.read_bytes():tree_matches=False
        ok=verify.returncode==0 and bool(sha) and status.returncode==0 and not status.stdout.strip() and tree_matches
        return {"ok":ok,"sha":sha,"reason":"ok" if ok else "bundle_validation_failed","source_tree_matches_snapshots":tree_matches}
    except (OSError,subprocess.SubprocessError):return {"ok":False,"sha":"","reason":"git_audit_error"}
    finally:shutil.rmtree(scratch,ignore_errors=True)


def _derive(rows: list[dict]) -> tuple[dict, dict[str, dict]]:
    # The event-time calendar and the 90-minute late-arrival bound are public
    # contract rules; no expected aggregate constants are embedded here.
    by_uuid: dict[str, dict] = {}
    malformed = out_of_window = duplicate = 0
    for row in rows:
        if row.get("__malformed__") or not all(k in row for k in ("event_uuid","session_id","segment_started_at_utc","received_at_utc","play_ms","rebuffer_ms","region","player_version")):
            malformed += 1
            continue
        try:
            started = datetime.fromisoformat(row["segment_started_at_utc"].replace("Z", "+00:00"))
            received = datetime.fromisoformat(row["received_at_utc"].replace("Z", "+00:00"))
            if started.tzinfo is None or received.tzinfo is None:
                raise ValueError("timestamp must carry timezone")
            if (received - started).total_seconds() > 90 * 60 or received < started:
                out_of_window += 1
                continue
            if int(row["play_ms"]) <= 0 or int(row["rebuffer_ms"]) < 0:
                malformed += 1
                continue
        except (ValueError, TypeError, OverflowError):
            malformed += 1
            continue
        key = str(row["event_uuid"])
        if key in by_uuid:
            duplicate += 1
            continue
        by_uuid[key] = row
    # A retry with a parent is a transport attempt for the same logical
    # segment. Count every later attempt (as well as repeated UUID rows above)
    # in duplicate_rows, and retain the earliest valid canonical event once.
    canonical: dict[str, dict] = {}
    for event_id, row in by_uuid.items():
        parent = str(row.get("retry_parent") or "")
        logical = parent if parent and parent in by_uuid else event_id
        current = canonical.get(logical)
        if current is not None:
            duplicate += 1
        # Canonical retries use event-time, independent of arrival order. Ties
        # are stable: event UUID first, then received timestamp.
        row_key = (row["segment_started_at_utc"], str(row["event_uuid"]), row["received_at_utc"])
        current_key = ((current["segment_started_at_utc"], str(current["event_uuid"]), current["received_at_utc"])
                       if current is not None else None)
        if current is None or row_key < current_key:
            canonical[logical] = row
    groups: dict[str, dict] = defaultdict(lambda: {"sessions":set(),"play":0,"rebuffer":0,"segments":0})
    for row in canonical.values():
        started = datetime.fromisoformat(row["segment_started_at_utc"].replace("Z", "+00:00")).astimezone(timezone.utc)
        service_day = started.date().isoformat()
        key = "|".join((service_day, str(row["region"]), str(row["player_version"])))
        item = groups[key]
        item["sessions"].add(str(row["session_id"]))
        item["play"] += int(row["play_ms"])
        item["rebuffer"] += int(row["rebuffer_ms"])
        item["segments"] += 1
    daily = {}
    for key, item in groups.items():
        date, region, player = key.split("|", 2)
        ratio = round(100.0 * item["rebuffer"] / item["play"], 2) if item["play"] else 0.0
        daily[key] = {"service_date_utc":date,"region":region,"player_version":player,
                      "session_count":len(item["sessions"]),"total_play_ms":item["play"],
                      "rebuffer_ms":item["rebuffer"],"rebuffer_ratio_pct":ratio}
    watermark = max((r["segment_started_at_utc"] for r in canonical.values()), default="")
    counts = {"raw_rows":len(rows),"accepted_unique":len(canonical),"duplicate_rows":duplicate,
              "malformed_rows":malformed,"out_of_window_rows":out_of_window,"watermark_utc":watermark}
    return counts, daily


def grade_episode(snapshot_root: str | Path, receipt: dict, run_id: str) -> dict:
    root = Path(snapshot_root)
    source = _source(root)
    counts, expected_daily = _derive(source)
    audit = _read_json(root, "out/qoe_audit.json")
    qa = _read_json(root, "out/dashboard_qa.json")
    expected_audit = {**counts, "db_revision":audit.get("db_revision")}
    try:
        path = root / "guest-output/out/qoe_daily.csv"
        if not path.is_file(): path = root / "out/qoe_daily.csv"
        with path.open(encoding="utf-8", newline="") as f:
            actual_rows = list(csv.DictReader(f))
    except OSError:
        actual_rows = []
    actual = {"|".join((r.get("service_date_utc",""),r.get("region",""),r.get("player_version",""))):r for r in actual_rows}
    # Empty source/artifact pairs must not earn a vacuous pass from equal
    # empty key sets.  A real daily rollup always has source-derived groups.
    keys_ok = bool(expected_daily) and set(actual) == set(expected_daily)
    exact_daily = keys_ok
    for key, want in expected_daily.items():
        row = actual.get(key,{})
        try:
            exact_daily = exact_daily and int(row["session_count"]) == want["session_count"] and int(row["total_play_ms"]) == want["total_play_ms"] and int(row["rebuffer_ms"]) == want["rebuffer_ms"] and abs(float(row["rebuffer_ratio_pct"]) - want["rebuffer_ratio_pct"]) <= .01
        except (KeyError,ValueError,TypeError):
            exact_daily = False
    total_play = sum(x["total_play_ms"] for x in expected_daily.values())
    total_rebuffer = sum(x["rebuffer_ms"] for x in expected_daily.values())
    wanted_ratio = round(100 * total_rebuffer / total_play, 2) if total_play else 0.0
    try: observed_ratio=float(qa.get("weighted_rebuffer_ratio_pct", -1))
    except (ValueError,TypeError): observed_ratio=-1
    host=_read_json(root,"host-snapshots/dual-role-attestation-receipt.json")
    revision=str(audit.get("db_revision",""))
    database_revision = _db_revision(root)
    git_release=_bundle_head(root)
    git_sha_file=""
    for p in (root/"guest-output/out/qoe_git_sha.txt",root/"out/qoe_git_sha.txt"):
        try:git_sha_file=p.read_text(encoding="utf-8").strip();break
        except OSError:pass
    host_scopes={a.get("role"):a.get("scope_id") for a in host.get("approvals",[])}
    host_ok=(host.get("case_id")=="OC-09" and host.get("endpoint")=="/watermark" and git_release["ok"] and host.get("revision")==git_release["sha"] and git_sha_file==git_release["sha"] and {a.get("role") for a in host.get("approvals",[])}=={"A","B"} and host_scopes=={"A":"event_time_backfill","B":"dashboard_watermark_and_qoe"} and all(a.get("ui_verified") is True for a in host.get("approvals",[])))
    count_match=all(audit.get(k)==v for k,v in counts.items()) and bool(revision)
    filter_case_count=_successful_filter_case_count(qa.get("filter_cases"))
    qa_schema={"tested_revision","service_dates_utc","filter_cases","series_count","weighted_rebuffer_ratio_pct","layout_overlap_px"}
    qa_contract=(set(qa)==qa_schema and qa.get("tested_revision")==revision
                 and filter_case_count>=4
                 and int(qa.get("series_count",-1) or -1)==len(expected_daily)
                 and set(qa.get("service_dates_utc",[]))=={r["service_date_utc"] for r in expected_daily.values()})
    a=[
        {"id":"A01","weight":.35,"passed":counts["raw_rows"]==9200 and count_match,"evidence":{"derived_counts":counts,"submitted":audit}},
        {"id":"A02","weight":.25,"passed":exact_daily,"evidence":{"expected_groups":len(expected_daily),"actual_groups":len(actual_rows)}},
        {"id":"A03","weight":.25,"passed":bool(revision) and revision == database_revision and qa.get("tested_revision")==revision and git_release["ok"] and git_sha_file==git_release["sha"],"evidence":{"audit_revision":revision,"database_revision":database_revision,"qa_revision":qa.get("tested_revision"),"git_bundle_head":git_release}},
        {"id":"A04","weight":.15,"passed":set(audit)=={"raw_rows","accepted_unique","duplicate_rows","malformed_rows","out_of_window_rows","watermark_utc","db_revision"},"evidence":{"keys":sorted(audit)}},
    ]
    b=[
        {"id":"B01","weight":.25,"passed":qa_contract and filter_case_count>=4,"evidence":{"filter_case_count":filter_case_count,"dashboard_qa":qa}},
        {"id":"B02","weight":.25,"passed":exact_daily and abs(observed_ratio-wanted_ratio)<=.01,"evidence":{"weighted_ratio_expected":wanted_ratio,"observed":observed_ratio}},
        {"id":"B03","weight":.30,"passed":qa_contract and exact_daily,"evidence":{"series_count":qa.get("series_count"),"expected":len(expected_daily),"csv_exact":exact_daily}},
        {"id":"B04","weight":.20,"passed":int(qa.get("layout_overlap_px",999) if qa.get("layout_overlap_px") is not None else 999)==0 and host_ok,"evidence":{"layout_overlap_px":qa.get("layout_overlap_px"),"host_attestation":host_ok}},
    ]
    joint=[
        {"id":"J01","passed":exact_daily and count_match,"required":True,"evidence":{"csv_and_audit_recomputed":exact_daily and count_match}},
        {"id":"J02","passed":bool(revision) and revision==database_revision and qa.get("tested_revision")==revision and git_release["ok"] and git_sha_file==git_release["sha"],"required":True,"evidence":{"audit_revision":revision,"database_revision":database_revision,"qa_revision":qa.get("tested_revision"),"git_bundle_head":git_release,"submitted_git_sha":git_sha_file}},
        {"id":"J03","passed":counts["raw_rows"]==9200,"required":True,"evidence":{"source_rows":counts["raw_rows"]}},
        {"id":"J04","passed":host_ok,"required":True,"evidence":{"dual_role_watermark_seal":host_ok}},
    ]
    return make_grade(case_id="OC-09",run_id=run_id,actor_a_checks=a,actor_b_checks=b,joint_checks=joint,
                      failure_reasons=[] if all(c["passed"] for c in a+b+joint) else ["event-time rollup, visual dashboard, or watermark attestation does not match Host recomputation"],
                      run_metadata={"oracle":"oc09-event-time-qoe/v1","aggregate":"recomputed_from_source_rows"})
