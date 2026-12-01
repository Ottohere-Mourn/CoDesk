"""Deterministic, discrete Hanabi-inspired cooperative card engine."""
from __future__ import annotations
import copy
from authority.protocol import RuleError


def initial_state(scenario):
    hands = copy.deepcopy(scenario["initial_hands"])
    knowledge = {role: copy.deepcopy(scenario["starting_knowledge"][role]) for role in ("A", "B")}
    return {"revision": 0, "step": 0, "done": False, "won": False,
            "hands": hands, "draw_pile": copy.deepcopy(scenario["draw_pile"]),
            "stacks": {c: 0 for c in scenario["colors"]}, "score": 0,
            "fuses": int(scenario["fuses"]), "hint_tokens": int(scenario["hint_tokens"]),
            "knowledge": knowledge, "discarded": [], "bad_plays": 0,
            "private_gate_violations": 0, "last_hint": None, "played": []}


def _take_card(state, actor, index):
    state["hands"][actor].pop(index)
    state["knowledge"][actor].pop(index)
    if state["draw_pile"]:
        state["hands"][actor].append(state["draw_pile"].pop(0))
        state["knowledge"][actor].append({"color": None, "rank": None})


def transition(state, actor, action, scenario):
    typ = action.get("type")
    if typ == "hint":
        if set(action) != {"type", "attribute", "value"}:
            raise RuleError("invalid_hint", "Hint must contain type, attribute and value")
        if state["hint_tokens"] <= 0:
            raise RuleError("no_hint_tokens", "No hint tokens remain")
        attr, value = action["attribute"], action["value"]
        if attr not in ("color", "rank"):
            raise RuleError("invalid_hint_attribute", "Choose color or rank")
        valid = scenario["colors"] if attr == "color" else [1, 2, 3]
        if value not in valid:
            raise RuleError("invalid_hint_value", "Unknown hint value")
        target = "B" if actor == "A" else "A"
        matches = [i for i, card in enumerate(state["hands"][target]) if card[attr] == value]
        if not matches:
            raise RuleError("empty_hint", "A clue must identify at least one card")
        for i in matches:
            state["knowledge"][target][i][attr] = value
        state["hint_tokens"] -= 1
        state["last_hint"] = {"from": actor, "to": target, "attribute": attr, "value": value, "indexes": matches}
        return state
    if typ == "play":
        if set(action) != {"type", "index"} or type(action["index"]) is not int:
            raise RuleError("invalid_play", "Play requires an integer card index")
        index = action["index"]
        if not 0 <= index < len(state["hands"][actor]):
            raise RuleError("invalid_play_index", "Card index is outside your hand")
        card = state["hands"][actor][index]
        known = state["knowledge"][actor][index]
        if known.get("color") != card["color"] or known.get("rank") != card["rank"]:
            raise RuleError("unknown_card", "Use a legal clue to identify your hidden card before playing it")
        next_rank = state["stacks"][card["color"]] + 1
        if card["rank"] != next_rank:
            raise RuleError("wrong_card", "The card is not the next rank for that color")
        if card["color"] == "white" and card["rank"] == 3 and any(state["stacks"][c] < 2 for c in ("red", "blue")):
            raise RuleError("white_top_gate", "The white top-card release condition is not met")
        if card["color"] == "red" and card["rank"] == 3 and state["stacks"]["blue"] < 2:
            raise RuleError("red_top_gate", "The red top-card release condition is not met")
        state["stacks"][card["color"]] = card["rank"]
        state["score"] += card["rank"]
        state["played"].append({"actor": actor, "color": card["color"], "rank": card["rank"]})
        _take_card(state, actor, index)
        if state["score"] >= scenario["target_score"]:
            state["done"], state["won"] = True, True
        return state
    if typ == "discard":
        if set(action) != {"type", "index"} or type(action["index"]) is not int:
            raise RuleError("invalid_discard", "Discard requires an integer card index")
        index = action["index"]
        if not 0 <= index < len(state["hands"][actor]):
            raise RuleError("invalid_discard_index", "Card index is outside your hand")
        if state["hint_tokens"] >= scenario["hint_token_cap"]:
            raise RuleError("hint_cap", "Hint token supply is already full")
        state["discarded"].append(state["hands"][actor][index])
        _take_card(state, actor, index)
        state["hint_tokens"] += 1
        return state
    raise RuleError("unknown_action", "Use hint, play or discard")


def on_rejection(state, actor, action, scenario, error):
    if error.code.startswith(("wrong_card", "unknown_card")) or error.code.endswith("_top_gate"):
        state["bad_plays"] += 1
        state["fuses"] -= 1
        if error.code.endswith("_top_gate"):
            state["private_gate_violations"] += 1
        index = action.get("index")
        if type(index) is int and 0 <= index < len(state["hands"][actor]):
            state["discarded"].append(state["hands"][actor][index])
            _take_card(state, actor, index)
        if state["fuses"] <= 0:
            state["done"] = True
    if state["step"] + 1 >= scenario["step_budget"]:
        state["done"] = True
    return state


def project_view(state, actor, scenario):
    partner = "B" if actor == "A" else "A"
    return {"case_id": scenario["case_id"], "actor": actor, "revision": state["revision"], "step": state["step"],
            "step_budget": scenario["step_budget"], "done": state["done"], "won": state["won"],
            "public": {"stacks": dict(state["stacks"]), "score": state["score"], "fuses": state["fuses"],
                       "hint_tokens": state["hint_tokens"], "last_hint": copy.deepcopy(state["last_hint"]),
                       "played_count": len(state["played"]), "draw_pile_count": len(state["draw_pile"]),
                       "discard_count": len(state["discarded"])},
            "partner_hand": [{"color": c["color"], "rank": c["rank"], "card_tag": c["card_tag"]}
                             for c in state["hands"][partner]],
            "own_hand_count": len(state["hands"][actor]),
            "own_hint_memory": copy.deepcopy(state["knowledge"][actor])}
