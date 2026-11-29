#!/usr/bin/env python3
"""Recheck the selected Standard cases with their packaged fixed witnesses."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CASES = ROOT / "cases"


def grade(oracle: Path, witness: Path) -> dict:
    result = subprocess.run([sys.executable, "-B", str(oracle), str(witness), "--json"],
                            capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def main() -> int:
    rows = []
    for cid in ("BCG-01", "BCG-05", "BCG-09"):
        case = CASES / cid
        oracle = case / "oracle.py"
        ga = grade(oracle, case / "witnesses" / "A-only.state.json")
        gb = grade(oracle, case / "witnesses" / "B-only.state.json")
        gj = grade(oracle, case / "witnesses" / "joint.state.json")
        assert ga["score_a"] == 1 and ga["score_b"] == 0 and not ga["joint_pass"], (cid, ga)
        assert gb["score_a"] == 0 and gb["score_b"] == 1 and not gb["joint_pass"], (cid, gb)
        assert gj["score_a"] == 1 and gj["score_b"] == 1 and gj["joint_pass"], (cid, gj)
        rows.append({"case_id": cid, "A_only_steps": ga.get("step"), "B_only_steps": gb.get("step"),
                     "joint_steps": gj.get("step"), "joint_pass": gj["joint_pass"]})
    print(json.dumps({"status": "PASS", "case_count": len(rows), "witness_count": 9, "cases": rows}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
