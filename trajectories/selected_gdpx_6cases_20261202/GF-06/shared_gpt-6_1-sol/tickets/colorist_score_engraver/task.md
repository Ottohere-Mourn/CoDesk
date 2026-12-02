# Finishing Suite Work Order — Camera-B Color Grade Match & Chamber Cue Engraving (`colorist_score_engraver`)

## Mandate
Match the ungraded B-camera plate open in **GIMP 2.10** (``/srv/desk_studio/cam_b_ungraded.png``) to the approved Hero Reference Grade (``/srv/desk_studio/hero_reference_grade.png``), repair the transposing Bb Clarinet part in **MuseScore 3** (``/srv/desk_studio/title_cue_score.mscx``) per the Director's Cue Sheet open in **LibreOffice Writer** (``/srv/desk_studio/Finishing_Cue_Sheet.odt``), commit your cue tempo mode in `Finishing_Cue_Sheet.odt`, and write ``/workspace/color_score_signoff.json``.

## Deliverables & Acceptance Criteria
1. **Perceptual/Colorimetric Camera Match (``/srv/desk_studio/cam_b_final_grade.png``)**: No predetermined slider numbers exist—inspect `cam_b_ungraded.png` against `hero_reference_grade.png` in GIMP, remove the black-point lift and color cast across shadows, midtones, and highlights, and export ``/srv/desk_studio/cam_b_final_grade.png` (`640x400` RGB PNG) matching the Hero Reference (`mean RGB error <= 6.5 / 255` across the scene).
2. **MuseScore 3 Transposing Clarinet Fix (``/srv/desk_studio/title_cue_score.mscx``)**: Correct Staff 2 (`Bb Clarinet`) so its sounding concert pitches play in exact unison with Staff 1 (`Concert Flute`: `F4, A4, C5, F5`), update the score tempo to match your committed `Cue_Tempo_Mode`, and save `title_cue_score.mscx` cleanly.
3. **Shared Broadcast Cue Sheet (``/srv/desk_studio/Finishing_Cue_Sheet.odt``)**: Update `[CUE-TEMPO-MODE]` (`ANDANTE_96BPM` or `MODERATO_108BPM`) within the broadcast slot ceiling and save in Writer.
4. **Sign-Off Summary (``/workspace/color_score_signoff.json``)**: JSON object with keys `finishing_reel_code` (str), `selected_cue_tempo_mode` (str), `tempo_bpm` (int), `clarinet_sounding_midi` (list of 4 ints), and `residual_mean_rgb_error` (float).
