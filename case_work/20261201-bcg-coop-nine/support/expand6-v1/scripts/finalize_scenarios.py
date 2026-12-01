#!/usr/bin/env python3
"""Canonicalize case hashes and synchronize scenario-backed case.json values."""
from __future__ import annotations
import hashlib, json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
CASE_IDS=("BCG-COOP4","BCG-COOP5","BCG-COOP6","BCG-COOP7","BCG-COOP8","BCG-COOP9")
def canonical(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False)
for case_id in CASE_IDS:
    d=ROOT/"cases"/case_id
    scenario=json.loads((d/"scenario.json").read_text(encoding="utf-8"))
    scenario.pop("config_sha256",None)
    sha=hashlib.sha256(canonical(scenario).encode("ascii")).hexdigest()
    scenario["config_sha256"]=sha
    (d/"scenario.json").write_text(json.dumps(scenario,ensure_ascii=False,indent=2)+"\n",encoding="utf-8",newline="\n")
    case=json.loads((d/"case.json").read_text(encoding="utf-8"))
    case["scenario_sha256"]=sha
    case["port"]=scenario["port"]
    case["step_budget"]=scenario["step_budget"]
    case["engine_id"]=scenario["engine"]
    case["url"]=scenario["url"]
    case["host_authority"]={"engine":scenario["engine"],"scenario_mount_in_guest":False,
                            "oracle_mount_in_guest":False,"state_file_mount_in_guest":False,
                            "credentials_mount_in_guest":False,
                            "authority_outputs":["authority-state.json","cooldown-audit.jsonl","service.log"]}
    case["host_snapshots"]=[]
    case["guest_workspace"]="/home/user/workspace"
    case["guest_recovery_allowlist"]=[case["guest_recovery_allowlist"][0]]
    case["runner_profile"]={"mode":"shared","max_cua_calls":None,"outer_timeout_s":7800,
                            "actor_timeout_s":7800,"runner_timeout_s":7800,
                            "countdown_injected":False,"xvfb_auth":True,"yolo":False,
                            "gui_enabled":True,"guest_cli_read_write":True}
    case["outputs"]=["authority-state.json","cooldown-audit.jsonl","service.log","grade.json",
                     "report.json","shared_timeline.json","actions.jsonl","codex_events.jsonl",
                     "permission-audit-verified.json"]
    (d/"case.json").write_text(json.dumps(case,ensure_ascii=False,indent=2)+"\n",encoding="utf-8",newline="\n")
    print(case_id,sha)
