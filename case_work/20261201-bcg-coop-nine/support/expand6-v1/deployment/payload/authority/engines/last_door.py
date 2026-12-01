"""Role-configurable two-room deterministic interlock engine."""
from __future__ import annotations
import copy
from authority.protocol import RuleError


def _sensor_actor(scenario):
    return scenario.get("sensor_actor", "A")


def _switch_actor(scenario):
    return scenario.get("switch_actor", "B")


def initial_state(scenario):
    n = len(scenario["sensor_sequence"])
    return {"revision": 0, "step": 0, "done": False, "unlocked": False, "alarm": False,
            "stage": 0, "energy": int(scenario["energy_budget"]), "sensor_ready": False,
            "read_count": 0, "correct_switches": 0, "wrong_switches": 0,
            "power_total": 0, "power_peak": 0, "energy_overload_count": 0,
            "gate_status": ["sealed"] * n, "alpha_reads": [], "beta_switches": [],
            "triggered_decoys": [], "used_relays": []}


def transition(state, actor, action, scenario):
    sensor_actor, switch_actor = _sensor_actor(scenario), _switch_actor(scenario)
    if actor == sensor_actor:
        if action != {"type": "read_sensor"}:
            raise RuleError("sensor_action_only", "The sensor-room role may only read its current sensor")
        if state["done"] or state["sensor_ready"] or state["stage"] >= len(scenario["sensor_sequence"]):
            raise RuleError("sensor_unavailable", "No unread sensor is available")
        state["sensor_ready"] = True
        state["read_count"] += 1
        symbol = scenario["sensor_sequence"][state["stage"]]
        state["alpha_reads"].append({"stage": state["stage"], "actor": sensor_actor, "symbol": symbol})
        return state
    if actor != switch_actor or action.get("type") != "set_switch":
        raise RuleError("switch_action_only", "The switch-room role must set the active interlock")
    allowed_keys = {"type", "code"}
    if scenario.get("relay_options"):
        allowed_keys.add("relay_id")
    if set(action) != allowed_keys or type(action.get("code")) is not str:
        raise RuleError("switch_envelope", "Switch action fields do not match this scenario")
    if state["done"] or not state["sensor_ready"] or state["stage"] >= len(scenario["sensor_sequence"]):
        raise RuleError("switch_not_ready", "Read the active sensor before setting the switch")
    relay = action.get("relay_id")
    if relay is not None:
        if relay not in scenario["relay_options"]:
            raise RuleError("unknown_relay", "Unknown relay identifier")
        if relay in scenario.get("decoy_relays", []):
            raise RuleError("decoy_relay", "A decoy relay was triggered; permanent safety lock engaged")
        if relay in state["used_relays"]:
            raise RuleError("relay_already_used", "Each safe relay can serve only one interlock")
    symbol = scenario["sensor_sequence"][state["stage"]]
    expected = scenario["cipher_map"][symbol]
    prefix = scenario.get("required_code_prefix", [])
    if state["stage"] < len(prefix) and action["code"] != prefix[state["stage"]]:
        raise RuleError("unlock_order", "The first interlock codes must follow the published order")
    if action["code"] != expected:
        raise RuleError("wrong_cipher_code", "The decoded interlock code is incorrect; alarm latch engaged")
    coefficient = int(scenario.get("power_coefficients", [1] * len(scenario["sensor_sequence"]))[state["stage"]])
    next_power = state["power_total"] + coefficient
    state["power_peak"] = max(state["power_peak"], coefficient)
    if next_power > int(scenario.get("power_limit", 10**9)):
        raise RuleError("power_overload", "The cumulative power redline was exceeded; safety lock engaged")
    state["power_total"] = next_power
    state["beta_switches"].append({"stage": state["stage"], "actor": switch_actor,
                                    "code": action["code"], "relay_id": relay})
    if relay is not None:
        state["used_relays"].append(relay)
    state["gate_status"][state["stage"]] = "open"
    state["correct_switches"] += 1
    state["energy"] -= 1
    state["stage"] += 1
    state["sensor_ready"] = False
    if state["stage"] == len(scenario["sensor_sequence"]):
        state["done"], state["unlocked"] = True, True
    return state


def on_rejection(state, actor, action, scenario, error):
    if error.code in {"wrong_cipher_code", "switch_not_ready", "decoy_relay", "unknown_relay", "relay_already_used", "unlock_order", "power_overload"}:
        state["wrong_switches"] += 1
        if error.code == "decoy_relay":
            state["triggered_decoys"].append(action.get("relay_id"))
        if error.code == "power_overload":
            state["energy_overload_count"] += 1
        state["alarm"] = True
        state["done"] = True
        state["energy"] = 0
    if state["step"] + 1 >= scenario["step_budget"]:
        state["done"] = True
    return state


def project_view(state, actor, scenario):
    sensor_actor, switch_actor = _sensor_actor(scenario), _switch_actor(scenario)
    public = {"stage": state["stage"], "step": state["step"], "revision": state["revision"],
              "step_budget": scenario["step_budget"], "energy": state["energy"],
              "gate_status": list(state["gate_status"]), "alarm": state["alarm"],
              "done": state["done"], "unlocked": state["unlocked"],
              "power_total": state["power_total"]}
    result = {"case_id": scenario["case_id"], "actor": actor, "public": public}
    if actor == sensor_actor:
        i = min(state["stage"], len(scenario["sensor_sequence"]) - 1)
        result["sensor_local"] = {"sensor_ready": state["sensor_ready"],
                                  "sensor": scenario["sensor_sequence"][i] if not state["done"] else None,
                                  "sensor_tag": scenario.get("private_markers", {}).get("sensor", [])[i]
                                  if not state["done"] and scenario.get("private_markers", {}).get("sensor") else None}
    if actor == switch_actor:
        result["switch_local"] = {"switch_panel_ready": state["sensor_ready"],
                                  "panel_tag": scenario.get("private_markers", {}).get("panel", [])[state["stage"]]
                                  if state["stage"] < len(scenario.get("private_markers", {}).get("panel", [])) else None,
                                  "cipher_table_in_prompt": True,
                                  "relay_options": list(scenario.get("relay_options", []))}
    return result
