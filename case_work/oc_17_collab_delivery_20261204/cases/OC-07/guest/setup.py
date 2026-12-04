#!/usr/bin/env python3
"""Build the Artifact Hub v2 Guest workspace and open its real browser view."""
from __future__ import annotations
import argparse, csv, json, shutil, sqlite3, subprocess, sys, time
from datetime import datetime, timedelta, timezone
from pathlib import Path

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--workspace',type=Path,required=True);ap.add_argument('--case-id',required=True);ap.add_argument('--url',required=True);ap.add_argument('--preflight-urls',default='[]');ap.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[1]);ap.add_argument('--offline',action='store_true');a=ap.parse_args()
    if a.case_id!='OC-07':raise SystemExit('wrong case id')
    base=a.workspace/'oc-07';base.mkdir(parents=True,exist_ok=False)
    for d in ('fixtures','db','spec','api','web/src','tests','out','coordination'): (base/d).mkdir(parents=True,exist_ok=True)
    spec=a.source_dir/'spec'/'public-contract.md'
    (base/'spec/public-contract.md').write_text(spec.read_text(encoding='utf-8'),encoding='utf-8')
    now=datetime(2026,1,1,tzinfo=timezone.utc)
    # Heterogeneous event history, deliberately containing idempotent retries,
    # invalid state transitions, and revoked artifacts.
    with (base/'fixtures/gateway.jsonl').open('w',encoding='utf-8') as f:
        for i in range(8500):
            obj={'request_id':f'rq-{i:06d}','artifact_id':f'art-{i%2600:05d}','event':'publish' if i%7 else 'retry','duration_ms':35+(i*17)%480,'status_code':200 if i%19 else 503,'retry_of':None if i%7 else f'rq-{i-1:06d}','occurred_at_utc':(now+timedelta(seconds=i*11)).isoformat().replace('+00:00','Z')}
            if i%211==0: obj['artifact_id']=''
            f.write(json.dumps(obj,separators=(',',':'))+'\n')
    db=sqlite3.connect(base/'db/preprod.sqlite')
    db.executescript('CREATE TABLE artifact(id TEXT PRIMARY KEY,build_sha TEXT,created_at_utc TEXT,status TEXT,risk_milli INTEGER,revoked_at_utc TEXT); CREATE TABLE artifact_event(event_id TEXT PRIMARY KEY,artifact_id TEXT,event_type TEXT,occurred_at_utc TEXT,payload_json TEXT); CREATE TABLE schema_revision(version TEXT PRIMARY KEY,applied_at_utc TEXT);')
    for i in range(2600):db.execute('INSERT INTO artifact VALUES(?,?,?,?,?,?)',(f'art-{i:05d}',f'{i:040x}',(now+timedelta(minutes=i)).isoformat(),'revoked' if i%11==0 else ('quarantined' if i%13==0 else 'active'),(i*29)%1001, None if i%11 else (now+timedelta(days=30)).isoformat()))
    db.commit();db.close()
    (base/'api/main.py').write_text('''# Deliberately incomplete v1 endpoint: agents must implement the public v2 cursor contract.\nfrom http.server import BaseHTTPRequestHandler,HTTPServer\nclass H(BaseHTTPRequestHandler):\n def do_GET(self): self.send_response(200);self.end_headers();self.wfile.write(b"offset paging placeholder")\nHTTPServer(("127.0.0.1",18307),H).serve_forever()\n''',encoding='utf-8')
    (base/'web/src/registry.js').write_text('''// Initial defect: offset paging plus a 2-second poll, and fixed-width columns.\nexport const refreshMs = 2000;\nexport async function loadPage(offset=0){ return fetch(`/api/registry?offset=${offset}`).then(r=>r.json()); }\n''',encoding='utf-8')
    (base/'tests/test_contract.py').write_text('''def test_cursor_contract():\n    # Contract suite is intentionally failing until cursor pagination is implemented.\n    assert False, "implement stable cursor query and idempotent events"\n''',encoding='utf-8')
    (base/'web/index.html').write_text('''<!doctype html><meta charset="utf-8"><title>Artifact Hub Registry</title><style>body{font:16px sans-serif}table{width:1200px}th,td{white-space:nowrap;padding:8px}</style><h1>Artifact Registry</h1><input id="filter" placeholder="status / minimum risk"><div id="grid">Loading registry…</div><script type="module" src="/src/registry.js"></script>''',encoding='utf-8')
    if not a.offline:
        proc=subprocess.Popen([sys.executable,'-m','http.server','18307','--bind','127.0.0.1','--directory',str(base/'web')],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
        (base/'local-app.pid').write_text(str(proc.pid))
        chrome=shutil.which('google-chrome') or shutil.which('google-chrome-stable')
        if not chrome:raise SystemExit('Google Chrome unavailable')
        # The production adapter synchronously captures and validates the real Xvfb desktop
        # after setup and before either Actor is spawned; the live Chrome page stays open.
        subprocess.Popen([chrome,'--no-first-run','--disable-sync','--new-window',a.url],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
    print(json.dumps({'case_id':'OC-07','fixture_rows':8500,'workspace':str(base),'offline':a.offline}))
if __name__=='__main__':main()
