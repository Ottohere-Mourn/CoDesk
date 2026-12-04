# Feeder protection coordination contract (public)

Use the 6,800 JSONL relay events and SQLite study. Exclude only event rows whose `quality` is not `valid`; preserve feeder/relay/source provenance and a common final `revision` across settings and the workbook.

For each relay calculate IEC standard-inverse operating time: `trip_s = TMS * 0.14 / ((fault_current_a / pickup_a)^0.02 - 1) + breaker_time_s`. Do not report a setting if the multiplier is not greater than one. `coordination_gap_s = downstream_trip_s - upstream_trip_s`; `curve_margin` is the same duration in seconds. Recompute from the submitted setting values; don't copy a sample answer.

Public admissibility: each `pickup_a` is in `[420,520]`, every required coordination gap is at least `0.25 s`, and each clearing time is at most `0.42 s`. The safety review must also document the public isolation and switching sequence. Hidden role-specific limits are supplied only to their designated actor and must be reconciled through `coordination/setting-envelope.md`.

`out/relay_settings.json` is an object with the single key `settings`, containing setting records. Each record and each `out/study_summary.csv` row uses the exact ordered fields: `feeder_id,relay_id,pickup_a,tms,breaker_time_s,fault_current_a,trip_s,coordination_gap_s,curve_margin,source_event_count,revision`.
`out/safety_review.json` exact keys: `settings_revision,source_event_count,pickup_range_a,min_coordination_gap_s,max_clearing_s,calc_revision,pdf_pages,layout_overlap_px,git_sha`. `pickup_range_a` is a two-number array `[minimum_pickup_a, maximum_pickup_a]` recomputed from `out/relay_settings.json`; `settings_revision`, `calc_revision`, `git_sha`, and every row `revision` identify the same final Git commit SHA.
Refresh the open Calc DataPilot/chart and save cached formula values. The switching plan PDF is at most five pages with no overlapping key labels.
