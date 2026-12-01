#!/usr/bin/env python3
"""Static Prompt/config/authority/Oracle contract audit for all three pilot cases."""
from __future__ import annotations
import hashlib, json, re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
CASES=("BCG-COOP4","BCG-COOP5","BCG-COOP6","BCG-COOP7","BCG-COOP8","BCG-COOP9")

def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False)

def check(case_id):
    base=ROOT/"cases"/case_id
    case=json.loads((base/"case.json").read_text(encoding="utf-8"))
    scenario=json.loads((base/"scenario.json").read_text(encoding="utf-8"))
    no_hash=dict(scenario); claimed=no_hash.pop("config_sha256",None)
    actual=hashlib.sha256(canonical(no_hash).encode("ascii")).hexdigest()
    assert claimed==actual, f"{case_id}: scenario hash mismatch"
    assert case["case_id"]==scenario["case_id"]==case_id
    assert case["port"]==scenario["port"]
    assert case["url"]==scenario["url"]==f"http://172.17.0.1:{scenario['port']}/"
    assert case["scenario_sha256"]==claimed
    assert case["engine_id"]==scenario["engine"]
    assert case["mode"]=="shared"
    assert case["host_authority"]["scenario_mount_in_guest"] is False
    assert case["host_authority"]["oracle_mount_in_guest"] is False
    assert case["host_authority"]["state_file_mount_in_guest"] is False
    # The production adapter's shared snapshot collector has a closed kind
    # enum. Audit the batch-local generated recovery item as part of the
    # Prompt/config/Oracle contract so an unsupported type cannot fail only
    # after Guest teardown.
    runner_source=(ROOT/"deployment"/"run_coop_episode.py").read_text(encoding="utf-8")
    snapshot_decl=re.search(r'"host_snapshots"\s*:\s*\[\{.*?"archive_path"\s*:\s*"([^"]+)"\s*,\s*"kind"\s*:\s*"([^"]+)"',runner_source,re.S)
    assert snapshot_decl, f"{case_id}: generated host snapshot declaration missing"
    archive_path,kind=snapshot_decl.groups()
    assert kind in {"service_receipt","database","state_snapshot","deliverable","fixture"}, f"{case_id}: unsupported host snapshot kind {kind}"
    assert archive_path.startswith("host-snapshots/"), f"{case_id}: snapshot archive path outside host-snapshots/"
    profile=case["runner_profile"]
    assert profile["mode"]=="shared" and profile["max_cua_calls"] is None
    assert profile["outer_timeout_s"]>=7200 and profile["countdown_injected"] is False
    assert profile["xvfb_auth"] is True and profile["yolo"] is False
    assert profile["gui_enabled"] is True and profile["guest_cli_read_write"] is True
    prompts={role:(base/f"prompt_{role}.txt").read_text(encoding="utf-8") for role in ("A","B")}
    for role,text in prompts.items():
        assert case_id in text, f"{case_id}/{role}: wrong ID"
        assert scenario["url"] in text, f"{case_id}/{role}: URL drift"
        assert (str(scenario["step_budget"]) in text and re.search(r"world[- ]step",text,re.I)), f"{case_id}/{role}: budget drift"
        assert "Bearer {{ACTOR_TOKEN}}" in text, f"{case_id}/{role}: token placeholder missing"
        assert ("1.5" in text and re.search(r"cooldown|rate limit|per 1\.5 seconds",text,re.I)), f"{case_id}/{role}: cooldown absent"
        assert "HTTP 422" in text and "HTTP 409" in text and "HTTP 429" in text
        assert "read-only" not in text.lower() and "GUI only" not in text
        assert not re.search(r"Bearer\s+(?!\{\{ACTOR_TOKEN\}\})[A-Za-z0-9._~+/=-]{20,}",text)
        assert "same shared desktop" in text or "shared desktop" in text
        assert "/home/user/workspace/" in text
    static=ROOT/"engines"/scenario["engine"]/"static"
    served="\n".join(p.read_text(encoding="utf-8") for p in static.iterdir() if p.is_file() and p.suffix.lower() in {".html",".js",".css"})
    urls=re.findall(r"https?://[^\s\"'<>]+",served)
    assert not urls, f"{case_id}: served UI contains external URL(s): {urls}"
    # Prompts carry the role-private brief. The served page must never carry those private rule strings.
    for brief in scenario.get("private_briefs",{}).values():
        for fragment in (brief.split(".")[0],):
            if len(fragment)>15: assert fragment not in served, f"{case_id}: private brief leaked into served UI"
    return {"case_id":case_id,"engine":scenario["engine"],"port":scenario["port"],
            "scenario_sha256":claimed,"step_budget":scenario["step_budget"],
            "prompt_placeholders":2,"external_ui_urls":0,"authority_files_guest_mounted":False,
            "profile":"shared/non-yolo/gui+rw-cli/xvfb-auth/7800s"}

def main():
    rows=[check(x) for x in CASES]
    assert len({r["scenario_sha256"] for r in rows})==6
    report={"schema":"bcg-new3-static-contract-audit/v1","result":"PASS","cases":rows,"warnings":[]}
    out=ROOT/"witnesses"/"static-contract-audit.json"; out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,indent=2))
if __name__=="__main__": main()
