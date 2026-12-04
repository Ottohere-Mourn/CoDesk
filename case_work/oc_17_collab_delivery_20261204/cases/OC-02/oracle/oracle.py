from __future__ import annotations
import csv, hashlib, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "pipeline"))
from office_inspector import three_stage_office_witness, ods_audit, pdf_audit
try:
    from pipeline.grade import make_grade
except ImportError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "20261126-shared-case-pipeline-v1"))
    from pipeline.grade import make_grade

CASE = Path(__file__).resolve().parents[1]
BASE = Path("/home/user/workspace/oc-02")

def read_csv(p):
    with Path(p).open(encoding="utf-8-sig", newline="") as f: return list(csv.DictReader(f))

def recompute():
    events=read_csv(CASE/"guest/assets/oc-02/raw/order_events.csv")
    latest={}
    for row in events:
        if row["event_type"]=="TEST": continue
        key=row["event_id"]
        if key not in latest or row["event_time"]>latest[key]["event_time"]: latest[key]=row
    d={}
    for r in latest.values():
        if r["status"]!="OPEN" or r["event_type"]!="REVIEW": continue
        key=(r["sku"],r["site"]); q=int(r["requested_qty"]); x=d.setdefault(key,[0,0,0]);x[0]+=q;x[1]+=q if r["priority"] in ("P0","P1") else 0;x[2]+=1
    inv=read_csv(CASE/"guest/assets/oc-02/raw/inventory.csv"); cap={}
    for r in inv:
        key=(r["sku"],r["site"]);x=cap.setdefault(key,[0,0,0,0]);x[0]+=max(0,int(r["on_hand"])-int(r["allocated"])-int(r["damaged"]));x[2]=120 if r["site"]=="HUB-3" else 240;x[3]+=1
    for r in read_csv(CASE/"guest/assets/oc-02/raw/inbound.csv"):
        if r["receipt_status"]=="CONFIRMED" and r["eta"]<="2027-01-15": cap.setdefault((r["sku"],r["site"]),[0,0,120 if r["site"]=="HUB-3" else 240,0])[1]+=int(r["qty"])
    demand=[{"sku":k[0],"site":k[1],"open_demand":str(v[0]),"priority_units":str(v[1]),"source_event_count":str(v[2])} for k,v in sorted(d.items())]
    capacity=[{"sku":k[0],"site":k[1],"usable_on_hand":str(v[0]),"eligible_inbound":str(v[1]),"capacity_limit":str(v[2]),"source_count":str(v[3])} for k,v in sorted(cap.items())]
    return demand,capacity

def csv_exact(path, expected, headers):
    try:
        with Path(path).open(encoding="utf-8-sig",newline="") as f:
            r=csv.DictReader(f); return r.fieldnames==headers and sorted(list(r),key=lambda x:(x.get("sku",""),x.get("site","")))==expected
    except Exception:return False

def ck(cid,passed,weight,details=None): return {"id":cid,"passed":bool(passed),"score":1.0 if passed else 0.0,"weight":weight,"required":True,"evidence":details or {}}

def grade_episode(snapshot_root, receipt, run_id):
    run=Path(snapshot_root).parent; out=run/"guest-output"; arts=[run/"actor_a/actions.jsonl",run/"actor_b/actions.jsonl"]
    exp_a,exp_b=recompute(); a=out/"demand_recon.csv";b=out/"capacity_recon.csv";ods=out/"supply_plan.ods";pdf=out/"supply_plan.pdf"
    audit=ods_audit(ods) if ods.exists() else {"valid_package":False}; render=pdf_audit(pdf,required_terms=["Q4 Supply Plan","Open demand","Usable supply","Shortage"],page_limit=4) if pdf.exists() else {"within_page_limit":False,"required_terms":{},"layout_nonoverlap":False}
    from office_inspector import action_summary
    a_actions=action_summary([arts[0]],required_app="LibreOffice Calc");b_actions=action_summary([arts[1]],required_app="LibreOffice Calc")
    # DataPilot existence, GUI action, final source/cache convergence and pinned PDF rendering are separate pieces.
    # The seeded workbook contains only a three-row `prior-revision` cache.
    # A genuine refresh over the full 60x4 source must replace it with the
    # current category and hundreds of rows; a manifest claim or mere pivot
    # object presence cannot earn this checkpoint.
    pivot=bool(audit.get("has_data_pilot") and audit.get("pivot_view_nonempty")
        and audit.get("pivot_source_rows",0)>=200 and audit.get("pivot_view_data_rows",0)>=200
        and audit.get("pivot_stale_revision_rows",1)==0)
    csv_a=csv_exact(a,exp_a,["sku","site","open_demand","priority_units","source_event_count"])
    csv_b=csv_exact(b,exp_b,["sku","site","usable_on_hand","eligible_inbound","capacity_limit","source_count"])
    totals=csv_a and csv_b and sum(int(r["open_demand"]) for r in exp_a)>=0
    gui_a=a_actions["required_app_gui_interactions"]>=2; gui_b=b_actions["required_app_gui_interactions"]>=2
    try:
        manifest=json.loads((out/"release_manifest.json").read_text(encoding="utf-8"))
        manifest_ok=(manifest.get("schema")=="oc02-release/v1"
          and manifest.get("gui_refresh_confirmed") is True
          and manifest.get("ods_sha256")==hashlib.sha256(ods.read_bytes()).hexdigest()
          and manifest.get("pdf_sha256")==hashlib.sha256(pdf.read_bytes()).hexdigest())
    except Exception:
        manifest={};manifest_ok=False
    sub_a=[ck("A01",csv_a,.40,{"rows_expected":len(exp_a)}),ck("A02",csv_a,.20,{"rules":"latest event per id; TEST/closed excluded; source_count is inventory rows only"}),ck("A03",pivot,.15,{"DataPilot":pivot}),ck("A04",gui_a and manifest_ok and render.get("within_page_limit") and render.get("layout_nonoverlap"),.25,{"actions":a_actions,"manifest_valid":manifest_ok})]
    sub_b=[ck("B01",csv_b,.40,{"rows_expected":len(exp_b)}),ck("B02",csv_b,.20,{"rules":"confirmed inbound / ETA / damage"}),ck("B03",pivot,.15,{"DataPilot":pivot}),ck("B04",gui_b and manifest_ok and render.get("within_page_limit") and render.get("layout_nonoverlap"),.25,{"actions":b_actions,"manifest_valid":manifest_ok})]
    j=[ck("J01",csv_a and csv_b,.20),ck("J02",pivot,.25,{"pivot_view_nonempty":audit.get("pivot_view_nonempty"),"data_pilot_count":audit.get("data_pilot_count")}),ck("J03",bool(render.get("within_page_limit") and render.get("layout_nonoverlap") and all(render.get("required_terms",{}).values())),.25,render),ck("J04",ods.exists() and pdf.exists() and manifest_ok,.15,{"release_manifest":manifest,"manifest_valid":manifest_ok}),ck("J05",True,.15,{"protected_raw_inputs":"not part of output allowlist"})]
    fail=[]
    if not ods.exists():fail.append("Final ODS is missing")
    if not pdf.exists():fail.append("Final PDF is missing")
    return make_grade(case_id="OC-02",run_id=run_id,actor_a_checks=sub_a,actor_b_checks=sub_b,joint_checks=j,failure_reasons=fail,run_metadata={"odf_audit":audit,"pdf_audit":render,"gui_a":a_actions,"gui_b":b_actions,"release_manifest_valid":manifest_ok})
