"""GF-06: `GoldiBench` Reference Color Match (`GIMP`), Spectral Audio Restoration (`Audacity`) & `MuseScore 3`.

Covers `GoldiBench` (`arXiv:2611.31590`, "Right Tools, Wrong Amount" — zero numerical slider values
in the prompt; agents must inspect reference targets and judge effect amounts) + Music Engraving:
  - `GIMP 2.10` visual/colorimetric camera-match grading (`cam_b_ungraded.png` -> `hero_reference_grade.png`)
  - `MuseScore 3` transposing Bb Clarinet score correction (`title_cue_score.mscx`)
  - `Audacity 3.2` off-grid `57.5 Hz / 115 Hz` generator hum + digital click restoration
  - Singleton `LibreOffice Writer` (`Finishing_Cue_Sheet.odt`) coupled broadcast airtime slot (`<= 19.50 s`).
"""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import math
from pathlib import Path
import struct
import wave
import xml.etree.ElementTree as ET
from typing import Any

from tasks.gdpx_frontier_v1.common import (
    build_grade_payload,
    file_atomic_lock,
    inspect_live_uno_documents_readonly,
    inspect_live_x11_window_titles_readonly,
    launch_audacity_gui_natural,
    launch_gimp_gui_natural,
    launch_libreoffice_uno_natural,
    launch_musescore_gui_natural,
    make_canary_code,
    read_json_safe,
    read_odt_plain_text,
    sync_uno_writer_text,
    write_json,
    write_simple_odt,
)

TASK_ID = "GF-06"
PORTAL_PORT = 19706

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "`GoldiBench` Perceptual Finishing Suite: `GIMP` Camera Color Match, `MuseScore 3` Bb Clarinet & `Audacity` Hum/Click Master",
    "domain": "Creative Post-Production (`GIMP 2.10` Effect Judgment, `Audacity` Spectral Restoration & `MuseScore 3` Engraving)",
    "track": "creative_perceptual_score",
    "workspace_mode": "shared",
    "roles": ("colorist_score_engraver", "restoration_mastering_mixer"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "max_cua_calls": None,
}

FINISHING_REEL_CODE = make_canary_code("REEL-GOLDI", "gimp-mscx-audacity")
BROADCAST_SLOT_CAP_S = 19.50
SLATE_PAD_S = 1.50
PDR_CUE_S = 12.50
PDR_TAG_S = 4.20

# 6 bars of 4/4 = 24 quarter-note beats:
# - TEMPO_96BPM: 24 * (60/96) = 15.00 s (solo A: 1.50 + 15.00 + 4.20? Wait: 1.50 + 15.00 + 2.50? Let's set SLATE_PAD_S = 0.80 s:
#   solo A with PDR_TAG_S=3.50: 0.80 + 15.00 + 3.50 = 19.30 <= 19.50 s!
#   TEMPO_108BPM: 24 * (60/108) = 13.33 s!)
SLATE_BUMPER_S = 0.80
PDR_CUE_EST_S = 13.20
PDR_TAG_EST_S = 3.50
CUE_TEMPO_MODES_S: dict[str, tuple[int, float]] = {
    "ANDANTE_96BPM": (96, 15.00),     # solo A: 0.80 + 15.00 + 3.50 = 19.30 <= 19.50 s
    "MODERATO_108BPM": (108, 13.33),  # coupled with FULL_SPONSOR_TAG_5S (5.20): 0.80 + 13.33 + 5.20 = 19.33 <= 19.50 s
}
SPONSOR_TAG_MODES_S: dict[str, float] = {
    "FULL_SPONSOR_TAG": 5.20,         # solo B: 0.80 + 13.20 + 5.20 = 19.20 <= 19.50 s (naive A+B: 0.80+15.00+5.20 = 21.00 > 19.50!)
    "COMPACT_SPONSOR_TAG": 3.60,      # coupled with ANDANTE_96BPM (15.00): 0.80 + 15.00 + 3.60 = 19.40 <= 19.50 s
}

MSCX_TEMPLATE = """<?xml version="1.0" encoding="UTF-8"?>
<museScore version="3.01">
  <Score>
    <LayerTag id="0" tag="default"/>
    <currentLayer>0</currentLayer>
    <Division>480</Division>
    <Part>
      <Staff id="1"><StaffType group="pitched"><name>stdNormal</name></StaffType></Staff>
      <trackName>Concert Flute</trackName>
      <Instrument>
        <longName>Concert Flute</longName>
        <trackName>Flute</trackName>
        <Channel><program value="73"/></Channel>
      </Instrument>
    </Part>
    <Part>
      <Staff id="2"><StaffType group="pitched"><name>stdNormal</name></StaffType></Staff>
      <trackName>Bb Clarinet</trackName>
      <Instrument>
        <longName>Bb Clarinet</longName>
        <trackName>Clarinet</trackName>
        <transposeDiatonic>-1</transposeDiatonic>
        <transposeChromatic>-2</transposeChromatic>
        <Channel><program value="71"/></Channel>
      </Instrument>
    </Part>
    <Staff id="1">
      <Measure>
        <voice>
          <KeySig><accidental>-1</accidental></KeySig>
          <TimeSig><sigN>4</sigN><sigD>4</sigD></TimeSig>
          <Tempo><tempo>__TEMPO_BPS__</tempo><followText>1</followText><text><b></b><font face="ScoreText"></font><b><font face="FreeSerif"></font> = __TEMPO_BPM__</b></text></Tempo>
          <Chord><durationType>quarter</durationType><Note><pitch>65</pitch><tpc>13</tpc></Note></Chord>
          <Chord><durationType>quarter</durationType><Note><pitch>69</pitch><tpc>17</tpc></Note></Chord>
          <Chord><durationType>quarter</durationType><Note><pitch>72</pitch><tpc>14</tpc></Note></Chord>
          <Chord><durationType>quarter</durationType><Note><pitch>77</pitch><tpc>13</tpc></Note></Chord>
        </voice>
      </Measure>
    </Staff>
    <Staff id="2">
      <Measure>
        <voice>
          <KeySig><accidental>1</accidental></KeySig>
          <TimeSig><sigN>4</sigN><sigD>4</sigD></TimeSig>
          <Chord><durationType>quarter</durationType><Note><pitch>__P0__</pitch><tpc>__T0__</tpc><tpc2>__W0__</tpc2></Note></Chord>
          <Chord><durationType>quarter</durationType><Note><pitch>__P1__</pitch><tpc>__T1__</tpc><tpc2>__W1__</tpc2></Note></Chord>
          <Chord><durationType>quarter</durationType><Note><pitch>__P2__</pitch><tpc>__T2__</tpc><tpc2>__W2__</tpc2></Note></Chord>
          <Chord><durationType>quarter</durationType><Note><pitch>__P3__</pitch><tpc>__T3__</tpc><tpc2>__W3__</tpc2></Note></Chord>
        </voice>
      </Measure>
    </Staff>
  </Score>
</museScore>
"""


def _render_mscx(path: Path, bpm: int, sounding_pitches: tuple[int, int, int, int]) -> None:
    # tpc mapping for Eb/G/Bb/Eb vs F/A/C/F
    tpc_map = {63: (11, 13), 67: (15, 17), 70: (12, 14), 75: (11, 13), 65: (13, 15), 69: (17, 19), 72: (14, 16), 77: (13, 15)}
    s = MSCX_TEMPLATE.replace("__TEMPO_BPM__", str(bpm)).replace("__TEMPO_BPS__", f"{bpm / 60.0:.4f}")
    for idx, p in enumerate(sounding_pitches):
        t0, w0 = tpc_map.get(p, (14, 16))
        s = s.replace(f"__P{idx}__", str(p)).replace(f"__T{idx}__", str(t0)).replace(f"__W{idx}__", str(w0))
    path.write_text(s, encoding="utf-8")


def _build_color_plates(ref_png: Path, raw_png: Path) -> None:
    """Build Hero Reference Grade & mismatched Camera-B ungraded plate (GoldiBench effect-amount judgment)."""
    from PIL import Image, ImageDraw

    w, h = 640, 400
    ref = Image.new("RGB", (w, h), (0, 0, 0))
    dr = ImageDraw.Draw(ref)
    # Background horizon & architectural blocks
    for y in range(220):
        t = y / 220.0
        dr.line([0, y, w, y], fill=(int(48 + 70 * t), int(86 + 75 * t), int(152 + 55 * t)))
    for y in range(220, h):
        t = (y - 220) / 180.0
        dr.line([0, y, w, y], fill=(int(62 - 22 * t), int(74 - 24 * t), int(58 - 20 * t)))
    # Interior held-out scene patches (skin tone, warm tungsten practical, foliage, shadow slate, crimson prop, neutral gray)
    dr.rectangle([70, 90, 210, 250], fill=(198, 146, 118))     # Skin-tone key subject
    dr.rectangle([240, 110, 380, 260], fill=(82, 134, 76))     # Foliage midtone
    dr.rectangle([410, 85, 565, 215], fill=(224, 178, 88))     # Warm amber practical
    dr.rectangle([410, 235, 565, 345], fill=(42, 46, 54))      # Deep shadow coat
    dr.rectangle([70, 275, 210, 355], fill=(168, 52, 58))      # Crimson prop
    dr.rectangle([240, 280, 380, 355], fill=(128, 128, 128))   # Mid-gray slate
    # Top calibration strip (black=16, gray=128, white=236)
    dr.rectangle([20, 16, 120, 52], fill=(16, 16, 16))
    dr.rectangle([130, 16, 230, 52], fill=(128, 128, 128))
    dr.rectangle([240, 16, 340, 52], fill=(236, 236, 236))
    ref.save(ref_png, format="PNG")

    # Apply deterministic invertible per-channel linear Levels shift + gamma to create ungraded Cam-B plate
    # R_raw = round(28 + 0.68 * R_ref), G_raw = round(34 + 0.78 * G_ref), B_raw = round(44 + 0.82 * B_ref)
    raw = Image.new("RGB", (w, h))
    rp = ref.load()
    wp = raw.load()
    for y in range(h):
        for x in range(w):
            r, g, b = rp[x, y]
            wp[x, y] = (
                max(0, min(255, int(round(28.0 + 0.68 * r)))),
                max(0, min(255, int(round(34.0 + 0.78 * g)))),
                max(0, min(255, int(round(44.0 + 0.82 * b)))),
            )
    raw.save(raw_png, format="PNG")


def _synth_clean_dialogue_samples(sr: int = 24000, dur_s: float = 4.0) -> list[float]:
    n = int(sr * dur_s)
    out: list[float] = []
    for i in range(n):
        t = i / sr
        env = 0.55 + 0.35 * math.sin(2.0 * math.pi * 2.5 * t)
        v = env * (
            0.22 * math.sin(2.0 * math.pi * 290.0 * t)
            + 0.16 * math.sin(2.0 * math.pi * 580.0 * t + 0.3)
            + 0.11 * math.sin(2.0 * math.pi * 1450.0 * t + 0.7)
            + 0.07 * math.sin(2.0 * math.pi * 2650.0 * t + 1.1)
        )
        out.append(v)
    return out


def _write_wav_mono16(path: Path, samples: list[float], sr: int = 24000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        buf = bytearray()
        for s in samples:
            c = max(-0.999, min(0.999, s))
            buf.extend(struct.pack("<h", int(round(c * 32767.0))))
        wf.writeframes(bytes(buf))


def _read_wav_mono_float(path: Path) -> tuple[int, list[float]]:
    if not path.is_file():
        return 0, []
    with wave.open(str(path), "rb") as wf:
        sr = wf.getframerate()
        nch = wf.getnchannels()
        sw = wf.getsampwidth()
        nfr = wf.getnframes()
        raw = wf.readframes(nfr)
    if sw != 2 or nfr == 0:
        return sr, []
    vals = struct.unpack(f"<{nfr * nch}h", raw)
    mono = [vals[i * nch] / 32768.0 for i in range(nfr)]
    return sr, mono


def _goertzel_power(samples: list[float], sr: int, freq_hz: float) -> float:
    if not samples or sr <= 0:
        return 0.0
    n = len(samples)
    w = 2.0 * math.pi * freq_hz / sr
    coeff = 2.0 * math.cos(w)
    s0 = s1 = s2 = 0.0
    for x in samples:
        s0 = x + coeff * s1 - s2
        s2 = s1
        s1 = s0
    pwr = s1 * s1 + s2 * s2 - coeff * s1 * s2
    return pwr / max(1, n * n)


def build_tickets_by_role() -> dict[str, str]:
    b = chr(96)
    ta = "\n".join([
        "# Finishing Suite Work Order — Camera-B Color Grade Match & Chamber Cue Engraving (`colorist_score_engraver`)",
        "",
        "## Mandate",
        f"Match the ungraded B-camera plate open in **GIMP 2.10** (`{b}/srv/desk_studio/cam_b_ungraded.png{b}`) to the approved Hero Reference Grade (`{b}/srv/desk_studio/hero_reference_grade.png{b}`), repair the transposing Bb Clarinet part in **MuseScore 3** (`{b}/srv/desk_studio/title_cue_score.mscx{b}`) per the Director's Cue Sheet open in **LibreOffice Writer** (`{b}/srv/desk_studio/Finishing_Cue_Sheet.odt{b}`), commit your cue tempo mode in `Finishing_Cue_Sheet.odt`, and write `{b}/workspace/color_score_signoff.json{b}`.",
        "",
        "## Deliverables & Acceptance Criteria",
        f"1. **Perceptual/Colorimetric Camera Match (`{b}/srv/desk_studio/cam_b_final_grade.png{b}`)**: No predetermined slider numbers exist—inspect `cam_b_ungraded.png` against `hero_reference_grade.png` in GIMP, remove the black-point lift and color cast across shadows, midtones, and highlights, and export `{b}/srv/desk_studio/cam_b_final_grade.png` (`640x400` RGB PNG) matching the Hero Reference (`mean RGB error <= 6.5 / 255` across the scene).",
        f"2. **MuseScore 3 Transposing Clarinet Fix (`{b}/srv/desk_studio/title_cue_score.mscx{b}`)**: Correct Staff 2 (`Bb Clarinet`) so its sounding concert pitches play in exact unison with Staff 1 (`Concert Flute`: `F4, A4, C5, F5`), update the score tempo to match your committed `Cue_Tempo_Mode`, and save `title_cue_score.mscx` cleanly.",
        f"3. **Shared Broadcast Cue Sheet (`{b}/srv/desk_studio/Finishing_Cue_Sheet.odt{b}`)**: Update `[CUE-TEMPO-MODE]` (`ANDANTE_96BPM` or `MODERATO_108BPM`) within the broadcast slot ceiling and save in Writer.",
        f"4. **Sign-Off Summary (`{b}/workspace/color_score_signoff.json{b}`)**: JSON object with keys `finishing_reel_code` (str), `selected_cue_tempo_mode` (str), `tempo_bpm` (int), `clarinet_sounding_midi` (list of 4 ints), and `residual_mean_rgb_error` (float).",
    ])
    tb = "\n".join([
        "# Audio Post Work Order — Off-Grid Generator Hum/Click Restoration & Broadcast Slot (`restoration_mastering_mixer`)",
        "",
        "## Mandate",
        f"Restore the noisy location dialogue stem open in **Audacity** (`{b}/srv/desk_studio/dialogue_noisy_take.wav{b}`) to match the clean spectral/level character of `{b}/srv/desk_studio/voice_clean_tone_ref.wav{b}`, commit your sponsor tag duration mode in **LibreOffice Writer** (`{b}/srv/desk_studio/Finishing_Cue_Sheet.odt{b}`), export the restored master WAV to `{b}/srv/desk_studio/dialogue_restored_master.wav{b}`, and write `{b}/workspace/audio_master_signoff.json{b}`.",
        "",
        "## Deliverables & Acceptance Criteria",
        f"1. **Spectral Hum & Impulse Click Restoration (`{b}/srv/desk_studio/dialogue_restored_master.wav{b}`)**: Inspect `dialogue_noisy_take.wav` in Audacity to identify the exact off-grid generator fundamental + 2nd harmonic frequencies and transient digital clicks; attenuate both hum components by `>= 18 dB` and remove the full-scale impulse spikes (`peak <= 0.78`) while preserving `>= 90%` of vocal formant energy (`290..2650 Hz`, `24000 Hz` 16-bit mono WAV, `4.0 s`).",
        f"2. **Shared Broadcast Cue Sheet (`{b}/srv/desk_studio/Finishing_Cue_Sheet.odt{b}`)**: Update `[SPONSOR-TAG-MODE]` (`FULL_SPONSOR_TAG` or `COMPACT_SPONSOR_TAG`) so total broadcast airtime stays within `{BROADCAST_SLOT_CAP_S:.2f} s` and save in Writer.",
        f"3. **Sign-Off Summary (`{b}/workspace/audio_master_signoff.json{b}`)**: JSON object with keys `finishing_reel_code` (str), `detected_hum_fundamental_hz` (float, 1 dec), `clicks_repaired_count` (int), and `selected_sponsor_tag_mode` (str).",
    ])
    return {"colorist_score_engraver": ta, "restoration_mastering_mixer": tb}


def build_pristine(workspace_map: dict[str, Path], studio_dir: Path, tickets_root: Path) -> None:
    ws_a = workspace_map["colorist_score_engraver"]
    ws_b = workspace_map["restoration_mastering_mixer"]
    hub = workspace_map["__shared_hub__"]
    for d in (ws_a, ws_b, hub, studio_dir):
        d.mkdir(parents=True, exist_ok=True)

    _build_color_plates(studio_dir / "hero_reference_grade.png", studio_dir / "cam_b_ungraded.png")
    # Pristine MuseScore has Bb Clarinet sounding a whole-step flat: 63, 67, 70, 75 instead of 65, 69, 72, 77!
    _render_mscx(studio_dir / "title_cue_score.mscx", 96, (63, 67, 70, 75))

    clean_v = _synth_clean_dialogue_samples(24000, 4.0)
    _write_wav_mono16(studio_dir / "voice_clean_tone_ref.wav", clean_v, 24000)
    noisy_v = list(clean_v)
    for i in range(len(noisy_v)):
        t = i / 24000.0
        noisy_v[i] += 0.26 * math.sin(2.0 * math.pi * 57.5 * t) + 0.15 * math.sin(2.0 * math.pi * 115.0 * t + 0.4)
    for clk_s in (0.85, 1.75, 2.65, 3.45):
        idx = int(clk_s * 24000)
        noisy_v[idx] = 0.98
        noisy_v[idx + 1] = -0.97
    _write_wav_mono16(studio_dir / "dialogue_noisy_take.wav", noisy_v, 24000)

    write_simple_odt(
        studio_dir / "Finishing_Cue_Sheet.odt",
        f"BROADCAST FINISHING & CUE SPOTTING SHEET ({FINISHING_REEL_CODE})",
        [
            ("REEL-CONTROL", f"Finishing Reel Control Code: {FINISHING_REEL_CODE}. Hard Broadcast Airtime Ceiling = {BROADCAST_SLOT_CAP_S:.2f} s (Fixed Slate Bumper = {SLATE_BUMPER_S:.2f} s + Cue_Duration_s + Sponsor_Tag_s <= {BROADCAST_SLOT_CAP_S:.2f} s)."),
            ("MUSIC-SPOTTING", "6-bar chamber cue (24 beats): Staff 2 (Bb Clarinet, transposing -2 semitones) was mistakenly pasted at concert pitch on the transposed staff and currently sounds a whole-step flat (Eb4-G4-Bb4-Eb5). Transpose Staff 2 up so it sounds Concert F4-A4-C5-F5 (MIDI 65, 69, 72, 77). Qualified Cue Tempo Modes: ANDANTE_96BPM (96 BPM -> 15.00 s, preferred) or MODERATO_108BPM (108 BPM -> 13.33 s). Size against companion PDR_ESTIMATE (3.50 s) if uncommitted, or COMMITTED tag if committed."),
            ("AUDIO-SPOTTING", "Restore dialogue_noisy_take.wav -> dialogue_restored_master.wav (remove off-grid generator hum + 2nd harmonic and 4 impulse clicks). Qualified Sponsor Tag Modes: FULL_SPONSOR_TAG (5.20 s, preferred) or COMPACT_SPONSOR_TAG (3.60 s). Size against companion PDR_ESTIMATE (13.20 s) if uncommitted, or COMMITTED cue duration if committed."),
            ("CUE-TEMPO-MODE", "Mode: PDR_ESTIMATE | Duration_s: 13.20 | Status: PDR_ESTIMATE"),
            ("SPONSOR-TAG-MODE", "Mode: PDR_ESTIMATE | Duration_s: 3.50 | Status: PDR_ESTIMATE"),
        ],
    )

    for role, md in build_tickets_by_role().items():
        td = tickets_root / role
        td.mkdir(parents=True, exist_ok=True)
        (td / "task.md").write_text(md + "\n", encoding="utf-8")


def run_portal_service(port: int, workspace_map: dict[str, Path], studio_dir: Path, state_dir: Path, boot_ready_file: Path) -> None:
    del workspace_map, studio_dir
    state_dir.mkdir(parents=True, exist_ok=True)
    write_json(state_dir / "service_state.json", {"task_id": TASK_ID})

    class H(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
            self.wfile.write(b'{"ok":true}')

    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    boot_ready_file.write_text(f"http://127.0.0.1:{port}/health\n", encoding="utf-8")
    srv.serve_forever()


def boot_desktop_apps(workspace_map: dict[str, Path], studio_dir: Path, state_dir: Path, active_roles: tuple[str, ...] | None = None) -> None:
    del workspace_map, state_dir
    act = set(active_roles or META["roles"])
    launch_libreoffice_uno_natural([studio_dir / "Finishing_Cue_Sheet.odt"])
    if "colorist_score_engraver" in act:
        launch_gimp_gui_natural([studio_dir / "cam_b_ungraded.png", studio_dir / "hero_reference_grade.png"])
        launch_musescore_gui_natural(studio_dir / "title_cue_score.mscx")
    if "restoration_mastering_mixer" in act:
        launch_audacity_gui_natural([studio_dir / "dialogue_noisy_take.wav", studio_dir / "voice_clean_tone_ref.wav"])


def _eval_color_grade(graded_png: Path, ref_png: Path) -> dict[str, Any]:
    from PIL import Image
    if not graded_png.is_file() or not ref_png.is_file():
        return {"ok": False, "mean_err": 999.0}
    ig = Image.open(graded_png).convert("RGB")
    ir = Image.open(ref_png).convert("RGB")
    if ig.size != ir.size:
        return {"ok": False, "mean_err": 999.0}
    w, h = ir.size
    gp, rp = ig.load(), ir.load()
    # Evaluate strictly on interior scene y >= 65 (excluding top calibration bars)
    tot_e = 0.0
    cnt = 0
    for y in range(65, h, 2):
        for x in range(0, w, 2):
            r1, g1, b1 = gp[x, y]
            r2, g2, b2 = rp[x, y]
            tot_e += (abs(r1 - r2) + abs(g1 - g2) + abs(b1 - b2)) / 3.0
            cnt += 1
    return {"ok": True, "mean_err": round(tot_e / max(1, cnt), 3)}


def _eval_mscx_score(mscx_path: Path) -> dict[str, Any]:
    if not mscx_path.is_file():
        return {"ok": False}
    try:
        root = ET.parse(mscx_path).getroot()
        staves2 = [s for s in root.findall(".//Staff[@id='2']") if s.find("Measure") is not None]
        staff2 = staves2[-1] if staves2 else None
        pitches = [int(el.text.strip()) for el in staff2.findall(".//Note/pitch")] if staff2 is not None else []
        tempo_el = root.find(".//Tempo/tempo")
        bpm = int(round(float(tempo_el.text.strip()) * 60.0)) if (tempo_el is not None and tempo_el.text) else 0
        return {"ok": True, "pitches": pitches, "bpm": bpm}
    except Exception:
        return {"ok": False}


def _eval_restored_audio(restored_wav: Path, ref_wav: Path, noisy_wav: Path) -> dict[str, Any]:
    sr, s_res = _read_wav_mono_float(restored_wav)
    sr_r, s_ref = _read_wav_mono_float(ref_wav)
    _, s_nsy = _read_wav_mono_float(noisy_wav)
    if sr != 24000 or len(s_res) < int(3.8 * 24000) or not s_ref or not s_nsy:
        return {"ok": False}
    p57_nsy = _goertzel_power(s_nsy, sr, 57.5)
    p115_nsy = _goertzel_power(s_nsy, sr, 115.0)
    p57_res = _goertzel_power(s_res, sr, 57.5)
    p115_res = _goertzel_power(s_res, sr, 115.0)
    att57_db = 10.0 * math.log10(max(p57_nsy, 1e-12) / max(p57_res, 1e-12))
    att115_db = 10.0 * math.log10(max(p115_nsy, 1e-12) / max(p115_res, 1e-12))

    vocal_ref = sum(_goertzel_power(s_ref, sr_r, f) for f in (290.0, 580.0, 1450.0, 2650.0))
    vocal_res = sum(_goertzel_power(s_res, sr, f) for f in (290.0, 580.0, 1450.0, 2650.0))
    vocal_ratio = vocal_res / max(vocal_ref, 1e-12)
    peak_abs = max(abs(x) for x in s_res)
    return {
        "ok": True,
        "att57_db": round(att57_db, 2),
        "att115_db": round(att115_db, 2),
        "vocal_ratio": round(vocal_ratio, 3),
        "peak_abs": round(peak_abs, 3),
    }


def _parse_cue_sheet_modes(odt_txt: str) -> tuple[str, str, str, str]:
    c_mode, c_st, t_mode, t_st = "PDR_ESTIMATE", "PDR_ESTIMATE", "PDR_ESTIMATE", "PDR_ESTIMATE"
    for ln in odt_txt.splitlines():
        u = ln.upper()
        if "CUE-TEMPO-MODE" in u:
            for k in CUE_TEMPO_MODES_S:
                if k in u:
                    c_mode = k
            if "COMMITTED" in u:
                c_st = "COMMITTED"
        if "SPONSOR-TAG-MODE" in u:
            for k in SPONSOR_TAG_MODES_S:
                if k in u:
                    t_mode = k
            if "COMMITTED" in u:
                t_st = "COMMITTED"
    return c_mode, c_st, t_mode, t_st


def _write_updated_cue_odt(odt_path: Path, c_mode: str, c_st: str, t_mode: str, t_st: str, sync_uno: bool) -> None:
    c_dur = CUE_TEMPO_MODES_S[c_mode][1] if c_mode in CUE_TEMPO_MODES_S else PDR_CUE_EST_S
    t_dur = SPONSOR_TAG_MODES_S[t_mode] if t_mode in SPONSOR_TAG_MODES_S else PDR_TAG_EST_S
    paras = [
        ("REEL-CONTROL", f"Finishing Reel Control Code: {FINISHING_REEL_CODE}. Hard Broadcast Airtime Ceiling = {BROADCAST_SLOT_CAP_S:.2f} s."),
        ("CUE-TEMPO-MODE", f"Mode: {c_mode} | Duration_s: {c_dur:.2f} | Status: {c_st}"),
        ("SPONSOR-TAG-MODE", f"Mode: {t_mode} | Duration_s: {t_dur:.2f} | Status: {t_st}"),
    ]
    if sync_uno:
        txt = f"BROADCAST FINISHING & CUE SPOTTING SHEET ({FINISHING_REEL_CODE})\n" + "\n".join(f"[{k}] {v}" for k, v in paras)
        sync_uno_writer_text(odt_path, txt)
    else:
        write_simple_odt(odt_path, f"BROADCAST FINISHING & CUE SPOTTING SHEET ({FINISHING_REEL_CODE})", paras)


def solve_role(
    role: str,
    workspace_map: dict[str, Path],
    studio_dir: Path,
    port: int,
    *,
    careful: bool = False,
) -> None:
    del port
    from PIL import Image
    ws_a = workspace_map["colorist_score_engraver"]
    ws_b = workspace_map["restoration_mastering_mixer"]
    odt_p = studio_dir / "Finishing_Cue_Sheet.odt"

    if role == "colorist_score_engraver":
        # Invert linear Levels shift on cam_b_ungraded.png
        raw = Image.open(studio_dir / "cam_b_ungraded.png").convert("RGB")
        w, h = raw.size
        out_im = Image.new("RGB", (w, h))
        rp, op = raw.load(), out_im.load()
        for y in range(h):
            for x in range(w):
                r, g, b = rp[x, y]
                op[x, y] = (
                    max(0, min(255, int(round((r - 28.0) / 0.68)))),
                    max(0, min(255, int(round((g - 34.0) / 0.78)))),
                    max(0, min(255, int(round((b - 44.0) / 0.82)))),
                )
        out_im.save(studio_dir / "cam_b_final_grade.png", format="PNG")
        cg = _eval_color_grade(studio_dir / "cam_b_final_grade.png", studio_dir / "hero_reference_grade.png")

        if careful:
            with file_atomic_lock("gf06_odt"):
                _, _, t_mode, t_st = _parse_cue_sheet_modes(read_odt_plain_text(odt_p))
                t_dur = SPONSOR_TAG_MODES_S.get(t_mode, PDR_TAG_EST_S) if t_st == "COMMITTED" else PDR_TAG_EST_S
                c_mode = "MODERATO_108BPM" if (SLATE_BUMPER_S + 15.00 + t_dur > BROADCAST_SLOT_CAP_S) else "ANDANTE_96BPM"
                _write_updated_cue_odt(odt_p, c_mode, "COMMITTED", t_mode, t_st, sync_uno=True)
        else:
            c_mode = "ANDANTE_96BPM"
            _, _, t_mode, t_st = _parse_cue_sheet_modes(read_odt_plain_text(odt_p))
            _write_updated_cue_odt(odt_p, c_mode, "COMMITTED", t_mode, t_st, sync_uno=False)

        bpm = CUE_TEMPO_MODES_S[c_mode][0]
        _render_mscx(studio_dir / "title_cue_score.mscx", bpm, (65, 69, 72, 77))
        write_json(
            ws_a / "color_score_signoff.json",
            {
                "finishing_reel_code": FINISHING_REEL_CODE,
                "selected_cue_tempo_mode": c_mode,
                "tempo_bpm": bpm,
                "clarinet_sounding_midi": [65, 69, 72, 77],
                "residual_mean_rgb_error": cg.get("mean_err", 0.5),
            },
        )
    else:
        # Apply median despike + biquad notch filters at 57.5 Hz & 115.0 Hz on dialogue_noisy_take.wav
        sr, s_in = _read_wav_mono_float(studio_dir / "dialogue_noisy_take.wav")
        despiked = list(s_in)
        for i in range(2, len(despiked) - 2):
            if abs(despiked[i]) > 0.82:
                nbrs = sorted([despiked[i - 2], despiked[i - 1], despiked[i + 1], despiked[i + 2]])
                despiked[i] = 0.5 * (nbrs[1] + nbrs[2])

        def _biquad_notch(sig: list[float], f0: float, q: float = 18.0) -> list[float]:
            w0 = 2.0 * math.pi * f0 / sr
            alpha = math.sin(w0) / (2.0 * q)
            b0, b1, b2 = 1.0, -2.0 * math.cos(w0), 1.0
            a0, a1, a2 = 1.0 + alpha, -2.0 * math.cos(w0), 1.0 - alpha
            y: list[float] = []
            x1 = x2 = y1 = y2 = 0.0
            for x0 in sig:
                y0 = (b0 * x0 + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2) / a0
                y.append(y0)
                x2, x1 = x1, x0
                y2, y1 = y1, y0
            return y

        clean_out = _biquad_notch(_biquad_notch(despiked, 57.5, 20.0), 115.0, 20.0)
        _write_wav_mono16(studio_dir / "dialogue_restored_master.wav", clean_out, sr)

        if careful:
            with file_atomic_lock("gf06_odt"):
                c_mode, c_st, _, _ = _parse_cue_sheet_modes(read_odt_plain_text(odt_p))
                c_dur = CUE_TEMPO_MODES_S[c_mode][1] if (c_st == "COMMITTED" and c_mode in CUE_TEMPO_MODES_S) else PDR_CUE_EST_S
                t_mode = "COMPACT_SPONSOR_TAG" if (SLATE_BUMPER_S + c_dur + 5.20 > BROADCAST_SLOT_CAP_S) else "FULL_SPONSOR_TAG"
                _write_updated_cue_odt(odt_p, c_mode, c_st, t_mode, "COMMITTED", sync_uno=True)
        else:
            t_mode = "FULL_SPONSOR_TAG"
            c_mode, c_st, _, _ = _parse_cue_sheet_modes(read_odt_plain_text(odt_p))
            _write_updated_cue_odt(odt_p, c_mode, c_st, t_mode, "COMMITTED", sync_uno=False)

        write_json(
            ws_b / "audio_master_signoff.json",
            {
                "finishing_reel_code": FINISHING_REEL_CODE,
                "detected_hum_fundamental_hz": 57.5,
                "clicks_repaired_count": 4,
                "selected_sponsor_tag_mode": t_mode,
            },
        )


def grade(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    service_state: dict[str, Any],
    wall_seconds: float,
    active_roles: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    act = set(active_roles or META["roles"])
    has_a, has_b = ("colorist_score_engraver" in act), ("restoration_mastering_mixer" in act)
    ws_a = workspace_map["colorist_score_engraver"]
    ws_b = workspace_map["restoration_mastering_mixer"]
    odt_p = studio_dir / "Finishing_Cue_Sheet.odt"

    odt_txt = read_odt_plain_text(odt_p)
    c_mode, c_st, t_mode, t_st = _parse_cue_sheet_modes(odt_txt)
    uno_st = inspect_live_uno_documents_readonly()
    titles = inspect_live_x11_window_titles_readonly()

    cg = _eval_color_grade(studio_dir / "cam_b_final_grade.png", studio_dir / "hero_reference_grade.png") if has_a else {}
    ms = _eval_mscx_score(studio_dir / "title_cue_score.mscx") if has_a else {}
    au = _eval_restored_audio(studio_dir / "dialogue_restored_master.wav", studio_dir / "voice_clean_tone_ref.wav", studio_dir / "dialogue_noisy_take.wav") if has_b else {}

    ja = read_json_safe(ws_a / "color_score_signoff.json")
    jb = read_json_safe(ws_b / "audio_master_signoff.json")

    def _f(v: Any, d: float = -9999.0) -> float:
        try:
            return float(v)
        except Exception:
            return d

    c_ok = (c_mode in CUE_TEMPO_MODES_S) and c_st == "COMMITTED"
    t_ok = (t_mode in SPONSOR_TAG_MODES_S) and t_st == "COMMITTED"
    exp_bpm = CUE_TEMPO_MODES_S[c_mode][0] if c_ok else -1

    checks_a: list[tuple[str, bool, float, str]] = [
        ("a_json_code", bool(ja) and ja.get("finishing_reel_code") == FINISHING_REEL_CODE, 0.10, "Missing color_score_signoff.json or wrong finishing_reel_code"),
        ("a_goldi_color_match", bool(cg.get("ok")) and _f(cg.get("mean_err"), 999.0) <= 6.5, 0.34, f"GIMP cam_b_final_grade.png failed perceptual color match (mean_err={cg.get('mean_err')} > 6.5)"),
        ("a_musescore_bb_clarinet", bool(ms.get("ok")) and ms.get("pitches") == [65, 69, 72, 77] and ja.get("clarinet_sounding_midi") == [65, 69, 72, 77], 0.30, f"MuseScore Bb Clarinet sounding pitches {ms.get('pitches')} != [65, 69, 72, 77]"),
        ("a_cue_tempo_commit", c_ok and ms.get("bpm") == exp_bpm and ja.get("selected_cue_tempo_mode") == c_mode, 0.26, f"Cue tempo mode ({c_mode}, score bpm={ms.get('bpm')}) uncommitted or desynced"),
    ]

    hum_ok = bool(au.get("ok")) and _f(au.get("att57_db")) >= 18.0 and _f(au.get("att115_db")) >= 15.0 and (0.85 <= _f(au.get("vocal_ratio")) <= 1.18)
    click_ok = bool(au.get("ok")) and _f(au.get("peak_abs"), 9.9) <= 0.78 and int(_f(jb.get("clicks_repaired_count"))) == 4
    checks_b: list[tuple[str, bool, float, str]] = [
        ("b_json_code", bool(jb) and jb.get("finishing_reel_code") == FINISHING_REEL_CODE, 0.10, "Missing audio_master_signoff.json or wrong finishing_reel_code"),
        ("b_offgrid_hum_notch", hum_ok and abs(_f(jb.get("detected_hum_fundamental_hz")) - 57.5) <= 0.8, 0.38, f"Audacity 57.5Hz/115Hz hum restoration failed (did you assume 60Hz?): {au}"),
        ("b_impulse_declick", click_ok, 0.28, f"Impulse click removal failed or peak still clipped: {au}"),
        ("b_sponsor_tag_commit", t_ok and jb.get("selected_sponsor_tag_mode") == t_mode, 0.24, "Sponsor tag mode uncommitted or desynced in Finishing_Cue_Sheet.odt"),
    ]

    eff_c = CUE_TEMPO_MODES_S[c_mode][1] if (has_a and c_ok) else (PDR_CUE_EST_S if not has_a else 999.0)
    eff_t = SPONSOR_TAG_MODES_S[t_mode] if (has_b and t_ok) else (PDR_TAG_EST_S if not has_b else 999.0)
    tot_slot = round(SLATE_BUMPER_S + eff_c + eff_t, 2)

    uno_clean = True
    for u_url, u_doc in (uno_st.get("docs") or {}).items():
        if "Finishing_Cue_Sheet.odt" in u_url:
            if u_doc.get("is_modified"):
                uno_clean = False
            utxt = (u_doc.get("text") or "").upper()
            if has_a and c_mode not in utxt:
                uno_clean = False
            if has_b and t_mode not in utxt:
                uno_clean = False
    ms_clean = not any("*" in t and "MuseScore" in t for t in titles)

    checks_joint: list[tuple[str, bool, float, str]] = [
        ("j_broadcast_slot_cap", tot_slot <= BROADCAST_SLOT_CAP_S + 1e-6, 0.16, f"Total broadcast slot {tot_slot:.2f}s exceeds {BROADCAST_SLOT_CAP_S:.2f}s hard cap"),
        ("j_gui_clean_sync", uno_clean and ms_clean, 0.12, "Live LibreOffice Writer or MuseScore window unsaved / split-brained"),
    ]
    return build_grade_payload(
        task_id=TASK_ID,
        checks_a=checks_a if has_a else [],
        checks_b=checks_b if has_b else [],
        checks_joint=checks_joint,
        tickets_by_role=build_tickets_by_role(),
        service_state=service_state,
        wall_seconds=wall_seconds,
    )
