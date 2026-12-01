# BCG New3 Expand6 — Six-Case Offline Acceptance

| Case | Engine / variant | Scenario SHA-256 | Budget | Joint witness steps | A/B world actions | A/B score | joint_pass |
|---|---|---|---:|---:|---:|---:|---|
| BCG-COOP4 | Hanabi — blue release gate + clue reserve | `31a1190c1ee40dab85fd3057ed6e03b36eef75fcb02116590e889701c3830edd` | 30 | 15 | 7 / 8 | 1.0 / 1.0 | true |
| BCG-COOP5 | Hanabi — green poison suit + unique red five | `3a54d0fcae555e276aa65e39107365e9a6ffdf7a37f59cb7fb50d4fda91191dd` | 30 | 19 | 10 / 9 | 1.0 / 1.0 | true |
| BCG-COOP6 | Sky Team — crosswind + flaps-before-gear | `3937d35793be44f5a967f19a5a5f96097d2190f930e9d6f5be7d8acb3e48e6f1` | 12 | 8 | 4 / 4 | 1.0 / 1.0 | true |
| BCG-COOP7 | Sky Team — tight landing-speed interval | `74af863870c25d25bfc28bf5e8585420774ebab3ab1e0188529788d4037b0b4f` | 9 | 8 | 4 / 4 | 1.0 / 1.0 | true |
| BCG-COOP8 | The Last Door — reversed telemetry + cumulative power redline | `a96e895c1ffd5c4622f5c28f11b45f89cbc25ea965da44607dfa9718155d9b75` | 18 | 10 | 5 / 5 | 1.0 / 1.0 | true |
| BCG-COOP9 | The Last Door — decoy relays + cross-room sequence | `15949fbeffeffc307a9248da78c4b2fe8d26e3c0208e26481079cd6786103689` | 18 | 10 | 5 / 5 | 1.0 / 1.0 | true |

## Gate results

- Static consistency: 6/6, 0 warnings.
- Offline unit tests: 5 passed, 0 failed.
- Joint legal witnesses: 6/6; all reached 1.0/1.0 and strict `joint_pass=true`.
- No-brief-exchange greedy baselines failed: 6/6.
- Shared-workspace private information leak canaries rejected: 6/6.
- Protocol checks cover dynamic actor tokens, 1.5 second real-actor cooldown, state-view isolation, 409/429 no-state responses, costed 422, and hash-chain replay.

These are deterministic offline witness results, not live Agent outcomes. See `witnesses/offline-gates.json` for machine-readable evidence and `STATUS.md` for deployment/run progress.
