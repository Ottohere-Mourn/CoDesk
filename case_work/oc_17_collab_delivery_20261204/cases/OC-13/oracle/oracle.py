"""OC-13 independent artwork/pricing/deck validator."""
from __future__ import annotations
import csv,hashlib,json,sys,zipfile
from decimal import Decimal
from pathlib import Path
from struct import unpack
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT));from pipeline.grade import make_grade
def _p(r,rel):
 for p in (r/'guest-output'/rel,r/'guest-inputs'/rel,r/rel):
  if p.is_file():return p
 return r/rel
def _j(r,rel):
 try:return json.loads(_p(r,rel).read_text(encoding='utf-8'))
 except Exception:return {}
def _number(value,default=None):
 try:
  if isinstance(value,bool) or value is None:return default
  return Decimal(str(value).replace(',',''))
 except Exception:return default
def _eq_num(value,expected,tol=Decimal('0')):
 actual=_number(value)
 return actual is not None and abs(actual-Decimal(str(expected)))<=tol
def _csv(p):
 try:
  with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
 except Exception:return []
def _xcf_structure(raw:bytes):
 """Parse the XCF offset graph; a header/string lookalike is not an XCF."""
 try:
  if len(raw)<40 or raw[:9]!=b'gimp xcf ':return {'valid':False,'reason':'bad_magic_or_short_file'}
  tag=raw[9:13]
  version=0 if tag==b'file' else int(tag[1:]) if tag[:1]==b'v' and tag[1:].isdigit() else -1
  if version<0 or raw[13]!=0:return {'valid':False,'reason':'bad_version_tag'}
  ptr_size=8 if version>10 else 4
  pos=14
  width,height,base=unpack('>III',raw[pos:pos+12]);pos+=12
  if version>=4:pos+=4
  def u32(at):
   if at<0 or at+4>len(raw):raise ValueError('truncated uint32')
   return unpack('>I',raw[at:at+4])[0]
  def ptr(at):
   if at<0 or at+ptr_size>len(raw):raise ValueError('truncated pointer')
   return int.from_bytes(raw[at:at+ptr_size],'big')
  def prop_end(at):
   for _ in range(4096):
    kind,size=u32(at),u32(at+4);at+=8
    if kind==0:
     if size!=0:raise ValueError('invalid property terminator')
     return at
    if size>len(raw) or at+size>len(raw):raise ValueError('property outside file')
    at+=size
   raise ValueError('unbounded property list')
  def ptr_array(at,limit=10000):
   vals=[]
   for _ in range(limit):
    v=ptr(at);at+=ptr_size
    if v==0:return vals,at
    if v>=len(raw):raise ValueError('pointer outside file')
    vals.append(v)
   raise ValueError('unterminated pointer array')
  pos=prop_end(pos)
  layer_ptrs,pos=ptr_array(pos)
  if not layer_ptrs or len(layer_ptrs)>128:return {'valid':False,'reason':'invalid_layer_pointer_list'}
  layers=[]
  for lo in layer_ptrs:
   lw,lh,lt=u32(lo),u32(lo+4),u32(lo+8);p=lo+12
   n=u32(p);p+=4
   if n<1 or n>4096 or p+n>len(raw):raise ValueError('invalid layer name length')
   nb=raw[p:p+n];p+=n
   if not nb.endswith(b'\0'):raise ValueError('unterminated layer name')
   name=nb[:-1].decode('utf-8')
   p=prop_end(p);hptr,mptr=ptr(p),ptr(p+ptr_size);p+=2*ptr_size
   # The XCF layer record ends with hierarchy and optional mask offsets.
   # There is no generic trailing "effects pointer array" in v011 records;
   # interpreting the hierarchy header as one rejects valid GIMP-authored XCFs.
   if hptr==0 or hptr>=len(raw):raise ValueError('missing hierarchy')
   if mptr and mptr>=len(raw):raise ValueError('invalid mask offset')
   hw,hh,bpp=u32(hptr),u32(hptr+4),u32(hptr+8)
   levs,_=ptr_array(hptr+12,limit=128)
   if (hw,hh)!=(lw,lh) or not bpp or not levs:raise ValueError('invalid hierarchy header')
   # Validate first level geometry and tile offset table. Pixel encoding may
   # be compressed, so the Oracle intentionally verifies genuine in-file tile
   # blocks rather than interpreting a particular GIMP compression mode.
   lv=levs[0];vw,vh=u32(lv),u32(lv+4);tcount=((vw+63)//64)*((vh+63)//64)
   if (vw,vh)!=(lw,lh) or tcount<1 or tcount>10000:raise ValueError('invalid level geometry')
   tiles=[];tp=lv+8
   for _ in range(tcount):
    t=ptr(tp);tp+=ptr_size
    if t==0 or t>=len(raw):raise ValueError('missing or invalid pixel tile')
    tiles.append(t)
   if ptr(tp)!=0:raise ValueError('unterminated tile array')
   if len(set(tiles))!=len(tiles):raise ValueError('duplicate tile pointers')
   # Nonempty pixel payload requires a nonempty block after every tile pointer.
   if any(t+4>=len(raw) for t in tiles):raise ValueError('empty pixel tile block')
   layers.append({'name':name,'width':lw,'height':lh,'type':lt,'bpp':bpp,'tile_count':len(tiles),'nonempty_tiles':len(tiles),'hierarchy_offset':hptr,'mask_present':bool(mptr)})
  names={x['name'] for x in layers}
  required={'Bg_Base','Product_Shot','Promo_Badge'}
  valid=(width,height)==(1280,720) and base==0 and required.issubset(names) and len({x['hierarchy_offset'] for x in layers})==len(layers)
  return {'valid':valid,'version':version,'pointer_width':ptr_size,'width':width,'height':height,'base_type':base,'layers':layers,'required_names_present':required.issubset(names)}
 except Exception as exc:
  return {'valid':False,'reason':type(exc).__name__}
def grade_episode(snapshot_root,receipt,run_id):
 r=Path(snapshot_root); catalog=_csv(_p(r,'fixtures/photo_catalog.csv')); qa=_j(r,'out/visual_qa.json');photo=next((x for x in catalog if x.get('photo_id')==qa.get('selected_photo_id')),{});chosen=bool(photo) and int(photo.get('width',0))>=1600 and int(photo.get('height',0))>=1200 and float(photo.get('clipped_white_pct',99))<=1.5 and photo.get('lighting_tag')=='studio_daylight'
 banner=_p(r,'out/hero_banner.png');dim=False;badge=999;safe=False;banner_sha=''
 try:
  raw=banner.read_bytes();banner_sha=hashlib.sha256(raw).hexdigest();dim=raw[:8]==b'\x89PNG\r\n\x1a\n' and unpack('>II',raw[16:24])==(1280,720);badge=float(qa.get('badge_area_pct',999));safe=qa.get('right_safezone_clear') is True
 except Exception:pass
 xcf=_p(r,'design/launch_banner.xcf');xcfbytes=xcf.read_bytes() if xcf.is_file() else b''
 xcf_info=_xcf_structure(xcfbytes);xcf_magic=xcfbytes.startswith(b'gimp xcf ')
 xcf_dims=(xcf_info.get('width'),xcf_info.get('height'))==(1280,720)
 layers=xcf_info.get('valid') is True
 pricing=_csv(_p(r,'out/pricing_summary.csv')); audit=_j(r,'out/pricing_audit.json');expected_cols=['region','currency','list_price_usd','discount_pct','net_price_usd','gross_margin_pct','approved_tier'];rawquotes=_csv(_p(r,'fixtures/sales_channel_quotes.csv'))
 margins=[];price_ok=bool(pricing)
 for row in pricing:
  try:
   margin=float(row['gross_margin_pct']);margins.append(margin);price_ok &= margin>=28 and row['approved_tier']!=''
  except Exception:price_ok=False
 pricing_schema=bool(pricing) and list(pricing[0])==expected_cols
 ods=_p(r,'pricing/regional_tiers.ods');deck=_p(r,'deck/product_launch.odp');pdf=_p(r,'out/product_launch.pdf');audit_host=_j(r,'host-snapshots/deck_visual_audit.json')
 try:
  from xml.etree import ElementTree as ET
  with zipfile.ZipFile(ods) as z:
   root=ET.fromstring(z.read('content.xml')); names=z.namelist()
  tns='urn:oasis:names:tc:opendocument:xmlns:table:1.0'; ons='urn:oasis:names:tc:opendocument:xmlns:office:1.0'
  cells=root.findall('.//{%s}table-cell'%tns)
  calc_ok=any(c.get('{%s}formula'%tns) is not None and c.get('{%s}value'%ons) is not None for c in cells) and any('data-pilot' in n.lower() for n in names) and any('pivot' in (t.get('{%s}name'%tns,'').lower()) for t in root.findall('.//{%s}table'%tns))
 except Exception:calc_ok=False
 try:
  with zipfile.ZipFile(deck) as z:embedded=any(hashlib.sha256(z.read(n)).hexdigest()==banner_sha for n in z.namelist() if n.startswith('Pictures/'));deck_ok=embedded
 except Exception:deck_ok=False
 slides=audit_host.get('disclaimer_slides',[])
 slides_norm=sorted(int(x) for x in slides) if isinstance(slides,list) else []
 pdf_ok=_eq_num(audit_host.get('pages'),5) and _eq_num(audit_host.get('overlap_count'),0) and slides_norm==[1,4] and _number(audit_host.get('font_pt_min'),Decimal(0))>=14
 a=[{'id':'A01','weight':.30,'passed':chosen and _eq_num(qa.get('canvas_width'),1280) and _eq_num(qa.get('canvas_height'),720) and qa.get('banner_sha256')==banner_sha,'evidence':{'selected_photo_eligible':chosen,'qa_keys':sorted(qa)}},{'id':'A02','weight':.35,'passed':layers and dim,'evidence':{'xcf_magic':xcf_magic,'xcf_dimensions_valid':xcf_dims,'xcf_structure':xcf_info,'png_1280x720':dim}},{'id':'A03','weight':.35,'passed':badge<=12 and safe,'evidence':{'badge_area_pct':badge,'right_safezone_clear':safe}}]
 b=[{'id':'B01','weight':.35,'passed':pricing_schema and price_ok and len(rawquotes)==6800,'evidence':{'source_rows':len(rawquotes),'valid_quotes':audit.get('valid_quotes'),'minimum_margin':min(margins) if margins else None}},{'id':'B02','weight':.30,'passed':calc_ok and _eq_num(audit.get('source_rows'),6800),'evidence':{'calc_formula_cache_and_pivot':calc_ok,'audit_keys':sorted(audit)}},{'id':'B03','weight':.35,'passed':deck_ok and pdf_ok,'evidence':{'banner_embedded_hash':deck_ok,'pdf_visual_audit':audit_host}}]
 joint=[{'id':'J01','passed':deck_ok,'required':True,'evidence':{'embedded_banner_matches':deck_ok}},{'id':'J02','passed':pdf_ok,'required':True,'evidence':audit_host},{'id':'J03','passed':safe and price_ok,'required':True,'evidence':{'visual_margin_redlines':safe and price_ok}}]
 return make_grade(case_id='OC-13',run_id=run_id,actor_a_checks=a,actor_b_checks=b,joint_checks=joint,failure_reasons=[] if all(x['passed'] for x in a+b+joint) else ['artwork, margin, Calc refresh, embedded asset, or rendered deck requirement failed'],run_metadata={'oracle':'oc13-layer-pricing-deck/v1','private_briefs_not_guest_readable':True})
