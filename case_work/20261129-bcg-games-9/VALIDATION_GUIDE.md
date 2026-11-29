# Validation guide

Run the commands in `verification-results.json` from this directory. The selected-case contract checker validates exactly nine case IDs, their independent scenario hashes, engine-version bindings, endpoint/step limits and per-case checklists. Standard-v1 rechecks all three A-only/B-only/Joint witness triples. Hard-v2 replays five focused hardening tests. Extreme-v3 replays nine saved witnesses and all three mechanism counterexamples plus API concurrency/cooldown checks.

The official Guest trajectories are in the separate repository `trajectories/bcg_games_9_20261129/` tree. For each case, `VALIDATION.md` documents receipt checks for the formal run.

The versioned engine snapshots include the exact shared `scenario_runtime.py` (and, for Hard/Extreme, `cooldown.py`) imported by the case. Oracle import paths are adapted to these versioned directories; the scoring/replay logic and thresholds are not relaxed. Source case prompts, scenarios, scenario hashes and recovery contracts are preserved. Upstream default-configuration test folders that are not valid for the changed Hard/Extreme scenarios are intentionally excluded; scenario-bound release gates above are the supported verification commands.

The package intentionally excludes VM images, provider credentials, full screenshot bundles and raw video. Only compact run evidence and checksummed authority state/event logs are included.
