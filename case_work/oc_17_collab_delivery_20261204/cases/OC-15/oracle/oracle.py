"""OC-15 validates a major-version source release, tests, migration and Git tag."""
from __future__ import annotations
import json,os,shutil,subprocess,sys,tempfile
from decimal import Decimal
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT));from pipeline.grade import make_grade
def readj(p):
 try:return json.loads(p.read_text(encoding='utf-8'))
 except (OSError,json.JSONDecodeError):return {}
def number(value,default=None):
 try:
  if isinstance(value,bool) or value is None:return default
  return Decimal(str(value).replace(',',''))
 except Exception:return default
def grade_episode(snapshot_root,receipt,run_id):
 r=Path(snapshot_root);repo=r/'repo';scratch=None
 bundle=r/'guest-output/out/datatoolkit.bundle'
 if not bundle.is_file():bundle=r/'out/datatoolkit.bundle'
 if bundle.is_file():
  scratch=Path(tempfile.mkdtemp(prefix='oc15-oracle-'))
  repo=scratch/'repo'
  try:subprocess.run(['git','clone',str(bundle),str(repo)],capture_output=True,text=True,check=True,timeout=120,env={**os.environ,'GIT_TERMINAL_PROMPT':'0'})
  except (OSError,subprocess.CalledProcessError,subprocess.TimeoutExpired):
   shutil.rmtree(scratch,ignore_errors=True);scratch=None;repo=r/'repo'
 init=repo/'datatoolkit/__init__.py';core=repo/'datatoolkit/core.py';guide=repo/'docs/v3_migration_guide/migration.md';example=repo/'examples/legacy_consumer.py';audit=readj(r/'guest-output/out/release_audit.json')
 if not audit:audit=readj(r/'out/release_audit.json')
 version=init.is_file() and '__version__ = "3.0.0"' in init.read_text(encoding='utf-8')
 coretxt=core.read_text(encoding='utf-8') if core.is_file() else ''
 api='def normalize_rows(rows, key=' in coretxt
 dedupe='seen' in coretxt or 'dict.fromkeys' in coretxt
 guide_ok=guide.is_file() and 'migration' in guide.read_text(encoding='utf-8').lower() and 'normalize_rows' in guide.read_text(encoding='utf-8')
 ex_ok=example.is_file() and 'datatoolkit' in example.read_text(encoding='utf-8')
 testpath=r/'guest-output/out/pytest.txt'
 if not testpath.is_file():testpath=r/'out/pytest.txt'
 testlog=testpath.read_text(encoding='utf-8',errors='replace') if testpath.is_file() else ''
 test_ok='passed' in testlog.lower() and 'failed' not in testlog.lower()
 try:tag=subprocess.run(['git','-C',str(repo),'rev-parse','v3.0.0^{commit}'],capture_output=True,text=True,check=True).stdout.strip();head=subprocess.run(['git','-C',str(repo),'rev-parse','HEAD'],capture_output=True,text=True,check=True).stdout.strip();tag_ok=tag==head
 except (OSError,subprocess.CalledProcessError):tag='';head='';tag_ok=False
 pdf=readj(r/'guest-output/out/migration_guide_render.json')
 if not pdf:pdf=readj(r/'out/migration_guide_render.json')
 pdf_ok=number(pdf.get('pages'),Decimal(99))<=4 and number(pdf.get('overlap_count'),Decimal(99))==0 and bool(pdf.get('required_terms',{}).get('normalize_rows',False))
 a=[{'id':'A01','weight':.4,'passed':version and api and dedupe,'evidence':{'version':version,'keyed_api':api,'stable_dedupe_logic':dedupe}},{'id':'A02','weight':.35,'passed':test_ok,'evidence':{'test_log_tail':testlog[-500:]}},{'id':'A03','weight':.25,'passed':tag_ok,'evidence':{'tag_sha':tag,'head_sha':head}}]
 example_exit=number(audit.get('example_run_exit'),Decimal(-1));example_rows=number(audit.get('example_rows'),Decimal(-1))
 b=[{'id':'B01','weight':.4,'passed':guide_ok and ex_ok,'evidence':{'guide':guide_ok,'example':ex_ok}},{'id':'B02','weight':.35,'passed':example_exit==0 and example_rows>0,'evidence':audit},{'id':'B03','weight':.25,'passed':audit.get('tag')=='v3.0.0' and audit.get('tag_sha')==tag and pdf_ok,'evidence':{'release_audit':audit,'migration_pdf':pdf}}]
 joint=[{'id':'J01','passed':test_ok and tag_ok,'required':True,'evidence':{'tests_and_release_tag':test_ok and tag_ok}},{'id':'J02','passed':guide_ok and ex_ok and example_exit==0,'required':True,'evidence':{'migration_reproducible':guide_ok and ex_ok and example_exit==0}},{'id':'J03','passed':pdf_ok,'required':True,'evidence':{'migration_pdf':pdf}}]
 result=make_grade(case_id='OC-15',run_id=run_id,actor_a_checks=a,actor_b_checks=b,joint_checks=joint,failure_reasons=[] if all(x['passed'] for x in a+b+joint) else ['v3 API, tests, migration consumer or release tag did not reconcile'],run_metadata={'oracle':'oc15-versioned-library-release/v1'})
 if scratch is not None:shutil.rmtree(scratch,ignore_errors=True)
 return result
