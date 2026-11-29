#!/usr/bin/env python3
"""Refresh only this batch's isolated host-authority staging snapshot."""
import hashlib,json,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
DEPLOY=(ROOT/'deployment').resolve(); AUTH=(DEPLOY/'authority-bundle').resolve()
assert AUTH.is_relative_to(DEPLOY) and (ROOT/'cases').is_dir() and (ROOT/'engines').is_dir()
def canonical(value): return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
rows=[]
for cid in ('BCG-EX1','BCG-EX2','BCG-EX3'):
 source=ROOT/'cases'/cid; target=AUTH/'cases'/cid
 assert target.resolve().is_relative_to(AUTH)
 if target.exists(): shutil.rmtree(target)
 target.mkdir(parents=True)
 for name in ('case.json','scenario.json','oracle.py','prompt_A.txt','prompt_B.txt'):
  shutil.copyfile(source/name,target/name)
 cfg=json.loads((source/'scenario.json').read_text(encoding='utf-8'))
 material=dict(cfg); declared=material.pop('config_sha256')
 sha=hashlib.sha256(canonical(material)).hexdigest(); assert sha==declared
 rows.append({'case_id':cid,'engine':cfg['engine'],'config_sha256':sha,'port':cfg['port'],'max_steps':cfg['max_steps'],'url':f"http://127.0.0.1:{cfg['port']}/"})
for engine in ('adarkroom','gridworks','micropolis'):
 source=ROOT/'engines'/engine; target=AUTH/'engines'/engine
 assert target.resolve().is_relative_to(AUTH/'engines')
 if target.exists(): shutil.rmtree(target)
 shutil.copytree(source,target,ignore=shutil.ignore_patterns('__pycache__','*.pyc','*.pyo'))
index={'batch_id':'bcg-extreme-20261129','mode':'shared-only','cases':rows}
(ROOT/'case-index.json').write_text(json.dumps(index,indent=2)+'\n',encoding='utf-8',newline='\n')
print(json.dumps({'status':'PASS','case_count':len(rows),'case_index':str(ROOT/'case-index.json'),'authority_engine_files':sum(1 for p in (AUTH/'engines').rglob('*') if p.is_file()),'cases':rows},indent=2))
