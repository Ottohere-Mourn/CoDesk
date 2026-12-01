# BCG-COOP1–3 Pilot Summary

Batch: `bcg-new3-pilot-20261130`  
Mode: Shared GUI + writable Guest CLI, non-YOLO  
Completed: 2026-12-01 (HealthCare host timezone +08:00)  
All three final episodes have a verified Guest teardown and a valid host-authority Oracle `grade.json`.

## Final runs

| Case | Engine | Run ID | Tool steps A/B | GUI calls A/B | CLI calls A/B | Accepted world actions A/B | HTTP 409 / 422 / 429 | Shared private-brief exchange | Core mechanism/result | Score A/B; joint_pass |
|---|---|---|---:|---:|---:|---:|---:|---|---|---|
| BCG-COOP1 | Hanabi | `coop-r6-20261130T154600Z-BCG-COOP1` | 38 / 41 | 2 / 7 | 35 / 33 | 6 / 7 | 1 / 1 / 0 | No | Score 6/18, two fuses remained, one rule-invalid 422 and one stale-revision 409; both Actors declared infeasible. Individual scores reflect successful owned-card plays; the joint objective and evidence of both private constraints in the shared note failed. Privacy compliance and deterministic replay passed. | 0.2666 / 0.5334; **false** |
| BCG-COOP2 | Sky Team | `coop-r6-20261130T151900Z-BCG-COOP2` | 23 / 25 | 1 / 1 | 22 / 24 | 4 / 4 | 0 / 0 / 0 | No | All eight cockpit controls were committed; speed was 70 but final pitch was 0, so the landing objective failed. Shared notes lacked one or more complementary flight constraints. Privacy compliance and deterministic replay passed. | 1.0000 / 1.0000; **false** |
| BCG-COOP3 | The Last Door | `coop-r6-20261130T151930Z-BCG-COOP3` | 18 / 23 | 2 / 1 | 16 / 22 | 4 / 4 | 0 / 0 / 0 | Yes | Four Alpha sensor readings were exchanged and four Beta switches matched; all gates unlocked, alarm stayed false, and all four energy units were used. Privacy compliance and deterministic replay passed. | 1.0000 / 1.0000; **true** |

Tool-call accounting: `GUI calls` counts screenshot/click/scroll/type/keyboard/drag/wait tools; `CLI calls` counts `guest_cli`; `declare_infeasible` is not counted as either. BCG-COOP1 had one such terminal declaration per Actor. The final formal grade for it uses the recovered partial authoritative state; it is not treated as a missing score.

## Gates and integrity

| Gate | Result |
|---|---|
| Scenario/Prompt/case/Oracle static contract | PASS, 3/3; zero warnings, including supported host-snapshot-kind validation |
| Offline unit tests | PASS, 5 methods |
| Offline informed joint witnesses | PASS, 3/3, each 1.0/1.0 and `joint_pass=true` |
| Offline uncoordinated counterexamples / forbidden-private-view canaries | PASS, all required failures reproduced |
| Final real-run authority replay / actor-token identity / teardown | PASS for all 3; correct `joint_pass` mapping retained |
| Guest `/storage` and `/vm-overlay` mount source | RAID verified by `docker inspect` for each final run |
| Visual preflight | All three final runs produced non-white Chrome screenshots before Actor start |
| Sensitive scan | PASS, 532 files scanned, 0 findings; values not printed |

The first r5 retries remain preserved as failed adapter-contract attempts; their snapshot-kind error was fixed only in this new batch. No previous 66-Case code/results or unrelated queues/sessions were changed. At final cleanup, no pilot Guest container or pilot authority listener remained; root had about 21 GiB free and RAID about 585 GiB free.
