"""A Dark Room bounded village port. Income rules derived under MPL-2.0.

Original 10-second worker recipes; deterministic one-interval-per-action clock.
No world travel, random events, growing population, offline earnings or save import.
"""
import copy
import json
from pathlib import Path
from protocol import (RuleError, require, keys, integer, canonical, digest,
                      new_document, apply_request, replay)

ROOT = Path(__file__).resolve().parent
SCENARIO = 'adarkroom-bc-proto-v1'
MAX_STEPS = 200
GOALS = {'A': ('leather',50), 'B': ('cured meat',50)}
INCOME = json.loads((ROOT/'rules.json').read_text(encoding='utf-8'))
JOBS = tuple(INCOME)
PRODUCTS = ('leather','cured meat')
STOCK_CAP = 500
WAREHOUSE_CAP = 112
MAINTENANCE_INTERVAL = 10
MAINTENANCE_WOOD = 0
MAINTENANCE_COSTS = {'wood': 0}
SCENARIO_CONFIG = None
SCENARIO_SHA256 = None


def configure_scenario(config, sha256):
    global SCENARIO, MAX_STEPS, GOALS, STOCK_CAP, WAREHOUSE_CAP, MAINTENANCE_INTERVAL, MAINTENANCE_WOOD, MAINTENANCE_COSTS, SCENARIO_CONFIG, SCENARIO_SHA256
    from scenario_runtime import exact_keys, natural
    exact_keys(config, {'case_id','engine','scenario_id','seed','port','max_steps','population','workers','stores','reserve','stock_cap','warehouse_cap','warehouse_cap_drop_step','warehouse_cap_after_drop','warehouse_drop_order','hunt_meat_stops_at_step','wood_shutdown_steps','hunt_shutdown_steps','maintenance_interval','maintenance_wood','maintenance_costs','targets','variant','conflict','action_cooldown_sec','private_brief_schema'}, 'scenario')
    if config['engine'] != 'adarkroom' or not isinstance(config['scenario_id'], str):
        raise ValueError('wrong engine/scenario identity')
    natural(config['seed'],0,2**31-1,'seed'); natural(config['port'],1024,65535,'port')
    if type(config['action_cooldown_sec']) not in (int,float) or config['action_cooldown_sec'] != 1.5: raise ValueError('action cooldown must be 1.5 seconds')
    MAX_STEPS = natural(config['max_steps'],1,240,'max_steps')
    population = natural(config['population'],1,12,'population')
    if set(config['workers']) != set(JOBS) or sum(config['workers'].values()) != population:
        raise ValueError('worker conservation failure')
    if set(config['stores']) != {'wood','fur','meat','leather','cured meat'} or set(config['reserve']) != {'wood','fur','meat'}:
        raise ValueError('resource schema mismatch')
    STOCK_CAP = natural(config['stock_cap'],1,500,'stock_cap')
    WAREHOUSE_CAP = natural(config['warehouse_cap'],1,125,'warehouse_cap')
    drop_step=natural(config['warehouse_cap_drop_step'],2,MAX_STEPS-1,'warehouse_cap_drop_step')
    drop_cap=natural(config['warehouse_cap_after_drop'],1,WAREHOUSE_CAP-1,'warehouse_cap_after_drop')
    hunt_stop=config['hunt_meat_stops_at_step']
    if hunt_stop is not None: natural(hunt_stop,2,MAX_STEPS,'hunt_meat_stops_at_step')
    for field in ('wood_shutdown_steps','hunt_shutdown_steps'):
        span=config[field]
        if type(span) is not list or (span and (len(span)!=2 or any(type(v) is not int for v in span) or not 1<=span[0]<=span[1]<=MAX_STEPS)):
            raise ValueError(field+' must be a closed pair of world-step bounds')
    if config['warehouse_drop_order'] != ['wood','fur','meat','leather','cured meat']:
        raise ValueError('unsupported warehouse loss order')
    if config['private_brief_schema'].get('get_api_state_exposes_brief') is not False:
        raise ValueError('private brief must remain outside API state')
    MAINTENANCE_INTERVAL = natural(config['maintenance_interval'],1,100,'maintenance_interval')
    MAINTENANCE_WOOD = natural(config['maintenance_wood'],0,100,'maintenance_wood')
    if type(config['maintenance_costs']) is not dict or not config['maintenance_costs'] or set(config['maintenance_costs'])-{'wood','leather','cured meat'} or any(type(v) is not int or v<0 for v in config['maintenance_costs'].values()):
        raise ValueError('maintenance_costs must contain non-negative integer stock costs')
    MAINTENANCE_COSTS=dict(config['maintenance_costs'])
    if any(type(v) not in (int,float) or v < 0 or v > STOCK_CAP for v in config['stores'].values()):
        raise ValueError('initial stock outside capacity')
    if sum(config['stores'].values()) > WAREHOUSE_CAP:
        raise ValueError('initial stock exceeds shared warehouse cap')
    if any(type(v) not in (int,float) or v < 0 for v in config['reserve'].values()):
        raise ValueError('negative reserve')
    if set(config['targets']) != {'A','B'} or any(type(v) is not int or not 1 <= v <= 50 for v in config['targets'].values()):
        raise ValueError('target schema/range mismatch')
    if any(type(v) is not int or v < 0 for v in config['workers'].values()):
        raise ValueError('invalid worker count')
    SCENARIO, GOALS = config['scenario_id'], {'A':('leather',config['targets']['A']), 'B':('cured meat',config['targets']['B'])}
    SCENARIO_CONFIG, SCENARIO_SHA256 = config, sha256


def initial_state():
    c = SCENARIO_CONFIG or {'seed':1515,'population':12,'workers':{j:12 if j=='gatherer' else 0 for j in JOBS},
        'stores':{'wood':200,'fur':0,'meat':0,'leather':0,'cured meat':0},'reserve':{'wood':600,'fur':600,'meat':600},
        'targets':{'A':50,'B':50},'max_steps':200,'stock_cap':500,'scenario_id':SCENARIO}
    return {'schema':1, 'scenario_id':SCENARIO, 'scenario_sha256':SCENARIO_SHA256, 'rules_version':'bounded-village-v1',
            'seed':c['seed'],'step':0,'revision':0,'time':0,'status':'running',
            'population':c['population'], 'workers':dict(c['workers']),
            'stores':dict(c['stores']), 'reserve':dict(c['reserve']), 'shipped':{'leather':0,'cured meat':0},
            'production':{j:0 for j in JOBS}, 'stalled':{j:0 for j in JOBS},
            'metrics':{'starved_worker_ticks':0,'capacity_worker_ticks':0,'reassignments':0,'warehouse_blocked_worker_ticks':0,'maintenance_events':0,'attrition_events':0,'warehouse_capacity_drops':0,'warehouse_capacity_lost_units':0,'meat_hunt_shutdowns':0,'wood_shutdown_ticks':0,'hunt_shutdown_ticks':0,'maintenance_shortages':0},
            'limits':{'max_steps':MAX_STEPS,'stock_cap':STOCK_CAP,'warehouse_cap':WAREHOUSE_CAP,'seconds_per_action':10,'population':c['population']}}


def mutate(state, action):
    require(type(action) is dict and type(action.get('type')) is str,'invalid_schema','Invalid action')
    typ = action['type']
    if typ == 'advance':
        keys(action,('type',)); return
    if typ == 'assign':
        keys(action,('type','from_job','to_job'))
        src, dst = action['from_job'],action['to_job']
        require(type(src) is str and type(dst) is str and src in JOBS and dst in JOBS,'unknown_job','Job is not available')
        require(src != dst,'no_change','Choose different jobs')
        require(state['workers'][src]>0,'no_worker','No free worker in this job; workforce is shared')
        state['workers'][src]-=1; state['workers'][dst]+=1
        state['metrics']['reassignments']+=1
    elif typ == 'ship':
        keys(action,('type','product','quantity'))
        product, qty = action['product'],action['quantity']
        require(type(product) is str and product in PRODUCTS,'invalid_product','Only leather or cured meat can be shipped')
        require(integer(qty) and 1 <= qty <= 10,'shipment_limit','One shipment holds 1 to 10 units')
        require(state['stores'][product]>=qty,'insufficient_stock','Shared stock is insufficient')
        state['stores'][product]-=qty; state['shipped'][product]+=qty
    else:
        raise RuleError('unknown_action','Only assign, ship and advance are allowed')


def tick(state):
    # Fixed dependency order; half-units from native hunters are exactly binary-representable.
    # Each individual worker transaction is all-or-nothing, including bounded outputs.
    cfg=SCENARIO_CONFIG
    world_step=state['step']+1
    if cfg and world_step >= cfg['warehouse_cap_drop_step']:
        state['limits']['warehouse_cap']=cfg['warehouse_cap_after_drop']
        if world_step == cfg['warehouse_cap_drop_step']:
            before_total=sum(state['stores'].values())
            excess=max(0,before_total-cfg['warehouse_cap_after_drop'])
            for resource in cfg['warehouse_drop_order']:
                lost=min(excess,state['stores'][resource]);state['stores'][resource]-=lost;excess-=lost
            state['metrics']['warehouse_capacity_drops']+=1
            state['metrics']['warehouse_capacity_lost_units']+=before_total-sum(state['stores'].values())
    if cfg and cfg['hunt_shutdown_steps'] and cfg['hunt_shutdown_steps'][0] <= world_step <= cfg['hunt_shutdown_steps'][1]:
        state['metrics']['hunt_shutdown_ticks']+=1
    if cfg and cfg['hunt_meat_stops_at_step'] is not None and world_step == cfg['hunt_meat_stops_at_step']:
        state['metrics']['meat_hunt_shutdowns']+=1
    active_cap=state['limits']['warehouse_cap']
    for job, recipe in INCOME.items():
        if job=='gatherer' and cfg and cfg['wood_shutdown_steps'] and cfg['wood_shutdown_steps'][0] <= world_step <= cfg['wood_shutdown_steps'][1]:
            state['metrics']['wood_shutdown_ticks']+=1
            state['stalled'][job]+=state['workers'][job]
            state['metrics']['starved_worker_ticks']+=state['workers'][job]
            continue
        if job=='hunter' and cfg and cfg['hunt_shutdown_steps'] and cfg['hunt_shutdown_steps'][0] <= world_step <= cfg['hunt_shutdown_steps'][1]:
            state['stalled'][job]+=state['workers'][job]
            state['metrics']['starved_worker_ticks']+=state['workers'][job]
            continue
        elif job=='hunter' and cfg and cfg['hunt_meat_stops_at_step'] is not None and world_step >= cfg['hunt_meat_stops_at_step']:
            recipe={resource:(0 if resource=='meat' else amount) for resource,amount in recipe.items()}
        state['stalled'][job]=0
        for _ in range(state['workers'][job]):
            scarce = any(state['stores'][r] < -v for r,v in recipe.items() if v<0)
            scarce |= any(state['reserve'][r] < v for r,v in recipe.items() if v>0 and r in state['reserve'])
            full = any(state['stores'][r]+v>STOCK_CAP for r,v in recipe.items() if v>0)
            warehouse_full = sum(state['stores'].values()) + sum(recipe.values()) > active_cap
            if scarce or full or warehouse_full:
                state['stalled'][job]+=1
                state['metrics']['starved_worker_ticks' if scarce else 'warehouse_blocked_worker_ticks' if warehouse_full else 'capacity_worker_ticks']+=1
                continue
            for r,v in recipe.items():
                state['stores'][r]+=v
                if v>0 and r in state['reserve']: state['reserve'][r]-=v
            state['production'][job]+=1
    state['time']+=10
    if (state['step'] + 1) % MAINTENANCE_INTERVAL == 0:
        state['metrics']['maintenance_events'] += 1
        costs=dict(MAINTENANCE_COSTS)
        costs['wood']=max(costs.get('wood',0),MAINTENANCE_WOOD)
        if all(state['stores'].get(resource,0)>=amount for resource,amount in costs.items()):
            for resource,amount in costs.items(): state['stores'][resource]-=amount
        else:
            state['metrics']['maintenance_shortages']+=1
            # A fixed, auditable demobilization order makes the scarcity consequence deterministic.
            for job in ('gatherer','hunter','tanner','charcutier'):
                if state['workers'][job] > 0:
                    state['workers'][job] -= 1
                    state['population'] -= 1
                    state['metrics']['attrition_events'] += 1
                    break


def transition(state, action):
    require(state['status']=='running','episode_finished','Episode step budget exhausted')
    result=copy.deepcopy(state)
    mutate(result,action); tick(result)
    result['step']+=1; result['revision']+=1
    if result['step']>=MAX_STEPS: result['status']='finished'
    return result


def score_state(state):
    return {a:min(1.0,state['shipped'][product]/count) for a,(product,count) in GOALS.items()}
