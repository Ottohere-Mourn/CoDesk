# Work Order — 3-Reel `Shotcut` Conform, 50/150Hz Hum Notch, `-23 LUFS` Master & SubRip Drift Resync (`shotcut_re_recording_conform_editor`)

## Objective
Switch **Qt5 Assistant** to filter `FESTIVAL_CONFORM_EBU23_2026` and inspect `edl_reel_cuts`, `tc_drift_markers`, and `acoustics_and_waterfall_terms` in **DB Browser** (``/srv/desk_vault/festival_mastering.sqlite``) per ``/workspace/docs/SOP_Shotcut_Conform.pdf``.

Conform ``/srv/studio_project/arctic_premiere.mlt`` in **Shotcut** across all three rushes and save `.mlt`, resynchronize ``/srv/studio_project/arctic_en_captions.srt`` for linear timecode drift, render hum-notched slate-synced `-23.0 LUFS` (`TP <= -1.0 dBTP`) ``/workspace/deliverables/arctic_festival_ebu23.mp4`, commit a DCP KDM tier in ``/srv/studio_project/Festival_Delivery_Cap.xlsx`` (`Ctrl+S`), and write ``/workspace/shotcut_conform_audit.json`` from ``/workspace/templates/shotcut_conform_audit.template.json``.
