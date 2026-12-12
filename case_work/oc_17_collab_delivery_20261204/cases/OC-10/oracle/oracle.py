from __future__ import annotations

import csv
import json
import math
import sqlite3
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from pipeline.grade import make_grade

NS={"office":"urn:oasis:names:tc:opendocument:xmlns:office:1.0","table":"urn:oasis:names:tc:opendocument:xmlns:table:1.0"}


def read_json(root:Path, rel:str)->dict:
    for p in (root/"guest-output"/rel,root/rel):
        try:return json.loads(p.read_text(encoding="utf-8"))
        except (OSError,json.JSONDecodeError):pass
    return {}


def csv_rows(root:Path, rel:str)->list[dict]:
    for p in (root/"guest-output"/rel,root/rel):
        try:
            with p.open(encoding="utf-8",newline="") as f:return list(csv.DictReader(f))
        except OSError:pass
    return []


def inspect_calc(path:Path)->dict:
    result={"exists":path.is_file(),"cached_value_cells":0,"datapilot_marker":False,"sha256":"","cached_numbers":[]}
    if not path.is_file():return result
    import hashlib
    result["sha256"]=hashlib.sha256(path.read_bytes()).hexdigest()
    try:
        with zipfile.ZipFile(path) as z:
            names=z.namelist()
            data=z.read("content.xml")
            doc=ET.fromstring(data)
            cells=doc.findall(".//table:table-cell",NS)
            result["cached_value_cells"]=sum(1 for node in cells if node.get("{urn:oasis:names:tc:opendocument:xmlns:office:1.0}value") is not None)
            result["cached_numbers"]=[float(node.get("{urn:oasis:names:tc:opendocument:xmlns:office:1.0}value")) for node in cells if node.get("{urn:oasis:names:tc:opendocument:xmlns:office:1.0}value") is not None and node.get("{urn:oasis:names:tc:opendocument:xmlns:office:1.0}value-type","float") in ("float","currency","percentage")]
            result["datapilot_marker"]=b"data-pilot-tables" in data or any("pivot" in n.lower() or "datapilot" in n.lower() for n in names)
    except (OSError,zipfile.BadZipFile,ET.ParseError):
        pass
    return result


def _sample_sd(values:list[float])->float:
    if len(values)<2:return 0.0
    mean=sum(values)/len(values)
    return math.sqrt(sum((x-mean)**2 for x in values)/(len(values)-1))


def _repeatability(values:list[float], segment_values:list[str])->float:
    """Use pooled within-segment repeatability for REF-17's documented drift."""
    if len(values)!=len(segment_values):return _sample_sd(values)
    groups:dict[str,list[float]]={}
    for value,segment in zip(values,segment_values):groups.setdefault(segment,[]).append(value)
    if len(groups)<2:return _sample_sd(values)
    dof=sum(len(group)-1 for group in groups.values())
    if dof<=0:return _sample_sd(values)
    pooled=sum(sum((x-sum(group)/len(group))**2 for x in group) for group in groups.values())
    return math.sqrt(pooled/dof)


def _recompute_scope_truth(root:Path, correction:float, excluded:set[str])->dict[str,dict]:
    reads=csv_rows(root,"fixtures/instrument_reads.csv")
    scopes:dict[str,list[dict]]={}
    for row in reads:scopes.setdefault(str(row.get("scope_id","")),[]).append(row)
    db_path=next((p for p in (root/"guest-output/db/calibration.sqlite",root/"db/calibration.sqlite") if p.is_file()),None)
    certs={};scope_meta={}
    try:
        with sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro",uri=True) as db:
            certs={str(cid):(str(status),float(u),str(valid)) for cid,status,u,valid in db.execute("SELECT certificate_id,status,uncertainty_mk,valid_until FROM reference_certificate")}
            cols={r[1] for r in db.execute("PRAGMA table_info(scope)")}
            resolution_expr="u_resolution_mk" if "u_resolution_mk" in cols else "0.08"
            scope_meta={str(sid):(str(inst),str(unit),float(u)) for sid,inst,unit,u in db.execute(f"SELECT scope_id,instrument_id,unit,{resolution_expr} FROM scope")}
    except (sqlite3.Error,OSError,AttributeError):return {}
    expected={}
    for sid,rows in scopes.items():
        if not rows:continue
        cert_ids={str(x.get("reference_certificate_id","")) for x in rows}
        inst_ids={str(x.get("instrument_id","")) for x in rows}
        if len(cert_ids)!=1 or len(inst_ids)!=1:continue
        cert=next(iter(cert_ids));meta=scope_meta.get(sid)
        if not meta or cert not in certs or next(iter(inst_ids))!=meta[0]:continue
        cert_status,u_ref,valid_until=certs[cert]
        if cert_status.casefold()!="valid" or valid_until<"2026-11-01":continue
        try:
            ordered=sorted(rows,key=lambda r:r.get("run_id",""))
            values=[float(x["reading_mk"]) for x in ordered]
        except (KeyError,ValueError,TypeError):continue
        corr=correction if cert=="REF-17" else 0.0
        mean=round(sum(values)/len(values)+corr,2)
        segments=[str(x.get("measurement_segment","standard")) for x in ordered]
        u_repeat=_repeatability(values,segments if cert=="REF-17" else ["standard"]*len(values))
        u=round(2*math.sqrt(u_repeat*u_repeat+u_ref*u_ref+meta[2]*meta[2]),3)
        expected[sid]={"instrument_id":meta[0],"unit":meta[1],"corrected_mean_mk":mean,"expanded_u_mk":u,"reading_count":len(rows),"reference_certificate_id":cert,"released":sid not in excluded}
    return expected


def _cache_contains(cached:list[float], value:float, tol:float=.002)->bool:
    return any(abs(x-value)<=max(tol,abs(value)*1e-9) for x in cached)


def grade_episode(snapshot_root:str|Path, receipt:dict, run_id:str)->dict:
    root=Path(snapshot_root)
    summary=read_json(root,"out/scope_summary.json")
    review=read_json(root,"out/accreditation_review.json")
    truth=read_json(root,"host-snapshots/metrology_truth.json")
    pdf=read_json(root,"host-snapshots/renewal_pdf_audit.json")
    results=csv_rows(root,"out/scope_results.csv")
    calc=inspect_calc(root/"guest-output/docs/scope_matrix.ods")
    if not calc["exists"]:calc=inspect_calc(root/"docs/scope_matrix.ods")
    correction=float(truth.get("ref17_segment_correction_mk",0) or 0)
    max_u=float(truth.get("max_expanded_u_mk",0) or 0)
    revoked=set(truth.get("revoked_certificate_ids",[]))
    result_ids={str(r.get("reference_certificate_id","")) for r in results}
    expected=_recompute_scope_truth(root,correction,set(truth.get("excluded_scope_ids",[])))
    expected_released={sid:v for sid,v in expected.items() if v["released"]}
    results_by_id={str(r.get("scope_id","")):r for r in results}
    released=[r for sid,r in results_by_id.items() if sid in expected_released]
    values_match=bool(results) and set(results_by_id)==set(expected) and all(
        r.get("instrument_id")==v["instrument_id"] and r.get("unit")==v["unit"]
        and r.get("reference_certificate_id")==v["reference_certificate_id"]
        and int(r.get("reading_count",-1) or -1)==v["reading_count"]
        and abs(float(r.get("corrected_mean_mk",1e9) or 1e9)-v["corrected_mean_mk"])<=.01
        and abs(float(r.get("expanded_u_mk",1e9) or 1e9)-v["expanded_u_mk"])<=.001 for sid,r in results_by_id.items() for v in [expected.get(sid,{})])
    expected_max=max((v["expanded_u_mk"] for v in expected_released.values()),default=999)
    max_result_u=max((float(r.get("expanded_u_mk",999) or 999) for r in released),default=999)
    certs_valid=bool(released) and values_match and all(r.get("reference_certificate_id") not in revoked for r in released)
    # The result CSV carries a row for every scope so the audit remains
    # reconcilable, including quarantined scopes.  Only released scopes count
    # toward the published sample total; do not subtract quarantined reads
    # from a total that still includes their audit rows.
    source_count_ok=sum(int(r.get("reading_count",0) or 0) for r in released)==7800-int(truth.get("excluded_read_count",0) or 0)
    cached=calc.get("cached_numbers",[])
    expected_calc_values=[x[k] for x in expected.values() for k in ("corrected_mean_mk","expanded_u_mk")]+[float(len(expected_released)),float(expected_max)]
    calc_values_match=bool(expected) and all(_cache_contains(cached,float(v)) for v in expected_calc_values)
    calc_ok=calc["cached_value_cells"]>=12 and calc["datapilot_marker"] and calc_values_match and review.get("pivot_source_revision")==review.get("workbook_revision")
    layout_ok=int(review.get("layout_overlap_px",999) if review.get("layout_overlap_px") is not None else 999)==0 and int(review.get("pdf_pages",999) or 999)<=5 and pdf.get("pages",review.get("pdf_pages"))<=5
    host=read_json(root,"host-snapshots/dual-role-attestation-receipt.json")
    revision=str(summary.get("workbook_revision",""))
    host_scopes={x.get("role"):x.get("scope_id") for x in host.get("approvals",[])}
    host_ok=host.get("case_id")=="OC-10" and host.get("endpoint")=="/scope-review" and host.get("revision")==revision and {x.get("role") for x in host.get("approvals",[])}=={"A","B"} and host_scopes=={"A":"scope_rows_and_uncertainty","B":"certificate_review_and_datapilot"} and all(x.get("ui_verified") is True for x in host.get("approvals",[]))
    review_schema=set(review)=={"workbook_revision","pivot_source_revision","released_scope_count","max_expanded_u_mk","pdf_pages","layout_overlap_px","git_sha"}
    mean_ok=values_match and all(abs(float(r.get("corrected_mean_mk",1e9) or 1e9)-float(truth.get("corrected_mean_by_scope",{}).get(r.get("scope_id"),1e9)))<=.01 for r in results)
    correction_visible=(abs(correction+0.12)<1e-9 and truth.get("ref17_applied") is True)
    a=[
        {"id":"A01","weight":.30,"passed":source_count_ok and int(summary.get("released_scope_count",0) or 0)==len(released),"evidence":{"rows":sum(int(r.get("reading_count",0) or 0) for r in results),"scope_rows":len(results)}},
        {"id":"A02","weight":.30,"passed":correction_visible and mean_ok,"evidence":{"ref17_correction_mk":correction,"corrected_measurement_and_uncertainty_match":mean_ok}},
        {"id":"A03","weight":.25,"passed":bool(results) and all(r.get("reference_certificate_id") and r.get("scope_id") and r.get("instrument_id") for r in results),"evidence":{"result_rows":len(results)}},
        {"id":"A04","weight":.15,"passed":set(summary)=={"released_scope_count","excluded_scope_count","max_expanded_u_mk","workbook_revision","git_sha"} and abs(float(summary.get("max_expanded_u_mk",999) or 999)-max_result_u)<=.001,"evidence":{"summary_keys":sorted(summary),"max_u":summary.get("max_expanded_u_mk"),"recomputed_max_u":max_result_u}},
    ]
    b=[
        {"id":"B01","weight":.30,"passed":certs_valid and abs(expected_max-max_u)<=.01 and max_result_u<=max_u+.01,"evidence":{"certificate_ids":sorted(result_ids),"revoked_ids_present":sorted(result_ids&revoked),"independently_recomputed_max_u":expected_max,"max_u":max_u}},
        {"id":"B02","weight":.25,"passed":review_schema and calc_ok and review.get("workbook_revision")==revision,"evidence":{"calc":calc,"review_revision":review.get("workbook_revision"),"exact_schema":review_schema}},
        {"id":"B03","weight":.25,"passed":pdf.get("semantic_sections") is True and layout_ok,"evidence":{"pdf":pdf,"review":review}},
        {"id":"B04","weight":.20,"passed":host_ok,"evidence":{"dual_role_receipt":host_ok}},
    ]
    # Quarantined scopes remain in scope_results.csv for audit traceability.
    # A revoked certificate is disqualifying only when its scope is released.
    released_result_ids={str(r.get("reference_certificate_id","")) for r in released}
    revoked_released=released_result_ids&revoked
    joint=[
        {"id":"J01","passed":certs_valid,"required":True,"evidence":{"valid_cert_chain":certs_valid}},
        {"id":"J02","passed":max_result_u<=max_u+.01 and mean_ok,"required":True,"evidence":{"computed_max_u":max_result_u,"limit":max_u}},
        {"id":"J03","passed":review_schema and calc_ok and review.get("workbook_revision")==revision,"required":True,"evidence":{"calc_refresh_and_revision":calc_ok,"cached_values_match_independent_recompute":calc_values_match,"exact_schema":review_schema}},
        {"id":"J04","passed":correction_visible and not bool(revoked_released),"required":True,"evidence":{"REF17_corrected":correction_visible,"revoked_selected_for_released_scopes":sorted(revoked_released)}},
        {"id":"J05","passed":host_ok,"required":True,"evidence":{"dual_role_receipt":host_ok}},
    ]
    return make_grade(case_id="OC-10",run_id=run_id,actor_a_checks=a,actor_b_checks=b,joint_checks=joint,
                      failure_reasons=[] if all(x["passed"] for x in a+b+joint) else ["metrology arithmetic, certificate evidence, native Calc refresh, rendered dossier, or dual-role approval incomplete"],
                      run_metadata={"oracle":"oc10-metrology-scope/v1","uncertainty_formula":"2*sqrt(u_repeat^2+u_reference^2+u_resolution^2)"})
