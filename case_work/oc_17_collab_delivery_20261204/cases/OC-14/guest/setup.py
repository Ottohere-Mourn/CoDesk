"""Independent OC-14 travel-expense fixture builder."""
from __future__ import annotations
import argparse,csv,json,random,sqlite3,zipfile
from pathlib import Path

def build(root:Path):
    if root.exists() and (not root.is_dir() or not (root/'.bc-case-assets').is_dir()):raise SystemExit('refusing overwrite of unmanaged workspace')
    for d in ('fixtures','db','spec','out','docs','coordination'): (root/d).mkdir(parents=True,exist_ok=True)
    random.seed(14014)
    claims=[]
    for i in range(1,721):
        employee=f'E{i%47+1:03d}'; day=(i%28)+1
        amount=round(38.0+(i*17%421)+((i%7)*.37),2)
        currency=('USD','EUR','GBP')[i%3]
        fx={'USD':1.0,'EUR':1.08,'GBP':1.25}[currency]
        status=('SUBMITTED','APPROVED','VOID')[0 if i%13 else 1 if i%17 else 2]
        category=('AIR','HOTEL','MEAL','GROUND')[i%4]
        receipt=f'R-{i:05d}' if i%19 else ''
        dup_of=f'R-{i-1:05d}' if i%101==0 else ''
        claim={'claim_id':f'C-{i:05d}','employee_id':employee,'date':f'2026-10-{day:02d}',
          'category':category,'currency':currency,'amount':f'{amount:.2f}','fx_usd':f'{fx:.4f}',
          'status':status,'receipt_id':receipt,'duplicate_of':dup_of,
          'cost_center':f'CC-{i%8+1:02d}','policy_code':('P1','P2','P3')[i%3]}
        claims.append(claim)
    with (root/'fixtures/claims.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(claims[0]));w.writeheader();w.writerows(claims)
    db=sqlite3.connect(root/'db/expense_claims.sqlite')
    db.executescript('CREATE TABLE claims(claim_id TEXT PRIMARY KEY, employee_id TEXT, date TEXT, category TEXT, currency TEXT, amount REAL, fx_usd REAL, status TEXT, receipt_id TEXT, duplicate_of TEXT, cost_center TEXT, policy_code TEXT); CREATE INDEX claims_status_idx ON claims(status); CREATE TABLE policy(policy_code TEXT PRIMARY KEY, meal_cap_usd REAL, lodging_cap_usd REAL, receipt_required INTEGER);')
    db.executemany('INSERT INTO claims VALUES(:claim_id,:employee_id,:date,:category,:currency,:amount,:fx_usd,:status,:receipt_id,:duplicate_of,:cost_center,:policy_code)',claims)
    db.executemany('INSERT INTO policy VALUES(?,?,?,?)',[('P1',85,240,1),('P2',100,300,1),('P3',75,210,1)])
    db.commit();db.close()
    (root/'spec/audit-rules.md').write_text('''# Travel reimbursement rules\nUse only SUBMITTED records. Exclude VOID/APPROVED, missing receipt IDs, and any row with duplicate_of populated. Convert amount to USD using row fx_usd (round each claim to cents, half-up). Meals are reimbursable up to the policy meal_cap_usd; lodging up to lodging_cap_usd; AIR and GROUND are reimbursable in full after receipt and duplicate checks. Preserve rejected claims with a reason. Reconcile by employee and cost center.\n''',encoding='utf-8')
    ods=root/'docs/reimbursement_ledger.ods'
    ods_xml='''<?xml version="1.0" encoding="UTF-8"?><office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" office:version="1.2"><office:body><office:spreadsheet><table:table table:name="Ledger"><table:table-row><table:table-cell office:value-type="string"><text:p>Employee</text:p></table:table-cell><table:table-cell office:value-type="string"><text:p>Reimbursable USD</text:p></table:table-cell></table:table-row><table:table-row><table:table-cell table:formula="of:=SUM([.B2:.B721])" office:value-type="float" office:value="0"><text:p>0</text:p></table:table-cell></table:table-row></table:table></office:spreadsheet></office:body></office:document-content>'''
    with zipfile.ZipFile(ods,'w') as z:
        z.writestr('mimetype','application/vnd.oasis.opendocument.spreadsheet',compress_type=zipfile.ZIP_STORED);z.writestr('content.xml',ods_xml);z.writestr('data-pilot-tables.xml','<data-pilot-tables stale="true"/>')
    # Fail-closed initial-state evidence: the task requires the final ledger,
    # memo and rendered-PDF audit, which are only written after reconciliation.
    # A well-formed empty bootstrap must not appear as a successful solution.
    for path in (root/'out/reimbursement_ledger.csv',root/'out/reconciliation.json',root/'out/audit_memo.json',root/'host-snapshots/audit_memo_render.json'):
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text('' if path.suffix=='.csv' else '{}\n',encoding='utf-8')
    (root/'out/reimbursement_ledger.ods').write_bytes(b'')
    (root/'out/audit_memo.pdf').write_bytes(b'')
    return claims

def main():
    p=argparse.ArgumentParser();p.add_argument('--workspace',type=Path,required=True);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[1]);p.add_argument('--case-id',default='OC-14');p.add_argument('--offline',action='store_true');a=p.parse_args()
    if a.case_id!='OC-14':raise SystemExit('OC-14 setup only')
    r=a.workspace/'oc-14'/'expense-audit'
    claims=build(r)
    if not a.offline:
        import shutil,subprocess,os
        soffice=shutil.which('soffice') or shutil.which('libreoffice')
        if not soffice:raise SystemExit('LibreOffice is required in the Guest image')
        env=os.environ.copy();env['TMPDIR']=str(r/'tmp');Path(env['TMPDIR']).mkdir(exist_ok=True)
        profile=(r/'.lo-profile').as_uri();env['HOME']=str(r/'.home');Path(env['HOME']).mkdir(exist_ok=True)
        subprocess.Popen([soffice,'-env:UserInstallation='+profile,'--calc',str(r/'docs/reimbursement_ledger.ods')],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
    print(json.dumps({'case_id':'OC-14','claims':len(claims),'workspace':str(r),'offline':a.offline}))
if __name__=='__main__':main()
