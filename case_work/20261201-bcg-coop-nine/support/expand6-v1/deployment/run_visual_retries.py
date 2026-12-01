#!/usr/bin/env python3
"""Retry only first-wave Episodes that failed before Actor spawn at visual preflight."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

CASES = ("BCG-COOP7", "BCG-COOP9")


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def atomic(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + f".{os.getpid()}.tmp")
    temp.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)


def main() -> int:
    root = Path(os.environ.get(
        "CODEDESK_BCG_BATCH_ROOT",
        "/mnt/raid1/mjh/codesk-runs/bcg-new3-expand6-20261130",
    )).resolve()
    authority = Path(os.environ.get(
        "CODEDESK_BCG_AUTHORITY_ROOT", "/tmp/bcg-new3-expand6-authority-20261130"
    )).resolve()
    control = root / "control"
    episode_script = control / "run_coop_episode.py"
    if not str(root).startswith("/mnt/raid1/") or not episode_script.is_file() or not authority.is_dir():
        raise SystemExit("Retry paths must remain inside the new RAID batch and private authority")
    runner_python = os.environ.get(
        "CODEDESK_BCG_RUNNER_PYTHON",
        "/home/mjh/.cache/codesk-food-recall-setup-20261124/osworld-venv/bin/python",
    )
    if not Path(runner_python).is_file():
        raise SystemExit("Formal OSWorld runner Python is unavailable")

    state = {
        "schema": "bcg-new3-visual-retry-status/v1",
        "batch": "bcg-new3-expand6-20261130",
        "reason": "first queue attempts for these Cases failed before Actor spawn during Guest Chrome preflight",
        "max_parallel": 2,
        "started_at_utc": now(),
        "updated_at_utc": now(),
        "state": "running",
        "cases": {case: {"state": "queued", "run_id": None} for case in CASES},
    }
    status_path = control / "visual-retry-status.json"
    retry_dir = control / "visual-retries"
    retry_dir.mkdir(parents=True, exist_ok=True)
    log_path = control / "visual-retries.log"
    log = log_path.open("a", buffering=1, encoding="utf-8")
    pending = list(CASES)
    running: dict[str, tuple[subprocess.Popen, object, str]] = {}
    awaiting: tuple[str, Path] | None = None

    while pending or running:
        while pending and len(running) < 2 and awaiting is None:
            root_free = shutil.disk_usage("/").free
            if root_free < 8 * 1024**3:
                state.update({"state": "paused_root_guard", "root_free_bytes": root_free})
                state["updated_at_utc"] = now()
                atomic(status_path, state)
                log.write(json.dumps({"event": "root_guard_paused_launch", "case_id": pending[0], "root_free_bytes": root_free}) + "\n")
                break
            case = pending.pop(0)
            run_id = time.strftime("coop-%Y%m%dT%H%M%SZ", time.gmtime()) + f"-retry-{case.lower()}"
            out_path = retry_dir / f"{run_id}.stdout.log"
            out = out_path.open("ab", buffering=0)
            env = dict(os.environ)
            env.update({
                "CODEDESK_BCG_BATCH_ROOT": str(root),
                "CODEDESK_BCG_AUTHORITY_ROOT": str(authority),
                "CODEDESK_BCG_CONTROL_ROOT": str(control),
                "CODEDESK_BCG_PRIVATE_RUNTIME_ROOT": "/home/mjh/.local/state/codesk-bcg-runtime-expand6-20261130",
                "CODEDESK_BCG_PRIVATE_TEMP_ROOT": "/dev/shm/codesk-bcg-expand6-temp-20261130",
                "PYTHONDONTWRITEBYTECODE": "1",
            })
            command = [runner_python, str(episode_script), case, run_id,
                       "--batch-root", str(root), "--authority-root", str(authority),
                       "--control-root", str(control)]
            proc = subprocess.Popen(command, cwd=str(control), env=env,
                                    stdin=subprocess.DEVNULL, stdout=out,
                                    stderr=subprocess.STDOUT, start_new_session=True)
            running[case] = (proc, out, run_id)
            ready = root / "trajectories" / case / run_id / "backend-capture" / "visual-preflight-ready.json"
            awaiting = (case, ready)
            state["cases"][case].update({"state": "running", "stage": "waiting_for_visual_preflight",
                                         "run_id": run_id, "pid": proc.pid,
                                         "started_at_utc": now(), "stdout_log": str(out_path)})
            log.write(json.dumps({"event": "retry_launched_waiting_visual_preflight", "case_id": case,
                                  "run_id": run_id, "pid": proc.pid, "at_utc": now()}) + "\n")

        if awaiting is not None:
            case, ready_path = awaiting
            item = running.get(case)
            proc = item[0] if item else None
            ready = False
            if ready_path.is_file():
                try:
                    ready = json.loads(ready_path.read_text(encoding="utf-8")).get("ready") is True
                except Exception:
                    ready = False
            if ready:
                state["cases"][case]["stage"] = "visual_preflight_passed"
                log.write(json.dumps({"event": "retry_visual_preflight_passed", "case_id": case,
                                      "run_id": state["cases"][case]["run_id"], "at_utc": now()}) + "\n")
                awaiting = None
            elif proc is None or proc.poll() is not None:
                log.write(json.dumps({"event": "retry_exited_before_visual_preflight", "case_id": case,
                                      "run_id": state["cases"][case]["run_id"], "at_utc": now()}) + "\n")
                awaiting = None

        for case, (proc, out, run_id) in list(running.items()):
            code = proc.poll()
            if code is not None:
                out.close()
                running.pop(case)
                item = state["cases"][case]
                item.update({"state": "completed" if code == 0 else "failed",
                             "exit_code": code, "ended_at_utc": now()})
                log.write(json.dumps({"event": "retry_finished", "case_id": case,
                                      "run_id": run_id, "exit_code": code, "at_utc": now()}) + "\n")
                if awaiting is not None and awaiting[0] == case:
                    awaiting = None

        state["updated_at_utc"] = now()
        state["root_free_bytes"] = shutil.disk_usage("/").free
        state["raid_free_bytes"] = shutil.disk_usage("/mnt/raid1").free
        state["state"] = "running" if pending or running else (
            "completed" if all(x["state"] == "completed" for x in state["cases"].values())
            else "completed_with_failures"
        )
        atomic(status_path, state)
        time.sleep(5)

    log.close()
    return 0 if state["state"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
