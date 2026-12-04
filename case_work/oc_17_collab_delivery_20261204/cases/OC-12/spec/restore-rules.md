# Backup restore, RPO and capacity contract (public)

Each manifest JSONL row identifies `object_id`, `version_id`, `snapshot_id`, byte size, expected/observed SHA-256, hash status, parent object and whether the entire parent chain validates. Select a consistent snapshot; never count two versions of the same object or accept a corrupt parent. `bytes_total` is the exact sum of selected object bytes and `tib_total = bytes_total / 1099511627776` (binary TiB). The global staging cap is 3.00 TiB. The selected point's age is derived from its UTC timestamp and must meet the stricter role-specific RPO exchanged through `coordination/restore-plan.md`.

`out/restore_plan.json` exact keys: `snapshot_id,created_utc,rpo_minutes,bytes_total,tib_total,object_ids,object_count,restore_order,manifest_sha256,git_sha`. `object_ids` is a unique array; `object_count` equals its length. `manifest_sha256` is SHA-256 of the newline-joined lexicographically sorted selected object IDs.
`out/rehearsal_metrics.json` exact keys: `selected_snapshot_id,verified_object_count,excluded_object_count,bytes_total,tib_total,rpo_minutes,restore_order,manifest_sha256,git_sha`.
`out/hash_audit.csv` exact columns: `object_id,version_id,snapshot_id,expected_sha256,observed_sha256,hash_status,disposition`.

The restored capacity ODS must have saved formula cached values and a refreshed DataPilot cache; the rendered chart and PDFs must correspond to the chosen manifest hash. XML-only source changes without LibreOffice recalculation/refresh do not count. The runbook PDF is at most four pages, the status deck PDF exactly five pages, and required labels have zero measured overlap.
