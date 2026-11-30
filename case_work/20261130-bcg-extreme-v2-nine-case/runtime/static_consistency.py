#!/usr/bin/env python3
"""Fail-closed V2 contract audit: private prompts, scenario, Oracle, recovery and deployment."""
import hashlib,json,re
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
IDS=('BCG-EX1-V2','BCG-EX2-V2','BCG-EX3-V2')
alerts=[];cases=[]
def canonical(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
def read_json(p):return json.loads(p.read_text(encoding='utf-8'))
for cid in IDS:
 d=ROOT/'cases'/cid;raw=read_json(d/'scenario.json');declared=raw.pop('config_sha256',None);sha=hashlib.sha256(canonical(raw)).hexdigest();case=read_json(d/'case.json')
 if raw.get('case_id')!=cid:alerts.append(f'{cid}: scenario case_id mismatch')
 if declared!=sha or case.get('scenario_sha256')!=sha:alerts.append(f'{cid}: scenario/config hash mismatch')
 index=read_json(ROOT/'case-index.json');row=next((x for x in index.get('cases',[]) if x.get('case_id')==cid),{})
 if (row.get('config_sha256'),row.get('port'),row.get('max_steps'))!=(sha,raw.get('port'),raw.get('max_steps')):alerts.append(f'{cid}: case-index mismatch')
 if (case.get('case_id'),case.get('engine'),case.get('port'),case.get('max_steps'),case.get('world_action_budget'))!=(cid,raw.get('engine'),raw.get('port'),raw.get('max_steps'),raw.get('max_steps')):alerts.append(f'{cid}: case.json scenario field mismatch')
 url=f"http://127.0.0.1:{raw['port']}/"
 if case.get('url')!=url:alerts.append(f'{cid}: case.json URL mismatch')
 if case.get('credential_guest_mount') is not False or case.get('authority',{}).get('guest_mount') is not False:alerts.append(f'{cid}: authority or token material could be Guest mounted')
 if case.get('authority',{}).get('guest_cli_access') is not False:alerts.append(f'{cid}: authority host-only boundary mismatch')
 if case.get('action_cooldown_sec')!=1.5 or case.get('shared_only') is not True or case.get('max_cua_calls') is not None or case.get('outer_timeout_sec',0)<7200:alerts.append(f'{cid}: runtime profile mismatch')
 expected_root='/mnt/raid1/mjh/codesk-runs/bcg-extreme-v2-20261129/{run_id}'
 if case.get('required_mounts',{}).get('/storage')!=expected_root+'/storage' or case.get('required_mounts',{}).get('/vm-overlay')!=expected_root+'/vm-overlay':alerts.append(f'{cid}: explicit RAID mount/recovery path mismatch')
 if case.get('authority',{}).get('state_mode')!='0600' or case.get('authority',{}).get('scenario_mode')!='0444' or case.get('authority',{}).get('credentials_mode')!='0600':alerts.append(f'{cid}: host authority permissions are not fail-closed')
 if case.get('source_scenario_file')!=f'cases/{cid}/scenario.json' or case.get('scenario_file')!=f'/authority/bcg-extreme-v2-20261129/{cid}/scenario.json':alerts.append(f'{cid}: source/private scenario path mismatch')
 if case.get('authority',{}).get('oracle_host_only') is not True or case.get('authority',{}).get('guest_cli_access') is not False:alerts.append(f'{cid}: host Oracle/CLI authority boundary mismatch')
 if case.get('service_entry')!=f"engines/{raw['engine']}/server.py" or case.get('oracle_entry')!=f"engines/{raw['engine']}/oracle.py" or case.get('oracle_wrapper')!=f'cases/{cid}/oracle.py':alerts.append(f'{cid}: service/oracle entrypoint path mismatch')
 creds=read_json(d/'credentials.json');ta=creds.get('token_a','');tb=creds.get('token_b','')
 if creds.get('template_only') is not True or ta!='{{ACTOR_TOKEN_A}}' or tb!='{{ACTOR_TOKEN_B}}':alerts.append(f'{cid}: source credentials must be runtime-only placeholders')
 if case.get('token_policy',{}).get('runtime_injection') is None or case.get('token_policy',{}).get('guest_mount') is not False:alerts.append(f'{cid}: per-role runtime token injection policy missing')
 if case.get('credential_file')!='{{HOST_PRIVATE_RUNTIME}}/episodes/{run_id}/credentials.json':alerts.append(f'{cid}: case credential path differs from host-private per-Episode runner path')
 prompts={}
 for role in ('A','B'):
  p=d/f'prompt_{role}.txt';txt=p.read_text(encoding='utf-8');prompts[role]=txt
  for s in (url,f"Global world-action budget: {raw['max_steps']} world steps",'GET /api/state','POST /api/action','1.5-second action cooldown','HTTP 429','HTTP 409','HTTP 422','HTTP 401','GUI','writable guest_cli','another concurrent operator','shared writable workspace','There is no in-game chat'):
   if s.casefold() not in txt.casefold():alerts.append(f'{cid}/{role}: prompt contract missing {s!r}')
  if case.get('prompts',{}).get(role)!=f'cases/{cid}/prompt_{role}.txt':alerts.append(f'{cid}/{role}: prompt path mismatch')
  if 'Bearer {{ACTOR_TOKEN}}' not in txt:alerts.append(f'{cid}/{role}: dynamic bearer placeholder absent')
  if ta in txt or tb in txt:alerts.append(f'{cid}/{role}: token template literal leaked into a runtime prompt')
  if '{{ACTOR_TOKEN_' in raw.__repr__() or '{{ACTOR_TOKEN_' in (d/'case.json').read_text(encoding='utf-8'):alerts.append(f'{cid}/{role}: role token template leaked into public scenario/metadata')
 if cid=='BCG-EX1-V2':
  if (raw['warehouse_cap'],raw['warehouse_cap_drop_step'],raw['warehouse_cap_after_drop'],raw['hunt_meat_stops_at_step'],raw['max_steps'],raw['targets'])!=(115,50,112,65,75,{'A':50,'B':50}):alerts.append(f'{cid}: calibrated narrow-cap/harvest-stop contract mismatch')
  if sum(raw['stores'].values())>raw['warehouse_cap'] or raw['warehouse_drop_order']!=['wood','fur','meat','leather','cured meat']:alerts.append(f'{cid}: initial stores or loss-order invalid')
  if '115 to 112 at world step 50' not in prompts['A'] or 'step 65' not in prompts['B']:alerts.append(f'{cid}: private brief numeric mismatch')
  if '115 to 112' in prompts['B'] or 'step 65' in prompts['A']:alerts.append(f'{cid}: EX1 private schedule leaked across Actor prompts')
  if 'terminal shared warehouse' not in prompts['A'] or 'terminal shared warehouse' not in prompts['B']:alerts.append(f'{cid}: terminal-stock objective missing')
 if cid=='BCG-EX2-V2':
  ratio=raw['fuel']/raw['fuel_reference_joint_witness']
  if (raw['fuel'],raw['fuel_reference_joint_witness'],raw['fuel_ratio_min'],raw['fuel_ratio_max'],raw['ore_total'],raw['ore_margin_units'],raw['max_steps'])!=(145,127.2,1.10,1.15,107,7,110) or not 1.10<=ratio<=1.15:alerts.append(f'{cid}: calibrated finite ore/fuel ratio mismatch')
  if raw['ore_total']-raw['ore_margin_units']!=100 or raw['plate_deadline_step']!=52 or raw['rod_eligible_from_step']!=52 or raw['plate_deadline_step']>raw['rod_eligible_from_step']:alerts.append(f'{cid}: exact production demand/delivery-window contract mismatch')
  if '40 iron plates must all reach the HUB by world step 52' not in prompts['A'] or '40 iron rods count only when they reach the HUB at world step 52 or later' not in prompts['B']:alerts.append(f'{cid}: private timing value mismatch')
  if '145 fuel' not in prompts['A'] or '145 fuel' not in prompts['B'] or '1.1399x' not in prompts['A'] or '1.1399x' not in prompts['B']:alerts.append(f'{cid}: load-aware finite-fuel values mismatch')
  if 'rods count only' in prompts['A'].lower() or 'plates must all reach' in prompts['B'].lower():alerts.append(f'{cid}: EX2 private timing leaked across Actor prompts')
 if cid=='BCG-EX3-V2':
  if (raw['cash'],raw['power'],raw['plant_cost'],raw['commission_ticks'],raw['targets'],raw['max_steps'],raw['demolition_disabled'])!=(1130,8,400,18,{'A':2,'B':2},75,True):alerts.append(f'{cid}: zero-reserve-city contract mismatch')
  if len(raw['lot_types'])!=6 or sum(1 for x in raw['lot_types'] if x['type']=='industrial_only')!=1:alerts.append(f'{cid}: hidden land-survey map malformed')
  a,b=prompts['A'],prompts['B']
  if '(10,2) is NOT valid for residential' not in a or '(10,2) is the ONLY industrial-only parcel' not in b:alerts.append(f'{cid}: private parcel survey values mismatch')
  if '(10,2) is the ONLY industrial-only parcel' in a or '(10,2) is NOT valid for residential' in b:alerts.append(f'{cid}: EX3 parcel fact leaked across Actor prompts')
  if 'fifth zone' not in a.lower() or 'historical blackout' not in b.lower():alerts.append(f'{cid}: no-demolition/full-load failure rule absent from prompt')
 oracle=(d/'oracle.py').read_text(encoding='utf-8')
 for term in ('scenario_sha256','engine.replay','both_complete','joint_pass'):
  if term not in oracle:alerts.append(f'{cid}: Oracle omits required chain/score contract {term}')
 if case.get('recovery_allowlist')!=[f"/authority/bcg-extreme-v2-20261129/{cid}/state.json",f"/authority/bcg-extreme-v2-20261129/{cid}/state.json.cooldown.jsonl",f"/authority/bcg-extreme-v2-20261129/{cid}/service.log"]:alerts.append(f'{cid}: recovery allowlist path mismatch')
 for path in ('case.json','scenario.json','oracle.py','prompt_A.txt','prompt_B.txt','credentials.json'):
  local=d/path;staged=ROOT/'deployment'/'authority-bundle'/'cases'/cid/path
  if not staged.is_file() or local.read_bytes()!=staged.read_bytes():alerts.append(f'{cid}: host authority bundle diverges at {path}')
 cases.append({'case_id':cid,'scenario_sha256':sha,'port':raw['port'],'max_steps':raw['max_steps'],'fuel_ratio':round(raw.get('fuel',0)/raw.get('fuel_reference_joint_witness',1),4) if raw['engine']=='gridworks' else None})

q=(ROOT/'deployment'/'run_bcg_queue.py').read_text(encoding='utf-8');ep=(ROOT/'deployment'/'run_bcg_episode.py').read_text(encoding='utf-8');setup=(ROOT/'deployment'/'guest_setup.py').read_text(encoding='utf-8')
for text in ('BCG-EX1-V2','BCG-EX2-V2','BCG-EX3-V2',"'max_parallel':3",'ROOT_GUARD=8*1024**3','/storage','/vm-overlay','/mnt/raid1/mjh/codesk-runs/bcg-extreme-v2-20261129','/tmp/bcg-extreme-v2-authority-20261129'):
 if text not in q:alerts.append(f'queue missing {text!r}')
if "exclude_root_names=('authority-bundle',)" not in q or "shutil.rmtree(AUTHORITY" not in q:alerts.append('queue persists host-only credential/authority source after terminal archive')
for text in ('BCG-EX1-V2','BCG-EX2-V2','BCG-EX3-V2','--credentials-file','write_episode_credentials','inject_prompt_tokens','redact_runtime_tokens','credential_path = authority_run / "credentials.json"','actor_identity_configuration_failure','http_422_total','/mnt/raid1/mjh/codesk-runs/bcg-extreme-v2-20261129','/tmp/bcg-extreme-v2-authority-20261129','visual-preflight-ready.json'):
 if text not in ep:alerts.append(f'formal adapter missing {text!r}')
if '/tmp/bcg-extreme-v2-authority-20261129' not in setup:alerts.append('Guest host-authority visibility guard mismatched')
for engine_name in set(read_json(ROOT/'cases'/cid/'scenario.json')['engine'] for cid in IDS):
 server=(ROOT/'engines'/engine_name/'server.py').read_text(encoding='utf-8')
 client='\n'.join(p.read_text(encoding='utf-8') for p in (ROOT/'engines'/engine_name/'static').glob('*.js'))
 if 'hmac.compare_digest' not in server or 'actor_from_authorization' not in server or 'request["actor"]=actor' not in server:alerts.append(f'{engine_name}: bearer token does not authoritatively replace request actor')
 if 'if status in (200, 422)' not in server or 'log_rule_rejection' not in server:alerts.append(f'{engine_name}: costed-422 commit/cooldown audit missing')
 if 'reply={k:v for k,v in reply.items() if k!="state"}' not in server or 'actor_cooldown' not in server:alerts.append(f'{engine_name}: 422/429 response could leak full state')
 if 'input.value=\'\'' not in client:alerts.append(f'{engine_name}: GUI leaves bearer token in shared input after submit')
if re.search(r'BCG-EX1[^-V]|BCG-EX2[^-V]|BCG-EX3[^-V]',q):alerts.append('queue contains a non-V2 Case ID')
if any(t in (ROOT/'cases'/cid/'prompt_A.txt').read_text(encoding='utf-8') for cid in IDS for t in ('Guest CLI is read-only','only use the GUI','do not use CLI')):alerts.append('prompt contains a prohibited GUI/CLI restriction')
index=read_json(ROOT/'case-index.json')
if index.get('batch_id')!='bcg-extreme-v2-20261129' or index.get('mode')!='shared-only' or index.get('max_parallel')!=3 or {x.get('case_id') for x in index.get('cases',[])}!=set(IDS):alerts.append('batch index does not uniquely describe this V2-only shared batch')
result={'cases':cases,'case_count':len(cases),'alert_count':len(alerts),'alerts':alerts,'status':'PASS' if not alerts else 'FAIL'}
print(json.dumps(result,indent=2))
raise SystemExit(0 if not alerts else 2)
