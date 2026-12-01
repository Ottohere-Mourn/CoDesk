#!/usr/bin/env bash
set -euo pipefail
case_id="$1"
run_id="$2"
batch=/mnt/raid1/mjh/codesk-runs/bcg-new3-pilot-20261130
control="$batch/control"
authority=/tmp/bcg-new3-authority-20261130
runner=/home/mjh/.cache/codesk-food-recall-setup-20261124/osworld-venv/bin/python
active=$(docker ps -q | wc -l)
root_free=$(df -BG --output=avail / | tail -1 | tr -dc '0-9')
raid_free=$(df -BG --output=avail /mnt/raid1 | tail -1 | tr -dc '0-9')
if (( active >= 3 )); then echo "guest concurrency cap reached: $active" >&2; exit 20; fi
if (( root_free < 8 )); then echo "root guard: ${root_free}GiB free" >&2; exit 21; fi
if (( raid_free < 100 )); then echo "RAID guard: ${raid_free}GiB free" >&2; exit 22; fi
log="$control/${run_id}.stdout.log"
env CODEDESK_BCG_BATCH_ROOT="$batch" \
    CODEDESK_BCG_AUTHORITY_ROOT="$authority" \
    CODEDESK_BCG_CONTROL_ROOT="$control" \
    CODEDESK_BCG_PRIVATE_RUNTIME_ROOT=/home/mjh/.local/state/codesk-bcg-runtime-new3-20261130 \
    CODEDESK_BCG_PRIVATE_TEMP_ROOT=/dev/shm/codesk-bcg-new3-temp-20261130 \
    PYTHONDONTWRITEBYTECODE=1 \
    nohup "$runner" "$control/run_coop_episode.py" "$case_id" "$run_id" \
      --batch-root "$batch" --authority-root "$authority" --control-root "$control" \
      >"$log" 2>&1 </dev/null &
pid=$!
printf '{"case_id":"%s","run_id":"%s","pid":%s,"active_guests_before":%s,"root_free_gib":%s,"raid_free_gib":%s,"log":"%s"}\n' \
  "$case_id" "$run_id" "$pid" "$active" "$root_free" "$raid_free" "$log"
