# Artifact Registry V2 public API contract

The public registry response is JSON with exactly `items`, `next_cursor`, and `limit`. Every `items` record has exactly `artifact_id`, `build_sha`, `created_at_utc`, `status`, and `risk_milli`.

Query fields: `status` is one of `active`, `quarantined`, or `revoked`; `min_risk_milli` is an integer from 0 through 1000; optional `since_utc` is RFC3339 UTC; `limit` is an integer from 1 through 50; `cursor` is opaque and must not be interpreted as an offset. Only active records are returned when status is omitted. Results sort by `created_at_utc` ascending, then `id` ascending. Following `next_cursor` must yield neither a repeated nor missing artifact ID.

Artifact events are idempotent by `event_id`. Invalid transitions and malformed rows must be quarantined with an auditable reason; a repeated event must not duplicate an artifact or its history. Timestamps are UTC. Monetary/risk values are integer milli-units.

The browser must preserve the same contract, expose filter/empty/error states, and keep the registry table readable at viewport widths from 960 px upward. The measured request rate, rather than a hard-coded refresh interval string, is used for the private performance objectives.

For the migration revision label, `registry-v2` and `registry_v2` are equivalent display forms. The version meaning must remain registry version 2; this punctuation normalization does not relax any cursor, request-rate, latency, or signed-revision requirement.
