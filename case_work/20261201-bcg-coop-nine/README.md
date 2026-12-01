# BCG-COOP Nine-Case Delivery Snapshot

This directory preserves the nine selected Hanabi / Sky Team / The Last Door cooperative hidden-information tasks, their case contracts, Oracle copies, batch-specific engine/authority snapshots, offline witness/test evidence, and publication audit records.

## Layout
- `cases/BCG-COOP1..9/`: `case.json`, `scenario.json`, A/B English prompts, `oracle.py`, and delivery metadata. Prompts use only runtime-injected `{{ACTOR_TOKEN}}` placeholders.
- `support/pilot-v1/`, `support/expand6-v1/`: versioned adapter/source snapshots. These intentionally remain separate because case rules and engine adapters changed between the two batches.
- `support/upstream/`: pinned upstream game copies. See each snapshot's `UPSTREAM_PROVENANCE.md` for commits/licenses.
- `reports/`: offline gate and batch summary evidence.
- `audit/`: COOP8 communication-channel read-only audit; COOP5 sanitization; structural/privacy and credential scan reports.

Final selected episodes and sanitized trajectories are under `trajectories/bcg_coop_9_20261130/`. Raw private authority state, raw shared notes, and COOP5 screenshots are intentionally excluded from this public delivery; state digests and integrity summaries remain available. The original RAID archives are unchanged.

Machine indexes: `lists/bcg_coop_9_20261130.json` (this set) and `lists/all_delivered_75_cases_20261201.json` (75 delivered cases across all four sets).
