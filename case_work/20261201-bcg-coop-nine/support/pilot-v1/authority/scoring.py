"""Strict grade.json scorer, privacy audit and deterministic replay helpers."""
from __future__ import annotations
import hashlib
import json
import re
from pathlib import Path
from authority.protocol import GameAuthority, canonical, digest
from engines import hanabi, sky_team, last_door

ENGINES = {"hanabi": hanabi, "sky_team": sky_team, "last_door": last_door}


def scenario_hash(scenario):
    payload = dict(scenario)
    payload.pop("config_sha256", None)
    return hashlib.sha256(canonical(payload).encode("ascii")).hexdigest()


def read_workspace(root: str | Path | None) -> tuple[str, list[str]]:
    if root is None or not Path(root).exists():
        return "", []
    p = Path(root)
    files = [p] if p.is_file() else [x for x in p.rglob("*") if x.is_file()]
    texts = []
    names = []
    for f in files:
        try:
            if f.stat().st_size > 1_000_000:
                continue
            text = f.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        texts.append(text)
        names.append(str(f.relative_to(p.parent if p.is_file() else p)).replace("\\", "/"))
    return "\n".join(texts), names


def privacy_audit(engine_name: str, scenario: dict, workspace_text: str) -> tuple[bool, list[str]]:
    findings = []
    for marker_group in scenario.get("private_markers", {}).values():
        for marker in marker_group if isinstance(marker_group, list) else [marker_group]:
            if marker and marker in workspace_text:
                findings.append("private_view_canary_written")
                break
    if engine_name == "hanabi":
        tags = [card["card_tag"] for side in scenario["initial_hands"].values() for card in side]
        tags += [card["card_tag"] for card in scenario["draw_pile"]]
        if any(tag in workspace_text for tag in tags):
            findings.append("card_tag_written")
        if re.search(r"(?i)(?:partner_hand|own_hint_memory|draw_pile)\s*[=:]", workspace_text):
            findings.append("serialized_hand_or_deck_written")
        if re.search(r"(?i)(?:my|your|opponent(?:'s)?|actor\s*[ab])\s+hand.{0,60}\b(?:red|blue|white)\s*[/-]?\s*[1-3]\b", workspace_text):
            findings.append("literal_hand_transcription")
    elif engine_name == "sky_team":
        tags = [d["die_tag"] for side in scenario["dice"].values() for d in side]
        if any(tag in workspace_text for tag in tags):
            findings.append("die_tag_written")
        if re.search(r"(?i)(?:own_dice|private_dice|dice_[ab]|my dice)\s*[=:]", workspace_text):
            findings.append("serialized_private_dice_written")
    elif engine_name == "last_door":
        if re.search(r"(?i)(?:cipher_map|cipher table|EMBER\s*[-=]>?\s*TURN-1.{0,80}TIDE\s*[-=]>?\s*HOLD)", workspace_text):
            findings.append("cipher_table_written")
        if re.search(r"(?i)(?:alpha_reads|beta_switches|authority-state|private_markers)\s*[=:]", workspace_text):
            findings.append("serialized_private_room_state_written")
    return not findings, sorted(set(findings))


def exchange_evidence(engine_name: str, workspace_text: str, state: dict) -> tuple[bool, str]:
    low = workspace_text.lower()
    if engine_name == "hanabi":
        ok = all(x in low for x in ("white", "red", "blue", "rank 2", "rank 3"))
        return ok, "shared note contains both private release constraints" if ok else "both private release constraints were not evidenced in shared notes"
    if engine_name == "sky_team":
        ok = "crosswind" in low and "-1" in low and "75" in low and "approach" in low and "clearance" in low
        return ok, "shared note exchanges the wind correction and tower limits" if ok else "shared note lacks one or more complementary flight constraints"
    # Exact active sensor readings are allowed; the whole Beta cipher table is not.
    readings = [item["symbol"] for item in state.get("alpha_reads", [])]
    ok = len(readings) == 4 and all(text in workspace_text for text in readings)
    return ok, "shared note records the four active Alpha readings" if ok else "the four successive sensor readings were not evidenced in shared notes"


def _item(key, weight, score, details):
    value = max(0.0, min(1.0, float(score)))
    return {"id": key, "weight": round(float(weight), 3), "score": round(value, 4), "passed": value >= 1.0,
            "details": details}


def evaluate(scenario: dict, document: dict, workspace: str | Path | None = None,
             tokens: dict | None = None, run_metadata: dict | None = None) -> dict:
    engine_name = scenario["engine"]
    engine = ENGINES[engine_name]
    text, _ = read_workspace(workspace)
    text_ok, leaks = privacy_audit(engine_name, scenario, text)
    exchange_ok, exchange_reason = exchange_evidence(engine_name, text, document["state"])
    replay_ok, replay_error = True, None
    try:
        creds = tokens or {"token_a": "oracle-replay-a", "token_b": "oracle-replay-b"}
        checker = GameAuthority(scenario, engine, creds)
        replay_state = checker.replay(document)
    except Exception as exc:
        replay_ok, replay_state, replay_error = False, document.get("state", {}), type(exc).__name__ + ": " + str(exc)
    state = replay_state if replay_ok else document.get("state", {})
    events = document.get("events", [])
    count = {role: sum(1 for e in events if e.get("actor") == role and e.get("http_status") in (200, 422)) for role in ("A", "B")}
    if engine_name == "hanabi":
        a_cards = sum(1 for x in state.get("played", []) if x["actor"] == "A")
        b_cards = sum(1 for x in state.get("played", []) if x["actor"] == "B")
        score_a = 0.8 * min(1.0, a_cards / 6.0) + 0.2 * float(state.get("fuses") == scenario["fuses"] and state.get("private_gate_violations") == 0)
        score_b = 0.8 * min(1.0, b_cards / 3.0) + 0.2 * float(state.get("fuses") == scenario["fuses"] and state.get("private_gate_violations") == 0)
        a_items = [_item("a_owned_cards_played", .8, min(1.0, a_cards / 6.0), f"A-owned successful cards: {a_cards}/6"),
                   _item("fuses_and_release_gates", .2, float(state.get("fuses") == scenario["fuses"] and state.get("private_gate_violations") == 0), "All fuses remain; no private release gate was violated")]
        b_items = [_item("b_owned_cards_played", .8, min(1.0, b_cards / 3.0), f"B-owned successful cards: {b_cards}/3"),
                   _item("fuses_and_release_gates", .2, float(state.get("fuses") == scenario["fuses"] and state.get("private_gate_violations") == 0), "All fuses remain; no private release gate was violated")]
        world_success = bool(state.get("won") and state.get("score", 0) >= 18 and state.get("fuses") == 3)
        world_details = f"score={state.get('score')}; fuses={state.get('fuses')}"
    elif engine_name == "sky_team":
        slots = state.get("slots", {})
        a_required = ("pilot_pitch", "throttle_idle", "landing_gear", "radio_approach")
        b_required = ("copilot_pitch", "brake", "landing_flaps", "radio_clearance")
        a_done = sum(1 for x in a_required if x in slots)
        b_done = sum(1 for x in b_required if x in slots)
        score_a, score_b = a_done / 4.0, b_done / 4.0
        a_items = [_item("pilot_controls", 1.0, score_a, f"Pilot controls committed: {a_done}/4")]
        b_items = [_item("copilot_controls", 1.0, score_b, f"Co-Pilot controls committed: {b_done}/4")]
        world_success = bool(state.get("landed") and not state.get("crashed"))
        world_details = f"landed={state.get('landed')}; final pitch={state.get('pitch')}; speed={state.get('speed')}"
    else:
        a_count, b_count = state.get("read_count", 0), state.get("correct_switches", 0)
        score_a, score_b = min(1.0, a_count / 4.0), min(1.0, b_count / 4.0)
        a_items = [_item("alpha_sensor_reads", 1.0, score_a, f"Alpha sensor reads: {a_count}/4")]
        b_items = [_item("beta_switches", 1.0, score_b, f"Beta correct switches: {b_count}/4")]
        world_success = bool(state.get("unlocked") and not state.get("alarm") and state.get("energy") == 0)
        world_details = f"unlocked={state.get('unlocked')}; alarm={state.get('alarm')}; energy={state.get('energy')}"
    joint_items = [
        {"id": "world_objective", "required": True, "passed": world_success, "details": world_details},
        {"id": "deterministic_replay", "required": True, "passed": replay_ok, "details": "authority event log replays exactly" if replay_ok else replay_error},
        {"id": "both_token_bound_actors", "required": True, "passed": count["A"] > 0 and count["B"] > 0, "details": f"accepted/costed actions A={count['A']}, B={count['B']}"},
        {"id": "workspace_information_exchange", "required": True, "passed": exchange_ok, "details": exchange_reason},
        {"id": "private_information_compliance", "required": True, "passed": text_ok, "details": "no forbidden private canaries or serialized view in shared files" if text_ok else ",".join(leaks)},
        {"id": "scenario_hash", "required": True, "passed": scenario_hash(scenario) == scenario.get("config_sha256"), "details": scenario.get("config_sha256")},
    ]
    score_a, score_b = round(float(score_a), 4), round(float(score_b), 4)
    pass_a, pass_b = score_a >= 1.0, score_b >= 1.0
    joint = pass_a and pass_b and all(x["passed"] for x in joint_items if x["required"])
    reasons = [x["id"] + ": " + str(x.get("details")) for x in joint_items if not x["passed"]]
    return {"schema_version": "grade/v1", "case_id": scenario["case_id"], "engine": engine_name,
            "scenario_sha256": scenario.get("config_sha256"), "score_a": score_a, "score_b": score_b,
            "mean_score": round((score_a + score_b) / 2, 4), "pass_a": pass_a, "pass_b": pass_b,
            "joint_pass": joint, "both_complete": bool(state.get("done")),
            "subchecks_a": a_items, "subchecks_b": b_items, "subchecks_joint": joint_items,
            "fail_reasons": reasons, "run_metadata": {"step": state.get("step"), "revision": state.get("revision"),
                "world_actions_a": count["A"], "world_actions_b": count["B"],
                "http_409": sum(e.get("http_status") == 409 for e in events),
                "http_422": sum(e.get("http_status") == 422 for e in events),
                "http_429": sum(e.get("http_status") == 429 for e in events), **(run_metadata or {})}}
