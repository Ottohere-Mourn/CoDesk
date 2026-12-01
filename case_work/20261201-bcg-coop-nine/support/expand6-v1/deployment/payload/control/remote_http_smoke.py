#!/usr/bin/env python3
"""Host-only HTTP/API smoke for all three authorities; launches no Guest/Actors."""
from __future__ import annotations
import argparse,json,os,secrets,signal,subprocess,sys,tempfile,time,urllib.error,urllib.request
from pathlib import Path

CASES=("BCG-COOP4","BCG-COOP5","BCG-COOP6","BCG-COOP7","BCG-COOP8","BCG-COOP9")

def request(url,method="GET",token=None,body=None):
    headers={}
    if token: headers["Authorization"]="Bearer "+token
    data=None
    if body is not None:
        data=json.dumps(body).encode("utf-8");headers["Content-Type"]="application/json"
    req=urllib.request.Request(url,data=data,headers=headers,method=method)
    try:
        with urllib.request.urlopen(req,timeout=8) as r:return r.status,json.loads(r.read().decode("utf-8")) if "json" in r.headers.get("Content-Type","") else r.read()
    except urllib.error.HTTPError as e:
        raw=e.read()
        try:value=json.loads(raw.decode("utf-8"))
        except Exception:value=raw
        return e.code,value

def main():
    p=argparse.ArgumentParser();p.add_argument("--authority-root",type=Path,required=True);p.add_argument("--python",required=True)
    a=p.parse_args();root=a.authority_root.resolve();sys.path.insert(0,str(root))
    from authority.protocol import GameAuthority
    from engines import hanabi,sky_team,last_door
    modules={"hanabi":hanabi,"sky_team":sky_team,"last_door":last_door}
    results=[]
    for case_id in CASES:
        case=root/"cases"/case_id;scenario=json.loads((case/"scenario.json").read_text(encoding="utf-8"))
        engine=scenario["engine"];port=scenario["port"];base=f"http://172.17.0.1:{port}"
        token_a=secrets.token_urlsafe(32);token_b=secrets.token_urlsafe(32)
        with tempfile.TemporaryDirectory(prefix="bcg-new3-http-smoke-",dir="/tmp") as td:
            d=Path(td);cred=d/"credentials.json";state=d/"state.json"
            cred.write_text(json.dumps({"token_a":token_a,"token_b":token_b}),encoding="utf-8");os.chmod(cred,0o600)
            command=[a.python,"-B",str(root/"engines"/engine/"server.py"),"--port",str(port),"--scenario",str(case/"scenario.json"),
                     "--state-file",str(state),"--credentials-file",str(cred),"--bind-host","172.17.0.1"]
            proc=subprocess.Popen(command,cwd=str(root/"engines"/engine),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
            try:
                deadline=time.monotonic()+15;health=None
                while time.monotonic()<deadline and proc.poll() is None:
                    try:health=request(base+"/api/health");break
                    except Exception:time.sleep(.2)
                if not health or health[0]!=200 or health[1].get("scenario_sha256")!=scenario["config_sha256"]:raise RuntimeError(case_id+" health failed")
                code,page=request(base+"/")
                if code!=200 or not isinstance(page,bytes) or b"<!doctype html" not in page.lower():raise RuntimeError(case_id+" HTML page failed")
                code,view=request(base+"/api/state",token=token_a)
                if code!=200 or view.get("actor")!="A":raise RuntimeError(case_id+" authenticated role view failed")
                if "events" in view or "chain_head" in view or "credentials" in view:raise RuntimeError(case_id+" leaked host authority internals")
                code,unauth=request(base+"/api/state")
                if code!=401 or "state" in unauth:raise RuntimeError(case_id+" missing-token gate failed")
                first={"request_id":"smoke-invalid-1","expected_revision":0,"action":{"type":"smoke_invalid"}}
                code,invalid=request(base+"/api/action","POST",token_a,first)
                if code!=422 or "state" in invalid:raise RuntimeError(case_id+" costed 422 contract failed")
                second={"request_id":"smoke-too-soon","expected_revision":1,"action":{"type":"smoke_invalid"}}
                code,limited=request(base+"/api/action","POST",token_a,second)
                if code!=429 or "state" in limited or not isinstance(limited.get("retry_after_sec"),(int,float)):raise RuntimeError(case_id+" 429 contract failed")
                stale={"request_id":"smoke-stale","expected_revision":0,"action":{"type":"smoke_invalid"}}
                code,conflict=request(base+"/api/action","POST",token_b,stale)
                if code!=409 or "state" in conflict:raise RuntimeError(case_id+" stale 409 contract failed")
                if not state.is_file():raise RuntimeError(case_id+" authority state missing")
                doc=json.loads(state.read_text(encoding="utf-8"));checker=GameAuthority(scenario,modules[engine],{"token_a":token_a,"token_b":token_b})
                checker.replay(doc)
                results.append({"case_id":case_id,"port":port,"health_http":200,"page_http":200,"state_http":200,
                    "unauth_http":401,"costed_422":True,"cooldown_429":True,"stale_409":True,
                    "error_responses_contain_full_state":False,"authoritative_hash_chain_replay":True,"actors_spawned":False,"guest_started":False})
            finally:
                proc.send_signal(signal.SIGINT)
                try:proc.wait(timeout=5)
                except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
    print(json.dumps({"schema":"bcg-new3-host-http-smoke/v1","result":"PASS","cases":results},indent=2))
if __name__=="__main__":main()
