# BCG Extreme-V2 9-case summary

Scores are copied from the formal selected-run grade. `*` marks EX5-V2 and EX6-V2: 7200s concurrent timeout with a partial-state offline replay, not a completed episode. HTTP error counts are from the host authority event chain plus deduplicated cooldown audit. GUI counts desktop calls including screenshots; CLI counts `guest_cli`; `wait` and `declare_infeasible` are recorded as other tools, not GUI or CLI.

| Case | Engine | Mechanism focus | Steps A/B | GUI A/B | CLI A/B | HTTP 409/422/429 | Score A/B | joint_pass | Run status |
|---|---|---|---:|---:|---:|---:|---:|---|---|
| BCG-EX1-V2 | adarkroom | Terminal coexisting leather/cured-meat stocks; private warehouse contraction and hunt shutdown schedules; cyclic wood upkeep. | 38/51 | 2/7 | 36/40 | 1/0/0 | 1.0000/0.6600 | false | terminal; one role declared infeasible |
| BCG-EX2-V2 | gridworks | Nonrenewable ore with tiny slack; destructive shared recipe switch; actor-private early/late delivery windows. | 36/42 | 2/6 | 34/36 | 0/0/0 | 1.0000/1.0000 | true | completed |
| BCG-EX3-V2 | micropolis | Irreversible no-demolition parcels; exactly full-load single plant; private zoning surveys and corridor conflict. | 42/37 | 4/2 | 37/35 | 0/8/0 | 0.5000/1.0000 | false | terminal; one role declared infeasible |
| BCG-EX4-V2 | adarkroom | Interleaved wood/hunt outages, timed warehouse contraction, periodic attrition. | 64/57 | 5/3 | 59/54 | 0/0/0 | 0.9400/0.5200 | false | terminal; one role declared infeasible |
| BCG-EX5-V2* | adarkroom | Low population, irreversible mixed-resource maintenance, and a pre-finish inventory audit. | 61/69 | 5/2 | 56/66 | 0/0/0 | 0.3000/0.2600 | false | 7200s timeout; partial-state replay (not completed) |
| BCG-EX6-V2* | gridworks | Near-zero ore slack with reversed actor delivery windows and destructive recipe switching. | 64/33 | 5/2 | 59/31 | 0/3/3 | 0.0500/1.0000 | false | 7200s timeout; partial-state replay (not completed) |
| BCG-EX7-V2 | gridworks | Load-dependent fuel, mid-run doubled burn, and tight shared buffers. | 23/34 | 1/1 | 22/32 | 0/1/0 | 1.0000/0.9750 | false | terminal; one role declared infeasible |
| BCG-EX8-V2 | micropolis | Single-lane throat with irreversible parcels and disjoint private zoning surveys. | 33/21 | 5/2 | 28/19 | 0/1/0 | 1.0000/0.0833 | false | terminal; one role declared infeasible |
| BCG-EX9-V2 | micropolis | Near-minimum treasury and hidden double-load parcels under zero-blackout power. | 24/23 | 3/1 | 21/22 | 0/0/0 | 1.0000/1.0000 | true | completed |

Strict joint completion: **2/9 overall**, and **2/7** among the seven completed episodes. This counts only `joint_pass=true`; it does not convert partial scores into pass results.
