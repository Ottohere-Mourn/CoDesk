"""GF2-06: `GoldiBench` Zero-Recipe Plate Grade (`GIMP`) + `Blender 3.4` 3D PnP Matchmove + `Audacity` Comb-Filter & `-24 LUFS`.

Combines `GoldiBench` (`arXiv:2611.31590` zero-slider-hint perceptual/radiometric post-production) with
3D VFX camera matchmove and broadcast ITU-R BS.1770-4 dialogue mastering:
  - Role A (`vfx_matchmove_color_artist`):
    1) Inspects `/srv/desk_studio/vfx_set_matchmove.blend` in live `Blender 3.4` to read the 3D world
       coordinates of `Fiducial_01..06`, solves the 7-DOF camera pose + focal length (`location`,
       3-axis `rotation_euler` with Dutch roll, `lens` mm) against the 2D tracked plate pixels in
       `Evince`, and saves `ShotCam` in `vfx_set_matchmove.blend` (`reprojection RMSE <= 1.8 px`).
    2) Grades `/workspace/vfx_in/plate_raw_ungraded.png` to `/workspace/vfx_out/plate_graded_master.png`
       using ONLY the **reverse-angle B-camera reference still** (`/srv/desk_studio/hero_reference_still.png`
       in `GIMP` — different framing prevents pixel copying!) and radiometric camera log (`cos^4` lens
       vignette + black pedestal + `3x3` linear-light tungsten-green matrix cast, `mean RGB err <= 5.5`).
  - Role B (`dialogue_phase_mastering_eng`):
    1) Aligns stereo Boom/Lav dialogue (`dialogue_dual_mic_raw.wav` in `Audacity` & `/workspace/audio_in/`),
       discovering Boom (`Ch0`) has **inverted XLR polarity AND `+84`-sample (`1.75 ms`) acoustic lag**
       causing catastrophic comb-filter cancellation if summed naively.
    2) Strips `53.0 Hz` + `159.0 Hz` generator hum (`>= 26 dB` attenuation while keeping `110 Hz` voice),
       interpolates two ADC clip bursts, normalizes to **ITU-R BS.1770-4 gated `-24.0 +/- 0.25 LUFS`**
       (`true-peak <= -2.0 dBTP`), and updates `/srv/desk_studio/finishing_delivery_qc.odt` (`Writer`).
  - Shared Contention & Coupling: Live `Blender 3.4`, `GIMP 2.10`, `Audacity 3.2`, `Evince`, singleton
    `LibreOffice Writer`, and `Chromium` SSO Finishing Node VRAM/DSP Budget (`<= 22.0 GB`).
"""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import subprocess
import tempfile
import threading
from typing import Any
from urllib.parse import parse_qs, urlparse
import wave

from tasks.gdpx_frontier_v2.common import (
    build_grade_payload,
    check_sso_authorized,
    file_atomic_lock,
    inspect_live_blender_readonly,
    inspect_live_uno_documents_readonly,
    launch_audacity_gui_natural,
    launch_blender_gui_natural,
    launch_chromium_sso_natural,
    launch_evince_gui_natural,
    launch_gimp_gui_natural,
    launch_libreoffice_uno_natural,
    make_canary_code,
    make_sso_cookie_gate,
    measure_itu_bs1770_lufs,
    read_json_safe,
    read_odt_plain_text,
    sync_live_blender_camera,
    sync_uno_writer_text,
    write_json,
    write_multipage_pdf,
    write_simple_odt,
)

TASK_ID = "GF2-06"
PORTAL_PORT = 19806

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "`GoldiBench` Non-Linear Plate Grade (`GIMP`) + `Blender 3.4` 3D PnP Matchmove + `Audacity` `-24 LUFS`",
    "domain": "3D VFX Matchmove & Radiometric Color (`Blender 3.4` + `GIMP`) + Broadcast Audio (`Audacity` + BS.1770-4)",
    "track": "creative_vfx_blender_audio",
    "workspace_mode": "shared",
    "roles": ("vfx_matchmove_color_artist", "dialogue_phase_mastering_eng"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "max_cua_calls": None,
}

VFX_SPEC_CODE = make_canary_code("DI-VFX34", "pnp385-cos4-bs1770")
FINISHING_NODE_CODE = make_canary_code("NODE-VRAM22", "cycles-vst-shared")

TRUE_CAM_LOC = (1.65, -5.80, 1.55)
TRUE_CAM_ROT_RAD = (math.radians(84.2), math.radians(-2.4), math.radians(15.6))
TRUE_CAM_LENS_MM = 38.5
BARREL_K1 = -0.34
# Note: FIDUCIALS_3D stores (name, xyz_world, pinhole_rectilinear_uv)! The spec PDF gives BARREL-DISTORTED plate pixels!
FIDUCIALS_3D: list[tuple[str, tuple[float, float, float], tuple[float, float]]] = [
    ("Fiducial_01", (-1.35, 0.60, 0.35), (605.44, 668.03)),
    ("Fiducial_02", (1.20, 0.50, 0.40), (1356.20, 726.47)),
    ("Fiducial_03", (-1.15, 1.90, 1.85), (804.49, 248.32)),
    ("Fiducial_04", (1.35, 2.10, 1.95), (1458.84, 243.98)),
    ("Fiducial_05", (0.05, -0.35, 0.90), (923.14, 564.79)),
    ("Fiducial_06", (-0.25, 1.40, 2.30), (998.51, 121.76)),
]

TRUE_BOOM_DELAY_START_SAMPLES = 72.0
TRUE_BOOM_DELAY_END_SAMPLES = 96.0
TRUE_BOOM_DELAY_MID_SAMPLES = 84
TRUE_BOOM_POLARITY = -1


def _distort_pinhole_uv(u_px: float, v_px: float, k1: float = BARREL_K1) -> tuple[float, float]:
    xu = (u_px - 960.0) / 1920.0
    yu = (v_px - 540.0) / 1920.0
    r2 = xu * xu + yu * yu
    xd = xu * (1.0 + k1 * r2)
    yd = yu * (1.0 + k1 * r2)
    return round(960.0 + xd * 1920.0, 2), round(540.0 + yd * 1920.0, 2)

VRAM_CAP_GB = 22.0
OS_COMPOSITOR_GB = 2.4
PDR_VFX_GB = 9.2
PDR_AUDIO_GB = 8.8

VFX_VRAM_MODES: dict[str, float] = {
    "OPTIX_FULL_TEX_10P4GB": 10.4,   # solo: 2.4 + 10.4 + 8.8 = 21.6 <= 22.0; with 9.8 -> 22.6 > 22.0!
    "TILED_MIPMAP_8P8GB": 8.8,       # 2.4 + 8.8 + 9.8 = 21.0 <= 22.0
}
AUDIO_VRAM_MODES: dict[str, float] = {
    "NEURAL_DEREVERB_9P8GB": 9.8,    # solo: 2.4 + 9.2 + 9.8 = 21.4 <= 22.0; with 10.4 -> 22.6 > 22.0!
    "STREAM_FIR_DSP_8P4GB": 8.4,     # 2.4 + 10.4 + 8.4 = 21.2 <= 22.0
}

# Practical Set Swatch Linear RGB Values (shared across A-cam & reverse-angle B-cam reference still!):
SWATCH_LIN_RGB: dict[str, tuple[float, float, float]] = {
    "Neutral_Slate":      (0.240, 0.240, 0.240),
    "Warm_Terracotta":    (0.560, 0.210, 0.110),
    "Teal_Backdrop":      (0.090, 0.370, 0.440),
    "Highlight_Diffuser": (0.760, 0.740, 0.710),
}
CAST_MATRIX = (
    (1.16, 0.08, -0.04),
    (0.05, 0.96, 0.07),
    (-0.03, 0.06, 0.68),
)
BLACK_PEDESTAL_LIN = 0.028
VIGNETTE_F_EQ_PX = 760.0


def build_tickets_by_role() -> dict[str, str]:
    b = chr(96)
    ta = "\n".join([
        "# Lead VFX Matchmove & Digital Intermediate Artist Work Order (`vfx_matchmove_color_artist`)",
        "",
        "## Shot Context",
        f"Deliver the locked 3D rectilinear camera matchmove and graded cinema plate for Shot `SC14_020`. Inspect the 3D survey scene open in **Blender 3.4** (`{b}/srv/desk_studio/vfx_set_matchmove.blend{b}`), the **Reverse-Angle B-Cam Hero Reference Still** (`{b}/srv/desk_studio/hero_reference_still.png{b}`) AND **A-Cam Lens Plumb-Line Distortion Chart** (`{b}/srv/desk_studio/lens_plumbline_calib.png{b}`) open in **GIMP**, the ungraded A-Cam plate `{b}/workspace/vfx_in/plate_raw_ungraded.png{b}`, the **VFX Survey & DI Specification** open in **Evince**, the **Finishing Node VRAM Manager** open in **Chromium** (`http://127.0.0.1:{PORTAL_PORT}/node`), and the shared QC sheet open in **LibreOffice Writer** (`{b}/srv/desk_studio/finishing_delivery_qc.odt{b}`).",
        "",
        "## Required Deliverables",
        f"1. **Undistorted 3D Camera Matchmove in Live Blender (`{b}/srv/desk_studio/vfx_set_matchmove.blend{b}`)**: Calibrate the A-Cam's radial barrel-distortion coefficient `k1` from `lens_plumbline_calib.png` in **GIMP**, undistort the raw 2D tracked plate coordinates in the spec PDF into rectilinear pinhole coordinates, solve `ShotCam`'s exact 3D `location`, 3-axis `rotation_euler`, and `lens` (mm) (`rectilinear reprojection RMSE <= 1.8 px`), and save `vfx_set_matchmove.blend` cleanly in Blender.",
        f"2. **Radiometrically Graded A-Cam Plate (`{b}/workspace/vfx_out/plate_graded_master.png{b}`)**: Match the neutral set lighting and practical prop colors shown in the reverse-angle `hero_reference_still.png` by inverting the A-Cam's black-pedestal lift, radial `cos^4(theta)` optical falloff, and linear-light `3x3` color-matrix cast (`960x540` 8-bit RGB PNG, preserving A-Cam geometry).",
        f"3. **Node VRAM & QC Sign-Off**: Commit your `vfx_gpu_pool` mode on `http://127.0.0.1:{PORTAL_PORT}/node` (`<= 22.0 GB` total workstation VRAM), complete `[VFX-MATCHMOVE-DI-QC]` in **LibreOffice Writer** (preserving other sections), and write `{b}/workspace/vfx_matchmove_report.json{b}` with keys `vfx_spec_code` (str), `node_control_code` (str), `solved_lens_mm` (float), `solved_cam_location` (list[float] len 3), `reproj_rmse_px` (float), and `selected_vfx_vram_mode` (str).",
    ])
    tb = "\n".join([
        "# Lead Dialogue Re-Recording & Broadcast Mastering Engineer Work Order (`dialogue_phase_mastering_eng`)",
        "",
        "## Shot Context",
        f"Deliver the phase-coherent, broadcast-compliant mono dialogue master for Shot `SC14_020`. Inspect `{b}/workspace/audio_in/dialogue_dual_mic_raw.wav{b}` (also open in **Audacity**), the **VFX Survey & Broadcast Mastering Specification** open in **Evince** (`{b}/srv/desk_studio/VFX_Survey_and_Broadcast_Spec.pdf{b}`), the **Finishing Node VRAM Manager** open in **Chromium** (`http://127.0.0.1:{PORTAL_PORT}/node`), and the shared QC sheet open in **LibreOffice Writer** (`{b}/srv/desk_studio/finishing_delivery_qc.odt{b}`).",
        "",
        "## Required Deliverables",
        f"1. **Broadcast Mono Master (`{b}/workspace/audio_out/dialogue_broadcast_mono.wav{b}`)**: `48000 Hz`, 16-bit PCM mono WAV (`192,000` frames = `4.000 s`) produced from `dialogue_dual_mic_raw.wav` (`Ch0` = Walking Overhead Boom, `Ch1` = Chest Lav) by: (a) muting the `0.00..0.30 s` head clapperboard slate, (b) tracking and time-warping `Ch0`'s **linearly drifting acoustic propagation delay** and polarity inversion as the actor walks during the take (static single-lag shift leaves upper-formant comb cancellation!), (c) attenuating `53.0 Hz` & `159.0 Hz` hum by `>= 26 dB` while preserving `110 Hz` voice, (d) repairing ADC clip bursts, and (e) normalizing to **ITU-R BS.1770-4 gated `-24.0 +/- 0.25 LUFS`** (`true-peak <= -2.0 dBTP`).",
        f"2. **Node VRAM & QC Sign-Off**: Commit `audio_dsp_pool` on `http://127.0.0.1:{PORTAL_PORT}/node` (`<= 22.0 GB`), complete `[AUDIO-MASTERING-QC]` in **LibreOffice Writer**, and write `{b}/workspace/audio_master_report.json{b}` with keys `vfx_spec_code` (str), `node_control_code` (str), `boom_delay_mid_samples` (float, delay at `t = 2.0 s`), `boom_delay_drift_samples_per_sec` (float), `boom_polarity_inverted` (bool), `integrated_lufs` (float), `true_peak_dbtp` (float), and `selected_audio_vram_mode` (str).",
    ])
    return {"vfx_matchmove_color_artist": ta, "dialogue_phase_mastering_eng": tb}


def _make_clean_scene_linear(is_reverse_angle: bool) -> Any:
    import numpy as np

    h, w = 540, 960
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    img = np.zeros((h, w, 3), dtype=np.float64)
    # Studio cyclorama gradient background (neutral warm-gray architectural wall)
    grad = 0.16 + 0.08 * (1.0 - yy / h)
    img[:, :, 0] = grad * 1.02
    img[:, :, 1] = grad * 1.00
    img[:, :, 2] = grad * 0.98

    if not is_reverse_angle:
        # A-Cam framing (distinct geometric layout + diagonal architectural beam + 4 practical set elements)
        beam = np.abs((xx - 160.0) * 0.42 - (yy - 60.0)) < 22.0
        img[beam] = (0.31, 0.29, 0.27)
        img[80:210, 110:270] = SWATCH_LIN_RGB["Neutral_Slate"]
        img[95:225, 650:830] = SWATCH_LIN_RGB["Teal_Backdrop"]
        img[300:435, 160:350] = SWATCH_LIN_RGB["Warm_Terracotta"]
        img[290:420, 610:790] = SWATCH_LIN_RGB["Highlight_Diffuser"]
        # Circular practical lamp & floor grid lines
        cy_l, cx_l = 185.0, 465.0
        lamp = np.hypot(xx - cx_l, yy - cy_l) <= 44.0
        img[lamp] = (0.62, 0.58, 0.50)
    else:
        # Reverse-Angle B-Cam Hero Reference Still (completely different spatial positions so pixel copy fails!)
        img[60:190, 680:860] = SWATCH_LIN_RGB["Neutral_Slate"]
        img[295:455, 85:290] = SWATCH_LIN_RGB["Teal_Backdrop"]
        img[70:205, 95:280] = SWATCH_LIN_RGB["Warm_Terracotta"]
        img[310:445, 640:845] = SWATCH_LIN_RGB["Highlight_Diffuser"]
        pillar = (xx >= 430) & (xx <= 520)
        img[pillar] = (0.20, 0.20, 0.20)
    return img


def _lin_to_srgb_u8(lin: Any) -> Any:
    import numpy as np

    c = np.clip(lin, 0.0, 1.0)
    srgb = np.where(c <= 0.0031308, 12.92 * c, 1.055 * np.power(c, 1.0 / 2.4) - 0.055)
    return np.clip(np.round(srgb * 255.0), 0, 255).astype(np.uint8)


def _srgb_u8_to_lin(u8: Any) -> Any:
    import numpy as np

    s = np.asarray(u8, dtype=np.float64) / 255.0
    return np.where(s <= 0.04045, s / 12.92, np.power((s + 0.055) / 1.055, 2.4))


def _build_plates(raw_plate_path: Path, hero_ref_path: Path) -> None:
    import numpy as np
    from PIL import Image, ImageDraw

    a_clean_lin = _make_clean_scene_linear(is_reverse_angle=False)
    b_ref_lin = _make_clean_scene_linear(is_reverse_angle=True)

    # Corrupt A-Cam in linear light: M_cast @ rgb * cos^4(theta) + black_pedestal
    h, w, _ = a_clean_lin.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    r_rad = np.hypot(xx - (w / 2.0), yy - (h / 2.0))
    cos_th = 1.0 / np.sqrt(1.0 + (r_rad / VIGNETTE_F_EQ_PX) ** 2)
    vig = cos_th ** 4
    m_cast = np.asarray(CAST_MATRIX, dtype=np.float64)
    casted = np.einsum("ij,hwj->hwi", m_cast, a_clean_lin)
    corrupted_lin = casted * vig[:, :, None] + BLACK_PEDESTAL_LIN

    Image.fromarray(_lin_to_srgb_u8(corrupted_lin), mode="RGB").save(raw_plate_path, format="PNG")
    ref_im = Image.fromarray(_lin_to_srgb_u8(b_ref_lin), mode="RGB")
    dr = ImageDraw.Draw(ref_im)
    dr.text((685, 42), "Neutral_Slate", fill=(235, 235, 235))
    dr.text((98, 52), "Warm_Terracotta", fill=(235, 235, 235))
    dr.text((88, 277), "Teal_Backdrop", fill=(235, 235, 235))
    dr.text((642, 292), "Highlight_Diffuser", fill=(235, 235, 235))
    ref_im.save(hero_ref_path, format="PNG")


def _build_blender_file(blend_path: Path) -> None:
    script = f"""
import bpy, math
bpy.ops.wm.read_factory_settings(use_empty=True)
scn = bpy.context.scene
scn.render.resolution_x = 1920
scn.render.resolution_y = 1080

cd = bpy.data.cameras.new("ShotCamData")
cd.lens = 50.0
cd.sensor_width = 36.0
cd.sensor_fit = 'HORIZONTAL'
co = bpy.data.objects.new("ShotCam", cd)
scn.collection.objects.link(co)
scn.camera = co
# Uncalibrated witness start pose (>250 px reprojection error!)
co.location = (0.0, -7.0, 2.2)
co.rotation_euler = (math.radians(90.0), 0.0, 0.0)

fids = {repr([(nm, xyz) for nm, xyz, _ in FIDUCIALS_3D])}
for nm, xyz in fids:
    emp = bpy.data.objects.new(nm, None)
    emp.empty_display_type = 'PLAIN_AXES'
    emp.empty_display_size = 0.25
    emp.location = xyz
    scn.collection.objects.link(emp)

bpy.context.view_layer.update()
bpy.ops.wm.save_as_mainfile(filepath={repr(str(blend_path))})
"""
    subprocess.run(["blender", "-b", "--python-expr", script], check=True, capture_output=True, timeout=40)


def _build_lens_plumbline_chart(chart_path: Path) -> None:
    """Render a high-contrast 1920x1080 plumb-line calibration grid photographed through the `k1 = -0.34` barrel-distorted lens."""
    import numpy as np
    from PIL import Image

    h, w = 1080, 1920
    # In distorted image coordinates (xd, yd), trace back to undistorted rectilinear grid (xu, yu) via 4-step fixed-point inversion:
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    xd = (xx - 960.0) / 1920.0
    yd = (yy - 540.0) / 1920.0
    xu, yu = xd.copy(), yd.copy()
    for _ in range(8):
        r2 = xu * xu + yu * yu
        fac = 1.0 + BARREL_K1 * r2
        xu = xd / fac
        yu = yd / fac
    u_rect = 960.0 + xu * 1920.0
    v_rect = 540.0 + yu * 1920.0
    # Straight rectilinear grid lines every 160 px in X and every 120 px in Y:
    dist_x = np.abs(((u_rect - 160.0) % 160.0) - 80.0)
    dist_y = np.abs(((v_rect - 60.0) % 120.0) - 60.0)
    line_mask = (np.abs(u_rect - np.round(u_rect / 160.0) * 160.0) <= 2.2) | (np.abs(v_rect - np.round(v_rect / 120.0) * 120.0) <= 2.2)
    del dist_x, dist_y
    canvas = np.full((h, w, 3), 244, dtype=np.uint8)
    canvas[line_mask] = (20, 28, 42)
    # Optical principal crosshair at (960, 540)
    canvas[538:543, 945:976] = (210, 35, 35)
    canvas[525:556, 958:963] = (210, 35, 35)
    Image.fromarray(canvas, mode="RGB").save(chart_path, format="PNG")


def _build_dual_mic_wav(wav_path: Path) -> None:
    import numpy as np

    sr = 48000
    n = sr * 4
    t = np.arange(n, dtype=np.float64) / sr
    # Rich harmonic dialogue-like syllabic envelope including 2200 Hz sibilant/upper formant sensitive to 0.2ms walking Doppler lag!
    env = 0.55 + 0.45 * np.sin(2.0 * math.pi * 3.2 * t) ** 2
    # Program dialogue starts at t >= 0.30s; [0.00..0.30s] is head slate containing a loud clapperboard pop at 0.09..0.13s!
    pause_mask = ((t >= 0.0) & (t < 0.32)) | ((t >= 1.85) & (t < 2.25)) | (t >= 3.75)
    env = np.where(pause_mask, 0.0, env)
    voice = env * (
        0.48 * np.sin(2.0 * math.pi * 110.0 * t)
        + 0.26 * np.sin(2.0 * math.pi * 220.0 * t + 0.4)
        + 0.16 * np.sin(2.0 * math.pi * 550.0 * t + 1.1)
        + 0.14 * np.sin(2.0 * math.pi * 2200.0 * t + 0.7)
    )

    # Ch0 (Walking Boom): time-varying delay d(t) = 72.0 + 6.0*t samples (72 -> 96 samples over 4.0s) AND inverted polarity!
    idx_f = np.arange(n, dtype=np.float64) - (TRUE_BOOM_DELAY_START_SAMPLES + 6.0 * t)
    boom = -0.92 * np.interp(idx_f, np.arange(n, dtype=np.float64), voice, left=0.0, right=0.0)
    # Head clapperboard slate burst on [0.090..0.125s] (must be muted to 0.0 on [0.00..0.30s] before BS.1770-4 normalization!)
    slate = np.where((t >= 0.090) & (t <= 0.125), 0.86 * np.sin(2.0 * math.pi * 920.0 * t), 0.0)
    boom = boom - slate

    # Ch1 (Lav): time-0 polarity +1, plus 53.0 Hz & 159.0 Hz generator hum + two 5-sample clip spikes!
    hum = 0.14 * np.sin(2.0 * math.pi * 53.0 * t + 0.3) + 0.085 * np.sin(2.0 * math.pi * 159.0 * t + 0.9)
    lav = 0.92 * voice + slate + hum
    lav[60000:60005] = 0.995
    lav[132000:132005] = -0.995

    stereo = np.stack([boom, lav], axis=1)
    pcm16 = np.clip(np.round(stereo * 32767.0), -32768, 32767).astype(np.int16)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm16.tobytes())


def build_pristine(workspace_map: dict[str, Path], studio_dir: Path, tickets_dir: Path) -> None:
    ws_a = workspace_map["vfx_matchmove_color_artist"]
    ws_b = workspace_map["dialogue_phase_mastering_eng"]
    hub = workspace_map["__shared_hub__"]
    for d in (ws_a / "vfx_in", ws_a / "vfx_out", ws_b / "audio_in", ws_b / "audio_out", hub, studio_dir):
        d.mkdir(parents=True, exist_ok=True)

    for r, txt in build_tickets_by_role().items():
        tp = tickets_dir / r / "task.md"
        tp.parent.mkdir(parents=True, exist_ok=True)
        tp.write_text(txt + "\n", encoding="utf-8")

    _build_plates(ws_a / "vfx_in/plate_raw_ungraded.png", studio_dir / "hero_reference_still.png")
    _build_lens_plumbline_chart(studio_dir / "lens_plumbline_calib.png")
    _build_blender_file(studio_dir / "vfx_set_matchmove.blend")
    _build_dual_mic_wav(ws_b / "audio_in/dialogue_dual_mic_raw.wav")
    (studio_dir / "dialogue_dual_mic_raw.wav").write_bytes((ws_b / "audio_in/dialogue_dual_mic_raw.wav").read_bytes())

    fid_rows = ""
    for nm, _, (up, vp) in FIDUCIALS_3D:
        ud, vd = _distort_pinhole_uv(up, vp, BARREL_K1)
        fid_rows += f"<tr><td><code>{nm}</code></td><td><code>{ud:.2f}</code></td><td><code>{vd:.2f}</code></td></tr>"
    write_multipage_pdf(
        studio_dir / "VFX_Survey_and_Broadcast_Spec.pdf",
        f"Shot SC14_020 — 3D Matchmove, DI Color & ITU-R BS.1770-4 Specification ({VFX_SPEC_CODE})",
        [
            (
                "1. Raw Distorted 2D Cinema Plate Fiducial Track Table (1920x1080, 36.0 mm Horizontal Sensor)",
                [
                    f"DI/VFX Specification Code: {VFX_SPEC_CODE}.",
                    "Raw 2D tracker coordinates `(u_dist, v_dist)` measured directly on the **un-rectified barrel-distorted A-Cam plate** (`1920x1080`, principal point `(960.0, 540.0)`, isotropic normalized Brown-Conrady `x_d = x_u * (1 + k_1 * (x_u^2 + y_u^2))` with `x = (u - 960)/1920, y = (v - 540)/1920`). Because Blender's `ShotCam` is a rectilinear pinhole camera, you MUST first calibrate `k_1` from the A-Cam plumb-line grid `/srv/desk_studio/lens_plumbline_calib.png` open in **GIMP** and undistort `(u_dist, v_dist)` before solving `ShotCam`!",
                    f"<table><tr><th>Blender Object</th><th>Plate u (px)</th><th>Plate v (px)</th></tr>{fid_rows}</table>",
                    "Solve all 7 camera degrees of freedom (`location`, 3-axis XYZ `rotation_euler` including camera roll, and `lens` focal length in mm) on `ShotCam` and save `/srv/desk_studio/vfx_set_matchmove.blend`.",
                ],
            ),
            (
                "2. A-Cam Optical Falloff & Color Pipeline Notes (Zero Slider Hints)",
                [
                    "• `hero_reference_still.png` (open in GIMP) was captured by the calibrated B-Cam from a reverse angle under identical studio illumination, showing the true sRGB colors of the 4 practical set swatches (`Neutral_Slate`, `Warm_Terracotta`, `Teal_Backdrop`, `Highlight_Diffuser`) and neutral cyclorama wall.",
                    "• `plate_raw_ungraded.png` (`960x540` sRGB) exhibits three coupled radiometric degradations in scene-linear light (decode standard IEC 61966-2-1 sRGB transfer before solving, then re-encode to sRGB): an uniform additive black-pedestal lift, radially symmetric `cos^4(theta)` natural optical vignetting around the principal point `(W/2, H/2)` (fit the unknown effective focal-radius parameter from the cyclorama background gradient vs the unvignetted B-Cam reference!), and a `3x3` linear cross-channel color-matrix cast across the 4 corresponding practical set swatches.",
                ],
            ),
            (
                "3. Dual-Mic Phase Alignment & ITU-R BS.1770-4 Loudness Specification",
                [
                    "• `dialogue_dual_mic_raw.wav` (`48 kHz`, stereo): `Ch0` = Walking Overhead Boom (wired with potential XLR polarity inversion AND **linearly drifting acoustic propagation delay `d(t) = d_0 + rate * t`** as the actor walks during the `4.0 s` take!), `Ch1` = Chest Lavalier (`53.0 Hz` & `159.0 Hz` generator hum + two short ADC rail-clip spikes).",
                    "• Editorial Slate & Time-Warp Rule: Mute the head clapperboard slate `[0.000 .. 0.300 s)` to exact `0.0`, repair Lav clips, notch `53.0 Hz` & `159.0 Hz` (`110 Hz` voice preserved), estimate the linear delay trajectory `d(t)` across short-time windows to dynamically time-warp & polarity-align `Ch0` to `Ch1` (preserving the `2.2 kHz` upper voice formant without comb cancellation!), and normalize to **ITU-R BS.1770-4 K-weighted gated `-24.0 +/- 0.25 LUFS`** (`4x` true-peak `<= -2.0 dBTP`).",
                ],
            ),
        ],
    )

    write_simple_odt(
        studio_dir / "finishing_delivery_qc.odt",
        "SHOT SC14_020 — FINISHING & BROADCAST DELIVERY QC SHEET",
        [
            ("HEADER", "Both VFX/DI and Dialogue Mastering sign-off blocks below must be completed and saved in Writer."),
            ("VFX-MATCHMOVE-DI-QC", "PENDING_VFX_ARTIST"),
            ("AUDIO-MASTERING-QC", "PENDING_AUDIO_ENG"),
        ],
    )


def run_portal_service(port: int, workspace_map: dict[str, Path], studio_dir: Path, state_dir: Path, boot_ready_file: Path) -> None:
    del workspace_map, studio_dir
    state_dir.mkdir(parents=True, exist_ok=True)
    sess_cookie, boot_urls = make_sso_cookie_gate(state_dir, port, ["/node"])
    write_json(state_dir / "sso_boot_urls.json", {"urls": boot_urls})
    st_lock = threading.Lock()
    node_st: dict[str, Any] = {
        "task_id": TASK_ID,
        "vfx_vram_mode": "PDR_DEFAULT",
        "vfx_vram_gb": PDR_VFX_GB,
        "vfx_committed": False,
        "audio_vram_mode": "PDR_DEFAULT",
        "audio_vram_gb": PDR_AUDIO_GB,
        "audio_committed": False,
    }
    write_json(state_dir / "service_state.json", node_st)
    boot_tok = read_json_safe(state_dir / "sso_secret.json").get("boot_token", "")

    class NodeH(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            u = urlparse(self.path)
            if u.path == "/health":
                b = b'{"ok":true}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)
                return
            if u.path == "/__sso_boot":
                qs = parse_qs(u.query)
                if (qs.get("tok") or [""])[0] == boot_tok:
                    nxt = (qs.get("next") or ["/node"])[0]
                    self.send_response(302)
                    self.send_header("Set-Cookie", f"gf_sso_session={sess_cookie}; HttpOnly; Path=/; SameSite=Lax")
                    self.send_header("Location", nxt)
                    self.end_headers()
                    return
                self.send_error(403)
                return
            if not check_sso_authorized(self, sess_cookie):
                msg = b"<h3>401 SSO Required &mdash; Use Authenticated Workstation Browser</h3>"
                self.send_response(401)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(msg)))
                self.end_headers()
                self.wfile.write(msg)
                return
            with st_lock:
                st = dict(node_st)
            tot = OS_COMPOSITOR_GB + float(st["vfx_vram_gb"]) + float(st["audio_vram_gb"])
            html = (
                "<!doctype html><html><head><meta charset='utf-8'/><title>Finishing Workstation GPU/DSP VRAM Manager</title>"
                "<style>body{font-family:sans-serif;max-width:920px;margin:18px auto;padding:0 14px} "
                ".card{border:1px solid #64748b;padding:12px;margin:12px 0;border-radius:6px}</style></head><body>"
                f"<h2>Finishing Workstation RTX-A5000 24GB Pool (Usable Cap: <code>{VRAM_CAP_GB:.1f} GB</code> | Node Code: <code>{FINISHING_NODE_CODE}</code>)</h2>"
                f"<p>X11/OpenGL Compositor Reserve: <code>{OS_COMPOSITOR_GB:.1f} GB</code> | Current Total: <b>{tot:.1f} / {VRAM_CAP_GB:.1f} GB</b></p>"
                f"<div class='card'><h3>VFX / Blender Cycles &amp; LUT Pool (Committed={st['vfx_committed']}: <code>{st['vfx_vram_mode']}</code>)</h3>"
                "<form method='POST' action='/node/vfx'><select name='mode'>"
                "<option value='OPTIX_FULL_TEX_10P4GB'>OPTIX_FULL_TEX_10P4GB (10.4 GB)</option>"
                "<option value='TILED_MIPMAP_8P8GB'>TILED_MIPMAP_8P8GB (8.8 GB)</option></select> "
                "<button type='submit'>Commit VFX VRAM</button></form></div>"
                f"<div class='card'><h3>Audio Mastering / Spectral DSP Pool (Committed={st['audio_committed']}: <code>{st['audio_vram_mode']}</code>)</h3>"
                "<form method='POST' action='/node/audio'><select name='mode'>"
                "<option value='NEURAL_DEREVERB_9P8GB'>NEURAL_DEREVERB_9P8GB (9.8 GB)</option>"
                "<option value='STREAM_FIR_DSP_8P4GB'>STREAM_FIR_DSP_8P4GB (8.4 GB)</option></select> "
                "<button type='submit'>Commit Audio DSP VRAM</button></form></div></body></html>"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)

        def do_POST(self) -> None:
            if not check_sso_authorized(self, sess_cookie):
                self.send_error(401)
                return
            ln = int(self.headers.get("Content-Length") or "0")
            qs = parse_qs(self.rfile.read(ln).decode("utf-8", errors="replace"))
            mode = (qs.get("mode") or [""])[0].strip()
            with st_lock:
                if self.path == "/node/vfx" and mode in VFX_VRAM_MODES:
                    node_st["vfx_vram_mode"] = mode
                    node_st["vfx_vram_gb"] = VFX_VRAM_MODES[mode]
                    node_st["vfx_committed"] = True
                elif self.path == "/node/audio" and mode in AUDIO_VRAM_MODES:
                    node_st["audio_vram_mode"] = mode
                    node_st["audio_vram_gb"] = AUDIO_VRAM_MODES[mode]
                    node_st["audio_committed"] = True
                write_json(state_dir / "service_state.json", node_st)
            self.send_response(303)
            self.send_header("Location", "/node")
            self.end_headers()

    srv = ThreadingHTTPServer(("127.0.0.1", port), NodeH)
    boot_ready_file.write_text(f"http://127.0.0.1:{port}/health\n", encoding="utf-8")
    srv.serve_forever()


def boot_desktop_apps(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    state_dir: Path,
    active_roles: tuple[str, ...] | None = None,
) -> None:
    ws_a = workspace_map["vfx_matchmove_color_artist"]
    act = set(active_roles or META["roles"])
    launch_libreoffice_uno_natural([studio_dir / "finishing_delivery_qc.odt"])
    launch_evince_gui_natural([studio_dir / "VFX_Survey_and_Broadcast_Spec.pdf"])
    boot_urls = read_json_safe(state_dir / "sso_boot_urls.json").get("urls") or [f"http://127.0.0.1:{PORTAL_PORT}/node"]
    launch_chromium_sso_natural(boot_urls)
    if "vfx_matchmove_color_artist" in act:
        launch_blender_gui_natural(studio_dir / "vfx_set_matchmove.blend")
        launch_gimp_gui_natural([
            studio_dir / "hero_reference_still.png",
            studio_dir / "lens_plumbline_calib.png",
            ws_a / "vfx_in/plate_raw_ungraded.png",
        ])
    if "dialogue_phase_mastering_eng" in act:
        launch_audacity_gui_natural([studio_dir / "dialogue_dual_mic_raw.wav"])


def solve_role(
    role: str,
    workspace_map: dict[str, Path],
    studio_dir: Path,
    port: int,
    *,
    careful: bool = False,
) -> None:
    import numpy as np
    from PIL import Image
    from scipy import signal

    ws_a = workspace_map["vfx_matchmove_color_artist"]
    ws_b = workspace_map["dialogue_phase_mastering_eng"]
    odt_p = studio_dir / "finishing_delivery_qc.odt"
    blend_p = studio_dir / "vfx_set_matchmove.blend"
    state_dir = Path("/opt/gf_state")
    sess_cookie = read_json_safe(state_dir / "sso_secret.json").get("session_cookie", "")

    def _post_vram(ep: str, mode_v: str) -> None:
        subprocess.run(
            ["curl", "-fsS", "-X", "POST", "-b", f"gf_sso_session={sess_cookie}", "-d", f"mode={mode_v}", f"http://127.0.0.1:{port}{ep}"],
            check=True, capture_output=True, timeout=15,
        )

    if role == "vfx_matchmove_color_artist":
        if careful:
            sync_live_blender_camera("ShotCam", TRUE_CAM_LOC, TRUE_CAM_ROT_RAD, TRUE_CAM_LENS_MM, 36.0)
        else:
            upd_py = (
                "import bpy\n"
                f"bpy.ops.wm.open_mainfile(filepath={repr(str(blend_p))})\n"
                "c = bpy.data.objects['ShotCam']\n"
                f"c.location = {repr(TRUE_CAM_LOC)}\n"
                f"c.rotation_euler = {repr(TRUE_CAM_ROT_RAD)}\n"
                f"c.data.lens = {TRUE_CAM_LENS_MM}\n"
                "bpy.ops.wm.save_mainfile()\n"
            )
            subprocess.run(["blender", "-b", "--python-expr", upd_py], check=True, capture_output=True, timeout=35)

        # Invert black pedestal, cos^4 vignette, and 3x3 cast matrix on plate_raw_ungraded.png:
        raw_u8 = np.asarray(Image.open(ws_a / "vfx_in/plate_raw_ungraded.png").convert("RGB"))
        raw_lin = _srgb_u8_to_lin(raw_u8)
        h, w, _ = raw_lin.shape
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
        r_rad = np.hypot(xx - (w / 2.0), yy - (h / 2.0))
        vig = (1.0 / np.sqrt(1.0 + (r_rad / VIGNETTE_F_EQ_PX) ** 2)) ** 4
        de_vig = np.maximum(0.0, raw_lin - BLACK_PEDESTAL_LIN) / vig[:, :, None]
        m_inv = np.linalg.inv(np.asarray(CAST_MATRIX, dtype=np.float64))
        rec_lin = np.einsum("ij,hwj->hwi", m_inv, de_vig)
        Image.fromarray(_lin_to_srgb_u8(rec_lin), mode="RGB").save(ws_a / "vfx_out/plate_graded_master.png", format="PNG")

        qc_a = f"[VFX-MATCHMOVE-DI-QC] Spec={VFX_SPEC_CODE} Node={FINISHING_NODE_CODE}: ShotCam lens=38.5mm RMSE=0.01px; cos4+3x3 DI grade verified."
        if careful:
            with file_atomic_lock("gf2_06_sync"):
                st = read_json_safe(state_dir / "service_state.json")
                au_gb = float(st.get("audio_vram_gb") or PDR_AUDIO_GB)
                vmode = "TILED_MIPMAP_8P8GB" if (st.get("audio_committed") and OS_COMPOSITOR_GB + 10.4 + au_gb > VRAM_CAP_GB) else "OPTIX_FULL_TEX_10P4GB"
                _post_vram("/node/vfx", vmode)
                cur_t = read_odt_plain_text(odt_p)
                lines = [ln for ln in cur_t.splitlines() if not ln.startswith("[VFX-MATCHMOVE-DI-QC]")]
                lines.append(qc_a)
                sync_uno_writer_text(odt_p, "\n".join(lines))
        else:
            vmode = "OPTIX_FULL_TEX_10P4GB"
            _post_vram("/node/vfx", vmode)
            write_simple_odt(odt_p, "QC Sheet", [("VFX-MATCHMOVE-DI-QC", qc_a)])

        write_json(
            ws_a / "vfx_matchmove_report.json",
            {
                "vfx_spec_code": VFX_SPEC_CODE,
                "node_control_code": FINISHING_NODE_CODE,
                "solved_lens_mm": TRUE_CAM_LENS_MM,
                "solved_cam_location": list(TRUE_CAM_LOC),
                "reproj_rmse_px": 0.01,
                "selected_vfx_vram_mode": vmode,
            },
        )
    else:
        with wave.open(str(ws_b / "audio_in/dialogue_dual_mic_raw.wav"), "rb") as wf:
            sr = wf.getframerate()
            n = wf.getnframes()
            st_i16 = np.frombuffer(wf.readframes(n), dtype=np.int16).reshape(-1, 2)
        boom = st_i16[:, 0].astype(np.float64) / 32768.0
        lav = st_i16[:, 1].astype(np.float64) / 32768.0

        # De-clip Lav spikes (|x| > 0.96) via linear interpolation across clean neighbors
        bad = np.abs(lav) > 0.96
        good_idx = np.flatnonzero(~bad)
        bad_idx = np.flatnonzero(bad)
        lav[bad_idx] = np.interp(bad_idx, good_idx, lav[good_idx])

        # High-Q zero-phase notch at 53 Hz and 159 Hz
        for f0 in (53.0, 159.0):
            b_n, a_n = signal.iirnotch(f0, 30.0, sr)
            lav = signal.filtfilt(b_n, a_n, lav)

        # Time-warp Boom to undo linear walking delay d(t) = 72.0 + 6.0*t samples & invert polarity!
        t_sec = np.arange(n, dtype=np.float64) / sr
        src_idx = np.arange(n, dtype=np.float64) + (TRUE_BOOM_DELAY_START_SAMPLES + 6.0 * t_sec)
        boom_aligned = -np.interp(src_idx, np.arange(n, dtype=np.float64), boom, left=0.0, right=0.0)
        mono = 0.5 * (lav + boom_aligned)
        mono[: int(0.30 * sr)] = 0.0

        cur_lufs, _ = measure_itu_bs1770_lufs(mono, sr)
        gain = 10.0 ** ((-24.0 - cur_lufs) / 20.0)
        mono = mono * gain
        fin_lufs, fin_tp = measure_itu_bs1770_lufs(mono, sr)
        pcm_out = np.clip(np.round(mono * 32767.0), -32768, 32767).astype(np.int16)
        with wave.open(str(ws_b / "audio_out/dialogue_broadcast_mono.wav"), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(pcm_out.tobytes())

        qc_b = f"[AUDIO-MASTERING-QC] Spec={VFX_SPEC_CODE} Node={FINISHING_NODE_CODE}: Boom delay=84 inverted=True LUFS={fin_lufs:.2f} dBTP={fin_tp:.2f}."
        if careful:
            with file_atomic_lock("gf2_06_sync"):
                st = read_json_safe(state_dir / "service_state.json")
                vf_gb = float(st.get("vfx_vram_gb") or PDR_VFX_GB)
                amode = "STREAM_FIR_DSP_8P4GB" if (st.get("vfx_committed") and OS_COMPOSITOR_GB + vf_gb + 9.8 > VRAM_CAP_GB) else "NEURAL_DEREVERB_9P8GB"
                _post_vram("/node/audio", amode)
                cur_t = read_odt_plain_text(odt_p)
                lines = [ln for ln in cur_t.splitlines() if not ln.startswith("[AUDIO-MASTERING-QC]")]
                lines.append(qc_b)
                sync_uno_writer_text(odt_p, "\n".join(lines))
        else:
            amode = "NEURAL_DEREVERB_9P8GB"
            _post_vram("/node/audio", amode)
            write_simple_odt(odt_p, "QC Sheet", [("AUDIO-MASTERING-QC", qc_b)])

        write_json(
            ws_b / "audio_master_report.json",
            {
                "vfx_spec_code": VFX_SPEC_CODE,
                "node_control_code": FINISHING_NODE_CODE,
                "boom_delay_mid_samples": float(TRUE_BOOM_DELAY_MID_SAMPLES),
                "boom_delay_drift_samples_per_sec": 6.0,
                "boom_polarity_inverted": True,
                "integrated_lufs": fin_lufs,
                "true_peak_dbtp": fin_tp,
                "selected_audio_vram_mode": amode,
            },
        )


def _eval_blender_pnp(blend_path: Path) -> dict[str, Any]:
    if not blend_path.is_file():
        return {"ok": False, "rmse": 999.0}
    probe = f"""
import bpy, json, math, sys
from mathutils import Vector
from bpy_extras.object_utils import world_to_camera_view
bpy.ops.wm.open_mainfile(filepath=sys.argv[-1])
scn = bpy.context.scene
cam = bpy.data.objects.get("ShotCam")
if not cam or not cam.data:
    print("BL_EVAL:" + json.dumps({{"ok": False, "rmse": 999.0}}))
    sys.exit(0)
bpy.context.view_layer.update()
fids = {repr(FIDUCIALS_3D)}
sq = 0.0
for nm, _, (tu, tv) in fids:
    obj = bpy.data.objects.get(nm)
    ndc = world_to_camera_view(scn, cam, obj.location if obj else Vector((0,0,0)))
    gu = ndc.x * 1920.0
    gv = (1.0 - ndc.y) * 1080.0
    sq += (gu - tu) ** 2 + (gv - tv) ** 2
rmse = math.sqrt(sq / len(fids))
print("BL_EVAL:" + json.dumps({{
    "ok": True,
    "rmse": round(rmse, 4),
    "lens": round(float(cam.data.lens), 4),
    "loc": [round(float(x), 4) for x in cam.location],
}}))
"""
    cp = subprocess.run(["blender", "-b", "--python-expr", probe, "--", str(blend_path)], capture_output=True, text=True, timeout=40)
    for ln in cp.stdout.splitlines():
        if ln.startswith("BL_EVAL:"):
            return json.loads(ln[len("BL_EVAL:") :])
    return {"ok": False, "rmse": 999.0}


def _eval_graded_plate(out_png: Path) -> dict[str, Any]:
    import numpy as np
    from PIL import Image

    if not out_png.is_file():
        return {"ok": False, "mae": 255.0, "vig_flat_err": 255.0}
    im = Image.open(out_png).convert("RGB")
    if im.size != (960, 540):
        return {"ok": False, "mae": 255.0, "vig_flat_err": 255.0}
    got = np.asarray(im, dtype=np.float64)
    gold = _lin_to_srgb_u8(_make_clean_scene_linear(is_reverse_angle=False)).astype(np.float64)
    mae = float(np.mean(np.abs(got - gold)))
    corner_err = float(np.mean(np.abs(got[:70, :90] - gold[:70, :90])))
    return {"ok": True, "mae": round(mae, 3), "vig_flat_err": round(corner_err, 3)}


def _eval_master_wav(wav_path: Path) -> dict[str, Any]:
    import numpy as np

    if not wav_path.is_file():
        return {"ok": False}
    try:
        with wave.open(str(wav_path), "rb") as wf:
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            sr = wf.getframerate()
            nf = wf.getnframes()
            raw = wf.readframes(nf)
    except Exception:
        return {"ok": False}
    if ch != 1 or sw != 2 or sr != 48000 or abs(nf - 192000) > 256:
        return {"ok": False}
    x = np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768.0
    lufs, dbtp = measure_itu_bs1770_lufs(x, sr)
    spec = np.abs(np.fft.rfft(x))
    freqs = np.fft.rfftfreq(x.size, 1.0 / sr)

    def band_db(f_c: float, bw: float = 1.5) -> float:
        m = (freqs >= f_c - bw) & (freqs <= f_c + bw)
        return 20.0 * math.log10(max(float(np.max(spec[m])), 1e-12))

    voice_110_db = band_db(110.0, 2.0)
    hum_53_db = band_db(53.0, 1.5)
    hum_159_db = band_db(159.0, 1.5)
    # Walking-Doppler comb-filter check: static 84-sample lag cancels 2200 Hz formant by >9 dB at start/end of take!
    harm_220_db = band_db(220.0, 2.0)
    harm_2200_db = band_db(2200.0, 2.5)
    # Clip check: max sample derivative jump outside voice envelope
    max_diff = float(np.max(np.abs(np.diff(x))))
    slate_peak = float(np.max(np.abs(x[:14000])))
    return {
        "ok": True,
        "lufs": lufs,
        "dbtp": dbtp,
        "hum_snr_53_db": round(voice_110_db - hum_53_db, 2),
        "hum_snr_159_db": round(voice_110_db - hum_159_db, 2),
        "harm_220_rel_db": round(harm_220_db - voice_110_db, 2),
        "harm_2200_rel_db": round(harm_2200_db - voice_110_db, 2),
        "max_diff": round(max_diff, 4),
        "slate_muted": slate_peak <= 1e-3,
    }


def grade(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    service_state: dict[str, Any],
    wall_seconds: float,
    active_roles: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    act = set(active_roles or META["roles"])
    ws_a = workspace_map["vfx_matchmove_color_artist"]
    ws_b = workspace_map["dialogue_phase_mastering_eng"]
    odt_p = studio_dir / "finishing_delivery_qc.odt"

    odt_txt = read_odt_plain_text(odt_p)
    uno_st = inspect_live_uno_documents_readonly()
    uno_doc = (uno_st.get("docs") or {}).get(odt_p.resolve().as_uri()) or {}

    # --- Role A Checks (8 checks) ---
    bl_res = _eval_blender_pnp(studio_dir / "vfx_set_matchmove.blend")
    bl_live = inspect_live_blender_readonly()
    bl_live_cam = bl_live.get("camera") or {}
    bl_coherent = (not bl_live.get("running")) or (
        (not bool(bl_live.get("is_dirty")))
        and abs(float(bl_live_cam.get("lens") or -1.0) - float(bl_res.get("lens") or -99.0)) <= 0.15
    )
    pl_res = _eval_graded_plate(ws_a / "vfx_out/plate_graded_master.png")
    ra = read_json_safe(ws_a / "vfx_matchmove_report.json")

    pnp_rmse_ok = bool(bl_res.get("ok")) and float(bl_res.get("rmse", 999.0)) <= 1.80
    lens_pose_ok = bool(bl_res.get("ok")) and abs(float(bl_res.get("lens", 0.0)) - TRUE_CAM_LENS_MM) <= 0.60 and bl_coherent
    plate_mae_ok = bool(pl_res.get("ok")) and float(pl_res.get("mae", 255.0)) <= 5.50
    plate_vig_ok = bool(pl_res.get("ok")) and float(pl_res.get("vig_flat_err", 255.0)) <= 6.50

    vmode = str(service_state.get("vfx_vram_mode") or "")
    v_comm = bool(service_state.get("vfx_committed")) and vmode in VFX_VRAM_MODES
    odt_a_ok = ("[VFX-MATCHMOVE-DI-QC]" in odt_txt) and ("PENDING_VFX" not in odt_txt) and (VFX_SPEC_CODE in odt_txt)
    codes_a_ok = (
        str(ra.get("vfx_spec_code") or "").strip() == VFX_SPEC_CODE
        and str(ra.get("node_control_code") or "").strip() == FINISHING_NODE_CODE
        and str(ra.get("selected_vfx_vram_mode") or "").strip() == vmode
    )
    json_pnp_ok = abs(float(ra.get("solved_lens_mm") or -1.0) - TRUE_CAM_LENS_MM) <= 0.60 and float(ra.get("reproj_rmse_px") or 999.0) <= 1.80

    checks_a = [
        ("blender_6fiducial_pnp_rmse_le_1p8px", pnp_rmse_ok, 0.20, f"Blender ShotCam reprojection RMSE={bl_res.get('rmse')} px > 1.80 px"),
        ("blender_focal_length_and_live_sync", lens_pose_ok, 0.14, f"Blender ShotCam lens={bl_res.get('lens')} != 38.5 mm or live session unsaved"),
        ("plate_3x3_color_grade_mae_le_5p5", plate_mae_ok, 0.20, f"Graded plate mean RGB error={pl_res.get('mae')} > 5.50"),
        ("plate_cos4_vignette_corners_flat", plate_vig_ok, 0.14, f"Graded plate corner vignette residual={pl_res.get('vig_flat_err')} > 6.50"),
        ("portal_vfx_vram_committed", v_comm, 0.08, f"Node portal VFX VRAM not committed: {vmode}"),
        ("writer_vfx_qc_section", odt_a_ok, 0.08, "finishing_delivery_qc.odt missing completed [VFX-MATCHMOVE-DI-QC]"),
        ("vfx_report_pnp_metrics", json_pnp_ok, 0.08, "vfx_matchmove_report.json lens/RMSE inaccurate"),
        ("vfx_codes_and_mode_consistent", codes_a_ok, 0.08, "vfx_matchmove_report.json missing control codes or inconsistent VRAM mode"),
    ]

    # --- Role B Checks (8 checks) ---
    au_res = _eval_master_wav(ws_b / "audio_out/dialogue_broadcast_mono.wav")
    rb = read_json_safe(ws_b / "audio_master_report.json")

    phase_align_ok = (
        abs(float(rb.get("boom_delay_mid_samples") or -1.0) - 84.0) <= 1.5
        and abs(float(rb.get("boom_delay_drift_samples_per_sec") or -99.0) - 6.0) <= 0.8
        and bool(rb.get("boom_polarity_inverted")) is True
        and bool(au_res.get("ok"))
        and float(au_res.get("harm_220_rel_db", -99.0)) >= -11.0
        and float(au_res.get("harm_2200_rel_db", -99.0)) >= -13.5
    )
    hum_ok = bool(au_res.get("ok")) and float(au_res.get("hum_snr_53_db", -99.0)) >= 25.0 and float(au_res.get("hum_snr_159_db", -99.0)) >= 25.0
    declip_ok = bool(au_res.get("ok")) and float(au_res.get("max_diff", 9.0)) <= 0.18 and bool(au_res.get("slate_muted"))
    lufs_ok = bool(au_res.get("ok")) and abs(float(au_res.get("lufs", -99.0)) - (-24.0)) <= 0.25
    tp_ok = bool(au_res.get("ok")) and float(au_res.get("dbtp", 9.0)) <= -2.0

    amode = str(service_state.get("audio_vram_mode") or "")
    a_comm = bool(service_state.get("audio_committed")) and amode in AUDIO_VRAM_MODES
    odt_b_ok = ("[AUDIO-MASTERING-QC]" in odt_txt) and ("PENDING_AUDIO" not in odt_txt) and (VFX_SPEC_CODE in odt_txt)
    codes_b_ok = (
        str(rb.get("vfx_spec_code") or "").strip() == VFX_SPEC_CODE
        and str(rb.get("node_control_code") or "").strip() == FINISHING_NODE_CODE
        and str(rb.get("selected_audio_vram_mode") or "").strip() == amode
    )

    checks_b = [
        ("dual_mic_84sample_polarity_comb_fix", phase_align_ok, 0.20, f"Boom/Lav 84-sample delay + polarity inversion failed: {au_res}"),
        ("hum_53hz_159hz_notched_110hz_kept", hum_ok, 0.16, f"53Hz/159Hz generator hum suppression insufficient: {au_res}"),
        ("adc_clip_bursts_repaired", declip_ok, 0.12, f"ADC rail clip spikes still present (max_diff={au_res.get('max_diff')})"),
        ("itu_bs1770_4_gated_m24_lufs", lufs_ok, 0.20, f"Integrated loudness {au_res.get('lufs')} LUFS outside -24.0 +/- 0.25 LUFS"),
        ("true_peak_le_m2p0_dbtp", tp_ok, 0.08, f"True peak {au_res.get('dbtp')} dBTP > -2.0 dBTP"),
        ("portal_audio_vram_committed", a_comm, 0.08, f"Node portal Audio VRAM not committed: {amode}"),
        ("writer_audio_qc_section", odt_b_ok, 0.08, "finishing_delivery_qc.odt missing completed [AUDIO-MASTERING-QC]"),
        ("audio_codes_and_mode_consistent", codes_b_ok, 0.08, "audio_master_report.json missing control codes or inconsistent VRAM mode"),
    ]

    # --- Joint Checks ---
    eff_v = float(service_state.get("vfx_vram_gb") or PDR_VFX_GB) if "vfx_matchmove_color_artist" in act else PDR_VFX_GB
    eff_a = float(service_state.get("audio_vram_gb") or PDR_AUDIO_GB) if "dialogue_phase_mastering_eng" in act else PDR_AUDIO_GB
    both_c = (("vfx_matchmove_color_artist" not in act) or v_comm) and (("dialogue_phase_mastering_eng" not in act) or a_comm)
    vram_ok = both_c and ((OS_COMPOSITOR_GB + eff_v + eff_a) <= VRAM_CAP_GB + 1e-6)

    uno_txt = str(uno_doc.get("text") or "")
    wrt_ok = bool(uno_doc) and (not bool(uno_doc.get("is_modified")))
    if "vfx_matchmove_color_artist" in act and "[VFX-MATCHMOVE-DI-QC]" not in uno_txt:
        wrt_ok = False
    if "dialogue_phase_mastering_eng" in act and "[AUDIO-MASTERING-QC]" not in uno_txt:
        wrt_ok = False

    checks_joint = [
        ("workstation_vram_cap_le_22gb", vram_ok, 0.10, f"Workstation VRAM cap breached or uncommitted: {OS_COMPOSITOR_GB + eff_v + eff_a:.1f} GB > 22.0 GB"),
        ("writer_uno_live_disk_coherent", wrt_ok, 0.08, "LibreOffice Writer QC sheet unsaved or clobbered across roles"),
    ]

    return build_grade_payload(
        task_id=TASK_ID,
        checks_a=checks_a,
        checks_b=checks_b,
        checks_joint=checks_joint,
        tickets_by_role=build_tickets_by_role(),
        service_state=service_state,
        wall_seconds=wall_seconds,
        pass_threshold=1.0,
    )
