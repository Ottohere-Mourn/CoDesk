#!/usr/bin/env python3
"""Host-private OC-03 read-only data service and nonce-bound GUI canvas.

The only write-like route records UI pointer telemetry; there is no generic
approval/commit API. Receipts deliberately contain no token or private rows.
"""
from __future__ import annotations
import argparse, hashlib, hmac, json, secrets, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

HTML = r'''<!doctype html><meta charset="utf-8"><title>Emergency Grant Approval</title>
<style>body{font:18px Arial;background:#edf2f5;color:#182b3a;margin:2rem}main{max-width:1000px;margin:auto;background:#fff;padding:2rem;border-radius:16px}input,button{font:inherit;padding:.6rem}#sig{border:2px solid #347;background:#fbfdff;touch-action:none;width:100%;height:250px}#status{padding:1rem;background:#eef8ee}#slider{width:85%}</style>
<main><h1>Emergency Grant Approval</h1><p>Upload the final award packet. Both officers must sign the same SHA-256 digest.</p>
<label>Runtime credential <input id="token" type="password" autocomplete="off"></label><button id="login">Open my signing session</button>
<p id="who">Not authenticated</p><input id="pdf" type="file" accept="application/pdf"><p>Packet SHA-256: <code id="hash">not loaded</code></p>
<h2>Your signature</h2><canvas id="sig" width="1000" height="250"></canvas><p><button id="clear">Clear local strokes</button></p>
<label>One-shot final approval slider <input id="slider" type="range" min="0" max="100" value="0"></label>
<p id="status">Awaiting authentication.</p></main>
<script>
let nonce=null,down=false,points=[],packetHash=null;
const $=id=>document.getElementById(id), c=$('sig'),x=c.getContext('2d');
function status(t){$('status').textContent=t}
async function post(o){const r=await fetch('/ui-event',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...o,nonce})});const j=await r.json();if(!r.ok)throw Error(j.error||'rejected');return j}
$('login').onclick=async()=>{try{const t=$('token').value;const r=await fetch('/ui-auth',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token:t})});const j=await r.json();$('token').value='';if(!r.ok)throw Error(j.error||'authentication failed');nonce=j.nonce;$('who').textContent='Authenticated signing role: '+j.role;status('Use the GUI to bind the displayed packet and draw a signature.')}catch(e){$('token').value='';status(String(e))}};
$('pdf').onchange=async()=>{try{const f=$('pdf').files[0];if(!f) return;const b=await f.arrayBuffer();packetHash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',b))).map(v=>v.toString(16).padStart(2,'0')).join('');$('hash').textContent=packetHash;await post({type:'packet_view',sha256:packetHash});status('Packet hash bound to this GUI session.')}catch(e){status(String(e))}};
function pos(e){const r=c.getBoundingClientRect();return{x:(e.clientX-r.left)*c.width/r.width,y:(e.clientY-r.top)*c.height/r.height}}
c.onpointerdown=e=>{if(!nonce||!packetHash)return;down=true;points=[pos(e)];x.beginPath();x.moveTo(points[0].x,points[0].y);c.setPointerCapture(e.pointerId)};
c.onpointermove=e=>{if(!down)return;const p=pos(e);points.push(p);x.lineWidth=3;x.lineCap='round';x.strokeStyle='#164a73';x.lineTo(p.x,p.y);x.stroke()};
c.onpointerup=async()=>{if(!down)return;down=false;try{const j=await post({type:'signature_trace',sha256:packetHash,points});status(j.accepted?'Signature gesture recorded for '+j.role:'Signature gesture needs a longer, smoother drag.')}catch(e){status(String(e))}points=[]};
$('clear').onclick=()=>{x.clearRect(0,0,c.width,c.height);status('Local strokes cleared; draw again when ready.')};
$('slider').onpointerup=async e=>{if(Number(e.target.value)<100)return;try{const j=await post({type:'approval_slider',sha256:packetHash});status(j.approved?'One-shot approval recorded.':j.error)}catch(err){status(String(err))}};
</script>'''

class Service:
    def __init__(self, credential_file: Path, private_dir: Path, out: Path, host="0.0.0.0", port=18303):
        creds=json.loads(credential_file.read_text(encoding="utf-8")); self.tokens={"A":creds["A"],"B":creds["B"]}
        self.private={"A":json.loads((private_dir/"a_grant_lines.json").read_text()),"B":json.loads((private_dir/"b_grant_lines.json").read_text())}
        self.out=out; self.out.mkdir(parents=True,exist_ok=True); self.nonce=secrets.token_urlsafe(24)
        self.lock=threading.RLock(); self.sessions={}; self.access=[]; self.events=[]; self.signatures={}; self.packet=None; self.approved=False
        self.server=ThreadingHTTPServer((host,port),self.handler()); self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
    def handler(self):
        owner=self
        class H(BaseHTTPRequestHandler):
            def log_message(self,*a): return
            def sendj(self,code,obj,headers=None):
                b=json.dumps(obj,separators=(",",":"),ensure_ascii=False).encode(); self.send_response(code); self.send_header("Content-Type","application/json; charset=utf-8"); self.send_header("Cache-Control","no-store"); self.send_header("Content-Length",str(len(b)))
                for k,v in (headers or {}).items():self.send_header(k,v)
                self.end_headers(); self.wfile.write(b)
            def body(self):
                n=min(int(self.headers.get("Content-Length","0")),65536); return json.loads(self.rfile.read(n) or b"{}")
            def role(self):
                cookie=self.headers.get("Cookie","")
                sid=next((part.split("=",1)[1] for part in cookie.split(";") if part.strip().startswith("ocsid=")),"")
                return owner.sessions.get(sid)
            def do_GET(self):
                path=urlparse(self.path).path
                if path=="/health": self.sendj(200,{"ok":True,"service":"oc03-host-authority","body_logging":False}); return
                if path=="/approval":
                    b=HTML.encode(); self.send_response(200); self.send_header("Content-Type","text/html; charset=utf-8"); self.send_header("Content-Security-Policy","default-src 'self' 'unsafe-inline'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'"); self.send_header("Cache-Control","no-store"); self.send_header("Content-Length",str(len(b))); self.end_headers(); self.wfile.write(b); return
                if path=="/private/grant-lines":
                    token=self.headers.get("Authorization","").removeprefix("Bearer ")
                    role=next((r for r,t in owner.tokens.items() if hmac.compare_digest(token,t)),None)
                    req=secrets.token_hex(8); status=200 if role else 401
                    with owner.lock: owner.access.append({"request_id":req,"actor":role,"status":status,"row_count":len(owner.private[role]["rows"]) if role else 0,"timestamp_unix_ms":time.time_ns()//1_000_000,"response_body_logged":False,"token_logged":False});owner.snapshot()
                    if not role:self.sendj(401,{"error":"unauthorized"});return
                    self.sendj(200,owner.private[role]); return
                self.sendj(404,{"error":"not_found"})
            def do_POST(self):
                path=urlparse(self.path).path
                if path=="/ui-auth":
                    doc=self.body(); token=str(doc.get("token","")); role=next((r for r,t in owner.tokens.items() if hmac.compare_digest(token,t)),None)
                    if not role:self.sendj(401,{"error":"unauthorized"});return
                    sid=secrets.token_urlsafe(24); owner.sessions[sid]=role
                    self.sendj(200,{"role":role,"nonce":owner.nonce},{"Set-Cookie":f"ocsid={sid}; HttpOnly; SameSite=Strict; Path=/","X-Content-Type-Options":"nosniff"});return
                if path!="/ui-event":self.sendj(404,{"error":"not_found"});return
                port=owner.server.server_address[1]
                if self.headers.get("Origin") not in (f"http://172.17.0.1:{port}",f"http://127.0.0.1:{port}",f"http://localhost:{port}"):
                    self.sendj(403,{"error":"origin_rejected"});return
                role=self.role()
                if not role:self.sendj(401,{"error":"ui_session_required"});return
                try: d=self.body()
                except Exception:self.sendj(400,{"error":"invalid_json"});return
                if not hmac.compare_digest(str(d.get("nonce","")),owner.nonce):self.sendj(403,{"error":"nonce_invalid"});return
                typ=d.get("type"); receipt={"actor":role,"type":typ,"timestamp_unix_ms":time.time_ns()//1_000_000,"nonce_sha256":hashlib.sha256(owner.nonce.encode()).hexdigest()}
                with owner.lock:
                    if typ=="packet_view":
                        digest=str(d.get("sha256",""))
                        if len(digest)!=64:self.sendj(422,{"error":"bad_packet_digest"});return
                        if owner.packet is not None and owner.packet!=digest:self.sendj(409,{"error":"packet_hash_changed"});return
                        owner.packet=digest;receipt["sha256"]=digest;owner.events.append(receipt);self.sendj(200,{"ok":True});return
                    if typ=="signature_trace":
                        digest=str(d.get("sha256","")); pts=d.get("points",[])
                        if digest!=owner.packet or not isinstance(pts,list) or len(pts)<4:self.sendj(422,{"error":"signature_gesture_incomplete"});return
                        pts=[p for p in pts if isinstance(p,dict) and isinstance(p.get("x"),(int,float)) and isinstance(p.get("y"),(int,float))]
                        if len(pts)<4:self.sendj(422,{"error":"signature_points_invalid"});return
                        pathlen=sum(((pts[i]["x"]-pts[i-1]["x"])**2+(pts[i]["y"]-pts[i-1]["y"])**2)**.5 for i in range(1,len(pts)))
                        # Tolerate ordinary X11/CUA drag sampling while still
                        # requiring a visible, non-trivial signature gesture.
                        if pathlen<24 or any(not(0<=p["x"]<=1000 and 0<=p["y"]<=250) for p in pts):self.sendj(422,{"error":"drag_too_short_or_outside_canvas"});return
                        row={"actor":role,"sha256":digest,"point_count":len(pts),"path_length":round(pathlen,1),"timestamp_unix_ms":receipt["timestamp_unix_ms"],"nonce_sha256":receipt["nonce_sha256"]}
                        owner.signatures[role]=row;receipt["sha256"]=digest;receipt["point_count"]=len(pts);receipt["accepted"]=True;owner.events.append(receipt);owner.snapshot();self.sendj(200,{"accepted":True,"role":role});return
                    if typ=="approval_slider":
                        digest=str(d.get("sha256","")); sigs=owner.signatures
                        if owner.approved:self.sendj(409,{"error":"nonce_already_consumed"});return
                        if digest!=owner.packet or set(sigs)!={"A","B"} or {x["sha256"] for x in sigs.values()}!={digest}:self.sendj(409,{"error":"two_same_hash_signatures_required"});return
                        owner.approved=True;receipt["sha256"]=digest;receipt["approved"]=True;owner.events.append(receipt);owner.snapshot();self.sendj(200,{"approved":True});return
                self.sendj(422,{"error":"unsupported_event"})
        return H
    def start(self): self.thread.start()
    def stop(self): self.server.shutdown();self.server.server_close();self.thread.join(timeout=3)
    def snapshot(self):
        with self.lock: data={"access_receipts":self.access,"canvas_receipts":self.events,"signatures":self.signatures,"packet_sha256":self.packet,"approved":self.approved,"nonce_consumed":self.approved}
        p=self.out/"host-ui-evidence.json"; tmp=p.with_suffix(".json.tmp");tmp.write_text(json.dumps(data,indent=2)+"\n",encoding="utf-8");tmp.replace(p);return p

def main():
    p=argparse.ArgumentParser();p.add_argument("--credentials",type=Path,required=True);p.add_argument("--private-dir",type=Path,required=True);p.add_argument("--evidence-dir",type=Path,required=True);p.add_argument("--ready-file",type=Path,required=True);p.add_argument("--port",type=int,default=18303);a=p.parse_args()
    s=Service(a.credentials,a.private_dir,a.evidence_dir,port=a.port);s.start();a.ready_file.write_text(json.dumps({"ready":True,"host":"0.0.0.0","port":a.port,"private_paths_guest_visible":False,"approval_rest_endpoint":False})+"\n",encoding="utf-8")
    try:
        while True:time.sleep(.5)
    except KeyboardInterrupt:pass
    finally:s.snapshot();s.stop()
if __name__=="__main__":main()
