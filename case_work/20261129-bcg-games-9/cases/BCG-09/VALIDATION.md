# Verification checklist

- [ ] `case.json` and `scenario.json` Case ID and engine agree.
- [ ] `case.json.scenario_sha256` equals `scenario.json.config_sha256`.
- [ ] A/B English prompts are copied byte-for-byte from the run-authority package.
- [ ] Prompt port and stated action cap match the scenario and staged task URL.
- [ ] Oracle scoring/replay semantics are unchanged; only imports are adapted to the versioned engine path. No score threshold or revision check is relaxed.
- [ ] A-only, B-only, and Joint deterministic witnesses are present in the batch validation result.
- [ ] Formal run has a valid `grade.json`, `report.json`, and `shared_timeline.json`.
- [ ] Host authority snapshot is recovered after Guest teardown and its event chain verifies in the Oracle.
- [ ] Docker inspect receipt proves `/storage` and `/vm-overlay` are explicit writable binds under RAID.
- [ ] Synchronous Guest visual preflight receipt is marked ready before Actor process records.
- [ ] Runner report confirms Relay HTTP 200 and verified Guest teardown.
- [ ] Actor action counts and HTTP 409/429/422 counts are derived from archived logs, not estimated.
- [ ] No Guest image, full screenshot bundle, video, token, or provider credential is part of this package.
