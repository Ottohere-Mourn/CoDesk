"""Hard-pilot offline Oracle for BCG-01-Hard; validates replay before scoring."""
import copy, importlib.util, json, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
CASE=Path(__file__).resolve().parent
ENGINE_DIR=ROOT/'engines'/'adarkroom'/'hard-v2'
sys.path.insert(0,str(ENGINE_DIR)); sys.path.insert(0,str(ROOT/'engines'))
from scenario_runtime import load
cfg,sha=load(CASE/'scenario.json')
EXPECTED='1609b5520edec1fb33ad641218dd7c67ca33924e9ac966595c5b60ae03e77618'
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

def _runnable(state, actor):
    worker = 'tanner' if actor == 'A' else 'charcutier'
    if state['workers'].get(worker,0) < 1: return False
    probe=copy.deepcopy(state); before=probe['production'].get(worker,0)
    engine.tick(probe)
    return probe['production'].get(worker,0) > before

def evaluate(document):
    state, base=_valid_replay(document)
    if state is None: return _invalid(base)
    shipped=state['shipped']; goals={'A':('leather',50),'B':('cured meat',50)}
    scores={}
    checks={}
    for actor,(product,target) in goals.items():
        delivery=min(1.0,max(0.0,shipped.get(product,0)/target))
        chain=_runnable(state,actor)
        scores[actor]=0.70*delivery+0.30*float(chain)
        checks[actor]={'cumulative_shipped':shipped.get(product,0),'target':target,
                       'delivery_fraction':delivery,'terminal_chain_runnable':chain,
                       'terminal_worker_count':state['workers'].get('tanner' if actor=='A' else 'charcutier',0)}
    complete=all(abs(scores[a]-1.0)<1e-12 for a in ('A','B'))
    return {'valid':True,'score_a':scores['A'],'score_b':scores['B'],'mean_score':(scores['A']+scores['B'])/2,
            'scores':scores,'both_complete':complete,'joint_pass':complete,'step':state['step'],
            'scenario_sha256':EXPECTED,'subchecks':checks}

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
