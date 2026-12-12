from __future__ import annotations

import csv
import json
import math
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from pipeline.grade import make_grade

NS={"table":"urn:oasis:names:tc:opendocument:xmlns:table:1.0"}
SETTING_KEYS={"feeder_id","relay_id","pickup_a","tms","breaker_time_s","fault_current_a","trip_s","coordination_gap_s","curve_margin","source_event_count","revision"}


def read(root:Path, rel:str):
    for p in (root/"guest-output"/rel,root/rel):
        try:
            if p.suffix==".json":return json.loads(p.read_text(encoding="utf-8"))
            if p.suffix==".csv":
                with p.open(encoding="utf-8",newline="") as f:return list(csv.DictReader(f))
        except (OSError,json.JSONDecodeError):pass
    return {} if rel.endswith(".json") else []


def calc_state(root:Path)->dict:
    p=root/"guest-output/docs/coordination_study.ods"
    if not p.exists():p=root/"docs/coordination_study.ods"
    info={"exists":p.is_file(),"formula_cache_count":0,"datapilot":False,"cached_numbers":[]}
    try:
        with zipfile.ZipFile(p) as z:
            raw=z.read("content.xml");xml=ET.fromstring(raw)
            cells=xml.findall(".//table:table-cell",NS)
            formula_attr="{urn:oasis:names:tc:opendocument:xmlns:table:1.0}formula"
            info["formula_cache_count"]=sum(1 for c in cells if (c.get("formula") is not None or c.get(formula_attr) is not None) and (c.get("value") is not None or c.get("{urn:oasis:names:tc:opendocument:xmlns:office:1.0}value") is not None))
            info["cached_numbers"]=[float(c.get("{urn:oasis:names:tc:opendocument:xmlns:office:1.0}value")) for c in cells if c.get("{urn:oasis:names:tc:opendocument:xmlns:office:1.0}value") is not None]
            info["datapilot"]=b"data-pilot-tables" in raw or any("pivot" in n.lower() for n in z.namelist())
    except (OSError,zipfile.BadZipFile,KeyError,ET.ParseError):pass
    return info


def _number(row:dict,key:str)->float:
    return float(row.get(key, "nan"))


def _plan_text(root: Path) -> str:
    """Extract the delivered switching PDF text for semantic safety checks."""
    candidates = (root/"guest-output/out/switching_plan.pdf", root/"out/switching_plan.pdf")
    pdf = next((p for p in candidates if p.is_file()), None)
    if pdf is None:
        return ""
    try:
        result = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True,
                                text=True, timeout=20, check=False)
        if result.returncode == 0:
            return re.sub(r"\s+", " ", result.stdout.casefold()).strip()
    except (OSError, subprocess.SubprocessError):
        pass
    # Keep offline Golden verification usable on host platforms without the
    # Poppler CLI.  This is the same text-only semantic check, not a relaxed
    # acceptance path; pdftotext remains preferred on the production runner.
    try:
        import fitz
        with fitz.open(pdf) as document:
            extracted=" ".join(page.get_text("text") for page in document)
        return re.sub(r"\s+", " ", extracted.casefold()).strip()
    except Exception:
        return ""


def _safety_sequence_ok(text: str) -> bool:
    # Accept equivalent wording; enforce the public action order rather than
    # one exact sentence copied from a reference run.
    normalized=re.sub(r"[–—-]", " ", text.casefold())
    isolate=re.search(r"\b(?:isolate|disconnect|open)\b.{0,100}\b(?:downstream|branch|feeder)\b|\b(?:downstream|branch|feeder)\b.{0,100}\b(?:isolate|disconnect|open)\b",normalized)
    deenergize=re.search(r"\b(?:verify|confirm|prove|check)\b.{0,100}\b(?:de\s*energized|deenergized|no voltage|absence of voltage|dead)\b|\b(?:de\s*energized|deenergized|no voltage|absence of voltage|dead)\b.{0,100}\b(?:verify|confirm|prove|check)\b",normalized)
    trip=re.search(r"\b(?:perform|conduct|run|carry out|execute)\b.{0,100}\b(?:relay|trip)\b.{0,80}\b(?:test|trip)\b",normalized)
    return bool(isolate and deenergize and trip and isolate.start()<deenergize.start()<trip.start())


def _validation_semantics_ok(text: str) -> bool:
    normalized=re.sub(r"[–—-]", " ", text.casefold())
    prove=re.search(r"\b(?:prove|verify|check)\b.{0,50}\btester\b",normalized)
    conductors=re.search(r"\b(?:test|check|inspect)\b.{0,80}\b(?:all\s+)?relevant conductors\b",normalized)
    reprove=re.search(r"\b(?:re prove|retest|repeat|verify again)\b.{0,60}\btester\b|\btester\b.{0,60}\b(?:again|once more)\b",normalized)
    stop=re.search(r"\b(?:stop|halt|suspend)\b",normalized);escalate=re.search(r"\b(?:escalate|notify|report)\b",normalized)
    clearing=re.search(r"0\.42\s*(?:s|sec|seconds?)",normalized)
    return bool(prove and conductors and reprove and clearing and stop and escalate and prove.start()<conductors.start()<reprove.start())


def _cached_contains(values:list[float], target:float, tol:float=.002)->bool:
    return any(abs(v-target)<=max(tol,abs(target)*1e-9) for v in values)


def grade_episode(snapshot_root:str|Path,receipt:dict,run_id:str)->dict:
    root=Path(snapshot_root)
    settings=read(root,"out/relay_settings.json")
    if isinstance(settings,dict): settings=settings.get("settings",[])
    if not isinstance(settings,list): settings=[]
    summary=read(root,"out/study_summary.csv")
    review=read(root,"out/safety_review.json")
    truth=read(root,"host-snapshots/protection_truth.json")
    pdf=read(root,"host-snapshots/switching_pdf_audit.json")
    plan_text = _plan_text(root)
    safety_sequence_ok = _safety_sequence_ok(plan_text)
    validation_semantics_ok = _validation_semantics_ok(plan_text)
    events_path=root/"guest-output/fixtures/relay_events.jsonl"
    if not events_path.exists():events_path=root/"fixtures/relay_events.jsonl"
    try:events=[json.loads(x) for x in events_path.read_text(encoding="utf-8").splitlines()]
    except (OSError,json.JSONDecodeError):events=[]
    valid_events=[e for e in events if e.get("quality") == "valid"]
    ids={(str(r.get("feeder_id")),str(r.get("relay_id"))) for r in settings}
    from collections import defaultdict
    event_groups=defaultdict(list)
    for e in valid_events:event_groups[(str(e.get("feeder_id")),str(e.get("relay_id")))].append(e)
    expected_keys=set(event_groups)
    source_rows_ok=(ids==expected_keys and len(settings)==len(expected_keys) and all(
        int(r.get("source_event_count",-1) or -1)==len(event_groups[(str(r.get("feeder_id")),str(r.get("relay_id")))])
        and abs(_number(r,"fault_current_a")-max(float(x["fault_current_a"]) for x in event_groups[(str(r.get("feeder_id")),str(r.get("relay_id")))]))<=.001
        for r in settings if (str(r.get("feeder_id")),str(r.get("relay_id"))) in event_groups))
    outputs_exact=bool(settings) and all(set(r)==SETTING_KEYS for r in settings) and bool(summary) and all(set(r)==SETTING_KEYS for r in summary) and source_rows_ok
    summary_by_id={(str(r.get("feeder_id")),str(r.get("relay_id"))):r for r in summary}
    summary_matches=set(summary_by_id)==ids and len(summary)==len(ids)
    if summary_matches:
        setting_by_id={(str(r.get("feeder_id")),str(r.get("relay_id"))):r for r in settings}
        for key,srow in summary_by_id.items():
            setting=setting_by_id[key]
            if any(str(srow.get(k))!=str(setting.get(k)) for k in ("feeder_id","relay_id","revision","source_event_count")):
                summary_matches=False;break
            if any(not (abs(_number(srow,k)-_number(setting,k))<=.002) for k in SETTING_KEYS-{ "feeder_id","relay_id","revision","source_event_count"}):
                summary_matches=False;break
    derived=[]
    for r in settings:
        try:
            m=_number(r,"fault_current_a")/_number(r,"pickup_a")
            computed=_number(r,"tms")*0.14/(m**0.02-1)+_number(r,"breaker_time_s")
            derived.append((r,computed))
        except (ValueError,ZeroDivisionError,OverflowError):continue
    curve_ok=bool(derived) and all(abs(_number(r,"trip_s")-t)<=.002 and abs(_number(r,"curve_margin")-_number(r,"coordination_gap_s"))<=.002 for r,t in derived)
    gap=float(review.get("min_coordination_gap_s",-1) or -1)
    clearing=float(review.get("max_clearing_s",1e9) or 1e9)
    pickup=[_number(r,"pickup_a") for r in settings] if settings else []
    pickup_ok=bool(pickup) and all(420<=x<=520 for x in pickup)
    expected_review={"settings_revision","source_event_count","pickup_range_a","min_coordination_gap_s","max_clearing_s","calc_revision","pdf_pages","layout_overlap_px","git_sha"}
    review_schema=set(review)==expected_review
    declared_pickup=review.get("pickup_range_a")
    pickup_range_ok=(isinstance(declared_pickup,list) and len(declared_pickup)==2 and bool(pickup)
                     and abs(float(declared_pickup[0])-min(pickup))<=.001
                     and abs(float(declared_pickup[1])-max(pickup))<=.001)
    gap_ok=gap>=.25 and all(_number(r,"coordination_gap_s")>=.25 for r in settings)
    clear_ok=clearing<=.42 and all(_number(r,"trip_s")<=.42 for r in settings)
    calc=calc_state(root)
    revision=str(review.get("settings_revision",""))
    cache_targets=[_number(r,k) for r in settings for k in ("pickup_a","tms","breaker_time_s","fault_current_a","trip_s","coordination_gap_s","curve_margin")]
    calc_values_match=bool(cache_targets) and all(v==v and _cached_contains(calc["cached_numbers"],v) for v in cache_targets)
    calc_ok=calc["exists"] and calc["formula_cache_count"]>=4 and calc["datapilot"] and calc_values_match and review.get("calc_revision")==revision
    git_revision_ok=bool(revision) and review.get("git_sha")==revision
    layout_ok=int(review.get("layout_overlap_px",999) if review.get("layout_overlap_px") is not None else 999)==0 and int(review.get("pdf_pages",999) or 999)<=5 and pdf.get("pages",999)<=5
    host=read(root,"host-snapshots/dual-role-attestation-receipt.json")
    host_scopes={x.get("role"):x.get("scope_id") for x in host.get("approvals",[])}
    host_ok=host.get("case_id")=="OC-11" and host.get("endpoint")=="/switching-permit" and host.get("revision")==revision and {x.get("role") for x in host.get("approvals",[])}=={"A","B"} and host_scopes=={"A":"relay_settings_and_selectivity","B":"switching_safety_and_clearance"} and all(x.get("ui_verified") is True for x in host.get("approvals",[]))
    source_ok=len(events)==6800 and int(review.get("source_event_count",-1) or -1)==len(valid_events) and source_rows_ok
    a=[
        {"id":"A01","weight":.35,"passed":source_ok,"evidence":{"source_rows":len(events),"valid_rows":len(valid_events)}},
        {"id":"A02","weight":.25,"passed":outputs_exact and pickup_ok,"evidence":{"fields_exact":outputs_exact,"pickup_range_ok":pickup_ok}},
        {"id":"A03","weight":.25,"passed":curve_ok and gap_ok and clear_ok and summary_matches,"evidence":{"iec_curve_self_consistency":curve_ok,"summary_matches_settings":summary_matches,"minimum_gap":gap,"maximum_clearance":clearing}},
        {"id":"A04","weight":.15,"passed":review_schema and pickup_range_ok and git_revision_ok and bool(revision) and all(r.get("revision")==revision for r in settings) and calc_ok,"evidence":{"revision":revision,"calc":calc,"calc_cached_values_match_settings":calc_values_match,"review_schema":review_schema,"pickup_range_matches":pickup_range_ok,"git_revision_matches":git_revision_ok}},
    ]
    b=[
        {"id":"B01","weight":.30,"passed":clear_ok and safety_sequence_ok,"evidence":{"clearing_s":clearing,"host_flag":truth.get("safety_sequence_satisfied"),"submitted_pdf_sequence":safety_sequence_ok}},
        {"id":"B02","weight":.25,"passed":validation_semantics_ok,"evidence":{"pdf_audit":pdf,"semantic_content_present":validation_semantics_ok}},
        {"id":"B03","weight":.25,"passed":calc_ok and layout_ok,"evidence":{"calc":calc,"layout":review.get("layout_overlap_px"),"pages":review.get("pdf_pages")}},
        {"id":"B04","weight":.20,"passed":host_ok,"evidence":{"dual_role_receipt":host_ok}},
    ]
    joint=[
        {"id":"J01","passed":gap_ok,"required":True,"evidence":{"minimum_gap":gap}},
        {"id":"J02","passed":clear_ok,"required":True,"evidence":{"maximum_clearing":clearing}},
        {"id":"J03","passed":pickup_ok and source_ok,"required":True,"evidence":{"pickup_valid":pickup_ok,"source_quality":source_ok}},
        {"id":"J04","passed":outputs_exact and summary_matches and review_schema and pickup_range_ok and git_revision_ok and calc_ok and revision==review.get("calc_revision"),"required":True,"evidence":{"schema_exact":outputs_exact,"summary_matches_settings":summary_matches,"review_schema":review_schema,"pickup_range_matches":pickup_range_ok,"git_revision_matches":git_revision_ok,"calc_consistent":calc_ok}},
        {"id":"J05","passed":host_ok,"required":True,"evidence":{"dual_role_permit":host_ok}},
    ]
    return make_grade(case_id="OC-11",run_id=run_id,actor_a_checks=a,actor_b_checks=b,joint_checks=joint,
                      failure_reasons=[] if all(x["passed"] for x in a+b+joint) else ["relay IEC recomputation, switching safety, native Calc/PDF evidence, or dual-role permit failed"],
                      run_metadata={"oracle":"oc11-relay-coordination/v1","trip_equation":"TMS*0.14/(M^0.02-1)+breaker_time_s"})
