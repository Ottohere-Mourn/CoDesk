#!/usr/bin/env python3
"""Batch-only six-slot queue; uses only this expansion's isolated run root."""
from __future__ import annotations
import argparse, json, os, shutil, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path

CASES=("BCG-COOP4","BCG-COOP5","BCG-COOP6","BCG-COOP7","BCG-COOP8","BCG-COOP9")

def now(): return datetime.now(timezone.utc).isoformat()
def atomic(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name(path.name+f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj,indent=2)+"\n",encoding="utf-8")
    os.replace(tmp,path)

def resource_sample():
    return {"root_available_bytes": shutil.disk_usage("/").free,
            "raid_available_bytes": shutil.disk_usage("/mnt/raid1").free}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--batch-root",type=Path,default=Path("/mnt/raid1/mjh/codesk-runs/bcg-new3-expand6-20261130"))
    p.add_argument("--authority-root",type=Path,default=Path("/tmp/bcg-new3-expand6-authority-20261130"))
    p.add_argument("--runner-python",default=os.environ.get("CODEDESK_BCG_RUNNER_PYTHON","/home/mjh/.cache/codesk-food-recall-setup-20261124/osworld-venv/bin/python"))
    p.add_argument("--max-parallel",type=int,default=6)
    a=p.parse_args()
    if a.max_parallel!=6: raise SystemExit("This approved expansion queue is fixed at 6 parallel Episodes")
    batch=a.batch_root.resolve();authority=a.authority_root.resolve();control=batch/"control"
    script=control/"run_coop_episode.py"
    if not str(batch).startswith("/mnt/raid1/") or not script.is_file() or not authority.is_dir():
        raise SystemExit("Expansion paths are not installed at the approved RAID/private-authority locations")
    status={"schema":"bcg-new3-queue-status/v1","batch":"bcg-new3-expand6-20261130","max_parallel":6,
            "started_at_utc":now(),"updated_at_utc":now(),"state":"running","cases":{}}
    for case_id in CASES: status["cases"][case_id]={"state":"queued","run_id":None,"exit_code":None}
    queue_json=control/"queue-status.json";queue_log=control/"queue.log"
    atomic(queue_json,status)
    log=queue_log.open("a",buffering=1,encoding="utf-8")
    pending=list(CASES);running={};awaiting_preflight=None
    while pending or running:
        while pending and len(running)<6 and awaiting_preflight is None:
            sample=resource_sample()
            if sample["root_available_bytes"] < 8 * 1024**3:
                status.update({"state":"paused_root_guard","resource_sample":sample,
                               "guard_reason":"root free space below 8 GiB; no new Episode launched"})
                status["updated_at_utc"]=now();atomic(queue_json,status)
                log.write(json.dumps({"event":"paused_root_guard","resource_sample":sample,"at_utc":now()})+"\n")
                break
            case_id=pending.pop(0)
            run_id=time.strftime("coop-%Y%m%dT%H%M%SZ",time.gmtime())+"-"+case_id.lower()
            out=(control/(case_id+".stdout.log")).open("ab",buffering=0)
            env=dict(os.environ)
            env["CODEDESK_BCG_BATCH_ROOT"]=str(batch)
            env["CODEDESK_BCG_AUTHORITY_ROOT"]=str(authority)
            env["CODEDESK_BCG_CONTROL_ROOT"]=str(control)
            env.setdefault("CODEDESK_BCG_PRIVATE_RUNTIME_ROOT","/home/mjh/.local/state/codesk-bcg-runtime-expand6-20261130")
            # POSIX-private ephemeral Codex/runner temp cannot live on the
            # fuseblk RAID mount (chmod is unsupported there). Heavy Guest
            # /storage and qcow writable layers remain explicitly on RAID.
            env.setdefault("CODEDESK_BCG_PRIVATE_TEMP_ROOT","/dev/shm/codesk-bcg-expand6-temp-20261130")
            env["PYTHONDONTWRITEBYTECODE"]="1"
            command=[a.runner_python,str(script),case_id,run_id,"--batch-root",str(batch),
                     "--authority-root",str(authority),"--control-root",str(control)]
            proc=subprocess.Popen(command,cwd=str(control),env=env,stdin=subprocess.DEVNULL,stdout=out,stderr=subprocess.STDOUT,start_new_session=True)
            running[case_id]=(proc,out,run_id)
            preflight_path=batch/"trajectories"/case_id/run_id/"backend-capture/visual-preflight-ready.json"
            awaiting_preflight=(case_id,run_id,preflight_path)
            status["cases"][case_id].update({"state":"running","stage":"waiting_for_visual_preflight",
                                              "run_id":run_id,"pid":proc.pid,"started_at_utc":now()})
            log.write(json.dumps({"event":"launched_waiting_visual_preflight","case_id":case_id,"run_id":run_id,"pid":proc.pid,"at_utc":now()})+"\n")
            status["updated_at_utc"]=now();atomic(queue_json,status)
        if awaiting_preflight is not None:
            pre_case,pre_run,pre_path=awaiting_preflight
            pre_proc=running.get(pre_case,(None,None,None))[0]
            if pre_path.is_file():
                try: ready=json.loads(pre_path.read_text(encoding="utf-8")).get("ready") is True
                except Exception: ready=False
                if ready:
                    status["cases"][pre_case]["stage"]="visual_preflight_passed"
                    log.write(json.dumps({"event":"visual_preflight_passed_next_launch_allowed","case_id":pre_case,"run_id":pre_run,"at_utc":now()})+"\n")
                    awaiting_preflight=None
            elif pre_proc is None or pre_proc.poll() is not None:
                log.write(json.dumps({"event":"episode_exited_before_visual_preflight","case_id":pre_case,"run_id":pre_run,"at_utc":now()})+"\n")
                awaiting_preflight=None
        for case_id,(proc,out,run_id) in list(running.items()):
            code=proc.poll()
            if code is not None:
                out.close()
                running.pop(case_id)
                state="completed" if code==0 else "failed"
                status["cases"][case_id].update({"state":state,"exit_code":code,"ended_at_utc":now()})
                log.write(json.dumps({"event":"finished","case_id":case_id,"run_id":run_id,"exit_code":code,"at_utc":now()})+"\n")
                if awaiting_preflight is not None and awaiting_preflight[0]==case_id:
                    awaiting_preflight=None
        status["updated_at_utc"]=now()
        sample=resource_sample();status["resource_sample"]=sample
        if pending and sample["root_available_bytes"] < 8 * 1024**3:
            status["state"]="paused_root_guard"
            status["guard_reason"]="root free space below 8 GiB; waiting before launching remaining Episodes"
        else:
            status.pop("guard_reason",None)
            status["state"]="running" if pending or running else ("completed" if all(x["state"]=="completed" for x in status["cases"].values()) else "completed_with_failures")
        atomic(queue_json,status)
        lines=["# BCG New3 Expand6 Queue Status","",f"State: `{status['state']}`",f"Parallel slots: `{len(running)}/6`",
               f"Root free: `{sample['root_available_bytes']/1024**3:.1f} GiB` (launch guard: 8 GiB)",
               f"RAID free: `{sample['raid_available_bytes']/1024**3:.1f} GiB`",f"Updated: `{status['updated_at_utc']}`","", "| Case | State | Run ID | Exit |", "|---|---|---|---:|"]
        for case_id,item in status["cases"].items():
            run_id = item["run_id"] or "-"
            exit_code = item["exit_code"] if item["exit_code"] is not None else "-"
            lines.append(f"| {case_id} | {item['state']} | {run_id} | {exit_code} |")
        (batch/"STATUS.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
        time.sleep(5)
    log.close()
    return 0 if status["state"]=="completed" else 1
if __name__=="__main__": raise SystemExit(main())
