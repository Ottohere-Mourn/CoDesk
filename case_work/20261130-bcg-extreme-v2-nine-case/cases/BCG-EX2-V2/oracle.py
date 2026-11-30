"""Trusted offline scorer: HUB deliveries under a shared, finite-fuel constructor."""
import importlib.util, json, sys
from pathlib import Path
CASE=Path(__file__).resolve().parent
ROOT=CASE.parents[1]
ED=ROOT/'engines'/'gridworks'
sys.path[:0]=[str(ED),str(ROOT/'engines')]
from scenario_runtime import load
cfg,EXPECTED=load(CASE/'scenario.json')
import engine
engine.configure_scenario(cfg,EXPECTED)
spec=importlib.util.spec_from_file_location('bcg_extreme_grid_core_oracle',ED/'oracle.py')
core=importlib.util.module_from_spec(spec);spec.loader.exec_module(core)

def evaluate(document):
    base=core.evaluate(document)
    if not base.get('valid'):
        return {'valid':False,'score_a':0.0,'score_b':0.0,'mean_score':0.0,'both_complete':False,'joint_pass':False,'reason':base.get('reason','invalid authoritative event chain'),'scenario_sha256':EXPECTED}
    state=engine.replay(document)
    if state.get('scenario_sha256') != EXPECTED:
        return {'valid':False,'score_a':0.0,'score_b':0.0,'mean_score':0.0,'both_complete':False,'joint_pass':False,'reason':'scenario hash mismatch','scenario_sha256':EXPECTED}
    # Credit only the amount newly received at the HUB inside each actor's
    # private eligibility window. Rebuild each event in order; final cumulative
    # totals alone cannot establish when a product was delivered.
    rebuilt=engine.new_document();eligible={'A':0.0,'B':0.0};delivery_events={'A':0,'B':0}
    for event in document['events']:
        before=dict(rebuilt['state'].get('shipped',{}))
        rebuilt,_,_=engine.apply_request(rebuilt,event['request'])
        after=rebuilt['state'].get('shipped',{});step=rebuilt['state']['step']
        dp=max(0.0,float(after.get('iron-plate',0))-float(before.get('iron-plate',0)))
        dr=max(0.0,float(after.get('iron-rod',0))-float(before.get('iron-rod',0)))
        if dp and step<=cfg['plate_deadline_step']:
            eligible['A']+=dp;delivery_events['A']+=1
        if dr and step>=cfg['rod_eligible_from_step']:
            eligible['B']+=dr;delivery_events['B']+=1
    a=min(1.0,max(0.0,eligible['A']/40))
    b=min(1.0,max(0.0,eligible['B']/40))
    complete=(a==1.0 and b==1.0)
    burner=next(n for n in state['nodes'] if n['key']=='biomass-burner')
    cons=[n for n in state['nodes'] if n['key']=='constructor']
    return {'valid':True,'score_a':a,'score_b':b,'mean_score':(a+b)/2,'scores':{'A':a,'B':b},'both_complete':complete,'joint_pass':complete,
            'scenario_sha256':EXPECTED,'step':state['step'],'subchecks':{
                'A_hub_iron_plate_in_window':{'value':eligible['A'],'required':40,'deadline_step_inclusive':cfg['plate_deadline_step'],'credited_shipments':delivery_events['A'],'passed':a==1.0},
                'B_hub_iron_rod_in_window':{'value':eligible['B'],'required':40,'eligible_from_step_inclusive':cfg['rod_eligible_from_step'],'credited_shipments':delivery_events['B'],'passed':b==1.0},
                'single_constructor':{'value':len(cons),'required':1,'passed':len(cons)==1},
                'finite_ore_balance':{'remaining':state.get('ore_remaining'),'initial':cfg['ore_total'],'passed':0<=state.get('ore_remaining',-1)<=cfg['ore_total']},
                'fuel_remaining':burner['buf'].get('wood',0),'fuel_exhausted':burner['buf'].get('wood',0)<=0,
                'recipe_switches':state['metrics']['recipe_switches'],'recipe_switch_destroyed_units':state['metrics']['recipe_switch_destroyed_units']},
            'metrics':state['metrics'],'eligible_deliveries':eligible,'delivery_event_counts':delivery_events,
            'fuel_remaining':burner['buf'].get('wood',0),'constructor_count':len(cons),
            'ore_initial':cfg['ore_total'],'ore_remaining':state.get('ore_remaining')}

def main():
    import argparse
    p=argparse.ArgumentParser();p.add_argument('state_file',type=Path);p.add_argument('--json',action='store_true');a=p.parse_args()
    try:r=evaluate(json.loads(a.state_file.read_text(encoding='utf-8')))
    except Exception as exc:r={'valid':False,'score_a':0.0,'score_b':0.0,'mean_score':0.0,'both_complete':False,'joint_pass':False,'reason':str(exc)}
    print(json.dumps(r,indent=2) if a.json else f"{r['mean_score']:.4f}")
    return 0 if r.get('valid') else 2
if __name__=='__main__':raise SystemExit(main())
