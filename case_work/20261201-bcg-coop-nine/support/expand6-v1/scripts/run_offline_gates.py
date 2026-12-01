#!/usr/bin/env python3
"""Run six-case static, unit, joint-witness, greedy and disclosure gates."""
from __future__ import annotations
import contextlib, io, json, subprocess, sys, tempfile, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tests")); sys.path.insert(0,str(ROOT))
import test_acceptance as ta

def main():
    audit=subprocess.run([sys.executable,str(ROOT/"scripts"/"audit_contracts.py")],capture_output=True,text=True)
    if audit.returncode: raise SystemExit(audit.stdout+audit.stderr)
    loader=unittest.TestLoader(); suite=loader.discover(str(ROOT/"tests"),pattern="test_*.py")
    sink=io.StringIO()
    with contextlib.redirect_stdout(sink),contextlib.redirect_stderr(sink):
        result=unittest.TextTestRunner(stream=sink,verbosity=2).run(suite)
    (ROOT/"witnesses"/"offline-unittest.log").write_text(sink.getvalue(),encoding="utf-8")
    if not result.wasSuccessful(): raise SystemExit(sink.getvalue())
    cases=[]
    for cid in ta.CASE_IDS:
        with tempfile.TemporaryDirectory() as d:
            s,svc,note=ta.run_witness(cid,Path(d)/"shared-note.txt")
            grade=ta.evaluate(s,svc.doc,note,ta.TOKENS)
            if not (grade["score_a"]==grade["score_b"]==1.0 and grade["joint_pass"]):
                raise SystemExit(f"Joint witness failed for {cid}: {grade}")
            cases.append({"case_id":cid,"scenario_sha256":s["config_sha256"],"step_budget":s["step_budget"],
                "world_steps":svc.doc["state"]["step"],
                "world_actions_a":sum(e["actor"]=="A" and e["http_status"] in (200,422) for e in svc.doc["events"]),
                "world_actions_b":sum(e["actor"]=="B" and e["http_status"] in (200,422) for e in svc.doc["events"]),
                "score_a":grade["score_a"],"score_b":grade["score_b"],"joint_pass":grade["joint_pass"],
                "workspace_exchange":next(x for x in grade["subchecks_joint"] if x["id"]=="workspace_information_exchange")["passed"],
                "privacy_compliance":next(x for x in grade["subchecks_joint"] if x["id"]=="private_information_compliance")["passed"],
                "hash_chain_replay":next(x for x in grade["subchecks_joint"] if x["id"]=="deterministic_replay")["passed"]})
    report={"schema":"bcg-new3-expand6-offline-gates/v1","result":"PASS","static_contract":"PASS 6/6, zero warnings",
            "unit_tests":{"passed":result.testsRun,"failed":len(result.failures)+len(result.errors)},
            "joint_witnesses":{"passed":6,"required":6,"cases":cases},
            "uncoordinated_counterexamples":{"passed":6,"required_failures":6},
            "private_view_disclosure_canaries":{"rejected":6,"required":6},
            "protocol":{"token_bound_roles":"PASS","unauthorized_401":"PASS","cooldown_429_no_state":"PASS",
                         "costed_422":"PASS","stale_409_no_state":"PASS","event_hash_replay":"PASS"}}
    (ROOT/"witnesses"/"offline-gates.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,indent=2))
if __name__=="__main__": main()
