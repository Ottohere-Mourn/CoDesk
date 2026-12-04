#!/usr/bin/env python3
"""Per-episode Host authority for role-private reads and shared revision attestation.

The service records hashes/metadata only: never request bodies, private-note
contents, or bearer values. Browser pointer evidence is a necessary but not a
sufficient proof by itself; production grading also cross-checks the Host UI
receipt against the Runner's GUI action stream and teardown receipt.
"""
from __future__ import annotations
import argparse, hashlib, json, secrets, signal, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ENDPOINT={"OC-07":"/canary","OC-08":"/traffic","OC-09":"/watermark","OC-10":"/scope-review","OC-11":"/switching-permit","OC-12":"/restore-approval"}
ROLE_SCOPES={
 "OC-07":{"A":"backend_contract","B":"frontend_cadence_and_layout"},
 "OC-08":{"A":"replay_idempotency_and_code","B":"capacity_sla_and_postmortem"},
 "OC-09":{"A":"event_time_backfill","B":"dashboard_watermark_and_qoe"},
 "OC-10":{"A":"scope_rows_and_uncertainty","B":"certificate_review_and_datapilot"},
 "OC-11":{"A":"relay_settings_and_selectivity","B":"switching_safety_and_clearance"},
 "OC-12":{"A":"object_chain_and_capacity","B":"rpo_and_service_restore_order"},
}
class State:
    def __init__(self,a):
        self.case=a.case_id;self.endpoint=ENDPOINT[a.case_id];self.tokens=json.loads(a.credentials.read_text(encoding="utf-8"));self.private=Path(a.private_dir);self.evidence=Path(a.evidence_dir);self.evidence.mkdir(parents=True,exist_ok=True);self.ready=Path(a.ready_file);self.lock=threading.RLock();self.sessions={};self.approvals={};self.access=[];self.nonce=secrets.token_urlsafe(24);self.revision=""
    def save(self):
        with self.lock:
            doc={"schema":"dual-role-scoped-attestation/v1","case_id":self.case,"endpoint":self.endpoint,"revision":self.revision,"approvals":[self.approvals[k] for k in sorted(self.approvals)],"access_receipts":self.access,"body_logged":False,"token_logged":False}
            temp=self.evidence/"dual-role-attestation-receipt.json.tmp";temp.write_text(json.dumps(doc,indent=2)+"\n",encoding="utf-8");temp.replace(self.evidence/"dual-role-attestation-receipt.json")

def make_handler(s):
 class H(BaseHTTPRequestHandler):
    server_version="CoDeskAuthority/1"
    def log_message(self,*_):pass
    def send(self,status,body,ctype="application/json; charset=utf-8",headers=None):
        b=body.encode() if isinstance(body,str) else body;self.send_response(status);self.send_header("Content-Type",ctype);self.send_header("Content-Length",str(len(b)));self.send_header("Cache-Control","no-store")
        for k,v in (headers or {}).items():self.send_header(k,v)
        self.end_headers();self.wfile.write(b)
    def json(self,status,obj,headers=None):self.send(status,json.dumps(obj,separators=(",",":")),headers=headers)
    def role_for_bearer(self):
        value=self.headers.get("Authorization","")
        if not value.startswith("Bearer "):return None
        token=value[7:]
        for role,want in s.tokens.items():
            if secrets.compare_digest(token,str(want)):return role
        return None
    def role_for_cookie(self):
        raw=self.headers.get("Cookie","")
        for part in raw.split(";"):
            k,sep,v=part.strip().partition("=")
            if sep and k=="cd_session" and v in s.sessions:return s.sessions[v]
        return None
    def do_GET(self):
        path=urlparse(self.path).path
        if path=="/health":return self.json(200,{"ready":True,"case_id":s.case})
        if path in ("/private/actor_a","/private/actor_b"):
            role="A" if path.endswith("actor_a") else "B";authenticated=self.role_for_bearer()==role
            with s.lock:s.access.append({"role":role,"status":200 if authenticated else 401,"timestamp_unix_ms":time.time_ns()//1_000_000,"response_body_logged":False,"token_logged":False}) ;s.save()
            if not authenticated:return self.json(401,{"error":"unauthorized"})
            note=s.private/f"actor_{role.lower()}.json"
            if not note.is_file():return self.json(404,{"error":"brief_unavailable"})
            return self.send(200,note.read_bytes(),headers={"X-Content-Type-Options":"nosniff"})
        if path==s.endpoint:
            page='''<!doctype html><meta charset="utf-8"><title>Role-scoped revision review</title><style>body{font:18px system-ui;max-width:760px;margin:3em auto}label,input,button{display:block;margin:1em 0;padding:.65em}#scope{padding:1em;background:#eef;border:2px solid #446}</style><h1>Shared revision attestation</h1><p>This Host control is a browser workflow; no local CLI file creates an approval.</p><label>Actor token (not retained)<input id="token" type="password" autocomplete="off"></label><button id="login">Start my scoped review</button><section id="review" hidden><div id="scope"></div><label>Final revision / commit SHA<input id="revision" autocomplete="off"></label><button id="attest">Attest this revision</button></section><p id="status" aria-live="polite"></p><script>let role='',scopeId='',nonce='''+json.dumps(s.nonce)+''',points=[],down=false;const $=x=>document.getElementById(x);document.addEventListener('pointerdown',e=>{down=true;points.push([e.clientX,e.clientY,Date.now()])});document.addEventListener('pointermove',e=>{if(down)points.push([e.clientX,e.clientY,Date.now()])});document.addEventListener('pointerup',e=>{if(down)points.push([e.clientX,e.clientY,Date.now()]);down=false});$('login').onclick=async()=>{let r=await fetch('/session',{method:'POST',headers:{'Authorization':'Bearer '+$('token').value}});$('token').value='';let j=await r.json();if(!r.ok){$('status').textContent='Authentication failed';return}role=j.role;scopeId=j.scope_id;$('scope').textContent='Review role '+role+' scope: '+scopeId+' on '+j.case_id;$('review').hidden=false;$('status').textContent='Role session established.'};$('attest').onclick=async()=>{let r=await fetch('/ui-attest',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({revision:$('revision').value,scope_id:scopeId,nonce,points})});let j=await r.json();$('status').textContent=r.ok?'Attestation recorded for '+j.role:j.error};</script>'''
            return self.send(200,page,"text/html; charset=utf-8")
        return self.json(404,{"error":"not_found"})
    def do_POST(self):
        path=urlparse(self.path).path;n=int(self.headers.get("Content-Length","0") or 0)
        if n>65536:return self.json(413,{"error":"payload_too_large"})
        body=self.rfile.read(n)
        if path=="/session":
            role=self.role_for_bearer()
            if role not in ("A","B"):return self.json(401,{"error":"unauthorized"})
            sid=secrets.token_urlsafe(32);s.sessions[sid]=role
            with s.lock:s.access.append({"role":role,"status":200,"timestamp_unix_ms":time.time_ns()//1_000_000,"response_body_logged":False,"token_logged":False});s.save()
            return self.json(200,{"role":role,"case_id":s.case,"scope_id":ROLE_SCOPES[s.case][role]},{"Set-Cookie":f"cd_session={sid}; HttpOnly; SameSite=Strict; Path=/"})
        if path!="/ui-attest":return self.json(404,{"error":"not_found"})
        role=self.role_for_cookie()
        if role not in ("A","B"):return self.json(401,{"error":"ui_session_required"})
        try:doc=json.loads(body)
        except Exception:return self.json(400,{"error":"invalid_request"})
        points=doc.get("points",[]);revision=str(doc.get("revision","")).strip()
        origin=self.headers.get("Origin","")
        if doc.get("nonce")!=s.nonce or len(points)<3 or not revision or doc.get("scope_id")!=ROLE_SCOPES[s.case][role] or (origin and urlparse(origin).path not in ("",)):
            return self.json(422,{"error":"ui_pointer_or_nonce_invalid"})
        safe_points=[]
        for point in points[-64:]:
            if isinstance(point,list) and len(point)>=3 and all(isinstance(x,(int,float)) for x in point[:3]):safe_points.append([round(float(point[0]),1),round(float(point[1]),1),int(point[2])])
        if len(safe_points)<3:return self.json(422,{"error":"ui_pointer_invalid"})
        with s.lock:
            if s.revision and s.revision!=revision:return self.json(409,{"error":"revision_mismatch"})
            s.revision=revision;s.approvals[role]={"role":role,"scope_id":ROLE_SCOPES[s.case][role],"revision":revision,"ui_verified":True,"timestamp_unix_ms":time.time_ns()//1_000_000,"pointer_event_count":len(safe_points),"pointer_digest":hashlib.sha256(json.dumps(safe_points,separators=(",",":")).encode()).hexdigest()};s.save()
        return self.json(200,{"accepted":True,"role":role})
 return H

def main():
 p=argparse.ArgumentParser();p.add_argument('--case-id',choices=sorted(ENDPOINT),required=True);p.add_argument('--credentials',type=Path,required=True);p.add_argument('--private-dir',type=Path,required=True);p.add_argument('--evidence-dir',type=Path,required=True);p.add_argument('--ready-file',type=Path,required=True);p.add_argument('--port',type=int,required=True);a=p.parse_args()
 s=State(a);http=ThreadingHTTPServer(('0.0.0.0',a.port),make_handler(s));s.ready.parent.mkdir(parents=True,exist_ok=True);s.ready.write_text(json.dumps({'ready':True,'case_id':s.case,'private_paths_guest_visible':False,'port':a.port})+'\n',encoding='utf-8')
 try:http.serve_forever(poll_interval=.25)
 finally:s.save();http.server_close()
if __name__=='__main__':main()
