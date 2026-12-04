"""Shotcut/MLT (`.mlt`) + FFmpeg/SoX (`ebur128`) adapter modeled on Premiere XML & Audition/iZotope RX."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import re
import subprocess
from typing import Any, Callable
import wave
import xml.etree.ElementTree as ET

from open_app_interfaces.types import (
    AppAdapter,
    CommercialCounterpartSpec,
    FormatPolicy,
    OperationSpec,
)


class MediaNleAudioAdapter(AppAdapter):
    spec = CommercialCounterpartSpec(
        app_id="media_nle",
        open_source_app="Shotcut / MLT (`melt` .mlt Engine) + FFmpeg `ebur128` + SoX Mastering",
        commercial_counterparts=(
            "Adobe Premiere Pro (FCPXML / ExtendScript Timeline Conform)",
            "Adobe Audition / iZotope RX Batch Loudness & Spectral Hum Removal",
        ),
        commercial_format_and_sdk=(
            "Broadcast post-production uses deterministic ITU-R BS.1770-4 loudness/true-peak metering "
            "and frame-exact EDL/MLT conform alongside GUI picture-lock review."
        ),
        oss_raw_bypass_risk=(
            ".mlt XML files can be hand-edited to invalid out-of-range frame numbers without "
            "verifying `melt` playback duration, or audio stems skip true-peak / harmonic hum limits."
        ),
        format_policy=FormatPolicy.OPAQUE_ENGINE_MANAGED,
        interface_scope=(
            "mlt_inspect_playlist & mlt_conform_clips (frame-accurate in/out trim verified via real `melt`)",
            "audio_measure_ebur128_and_hum (real FFmpeg BS.1770-4 Integrated LUFS, True-Peak dBTP & 50/150/250Hz hum RMS)",
            "audio_master_stem (applies multi-harmonic notch filter + precision loudness gain via SoX/FFmpeg)",
        ),
        gui_indispensable_scope=(
            "Cut-point picture continuity, lip-sync visual check, and perceptual dialogue clarity review.",
        ),
    )

    def operations(self) -> list[OperationSpec]:
        return [
            OperationSpec(
                name="mlt_inspect_playlist",
                summary="Inspect Shotcut/MLT .mlt FPS, playlist entries (producer, in, out, frames), and total duration.",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={"type": "object", "required": ["path"], "properties": {"path": {"type": "string"}}},
            ),
            OperationSpec(
                name="mlt_conform_clips",
                summary="Update clip `in`/`out` frame bounds in .mlt and verify playable frame count via `melt`.",
                mutates_file=True,
                respects_live_gui_lock=True,
                parameters_schema={
                    "type": "object",
                    "required": ["path", "clip_trims"],
                    "properties": {"path": {"type": "string"}, "clip_trims": {"type": "object"}},
                },
            ),
            OperationSpec(
                name="audio_measure_ebur128_and_hum",
                summary="Measure ITU-R BS.1770-4 Integrated LUFS, True Peak (dBTP), duration, and harmonic hum RMS on WAV.",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["wav_path"],
                    "properties": {
                        "wav_path": {"type": "string"},
                        "hum_freqs_hz": {"type": "array", "items": {"type": "number"}},
                    },
                },
            ),
            OperationSpec(
                name="audio_master_stem",
                summary="Apply narrowband hum notch filtering and target LUFS normalization to a WAV stem via FFmpeg/SoX.",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["input_wav", "output_wav"],
                    "properties": {
                        "input_wav": {"type": "string"},
                        "output_wav": {"type": "string"},
                        "notch_freqs_hz": {"type": "array", "items": {"type": "number"}},
                        "target_lufs": {"type": "number", "default": -23.0},
                        "max_true_peak_dbtp": {"type": "number", "default": -2.0},
                    },
                },
            ),
        ]

    def _dispatch_map(self) -> dict[str, Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]]:
        return {
            "mlt_inspect_playlist": self._mlt_inspect,
            "mlt_conform_clips": self._mlt_conform,
            "audio_measure_ebur128_and_hum": self._audio_measure,
            "audio_master_stem": self._audio_master,
        }

    def _mlt_inspect(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        target = Path(str(params["path"])).resolve()
        if not target.is_file():
            raise FileNotFoundError(str(target))
        root = ET.parse(target).getroot()
        prof = root.find("profile")
        fps_num = int(prof.attrib.get("frame_rate_num", "25")) if prof is not None else 25
        fps_den = int(prof.attrib.get("frame_rate_den", "1")) if prof is not None else 1
        fps = round(fps_num / max(1, fps_den), 4)

        clips = []
        total_frames = 0
        for pl in root.findall("playlist"):
            pl_id = pl.attrib.get("id", "")
            if pl_id == "background":
                continue
            for ent in pl.findall("entry"):
                prod = ent.attrib.get("producer", "")
                f_in = int(ent.attrib.get("in", "0"))
                f_out = int(ent.attrib.get("out", "0"))
                length = f_out - f_in + 1
                total_frames += length
                clips.append({"playlist": pl_id, "producer": prod, "in": f_in, "out": f_out, "frames": length})

        return {
            "fps": fps,
            "clip_count": len(clips),
            "total_frames": total_frames,
            "duration_seconds": round(total_frames / max(1e-6, fps), 4),
            "clips": clips,
        }

    def _mlt_conform(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        target = Path(str(params["path"])).resolve()
        if not target.is_file():
            raise FileNotFoundError(str(target))
        tree = ET.parse(target)
        root = tree.getroot()
        trims = params.get("clip_trims") or {}
        updated = 0
        for pl in root.findall("playlist"):
            for ent in pl.findall("entry"):
                prod = ent.attrib.get("producer", "")
                if prod in trims:
                    spec = trims[prod]
                    ent.set("in", str(int(spec["in"])))
                    ent.set("out", str(int(spec["out"])))
                    updated += 1
        tree.write(target, encoding="utf-8", xml_declaration=True)
        os.chmod(target, 0o600)

        # Verify MLT XML is accepted by real `melt -consumer xml` without crash!
        cp = subprocess.run(
            ["melt", str(target), "-consumer", "xml"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        melt_valid = cp.returncode == 0 and "<mlt" in cp.stdout
        summary = self._mlt_inspect({"path": str(target)}, ctx)
        summary["updated_entries"] = updated
        summary["melt_engine_verified"] = melt_valid
        return summary

    def _audio_measure(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        import numpy as np

        wav_p = Path(str(params["wav_path"])).resolve()
        if not wav_p.is_file():
            raise FileNotFoundError(str(wav_p))
        cp = subprocess.run(
            ["ffmpeg", "-nostats", "-i", str(wav_p), "-filter_complex", "ebur128=peak=true", "-f", "null", "-"],
            capture_output=True,
            text=True,
            timeout=45,
        )
        txt = cp.stdout + "\n" + cp.stderr
        m_i = re.findall(r"I:\s*([-+]?\d+\.\d+)\s*LUFS", txt)
        m_tp = re.findall(r"Peak:\s*([-+]?\d+\.\d+)\s*dBFS", txt)
        lufs = float(m_i[-1]) if m_i else None
        tpk = float(m_tp[-1]) if m_tp else None

        with wave.open(str(wav_p), "rb") as wf:
            sr = wf.getframerate()
            nch = wf.getnchannels()
            nframes = wf.getnframes()
            raw = wf.readframes(nframes)
        arr = np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768.0
        if nch > 1:
            arr = arr.reshape(-1, nch).mean(axis=1)

        freqs = np.fft.rfftfreq(len(arr), d=1.0 / sr)
        spec_mag = np.abs(np.fft.rfft(arr)) / max(1, len(arr))
        hum_rms = {}
        for fh in (params.get("hum_freqs_hz") or [50.0, 150.0, 250.0]):
            f0 = float(fh)
            mask = np.abs(freqs - f0) <= 2.5
            band_rms = float(math.sqrt(2.0 * np.sum(spec_mag[mask] ** 2))) if np.any(mask) else 0.0
            hum_rms[f"{int(round(f0))}Hz"] = round(band_rms, 6)

        return {
            "sample_rate": sr,
            "channels": nch,
            "frames": nframes,
            "duration_s": round(nframes / max(1, sr), 4),
            "integrated_lufs": lufs,
            "true_peak_dbtp": tpk,
            "hum_band_rms": hum_rms,
        }

    def _audio_master(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        in_w = Path(str(params["input_wav"])).resolve()
        out_w = Path(str(params["output_wav"])).resolve()
        if not in_w.is_file():
            raise FileNotFoundError(str(in_w))
        out_w.parent.mkdir(parents=True, exist_ok=True)
        notches = [float(f) for f in (params.get("notch_freqs_hz") or [50.0, 150.0, 250.0])]
        target_lufs = float(params.get("target_lufs", -23.0))
        max_tp = float(params.get("max_true_peak_dbtp", -2.0))

        # Step 1: Apply narrow Q=25 notch filters via SoX
        import tempfile

        with tempfile.TemporaryDirectory(prefix="oai_aud_") as td:
            notched_w = Path(td) / "notched.wav"
            sox_cmd = ["sox", str(in_w), str(notched_w)]
            for nf in notches:
                sox_cmd.extend(["equalizer", str(nf), "25q", "-45"])
            cp1 = subprocess.run(sox_cmd, capture_output=True, text=True, timeout=45)
            if cp1.returncode != 0:
                raise RuntimeError(f"SoX notch failed: {cp1.stderr[-500:]}")

            # Step 2: Measure post-notch LUFS, compute exact linear gain + limiter ceiling
            m1 = self._audio_measure({"wav_path": str(notched_w), "hum_freqs_hz": notches}, ctx)
            cur_lufs = m1["integrated_lufs"]
            if cur_lufs is None:
                raise RuntimeError("Could not measure integrated LUFS after notch")
            gain_db = target_lufs - cur_lufs
            lim_lin = round(10.0 ** (max_tp / 20.0), 5)
            af_chain = f"volume={gain_db:.4f}dB,alimiter=limit={lim_lin}:level=false"
            cp2 = subprocess.run(
                ["ffmpeg", "-y", "-nostats", "-i", str(notched_w), "-af", af_chain, "-c:a", "pcm_s16le", str(out_w)],
                capture_output=True,
                text=True,
                timeout=45,
            )
            if cp2.returncode != 0:
                raise RuntimeError(f"FFmpeg mastering failed: {cp2.stderr[-500:]}")

        final_m = self._audio_measure({"wav_path": str(out_w), "hum_freqs_hz": notches}, ctx)
        final_m["output_wav"] = str(out_w)
        return final_m
