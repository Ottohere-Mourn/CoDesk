#!/usr/bin/env python3
from __future__ import annotations
import argparse,json,os,shutil,subprocess,time
from pathlib import Path
def run(cmd,**kw):return subprocess.run(cmd,check=True,timeout=120,**kw)
def main():
 p=argparse.ArgumentParser();p.add_argument("--source-dir",type=Path,required=True);p.add_argument("--workspace",type=Path,required=True);p.add_argument("--case-id",required=True);p.add_argument("--url",required=True);p.add_argument("--preflight-urls",default="[]");p.add_argument("--open-office");a=p.parse_args()
 if a.case_id!="OC-06":raise SystemExit("wrong case id")
 # The adapter mounts this case's ``guest/`` tree directly at --source-dir.
 src=a.source_dir/"assets/oc-06";dst=a.workspace/"oc-06"
 if not src.is_dir():raise SystemExit("EXPECTED_ASSET_DIRECTORY_MISSING: "+str(src))
 if dst.exists():raise SystemExit("refusing stale workspace")
 shutil.copytree(src,dst);(dst/"out").mkdir();(dst/"shared/coordination").mkdir(parents=True,exist_ok=True)
 # The QEMU writable overlay is backed by this episode's RAID directory.
 # Keep the live SQLite file in the shared Guest workspace so the ordinary
 # desktop user can transact on it. /storage is still explicitly mounted and
 # verified on RAID by the backend, but FUSE ownership makes it inaccessible
 # to the non-root Guest user on this image.
 storage_db=dst/"data/closeout.db"
 if not storage_db.is_file() or storage_db.stat().st_size<4096:
  raise SystemExit("GUEST_DATABASE_SEED_INVALID")
 storage_mode="raid_backed_guest_overlay"
 chrome=shutil.which("google-chrome") or shutil.which("google-chrome-stable")
 if not chrome:raise SystemExit("CHROME_EXECUTABLE_NOT_FOUND")
 for row in json.loads(a.preflight_urls):
  png=a.workspace/".bcg-preflight"/f"{row['case_id']}.png";png.parent.mkdir(parents=True,exist_ok=True);prof=a.workspace/".bcg-preflight"/f"chrome-{row['case_id']}";prof.mkdir(exist_ok=True)
  run([chrome,"--headless=new","--no-sandbox","--disable-gpu","--disable-dev-shm-usage","--disable-background-networking","--no-first-run","--disable-sync","--disable-extensions","--window-size=1600,900","--user-data-dir="+str(prof),"--screenshot="+str(png),row["url"]],capture_output=True,text=True)
  if not png.is_file() or png.stat().st_size<8000:raise SystemExit("CHROME_PREFLIGHT_BLANK")
 subprocess.Popen([chrome,"--no-first-run","--disable-sync","--disable-background-networking","--disable-extensions","--user-data-dir="+str(a.workspace/".oc-visible-chrome"),"--new-window",a.url],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
 time.sleep(2)
 if a.open_office:
  soffice=shutil.which("soffice") or shutil.which("libreoffice")
  if not soffice:raise SystemExit("LIBREOFFICE_NOT_FOUND")
  profile=dst/".lo-profile";profile.mkdir(exist_ok=True);subprocess.Popen([soffice,"-env:UserInstallation=file://"+str(profile),a.open_office],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
 print(json.dumps({"case_id":"OC-06","setup_completed":True,"workspace":str(dst),"office":"LibreOffice Calc","storage_mode":storage_mode,"database_path":str(storage_db)}))
if __name__=="__main__":main()
