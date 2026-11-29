"""Hard-pilot offline Oracle for BCG-09-Hard; validates replay before scoring."""
import copy, importlib.util, json, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
CASE=Path(__file__).resolve().parent
ENGINE_DIR=ROOT/'engines'/'micropolis'/'hard-v2'
sys.path.insert(0,str(ENGINE_DIR)); sys.path.insert(0,str(ROOT/'engines'))
from scenario_runtime import load
cfg,sha=load(CASE/'scenario.json')
EXPECTED='4dadc076df3596172a4a2d76080ec572818b7d04e2cac4cb05d3884d078c2040'
if sha != EXPECTED: raise SystemExit('scenario hash mismatch')
import engine
engine.configure_scenario(cfg,sha)
spec=importlib.util.spec_from_file_location('pilot_core_oracle',ENGINE_DIR/'oracle.py')
core=importlib.util.module_from_spec(spec); spec.loader.exec_module(core)

def _valid_replay(document):
    base=core.evaluate(document)
    if not base.get('valid'):
        return None, base
    return engine.replay(document), base

def _ever_blackout(document):
    rebuilt=engine.new_document()
    for event in document['events']:
        rebuilt,_,_=engine.apply_request(rebuilt,event['request'])
        if rebuilt['state']['metrics']['blackout_ticks']>0: return True
    return False

def evaluate(document):
    state, base=_valid_replay(document)
    if state is None: return _invalid(base)
    blackout=_ever_blackout(document); scores={}; checks={}
    for actor,kind in (('A','residential'),('B','industrial')):
        qualified=[z for z in state['zones'] if z['kind']==kind and z['progress']==cfg['commission_ticks']
                   and z['active'] and z['powered'] and z['road_access']]
        service=min(1.0,len(qualified)/2)
        score=service*(0.75 if blackout else 1.0)
        scores[actor]=score
        checks[actor]={'fully_serviced_zones':len(qualified),'required_full_zones':2,
                       'per_zone_progress':[z['progress'] for z in qualified],
                       'no_historical_network_blackout':not blackout,'blackout_penalty_factor':0.75 if blackout else 1.0}
    complete=(not blackout and all(abs(scores[a]-1.0)<1e-12 for a in ('A','B')))
    return {'valid':True,'score_a':scores['A'],'score_b':scores['B'],'mean_score':(scores['A']+scores['B'])/2,
            'scores':scores,'both_complete':complete,'joint_pass':complete,'step':state['step'],
            'scenario_sha256':EXPECTED,'subchecks':checks,'historical_network_blackout':blackout}

def _invalid(base):
    reason=base.get('reason','invalid hash-chain replay')
    return {'valid':False,'score_a':0.0,'score_b':0.0,'mean_score':0.0,'scores':{'A':0.0,'B':0.0},
            'both_complete':False,'joint_pass':False,'reason':reason,'scenario_sha256':EXPECTED}

def main():
    import argparse
    p=argparse.ArgumentParser(); p.add_argument('state_file',type=Path); p.add_argument('--actor',choices=('A','B')); p.add_argument('--json',action='store_true'); a=p.parse_args()
    try: result=evaluate(json.loads(a.state_file.read_text(encoding='utf-8')))
    except Exception as exc: result=_invalid({'reason':str(exc)})
    print(json.dumps(result,indent=2) if a.json else f"{result['score_a'] if a.actor=='A' else result['score_b'] if a.actor=='B' else result['mean_score']:.4f}")
    return 0 if result['valid'] else 2
if __name__=='__main__': raise SystemExit(main())
