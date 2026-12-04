"""OC-15 seed repository for the data toolkit major-version migration."""
from __future__ import annotations
import argparse,json,subprocess,os,shutil
from pathlib import Path

def build(root:Path):
    if root.exists() and (not root.is_dir() or not (root/'.bc-case-assets').is_dir()):raise SystemExit('refusing overwrite of unmanaged workspace')
    pkg=root/'repo/datatoolkit'; examples=root/'repo/examples'; tests=root/'repo/tests'; guide=root/'repo/docs/v3_migration_guide'
    for p in (pkg,examples,tests,guide,root/'fixtures',root/'out',root/'coordination'):p.mkdir(parents=True,exist_ok=True)
    (pkg/'__init__.py').write_text('__version__ = "2.9.0"\nfrom .core import normalize_rows\n',encoding='utf-8')
    (pkg/'core.py').write_text('''def normalize_rows(rows):\n    return [dict(row) for row in rows if row.get("active", True)]\n\ndef load_csv(path):\n    import csv\n    with open(path, newline="", encoding="utf-8") as f:\n        return normalize_rows(csv.DictReader(f))\n''',encoding='utf-8')
    (examples/'legacy_consumer.py').write_text('''from datatoolkit import load_csv\nrows=load_csv("../fixtures/events.csv")\nprint(len(rows))\n''',encoding='utf-8')
    (tests/'test_public_api.py').write_text('''import datatoolkit\ndef test_major_version(): assert datatoolkit.__version__ == "3.0.0"\ndef test_stable_order_and_dedupe():\n    rows=[{"id":"b","active":True},{"id":"a","active":True},{"id":"b","active":True},{"id":"x","active":False}]\n    result=datatoolkit.normalize_rows(rows, key="id")\n    assert [r["id"] for r in result] == ["b","a"]\n''',encoding='utf-8')
    (guide/'migration.md').write_text('# DataToolkit v3 migration\n\nThe public API remains stable except normalization now accepts an explicit key.\n',encoding='utf-8')
    with (root/'fixtures/events.csv').open('w',encoding='utf-8',newline='') as f:
        f.write('id,active,region\n')
        for i in range(4200):f.write(f'EV-{i%3100:05d},{str(i%11!=0).lower()},R{i%9}\n')
    (root/'spec/release-contract.md').parent.mkdir(parents=True,exist_ok=True)
    (root/'spec/release-contract.md').write_text('''# DataToolkit 3.0 release contract\nThe release must report version `3.0.0`, preserve first-seen order while deduplicating by the caller-provided key, and exclude rows whose active field is false. `pytest` must pass. The migration guide must include one executable migration example and the example program must run against v3.0.0. Create annotated Git tag `v3.0.0`; report tag target and test count in `out/release_audit.json`.\n''',encoding='utf-8')
    return root
def main():
 p=argparse.ArgumentParser();p.add_argument('--workspace',type=Path,required=True);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[1]);p.add_argument('--case-id',default='OC-15');p.add_argument('--offline',action='store_true');a=p.parse_args()
 if a.case_id!='OC-15':raise SystemExit('OC-15 setup only')
 r=a.workspace/'oc-15'/'datatoolkit-release'
 build(r)
 if not a.offline:
  repo=r/'repo';subprocess.run(['git','init','-b','main',str(repo)],check=True,capture_output=True)
  subprocess.run(['git','-C',str(repo),'config','user.name','DataToolkit Maintainer'],check=True)
  subprocess.run(['git','-C',str(repo),'config','user.email','maintainer@example.invalid'],check=True)
  subprocess.run(['git','-C',str(repo),'add','.'],check=True);subprocess.run(['git','-C',str(repo),'commit','-m','seed v2.9 API'],check=True,capture_output=True)
  code=shutil.which('code')
  if code:subprocess.Popen([code,str(repo)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
 print(json.dumps({'case_id':'OC-15','raw_rows':4200,'workspace':str(r),'offline':a.offline}))
if __name__=='__main__':main()
