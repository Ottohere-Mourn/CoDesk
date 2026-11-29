#!/usr/bin/env python3
"""Offline hard-gate, tightened-score, witness and HTTP 429 regression tests."""
from __future__ import annotations
import json, subprocess, sys, unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
PACKAGE_ROOT=ROOT.parents[1]
ENGINE_ROOT=PACKAGE_ROOT/'engines'
CASE_ROOT=PACKAGE_ROOT/'cases'
if not ENGINE_ROOT.is_dir(): ENGINE_ROOT=ROOT/'deployment'/'authority-bundle'/'engines'
if not CASE_ROOT.is_dir(): CASE_ROOT=ROOT/'deployment'/'authority-bundle'/'cases'
WITNESS_ROOT=ROOT/'tests'/'witnesses'
sys.path.insert(0,str(ROOT/'scripts'))
from hard_gate import is_raid_hard_gate_failure

CASES={'BCG-01-Hard':110,'BCG-05-Hard':100,'BCG-09-Hard':85}

def py(code,*args,cwd=None):
    result=subprocess.run([sys.executable,'-B','-c',code,*map(str,args)],cwd=cwd,text=True,capture_output=True)
    if result.returncode:
        raise AssertionError(result.stdout+'\n'+result.stderr)
    return result.stdout

class HardPilotTests(unittest.TestCase):
    def test_joint_witnesses_fit_budgets_and_joint_pass(self):
        for cid,limit in CASES.items():
            case=CASE_ROOT/cid
            witness=WITNESS_ROOT/cid
            joint=json.loads((witness/'joint.state.json').read_text(encoding='utf-8'))
            a=json.loads((witness/'A-only.state.json').read_text(encoding='utf-8'))
            b=json.loads((witness/'B-only.state.json').read_text(encoding='utf-8'))
            self.assertLess(joint['state']['step'],limit)
            self.assertLess(limit,a['state']['step']+b['state']['step'])
            result=subprocess.run([sys.executable,'-B',str(case/'oracle.py'),str(witness/'joint.state.json'),'--json'],
                                  text=True,capture_output=True,check=True)
            grade=json.loads(result.stdout)
            self.assertEqual((grade['score_a'],grade['score_b'],grade['joint_pass']),(1.0,1.0,True),cid)
            self.assertEqual(grade['scenario_sha256'],json.loads((case/'scenario.json').read_text())['config_sha256'])
            tampered=json.loads(json.dumps(joint))
            tampered['events'][0]['hash']='f'*64
            temp=ROOT/'tests'/'tampered-state.json'
            try:
                temp.write_text(json.dumps(tampered),encoding='utf-8')
                bad=subprocess.run([sys.executable,'-B',str(case/'oracle.py'),str(temp),'--json'],text=True,capture_output=True)
                rejected=json.loads(bad.stdout)
                self.assertFalse(rejected['valid'],cid)
                self.assertEqual((rejected['score_a'],rejected['score_b'],rejected['joint_pass']),(0.0,0.0,False),cid)
            finally:
                temp.unlink(missing_ok=True)

    def test_terminal_coexistence_damage_reduces_score(self):
        for cid,action in (
            ('BCG-01-Hard',[{'type':'assign','from_job':'tanner','to_job':'hunter'},
                       {'type':'assign','from_job':'tanner','to_job':'hunter'}]),
            ('BCG-05-Hard',[{'type':'remove','node':12}]),
        ):
            case=CASE_ROOT/cid
            code=r'''
import json,runpy,sys
from pathlib import Path
case=Path(sys.argv[1]); actions=json.loads(sys.argv[2]); witness=Path(sys.argv[3])
module=runpy.run_path(str(case/'oracle.py')); engine=sys.modules['engine']
doc=json.loads(witness.read_text())
for i,action in enumerate(actions):
 req={'actor':'A','request_id':f'hard-negative-{i}','expected_revision':doc['state']['revision'],'action':action}
 doc,status,_=engine.apply_request(doc,req)
 if status!=200: raise SystemExit(f'negative action failed {status}')
grade=module['evaluate'](doc)
print(json.dumps(grade))
'''
            output=py(code,case,json.dumps(action),WITNESS_ROOT/cid/'joint.state.json',cwd=ROOT)
            grade=json.loads(output)
            self.assertTrue(grade['valid'],cid)
            self.assertLess(grade['score_a'],1.0,cid)
            self.assertFalse(grade['joint_pass'],cid)

    def test_micropolis_requires_two_individual_full_zones_and_zero_historical_blackout(self):
        case=CASE_ROOT/'BCG-09-Hard'
        code=r'''
import copy,importlib.util,json,sys
from pathlib import Path
case=Path(sys.argv[1]); witness=Path(sys.argv[2]); spec=importlib.util.spec_from_file_location('bcg09_oracle_test',case/'oracle.py')
module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
doc=json.loads(witness.read_text())
full=copy.deepcopy(doc['state'])
module._valid_replay=lambda _doc:(copy.deepcopy(full),{'valid':True})
module._ever_blackout=lambda _doc:False
grade=module.evaluate(doc)
assert grade['score_a']==1 and grade['score_b']==1 and grade['joint_pass']
partial=copy.deepcopy(full)
for z in partial['zones']: z['progress']=12
for kind in ('residential','industrial'):
 partial['zones'] += [{'id':100+i,'kind':kind,'progress':12,'active':True,'powered':True,'road_access':True} for i in range(2)]
module._valid_replay=lambda _doc:(copy.deepcopy(partial),{'valid':True})
grade=module.evaluate(doc)
assert grade['score_a']==0 and grade['score_b']==0 and not grade['joint_pass'],grade
module._valid_replay=lambda _doc:(copy.deepcopy(full),{'valid':True})
module._ever_blackout=lambda _doc:True
grade=module.evaluate(doc)
assert grade['score_a']==0.75 and grade['score_b']==0.75 and not grade['joint_pass'],grade
print(json.dumps({'two_full_zones_pass':True,'partial_zones_fail':True,'historical_blackout_deducts':True}))
'''
        result=json.loads(py(code,case,WITNESS_ROOT/'BCG-09-Hard'/'joint.state.json',cwd=ENGINE_ROOT/'micropolis'/'hard-v2'))
        self.assertTrue(result['partial_zones_fail'])

    def test_actor_cooldown_http_429_is_audited_and_not_a_step(self):
        for cid in CASES:
            case=CASE_ROOT/cid
            code=r'''
import json,runpy,sys,tempfile,threading,urllib.request,urllib.error
from pathlib import Path
case=Path(sys.argv[1]); runpy.run_path(str(case/'oracle.py')); engine=sys.modules['engine']
from scenario_runtime import load
cfg,sha=load(case/'scenario.json')
import server
with tempfile.TemporaryDirectory() as tmp:
 svc=server.LocalServer(0,Path(tmp)/'state.json',cfg)
 t=threading.Thread(target=svc.serve_forever,daemon=True); t.start()
 url=f'http://127.0.0.1:{svc.server_port}/api/action'
 def post(rev,rid):
  body=json.dumps({'actor':'A','request_id':rid,'expected_revision':rev,'action':{'type':'advance'}}).encode()
  req=urllib.request.Request(url,data=body,headers={'Content-Type':'application/json'},method='POST')
  try:
   with urllib.request.urlopen(req,timeout=3) as res:return res.status,json.loads(res.read())
  except urllib.error.HTTPError as exc:return exc.code,json.loads(exc.read())
 s1,r1=post(0,'rate-1'); s2,r2=post(0,'stale-rev'); s3,r3=post(1,'rate-2')
 assert s1==200,(s1,r1)
 assert s2==409,(s2,r2)
 assert s3==429,(s3,r3)
 assert 0<r3['retry_after_sec']<=1.5,r3
 assert r2['state']['step']==1 and r2['state']['revision']==1,r2
 assert r3['state']['step']==1 and r3['state']['revision']==1,r3
 state=json.loads((Path(tmp)/'state.json').read_text())
 assert state['state']['step']==1 and len(state['events'])==2,state
 assert state['events'][1]['http_status']==409 and state['events'][1]['accepted'] is False,state
 audit=[json.loads(line) for line in (Path(tmp)/'state.json.cooldown.jsonl').read_text().splitlines()]
 from cooldown import digest
 previous='0'*64
 for i,item in enumerate(audit,1):
  claimed=item.pop('hash'); assert item['seq']==i and item['previous_hash']==previous
  assert digest(item)==claimed; previous=claimed
  item['hash']=claimed
 assert [item['http_status'] for item in audit]==[409,429]
 assert all(item['actor']=='A' for item in audit)
 svc.shutdown(); svc.server_close(); t.join(2)
 print(json.dumps({'first_status':s1,'conflict_status':s2,'cooldown_status':s3,'retry_after_sec':r3['retry_after_sec'],'world_steps':1,'audit_hash_valid':True}))
'''
            engine=json.loads((case/'scenario.json').read_text())['engine']
            output=py(code,case,cwd=ENGINE_ROOT/engine/'hard-v2')
            result=json.loads(output);self.assertEqual(result['conflict_status'],409,cid);self.assertEqual(result['cooldown_status'],429,cid)
            self.assertEqual(result['world_steps'],1,cid)

    def test_raid_gate_is_structured_and_not_substring_based(self):
        self.assertFalse(is_raid_hard_gate_failure(marker_text='hard gate marker: RAID'))
        self.assertFalse(is_raid_hard_gate_failure(marker_text='FileNotFoundError /mnt/raid1/run/BCG-11/relay.raw'))
        receipt={'ok':True,'verified_by':'docker inspect','mounts':[
            {'destination':'/storage','type':'bind','rw':True,'source':'/mnt/raid1/batch/run/storage'},
            {'destination':'/vm-overlay','type':'bind','rw':True,'source':'/mnt/raid1/batch/run/overlay'}]}
        self.assertFalse(is_raid_hard_gate_failure(mount_receipt=receipt))
        self.assertTrue(is_raid_hard_gate_failure(error_code='GUEST_STORAGE_NOT_ON_RAID'))
        bad=dict(receipt);bad['mounts']=[dict(receipt['mounts'][0],source='/mnt/raid1backup/storage'),receipt['mounts'][1]]
        self.assertTrue(is_raid_hard_gate_failure(mount_receipt=bad))

if __name__=='__main__':unittest.main(verbosity=2)
