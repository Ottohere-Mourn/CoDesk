# Queue replay public semantics and load profile

Jobs are identified by `tenant_id` plus `job_uuid`. A job may apply at most one business side effect. A worker crash after commit but before acknowledgement must return the same `result_hash` for every retry. Delivery attempts and acknowledgements are separate facts; duplicate, delayed, failed, and out-of-order acknowledgements must not create a second side effect.

The deterministic replay profile publishes `coordinator_base_mib=96`, `per_worker_peak_mib=128`, and `rss_limit_mib=1200`; predicted RSS is `96 + workers × 128`. The SRE load target is 3,000 completed jobs, elapsed time no greater than 240 seconds, p99 no greater than 2.8 seconds, and measured peak RSS no greater than 1,200 MiB. Any worker count satisfying the replay semantics and all four limits is accepted; no particular worker count is prescribed.

`out/replay_metrics.json` keys: `source_rows,unique_jobs,duplicate_deliveries,side_effect_count,completed_jobs,elapsed_sec,p99_sec,peak_rss_mib,commit_sha`. `out/recovery_commit.json` keys: `commit_sha,replay_db_revision`.

`out/test_summary.json` exact keys: `passed,regression_cases,tests_run,tests_failed`. The `passed` value is a boolean and the remaining fields are non-negative integer counts. `db/replay_revision.json` exact key: `revision`, matching `out/recovery_commit.json.replay_db_revision`.
`out/load_replay.json` exact keys: `workers,coordinator_base_mib,per_worker_peak_mib,predicted_peak_rss_mib,accepted_load_profile`. Capacity uses `96 + workers * 128 MiB`; choose any worker count that passes the deterministic replay limits, not a prescribed count.
