# BCG-01–BCG-12 offline self-check report

Scope: new independent `Games/case_work/bcg-12-20261128/` batch only. No C01–C24 / BC-01–BC-24 data, active queues, Guests or containers were changed or started.

## Case witnesses

Steps are the measured accepted actions from each saved event-log replay. Scores are `(score_a, score_b)`; strict `joint_pass` is required only for the joint witness.

| Case | Engine | Conflict emphasis | scenario SHA-256 | A-only steps / score | B-only steps / score | Joint steps / score / pass |
|---|---|---|---|---:|---:|---:|
| BCG-01 | adarkroom | Village baseline: shared workers, finite common stores and shipment competition | `45d2f65e36fe58ad6bf450a10047361ac3bbacbb78794214feb29a1bcab2dfc5` | 87 / (1.0, 0.0) | 87 / (0.0, 1.0) | 89 / (1.0, 1.0) / `true` |
| BCG-02 | adarkroom | Thin 60-unit stores: co-product inventory backpressure (40-unit draft was infeasible) | `14b932c96ee19c88214446753aea31e81324a19c462dbdb9f53f7d627fbce87d` | 87 / (1.0, 0.0) | 87 / (0.0, 1.0) | 89 / (1.0, 1.0) / `true` |
| BCG-03 | adarkroom | Scarce timber reserve and reassignment of preallocated specialist labor | `22bf5c596df2661f20b4d4b3c5f045dce199d3174f3f005da124448c0b40a4c5` | 101 / (1.0, 0.0) | 101 / (0.0, 1.0) | 102 / (1.0, 1.0) / `true` |
| BCG-04 | adarkroom | 80-unit capacity, less opening wood and 180-action window | `72332739a9950557745f97d31cf6122f77158f310d915c8f9d6c90114a5987ee` | 87 / (1.0, 0.0) | 87 / (0.0, 1.0) | 89 / (1.0, 1.0) / `true` |
| BCG-05 | gridworks | Factory baseline: shared biomass and HUB throughput | `aee0fb95773b370e88c576c3145062b08e0972429987379fb70b5d4bb56dcbc9` | 51 / (1.0, 0.0) | 64 / (0.0, 1.0) | 86 / (1.0, 1.0) / `true` |
| BCG-06 | gridworks | 140-unit finite fuel window | `a5378c7dede7bddddf58b7961a8c5bb38366804fd1b68c5fb0cb562c09e1c1d5` | 51 / (1.0, 0.0) | 64 / (0.0, 1.0) | 86 / (1.0, 1.0) / `true` |
| BCG-07 | gridworks | One shared recipe-locked constructor; sequential machine allocation | `6936496cd2ebd9d430cff3f708568a9fd6d06b87a8ad3dd45e38523ba5cce9aa` | 51 / (1.0, 0.0) | 64 / (0.0, 1.0) | 108 / (1.0, 1.0) / `true` |
| BCG-08 | gridworks | 230 fuel, 80-unit machine buffers and 160-action window | `51a59ba896ffa4dec5ad24220208e310d179ed287fdd187578e49e37f315095b` | 51 / (1.0, 0.0) | 64 / (0.0, 1.0) | 86 / (1.0, 1.0) / `true` |
| BCG-09 | micropolis | City baseline: shared treasury, lots, roads/wires and 8 power units | `671ab727f757b58734368721aec0aca61665f7cbb81bca2d7622a82429074bbf` | 57 / (1.0, 0.0) | 57 / (0.0, 1.0) | 65 / (1.0, 1.0) / `true` |
| BCG-10 | micropolis | 740 shared cash, nonrefundable construction and power capacity 12 | `241515385ac9cb30fa3c46fc0ba5159b4094602b817184703546152a64e7bfe0` | 57 / (1.0, 0.0) | 57 / (0.0, 1.0) | 65 / (1.0, 1.0) / `true` |
| BCG-11 | micropolis | Four hard-occupied lots and preinstalled shared road/wire trunks | `c060200771a714fdb48e14cf83aa1b0712ae09a0c7c6eaf3c84fba06386136cf` | 50 / (1.0, 0.0) | 50 / (0.0, 1.0) | 58 / (1.0, 1.0) / `true` |
| BCG-12 | micropolis | 790 shared cash and 150-action window | `e641b5d50064e4f07154b6a71d4d139575af74a750c599766905fab741e6950f` | 57 / (1.0, 0.0) | 57 / (0.0, 1.0) | 65 / (1.0, 1.0) / `true` |

## Gate results

- Per-engine regression tests: **102 passed** (adarkroom 34, gridworks 34, micropolis 34).
- Static consistency: **12/12 cases, 12 unique scenario hashes, 12 unique ports, 0 alerts**. Prompt endpoints/numeric targets, case recovery paths, Oracle hash pin, target hiding, RAID contract and shared/open CLI language checked.
- Four-witness feasibility: **36/36 valid**; A-only `1.0/0.0`, B-only `0.0/1.0`, all joint `1.0/1.0` and strict `joint_pass=true`; all episodes are within the 200-action ceiling (max measured 108).
- Negative witnesses: every saved snapshot tamper and event/hash-chain tamper evaluates to `0.0`.
- HTTP smoke: **12/12** disposable loopback services; each presented `[200, 409]` for same-revision concurrent writes; event chain recorded both outcomes; health/state/UI/API scenario hash agreed and private targets were redacted.
- Source audits: A Dark Room and Micropolis pinned-source/runtime audits passed. Gridworks source and protected workspace checks passed in its unit suite.
- Processes: HTTP smoke stops its own temporary services and uses only temporary state directories. No queue, container, or Agent was launched.

## Readiness / known gates

- **Offline implementation and witness generation: PASS.**
- **Linux Xvfb/Chrome visual smoke: NOT RUN.** Current validation exercised HTML/JS assets over HTTP, not a real Linux Chrome rendering session.
- **Production authority isolation: SPECIFIED, NOT PROVEN.** Current disposable server process and local files share the test OS identity. Do not infer guest CLI ACL/UID separation from case metadata or prompts. The host-side authority adapter must enforce no `/authority` mount, RO scenario/Oracle, service-only state write, and teardown-before-read recovery as detailed in `deployment/PRODUCTION_GATE.md`.
- **Six-concurrent real execution: NOT READY / NOT STARTED.** Admit only after authority/recovery integration and Linux GUI/mount preflight evidence pass.

## Calibration note

BCG-02 retains the D‑V1 thin-stock mechanism but calibrates the cap to 60 rather than the unvalidated 40-unit candidate. At 40, A-only leather completion while B shipments remain zero is infeasible due to the hunter's coupled fur/meat output and bounded storage. The failure is documented in the case metadata; no production or scoring rule was relaxed.

Evidence files: `witness-results.json`, `http-smoke-results.json`, `scripts/static_consistency.py`, `test-results/*-unittest.log`, per-case `witnesses/`, and engine audit output can be reproduced with the commands in `README.md`.
