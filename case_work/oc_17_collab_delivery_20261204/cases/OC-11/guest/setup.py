#!/usr/bin/env python3
"""Independent relay-coordination and switching-permit fixture builder."""
from __future__ import annotations
import argparse,csv,json,sqlite3,subprocess,sys,shutil,zipfile
from pathlib import Path

def write_ods(path:Path):
    raw='''<?xml version="1.0"?><office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" office:version="1.2"><office:body><office:spreadsheet><table:table table:name="RelayStudy"><table:table-row><table:table-cell office:value-type="string"><text:p>Relay Coordination</text:p></table:table-cell></table:table-row></table:table></office:spreadsheet></office:body></office:document-content>'''
    with zipfile.ZipFile(path,'w') as z:z.writestr('mimetype','application/vnd.oasis.opendocument.spreadsheet',compress_type=zipfile.ZIP_STORED);z.writestr('content.xml',raw)

def main():
    p=argparse.ArgumentParser();p.add_argument('--workspace',type=Path,required=True);p.add_argument('--case-id',required=True);p.add_argument('--url',required=True);p.add_argument('--preflight-urls',default='[]');p.add_argument('--open-office');p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[1]);p.add_argument('--offline',action='store_true');a=p.parse_args()
    if a.case_id!='OC-11':raise SystemExit('wrong case id')
    root=a.workspace/'oc-11';root.mkdir(parents=True,exist_ok=False)
    for d in ('fixtures','db','spec','docs','tests','out','coordination','dashboard'): (root/d).mkdir(parents=True,exist_ok=True)
    shutil.copyfile(a.source_dir/'spec'/'protection_rules.md',root/'spec/protection_rules.md')
    start_fields=['event_id','feeder_id','relay_id','fault_current_a','observed_utc','quality','source']
    with (root/'fixtures/relay_events.jsonl').open('w',encoding='utf-8') as f:
        for i in range(6800):
            row={'event_id':f'RE-{i:06d}','feeder_id':f'F-{i%8:02d}','relay_id':f'R-{i%8:02d}','fault_current_a':round(900+(i*37)%1400,3),'observed_utc':f'2026-01-{i%28+1:02d}T{(i//60)%24:02d}:{i%60:02d}:00Z','quality':'invalid' if i%173==0 else 'valid','source':'SCADA' if i%3 else 'field'}
            f.write(json.dumps(row,separators=(',',':'))+'\n')
    db=sqlite3.connect(root/'db/relay_study.sqlite');db.executescript('CREATE TABLE relay(relay_id TEXT PRIMARY KEY,feeder_id TEXT,pickup_a REAL,tms REAL,breaker_time_s REAL);CREATE TABLE fault_sample(event_id TEXT PRIMARY KEY,feeder_id TEXT,relay_id TEXT,fault_current_a REAL,quality TEXT);CREATE TABLE schema_revision(revision TEXT PRIMARY KEY);')
    for i in range(8):db.execute('INSERT INTO relay VALUES(?,?,?,?,?)',(f'R-{i:02d}',f'F-{i:02d}',450,.10,.08))
    db.commit();db.close()
    write_ods(root/'docs/coordination_study.ods')
    (root/'docs/switching_plan.html').write_text('<!doctype html><meta charset="utf-8"><h1>Switching Plan</h1><h2>Isolation sequence</h2><h2>Validation and escalation</h2>',encoding='utf-8')
    (root/'dashboard/index.html').write_text('<!doctype html><meta charset="utf-8"><title>Feeder Protection View</title><h1>Feeder relay coordination</h1><p>Study revision pending</p><svg width="780" height="360"><path d="M20 320 L300 220 L500 90" stroke="navy" fill="none"/><text x="30" y="30">Relay timing chart</text></svg>',encoding='utf-8')
    (root/'tests/test_coordination.py').write_text('def test_relay_curves_are_selective():\n    assert False, "implement IEC curve coordination"\n',encoding='utf-8')
    if not a.offline:
        chrome=shutil.which('google-chrome') or shutil.which('google-chrome-stable');soffice=shutil.which('soffice')
        if not chrome or not soffice:raise SystemExit('Chrome/LibreOffice required; no package install is attempted')
        doc=root/'docs/switching_plan.html';subprocess.run([soffice,'--headless','--convert-to','odt','--outdir',str(doc.parent),str(doc)],check=True,timeout=90,capture_output=True)
        app=subprocess.Popen([sys.executable,'-m','http.server','18311','--bind','127.0.0.1','--directory',str(root/'dashboard')],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True);(root/'local-app.pid').write_text(str(app.pid))
        # The production adapter synchronously captures and validates the real Xvfb desktop
        # after setup and before either Actor is spawned; the live Chrome page stays open.
        if a.open_office:subprocess.Popen([soffice,'--new-window',str(root/'docs/coordination_study.ods')],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
        subprocess.Popen([chrome,'--no-first-run','--disable-sync','--new-window',a.url],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
    print(json.dumps({'case_id':'OC-11','source_rows':6800,'workspace':str(root),'offline':a.offline}))
if __name__=='__main__':main()
