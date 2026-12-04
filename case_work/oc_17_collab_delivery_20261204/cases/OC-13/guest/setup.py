"""OC-13 fixture builder: product-photo eligibility, quote noise and native docs."""
from __future__ import annotations
import argparse,csv,hashlib,json,random,shutil,subprocess,sys,zipfile,os
from pathlib import Path

def build(r: Path, *, offline: bool = True):
 if r.exists() and (not r.is_dir() or not (r/'.bc-case-assets').is_dir()):raise SystemExit('refusing overwrite of unmanaged workspace')
 for d in ['fixtures/raw_photos','spec','design','pricing','deck','out','coordination']: (r/d).mkdir(parents=True,exist_ok=True)
 try:from PIL import Image,ImageDraw
 except ImportError as e:raise SystemExit('Pillow is required in the standard Guest image') from e
 random.seed(13013); catalog=[]
 for i in range(48):
  w=1600 if i%5 else 1200;h=1200 if i%7 else 800; clip=.5+(i%9)*.2; tag='studio_daylight' if i%6==0 else ['warm','warehouse','studio_daylight'][i%3]
  pid=f'PHOTO-{i+1:03d}'; im=Image.new('RGB',(w,h),(60+i,100+i%100,140)); dr=ImageDraw.Draw(im);dr.rectangle((w//5,h//5,4*w//5,4*h//5),fill=(170,110+i%80,70+i%60)); im.save(r/'fixtures/raw_photos'/f'{pid}.png',optimize=True)
  catalog.append({'photo_id':pid,'file':f'{pid}.png','width':w,'height':h,'clipped_white_pct':round(clip,2),'lighting_tag':tag})
 with (r/'fixtures/photo_catalog.csv').open('w',newline='',encoding='utf-8') as f:
  w=csv.DictWriter(f,fieldnames=['photo_id','file','width','height','clipped_white_pct','lighting_tag']);w.writeheader();w.writerows(catalog)
 fields=['quote_id','region','currency','list_price_usd','discount_pct','cost_usd','units','quote_status','bundle_subsidy_usd']
 with (r/'fixtures/sales_channel_quotes.csv').open('w',newline='',encoding='utf-8') as f:
  w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
  for i in range(6800):
   region=['NA','EU','APAC','LATAM'][i%4];listp=100+(i%11)*10;disc=18 if i%7 else 30;cost=57.89 if i%7 else 62.0
   w.writerow({'quote_id':f'Q-{i+1:05d}','region':region,'currency':'USD' if i%8 else 'EUR','list_price_usd':listp,'discount_pct':disc,'cost_usd':cost,'units':1+i%12,'quote_status':'TEST' if i%97==0 else 'VALID','bundle_subsidy_usd':0 if i%7 else 4})
 badge=Image.new('RGBA',(240,110),(0,0,0,0));bd=ImageDraw.Draw(badge);bd.rounded_rectangle((4,4,235,105),radius=22,fill=(198,34,43,238),outline=(255,255,255,255),width=5);bd.text((48,43),'PROMO',fill=(255,255,255,255));badge.save(r/'fixtures/promo_badge.png',optimize=True)
 (r/'spec/brand_and_pricing_rules.md').write_text('''# Product launch and pricing rules\nEligible hero sources must be at least 1600x1200, clipped white <=1.5%, and tagged `studio_daylight`. Keep a 1280x720 banner. The badge opaque area is <=12%, leaving the documented right safe zone clear. Regional approved margin is at least 28%. Normalize each quote to USD, remove TEST/invalid lines, and apply bundle subsidy before margin. Keep exactly five slides; the legal disclaimer appears on slides 1 and 4 at >=14 pt.\n''',encoding='utf-8')
 # Valid ODF starter packages; the Guest-side GIMP batch writer below creates
 # the only XCF source, so no fake placeholder is ever accepted.
 pricing_xml='''<?xml version="1.0" encoding="UTF-8"?><office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" office:version="1.2"><office:body><office:spreadsheet><table:table table:name="Regional Tiers"><table:table-row><table:table-cell office:value-type="string"><text:p>Region</text:p></table:table-cell><table:table-cell office:value-type="string"><text:p>Gross Margin</text:p></table:table-cell></table:table-row><table:table-row><table:table-cell office:value-type="string"><text:p>Initial stale prices - refresh from quotes</text:p></table:table-cell><table:table-cell table:formula="of:=0" office:value-type="float" office:value="0"><text:p>0</text:p></table:table-cell></table:table-row></table:table></office:spreadsheet></office:body></office:document-content>'''
 with zipfile.ZipFile(r/'pricing/regional_tiers.ods','w') as z:
  z.writestr('mimetype','application/vnd.oasis.opendocument.spreadsheet',compress_type=zipfile.ZIP_STORED);z.writestr('content.xml',pricing_xml);z.writestr('data-pilot-tables.xml','<data-pilot-tables stale="true"/>')
 slides=''.join(f'<draw:page draw:name="Slide {i}"><draw:frame svg:x="2cm" svg:y="2cm" svg:width="23cm" svg:height="2cm"><draw:text-box><text:p>Product launch - Slide {i}</text:p></draw:text-box></draw:frame></draw:page>' for i in range(1,6))
 deck_xml='''<?xml version="1.0" encoding="UTF-8"?><office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0" office:version="1.2"><office:body><office:presentation>'''+slides+'''</office:presentation></office:body></office:document-content>'''
 with zipfile.ZipFile(r/'deck/product_launch.odp','w') as z:
  z.writestr('mimetype','application/vnd.oasis.opendocument.presentation',compress_type=zipfile.ZIP_STORED);z.writestr('content.xml',deck_xml)
 if not offline:
  gimp=shutil.which('gimp');soffice=shutil.which('soffice') or shutil.which('libreoffice')
  if not gimp or not soffice:raise SystemExit('GIMP and LibreOffice are required; no package installation attempted')
  # Open a genuine eligible source in the native GUI. The Actor creates and
  # saves the layered XCF interactively; setup never invokes GIMP batch mode.
  first=next((p for p in sorted((r/'fixtures/raw_photos').glob('*.png')) if p.is_file()),None)
  if first is None:raise SystemExit('candidate product-photo fixture set is empty')
  subprocess.Popen([gimp,str(first)],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
  subprocess.Popen([soffice,'--calc',str(r/'pricing/regional_tiers.ods')],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
  subprocess.Popen([soffice,'--impress',str(r/'deck/product_launch.odp')],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
 return {'case_id':'OC-13','photo_rows':len(catalog),'quote_rows':6800,'workspace':str(r),'offline':offline}

def main():
 p=argparse.ArgumentParser();p.add_argument('--workspace',type=Path,required=True);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[1]);p.add_argument('--case-id',default='OC-13');p.add_argument('--offline',action='store_true');a=p.parse_args()
 if a.case_id!='OC-13':raise SystemExit('OC-13 setup only')
 r=a.workspace/'oc-13'/'product-launch'
 print(json.dumps(build(r, offline=a.offline)))
if __name__=='__main__':main()
