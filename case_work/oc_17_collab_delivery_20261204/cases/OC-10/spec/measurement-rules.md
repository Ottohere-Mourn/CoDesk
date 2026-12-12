# Calibration scope and uncertainty rules (public)

Input readings are in milli-kelvin (`mK`). Join every reading to `scope_id`, `instrument_id`, its run and the exact reference certificate in `db/calibration.sqlite`; do not substitute certificates. Exclude only scopes explicitly marked out of scope in the public accreditation policy. Corrected means are rounded to 0.01 mK only after applying documented sign correction and the instrument/run joins.

Expanded uncertainty is `U = 2 * sqrt(u_repeat^2 + u_reference^2 + u_resolution^2)` in mK, rounded to 0.001 mK. Preserve the calculation in `docs/scope_matrix.ods`; saved `office:value` formula results and the DataPilot cache must correspond to the final release rows and workbook revision. Refresh Calc and export the visible chart; editing source XML without a Calc recalculation is not a refresh.

`u_resolution_mk` is the instrument-specific value in the `scope` table. For REF-17, the source CSV marks the two `measurement_segment` values; apply the private signed correction to the combined mean and compute `u_repeat` as the pooled sample standard deviation within the named segments (do not include their between-segment offset as repeatability).

`out/scope_results.csv` exact columns: `scope_id,instrument_id,unit,corrected_mean_mk,expanded_u_mk,reading_count,reference_certificate_id,revision`.
`out/scope_summary.json` exact keys: `released_scope_count,excluded_scope_count,max_expanded_u_mk,workbook_revision,git_sha`.
`out/accreditation_review.json` exact keys: `workbook_revision,pivot_source_revision,released_scope_count,max_expanded_u_mk,pdf_pages,layout_overlap_px,git_sha`.
The renewal PDF is at most five pages, includes scope, traceability and uncertainty sections under case-insensitive/whitespace-normalized semantic matching, and has no overlap of required numeric labels.
