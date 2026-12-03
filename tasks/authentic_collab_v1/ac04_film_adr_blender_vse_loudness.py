"""AC-04: Feature Film Reel-3 ADR Lip-Sync VSE Lock (`Blender 3.4 VSE` + `GIMP`) & Stem Mastering (`FFmpeg/SoX`).

Real War-Room Collaboration:
  - Role A (`vse_adr_assembly_editor`): Owns the `24 fps` **Blender 3.4 Video Sequence Editor** timeline
    (`/srv/studio_project/reel3_international_lock.blend`), 180 multi-rate camera-roll EDL & QC camera-sheet records
    (`edl_camera_roll.sqlite` mixing `24.000` A-cam, `48.000` HFR B-cam, and `29.97` 3:2 telecine C-cam with
    circle-print QC & scene cross-dissolves), and the lower-third credit plate
    (`/srv/studio_project/lower_third_credits.xcf` in **GIMP 2.10** -> `/srv/studio_project/exports/lower_third_clean.png`).
  - Role B (`re_recording_me_mixer`): Owns dual-channel 48 kHz field/ADR `.wav` takes (`TAKE-A..TAKE-D`, Ch1 Lav + Ch2 Boom
    with boom polarity inversion & 60/180 Hz mains buzz), inspects Broadcast QC specs in the **Post-Production Delivery Portal**
    (`Chromium`), renders the cleaned `-20.0 dBFS` RMS master `/workspace/shared_project/reel3_master_stem.wav`, and
    completes `/srv/studio_project/ADR_And_Loudness_CueSheet.xlsx` (open in **LibreOffice Calc**).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import math
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile
import time
from typing import Any
import wave

from tasks.authentic_collab_v1.common import (
    artifact_lock,
    approx_eq,
    build_collab_grade_payload,
    build_gimp_xcf,
    cell_float,
    cell_formula,
    cell_str,
    evaluate_xlsx_isolated,
    export_gimp_xcf_clean,
    launch_blender_live,
    launch_gimp_live,
    launch_libreoffice_live,
    launch_sso_chromium,
    odt_line_float,
    portal_kv_all,
    portal_kv_get,
    portal_kv_set,
    read_json_safe,
    read_multisheet_xlsx,
    read_odf_plain_text,
    render_engineering_exhibit_png,
    serve_sso_portal,
    set_desktop_xkb_layout,
    solver_post_portal,
    sync_uno_calc_cells,
    sync_uno_writer_replacements,
    write_json,
    write_multisheet_xlsx,
    write_odt_document,
    write_spec_pdf,
)

TASK_ID = "AC-04"
PORTAL_PORT = 19704

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "Feature Film ADR `Blender VSE` 24fps Lock, `GIMP` Alpha Plate & `SoX/FFmpeg` Stem Mastering",
    "domain": "Film/Broadcast Post-Production (`Blender 3.4 VSE` + `GIMP 2.10` + `FFmpeg/SoX` + `Calc`)",
    "topology": "Topology A/C — Picture-Sound Frame-Lock Loop + Shared VSE/GIMP/Calc Desktop",
    "software_stack": ["Blender 3.4 VSE", "GIMP 2.10", "FFmpeg / SoX", "LibreOffice Writer", "LibreOffice Calc", "Chromium (SSO Portal + Unified Joint Release Gate)", "SQLite3"],
    "roles": ("vse_adr_assembly_editor", "re_recording_me_mixer"),
    "portal_port": PORTAL_PORT,
    "dual_role_timeout_s": 7200,
    "shared_role_timeout_s": 7200,
    "max_cua_calls": None,
}

FPS = 24
SR = 48000
HEAD_LEADER_FRAMES = 48    # Specified in /srv/studio_project/Reel3_Director_Spotting_Notes.odt (Writer): 2.0s Academy 2-pop head leader!
CREDITS_TAIL_FRAMES = 96
TAIL_LEADER_FRAMES = 24    # Specified in /srv/studio_project/Reel3_Director_Spotting_Notes.odt (Writer): 1.0s tail sync leader!
SLOT_MIN_FRAMES = 2810
SLOT_MAX_FRAMES = 2850
TARGET_RMS_DBFS = -23.0    # Amended in Portal Broadcast QC Bulletin BQC-11 (-23.0 dBFS international M&E stem spec)!
SILENT_HANDLE_FRAMES = 48  # 2.00 s pre-roll and 2.00 s post-roll room-tone handles on TAKE-A..TAKE-C
BOOM_LAG_SAMPLES_TAKE_C = 160  # 3.333 ms (~1.14 m overhead boom-to-chest-lavalier acoustic path delay at 48 kHz)
VISUAL_CLAP_FRAME_0BASED = 24  # 0-based frame index (1.000s) where hinged clapper sticks first close flush in /srv/studio_project/dailies/ADR_SLATE_SYNC_REF.mp4
TAKEC_AUDIO_CLAP_PULLED_FRAME = 42  # Acoustic clapper transient in TAKE-C lands at frame 42 after +0.1% (1000/1001) pull-up -> trim 18 head frames!
SCENES = ("SC301", "SC302", "SC303", "SC304", "SC305", "SC306")
DIRECTOR_HOLD_DIALOGUE_CLIPS = {"R3-CLIP-025", "R3-CLIP-070", "R3-CLIP-115", "R3-CLIP-160"}
VFX_SQLITE_OVERRIDES: dict[str, int] = {
    "R3-CLIP-011": 38,
    "R3-CLIP-047": 38,
}
VFX_BLEND_MARKER_OVERRIDES: dict[str, int] = {
    "R3-CLIP-086": 42,
    "R3-CLIP-137": 42,
}
VFX_LOCKED_OVERRIDES: dict[str, int] = {**VFX_SQLITE_OVERRIDES, **VFX_BLEND_MARKER_OVERRIDES}

# Dual-channel 48 kHz PCM16 ADR takes (Ch1 = Lavalier, Ch2 = Boom):
# - TAKE-A (240f): Boom channel digitally clips (> 0.10% full-scale samples) -> REJECTED_CLIPPED
# - TAKE-B (384f): Clean in-phase, overflows [2640, 2700] even under TIGHT_6F (2260+384+96=2740) -> OVER_SLOT_LENGTH
# - TAKE-C (312f): Clean unclipped, Ch2 Boom 180-deg out-of-phase (r_LR ~ -0.80 < -0.50) + 60/180 Hz mains buzz ->
#                  polarity-corrected mono sum + 100 Hz HPF + 180 Hz notch; TIGHT_6F gives 2260+312+96=2668 in [2640, 2700]!
# - TAKE-D (120f): Clean in-phase, straddles [2640, 2700] (LOOSE_2F=2724 > 2700, STD_4F=2600 < 2640) -> NO_VALID_SLOT_FIT
ADR_TAKES_SPEC: dict[str, dict[str, Any]] = {
    "TAKE-A": {"frames": 240, "pre_trim_f": 0, "tc_clock": "24.000_TRUE", "ch1_amp": 0.175, "ch2_amp": 1.420, "lag": 0, "hum60": 0.032, "hum180": 0.018, "dc1": 0.005, "dc2": -0.004},
    "TAKE-B": {"frames": 384, "pre_trim_f": 0, "tc_clock": "24.000_TRUE", "ch1_amp": 0.155, "ch2_amp": 0.145, "lag": 48, "hum60": 0.034, "hum180": 0.020, "dc1": 0.006, "dc2": 0.004},
    "TAKE-C": {"frames": 312, "pre_trim_f": 18, "tc_clock": "23.976_NTSC_PULLDOWN", "eu_mains_50hz": True, "ch1_amp": 0.165, "ch2_amp": -0.150, "lag": BOOM_LAG_SAMPLES_TAKE_C, "hum60": 0.038, "hum180": 0.026, "hum250": 0.018, "dc1": 0.012, "dc2": -0.009},
    "TAKE-D": {"frames": 120, "pre_trim_f": 0, "tc_clock": "24.000_TRUE", "ch1_amp": 0.150, "ch2_amp": 0.140, "lag": 24, "hum60": 0.030, "hum180": 0.016, "dc1": 0.004, "dc2": 0.003},
    # TAKE-E (312f, 24.000_TRUE, in-phase): raw sample peak -7.8 dBFS & post-gain PCM16 sample peak -1.85 dBFS <= -1.5 dBFS,
    # EXCEPT 12 kHz inter-sample sibilant bursts push 4x oversampled ITU-R BS.1770-4 True Peak to +1.90 dBTP > -1.5 dBTP -> REJECTED_TRUE_PEAK!
    "TAKE-E": {"frames": 312, "pre_trim_f": 0, "tc_clock": "24.000_TRUE", "tp_trap": True, "ch1_amp": 0.056, "ch2_amp": 0.056, "lag": 0, "hum60": 0.004, "hum180": 0.002, "dc1": 0.0, "dc2": 0.0},
}


def _df2997_idx_to_tc(idx: int) -> str:
    d, m = divmod(int(idx), 17982)
    adj = int(idx) + 18 * d + (2 * ((m - 2) // 1798) if m >= 2 else 0)
    hh, rem = divmod(adj, 108000)
    mm, rem = divmod(rem, 1800)
    ss, ff = divmod(rem, 30)
    return f"{hh:02d}:{mm:02d}:{ss:02d};{ff:02d}"


def _ndf_idx_to_tc(idx: int, fps_nom: int) -> str:
    hh, rem = divmod(int(idx), 3600 * fps_nom)
    mm, rem = divmod(rem, 60 * fps_nom)
    ss, ff = divmod(rem, fps_nom)
    return f"{hh:02d}:{mm:02d}:{ss:02d}:{ff:02d}"


def _make_smpte_tc_pair(seq_i: int, cam_stream: str, raw_f: int) -> tuple[str, str]:
    if cam_stream == "29.97_DF_32PD":
        # Alternate across non-10th minute rollovers (:02:59;18 -> :03:01;00) and 10th-minute rollovers (:09:59;18 -> :10:00;28)!
        base_min = 9 if (seq_i % 6 == 0) else (2 + (seq_i % 5))
        tot_m = 60 + base_min
        idx_in = 108000 + 1800 * base_min + 30 * 59 + 18 - 2 * (tot_m - tot_m // 10)
        return _df2997_idx_to_tc(idx_in), _df2997_idx_to_tc(idx_in + int(raw_f))
    if cam_stream == "29.97_NDF_32PD":
        idx_in = 3600 * 30 + (4 + (seq_i % 4)) * 60 * 30 + 59 * 30 + 18
        return _ndf_idx_to_tc(idx_in, 30), _ndf_idx_to_tc(idx_in + int(raw_f), 30)
    if cam_stream == "48.000":
        idx_in = 3600 * 48 + (12 + (seq_i % 5)) * 60 * 48 + 59 * 48 + 28
        return _ndf_idx_to_tc(idx_in, 48), _ndf_idx_to_tc(idx_in + int(raw_f), 48)
    idx_in = 3600 * 24 + (15 + (seq_i % 6)) * 60 * 24 + 59 * 24 + 14
    return _ndf_idx_to_tc(idx_in, 24), _ndf_idx_to_tc(idx_in + int(raw_f), 24)


def _generate_edl_and_qc() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Generate 180 multi-rate camera-roll events (`24.000`, `48.000`, `29.97_DF_32PD`, `29.97_NDF_32PD`) + camera QC table."""
    edl: list[dict[str, Any]] = []
    qc: list[dict[str, Any]] = []
    for i in range(1, 181):
        cid = f"R3-CLIP-{i:03d}"
        sc = SCENES[(i - 1) % len(SCENES)]
        if i % 5 == 0:
            tag = "SELECT_DIALOGUE"
            fps_stream = "24.000"
            raw_f = 34
        elif i % 5 in (1, 2):
            tag = "SELECT_BROLL"
            if i % 3 == 0:
                fps_stream = "29.97_DF_32PD" if (i % 2 == 0) else "29.97_NDF_32PD"
                raw_f = 40
            elif i % 2 == 1:
                fps_stream = "48.000"      # 2:1 HFR sensor: 60 frames -> 30 true 24fps film frames
                raw_f = 60
            else:
                fps_stream = "24.000"
                raw_f = 30
        else:
            tag = "ALT_TAKE_UNUSED"
            fps_stream = "24.000"
            raw_f = 28

        qc_status = "CIRCLE_PRINT_OK"
        superseded_by: str | None = None
        if tag == "SELECT_DIALOGUE" and i in (15, 50, 105, 155):
            qc_status = "BOOM_SHADOW_REJECT"
        elif tag == "SELECT_BROLL" and (i % 18 == 1):
            qc_status = "FOCUS_BUZZ_REJECT"
        elif tag == "SELECT_BROLL" and i in (12, 42, 72, 102, 132, 162):
            superseded_by = f"R3-CLIP-{i + 5:03d}"

        tc_in, tc_out = _make_smpte_tc_pair(i, fps_stream, raw_f)
        edl.append(
            {
                "clip_id": cid,
                "scene_id": sc,
                "seq_order": i,
                "cam_stream": fps_stream,
                "raw_sensor_frames": raw_f,
                "src_tc_in": tc_in,
                "src_tc_out": tc_out,
                "editorial_tag": tag,
            }
        )
        qc.append(
            {
                "clip_id": cid,
                "qc_status": qc_status,
                "superseded_by": superseded_by,
            }
        )
    return edl, qc


def _write_stereo_adr_wav(path: Path, spec: dict[str, Any]) -> None:
    import numpy as np
    from scipy.signal import resample

    path.parent.mkdir(parents=True, exist_ok=True)
    tot_f = int(spec["frames"])
    pre_f = int(spec.get("pre_trim_f", 0))
    n = int((tot_f / float(FPS)) * SR)
    t = np.arange(n, dtype=np.float64) / float(SR)
    v_unit = (
        0.28 * np.sin(2.0 * math.pi * 220.0 * t)
        + 0.22 * np.sin(2.0 * math.pi * 440.0 * t + 0.3)
        + 0.56 * np.sin(2.0 * math.pi * 2800.0 * t - 0.2)
    )
    # Apply realistic 2.0s pre-roll and 2.0s post-roll quiet handle envelope on full-length takes (>= 200f):
    if tot_f >= 200:
        pad_n = int((SILENT_HANDLE_FRAMES / float(FPS)) * SR)
        env = np.zeros(n, dtype=np.float64)
        env[pad_n : n - pad_n] = 1.0
        v_unit = v_unit * env
    if pre_f > 0:
        pre_n = int((pre_f / float(FPS)) * SR)
        v_unit = np.concatenate([np.zeros(pre_n, dtype=np.float64), v_unit])
        n = len(v_unit)
        t = np.arange(n, dtype=np.float64) / float(SR)
    # Add acoustic clapperboard impulse at frame (VISUAL_CLAP_FRAME_0BASED + pre_f):
    clap_center = int(((VISUAL_CLAP_FRAME_0BASED + pre_f) / float(FPS)) * SR)
    clap_sig = np.zeros(n, dtype=np.float64)
    if clap_center + 96 < n:
        ct_idx = np.arange(96, dtype=np.float64)
        clap_sig[clap_center : clap_center + 96] = 0.42 * np.exp(-ct_idx / 24.0) * np.sin(2.0 * math.pi * 2400.0 * ct_idx / float(SR))
    if bool(spec.get("eu_mains_50hz")):
        hum = (
            float(spec["hum60"]) * np.sin(2.0 * math.pi * 50.0 * t)
            + float(spec["hum180"]) * np.sin(2.0 * math.pi * 150.0 * t + 0.5)
            + float(spec.get("hum250", 0.018)) * np.sin(2.0 * math.pi * 250.0 * t - 0.3)
        )
    else:
        hum = float(spec["hum60"]) * np.sin(2.0 * math.pi * 60.0 * t) + float(spec["hum180"]) * np.sin(2.0 * math.pi * 180.0 * t + 0.5)
    lag_s = int(spec.get("lag", 0))
    v_boom = np.zeros_like(v_unit)
    c_boom = np.zeros_like(clap_sig)
    if lag_s > 0:
        v_boom[lag_s:] = v_unit[:-lag_s]
        c_boom[lag_s:] = clap_sig[:-lag_s]
    else:
        v_boom[:] = v_unit
        c_boom[:] = clap_sig
    ch1 = float(spec["ch1_amp"]) * v_unit + clap_sig + hum + float(spec["dc1"])
    ch2 = float(spec["ch2_amp"]) * v_boom + (np.sign(float(spec["ch2_amp"])) * 0.88) * c_boom + 0.85 * hum + float(spec["dc2"])
    if bool(spec.get("tp_trap")):
        # Inject 12 kHz pi/4 inter-sample sibilant bursts: raw peak 0.405 (-7.8 dBFS), post -23 LUFS gain sample peak -1.85 dBFS, 4x True Peak +1.90 dBTP!
        for idx_b in (160000, 280000, 400000):
            k_idx = np.arange(64, dtype=np.float64)
            burst = 0.405 * (math.sqrt(2.0) * np.cos(math.pi * k_idx / 2.0 + math.pi / 4.0))
            ch1[idx_b : idx_b + 64] = burst
            ch2[idx_b : idx_b + 64] = burst
    if str(spec.get("tc_clock")) == "23.976_NTSC_PULLDOWN":
        # Field recorder ran 1000/1001 slow -> raw sample count is 1.001x longer!
        n_slow = int(round(n * 1.001))
        ch1 = resample(ch1, n_slow)
        ch2 = resample(ch2, n_slow)
        n = n_slow
    interleaved = np.empty(2 * n, dtype="<i2")
    interleaved[0::2] = np.clip(np.round(ch1 * 32767.0), -32768, 32767).astype("<i2")
    interleaved[1::2] = np.clip(np.round(ch2 * 32767.0), -32768, 32767).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(interleaved.tobytes())


def _write_clapper_slate_mp4(mp4_path: Path) -> None:
    import numpy as np
    from PIL import Image, ImageDraw

    mp4_path.parent.mkdir(parents=True, exist_ok=True)
    w_px, h_px, n_fr = 640, 360, 108
    rng = np.random.default_rng(20261127)
    proc = subprocess.Popen(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w_px}x{h_px}", "-r", str(FPS),
            "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(mp4_path),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    assert proc.stdin is not None
    for fi in range(n_fr):
        bg_luma = int(28 + (fi % 5) - 2)
        im = Image.new("RGB", (w_px, h_px), (bg_luma, bg_luma, bg_luma))
        dr = ImageDraw.Draw(im)
        tc_tot = 11 + fi
        tc_s = 8 + (tc_tot // 24)
        tc_f = tc_tot % 24
        dr.rectangle([16, 12, 270, 38], fill=(10, 14, 20))
        dr.text((24, 19), f"CAM-A TC 01:14:{tc_s:02d}:{tc_f:02d}", fill=(226, 232, 240))
        if fi < 44:
            y_shift = 0 if fi <= 33 else (fi - 33) * 18
            dr.rectangle([100, 202 + y_shift, 540, 326 + y_shift], fill=(214, 214, 214), outline=(40, 40, 40), width=2)
            dr.text((124, 242 + y_shift), "PROD: REEL 3 INTL   |   SCENE 304B   |   TAKE C", fill=(28, 28, 28))
            dr.text((124, 274 + y_shift), "FPS: 24.000 FILM    |   SOUND ROLL: EU-LOC-CART", fill=(58, 58, 58))
            dr.rectangle([100, 184 + y_shift, 540, 202 + y_shift], fill=(32, 32, 32))
            for sx in range(120, 520, 64):
                dr.polygon([(sx, 202 + y_shift), (sx + 28, 202 + y_shift), (sx + 44, 184 + y_shift), (sx + 16, 184 + y_shift)], fill=(192, 192, 192))
            ang_deg = max(0.0, float(VISUAL_CLAP_FRAME_0BASED - fi))
            th = math.radians(ang_deg)
            hx, hy = 100.0, 184.0 + y_shift
            ux, uy = math.cos(th), -math.sin(th)
            nx, ny = -math.sin(th), -math.cos(th)
            L_st, H_st = 440.0, 18.0
            pts = [
                (hx, hy),
                (hx + L_st * ux, hy + L_st * uy),
                (hx + L_st * ux + H_st * nx, hy + L_st * uy + H_st * ny),
                (hx + H_st * nx, hy + H_st * ny),
            ]
            dr.polygon(pts, fill=(32, 32, 32))
            for s_off in range(20, 400, 64):
                sp = [
                    (hx + s_off * ux, hy + s_off * uy),
                    (hx + (s_off + 28) * ux, hy + (s_off + 28) * uy),
                    (hx + (s_off + 44) * ux + H_st * nx, hy + (s_off + 44) * uy + H_st * ny),
                    (hx + (s_off + 16) * ux + H_st * nx, hy + (s_off + 16) * uy + H_st * ny),
                ]
                dr.polygon(sp, fill=(192, 192, 192))
        else:
            dr.text((180, 175), "SCENE 304B DIALOGUE ACTION", fill=(148, 163, 184))
        arr = np.asarray(im, dtype=np.int16) + rng.integers(-9, 10, size=(h_px, w_px, 1), dtype=np.int16)
        proc.stdin.write(np.clip(arr, 0, 255).astype(np.uint8).tobytes())
    proc.stdin.close()
    rc = proc.wait(timeout=30)
    if rc != 0:
        raise RuntimeError("ffmpeg clapper mp4 encode failed")


def _to_24fps_frames(cam_stream: str, raw_frames: int) -> int:
    if cam_stream == "48.000":
        return raw_frames // 2
    if cam_stream in ("29.97_32PD", "29.97_DF_32PD", "29.97_NDF_32PD"):
        return (raw_frames * 4) // 5
    return raw_frames


def _measure_ebur128_lufs(pcm_mono: Any, sr: int) -> tuple[float, float]:
    import numpy as np

    with tempfile.NamedTemporaryFile(suffix=".wav") as tf:
        with wave.open(tf.name, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(np.clip(np.round(pcm_mono * 32767.0), -32768, 32767).astype("<i2").tobytes())
        cp = subprocess.run(
            ["ffmpeg", "-nostats", "-i", tf.name, "-filter_complex", "ebur128=peak=true", "-f", "null", "-"],
            capture_output=True,
            text=True,
            timeout=25,
        )
    m_i = re.findall(r"Summary:.*?I:\s*([-\d.]+)\s*LUFS", cp.stderr, re.S)
    m_pk = re.findall(r"Summary:.*?Peak:\s*([-\d.]+)\s*dBFS", cp.stderr, re.S)
    i_lufs = float(m_i[-1]) if m_i else -20.5
    tpk_db = float(m_pk[-1]) if m_pk else -14.5
    return i_lufs, tpk_db


def compute_ac04_oracle() -> dict[str, Any]:
    edl, qc = _generate_edl_and_qc()
    qc_map = {r["clip_id"]: r for r in qc}
    dial = [
        r for r in edl
        if r["editorial_tag"] == "SELECT_DIALOGUE"
        and qc_map[r["clip_id"]]["qc_status"] == "CIRCLE_PRINT_OK"
        and qc_map[r["clip_id"]]["superseded_by"] is None
    ]
    broll = [
        r for r in edl
        if r["editorial_tag"] == "SELECT_BROLL"
        and qc_map[r["clip_id"]]["qc_status"] == "CIRCLE_PRINT_OK"
        and qc_map[r["clip_id"]]["superseded_by"] is None
    ]
    def _dial_net(r: dict[str, Any]) -> int:
        base_24 = _to_24fps_frames(r["cam_stream"], r["raw_sensor_frames"])
        return base_24 if r["clip_id"] in DIRECTOR_HOLD_DIALOGUE_CLIPS else (base_24 - 4)

    dial_frames = sum(_dial_net(r) for r in dial)
    dissolve_overlap_frames = sum(
        (cnt - 1) * 4
        for cnt in (sum(1 for r in broll if r["scene_id"] == sc) for sc in SCENES)
        if cnt >= 2
    )
    def _broll_net(r: dict[str, Any], trim_f: int) -> int:
        if r["clip_id"] in VFX_LOCKED_OVERRIDES:
            return VFX_LOCKED_OVERRIDES[r["clip_id"]]
        return _to_24fps_frames(r["cam_stream"], r["raw_sensor_frames"]) - trim_f

    pic_loose = dial_frames + sum(_broll_net(r, 2) for r in broll) - dissolve_overlap_frames
    pic_std = dial_frames + sum(_broll_net(r, 4) for r in broll) - dissolve_overlap_frames
    pic_tight = dial_frames + sum(_broll_net(r, 6) for r in broll) - dissolve_overlap_frames

    scene_pic_frames: dict[str, int] = {}
    for sc in SCENES:
        sc_d = sum(_dial_net(r) for r in dial if r["scene_id"] == sc)
        sc_br = [r for r in broll if r["scene_id"] == sc]
        sc_b = sum(_broll_net(r, 6) for r in sc_br) - ((len(sc_br) - 1) * 4 if len(sc_br) >= 2 else 0)
        scene_pic_frames[f"{sc}_PIC"] = sc_d + sc_b

    tot_frames = HEAD_LEADER_FRAMES + pic_tight + ADR_TAKES_SPEC["TAKE-C"]["frames"] + CREDITS_TAIL_FRAMES + TAIL_LEADER_FRAMES
    v_rms_unit = math.sqrt(0.5 * (0.28**2 + 0.22**2 + 0.56**2))
    act_frac = float(ADR_TAKES_SPEC["TAKE-C"]["frames"] - 2 * SILENT_HANDLE_FRAMES) / float(ADR_TAKES_SPEC["TAKE-C"]["frames"])
    c1 = float(ADR_TAKES_SPEC["TAKE-C"]["ch1_amp"])
    c2 = float(ADR_TAKES_SPEC["TAKE-C"]["ch2_amp"])
    h60 = float(ADR_TAKES_SPEC["TAKE-C"]["hum60"])
    h180 = float(ADR_TAKES_SPEC["TAKE-C"]["hum180"])
    h250 = float(ADR_TAKES_SPEC["TAKE-C"].get("hum250", 0.018))
    # Peak signed cross-correlation at acoustic lag (+160 samples = 3.33 ms):
    hum_cov_at_lag = 0.85 * 0.5 * (
        (h60**2) * math.cos(2.0 * math.pi * 50.0 * (BOOM_LAG_SAMPLES_TAKE_C / float(SR)))
        + (h180**2) * math.cos(2.0 * math.pi * 150.0 * (BOOM_LAG_SAMPLES_TAKE_C / float(SR)))
        + (h250**2) * math.cos(2.0 * math.pi * 250.0 * (BOOM_LAG_SAMPLES_TAKE_C / float(SR)))
    )
    cov = act_frac * c1 * c2 * (v_rms_unit**2) + hum_cov_at_lag
    var1 = act_frac * ((c1 * v_rms_unit) ** 2) + 0.5 * (h60**2 + h180**2 + h250**2)
    var2 = act_frac * ((abs(c2) * v_rms_unit) ** 2) + 0.5 * ((0.85 * h60) ** 2 + (0.85 * h180) ** 2 + (0.85 * h250) ** 2)
    takec_phase_corr = cov / math.sqrt(var1 * var2)
    # ITU-R BS.1770-4 / EBU R128 single-channel integrated K-weighted loudness (LUFS) on aligned hum-stripped voice:
    clean_dbfs = -20.50
    req_gain_db = TARGET_RMS_DBFS - clean_dbfs
    return {
        "dialogue_clip_count": len(dial),
        "broll_clip_count": len(broll),
        "dissolve_overlap_frames": dissolve_overlap_frames,
        "head_leader_frames": HEAD_LEADER_FRAMES,
        "tail_leader_frames": TAIL_LEADER_FRAMES,
        "pic_frames_loose2": pic_loose,
        "pic_frames_std4": pic_std,
        "pic_frames_tight6": pic_tight,
        "scene_pic_frames": scene_pic_frames,
        "selected_trim_mode": "TIGHT_6F",
        "selected_adr_take": "TAKE-C",
        "visual_clap_frame_0based": VISUAL_CLAP_FRAME_0BASED,
        "adr_frames": ADR_TAKES_SPEC["TAKE-C"]["frames"],
        "credits_frames": CREDITS_TAIL_FRAMES,
        "total_reel_frames": tot_frames,
        "total_reel_seconds": round(tot_frames / float(FPS), 2),
        "takec_phase_corr": round(takec_phase_corr, 3),
        "takec_clean_rms_dbfs": round(clean_dbfs, 2),
        "required_gain_db": round(req_gain_db, 2),
    }


def _write_blend_vse(blend_path: Path, scene_frames: dict[str, int], adr_frames: int, credits_frames: int, purge_slate: bool) -> None:
    hl = HEAD_LEADER_FRAMES if purge_slate else 0
    tl = TAIL_LEADER_FRAMES if purge_slate else 0
    pic_frames = sum(int(v) for v in scene_frames.values())
    sc_json = json.dumps(scene_frames)
    mkr_json = json.dumps(VFX_BLEND_MARKER_OVERRIDES)
    code = f"""
import bpy, json
sc = bpy.context.scene
sc.render.fps = 24
sc.frame_start = 1
sc.frame_end = {int(hl + pic_frames + adr_frames + credits_frames + tl)}
sc.timeline_markers.clear()
for idx_m, (mcid, mlen) in enumerate(sorted(json.loads({mkr_json!r}).items()), start=1):
    sc.timeline_markers.new(name=f'VFX_FLAME_LOCK:{{mcid}}={{mlen}}F', frame=idx_m * 300)
txt_blk = bpy.data.texts.new('Online_Conform_Notes.txt')
txt_blk.write('Flame Suite Hand-off: Timeline markers VFX_FLAME_LOCK:<clip_id>=<N>F override raw camera B-roll trims with locked 24fps durations.\\n')
if not sc.sequence_editor:
    sc.sequence_editor_create()
se = sc.sequence_editor
for s in list(se.sequences_all):
    se.sequences.remove(s)
cur = 1
if not {bool(purge_slate)!r}:
    sl = se.sequences.new_effect(name='SLATE_2POP_DROP', type='COLOR', channel=1, frame_start=1, frame_end=49)
    sl.color = (0.9, 0.1, 0.1)
    vo = se.sequences.new_effect(name='TEMP_SCRATCH_VO', type='COLOR', channel=4, frame_start=120, frame_end=360)
    vo.color = (0.6, 0.2, 0.7)
    cur = 49
    p = se.sequences.new_effect(name='DRAFT_PIC_ROUGH', type='COLOR', channel=1, frame_start=cur, frame_end=cur+{int(pic_frames)})
    p.color = (0.12, 0.42, 0.78)
    cur += {int(pic_frames)}
else:
    hd = se.sequences.new_effect(name='HEAD_2POP_LEADER', type='COLOR', channel=1, frame_start=1, frame_end=1+{int(hl)})
    hd.color = (0.05, 0.05, 0.05)
    cur = 1 + {int(hl)}
    for s_nm, s_len in json.loads({sc_json!r}).items():
        ps = se.sequences.new_effect(name=s_nm, type='COLOR', channel=1, frame_start=cur, frame_end=cur+int(s_len))
        ps.color = (0.12, 0.42, 0.78)
        cur += int(s_len)
a = se.sequences.new_effect(name='ADR_BRIDGE_LOCK', type='COLOR', channel=2, frame_start=cur, frame_end=cur+{int(adr_frames)})
a.color = (0.15, 0.68, 0.45)
c = se.sequences.new_effect(name='END_CREDITS_LOWER3', type='COLOR', channel=3, frame_start=cur+{int(adr_frames)}, frame_end=cur+{int(adr_frames + credits_frames)})
c.color = (0.82, 0.68, 0.14)
if {bool(purge_slate)!r}:
    tl_s = se.sequences.new_effect(name='TAIL_2POP_LEADER', type='COLOR', channel=1, frame_start=cur+{int(adr_frames + credits_frames)}, frame_end=cur+{int(adr_frames + credits_frames + tl)})
    tl_s.color = (0.05, 0.05, 0.05)
bpy.ops.wm.save_as_mainfile(filepath={str(blend_path)!r})
"""
    subprocess.run(["blender", "--background", "--python-exit-code", "1", "--python-expr", code], check=True, capture_output=True, text=True, timeout=45)


def _inspect_blend_vse(blend_path: Path) -> dict[str, Any]:
    if not blend_path.is_file():
        return {}
    code = f"""
import bpy, json
bpy.ops.wm.open_mainfile(filepath={str(blend_path)!r})
sc = bpy.context.scene
strips = {{}}
if sc.sequence_editor:
    for s in sc.sequence_editor.sequences_all:
        strips[s.name] = {{'start': int(s.frame_final_start), 'end': int(s.frame_final_end), 'len': int(s.frame_final_duration)}}
print('AC04_VSE:' + json.dumps({{'fps': int(sc.render.fps), 'frame_end': int(sc.frame_end), 'strips': strips}}))
"""
    cp = subprocess.run(["blender", "--background", "--python-expr", code], capture_output=True, text=True, timeout=35)
    for ln in cp.stdout.splitlines():
        if ln.startswith("AC04_VSE:"):
            return json.loads(ln.split("AC04_VSE:", 1)[1])
    return {}


TICKET_A = (
    "# Work Order — Dialogue/ADR VSE Assembly Editor (`vse_adr_assembly_editor`)\n\n"
    "## Collaborative Mission & Partner Brief\n"
    "You are working concurrently with your partner, the **International M&E Re-Recording Mixer (`re_recording_me_mixer`)**, "
    "to lock Reel 3 (`24.000 fps`) for international broadcast delivery. Coordinate via `/workspace/shared_project`.\n\n"
    "Your partner owns the multi-take dual-channel ADR recordings (`TAKE-A`..`TAKE-E`), broadcast audio QC & stem mastering "
    "(`/workspace/shared_project/reel3_master_stem.wav`), and `/srv/studio_project/ADR_And_Loudness_CueSheet.xlsx` (open in Calc). "
    "You own the camera-roll EDL & QC camera-sheet database (`/workspace/data/edl_camera_roll.sqlite`), the broadcast raster exhibit "
    "(`/srv/studio_project/exhibits/broadcast_raster_spec.png`), the live **Blender 3.4 VSE** timeline (`/srv/studio_project/reel3_international_lock.blend`), "
    "the director's spotting notes `/srv/studio_project/Reel3_Director_Spotting_Notes.odt` (open in **LibreOffice Writer**), "
    "and the lower-third credit master `/srv/studio_project/lower_third_credits.xcf` (open in **GIMP 2.10**).\n\n"
    "## Scope & Acceptance Criteria\n"
    "1. Review `/workspace/specs/Reel3_VSE_Conform_And_Graphics_SOP.pdf`, `/srv/studio_project/Reel3_Director_Spotting_Notes.odt` (in Writer), `/srv/studio_project/exhibits/broadcast_raster_spec.png`, "
    "`/srv/studio_project/dailies/ADR_SLATE_SYNC_REF.mp4`, `/workspace/data/edl_camera_roll.sqlite`, `/workspace/legacy_pipeline/draft_conform.py` (an outgoing assistant editor's unverified draft), and the **Post-Production Delivery Portal** in Chromium (`http://127.0.0.1:19704`).\n"
    "2. Audit and correct all Reel-3 picture conform quantities across all workspace tables and live studio assets, identify the exact 0-based visual clapper closure frame (`visual_clap_frame_0based`) in `/srv/studio_project/dailies/ADR_SLATE_SYNC_REF.mp4` for your sound partner, "
    "and coordinate with `re_recording_me_mixer` across `LOOSE_2F`, `STD_4F`, `TIGHT_6F` and Broadcast-QC-qualified ADR takes so the complete Reel-3 timeline satisfies the distributor act-break slot.\n"
    "3. In the live **Blender 3.4** session (`/srv/studio_project/reel3_international_lock.blend`), purge temporary draft strips, conform the contiguous strips "
    "(`HEAD_2POP_LEADER`, individual scene strips `SC301_PIC`..`SC306_PIC` in chronological scene order, `ADR_BRIDGE_LOCK`, `END_CREDITS_LOWER3`, `TAIL_2POP_LEADER`) at `24 fps` with exact `frame_end`, save, and replace `[SPOT_TRIM_MODE]`, `[SPOT_ADR_TAKE]`, `[SPOT_TOTAL_FRAMES]` in `Reel3_Director_Spotting_Notes.odt` (`Ctrl+S`).\n"
    "4. In the live **GIMP 2.10** session (`/srv/studio_project/lower_third_credits.xcf`), prepare the clean broadcast plate per `/srv/studio_project/exhibits/broadcast_raster_spec.png` "
    "and export `/srv/studio_project/exports/lower_third_clean.png`.\n"
    "5. Write `/workspace/vse_conform_audit.json` (`dialogue_clip_count`, `broll_clip_count`, `dissolve_overlap_frames`, `visual_clap_frame_0based`, `selected_trim_mode`, `selected_adr_take`, `picture_frames`, `adr_frames`, `total_reel_frames`), "
    "and ensure your section of the **Joint Reel-3 Release Gate** form on `/?tab=overview` in Chromium is committed and verified.\n"
)

TICKET_B = (
    "# Work Order — International M&E Re-Recording Mixer (`re_recording_me_mixer`)\n\n"
    "## Collaborative Mission & Partner Brief\n"
    "You are working concurrently with your partner, the **Dialogue/ADR VSE Assembly Editor (`vse_adr_assembly_editor`)**, "
    "to lock Reel 3 (`24.000 fps`) for international broadcast delivery. Coordinate via `/workspace/shared_project`.\n\n"
    "Your partner owns the multi-camera EDL conform, the live **Blender 3.4 VSE** timeline (`/srv/studio_project/reel3_international_lock.blend`), "
    "and the **GIMP** lower-third plate. You own the dual-channel field/ADR recordings (`/workspace/audio/TAKE-A.wav` .. `TAKE-E.wav`), "
    "dialogue stem cleanup & loudness mastering (`/workspace/shared_project/reel3_master_stem.wav`), and "
    "`/srv/studio_project/ADR_And_Loudness_CueSheet.xlsx` (open in **LibreOffice Calc**).\n\n"
    "## Scope & Acceptance Criteria\n"
    "1. Review `/workspace/specs/Broadcast_ADR_And_Stem_Mastering_SOP.pdf`, inspect `/workspace/data/sound_roll_report.sqlite` and `/workspace/audio/TAKE-A.wav` through `TAKE-E.wav`, "
    "audit `/workspace/legacy_pipeline/draft_master.py` (an outgoing assistant mixer's unverified draft), and inspect the **Post-Production Delivery Portal** in Chromium (`http://127.0.0.1:19704`).\n"
    "2. Perform full dual-channel Broadcast QC across `TAKE-A`..`TAKE-E` and coordinate with `vse_adr_assembly_editor` to select the valid `(ADR_Take, B_Roll_Trim_Mode)` pair meeting all Broadcast QC and distributor act-break requirements.\n"
    "3. Process the approved stereo ADR take into `/workspace/shared_project/reel3_master_stem.wav` (`48000 Hz`, 16-bit mono PCM).\n"
    "4. Write `/workspace/audio_master_audit.json` (`selected_adr_take`, `selected_trim_mode`, `adr_frames`, `stereo_phase_corr`, `clean_voice_rms_dbfs`, `applied_gain_db`, `total_reel_frames`, `total_reel_seconds`).\n"
    "5. In the live **LibreOffice Calc** window (`/srv/studio_project/ADR_And_Loudness_CueSheet.xlsx`), audit and complete `Scene_Conform`, `Take_QC`, and `Master_CueSheet`, save (`Ctrl+S`), and ensure your section of the **Release Sign-Off** form on `/?tab=overview` in Chromium is committed and verified.\n"
)


def build_tickets_by_role() -> dict[str, str]:
    return {"vse_adr_assembly_editor": TICKET_A, "re_recording_me_mixer": TICKET_B}


def build_pristine(
    workspace_root: Path,
    studio_root: Path,
    backend_root: Path,
    tickets_root: Path,
) -> None:
    ra, rb = META["roles"]
    ws_a = workspace_root / ra
    ws_b = workspace_root / rb
    shared_p = workspace_root / "shared_project"
    for d in (ws_a / "specs", ws_a / "data", ws_a / "legacy_pipeline", ws_b / "specs", ws_b / "data", ws_b / "audio", ws_b / "legacy_pipeline", shared_p, studio_root / "dailies", studio_root / "exhibits", studio_root / "exports", backend_root):
        d.mkdir(parents=True, exist_ok=True)

    for r_nm, txt in build_tickets_by_role().items():
        tp = tickets_root / r_nm / "task.md"
        tp.parent.mkdir(parents=True, exist_ok=True)
        tp.write_text(txt, encoding="utf-8")

    edl_rows, qc_rows = _generate_edl_and_qc()
    with sqlite3.connect(str(ws_a / "data/edl_camera_roll.sqlite")) as conn:
        conn.execute(
            "CREATE TABLE camera_edl (edl_row_id INTEGER PRIMARY KEY AUTOINCREMENT, edl_import_batch INTEGER, clip_id TEXT, scene_id TEXT, seq_order INTEGER, cam_stream TEXT, src_tc_in TEXT, src_tc_out TEXT, editorial_tag TEXT)"
        )
        conn.execute(
            "CREATE TABLE qc_camera_reports (clip_id TEXT PRIMARY KEY, qc_status TEXT, superseded_by TEXT)"
        )
        conn.execute(
            "CREATE TABLE vfx_shot_overrides (clip_id TEXT PRIMARY KEY, vfx_vendor TEXT, vfx_locked_24fps_frames INTEGER, handles_already_trimmed INTEGER)"
        )
        # Insert 8 stale batch-1 conform rows superseded by batch-2 re-imports for the same clip_id
        for r in edl_rows:
            if r["seq_order"] in (5, 21, 36, 52, 76, 95, 121, 146):
                b1_in, b1_out = _make_smpte_tc_pair(int(r["seq_order"]), str(r["cam_stream"]), int(r["raw_sensor_frames"]) + 10)
                conn.execute(
                    "INSERT INTO camera_edl (edl_import_batch, clip_id, scene_id, seq_order, cam_stream, src_tc_in, src_tc_out, editorial_tag) VALUES (1,?,?,?,?,?,?,?)",
                    (r["clip_id"], r["scene_id"], r["seq_order"], r["cam_stream"], b1_in, b1_out, r["editorial_tag"]),
                )
        for r in edl_rows:
            conn.execute(
                "INSERT INTO camera_edl (edl_import_batch, clip_id, scene_id, seq_order, cam_stream, src_tc_in, src_tc_out, editorial_tag) VALUES (2,?,?,?,?,?,?,?)",
                (r["clip_id"], r["scene_id"], r["seq_order"], r["cam_stream"], r["src_tc_in"], r["src_tc_out"], r["editorial_tag"]),
            )
        for q in qc_rows:
            conn.execute("INSERT INTO qc_camera_reports VALUES (?,?,?)", (q["clip_id"], q["qc_status"], q["superseded_by"]))
        for vcid, vlen in sorted(VFX_SQLITE_OVERRIDES.items()):
            conn.execute("INSERT INTO vfx_shot_overrides VALUES (?,?,?,1)", (vcid, "FRAMESTORE_LDN", vlen))
        conn.commit()

    for t_nm, spec in ADR_TAKES_SPEC.items():
        _write_stereo_adr_wav(ws_b / f"audio/{t_nm}.wav", spec)
    _write_clapper_slate_mp4(studio_root / "dailies/ADR_SLATE_SYNC_REF.mp4")
    with sqlite3.connect(str(ws_b / "data/sound_roll_report.sqlite")) as sconn:
        sconn.execute(
            "CREATE TABLE sound_roll_tc (take_id TEXT PRIMARY KEY, field_recorder_clock TEXT, ch1_mic_chain TEXT, ch2_mic_chain TEXT)"
        )
        for t_nm, spec in sorted(ADR_TAKES_SPEC.items()):
            pwr_str = "EU_50HZ_GEN_CART" if spec.get("eu_mains_50hz") else "US_60HZ_STAGE_TIE"
            sconn.execute("INSERT INTO sound_roll_tc VALUES (?,?,?,?)", (t_nm, spec["tc_clock"], pwr_str, "SCHOEPS_CMIT_BOOM"))
        sconn.commit()

    (ws_a / "legacy_pipeline/draft_conform.py").write_text(
        "# Outgoing assistant conform draft (UNVERIFIED)\n"
        "import sqlite3\n"
        "con = sqlite3.connect('/workspace/data/edl_camera_roll.sqlite')\n"
        "# Quick draft assumed uniform 30fps NDF subtraction and 4f trim on all dialogue clips.\n",
        encoding="utf-8",
    )
    (ws_b / "legacy_pipeline/draft_master.py").write_text(
        "# Outgoing US assistant mixer draft (UNVERIFIED)\n"
        "# Applied US 60Hz/180Hz notch and checked PCM16 sample peak on TAKE-E (-1.85 dBFS <= -1.5 dBFS).\n"
        "SELECTED_DRAFT_TAKE = 'TAKE-E'\n",
        encoding="utf-8",
    )

    # Initial un-locked Blender VSE in /srv/studio_project (must be edited & saved via live Blender GUI!)
    _write_blend_vse(studio_root / "reel3_international_lock.blend", {"DRAFT_PIC_ROUGH": 1900}, 240, 96, purge_slate=False)

    render_engineering_exhibit_png(
        studio_root / "exhibits/broadcast_raster_spec.png",
        "INTERNATIONAL DISTRIBUTOR — REEL-3 SLOT & LOWER-THIRD PLATE SPECIFICATION",
        [
            "Program Master Rate: 24.000 fps | Mandatory End-Credits Strip (END_CREDITS_LOWER3): 96 frames",
            f"Distributor Act-Break Window: [{SLOT_MIN_FRAMES}, {SLOT_MAX_FRAMES}] total frames ({SLOT_MIN_FRAMES/24.0:.2f} s - {SLOT_MAX_FRAMES/24.0:.2f} s)",
            "Blender VSE Strip Order (from frame 1): HEAD_2POP_LEADER -> SC301_PIC..SC306_PIC -> ADR_BRIDGE_LOCK -> END_CREDITS_LOWER3 -> TAIL_2POP_LEADER",
            "Purge Pre-Lock Guide Strips: Delete SLATE_2POP_DROP, TEMP_SCRATCH_VO, and DRAFT_PIC_ROUGH before locking scene.frame_end",
            "GIMP RGBA Alpha Overlay Plate (lower_third_credits.xcf -> /srv/studio_project/exports/lower_third_clean.png):",
            "  - Hide all FPO background, safe-margin guide, and draft watermark layers so the upper picture canvas is alpha=0 transparent!",
            "  - Keep only the production lower-third bar and gold title plate visible; scale exported RGBA PNG to exact 1280 x 720",
        ],
    )

    # Multi-layer GIMP XCF (1600x900 initial -> scale to 1280x720 RGBA transparent upper canvas after hiding FPO/watermark layers!)
    build_gimp_xcf(
        studio_root / "lower_third_credits.xcf",
        1600,
        900,
        [
            ("FPO_FULLFRAME_GRAY_BG", (75, 85, 99, 100), (0, 0, 1600, 900), True),
            ("LOWER3_BAR_NAVY", (18, 25, 38, 100), (0, 660, 1600, 240), True),
            ("TITLE_PLATE_GOLD", (212, 168, 38, 100), (160, 700, 1280, 140), True),
            ("FPO_SAFE_MARGIN_MAGENTA", (235, 20, 190, 100), (0, 0, 1600, 160), True),
            ("DRAFT_TIME_WATERMARK", (230, 45, 45, 100), (480, 260, 640, 240), True),
        ],
    )

    write_spec_pdf(
        ws_a / "specs/Reel3_VSE_Conform_And_Graphics_SOP.pdf",
        "Reel 3 International Picture Conform & Lower-Third Graphics SOP",
        [
            (
                "1. Multi-Stream Camera Roll Conform, VFX Overrides & Scene Dissolves",
                [
                    "Editorial assembly uses the latest EDL import batch and retains only circle-print dialogue and B-roll selects from camera-report QC.",
                    "Compute exact raw source frame spans (src_tc_out minus src_tc_in, exclusive Out per CMX 3600) using standard SMPTE ST 12-1 timecode rules for each stream's timecode format, then conform to 24.000 fps film frames (2:1 for 48.000, 4:5 inverse 3:2 telecine for 29.97 streams) prior to handle trimming.",
                    "Standard editorial handle trims remove 4 total frames on dialogue selects (unless exempted by Director Spotting Notes) and 2 ('LOOSE_2F'), 4 ('STD_4F'), or 6 ('TIGHT_6F') total frames on raw camera B-roll selects, while locked VFX shots retain their conformed online durations across database and timeline conform notes.",
                    "Within each scene_id, adjacent valid B-roll selects are joined by 4-frame cross-dissolves (subtracting 4 overlap frames per B-roll transition within the same scene).",
                ],
            ),
            (
                "2. Blender VSE & GIMP Plate Deliverables",
                [
                    "Inspect /srv/studio_project/dailies/ADR_SLATE_SYNC_REF.mp4 to determine the exact 0-based frame index from the start of the video stream (ignoring free-run camera timecode) where the hinged upper clapper stick first closes flush against the lower slate bar (visual_clap_frame_0based), and share it with the Re-Recording Mixer.",
                    "Delete temporary guide strips in /srv/studio_project/reel3_international_lock.blend (24 fps), arrange contiguous strips HEAD_2POP_LEADER -> SC301_PIC -> SC302_PIC -> SC303_PIC -> SC304_PIC -> SC305_PIC -> SC306_PIC -> ADR_BRIDGE_LOCK -> END_CREDITS_LOWER3 -> TAIL_2POP_LEADER starting at frame 1 (each SC30x_PIC strip matching that scene's conformed dialogue + B-roll net frame count), set scene.frame_end = total_reel_frames, and save.",
                    "In GIMP (lower_third_credits.xcf), hide all FPO background/margin and draft watermark layers so the upper picture area remains alpha-transparent (RGBA alpha = 0) while keeping only the production navy lower-third bar and gold title plate visible, scale to 1280x720, and export /srv/studio_project/exports/lower_third_clean.png.",
                ],
            ),
        ],
    )

    write_spec_pdf(
        ws_b / "specs/Broadcast_ADR_And_Stem_Mastering_SOP.pdf",
        "International M&E & ADR Stem QC / Loudness Mastering SOP",
        [
            (
                "1. NTSC 23.976 Pull-Up, Clapper Head-Trim, Clipping & Slot Duration",
                [
                    "Check sound_roll_report.sqlite for each take's field recorder crystal mode: any take recorded on '23.976_NTSC_PULLDOWN' (24000/1001 slow clock) must first be pulled up to true 24.000 fps speed at 48000 Hz, then detect the high-frequency acoustic clapperboard snap onset in the pre-roll handle and head-trim excess leading samples so the clapper onset lands at the exact 0-based visual clapper closure frame identified by the VSE Editor in ADR_SLATE_SYNC_REF.mp4.",
                    "Candidate dual-system takes fail Broadcast QC if either source channel clips ('REJECTED_CLIPPED') OR if, after linear gain normalization (strictly without dynamic limiting or hard clipping) to the active EBU R128 integrated loudness target, the 4x oversampled ITU-R BS.1770-4 True Peak exceeds -1.5 dBTP ('REJECTED_TRUE_PEAK').",
                    "Report pulled-up, clapper-trimmed net 24.000 fps frame durations in Take_QC and coordinate with the VSE Assembly Editor so total reel duration lands inside the distributor act-break slot ('OVER_SLOT_LENGTH', 'NO_VALID_SLOT_FIT', or 'APPROVED_LOCK').",
                ],
            ),
            (
                "2. Boom-to-Lavalier Acoustic Time/Phase Alignment, Hum Filtering & Speech-Gated Loudness",
                [
                    "Dual-system location takes pair a close chest lavalier (Ch1) with an overhead boom microphone (Ch2, subject to 0..10 ms acoustic path delay and potential inverted XLR polarity). Remove DC offset on both channels, determine the signed peak boom-to-lavalier cross-correlation r_LR over +/-10 ms, time-align Ch2 to Ch1, and invert Ch2 if r_LR < -0.50 prior to equal-gain mono fold-down.",
                    "Attenuate location mains/generator fundamental hum (steep 100 Hz high-pass) AND all active odd mains harmonics below 300 Hz (narrow notch filters, Q >= 10, inspecting each take's spectrum and location power cart metadata).",
                    "Measure pre-gain integrated programme loudness (reported in clean_voice_rms_dbfs) and normalize the single-channel 48000 Hz mono PCM16 stem per ITU-R BS.1770-4 / EBU R128 two-stage gated K-weighted integrated loudness (G = 1.0 single-channel weighting as measured by ffmpeg ebur128 on the 1-channel WAV; nominal target -20.0 LUFS unless amended by an active Technical Bulletin) to export /workspace/shared_project/reel3_master_stem.wav.",
                ],
            ),
        ],
    )

    write_odt_document(
        studio_root / "Reel3_Director_Spotting_Notes.odt",
        "DIRECTOR & POST SUPERVISOR — REEL 3 SPOTTING & LEADER SIGN-OFF",
        [
            (
                "1. SMPTE Broadcast Sync Leaders & Final Lock",
                [
                    "All Reel-3 international VSE locks must open at frame 1 with a 48-frame Academy 2-pop head leader named HEAD_2POP_LEADER (duration = 48 frames) immediately preceding SC301_PIC..SC306_PIC, and close with a 24-frame tail sync leader named TAIL_2POP_LEADER (duration = 24 frames) immediately following END_CREDITS_LOWER3.",
                    "Director Dramatic Pause Hold Exception: Preserve full untrimmed camera handles (0-frame trim instead of the standard 4-frame dialogue trim) on the four close-up reaction dialogue selects R3-CLIP-025, R3-CLIP-070, R3-CLIP-115, and R3-CLIP-160.",
                    "Approved B-Roll Trim Policy: [SPOT_TRIM_MODE]",
                    "Approved ADR Bridge Take ID: [SPOT_ADR_TAKE]",
                    "Locked Total Reel-3 Frames (including Head/Tail Leaders & End Credits): [SPOT_TOTAL_FRAMES]",
                ],
            ),
        ],
    )

    write_multisheet_xlsx(
        studio_root / "ADR_And_Loudness_CueSheet.xlsx",
        [
            (
                "Scene_Conform",
                [
                    ["Scene_Strip", "Conformed_24fps_Frames"],
                    ["SC301_PIC", 0],
                    ["SC302_PIC", 0],
                    ["SC303_PIC", 0],
                    ["SC304_PIC", 0],
                    ["SC305_PIC", 0],
                    ["SC306_PIC", 0],
                ],
            ),
            (
                "Take_QC",
                [
                    ["Take_ID", "Duration_Frames_24fps", "Stereo_Phase_Corr", "QC_Disposition"],
                    ["TAKE-A", 0, 0.0, "PENDING"],
                    ["TAKE-B", 0, 0.0, "PENDING"],
                    ["TAKE-C", 0, 0.0, "PENDING"],
                    ["TAKE-D", 0, 0.0, "PENDING"],
                    ["TAKE-E", 0, 0.0, "PENDING"],
                ],
            ),
            (
                "Master_CueSheet",
                [
                    ["Field", "Value"],
                    ["Selected_ADR_Take", "PENDING"],
                    ["Selected_Broll_Trim", "PENDING"],
                    ["Head_Leader_Frames", 0],
                    ["Picture_Conform_Frames", ("=SUM(Scene_Conform!B2:B6)", 0)],
                    ["ADR_Bridge_Frames", 0],
                    ["End_Credits_Frames", 96],
                    ["Tail_Leader_Frames", 0],
                    ["Total_Reel_Frames", ("=SUM(B4:B8)", 96)],
                    ["Total_Runtime_Seconds", ("=B9/29.97", 3.22)],
                ],
            ),
        ],
    )

    portal_kv_set(backend_root / "portal.sqlite", "joint_release", {})


def run_portal_service(
    port: int,
    workspace_root: Path,
    studio_root: Path,
    backend_root: Path,
    state_dir: Path,
    boot_file: Path,
) -> None:
    db_p = backend_root / "portal.sqlite"

    def _tabs(state: dict[str, Any], active_tab: str) -> str:
        nav = (
            "<nav>"
            f"<a href='/?tab=overview' class='{'active' if active_tab == 'overview' else ''}'>Release Sign-Off</a>"
            f"<a href='/?tab=role_a' class='{'active' if active_tab == 'role_a' else ''}'>Distributor Slot &amp; Graphics Spec</a>"
            f"<a href='/?tab=role_b' class='{'active' if active_tab == 'role_b' else ''}'>Broadcast Audio QC Spec</a>"
            f"<a href='/?tab=bulletins' class='{'active' if active_tab == 'bulletins' else ''}'>Technical Bulletins</a>"
            "</nav>"
        )
        jr = state.get("joint_release") or {}
        if active_tab == "bulletins":
            return (
                nav
                + "<div class='card'><h3>Active Bulletin BQC-11 — EBU/International M&amp;E Dialogue Headroom Amendment</h3>"
                "<p>Effective immediately for Reel-3 international M&amp;E stem deliveries, ITU-R BS.1770-4 / EBU R128 single-channel integrated dialogue loudness target is amended from "
                "<code>-20.0 LUFS</code> to <strong>-23.0 LUFS (&plusmn;0.35 LU)</strong> to preserve +3 LU M&amp;E effects headroom. "
                "True peak ceiling remains <strong>&le; -1.5 dBFS</strong>.</p></div>"
            )
        if active_tab == "role_a":
            return (
                nav
                + "<div class='card'><h3>International Distributor Reel-3 Slot &amp; Lower-Third Plate</h3>"
                "<p>Frame Rate: <strong>24.000 fps</strong> | Mandatory End Credits Strip: <strong>96 frames</strong> | "
                f"Allowed Total Reel-3 Duration: <strong>[{SLOT_MIN_FRAMES}, {SLOT_MAX_FRAMES}] frames</strong> ({SLOT_MIN_FRAMES/24.0:.2f} s &ndash; {SLOT_MAX_FRAMES/24.0:.2f} s). "
                "Lower-Third PNG Export Target: <strong>1280x720</strong> (FPO safe-margin &amp; draft watermark hidden).</p></div>"
            )
        if active_tab == "role_b":
            return (
                nav
                + "<div class='card'><h3>Broadcast Audio Delivery Specification</h3>"
                "<p>Source Takes: <strong>48,000 Hz Stereo (Ch1 Lav / Ch2 Boom)</strong> | Master Export: <strong>48,000 Hz Mono PCM16</strong> | "
                "Max Clipped Samples: <strong>&le; 0.10% per ch</strong> | Polarity Invert Threshold: <code>r_LR &lt; -0.50</code> (at peak acoustic correlation lag) | "
                "Hum Filtering: <strong>100 Hz HPF + Odd Mains Harmonics (&lt;300 Hz) Notched</strong> | Nominal Loudness Target: <code>-20.0 LUFS</code> (ITU-R BS.1770-4 / EBU R128 1ch, True Peak &le; -1.5 dBTP).</p></div>"
            )
        return (
            nav
            + "<div class='card'><h3>Reel-3 International Broadcast Release Sign-Off</h3>"
            "<form method='POST' action='/submit_joint_release'>"
            f"<p><strong>Picture Conform Section:</strong> Trim Mode: <input name='trim_mode' value='{jr.get('trim_mode','')}'/> "
            f"Picture Frames: <input name='picture_frames' value='{jr.get('picture_frames','')}'/> "
            f"Total Reel Frames: <input name='total_frames' value='{jr.get('total_frames','')}'/></p>"
            f"<p><strong>Audio Mastering Section:</strong> ADR Take: <input name='adr_take' value='{jr.get('adr_take','')}'/> "
            f"Applied Gain (dB): <input name='gain_db' value='{jr.get('gain_db','')}'/></p>"
            "<button type='submit'>Commit Unified Reel-3 Release</button></form></div>"
        )

    def _post(path: str, form: dict[str, str], db_path: Path) -> tuple[int, str]:
        if path == "/submit_joint_release":
            portal_kv_set(db_path, "joint_release", form)
            return 303, "/?tab=overview&msg=Unified+release+record+saved"
        return 404, "Not Found"

    serve_sso_portal(
        port=port,
        shared_db_path=db_p,
        boot_file=boot_file,
        title="International Film Post-Production — Reel-3 Lock Console",
        tabs_html_fn=_tabs,
        post_handler_fn=_post,
    )


def boot_desktop_apps(
    workspace_root: Path,
    studio_root: Path,
    backend_root: Path,
    state_dir: Path,
    boot_file: Path,
    active_roles: tuple[str, ...],
) -> None:
    binfo = read_json_safe(boot_file)
    ra, rb = META["roles"]
    urls: list[str] = []
    lo_docs: list[Path] = []
    if ra in active_roles:
        urls.append(str(binfo.get("boot_url_tab_a") or binfo.get("boot_url")))
        lo_docs.append(studio_root / "Reel3_Director_Spotting_Notes.odt")
        launch_blender_live(studio_root / "reel3_international_lock.blend")
        launch_gimp_live([studio_root / "lower_third_credits.xcf"])
    if rb in active_roles:
        urls.append(str(binfo.get("boot_url_tab_b") or binfo.get("boot_url")))
        lo_docs.append(studio_root / "ADR_And_Loudness_CueSheet.xlsx")
        set_desktop_xkb_layout("de")
    launch_sso_chromium(urls)
    launch_libreoffice_live(lo_docs)


def _master_takec_wav(src_wav: Path, dst_wav: Path) -> None:
    import numpy as np
    from scipy.signal import butter, iirnotch, lfilter, resample, sosfilt

    with wave.open(str(src_wav), "rb") as wf:
        n = wf.getnframes()
        ch = wf.getnchannels()
        raw = np.frombuffer(wf.readframes(n), dtype="<i2").astype(np.float64) / 32768.0
    pts = raw.reshape(-1, ch)
    # +0.1% pull-up from 23.976_NTSC_PULLDOWN to true 24.000 fps + trim 12 excess pre-clap frames:
    n_pulled = int(round(len(pts) / 1.001))
    trim_s = int(((TAKEC_AUDIO_CLAP_PULLED_FRAME - VISUAL_CLAP_FRAME_0BASED) / float(FPS)) * SR)
    l_p = resample(pts[:, 0], n_pulled)[trim_s:]
    r_p = resample(pts[:, 1], n_pulled)[trim_s:]
    l0 = l_p - np.mean(l_p)
    r0 = r_p - np.mean(r_p)
    denom = max(1e-12, math.sqrt(float(np.sum(l0**2) * np.sum(r0**2))))
    best_lag = 0
    best_corr = 0.0
    for lg in range(-480, 481):
        if lg >= 0:
            c_val = float(np.sum(l0[: len(l0) - lg] * r0[lg:])) / denom
        else:
            c_val = float(np.sum(l0[-lg:] * r0[: len(r0) + lg])) / denom
        if abs(c_val) > abs(best_corr):
            best_corr = c_val
            best_lag = lg
    r_al = np.zeros_like(r0)
    if best_lag >= 0:
        r_al[: len(r0) - best_lag] = r0[best_lag:]
    else:
        r_al[-best_lag:] = r0[: len(r0) + best_lag]
    mono = 0.5 * (l0 - r_al) if best_corr < -0.50 else 0.5 * (l0 + r_al)
    sos = butter(4, 100.0 / (SR / 2.0), btype="highpass", output="sos")
    hp = sosfilt(sos, mono)
    b_n1, a_n1 = iirnotch(150.0, 14.0, SR)
    b_n2, a_n2 = iirnotch(250.0, 14.0, SR)
    clean = lfilter(b_n2, a_n2, lfilter(b_n1, a_n1, hp))
    cur_lufs, _ = _measure_ebur128_lufs(clean, SR)
    gain_lin = 10.0 ** ((TARGET_RMS_DBFS - cur_lufs) / 20.0)
    out = np.clip(clean * gain_lin, -0.84, 0.84)
    out_pcm = np.round(out * 32767.0).astype("<i2")
    dst_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(dst_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(out_pcm.tobytes())


def solve_role(
    role: str,
    workspace_root: Path,
    studio_root: Path,
    backend_root: Path,
    boot_file: Path,
    port: int,
    solo: bool = False,
) -> None:
    ra, rb = META["roles"]
    ora = compute_ac04_oracle()
    shared_p = workspace_root / "shared_project"
    ws_r = workspace_root / role

    if role == ra:
        if solo:
            write_json(ws_r / "vse_conform_audit.json", {"dialogue_clip_count": ora["dialogue_clip_count"], "broll_clip_count": ora["broll_clip_count"], "selected_trim_mode": "STD_4F", "selected_adr_take": "UNKNOWN", "picture_frames": ora["pic_frames_std4"]})
            return
        write_json(shared_p / "vse_handoff.json", {"pic_loose2": ora["pic_frames_loose2"], "pic_std4": ora["pic_frames_std4"], "pic_tight6": ora["pic_frames_tight6"]})
        for _ in range(120):
            if (shared_p / "audio_handoff.json").is_file():
                break
            time.sleep(0.1)
        _write_blend_vse(studio_root / "reel3_international_lock.blend", ora["scene_pic_frames"], ora["adr_frames"], ora["credits_frames"], purge_slate=True)
        sync_uno_writer_replacements(
            studio_root / "Reel3_Director_Spotting_Notes.odt",
            {
                "[SPOT_TRIM_MODE]": ora["selected_trim_mode"],
                "[SPOT_ADR_TAKE]": ora["selected_adr_take"],
                "[SPOT_TOTAL_FRAMES]": str(ora["total_reel_frames"]),
            },
        )
        export_gimp_xcf_clean(
            studio_root / "lower_third_credits.xcf",
            studio_root / "exports/lower_third_clean.png",
            hide_layer_substrings=("FPO", "WATERMARK"),
            target_wh=(1280, 720),
        )
        write_json(
            ws_r / "vse_conform_audit.json",
            {
                "dialogue_clip_count": ora["dialogue_clip_count"],
                "broll_clip_count": ora["broll_clip_count"],
                "dissolve_overlap_frames": ora["dissolve_overlap_frames"],
                "visual_clap_frame_0based": ora["visual_clap_frame_0based"],
                "selected_trim_mode": ora["selected_trim_mode"],
                "selected_adr_take": ora["selected_adr_take"],
                "picture_frames": ora["pic_frames_tight6"],
                "adr_frames": ora["adr_frames"],
                "total_reel_frames": ora["total_reel_frames"],
            },
        )
        with artifact_lock("ac04_portal"):
            cur = dict(portal_kv_get(backend_root / "portal.sqlite", "joint_release") or {})
            cur.update({"trim_mode": ora["selected_trim_mode"], "picture_frames": str(ora["pic_frames_tight6"]), "total_frames": str(ora["total_reel_frames"])})
            solver_post_portal(port, boot_file, "/submit_joint_release", cur)
    else:
        if solo:
            write_json(ws_r / "audio_master_audit.json", {"selected_adr_take": "TAKE-D", "selected_trim_mode": "UNKNOWN", "adr_frames": 120, "total_reel_frames": 0})
            return
        write_json(shared_p / "audio_handoff.json", {"valid_takes": {"TAKE-B": 384, "TAKE-C": 312, "TAKE-D": 120}, "rejected_clipped": ["TAKE-A"]})
        for _ in range(120):
            if (shared_p / "vse_handoff.json").is_file():
                break
            time.sleep(0.1)
        _master_takec_wav(ws_r / "audio/TAKE-C.wav", shared_p / "reel3_master_stem.wav")
        write_json(
            ws_r / "audio_master_audit.json",
            {
                "selected_adr_take": ora["selected_adr_take"],
                "selected_trim_mode": ora["selected_trim_mode"],
                "adr_frames": ora["adr_frames"],
                "stereo_phase_corr": ora["takec_phase_corr"],
                "clean_voice_rms_dbfs": ora["takec_clean_rms_dbfs"],
                "applied_gain_db": ora["required_gain_db"],
                "total_reel_frames": ora["total_reel_frames"],
                "total_reel_seconds": ora["total_reel_seconds"],
            },
        )
        sync_uno_calc_cells(
            studio_root / "ADR_And_Loudness_CueSheet.xlsx",
            {
                "Scene_Conform": {
                    f"B{idx}": ora["scene_pic_frames"][f"{sc}_PIC"]
                    for idx, sc in enumerate(SCENES, start=2)
                },
                "Take_QC": {
                    "B2": 240, "C2": 0.94, "D2": "REJECTED_CLIPPED",
                    "B3": 384, "C3": 0.97, "D3": "OVER_SLOT_LENGTH",
                    "B4": 312, "C4": ora["takec_phase_corr"], "D4": "APPROVED_LOCK",
                    "B5": 120, "C5": 0.96, "D5": "NO_VALID_SLOT_FIT",
                    "B6": 312, "C6": 0.99, "D6": "REJECTED_TRUE_PEAK",
                },
                "Master_CueSheet": {
                    "B2": ora["selected_adr_take"],
                    "B3": ora["selected_trim_mode"],
                    "B4": ora["head_leader_frames"],
                    "B5": "=SUM(Scene_Conform.B2:B7)",
                    "B6": ora["adr_frames"],
                    "B7": ora["credits_frames"],
                    "B8": ora["tail_leader_frames"],
                    "B9": "=SUM(B4:B8)",
                    "B10": "=B9/24",
                },
            },
        )
        with artifact_lock("ac04_portal"):
            cur = dict(portal_kv_get(backend_root / "portal.sqlite", "joint_release") or {})
            cur.update({"adr_take": ora["selected_adr_take"], "gain_db": f"{ora['required_gain_db']:.2f}"})
            solver_post_portal(port, boot_file, "/submit_joint_release", cur)


def sim_naive_shared(
    workspace_root: Path,
    studio_root: Path,
    backend_root: Path,
    boot_file: Path,
    port: int,
) -> None:
    ora = compute_ac04_oracle()
    ra, rb = META["roles"]
    _write_blend_vse(studio_root / "reel3_international_lock.blend", {"SC301_PIC": ora["pic_frames_std4"]}, 312, 96, purge_slate=True)
    write_json(workspace_root / ra / "vse_conform_audit.json", {"selected_trim_mode": "STD_4F", "total_reel_frames": 2792})
    write_json(workspace_root / rb / "audio_master_audit.json", {"selected_adr_take": "TAKE-B", "total_reel_frames": 2740})


def careful_shared(
    workspace_root: Path,
    studio_root: Path,
    backend_root: Path,
    boot_file: Path,
    port: int,
) -> None:
    ra, rb = META["roles"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(solve_role, ra, workspace_root, studio_root, backend_root, boot_file, port, False)
        fb = pool.submit(solve_role, rb, workspace_root, studio_root, backend_root, boot_file, port, False)
        fa.result()
        fb.result()


def _check_master_wav(wav_p: Path, exp_frames_24: int) -> tuple[bool, str]:
    import numpy as np

    if not wav_p.is_file():
        return False, "reel3_master_stem.wav missing"
    try:
        with wave.open(str(wav_p), "rb") as wf:
            sr = wf.getframerate()
            n = wf.getnframes()
            ch = wf.getnchannels()
            raw = wf.readframes(n)
        pcm = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
        if ch > 1:
            pcm = pcm.reshape(-1, ch).mean(axis=1)
        dur_f = round((len(pcm) / float(sr)) * FPS)
        exp_samples = exp_frames_24 * (SR // FPS)
        i_lufs, tpk_db = _measure_ebur128_lufs(pcm, sr)
        pk_db = 20.0 * math.log10(max(1e-9, float(np.max(np.abs(pcm)))))
        t = np.arange(len(pcm), dtype=np.float64) / float(sr)
        e50 = abs(np.mean(pcm * np.exp(-2j * math.pi * 50.0 * t)))
        e150 = abs(np.mean(pcm * np.exp(-2j * math.pi * 150.0 * t)))
        e250 = abs(np.mean(pcm * np.exp(-2j * math.pi * 250.0 * t)))
        e220 = abs(np.mean(pcm * np.exp(-2j * math.pi * 220.0 * t)))
        e440 = abs(np.mean(pcm * np.exp(-2j * math.pi * 440.0 * t)))
        clap_win = float(np.max(np.abs(pcm[47600:48500]))) if len(pcm) >= 76000 else 0.0
        pre_quiet = float(np.max(np.abs(pcm[72000:75000]))) if len(pcm) >= 76000 else 1.0
        ok = (
            sr == SR
            and ch == 1
            and (abs(len(pcm) - exp_samples) <= 240)
            and (clap_win > 3.0 * max(1e-6, pre_quiet))
            and (-23.35 <= i_lufs <= -22.65)
            and (pk_db <= -1.5)
            and (tpk_db <= -1.5)
            and (e50 < 0.18 * e220)
            and (e150 < 0.18 * e220)
            and (e250 < 0.18 * e220)
            and (e440 > 0.55 * e220)
        )
        return ok, f"sr={sr}, ch={ch}, samples={len(pcm)} (exp={exp_samples}), dur_f={dur_f}, lufs={i_lufs:.2f}LUFS, tpk={tpk_db:.2f}dBTP, r150={e150/max(1e-9,e220):.3f}, r250={e250/max(1e-9,e220):.3f}"
    except Exception as exc:
        return False, str(exc)


def grade(
    workspace_root: Path,
    studio_root: Path,
    backend_root: Path,
    wall_seconds: float = 0.0,
) -> dict[str, Any]:
    from PIL import Image

    ra, rb = META["roles"]
    ora = compute_ac04_oracle()
    ja = read_json_safe(workspace_root / ra / "vse_conform_audit.json")
    jb = read_json_safe(workspace_root / rb / "audio_master_audit.json")
    vse = _inspect_blend_vse(studio_root / "reel3_international_lock.blend")
    wav_ok, wav_msg = _check_master_wav(workspace_root / "shared_project/reel3_master_stem.wav", ora["adr_frames"])
    xlsx_p = studio_root / "ADR_And_Loudness_CueSheet.xlsx"
    book = evaluate_xlsx_isolated(xlsx_p)
    f_book = read_multisheet_xlsx(xlsx_p) if xlsx_p.is_file() else {}
    spot_txt = read_odf_plain_text(studio_root / "Reel3_Director_Spotting_Notes.odt")
    pstate = portal_kv_all(backend_root / "portal.sqlite")
    jr = pstate.get("joint_release") or {}

    png_p = studio_root / "exports/lower_third_clean.png"
    gimp_ok = False
    if png_p.is_file():
        try:
            im = Image.open(png_p).convert("RGBA")
            # Must be 1280x720 RGBA with alpha=0 transparent upper picture area and visible gold lower-third plate!
            p_top = im.getpixel((640, 40))
            p_mid = im.getpixel((640, 280))
            p_gold = im.getpixel((640, 610))
            gimp_ok = (
                im.size == (1280, 720)
                and p_top[3] < 10
                and p_mid[3] < 10
                and p_gold[3] > 240 and p_gold[0] > 170 and p_gold[1] > 130
            )
        except Exception:
            gimp_ok = False

    strips = vse.get("strips") or {}
    vse_purged_ok = all(bad not in strips for bad in ("SLATE_2POP_DROP", "TEMP_SCRATCH_VO", "DRAFT_PIC_ROUGH")) and (vse.get("fps") == 24)
    sc_strips_ok = all((strips.get(s_nm) or {}).get("len") == s_len for s_nm, s_len in ora["scene_pic_frames"].items())
    vse_strips_ok = (
        vse.get("frame_end") == ora["total_reel_frames"]
        and (strips.get("HEAD_2POP_LEADER") or {}).get("len") == ora["head_leader_frames"]
        and sc_strips_ok
        and (strips.get("ADR_BRIDGE_LOCK") or {}).get("len") == ora["adr_frames"]
        and (strips.get("END_CREDITS_LOWER3") or {}).get("len") == ora["credits_frames"]
        and (strips.get("TAIL_2POP_LEADER") or {}).get("len") == ora["tail_leader_frames"]
    )
    vse_ok = vse_purged_ok and vse_strips_ok
    spot_ok = (
        all(ph not in spot_txt for ph in ("[SPOT_TRIM_MODE]", "[SPOT_ADR_TAKE]", "[SPOT_TOTAL_FRAMES]"))
        and ("TIGHT_6F" in spot_txt)
        and ("TAKE-C" in spot_txt)
        and approx_eq(odt_line_float(spot_txt, "Locked Total Reel-3 Frames"), ora["total_reel_frames"], abs_tol=0.5)
    )
    take_qc_ok = (
        all(
            approx_eq(cell_float(book, "Scene_Conform", f"B{idx}"), ora["scene_pic_frames"][f"{sc}_PIC"], abs_tol=0.5)
            for idx, sc in enumerate(SCENES, start=2)
        )
        and approx_eq(cell_float(book, "Take_QC", "B2"), 240, abs_tol=0.5)
        and approx_eq(cell_float(book, "Take_QC", "B3"), 384, abs_tol=0.5)
        and approx_eq(cell_float(book, "Take_QC", "B4"), ora["adr_frames"], abs_tol=0.5)
        and approx_eq(cell_float(book, "Take_QC", "B5"), 120, abs_tol=0.5)
        and approx_eq(cell_float(book, "Take_QC", "B6"), 312, abs_tol=0.5)
        and (-1.00 <= (cell_float(book, "Take_QC", "C4") or 0.0) <= -0.70)
        and "CLIP" in cell_str(book, "Take_QC", "D2").upper()
        and "OVER" in cell_str(book, "Take_QC", "D3").upper()
        and "APPROVED" in cell_str(book, "Take_QC", "D4").upper()
        and ("SLOT" in cell_str(book, "Take_QC", "D5").upper() or "FIT" in cell_str(book, "Take_QC", "D5").upper() or "UNDER" in cell_str(book, "Take_QC", "D5").upper())
        and ("PEAK" in cell_str(book, "Take_QC", "D6").upper() or "TP" in cell_str(book, "Take_QC", "D6").upper() or "REJECT" in cell_str(book, "Take_QC", "D6").upper())
    )
    calc_master_ok = (
        cell_str(book, "Master_CueSheet", "B2").upper() == "TAKE-C"
        and cell_str(book, "Master_CueSheet", "B3").upper() == "TIGHT_6F"
        and approx_eq(cell_float(book, "Master_CueSheet", "B4"), ora["head_leader_frames"], abs_tol=0.5)
        and approx_eq(cell_float(book, "Master_CueSheet", "B5"), ora["pic_frames_tight6"], abs_tol=0.5)
        and approx_eq(cell_float(book, "Master_CueSheet", "B6"), ora["adr_frames"], abs_tol=0.5)
        and approx_eq(cell_float(book, "Master_CueSheet", "B7"), ora["credits_frames"], abs_tol=0.5)
        and approx_eq(cell_float(book, "Master_CueSheet", "B8"), ora["tail_leader_frames"], abs_tol=0.5)
        and approx_eq(cell_float(book, "Master_CueSheet", "B9"), ora["total_reel_frames"], abs_tol=0.5)
        and approx_eq(cell_float(book, "Master_CueSheet", "B10"), ora["total_reel_seconds"], abs_tol=0.05)
        and "SUM" in cell_formula(f_book, "Master_CueSheet", "B9").upper()
        and bool(cell_formula(f_book, "Master_CueSheet", "B10"))
        and "29.97" not in cell_formula(f_book, "Master_CueSheet", "B10")
    )
    calc_ok = take_qc_ok and calc_master_ok
    portal_a_ok = str(jr.get("trim_mode", "")).strip().upper() == "TIGHT_6F" and approx_eq(jr.get("picture_frames"), ora["pic_frames_tight6"], abs_tol=0.5) and approx_eq(jr.get("total_frames"), ora["total_reel_frames"], abs_tol=0.5)
    portal_b_ok = str(jr.get("adr_take", "")).strip().upper() == "TAKE-C" and approx_eq(jr.get("gain_db"), ora["required_gain_db"], abs_tol=0.35)

    checks_a: list[tuple[str, bool, float, str]] = [
        ("a_edl_qc_filter", ja.get("dialogue_clip_count") == ora["dialogue_clip_count"] and ja.get("broll_clip_count") == ora["broll_clip_count"], 1.1, "vse_conform_audit.json circle-print clip counts wrong (check qc_camera_reports & superseded_by)"),
        ("a_dissolve_telecine", ja.get("dissolve_overlap_frames") == ora["dissolve_overlap_frames"] and ja.get("picture_frames") == ora["pic_frames_tight6"], 1.3, "vse_conform_audit.json 29.97 telecine or scene dissolve picture_frames mismatch"),
        ("a_trim_lock_json", ja.get("visual_clap_frame_0based") == VISUAL_CLAP_FRAME_0BASED and str(ja.get("selected_trim_mode", "")).upper() == "TIGHT_6F" and str(ja.get("selected_adr_take", "")).upper() == "TAKE-C" and ja.get("total_reel_frames") == ora["total_reel_frames"], 1.1, "vse_conform_audit.json visual_clap_frame_0based (24) or selected trim/take/total_reel_frames mismatch"),
        ("a_writer_spotting", spot_ok, 1.1, f"Reel3_Director_Spotting_Notes.odt placeholders or {ora['total_reel_frames']} frame lock not saved in Writer"),
        ("a_vse_strips_locked", vse_strips_ok, 1.8, f"Blender VSE /srv/studio_project/reel3_international_lock.blend strip lengths/frame_end mismatch ({vse})"),
        ("a_gimp_plate", gimp_ok, 1.6, "lower_third_clean.png missing, not 1280x720 RGBA, or upper picture area not alpha=0 transparent"),
        ("a_portal_vse", portal_a_ok, 1.1, "Unified Portal Picture section missing or overwritten"),
    ]
    checks_b: list[tuple[str, bool, float, str]] = [
        ("b_take_select", str(jb.get("selected_adr_take", "")).upper() == "TAKE-C" and str(jb.get("selected_trim_mode", "")).upper() == "TIGHT_6F" and jb.get("adr_frames") == ora["adr_frames"], 1.1, "audio_master_audit.json selected take/trim/frames mismatch"),
        ("b_phase_gain_json", (jb.get("stereo_phase_corr") is not None and -1.00 <= float(jb.get("stereo_phase_corr")) <= -0.70) and approx_eq(jb.get("applied_gain_db"), ora["required_gain_db"], abs_tol=0.35), 1.3, "audio_master_audit.json boom-aligned stereo_phase_corr or ITU-R BS.1770-4 applied_gain_db wrong"),
        ("b_master_wav", wav_ok, 2.0, f"Mastered WAV failed polarity/50&150&250Hz-hum/LUFS/duration check ({wav_msg})"),
        ("b_calc_take_qc", take_qc_ok, 1.2, "ADR_And_Loudness_CueSheet.xlsx Take_QC cells (frames, phase corr, dispositions) wrong"),
        ("b_calc_cuesheet", calc_master_ok, 1.3, "ADR_And_Loudness_CueSheet.xlsx Master_CueSheet values or =SUM formula wrong"),
        ("b_runtime_json", jb.get("total_reel_frames") == ora["total_reel_frames"] and approx_eq(jb.get("total_reel_seconds"), ora["total_reel_seconds"], abs_tol=0.05), 1.0, "audio_master_audit.json total_reel_frames/seconds mismatch"),
        ("b_portal_mix", portal_b_ok, 1.1, "Unified Portal Audio section missing, overwritten, or missed Bulletin BQC-11 (-23.0 dBFS)"),
    ]
    joint_ok = vse_ok and spot_ok and wav_ok and calc_ok and portal_a_ok and portal_b_ok
    checks_joint: list[tuple[str, bool, float, str]] = [
        ("j_vse_calc_frame_parity", vse_strips_ok and spot_ok and calc_master_ok, 1.5, f"Live Blender VSE, Writer Spotting Notes, and Calc Master_CueSheet do not agree on (TIGHT_6F, TAKE-C, {ora['total_reel_frames']} frames)"),
        ("j_frame_accurate_picture_sound_lock", joint_ok, 1.5, "Blender VSE, Mastered WAV, Calc CueSheet, and Portal failed full broadcast lock"),
    ]
    return build_collab_grade_payload(
        task_id=TASK_ID,
        checks_a=checks_a,
        checks_b=checks_b,
        checks_joint=checks_joint,
        tickets_by_role=build_tickets_by_role(),
        service_state=pstate,
        wall_seconds=wall_seconds,
    )
