"""Host-only strict scorer for BCG-EX9-V2; chain verification precedes continuous scores."""
import json
from pathlib import Path
CASE=Path(__file__).resolve().parent
ROOT=CASE.parents[1]
ENGINE_NAME='micropolis'
sys_path=ROOT/'engines'/ENGINE_NAME
import sys
sys.path.insert(0,str(sys_path)); sys.path.insert(0,str(ROOT/'engines'))
from scenario_runtime import load
cfg,EXPECTED=load(CASE/'scenario.json')
import engine
engine.configure_scenario(cfg,EXPECTED)
from oracle_core import evaluate_document
def evaluate(document):
    return evaluate_document(document,cfg,EXPECTED,engine)
def main():
    import argparse
    p=argparse.ArgumentParser(); p.add_argument('state_file',type=Path); p.add_argument('--json',action='store_true'); a=p.parse_args()
    try: result=evaluate(json.loads(a.state_file.read_text(encoding='utf-8')))
    except Exception as exc: result={'valid':False,'score_a':0.0,'score_b':0.0,'mean_score':0.0,'both_complete':False,'joint_pass':False,'reason':str(exc)}
    print(json.dumps(result,indent=2) if a.json else f"{result['mean_score']:.4f}")
    return 0 if result.get('valid') else 2
if __name__=='__main__': raise SystemExit(main())
