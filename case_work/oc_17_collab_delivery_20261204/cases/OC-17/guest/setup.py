"""OC-17 independent project DAG and time-burn fixture builder."""
from __future__ import annotations
import argparse,csv,json,random,zipfile
from pathlib import Path
TEAMS=('Core','Platform','QA','Sec')
def build(root):
 if root.exists() and (not root.is_dir() or not (root/'.bc-case-assets').is_dir()):raise SystemExit('refusing overwrite of unmanaged workspace')
 for d in ('fixtures','spec','schedule','diagrams','deck','out','coordination'): (root/d).mkdir(parents=True,exist_ok=True)
 tasks=[]
 for i in range(1,46):
  tid='M4_PAYMENT_CUTOVER' if i==45 else f'T-{i:02d}'
  team=TEAMS[(i*7)%4]; priority='P0' if i in (1,8,18,45) else 'P1' if i%3 else 'P2'
  pred=''
  if i>1 and i%4==0:pred='T-01'
  if i==45:pred='T-44'
  tasks.append({'task_id':tid,'team':team,'priority':priority,'status':'SCHEDULED','duration_days':1+(i%2),'base_hours':5+(i%3)*2,'predecessors':pred,'optional_scope':'true' if priority=='P2' and i%2 else 'false'})
 with (root/'fixtures/tasks_dag.csv').open('w',newline='',encoding='utf-8') as f:
  w=csv.DictWriter(f,fieldnames=list(tasks[0]));w.writeheader();w.writerows(tasks)
 with (root/'fixtures/timesheet_burn.csv').open('w',newline='',encoding='utf-8') as f:
  w=csv.writer(f);w.writerow(['entry_id','task_id','team','week','hours','status'])
  for i in range(6000):w.writerow([f'W-{i:05d}',f'T-{i%45+1:02d}',TEAMS[i%4],i%6,round(1.0+(i%13)*.5,1),'POSTED' if i%17 else 'VOID'])
 (root/'spec/planning_rules.md').write_text('''# Roadmap planning rules\nRespect every predecessor edge. All P0/P1 work must be SCHEDULED; optional P2 items may be deferred only as `DEFERRED_V3_1`. `M4_PAYMENT_CUTOVER` must finish by Day 27. For each team and week, assigned task hours divided by 40 base-capacity hours must not exceed 110%. Contractor hours are at most 160 total and may be assigned only to Platform/QA parallelizable tasks. Publish the exact schedule columns from the actor brief; update the Draw flow dates and embed the exported image in the five-page Impress deck.\n''',encoding='utf-8')
 (root/'spec/slide-text.md').write_text('Five-page executive deck. Slide 1 critical path, Slide 2 team load, Slide 3 contractor allocation, Slide 4 deferred optional scope, Slide 5 risks and M4 date.',encoding='utf-8')
 ods='''<?xml version="1.0" encoding="UTF-8"?><office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" office:version="1.2"><office:body><office:spreadsheet><table:table table:name="Schedule"><table:table-row><table:table-cell office:value-type="string"><text:p>Milestone</text:p></table:table-cell><table:table-cell office:value-type="string"><text:p>Day</text:p></table:table-cell></table:table-row><table:table-row><table:table-cell office:value-type="string"><text:p>M4_PAYMENT_CUTOVER</text:p></table:table-cell><table:table-cell table:formula="of:=MAX([.B2:.B46])" office:value-type="float" office:value="0"><text:p>0</text:p></table:table-cell></table:table-row></table:table></office:spreadsheet></office:body></office:document-content>'''
 with zipfile.ZipFile(root/'schedule/roadmap_schedule.ods','w') as z:
  z.writestr('mimetype','application/vnd.oasis.opendocument.spreadsheet',compress_type=zipfile.ZIP_STORED);z.writestr('content.xml',ods);z.writestr('data-pilot-tables.xml','<data-pilot-tables stale="true"/>')
 def odf(path,mime,body):
  with zipfile.ZipFile(path,'w') as z:z.writestr('mimetype',mime,compress_type=zipfile.ZIP_STORED);z.writestr('content.xml',body)
 page='''<?xml version="1.0" encoding="UTF-8"?><office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0" office:version="1.2"><office:body><office:drawing><draw:page draw:name="Milestones"><draw:frame svg:x="2cm" svg:y="2cm" svg:width="20cm" svg:height="4cm"><draw:text-box><text:p>Milestone flow - initial revision</text:p></draw:text-box></draw:frame></draw:page></office:drawing></office:body></office:document-content>'''
 odf(root/'diagrams/milestone_flow.odg','application/vnd.oasis.opendocument.graphics',page)
 slides=''.join(f'<draw:page draw:name="Slide {i}"><draw:frame svg:x="2cm" svg:y="2cm" svg:width="20cm" svg:height="3cm"><draw:text-box><text:p>Steering deck slide {i}</text:p></draw:text-box></draw:frame></draw:page>' for i in range(1,6))
 deck='''<?xml version="1.0" encoding="UTF-8"?><office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0" office:version="1.2"><office:body><office:presentation>'''+slides+'''</office:presentation></office:body></office:document-content>'''
 odf(root/'deck/steering_deck.odp','application/vnd.oasis.opendocument.presentation',deck)
 return tasks
def main():
 p=argparse.ArgumentParser();p.add_argument('--workspace',type=Path,required=True);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[1]);p.add_argument('--case-id',default='OC-17');p.add_argument('--offline',action='store_true');a=p.parse_args()
 if a.case_id!='OC-17':raise SystemExit('OC-17 setup only')
 r=a.workspace/'oc-17'/'roadmap-replan'
 tasks=build(r)
 if not a.offline:
  import shutil,subprocess,os
  soffice=shutil.which('soffice') or shutil.which('libreoffice')
  if not soffice:raise SystemExit('LibreOffice required in Guest image')
  env=os.environ.copy();env['TMPDIR']=str(r/'tmp');Path(env['TMPDIR']).mkdir(exist_ok=True);env['HOME']=str(r/'.home');Path(env['HOME']).mkdir(exist_ok=True);uri=(r/'.lo-profile').as_uri()
  for mode,file in (('--calc','schedule/roadmap_schedule.ods'),('--draw','diagrams/milestone_flow.odg'),('--impress','deck/steering_deck.odp')):
   subprocess.Popen([soffice,'-env:UserInstallation='+uri,mode,str(r/file)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
 print(json.dumps({'case_id':'OC-17','tasks':len(tasks),'timesheet_rows':6000,'workspace':str(r)}))
if __name__=='__main__':main()
