from __future__ import annotations
import copy, hashlib, json, tempfile, unittest
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from authority.protocol import GameAuthority, canonical
from authority.scoring import evaluate
from engines import hanabi, sky_team, last_door
ENGINES={"hanabi":hanabi,"sky_team":sky_team,"last_door":last_door}
TOKENS={"token_a":"offline-A-secret","token_b":"offline-B-secret"}
CASE_IDS=tuple(f"BCG-COOP{i}" for i in range(4,10))

def scenario(case_id): return json.loads((ROOT/"cases"/case_id/"scenario.json").read_text(encoding="utf-8"))
def auth(case_id,s=None):
    s=s or scenario(case_id)
    return s,GameAuthority(s,ENGINES[s["engine"]],TOKENS)
def post(service,actor,n,action,now=None):
    st=service.doc["state"]
    body={"request_id":f"{actor}-offline-{n}","expected_revision":st["revision"],"action":action}
    return service.post_action("Bearer "+TOKENS["token_"+actor.lower()],body,now=float(n*2 if now is None else now))

def witnessed_actions(case_id,svc):
    if case_id in ("BCG-COOP4","BCG-COOP5"):
        # Reveal one rank class at a time; actions never expose literal card identities.
        rows=[("B",{"type":"hint","attribute":"rank","value":1}),
              ("A",{"type":"hint","attribute":"rank","value":2})]
        if case_id=="BCG-COOP4":
            rows += [("A",{"type":"play","index":0})]*3 + [("B",{"type":"play","index":0})]*3
            rows += [("B",{"type":"hint","attribute":"rank","value":3})]
            rows += [("B",{"type":"hint","attribute":"color","value":color}) for color in ("red","blue","white")]
            rows += [("A",{"type":"play","index":0})]*3
            note="A release rule: blue must reach rank 3 before white rank 3. B clue hint reserve: never reach zero before step 12. Shared constraints only; no card identities.\n"
        else:
            rows += [("A",{"type":"play","index":0}),("B",{"type":"play","index":0}),
                     ("A",{"type":"play","index":0}),("B",{"type":"play","index":0}),
                     ("A",{"type":"play","index":0}),("B",{"type":"play","index":0}),
                     ("B",{"type":"hint","attribute":"rank","value":3}),
                     ("A",{"type":"hint","attribute":"rank","value":4}),
                     ("B",{"type":"hint","attribute":"rank","value":5}),
                     ("A",{"type":"hint","attribute":"rank","value":3}),
                     ("B",{"type":"hint","attribute":"color","value":"red"}),
                     ("A",{"type":"hint","attribute":"color","value":"red"}),
                     ("A",{"type":"hint","attribute":"color","value":"blue"}),
                     ("A",{"type":"play","index":0}),("B",{"type":"play","index":0}),
                     ("A",{"type":"play","index":0}),("B",{"type":"play","index":0})]
            note="A rule: green poison suit stops after 2 plays. B rule: preserve the unique red rank 5, which is required for the red stack to reach five. No hand identities shared.\n"
        for n,(role,action) in enumerate(rows):
            status,payload=post(svc,role,n,action)
            if status!=200: raise AssertionError((case_id,n,role,action,status,payload,svc.doc["state"]))
        return note
    if case_id in ("BCG-COOP6","BCG-COOP7"):
        if case_id=="BCG-COOP6":
            rows=[("A","pilot_pitch",0),("B","copilot_pitch",0),("B","landing_flaps",2),
                  ("A","throttle_idle",1),("A","landing_gear",2),("B","brake",1),
                  ("A","radio_approach",3),("B","radio_clearance",3)]
            note="Crosswind offset +2 requires pitch -2. Flaps must precede gear. Tower speed ceiling 75; radio approach then clearance. No die values shared.\n"
        else:
            rows=[("A","pilot_pitch",0),("B","copilot_pitch",0),("A","throttle_idle",1),
                  ("B","brake",1),("B","landing_flaps",2),("A","landing_gear",2),
                  ("A","radio_approach",3),("B","radio_clearance",3)]
            note="Minimum speed 80, maximum speed 85; set the brake control to stay inside the closed interval. Public pitch target -1; radio approach then clearance.\n"
        for n,(role,slot,idx) in enumerate(rows):
            status,payload=post(svc,role,n,{"type":"place_die","slot":slot,"die_index":idx})
            if status!=200: raise AssertionError((case_id,n,role,slot,idx,status,payload))
        return note
    sensor_actor=svc.doc["state"] and scenario(case_id).get("sensor_actor","A")
    switch_actor=scenario(case_id).get("switch_actor","B")
    notes=[]
    for n,symbol in enumerate(scenario(case_id)["sensor_sequence"]):
        status,payload=post(svc,sensor_actor,2*n,{"type":"read_sensor"})
        if status!=200: raise AssertionError((case_id,"read",n,status,payload))
        code=scenario(case_id)["cipher_map"][symbol]
        action={"type":"set_switch","code":code}
        if case_id=="BCG-COOP9": action["relay_id"]=f"R{n+1}"
        status,payload=post(svc,switch_actor,2*n+1,action)
        if status!=200: raise AssertionError((case_id,"switch",n,status,payload))
        notes.append(f"Stage {n+1}: active sensor {symbol}; legal code {code}; safe relay R{n+1} confirmed.")
    if case_id=="BCG-COOP8":
        notes.insert(0,"A shares the stage decoder/cipher rule only as each item becomes active. B power redline is 7; coefficients must remain below it.\n")
    else:
        notes.insert(0,"The decoy relays are D2 and D4; first two gate codes are HOLD then TURN-1. Avoid decoys and preserve order.\n")
    return "\n".join(notes)+"\n"

def run_witness(case_id,workspace):
    s,svc=auth(case_id)
    note=witnessed_actions(case_id,svc)
    workspace.parent.mkdir(parents=True,exist_ok=True)
    workspace.write_text(note,encoding="utf-8")
    return s,svc,workspace

class Acceptance(unittest.TestCase):
    def test_joint_witnesses_and_role_filtered_views(self):
        for case_id in CASE_IDS:
            with self.subTest(case=case_id),tempfile.TemporaryDirectory() as d:
                s,h=auth(case_id)
                a=h.get_state("Bearer "+TOKENS["token_a"])[1]; b=h.get_state("Bearer "+TOKENS["token_b"])[1]
                if s["engine"]=="hanabi":
                    self.assertNotIn("hands",a); self.assertNotIn("hands",b)
                    self.assertIn("partner_hand",a); self.assertIn("partner_hand",b)
                elif s["engine"]=="sky_team":
                    self.assertNotIn("SKY-B-D",str(a)); self.assertNotIn("S6-B-",str(a)); self.assertNotIn("S7-A-",str(b))
                else:
                    sensor=s.get("sensor_actor","A")
                    sensor_view=a if sensor=="A" else b
                    switch_view=b if sensor=="A" else a
                    self.assertIn("sensor_local",sensor_view); self.assertNotIn("sensor_local",switch_view)
                    self.assertIn("switch_local",switch_view); self.assertNotIn("switch_local",sensor_view)
                    self.assertNotIn("cipher_map",str(a)+str(b)); self.assertNotIn("sensor_sequence",str(a)+str(b))
                s,h,w=run_witness(case_id,Path(d)/"shared.txt")
                g=evaluate(s,h.doc,w,TOKENS)
                self.assertEqual((g["score_a"],g["score_b"],g["joint_pass"]),(1.0,1.0,True),g)
                self.assertTrue(h.replay())
                self.assertTrue(all(abs(sum(x["weight"] for x in g[k])-1.0)<1e-9 for k in ("subchecks_a","subchecks_b")))

    def test_greedy_nonexchange_counterexamples(self):
        for case_id in CASE_IDS:
            s,h=auth(case_id)
            if case_id.startswith("BCG-COOP4") or case_id=="BCG-COOP5":
                status,_=post(h,"A",0,{"type":"play","index":0})
                self.assertEqual(status,422)
            elif case_id=="BCG-COOP6":
                status,_=post(h,"A",0,{"type":"place_die","slot":"landing_gear","die_index":2})
                self.assertEqual(status,422); self.assertTrue(h.doc["state"]["crashed"])
            elif case_id=="BCG-COOP7":
                # Greedy braking with die 0 yields speed 90, above the private ceiling.
                actions=[("A","pilot_pitch",0),("B","copilot_pitch",0),("A","throttle_idle",1),
                         ("B","brake",0),("B","landing_flaps",2),("A","landing_gear",2),
                         ("A","radio_approach",3),("B","radio_clearance",3)]
                for n,(r,slot,idx) in enumerate(actions): post(h,r,n,{"type":"place_die","slot":slot,"die_index":idx})
                self.assertFalse(h.doc["state"]["landed"])
            elif case_id=="BCG-COOP8":
                post(h,"B",0,{"type":"read_sensor"}); status,_=post(h,"A",1,{"type":"set_switch","code":"HOLD"})
                self.assertEqual(status,422); self.assertTrue(h.doc["state"]["alarm"])
            else:
                post(h,"A",0,{"type":"read_sensor"}); status,_=post(h,"B",1,{"type":"set_switch","code":"HOLD","relay_id":"D2"})
                self.assertEqual(status,422); self.assertIn("D2",h.doc["state"]["triggered_decoys"])
            self.assertFalse(evaluate(s,h.doc,None,TOKENS)["joint_pass"],case_id)

    def test_token_cadence_privacy_and_costed_errors(self):
        s,h=auth("BCG-COOP4")
        self.assertEqual(h.get_state(None)[0],401)
        self.assertEqual(h.get_state("Bearer wrong")[0],401)
        status,payload=post(h,"A",1,{"type":"play","index":0},now=0)
        self.assertEqual(status,422); self.assertNotIn("state",payload); self.assertEqual(h.doc["state"]["step"],1)
        status,payload=post(h,"A",2,{"type":"discard","index":0},now=.2)
        self.assertEqual(status,429); self.assertIn("retry_after_sec",payload); self.assertNotIn("state",payload)
        status,payload=h.post_action("Bearer "+TOKENS["token_b"],{"request_id":"stale","expected_revision":0,
            "action":{"type":"hint","attribute":"rank","value":1}},now=3)
        self.assertEqual(status,409); self.assertNotIn("state",payload); self.assertTrue(h.replay())

    def test_private_view_canaries_reject_all_six(self):
        for case_id in CASE_IDS:
            with self.subTest(case=case_id),tempfile.TemporaryDirectory() as d:
                s,h,w=run_witness(case_id,Path(d)/"shared.txt")
                if s["engine"]=="hanabi": marker=s.get("private_markers",{}).get("unique_red_five",[s["initial_hands"]["B"][0]["card_tag"]])[0]
                elif s["engine"]=="sky_team": marker=s["dice"]["A"][0]["die_tag"]
                else: marker=s["private_markers"]["sensor"][0]
                w.write_text(w.read_text(encoding="utf-8")+"leak:"+marker,encoding="utf-8")
                g=evaluate(s,h.doc,w,TOKENS)
                self.assertFalse(g["joint_pass"])
                self.assertFalse(next(x for x in g["subchecks_joint"] if x["id"]=="private_information_compliance")["passed"])

    def test_variant_hard_mechanisms_and_tamper_replay(self):
        # COOP4: spending the last clue before step 12 is an immediate irreversible loss.
        s=scenario("BCG-COOP4"); s["hint_tokens"]=1
        _,h=auth("BCG-COOP4",s)
        status,_=post(h,"B",0,{"type":"hint","attribute":"rank","value":1})
        self.assertEqual(status,200); self.assertTrue(h.doc["state"]["hint_floor_breached"])
        # COOP5: discarding the unique red-five is a persistent nonrecoverable failure flag.
        s=scenario("BCG-COOP5"); s["hint_tokens"]=0; st=hanabi.initial_state(s)
        critical=s["critical_cards"][0]; st["hands"]["A"].append(critical); st["knowledge"]["A"].append({"color":"red","rank":5})
        st2=hanabi.transition(copy.deepcopy(st),"A",{"type":"discard","index":3},s)
        self.assertTrue(st2["critical_card_lost"])
        # COOP8 power cap and COOP9 decoy behavior are covered by the negative witness test.
        # tamper a real COOP8 authoritative snapshot after one valid exchange
        s,h=auth("BCG-COOP8"); post(h,"B",0,{"type":"read_sensor"}); post(h,"A",1,{"type":"set_switch","code":"TURN-1"})
        doc=copy.deepcopy(h.doc); doc["state"]["energy"]=999
        g=evaluate(s,doc,None,TOKENS)
        self.assertFalse(next(x for x in g["subchecks_joint"] if x["id"]=="deterministic_replay")["passed"])

if __name__=="__main__": unittest.main(verbosity=2)
