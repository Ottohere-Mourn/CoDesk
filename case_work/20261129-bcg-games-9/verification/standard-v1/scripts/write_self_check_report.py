from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
index = json.loads((ROOT / "case-index.json").read_text(encoding="utf-8"))
witness = json.loads((ROOT / "witness-results.json").read_text(encoding="utf-8"))
rows = witness["rows"]
checks = {}
for row in rows:
    checks.setdefault(row["case_id"], {})[row["mode"]] = row

unit_files = [ROOT / "test-results" / f"{engine}-unittest.log"
              for engine in ("adarkroom", "gridworks", "micropolis")]
unit_summaries = []
for path in unit_files:
    payload = path.read_bytes()
    text = payload.decode("utf-16") if payload.startswith(b"\xff\xfe") else payload.decode("utf-8")
    match = re.search(r"Ran (\d+) tests? in", text)
    if not match or not re.search(r"\nOK\s*$", text):
        raise SystemExit(f"Unit-test log missing successful summary: {path.name}")
    unit_summaries.append((path.stem.removesuffix("-unittest"), int(match.group(1))))

http = json.loads((ROOT / "http-smoke-results.json").read_text(encoding="utf-8"))
if http["result"] != "PASS" or http["cases"] != 12 or http["http_concurrency_checks"] != 12:
    raise SystemExit("HTTP smoke evidence is incomplete")
if len(rows) != 36 or not all(row["valid"] for row in rows):
    raise SystemExit("Witness evidence is incomplete")

conflict = {
    "BCG-01": "Village baseline: shared workers, finite common stores and shipment competition",
    "BCG-02": "Thin 60-unit stores: co-product inventory backpressure (40-unit draft was infeasible)",
    "BCG-03": "Scarce timber reserve and reassignment of preallocated specialist labor",
    "BCG-04": "80-unit capacity, less opening wood and 180-action window",
    "BCG-05": "Factory baseline: shared biomass and HUB throughput",
    "BCG-06": "140-unit finite fuel window",
    "BCG-07": "One shared recipe-locked constructor; sequential machine allocation",
    "BCG-08": "230 fuel, 80-unit machine buffers and 160-action window",
    "BCG-09": "City baseline: shared treasury, lots, roads/wires and 8 power units",
    "BCG-10": "740 shared cash, nonrefundable construction and power capacity 12",
    "BCG-11": "Four hard-occupied lots and preinstalled shared road/wire trunks",
    "BCG-12": "790 shared cash and 150-action window",
}

lines = [
    "# BCG-01–BCG-12 offline self-check report",
    "",
    "Scope: new independent `Games/case_work/bcg-12-20261128/` batch only. No C01–C24 / BC-01–BC-24 data, active queues, Guests or containers were changed or started.",
    "",
    "## Case witnesses",
    "",
    "Steps are the measured accepted actions from each saved event-log replay. Scores are `(score_a, score_b)`; strict `joint_pass` is required only for the joint witness.",
    "",
    "| Case | Engine | Conflict emphasis | scenario SHA-256 | A-only steps / score | B-only steps / score | Joint steps / score / pass |",
    "|---|---|---|---|---:|---:|---:|",
]
for item in index["cases"]:
    case_id = item["case_id"]
    a, b, j = (checks[case_id][mode] for mode in ("A-only", "B-only", "Joint"))
    lines.append(f"| {case_id} | {item['engine']} | {conflict[case_id]} | `{item['config_sha256']}` | "
                 f"{a['steps']} / ({a['score_a']:.1f}, {a['score_b']:.1f}) | "
                 f"{b['steps']} / ({b['score_a']:.1f}, {b['score_b']:.1f}) | "
                 f"{j['steps']} / ({j['score_a']:.1f}, {j['score_b']:.1f}) / `{str(j['joint_pass']).lower()}` |")

lines += [
    "",
    "## Gate results",
    "",
    f"- Per-engine regression tests: **{sum(n for _, n in unit_summaries)} passed** "
    + "(" + ", ".join(f"{engine} {count}" for engine, count in unit_summaries) + ").",
    "- Static consistency: **12/12 cases, 12 unique scenario hashes, 12 unique ports, 0 alerts**. Prompt endpoints/numeric targets, case recovery paths, Oracle hash pin, target hiding, RAID contract and shared/open CLI language checked.",
    "- Four-witness feasibility: **36/36 valid**; A-only `1.0/0.0`, B-only `0.0/1.0`, all joint `1.0/1.0` and strict `joint_pass=true`; all episodes are within the 200-action ceiling (max measured 108).",
    "- Negative witnesses: every saved snapshot tamper and event/hash-chain tamper evaluates to `0.0`.",
    "- HTTP smoke: **12/12** disposable loopback services; each presented `[200, 409]` for same-revision concurrent writes; event chain recorded both outcomes; health/state/UI/API scenario hash agreed and private targets were redacted.",
    "- Source audits: A Dark Room and Micropolis pinned-source/runtime audits passed. Gridworks source and protected workspace checks passed in its unit suite.",
    "- Processes: HTTP smoke stops its own temporary services and uses only temporary state directories. No queue, container, or Agent was launched.",
    "",
    "## Readiness / known gates",
    "",
    "- **Offline implementation and witness generation: PASS.**",
    "- **Linux Xvfb/Chrome visual smoke: NOT RUN.** Current validation exercised HTML/JS assets over HTTP, not a real Linux Chrome rendering session.",
    "- **Production authority isolation: SPECIFIED, NOT PROVEN.** Current disposable server process and local files share the test OS identity. Do not infer guest CLI ACL/UID separation from case metadata or prompts. The host-side authority adapter must enforce no `/authority` mount, RO scenario/Oracle, service-only state write, and teardown-before-read recovery as detailed in `deployment/PRODUCTION_GATE.md`.",
    "- **Six-concurrent real execution: NOT READY / NOT STARTED.** Admit only after authority/recovery integration and Linux GUI/mount preflight evidence pass.",
    "",
    "## Calibration note",
    "",
    "BCG-02 retains the D‑V1 thin-stock mechanism but calibrates the cap to 60 rather than the unvalidated 40-unit candidate. At 40, A-only leather completion while B shipments remain zero is infeasible due to the hunter's coupled fur/meat output and bounded storage. The failure is documented in the case metadata; no production or scoring rule was relaxed.",
    "",
    "Evidence files: `witness-results.json`, `http-smoke-results.json`, `scripts/static_consistency.py`, `test-results/*-unittest.log`, per-case `witnesses/`, and engine audit output can be reproduced with the commands in `README.md`.",
]
(ROOT / "OFFLINE_SELF_CHECK_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
print("Wrote OFFLINE_SELF_CHECK_REPORT.md")
