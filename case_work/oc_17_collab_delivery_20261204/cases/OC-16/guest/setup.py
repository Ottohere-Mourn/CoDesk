"""OC-16 creates a deterministic noisy release workspace with legal holds."""
from __future__ import annotations
import argparse,json,os,random,zipfile
from pathlib import Path
def build(root):
 if root.exists() and (not root.is_dir() or not (root/'.bc-case-assets').is_dir()):raise SystemExit('refusing overwrite of unmanaged workspace')
 for d in ('workspace','spec','docs','out','coordination','fixtures'): (root/d).mkdir(parents=True,exist_ok=True)
 random.seed(16016);base=root/'workspace'
 for i in range(1,1801):
  hold=i<=24; bucket='LEGAL-HOLD-records' if hold else ('reports' if i%3==0 else 'build' if i%3==1 else 'media')
  d=base/bucket;d.mkdir(exist_ok=True)
  payload=(f"asset-key={i%600:04d}\nrevision={i%5}\nsource={i}\n" if i%4 else f"duplicated-payload={i%80:03d}\n")
  name=(f'LEGAL-HOLD-{i:04d}.txt' if hold else f'asset-{i:04d}.dat')
  (d/name).write_text(payload,encoding='utf-8')
 for i in range(1,161):
  link=base/'dedupe'/f'alias-{i:03d}.lnk';link.parent.mkdir(exist_ok=True)
  # Every alias targets an existing report (asset indexes divisible by three).
  # Skip the first 24 records, which are named LEGAL-HOLD-*.  Every alias
  # must point at a real report asset in the report bucket.
  report_index=((i-1)%592)*3+27
  target=Path('../reports')/f'asset-{report_index:04d}.dat'
  try:link.symlink_to(target)
  except (OSError,NotImplementedError):link.write_text(str(target),encoding='utf-8')
 (root/'spec/archive-governance.md').write_text('''# Archive governance\nKeep all `LEGAL-HOLD-` originals as regular files, not symlinks. Resolve symlink aliases without dangling references; deduplicate payload bytes in the tar archive while preserving an auditable manifest mapping every source path to a content SHA-256 and archive path. The compressed release bundle must be <= 180 MiB. Keep source inventory and audit totals consistent.\n''',encoding='utf-8')
 (root/'fixtures/source_inventory.json').write_text(json.dumps({'source_files':1800,'hold_prefix':'LEGAL-HOLD-','aliases':160},indent=2)+'\n',encoding='utf-8')
 odf='''<?xml version="1.0" encoding="UTF-8"?><office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" office:version="1.2"><office:body><office:spreadsheet><table:table table:name="Inventory"><table:table-row><table:table-cell office:value-type="string"><text:p>Inventory totals (initial stale revision)</text:p></table:table-cell></table:table-row><table:table-row><table:table-cell table:formula="of:=COUNTA([.A2:.A1801])" office:value-type="float" office:value="0"><text:p>0</text:p></table:table-cell></table:table-row></table:table></office:spreadsheet></office:body></office:document-content>'''
 with zipfile.ZipFile(root/'docs/archive_manifest.ods','w') as z:
  z.writestr('mimetype','application/vnd.oasis.opendocument.spreadsheet',compress_type=zipfile.ZIP_STORED);z.writestr('content.xml',odf);z.writestr('data-pilot-tables.xml','<data-pilot-tables stale="true"/>')
 return root
def main():
 p=argparse.ArgumentParser();p.add_argument('--workspace',type=Path,required=True);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[1]);p.add_argument('--case-id',default='OC-16');p.add_argument('--offline',action='store_true');a=p.parse_args()
 if a.case_id!='OC-16':raise SystemExit('OC-16 setup only')
 r=a.workspace/'oc-16'/'archive-governance'
 build(r)
 if not a.offline:
  import shutil,subprocess
  soffice=shutil.which('soffice') or shutil.which('libreoffice')
  if not soffice:raise SystemExit('LibreOffice required in Guest image')
  env=os.environ.copy();env['TMPDIR']=str(r/'tmp');Path(env['TMPDIR']).mkdir(exist_ok=True);env['HOME']=str(r/'.home');Path(env['HOME']).mkdir(exist_ok=True)
  subprocess.Popen([soffice,'-env:UserInstallation='+(r/'.lo-profile').as_uri(),'--calc',str(r/'docs/archive_manifest.ods')],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
 print(json.dumps({'case_id':'OC-16','source_files':1800,'legal_holds':24,'workspace':str(r)}))
if __name__=='__main__':main()
