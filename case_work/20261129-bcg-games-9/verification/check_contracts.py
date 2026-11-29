#!/usr/bin/env python3
"""Release-level static contract check for the curated 9 BCG cases."""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {
    "BCG-01": ("Standard", "adarkroom"), "BCG-05": ("Standard", "gridworks"),
    "BCG-09": ("Standard", "micropolis"), "BCG-01-Hard": ("Hard", "adarkroom"),
    "BCG-05-Hard": ("Hard", "gridworks"), "BCG-09-Hard": ("Hard", "micropolis"),
    "BCG-EX1": ("Extreme", "adarkroom"), "BCG-EX2": ("Extreme", "gridworks"),
    "BCG-EX3": ("Extreme", "micropolis"),
}


def main() -> int:
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    rows = manifest.get("cases", [])
    errors: list[str] = []
    if {row.get("case_id") for row in rows} != set(EXPECTED):
        errors.append("manifest must list exactly the selected nine Case IDs")
    hashes: set[str] = set()
    for row in rows:
        cid = row["case_id"]
        case_root = ROOT / "cases" / cid
        try:
            case_doc = json.loads((case_root / "case.json").read_text(encoding="utf-8"))
            scenario = json.loads((case_root / "scenario.json").read_text(encoding="utf-8"))
            level, engine = EXPECTED[cid]
            sha = scenario.get("config_sha256")
            if (case_doc.get("case_id"), scenario.get("case_id")) != (cid, cid):
                errors.append(f"{cid}: case ID mismatch")
            if case_doc.get("engine") != engine or scenario.get("engine") != engine or row.get("engine") != engine:
                errors.append(f"{cid}: engine mismatch")
            if row.get("difficulty") != level:
                errors.append(f"{cid}: difficulty mismatch")
            if not sha or case_doc.get("scenario_sha256") != sha or row.get("scenario_sha256") != sha:
                errors.append(f"{cid}: scenario hash mismatch")
            hashes.add(str(sha))
            if case_doc.get("port") != scenario.get("port") or case_doc.get("max_steps") != scenario.get("max_steps"):
                errors.append(f"{cid}: case.json port/step cap mismatch")
            for actor in ("A", "B"):
                prompt_path = case_root / f"prompt_{actor}.txt"
                prompt = prompt_path.read_text(encoding="utf-8")
                if str(scenario["port"]) not in prompt:
                    errors.append(f"{cid}: Prompt {actor} omits configured port")
                if not re.search(rf"(?<!\d){int(scenario['max_steps'])}(?!\d)", prompt):
                    errors.append(f"{cid}: Prompt {actor} omits configured step cap")
            engine_snapshot = ROOT / row["engine_snapshot"]
            if not engine_snapshot.is_dir():
                errors.append(f"{cid}: engine snapshot missing")
            if not (case_root / "oracle.py").is_file():
                errors.append(f"{cid}: Oracle missing")
            if not (case_root / "VALIDATION.md").is_file():
                errors.append(f"{cid}: validation checklist missing")
        except Exception as exc:
            errors.append(f"{cid}: {type(exc).__name__}: {exc}")
    if len(hashes) != len(EXPECTED):
        errors.append("the nine scenarios must have independent configuration hashes")
    if errors:
        print(json.dumps({"status": "FAIL", "error_count": len(errors), "errors": errors}, indent=2))
        return 1
    print(json.dumps({"status": "PASS", "cases": len(rows), "unique_scenario_hashes": len(hashes),
                      "engine_snapshots": len(manifest.get("engine_snapshots", [])), "alerts": 0}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
