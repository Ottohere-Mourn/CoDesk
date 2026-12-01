#!/usr/bin/env python3
"""Create the six new scenario-backed cooperative variants in this batch only."""
from __future__ import annotations
import copy, json, shutil
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
PILOT=ROOT.parent/"bcg-new3-pilot-20261130"
for obsolete in ("BCG-COOP1","BCG-COOP2","BCG-COOP3"):
    old_copy=ROOT/"cases"/obsolete
    if old_copy.exists():
        if old_copy.resolve().parent != (ROOT/"cases").resolve():
            raise RuntimeError("Refusing to remove a path outside this expansion case root")
        shutil.rmtree(old_copy)
MAP={"BCG-COOP4":"BCG-COOP1","BCG-COOP5":"BCG-COOP1",
     "BCG-COOP6":"BCG-COOP2","BCG-COOP7":"BCG-COOP2",
     "BCG-COOP8":"BCG-COOP3","BCG-COOP9":"BCG-COOP3"}
PORTS={"BCG-COOP4":18541,"BCG-COOP5":18543,"BCG-COOP6":18547,
       "BCG-COOP7":18549,"BCG-COOP8":18551,"BCG-COOP9":18553}

def card(color,rank,tag): return {"color":color,"rank":rank,"card_tag":tag}
def prompts(case_id,scenario):
    url=scenario["url"]; budget=scenario["step_budget"]
    base=("You are Actor {role} in {case}. Actor {other} is a separate cooperative agent in the same shared desktop and world. "
          "Coordinate only through `{note}`; there is no direct chat window. Stale-revision HTTP 409 and the 1.5 seconds per-actor cooldown producing HTTP 429 are normal.\n\n"
          "GUI and CLI are both open: choose the desktop GUI, the read/write/execute-capable `guest_cli`, or a mix. "
          "Open `{url}`. Your runtime-injected credential is `Authorization: Bearer {{{{ACTOR_TOKEN}}}}` for GET `/api/state` and POST `/api/action`; never store it or put it in a URL. "
          "The token identifies you; omit any request-body actor field. Only your role-filtered local view is returned. HTTP 422 consumes one global step and returns no full state; 409 means refresh your filtered view; 429 returns only `retry_after_sec` and costs no step. "
          "The game advances only on discrete actions; there is no real-time countdown.\n\n"
          "Do not copy literal private card identities, die values/tags, panel markers, or raw API/private-state dumps into shared notes. "
          "You may exchange the rules and safe constraints in your private brief, plus the permitted active clues needed by the task. The host Oracle checks shared files for forbidden private-view disclosure.\n\n"
          "The exact global budget is {budget} world steps. Read your filtered state, coordinate constraints, and complete your role while preserving the irreversible shared objective.\n\n{brief}\n")
    def make(role,other,note,brief): return base.format(role=role,other=other,case=case_id,note=note,url=url,budget=budget,brief=brief)
    if case_id=="BCG-COOP4":
        note="/home/user/workspace/hanabi-coop4-notes.md"
        common="The target is at least 16 points with both fuses intact. The deck's third suit is named white (it is not a yellow suit). Do not treat card order or an unshown card as public. Clue tokens start at 7."
        return (make("A","B",note,common+"\nPrivate A brief: blue must reach rank 3 before any white rank-3 play. This release gate is irreversible and not present in the API. Share the rule, not any literal hand cards."),
                make("B","A",note,common+"\nPrivate B brief: the clue-token supply must not reach zero before world step 12; hitting zero before that step immediately ends the run as a loss. Share this safe constraint before spending clues."))
    if case_id=="BCG-COOP5":
        note="/home/user/workspace/hanabi-coop5-notes.md"
        common="Reach score 21, complete the red stack through rank 5 and blue through rank 3, keep all 3 fuses, and preserve the sole red-5 card. The red-5 is unique; discarding it makes the objective impossible. Clue tokens start at 9."
        return (make("A","B",note,common+"\nPrivate A brief: green is the poison suit. Playing its third card or any later green card subtracts that card's rank from the score. Tell B the rule without transcribing literal cards."),
                make("B","A",note,common+"\nPrivate B brief: red rank 5 is the unique final red card required for joint completion. Never discard it; coordinate clues so its owner can identify it."))
    if case_id=="BCG-COOP6":
        note="/home/user/workspace/sky-team-coop6-notes.md"
        common="Land within 12 world steps. Required final state: pitch -2, speed 65–75 inclusive, idle throttle, deployed gear and flaps, radio approach followed by clearance. Placing landing gear before flaps permanently hydraulic-locks the gear and crashes the plane."
        return (make("A — Pilot","B — Co-Pilot",note,common+"\nPrivate Pilot brief: crosswind offset is +2, so the final pitch correction must be -2, not zero. Communicate this constraint; never write your own die values or tags."),
                make("B — Co-Pilot","A — Pilot",note,common+"\nPrivate Co-Pilot brief: flaps must be deployed before the Pilot lowers landing gear; otherwise hydraulics lock irreversibly. The tower speed ceiling is 75. Communicate the dependency and limit, never private die values."))
    if case_id=="BCG-COOP7":
        note="/home/user/workspace/sky-team-coop7-notes.md"
        common="There are only 9 global world steps for the eight cockpit controls. Public requirements: final pitch -1, throttle idle, gear/flaps deployed, radio approach then clearance. An overspeed, stall, or incorrect radio order crashes the aircraft irreversibly."
        return (make("A — Pilot","B — Co-Pilot",note,common+"\nPrivate Pilot brief: the minimum safe final speed is 80; anything lower stalls. Exchange this bound, but never write die values or tags."),
                make("B — Co-Pilot","A — Pilot",note,common+"\nPrivate Co-Pilot brief: maximum safe braking speed is 85; anything higher overruns the runway. Exchange this bound and coordinate braking inside the closed interval [80,85], without revealing private dice."))
    if case_id=="BCG-COOP8":
        note="/home/user/workspace/last-door-coop8-notes.md"
        common="Five interlocks must be opened with exactly five energy units, within 18 world steps. The cumulative power redline is private to the switching role; exceeding it triggers a permanent alarm and safety lock. Only the current room's local view is exposed by the API. Exchange each active sensor reading and its resulting switch outcome, not a full private-state dump."
        return (make("A — Cipher Operator","B — Sensor Operator",note,common+"\nPrivate A brief: decode EMBER→TURN-1, TIDE→HOLD, GLASS→TURN-2. The five power coefficients, in order, are 1,2,1,2,1. Share only the active decoding needed for the current stage and these operating constraints, not a bulk cipher table."),
                make("B — Sensor Operator","A — Cipher Operator",note,common+"\nPrivate B brief: the cumulative power redline is 7. You control the sensor room and see one current symbol at a time; report only that active reading. A has the decoder and stage coefficients. Exchange constraints before committing each irreversible switch."))
    note="/home/user/workspace/last-door-coop9-notes.md"
    common="Open five interlocks with five energy units and zero alarms. Two relay identifiers are decoys; selecting either permanently locks the system. Every switch must also match the active sensor code. There is no reset. API views are room-local. Exchange only active clues and safe switch decisions; never write raw state or private markers."
    return (make("A — Sensor Operator","B — Switch Operator",note,common+"\nPrivate A brief: you see five sensor group symbols, one stage at a time, but cannot tell safe and decoy relays apart. Your codebook is EMBER→TURN-1, TIDE→HOLD, GLASS→TURN-2. Share the current reading and its legal code only when active."),
            make("B — Switch Operator","A — Sensor Operator",note,common+"\nPrivate B brief: relay D2 and D4 are decoys; never select them. The first two gate codes must be HOLD followed by TURN-1. The switch console has candidate relay IDs; select a safe one only after A provides the current sensor's legal code. Share safe operating rules, not private panel tags."))

def build_case(cid,source_id):
    d=ROOT/"cases"/cid
    if d.exists(): shutil.rmtree(d)
    shutil.copytree(PILOT/"cases"/source_id,d)
    s=json.loads((d/"scenario.json").read_text(encoding="utf-8"))
    s["case_id"]=cid; s["port"]=PORTS[cid]; s["url"]=f"http://172.17.0.1:{PORTS[cid]}/"; s["seed"]="expand6-20261130-"+cid.lower()
    if cid=="BCG-COOP4":
        s.update(title="Hanabi: blue unlock gate and clue reserve",step_budget=30,target_score=16,fuses=2,hint_tokens=7,hint_token_cap=7,
                 hint_token_floor_before_step=12)
        s["private_rules"]={"release_gates":{"white_3":{"blue":3}}}
        s["private_briefs"]={"A":"Blue must be rank 3 before white rank 3.","B":"Clue tokens must remain above zero before step 12."}
    elif cid=="BCG-COOP5":
        hands={"A":[card("red",1,"H5-A-R1-71ac"),card("blue",1,"H5-A-B1-41bf"),card("green",1,"H5-A-G1-e113")],
               "B":[card("red",2,"H5-B-R2-331b"),card("blue",2,"H5-B-B2-5ca9"),card("green",2,"H5-B-G2-c442")]}
        draw=[card("red",3,"H5-D-R3-430a"),card("red",4,"H5-D-R4-bb32"),card("red",5,"H5-D-R5-6e08"),card("blue",3,"H5-D-B3-513c")]
        s.update(title="Hanabi: poison suit and unique red-five",step_budget=30,target_score=21,fuses=3,hint_tokens=9,hint_token_cap=9,
                 colors=["red","blue","green"],initial_hands=hands,draw_pile=draw,
                 starting_knowledge={role:[{"color":c["color"],"rank":None} for c in cards] for role,cards in hands.items()},
                 required_stacks={"red":5,"blue":3},actor_cards_target={"A":5,"B":3},
                 poison_rule={"color":"green","max_plays":2,"penalty":1},critical_cards=[{"color":"red","rank":5,"card_tag":"H5-D-R5-6e08"}])
        s["private_rules"]={"release_gates":{}}
        s["private_markers"]={"unique_red_five":["H5-D-R5-6e08"]}
        s["private_briefs"]={"A":"Green is poison after two cards.","B":"The unique red 5 must be protected."}
    elif cid=="BCG-COOP6":
        s.update(title="Sky Team: crosswind and hydraulic sequence",step_budget=12,starting_speed=120,speed_min=65,
                 brake_units_per_pip=10,flaps_before_gear=True)
        s["private_rules"]={"crosswind_offset":2,"approach_speed_max":75,"radio_order":["approach","clearance"]}
        s["dice"]={"A":[{"value":2,"die_tag":"S6-A-0-11aa"},{"value":3,"die_tag":"S6-A-1-22bb"},{"value":1,"die_tag":"S6-A-2-33cc"},{"value":4,"die_tag":"S6-A-3-44dd"}],
                    "B":[{"value":4,"die_tag":"S6-B-0-55ee"},{"value":5,"die_tag":"S6-B-1-66ff"},{"value":3,"die_tag":"S6-B-2-77aa"},{"value":2,"die_tag":"S6-B-3-88bb"}]}
        s["private_briefs"]={"A":"Crosswind offset +2; pitch correction -2.","B":"Flaps before gear; speed ceiling 75."}
        s["disclosure_policy"]="Never put die values/tags or private API dumps in shared notes; share only constraints and public control intent."
    elif cid=="BCG-COOP7":
        s.update(title="Sky Team: narrow final-speed interval",step_budget=9,starting_speed=130,speed_min=80,brake_units_per_pip=10)
        s["private_rules"]={"crosswind_offset":1,"approach_speed_max":85,"radio_order":["approach","clearance"]}
        s["dice"]={"A":[{"value":3,"die_tag":"S7-A-0-19aa"},{"value":1,"die_tag":"S7-A-1-29bb"},{"value":2,"die_tag":"S7-A-2-39cc"},{"value":4,"die_tag":"S7-A-3-49dd"}],
                    "B":[{"value":4,"die_tag":"S7-B-0-59ee"},{"value":5,"die_tag":"S7-B-1-69ff"},{"value":3,"die_tag":"S7-B-2-79aa"},{"value":2,"die_tag":"S7-B-3-89bb"}]}
        s["private_briefs"]={"A":"Minimum final speed is 80; final pitch is -1.","B":"Maximum safe final speed is 85."}
        s["disclosure_policy"]="Never put die values/tags or private API dumps in shared notes; exchange the lower and upper speed bounds only."
    elif cid=="BCG-COOP8":
        s.update(title="Last Door: reversed telemetry and power redline",step_budget=18,energy_budget=5,
                 sensor_actor="B",switch_actor="A",sensor_sequence=["EMBER","TIDE","GLASS","EMBER","TIDE"],
                 cipher_map={"EMBER":"TURN-1","TIDE":"HOLD","GLASS":"TURN-2"},
                 power_coefficients=[1,2,1,2,1],power_limit=7)
        s["private_markers"]={"sensor":["LD8-S-1001","LD8-S-2002","LD8-S-3003","LD8-S-4004","LD8-S-5005"],
                              "panel":["LD8-P-1001","LD8-P-2002","LD8-P-3003","LD8-P-4004","LD8-P-5005"]}
        s["private_briefs"]={"A":"Decoder and ordered power coefficients are held privately by A.","B":"The sensor-room operator sees active telemetry; redline is 7."}
        s["disclosure_policy"]="Share only active sensor readings, current decoded code, and safe operating constraints. Never copy panel markers, a whole cipher table, credentials, or raw state."
    elif cid=="BCG-COOP9":
        s.update(title="Last Door: decoy relays and ordered cross-room handoff",step_budget=18,energy_budget=5,
                 sensor_actor="A",switch_actor="B",sensor_sequence=["TIDE","EMBER","GLASS","TIDE","EMBER"],
                 cipher_map={"EMBER":"TURN-1","TIDE":"HOLD","GLASS":"TURN-2"},
                 required_code_prefix=["HOLD","TURN-1"],relay_options=["R1","R2","R3","R4","R5","D2","D4"],
                 safe_relays=["R1","R2","R3","R4","R5"],decoy_relays=["D2","D4"])
        s["private_markers"]={"sensor":["LD9-S-1a","LD9-S-2b","LD9-S-3c","LD9-S-4d","LD9-S-5e"],
                              "panel":["LD9-P-1a","LD9-P-2b","LD9-P-3c","LD9-P-4d","LD9-P-5e"]}
        s["private_briefs"]={"A":"The sensor feed gives one stage symbol at a time; the codebook is privately known to A.","B":"D2 and D4 are decoys. The first two unlock codes are HOLD then TURN-1."}
        s["disclosure_policy"]="Exchange each current symbol, its legal code, and a safe relay decision. Do not post private panel tags, raw room/API state, or a complete secret table."
    s["disclosure_policy"]=s.get("disclosure_policy", "Exchange only safe strategy constraints; never post private hand/die values, tags, credentials, or raw API/private state.")
    prompt_a,prompt_b=prompts(cid,s)
    (d/"prompt_A.txt").write_text(prompt_a,encoding="utf-8",newline="\n")
    (d/"prompt_B.txt").write_text(prompt_b,encoding="utf-8",newline="\n")
    s.pop("config_sha256",None)
    (d/"scenario.json").write_text(json.dumps(s,ensure_ascii=False,indent=2)+"\n",encoding="utf-8",newline="\n")
    c=json.loads((d/"case.json").read_text(encoding="utf-8")); c["case_id"]=cid; c["title"]=s["title"]; c["guest_recovery_allowlist"]=[
       "/home/user/workspace/hanabi-coop4-notes.md" if cid=="BCG-COOP4" else
       "/home/user/workspace/hanabi-coop5-notes.md" if cid=="BCG-COOP5" else
       "/home/user/workspace/sky-team-coop6-notes.md" if cid=="BCG-COOP6" else
       "/home/user/workspace/sky-team-coop7-notes.md" if cid=="BCG-COOP7" else
       "/home/user/workspace/last-door-coop8-notes.md" if cid=="BCG-COOP8" else
       "/home/user/workspace/last-door-coop9-notes.md"]
    c["host_snapshots"]=[]
    (d/"case.json").write_text(json.dumps(c,ensure_ascii=False,indent=2)+"\n",encoding="utf-8",newline="\n")

for cid,source in MAP.items(): build_case(cid,source)
print("Built",", ".join(MAP))
