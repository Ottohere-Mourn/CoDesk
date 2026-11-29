#!/usr/bin/env python3
"""Run the batch's full static and deterministic offline acceptance gates."""
import json,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
start=time.time()
static=subprocess.run([sys.executable,'-B',str(ROOT/'scripts'/'static_consistency.py')],cwd=ROOT,capture_output=True,text=True)
try: static_doc=json.loads(static.stdout)
except Exception: static_doc={'status':'UNPARSEABLE','stdout':static.stdout,'stderr':static.stderr}
tests=subprocess.run([sys.executable,'-B',str(ROOT/'tests'/'test_all.py')],cwd=ROOT,capture_output=True,text=True)
try: suite=json.loads(tests.stdout.splitlines()[-1])
except Exception: suite={'status':'UNPARSEABLE','stdout':tests.stdout,'stderr':tests.stderr}
out={'status':'PASS' if static.returncode==0 and tests.returncode==0 else 'FAIL','created_at_unix':time.time(),
     'elapsed_seconds':round(time.time()-start,3),'static':static_doc,'offline_suite':suite,
     'test_output':tests.stdout,'test_stderr':tests.stderr}
(ROOT/'offline-validation.json').write_text(json.dumps(out,indent=2)+'\n',encoding='utf-8')
print(json.dumps(out,indent=2));raise SystemExit(0 if out['status']=='PASS' else 2)
