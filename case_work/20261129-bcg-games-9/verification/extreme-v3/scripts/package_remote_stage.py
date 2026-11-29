#!/usr/bin/env python3
"""Create a self-contained, cache-free Linux-stage archive for the remote batch."""
import json,tarfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
ARCHIVE=ROOT/'bcg-extreme-20261129-stage.tar.gz'
INCLUDE=('case-index.json','README.md','CALIBRATION.md','STATUS.md','offline-validation.json','cases','engines','deployment','scripts','tests')
def omit(path):
 p=Path(path)
 return '__pycache__' in p.parts or p.suffix in {'.pyc','.pyo'} or p.name in {'bcg-extreme-20261129-stage.tar.gz'}
with tarfile.open(ARCHIVE,'w:gz',compresslevel=6) as tf:
 for item in INCLUDE:
  source=ROOT/item
  if not source.exists():raise FileNotFoundError(source)
  if source.is_file():tf.add(source,arcname=f'bcg-extreme-20261129/{item}')
  else:
   for path in [source,*source.rglob('*')]:
    if omit(path):continue
    tf.add(path,arcname=f'bcg-extreme-20261129/{path.relative_to(ROOT)}',recursive=False)
files=[]
with tarfile.open(ARCHIVE,'r:gz') as tf:
 for member in tf.getmembers():
  if member.isfile():files.append({'path':member.name,'bytes':member.size})
summary={'archive':str(ARCHIVE),'bytes':ARCHIVE.stat().st_size,'files':len(files),'expanded_bytes':sum(x['bytes'] for x in files),'largest_file_bytes':max((x['bytes'] for x in files),default=0),'top_level':'bcg-extreme-20261129'}
(ROOT/'remote-stage-manifest.json').write_text(json.dumps(summary,indent=2)+'\n',encoding='utf-8')
print(json.dumps(summary,indent=2))
