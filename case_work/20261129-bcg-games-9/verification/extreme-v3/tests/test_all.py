#!/usr/bin/env python3
"""Run the independent BCG-EX offline acceptance suite without third-party test packages."""
import json,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
for cid in ('BCG-EX1','BCG-EX2','BCG-EX3'):
 r=subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('test_case_offline.py')),cid],cwd=ROOT,capture_output=True,text=True)
 print(r.stdout,end='')
 if r.returncode:
  print(r.stderr,file=sys.stderr);raise SystemExit(r.returncode)
print(json.dumps({'status':'PASS','case_count':3,'case_witnesses':9,'mechanism_counterexample_suites':3,'cooldown_cas_suite':1}))
