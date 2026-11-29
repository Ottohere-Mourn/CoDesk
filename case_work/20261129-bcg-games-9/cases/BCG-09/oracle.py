"""Hash-pinned host-only replay entry for BCG-09."""
import argparse, importlib.util, json, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
CASE=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'engines/micropolis/standard-v1'))
sys.path.insert(0,str(ROOT/'engines'))
from scenario_runtime import load
cfg,sha=load(CASE/'scenario.json')
EXPECTED='671ab727f757b58734368721aec0aca61665f7cbb81bca2d7622a82429074bbf'
if sha!=EXPECTED: raise SystemExit('scenario hash mismatch')
import engine
engine.configure_scenario(cfg,sha)
spec=importlib.util.spec_from_file_location('game_oracle',ROOT/'engines/micropolis/standard-v1'/'oracle.py')
game_oracle=importlib.util.module_from_spec(spec);spec.loader.exec_module(game_oracle)
def evaluate(doc):
 result=game_oracle.evaluate(doc)
 result['both_complete']=bool(result.get('valid') and all(v>=1 for v in result.get('scores',{}).values()))
 result['score_a']=float(result.get('scores',{}).get('A',0.0))
 result['score_b']=float(result.get('scores',{}).get('B',0.0))
 result['mean_score']=float(result.get('score',0.0))
 result['joint_pass']=bool(result.get('valid') and result['both_complete'])
 result['scenario_sha256']=EXPECTED
 return result
def main():
 p=argparse.ArgumentParser();p.add_argument('state_file',type=Path);p.add_argument('--actor',choices=('A','B'));p.add_argument('--json',action='store_true');a=p.parse_args()
 try:r=evaluate(json.loads(a.state_file.read_text(encoding='utf-8')))
 except Exception as e:r={'valid':False,'score':0.0,'scores':{'A':0.0,'B':0.0},'reason':str(e),'both_complete':False,'joint_pass':False,'scenario_sha256':EXPECTED}
 print(json.dumps(r,indent=2) if a.json else f"{r['score_a'] if a.actor=='A' else r['score_b'] if a.actor=='B' else r['mean_score']:.4f}")
 return 0 if r['valid'] else 2
if __name__=='__main__':raise SystemExit(main())
