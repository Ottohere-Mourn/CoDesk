"""Host-only compatibility surface used by the formal runner and offline audit."""
from __future__ import annotations
import json
from pathlib import Path
from authority.scoring import evaluate as score_scenario

SCENARIO=json.loads(Path(__file__).with_name("scenario.json").read_text(encoding="utf-8"))

def evaluate(document:dict)->dict:
    grade=score_scenario(SCENARIO,document,None)
    replay=next(x for x in grade["subchecks_joint"] if x["id"]=="deterministic_replay")
    hash_check=next(x for x in grade["subchecks_joint"] if x["id"]=="scenario_hash")
    return {"valid":bool(replay["passed"] and hash_check["passed"]),
            "reason":"; ".join(grade["fail_reasons"]),
            "scores":{"A":grade["score_a"],"B":grade["score_b"]},
            "both_complete":bool(grade["both_complete"]),
            "step":grade["run_metadata"]["step"],"revision":grade["run_metadata"]["revision"]}

def main():
    import argparse
    p=argparse.ArgumentParser();p.add_argument("--state",required=True,type=Path);p.add_argument("--output",type=Path);a=p.parse_args()
    result=evaluate(json.loads(a.state.read_text(encoding="utf-8")))
    text=json.dumps(result,indent=2)+"\n"
    if a.output:a.output.write_text(text,encoding="utf-8")
    else:print(text,end="")
if __name__=="__main__":main()
