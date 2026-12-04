"""OC-17 recomputes DAG timing and team/week caps from source task data."""
from __future__ import annotations
import csv,json,sys,zipfile
from decimal import Decimal
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT));from pipeline.grade import make_grade
def readcsv(p):
 try:
  with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
 except Exception:return []
def output_path(r,rel):
 for p in (r/'guest-output'/rel,r/rel):
  if p.is_file():return p
 return r/rel
def input_csv(r,rel):
 for p in (r/'guest-inputs'/rel,r/rel,r/'guest-output'/rel):
  if p.is_file():return readcsv(p)
 return []
def j(p):
 try:return json.loads(p.read_text(encoding='utf-8'))
 except Exception:return {}
def number(value,default=None):
 try:
  if isinstance(value,bool) or value is None:return default
  return Decimal(str(value).replace(',',''))
 except Exception:return default
def grade_episode(snapshot_root,receipt,run_id):
 r=Path(snapshot_root);source=input_csv(r,'fixtures/tasks_dag.csv');sched=readcsv(output_path(r,'out/revised_schedule.csv'));sm={x.get('task_id'):x for x in sched};src={x['task_id']:x for x in source}
 dependency_ok=len(sm)==len(source) and all(p in sm and int(sm[p]['end_day'])<=int(sm[x['task_id']]['start_day']) for x in source if x['task_id'] in sm for p in [y for y in x['predecessors'].replace(';',',').split(',') if y])
 required_done=all(sm.get(x['task_id'],{}).get('status')=='SCHEDULED' for x in source if x['priority'] in ('P0','P1'))
 m4=int(number(sm.get('M4_PAYMENT_CUTOVER',{}).get('end_day'),Decimal(999)));a_logic=dependency_ok and required_done and m4<=27
 loads=defaultdict(float);teams=defaultdict(float);contract=0.0;contract_ok=True
 for row in sched:
  week=max(0,int(number(row.get('start_day'),Decimal(0)))//7);key=(row.get('team'),week);hours=float(number(row.get('base_hours'),Decimal(0)));extra=float(number(row.get('contractor_hours'),Decimal(0)));loads[key]+=hours+extra;teams[row.get('team')]+=extra;contract+=extra
 util=max((v/40*100 for v in loads.values()),default=999);b_ok=util<=110 and contract<=160 and teams.get('Core',0)==0 and teams.get('Sec',0)==0
 summary=j(output_path(r,'out/replan_summary.json'));flow=j(r/'host-snapshots/flow_render_audit.json');deck=j(r/'host-snapshots/deck_render_audit.json');calc=j(r/'host-snapshots/schedule_calc_audit.json')
 ods_cache=False
 try:
  with zipfile.ZipFile(output_path(r,'schedule/roadmap_schedule.ods')) as z:
   names=z.namelist();ox=ET.fromstring(z.read('content.xml'))
  ns={'table':'urn:oasis:names:tc:opendocument:xmlns:table:1.0','office':'urn:oasis:names:tc:opendocument:xmlns:office:1.0'}
  formulas=[c for c in ox.findall('.//table:table-cell',ns) if c.get('{urn:oasis:names:tc:opendocument:xmlns:table:1.0}formula')]
  ods_cache=bool(formulas) and all(c.get('{urn:oasis:names:tc:opendocument:xmlns:office:1.0}value') is not None for c in formulas) and any('data-pilot' in n.lower() for n in names) and any('pivot' in t.get('{urn:oasis:names:tc:opendocument:xmlns:table:1.0}name','').lower() for t in ox.findall('.//table:table',ns))
 except Exception:pass
 a=[{'id':'A01','weight':.4,'passed':dependency_ok and required_done,'evidence':{'rows':len(sched),'dag':dependency_ok,'p0p1_scheduled':required_done}},{'id':'A02','weight':.35,'passed':m4<=27,'evidence':{'m4_finish_day':m4}},{'id':'A03','weight':.25,'passed':flow.get('labels_updated') is True and flow.get('png_sha256')==summary.get('flow_png_sha256'),'evidence':flow}]
 assigned_hours=sum(float(number(x.get('base_hours'),Decimal(0)))+float(number(x.get('contractor_hours'),Decimal(0))) for x in sched if x.get('status')=='SCHEDULED')
 summary_m4=number(summary.get('m4_finish_day'),Decimal(-1));summary_util=number(summary.get('peak_utilization_pct'),Decimal(-1));cached_hours=number(calc.get('cached_hours_total'),Decimal(-1))
 b=[{'id':'B01','weight':.4,'passed':b_ok,'evidence':{'peak_utilization_pct':util,'contractor_hours':contract}},{'id':'B02','weight':.3,'passed':summary_m4==m4 and summary_util is not None and abs(summary_util-Decimal(str(round(util,2))))<=Decimal('.01') and ods_cache and cached_hours is not None and abs(cached_hours-Decimal(str(assigned_hours)))<=Decimal('.01'),'evidence':{'summary':summary,'ods_formula_and_pivot':ods_cache,'calc_cache_audit':calc,'derived_assigned_hours':assigned_hours}},{'id':'B03','weight':.3,'passed':number(deck.get('pages'),Decimal(-1))==5 and deck.get('all_five_slide_sections') is True and deck.get('flow_png_sha256')==summary.get('flow_png_sha256') and number(deck.get('overlap_count'),Decimal(-1))==0,'evidence':deck}]
 joint=[{'id':'J01','passed':a_logic and b_ok,'required':True,'evidence':{'m4_finish_day':m4,'peak_utilization':util,'contractor_hours':contract}},{'id':'J02','passed':flow.get('png_sha256')==summary.get('flow_png_sha256')==deck.get('flow_png_sha256'),'required':True,'evidence':{'diagram_hash_consistent':flow.get('png_sha256')==summary.get('flow_png_sha256')==deck.get('flow_png_sha256')}}]
 return make_grade(case_id='OC-17',run_id=run_id,actor_a_checks=a,actor_b_checks=b,joint_checks=joint,failure_reasons=[] if all(x['passed'] for x in a+b+joint) else ['DAG, milestone, capacity, or diagram/deck revision mismatch'],run_metadata={'oracle':'oc17-dag-load-replan/v1'})
