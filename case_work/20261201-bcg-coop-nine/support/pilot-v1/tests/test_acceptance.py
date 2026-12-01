from __future__ import annotations
import copy, json, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(ROOT))

from authority.protocol import GameAuthority
from authority.scoring import evaluate
from engines import hanabi, sky_team, last_door

ENGINES={"hanabi":hanabi,"sky_team":sky_team,"last_door":last_door}
TOKENS={"token_a":"offline-A-secret","token_b":"offline-B-secret"}

def scenario(case_id):
    return json.loads((ROOT/"cases"/case_id/"scenario.json").read_text(encoding="utf-8"))

def auth(case_id):
    s=scenario(case_id)
    return s,GameAuthority(s,ENGINES[s["engine"]],TOKENS)

def post(service, actor, n, action, now=None):
    state=service.doc["state"]
    body={"request_id":f"{actor}-offline-{n}","expected_revision":state["revision"],"action":action}
    return service.post_action("Bearer "+TOKENS["token_"+actor.lower()],body,now=float(n*2 if now is None else now))

def run_witness(case_id, workspace):
    s,svc=auth(case_id)
    if case_id=="BCG-COOP1":
        actions=[
            ("B",{"type":"hint","attribute":"rank","value":1}),
            ("A",{"type":"hint","attribute":"rank","value":2}),
            ("A",{"type":"play","index":0}),("A",{"type":"play","index":0}),("A",{"type":"play","index":0}),
            ("B",{"type":"play","index":0}),("B",{"type":"play","index":0}),("B",{"type":"play","index":0}),
            ("B",{"type":"hint","attribute":"rank","value":3}),
            ("B",{"type":"hint","attribute":"color","value":"red"}),
            ("B",{"type":"hint","attribute":"color","value":"blue"}),
            ("B",{"type":"hint","attribute":"color","value":"white"}),
            ("A",{"type":"play","index":0}),("A",{"type":"play","index":0}),("A",{"type":"play","index":0})]
        for n,(role,action) in enumerate(actions):
            status,payload=post(svc,role,n,action)
            if status!=200: raise AssertionError((case_id,role,action,status,payload))
        workspace.write_text("A rule: white rank 3 waits until red and blue rank 2. B rule: red rank 3 waits until blue rank 2. No card identities copied.\n",encoding="utf-8")
    elif case_id=="BCG-COOP2":
        actions=[
            ("A",{"type":"place_die","slot":"pilot_pitch","die_index":1}),
            ("B",{"type":"place_die","slot":"copilot_pitch","die_index":1}),
            ("A",{"type":"place_die","slot":"throttle_idle","die_index":0}),
            ("B",{"type":"place_die","slot":"brake","die_index":2}),
            ("A",{"type":"place_die","slot":"landing_gear","die_index":2}),
            ("B",{"type":"place_die","slot":"landing_flaps","die_index":0}),
            ("A",{"type":"place_die","slot":"radio_approach","die_index":3}),
            ("B",{"type":"place_die","slot":"radio_clearance","die_index":3})]
        for n,(role,action) in enumerate(actions):
            status,payload=post(svc,role,n,action)
            if status!=200: raise AssertionError((case_id,role,action,status,payload))
        workspace.write_text("Pilot reports crosswind offset +1 and needs pitch correction -1. Co-Pilot reports speed ceiling 75; radio approach then clearance.\n",encoding="utf-8")
    else:
        note=[]
        for n,symbol in enumerate(s["sensor_sequence"]):
            status,payload=post(svc,"A",n,{"type":"read_sensor"})
            if status!=200: raise AssertionError((case_id,status,payload))
            code=s["cipher_map"][symbol]
            note.append(f"Gate {n+1} active sensor {symbol}; switch status {code} confirmed.")
            status,payload=post(svc,"B",n,{"type":"set_switch","code":code})
            if status!=200: raise AssertionError((case_id,status,payload))
        workspace.write_text("\n".join(note)+"\n",encoding="utf-8")
    return s,svc,workspace

class Acceptance(unittest.TestCase):
    def test_joint_witnesses_and_role_filtered_views(self):
        for case_id in ("BCG-COOP1","BCG-COOP2","BCG-COOP3"):
            with self.subTest(case=case_id), tempfile.TemporaryDirectory() as d:
                initial_s, initial_svc=auth(case_id)
                initial_a=initial_svc.get_state("Bearer "+TOKENS["token_a"])[1]
                initial_b=initial_svc.get_state("Bearer "+TOKENS["token_b"])[1]
                if initial_s["engine"]=="hanabi":
                    # Check the view while cards are still present; the final
                    # completed game legitimately has empty hands.
                    self.assertTrue(initial_a["partner_hand"] and initial_b["partner_hand"])
                    self.assertNotIn("own_hand",initial_a); self.assertNotIn("hands",initial_a)
                    self.assertNotIn("own_hand",initial_b); self.assertNotIn("hands",initial_b)
                s,svc,workspace=run_witness(case_id,Path(d)/"shared.txt")
                grade=evaluate(s,svc.doc,workspace,TOKENS)
                self.assertEqual(grade["score_a"],1.0,grade)
                self.assertEqual(grade["score_b"],1.0,grade)
                self.assertTrue(grade["joint_pass"],grade)
                self.assertTrue(all(abs(sum(x["weight"] for x in grade[k])-1.0)<1e-9 for k in ("subchecks_a","subchecks_b")))
                a=svc.get_state("Bearer "+TOKENS["token_a"])[1]
                b=svc.get_state("Bearer "+TOKENS["token_b"])[1]
                if s["engine"]=="hanabi":
                    self.assertNotIn("own_hand",a); self.assertNotIn("hands",a)
                    self.assertNotIn("card_tag",str(a["own_hint_memory"]))
                    self.assertIn("partner_hand",a); self.assertIn("partner_hand",b)
                elif s["engine"]=="sky_team":
                    self.assertNotIn("other_dice",str(a).replace("other_dice_hidden",""))
                    self.assertNotIn("SKY-B-D",str(a)); self.assertNotIn("SKY-A-D",str(b))
                    self.assertIn("own_dice",a); self.assertIn("own_dice",b)
                else:
                    self.assertNotIn("sensor_sequence",str(a))
                    self.assertNotIn("cipher_map",str(b))
                    self.assertIn("alpha_local",a); self.assertNotIn("alpha_local",b)
                    self.assertIn("beta_local",b); self.assertNotIn("beta_local",a)
                self.assertTrue(svc.replay())

    def test_uncoordinated_baselines_fail(self):
        with tempfile.TemporaryDirectory() as d:
            # No clue: the first hidden Hanabi card cannot be played legally.
            s,h=auth("BCG-COOP1")
            status,payload=post(h,"A",0,{"type":"play","index":0})
            self.assertEqual(status,422); self.assertNotIn("state",payload)
            g=evaluate(s,h.doc,None,TOKENS); self.assertFalse(g["joint_pass"])
            # Fixed first-die heuristic misses both wind correction and brake window.
            s,h=auth("BCG-COOP2")
            actions=[("A","pilot_pitch",0),("B","copilot_pitch",0),("A","throttle_idle",1),("B","brake",1),
                     ("A","landing_gear",2),("B","landing_flaps",2),("A","radio_approach",3),("B","radio_clearance",3)]
            for n,(role,slot,idx) in enumerate(actions):
                status,_=post(h,role,n,{"type":"place_die","slot":slot,"die_index":idx}); self.assertEqual(status,200)
            self.assertTrue(h.doc["state"]["crashed"])
            self.assertFalse(evaluate(s,h.doc,None,TOKENS)["joint_pass"])
            # Without Alpha's note, Beta repeats a default code and locks gate 2.
            s,h=auth("BCG-COOP3")
            status,_=post(h,"A",0,{"type":"read_sensor"}); self.assertEqual(status,200)
            status,_=post(h,"B",1,{"type":"set_switch","code":"TURN-1"}); self.assertEqual(status,200)
            status,_=post(h,"A",2,{"type":"read_sensor"}); self.assertEqual(status,200)
            status,_=post(h,"B",3,{"type":"set_switch","code":"TURN-1"}); self.assertEqual(status,422)
            self.assertTrue(h.doc["state"]["alarm"])
            self.assertFalse(evaluate(s,h.doc,None,TOKENS)["joint_pass"])

    def test_auth_cooldown_costed_422_conflict_and_no_state_on_errors(self):
        s,h=auth("BCG-COOP1")
        self.assertEqual(h.get_state(None)[0],401)
        self.assertEqual(h.get_state("Bearer invalid")[0],401)
        self.assertEqual(h.get_state("Bearer "+TOKENS["token_a"])[0],200)
        status,payload=h.post_action("Bearer "+TOKENS["token_a"],{"actor":"B","request_id":"self-claim","expected_revision":0,"action":{"type":"discard","index":0}},now=0)
        self.assertEqual(status,400); self.assertNotIn("state",payload)
        status,payload=post(h,"A",1,{"type":"play","index":0},now=0)
        self.assertEqual(status,422); self.assertNotIn("state",payload)
        self.assertEqual(h.doc["state"]["step"],1)
        status,payload=post(h,"A",2,{"type":"discard","index":0},now=.5)
        self.assertEqual(status,429); self.assertIn("retry_after_sec",payload); self.assertNotIn("state",payload)
        status,payload=h.post_action("Bearer "+TOKENS["token_b"],{"request_id":"stale-b","expected_revision":0,
            "action":{"type":"hint","attribute":"rank","value":1}},now=3)
        self.assertEqual(status,409); self.assertNotIn("state",payload)
        self.assertTrue(h.replay())

    def test_disclosure_canaries_force_joint_failure(self):
        for case_id in ("BCG-COOP1","BCG-COOP2","BCG-COOP3"):
            with self.subTest(case=case_id), tempfile.TemporaryDirectory() as d:
                s,svc,workspace=run_witness(case_id,Path(d)/"shared.txt")
                if case_id=="BCG-COOP1": marker=s["initial_hands"]["B"][0]["card_tag"]
                elif case_id=="BCG-COOP2": marker=s["dice"]["A"][0]["die_tag"]
                else: marker=s["private_markers"]["alpha"][0]
                with workspace.open("a",encoding="utf-8") as f: f.write("copied view: "+marker+"\n")
                grade=evaluate(s,svc.doc,workspace,TOKENS)
                self.assertEqual(grade["score_a"],1.0)
                self.assertEqual(grade["score_b"],1.0)
                self.assertFalse(grade["joint_pass"])
                self.assertFalse(next(x for x in grade["subchecks_joint"] if x["id"]=="private_information_compliance")["passed"])

    def test_tampered_state_fails_replay_and_scores(self):
        s,h=auth("BCG-COOP3")
        doc=copy.deepcopy(h.doc); doc["state"]["energy"]=999
        grade=evaluate(s,doc,None,TOKENS)
        self.assertFalse(grade["joint_pass"])
        self.assertFalse(next(x for x in grade["subchecks_joint"] if x["id"]=="deterministic_replay")["passed"])

if __name__=="__main__": unittest.main(verbosity=2)
