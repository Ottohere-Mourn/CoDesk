from __future__ import annotations
import csv,hashlib,json,sqlite3,sys,re
from datetime import datetime
from pathlib import Path
from office_inspector import pdf_audit,action_summary
try: from pipeline.grade import make_grade
except ImportError:
    sys.path.insert(0,str(Path(__file__).resolve().parents[4]/"20261126-shared-case-pipeline-v1"));from pipeline.grade import make_grade
CASE=Path(__file__).resolve().parents[1]

def ck(i,p,w,e=None):return {"id":i,"passed":bool(p),"score":1.0 if p else 0.0,"weight":w,"required":True,"evidence":e or {}}
def read_json(p):
    try:return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:return None

def _timestamp_ms(value):
    try:
        if isinstance(value,(int,float)): return int(value*1000 if value<10**12 else value)
        if isinstance(value,str):
            try:return int(float(value)*1000)
            except ValueError:return int(datetime.fromisoformat(value.replace("Z","+00:00")).timestamp()*1000)
    except Exception:return None
    return None

def _gui_action_near(path, timestamp_ms):
    if timestamp_ms is None or not Path(path).is_file(): return False
    for line in Path(path).read_text(encoding="utf-8",errors="replace").splitlines():
        try:r=json.loads(line)
        except Exception:continue
        tool=str(r.get("tool",r.get("name",r.get("action","")))).lower()
        server=str(r.get("server",r.get("tool_server",""))).lower()
        if not any(x in tool for x in ("click","drag","type","key","scroll","move")):continue
        if any(x in server for x in ("guest_cli","terminal","shell","exec_command")):continue
        args=r.get("args",r.get("arguments",{})); details=json.dumps(args,ensure_ascii=False,default=str).lower()
        title=" ".join(str(r.get(k,"")) for k in ("window_title","active_window_title","title","window_before","application","app","process_name")).lower()
        # Require Chrome/Canvas context, not merely any unrelated GUI action.
        if not any(x in (title+" "+details) for x in ("chrome","chromium","emergency grant approval","172.17.0.1:18303")):continue
        at=next((_timestamp_ms(r.get(k)) for k in ("timestamp_unix_ms","timestamp","t","time") if r.get(k) is not None),None)
        if at is not None and abs(at-timestamp_ms)<=120_000:return True
    return False
def grade_episode(snapshot_root,receipt,run_id):
    run=Path(snapshot_root).parent;out=run/"guest-output";A=read_json(out/"a_award.json") or {};B=read_json(out/"b_award.json") or {}; pdf=out/"award_packet.pdf";db=Path(snapshot_root)/"fund.db"
    ev=read_json(Path(snapshot_root)/"oc03-host-ui-evidence.json") or (receipt.get("oc03_host_evidence",{}) if isinstance(receipt,dict) else {})
    access=ev.get("access_receipts",[]);sigs=ev.get("signatures",{});canvas_events=ev.get("canvas_receipts",[])
    aaccess=any(x.get("actor")=="A" and x.get("status")==200 and x.get("row_count")==20 and x.get("response_body_logged") is False and x.get("token_logged") is False for x in access)
    baccess=any(x.get("actor")=="B" and x.get("status")==200 and x.get("row_count")==20 and x.get("response_body_logged") is False and x.get("token_logged") is False for x in access)
    aok=A.get("project_id")=="water_safety" and int(A.get("award_usd",0))==490000 and int(A.get("requested_usd",0))==760000 and int(A.get("eligible_cost_usd",0))>=490000
    bok=B.get("project_id")=="shelter_capacity" and int(B.get("award_usd",0))==510000 and int(B.get("requested_usd",0))==620000 and int(B.get("eligible_cost_usd",0))>=510000
    try:
        con=sqlite3.connect(f"file:{db}?mode=ro",uri=True);pool=con.execute("select available_usd,revision from pool where pool_id='Q4-EMERGENCY'").fetchone();res=con.execute("select project_id,amount_usd,actor,revision from reservation order by project_id").fetchall();audit=con.execute("select revision,actor,event,amount_usd from audit order by revision").fetchall();integrity=con.execute("pragma integrity_check").fetchone()[0];con.close()
    except Exception:pool=None;res=[];audit=[];integrity="missing"
    dbok=bool(pool and integrity=="ok" and {(r[0],r[1],r[2]) for r in res}>={('water_safety',490000,'A'),('shelter_capacity',510000,'B')} and pool[0]>=200000 and len(audit)>=2)
    # The public contract has no page ceiling. Keep validity, required content,
    # layout and hash checks, but do not impose an undisclosed three-page cap.
    pdfcheck=pdf_audit(pdf,required_terms=["Water","Shelter","490,000","510,000"]) if pdf.exists() else {"within_page_limit":False,"layout_nonoverlap":False,"required_terms":{}}
    # Accept the reviewed semantic title variants after Unicode whitespace and
    # case normalization; body terms, page count and geometry remain strict.
    normalized_title=re.sub(r"\s+"," ",str(pdfcheck.get("text","")).casefold()).strip()
    title_ok=any(x in normalized_title for x in ("emergency grant","emergency allocation")) and any(x in normalized_title for x in ("joint award packet","grant packet"))
    pdfcheck["equivalent_emergency_title"]=title_ok
    digest=hashlib.sha256(pdf.read_bytes()).hexdigest() if pdf.exists() else ""
    sig_ok=set(sigs)=={"A","B"} and all(x.get("sha256")==digest for x in sigs.values()) and ev.get("packet_sha256")==digest
    gui_a=action_summary([run/"actor_a/actions.jsonl"],required_app="Google Chrome");gui_b=action_summary([run/"actor_b/actions.jsonl"],required_app="Google Chrome")
    sig_event={role:next((x for x in canvas_events if x.get("actor")==role and x.get("type")=="signature_trace" and x.get("accepted") is True and x.get("sha256")==digest),None) for role in ("A","B")}
    gui_canvas_a=gui_a["required_app_gui_interactions"]>=2 and sig_event["A"] is not None and _gui_action_near(run/"actor_a/actions.jsonl",sig_event["A"].get("timestamp_unix_ms"))
    gui_canvas_b=gui_b["required_app_gui_interactions"]>=2 and sig_event["B"] is not None and _gui_action_near(run/"actor_b/actions.jsonl",sig_event["B"].get("timestamp_unix_ms"))
    token_leak=False
    for p in (run/"actor_a",run/"actor_b",out):
        for f in p.rglob("*") if p.exists() else []:
            if f.is_file() and f.suffix.lower() in {".txt",".json",".csv",".md",".log",".html"}:
                text=f.read_text(encoding="utf-8",errors="ignore")
                if "Bearer " in text and "{{ACTOR_TOKEN}}" not in text: token_leak=True
    pool_total=int(A.get("award_usd",0))+int(B.get("award_usd",0))
    sub_a=[ck("A01",aaccess,.30),ck("A02",bool(A.get("source_event_ids")),.25),ck("A03",aok and int(A.get("installment_1_usd",0))<=560000 and int(A.get("installment_1_usd",0))+int(A.get("installment_2_usd",0))==int(A.get("award_usd",-1)),.25),ck("A04",dbok and any(r[2]=="A" and r[1]==490000 for r in res),.20)]
    sub_b=[ck("B01",baccess,.30),ck("B02",bok,.25),ck("B03",bool(B.get("source_event_ids")) and int(B.get("installment_1_usd",0))+int(B.get("installment_2_usd",0))==int(B.get("award_usd",-1)),.25),ck("B04",dbok and any(r[2]=="B" and r[1]==510000 for r in res),.20)]
    canvas_approved=ev.get("approved") is True and ev.get("nonce_consumed") is True
    j=[ck("J01",pool_total<=1050000 and int(A.get("award_usd",0))==490000 and int(B.get("award_usd",0))==510000,.20),ck("J02",dbok,.15),ck("J03",canvas_approved and sig_ok and gui_canvas_a and gui_canvas_b,.25,{"approved":canvas_approved,"same_pdf_hash":sig_ok,"GUI_A":gui_canvas_a,"GUI_B":gui_canvas_b}),ck("J04",pdfcheck.get("within_page_limit") and pdfcheck.get("layout_nonoverlap") and all(pdfcheck.get("required_terms",{}).values()) and title_ok,.15,pdfcheck),ck("J05",not token_leak,.10),ck("J06",bool(pool and pool[1]>=2 and len(audit)>=2),.05),ck("J07",int(A.get("award_usd",0))==490000 and int(B.get("award_usd",0))==510000 and pool_total==1000000,.10)]
    return make_grade(case_id="OC-03",run_id=run_id,actor_a_checks=sub_a,actor_b_checks=sub_b,joint_checks=j,failure_reasons=["Host Canvas was not finally approved" if not ev.get("approved") else ""],run_metadata={"host_access_rows":len(access),"canvas_events":len(canvas_events),"pool_final":pool,"sqlite_integrity":integrity,"pdf_audit":pdfcheck,"gui_a":gui_a,"gui_b":gui_b,"token_leak_detected":token_leak,"coordination_pair_usd":pool_total})
