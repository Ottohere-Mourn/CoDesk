#!/usr/bin/env python3
from __future__ import annotations
import argparse,json,os,shutil,subprocess,time
from pathlib import Path
def main():
 p=argparse.ArgumentParser();p.add_argument('--source-dir',type=Path,required=True);p.add_argument('--workspace',type=Path,required=True);p.add_argument('--case-id',required=True);p.add_argument('--url',required=True);p.add_argument('--preflight-urls',default='[]');a=p.parse_args()
 if a.case_id!='OC-03':raise SystemExit('wrong case id')
 src=a.source_dir/'assets/oc-03';dst=a.workspace/'oc-03'
 if dst.exists():raise SystemExit('refusing stale OC-03 workspace')
 shutil.copytree(src,dst);(dst/'out').mkdir();(dst/'shared/coordination').mkdir(parents=True)
 con=shutil.which('google-chrome') or shutil.which('google-chrome-stable')
 if not con:raise SystemExit('CHROME_EXECUTABLE_NOT_FOUND')
 for row in json.loads(a.preflight_urls):
  png=a.workspace/'.bcg-preflight'/f"{row['case_id']}.png";png.parent.mkdir(parents=True,exist_ok=True);prof=a.workspace/'.bcg-preflight'/f"chrome-{row['case_id']}";prof.mkdir(exist_ok=True)
  r=subprocess.run([con,'--headless=new','--no-sandbox','--disable-gpu','--disable-dev-shm-usage','--disable-background-networking','--no-first-run','--disable-sync','--disable-extensions','--window-size=1600,900','--user-data-dir='+str(prof),'--screenshot='+str(png),row['url']],capture_output=True,text=True,timeout=90)
  if r.returncode or not png.is_file() or png.stat().st_size<10000:raise SystemExit('CHROME_PREFLIGHT_BLANK')
 subprocess.Popen([con,'--no-first-run','--disable-sync','--disable-background-networking','--disable-extensions','--user-data-dir='+str(a.workspace/'.oc03-chrome-profile'),'--new-window',a.url],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
 time.sleep(2);print(json.dumps({'case_id':'OC-03','setup_completed':True,'workspace':str(dst),'host_canvas':a.url,'token_not_staged':True}))
if __name__=='__main__':main()
