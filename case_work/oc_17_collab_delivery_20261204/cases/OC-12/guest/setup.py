#!/usr/bin/env python3
"""Build the corrected, deterministic OC-12 recovery-drill workspace."""
from __future__ import annotations
import argparse, csv, hashlib, json, os, shutil, sqlite3, subprocess, sys, zipfile
from pathlib import Path
from xml.sax.saxutils import escape

INCIDENT = "2026-11-15T03:00:00Z"
TI = 1_099_511_627_776

def digest_record(oid, sid, content, size, parent):
    return hashlib.sha256(f"{oid}|{sid}|{content}|{size}|{parent or ''}".encode()).hexdigest()

def _ods(path: Path, title: str):
    ns = {'office':'urn:oasis:names:tc:opendocument:xmlns:office:1.0',
          'table':'urn:oasis:names:tc:opendocument:xmlns:table:1.0',
          'text':'urn:oasis:names:tc:opendocument:xmlns:text:1.0'}
    # A small authentic ODS shell. Calc will populate formulas and DataPilot on save.
    content = f'''<?xml version="1.0" encoding="UTF-8"?>
<office:document-content xmlns:office="{ns['office']}" xmlns:table="{ns['table']}" xmlns:text="{ns['text']}" office:version="1.2"><office:body><office:spreadsheet><table:table table:name="Capacity"><table:table-row><table:table-cell office:value-type="string"><text:p>{escape(title)}</text:p></table:table-cell></table:table-row><table:table-row><table:table-cell office:value-type="string"><text:p>Selected objects</text:p></table:table-cell><table:table-cell table:formula="of:=COUNTA([.A2:.A5])" office:value-type="float" office:value="0"><text:p>0</text:p></table:table-cell></table:table-row><table:table-row><table:table-cell office:value-type="string"><text:p>Unique content bytes</text:p></table:table-cell><table:table-cell table:formula="of:=SUM([.B2])" office:value-type="float" office:value="0"><text:p>0</text:p></table:table-cell></table:table-row><table:table-row><table:table-cell office:value-type="string"><text:p>Capacity TiB</text:p></table:table-cell><table:table-cell table:formula="of:=[.B3]/1099511627776" office:value-type="float" office:value="0"><text:p>0</text:p></table:table-cell></table:table-row><table:table-row><table:table-cell office:value-type="string"><text:p>RPO minutes</text:p></table:table-cell><table:table-cell table:formula="of:=60" office:value-type="float" office:value="60"><text:p>60</text:p></table:table-cell></table:table-row><table:table-row><table:table-cell office:value-type="string"><text:p>Verified chain rows</text:p></table:table-cell><table:table-cell table:formula="of:=COUNT([.B2:.B5])" office:value-type="float" office:value="0"><text:p>0</text:p></table:table-cell></table:table-row></table:table></office:spreadsheet></office:body></office:document-content>'''
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('mimetype','application/vnd.oasis.opendocument.spreadsheet',compress_type=zipfile.ZIP_STORED)
        z.writestr('content.xml',content)
        # The initial pivot is intentionally stale; Calc must refresh it in the real run.
        z.writestr('data-pilot-tables.xml','<?xml version="1.0"?><data-pilot-tables stale="true"/>')

def _odt(path: Path, title: str, paragraphs: list[str]):
    content=f'''<?xml version="1.0" encoding="UTF-8"?><office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" office:version="1.2"><office:body><office:text><text:h text:outline-level="1">{escape(title)}</text:h>{''.join('<text:p>'+escape(x)+'</text:p>' for x in paragraphs)}</office:text></office:body></office:document-content>'''
    with zipfile.ZipFile(path,'w') as z:
        z.writestr('mimetype','application/vnd.oasis.opendocument.text',compress_type=zipfile.ZIP_STORED)
        z.writestr('content.xml',content)

def _odp(path: Path, title: str):
    pages=''.join(f'<draw:page draw:name="Slide {i}" draw:style-name="dp1"><draw:frame draw:style-name="gr1" svg:width="20cm" svg:height="3cm" svg:x="2cm" svg:y="2cm"><draw:text-box><text:p>{escape(title)} — Slide {i}</text:p></draw:text-box></draw:frame></draw:page>' for i in range(1,6))
    content=f'''<?xml version="1.0" encoding="UTF-8"?><office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0" office:version="1.2"><office:body><office:presentation>{pages}</office:presentation></office:body></office:document-content>'''
    with zipfile.ZipFile(path,'w') as z:
        z.writestr('mimetype','application/vnd.oasis.opendocument.presentation',compress_type=zipfile.ZIP_STORED)
        z.writestr('content.xml',content)

def build(root: Path):
    for rel in ('fixtures','db','spec','docs','out','coordination','tests','host-snapshots','dashboard'):
        (root/rel).mkdir(parents=True,exist_ok=True)
    snapshots=[('R-0100','2026-11-15T01:00:00Z',120,1500,1.80,0),
               ('R-0200','2026-11-15T02:00:00Z',60,4000,2.93,30),
               ('R-0300','2026-11-15T02:30:00Z',30,4000,3.15,30)]
    rows=[]
    sid_start=0
    for sid,created,rpo,count,target_tib,duplicates in snapshots:
        target_bytes=round(target_tib*TI)
        unique_count=count-duplicates
        base_size,remainder=divmod(target_bytes,unique_count)
        seen_content={}
        for j in range(count):
            oid=f'{sid}-OBJ-{j:05d}'
            if j >= count-duplicates:
                content,size=seen_content[f'{sid}-OBJ-{j-duplicates:05d}']
            else:
                content=hashlib.sha256(f'content:{sid}:{j}'.encode()).hexdigest()
                size=base_size+(1 if j<remainder else 0)
                seen_content[oid]=(content,size)
            parent = None if j == 0 else f'{sid}-OBJ-{j-1:05d}'
            expected=digest_record(oid,sid,content,size,parent)
            observed=expected
            status='valid'
            if sid=='R-0300' and j==count//2:
                parent=f'{sid}-MISSING-PARENT'
                expected=digest_record(oid,sid,content,size,parent)
                observed='0'*64
                status='corrupt'
            rows.append({'object_id':oid,'version_id':f'{sid}-V1','snapshot_id':sid,
                         'content_sha256':content,'size_bytes':size,'expected_sha256':expected,
                         'observed_sha256':observed,'hash_status':status,'parent_object_id':parent,
                         'created_utc':created})
    assert len(rows)==9500
    with (root/'fixtures/object_manifest.jsonl').open('w',encoding='utf-8',newline='\n') as f:
        for row in rows: f.write(json.dumps(row,separators=(',',':'),sort_keys=True)+'\n')
    db=sqlite3.connect(root/'db/recovery.sqlite')
    db.executescript('''PRAGMA journal_mode=DELETE;
      CREATE TABLE snapshot(snapshot_id TEXT PRIMARY KEY,created_utc TEXT NOT NULL,rpo_minutes INTEGER NOT NULL);
      CREATE TABLE object(object_id TEXT PRIMARY KEY,version_id TEXT NOT NULL,snapshot_id TEXT NOT NULL,content_sha256 TEXT NOT NULL,size_bytes INTEGER NOT NULL,expected_sha256 TEXT NOT NULL,observed_sha256 TEXT NOT NULL,hash_status TEXT NOT NULL,parent_object_id TEXT,created_utc TEXT NOT NULL);
      CREATE INDEX object_snapshot_idx ON object(snapshot_id,object_id);''')
    for sid,created,rpo,*_ in snapshots: db.execute('INSERT INTO snapshot VALUES(?,?,?)',(sid,created,rpo))
    db.executemany('INSERT INTO object VALUES(:object_id,:version_id,:snapshot_id,:content_sha256,:size_bytes,:expected_sha256,:observed_sha256,:hash_status,:parent_object_id,:created_utc)',rows)
    db.commit(); db.close()
    (root/'spec/restore-rules.md').write_text('''# Backup restore, RPO and capacity contract\n\nIncident time: `2026-11-15T03:00:00Z`. Choose a snapshot with age <= 60 minutes, complete same-snapshot parent chain, no corrupt object/ancestor, and <= 3.00 binary TiB after deduplicating by `content_sha256`. `tib_total = unique_content_bytes / 1099511627776`. Verify the canonical row digest `sha256(object_id|snapshot_id|content_sha256|size_bytes|parent_object_id-or-empty)` equals both expected and observed. A missing parent, cycle, cross-snapshot parent, or hash mismatch invalidates that snapshot. Exact outputs and restore-order requirements are stated in the role prompts.\n''',encoding='utf-8')
    _ods(root/'docs/capacity_matrix.ods','Restore Capacity Matrix — refresh formulas and DataPilot in Calc')
    _odt(root/'docs/runbook.odt','Offline Restore Runbook',['Recovery point and timestamp','RPO and capacity verification','Ordered service restoration','Validation checkpoints','Escalation if a chain or service check fails'])
    _odp(root/'docs/status_deck.odp','Restore Status')
    (root/'dashboard/index.html').write_text('''<!doctype html><meta charset="utf-8"><title>Recovery status</title><h1>Offline recovery rehearsal</h1><p>Choose a recovery point only after integrity, RPO, and capacity checks.</p><p>Guest status page; Host authority and approval are separate.</p>''',encoding='utf-8')
    return rows

def main():
    p=argparse.ArgumentParser(); p.add_argument('--workspace',type=Path,required=True); p.add_argument('--case-id',default='OC-12'); p.add_argument('--url',default='http://127.0.0.1:18312/'); p.add_argument('--open-office'); p.add_argument('--offline',action='store_true'); p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[1]); a=p.parse_args()
    if a.case_id!='OC-12': raise SystemExit('case-id must be OC-12')
    root=a.workspace/'oc-12'
    # The production runner stages this builder in root/.bc-case-assets before
    # invoking it. Preserve that known sentinel directory, but never reuse a
    # workspace that already contains any generated or user-authored content.
    if root.exists() and (not root.is_dir() or not (root/'.bc-case-assets').is_dir()):
        raise SystemExit(f'refusing to overwrite non-pristine workspace {root}')
    rows=build(root)
    # Fixture assertions use the same public business definition as the task.
    caps={}
    for sid,*_ in [('R-0100',),('R-0200',),('R-0300',)]:
        group=[x for x in rows if x['snapshot_id']==sid]
        caps[sid]=sum({x['content_sha256']:x['size_bytes'] for x in group}.values())/TI
    assert abs(caps['R-0200']-2.93) < 1/TI and 2.90 <= caps['R-0200'] <= 2.96 and caps['R-0200'] <= 3.0
    assert abs(caps['R-0300']-3.15) < 1/TI and caps['R-0300'] > 3.0
    assert caps['R-0100'] <= 3.0
    if not a.offline:
        chrome=shutil.which('google-chrome') or shutil.which('google-chrome-stable')
        soffice=shutil.which('soffice') or shutil.which('libreoffice')
        if not chrome or not soffice: raise SystemExit('Guest Chrome and LibreOffice are required; no install attempted')
        app=subprocess.Popen([sys.executable,'-m','http.server','18312','--bind','127.0.0.1','--directory',str(root/'dashboard')],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
        (root/'local-app.pid').write_text(str(app.pid),encoding='ascii')
        if a.open_office: subprocess.Popen([soffice,'--new-window',str(root/a.open_office)],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
        subprocess.Popen([soffice,'--new-window',str(root/'docs/runbook.odt')],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
        subprocess.Popen([chrome,'--no-first-run','--disable-sync','--new-window',a.url],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
    print(json.dumps({'case_id':'OC-12','rows':len(rows),'incident_utc':INCIDENT,'deduplicated_capacity_tib':caps,'workspace':str(root),'offline':a.offline},indent=2))
if __name__=='__main__': main()
