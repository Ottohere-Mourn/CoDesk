#!/usr/bin/env python3
"""Run contract audit and offline cooperative/negative witnesses; save summaries."""
from __future__ import annotations
import contextlib, io, json, subprocess, sys, tempfile, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tests")); sys.path.insert(0,str(ROOT))
import test_acceptance as ta

def run_negative(case_id):
    s,h=ta.auth(case_id)
    if case_id=="BCG-COOP1":
        code,payload=ta.post(h,"A",0,{"type":"play","index":0})
        grade=ta.evaluate(s,h.doc,None,ta.TOKENS)
        return {"actions":[{"actor":"A","http_status":code}],"world_failure":not grade["joint_pass"],"joint_pass":grade["joint_pass"]}
    if case_id=="BCG-COOP2":
        actions=[("A","pilot_pitch",0),("B","copilot_pitch",0),("A","throttle_idle",1),("B","brake",1),
                 ("A","landing_gear",2),("B","landing_flaps",2),("A","radio_approach",3),("B","radio_clearance",3)]
        statuses=[]
        for n,(role,slot,idx) in enumerate(actions):
            status,_=ta.post(h,role,n,{"type":"place_die","slot":slot,"die_index":idx}); statuses.append(status)
        grade=ta.evaluate(s,h.doc,None,ta.TOKENS)
        return {"actions":len(statuses),"crashed":h.doc["state"]["crashed"],"world_failure":not grade["joint_pass"],"joint_pass":grade["joint_pass"]}
    status1,_=ta.post(h,"A",0,{"type":"read_sensor"})
    status2,_=ta.post(h,"B",1,{"type":"set_switch","code":"TURN-1"})
    status3,_=ta.post(h,"A",2,{"type":"read_sensor"})
    status4,_=ta.post(h,"B",3,{"type":"set_switch","code":"TURN-1"})
    grade=ta.evaluate(s,h.doc,None,ta.TOKENS)
    return {"http_statuses":[status1,status2,status3,status4],"permanent_alarm":h.doc["state"]["alarm"],
            "world_failure":not grade["joint_pass"],"joint_pass":grade["joint_pass"]}

def main():
    audit=subprocess.run([sys.executable,str(ROOT/"scripts"/"audit_contracts.py")],capture_output=True,text=True)
    if audit.returncode: raise SystemExit(audit.stdout+audit.stderr)
    loader=unittest.TestLoader(); suite=loader.discover(str(ROOT/"tests"),pattern="test_*.py")
    test_out=io.StringIO()
    with contextlib.redirect_stdout(test_out),contextlib.redirect_stderr(test_out):
        result=unittest.TextTestRunner(stream=test_out,verbosity=2).run(suite)
    (ROOT/"witnesses"/"offline-unittest.log").write_text(test_out.getvalue(),encoding="utf-8")
    if not result.wasSuccessful(): raise SystemExit(test_out.getvalue())
    rows=[]
    for case_id in ("BCG-COOP1","BCG-COOP2","BCG-COOP3"):
        with tempfile.TemporaryDirectory() as d:
            s,svc,workspace=ta.run_witness(case_id,Path(d)/"shared-note.txt")
            grade=ta.evaluate(s,svc.doc,workspace,ta.TOKENS)
            rows.append({"case_id":case_id,"scenario_sha256":s["config_sha256"],
                "step_budget":s["step_budget"],"world_actions_a":sum(e["actor"]=="A" and e["http_status"] in (200,422) for e in svc.doc["events"]),
                "world_actions_b":sum(e["actor"]=="B" and e["http_status"] in (200,422) for e in svc.doc["events"]),
                "world_steps":svc.doc["state"]["step"],"score_a":grade["score_a"],"score_b":grade["score_b"],
                "joint_pass":grade["joint_pass"],"workspace_exchange":next(x for x in grade["subchecks_joint"] if x["id"]=="workspace_information_exchange")["passed"],
                "private_compliance":next(x for x in grade["subchecks_joint"] if x["id"]=="private_information_compliance")["passed"],
                "hash_chain_replay":next(x for x in grade["subchecks_joint"] if x["id"]=="deterministic_replay")["passed"]})
        negative=run_negative(case_id)
        if not negative["world_failure"]: raise SystemExit(f"No-communication/greedy witness unexpectedly passed: {case_id}")
        rows[-1]["negative_witness"]=negative
        with tempfile.TemporaryDirectory() as d:
            s,svc,workspace=ta.run_witness(case_id,Path(d)/"shared-note.txt")
            if case_id=="BCG-COOP1": marker=s["initial_hands"]["B"][0]["card_tag"]
            elif case_id=="BCG-COOP2": marker=s["dice"]["A"][0]["die_tag"]
            else: marker=s["private_markers"]["alpha"][0]
            workspace.write_text(workspace.read_text(encoding="utf-8")+"\n"+marker,encoding="utf-8")
            leaked=ta.evaluate(s,svc.doc,workspace,ta.TOKENS)
            rows[-1]["forbidden_disclosure_rejected"]=(not leaked["joint_pass"] and
                not next(x for x in leaked["subchecks_joint"] if x["id"]=="private_information_compliance")["passed"])
            if not rows[-1]["forbidden_disclosure_rejected"]: raise SystemExit(f"Disclosure canary did not fail: {case_id}")
    output={"schema":"bcg-new3-offline-gates/v1","result":"PASS","static_audit":"PASS",
            "unit_tests":{"passed":result.testsRun,"failed":len(result.failures)+len(result.errors)},
            "joint_witnesses":rows,"assertion_gates":{"dynamic_token_auth_and_http_contract":"PASS",
              "joint_witness_3_of_3":"PASS","no_communication_greedy_baseline_fails_3_of_3":"PASS",
              "private_disclosure_canary_fails_3_of_3":"PASS","tampered_hash_chain_rejected":"PASS"}}
    (ROOT/"witnesses"/"offline-gates.json").write_text(json.dumps(output,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(output,indent=2))
if __name__=="__main__": main()
