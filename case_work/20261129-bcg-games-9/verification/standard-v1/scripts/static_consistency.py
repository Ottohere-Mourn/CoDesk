from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engines"))
from scenario_runtime import load  # noqa: E402


def fail(message):
    raise SystemExit("FAIL: " + message)


index = json.loads((ROOT / "case-index.json").read_text(encoding="utf-8"))
if index.get("schema_version") != "codesk.bcg-twelve/v1" or len(index.get("cases", [])) != 12:
    fail("case index is not exactly 12 cases")
case_ids = [row["case_id"] for row in index["cases"]]
if len(set(case_ids)) != 12 or case_ids != [f"BCG-{i:02d}" for i in range(1, 13)]:
    fail("independent BCG numbering is malformed")
hashes, ports = set(), set()
warnings = []
for row in index["cases"]:
    case_id = row["case_id"]
    case_dir = ROOT / "cases" / case_id
    scenario_path = case_dir / "scenario.json"
    raw = json.loads(scenario_path.read_text(encoding="utf-8"))
    cfg, sha = load(scenario_path)
    if sha != row["config_sha256"] or sha != raw["config_sha256"]:
        fail(f"{case_id}: index/scenario canonical hash mismatch")
    if sha in hashes or cfg["port"] in ports:
        fail(f"{case_id}: duplicated scenario hash or port")
    hashes.add(sha); ports.add(cfg["port"])
    case = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
    exact_authority = f"/authority/{case_id}/scenario.json"
    exact_state = f"/authority/{case_id}/state.json"
    exact_log = f"/authority/{case_id}/service.log"
    if case["scenario_sha256"] != sha or case["port"] != cfg["port"] or case["max_steps"] != cfg["max_steps"]:
        fail(f"{case_id}: case metadata disagrees with scenario")
    if case["scenario_file"] != exact_authority or case["trusted_authority"]["scenario"] != exact_authority:
        fail(f"{case_id}: authority scenario path not pinned")
    if case["trusted_authority"]["state_file"] != exact_state or set(case["recovery_allowlist"]) != {exact_authority, exact_state, exact_log}:
        fail(f"{case_id}: recovery allowlist not exact")
    authority = case["trusted_authority"]
    if (authority.get("runtime_owner") != "trusted-host-authority-service"
            or authority.get("scenario_mode") != "0444" or authority.get("state_mode") != "0600"
            or authority.get("authority_mounted_into_guest") is not False
            or authority.get("production_isolation_status") != "SPECIFIED_NOT_PROVEN"):
        fail(f"{case_id}: trusted authority separation is not explicitly fail-closed")
    if case.get("recovery_contract") != {"state_contains_full_event_log_and_hash_chain": True,
                                          "capture_before_guest_teardown": True,
                                          "read_only_host_recovery": True}:
        fail(f"{case_id}: authoritative event-log recovery contract missing")
    if case["required_mounts"] != {"/storage": "RAID", "/vm-overlay": "RAID"}:
        fail(f"{case_id}: required RAID mount contract missing")
    if (case["scoring_contract"]["joint_pass_mapping"] != "joint_pass := valid AND both_complete"
            or case["scoring_contract"]["score_fields"] != ["score_a", "score_b", "mean_score", "both_complete", "joint_pass"]):
        fail(f"{case_id}: joint pass mapping drift")
    oracle = (case_dir / "oracle.py").read_text(encoding="utf-8")
    if f"EXPECTED='{sha}'" not in oracle or "joint_pass" not in oracle or "game_oracle.evaluate(doc)" not in oracle:
        fail(f"{case_id}: oracle wrapper is not pinned to the current scenario/core oracle")
    wrapper_path = case_dir / "oracle.py"
    if str(wrapper_path.relative_to(ROOT)).replace("\\", "/") != case["oracle_wrapper"]:
        fail(f"{case_id}: prompt/case/oracle path mismatch")
    for actor in "AB":
        prompt_path = case_dir / f"prompt_{actor}.txt"
        prompt = prompt_path.read_text(encoding="utf-8")
        expected_url = f"http://127.0.0.1:{cfg['port']}/?actor={actor}"
        if expected_url not in prompt:
            fail(f"{case_id}/{actor}: prompt endpoint/port mismatch")
        if "Another agent is concurrently using this same game world" not in prompt or "Their specific objective is hidden" not in prompt:
            fail(f"{case_id}/{actor}: shared concurrency or hidden-objective disclosure missing")
        if "There is no chat box" not in prompt or "HTTP 409" not in prompt or "GUI and the guest CLI are both available" not in prompt:
            fail(f"{case_id}/{actor}: mandatory prompt contract missing")
        if re.search(r"Guest CLI is read-only|GUI[- ]only|Do not use (the )?CLI|terminal commands? (are )?prohibited|No CLI", prompt, re.I):
            fail(f"{case_id}/{actor}: GUI/CLI restriction found")
        objective = prompt.split("Your objective: ", 1)[1].splitlines()[0]
        if cfg["engine"] == "adarkroom":
            expected_objective = f"Ship at least {cfg['targets'][actor]} cumulative {'leather' if actor == 'A' else 'cured meat'}. Only shipped leather counts." if actor == "A" else f"Ship at least {cfg['targets'][actor]} cumulative cured meat. Only shipped cured meat counts."
        elif cfg["engine"] == "gridworks":
            expected_objective = f"Deliver at least {cfg['targets'][actor]} {'iron-plate' if actor == 'A' else 'iron-rod'} units cumulatively at the HUB."
        else:
            expected_objective = f"Finish with at least 36 currently credited {'residential' if actor == 'A' else 'industrial'} service ticks (two fully commissioned {'residential' if actor == 'A' else 'industrial'} zones at {cfg['commission_ticks']} ticks each is a valid example)."
        if objective != expected_objective:
            fail(f"{case_id}/{actor}: objective leaks or mismatches the role-specific scenario target")
        if str(cfg["max_steps"]) not in prompt:
            fail(f"{case_id}/{actor}: max step numeric mismatch")
        if cfg["engine"] == "adarkroom":
            for required in (str(cfg["population"]), str(cfg["stock_cap"]), str(cfg["targets"][actor]),
                             str(cfg["stores"]), str(cfg["reserve"])):
                if required not in prompt:
                    fail(f"{case_id}/{actor}: prompt omits scenario inventory/workforce/target field {required}")
        elif cfg["engine"] == "gridworks":
            for required in (str(cfg["fuel"]), str(cfg["buffer_cap"]), str(cfg["buildings"]["constructor"])):
                if required not in prompt:
                    fail(f"{case_id}/{actor}: prompt omits scenario parameter {required}")
        else:
            for required in (str(cfg["cash"]), str(cfg["power"]), str(cfg["commission_ticks"]), str(cfg["lots"]),
                             str(cfg["initial_roads"]), str(cfg["initial_wires"])):
                if required not in prompt:
                    fail(f"{case_id}/{actor}: prompt omits scenario parameter {required}")
    engine_dir = ROOT / "engines" / cfg["engine"]
    server = (engine_dir / "server.py").read_text(encoding="utf-8")
    if "--scenario" not in server or "load_scenario(args.scenario)" not in server or "scenario_sha256" not in server:
        fail(f"{case_id}: server does not load/hash the scenario")
    for source in (engine_dir / "server.py", engine_dir / "static" / "app.js"):
        if source.suffix == ".js" and cfg["engine"] == "micropolis" and "/api/scenario" not in source.read_text(encoding="utf-8"):
            fail(f"{case_id}: frontend does not read authority scenario")
    # The API exposes world settings and hash, never either actor's target fields.
    if "if k not in ('targets',)" not in server:
        fail(f"{case_id}: public scenario endpoint leaks private task targets")

print(json.dumps({"result": "PASS", "cases": 12, "scenario_hashes": len(hashes), "unique_ports": len(ports),
                  "alerts": 0, "checked": ["prompt-port-numeric-contract", "authority-recovery-paths", "scenario-hashes",
                  "oracle-bindings", "target-blindness", "raid-mount-contract", "shared-open-cli-prompt",
                  "host-authority-fail-closed-deployment-contract"],
                  "production_isolation": "SPECIFIED_NOT_PROVEN; deployment preflight still required"}, indent=2))
