# BCG curated 9-case game benchmark

This additive package contains exactly nine Shared-mode game cases across three engines and three difficulty tiers. It is a source/evidence release; it does not contain a VM image or provider credentials.

## Contents

- `manifest.json`: machine-readable case/source/result mapping, per-scenario SHA-256, per-file checksums, and versioned engine snapshot checksums.
- `cases/<CASE_ID>/`: `case.json`, `scenario.json`, original English A/B prompts, scoring Oracle, validation checklist, and deterministic A-only/B-only/Joint witness documents.
- `engines/<engine>/<variant>/`: the version-pinned rules, service, frontend and engine files required by that case, with its shared `scenario_runtime.py` and (Hard/Extreme) actor cooldown module.
- `verification/`: release static checks, self-contained scenario-bound witness/hardening tests, and prior-batch validation receipts narrowed to this selected set.
- `BCG_9_SUMMARY.md` / `results-summary.json`: final authoritative run scorecard, steps, GUI/CLI and API status counts.
- Repository-level `trajectories/bcg_games_9_20261129/<CASE_ID>/`: selected run grades/reports/timelines, A/B action logs, host authority state/event chain, and non-secret mount/preflight/capture receipts.
- Repository-level `case_work/20261129-bcg-games-9/audit/sensitive-scan-summary.json`: push-time scan result; zero findings and no secret values printed.

## Difficulty tiers

| Engine | Standard / v1 | Hard / v2 | Extreme / v3 |
|---|---|---|---|
| A Dark Room | BCG-01 | BCG-01-Hard | BCG-EX1 |
| Gridworks | BCG-05 | BCG-05-Hard | BCG-EX2 |
| Micropolis | BCG-09 | BCG-09-Hard | BCG-EX3 |

No other variants from the source batch runs are included in this release.

## Run the release checks

From this directory:

```powershell
python -B verification/check_contracts.py
python -B verification/standard-v1/tests/test_selected_witnesses.py
python -B -m unittest discover -s verification/hard-v2/tests -p test_*.py -v
python -B verification/extreme-v3/tests/test_all.py
```

See `VALIDATION_GUIDE.md` for scope. Oracle scoring/replay semantics are unchanged; import paths are adapted only to the versioned engine bundle. No score threshold or revision check is relaxed.
