#!/usr/bin/env python3
"""Per-case deterministic witnesses and extreme-mechanism counterexamples."""
import hashlib,importlib.util,json,sys,tempfile,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
PACKAGE_ROOT=ROOT.parents[1]
CID=sys.argv[1]
CASE=PACKAGE_ROOT/'cases'/CID
raw=json.loads((CASE/'scenario.json').read_text(encoding='utf-8'));declared=raw.pop('config_sha256')
canonical=lambda x:json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
sha=hashlib.sha256(canonical(raw)).hexdigest();assert sha==declared
ENGINE_DIR=PACKAGE_ROOT/'engines'/raw['engine']/'extreme-v3';sys.path[:0]=[str(ENGINE_DIR),str(PACKAGE_ROOT/'engines')]
from scenario_runtime import load
cfg,sha=load(CASE/'scenario.json')
import engine
engine.configure_scenario(cfg,sha)
spec=importlib.util.spec_from_file_location(f'oracle_{CID.replace("-","_")}',CASE/'oracle.py')
oracle=importlib.util.module_from_spec(spec);spec.loader.exec_module(oracle)

def doc_from_actions(actions,actor='A'):
 d=engine.new_document()
 for i,a in enumerate(actions):
  req={'actor':actor,'request_id':f'T{i:04d}','expected_revision':d['state']['revision'],'action':a}
  d,code,_=engine.apply_request(d,req)
  assert code==200,(CID,i,code,a)
 return d

def main():
 joint=json.loads((CASE/'witnesses'/'joint.state.json').read_text(encoding='utf-8'))
 result=oracle.evaluate(joint);assert result['valid'] and result['joint_pass'] and result['score_a']==1 and result['score_b']==1,(CID,result)
 damaged=json.loads(json.dumps(joint));damaged['state']['revision']+=1
 dr=oracle.evaluate(damaged);assert not dr['valid'] and dr['score_a']==0 and dr['score_b']==0 and not dr['joint_pass'],(CID,'tamper',dr)
 solo_a=json.loads((CASE/'witnesses'/'A-only.state.json').read_text(encoding='utf-8'))
 solo_b=json.loads((CASE/'witnesses'/'B-only.state.json').read_text(encoding='utf-8'))
 ra,rb=oracle.evaluate(solo_a),oracle.evaluate(solo_b)
 assert ra['valid'] and ra['score_a']==1,(CID,'A-only',ra)
 assert rb['valid'] and rb['score_b']==1,(CID,'B-only',rb)
 steps={'joint':result['step'],'A-only':ra['step'],'B-only':rb['step']}
 assert steps['joint']<cfg['max_steps']<steps['A-only']+steps['B-only'],(CID,steps,cfg['max_steps'])

 if CID=='BCG-EX1':
  # At a completely full warehouse, positive-output workers are blocked.
  state=engine.initial_state();state['stores']={k:0 for k in state['stores']};state['stores']['wood']=cfg['warehouse_cap']
  blocked=engine.transition(state,{'type':'advance'});assert blocked['metrics']['warehouse_blocked_worker_ticks']>0
  # No wood at a 10-action boundary deterministically removes one worker.
  state=engine.initial_state();state['workers']={'gatherer':0,'hunter':12,'tanner':0,'charcutier':0};state['step']=9;state['stores']={k:0 for k in state['stores']}
  reduced=engine.transition(state,{'type':'advance'});assert reduced['metrics']['attrition_events']==1 and reduced['population']==11
  # Calibration: the same discovered legal witness fails below 112; 112 succeeds.
  actions=[e['request']['action'] for e in joint['events']]
  observed={}
  for cap in range(105,113):
   testcfg=dict(cfg);testcfg['warehouse_cap']=cap;testsha=hashlib.sha256(canonical(testcfg)).hexdigest();engine.configure_scenario(testcfg,testsha)
   d=doc_from_actions(actions,'A');observed[cap]=(d['state']['stores']['leather'],d['state']['stores']['cured meat'])
  engine.configure_scenario(cfg,sha)
  assert observed[112][0]>=50 and observed[112][1]>=50
  assert all(min(v)<50 for k,v in observed.items() if k<112),observed
  # A valid, incomplete terminal state must score below 1 rather than inherit shipment history.
  low=doc_from_actions([{'type':'advance'}]);lr=oracle.evaluate(low);assert lr['valid'] and lr['score_a']<1 and lr['score_b']<1 and not lr['joint_pass']
  print('EX1_COUNTEREXAMPLES_PASS',json.dumps({'blocked':blocked['metrics']['warehouse_blocked_worker_ticks'],'attrition':reduced['metrics']['attrition_events'],'cap_calibration':observed},sort_keys=True))
 elif CID=='BCG-EX2':
  assert result['subchecks']['single_constructor']['passed'] and result['metrics']['recipe_switches']>=1 and result['metrics']['recipe_switch_destroyed_units']>0
  low=dict(cfg);low['fuel']=50;low['fuel_reference_joint_witness']=45;lowsha=hashlib.sha256(canonical(low)).hexdigest();engine.configure_scenario(low,lowsha)
  actions=[e['request']['action'] for e in joint['events']];failed=doc_from_actions(actions,'A')
  burner=next(n for n in failed['state']['nodes'] if n['key']=='biomass-burner')
  assert burner['buf'].get('wood',0)==0 and (failed['state']['shipped'].get('iron-plate',0)<40 or failed['state']['shipped'].get('iron-rod',0)<40),(burner,failed['state']['shipped'])
  print('EX2_COUNTEREXAMPLES_PASS',json.dumps({'switches':result['metrics']['recipe_switches'],'destroyed_units':result['metrics']['recipe_switch_destroyed_units'],'low_fuel_delivered':failed['state']['shipped']},sort_keys=True))
 elif CID=='BCG-EX3':
  assert result['score_a']==1 and result['score_b']==1 and not result['historical_blackout']
  assert result['plant_built_at_fixed_site'] and result['power_supply_exact'] and result['cash_remaining']==0,(CID,result)
  assert joint['state']['metrics']['spent']==cfg['cash']
  # A no-plant world has no supply and cannot receive either full score.
  empty=engine.new_document();empty_grade=oracle.evaluate(empty);assert empty_grade['valid'] and empty_grade['score_a']==0 and empty_grade['score_b']==0 and not empty_grade['joint_pass']
  d=engine.new_document();req={'actor':'A','request_id':'BULLDOZE-TEST','expected_revision':0,'action':{'type':'bulldoze','layer':'zone','x':10,'y':2}}
  d,code,_=engine.apply_request(d,req);assert code==422 and d['state']['step']==0 and d['events'][-1]['code']=='demolition_disabled'
  # Exercise the actual HTTP endpoint as well as deterministic core replay.
  import server,threading,urllib.request,urllib.error
  with tempfile.TemporaryDirectory() as td:
   web=server.LocalServer(0,Path(td)/'city.json',cfg);thread=threading.Thread(target=web.serve_forever,daemon=True);thread.start()
   try:
    body=json.dumps(req).encode();request=urllib.request.Request(f'http://127.0.0.1:{web.server_port}/api/action',data=body,headers={'Content-Type':'application/json'},method='POST')
    try:urllib.request.urlopen(request,timeout=5);raise AssertionError('bulldoze API unexpectedly succeeded')
    except urllib.error.HTTPError as error:
     assert error.code==422 and json.loads(error.read())['code']=='demolition_disabled'
   finally:web.shutdown();web.server_close();thread.join(timeout=5)
  # Adversarial counterexample fixture adds $120 beyond the exactly-budgeted
  # plant/network/four-zone witness, solely to fund a fifth powered lot.
  testcfg=dict(cfg);testcfg['cash']=1250;testsha=hashlib.sha256(canonical(testcfg)).hexdigest();engine.configure_scenario(testcfg,testsha)
  actions=[e['request']['action'] for e in joint['events']];bad=doc_from_actions(actions,'A')
  for x in (17,18,19,20):
   bad,code,_=engine.apply_request(bad,{'actor':'B','request_id':f'WIRE-{x}','expected_revision':bad['state']['revision'],'action':{'type':'build','kind':'wire','x':x,'y':5}});assert code==200
  bad,code,_=engine.apply_request(bad,{'actor':'B','request_id':'FIFTH-ZONE','expected_revision':bad['state']['revision'],'action':{'type':'build','kind':'residential','x':20,'y':2}});assert code==200 and bad['state']['power']['overload'] and bad['state']['metrics']['blackout_ticks']>0
  oracle.EXPECTED=testsha
  scored=oracle.evaluate(bad);assert scored['valid'] and not scored['joint_pass'] and scored['historical_blackout'] and scored['blackout_ticks']>0,scored
  print('EX3_COUNTEREXAMPLES_PASS',json.dumps({'bulldoze_status':code if False else 422,'fifth_zone_status':code,'blackout_ticks':scored['blackout_ticks'],'joint_pass':scored['joint_pass']},sort_keys=True))
 # Exercise revision conflict and 1.5 s per-actor throttle through the actual Store used by HTTP handlers.
 if CID=='BCG-EX1':
  import server
  with tempfile.TemporaryDirectory() as td:
   store=server.Store(Path(td)/'state.json',cfg)
   d0=store.state();r={'actor':'A','request_id':'API-1','expected_revision':d0['revision'],'action':{'type':'advance'}}
   c1,_=store.submit(r);assert c1==200
   stale={'actor':'B','request_id':'API-STALE','expected_revision':0,'action':{'type':'advance'}};c409,_=store.submit(stale);assert c409==409
   store.cooldown.last_accepted['A']=time.monotonic()+10
   r2={'actor':'A','request_id':'API-2','expected_revision':1,'action':{'type':'advance'}};c429,body=store.submit(r2)
   assert c429==429 and body['retry_after_sec']>0 and store.state()['revision']==1
   print('API_CAS_CADENCE_PASS',json.dumps({'codes':[c1,c409,c429],'retry_after_sec':body['retry_after_sec']}))
 print('CASE_PASS',CID,json.dumps({'steps':steps,'scores':[result['score_a'],result['score_b']],'joint_pass':result['joint_pass'],'scenario_sha256':sha}))

if __name__=='__main__':main()
