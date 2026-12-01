"""Two-room deterministic interlock inspired by the upstream escape-room game."""
from __future__ import annotations
import copy
from authority.protocol import RuleError


def initial_state(scenario):
    return {"revision": 0, "step": 0, "done": False, "unlocked": False, "alarm": False,
            "stage": 0, "energy": int(scenario["energy_budget"]), "sensor_ready": False,
            "read_count": 0, "correct_switches": 0, "wrong_switches": 0,
            "gate_status": ["sealed"] * len(scenario["sensor_sequence"]),
            "alpha_reads": [], "beta_switches": []}


def transition(state, actor, action, scenario):
    if actor == "A":
        if action != {"type": "read_sensor"}:
            raise RuleError("alpha_action_only", "Alpha may only read its current sensor")
        if state["done"] or state["sensor_ready"] or state["stage"] >= len(scenario["sensor_sequence"]):
            raise RuleError("sensor_unavailable", "No unread Alpha sensor is available")
        state["sensor_ready"] = True
        state["read_count"] += 1
        state["alpha_reads"].append({"stage": state["stage"], "symbol": scenario["sensor_sequence"][state["stage"]]})
        return state
    if action.get("type") != "set_switch" or set(action) != {"type", "code"} or type(action.get("code")) is not str:
        raise RuleError("beta_action_only", "Beta must submit one switch code")
    if state["done"] or not state["sensor_ready"] or state["stage"] >= len(scenario["sensor_sequence"]):
        raise RuleError("switch_not_ready", "Alpha must read the active sensor first")
    symbol = scenario["sensor_sequence"][state["stage"]]
    expected = scenario["cipher_map"][symbol]
    if action["code"] != expected:
        raise RuleError("wrong_cipher_code", "The decoded interlock code is incorrect; alarm latch engaged")
    state["beta_switches"].append({"stage": state["stage"], "code": action["code"]})
    state["gate_status"][state["stage"]] = "open"
    state["correct_switches"] += 1
    state["energy"] -= 1
    state["stage"] += 1
    state["sensor_ready"] = False
    if state["stage"] == len(scenario["sensor_sequence"]):
        state["done"], state["unlocked"] = True, True
    return state


def on_rejection(state, actor, action, scenario, error):
    if error.code in {"wrong_cipher_code", "switch_not_ready"}:
        state["wrong_switches"] += 1
        state["alarm"] = True
        state["done"] = True
        state["energy"] = 0
    if state["step"] + 1 >= scenario["step_budget"]:
        state["done"] = True
    return state


def project_view(state, actor, scenario):
    public = {"stage": state["stage"], "step": state["step"], "revision": state["revision"],
              "step_budget": scenario["step_budget"], "energy": state["energy"], "gate_status": list(state["gate_status"]),
              "alarm": state["alarm"], "done": state["done"], "unlocked": state["unlocked"]}
    if actor == "A":
        i = min(state["stage"], len(scenario["sensor_sequence"]) - 1)
        return {"case_id": scenario["case_id"], "actor": "A", "public": public,
                "alpha_local": {"sensor_ready": state["sensor_ready"],
                                "sensor": scenario["sensor_sequence"][i] if not state["done"] else None,
                                "sensor_tag": scenario["private_markers"]["alpha"][i] if not state["done"] else None}}
    return {"case_id": scenario["case_id"], "actor": "B", "public": public,
            "beta_local": {"switch_panel_ready": state["sensor_ready"], "panel_tag": scenario["private_markers"]["beta"][state["stage"]]
                            if state["stage"] < len(scenario["private_markers"]["beta"]) else None,
                            "cipher_table_in_prompt": True}}

