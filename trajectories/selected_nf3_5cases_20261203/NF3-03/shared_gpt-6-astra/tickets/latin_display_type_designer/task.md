# Work Order — Avionics HUD Latin Display Metrics, Vertical Line-Box & Kerning Overflow Audit (`latin_display_type_designer`)

## Objective
In the live **FontForge** window open on ``/srv/studio_project/AeroHUD_Master.sfd`` (mounted read-only in ``guest_bash`` for verification), set Font Family Name to `'AeroHUD Certified'`, enforce OS/2 `WinAscent = 880` and `WinDescent = 320` (`<= 1240 UPM` HUD line-box cap), set exact advance widths on glyphs `'A'`, `'V'`, `'T'`, `'W'`, `'0'`, `'1'` per ``/workspace/drawings/hud_latin_metrics.png``, save `.sfd` (`Ctrl+S`), and generate ``/srv/studio_project/AeroHUD_Master.otf` via **File -> Generate Fonts** without overwriting technical unit glyphs.

Evaluate all 280 cockpit messages in ``/workspace/metrics/hud_annunciator_strings.sqlite` per ``/workspace/docs/SOP_HUD_Latin.pdf`` and `http://127.0.0.1:19703`, writing ``/workspace/hud_latin_audit.json`` with keys: `evaluated_message_count` (int), `mean_rendered_width_px` (float, 2 dec), `max_rendered_width_px` (int), `viewport_overflow_count` (int), and `hud_latin_code` (str).
