from __future__ import annotations
import csv,json,zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
from pipeline.grade import make_grade
NS={"table":"urn:oasis:names:tc:opendocument:xmlns:table:1.0","office":"urn:oasis:names:tc:opendocument:xmlns:office:1.0","text":"urn:oasis:names:tc:opendocument:xmlns:text:1.0"}
def parse_ods(path):
 try:
  with zipfile.ZipFile(path) as z:
   if z.read("mimetype").decode()!="application/vnd.oasis.opendocument.spreadsheet":return {}
   root=ET.fromstring(z.read("content.xml"));out={}
   for t in root.findall(".//table:table",NS):
    rows=[]
    for r in t.findall("table:table-row",NS):
     cells=[]
     for c in r.findall("table:table-cell",NS):cells.extend([{ "value":c.get("{"+NS["office"]+"}value"),"formula":c.get("{"+NS["table"]+"}formula"),"text":"".join(c.itertext())}] * min(64,int(c.get("{"+NS["table"]+"}number-columns-repeated","1"))))
     rows.extend([cells] * min(64,int(r.get("{"+NS["table"]+"}number-rows-repeated","1"))))
    out[t.get("{"+NS["table"]+"}name")]=rows
   return out
 except (OSError,KeyError,zipfile.BadZipFile,ET.ParseError):return {}
def expected(path,half):
 latest={}
 try:
  with Path(path).open(encoding="utf-8",newline="") as f:
   for r in csv.DictReader(f):
    if r["half"]!=half or r["status"]!="ACTIVE":continue
    key=r["department"];rev=int(r["revision"])
    if key not in latest or rev>int(latest[key]["revision"]):latest[key]=r
 except OSError:pass
 result={}
 for dept,r in latest.items():
  requested=int(r["request_usd"]);approved=requested if r["protected"]=="YES" else round(requested*.96);result[dept]={"requested":requested,"protected":r["protected"],"approved":approved,"reduction":requested-approved}
 return result
def _formula_refs(formula):
 import re
 if not isinstance(formula,str):return set()
 # ODF formulas may spell a single cell as `[.B2]` or a range as
 # `[.D2:.D4]`.  The original parser only recognized isolated cells, so a
 # legitimate totals formula such as `of:=SUM([.D2:.D4])` was rejected even
 # though it referenced the correct detail column.  Expand same-sheet cell
 # ranges into their endpoints; callers only need to establish that the
 # formula references the requested input/detail columns, not enumerate every
 # cell in the range.
 refs=set()
 cell_range=r"\[\.?\s*\$?([A-Z]+)\$?(\d+)(?:\s*:\s*\.?\s*\$?([A-Z]+)\$?(\d+))?\s*\]"
 for match in re.finditer(cell_range,formula,re.I):
  first_col,first_row=match.group(1).upper(),int(match.group(2))
  refs.add(f"{first_col}{first_row}")
  if match.group(3) is not None:
   refs.add(f"{match.group(3).upper()}{int(match.group(4))}")
 return refs
def check_half(tables,name,want):
 rows=tables.get(name,[]);found={};formula_ok=True
 for rowno,r in enumerate(rows[1:4],start=2):
  if not r:continue
  dept=r[0].get("text","");
  if dept not in want or len(r)<5:continue
  try:entry={"requested":int(float(r[1]["value"])),"protected":r[2]["text"],"approved":int(float(r[3]["value"])),"reduction":int(float(r[4]["value"]))}
  except (TypeError,ValueError):continue
  found[dept]=entry
  approved_refs=_formula_refs(r[3].get("formula"));reduction_refs=_formula_refs(r[4].get("formula"))
  formula_ok=formula_ok and (f"B{rowno}" in approved_refs or f"C{rowno}" in approved_refs) and (f"B{rowno}" in reduction_refs or f"D{rowno}" in reduction_refs)
 totalrow=rows[4] if len(rows)>4 else []
 total_d=_formula_refs(totalrow[3].get("formula")) if len(totalrow)>4 else set();total_e=_formula_refs(totalrow[4].get("formula")) if len(totalrow)>4 else set()
 summary_ok=any(x.startswith("D") for x in total_d) and any(x.startswith("E") for x in total_e)
 return found==want and formula_ok and summary_ok,found,{"detail_formulas_reference_input_cells":formula_ok,"totals_reference_detail_columns":summary_ok}
def _json(p):
 try:return json.loads(Path(p).read_text(encoding="utf-8"))
 except (OSError,json.JSONDecodeError):return {}
def _pdf_text(path):
 try:
  from pypdf import PdfReader
  reader=PdfReader(str(path));return "\n".join(page.extract_text() or "" for page in reader.pages),len(reader.pages)
 except ImportError:
  import shutil,subprocess
  exe=shutil.which("pdftotext")
  if not exe:return "",0
  try:
   txt=subprocess.run([exe,"-layout",str(path),"-"],capture_output=True,text=True,timeout=30,check=True).stdout
   return txt,len([page for page in txt.split("\f") if page.strip()])
  except (OSError,subprocess.SubprocessError):return "",0
 except Exception:return "",0

def grade_episode(snapshot_root:Path,receipt:dict,run_id:str):
 root=Path(snapshot_root);out=root.parent/"guest-output";fixtures=root.parent/"guest-inputs";tables=parse_ods(root/"budget_master.ods");a_want=expected(fixtures/"budget_requests.csv","H1");b_want=expected(fixtures/"budget_requests.csv","H2")
 a_ok,ar,af=check_half(tables,"Budget_H1",a_want);b_ok,br,bf=check_half(tables,"Budget_H2",b_want);aj=_json(out/"h1_summary.json");bj=_json(out/"h2_summary.json")
 a_total=sum(x["approved"] for x in a_want.values());b_total=sum(x["approved"] for x in b_want.values())
 a_sum=aj.get("departments")==a_want and aj.get("approved_total")==a_total;b_sum=bj.get("departments")==b_want and bj.get("approved_total")==b_total
 ta,pa=_pdf_text(out/"h1_budget.pdf");tb,pb=_pdf_text(out/"h2_budget.pdf")
 pa_ok=pa>0 and str(a_total) in ta.replace(",","").replace("$","");pb_ok=pb>0 and str(b_total) in tb.replace(",","").replace("$","")
 ac=[{"id":"A01","weight":.65,"passed":a_ok,"required":True,"evidence":{"h1_values_and_formula_refs_match":a_ok,**af}},{"id":"A02","weight":.2,"passed":a_sum,"required":True,"evidence":{"h1_summary_matches":a_sum,"approved_total":a_total}},{"id":"A03","weight":.15,"passed":pa_ok,"required":True,"evidence":{"pdf_pages":pa,"expected_total":a_total,"total_in_pdf":pa_ok}}]
 bc=[{"id":"B01","weight":.65,"passed":b_ok,"required":True,"evidence":{"h2_values_and_formula_refs_match":b_ok,**bf}},{"id":"B02","weight":.2,"passed":b_sum,"required":True,"evidence":{"h2_summary_matches":b_sum,"approved_total":b_total}},{"id":"B03","weight":.15,"passed":pb_ok,"required":True,"evidence":{"pdf_pages":pb,"expected_total":b_total,"total_in_pdf":pb_ok}}]
 joint=[{"id":"J01","weight":1,"passed":bool(tables.get("Summary")) and a_ok and b_ok,"required":True,"evidence":{"shared_summary_and_both_halves_complete":bool(tables.get("Summary")) and a_ok and b_ok}},{"id":"J02","weight":1,"passed":pa_ok and pb_ok,"required":True,"evidence":{"both_pdf_exports_contain_expected_totals":pa_ok and pb_ok}}]
 return make_grade(case_id="BC-20",run_id=run_id,actor_a_checks=ac,actor_b_checks=bc,joint_checks=joint,pass_threshold_a=.8,pass_threshold_b=.8,run_metadata={"oracle":"BC-20 ODS formula references/caches, source recomputation, and PDF text"})
