#!/usr/bin/env python3
"""Build a secret-free host-authority/control deployment archive for RAID."""
from __future__ import annotations
import hashlib, json, shutil, tarfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"deployment"/"payload"
CASES=("BCG-COOP4","BCG-COOP5","BCG-COOP6","BCG-COOP7","BCG-COOP8","BCG-COOP9")
ENGINES={"hanabi":"hanabi","sky_team":"sky_team","last_door":"last_door"}

def copy_file(src:Path,dst:Path):
    dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(src,dst)

def main():
    if OUT.exists(): shutil.rmtree(OUT)
    auth=OUT/"authority"; control=OUT/"control"
    for name in ("__init__.py","protocol.py","server.py","scoring.py"):
        copy_file(ROOT/"authority"/name,auth/"authority"/name)
    copy_file(ROOT/"engines"/"__init__.py",auth/"engines"/"__init__.py")
    for engine in set(ENGINES.values()):
        copy_file(ROOT/"engines"/(engine+".py"),auth/"engines"/(engine+".py"))
        for src in (ROOT/"engines"/engine/"static").iterdir():
            if src.is_file(): copy_file(src,auth/"engines"/engine/"static"/src.name)
        server=f'''#!/usr/bin/env python3\nfrom pathlib import Path\nimport argparse,sys\nROOT=Path(__file__).resolve().parents[2]\nsys.path.insert(0,str(ROOT))\nfrom authority.server import serve\np=argparse.ArgumentParser()\np.add_argument("--port",required=True,type=int)\np.add_argument("--scenario",required=True,type=Path)\np.add_argument("--state-file",required=True,type=Path)\np.add_argument("--credentials-file",required=True,type=Path)\np.add_argument("--bind-host",default="172.17.0.1")\na=p.parse_args()\nserve({engine!r},a.scenario,a.state_file,a.credentials_file,Path(__file__).with_name("static"),a.bind_host,a.port)\n'''
        target=auth/"engines"/engine/"server.py";target.parent.mkdir(parents=True,exist_ok=True);target.write_text(server,encoding="utf-8",newline="\n")
    for case_id in CASES:
        source=ROOT/"cases"/case_id;dest=auth/"cases"/case_id
        for name in ("case.json","scenario.json","prompt_A.txt","prompt_B.txt","oracle.py"):
            copy_file(source/name,dest/name)
    for name in ("run_coop_episode.py","run_coop_queue.py","run_visual_retries.py","remote_http_smoke.py","guest_setup.py","sitecustomize.py"):
        copy_file(ROOT/"deployment"/name,control/name)
    copy_file(ROOT/"deployment"/"runner_bootstrap.py",control/"bcg_runner_bootstrap.py")
    # The runner's Docker-provider overlay imports this pinned ownership and
    # cleanup helper. Keep a byte-for-byte copy in the new batch instead of
    # modifying the shared OSWorld checkout or borrowing its Python path.
    for src in (ROOT/"deployment"/"swcub-overlay").rglob("*.py"):
        copy_file(src, control/"swcub-overlay"/src.relative_to(ROOT/"deployment"/"swcub-overlay"))
    (OUT/"README.txt").write_text("Host-private authority is to be extracted only under /tmp/bcg-new3-expand6-authority-20261130.\nThe control scripts belong under the independent RAID batch control/ directory.\nNo real per-episode token is included.\n",encoding="utf-8",newline="\n")
    files=[]
    for p in sorted(x for x in OUT.rglob("*") if x.is_file()):
        files.append({"path":p.relative_to(OUT).as_posix(),"size":p.stat().st_size,"sha256":hashlib.sha256(p.read_bytes()).hexdigest()})
    manifest={"schema":"bcg-new3-deployment-manifest/v1","cases":list(CASES),"files":files,
              "authority_guest_mounts":False,"real_tokens_included":False}
    (OUT/"deployment-manifest.json").write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf-8")
    archive=ROOT/"deployment"/"bcg-new3-deploy-payload.tar.gz"
    with tarfile.open(archive,"w:gz") as tf: tf.add(OUT,arcname="payload")
    print(json.dumps({"archive":str(archive),"files":len(files),"bytes":archive.stat().st_size,
                      "sha256":hashlib.sha256(archive.read_bytes()).hexdigest()},indent=2))
if __name__=="__main__":main()
