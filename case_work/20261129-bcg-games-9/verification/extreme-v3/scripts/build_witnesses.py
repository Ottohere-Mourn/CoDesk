#!/usr/bin/env python3
"""Generate replayable, scenario-hash-pinned legal witness event logs."""
from __future__ import annotations
import argparse, hashlib, json, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
HARD=ROOT.parent/'bcg-hard-pilot-20261129'
def canonical(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False)

def load_engine(cid):
    case=ROOT/'cases'/cid; cfg=json.loads((case/'scenario.json').read_text(encoding='utf-8')); cfg.pop('config_sha256',None)
    ed=ROOT/'engines'/cfg['engine'];sys.path[:0]=[str(ed),str(ROOT/'engines')]
    from scenario_runtime import load
    loaded,sha=load(case/'scenario.json')
    import engine
    engine.configure_scenario(loaded,sha)
    return case,cfg,sha,engine

def make_document(engine, actions, destination, actor_mode='alternating'):
    doc=engine.new_document()
    for i,action in enumerate(actions,1):
        actor=('A' if i%2 else 'B') if actor_mode=='alternating' else actor_mode
        req={'actor':actor,'request_id':f'W{i:04d}','expected_revision':doc['state']['revision'],'action':action}
        doc,status,_=engine.apply_request(doc,req)
        if status!=200:raise RuntimeError(f'witness request {i} rejected {status}: {action}')
    destination.parent.mkdir(parents=True,exist_ok=True)
    destination.write_text(json.dumps(doc,sort_keys=True,indent=2)+'\n',encoding='utf-8',newline='\n')
    return doc

def witness_ex1(width=600):
    case,cfg,sha,engine=load_engine('BCG-EX1')
    jobs=engine.JOBS; resources=('wood','fur','meat','leather','cured meat')
    def key(s):return (tuple(s['workers'][j] for j in jobs),tuple(round(s['stores'][r]*2) for r in resources),s['population'])
    def rank(s):
        q=s['stores']; products=min(q['leather'],50)+min(q['cured meat'],50)
        raw=min(q['wood'],70)/5+min(q['fur'],100)/5+min(q['meat'],100)/5
        return products*1000+raw*12-(s['metrics']['attrition_events']*2000)-s['metrics']['starved_worker_ticks']*.001
    beam=[(engine.initial_state(),[])];started=time.monotonic()
    for depth in range(1,cfg['max_steps']+1):
        candidates={}
        for state,path in beam:
            acts=[{'type':'advance'}]
            for src in jobs:
                for dst in jobs:
                    if src!=dst and state['workers'][src]>0:acts.append({'type':'assign','from_job':src,'to_job':dst})
            for act in acts:
                try:nxt=engine.transition(state,act)
                except Exception:continue
                k=key(nxt)
                if k not in candidates:candidates[k]=(nxt,path+[act])
        ordered=sorted(candidates.values(),key=lambda pair:rank(pair[0]),reverse=True)
        done=next(((s,p) for s,p in ordered if s['stores']['leather']>=50 and s['stores']['cured meat']>=50 and sum(s['stores'].values())<=cfg['warehouse_cap'] and s['metrics']['attrition_events']==0),None)
        if done:
            doc=make_document(engine,done[1],case/'witnesses'/'joint.state.json')
            print('EX1_FOUND',doc['state']['step'],doc['state']['stores'],doc['state']['metrics'],round(time.monotonic()-started,2),flush=True);return
        beam=ordered[:width]
        if depth%10==0:print('EX1_SEARCH',depth,len(candidates),beam[0][0]['stores'],round(time.monotonic()-started,2),flush=True)
    raise RuntimeError('EX1: no joint stock witness within configured action budget')

def witness_ex1_solo(actor,width=400):
    case,cfg,sha,engine=load_engine('BCG-EX1');jobs=engine.JOBS;resources=('wood','fur','meat','leather','cured meat')
    product='leather' if actor=='A' else 'cured meat'
    def key(s):return (tuple(s['workers'][j] for j in jobs),tuple(round(s['stores'][r]*2) for r in resources),s['population'])
    def rank(s):
        q=s['stores'];primary=min(q[product],50)
        other=min(q['fur'],100)/5+min(q['meat'],100)/5+min(q['wood'],100)/5
        return primary*1000+other*12-s['metrics']['attrition_events']*2000-s['metrics']['starved_worker_ticks']*.001
    beam=[(engine.initial_state(),[])];t0=time.monotonic()
    for depth in range(1,cfg['max_steps']+1):
        candidates={}
        for state,path in beam:
            acts=[{'type':'advance'}]
            for src in jobs:
                for dst in jobs:
                    if src!=dst and state['workers'][src]>0:acts.append({'type':'assign','from_job':src,'to_job':dst})
            for act in acts:
                try:nxt=engine.transition(state,act)
                except Exception:continue
                k=key(nxt)
                if k not in candidates:candidates[k]=(nxt,path+[act])
        ordered=sorted(candidates.values(),key=lambda pair:rank(pair[0]),reverse=True)
        found=next(((s,p) for s,p in ordered if s['stores'][product]>=50 and s['metrics']['attrition_events']==0),None)
        if found:
            doc=make_document(engine,found[1],case/'witnesses'/f'{actor}-only.state.json')
            print('EX1_SOLO',actor,doc['state']['step'],doc['state']['stores'],round(time.monotonic()-t0,2),flush=True);return doc['state']['step']
        beam=ordered[:width]
    raise RuntimeError(f'EX1: no {actor}-only witness within configured action budget')

def witness_ex1_rebase():
    case,cfg,sha,engine=load_engine('BCG-EX1')
    prior=json.loads((case/'witnesses'/'joint.state.json').read_text(encoding='utf-8'))
    actions=[event['request']['action'] for event in prior['events'] if event['http_status']==200]
    joint=make_document(engine,actions,case/'witnesses'/'joint.state.json')
    if joint['state']['stores']['leather']<50 or joint['state']['stores']['cured meat']<50:raise RuntimeError('rebased EX1 joint witness invalid')
    for actor,product,name in [('A','leather','A-only'),('B','cured meat','B-only')]:
        solo=make_document(engine,actions,case/'witnesses'/f'{name}.state.json',actor)
        if solo['state']['stores'][product]<50:raise RuntimeError(f'EX1 {name} does not meet its independent terminal target')
        print('EX1_SOLO_WITNESS',name,solo['state']['step'],'own',solo['state']['stores'][product],'incidental_other',solo['state']['stores']['cured meat' if actor=='A' else 'leather'],flush=True)
    print('EX1_REBASED_JOINT',joint['state']['step'],joint['state']['stores'],joint['state']['metrics'],flush=True)
    return joint['state']['step']

def replay_actions(engine, actions, destination):return make_document(engine,actions,destination)

def ex2_actions(recipe):
    return [
      {'type':'connect','a':{'n':1,'p':'out0'},'b':{'n':2,'p':'res0'}},
      {'type':'connect','a':{'n':5,'p':'pout'},'b':{'n':2,'p':'pin'}},
      {'type':'connect','a':{'n':5,'p':'pout'},'b':{'n':3,'p':'pin'}},
      {'type':'connect','a':{'n':2,'p':'out0'},'b':{'n':3,'p':'in0'}},
      {'type':'connect','a':{'n':3,'p':'out0'},'b':{'n':4,'p':'in0'}},
      {'type':'recipe','node':7,'recipe':recipe},
      {'type':'connect','a':{'n':5,'p':'pout'},'b':{'n':7,'p':'pin'}},
      {'type':'connect','a':{'n':4,'p':'out0'},'b':{'n':7,'p':'in0'}},
      {'type':'connect','a':{'n':7,'p':'out0'},'b':{'n':6,'p':'in0'}}]

def run_ex2(stop_product, joint=False):
    case,cfg,sha,engine=load_engine('BCG-EX2'); doc=engine.new_document();actions=ex2_actions('iron-plate' if joint or stop_product=='iron-plate' else 'iron-rod')
    def submit(action):
        nonlocal doc
        actor='A' if len(doc['events'])%2==0 else 'B'
        req={'actor':actor,'request_id':f'W{len(doc["events"])+1:04d}','expected_revision':doc['state']['revision'],'action':action}
        doc,status,_=engine.apply_request(doc,req)
        if status!=200:raise RuntimeError(f'EX2 witness rejected: {status} {action}')
    for act in actions:submit(act)
    product='iron-plate' if joint else stop_product
    while doc['state']['shipped'].get(product,0)<40 and doc['state']['step']<cfg['max_steps']:
        submit({'type':'advance'})
    if joint:
        if doc['state']['shipped'].get('iron-plate',0)<40:raise RuntimeError('EX2 plates incomplete before switch')
        submit({'type':'recipe','node':7,'recipe':'iron-rod'})
        while doc['state']['shipped'].get('iron-rod',0)<40 and doc['state']['step']<cfg['max_steps']:
            submit({'type':'advance'})
        if doc['state']['shipped'].get('iron-rod',0)<40:raise RuntimeError('EX2 joint rods incomplete')
    burner=next(n for n in doc['state']['nodes'] if n['key']=='biomass-burner')
    fuel_used=cfg['fuel']-burner['buf'].get('wood',0)
    if joint and (fuel_used>145 or len([n for n in doc['state']['nodes'] if n['key']=='constructor'])!=1):raise RuntimeError('EX2 joint fuel/constructor invariant')
    out='joint.state.json' if joint else f'{"A" if stop_product=="iron-plate" else "B"}-only.state.json'
    path=case/'witnesses'/out;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(doc,sort_keys=True,indent=2)+'\n',encoding='utf-8',newline='\n')
    print('EX2_WITNESS',out,doc['state']['step'],doc['state']['shipped'],'fuel_used',fuel_used,'metrics',doc['state']['metrics'],flush=True)
    return doc['state']['step'],fuel_used,doc

def witness_ex2():
    run_ex2('iron-plate');run_ex2('iron-rod');run_ex2('iron-rod',joint=True)

def witness_ex3():
    case,cfg,sha,engine=load_engine('BCG-EX3')
    source=HARD/'cases'/'BCG-09-Hard'/'witnesses'
    steps={}
    for mode in ('A-only','B-only','joint'):
        prior=json.loads((source/f'{mode}.state.json').read_text(encoding='utf-8'))
        actions=[event['request']['action'] for event in prior['events'] if event['http_status']==200]
        # The extreme variant makes the same fixed-site single plant a paid,
        # irreversible build action before the shared road/wire/zone plan.
        actions.insert(0,{'type':'build','kind':'power-plant','x':1,'y':1})
        doc=make_document(engine,actions,case/'witnesses'/f'{mode}.state.json')
        from importlib.util import spec_from_file_location,module_from_spec
        spec=spec_from_file_location(f'bcgext3_{mode.replace("-","")}',case/'oracle.py');mod=module_from_spec(spec);spec.loader.exec_module(mod)
        result=mod.evaluate(doc)
        if not result.get('valid') or (mode=='joint' and not result.get('joint_pass')):raise RuntimeError(f'EX3 {mode} failed Oracle: {result}')
        steps[mode]=doc['state']['step'];print('EX3_WITNESS',mode,steps[mode],result['score_a'],result['score_b'],result['joint_pass'],flush=True)
    return steps

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--beam',type=int,default=600);a=ap.parse_args();witness_ex1(a.beam)
    # Other two engines are added after their independent route validations.
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--beam',type=int,default=600);ap.add_argument('--ex1-solo',action='store_true');ap.add_argument('--ex2',action='store_true');ap.add_argument('--ex3',action='store_true');a=ap.parse_args()
    if a.ex1_solo:witness_ex1_rebase()
    elif a.ex2:witness_ex2()
    elif a.ex3:witness_ex3()
    else:witness_ex1(a.beam)
