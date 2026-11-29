"""Hard-pilot offline Oracle for BCG-05-Hard; validates replay before scoring."""
import copy, importlib.util, json, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
CASE=Path(__file__).resolve().parent
ENGINE_DIR=ROOT/'engines'/'gridworks'/'hard-v2'
sys.path.insert(0,str(ENGINE_DIR)); sys.path.insert(0,str(ROOT/'engines'))
from scenario_runtime import load
cfg,sha=load(CASE/'scenario.json')
EXPECTED='a01053398de2aec2d6b81e3ffad088d46517891a22ae149d774d04fb81df6edb'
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

def _reachable(nodes, wires, start, goal, kind, directed=False):
    graph={n['id']:set() for n in nodes}
    for w in wires:
        if w['kind'] != kind: continue
        a,b=w['a']['n'],w['b']['n']; graph.setdefault(a,set()).add(b)
        if not directed: graph.setdefault(b,set()).add(a)
    todo=[start]; seen=set()
    while todo:
        cur=todo.pop()
        if cur==goal: return True
        if cur in seen: continue
        seen.add(cur); todo.extend(graph.get(cur,())-seen)
    return False

def _terminal_line(state, recipe):
    nodes=state['nodes']; wires=state['wires']
    hubs=[n for n in nodes if n['key']=='the-hub']
    generators=[n for n in nodes if n['key']=='biomass-burner' and n.get('buf',{}).get('wood',0)>0]
    constructors=[n for n in nodes if n['key']=='constructor' and n.get('recipe')==recipe]
    for machine in constructors:
        powered=any(_reachable(nodes,wires,g['id'],machine['id'],'power') for g in generators)
        to_hub=any(_reachable(nodes,wires,machine['id'],hub['id'],'item',directed=True) for hub in hubs)
        if powered and to_hub: return True
    return False

def evaluate(document):
    state, base=_valid_replay(document)
    if state is None: return _invalid(base)
    goals={'A':('iron-plate',40),'B':('iron-rod',40)}; scores={}; checks={}
    for actor,(recipe,target) in goals.items():
        shipped=state['shipped'].get(recipe,0); delivery=min(1.0,max(0.0,shipped/target))
        coexist=_terminal_line(state,recipe)
        scores[actor]=0.70*delivery+0.30*float(coexist)
        checks[actor]={'cumulative_hub_shipped':shipped,'target':target,'delivery_fraction':delivery,
                       'terminal_constructor_present_powered_and_hub_connected':coexist}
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
