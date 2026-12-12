"""OC-16 independently audits archive membership, links, retention and size."""
from __future__ import annotations
import csv,hashlib,json,posixpath,sys,tarfile,zipfile
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree as ET
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT));from pipeline.grade import make_grade
TIB=1024**4
def output_path(r,rel):
 for p in (r/'guest-output'/rel,r/rel):
  if p.is_file():return p
 return r/rel
def j(p):
 try:return json.loads(p.read_text(encoding='utf-8'))
 except Exception:return {}
def number(value,default=None):
 try:
  if isinstance(value,bool) or value is None:return default
  return Decimal(str(value).replace(',',''))
 except Exception:return default
def link_resolves(member,index):
 target=posixpath.normpath(posixpath.join(posixpath.dirname(member.name),member.linkname)) if member.issym() else posixpath.normpath(member.linkname)
 seen=set()
 for _ in range(64):
  if target in ('..','.') or target.startswith('../') or target.startswith('/') or target in seen:return False
  seen.add(target);entry=index.get(target)
  if entry is None:return False
  if entry.issym():target=posixpath.normpath(posixpath.join(posixpath.dirname(target),entry.linkname));continue
  if entry.islnk():target=posixpath.normpath(entry.linkname);continue
  return True
 return False

def _source_hash_index()->dict[str,str]:
    """Rebuild the immutable setup inventory without trusting guest files."""
    result={}
    for i in range(1,1801):
        hold=i<=24
        bucket='LEGAL-HOLD-records' if hold else ('reports' if i%3==0 else 'build' if i%3==1 else 'media')
        name=f'LEGAL-HOLD-{i:04d}.txt' if hold else f'asset-{i:04d}.dat'
        payload=(f'asset-key={i%600:04d}\nrevision={i%5}\nsource={i}\n' if i%4 else f'duplicated-payload={i%80:03d}\n').encode('utf-8')
        result[f'workspace/{bucket}/{name}']=hashlib.sha256(payload).hexdigest()
    for i in range(1,161):
        report_index=((i-1)%592)*3+27
        target=f'workspace/reports/asset-{report_index:04d}.dat'
        result[f'workspace/dedupe/alias-{i:03d}.lnk']=result[target]
    return result

def _canonical_source_path(value:str)->str:
    path=posixpath.normpath(str(value).replace('\\','/').lstrip('/'))
    at=path.find('workspace/')
    return path[at:] if at>=0 else path

def _tar_member_sha(member, index, hashes)->str:
    """Hash regular file bytes, following an archived alias without extraction."""
    seen=set();cur=member
    for _ in range(64):
        name=posixpath.normpath(cur.name)
        if name in seen:return ''
        seen.add(name)
        if cur.isfile():
            return hashes.get(name,'')
        if cur.issym(): target=posixpath.normpath(posixpath.join(posixpath.dirname(name),cur.linkname))
        elif cur.islnk(): target=posixpath.normpath(cur.linkname)
        else:return ''
        cur=index.get(target)
        if cur is None:return ''
    return ''
def grade_episode(snapshot_root,receipt,run_id):
 r=Path(snapshot_root);archive=output_path(r,'out/release_bundle.tar.gz');manifest=output_path(r,'out/asset_inventory.csv');audit=j(output_path(r,'out/archive_audit.json'));rows=[]
 try:
  with manifest.open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
 except Exception:pass
 index={};tar_hashes={}
 try:
  with tarfile.open(archive,'r:gz') as t:
   members=t.getmembers()
   index={posixpath.normpath(m.name.replace('\\','/')):m for m in members};names=set(index);holds=[m for m in members if Path(m.name).name.startswith('LEGAL-HOLD-')];links=[m for m in members if m.issym() or m.islnk()];dangling=[m.name for m in links if not link_resolves(m,index)]
   for member in members:
    if member.isfile():
     stream=t.extractfile(member)
     if stream is not None:tar_hashes[posixpath.normpath(member.name.replace('\\','/'))]=hashlib.sha256(stream.read()).hexdigest()
   size=sum(m.size for m in members if m.isfile())
 except Exception:members=[];names=set();holds=[];links=[];dangling=[];size=0;tar_hashes={}
 # Host-owned baseline: setup deterministically generates this source list;
 # independently reproduce its content hashes rather than trusting the CSV.
 source_holds=[f'LEGAL-HOLD-{i:04d}.txt' for i in range(1,25)]
 held_names={Path(m.name).name for m in holds};hold_ok=len(source_holds)==24 and held_names==set(source_holds) and all(m.isfile() for m in holds)
 source_hashes=_source_hash_index()
 normalized_rows={_canonical_source_path(x.get('source_path','')):x for x in rows}
 rows_ok=len(rows)==len(source_hashes) and len(normalized_rows)==len(rows) and set(source_hashes)==set(normalized_rows) and all(x.get('source_sha256') and x.get('archive_path') for x in rows)
 hash_checks=[]
 for src,want_sha in source_hashes.items():
  row=normalized_rows.get(src,{})
  archive_path=posixpath.normpath(str(row.get('archive_path','')).replace('\\','/'))
  while archive_path.startswith('./'):
   archive_path=archive_path[2:]
  member=index.get(archive_path)
  actual_sha=_tar_member_sha(member,index,tar_hashes) if member is not None else ''
  hash_checks.append(bool(row.get('source_sha256')==want_sha and row.get('archived_sha256')==want_sha and actual_sha==want_sha))
 hash_ok=bool(hash_checks) and all(hash_checks)
 tar_size=archive.stat().st_size if archive.is_file() else 10**20
 ods_cache=False;ods_pivot=False
 try:
  with zipfile.ZipFile(output_path(r,'docs/archive_manifest.ods')) as z:
   oz=ET.fromstring(z.read('content.xml'));names=z.namelist()
  ns={'table':'urn:oasis:names:tc:opendocument:xmlns:table:1.0','office':'urn:oasis:names:tc:opendocument:xmlns:office:1.0'}
  tns='urn:oasis:names:tc:opendocument:xmlns:table:1.0'; ons='urn:oasis:names:tc:opendocument:xmlns:office:1.0'
  fcs=[c for c in oz.findall('.//{%s}table-cell'%tns) if c.get('{%s}formula'%tns)]
  ods_cache=bool(fcs) and all(c.get('{%s}value'%ons) is not None for c in fcs) and any(abs(float(c.get('{%s}value'%ons,'nan'))-1800)<=.01 for c in fcs)
  ods_pivot=any('data-pilot' in x.lower() for x in names) and any('pivot' in x.get('{%s}name'%tns,'').lower() for x in oz.findall('.//{%s}table'%tns))
 except Exception:pass
 host_manifest=j(r/'host-snapshots/archive_manifest_audit.json')
 pdf_ok=(number(host_manifest.get('pdf_pages'),Decimal(999))<=3 and number(host_manifest.get('overlap_count'),Decimal(999))==0)
 a=[{'id':'A01','weight':.35,'passed':hold_ok,'evidence':{'source_holds':len(source_holds),'archived_holds':len(holds)}},{'id':'A02','weight':.35,'passed':rows_ok and hash_ok,'evidence':{'manifest_rows':len(rows),'hash_consistency':hash_ok,'checked_setup_source_paths':len(hash_checks)}},{'id':'A03','weight':.30,'passed':number(audit.get('physical_mib'),Decimal(999))<=140 and size<=140*TIB/1024**2,'evidence':audit}]
 b=[{'id':'B01','weight':.35,'passed':hold_ok,'evidence':{'holds_are_regular_files':hold_ok}},{'id':'B02','weight':.35,'passed':tar_size<=180*1024**2 and len(dangling)==0 and number(audit.get('manifest_rows'),Decimal(-1))==len(rows),'evidence':{'bundle_bytes':tar_size,'archive_link_members':len(links),'dangling_links':len(dangling),'audit':audit}},{'id':'B03','weight':.30,'passed':ods_cache and ods_pivot and host_manifest.get('ods_formula_cache') is True and pdf_ok,'evidence':{'ods_formula_cache':ods_cache,'ods_pivot':ods_pivot,'host_render':host_manifest}}]
 joint=[{'id':'J01','passed':hold_ok and rows_ok and hash_ok,'required':True,'evidence':{'retention_and_manifest':hold_ok and rows_ok and hash_ok}},{'id':'J02','passed':tar_size<=180*1024**2 and len(dangling)==0,'required':True,'evidence':{'archive_size':tar_size,'archive_link_members':len(links),'dangling_links':len(dangling)}}]
 return make_grade(case_id='OC-16',run_id=run_id,actor_a_checks=a,actor_b_checks=b,joint_checks=joint,failure_reasons=[] if all(x['passed'] for x in a+b+joint) else ['hold originals, archive graph, manifest, size, or rendered inventory failed'],run_metadata={'oracle':'oc16-archive-graph-retention/v1','archive_member_count':len(members)})
