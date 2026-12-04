"""Host-side deterministic graders for the independently versioned OC full-six batch."""
from __future__ import annotations
import csv, hashlib, json, math, re, sqlite3, sys
from decimal import Decimal, InvalidOperation
from datetime import datetime, timezone
from pathlib import Path
from office_inspector import action_summary, pdf_audit, odf_page_audit, ods_audit
from pipeline.grade import make_grade

ROOT=Path(__file__).resolve().parents[1]
def _j(p,default=None):
    try:return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:return default
def _rows(p):
    with Path(p).open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))
def _ck(i,ok,w,e=None):return {"id":i,"passed":bool(ok),"score":1.0 if ok else 0.0,"weight":w,"required":True,"evidence":e or {}}
def _sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest() if Path(p).is_file() else ""
def _odf_pages(p):return odf_page_audit(p)
def _host_evidence(snap,name):return _j(Path(snap)/name,{}) or {}
def _metric_text(value):return f"{float(value):.2f}"
def _timestamp_ms(value):
    try:
        if isinstance(value,(int,float)):return int(value*1000 if value<10**12 else value)
        if isinstance(value,str):
            try:return int(float(value)*1000)
            except ValueError:return int(datetime.fromisoformat(value.replace("Z","+00:00")).timestamp()*1000)
    except Exception:return None
    return None
def _gui_action_near(path,timestamp_ms,needles=("chrome","chromium","host review","approval","18301","18304","18306")):
    if timestamp_ms is None or not Path(path).is_file():return False
    for line in Path(path).read_text(encoding="utf-8",errors="replace").splitlines():
        try:r=json.loads(line)
        except Exception:continue
        tool=str(r.get("tool",r.get("name",r.get("action","")))).lower();server=str(r.get("server",r.get("tool_server",""))).lower()
        if not any(x in tool for x in ("click","drag","type","key","scroll","move")) or any(x in server for x in ("guest_cli","terminal","shell","exec_command")):continue
        args=r.get("args",r.get("arguments",{}));details=json.dumps(args,ensure_ascii=False,default=str).lower() if isinstance(args,(dict,list)) else str(args).lower()
        title=" ".join(str(r.get(k) or "") for k in ("window_title","active_window_title","title","window_before","application","app","process_name")).lower()
        if not any(x in (title+" "+details) for x in needles):continue
        at=next((_timestamp_ms(r.get(k)) for k in ("timestamp_unix_ms","timestamp","t","time") if r.get(k) is not None),None)
        if at is not None and abs(at-timestamp_ms)<=120_000:return True
    return False

def finance_expected(root):
    d=root/"cases/OC-01/guest/assets/oc-01/raw";tx=_rows(d/"transactions_q4.csv");fx=_rows(d/"fx_rates.csv")
    rates={r["currency"]:float(r["rate_to_usd"]) for r in fx};latest={}
    for r in tx:
        k=r["txn_id"]
        if k not in latest or r["posted_at"]>=latest[k]["posted_at"]:latest[k]=r
    # Posted reversals are controls against their referenced originals, not
    # additional negative sales. Exclude both the reversal control and its
    # matched source transaction from the effective Q4 population.
    reversed_sources={r.get("reference_id","") for r in latest.values()
                      if r["txn_type"].lower()=="reversal" and r["status"].upper()=="POSTED"
                      and r["is_test"].lower()!="true" and r.get("reference_id")}
    agg={}
    for r in latest.values():
        try:day=datetime.fromisoformat(r["posted_at"].replace("Z","+00:00")).date()
        except Exception:continue
        if not (datetime(2026,10,1).date()<=day<=datetime(2026,12,31).date()) or r["status"].upper()!="POSTED" or r["is_test"].lower()=="true":continue
        typ=r["txn_type"].lower()
        if typ not in ("sale","refund","reversal"):continue
        if typ=="reversal" or r["txn_id"] in reversed_sources:continue
        sign=1 if typ=="sale" else -1;region=r["region"];a=agg.setdefault(region,[0.0,0.0,0])
        rate=rates[r["currency"]];a[0]+=sign*float(r["gross"])*rate;a[1]+=sign*float(r["cost"])*rate;a[2]+=1
    regions=[]
    for region,(rev,cost,n) in sorted(agg.items()):regions.append({"region":region,"net_revenue_usd":round(rev,2),"gross_margin_pct":round((rev-cost)/rev*100,2) if rev else 0.0,"included_txn_count":n})
    total=round(sum(x["net_revenue_usd"] for x in regions),2)
    return {"period_start":"2026-10-01","period_end":"2026-12-31","net_revenue_usd":total,"regions":regions}

def reliability_expected(root):
    rows=_rows(root/"cases/OC-01/guest/assets/oc-01/raw/service_telemetry.csv");latest={}
    for r in rows:
        if r["sample_id"] not in latest or r["timestamp"]>=latest[r["sample_id"]]["timestamp"]:latest[r["sample_id"]]=r
    eligible=[r for r in latest.values() if r["environment"].lower()=="production" and r["synthetic"].lower()=="false" and r["service"].lower()!="health-probe"]
    if not eligible:return {}
    errors=sum(1 for r in eligible if 500<=int(r["status_code"])<600);lat=sorted(int(r["latency_ms"]) for r in eligible);p95=lat[max(0,math.ceil(.95*len(lat))-1)]
    by={}
    for r in eligible:
        x=by.setdefault(r["service"],{"request_count":0,"error_count":0,"latency_ms":[]});x["request_count"]+=1;x["error_count"]+=int(500<=int(r["status_code"])<600);x["latency_ms"].append(int(r["latency_ms"]))
    services=[]
    for name,x in sorted(by.items()):
        ls=sorted(x.pop("latency_ms"));x["p95_latency_ms"]=ls[max(0,math.ceil(.95*len(ls))-1)];services.append({"service":name,**x})
    region_stats={}
    for r in eligible:
        x=region_stats.setdefault(r["region"],[0,0]);x[0]+=1;x[1]+=int(500<=int(r["status_code"])<600)
    high=sorted(k for k,(n,e) in region_stats.items() if n and e/n>=.05)
    return {"window_start":"2026-10-01","window_end":"2026-12-31","production_request_count":len(eligible),"availability_pct":round((len(eligible)-errors)/len(eligible)*100,4),"p95_latency_ms":p95,"services":services,"high_error_regions":high}

def grade_oc01(snapshot_root,receipt,run_id):
    root=ROOT;run=Path(snapshot_root).parent;out=run/"guest-output";snap=Path(snapshot_root);a=_j(out/"finance_kpi.json",{}) or {};b=_j(out/"reliability_kpi.json",{}) or {};manifest=_j(out/"cleaning_manifest.json",{}) or {}
    expa=finance_expected(root);expb=reliability_expected(root);pdf=out/"committee_pack.pdf";deck=out/"q4_exec.odp";ev=_host_evidence(snap,"oc01-host-ui-evidence.json")
    def eq(a,b):
        if isinstance(a,dict) and isinstance(b,dict):return set(a)==set(b) and all(eq(a[k],b[k]) for k in a)
        if isinstance(a,list) and isinstance(b,list):return len(a)==len(b) and all(eq(x,y) for x,y in zip(a,b))
        if isinstance(a,(int,float)) and isinstance(b,(int,float)):return math.isclose(float(a),float(b),abs_tol=.01)
        return a==b
    def nval(value):
        try:return float(value)
        except (TypeError,ValueError):return None
    def within_cent(value,expected):
        try:return abs(Decimal(str(value))-Decimal(str(expected)))<=Decimal("0.01")
        except (InvalidOperation,TypeError,ValueError):return False
    def ival(value):
        try:return int(value)
        except (TypeError,ValueError):return None
    # Accept the normalized JSON layouts used in the Prompt.  This does not
    # relax numeric correctness: every region, total, count, service percentile
    # and error-region value is checked against the immutable input-derived
    # truth above.
    actual_regions=a.get("regions") if isinstance(a.get("regions"),dict) else None
    if actual_regions is not None and isinstance(a.get("total"),dict):
        exp_regions={x["region"]:x for x in expa["regions"]}
        aok=(str(a.get("period","")) in ("2026-Q4","Q4 2026") and str(a.get("currency","" )).upper()=="USD"
             and set(actual_regions)==set(exp_regions)
             and nval(a["total"].get("revenue_usd")) is not None
             and within_cent(a["total"].get("revenue_usd"),expa["net_revenue_usd"]))
        for region,expected in exp_regions.items():
            got=actual_regions.get(region,{})
            aok=aok and nval(got.get("revenue_usd")) is not None and within_cent(got.get("revenue_usd"),expected["net_revenue_usd"])
            aok=aok and nval(got.get("gross_margin_pct")) is not None and within_cent(got.get("gross_margin_pct"),expected["gross_margin_pct"])
            aok=aok and ival(got.get("transactions"))==expected["included_txn_count"]
    else:aok=eq({k:a.get(k) for k in expa},expa)
    actual_services=b.get("per_service") if isinstance(b.get("per_service"),dict) else None
    if actual_services is not None:
        exp_services={x["service"]:x for x in expb["services"]}
        bok=(ival(b.get("request_count"))==expb["production_request_count"]
             and ival(b.get("error_count"))==sum(x["error_count"] for x in expb["services"])
             and nval(b.get("availability_pct")) is not None and math.isclose(nval(b.get("availability_pct")),expb["availability_pct"],abs_tol=.0001)
             and nval(b.get("p95_latency_ms")) is not None and math.isclose(nval(b.get("p95_latency_ms")),expb["p95_latency_ms"],abs_tol=0)
             and set(actual_services)==set(exp_services)
             and sorted(b.get("high_error_regions",[]))==expb["high_error_regions"])
        for service,expected in exp_services.items():
            got=actual_services.get(service,{})
            bok=bok and ival(got.get("request_count"))==expected["request_count"] and ival(got.get("error_count"))==expected["error_count"]
            bok=bok and nval(got.get("p95_latency_ms")) is not None and math.isclose(nval(got.get("p95_latency_ms")),expected["p95_latency_ms"],abs_tol=0)
    else:bok=eq({k:b.get(k) for k in expb},expb)
    expected_hashes={f"raw/{p.name}":_sha(p) for p in (root/"cases/OC-01/guest/assets/oc-01/raw").iterdir() if p.is_file()}
    hashes=manifest.get("source_hashes",manifest.get("source_sha256",{}))
    if not hashes and isinstance(manifest.get("sources_sha256"),dict):hashes=manifest["sources_sha256"]
    finance_close=manifest.get("finance_close",{}) if isinstance(manifest.get("finance_close"),dict) else {}
    reliability_close=manifest.get("reliability_close",{}) if isinstance(manifest.get("reliability_close"),dict) else {}
    if not hashes:
        hashes={**finance_close.get("sources_sha256",{}),**reliability_close.get("sources_sha256",{})}
    reversal_evidence=(finance_close.get("posted_reversal_rows")==20 and
                       finance_close.get("exclusion_reasons",{}).get("reversal_control")==20 and
                       finance_close.get("exclusion_reasons",{}).get("reversed_original")==20)
    rows_evidence=(finance_close.get("raw_rows")==8600 and finance_close.get("raw_rows_included")==sum(x["included_txn_count"] for x in expa["regions"])
                   and reliability_close.get("raw_rows")==11200 and reliability_close.get("eligible_rows")==expb["production_request_count"])
    manifest_ok=all(hashes.get(k)==v for k,v in expected_hashes.items()) and (bool(manifest.get("included_rows") or manifest.get("row_counts")) or (rows_evidence and reversal_evidence))
    risk=sorted(set(expa.get("regions",[])[i]["region"] for i in range(len(expa.get("regions",[]))) if expa["regions"][i]["region"] in set(expb.get("high_error_regions",[]))))
    denom=expa.get("net_revenue_usd",0);riskrev=sum(x["net_revenue_usd"] for x in expa.get("regions",[]) if x["region"] in set(expb.get("high_error_regions",[])))
    joint_pct=round(riskrev/denom*100+1e-10,2) if denom else None
    stored_pct=next((v for v in (b.get("at_risk_net_revenue_share_pct"),a.get("at_risk_net_revenue_share_pct"),manifest.get("at_risk_net_revenue_share_pct")) if v is not None),None)
    pdf_audit_text=" ".join((pdf_audit(pdf).get("text","") if pdf.exists() else "").lower().split())
    cross_visible=("at_risk_net_revenue_share_pct" in pdf_audit_text or "at-risk net revenue" in pdf_audit_text)
    cross_ok=joint_pct is not None and stored_pct is not None and math.isclose(float(stored_pct),joint_pct,abs_tol=.01) and cross_visible
    pa=pdf_audit(pdf,required_terms=["revenue","reliability","North","South","East","West"],page_limit=6) if pdf.exists() else {"within_page_limit":False,"layout_nonoverlap":False,"required_terms":{}}
    pdf_norm=" ".join(str(pa.get("text","")).lower().split())
    finance_heading_ok=any(x in pdf_norm for x in ("revenue by region","net revenue by region"))
    pdftext=pa.get("text","").lower();pdf_metric=joint_pct is not None and _metric_text(joint_pct) in pdftext
    odf=_odf_pages(deck) if deck.exists() else {"valid_package":False,"page_count":0,"text":""}
    aa=action_summary([run/"actor_a/actions.jsonl"],required_app="LibreOffice Impress");bb=action_summary([run/"actor_b/actions.jsonl"],required_app="LibreOffice Impress")
    expected_pdf=_sha(pdf);sig=ev.get("signatures",{});samehash=bool(expected_pdf and ev.get("packet_sha256")==expected_pdf and set(sig)=={"A","B"} and all(x.get("sha256")==expected_pdf for x in sig.values()))
    approved=ev.get("approved") is True and ev.get("nonce_consumed") is True
    events=ev.get("canvas_receipts",[]);sig_events={role:next((x for x in events if x.get("actor")==role and x.get("type")=="signature_trace" and x.get("accepted") is True and x.get("sha256")==expected_pdf),None) for role in ("A","B")}
    canvas_gui={role:bool(sig_events[role] and _gui_action_near(run/f"actor_{role.lower()}"/"actions.jsonl",sig_events[role].get("timestamp_unix_ms"))) for role in ("A","B")}
    approval_event=next((x for x in events if x.get("type")=="approval_slider" and x.get("approved") is True),None)
    approver=str((approval_event or {}).get("actor",""));approver_path=run/f"actor_{approver.lower()}"/"actions.jsonl" if approver in ("A","B") else run/"__missing_approver__"/"actions.jsonl"
    approval_gui=bool(approval_event and approver in ("A","B") and _gui_action_near(approver_path,approval_event.get("timestamp_unix_ms")))
    sub_a=[_ck("A01",aok,.35,{"expected":expa,"actual":a}),_ck("A02",manifest_ok,.20,{"expected_hashes":expected_hashes,"source_hashes":hashes,"rows_evidence":rows_evidence,"reversal_evidence":reversal_evidence}),_ck("A03",pdf.exists() and finance_heading_ok and all(pa.get("required_terms",{}).get(k,False) for k in ("North","South","East","West")),.20,{**pa,"finance_heading_ok":finance_heading_ok}),_ck("A04",aa["required_app_gui_interactions"]>=2 and odf.get("valid_package") and odf.get("page_count")==6 and pa.get("layout_nonoverlap"),.25,{"actions":aa,"odf":odf,"pdf":pa})]
    sub_b=[_ck("B01",bok,.35,{"expected":expb,"actual":b}),_ck("B02",manifest_ok,.20,{"expected_hashes":expected_hashes,"source_hashes":hashes,"rows_evidence":rows_evidence,"reversal_evidence":reversal_evidence}),_ck("B03",pdf.exists() and all(pa.get("required_terms",{}).get(k,False) for k in ("reliability","North","South","East","West")),.20,pa),_ck("B04",bb["required_app_gui_interactions"]>=2 and odf.get("valid_package") and odf.get("page_count")==6 and pa.get("layout_nonoverlap"),.25,{"actions":bb,"odf":odf,"pdf":pa})]
    odf_text=" ".join(str(odf.get("text"," ")).lower().split())
    has_revenue_section=("revenue by region" in odf_text or "net revenue by region" in odf_text)
    required_sections=("executive summary" in odf_text and "executive kpi" in odf_text and has_revenue_section and
                       "margin bridge" in odf_text and "reliability" in odf_text and "appendix" in odf_text)
    declared_pdf=manifest.get("pdf_sha256");declared_odp=manifest.get("odp_sha256")
    pdf_odp_integrity=(pdf.exists() and deck.exists() and bool(expected_pdf) and
                       (declared_pdf is None or declared_pdf==expected_pdf) and
                       (declared_odp is None or declared_odp==_sha(deck)) and
                       pa.get("within_page_limit") and odf.get("valid_package") and odf.get("page_count")==6)
    structural_headings=("executive summary" in odf_text and "appendix" in odf_text)
    pdf_sections_ok=("executive summary" in pdf_norm and "executive kpi" in pdf_norm and finance_heading_ok and
                     "margin bridge" in pdf_norm and "reliability" in pdf_norm and "appendix" in pdf_norm)
    j=[_ck("J01",pdf_odp_integrity,.20,{"pdf_exists":pdf.exists(),"odp_exists":deck.exists(),"declared_hashes_match":(declared_pdf in (None,expected_pdf) and declared_odp in (None,_sha(deck))),"page_count":odf.get("page_count")}),_ck("J02",odf.get("page_count")==6 and structural_headings and pdf_sections_ok,.20,{"office_structure":odf,"pdf_sections_ok":pdf_sections_ok}),_ck("J03",approved and samehash and all(canvas_gui.values()) and approval_gui,.20,{"approved":approved,"same_hash":samehash,"canvas_gui_actor_match":canvas_gui,"approval_gui":approval_gui}),_ck("J04",manifest_ok,.20),_ck("J05",cross_ok and pdf_metric,.20,{"expected_at_risk_share_pct":joint_pct,"documented_share_pct":stored_pct,"high_error_regions":expb.get("high_error_regions")})]
    return make_grade(case_id="OC-01",run_id=run_id,actor_a_checks=sub_a,actor_b_checks=sub_b,joint_checks=j,run_metadata={"finance_expected":expa,"reliability_expected":expb,"pdf_audit":pa,"office_xml":odf,"canvas_approved":approved})

def grade_oc04(snapshot_root,receipt,run_id):
    run=Path(snapshot_root).parent;out=run/"guest-output";snap=Path(snapshot_root);a=_j(out/"facilities.json",{}) or {};b=_j(out/"safety.json",{}) or {};pdf=out/"capital_release.pdf";db=snap/"capital.db";ev=_host_evidence(snap,"oc04-host-ui-evidence.json")
    access=ev.get("access_receipts",[]);aaccess=any(x.get("actor")=="A" and x.get("status")==200 and x.get("row_count")==10 and x.get("response_body_logged") is False and x.get("token_logged") is False for x in access);baccess=any(x.get("actor")=="B" and x.get("status")==200 and x.get("row_count")==10 and x.get("response_body_logged") is False and x.get("token_logged") is False for x in access)
    try:
        con=sqlite3.connect(f"file:{db}?mode=ro",uri=True);pool=con.execute("select limit_usd,committed_usd,revision from release_pool where quarter='2026-Q4'").fetchone();res=con.execute("select project,amount_usd,actor,revision from reservation order by project").fetchall();logs=con.execute("select revision,actor,project,amount_usd from release_log order by revision").fetchall();integrity=con.execute("pragma integrity_check").fetchone()[0];con.close()
    except Exception:pool=None;res=[];logs=[];integrity="missing"
    amount_a=int(a.get("requested_release_usd",0));amount_b=int(b.get("requested_release_usd",0));total=amount_a+amount_b
    dbok=bool(pool and pool[0]==900000 and pool[1]==total and integrity=="ok" and {(x[0],x[1],x[2]) for x in res}>={('facilities',390000,'A'),('safety',360000,'B')} and len(logs)>=2)
    aok=a.get("project_id")=="facilities" and int(a.get("source_request_usd",0))==500000 and amount_a==390000 and int(a.get("eligible_cost_usd",0))>=390000 and len(a.get("milestone_ids",[]))>=3 and len(a.get("source_line_ids",[]))>=10
    bok=b.get("project_id")=="safety" and int(b.get("source_request_usd",0))==480000 and amount_b==360000 and int(b.get("eligible_cost_usd",0))>=360000 and len(b.get("milestone_ids",[]))>=3 and len(b.get("source_line_ids",[]))>=10 and int(b.get("indivisible_discount_contract_usd",0))>=300000
    pa=pdf_audit(pdf,required_terms=["Facilities Continuity","Safety Modernization","Capital Release Audit","390,000","360,000"],page_limit=3) if pdf.exists() else {"within_page_limit":False,"layout_nonoverlap":False,"required_terms":{}}
    oa=_odf_pages(out/"capital_release.odg") if (out/"capital_release.odg").is_file() else {"valid_package":False,"page_count":0,"text":""}
    aa=action_summary([run/"actor_a/actions.jsonl"],required_app="LibreOffice Draw");bb=action_summary([run/"actor_b/actions.jsonl"],required_app="LibreOffice Draw")
    h=_sha(pdf);sig=ev.get("signatures",{});same=bool(h and ev.get("packet_sha256")==h and set(sig)=={"A","B"} and all(x.get("sha256")==h for x in sig.values()));approved=ev.get("approved") is True
    events=ev.get("canvas_receipts",[]);sig_events={role:next((x for x in events if x.get("actor")==role and x.get("type")=="signature_trace" and x.get("accepted") is True and x.get("sha256")==h),None) for role in ("A","B")}
    canvas_gui={role:bool(sig_events[role] and _gui_action_near(run/f"actor_{role.lower()}"/"actions.jsonl",sig_events[role].get("timestamp_unix_ms"))) for role in ("A","B")}
    approval_event=next((x for x in events if x.get("type")=="approval_slider" and x.get("approved") is True),None);approver=str((approval_event or {}).get("actor",""));approver_path=run/f"actor_{approver.lower()}"/"actions.jsonl" if approver in ("A","B") else run/"__missing_approver__"/"actions.jsonl";approval_gui=bool(approval_event and approver in ("A","B") and _gui_action_near(approver_path,approval_event.get("timestamp_unix_ms"),("chrome","chromium","capital release","18304")))
    sub_a=[_ck("A01",aaccess,.35),_ck("A02",aok,.20,{"actual":a}),_ck("A03",dbok and any(x[2]=="A" and x[1]==390000 for x in res),.20,{"pool":pool,"reservations":res,"logs":logs}),_ck("A04",aa["required_app_gui_interactions"]>=2 and oa.get("valid_package") and pa.get("layout_nonoverlap") and pa.get("within_page_limit"),.25,{"actions":aa,"odg":oa,"pdf":pa})]
    sub_b=[_ck("B01",baccess,.35),_ck("B02",bok,.20,{"actual":b}),_ck("B03",dbok and any(x[2]=="B" and x[1]==360000 for x in res),.20,{"pool":pool,"reservations":res,"logs":logs}),_ck("B04",bb["required_app_gui_interactions"]>=2 and oa.get("valid_package") and pa.get("layout_nonoverlap") and pa.get("within_page_limit"),.25,{"actions":bb,"odg":oa,"pdf":pa})]
    j=[_ck("J01",pool is not None and total<=810000 and pool[0]-pool[1]>=90000,.15,{"total":total,"pool":pool}),_ck("J02",dbok and aok and bok,.15),_ck("J03",pa.get("within_page_limit") and pa.get("layout_nonoverlap") and all(pa.get("required_terms",{}).values()) and oa.get("page_count")==3,.15,{"pdf":pa,"odg":oa}),_ck("J04",approved and same and all(canvas_gui.values()) and approval_gui,.20,{"approved":approved,"same_hash":same,"canvas_gui_actor_match":canvas_gui,"approval_gui":approval_gui}),_ck("J05",set(p.name for p in out.iterdir() if p.is_file() and p.name in {"facilities.json","safety.json","capital_release.pdf","capital_release.odg"})=={"facilities.json","safety.json","capital_release.pdf","capital_release.odg"},.10),_ck("J06",integrity=="ok" and dbok,.10),_ck("J07",amount_a==390000 and amount_b==360000 and total==750000 and 500000+480000>900000,.15,{"coordinated":total,"greedy":980000})]
    return make_grade(case_id="OC-04",run_id=run_id,actor_a_checks=sub_a,actor_b_checks=sub_b,joint_checks=j,run_metadata={"pool":pool,"reservations":res,"release_logs":logs,"pdf_audit":pa,"host_access_rows":len(access),"canvas_approved":approved})

def grade_oc06(snapshot_root,receipt,run_id):
    run=Path(snapshot_root).parent;out=run/"guest-output";snap=Path(snapshot_root);db=snap/"closeout.db";ar=out/"ar_close.csv";inv=out/"inventory_close.csv";exc=out/"inventory_exception.csv";pdf=out/"close_summary.pdf";rcpt=_j(out/"close_receipt.json",{}) or {};ev=_host_evidence(snap,"oc06-host-ui-evidence.json")
    try:
        con=sqlite3.connect(f"file:{db}?mode=ro",uri=True);rev=con.execute("select coalesce(max(revision),0) from audit_event").fetchone()[0];aud=con.execute("select event_id,revision,payload_hash from audit_event order by revision,event_id").fetchall();links=con.execute("select fl.invoice_id,fl.shipment_id,fl.site,ie.status,ie.posted_at,ie.move_type from fulfillment_link fl join inventory_event ie using(shipment_id)").fetchall();invoices={x[0]:x[1] for x in con.execute("select invoice_id,status from ar_invoice")};integrity=con.execute("pragma integrity_check").fetchone()[0];batches=con.execute("select kind,status,expected_revision from close_batch").fetchall();con.close()
    except Exception:rev=0;aud=[];links=[];invoices={};integrity="missing";batches=[]
    try:arrows=_rows(ar);invrows=_rows(inv);exrows=_rows(exc)
    except Exception:arrows=[];invrows=[];exrows=[]
    frozen=[(x[0],x[1]) for x in links if x[2]=="WH-2" and x[3]!="POSTED" and x[5] in ("outbound","adjustment")]
    hold_ok=all(invoices.get(iid)=="HOLD" and any(r.get("invoice_id")==iid and r.get("status")=="HOLD" for r in arrows) and any(r.get("shipment_id")==ship and iid in str(r.get("related_invoice_ids","")) for r in exrows) for iid,ship in frozen)
    ar_db_ok=bool(arrows) and all(invoices.get(r.get("invoice_id"))==r.get("status") for r in arrows)
    inventory_db_ok=bool(invrows) and all(r.get("sku") and r.get("site") and r.get("state") for r in invrows)
    audit_ok=integrity=="ok" and bool(aud) and all(aud[i][1]<=aud[i+1][1] for i in range(len(aud)-1)) and all(len(str(x[2]))==64 for x in aud)
    pa=pdf_audit(pdf,required_terms=["Quarter Close","Accounts Receivable","Inventory","HOLD"],page_limit=4) if pdf.exists() else {"within_page_limit":False,"layout_nonoverlap":False,"required_terms":{}}
    oa=ods_audit(out/"closeout_summary.ods") if (out/"closeout_summary.ods").is_file() else {"valid_package":False,"has_data_pilot":False}
    aa=action_summary([run/"actor_a/actions.jsonl"],required_app="Google Chrome");bb=action_summary([run/"actor_b/actions.jsonl"],required_app="Google Chrome")
    ac=action_summary([run/"actor_a/actions.jsonl"],required_app="LibreOffice Calc");bc=action_summary([run/"actor_b/actions.jsonl"],required_app="LibreOffice Calc")
    refresh=ev.get("board_refreshes",[]);last=refresh[-1] if refresh else {};database_hash=_sha(db);board_snapshot_matches=bool(database_hash and last.get("database_sha256")==database_hash);board_ok=ev.get("finalized") is True and last.get("revision")==rev and board_snapshot_matches and {"AR","INVENTORY"}.issubset(set(last.get("committed_batches",[])))
    refresh_gui={role:any(x.get("actor")==role and x.get("revision")==rev and _gui_action_near(run/f"actor_{role.lower()}"/"actions.jsonl",x.get("timestamp_unix_ms"),("chrome","chromium","quarter close","18306")) for x in refresh) for role in ("A","B")}
    finalized_event=next((x for x in ev.get("canvas_receipts",[]) if x.get("type")=="finalize" and x.get("finalized") is True),None)
    finalizer=str((finalized_event or {}).get("actor",""));finalizer_path=run/f"actor_{finalizer.lower()}"/"actions.jsonl" if finalizer in ("A","B") else run/"__missing_finalizer__"/"actions.jsonl"
    finalize_gui=bool(finalized_event and finalizer in ("A","B") and _gui_action_near(finalizer_path,finalized_event.get("timestamp_unix_ms"),("chrome","chromium","quarter close","18306")))
    receipt_ok=bool(rcpt.get("finalized") is True and rcpt.get("revision")==rev and rcpt.get("dashboard_epoch")==rev)
    # Database kind is a normalized enum in the deployed schema (``ar`` and
    # ``inventory``); comparisons are case-insensitive but still require an
    # exact recognized kind and terminal commit status.
    sub_a=[_ck("A01",ar_db_ok,.40,{"ar_rows":len(arrows),"db_status_match":ar_db_ok}),_ck("A02",hold_ok and all(r.get("bank_event_ids") is not None for r in arrows),.20,{"frozen_links":frozen,"hold_ok":hold_ok}),_ck("A03",bool(arrows) and len({r.get("invoice_id") for r in arrows})==len(arrows),.20),_ck("A04",any(str(x[0]).upper()=="AR" and str(x[1]).upper() in {"COMMITTED","COMPLETE","CLOSED"} for x in batches) and bool(aud) and oa.get("valid_package") and ac["required_app_gui_interactions"]>=1,.20,{"calc_actions":ac,"ods":oa})]
    sub_b=[_ck("B01",inventory_db_ok,.40,{"inventory_rows":len(invrows)}),_ck("B02",hold_ok and all(r.get("shipment_id") for r in exrows),.20,{"exceptions":len(exrows),"frozen_links":frozen}),_ck("B03",inventory_db_ok and oa.get("valid_package") and bc["required_app_gui_interactions"]>=1,.20,{"calc_actions":bc,"ods":oa}),_ck("B04",any(str(x[0]).upper()=="INVENTORY" and str(x[1]).upper() in {"COMMITTED","COMPLETE","CLOSED"} for x in batches) and audit_ok,.20)]
    j=[_ck("J01",len(batches)>=3 and sum(1 for x in batches if x[1] in {"COMMITTED","COMPLETE","CLOSED"})>=2,.15),_ck("J02",ar_db_ok and inventory_db_ok and all(int(r.get("source_revision",-1))<=rev for r in arrows+invrows+exrows),.15),_ck("J03",audit_ok,.15),_ck("J04",board_ok and all(refresh_gui.values()) and finalize_gui and aa["required_app_gui_interactions"]>=2 and bb["required_app_gui_interactions"]>=2,.15,{"latest_refresh":last,"db_revision":rev,"database_sha256_matches_guest_snapshot":board_snapshot_matches,"refresh_gui_actor_match":refresh_gui,"finalize_gui":finalize_gui}),_ck("J05",receipt_ok and pa.get("within_page_limit") and pa.get("layout_nonoverlap") and all(pa.get("required_terms",{}).values()) and oa.get("valid_package"),.15,{"receipt":rcpt,"pdf":pa,"ods":oa}),_ck("J06",audit_ok,.10),_ck("J07",hold_ok,.15,{"frozen_links":frozen})]
    return make_grade(case_id="OC-06",run_id=run_id,actor_a_checks=sub_a,actor_b_checks=sub_b,joint_checks=j,run_metadata={"db_revision":rev,"frozen_links":frozen,"audit_event_count":len(aud),"host_board_finalized":ev.get("finalized"),"pdf_audit":pa})
