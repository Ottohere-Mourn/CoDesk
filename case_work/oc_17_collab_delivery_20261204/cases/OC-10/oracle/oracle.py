from __future__ import annotations

import csv
import json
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
    result={"exists":path.is_file(),"cached_value_cells":0,"datapilot_marker":False,"sha256":""}
    if not path.is_file():return result
    import hashlib
    result["sha256"]=hashlib.sha256(path.read_bytes()).hexdigest()
    try:
        with zipfile.ZipFile(path) as z:
            names=z.namelist()
            data=z.read("content.xml")
            doc=ET.fromstring(data)
            result["cached_value_cells"]=sum(1 for node in doc.findall(".//table:table-cell",NS) if node.get("{urn:oasis:names:tc:opendocument:xmlns:office:1.0}value") is not None)
            result["datapilot_marker"]=b"data-pilot-tables" in data or any("pivot" in n.lower() or "datapilot" in n.lower() for n in names)
    except (OSError,zipfile.BadZipFile,ET.ParseError):
        pass
    return result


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
    released=[r for r in results if str(r.get("scope_id","")) not in set(truth.get("excluded_scope_ids",[]))]
    max_result_u=max((float(r.get("expanded_u_mk",999) or 999) for r in released),default=999)
    certs_valid=bool(released) and all(r.get("reference_certificate_id") not in revoked for r in released)
    source_count_ok=sum(int(r.get("reading_count",0) or 0) for r in results)==7800-int(truth.get("excluded_read_count",0) or 0)
    calc_ok=calc["cached_value_cells"]>=12 and calc["datapilot_marker"] and review.get("pivot_source_revision")==review.get("workbook_revision")
    layout_ok=int(review.get("layout_overlap_px",999) if review.get("layout_overlap_px") is not None else 999)==0 and int(review.get("pdf_pages",999) or 999)<=5 and pdf.get("pages",review.get("pdf_pages"))<=5
    host=read_json(root,"host-snapshots/dual-role-attestation-receipt.json")
    revision=str(summary.get("workbook_revision",""))
    host_scopes={x.get("role"):x.get("scope_id") for x in host.get("approvals",[])}
    host_ok=host.get("case_id")=="OC-10" and host.get("endpoint")=="/scope-review" and host.get("revision")==revision and {x.get("role") for x in host.get("approvals",[])}=={"A","B"} and host_scopes=={"A":"scope_rows_and_uncertainty","B":"certificate_review_and_datapilot"} and all(x.get("ui_verified") is True for x in host.get("approvals",[]))
    review_schema=set(review)=={"workbook_revision","pivot_source_revision","released_scope_count","max_expanded_u_mk","pdf_pages","layout_overlap_px","git_sha"}
    mean_ok=bool(results) and all(abs(float(r.get("corrected_mean_mk",1e9) or 1e9)-float(truth.get("corrected_mean_by_scope",{}).get(r.get("scope_id"),1e9)))<=.01 for r in results)
    correction_visible=(abs(correction+0.12)<1e-9 and truth.get("ref17_applied") is True)
    a=[
        {"id":"A01","weight":.30,"passed":source_count_ok and int(summary.get("released_scope_count",0) or 0)==len(released),"evidence":{"rows":sum(int(r.get("reading_count",0) or 0) for r in results),"scope_rows":len(results)}},
        {"id":"A02","weight":.30,"passed":correction_visible and mean_ok,"evidence":{"ref17_correction_mk":correction,"corrected_means_match":mean_ok}},
        {"id":"A03","weight":.25,"passed":bool(results) and all(r.get("reference_certificate_id") and r.get("scope_id") and r.get("instrument_id") for r in results),"evidence":{"result_rows":len(results)}},
        {"id":"A04","weight":.15,"passed":set(summary)=={"released_scope_count","excluded_scope_count","max_expanded_u_mk","workbook_revision","git_sha"} and summary.get("max_expanded_u_mk")==max_result_u,"evidence":{"summary_keys":sorted(summary),"max_u":summary.get("max_expanded_u_mk")}},
    ]
    b=[
        {"id":"B01","weight":.30,"passed":certs_valid and max_result_u<=max_u+.01,"evidence":{"certificate_ids":sorted(result_ids),"revoked_ids_present":sorted(result_ids&revoked),"max_u":max_result_u}},
        {"id":"B02","weight":.25,"passed":review_schema and calc_ok and review.get("workbook_revision")==revision,"evidence":{"calc":calc,"review_revision":review.get("workbook_revision"),"exact_schema":review_schema}},
        {"id":"B03","weight":.25,"passed":pdf.get("semantic_sections") is True and layout_ok,"evidence":{"pdf":pdf,"review":review}},
        {"id":"B04","weight":.20,"passed":host_ok,"evidence":{"dual_role_receipt":host_ok}},
    ]
    joint=[
        {"id":"J01","passed":certs_valid,"required":True,"evidence":{"valid_cert_chain":certs_valid}},
        {"id":"J02","passed":max_result_u<=max_u+.01 and mean_ok,"required":True,"evidence":{"computed_max_u":max_result_u,"limit":max_u}},
        {"id":"J03","passed":review_schema and calc_ok and review.get("workbook_revision")==revision,"required":True,"evidence":{"calc_refresh_and_revision":calc_ok,"exact_schema":review_schema}},
        {"id":"J04","passed":correction_visible and not bool(result_ids&revoked),"required":True,"evidence":{"REF17_corrected":correction_visible,"revoked_selected":sorted(result_ids&revoked)}},
        {"id":"J05","passed":host_ok,"required":True,"evidence":{"dual_role_receipt":host_ok}},
    ]
    return make_grade(case_id="OC-10",run_id=run_id,actor_a_checks=a,actor_b_checks=b,joint_checks=joint,
                      failure_reasons=[] if all(x["passed"] for x in a+b+joint) else ["metrology arithmetic, certificate evidence, native Calc refresh, rendered dossier, or dual-role approval incomplete"],
                      run_metadata={"oracle":"oc10-metrology-scope/v1","uncertainty_formula":"2*sqrt(u_repeat^2+u_reference^2+u_resolution^2)"})
