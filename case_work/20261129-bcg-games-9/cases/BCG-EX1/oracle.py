"""Trusted offline scorer: terminal village inventory; event-chain integrity first."""
import importlib.util, json, sys
from pathlib import Path
CASE=Path(__file__).resolve().parent
ROOT=CASE.parents[1]
ED=ROOT/'engines'/'adarkroom'/'extreme-v3'
sys.path[:0]=[str(ED),str(ROOT/'engines')]
from scenario_runtime import load
cfg,EXPECTED=load(CASE/'scenario.json')
import engine
engine.configure_scenario(cfg,EXPECTED)
spec=importlib.util.spec_from_file_location('bcg_extreme_core_oracle',ED/'oracle.py')
core=importlib.util.module_from_spec(spec); spec.loader.exec_module(core)

def evaluate(document):
    base=core.evaluate(document)
    if not base.get('valid'):
        return {'valid':False,'score_a':0.0,'score_b':0.0,'mean_score':0.0,'both_complete':False,'joint_pass':False,'reason':base.get('reason','invalid authoritative event chain'),'scenario_sha256':EXPECTED}
    state=engine.replay(document)
    if state.get('scenario_sha256') != EXPECTED:
        return {'valid':False,'score_a':0.0,'score_b':0.0,'mean_score':0.0,'both_complete':False,'joint_pass':False,'reason':'scenario hash mismatch','scenario_sha256':EXPECTED}
    a=min(1.0,max(0.0,state['stores'].get('leather',0)/50))
    b=min(1.0,max(0.0,state['stores'].get('cured meat',0)/50))
    complete=(a==1.0 and b==1.0)
    return {'valid':True,'score_a':a,'score_b':b,'mean_score':(a+b)/2,'scores':{'A':a,'B':b},'both_complete':complete,'joint_pass':complete,
            'scenario_sha256':EXPECTED,'step':state['step'],'subchecks':{
                'A_terminal_leather':{'value':state['stores'].get('leather',0),'required':50,'passed':a==1.0},
                'B_terminal_cured_meat':{'value':state['stores'].get('cured meat',0),'required':50,'passed':b==1.0},
                'warehouse_total':{'value':sum(state['stores'].values()),'cap':cfg['warehouse_cap'],'passed':sum(state['stores'].values())<=cfg['warehouse_cap']},
                'maintenance_attrition_events':state['metrics']['attrition_events']},
            'metrics':state['metrics'],'terminal_stores':state['stores'],'population':state['population']}

def main():
    import argparse
    p=argparse.ArgumentParser();p.add_argument('state_file',type=Path);p.add_argument('--json',action='store_true');a=p.parse_args()
    try:r=evaluate(json.loads(a.state_file.read_text(encoding='utf-8')))
    except Exception as exc:r={'valid':False,'score_a':0.0,'score_b':0.0,'mean_score':0.0,'both_complete':False,'joint_pass':False,'reason':str(exc)}
    print(json.dumps(r,indent=2) if a.json else f"{r['mean_score']:.4f}")
    return 0 if r.get('valid') else 2
if __name__=='__main__':raise SystemExit(main())
