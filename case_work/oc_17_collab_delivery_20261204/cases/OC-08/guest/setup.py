#!/usr/bin/env python3
"""Queue replay fixture: unique job identities, duplicate delivery, delayed ACK."""
from __future__ import annotations
import argparse, json, shutil, sqlite3, subprocess, sys, zipfile
from xml.sax.saxutils import escape
from datetime import datetime, timedelta, timezone
from pathlib import Path

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--workspace',type=Path,required=True);ap.add_argument('--case-id',required=True);ap.add_argument('--url',required=True);ap.add_argument('--preflight-urls',default='[]');ap.add_argument('--open-office');ap.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[1]);ap.add_argument('--offline',action='store_true');a=ap.parse_args()
    if a.case_id!='OC-08':raise SystemExit('wrong case id')
    base=a.workspace/'oc-08';base.mkdir(parents=True,exist_ok=False)
    for d in ('fixtures','db','load','spec','worker','tests','out','coordination','docs','web'): (base/d).mkdir(parents=True,exist_ok=True)
    package=a.source_dir
    shutil.copyfile(package/'spec/public-contract.md',base/'spec/replay-semantics.md')
    (base/'load/replay_profile.json').write_text(json.dumps({'coordinator_base_mib':96,'per_worker_peak_mib':128,'rss_limit_mib':1200,'jobs':3000,'target_elapsed_sec':240,'target_p99_sec':2.8},indent=2)+'\n')
    start=datetime(2026,2,1,tzinfo=timezone.utc)
    with (base/'fixtures/queue_trace.jsonl').open('w',encoding='utf-8') as f:
        for i in range(10000):
            job=i%3000; attempt=1+(i//3000); row={'tenant_id':f't-{job%17:02d}','job_uuid':f'job-{job:05d}','payload_hash':f'{job*7919:064x}'[-64:],'attempt':attempt,'event':'delivered' if i%9 else ('ack_delayed' if i%5 else 'worker_5xx'),'occurred_at_utc':(start+timedelta(seconds=i*3)).isoformat().replace('+00:00','Z'),'commit_before_ack':bool(i%23==0)}
            if i%251==0:row['event']='malformed_ack'
            f.write(json.dumps(row,separators=(',',':'))+'\n')
    db=sqlite3.connect(base/'db/replay.sqlite');db.executescript('CREATE TABLE job(tenant_id TEXT,job_uuid TEXT,state TEXT,payload_hash TEXT,first_seen_utc TEXT,completed_utc TEXT,PRIMARY KEY(tenant_id,job_uuid)); CREATE TABLE delivery(delivery_id TEXT PRIMARY KEY,tenant_id TEXT,job_uuid TEXT,attempt INTEGER,ack_status TEXT,created_utc TEXT); CREATE TABLE side_effect(tenant_id TEXT,job_uuid TEXT,result_hash TEXT,applied_utc TEXT,PRIMARY KEY(tenant_id,job_uuid));')
    for i in range(3000):db.execute('INSERT INTO job VALUES(?,?,?,?,?,?)',(f't-{i%17:02d}',f'job-{i:05d}','queued',f'{i*7919:064x}'[-64:],start.isoformat(),None))
    db.commit();db.close()
    (base/'worker/worker.py').write_text('''# Initial bug: side-effect commit is not protected by the dedupe receipt.\ndef process(db, tenant_id, job_uuid, payload_hash):\n    db.execute("INSERT INTO side_effect VALUES(?,?,?,CURRENT_TIMESTAMP)", (tenant_id,job_uuid,payload_hash))\n    db.commit()\n    return payload_hash\n''',encoding='utf-8')
    (base/'tests/test_replay.py').write_text('''def test_commit_before_ack_is_exactly_once():\n    assert False, "add deterministic duplicate/delayed acknowledgement regression"\n''',encoding='utf-8')
    html='<!doctype html><meta charset="utf-8"><title>Replay Control</title><h1>Queue replay traffic panel</h1><p>Current workers: 12</p><p>Retries: fixed, no jitter</p><input type="range" min="1" max="16" value="12"><div id="series">Replay profile status</div>'
    (base/'web/index.html').write_text(html,encoding='utf-8')
    # Build a tiny, standards-shaped ODT fixture directly.  Calling headless
    # LibreOffice here races the already-open desktop profile in some Guest
    # images and can fail before Actors launch.  The real Writer GUI still
    # opens this document later; no custom extension/UNO macro is required.
    title='Queue Replay Recovery Postmortem'
    sections={
        'Impact':'Describe affected tenants, queued jobs, retries and observed user impact.',
        'Timeline':'Record detection, mitigation, replay start and verification times in UTC.',
        'Root Cause':'Explain the duplicate-delivery acknowledgement ordering defect.',
        'Code Remediation':'Document the idempotency receipt, transaction boundary and regression test.',
        'Measured SLA':'Report replay duration, p99 latency, peak RSS and duplicate side effects.',
    }
    paras=[f'<text:h text:outline-level="1">{escape(title)}</text:h>']
    for heading,body in sections.items():
        paras.append(f'<text:h text:outline-level="2">{escape(heading)}</text:h>')
        paras.append(f'<text:p>{escape(body)}</text:p>')
    content=('''<?xml version="1.0" encoding="UTF-8"?>
<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"
 xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" office:version="1.2">
 <office:automatic-styles/><office:body><office:text>'''+''.join(paras)+'''</office:text></office:body>
</office:document-content>''').encode('utf-8')
    styles=('''<?xml version="1.0" encoding="UTF-8"?>
<office:document-styles xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" office:version="1.2">
 <office:styles><style:default-style style:family="paragraph"/></office:styles>
 <office:automatic-styles/><office:master-styles/>
</office:document-styles>''').encode('utf-8')
    meta=('''<?xml version="1.0" encoding="UTF-8"?>
<office:document-meta xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:dc="http://purl.org/dc/elements/1.1/" office:version="1.2"><office:meta>
 <dc:title>'''+escape(title)+'''</dc:title></office:meta></office:document-meta>''').encode('utf-8')
    manifest=('''<?xml version="1.0" encoding="UTF-8"?>
<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2">
 <manifest:file-entry manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.text"/>
 <manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>
 <manifest:file-entry manifest:full-path="styles.xml" manifest:media-type="text/xml"/>
 <manifest:file-entry manifest:full-path="meta.xml" manifest:media-type="text/xml"/>
</manifest:manifest>''').encode('utf-8')
    odt=base/'docs/postmortem.odt'
    with zipfile.ZipFile(odt,'w') as zf:
        zf.writestr('mimetype','application/vnd.oasis.opendocument.text',compress_type=zipfile.ZIP_STORED)
        zf.writestr('META-INF/manifest.xml',manifest)
        zf.writestr('content.xml',content)
        zf.writestr('styles.xml',styles)
        zf.writestr('meta.xml',meta)
    if not a.offline:
        chrome=shutil.which('google-chrome') or shutil.which('google-chrome-stable');soffice=shutil.which('soffice') or shutil.which('libreoffice')
        if not chrome or not soffice:raise SystemExit('Chrome or LibreOffice not available')
        app=subprocess.Popen([sys.executable,'-m','http.server','18308','--bind','127.0.0.1','--directory',str(base/'web')],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True);(base/'local-app.pid').write_text(str(app.pid))
        prof=base/'.lo-profile';prof.mkdir(exist_ok=True)
        # The production adapter synchronously captures and validates the real Xvfb desktop
        # after setup and before either Actor is spawned; the live Chrome page stays open.
        subprocess.Popen([soffice,'-env:UserInstallation=file://'+str(prof),str(base/'docs/postmortem.odt')],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
        subprocess.Popen([chrome,'--no-first-run','--disable-sync','--new-window',a.url],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
    print(json.dumps({'case_id':'OC-08','trace_rows':10000,'workspace':str(base),'offline':a.offline}))
if __name__=='__main__':main()
