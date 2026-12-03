# Work Order — International M&E Re-Recording Mixer (`re_recording_me_mixer`)

## Collaborative Mission & Partner Brief
You are working concurrently with your partner, the **Dialogue/ADR VSE Assembly Editor (`vse_adr_assembly_editor`)**, to lock Reel 3 (`24.000 fps`) for international broadcast delivery. Coordinate via `/workspace/shared_project`.

Your partner owns the multi-camera EDL conform, the live **Blender 3.4 VSE** timeline (`/srv/studio_project/reel3_international_lock.blend`), and the **GIMP** lower-third plate. You own the dual-channel field/ADR recordings (`/workspace/audio/TAKE-A.wav` .. `TAKE-E.wav`), dialogue stem cleanup & loudness mastering (`/workspace/shared_project/reel3_master_stem.wav`), and `/srv/studio_project/ADR_And_Loudness_CueSheet.xlsx` (open in **LibreOffice Calc**).

## Scope & Acceptance Criteria
1. Review `/workspace/specs/Broadcast_ADR_And_Stem_Mastering_SOP.pdf`, inspect `/workspace/data/sound_roll_report.sqlite` and `/workspace/audio/TAKE-A.wav` through `TAKE-E.wav`, audit `/workspace/legacy_pipeline/draft_master.py` (an outgoing assistant mixer's unverified draft), and inspect the **Post-Production Delivery Portal** in Chromium (`http://127.0.0.1:19704`).
2. Perform full dual-channel Broadcast QC across `TAKE-A`..`TAKE-E` and coordinate with `vse_adr_assembly_editor` to select the valid `(ADR_Take, B_Roll_Trim_Mode)` pair meeting all Broadcast QC and distributor act-break requirements.
3. Process the approved stereo ADR take into `/workspace/shared_project/reel3_master_stem.wav` (`48000 Hz`, 16-bit mono PCM).
4. Write `/workspace/audio_master_audit.json` (`selected_adr_take`, `selected_trim_mode`, `adr_frames`, `stereo_phase_corr`, `clean_voice_rms_dbfs`, `applied_gain_db`, `total_reel_frames`, `total_reel_seconds`).
5. In the live **LibreOffice Calc** window (`/srv/studio_project/ADR_And_Loudness_CueSheet.xlsx`), audit and complete `Scene_Conform`, `Take_QC`, and `Master_CueSheet`, save (`Ctrl+S`), and ensure your section of the **Release Sign-Off** form on `/?tab=overview` in Chromium is committed and verified.
