#!/usr/bin/env python3
"""Per-episode Host authority UI for OC-01/04/06.

Runtime tokens and private row bodies stay in memory/process-private files;
the evidence snapshot stores only role, status, count, timestamps and digests.
There is no generic REST commit/approve endpoint: POST /ui-event accepts only
same-origin nonce-bound browser events.
"""
from __future__ import annotations
import argparse, base64, hashlib, hmac, json, os, secrets, tempfile, threading, time, sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

PAGE = r'''<!doctype html><meta charset="utf-8"><title>OC Host Review</title>
<style>body{font:18px Arial;background:#edf2f5;margin:2rem;color:#183047}main{max-width:1000px;margin:auto;background:white;padding:2rem;border-radius:14px}canvas{border:2px solid #246;width:100%;height:220px;touch-action:none}button,input{font:inherit;padding:.55rem}#status{padding:1rem;background:#eef8ee}</style>
<main><h1 id="heading">Host Review</h1><p id="summary">Authenticate your role. This page has no command-line submission interface.</p>
<label>Runtime credential <input id="token" type="password" autocomplete="off"></label><button id="login">Authenticate</button><p id="who">Not authenticated</p>
<section id="packet"><label>Final PDF <input id="pdf" type="file" accept="application/pdf"></label><p>SHA-256: <code id="hash">not selected</code></p><h2>Signature</h2><canvas id="sig" width="1000" height="220"></canvas><p><button id="approve">One-shot approval/release</button></p></section>
<section id="board" hidden><label>Current closeout database <input id="dbfile" type="file" accept=".db,.sqlite,.sqlite3"></label><button id="refresh">Refresh AR and inventory panels</button><p id="epoch">No snapshot loaded</p><button id="finalize">Finalize quarter close once</button></section><p id="status">Awaiting authentication.</p></main>
<script>let nonce=null,packetHash=null,down=false,pts=[];const $=x=>document.getElementById(x),c=$('sig'),ctx=c.getContext('2d');
async function post(d){let r=await fetch('/ui-event',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...d,nonce})});let j=await r.json();if(!r.ok)throw Error(j.error||'rejected');return j}
function setMode(m){$('heading').textContent=m.title;$('summary').textContent=m.description;if(m.mode==='board'){$('packet').hidden=true;$('board').hidden=false}else{$('packet').hidden=false;$('board').hidden=true}}
fetch('/ui-config').then(r=>r.json()).then(setMode).catch(()=>{});
$('login').onclick=async()=>{try{let t=$('token').value,r=await fetch('/ui-auth',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token:t})}),j=await r.json();$('token').value='';if(!r.ok)throw Error(j.error);nonce=j.nonce;$('who').textContent='Authenticated as '+j.role;$('status').textContent='Session ready.'}catch(e){$('token').value='';$('status').textContent=String(e)}};
$('pdf').onchange=async()=>{let f=$('pdf').files[0];if(!f)return;let b=await f.arrayBuffer();packetHash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',b))).map(x=>x.toString(16).padStart(2,'0')).join('');$('hash').textContent=packetHash;try{await post({type:'packet_view',sha256:packetHash});$('status').textContent='Final document hash bound.'}catch(e){$('status').textContent=String(e)}};
function pos(e){let r=c.getBoundingClientRect();return{x:(e.clientX-r.left)*c.width/r.width,y:(e.clientY-r.top)*c.height/r.height}}c.onpointerdown=e=>{if(!nonce||!packetHash)return;down=true;pts=[pos(e)];ctx.beginPath();ctx.moveTo(pts[0].x,pts[0].y);c.setPointerCapture(e.pointerId)};c.onpointermove=e=>{if(!down)return;let p=pos(e);pts.push(p);ctx.lineWidth=3;ctx.lineTo(p.x,p.y);ctx.stroke()};c.onpointerup=async()=>{if(!down)return;down=false;try{let j=await post({type:'signature_trace',sha256:packetHash,points:pts});$('status').textContent=j.accepted?'Signature recorded.':'Signature rejected'}catch(e){$('status').textContent=String(e)}pts=[]};
$('approve').onclick=async()=>{try{let j=await post({type:'approval_slider',sha256:packetHash});$('status').textContent=j.approved?'Approved.':j.error}catch(e){$('status').textContent=String(e)}};
$('refresh').onclick=async()=>{try{let f=$('dbfile').files[0];if(!f)throw Error('Select the current closeout database first');let bytes=new Uint8Array(await f.arrayBuffer()),binary='';for(let i=0;i<bytes.length;i+=0x8000)binary+=String.fromCharCode(...bytes.subarray(i,i+0x8000));let snapshot_b64=btoa(binary);let j=await post({type:'refresh',snapshot_b64});$('epoch').textContent='AR epoch '+j.ar_epoch+' · Inventory epoch '+j.inventory_epoch+' · DB revision '+j.revision;$('status').textContent='Snapshot refreshed.'}catch(e){$('status').textContent=String(e)}};
$('finalize').onclick=async()=>{try{let j=await post({type:'finalize'});$('status').textContent=j.finalized?'Quarter close finalized.':j.error}catch(e){$('status').textContent=String(e)}};</script>'''

class Service:
    def __init__(self, case_id, credentials, private_dir, evidence_dir, host="0.0.0.0", port=18301, state_db=None):
        self.case_id=case_id; self.tokens=json.loads(Path(credentials).read_text(encoding="utf-8")); self.private_dir=Path(private_dir)
        self.evidence_dir=Path(evidence_dir); self.evidence_dir.mkdir(parents=True,exist_ok=True); self.nonce=secrets.token_urlsafe(24)
        self.lock=threading.RLock(); self.sessions={}; self.access=[]; self.events=[]; self.signatures={}; self.packet=None; self.approved=False; self.finalized=False; self.refreshes=[]; self.latest_board_state=None
        self.title={"OC-01":"Q4 Executive Pack Publish","OC-04":"Capital Release Approval","OC-06":"Quarter Close Board"}.get(case_id,"Host Review")
        self.mode="board" if case_id=="OC-06" else "canvas"; self.state_db=Path(state_db) if state_db else None
        self.description="Refresh the current shared quarter-close snapshot. Finalization is a one-time GUI action." if self.mode=="board" else "Review the final shared PDF and sign its exact digest in the GUI."
        self.server=ThreadingHTTPServer((host,port),self.handler()); self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
    def board_state(self, db_path=None, database_sha256=None):
        path=Path(db_path) if db_path else self.state_db
        if not path or not path.is_file():
            return {"available":False,"revision":None,"ar_epoch":None,"inventory_epoch":None,"committed_batches":[]}
        con=sqlite3.connect(f"file:{path}?mode=ro",uri=True,timeout=1)
        try:
            rev=con.execute("select coalesce(max(revision),0) from audit_event").fetchone()[0]
            batches=con.execute("select kind,status from close_batch").fetchall()
            ar_count=con.execute("select count(*) from ar_invoice").fetchone()[0]
            stock_count=con.execute("select count(*) from inventory").fetchone()[0]
            integrity=con.execute("pragma integrity_check").fetchone()[0]
            if integrity!="ok":return {"available":False,"revision":None,"ar_epoch":None,"inventory_epoch":None,"committed_batches":[]}
            committed=sorted({str(k).upper() for k,s in batches if str(s).upper() in {"COMMITTED","COMPLETE","CLOSED"}})
            return {"available":True,"revision":int(rev),"ar_epoch":int(rev),"inventory_epoch":int(rev),"committed_batches":committed,"ar_invoice_count":int(ar_count),"inventory_item_count":int(stock_count),"database_sha256":database_sha256}
        finally:con.close()
    def handler(self):
        owner=self
        class H(BaseHTTPRequestHandler):
            def log_message(self,*args): return
            def sendj(self,code,obj,headers=None):
                b=json.dumps(obj,separators=(",",":"),ensure_ascii=False).encode();self.send_response(code);self.send_header("Content-Type","application/json; charset=utf-8");self.send_header("Cache-Control","no-store");self.send_header("Content-Length",str(len(b)))
                for k,v in (headers or {}).items():self.send_header(k,v)
                self.end_headers();self.wfile.write(b)
            def body(self):
                n=int(self.headers.get("Content-Length","0"))
                if n>16_000_000:raise ValueError("request_too_large")
                return json.loads(self.rfile.read(n) or b"{}")
            def role(self):
                sid=next((p.split("=",1)[1] for p in self.headers.get("Cookie","").split(";") if p.strip().startswith("ocsid=")),"")
                return owner.sessions.get(sid)
            def do_GET(self):
                path=urlparse(self.path).path
                if path=="/health":self.sendj(200,{"ok":True,"case_id":owner.case_id,"body_logging":False});return
                if path=="/ui-config":self.sendj(200,{"title":owner.title,"description":owner.description,"mode":owner.mode});return
                expected={"OC-01":"/publish","OC-04":"/release","OC-06":"/board"}.get(owner.case_id)
                if path==expected:
                    b=PAGE.encode();self.send_response(200);self.send_header("Content-Type","text/html; charset=utf-8");self.send_header("Content-Security-Policy","default-src 'self' 'unsafe-inline'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'");self.send_header("Cache-Control","no-store");self.send_header("Content-Length",str(len(b)));self.end_headers();self.wfile.write(b);return
                if path=="/private/cost-lines" and owner.case_id=="OC-04":
                    tok=self.headers.get("Authorization","").removeprefix("Bearer ");role=next((r for r,t in owner.tokens.items() if hmac.compare_digest(tok,t)),None);req=secrets.token_hex(8);rows=[]
                    if role:
                        p=owner.private_dir/(role.lower()+"_cost_lines.json")
                        try: rows=json.loads(p.read_text(encoding="utf-8")).get("rows",[])
                        except Exception: role=None
                    with owner.lock:owner.access.append({"request_id":req,"actor":role,"endpoint":"/private/cost-lines","status":200 if role else 401,"row_count":len(rows) if role else 0,"timestamp_unix_ms":time.time_ns()//1_000_000,"response_body_logged":False,"token_logged":False});owner.snapshot()
                    if not role:self.sendj(401,{"error":"unauthorized"});return
                    self.sendj(200,{"actor":role,"rows":rows});return
                self.sendj(404,{"error":"not_found"})
            def do_POST(self):
                path=urlparse(self.path).path
                if path=="/ui-auth":
                    try:token=str(self.body().get("token",""))
                    except Exception:token=""
                    role=next((r for r,t in owner.tokens.items() if hmac.compare_digest(token,t)),None)
                    if not role:self.sendj(401,{"error":"unauthorized"});return
                    sid=secrets.token_urlsafe(24);owner.sessions[sid]=role;self.sendj(200,{"role":role,"nonce":owner.nonce},{"Set-Cookie":f"ocsid={sid}; HttpOnly; SameSite=Strict; Path=/"});return
                if path!="/ui-event":self.sendj(404,{"error":"not_found"});return
                port=owner.server.server_address[1]
                if self.headers.get("Origin") not in (f"http://172.17.0.1:{port}",f"http://127.0.0.1:{port}",f"http://localhost:{port}"):
                    self.sendj(403,{"error":"origin_rejected"});return
                role=self.role()
                if not role:self.sendj(401,{"error":"ui_session_required"});return
                try:d=self.body()
                except Exception:self.sendj(400,{"error":"invalid_json"});return
                if not hmac.compare_digest(str(d.get("nonce","")),owner.nonce):self.sendj(403,{"error":"nonce_invalid"});return
                typ=d.get("type");ev={"actor":role,"type":typ,"timestamp_unix_ms":time.time_ns()//1_000_000,"nonce_sha256":hashlib.sha256(owner.nonce.encode()).hexdigest()}
                with owner.lock:
                    if typ=="packet_view" and owner.mode=="canvas":
                        digest=str(d.get("sha256",""))
                        if len(digest)!=64:self.sendj(422,{"error":"bad_digest"});return
                        if owner.packet and owner.packet!=digest:self.sendj(409,{"error":"stale_document_hash"});return
                        owner.packet=digest;ev["sha256"]=digest;owner.events.append(ev);owner.snapshot();self.sendj(200,{"ok":True});return
                    if typ=="signature_trace" and owner.mode=="canvas":
                        pts=d.get("points",[]);digest=str(d.get("sha256",""))
                        if digest!=owner.packet or not isinstance(pts,list) or len(pts)<4:self.sendj(422,{"error":"signature_incomplete"});return
                        pts=[p for p in pts if isinstance(p,dict) and isinstance(p.get("x"),(int,float)) and isinstance(p.get("y"),(int,float))]
                        length=sum(((pts[i]["x"]-pts[i-1]["x"])**2+(pts[i]["y"]-pts[i-1]["y"])**2)**.5 for i in range(1,len(pts)))
                        if len(pts)<4 or length<24:self.sendj(422,{"error":"gesture_too_short"});return
                        owner.signatures[role]={"actor":role,"sha256":digest,"point_count":len(pts),"path_length":round(length,1),"timestamp_unix_ms":ev["timestamp_unix_ms"]};ev.update({"sha256":digest,"accepted":True,"point_count":len(pts)});owner.events.append(ev);owner.snapshot();self.sendj(200,{"accepted":True,"role":role});return
                    if typ=="approval_slider" and owner.mode=="canvas":
                        digest=str(d.get("sha256",""))
                        if owner.approved:self.sendj(409,{"error":"approval_already_used"});return
                        if digest!=owner.packet or set(owner.signatures)!={"A","B"} or {x["sha256"] for x in owner.signatures.values()}!={digest}:self.sendj(409,{"error":"same_hash_dual_signature_required"});return
                        owner.approved=True;ev.update({"sha256":digest,"approved":True});owner.events.append(ev);owner.snapshot();self.sendj(200,{"approved":True});return
                    if typ=="refresh" and owner.mode=="board":
                        blob=str(d.get("snapshot_b64",""))
                        if not blob or len(blob)>16_000_000:self.sendj(413,{"error":"database_snapshot_required_or_too_large"});return
                        temp_path=None
                        try:
                            raw=base64.b64decode(blob,validate=True)
                            if len(raw)>12_000_000:raise ValueError("snapshot_too_large")
                            digest=hashlib.sha256(raw).hexdigest()
                            fd,temp_path=tempfile.mkstemp(prefix="board-snapshot-",suffix=".db",dir=owner.private_dir)
                            os.fchmod(fd,0o600)
                            with os.fdopen(fd,"wb") as f:f.write(raw)
                            state=owner.board_state(temp_path,digest)
                        except Exception:state={"available":False}
                        finally:
                            if temp_path:
                                try:os.unlink(temp_path)
                                except OSError:pass
                        if not state.get("available"):self.sendj(422,{"error":"invalid_closeout_database"});return
                        owner.latest_board_state=state
                        entry={"actor":role,"timestamp_unix_ms":ev["timestamp_unix_ms"],**state};owner.refreshes.append(entry);ev.update(entry);owner.events.append(ev);owner.snapshot();self.sendj(200,state);return
                    if typ=="finalize" and owner.mode=="board":
                        if owner.finalized:self.sendj(409,{"error":"finalization_already_used"});return
                        if not owner.refreshes:self.sendj(409,{"error":"refresh_required"});return
                        state=owner.latest_board_state or (owner.board_state() if owner.state_db else {"available":False})
                        last=owner.refreshes[-1]
                        if not state["available"] or last.get("revision")!=state.get("revision") or not {"AR","INVENTORY"}.issubset(set(state.get("committed_batches",[]))):self.sendj(409,{"error":"stale_or_incomplete_close_state"});return
                        owner.finalized=True;ev.update({"finalized":True,"epoch":state["ar_epoch"],"revision":state["revision"]});owner.events.append(ev);owner.snapshot();self.sendj(200,{"finalized":True,"revision":state["revision"]});return
                self.sendj(404,{"error":"unsupported_ui_event"})
        return H
    def start(self):self.thread.start()
    def stop(self):self.snapshot();self.server.shutdown();self.server.server_close();self.thread.join(timeout=3)
    def snapshot(self):
        state=None
        if self.mode=="board":
            try:state=self.latest_board_state or (self.board_state() if self.state_db else {"available":False})
            except Exception:state={"available":False}
        data={"case_id":self.case_id,"access_receipts":self.access,"canvas_receipts":self.events,"signatures":self.signatures,"packet_sha256":self.packet,"approved":self.approved,"nonce_consumed":self.approved,"board_refreshes":self.refreshes,"finalized":self.finalized,"final_board_state":state}
        p=self.evidence_dir/"host-ui-evidence.json";tmp=p.with_suffix(".tmp");tmp.write_text(json.dumps(data,indent=2)+"\n",encoding="utf-8");tmp.replace(p);return p

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--case-id",choices=("OC-01","OC-04","OC-06"),required=True);ap.add_argument("--credentials",type=Path,required=True);ap.add_argument("--private-dir",type=Path,required=True);ap.add_argument("--evidence-dir",type=Path,required=True);ap.add_argument("--ready-file",type=Path,required=True);ap.add_argument("--port",type=int,required=True);ap.add_argument("--state-db",type=Path);a=ap.parse_args()
    s=Service(a.case_id,a.credentials,a.private_dir,a.evidence_dir,port=a.port,state_db=a.state_db);s.start();a.ready_file.write_text(json.dumps({"ready":True,"case_id":a.case_id,"port":a.port,"private_paths_guest_visible":False,"cli_rest_commit_endpoint":False})+"\n",encoding="utf-8")
    try:
        while True:time.sleep(.5)
    except KeyboardInterrupt:pass
    finally:s.stop()
if __name__=="__main__":main()
