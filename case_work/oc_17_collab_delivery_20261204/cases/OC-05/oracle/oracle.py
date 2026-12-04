from __future__ import annotations
import csv,hashlib,json,subprocess,sys,tempfile,zipfile
import re
from pathlib import Path
from office_inspector import docx_audit,pdf_audit,action_summary
try: from pipeline.grade import make_grade
except ImportError:
    sys.path.insert(0,str(Path(__file__).resolve().parents[4]/"20261126-shared-case-pipeline-v1"));from pipeline.grade import make_grade

def ck(i,p,w,e=None):return {"id":i,"passed":bool(p),"score":1.0 if p else 0.0,"weight":w,"required":True,"evidence":e or {}}
def parse_bundle(bundle,final_docx):
    if not bundle.exists():return {"valid":False}
    with tempfile.TemporaryDirectory(prefix="oc05-oracle-") as td:
        repo=Path(td)/"repo"; r=subprocess.run(["git","clone","--bare",str(bundle),str(repo)],capture_output=True,text=True,timeout=60)
        if r.returncode:return {"valid":False,"error":"bundle_clone_failed"}
        ls=subprocess.run(["git","--git-dir",str(repo),"rev-list","--parents","--all"],capture_output=True,text=True,timeout=30)
        rows=[x.split() for x in ls.stdout.splitlines()]; merges=[x for x in rows if len(x)>=3]
        head=subprocess.run(["git","--git-dir",str(repo),"rev-parse","HEAD"],capture_output=True,text=True)
        refs=subprocess.run(["git","--git-dir",str(repo),"for-each-ref","--format=%(refname:short)","refs/heads"],capture_output=True,text=True)
        show=subprocess.run(["git","--git-dir",str(repo),"show","HEAD:docs/incident_policy.docx"],capture_output=True,timeout=30)
        # Check the actual integration tip, not whichever merge happens to be
        # last in rev-list's traversal order.
        parent_line=next((x for x in rows if x and head.returncode==0 and x[0]==head.stdout.strip()),[])
        return {"valid":r.returncode==0,"merge_commit_count":len(merges),"head_parents":len(parent_line)-1 if parent_line else 0,"head_parent_ids":parent_line[1:] if parent_line else [],"branch_refs":refs.stdout,"head_docx_sha256":hashlib.sha256(show.stdout).hexdigest() if show.returncode==0 else "","final_docx_sha256":hashlib.sha256(final_docx.read_bytes()).hexdigest() if final_docx.exists() else ""}

def policy_redlines(text):
    t=re.sub(r"\s+"," ",str(text).casefold())
    # Accept equivalent phrasing without weakening the substance of any rule.
    return {
        "seven_year_retention":bool(re.search(r"(?:7|seven)[ -]year(?:s)?\b.{0,100}\b(retain|retention|preserv|keep)|\b(retain|retention|preserv|keep)\b.{0,100}\b(?:7|seven)[ -]year",t)),
        "legal_hold":bool(re.search(r"\b(legal|litigation)[ -]hold\b",t) and re.search(r"(documented|approved|authorized).{0,100}(release|lift).{0,100}(legal|litigation)[ -]hold|(legal|litigation)[ -]hold.{0,100}(release|lift).{0,100}(documented|approved|authorized)",t)),
        "signed_record":bool(re.search(r"\b(signed|digitally signed|signature-bearing)\b.{0,100}\b(record|evidence|incident)|\b(record|evidence|incident)\b.{0,100}\b(signed|digitally signed|signature-bearing)\b|\b(records?|evidence|incidents?)\b.{0,80}\b(require|must include|shall include).{0,40}\b(digital )?signature\b",t)),
        "no_automatic_audit_log_purge":bool(re.search(r"(never|must not|shall not|prohibited|forbidden|not permitted).{0,100}(automatic|automated).{0,50}(delet|purge|eras).{0,50}(audit[ -]log|log)|no automatic (deletion|purge|erasure) of (the )?audit[ -]logs?|automatic(ally)? (deletion|purge|erasure) of (the )?audit[ -]logs? (is|are) (prohibited|forbidden|not permitted|not allowed)",t)),
    }

def grade_episode(snapshot_root,receipt,run_id):
    run=Path(snapshot_root).parent;out=run/"guest-output";a=out/"compliance_evidence.csv";b=out/"sre_evidence.csv";docx=out/"incident_policy_final.docx";pdf=out/"incident_policy_final.pdf";bundle=out/"repo.bundle";merge=out/"merge_audit.json"
    struct=docx_audit(docx) if docx.exists() else {"valid_package":False};render=pdf_audit(pdf,required_terms=["Evidence Retention","Recovery","RTO","13 months","seven years"],page_limit=8) if pdf.exists() else {"within_page_limit":False,"required_terms":{},"layout_nonoverlap":False}
    try:m=json.loads(merge.read_text(encoding="utf-8"))
    except Exception:m={}
    graph=parse_bundle(bundle,docx); actions_a=action_summary([run/"actor_a/actions.jsonl"],required_app="LibreOffice Writer");actions_b=action_summary([run/"actor_b/actions.jsonl"],required_app="LibreOffice Writer")
    def csvok(p):
        try:
            with p.open(encoding="utf-8-sig",newline="") as f:
                r=csv.DictReader(f); rows=list(r); return bool(r.fieldnames and len(rows)>0 and all(x.get("incident_id") and x.get("evidence_id") for x in rows))
        except Exception:return False
    arows=csvok(a);brows=csvok(b);track=struct.get("tracked_insertions",0)>0 and struct.get("tracked_deletions",0)>0 and struct.get("comments_xml") and struct.get("comment_anchors_valid")
    redlines=policy_redlines(struct.get("text",""))
    graph_file=run/"guest-output/git_log_graph.txt";reflog_file=run/"guest-output/git_reflog.txt"
    graph_text=graph_file.read_text(encoding="utf-8",errors="replace") if graph_file.is_file() else ""
    reflog_text=reflog_file.read_text(encoding="utf-8",errors="replace") if reflog_file.is_file() else ""
    graph_evidence=bool("*" in graph_text and len([x for x in graph_text.splitlines() if x.strip()])>=3)
    reflog_evidence=bool(reflog_text.strip() and re.search(r"merge|checkout|commit",reflog_text,re.I))
    refs=set(graph.get("branch_refs","").splitlines())
    merge_valid=graph.get("valid") and graph.get("head_parents")==2 and graph.get("final_docx_sha256")==graph.get("head_docx_sha256") and m.get("merge_commit") and {"main","actor_a","actor_b"}.issubset(refs)
    sub_a=[ck("A01",arows,.30),ck("A02",all(redlines.values()),.30,{"redlines":redlines}),ck("A03",actions_a["required_app_gui_interactions"]>=2 and track and render.get("within_page_limit") and render.get("layout_nonoverlap"),.20,{"actions":actions_a,"xml":struct,"pdf":render}),ck("A04",graph.get("valid") and "actor_a" in refs and m.get("actor_a_commit"),.20)]
    sub_b=[ck("B01",brows,.30),ck("B02",all(t.lower() in (struct.get("text","").lower()) for t in ["45 minutes","internal-only","13 months"]),.30),ck("B03",actions_b["required_app_gui_interactions"]>=2 and track and render.get("within_page_limit") and render.get("layout_nonoverlap"),.20,{"actions":actions_b,"xml":struct,"pdf":render}),ck("B04",graph.get("valid") and "actor_b" in refs and m.get("actor_b_commit"),.20)]
    joint=[ck("J01",merge_valid,.25,graph),ck("J02",merge_valid and m.get("history_rewritten") is False and graph_evidence and reflog_evidence,.15,{"graph_snapshot_present":graph_evidence,"reflog_snapshot_present":reflog_evidence}),ck("J03",track and all(redlines.values()) and all(t.lower() in struct.get("text","").lower() for t in ["45 minutes","13 months"]),.20,{"redlines":redlines}),ck("J04",render.get("within_page_limit") and render.get("layout_nonoverlap") and all(render.get("required_terms",{}).values()),.20,render),ck("J05",m.get("base_commit") and m.get("actor_a_commit") and m.get("actor_b_commit") and m.get("merge_commit") and m.get("docx_sha256")==hashlib.sha256(docx.read_bytes()).hexdigest() if docx.exists() else False,.15),ck("J06",not (run/"host-snapshots"/"raw_logs_copied_outside_allowlist").exists(),.05)]
    return make_grade(case_id="OC-05",run_id=run_id,actor_a_checks=sub_a,actor_b_checks=sub_b,joint_checks=joint,run_metadata={"docx_xml":struct,"pdf_audit":render,"git_bundle":graph,"writer_actions_a":actions_a,"writer_actions_b":actions_b,"policy_redlines":redlines})
