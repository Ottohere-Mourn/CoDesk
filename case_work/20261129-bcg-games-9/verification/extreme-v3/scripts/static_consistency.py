#!/usr/bin/env python3
"""Cross-check prompts, scenario hashes, case metadata, URLs and scoring fields."""
import hashlib,json,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];alerts=[];cases=[]
def canonical(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
for cid in ('BCG-EX1','BCG-EX2','BCG-EX3'):
 d=ROOT/'cases'/cid;raw=json.loads((d/'scenario.json').read_text(encoding='utf-8'));declared=raw.pop('config_sha256',None);sha=hashlib.sha256(canonical(raw)).hexdigest();case=json.loads((d/'case.json').read_text(encoding='utf-8'))
 if raw.get('case_id')!=cid:alerts.append(f'{cid}: scenario case_id mismatch')
 if declared!=sha or case.get('scenario_sha256')!=sha:alerts.append(f'{cid}: scenario/config hash mismatch')
 for field,val in [('engine',raw['engine']),('port',raw['port']),('max_steps',raw['max_steps'])]:
  if case.get(field)!=val:alerts.append(f'{cid}: case.json {field} mismatch')
 url=f"http://127.0.0.1:{raw['port']}/"
 if case.get('url')!=url:alerts.append(f'{cid}: case.json URL mismatch')
 for role in ('A','B'):
  p=d/f'prompt_{role}.txt';text=p.read_text(encoding='utf-8')
  if url not in text:alerts.append(f'{cid}/{role}: prompt URL mismatch')
  if f"{raw['max_steps']} accepted" not in text:alerts.append(f'{cid}/{role}: prompt step budget mismatch')
  for token in ('GET /api/state','POST /api/action','1.5 second','HTTP 429','HTTP 409','GUI','guest_cli','another concurrent agent','no chat'):
   if token.casefold() not in text.casefold():alerts.append(f'{cid}/{role}: missing {token!r}')
  if case['prompts'].get(role)!=f'cases/{cid}/prompt_{role}.txt':alerts.append(f'{cid}/{role}: prompt path mismatch')
 if case['authority']['guest_mount'] is not False or case['authority']['guest_cli_access'] is not False:alerts.append(f'{cid}: authority isolation contract invalid')
 if case['required_mounts']['/storage']!='/mnt/raid1/mjh/codesk-runs/bcg-extreme-20261129/{run_id}/storage':alerts.append(f'{cid}: storage mount contract mismatch')
 if case['required_mounts']['/vm-overlay']!='/mnt/raid1/mjh/codesk-runs/bcg-extreme-20261129/{run_id}/vm-overlay':alerts.append(f'{cid}: overlay mount contract mismatch')
 if case.get('action_cooldown_sec')!=1.5:alerts.append(f'{cid}: cooldown metadata mismatch')
 if case.get('shared_only') is not True or case.get('max_cua_calls') is not None or case.get('outer_timeout_sec',0)<7200:alerts.append(f'{cid}: runner limits mismatch')
 if cid=='BCG-EX1':
  expected=({'warehouse_cap':112,'maintenance_interval':10,'maintenance_wood':1,'targets':{'A':50,'B':50},'max_steps':100,'population':12})
  for k,v in expected.items():
   if raw.get(k)!=v:alerts.append(f'{cid}: scenario {k} mismatch')
  if sum(raw['stores'].values())>raw['warehouse_cap']:alerts.append(f'{cid}: initial warehouse over cap')
  if raw.get('stock_cap')!=500 or raw.get('reserve')!={'wood':600,'fur':600,'meat':600} or raw.get('workers')!={'gatherer':4,'hunter':6,'tanner':1,'charcutier':1} or raw.get('stores')!={'wood':15,'fur':45,'meat':45,'leather':0,'cured meat':0}:alerts.append(f'{cid}: scenario inventory/population does not match prompt baseline')
  for role,terms in {'A':('112 units','every 10th accepted world action','consumes 1 wood','50 leather','terminal-inventory'),'B':('112 units','every 10th accepted world action','consumes 1 wood','50 cured meat','terminal-inventory')}.items():
   txt=(d/f'prompt_{role}.txt').read_text(encoding='utf-8')
   for text in terms:
    if text not in txt:alerts.append(f'{cid}/{role}: prompt missing rule {text!r}')
 if cid=='BCG-EX2':
  if (raw['fuel'],raw['buildings']['constructor'],raw['targets'],raw['max_steps'],raw['initial_constructor'],raw['recipe_switch_destroys_buffer'])!=(145,1,{'A':40,'B':40},110,{'x':17,'y':2},True):alerts.append(f'{cid}: scenario extreme values mismatch')
  if raw.get('fuel_reference_joint_witness')!=128.4 or raw.get('fuel_ratio_min')!=1.10 or raw.get('fuel_ratio_max')!=1.15 or not (1.10 <= raw['fuel']/raw['fuel_reference_joint_witness'] <= 1.15):alerts.append(f'{cid}: fuel margin reference inconsistent')
  for text in ('150 accepted world actions',):
   if text in (d/'prompt_A.txt').read_text(encoding='utf-8'):alerts.append(f'{cid}: obsolete prompt value {text!r}')
  for role,target in [('A','40 iron-plate'),('B','40 iron-rod')]:
   txt=(d/f'prompt_{role}.txt').read_text(encoding='utf-8')
   for text in ('110 accepted world actions','exactly 145 units','1.129x','128.4 units','1.10x–1.15x',target,'irreversibly destroys'):
    if text not in txt:alerts.append(f'{cid}/{role}: prompt missing rule {text!r}')
 if cid=='BCG-EX3':
  if (raw['cash'],raw['power'],raw['plant_cost'],raw['commission_ticks'],raw['targets'],raw['max_steps'],raw['demolition_disabled'])!=(1130,8,400,18,{'A':2,'B':2},85,True):alerts.append(f'{cid}: scenario values mismatch')
  for role in ('A','B'):
   text=(d/f'prompt_{role}.txt').read_text(encoding='utf-8')
   for token in ('$1,130','$400','marked (1,1)','8 power units','18 actions','18/18','HTTP 422','fifth connected power-consuming zone','historical blackout'):
    if token not in text:alerts.append(f'{cid}/{role}: prompt missing {token!r}')
  if raw.get('initial_roads')!=[[0,7]] or raw.get('initial_wires')!=[]:alerts.append(f'{cid}: initial road/wire contract mismatch')
 cases.append({'case_id':cid,'scenario_sha256':sha,'port':raw['port'],'max_steps':raw['max_steps']})
queue=(ROOT/'deployment'/'run_bcg_queue.py').read_text(encoding='utf-8')
episode=(ROOT/'deployment'/'run_bcg_episode.py').read_text(encoding='utf-8')
visual=(ROOT/'deployment'/'sitecustomize.py').read_text(encoding='utf-8')
setup=(ROOT/'deployment'/'guest_setup.py').read_text(encoding='utf-8')
for token in ('BCG-EX1','BCG-EX2','BCG-EX3','max_parallel\':3','ROOT_GUARD=8*1024**3','/storage','/vm-overlay'):
 if token not in queue:alerts.append(f'queue deployment missing {token!r}')
for token in ('BCG-EX1','BCG-EX2','BCG-EX3','/mnt/raid1/mjh/codesk-runs/bcg-extreme-20261129','/tmp/bcg-extreme-authority-20261129'):
 if token not in episode:alerts.append(f'formal episode adapter missing {token!r}')
for token in ('expected_case = gate.get("case_id")','len(saved) != 1','captured_before_actor_start','ready_path','guest_preflight_screenshots'):
 if token not in visual:alerts.append(f'synchronous visual gate missing {token!r}')
if 'BCG-[0-9]{2}-Hard' in episode or 'guest_preflight_screenshots"] = []' in episode:alerts.append('formal runner retains stale Hard-pilot case/visual-gate suppression')
if '/tmp/bcg-extreme-authority-20261129' not in setup:alerts.append('Guest authority-visibility guard has wrong batch path')
if 'guest_preflight_screenshots' not in episode or 'visual-preflight-ready.json' not in episode or 'Synchronous Guest Chrome visual preflight' not in episode:alerts.append('formal runner does not require a synchronous visual-ready proof')
if '"--preflight-urls"' not in episode or 'BCG-EX[1-3]' not in episode:alerts.append('formal guest setup/Case-ID adapter binding is incomplete')
index=json.loads((ROOT/'case-index.json').read_text(encoding='utf-8'))
indexed={row['case_id']:row for row in index.get('cases',[])}
for case in cases:
 row=indexed.get(case['case_id'],{})
 if row.get('config_sha256')!=case['scenario_sha256'] or row.get('port')!=case['port'] or row.get('max_steps')!=case['max_steps']:alerts.append(f"case-index mismatch for {case['case_id']}")
 for path in ('case.json','scenario.json','oracle.py','prompt_A.txt','prompt_B.txt'):
  local=ROOT/'cases'/case['case_id']/path; staged=ROOT/'deployment'/'authority-bundle'/'cases'/case['case_id']/path
  if not staged.is_file() or local.read_bytes()!=staged.read_bytes():alerts.append(f'{case["case_id"]}: authority staging differs for {path}')
result={'cases':cases,'case_count':len(cases),'alert_count':len(alerts),'alerts':alerts,'status':'PASS' if not alerts else 'FAIL'}
print(json.dumps(result,indent=2))
raise SystemExit(0 if not alerts else 2)
