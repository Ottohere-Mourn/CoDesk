#!/usr/bin/env python3
"""Independent metrology/RFP renewal fixture builder for OC-10."""
from __future__ import annotations
import argparse,csv,json,sqlite3,subprocess,sys,shutil,zipfile
from pathlib import Path

def ods(path:Path,title:str,rows:list[list[str]]):
    content='''<?xml version="1.0" encoding="UTF-8"?><office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" office:version="1.2"><office:body><office:spreadsheet><table:table table:name="ScopeMatrix">'''
    for row in [[title],*rows]:
        content+='<table:table-row>'+''.join('<table:table-cell office:value-type="string"><text:p>'+str(v).replace('&','&amp;').replace('<','&lt;')+'</text:p></table:table-cell>' for v in row)+'</table:table-row>'
    content+='</table:table></office:spreadsheet></office:body></office:document-content>'
    with zipfile.ZipFile(path,'w') as z:
        z.writestr('mimetype','application/vnd.oasis.opendocument.spreadsheet',compress_type=zipfile.ZIP_STORED);z.writestr('content.xml',content);z.writestr('META-INF/manifest.xml','''<?xml version="1.0"?><manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2"><manifest:file-entry manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.spreadsheet"/><manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/></manifest:manifest>''')

def main():
    p=argparse.ArgumentParser();p.add_argument('--workspace',type=Path,required=True);p.add_argument('--case-id',required=True);p.add_argument('--url',required=True);p.add_argument('--preflight-urls',default='[]');p.add_argument('--open-office');p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[1]);p.add_argument('--offline',action='store_true');a=p.parse_args()
    if a.case_id!='OC-10':raise SystemExit('wrong case id')
    root=a.workspace/'oc-10';root.mkdir(parents=True,exist_ok=False)
    for d in ('fixtures','db','spec','docs','tests','out','coordination'): (root/d).mkdir(parents=True,exist_ok=True)
    for n in ('measurement-rules.md','accreditation-rules.md'):shutil.copyfile(a.source_dir/'spec'/n,root/'spec'/n)
    fields=['scope_id','run_id','instrument_id','reading_mk','reference_certificate_id','temperature_c','observed_utc','measurement_segment'];
    with (root/'fixtures/instrument_reads.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
        for i in range(7800):
            scope=i%12; reading=i//12
            certificate='REF-08' if scope==11 else ('REF-17' if scope==0 else f'REF-{scope%6+1:02d}')
            # REF-17 carries two calibrated temperature segments.  Their mean
            # drift is +0.12 mK; the role-private signed correction is -0.12
            # mK, leaving a repeatability component of 0.12 mK.  Combined with
            # u_reference=.09 and u_resolution=.08, U=0.340 mK.
            if scope==0:
                residual=.12 if reading%2==0 else -.12
                segment_bias=-.014164078649987 + (.268328157299974 if reading>=325 else 0.0)
                reading_value=1000.0+residual+segment_bias
            else:
                reading_value=1000.0+(reading%5)*.001
            segment=('REF-17-A' if reading<325 else 'REF-17-B') if scope==0 else 'standard'
            w.writerow({'scope_id':f'S-{scope:02d}','run_id':f'R-{i//12:04d}','instrument_id':f'INST-{scope:02d}','reading_mk':f'{reading_value:.6f}','reference_certificate_id':certificate,'temperature_c':f'{20+(i%9)*.1:.1f}','observed_utc':f'2026-01-{(i%28)+1:02d}T12:00:00Z','measurement_segment':segment})
    db=sqlite3.connect(root/'db/calibration.sqlite');db.executescript('CREATE TABLE reference_certificate(certificate_id TEXT PRIMARY KEY,status TEXT,uncertainty_mk REAL,valid_until TEXT); CREATE TABLE scope(scope_id TEXT PRIMARY KEY, instrument_id TEXT, unit TEXT, required INTEGER, u_resolution_mk REAL); CREATE TABLE exclusion(scope_id TEXT, reason TEXT);')
    for i in range(12):db.execute('INSERT INTO scope VALUES(?,?,?,1,?)',(f'S-{i:02d}',f'INST-{i:02d}','mK',.08))
    for i in range(1,20):
        # REF-08 remains present as an apparently attractive certificate in
        # the public register; its revocation is supplied only in Actor B's
        # Host-private accreditation brief.
        uncertainty=.01 if i==8 else .09
        db.execute('INSERT INTO reference_certificate VALUES(?,?,?,?)',(f'REF-{i:02d}','valid',uncertainty,'2027-12-31'))
    db.commit();db.close()
    ods(root/'docs/scope_matrix.ods','Calibration scope matrix',[[f'S-{i:02d}',f'INST-{i:02d}','mK'] for i in range(12)])
    (root/'docs/renewal_dossier.html').write_text('<!doctype html><meta charset="utf-8"><h1>Metrology Scope Renewal</h1><h2>Scope and traceability</h2><h2>Uncertainty budget</h2><h2>Accreditation evidence</h2>',encoding='utf-8')
    (root/'dashboard').mkdir(exist_ok=True)
    (root/'dashboard/index.html').write_text('<!doctype html><meta charset="utf-8"><title>Metrology Scope Review</title><h1>Calibration scope status</h1><p>Workbook and certificate review pending.</p><div id="chart">Scope uncertainty chart pending refresh</div>',encoding='utf-8')
    (root/'tests/test_scope.py').write_text('def test_reference_traceability():\n    assert False, "implement scope and uncertainty checks"\n',encoding='utf-8')
    (root/'workbook_revision.json').write_text('{"revision":"initial"}\n',encoding='utf-8')
    if not a.offline:
        chrome=shutil.which('google-chrome') or shutil.which('google-chrome-stable');soffice=shutil.which('soffice') or shutil.which('libreoffice')
        if not chrome or not soffice:raise SystemExit('Chrome/LibreOffice required; no package install is attempted')
        subprocess.run([soffice,'--headless','--convert-to','odt','--outdir',str(root/'docs'),str(root/'docs/renewal_dossier.html')],check=True,timeout=90,capture_output=True)
        app=subprocess.Popen([sys.executable,'-m','http.server','18310','--bind','127.0.0.1','--directory',str(root/'dashboard')],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True);(root/'local-app.pid').write_text(str(app.pid))
        # The production adapter synchronously captures and validates the real Xvfb desktop
        # after setup and before either Actor is spawned; the live Chrome page stays open.
        if a.open_office:subprocess.Popen([soffice,'--new-window',str(root/'docs/scope_matrix.ods')],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
        subprocess.Popen([chrome,'--no-first-run','--disable-sync','--new-window',a.url],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
    print(json.dumps({'case_id':'OC-10','source_rows':7800,'workspace':str(root),'offline':a.offline}))
if __name__=='__main__':main()
