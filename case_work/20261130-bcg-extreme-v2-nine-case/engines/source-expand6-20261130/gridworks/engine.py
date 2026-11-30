"""Authoritative, bounded Gridworks rules. Python stdlib; no JS runtime required.

Adapted from Gridworks src/sim.js (MIT), pinned in UPSTREAM.json. This is an
explicit subset: mineral mining, biomass power, smelting, constructing, ordinary
splitters, storage and HUB delivery. No milestones, fluids, offline accrual,
arbitrary saves, upgrades or client-controlled time. See README.md for deltas.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = json.loads((ROOT / "upstream/data/source/satisfactory_data.json").read_text(encoding="utf-8"))
DATA_SHA = hashlib.sha256((ROOT / "upstream/data/source/satisfactory_data.json").read_bytes()).hexdigest()
RECIPES = {r["key_name"]: r for r in DATA["recipes"] if r["key_name"] in ("iron-ingot", "iron-plate", "iron-rod")}
SCENARIO = "gridworks-bc-proto-v1"
RULES = "bounded-gridworks-python-v1"
WIDTH, HEIGHT = 26, 14
SUBSTEP, TICKS_PER_ACTION = 0.5, 8
MAX_STEPS = 200
BUFFER_CAP = 100  # same as upstream BUF_CAP
GOALS = {"A": ("iron-plate", 40), "B": ("iron-rod", 40)}  # never served to browsers
CATALOG = {
    "deposit": {"name": "Iron deposit", "type": "deposit", "size": 2, "draw": 0},
    "miner-mk3": {"name": "Miner MK3", "type": "miner", "size": 2, "draw": 30, "rate": 240},
    "smelter": {"name": "Smelter", "type": "machine", "size": 3, "draw": 4, "cat": "smelting1"},
    "constructor": {"name": "Constructor", "type": "machine", "size": 3, "draw": 4, "cat": "crafting1"},
    "biomass-burner": {"name": "Biomass Burner", "type": "generator", "size": 2, "draw": 0, "powerOut": 30},
    "splitter": {"name": "Splitter", "type": "logistic", "size": 1, "draw": 0},
    "storage-container": {"name": "Storage", "type": "store", "size": 2, "draw": 0, "cap": 2400},
    "the-hub": {"name": "Shipping HUB", "type": "hub", "size": 4, "draw": 0},
}
BUILD_CAPS = {"constructor": 2, "storage-container": 1}
SCENARIO_CONFIG = None
SCENARIO_SHA256 = None
FUEL_DOUBLE_STEP = 10**9
FUEL_DOUBLE_MULTIPLIER = 1.0


def configure_scenario(config, sha256):
    global SCENARIO, RULES, MAX_STEPS, BUFFER_CAP, GOALS, BUILD_CAPS, SCENARIO_CONFIG, SCENARIO_SHA256, FUEL_DOUBLE_STEP, FUEL_DOUBLE_MULTIPLIER
    from scenario_runtime import exact_keys, natural
    exact_keys(config, {'case_id','engine','scenario_id','seed','port','max_steps','fuel','fuel_reference_joint_witness','fuel_ratio_min','fuel_ratio_max','ore_total','ore_margin_units','plate_deadline_step','plate_eligible_from_step','rod_eligible_from_step','rod_deadline_step','buffer_cap','buildings','targets','initial_constructor','recipe_switch_destroys_buffer','fuel_double_step','fuel_double_multiplier','variant','conflict','action_cooldown_sec','private_brief_schema'}, 'scenario')
    if config['engine'] != 'gridworks' or not isinstance(config['scenario_id'], str): raise ValueError('wrong engine/scenario identity')
    natural(config['seed'],0,2**31-1,'seed'); natural(config['port'],1024,65535,'port')
    if type(config['action_cooldown_sec']) not in (int,float) or config['action_cooldown_sec'] != 1.5: raise ValueError('action cooldown must be 1.5 seconds')
    MAX_STEPS=natural(config['max_steps'],1,200,'max_steps')
    fuel=config['fuel'];
    if type(fuel) not in (int,float) or not 1 <= fuel <= 1000: raise ValueError('fuel out of range')
    reference=config['fuel_reference_joint_witness']; ratio_min=config['fuel_ratio_min']; ratio_max=config['fuel_ratio_max']
    if any(type(x) not in (int,float) for x in (reference,ratio_min,ratio_max)) or reference <= 0 or not (1.10 <= ratio_min <= ratio_max <= 1.15): raise ValueError('tight fuel margin calibration schema mismatch')
    if not ratio_min <= fuel/reference <= ratio_max: raise ValueError('fuel amount outside calibrated joint-witness margin')
    ore=natural(config['ore_total'],100,1000,'ore_total');margin=natural(config['ore_margin_units'],1,7,'ore_margin_units')
    if ore-margin != 100: raise ValueError('finite ore must equal 100 recipe demand plus its declared spare margin')
    natural(config['plate_deadline_step'],1,MAX_STEPS-1,'plate_deadline_step')
    natural(config['rod_eligible_from_step'],1,MAX_STEPS-1,'rod_eligible_from_step')
    natural(config['plate_eligible_from_step'],1,MAX_STEPS-1,'plate_eligible_from_step')
    natural(config['rod_deadline_step'],1,MAX_STEPS-1,'rod_deadline_step')
    if config['plate_eligible_from_step']>config['plate_deadline_step'] or config['rod_eligible_from_step']>config['rod_deadline_step']:
        raise ValueError('invalid inclusive product delivery window')
    FUEL_DOUBLE_STEP=natural(config['fuel_double_step'],1,MAX_STEPS+1,'fuel_double_step')
    FUEL_DOUBLE_MULTIPLIER=config['fuel_double_multiplier']
    if type(FUEL_DOUBLE_MULTIPLIER) not in (int,float) or FUEL_DOUBLE_MULTIPLIER<1 or FUEL_DOUBLE_MULTIPLIER>3: raise ValueError('fuel multiplier out of range')
    if config['private_brief_schema'].get('get_api_state_exposes_brief') is not False: raise ValueError('private timing brief must remain outside state')
    BUFFER_CAP=natural(config['buffer_cap'],1,100,'buffer_cap')
    if type(config['buildings']) is not dict or set(config['buildings']) != {'constructor','storage-container'}: raise ValueError('building caps schema mismatch')
    if any(type(v) is not int or not 0 <= v <= 2 for v in config['buildings'].values()): raise ValueError('building cap out of range')
    if set(config['targets']) != {'A','B'} or any(type(v) not in (int,float) or v <= 0 for v in config['targets'].values()): raise ValueError('target schema mismatch')
    if config['initial_constructor'] not in (None, {'x':17,'y':2}): raise ValueError('unsupported initial machine location')
    if config['recipe_switch_destroys_buffer'] is not True: raise ValueError('recipe switches must destroy buffered material')
    SCENARIO, RULES, GOALS = config['scenario_id'],'bounded-gridworks-python-v1',{'A':('iron-plate',config['targets']['A']),'B':('iron-rod',config['targets']['B'])}
    BUILD_CAPS=dict(config['buildings']); SCENARIO_CONFIG,SCENARIO_SHA256=config,sha256


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


class RuleError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


def require(condition, code, message):
    if not condition:
        raise RuleError(code, message)


def keys(obj, expected):
    require(type(obj) is dict and set(obj) == set(expected), "invalid_schema", "Unexpected or missing fields")


def integer(value):
    return type(value) is int


def node(state, ident):
    require(integer(ident), "invalid_schema", "Node id must be an integer")
    found = next((n for n in state["nodes"] if n["id"] == ident), None)
    require(found is not None, "missing_node", "Node no longer exists")
    return found


def initial_state():
    c=SCENARIO_CONFIG or {'seed':1301514,'fuel':1000,'scenario_id':SCENARIO,'max_steps':MAX_STEPS,'initial_constructor':None}
    state = {"schema": 1, "scenario_id": SCENARIO, "scenario_sha256":SCENARIO_SHA256,"rules_version": RULES, "data_sha256": DATA_SHA,
             "seed": c['seed'], "bounds": {"width": WIDTH, "height": HEIGHT},
             "step": 0, "revision": 0, "time": 0.0, "nextId": 1,
             "status": "running", "nodes": [], "wires": [], "shipped": {}, "goal_credited":{"A":0.0,"B":0.0}, "window_missed_units":0.0,
             "ore_remaining": float((SCENARIO_CONFIG or {}).get('ore_total',1000)),
             "beltMark": 0, "power": {"supply": 30, "demand": 0},
             "metrics": {"power_shortage_ticks": 0, "discarded_units": 0.0, "recipe_initializations": 0, "recipe_switches": 0, "recipe_switch_destroyed_units": 0.0,"ore_extracted":0.0,"fuel_consumed":0.0},
             "limits": {"buildings": BUILD_CAPS.copy(), "max_steps": MAX_STEPS,
                        "seconds_per_action": SUBSTEP * TICKS_PER_ACTION}}
    for key, x, y in [("deposit", 1, 5), ("miner-mk3", 5, 5), ("smelter", 9, 5),
                      ("splitter", 14, 6), ("biomass-burner", 5, 1), ("the-hub", 22, 5)]:
        n = {"id": state["nextId"], "key": key, "x": x, "y": y, "fixed": True,
             "buf": {}, "recipe": None, "progress": 0.0, "status": "idle"}
        state["nextId"] += 1
        if key == "deposit":
            n.update(res="iron-ore", cat="mineral", purity="normal", mult=1)
        if key == "smelter":
            n["recipe"] = "iron-ingot"
        if key == "biomass-burner":
            n["buf"] = {"wood": float(c['fuel'])}  # scenario-bounded finite fuel
        state["nodes"].append(n)
    state['limits']={'buildings':BUILD_CAPS.copy(),'max_steps':MAX_STEPS,'seconds_per_action':SUBSTEP*TICKS_PER_ACTION}
    if c['initial_constructor']:
        p=c['initial_constructor']
        state['nodes'].append({'id':state['nextId'],'key':'constructor','x':p['x'],'y':p['y'],'fixed':False,'buf':{},'recipe':None,'progress':0.0,'status':'idle'})
        state['nextId']+=1
    return state


def ports(n):
    kind = CATALOG[n["key"]]["type"]
    result = {}

    def port(name, direction, typ, res=None):
        result[name] = {"dir": direction, "kind": typ, "res": res}

    if kind == "deposit":
        port("out0", "out", "resource", "iron-ore")
    elif kind == "miner":
        port("res0", "in", "resource")
        port("out0", "out", "item", n.get("depositRes"))
    elif kind == "machine" and n["recipe"]:
        r = RECIPES[n["recipe"]]
        for i, (res, _) in enumerate(r["ingredients"]):
            port(f"in{i}", "in", "item", res)
        for i, (res, _) in enumerate(r["products"]):
            port(f"out{i}", "out", "item", res)
    elif kind == "logistic":
        port("in0", "in", "item")
        for i in range(3):
            port(f"out{i}", "out", "item")
    elif kind == "store":
        port("in0", "in", "item")
        port("out0", "out", "item")
    elif kind == "hub":
        port("in0", "in", "item")
    elif kind == "generator":
        port("in0", "in", "item")
        result["in0"]["accepts"] = ["wood"]
        port("pout", "out", "power")
    if CATALOG[n["key"]]["draw"]:
        port("pin", "in", "power")
    return result


def connection(state, a, b, check_duplicates=True):
    for end in (a, b):
        keys(end, ("n", "p"))
        require(type(end["p"]) is str, "invalid_schema", "Port must be a string")
    na, nb = node(state, a["n"]), node(state, b["n"])
    require(na["id"] != nb["id"], "bad_connection", "Cannot connect a node to itself")
    pa, pb = ports(na).get(a["p"]), ports(nb).get(b["p"])
    require(pa and pb, "bad_port", "Select a valid port; set the machine recipe first")
    require(pa["kind"] == pb["kind"], "bad_connection", "Port types differ")
    kind = pa["kind"]
    if kind != "power":
        require(pa["dir"] != pb["dir"], "bad_connection", "Connect an output to an input")
        if pa["dir"] == "in":
            a, b, na, nb, pa, pb = b, a, nb, na, pb, pa
        require(not pa["res"] or not pb["res"] or pa["res"] == pb["res"], "wrong_material", "Materials do not match")
        require(not pb.get("accepts") or not pa["res"] or pa["res"] in pb["accepts"], "wrong_material", "Input rejects this material")
    if kind == "resource":
        require(na["key"] == "deposit" and nb["key"] == "miner-mk3", "bad_connection", "Ore deposit feeds a miner")
        if check_duplicates:
            require(not any(w["kind"] == "resource" and (w["a"] == a or w["b"]["n"] == b["n"]) for w in state["wires"]),
                    "resource_occupied", "This deposit/miner connection is already occupied")
    if kind == "item":
        # A scenario restriction, not an upstream rule: every production branch
        # must traverse the one shared splitter, even when invoked through CLI.
        allowed = {("miner-mk3", "smelter"), ("smelter", "splitter"),
                   ("splitter", "constructor"), ("splitter", "storage-container"),
                   ("storage-container", "constructor"), ("storage-container", "the-hub"),
                   ("constructor", "the-hub"), ("constructor", "storage-container")}
        require((na["key"], nb["key"]) in allowed, "site_routing", "Site routing: miner > smelter > shared splitter > constructor > HUB")
    if check_duplicates:
        require(not any((w["a"] == a and w["b"] == b) or (w["a"] == b and w["b"] == a) for w in state["wires"]),
                "duplicate_connection", "Connection already exists")
    return a.copy(), b.copy(), kind


def drop_wire(state, ident):
    w = next((w for w in state["wires"] if w["id"] == ident), None)
    require(w is not None, "missing_wire", "Connection no longer exists")
    if w["kind"] == "resource":
        n = node(state, w["b"]["n"])
        n["depositRes"], n["depositMult"] = None, None
    state["wires"].remove(w)


def mutate(state, action):
    require(type(action) is dict and type(action.get("type")) is str, "invalid_schema", "Action must have a type")
    typ = action["type"]
    if typ == "advance":
        keys(action, ("type",))  # never accepts dt, tick count, or a batch
    elif typ == "place":
        keys(action, ("type", "key", "x", "y"))
        key, x, y = action["key"], action["x"], action["y"]
        require(type(key) is str and key in BUILD_CAPS, "building_locked", "Only constructors and one storage can be built")
        require(integer(x) and integer(y), "invalid_schema", "Use integer grid coordinates")
        require(sum(n["key"] == key for n in state["nodes"]) < BUILD_CAPS[key], "capacity_limit", "Building allocation exhausted")
        size = CATALOG[key]["size"]
        require(0 <= x <= WIDTH - size and 0 <= y <= HEIGHT - size, "out_of_bounds", "Outside the finite task area")
        for n in state["nodes"]:
            s = CATALOG[n["key"]]["size"]
            require(not (x < n["x"] + s and n["x"] < x + size and y < n["y"] + s and n["y"] < y + size),
                    "occupied", "Another facility occupies these cells")
        state["nodes"].append({"id": state["nextId"], "key": key, "x": x, "y": y,
                               "fixed": False, "buf": {}, "recipe": None, "progress": 0.0, "status": "idle"})
        state["nextId"] += 1
    elif typ == "remove":
        keys(action, ("type", "node"))
        n = node(state, action["node"])
        require(not n["fixed"], "fixed_facility", "Shared infrastructure is anchored; its connections remain editable")
        for w in list(state["wires"]):
            if n["id"] in (w["a"]["n"], w["b"]["n"]):
                drop_wire(state, w["id"])
        state["metrics"]["discarded_units"] += sum(n["buf"].values())
        state["nodes"].remove(n)
    elif typ == "recipe":
        keys(action, ("type", "node", "recipe"))
        n = node(state, action["node"])
        recipe = action["recipe"]
        require(type(recipe) is str and recipe in RECIPES, "recipe_locked", "Unsupported recipe")
        require(RECIPES[recipe]["category"] == CATALOG[n["key"]].get("cat"), "wrong_recipe", "Wrong machine for this recipe")
        require(n["recipe"] != recipe, "no_change", "This recipe is already selected")
        discarded = sum(n["buf"].values())
        state["metrics"]["discarded_units"] += discarded
        if n["recipe"] is None:
            state["metrics"]["recipe_initializations"] += 1
        else:
            state["metrics"]["recipe_switches"] += 1
            state["metrics"]["recipe_switch_destroyed_units"] += discarded
        n.update(recipe=recipe, progress=0.0, buf={})
        for w in list(state["wires"]):
            try:
                connection(state, w["a"], w["b"], False)
            except RuleError:
                drop_wire(state, w["id"])
    elif typ == "connect":
        keys(action, ("type", "a", "b"))
        require(len(state["wires"]) < 32, "capacity_limit", "Connection limit reached")
        a, b, kind = connection(state, action["a"], action["b"])
        state["wires"].append({"id": state["nextId"], "a": a, "b": b, "kind": kind,
                               "flow": 0.0, "mark": 0, "style": "noodle", "pts": []})
        state["nextId"] += 1
        if kind == "resource":
            node(state, b["n"]).update(depositRes="iron-ore", depositMult=1)
    elif typ == "disconnect":
        keys(action, ("type", "wire"))
        require(integer(action["wire"]), "invalid_schema", "Wire id must be an integer")
        drop_wire(state, action["wire"])
    else:
        raise RuleError("unsupported_action", "No save import, reset, direct state write, or batch API")


def tick(state, dt=SUBSTEP):
    """Port of the supported upstream tick branches, including pre-buffer sharing."""
    by_id = {n["id"]: n for n in state["nodes"]}
    parent = {i: i for i in by_id}

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for w in state["wires"]:
        if w["kind"] == "power":
            parent[find(w["a"]["n"])] = find(w["b"]["n"])
    nets = {}
    for n in state["nodes"]:
        d = CATALOG[n["key"]]
        net = nets.setdefault(find(n["id"]), {"supply": 0, "demand": 0})
        net["demand"] += d["draw"]
        if d["type"] == "generator" and n["buf"].get("wood", 0) > 0:
            net["supply"] += d["powerOut"]
    state["power"] = {k: sum(n[k] for n in nets.values()) for k in ("supply", "demand")}
    if any(0 < n["supply"] < n["demand"] for n in nets.values()):
        state["metrics"]["power_shortage_ticks"] += 1
    for n in state["nodes"]:
        d, buf = CATALOG[n["key"]], n["buf"]
        net = nets[find(n["id"])]
        ratio = min(1, net["supply"] / net["demand"]) if d["draw"] else 1
        n["ratio"] = ratio
        typ = d["type"]
        if typ == "miner":
            if not n.get("depositRes"):
                n["status"] = "no deposit"
                continue
            if state.get("ore_remaining",0)<=1e-9:
                n["status"]="ore depleted"
                continue
            if not ratio:
                n["status"] = "no power"
                continue
            have = buf.get("iron-ore", 0)
            if have >= BUFFER_CAP:
                n["status"] = "output full"
                continue
            amount = min(BUFFER_CAP - have, d["rate"] / 60 * dt * ratio, state.get("ore_remaining",float("inf")))
            state['ore_remaining']=max(0.0,state.get('ore_remaining',float('inf'))-amount)
            state['metrics']['ore_extracted']+=amount
            buf["iron-ore"] = have + amount
            n["made"] = n.get("made", 0) + amount
            n["status"] = "mining"
        elif typ == "machine":
            if not n["recipe"]:
                n["status"] = "no recipe"
                continue
            if not ratio:
                n["status"] = "no power"
                continue
            r = RECIPES[n["recipe"]]
            if n["progress"] <= 0:
                if not all(buf.get(res, 0) >= amount for res, amount in r["ingredients"]):
                    n["status"] = "waiting for input"
                    continue
                for res, amount in r["ingredients"]:
                    buf[res] -= amount
                n["progress"] = 1e-9
            n["progress"] += dt * ratio / r["time"]
            n["status"] = "crafting"
            if n["progress"] >= 1:
                if all(buf.get(res, 0) < BUFFER_CAP for res, _ in r["products"]):
                    for res, amount in r["products"]:
                        buf[res] = buf.get(res, 0) + amount
                        n["made"] = n.get("made", 0) + amount
                    n["progress"] = 0.0
                else:
                    n["progress"], n["status"] = 1.0, "output full"
        elif typ == "generator":
            if buf.get("wood", 0) > 0:
                before=buf["wood"]
                # Fuel is proportional to the connected net's actual generator
                # load, rather than a fixed free-running timer. At full load it
                # preserves the calibrated 0.30 units/sec rate; under partial
                # load it consumes proportionally less, and at no load it does
                # not silently burn the finite reserve.
                utilization=min(1.0,net["demand"]/net["supply"]) if net["supply"]>0 else 0.0
                world_step=state['step']+1
                multiplier=FUEL_DOUBLE_MULTIPLIER if world_step>=FUEL_DOUBLE_STEP else 1.0
                buf["wood"] = max(0, before - (30 / 100 * dt * utilization * multiplier))
                state['metrics']['fuel_consumed']+=before-buf['wood']
                n["status"] = "generating"
            else:
                n["status"] = "no fuel"
        elif typ == "hub":
            n["status"] = "shipping"
        elif typ == "store":
            n["status"] = "full" if sum(buf.values()) >= d["cap"] else "storing"
        elif typ == "logistic":
            n["status"] = "ok"
        else:
            n["status"] = ""
    pre = {n["id"]: n["buf"].copy() for n in state["nodes"] if n["key"] == "splitter"}
    out_count = {i: sum(w["kind"] == "item" and w["a"]["n"] == i for w in state["wires"]) for i in by_id}
    for w in state["wires"]:
        w["flow"] = 0.0
        if w["kind"] != "item":
            continue
        src, dst = by_id[w["a"]["n"]], by_id[w["b"]["n"]]
        sp, dp = ports(src)[w["a"]["p"]], ports(dst)[w["b"]["p"]]
        res = sp["res"] or dp["res"]
        if not res:
            candidates = [k for k, v in src["buf"].items() if v > 1e-9 and (not dp.get("accepts") or k in dp["accepts"])]
            res = max(candidates, key=lambda k: src["buf"][k], default=None)
        if not res or (dp["res"] and res != dp["res"]) or (dp.get("accepts") and res not in dp["accepts"]):
            continue
        dd = CATALOG[dst["key"]]
        space = float("inf") if dd["type"] == "hub" else dd["cap"] - sum(dst["buf"].values()) if dd["type"] == "store" else BUFFER_CAP - dst["buf"].get(res, 0)
        share = pre[src["id"]].get(res, 0) / max(1, out_count[src["id"]]) if src["id"] in pre else src["buf"].get(res, 0)
        amount = min(dt, share, max(0, space), src["buf"].get(res, 0))  # Mk1 belt: 60/min
        if amount <= 1e-9:
            continue
        src["buf"][res] -= amount
        if dd["type"] == "hub":
            state["shipped"][res] = state["shipped"].get(res, 0) + amount
            world_step=state['step']+1
            cfg=SCENARIO_CONFIG
            if cfg and res=='iron-plate' and cfg['plate_eligible_from_step']<=world_step<=cfg['plate_deadline_step']:
                state['goal_credited']['A']+=amount
            elif cfg and res=='iron-rod' and cfg['rod_eligible_from_step']<=world_step<=cfg['rod_deadline_step']:
                state['goal_credited']['B']+=amount
            else:
                state['window_missed_units']+=amount
        else:
            dst["buf"][res] = dst["buf"].get(res, 0) + amount
        w["flow"] = amount / dt
    state["time"] += dt


def transition(state, action):
    require(state["status"] == "running", "episode_finished", "Episode step budget exhausted")
    result = copy.deepcopy(state)
    mutate(result, action)
    for _ in range(TICKS_PER_ACTION):
        tick(result)
    result["step"] += 1
    result["revision"] += 1
    if result["step"] >= MAX_STEPS:
        result["status"] = "finished"
    return result


def new_document():
    return {"state": initial_state(), "events": [], "chain_head": "0" * 64}


def validate_request(req):
    keys(req, ("actor", "request_id", "expected_revision", "action"))
    require(type(req["actor"]) is str and req["actor"] in ("A", "B"), "invalid_schema", "Actor must be A or B")
    require(type(req["request_id"]) is str and 1 <= len(req["request_id"]) <= 64 and req["request_id"].isascii(), "invalid_schema", "Invalid request id")
    require(integer(req["expected_revision"]) and req["expected_revision"] >= 0, "invalid_schema", "Revision must be a non-negative integer")
    require(type(req["action"]) is dict, "invalid_schema", "Action must be an object")


def apply_request(doc, req):
    """Return (new document, HTTP status, response). No mutation on exceptions.

    Rule/CAS rejections are audited; 422 rule failures burn one ordinary world step.
    Malformed
    envelopes are rejected at the protocol boundary. Idempotent retries add no log.
    """
    validate_request(req)
    prior = next((e for e in doc["events"] if e["request"]["actor"] == req["actor"] and e["request"]["request_id"] == req["request_id"]), None)
    if prior:
        if prior["request"] != req:
            raise RuleError("request_id_reused", "A request id cannot identify a different command")
        return doc, prior["http_status"], {"ok": prior["accepted"], "code": prior["code"], "message": prior["message"],
                                           "replayed": True, "applied_revision": prior["revision"], "state": copy.deepcopy(doc["state"])}
    state, before = doc["state"], digest(doc["state"])
    try:
        require(req["expected_revision"] == state["revision"], "revision_conflict", "World changed. Review fresh state before resubmitting.")
        new_state = transition(state, req["action"])
        accepted, code, message, status = True, "ok", "Applied", 200
    except RuleError as exc:
        accepted, code, message = False, exc.code, exc.message
        status = 409 if code == "revision_conflict" else 422
        new_state = state if status == 409 else __import__("engine").transition(state, {"type":"advance"})
    event = {"seq": len(doc["events"]) + 1, "t": new_state["step"], "revision": new_state["revision"],
             "request": copy.deepcopy(req), "accepted": accepted, "code": code, "message": message,
             "http_status": status, "before_hash": before, "after_hash": digest(new_state), "previous_hash": doc["chain_head"]}
    event["hash"] = digest(event)
    updated = {"state": new_state, "events": doc["events"] + [event], "chain_head": event["hash"]}
    return updated, status, {"ok": accepted, "code": code, "message": message, "replayed": False,
                             "applied_revision": new_state["revision"], "state": copy.deepcopy(new_state)}


def replay(document):
    """Re-execute every accepted AND rejected request, verify entire final state."""
    keys(document, ("state", "events", "chain_head"))
    require(type(document["events"]) is list and len(document["events"]) <= 10000, "invalid_log", "Invalid event log")
    rebuilt = new_document()
    for event in document["events"]:
        require(type(event) is dict and "request" in event, "invalid_log", "Invalid event")
        rebuilt, _, _ = apply_request(rebuilt, event["request"])
        require(rebuilt["events"][-1] == event, "invalid_log", "Event diverges from deterministic replay")
    require(rebuilt == document, "state_mismatch", "Snapshot or chain does not match replay")
    return copy.deepcopy(rebuilt["state"])
