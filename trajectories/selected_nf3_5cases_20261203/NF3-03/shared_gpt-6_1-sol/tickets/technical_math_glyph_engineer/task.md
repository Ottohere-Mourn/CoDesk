# Work Order — Tabular Telemetry Unit Glyphs (`640 UPM`) & De Casteljau Flatness Subdivision (`technical_math_glyph_engineer`)

## Objective
In the live **FontForge** window open on ``/srv/studio_project/AeroHUD_Master.sfd`` (mounted read-only in ``guest_bash`` for verification), set all 4 technical unit glyphs (`U+00B0` `degree`, `U+00B1` `plusminus`, `U+00B5` `uni00B5`, `U+0394` `Delta`) to strict tabular advance width `640 UPM`, save `.sfd` (`Ctrl+S`), and generate ``/srv/studio_project/AeroHUD_Master.otf` via **File -> Generate Fonts** while preserving Latin glyph widths and OS/2 vertical metrics.

Analyze ``/workspace/curves/cubic_glyph_splines.sqlite` per ``/workspace/docs/SOP_HUD_Symbols.pdf``, ``/workspace/drawings/hud_rasterizer_flatness.png``, and `http://127.0.0.1:19703`, writing ``/workspace/hud_symbol_audit.json`` with keys: `bezier_contour_count` (int), `total_flattened_line_segments` (int), `max_single_curve_segments` (int), `tabular_symbol_upm_width` (int), and `hud_sym_code` (str).
