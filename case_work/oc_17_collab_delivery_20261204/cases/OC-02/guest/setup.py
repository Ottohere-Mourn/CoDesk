#!/usr/bin/env python3
from __future__ import annotations
import argparse, json, os, shutil, subprocess, time
from pathlib import Path

def run(cmd,**kw): return subprocess.run(cmd,check=True,timeout=120,**kw)
def main():
 p=argparse.ArgumentParser();p.add_argument('--source-dir',type=Path,required=True);p.add_argument('--workspace',type=Path,required=True);p.add_argument('--case-id',required=True);p.add_argument('--url',required=True);p.add_argument('--preflight-urls',default='[]');p.add_argument('--open-office');a=p.parse_args()
 if a.case_id!='OC-02':raise SystemExit('wrong case id')
 src=a.source_dir/'assets/oc-02'; dst=a.workspace/'oc-02'
 if dst.exists():raise SystemExit('refusing stale OC-02 workspace')
 shutil.copytree(src,dst);(dst/'out').mkdir();(dst/'shared/coordination').mkdir(parents=True)
 # Per-Episode profile is shared by both actors in this Guest only.
 profile=dst/'.lo-profile';profile.mkdir(parents=True,exist_ok=True)
 env=dict(os.environ);env['SAL_USE_VCLPLUGIN']='gen';userprofile='file://'+str(profile)
 if not (dst/'plan/supply_plan.ods').exists():
  soffice=shutil.which('soffice') or shutil.which('libreoffice')
  if not soffice:raise SystemExit('LIBREOFFICE_NOT_FOUND')
  run([soffice,'--headless',f'-env:UserInstallation={userprofile}','--convert-to','ods','--outdir',str(dst/'plan'),str(dst/'plan/supply_plan_source.xlsx')],env=env,capture_output=True,text=True)
  converted=dst/'plan/supply_plan_source.ods'
  if not converted.exists():raise SystemExit('XLSX_TO_ODS_CONVERSION_FAILED')
  converted.replace(dst/'plan/supply_plan.ods')
 # Seed a real DataPilot object in a private, short-lived LO profile. Its
 # initial source is intentionally stale; the evaluated refresh must occur in
 # the shared visible Calc session, not in this setup helper.
 seed_profile=dst/'.pivot-seed-profile'
 seed=subprocess.run(['python3',str(a.source_dir/'seed_datapilot.py'),str(dst/'plan/supply_plan.ods'),str(seed_profile)],capture_output=True,text=True,timeout=120)
 if seed.returncode:raise SystemExit('DATAPILOT_SEED_FAILED: '+seed.stdout[-500:]+seed.stderr[-500:])
 shutil.rmtree(seed_profile,ignore_errors=True)
 (dst/'out/release_manifest.json').write_text(json.dumps({'schema':'oc02-release/v1','workbook_revision':'stale-1','pivot_refresh_required':True,'gui_refresh_confirmed':False},indent=2)+'\n')
 chrome=shutil.which('google-chrome') or shutil.which('google-chrome-stable')
 if not chrome:raise SystemExit('CHROME_EXECUTABLE_NOT_FOUND')
 for row in json.loads(a.preflight_urls):
  png=a.workspace/'.bcg-preflight'/f"{row['case_id']}.png";png.parent.mkdir(parents=True,exist_ok=True);prof=a.workspace/'.bcg-preflight'/f"chrome-{row['case_id']}";prof.mkdir(exist_ok=True)
  run([chrome,'--headless=new','--no-sandbox','--disable-gpu','--disable-dev-shm-usage','--disable-background-networking','--no-first-run','--disable-sync','--disable-extensions','--window-size=1600,900','--user-data-dir='+str(prof),'--screenshot='+str(png),row['url']],capture_output=True,text=True)
  if not png.is_file() or png.stat().st_size<10000:raise SystemExit('CHROME_PREFLIGHT_BLANK')
 subprocess.Popen([chrome,'--no-first-run','--disable-sync','--disable-background-networking','--disable-extensions','--user-data-dir='+str(a.workspace/'.oc-visible-chrome'),'--new-window',a.url],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
 time.sleep(2)
 if a.open_office:
  soffice=shutil.which('soffice') or shutil.which('libreoffice');subprocess.Popen([soffice,f'-env:UserInstallation={userprofile}',a.open_office],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True,env=env)
 print(json.dumps({'case_id':'OC-02','setup_completed':True,'workspace':str(dst),'office_profile':str(profile),'ods_sha256_required':True,'stale_pivot':True}))
if __name__=='__main__':main()
