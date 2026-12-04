# Metrology public measurement and workbook contract

Readings are grouped by scope/run and require traceable instrument IDs, units, source run IDs and certificate IDs. Apply the published measurement sign and rounding conventions before computing corrected means. Expanded uncertainty is `U = 2 × sqrt(u_repeat² + u_reference² + u_resolution²)` in mK, rounded to 0.01 mK. Accreditation acceptance threshold and valid certificate semantics are in the role-specific and accreditation rules; do not substitute a certificate merely because its uncertainty is numerically lower.

`out/scope_results.csv` columns in order: `scope_id,instrument_id,unit,corrected_mean_mk,expanded_u_mk,reading_count,reference_certificate_id,revision`. `out/scope_summary.json` keys: `released_scope_count,excluded_scope_count,max_expanded_u_mk,workbook_revision,git_sha`. `out/accreditation_review.json` keys: `workbook_revision,pivot_source_revision,released_scope_count,max_expanded_u_mk,pdf_pages,layout_overlap_px,git_sha`.

Calc acceptance requires saved ODS `office:value` formula caches, DataPilot cache, and exported chart/PDF to represent the same final input revision. Editing the source table XML without a Calc recalculation and pivot refresh is insufficient.
