#!/usr/bin/env python3
from __future__ import annotations
import argparse,json,os,shutil,subprocess,time
from pathlib import Path
def cmd(args):return subprocess.run(args,check=True,capture_output=True,text=True,timeout=90)
def main():
 p=argparse.ArgumentParser();p.add_argument('--source-dir',type=Path,required=True);p.add_argument('--workspace',type=Path,required=True);p.add_argument('--case-id',required=True);p.add_argument('--url',required=True);p.add_argument('--preflight-urls',default='[]');p.add_argument('--open-office');a=p.parse_args()
 if a.case_id!='OC-05':raise SystemExit('wrong case id')
 asset=a.source_dir/'assets/oc-05';dst=a.workspace/'oc-05'
 if dst.exists():raise SystemExit('refusing stale OC-05 workspace')
 shutil.copytree(asset/'repo/main',dst/'repo/main');(dst/'repo').mkdir(exist_ok=True);(dst/'review').mkdir(parents=True);(dst/'out').mkdir();shutil.copytree(asset/'preview',dst/'preview')
 shutil.copytree(asset/'repo/main/review',dst/'review',dirs_exist_ok=True)
 git=shutil.which('git')
 if not git:raise SystemExit('GIT_NOT_FOUND')
 main=dst/'repo/main';cmd([git,'-C',str(main),'init','-b','main']);cmd([git,'-C',str(main),'config','user.name','OC Pilot Editor']);cmd([git,'-C',str(main),'config','user.email','oc-pilot@example.invalid']);cmd([git,'-C',str(main),'add','.']);cmd([git,'-C',str(main),'commit','-m','Base incident policy']);
 cmd([git,'-C',str(main),'worktree','add','-b','actor_a',str(dst/'repo/actor_a')]);cmd([git,'-C',str(main),'worktree','add','-b','actor_b',str(dst/'repo/actor_b')])
 chrome=shutil.which('google-chrome') or shutil.which('google-chrome-stable')
 if not chrome:raise SystemExit('CHROME_EXECUTABLE_NOT_FOUND')
 for row in json.loads(a.preflight_urls):
  png=a.workspace/'.bcg-preflight'/f"{row['case_id']}.png";png.parent.mkdir(parents=True,exist_ok=True);prof=a.workspace/'.bcg-preflight'/f"chrome-{row['case_id']}";prof.mkdir(exist_ok=True)
  rr=subprocess.run([chrome,'--headless=new','--no-sandbox','--disable-gpu','--disable-dev-shm-usage','--disable-background-networking','--no-first-run','--disable-sync','--disable-extensions','--window-size=1600,900','--user-data-dir='+str(prof),'--screenshot='+str(png),row['url']],capture_output=True,text=True,timeout=90)
  if rr.returncode or not png.is_file() or png.stat().st_size<10000:raise SystemExit('CHROME_PREFLIGHT_BLANK')
 subprocess.Popen([chrome,'--no-first-run','--disable-sync','--disable-background-networking','--disable-extensions','--user-data-dir='+str(a.workspace/'.oc05-chrome-profile'),'--new-window',a.url],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
 soffice=shutil.which('soffice') or shutil.which('libreoffice');profile=dst/'.lo-profile';profile.mkdir(parents=True,exist_ok=True)
 if a.open_office:subprocess.Popen([soffice,'-env:UserInstallation=file://'+str(profile),a.open_office],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
 time.sleep(2);print(json.dumps({'case_id':'OC-05','setup_completed':True,'worktrees':['main','actor_a','actor_b'],'initial_git_commit':cmd([git,'-C',str(main),'rev-parse','HEAD']).stdout.strip(),'office_profile':str(profile)}))
if __name__=='__main__':main()
