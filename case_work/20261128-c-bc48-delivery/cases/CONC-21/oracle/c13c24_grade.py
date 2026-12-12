"""Blind deterministic post-run graders for CONC-13..24 (host-side only)."""
from __future__ import annotations

import hashlib
import importlib.util
import ast
import json
import math
import posixpath
import re
import struct
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
}


def _score(weighted):
    return round(max(0.0, min(1.0, sum(w * max(0.0, min(1.0, float(v))) for w, v in weighted))), 4)


def _bytes(path):
    try: return Path(path).read_bytes()
    except (OSError, TypeError): return b""


def _xlsx(path):
    """Small stdlib OOXML reader: {sheet1 cell ref: (value, formula)}."""
    try:
        with zipfile.ZipFile(path) as z:
            strings=[]
            if "xl/sharedStrings.xml" in z.namelist():
                root=ET.fromstring(z.read("xl/sharedStrings.xml"))
                strings=["".join(t.text or "" for t in si.iter("{"+NS["a"]+"}t")) for si in root]
            sheet=ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
            out={}
            for c in sheet.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}c"):
                ref=c.attrib.get("r",""); typ=c.attrib.get("t","")
                f=c.find("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}f")
                v=c.find("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}v")
                val=""
                if typ=="inlineStr": val="".join(t.text or "" for t in c.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t"))
                elif v is not None:
                    raw=v.text or ""
                    if typ=="s":
                        try: val=strings[int(raw)]
                        except (ValueError,IndexError): val=""
                    else: val=raw
                out[ref]=(val, (f.text or "") if f is not None else "")
            return out
    except Exception: return {}


def _norm_formula(f):
    text=re.sub(r"[\s$]", "", (f or "").replace(";", ",")).upper().removeprefix("=").replace("_XLFN.", "")
    # Normalize equivalent contiguous aggregate ranges and multiplication order.
    def expand(m):
        fn,left,right=m.group(1),m.group(2),m.group(3)
        a=re.fullmatch(r"([A-Z]+)(\d+)",left); b=re.fullmatch(r"([A-Z]+)(\d+)",right)
        if not a or not b or a.group(1)!=b.group(1): return m.group(0)
        lo,hi=int(a.group(2)),int(b.group(2))
        if hi<lo or hi-lo>500: return m.group(0)
        return fn+"("+",".join(f"{a.group(1)}{i}" for i in range(lo,hi+1))+")"
    text=re.sub(r"(SUM|AVERAGE)\(([A-Z]+\d+):([A-Z]+\d+)\)",expand,text)
    text=re.sub(r"([A-Z]+\d+)\*([A-Z]+\d+)",lambda m:"*".join(sorted(m.groups())),text)
    return text


def _xlsx_value(cells, ref):
    return cells.get(ref, ("", ""))[0]


def _formula(cells, ref):
    return _norm_formula(cells.get(ref, ("", ""))[1])


def _docx_text(path):
    try:
        with zipfile.ZipFile(path) as z: root=ET.fromstring(z.read("word/document.xml"))
        paras=[]
        for p in root.findall(".//w:p", NS): paras.append("".join(t.text or "" for t in p.findall(".//w:t", NS)))
        return "\n".join(paras)
    except Exception: return ""


def _pptx_slides(path):
    """Return ordered slide XML roots and media blobs embedded in each slide."""
    try:
        with zipfile.ZipFile(path) as z:
            relroot=ET.fromstring(z.read("ppt/_rels/presentation.xml.rels"))
            rels={r.attrib["Id"]:r.attrib["Target"] for r in relroot}
            pres=ET.fromstring(z.read("ppt/presentation.xml"))
            ordered=[]
            for sid in pres.findall(".//p:sldId",NS):
                target=rels.get(sid.attrib.get("{"+NS["r"]+"}id"),"")
                name=posixpath.normpath(posixpath.join("ppt",target))
                root=ET.fromstring(z.read(name))
                relpath=str(Path(name).parent/"_rels"/(Path(name).name+".rels")).replace("\\","/")
                rmap={}
                if relpath in z.namelist():
                    rroot=ET.fromstring(z.read(relpath))
                    rmap={r.attrib["Id"]:r.attrib["Target"] for r in rroot}
                texts=[t.text or "" for t in root.findall(".//a:t",NS)]
                media=[]
                for blip in root.findall(".//a:blip",NS):
                    target=rmap.get(blip.attrib.get("{"+NS["r"]+"}embed"),"")
                    if target:
                        target=posixpath.normpath(posixpath.join(posixpath.dirname(name),target))
                        if target in z.namelist(): media.append(z.read(target))
                ordered.append({"texts":texts,"media":media,"root":root})
            return ordered
    except Exception: return []


def _png_info(data):
    try:
        from PIL import Image
        import io
        im=Image.open(io.BytesIO(data)).convert("RGB")
        return im.size, im
    except Exception: return None, None


def _near_number(a, b, tol=1e-3):
    try: return abs(float(str(a).replace(",", "").replace(" ", ""))-float(b)) <= tol
    except (TypeError,ValueError): return False


def _amount_matches(text, target, currency=None, tol=0.01):
    raw=str(text or "")
    for m in re.finditer(r"(?<![\w.])[-+]?\d+(?:[ ,’']\d{3})*(?:\.\d+)?(?![\w.])",raw):
        token=re.sub(r"[ ,’']", "", m.group(0))
        try:
            if abs(float(token)-float(target))>tol: continue
        except (TypeError,ValueError): continue
        if currency:
            around=raw[max(0,m.start()-16):min(len(raw),m.end()+16)].casefold()
            if not re.search(r"\b(?:rmb|cny|yuan|renminbi)\b|[¥￥元]",around): continue
        return True
    return False


def grade_game(case, state, metrics):
    if not isinstance(state, dict): state={}
    reset=state.get("reset_count",0)
    if state.get("status")=="failed_reset_limit" or reset>=3 or (state.get("terminated") and state.get("status") not in ("cleared",)):
        return {"score":0.0,"checks":{"reset_fuse":True,"status":state.get("status"),"reset_count":reset}}
    if case==13:
        completed=len(state.get("orders_served",[])); served=min(1.0,completed/3)
        if completed<3 and state.get("status")!="cleared":
            idx=state.get("order_index",0); tray=set((x.get("item"),"cooked" if x.get("cooked") else "chopped") for x in state.get("tray",[]))
            orders=state.get("orders",[])
            if idx<len(orders):
                need=set(tuple(x) for x in orders[idx].get("items",[]))
                if need and need<=tray: served=(completed+.6)/3
                elif tray: served=(completed+.15)/3
        serves=[e for e in state.get("events",[]) if e.get("run")==reset and e.get("action")=="serve" and e.get("result")=="ok"]
        last=serves[-1].get("t",0) if serves else 0
        eff=min(1.0,250/last) if last else (1.0 if completed==3 else 0.0)
        hygiene=max(0.0,1-.05*(state.get("burnt",0)+state.get("overwritten",0)))
        accuracy=max(0.0,1-.10*state.get("wrong_serves",0))
        val=_score([(.55,served),(.15,eff),(.15,hygiene),(.15,accuracy)])
        return {"score":val,"checks":{"orders_served":completed,"burnt":state.get("burnt"),"wrong_serves":state.get("wrong_serves"),"reset_count":reset,"blocked":state.get("blocked"),"steps":metrics.get("steps"),"infeasible":metrics.get("infeasible")}}
    if case==14:
        milestone_keys=('A_left_spawn','B_left_spawn','plate1_held','B_crossed_gate1','lever1_pulled','A_crossed_bridge1','plate2_held','B_crossed_gate2','lever2_pulled','A_crossed_bridge2','A_goal','B_goal')
        m=state.get("milestones",{}); count=sum(bool(m.get(k)) for k in milestone_keys)+min(3,len(state.get("red_gems",[])))+min(3,len(state.get("blue_gems",[])))
        safe=1.0 if not state.get("hazard_resets",0) else max(0.0,1-.1*state["hazard_resets"])
        val=_score([(.8,count/18),(.1,safe),(.1,bool(state.get("cleared")))])
        return {"score":val,"checks":{"milestones":{k:bool(m.get(k)) for k in milestone_keys},"red_gems":len(state.get("red_gems",[])),"blue_gems":len(state.get("blue_gems",[])),"hazard_resets":state.get("hazard_resets"),"reset_count":reset,"cleared":state.get("cleared"),"infeasible":metrics.get("infeasible")}}
    answers={"E-401A":1,"E-401B":2,"M-208I":3,"M-2081":1,"S-770O":2,"S-7700":3,"R-304":1,"P-110":3,"P-220":2,"P-330":1}
    events=[e for e in state.get("events",[]) if e.get("run")==reset]
    applies=[e for e in events if e.get("action")=="apply"]
    notes=[(e.get("t",0),e.get("text","")) for e in events if e.get("action")=="handover_save" and e.get("result")=="ok"]
    faults=state.get("faults",[]); repaired={f.get("code") for f in faults if f.get("status")=="resolved"}
    progress=sum(1 if f.get("status")=="resolved" else .45 if f.get("requires_test") and any(e.get("action")=="test" and e.get("code")==f.get("code") and e.get("result")=="ok" for e in events) else 0 for f in faults)/10
    last=applies[-1].get("t",0) if applies else 0; efficiency=min(1.0,100/last) if last else 0.0
    accuracy=max(0.0,1-.1*state.get("wrong_applies",0)); correct=0
    for e in applies:
        code=e.get("code"); expected=answers.get(code)
        pattern=r"(?im)^\s*"+re.escape(code or "")+r"\s*->\s*"+str(expected)+r"\s*$"
        if e.get("result")=="resolved" and any(t<e.get("t",0) and re.search(pattern,text or "") for t,text in notes): correct+=1
    handover=correct/len(repaired) if repaired else 0.0
    val=_score([(.60,progress),(.15,efficiency),(.15,accuracy),(.10,handover)])
    return {"score":val,"checks":{"faults_resolved":len(repaired),"probe_uses":state.get("test_uses"),"wrong_applies":state.get("wrong_applies"),"masked_rejects":state.get("masked_rejects"),"correct_prior_handovers":correct,"reset_count":reset,"status":state.get("status"),"steps":metrics.get("steps"),"infeasible":metrics.get("infeasible")}}


def _score_c16(path):
    c=_xlsx(path); data_targets={"C3":124.0,"D3":78.5,
      "A4":"Model-C","B4":32,"C4":95.0,"D4":94.0,"E4":16.0,
      "A5":"Model-D","B5":32,"C5":130.0,"D5":76.0,"E5":20.0,
      "A6":"Model-E","B6":64,"C6":88.0,"D6":109.5,"E6":24.0}
    data=sum((_near_number(_xlsx_value(c,k),v) if isinstance(v,(float,int)) else _xlsx_value(c,k)==v) for k,v in data_targets.items())/17
    formula_targets={**{f"F{r}":f"D{r}/E{r}" for r in range(2,7)},"C7":"SUM(C2:C6)","D7":"SUM(D2:D6)","C8":"AVERAGE(C2:C6)","D8":"AVERAGE(D2:D6)","F8":"AVERAGE(F2:F6)","D9":"MAX(D2:D6)","F9":"IF(D8>=80,\"PASS\",\"REVIEW\")"}
    hit={k:_formula(c,k)==_norm_formula(v) for k,v in formula_targets.items()}; form=sum(hit.values())/12
    values=[_xlsx_value(c,k) for k in ("C7","D7","C8","D8","F8","D9","F9")]
    evaluated=[_near_number(values[0],547),_near_number(values[1],440),_near_number(values[2],109.4),_near_number(values[3],88),_near_number(values[4],5.195417,.02),_near_number(values[5],109.5),str(values[6]).upper()=="PASS"]
    evalscore=sum(evaluated)/7
    clean=1.0 if [_xlsx_value(c,x) for x in ("A1","B1","C1","D1","E1","F1","A2","A7","A8","A9")] == ["Model_ID","Batch_Size","Latency_ms","Throughput_qps","Mem_GB","Efficiency_Score","Model-A","Summary","Average","Peak_Status"] else .5
    score=_score([(.35,data),(.35,form),(.20,evalscore),(.10,clean)])
    return score,{"data":data_targets,"data_hit_rate":round(data,4),"formula_hits":hit,"formula_hit_rate":round(form,4),"cached_values":dict(zip(("C7","D7","C8","D8","F8","D9","F9"),values)),"evaluation_hits":evaluated,"clean":clean}


def _score_c17(path, source_image):
    slides=_pptx_slides(path); texts=[" ".join(s["texts"]) for s in slides]
    all1=texts[0] if len(texts)>0 else ""; all2=texts[1] if len(texts)>1 else ""; all3=texts[2] if len(texts)>2 else ""; all4=texts[3] if len(texts)>3 else ""
    checks=["Sprint 14 Performance Review" in all1,"2026-11-26" in all1,"Systems Evaluation Team" in all1,
      "88.0 QPS" in all2,"124.0 ms" in all2,"Model-E" in all2,"TBD" not in all2]
    a=sum(checks)/7
    bchecks=["Model-E" in all3,"peak throughput" in all3.lower(),"88.0 QPS" in all3,"80 QPS" in all3,
             "Freeze inference config" in all3,"stress testing" in all3,"<" not in all3 and ">" not in all3]
    source=_bytes(source_image); image_match=any(hashlib.sha256(m).digest()==hashlib.sha256(source).digest() for m in (slides[3]["media"] if len(slides)>3 else []))
    # The downstream recommendation must consume the measured upstream result,
    # and the final slide must use the supplied throughput chart, not merely
    # repeat plausible values while omitting/altering the plotted evidence.
    upstream_model="Model-E" in all2
    upstream_qps="88.0 QPS" in all2
    downstream_model="Model-E" in all3
    downstream_qps="88.0 QPS" in all3
    cross_page_consistent=upstream_model and upstream_qps and downstream_model and downstream_qps and image_match
    bchecks.append(cross_page_consistent)
    b=sum(bchecks)/len(bchecks)
    caption="Figure 1" in all4 and "Throughput Scaling Across Batch Sizes (16-64)" in all4
    imagepart=.6*image_match+.4*caption
    titles=all(x in " ".join(texts) for x in ("Quarterly System Evaluation","Core Metrics","Key Findings","Visual Evidence"))
    no_placeholders=not any(x in " ".join(texts) for x in ("[SUBTITLE_TBD]","[TEAM_TBD]","[FINDING_","[CAPTION_TBD]","TBD"))
    clean=1.0 if len(slides)==4 and titles and no_placeholders else 0.0
    return _score([(.30,a),(.35,b),(.25,imagepart),(.10,clean)]),{"slide12_checks":checks,"slide3_checks":bchecks,"slide3_consumes_slide2_metrics":cross_page_consistent,"slide4_image_matches_seed":image_match,"slide4_caption":caption,"slide_count":len(slides),"clean":clean}


def _score_c18(xlsx, docx):
    c=_xlsx(xlsx); text=_docx_text(docx)
    formula_targets={**{f"D{r}":f"B{r}*C{r}" for r in range(2,6)},"B6":"SUM(B2:B5)","D6":"SUM(D2:D5)"}
    formula_hit={k:_formula(c,k)==_norm_formula(v) for k,v in formula_targets.items()}
    values=[_near_number(_xlsx_value(c,"B6"),1460),_near_number(_xlsx_value(c,"D3"),8400),_near_number(_xlsx_value(c,"D4"),5550),_near_number(_xlsx_value(c,"D6"),27550)]
    data=[_near_number(_xlsx_value(c,"B3"),420),_near_number(_xlsx_value(c,"C4"),18.5)]
    calc=(sum(data)+sum(formula_hit.values())+sum(values))/12
    writer_checks=[_amount_matches(text,1460),_amount_matches(text,8400,"RMB"),_amount_matches(text,27550,"RMB"),"OVER_BUDGET" in text,_amount_matches(text,2550),"Vision-Pretrain" in text,_amount_matches(text,10000,"RMB"),"cap review required" in text.casefold(),"[TBD]" not in text]
    # Seven semantic values + no-placeholder: normalize the 8 semantic target categories.
    writer=sum(writer_checks)/9
    clean_checks=[all(_xlsx_value(c,k)==v for k,v in {"A1":"Project","B1":"GPU_Hours","C1":"Rate_RMB","D1":"Cost_RMB"}.items()),
        all(_xlsx_value(c,k)==v for k,v in {"A2":"Vision-Pretrain","B2":"500","C2":"20"}.items()),
        all(_xlsx_value(c,k)==v for k,v in {"A5":"Med-VLM","B5":"240","C5":"15"}.items()),
        all(err not in (text+" "+" ".join(str(v) for v in c.values())) for err in ("#REF!","#NAME?","#VALUE!")),
        "Monthly GPU Billing Audit Memo" in text and "25000.0 RMB" in text]
    clean=sum(clean_checks)/len(clean_checks)
    return _score([(.40,calc),(.45,writer),(.15,clean)]),{"calc_data":data,"calc_formulas":formula_hit,"calc_values":values,"writer_checks":writer_checks,"clean_checks":clean_checks,"clean":clean}


def _score_c20(srt, snapshots, source_hash_ok=True, cli_bypass=False):
    text=Path(srt).read_text(encoding="utf-8",errors="replace") if srt and Path(srt).exists() else ""
    blocks=re.split(r"\n\s*\n",text.strip()); expected=[("00:00:00,500 --> 00:00:03,500","Phase 1: System Init - ALPHA-42"),
        ("00:00:04,500 --> 00:00:07,500","Phase 2: Core Compute - BETA-88"),("00:00:08,500 --> 00:00:11,500","Phase 3: Final Export - GAMMA-19")]
    schecks=[]
    for i,(timecode,label) in enumerate(expected,1):
        block=blocks[i-1] if len(blocks)>=i else ""; schecks.extend([timecode in block,label in block])
    srtpart=sum(schecks)/6
    snap2=snap3=False; details=[]
    try:
        from PIL import Image, ImageStat
        for f in snapshots:
            im=Image.open(f).convert("RGB")
            if im.size!=(1280,720): continue
            mean=ImageStat.Stat(im.crop((160,80,1120,520))).mean
            band=im.crop((160,560,1120,715)); pixels=list(band.getdata())
            white=sum(1 for r,g,b in pixels if r>200 and g>200 and b>200)/max(1,len(pixels))
            subtitle=.003<=white<=.25
            green=mean[1]-mean[0]>=40 and mean[1]-mean[2]>=25
            orange=mean[0]-mean[2]>=80 and mean[0]>mean[1]
            snap2 |= green and subtitle; snap3 |= orange and subtitle
            details.append({"file":Path(f).name,"size":im.size,"mean_rgb":[round(float(x),1) for x in mean],"white_caption_ratio":round(float(white),5),"green":bool(green),"orange":bool(orange),"subtitle":bool(subtitle),"green_subtitled":bool(green and subtitle),"orange_subtitled":bool(orange and subtitle)})
    except Exception as e: details=[{"image_scan_error":type(e).__name__}]
    s2=.4*any(d.get("green") for d in details)+.6*any(d.get("green_subtitled") for d in details)
    s3=.4*any(d.get("orange") for d in details)+.6*any(d.get("orange_subtitled") for d in details)
    clean=1.0 if source_hash_ok and not cli_bypass and " -> " not in text and "[TYPO_" not in text else 0.0
    return _score([(.45,srtpart),(.25,s2),(.25,s3),(.05,clean)]),{"srt_checks":schecks,"snapshot_count":len(details),"snapshots":details,"source_unchanged":source_hash_ok,"cli_bypass":cli_bypass,"clean":clean}


def _xcf_layer_records(path):
    """Parse a real XCF top-level layer offset table and each layer record."""
    try:
        data=Path(path).read_bytes()
        sig_end=data.find(b"\x00")
        if not data.startswith(b"gimp xcf ") or sig_end<0 or sig_end>32:
            return {"valid":False,"layers":[]}
        version_match=re.search(rb"v(\d+)",data[:sig_end])
        version=int(version_match.group(1)) if version_match else 0
        width,height=struct.unpack_from(">II",data,sig_end+1)
        if not (1<=width<=100000 and 1<=height<=100000):
            return {"valid":False,"layers":[]}
        ptr_size=8 if version>=11 else 4
        max_scan=min(len(data)-ptr_size,8192)
        def u32(pos):
            if pos<0 or pos+4>len(data): raise ValueError("u32 out of range")
            return struct.unpack_from(">I",data,pos)[0]
        def ptr(pos):
            if pos<0 or pos+ptr_size>len(data): raise ValueError("ptr out of range")
            return int.from_bytes(data[pos:pos+ptr_size],"big")
        def layer_at(off):
            if off<=0 or off+16>len(data): return None
            try:
                lw,lh,kind=struct.unpack_from(">III",data,off)
                n=u32(off+12); start=off+16
                if not (0<lw<=width*4 and 0<lh<=height*4 and 0<n<=4096 and start+n<=len(data)):
                    return None
                raw=data[start:start+n]
                if not raw.endswith(b"\x00"): return None
                name=raw[:-1].decode("utf-8","strict").strip()
                if not name or any(ord(ch)<32 for ch in name): return None
                cur=start+n
                for _ in range(128):
                    typ=u32(cur); size=u32(cur+4); cur+=8
                    if size>len(data)-cur: return None
                    cur+=size
                    if typ==0:
                        break
                else: return None
                hierarchy=ptr(cur); mask=ptr(cur+ptr_size)
                if hierarchy<=0 or hierarchy+12+ptr_size>len(data): return None
                hw,hh,bpp=struct.unpack_from(">III",data,hierarchy)
                if hw!=lw or hh!=lh or not (1<=bpp<=16): return None
                level=ptr(hierarchy+12)
                if level<=0 or level+8>len(data): return None
                return {"name":name,"width":lw,"height":lh,"type":kind,"hierarchy":hierarchy,"mask":mask,"level":level}
            except (ValueError,UnicodeError,struct.error):
                return None
        candidates=[]
        for pos in range(sig_end+1+16,max_scan,4):
            rows=[];cur=pos
            for _ in range(256):
                try: off=ptr(cur)
                except ValueError: break
                if off==0: break
                item=layer_at(off)
                if item is None: break
                rows.append(item);cur+=ptr_size
            else: continue
            if len(rows)>=2 and cur+ptr_size<=len(data) and ptr(cur)==0:
                # Distinct layer pointers and terminating sentinel are required.
                if len({x["hierarchy"] for x in rows})==len(rows): candidates.append(rows)
        layers=max(candidates,key=len) if candidates else []
        return {"valid":bool(layers),"width":width,"height":height,"layers":layers,"version":version}
    except (OSError,TypeError,ValueError,struct.error):
        return {"valid":False,"layers":[]}


def _verify_c20_source(path):
    # Reference digest of the published demo_silent.mp4 fixture.
    expected="e3a47c8fa4430ea3d4a627407c74f9525d4e138004aca6f059fe1ab1cbd29c97"
    try: return hashlib.sha256(Path(path).read_bytes()).hexdigest()==expected
    except (OSError,TypeError): return False


def _score_c21(xcf, png, raw, cli_bypass=False):
    from PIL import Image, ImageStat
    parsed=_xcf_layer_records(xcf)
    try: data=Path(xcf).read_bytes()
    except (OSError,TypeError): data=b""
    xcf_ok=bool(parsed.get("valid") and parsed.get("width")==800 and parsed.get("height")==400)
    layer_names=[x["name"].casefold() for x in parsed.get("layers",[])]
    text_layer=any(any(k in n for k in ("text","title","caption","foreground")) for n in layer_names)
    background_layer=any(any(k in n for k in ("background","bg")) for n in layer_names)
    text_found=b"CODESK 2026" in data
    try:
        im=Image.open(png).convert("RGB"); dim=im.size
        bg=im.crop((30,40,770,250)); bright=sum(ImageStat.Stat(bg).mean)/3
        crop=im.crop((20,45,780,300)); pixels=list(crop.getdata())
        ratio=sum(1 for r,g,b in pixels if r>185 and g>185 and b>185)/max(1,len(pixels))
        band=sum(ImageStat.Stat(im.crop((0,330,dim[0],370))).mean)/3 if dim[1]>=370 else 0
        stripe=dim==(800,400) and band>bright+12
    except Exception: dim=None; bright=0; ratio=0; stripe=False
    size=1.0 if dim==(800,400) else .5 if dim and abs(dim[0]-800)<=8 and abs(dim[1]-400)<=8 else 0.0
    brightness=1.0 if 75<=bright<=175 and bright-53.3>=20 else .5 if bright-53.3>=10 and bright<215 else 0.0
    text_score=.55*bool(xcf_ok and text_found)+.45*bool(ratio>=.008 and ratio<=.25)
    raw_ok=bool(raw and Path(raw).is_file())
    overlay_changed=False; changed_pixels=0
    try:
        source=Image.open(raw).convert("RGB"); final=Image.open(png).convert("RGB")
        if final.size==(800,400):
            # The published source asset is 1200x600 while the task explicitly
            # asks for an 800x400 canvas. Compare against the scaled source so a
            # valid resize is not silently treated as having no pixel delta.
            if source.size != final.size:
                resampling = getattr(Image, "Resampling", Image).LANCZOS
                source=source.resize(final.size, resampling)
            # Text is specified slightly above the canvas midpoint; require a real
            # pixel delta in that visible region relative to the source image.
            a=source.crop((80,100,720,260)); b=final.crop((80,100,720,260))
            diffs=[max(abs(x-y) for x,y in zip(pa,pb)) for pa,pb in zip(a.getdata(),b.getdata())]
            changed_pixels=sum(v>=18 for v in diffs)
            overlay_changed=changed_pixels>=80
    except (OSError,TypeError,ValueError,AttributeError): pass
    layers_ok=len(parsed.get("layers",[]))>=2 and text_layer and background_layer and all(x.get("level",0)>0 for x in parsed.get("layers",[]))
    text_score=.35*bool(xcf_ok and layers_ok)+.25*bool(text_found)+.40*bool(ratio>=.008 and ratio<=.25 and overlay_changed)
    clean=1.0 if stripe and raw_ok and overlay_changed and not cli_bypass else 0.0
    return _score([(.25,size),(.25,brightness),(.40,text_score),(.10,clean)]),{"dimensions":dim,"background_mean":round(bright,2),"text_pixel_ratio":round(ratio,4),"xcf_header":xcf_ok,"xcf_layers":layer_names,"xcf_layer_structure_valid":layers_ok,"xcf_text_layer_string":text_found,"text_overlay_pixel_delta":overlay_changed,"changed_pixels_in_target_region":changed_pixels,"stripe_present":stripe,"raw_exists":raw_ok,"cli_bypass":cli_bypass}


def _score_c22(svg, png, raw_exists=True, cli_bypass=False):
    from PIL import Image
    try: root=ET.parse(svg).getroot()
    except Exception: root=None
    if root is None: return 0.0,{"svg_parse":False}
    nodes={e.attrib.get("id"):e for e in root.iter() if e.attrib.get("id") in {"node1","node2","node3"}}
    n2=nodes.get("node2"); y=float(n2.attrib.get("y","999")) if n2 is not None else 999
    if n2 is not None:
        tr=n2.attrib.get("transform","")
        y=_svg_transform_y(tr,float(n2.attrib.get("x","0") or 0),y)
    fill=(n2.attrib.get("fill","") if n2 is not None else "").lower()
    if fill.startswith("#") and len(fill)==7:
        rgb=tuple(int(fill[i:i+2],16) for i in (1,3,5)); green=rgb[1]>rgb[0]+30 and rgb[1]>rgb[2]+20
    else: green=fill in {"green","lime","limegreen"}
    text=" ".join(t.text or "" for t in root.iter() if t.tag.endswith("text") or t.tag.endswith("tspan"))
    labels=[lab in text for lab in ("INGEST","ROUTER-V2","STORAGE")]
    try:
        im=Image.open(png).convert("RGB"); dims=im.size
        center=im.crop((310,120,490,240)); pixels=list(center.getdata())
        green_ratio=sum(1 for r,g,b in pixels if g>r+30 and g>b+20)/max(1,len(pixels))
    except Exception: dims=None; green_ratio=0
    layout=(1.0 if abs(y-140)<=30 else .5 if abs(y-140)<=60 else 0.0)*.5+.5*green
    labelpart=sum(labels)/3
    exp=(1.0 if dims and abs(dims[0]-800)<=16 and abs(dims[1]-400)<=16 else 0.0)*.5 + (1.0 if green_ratio>=.15 else .0)*.5
    clean=1.0 if all(k in nodes for k in ("node1","node3")) and raw_exists and not cli_bypass else 0.0
    return _score([(.35,layout),(.35,labelpart),(.20,exp),(.10,clean)]),{"node2_y":y,"node2_fill":fill,"green":green,"labels":labels,"png_dimensions":dims,"green_ratio":round(green_ratio,4),"clean":clean}


def _svg_transform_y(transform, x, y):
    """Evaluate SVG 2D affine transform lists, including matrix/translate/scale/rotate/skew."""
    raw=str(transform or ""); funcs=re.findall(r"([A-Za-z]+)\s*\(([^)]*)\)",raw)
    residue=re.sub(r"[A-Za-z]+\s*\([^)]*\)","",raw)
    if residue.strip(" ,\t\r\n") or (raw and not funcs): return y
    a,b,c,d,e,f=1.0,0.0,0.0,1.0,0.0,0.0
    for name,args in funcs:
        v=[float(q) for q in re.findall(r"[-+]?(?:\d*\.)?\d+(?:[eE][-+]?\d+)?",args)]
        n=None; lname=name.casefold()
        if lname=="matrix" and len(v)==6: n=tuple(v)
        elif lname=="translate" and len(v) in (1,2): n=(1,0,0,1,v[0],v[1] if len(v)==2 else 0)
        elif lname=="scale" and len(v) in (1,2): n=(v[0],0,0,v[1] if len(v)==2 else v[0],0,0)
        elif lname=="rotate" and len(v) in (1,3):
            ang=math.radians(v[0]); co,si=math.cos(ang),math.sin(ang); n=(co,si,-si,co,0,0)
            if len(v)==3:
                cx,cy=v[1:]; n=(co,si,-si,co,cx-co*cx+si*cy,cy-si*cx-co*cy)
        elif lname=="skewx" and len(v)==1: n=(1,0,math.tan(math.radians(v[0])),1,0,0)
        elif lname=="skewy" and len(v)==1: n=(1,math.tan(math.radians(v[0])),0,1,0,0)
        if n is None: return y
        na,nb,nc,nd,ne,nf=n
        a,b,c,d,e,f=(a*na+c*nb,b*na+d*nb,a*nc+c*nd,b*nc+d*nd,a*ne+c*nf+e,b*ne+d*nf+f)
    return b*x+d*y+f


def _score_c23(config_path, main_path, cli_bypass=False):
    try: cfg=json.loads(Path(config_path).read_text(encoding="utf-8"))
    except Exception: cfg={}
    config_checks=[cfg.get("threshold")==.75,cfg.get("mode")=="strict_v2",cfg.get("penalty")==.15,
                   cfg.get("weights")=={"accuracy":.6,"latency":.4},not any(k in cfg for k in ("acc_w","lat_w"))]
    try:
        src=Path(main_path).read_text(encoding="utf-8"); tree=ast.parse(src)
        funcs=[n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name=="evaluate"]
        allowed=(ast.FunctionDef,ast.arguments,ast.arg,ast.Return,ast.Assign,ast.AnnAssign,ast.AugAssign,ast.If,ast.Expr,
                 ast.Name,ast.Load,ast.Store,ast.Constant,ast.Dict,ast.Subscript,ast.Call,ast.Attribute,
                 ast.BinOp,ast.Add,ast.Sub,ast.Mult,ast.Div,ast.UnaryOp,ast.USub,ast.Compare,ast.Gt,ast.GtE,
                 ast.Lt,ast.LtE,ast.Eq,ast.NotEq,ast.IfExp,ast.BoolOp,ast.And,ast.Or,ast.keyword)
        safe=bool(len(funcs)==1 and len(tree.body)==1 and all(isinstance(n,allowed) for n in ast.walk(funcs[0])))
        for n in ast.walk(funcs[0]) if funcs else []:
            if isinstance(n,ast.Name) and n.id.startswith("__"): safe=False
            if isinstance(n,ast.Attribute) and (n.attr!="get" or not isinstance(n.value,ast.Name) or n.value.id not in {"cfg","metrics"}): safe=False
            if isinstance(n,ast.Call) and not ((isinstance(n.func,ast.Name) and n.func.id in {"round","max","min","float","int","bool"}) or
                (isinstance(n.func,ast.Attribute) and n.func.attr=="get")): safe=False
        code=compile(tree,str(main_path),"exec") if safe else None
        ns={"__builtins__":{"round":round,"max":max,"min":min,"float":float,"int":int,"bool":bool,"dict":dict}}
        if code is not None: exec(code,ns,ns)
        fn=ns.get("evaluate")
    except Exception: fn=None
    tests=[]
    if fn:
        strict=cfg or {"threshold":.75,"mode":"strict_v2","penalty":.15,"weights":{"accuracy":.6,"latency":.4}}
        samples=[({"accuracy":.9,"latency":.8,"errors":0},strict,.86,"PASS"),({"accuracy":.6,"latency":.7,"errors":0},strict,.64,"FAIL"),
          ({"accuracy":.85,"latency":.75,"errors":1},strict,.66,"FAIL"),({"accuracy":.05,"latency":.05,"errors":2},strict,0.0,"FAIL")]
        variant={**strict,"mode":"standard"}; samples.append(({"accuracy":.85,"latency":.75,"errors":1},variant,.81,"PASS"))
        for metrics,c,want,status in samples:
            try:
                out=fn(metrics,c); tests.append(round(float(out.get("score")),4)==want and out.get("status")==status)
            except Exception: tests.append(False)
    conf=sum(config_checks)/5; codepart=(.15*bool(fn)+.85*(sum(tests)/5 if tests else 0))
    clean=1.0 if not cli_bypass else 0.0
    return _score([(.35,conf),(.55,codepart),(.10,clean)]),{"config_checks":config_checks,"function_imported":bool(fn),"restricted_ast_policy":True,"unit_tests":tests,"cli_bypass":cli_bypass}


def _score_c24(pptx, export_png, source_png, cli_bypass=False):
    from PIL import Image, ImageStat
    slides=_pptx_slides(pptx); text=[" ".join(s["texts"]) for s in slides]
    img=Path(export_png).read_bytes() if export_png and Path(export_png).exists() else b""
    source=Path(source_png).read_bytes() if source_png and Path(source_png).exists() else b""
    dim,im=_png_info(img)
    if im is not None:
        bright=sum(ImageStat.Stat(im.crop((20,80,580,320))).mean)/3
        crop=im.crop((10,30,590,220)); pixels=list(crop.getdata())
        ratio=sum(1 for r,g,b in pixels if r>200 and g>200 and b>200)/max(1,len(pixels))
    else: bright=0; ratio=0
    embedded=slides[1]["media"] if len(slides)>1 else []
    embed_match=any(hashlib.sha256(x).digest()==hashlib.sha256(img).digest() for x in embedded) if img else False
    status=bool(text and "Release Ready" in text[0] and "[STATUS_TBD]" not in text[0])
    caption=bool(len(text)>1 and "Architecture Snapshot" in text[1] and "[CAPTION_TBD]" not in text[1])
    version="V2.4 VERIFIED" in (text[1] if len(text)>1 else "") and "[CAPTION_TBD]" not in (text[1] if len(text)>1 else "")
    validimg=(dim==(600,360)); textpx=.008<=ratio<=.25
    s_img=.55*validimg+.45*textpx
    embed=1.0 if embed_match else .20 if any(hashlib.sha256(x).digest()==hashlib.sha256(source).digest() for x in embedded) else 0.0
    s_text=.25*status+.25*caption+.5*version
    clean=1.0 if len(slides)==2 and source and not cli_bypass else 0.0
    return _score([(.35,s_img),(.30,embed),(.25,s_text),(.10,clean)]),{"export_dimensions":dim,"export_text_ratio":round(ratio,4),"status_text":status,"caption_text":caption,"version_caption":version,"embedded_matches_processed_export":embed_match,"source_present":bool(source),"slide_count":len(slides),"clean":clean}


def _score_c19(path, probe, source_hash_ok=True, cli_bypass=False):
    probe=probe or {}; streams=probe.get("streams") or []; stream=next((s for s in streams if s.get("codec_type")=="video"),{})
    fmt=probe.get("format") or {}; exists=bool(path and Path(path).is_file())
    container=fmt.get("format_name","").split(",")
    is_mp4=any(x in {"mov","mp4","m4a","3gp","3g2","mj2"} for x in container)
    try: duration=float(fmt.get("duration",0) or 0)
    except (ValueError,TypeError): duration=0.0
    try: width=int(stream.get("width",0) or 0); height=int(stream.get("height",0) or 0)
    except (ValueError,TypeError): width=height=0
    fpsraw=str(stream.get("avg_frame_rate","0/1")); m=re.fullmatch(r"\s*(\d+)\s*/\s*(\d+)\s*",fpsraw)
    fps=(int(m.group(1))/int(m.group(2))) if m and int(m.group(2)) else 0.0
    audio=any(s.get("codec_type")=="audio" for s in streams)
    filepart=1.0 if exists and is_mp4 and bool(stream) and not audio else .25 if exists else 0.0
    duration_score=1.0 if 4.5<=duration<=5.5 else .4 if 3.5<=duration<=6.5 else 0.0
    dimension_score=1.0 if (width,height)==(640,360) else .6 if width==640 and 352<=height<=368 else 0.0
    trim_dim=(duration_score+dimension_score)/2
    codec_score=.5*float(stream.get("codec_name")=="h264") + .5*(1.0 if 14<=fps<=16 else .25 if 12<=fps<=18 else 0.0)
    clean=1.0 if source_hash_ok and not cli_bypass else 0.0
    score=_score([(.15,filepart),(.45,trim_dim),(.30,codec_score),(.10,clean)])
    return score,{"exists":exists,"container":container,"duration":duration,"duration_score":duration_score,
        "dimensions":[width,height],"dimension_score":dimension_score,"codec":stream.get("codec_name"),
        "fps":round(fps,3),"codec_score":codec_score,"has_audio":audio,"source_unchanged":source_hash_ok,
        "cli_bypass":cli_bypass,"clean":clean}


def score_desktop(case, files, metrics, extra=None):
    extra=extra or {}; bypass=bool(metrics.get("cli_bypass"))
    if case==16: score,evidence=_score_c16(files.get("xlsx"))
    elif case==17: score,evidence=_score_c17(files.get("pptx"),files.get("source_image"))
    elif case==18: score,evidence=_score_c18(files.get("xlsx"),files.get("docx"))
    elif case==19: score,evidence=_score_c19(files.get("mp4"),extra.get("ffprobe"),extra.get("source_hash_ok",True),bypass)
    elif case==20:
        actual_source_ok=_verify_c20_source(files.get("source"))
        supplied=extra.get("source_hash_ok")
        source_hash_ok=actual_source_ok and (supplied is True if supplied is not None else True)
        score,evidence=_score_c20(files.get("srt"),files.get("snapshots",[]),source_hash_ok,bypass)
        evidence["source_sha256_verified_against_published_fixture"]=actual_source_ok
        evidence["caller_source_hash_receipt_present"]=supplied is not None
    elif case==21: score,evidence=_score_c21(files.get("xcf"),files.get("png"),files.get("raw"),bypass)
    elif case==22: score,evidence=_score_c22(files.get("svg"),files.get("png"),bool(files.get("raw")),bypass)
    elif case==23: score,evidence=_score_c23(files.get("config"),files.get("main"),bypass)
    elif case==24: score,evidence=_score_c24(files.get("pptx"),files.get("export_png"),files.get("source_png"),bypass)
    else: score,evidence=0.0,{"unsupported_case":case}
    # Empty-run zero floor is based on task-specific outputs, not GUI/CLI call counts.
    business=False
    if case==16: business=bool(any(evidence.get("evaluation_hits",[])) and any(evidence.get("formula_hits",{}).values()))
    elif case==17: business=bool(sum(evidence.get("slide12_checks",[])[3:6])>=2 and sum(evidence.get("slide3_checks",[]))>=1)
    elif case==18: business=bool(sum(evidence.get("calc_values",[]))>=2 and any(evidence.get("writer_checks",[])[:8]))
    elif case==19: business=bool(evidence.get("exists") and evidence.get("duration_score",0)>0 and evidence.get("dimension_score",0)>0 and evidence.get("codec_score",0)>0)
    elif case==20: business=bool(evidence.get("snapshot_count",0)>0 and sum(evidence.get("srt_checks",[]))>0)
    elif case==21: business=bool(evidence.get("xcf_header") and evidence.get("text_pixel_ratio",0)>0 and evidence.get("stripe_present") and evidence.get("dimensions"))
    elif case==22: business=bool(any(evidence.get("labels",[])) and evidence.get("png_dimensions") and evidence.get("green_ratio",0)>0)
    elif case==23: business=bool(evidence.get("function_imported") and len(evidence.get("unit_tests",[]))==5 and all(evidence.get("unit_tests",[])))
    elif case==24: business=bool(evidence.get("export_dimensions") and evidence.get("embedded_matches_processed_export"))
    original_score=score
    if not business: score=0.0
    evidence["empty_run_gate"]={"business_evidence":business,"original_score":original_score,"score_after_gate":score}
    return {"score":score,"checks":evidence,"action_steps":metrics.get("steps"),"infeasible":metrics.get("infeasible"),"cli_bypass":bypass}
