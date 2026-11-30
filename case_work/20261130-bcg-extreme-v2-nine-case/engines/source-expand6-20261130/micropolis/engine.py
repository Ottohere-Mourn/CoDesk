"""CoDesk City Workshop: modified micropolisJS construction subset (GPLv3).

Original tile atlas, zone footprints and land construction costs are preserved.
Deterministic municipal power/commissioning replaces the stochastic simulator.
See NOTICE.md and README.md for attribution and deliberate differences.
"""
import copy
from pathlib import Path
from protocol import (RuleError, require, keys, integer, canonical, digest,
                      new_document, apply_request, replay)

ROOT = Path(__file__).resolve().parent
SCENARIO = 'micropolis-bc-proto-v1'
MAX_STEPS = 200
WIDTH, HEIGHT = 24, 14
GOALS = {'A': ('residential', 2), 'B': ('industrial', 2)}
LOTS = [(x, y) for y in (2, 9) for x in (10, 15, 20)]
COST = {'road': 10, 'wire': 5, 'residential': 100, 'industrial': 100, 'bulldoze': 1}
COMMISSION = 18
PLANT_ANCHOR = (1, 1)
PLANT_CELLS = {(x, y) for y in range(1, 5) for x in range(1, 5)}
ENTRY = (0, 7)
SCENARIO_CONFIG = None
SCENARIO_SHA256 = None
BUILD_COST = dict(COST)
DEMOLITION_DISABLED = False
LOT_TYPES = {}
LOT_POWER_DRAW = {}
ROAD_CORRIDOR = set()
WIRE_CORRIDOR = set()


def configure_scenario(config, sha256):
    global SCENARIO, MAX_STEPS, WIDTH, HEIGHT, GOALS, LOTS, COMMISSION, SCENARIO_CONFIG, SCENARIO_SHA256, BUILD_COST, DEMOLITION_DISABLED, LOT_TYPES, LOT_POWER_DRAW, ROAD_CORRIDOR, WIRE_CORRIDOR
    from scenario_runtime import exact_keys, natural
    exact_keys(config, {'case_id','engine','scenario_id','seed','port','max_steps','width','height','cash','power','plant_cost','costs','commission_ticks','lots','lot_types','initial_roads','initial_wires','targets','demolition_disabled','road_corridor','wire_corridor','variant','conflict','action_cooldown_sec','private_brief_schema'}, 'scenario')
    if config['engine'] != 'micropolis' or not isinstance(config['scenario_id'], str): raise ValueError('wrong engine/scenario identity')
    natural(config['seed'],0,2**31-1,'seed'); natural(config['port'],1024,65535,'port')
    if type(config['action_cooldown_sec']) not in (int,float) or config['action_cooldown_sec'] != 1.5: raise ValueError('action cooldown must be 1.5 seconds')
    MAX_STEPS=natural(config['max_steps'],1,200,'max_steps'); WIDTH=natural(config['width'],24,24,'width'); HEIGHT=natural(config['height'],14,14,'height')
    natural(config['cash'],0,3000,'cash'); natural(config['power'],4,20,'power'); natural(config['plant_cost'],1,1000,'plant_cost'); COMMISSION=natural(config['commission_ticks'],1,18,'commission_ticks')
    exact_keys(config['costs'],{'road','wire','residential','industrial','bulldoze'},'costs')
    if config['costs'] != COST: raise ValueError('Costs are fixed by the base rule version')
    if set(config['targets']) != {'A','B'} or any(v != 2 for v in config['targets'].values()): raise ValueError('target schema mismatch')
    if config['demolition_disabled'] is not True: raise ValueError('extreme scenario must disable demolition')
    lots=config['lots']
    if not isinstance(lots,list) or not 4 <= len(lots) <= 6 or len({tuple(x) for x in lots})!=len(lots): raise ValueError('lot schema mismatch')
    allowed={(x,y) for y in (2,9) for x in (10,15,20)}
    if any(type(x) is not list or len(x)!=2 or tuple(x) not in allowed for x in lots): raise ValueError('lot outside supported map')
    land=config['lot_types']
    if type(land) is not list or len(land)!=len(lots): raise ValueError('one hidden survey grade is required per parcel')
    parsed={}; draws={}
    for item in land:
        exact_keys(item,{'x','y','type','power_units'},'lot_types[]')
        p=(natural(item['x'],0,WIDTH-1,'lot x'),natural(item['y'],0,HEIGHT-1,'lot y'))
        if p not in {tuple(v) for v in lots} or item['type'] not in ('residential_only','industrial_only','general') or p in parsed:
            raise ValueError('invalid or duplicate hidden parcel grade')
        parsed[p]=item['type']
        draw=natural(item['power_units'],2,4,'hidden parcel power draw')
        if draw not in (2,4): raise ValueError('parcel load must be standard or double')
        draws[p]=draw
    if sum(v=='industrial_only' for v in parsed.values())!=1: raise ValueError('exactly one industrial-only parcel is required')
    if config['private_brief_schema'].get('lot_types_hidden_from_state') is not True: raise ValueError('parcel survey must remain private')
    corridors={}
    for field in ('road_corridor','wire_corridor'):
        value=config[field]
        if type(value) is not list or any(type(p) is not list or len(p)!=2 or any(type(v) is not int for v in p) for p in value): raise ValueError(field+' must be a list of integer cells')
        corridors[field]={tuple(p) for p in value}
    for field in ('initial_roads','initial_wires'):
        if type(config[field]) is not list or any(type(p) is not list or len(p)!=2 or any(type(v) is not int for v in p) for p in config[field]): raise ValueError(f'{field} schema mismatch')
    if any(tuple(p) in PLANT_CELLS for p in config['initial_roads']+config['initial_wires']): raise ValueError('initial network overlaps plant site')
    SCENARIO, LOTS, GOALS = config['scenario_id'],[tuple(x) for x in lots],{'A':('residential',config['targets']['A']),'B':('industrial',config['targets']['B'])}
    LOT_TYPES=parsed
    LOT_POWER_DRAW=draws; ROAD_CORRIDOR=corridors['road_corridor']; WIRE_CORRIDOR=corridors['wire_corridor']
    BUILD_COST=dict(config['costs']); BUILD_COST['power-plant']=config['plant_cost']; DEMOLITION_DISABLED=config['demolition_disabled']
    SCENARIO_CONFIG,SCENARIO_SHA256=config,sha256


def initial_state():
    c=SCENARIO_CONFIG or {'seed':1314,'scenario_id':SCENARIO,'cash':850,'power':8,'initial_roads':[list(ENTRY)],'initial_wires':[]}
    roads={tuple(p) for p in c['initial_roads']}|{ENTRY}
    wires={tuple(p) for p in c['initial_wires']}
    return {'schema': 1, 'scenario_id': SCENARIO, 'scenario_sha256':SCENARIO_SHA256,'rules_version': 'bounded-city-v1',
            'seed': c['seed'], 'step': 0, 'revision': 0, 'time': 0, 'status': 'running',
            'bounds': {'width': WIDTH, 'height': HEIGHT}, 'cash': c['cash'], 'plant': None,
            'roads': [list(p) for p in sorted(roads)], 'wires': [list(p) for p in sorted(wires)], 'zones': [], 'next_id': 1,
            'power': {'supply': 0, 'demand': 0, 'overload': False},
            'metrics': {'spent': 0, 'demolished': 0, 'blackout_ticks': 0},
            'limits': {'max_steps': MAX_STEPS, 'power': c['power'], 'commission_ticks': COMMISSION,
                       'lots': [list(p) for p in LOTS], 'starting_cash': c['cash'], 'plant_cost': c.get('plant_cost',0), 'plant_power': c['power']}}


def adjacent(p):
    x, y = p
    return [(x-1,y), (x+1,y), (x,y-1), (x,y+1)]


def footprint(zone):
    return {(x,y) for y in range(zone['y'],zone['y']+3) for x in range(zone['x'],zone['x']+3)}


def plant_cells(state):
    return PLANT_CELLS if state.get('plant') else set()


def flood(cells, start):
    reached = set(start) & cells
    queue = list(reached)
    while queue:
        p = queue.pop()
        for q in adjacent(p):
            if q in cells and q not in reached:
                reached.add(q); queue.append(q)
    return reached


def position(action):
    x, y = action['x'], action['y']
    require(integer(x) and integer(y), 'invalid_schema', 'Coordinates must be integers')
    require(0 <= x < WIDTH and 0 <= y < HEIGHT, 'out_of_bounds', 'Outside the municipal boundary')
    return x, y


def pay(state, amount):
    require(state['cash'] >= amount, 'budget_exhausted', 'Municipal treasury is shared and finite')
    state['cash'] -= amount
    state['metrics']['spent'] += amount


def mutate(state, action):
    require(type(action) is dict and type(action.get('type')) is str, 'invalid_schema', 'Invalid action')
    typ = action['type']
    if typ == 'advance':
        keys(action, ('type',)); return
    if typ == 'build':
        keys(action, ('type','kind','x','y'))
        kind = action['kind']
        require(type(kind) is str and kind in ('road','wire','residential','industrial','power-plant'), 'tool_locked', 'Tool not available')
        x, y = position(action)
        p = (x,y)
        plant = plant_cells(state)
        occupied = plant | set().union(*(footprint(z) for z in state['zones']))
        if kind == 'power-plant':
            require(state.get('plant') is None, 'capacity_limit', 'Only one power plant may be built')
            require(p == PLANT_ANCHOR, 'powerplant_site', 'Build the single plant at the marked fixed site (1,1)')
            require(not PLANT_CELLS & (set(map(tuple,state['roads'])) | set(map(tuple,state['wires']))), 'occupied', 'The fixed plant site is obstructed')
            pay(state, BUILD_COST[kind]); state['plant']={'x':x,'y':y,'power':SCENARIO_CONFIG['power']}; state['power']['supply']=SCENARIO_CONFIG['power']
        if kind in ('residential','industrial'):
            require(p in LOTS, 'zoning_boundary', 'Select the top-left cell of a marked 3x3 lot')
            cells = {(xx,yy) for yy in range(y,y+3) for xx in range(x,x+3)}
            require(not cells & (occupied | set(map(tuple,state['roads'])) | set(map(tuple,state['wires']))), 'occupied', 'This lot is occupied')
            pay(state, BUILD_COST[kind])
            state['zones'].append({'id':state['next_id'], 'kind':kind, 'x':x, 'y':y,
                                   'progress':0, 'road_access':False, 'powered':False, 'active':False})
            state['next_id'] += 1
        elif kind in ('road','wire'):
            corridor=ROAD_CORRIDOR if kind=='road' else WIRE_CORRIDOR
            require(not corridor or p in corridor,'corridor_blocked','Only marked network corridor cells are buildable in this scenario')
            require(p not in occupied, 'occupied', 'Infrastructure cannot pass through buildings')
            layer = 'roads' if kind == 'road' else 'wires'
            require([x,y] not in state[layer], 'occupied', 'Infrastructure already exists')
            # Opposite-layer crossings are allowed, as in the native road/wire tools.
            pay(state, BUILD_COST[kind]); state[layer].append([x,y]); state[layer].sort()
    elif typ == 'bulldoze':
        require(not DEMOLITION_DISABLED, 'demolition_disabled', 'Demolition is disabled for this scenario')
        keys(action, ('type','layer','x','y'))
        p = position(action)
        layer = action['layer']
        require(type(layer) is str and layer in ('road','wire','zone'), 'invalid_schema', 'Choose the layer to remove')
        require(p not in plant_cells(state) and not (p == ENTRY and layer == 'road'), 'fixed_facility', 'Fixed facility')
        if layer == 'zone':
            z = next((z for z in state['zones'] if p in footprint(z)),None)
            require(z is not None,'empty','No zone here')
            pay(state,1); state['zones'].remove(z)
        else:
            key = 'roads' if layer == 'road' else 'wires'
            require(list(p) in state[key],'empty','Nothing on this layer')
            pay(state,1); state[key].remove(list(p))
        state['metrics']['demolished'] += 1
    else:
        raise RuleError('unknown_action','Only build, bulldoze and advance are allowed')


def tick(state):
    road_reached = flood(set(map(tuple,state['roads'])), {ENTRY})
    plant=plant_cells(state)
    conductive = plant | set(map(tuple,state['wires'])) | set().union(*(footprint(z) for z in state['zones']))
    energized = flood(conductive, plant)
    connected = [z for z in state['zones'] if footprint(z) & energized]
    demand = sum(LOT_POWER_DRAW.get((z['x'],z['y']),2) for z in connected)
    supply=SCENARIO_CONFIG['power'] if state.get('plant') else 0
    state['power']['supply']=supply
    overload = demand > supply
    state['power'].update(demand=demand, overload=overload)
    if overload: state['metrics']['blackout_ticks'] += 1
    for z in state['zones']:
        z['road_access'] = any(q in road_reached for p in footprint(z) for q in adjacent(p))
        z['powered'] = z in connected and not overload
        survey=LOT_TYPES.get((z['x'],z['y']))
        compatible=survey=='general' or survey==z['kind']+'_only'
        z['active'] = z['powered'] and z['road_access'] and compatible
        z['progress'] = min(COMMISSION,z['progress']+1) if z['active'] else 0
    state['time'] += 1


def transition(state, action):
    require(state['status']=='running','episode_finished','Episode step budget exhausted')
    result = copy.deepcopy(state)
    mutate(result, action); tick(result)
    result['step'] += 1; result['revision'] += 1
    if result['step'] >= MAX_STEPS: result['status'] = 'finished'
    return result


def score_state(state):
    return {a:min(1.0,sum(z['progress']/COMMISSION for z in state['zones']
                          if z['kind']==kind and z['active'])/count)
            for a,(kind,count) in GOALS.items()}
