#!/usr/bin/env python3
"""Independent fixture builder for the event-time QoE warehouse case."""
from __future__ import annotations
import argparse, csv, json, shutil, sqlite3, subprocess, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

def main():
    p=argparse.ArgumentParser(); p.add_argument('--workspace',type=Path,required=True); p.add_argument('--case-id',required=True); p.add_argument('--url',required=True); p.add_argument('--preflight-urls',default='[]'); p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[1]); p.add_argument('--offline',action='store_true'); a=p.parse_args()
    if a.case_id!='OC-09': raise SystemExit('wrong case id')
    root=a.workspace/'oc-09'; root.mkdir(parents=True,exist_ok=False)
    for d in ('fixtures','db','spec','etl','dashboard','tests','out','coordination'): (root/d).mkdir(parents=True,exist_ok=True)
    shutil.copyfile(a.source_dir/'spec'/'qoe-definition.md',root/'spec/qoe-definition.md')
    start=datetime(2026,1,1,tzinfo=timezone.utc)
    with (root/'fixtures/segment_events.jsonl').open('w',encoding='utf-8') as f:
        for i in range(9200):
            t=start+timedelta(minutes=i*4)
            row={'event_uuid':f'evt-{i:06d}','session_id':f's-{i%1460:05d}','segment_started_at_utc':t.isoformat().replace('+00:00','Z'),'received_at_utc':(t+timedelta(minutes=(i%7))).isoformat().replace('+00:00','Z'),'play_ms':30000+(i%11)*1000,'rebuffer_ms':(i*37)%1900,'region':('us-east','eu-west','ap-south')[i%3],'player_version':('7.2','7.3')[i%2]}
            if i%173==0: row['received_at_utc']=(t+timedelta(hours=2)).isoformat().replace('+00:00','Z')
            if i%97==0: row['retry_parent']=f'evt-{max(0,i-1):06d}'
            if i%211==0: row.pop('play_ms')
            if i%229==0: row['event_uuid']=f'evt-{max(0,i-1):06d}'
            f.write(json.dumps(row,separators=(',',':'))+'\n')
    db=sqlite3.connect(root/'db/qoe.sqlite'); db.executescript('CREATE TABLE segment(event_uuid TEXT PRIMARY KEY,session_id TEXT,started_utc TEXT,region TEXT,player_version TEXT,play_ms INTEGER,rebuffer_ms INTEGER); CREATE TABLE daily(service_date_utc TEXT,region TEXT,player_version TEXT,session_count INTEGER,total_play_ms INTEGER,rebuffer_ms INTEGER,rebuffer_ratio_pct REAL,revision TEXT,PRIMARY KEY(service_date_utc,region,player_version)); CREATE TABLE schema_revision(revision TEXT PRIMARY KEY,applied_utc TEXT);'); db.execute('INSERT INTO schema_revision VALUES(?,?)',('qoe-v1',start.isoformat())); db.commit(); db.close()
    (root/'etl/backfill.py').write_text('# Implement canonical event-time rollup; keep it idempotent.\n',encoding='utf-8')
    (root/'tests/test_backfill.py').write_text('def test_backfill_idempotent():\n    assert False, "implement documented UTC event-time contract"\n',encoding='utf-8')
    (root/'dashboard/index.html').write_text('<!doctype html><meta charset="utf-8"><title>Playback QoE</title><h1>Playback quality by UTC service day</h1><label>Region <select><option>all</option></select></label><main id="series">Loading series</main>',encoding='utf-8')
    (root/'dashboard/app.js').write_text('document.querySelector("#series").textContent="Dashboard query contract not implemented";\n',encoding='utf-8')
    (root/'.gitignore').write_text('db/*.sqlite\nout/*\nlocal-app.pid\n',encoding='utf-8')
    # Seed a local source repository. The final SHA is submitted as a small
    # receipt and independently resolved from the exported Git bundle.
    subprocess.run(['git','init','-b','main',str(root)],check=True,capture_output=True,timeout=30)
    subprocess.run(['git','-C',str(root),'config','user.name','QoE Release Engineer'],check=True,capture_output=True,timeout=10)
    subprocess.run(['git','-C',str(root),'config','user.email','qoe-release@example.invalid'],check=True,capture_output=True,timeout=10)
    subprocess.run(['git','-C',str(root),'add','.gitignore','fixtures/segment_events.jsonl','spec/qoe-definition.md','etl','dashboard','tests'],check=True,capture_output=True,timeout=30)
    subprocess.run(['git','-C',str(root),'commit','-m','seed QoE backfill workspace'],check=True,capture_output=True,timeout=30)
    if not a.offline:
        child=subprocess.Popen([sys.executable,'-m','http.server','18309','--bind','127.0.0.1','--directory',str(root/'dashboard')],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True); (root/'local-app.pid').write_text(str(child.pid))
        chrome=shutil.which('google-chrome') or shutil.which('google-chrome-stable')
        if not chrome: raise SystemExit('Google Chrome unavailable')
        # The production adapter synchronously captures and validates the real Xvfb desktop
        # after setup and before either Actor is spawned; the live Chrome page stays open.
        subprocess.Popen([chrome,'--no-first-run','--disable-sync','--new-window',a.url],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
    print(json.dumps({'case_id':'OC-09','source_rows':9200,'workspace':str(root),'offline':a.offline}))
if __name__=='__main__': main()
