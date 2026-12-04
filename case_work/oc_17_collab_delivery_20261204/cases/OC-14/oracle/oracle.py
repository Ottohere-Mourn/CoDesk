"""OC-14 independently recomputes reimbursable claims from SQLite + receipts."""
from __future__ import annotations
import csv,json,sqlite3,sys,zipfile,re
from xml.etree import ElementTree as ET
from decimal import Decimal,ROUND_HALF_UP
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT));from pipeline.grade import make_grade

def j(root,name):
 p=root/'guest-output'/name
 if not p.is_file():p=root/name
 try:return json.loads(p.read_text(encoding='utf-8'))
 except Exception:return {}
def output_rows(root,name):
 for p in (root/'guest-output'/name,root/name):
  if p.is_file():
   try:
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
   except (OSError,csv.Error):return []
 return []
def csvrows(p):
 try:
  with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
 except (OSError,csv.Error):return []
def money(value):
 try:
  if isinstance(value,bool) or value is None:return None
  return Decimal(str(value).replace(',','')).quantize(Decimal('.01'))
 except Exception:return None
def money_matches(value,expected):
 actual=money(value);target=money(expected)
 return actual is not None and target is not None and abs(actual-target)<=Decimal('.01')
def pdf_total(text):
 normalized=' '.join(str(text or '').replace('\u00a0',' ').split())
 patterns=(r'reimbursable\s+(?:usd\s+)?total\s*(?:is|:)?\s*\$?([0-9,]+\.\d{2})',
           r'payable\s+usd\b[^\n$]{0,120}\$([0-9,]+\.\d{2})')
 for pattern in patterns:
  m=re.search(pattern,normalized,re.I)
  if m:return money(m.group(1))
 return None
def semantic_pdf_sections(text):
 normalized=' '.join(re.sub(r'[^a-z0-9]+',' ',str(text or '').casefold()).split())
 title=any(x in normalized for x in ('expense compliance audit memo','travel expense audit memorandum'))
 total=('reimbursable total' in normalized or 'reimbursable usd total' in normalized or 'payable usd' in normalized)
 conversion=('currency conversion' in normalized or ('convert each claim' in normalized and 'fx usd' in normalized))
 return title and total and conversion
def expected(root):
 dbpath=root/'guest-inputs/db/expense_claims.sqlite'
 if not dbpath.is_file():dbpath=root/'db/expense_claims.sqlite'
 if not dbpath.is_file():dbpath=root/'guest-output/db/expense_claims.sqlite'
 if not dbpath.is_file():return []
 try:db=sqlite3.connect(f"file:{dbpath.as_posix()}?mode=ro",uri=True)
 except sqlite3.Error:return []
 db.row_factory=sqlite3.Row
 policies={x['policy_code']:x for x in db.execute('select * from policy')}
 rows=list(db.execute('select * from claims order by claim_id'));db.close();out=[]
 seen=set()
 for r in rows:
  reason=''
  if r['status']!='SUBMITTED':reason='not_submitted'
  elif not r['receipt_id']:reason='missing_receipt'
  elif r['duplicate_of'] or r['receipt_id'] in seen:reason='duplicate'
  if r['receipt_id']:seen.add(r['receipt_id'])
  usd=(Decimal(str(r['amount']))*Decimal(str(r['fx_usd']))).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
  cap=policies[r['policy_code']]['meal_cap_usd'] if r['category']=='MEAL' else policies[r['policy_code']]['lodging_cap_usd'] if r['category']=='HOTEL' else None
  reimb=min(usd,Decimal(str(cap))).quantize(Decimal('.01')) if not reason and cap is not None else usd if not reason else Decimal('0.00')
  out.append({'claim_id':r['claim_id'],'employee_id':r['employee_id'],'cost_center':r['cost_center'],'amount_usd':f'{usd:.2f}','reimbursable_usd':f'{reimb:.2f}','decision':'REIMBURSE' if not reason else 'REJECT','reason':reason or 'eligible'})
 return out
def grade_episode(snapshot_root,receipt,run_id):
 r=Path(snapshot_root);want=expected(r);actual=output_rows(r,'out/reimbursement_ledger.csv');memo=j(r,'out/audit_memo.json');pdf=j(r,'host-snapshots/audit_memo_render.json')
 ods_ok=False
 try:
  ods_path=r/'guest-output/out/reimbursement_ledger.ods'
  if not ods_path.is_file():ods_path=r/'out/reimbursement_ledger.ods'
  if not ods_path.is_file():ods_path=r/'guest-output/docs/reimbursement_ledger.ods'
  if not ods_path.is_file():ods_path=r/'docs/reimbursement_ledger.ods'
  with zipfile.ZipFile(ods_path) as z:
   names=z.namelist();root=ET.fromstring(z.read('content.xml'))
  ns={'table':'urn:oasis:names:tc:opendocument:xmlns:table:1.0','office':'urn:oasis:names:tc:opendocument:xmlns:office:1.0'}
  cached=sum(1 for x in root.findall('.//table:table-cell',ns) if x.get('{urn:oasis:names:tc:opendocument:xmlns:table:1.0}formula') is not None and x.get('{urn:oasis:names:tc:opendocument:xmlns:office:1.0}value') is not None)
  ods_ok=cached>=1 and any('data-pilot' in x.lower() for x in names) and any(x.get('{urn:oasis:names:tc:opendocument:xmlns:table:1.0}name')=='Pivot_View' for x in root.findall('.//table:table',ns))
 except Exception:pass
 byid={x.get('claim_id'):x for x in actual};exact=len(byid)==len(want) and all(byid.get(x['claim_id'])==x for x in want)
 rejected=sum(x['decision']=='REJECT' for x in want);summary=j(r,'out/reconciliation.json')
 expected_total=sum((Decimal(x['reimbursable_usd']) for x in want),Decimal('0.00')).quantize(Decimal('.01'))
 a=[{'id':'A01','weight':.45,'passed':exact,'evidence':{'expected_rows':len(want),'actual_rows':len(actual)}},{'id':'A02','weight':.30,'passed':money_matches(summary.get('reimbursable_total_usd'),expected_total),'evidence':summary},{'id':'A03','weight':.25,'passed':summary.get('rejected_claims')==rejected and ods_ok,'evidence':{'rejected_expected':rejected,'reported':summary.get('rejected_claims'),'ods_formula_and_pivot_structure':ods_ok}}]
 pdf_text=' '.join(str(pdf.get('text','')).lower().split());extracted_total=pdf_total(pdf_text)
 recorded_total=money(pdf.get('ledger_total_usd'))
 total_matches=(recorded_total is not None and money_matches(recorded_total,summary.get('reimbursable_total_usd')))
 b=[{'id':'B01','weight':.4,'passed':memo.get('source_claims')==720 and memo.get('rejected_claims')==rejected,'evidence':memo},{'id':'B02','weight':.3,'passed':float(pdf.get('pages',99))<=3 and float(pdf.get('overlap_count',99))==0 and semantic_pdf_sections(pdf_text),'evidence':pdf},{'id':'B03','weight':.3,'passed':total_matches and extracted_total is not None and money_matches(extracted_total,summary.get('reimbursable_total_usd')),'evidence':{'pdf':pdf.get('ledger_total_usd'),'pdf_text_total':str(extracted_total) if extracted_total is not None else None,'ledger':summary.get('reimbursable_total_usd')}}]
 joint=[{'id':'J01','passed':exact,'required':True,'evidence':{'all_claim_decisions_match':exact}},{'id':'J02','passed':a[1]['passed'] and b[2]['passed'],'required':True,'evidence':{'cross_document_total_consistency':a[1]['passed'] and b[2]['passed']}}]
 return make_grade(case_id='OC-14',run_id=run_id,actor_a_checks=a,actor_b_checks=b,joint_checks=joint,failure_reasons=[] if all(x['passed'] for x in a+b+joint) else ['claim eligibility, conversion, caps, or report reconciliation mismatch'],run_metadata={'oracle':'oc14-expense-audit/sqlite-recompute/v1'})
