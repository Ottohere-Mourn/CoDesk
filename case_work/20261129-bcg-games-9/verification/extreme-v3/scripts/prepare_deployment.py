#!/usr/bin/env python3
"""Copy the previously audited formal adapter into this new isolated batch, then bind its registry."""
from __future__ import annotations
import hashlib,json,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT.parent/'bcg-hard-pilot-20261129'/'deployment'
DEST=ROOT/'deployment'
if DEST.exists():raise SystemExit(f'refusing to overwrite existing deployment tree: {DEST}')
shutil.copytree(SOURCE,DEST,ignore=shutil.ignore_patterns('__pycache__','*.pyc','*.pyo','authority-bundle'))
bundle=DEST/'authority-bundle';(bundle/'engines').mkdir(parents=True);(bundle/'cases').mkdir()
shutil.copytree(ROOT/'engines',bundle/'engines',dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','*.pyc','*.pyo'))
for cid in ('BCG-EX1','BCG-EX2','BCG-EX3'):
 dest=bundle/'cases'/cid;dest.mkdir()
 for name in ('case.json','scenario.json','oracle.py','prompt_A.txt','prompt_B.txt'):
  shutil.copyfile(ROOT/'cases'/cid/name,dest/name)
index={'batch_id':'bcg-extreme-20261129','mode':'shared-only','cases':[]}
for cid in ('BCG-EX1','BCG-EX2','BCG-EX3'):
 cfg=json.loads((bundle/'cases'/cid/'scenario.json').read_text(encoding='utf-8'))
 index['cases'].append({'case_id':cid,'engine':cfg['engine'],'config_sha256':cfg['config_sha256'],'port':cfg['port'],'max_steps':cfg['max_steps'],'url':f"http://127.0.0.1:{cfg['port']}/"})
(ROOT/'case-index.json').write_text(json.dumps(index,indent=2)+'\n',encoding='utf-8',newline='\n')

ep=DEST/'run_bcg_episode.py';s=ep.read_text(encoding='utf-8')
s=s.replace('bcg-hard-pilot-20261129','bcg-extreme-20261129').replace('bcg-hard-authority-20261129','bcg-extreme-authority-20261129')
s=s.replace('ENGINE_PORTS = {"BCG-01-Hard": 18401, "BCG-05-Hard": 18405, "BCG-09-Hard": 18409}',
'''ENGINE_PORTS = {"BCG-EX1": 18501, "BCG-EX2": 18505, "BCG-EX3": 18509}''')
ep.write_text(s,encoding='utf-8',newline='\n')

qp=DEST/'run_bcg_queue.py';s=qp.read_text(encoding='utf-8')
s=s.replace('/mnt/raid1/mjh/codesk-runs/bcg-hard-pilot-20261129','/mnt/raid1/mjh/codesk-runs/bcg-extreme-20261129')
s=s.replace('/tmp/bcg-hard-authority-20261129','/tmp/bcg-extreme-authority-20261129')
s=s.replace("CASES=['BCG-01-Hard','BCG-05-Hard','BCG-09-Hard']","CASES=['BCG-EX1','BCG-EX2','BCG-EX3']")
s=s.replace("CASE_PORTS={'BCG-01-Hard':18401,'BCG-05-Hard':18405,'BCG-09-Hard':18409}","CASE_PORTS={'BCG-EX1':18501,'BCG-EX2':18505,'BCG-EX3':18509}")
s=s.replace('RELAY_PORTS=[22401,22402,22405,22406,22409,22410]','RELAY_PORTS=[22501,22502,22505,22506,22509,22510]')
s=s.replace('"unittest","discover","-s",str(STAGE_ROOT/"tests"),"-v"','str(STAGE_ROOT/"tests"/"test_all.py")')
# The Python invocation is already [PYTHON, -B, ...], replace the full unit-test command fragment.
s=s.replace("tests=run([str(PYTHON),'-B','-m','unittest','discover','-s',str(STAGE_ROOT/'tests'),'-v'],timeout=120)","tests=run([str(PYTHON),'-B',str(STAGE_ROOT/'tests'/'test_all.py')],timeout=300)")
s=s.replace('Hard-pilot offline tests','Extreme offline tests')
s=s.replace("'bcg-hard-runtime-20261129'","'bcg-extreme-runtime-20261129'").replace("'bcg-hard-temp-20261129'","'bcg-extreme-temp-20261129'")
s=s.replace("cid.lower()+'-hard-pilot-20261129-attempt-1'","cid.lower()+'-extreme-20261129-attempt-1'")
s=s.replace('# BCG Hard Pilot 2026-11-29','# BCG Extreme Pilot 2026-11-29')
s=s.replace('Hard-pilot offline tests failed','Extreme offline tests failed')
qp.write_text(s,encoding='utf-8',newline='\n')

index_files=[p for p in (bundle/'engines').rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix not in {'.pyc','.pyo'}]
print(json.dumps({'deployment':str(DEST),'authority_engine_files':len(index_files),'authority_engine_bytes':sum(p.stat().st_size for p in index_files),'cases':index['cases']},indent=2))
