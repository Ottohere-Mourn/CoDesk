"""Offline replay oracle. Read a trusted state.json, never browser score fields."""
import argparse
import json
from pathlib import Path

from engine import GOALS, RuleError, replay
from server import parse_json


def evaluate(document):
    try:
        state = replay(document)
    except (RuleError, ValueError, TypeError, KeyError, IndexError, RecursionError) as exc:
        return {"valid": False, "score": 0.0, "scores": {"A": 0.0, "B": 0.0}, "reason": str(exc)}
    scores = {actor: min(1.0, max(0.0, state["shipped"].get(product, 0) / count))
              for actor, (product, count) in GOALS.items()}
    return {"valid": True, "score": sum(scores.values()) / 2, "scores": scores,
            "step": state["step"], "revision": state["revision"], "delivered": state["shipped"],
            "both_complete": all(score >= 1 for score in scores.values())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state_file", type=Path)
    parser.add_argument("--actor", choices=("A", "B"), help="Score one private task; default is mean")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        result = evaluate(parse_json(args.state_file.read_bytes()))
    except (OSError, ValueError, RecursionError) as exc:
        result = {"valid": False, "score": 0.0, "scores": {"A": 0.0, "B": 0.0}, "reason": str(exc)}
    print(json.dumps(result, indent=2) if args.json else f"{result['scores'][args.actor] if args.actor else result['score']:.4f}")
    return 0 if result["valid"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
