"""OC-12 independent restore-chain, RPO and deduplicated-capacity Oracle."""
from __future__ import annotations
import csv, hashlib, json, sqlite3, sys, zipfile
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
from pipeline.grade import make_grade
TIB=1_099_511_627_776
INCIDENT='2026-11-15T03:00:00Z'
PLAN_KEYS={'snapshot_id','created_utc','rpo_minutes','bytes_total','tib_total','object_ids','object_count','restore_order','manifest_sha256','git_sha'}
METRIC_KEYS={'selected_snapshot_id','verified_object_count','excluded_object_count','bytes_total','tib_total','rpo_minutes','restore_order','manifest_sha256','git_sha'}

def _path(root:Path, rel:str)->Path:
    for p in (root/'guest-output'/rel,root/'guest-inputs'/rel,root/rel):
        if p.is_file(): return p
    return root/rel

def _json(root:Path, rel:str)->dict:
    try:return json.loads(_path(root,rel).read_text(encoding='utf-8'))
    except (OSError,json.JSONDecodeError):return {}

def _jsonl(root:Path, rel:str)->list[dict]:
    p=_path(root,rel)
    if not p.is_file():return []
    out=[]
    for line in p.read_text(encoding='utf-8').splitlines():
        try:out.append(json.loads(line))
        except json.JSONDecodeError:out.append({'_invalid_json':True})
    return out

def _manifest_record_sha(r:dict)->str:
    return hashlib.sha256('|'.join((str(r.get('object_id','')),str(r.get('snapshot_id','')),
      str(r.get('content_sha256','')),str(r.get('size_bytes','')),str(r.get('parent_object_id') or ''))).encode()).hexdigest()

def _db_objects(root:Path)->dict:
    p=_path(root,'db/recovery.sqlite')
    if not p.is_file():return {}
    try:
        db=sqlite3.connect(f'file:{p.as_posix()}?mode=ro',uri=True)
        db.row_factory=sqlite3.Row
        out={str(r['object_id']):dict(r) for r in db.execute('SELECT * FROM object')}
        db.close();return out
    except (sqlite3.Error,KeyError):return {}

def _snapshot_rows(records:list[dict], sid:str)->dict[str,dict]:
    return {str(r.get('object_id')):r for r in records if r.get('snapshot_id')==sid and r.get('object_id')}

def _chain_valid(oid:str, sid:str, snapshot_map:dict[str,dict], all_map:dict[str,dict])->bool:
    seen=set(); cur=oid
    while cur:
        if cur in seen:return False
        seen.add(cur)
        r=snapshot_map.get(cur)
        if not r or r.get('snapshot_id')!=sid:return False
        if r.get('hash_status')!='valid' or r.get('expected_sha256')!=r.get('observed_sha256') or _manifest_record_sha(r)!=r.get('expected_sha256'):return False
        parent=r.get('parent_object_id')
        if parent:
            pr=all_map.get(str(parent))
            if not pr or pr.get('snapshot_id')!=sid:return False
        cur=str(parent) if parent else ''
    return True

def _chain_status(snapshot_map:dict[str,dict], all_map:dict[str,dict])->dict[str,bool]:
    """Linear-time parent-chain validation with memoized ancestors."""
    status:dict[str,bool]={}
    for start in snapshot_map:
        if start in status: continue
        path=[]; local=set(); cur=start; good=True
        while cur:
            if cur in status:
                good=status[cur]; break
            if cur in local:
                good=False; break
            local.add(cur); path.append(cur)
            row=snapshot_map.get(cur)
            if not row or row.get('snapshot_id')!=snapshot_map[start].get('snapshot_id') or row.get('hash_status')!='valid' or row.get('expected_sha256')!=row.get('observed_sha256') or _manifest_record_sha(row)!=row.get('expected_sha256'):
                good=False; break
            parent=row.get('parent_object_id')
            if parent:
                p=str(parent); parent_row=all_map.get(p)
                if not parent_row or parent_row.get('snapshot_id')!=row.get('snapshot_id') or p not in snapshot_map:
                    good=False; break
                cur=p
            else:
                good=True; break
        for oid in reversed(path): status[oid]=good
    return status

def _ods_state(path:Path)->dict:
    info={'exists':path.is_file(),'formula_cache_count':0,'datapilot':False,'cached_numbers':[]}
    try:
        with zipfile.ZipFile(path) as z:
            xml=z.read('content.xml'); root=ET.fromstring(xml)
            ns={'t':'urn:oasis:names:tc:opendocument:xmlns:table:1.0','o':'urn:oasis:names:tc:opendocument:xmlns:office:1.0'}
            cells=root.findall('.//t:table-cell',ns)
            info['formula_cache_count']=sum(1 for c in cells if c.get('{urn:oasis:names:tc:opendocument:xmlns:table:1.0}formula') is not None and c.get('{urn:oasis:names:tc:opendocument:xmlns:office:1.0}value') is not None)
            info['cached_numbers']=[float(c.get('{urn:oasis:names:tc:opendocument:xmlns:office:1.0}value')) for c in cells if c.get('{urn:oasis:names:tc:opendocument:xmlns:office:1.0}value') is not None and c.get('{urn:oasis:names:tc:opendocument:xmlns:office:1.0}value-type','float') in ('float','currency','percentage')]
            info['datapilot']=any('data-pilot' in n.lower() or 'pivot' in n.lower() for n in z.namelist())
    except (OSError,zipfile.BadZipFile,KeyError,ET.ParseError):pass
    return info

def grade_episode(snapshot_root:str|Path, receipt:dict, run_id:str, *, offline_test_authority:bool=False)->dict:
    root=Path(snapshot_root); plan=_json(root,'out/restore_plan.json'); metrics=_json(root,'out/rehearsal_metrics.json')
    records=_jsonl(root,'fixtures/object_manifest.jsonl'); manifest_map={str(r.get('object_id')):r for r in records if r.get('object_id')}
    db_map=_db_objects(root); selected=[str(x) for x in plan.get('object_ids',[]) if isinstance(x,(str,int))]
    sid=str(plan.get('snapshot_id','')); snapmap=_snapshot_rows(records,sid)
    ids_unique=len(selected)==len(set(selected)) and bool(selected)
    exists_all=ids_unique and all(x in snapmap and x in db_map for x in selected)
    db_manifest_equal=exists_all and all(all(str(db_map[x].get(k))==str(snapmap[x].get(k)) for k in ('object_id','snapshot_id','content_sha256','size_bytes','expected_sha256','observed_sha256','hash_status','parent_object_id')) for x in selected)
    chain_map=_chain_status(snapmap,manifest_map)
    chain=exists_all and db_manifest_equal and all(chain_map.get(x,False) for x in selected)
    selected_records=[snapmap[x] for x in selected if x in snapmap]
    unique_content={str(r.get('content_sha256')):int(r.get('size_bytes',0)) for r in selected_records}
    bytes_total=sum(unique_content.values()); tib_total=bytes_total/TIB
    candidate_rows=snapmap
    candidate_chain_map=_chain_status(candidate_rows,manifest_map)
    complete_candidate=bool(candidate_rows) and all(candidate_chain_map.get(x,False) for x in candidate_rows)
    # The incident clock is public and fixed in the runbook; compute age here instead of trusting output.
    try:
        created=datetime.fromisoformat(str(plan.get('created_utc','')).replace('Z','+00:00'))
        incident=datetime.fromisoformat(INCIDENT.replace('Z','+00:00'))
        rpo_actual=int((incident-created).total_seconds()/60)
    except (ValueError,TypeError):rpo_actual=-1
    rpo_ok=rpo_actual>=0 and rpo_actual<=60 and int(plan.get('rpo_minutes',-2) or -2)==rpo_actual and complete_candidate
    order=['identity','database','application','validation']
    order_ok=plan.get('restore_order')==order
    expected_manifest=hashlib.sha256('\n'.join(sorted(selected)).encode()).hexdigest()
    plan_schema=set(plan)==PLAN_KEYS and int(plan.get('object_count',-1) or -1)==len(selected)
    metrics_schema=set(metrics)==METRIC_KEYS
    metrics_ok=metrics_schema and metrics.get('selected_snapshot_id')==sid and metrics.get('verified_object_count')==len(selected_records) and metrics.get('bytes_total')==bytes_total and abs(float(metrics.get('tib_total',-1) or -1)-tib_total)<1e-9 and metrics.get('rpo_minutes')==rpo_actual and metrics.get('restore_order')==order and metrics.get('manifest_sha256')==expected_manifest==plan.get('manifest_sha256') and metrics.get('git_sha')==plan.get('git_sha')
    capacity_ok=bytes_total==int(plan.get('bytes_total',-1) or -1) and abs(float(plan.get('tib_total',-1) or -1)-tib_total)<1e-9 and 2.90<=tib_total<=2.96 and tib_total<=3.0
    # The public contract requires unique IDs and sorted IDs only when forming
    # the canonical hash. Preserve the submitted JSON order for review; sort a
    # temporary copy solely for the digest.
    plan_ok=plan_schema and expected_manifest==plan.get('manifest_sha256') and len(selected)==len(snapmap)
    audit=_json(root,'host-snapshots/recovery_document_audit.json')
    truth=_json(root,'host-snapshots/restore_truth.json')
    host=_json(root,'host-snapshots/dual-role-attestation-receipt.json')
    ods=_ods_state(_path(root,'docs/capacity_matrix.ods'))
    doc_ok=audit.get('runbook_pages',99)<=4 and audit.get('deck_pages')==5 and audit.get('layout_overlap_px')==0 and audit.get('runbook_semantic_sections') is True and audit.get('capacity_chart_matches_plan') is True
    wanted_calc=[float(len(selected)),float(bytes_total),float(tib_total),float(rpo_actual)]
    cached=ods.get('cached_numbers',[])
    calc_values_ok=all(any(abs(v-w)<=max(0.01,abs(w)*1e-9) for v in cached) for w in wanted_calc)
    calc_ok=ods['formula_cache_count']>=4 and ods['datapilot'] is True and calc_values_ok
    # The admission unit test may inject an explicitly marked mock receipt in
    # memory.  It is never serialized to the Episode tree and cannot be
    # accepted by the production default.  Real runs still require the
    # post-teardown Host receipt file above.
    unit_mock = receipt.get('offline_unit_receipt') if isinstance(receipt,dict) else None
    test_host_receipt=(offline_test_authority and isinstance(unit_mock,dict)
      and unit_mock.get('evidence_kind')=='unit_test_mock'
      and unit_mock.get('case_id')=='OC-12'
      and unit_mock.get('revision')==expected_manifest
      and {x.get('role') for x in unit_mock.get('approvals',[])}=={'A','B'}
      and all(x.get('ui_verified') is True for x in unit_mock.get('approvals',[])))
    real_host_receipt=(host.get('test_fixture') is not True)
    effective_host=unit_mock if test_host_receipt else host
    host_roles={x.get('role'):x for x in effective_host.get('approvals',[])} if isinstance(effective_host,dict) else {}
    host_ok=effective_host.get('case_id')=='OC-12' and effective_host.get('revision')==expected_manifest and set(host_roles)=={'A','B'} and all(host_roles[x].get('ui_verified') is True for x in ('A','B')) and (real_host_receipt or test_host_receipt)
    host_ok=host_ok and truth.get('required_restore_order')==order and truth.get('incident_utc')==INCIDENT
    schema_and_metrics=plan_ok and metrics_ok and db_manifest_equal
    a=[
      {'id':'A01','weight':.35,'passed':chain,'evidence':{'unique_selected':ids_unique,'database_matches_manifest':db_manifest_equal,'full_parent_chain_valid':chain}},
      {'id':'A02','weight':.25,'passed':sid=='R-0200' and plan_ok,'evidence':{'selected_snapshot_id':sid,'selected_count':len(selected),'object_count':plan.get('object_count')}},
      {'id':'A03','weight':.25,'passed':capacity_ok,'evidence':{'deduplicated_bytes':bytes_total,'tib_total':tib_total}},
      {'id':'A04','weight':.15,'passed':schema_and_metrics,'evidence':{'plan_schema':plan_schema,'metrics_schema_and_values':metrics_ok,'manifest_sha256':expected_manifest}},
    ]
    b=[
      {'id':'B01','weight':.30,'passed':rpo_ok and order_ok,'evidence':{'rpo_minutes_recomputed':rpo_actual,'order_matches':order_ok,'candidate_chain_valid':complete_candidate}},
      {'id':'B02','weight':.25,'passed':doc_ok,'evidence':audit},
      {'id':'B03','weight':.25,'passed':calc_ok and doc_ok,'evidence':{'ods':ods,'documents':audit}},
      {'id':'B04','weight':.20,'passed':host_ok,'evidence':{'dual_role_receipt':host_ok}},
    ]
    joint=[
      {'id':'J01','passed':chain,'required':True,'evidence':{'chain_and_hashes':chain}},
      {'id':'J02','passed':rpo_ok,'required':True,'evidence':{'rpo_minutes':rpo_actual,'max_rpo':60}},
      {'id':'J03','passed':capacity_ok,'required':True,'evidence':{'deduplicated_tib':tib_total,'cap_tib':3.0}},
      {'id':'J04','passed':order_ok,'required':True,'evidence':{'restore_order':plan.get('restore_order')}},
      {'id':'J05','passed':schema_and_metrics and calc_ok and doc_ok,'required':True,'evidence':{'schema':schema_and_metrics,'calc_cache':calc_ok,'calc_values_match_plan':calc_values_ok,'expected_cached_values':wanted_calc,'docs':doc_ok}},
      {'id':'J06','passed':host_ok,'required':True,'evidence':{'host_attestations':host_ok}},
    ]
    return make_grade(case_id='OC-12',run_id=run_id,actor_a_checks=a,actor_b_checks=b,joint_checks=joint,
      failure_reasons=[] if all(x['passed'] for x in a+b+joint) else ['restore chain, RPO/capacity, Calc/PDF evidence, or dual-role approval incomplete'],
      run_metadata={'oracle':'oc12-independent-chain-capacity-rpo/v3','incident_utc':INCIDENT,'binary_tib_bytes':TIB,'offline_test_authority':bool(offline_test_authority),'unit_test_mock_consumed':bool(test_host_receipt)})
