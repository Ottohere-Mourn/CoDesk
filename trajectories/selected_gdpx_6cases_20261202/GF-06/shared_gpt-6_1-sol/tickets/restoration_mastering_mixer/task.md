# Audio Post Work Order — Off-Grid Generator Hum/Click Restoration & Broadcast Slot (`restoration_mastering_mixer`)

## Mandate
Restore the noisy location dialogue stem open in **Audacity** (``/srv/desk_studio/dialogue_noisy_take.wav``) to match the clean spectral/level character of ``/srv/desk_studio/voice_clean_tone_ref.wav``, commit your sponsor tag duration mode in **LibreOffice Writer** (``/srv/desk_studio/Finishing_Cue_Sheet.odt``), export the restored master WAV to ``/srv/desk_studio/dialogue_restored_master.wav``, and write ``/workspace/audio_master_signoff.json``.

## Deliverables & Acceptance Criteria
1. **Spectral Hum & Impulse Click Restoration (``/srv/desk_studio/dialogue_restored_master.wav``)**: Inspect `dialogue_noisy_take.wav` in Audacity to identify the exact off-grid generator fundamental + 2nd harmonic frequencies and transient digital clicks; attenuate both hum components by `>= 18 dB` and remove the full-scale impulse spikes (`peak <= 0.78`) while preserving `>= 90%` of vocal formant energy (`290..2650 Hz`, `24000 Hz` 16-bit mono WAV, `4.0 s`).
2. **Shared Broadcast Cue Sheet (``/srv/desk_studio/Finishing_Cue_Sheet.odt``)**: Update `[SPONSOR-TAG-MODE]` (`FULL_SPONSOR_TAG` or `COMPACT_SPONSOR_TAG`) so total broadcast airtime stays within `19.50 s` and save in Writer.
3. **Sign-Off Summary (``/workspace/audio_master_signoff.json``)**: JSON object with keys `finishing_reel_code` (str), `detected_hum_fundamental_hz` (float, 1 dec), `clicks_repaired_count` (int), and `selected_sponsor_tag_mode` (str).
