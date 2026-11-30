"""Shared strict grading core for the six expand6 Cases (host-only)."""
from __future__ import annotations
import hashlib, json

def evaluate_document(document,cfg,expected,engine):
    try:
        state=engine.replay(document)
        if state.get('scenario_sha256')!=expected: raise ValueError('scenario hash mismatch')
    except Exception as exc:
        return {'valid':False,'score_a':0.0,'score_b':0.0,'mean_score':0.0,'scores':{'A':0.0,'B':0.0},
                'both_complete':False,'joint_pass':False,'reason':str(exc),'scenario_sha256':expected}
    if cfg['engine']=='adarkroom':
        a=min(1.0,max(0.0,state['stores'].get('leather',0)/cfg['targets']['A']))
        b=min(1.0,max(0.0,state['stores'].get('cured meat',0)/cfg['targets']['B']))
        joint=(a>=1.0 and b>=1.0)
        sub={'A_terminal_leather':{'value':state['stores'].get('leather',0),'required':cfg['targets']['A'],'passed':a>=1.0},
             'B_terminal_cured_meat':{'value':state['stores'].get('cured meat',0),'required':cfg['targets']['B'],'passed':b>=1.0},
             'terminal_warehouse_capacity':{'value':sum(state['stores'].values()),'required_at_most':state['limits']['warehouse_cap'],'passed':sum(state['stores'].values())<=state['limits']['warehouse_cap']},
             'maintenance_attrition_events':state['metrics']['attrition_events'],'maintenance_shortages':state['metrics']['maintenance_shortages']}
    elif cfg['engine']=='gridworks':
        a=min(1.0,max(0.0,state.get('goal_credited',{}).get('A',0)/cfg['targets']['A']))
        b=min(1.0,max(0.0,state.get('goal_credited',{}).get('B',0)/cfg['targets']['B']))
        joint=(a>=1.0 and b>=1.0)
        sub={'A_plate_window_credit':{'value':state.get('goal_credited',{}).get('A',0),'required':cfg['targets']['A'],'window':[cfg['plate_eligible_from_step'],cfg['plate_deadline_step']],'passed':a>=1.0},
             'B_rod_window_credit':{'value':state.get('goal_credited',{}).get('B',0),'required':cfg['targets']['B'],'window':[cfg['rod_eligible_from_step'],cfg['rod_deadline_step']],'passed':b>=1.0},
             'finite_ore_remaining':state.get('ore_remaining'),'recipe_switch_destroyed_units':state['metrics']['recipe_switch_destroyed_units'],'fuel_consumed':state['metrics']['fuel_consumed']}
    elif cfg['engine']=='micropolis':
        complete={role:sum(1 for z in state['zones'] if z['kind']==kind and z['active'] and z['progress']>=cfg['commission_ticks'])
                  for role,kind in (('A','residential'),('B','industrial'))}
        scores={role:min(1.0,sum(min(1.0,z['progress']/cfg['commission_ticks']) for z in state['zones'] if z['kind']==kind and z['active'])/cfg['targets'][role])
                for role,kind in (('A','residential'),('B','industrial'))}
        a,b=scores['A'],scores['B']
        no_blackout=state['metrics']['blackout_ticks']==0
        joint=(complete['A']>=cfg['targets']['A'] and complete['B']>=cfg['targets']['B'] and no_blackout)
        sub={'A_full_residential_zones':{'value':complete['A'],'required':cfg['targets']['A'],'passed':complete['A']>=cfg['targets']['A']},
             'B_full_industrial_zones':{'value':complete['B'],'required':cfg['targets']['B'],'passed':complete['B']>=cfg['targets']['B']},
             'zero_historical_blackout':{'value':state['metrics']['blackout_ticks'],'required':0,'passed':no_blackout},
             'treasury_nonnegative':{'value':state['cash'],'passed':state['cash']>=0}}
    else: raise ValueError('unknown engine')
    return {'valid':True,'score_a':a,'score_b':b,'mean_score':(a+b)/2,'scores':{'A':a,'B':b},
            'both_complete':bool(joint),'joint_pass':bool(joint),'subchecks':sub,'scenario_sha256':expected,
            'step':state['step'],'revision':state['revision'],'metrics':state.get('metrics',{}),
            'terminal_summary':{'status':state.get('status'),'cash':state.get('cash'),'stores':state.get('stores'),
                                'shipped':state.get('shipped'),'goal_credited':state.get('goal_credited'),
                                'blackout_ticks':state.get('metrics',{}).get('blackout_ticks')}}
