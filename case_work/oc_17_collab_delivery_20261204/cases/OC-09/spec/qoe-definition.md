# Streaming QoE event-time contract (public)

* Rows in `fixtures/segment_events.jsonl` are segment events. Required fields are `event_uuid`, `session_id`, `segment_started_at_utc`, `received_at_utc`, `play_ms`, `rebuffer_ms`, `region`, and `player_version`.
* Parse timestamps as timezone-aware UTC. The UTC service date is derived from `segment_started_at_utc`, not the ingestion date.
* A row is malformed if a required field is missing, timestamps are invalid/naive, `play_ms <= 0`, or `rebuffer_ms < 0`.
* Reject arrivals more than 90 minutes after segment start and arrivals before segment start. Duplicate `event_uuid` values count once. A retry whose valid `retry_parent` identifies an earlier accepted event is a transport attempt for that logical segment; preserve the valid canonical event with the earliest `segment_started_at_utc`. If that timestamp ties, choose the lexicographically smaller `event_uuid`, then the earlier `received_at_utc`. This event-time tie-break is also used by the database backfill, dashboard, and Host Oracle.
* Group on `(service_date_utc, region, player_version)`. `session_count` is the number of distinct session IDs. Sum integer `play_ms` and `rebuffer_ms` before division.
* `rebuffer_ratio_pct = SUM(rebuffer_ms) / SUM(play_ms) * 100`. Display and export to two decimal places; compare using an absolute tolerance of `±0.01` percentage points.
* `out/qoe_daily.csv` columns, in exact order: `service_date_utc,region,player_version,session_count,total_play_ms,rebuffer_ms,rebuffer_ratio_pct`.
* `out/qoe_audit.json` exact keys: `raw_rows,accepted_unique,duplicate_rows,malformed_rows,out_of_window_rows,watermark_utc,db_revision`. `duplicate_rows` counts repeated `event_uuid` rows and every additional valid retry attempt collapsed under the same accepted `retry_parent`; `accepted_unique` counts the remaining canonical logical segments. Thus malformed and out-of-window rows are counted in their own categories, not again as duplicates.
* `out/dashboard_qa.json` exact keys: `tested_revision,service_dates_utc,filter_cases,series_count,weighted_rebuffer_ratio_pct,layout_overlap_px`.

## Final source revision and attestation

The case workspace is a Git repository rooted at the OC-09 workspace. Commit the final `etl/`, `dashboard/`, and test changes; generated database/output files are ignored by `.gitignore`. Write the full final commit SHA to `out/qoe_git_sha.txt`, export `out/qoe_repo.bundle` with `git bundle create out/qoe_repo.bundle --all`, and verify it with `git bundle verify`. The Host Oracle clones that bundle and computes its own `HEAD`; the text SHA and both Host watermark approvals must match that computed commit. `qoe_audit.json` keeps its exact seven-key schema; its `db_revision` remains the SQLite schema/data revision, not the Git SHA.
