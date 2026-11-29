"""Trusted offline scorer: full-sized services and zero historical blackout."""
import importlib.util,json,sys
from pathlib import Path
CASE=Path(__file__).resolve().parent
ROOT=CASE.parents[1]
ED=ROOT/'engines'/'micropolis'/'extreme-v3'
sys.path[:0]=[str(ED),str(ROOT/'engines')]
from scenario_runtime import load
cfg,EXPECTED=load(CASE/'scenario.json')
import engine
engine.configure_scenario(cfg,EXPECTED)
spec=importlib.util.spec_from_file_location('bcg_extreme_city_core_oracle',ED/'oracle.py')
core=importlib.util.module_from_spec(spec);spec.loader.exec_module(core)

def evaluate(document):
    base=core.evaluate(document)
    if not base.get('valid'):
        return {'valid':False,'score_a':0.0,'score_b':0.0,'mean_score':0.0,'both_complete':False,'joint_pass':False,'reason':base.get('reason','invalid authoritative event chain'),'scenario_sha256':EXPECTED}
    state=engine.replay(document)
    if state.get('scenario_sha256') != EXPECTED:
        return {'valid':False,'score_a':0.0,'score_b':0.0,'mean_score':0.0,'both_complete':False,'joint_pass':False,'reason':'scenario hash mismatch','scenario_sha256':EXPECTED}
    # Rebuild every accepted and rejected action to inspect event-time overload, not only final city state.
    rebuilt=engine.new_document();historical_blackout=False;demolition_422=0
    for event in document['events']:
        req=event['request'];rebuilt,code,_=engine.apply_request(rebuilt,req)
        if code==422 and req['action'].get('type')=='bulldoze':demolition_422+=1
        if code==200 and rebuilt['state']['power']['overload']:historical_blackout=True
    scores={}
    details={}
    plant_ok=state.get('plant')=={'x':1,'y':1,'power':cfg['power']}
    supply_ok=state['power'].get('supply')==cfg['power']
    for actor,kind in (('A','residential'),('B','industrial')):
        qualified=[z for z in state['zones'] if z['kind']==kind and z['progress']==18 and z['active'] and z['powered'] and z['road_access']]
        scores[actor]=min(1.0,len(qualified)/2)*(0.75 if historical_blackout else 1.0)
        details[actor]={'full_zones':len(qualified),'required':2,'zero_historical_blackout':not historical_blackout,'passed':scores[actor]==1.0}
    complete=plant_ok and supply_ok and not historical_blackout and scores['A']==1.0 and scores['B']==1.0
    return {'valid':True,'score_a':scores['A'],'score_b':scores['B'],'mean_score':(scores['A']+scores['B'])/2,'scores':scores,'both_complete':complete,'joint_pass':complete,
            'scenario_sha256':EXPECTED,'step':state['step'],'subchecks':details,'plant_built_at_fixed_site':plant_ok,'power_supply_exact':supply_ok,'historical_blackout':historical_blackout,
            'blackout_ticks':state['metrics']['blackout_ticks'],'demolition_http_422_count':demolition_422,'cash_remaining':state['cash']}

def main():
    import argparse
    p=argparse.ArgumentParser();p.add_argument('state_file',type=Path);p.add_argument('--json',action='store_true');a=p.parse_args()
    try:r=evaluate(json.loads(a.state_file.read_text(encoding='utf-8')))
    except Exception as exc:r={'valid':False,'score_a':0.0,'score_b':0.0,'mean_score':0.0,'both_complete':False,'joint_pass':False,'reason':str(exc)}
    print(json.dumps(r,indent=2) if a.json else f"{r['mean_score']:.4f}")
    return 0 if r.get('valid') else 2
if __name__=='__main__':raise SystemExit(main())
