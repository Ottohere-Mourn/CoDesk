# BCG 9-case delivery summary

Curated set: three engines × three difficulty levels. Source scenarios, prompts and grading semantics are preserved; Oracle import paths are adapted only to this versioned package layout. Scores below are the official episode `grade.json` values. GUI calls count recorded desktop-tool calls; CLI counts `guest_cli` calls; declared-infeasible is reported separately. HTTP 409/429 values use the runner's cooldown audit metadata (falling back to authoritative events); 422 comes from the authoritative state event log.

| Case | Engine | Difficulty | Core mechanism | Agent tool steps A/B | Accepted world actions A/B | GUI A/B | CLI A/B | HTTP 409/429/422 | Score A/B (mean) | joint_pass | Run ID |
|---|---|---|---|---:|---:|---:|---:|---:|---:|:---:|---|
| BCG-01 | adarkroom | Standard | Standard · shared workforce and finite common stock | 8/18 | 50/65 | 1/4 | 7/14 | 0/0/0 | 1.00/1.00 (1.00) | true | `bcg-01-shared-night-20261129T114157-5` |
| BCG-05 | gridworks | Standard | Standard · shared constructor / recipe and power logistics | 18/13 | 48/65 | 2/2 | 16/11 | 0/0/0 | 1.00/1.00 (1.00) | true | `bcg-05-shared-night-20261129T115449-1` |
| BCG-09 | micropolis | Standard | Standard · limited municipal budget, roads and utility capacity | 13/14 | 31/61 | 2/1 | 11/13 | 0/0/1 | 1.00/1.00 (1.00) | true | `bcg-09-shared-night-20261129T120552-1` |
| BCG-01-Hard | adarkroom | Hard | Hard · 110-step cap, terminal 50/50 inventory plus coexisting runnable chains, 1.5s cooldown | 17/18 | 66/29 | 2/2 | 15/16 | 0/0/1 | 1.00/1.00 (1.00) | true | `bcg-01-hard-hard-pilot-20261129-retry-20261129T203000Z` |
| BCG-05-Hard | gridworks | Hard | Hard · 100-step cap, 40/40 HUB deliveries plus coexisting powered constructors, 1.5s cooldown | 31/25 | 72/22 | 4/2 | 27/23 | 0/0/0 | 1.00/1.00 (1.00) | true | `bcg-05-hard-hard-pilot-20261129-attempt-1` |
| BCG-09-Hard | micropolis | Hard | Hard · 85-step cap, two individually full 18/18 zones each and no historical blackout, 1.5s cooldown | 23/21 | 32/52 | 3/2 | 20/19 | 0/29/2 | 1.00/1.00 (1.00) | true | `bcg-09-hard-hard-pilot-20261129-attempt-1` |
| BCG-EX1 | adarkroom | Extreme | Extreme · terminal 50/50 inventory, calibrated 112 warehouse, periodic wood maintenance/attrition | 44/29 | 95/0 | 1/4 | 43/24 | 0/0/1 | 1.00/0.34 (0.67) | false | `bcg-ex1-extreme-20261129-attempt-1` |
| BCG-EX2 | gridworks | Extreme | Extreme · one shared constructor; recipe changes destroy buffers; 1.10–1.15× theoretical fuel window | 21/28 | 109/0 | 1/3 | 20/25 | 1/11/0 | 1.00/1.00 (1.00) | true | `bcg-ex2-extreme-20261129-attempt-1` |
| BCG-EX3 | micropolis | Extreme | Extreme · no demolition; single exactly-loaded plant; any blackout is joint failure | 13/25 | 75/0 | 1/2 | 12/23 | 0/0/2 | 1.00/1.00 (1.00) | true | `bcg-ex3-extreme-20261129-attempt-1` |

## Result integrity

Each selected row is required to have: a valid Oracle grade; matching scenario SHA-256; Relay HTTP 200 for Actors A and B; verified Guest teardown; and a successful Docker bind-mount receipt for both `/storage` and `/vm-overlay` on RAID. Evidence files are colocated with each trajectory. `joint_pass` is copied from the formal grade, not inferred from the mean score.

Extreme EX1's B-side `declare_infeasible` is retained as a valid terminal outcome; it is not presented as a clean two-sided completion. No unrelated v1 variants are included.
