"""Discrete cooperative cockpit inspired by the Sky Team upstream project."""
from __future__ import annotations
import copy
from authority.protocol import RuleError

PILOT_SLOTS = {"pilot_pitch", "throttle_idle", "landing_gear", "radio_approach"}
COPILOT_SLOTS = {"copilot_pitch", "brake", "landing_flaps", "radio_clearance"}


def initial_state(scenario):
    return {"revision": 0, "step": 0, "done": False, "landed": False, "crashed": False,
            "dice": copy.deepcopy(scenario["dice"]), "used": {"A": [], "B": []}, "slots": {},
            "speed": int(scenario["starting_speed"]), "pitch": None, "radio_log": [],
            "slot_attempts": {"A": 0, "B": 0}}


def transition(state, actor, action, scenario):
    if set(action) != {"type", "slot", "die_index"} or action.get("type") != "place_die":
        raise RuleError("invalid_cockpit_action", "Use place_die with slot and die_index")
    slot, idx = action["slot"], action["die_index"]
    allowed = PILOT_SLOTS if actor == "A" else COPILOT_SLOTS
    if slot not in allowed:
        raise RuleError("role_slot_violation", "This cockpit control belongs to the other role")
    if type(idx) is not int or idx not in range(len(state["dice"][actor])):
        raise RuleError("invalid_die_index", "Unknown private die index")
    if idx in state["used"][actor]:
        raise RuleError("die_already_spent", "A die can be placed only once")
    if slot in state["slots"]:
        raise RuleError("slot_already_filled", "This control has already been set")
    if slot == "landing_gear" and scenario.get("flaps_before_gear") and "landing_flaps" not in state["slots"]:
        raise RuleError("hydraulic_lock", "Flaps must reach the required position before gear deployment")
    die = int(state["dice"][actor][idx]["value"])
    # The radio sequence is ordered, not just a final checkbox.
    if slot == "radio_approach":
        if state["radio_log"]:
            raise RuleError("radio_order", "Approach call must be first")
        state["radio_log"].append("approach")
    elif slot == "radio_clearance":
        if state["radio_log"] != ["approach"]:
            raise RuleError("radio_order", "Tower clearance follows the approach call")
        state["radio_log"].append("clearance")
    state["used"][actor].append(idx)
    state["slot_attempts"][actor] += 1
    value = die
    if slot == "throttle_idle":
        value = 0
    elif slot in ("landing_gear", "landing_flaps", "radio_approach", "radio_clearance"):
        value = True
    state["slots"][slot] = {"actor": actor, "die_index": idx, "value": value,
                            "die_tag": state["dice"][actor][idx]["die_tag"]}
    if "pilot_pitch" in state["slots"] and "copilot_pitch" in state["slots"]:
        state["pitch"] = state["slots"]["pilot_pitch"]["value"] - state["slots"]["copilot_pitch"]["value"]
    if "brake" in state["slots"]:
        state["speed"] = int(scenario["starting_speed"] - scenario["brake_units_per_pip"] * state["slots"]["brake"]["value"])
    if set(state["slots"]) == PILOT_SLOTS | COPILOT_SLOTS:
        rules = scenario["private_rules"]
        speed_ok = scenario["speed_min"] <= state["speed"] <= rules["approach_speed_max"]
        state["landed"] = (not state["crashed"] and state["pitch"] == -rules["crosswind_offset"] and speed_ok
                            and state["radio_log"] == rules["radio_order"])
        state["crashed"] = not state["landed"]
        state["done"] = True
    return state


def on_rejection(state, actor, action, scenario, error):
    if error.code in {"radio_order", "role_slot_violation", "hydraulic_lock"}:
        state["crashed"] = True
        state["done"] = True
    if state["step"] + 1 >= scenario["step_budget"]:
        state["done"] = True
        if not state["landed"]:
            state["crashed"] = True
    return state


def project_view(state, actor, scenario):
    other = "B" if actor == "A" else "A"
    public_slots = {name: {"actor": data["actor"], "value": data["value"]} for name, data in state["slots"].items()}
    return {"case_id": scenario["case_id"], "actor": actor, "revision": state["revision"], "step": state["step"],
            "step_budget": scenario["step_budget"], "done": state["done"], "landed": state["landed"],
            "crashed": state["crashed"], "public_cockpit": {"slots": public_slots,
                "speed": state["speed"], "pitch": state["pitch"], "radio_log": list(state["radio_log"])},
            "own_dice": [{"index": i, "value": d["value"], "die_tag": d["die_tag"], "used": i in state["used"][actor]}
                         for i, d in enumerate(state["dice"][actor])],
            "other_dice_hidden": True, "other_role": other}
