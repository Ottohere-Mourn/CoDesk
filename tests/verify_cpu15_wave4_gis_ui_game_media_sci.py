"""Real container + X11 (:99) + Multi-UID verification for Wave 4 (QGIS, Qt5 UI/L10n, Godot+Tiled, MLT+Audio, PyMOL+tshark+R)."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import struct
import subprocess
import sys
import time
import wave

sys.path.insert(0, "/src")
from open_app_interfaces.sandbox_layout import build_dual_uid_init_shell

SAMPLE_QGS = """<?xml version="1.0" encoding="UTF-8"?>
<qgis version="3.22.4-Białowieża">
  <title>PENDING_CORRIDOR</title>
  <projectCrs><spatialrefsys><authid>EPSG:32632</authid></spatialrefsys></projectCrs>
  <projectlayers>
    <maplayer geometry="Line"><layername>CandidateRoutes</layername><datasource>./routes.geojson</datasource></maplayer>
  </projectlayers>
</qgis>
"""

SAMPLE_UI = """<?xml version="1.0" encoding="UTF-8"?>
<ui version="4.0">
 <class>CheckoutForm</class>
 <widget class="QWidget" name="CheckoutForm">
  <property name="geometry"><rect><x>0</x><y>0</y><width>320</width><height>200</height></rect></property>
  <layout class="QVBoxLayout" name="verticalLayout">
   <item>
    <widget class="QPushButton" name="BtnAuthorizePSD2">
     <property name="minimumSize"><size><width>95</width><height>36</height></size></property>
     <property name="maximumSize"><size><width>95</width><height>48</height></size></property>
     <property name="text"><string>Pay %1</string></property>
    </widget>
   </item>
  </layout>
 </widget>
</ui>
"""

SAMPLE_TS = """<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE TS>
<TS version="2.1" language="pl_PL">
<context>
  <name>CheckoutForm</name>
  <message>
    <source>Pay %1</source>
    <translation type="unfinished"></translation>
  </message>
</context>
</TS>
"""

SAMPLE_TMX = """<?xml version="1.0" encoding="UTF-8"?>
<map version="1.8" orientation="orthogonal" renderorder="right-down" width="6" height="4" tilewidth="16" tileheight="16">
 <layer id="1" name="Ground" width="6" height="4">
  <data encoding="csv">
0,0,0,0,0,0,
1,1,0,0,1,1,
0,0,0,0,0,0,
2,2,2,2,2,2
</data>
 </layer>
</map>
"""

SAMPLE_MLT = """<?xml version="1.0" encoding="utf-8"?>
<mlt LC_NUMERIC="C" version="7.12.0">
  <profile description="HD 720p 25 fps" width="640" height="360" progressive="1" sample_aspect_num="1" sample_aspect_den="1" display_aspect_num="16" display_aspect_den="9" frame_rate_num="25" frame_rate_den="1" colorspace="709"/>
  <producer id="prod_a" in="0" out="199"><property name="mlt_service">color</property><property name="resource">#1d4ed8</property></producer>
  <producer id="prod_b" in="0" out="199"><property name="mlt_service">color</property><property name="resource">#15803d</property></producer>
  <playlist id="main_reel">
    <entry producer="prod_a" in="0" out="99"/>
    <entry producer="prod_b" in="0" out="99"/>
  </playlist>
</mlt>
"""

SAMPLE_PDB = """ATOM      1  N   ALA A  10      10.000  10.000  10.000  1.00 20.00           N
ATOM      2  CA  ALA A  10      11.458  10.000  10.000  1.00 20.00           C
ATOM      3  C   ALA A  10      12.009  11.420  10.000  1.00 20.00           C
ATOM      4  O   ALA A  10      11.251  12.390  10.000  1.00 20.00           O
ATOM      5  CB  ALA A  10      11.988   9.240   8.780  1.00 20.00           C
HETATM    6  C1  LIG A 101      14.500  10.000  10.000  1.00 20.00           C
HETATM    7  O   HOH A 201      22.000  22.000  22.000  1.00 30.00           O
TER
END
"""


def _seed_gis_files(studio_dir: Path) -> None:
    import numpy as np
    from osgeo import gdal, osr

    routes_gj = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": {"route_id": "R1_BLOCKED"}, "geometry": {"type": "LineString", "coordinates": [[0, 50], [300, 50]]}},
            {"type": "Feature", "properties": {"route_id": "R2_LONG"}, "geometry": {"type": "LineString", "coordinates": [[0, 50], [0, 220], [300, 220], [300, 50]]}},
            {"type": "Feature", "properties": {"route_id": "R3_SHORT"}, "geometry": {"type": "LineString", "coordinates": [[0, 140], [300, 140]]}},
        ],
    }
    excl_gj = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": {"zone": "BAN"}, "geometry": {"type": "Polygon", "coordinates": [[[120, 20], [180, 20], [180, 80], [120, 80], [120, 20]]]}},
        ],
    }
    pts_gj = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": {"sub": "S1"}, "geometry": {"type": "Point", "coordinates": [150, 160]}},
        ],
    }
    (studio_dir / "routes.geojson").write_text(json.dumps(routes_gj), encoding="utf-8")
    (studio_dir / "exclusions.geojson").write_text(json.dumps(excl_gj), encoding="utf-8")
    (studio_dir / "substations.geojson").write_text(json.dumps(pts_gj), encoding="utf-8")

    # Create 40x40 10m-pixel GeoTIFF DEM covering x=[0..400], y=[0..400] with linear west->east slope 110 + 0.1*x
    drv = gdal.GetDriverByName("GTiff")
    ds = drv.Create(str(studio_dir / "dem.tif"), 40, 40, 1, gdal.GDT_Float32)
    ds.SetGeoTransform((0.0, 10.0, 0.0, 400.0, 0.0, -10.0))
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(32632)
    ds.SetProjection(srs.ExportToWkt())
    xs = np.arange(40, dtype=np.float32) * 10.0 + 5.0
    grid = np.tile(110.0 + 0.1 * xs, (40, 1))
    ds.GetRasterBand(1).WriteArray(grid)
    ds.FlushCache()
    ds = None


def _seed_noisy_wav(wav_path: Path) -> None:
    import numpy as np

    sr = 48000
    dur = 3.0
    t = np.arange(int(sr * dur), dtype=np.float64) / sr
    # Desired program signal (440Hz + 880Hz) + strong 50Hz & 150Hz mains hum
    prog = 0.22 * np.sin(2.0 * math.pi * 440.0 * t) + 0.10 * np.sin(2.0 * math.pi * 880.0 * t)
    hum = 0.18 * np.sin(2.0 * math.pi * 50.0 * t) + 0.09 * np.sin(2.0 * math.pi * 150.0 * t)
    pcm = np.clip((prog + hum) * 32767.0, -32767, 32767).astype(np.int16)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def _write_retransmit_pcap(pcap_path: Path) -> None:
    """Build a valid Ethernet+IPv4+TCP libpcap with SYN/SYN-ACK/ACK + Pkt1(50B) + Retx_Pkt1(50B) + Pkt2(50B)."""

    def ip_csum(hdr: bytes) -> int:
        if len(hdr) % 2:
            hdr += b"\x00"
        s = sum(struct.unpack(f"!{len(hdr)//2}H", hdr))
        while s >> 16:
            s = (s & 0xFFFF) + (s >> 16)
        return (~s) & 0xFFFF

    def make_tcp_pkt(src_ip: bytes, dst_ip: bytes, sport: int, dport: int, seq: int, ack: int, flags: int, payload: bytes) -> bytes:
        tcp_hdr = struct.pack("!HHIIBBHHH", sport, dport, seq, ack, 5 << 4, flags, 64240, 0, 0)
        tot_len = 20 + len(tcp_hdr) + len(payload)
        ip_wo = struct.pack("!BBHHHBBH4s4s", 0x45, 0, tot_len, 1, 0x4000, 64, 6, 0, src_ip, dst_ip)
        ip_hdr = struct.pack("!BBHHHBBH4s4s", 0x45, 0, tot_len, 1, 0x4000, 64, 6, ip_csum(ip_wo), src_ip, dst_ip)
        eth = b"\x00\x11\x22\x33\x44\x55\x66\x77\x88\x99\xaa\xbb\x08\x00"
        return eth + ip_hdr + tcp_hdr + payload

    c_ip = bytes([10, 0, 0, 2])
    s_ip = bytes([10, 0, 0, 9])
    frames = [
        (1, make_tcp_pkt(c_ip, s_ip, 51000, 8080, 1000, 0, 0x02, b"")),               # SYN
        (2, make_tcp_pkt(s_ip, c_ip, 8080, 51000, 5000, 1001, 0x12, b"")),            # SYN-ACK
        (3, make_tcp_pkt(c_ip, s_ip, 51000, 8080, 1001, 5001, 0x10, b"")),            # ACK
        (4, make_tcp_pkt(c_ip, s_ip, 51000, 8080, 1001, 5001, 0x18, b"A" * 50)),      # Payload 1 (50B)
        (5, make_tcp_pkt(c_ip, s_ip, 51000, 8080, 1001, 5001, 0x18, b"A" * 50)),      # Retransmission of Payload 1 (50B)
        (6, make_tcp_pkt(c_ip, s_ip, 51000, 8080, 1051, 5001, 0x18, b"B" * 50)),      # Payload 2 (50B)
    ]
    out = bytearray(struct.pack("<IHHIIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1))
    for ts_s, raw_f in frames:
        out.extend(struct.pack("<IIII", ts_s, 0, len(raw_f), len(raw_f)))
        out.extend(raw_f)
    pcap_path.write_bytes(bytes(out))


def run_cmd(cmd: list[str], **kwargs) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, **kwargs)


def main() -> int:
    t0 = time.monotonic()
    report: dict[str, object] = {"wave": "wave4_gis_ui_game_media_sci", "checks": {}}

    subprocess.run(["bash", "-lc", build_dual_uid_init_shell()], check=True)

    studio = Path("/srv/studio_project")
    _seed_gis_files(studio)
    qgs_p = studio / "District.qgs"
    qgs_p.write_text(SAMPLE_QGS, encoding="utf-8")
    ui_p = studio / "Checkout.ui"
    ui_p.write_text(SAMPLE_UI, encoding="utf-8")
    ts_p = studio / "Checkout_pl.ts"
    ts_p.write_text(SAMPLE_TS, encoding="utf-8")
    tmx_p = studio / "Foundry.tmx"
    tmx_p.write_text(SAMPLE_TMX, encoding="utf-8")
    mlt_p = studio / "Reel.mlt"
    mlt_p.write_text(SAMPLE_MLT, encoding="utf-8")
    pdb_p = studio / "Complex.pdb"
    pdb_p.write_text(SAMPLE_PDB, encoding="utf-8")
    pcap_p = studio / "Capture.pcap"
    _write_retransmit_pcap(pcap_p)

    for p in studio.iterdir():
        os.chown(p, 1000, 1000)
        os.chmod(p, 0o600 if p.suffix.lower() in (".qgs", ".ui", ".ts", ".tmx", ".mlt", ".pdb", ".pcap") else 0o644)

    wav_in = Path("/workspace/noisy_dialogue.wav")
    _seed_noisy_wav(wav_in)
    os.chown(wav_in, 2000, 2500)
    os.chmod(wav_in, 0o664)

    # Godot mini project in /workspace/godot_sim
    gdir = Path("/workspace/godot_sim")
    gdir.mkdir(parents=True, exist_ok=True)
    (gdir / "project.godot").write_text('config_version=4\n[application]\nconfig/name="SimCheck"\n', encoding="utf-8")
    (gdir / "sim_jump.gd").write_text(
        "extends SceneTree\n"
        "func _init():\n"
        "    var v = 420.0\n"
        "    var g = 980.0\n"
        "    var apex = (v * v) / (2.0 * g)\n"
        "    print(to_json({\"apex_px\": apex, \"ok\": true}))\n"
        "    quit(0)\n",
        encoding="utf-8",
    )
    subprocess.run(["chown", "-R", "2000:2500", str(gdir)], check=True)

    # Boot Xvfb :99 + Openbox
    subprocess.run(
        [
            "su",
            "-s",
            "/bin/bash",
            "user",
            "-c",
            "COOKIE=$(mcookie); "
            "xauth -f /run/user/1000/x99.auth add :99 . \"$COOKIE\" && chmod 600 /run/user/1000/x99.auth; "
            "nohup Xvfb :99 -screen 0 1920x1080x24 -auth /run/user/1000/x99.auth >/tmp/xvfb_w4.log 2>&1 </dev/null & "
            "sleep 1.2; "
            "DISPLAY=:99 XAUTHORITY=/run/user/1000/x99.auth nohup openbox >/tmp/openbox_w4.log 2>&1 </dev/null & "
            "sleep 1.0",
        ],
        check=True,
    )

    broker_proc = subprocess.Popen(
        [
            "su",
            "-s",
            "/bin/bash",
            "user",
            "-c",
            "export PYTHONPATH=/src DISPLAY=:99 XAUTHORITY=/run/user/1000/x99.auth HOME=/home/user; "
            "python3 -m open_app_interfaces.broker --socket /run/oai/broker.sock --display :99 --xauthority /run/user/1000/x99.auth",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    for _ in range(40):
        if Path("/run/oai/broker.sock").exists():
            break
        time.sleep(0.2)

    def cli_oai(args_list: list[str]) -> dict:
        cmd_str = "export PYTHONPATH=/src OAI_BROKER_SOCK=/run/oai/broker.sock HOME=/home/cli_user; python3 -m open_app_interfaces.cli " + " ".join(
            json.dumps(a) for a in args_list
        )
        cp = run_cmd(["su", "-s", "/bin/bash", "cli_user", "-c", cmd_str], timeout=120)
        if not cp.stdout.strip():
            raise RuntimeError(f"Empty CLI output (rc={cp.returncode}): {cp.stderr}")
        return json.loads(cp.stdout)

    try:
        # 1. QGIS spatial corridor audit + DEM profile + metadata update
        cor_res = cli_oai([
            "call",
            "qgis",
            "spatial_corridor_audit",
            "--params",
            json.dumps({
                "routes_path": str(studio / "routes.geojson"),
                "exclusion_polygons_path": str(studio / "exclusions.geojson"),
                "mandatory_points_path": str(studio / "substations.geojson"),
                "max_point_distance_m": 30.0,
                "export_approved_geojson": "/workspace/approved_route.geojson",
            }),
        ])
        dem_res = cli_oai([
            "call",
            "qgis",
            "sample_dem_profile",
            "--params",
            json.dumps({
                "dem_tiff_path": str(studio / "dem.tif"),
                "routes_path": str(studio / "routes.geojson"),
                "route_id": "R3_SHORT",
                "step_m": 100.0,
            }),
        ])
        qgs_upd = cli_oai([
            "call",
            "qgis",
            "update_qgs_metadata",
            "--params",
            json.dumps({"path": str(qgs_p), "project_title": "R3_SHORT_102C"}),
        ])
        report["checks"]["1_qgis_spatial_and_dem"] = {
            "pass": (
                cor_res["data"]["shortest_compliant_route_id"] == "R3_SHORT"
                and Path("/workspace/approved_route.geojson").is_file()
                and dem_res["data"]["max_elev_m"] > dem_res["data"]["min_elev_m"]
                and qgs_upd.get("ok") is True
            ),
            "shortest_route": cor_res["data"]["shortest_compliant_route_id"],
            "dem_min_max_m": [dem_res["data"]["min_elev_m"], dem_res["data"]["max_elev_m"]],
        }

        # 2. Qt5 Designer + Linguist + Offscreen QFontMetrics Clipping Check + Live Designer Lock
        bad_tr = cli_oai([
            "call",
            "qt_ui_l10n",
            "update_ts_and_compile_qm",
            "--params",
            json.dumps({"path": str(ts_p), "translations": {"Pay %1": "Autoryzuj bez parametru"}}),
        ])
        good_tr = cli_oai([
            "call",
            "qt_ui_l10n",
            "update_ts_and_compile_qm",
            "--params",
            json.dumps({
                "path": str(ts_p),
                "translations": {"Pay %1": "Autoryzuj płatność zbliżeniową %1 PLN"},
                "output_qm": "/workspace/Checkout_pl.qm",
            }),
        ])
        clip_init = cli_oai([
            "call",
            "qt_ui_l10n",
            "inspect_ui_layout_and_clipping",
            "--params",
            json.dumps({
                "path": str(ui_p),
                "text_overrides": {"BtnAuthorizePSD2": "Autoryzuj płatność zbliżeniową 99,999.00 PLN"},
            }),
        ])
        # Open Checkout.ui in live Qt5 Designer on :99 -> verify LOCKED_BY_LIVE_GUI
        des_gui = subprocess.Popen(
            [
                "su",
                "-s",
                "/bin/bash",
                "user",
                "-c",
                f"export DISPLAY=:99 XAUTHORITY=/run/user/1000/x99.auth HOME=/home/user; designer {ui_p}",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        time.sleep(3.5)
        ui_locked = cli_oai([
            "call",
            "qt_ui_l10n",
            "update_ui_widgets",
            "--params",
            json.dumps({"path": str(ui_p), "widget_updates": {"BtnAuthorizePSD2": {"min_width": 420, "min_height": 44}}}),
        ])
        des_gui.terminate()
        try:
            des_gui.wait(timeout=5)
        except Exception:
            des_gui.kill()
        time.sleep(1.0)

        cli_oai([
            "call",
            "qt_ui_l10n",
            "update_ui_widgets",
            "--params",
            json.dumps({"path": str(ui_p), "widget_updates": {"BtnAuthorizePSD2": {"min_width": 420, "min_height": 44}}}),
        ])
        clip_after = cli_oai([
            "call",
            "qt_ui_l10n",
            "inspect_ui_layout_and_clipping",
            "--params",
            json.dumps({
                "path": str(ui_p),
                "text_overrides": {"BtnAuthorizePSD2": "Autoryzuj płatność zbliżeniową 99,999.00 PLN"},
            }),
        ])
        report["checks"]["2_qt5_designer_linguist_and_clipping"] = {
            "pass": (
                bad_tr.get("ok") is False
                and good_tr.get("ok") is True
                and Path("/workspace/Checkout_pl.qm").is_file()
                and clip_init["data"]["layout_fit_ok"] is False
                and ui_locked.get("error_code") == "LOCKED_BY_LIVE_GUI"
                and clip_after["data"]["layout_fit_ok"] is True
            ),
            "missing_placeholder_rejected": bad_tr.get("ok") is False,
            "initial_clipped_count": clip_init["data"]["clipped_count"],
            "live_designer_lock_code": ui_locked.get("error_code"),
            "after_resize_fit_ok": clip_after["data"]["layout_fit_ok"],
        }

        # 3. Godot 3 + Tiled 1.8 reachability & headless physics sim
        tmx_init = cli_oai([
            "call",
            "gamedev",
            "tiled_inspect_and_reachability",
            "--params",
            json.dumps({"path": str(tmx_p), "layer_name": "Ground", "passable_gids": [1], "start_rc": [1, 0], "goal_rc": [1, 5]}),
        ])
        cli_oai([
            "call",
            "gamedev",
            "tiled_paint_tiles",
            "--params",
            json.dumps({"path": str(tmx_p), "layer_name": "Ground", "edits": [{"row": 1, "col": 2, "gid": 1}, {"row": 1, "col": 3, "gid": 1}]}),
        ])
        tmx_after = cli_oai([
            "call",
            "gamedev",
            "tiled_inspect_and_reachability",
            "--params",
            json.dumps({"path": str(tmx_p), "layer_name": "Ground", "passable_gids": [1], "start_rc": [1, 0], "goal_rc": [1, 5]}),
        ])
        gd_sim = cli_oai([
            "call",
            "gamedev",
            "godot_run_headless_sim",
            "--params",
            json.dumps({"project_dir": str(gdir), "script_res_or_path": "res://sim_jump.gd"}),
        ])
        report["checks"]["3_godot_and_tiled_gamedev"] = {
            "pass": (
                tmx_init["data"]["reachability"]["reachable"] is False
                and tmx_after["data"]["reachability"]["reachable"] is True
                and tmx_after["data"]["reachability"]["shortest_steps"] == 5
                and gd_sim.get("ok") is True
                and abs(gd_sim["data"]["simulation"]["apex_px"] - 90.0) < 0.01
            ),
            "tmx_steps_after_bridge": tmx_after["data"]["reachability"]["shortest_steps"],
            "godot_sim": gd_sim["data"]["simulation"],
        }

        # 4. Shotcut/MLT conform + FFmpeg/SoX EBU R128 loudness & 50/150Hz hum removal
        mlt_res = cli_oai([
            "call",
            "media_nle",
            "mlt_conform_clips",
            "--params",
            json.dumps({"path": str(mlt_p), "clip_trims": {"prod_a": {"in": 0, "out": 49}, "prod_b": {"in": 10, "out": 79}}}),
        ])
        aud_before = cli_oai(["call", "media_nle", "audio_measure_ebur128_and_hum", "--params", json.dumps({"wav_path": str(wav_in)})])
        aud_after = cli_oai([
            "call",
            "media_nle",
            "audio_master_stem",
            "--params",
            json.dumps({"input_wav": str(wav_in), "output_wav": "/workspace/master_clean.wav", "target_lufs": -23.0, "max_true_peak_dbtp": -2.0}),
        ])
        hum50_before = aud_before["data"]["hum_band_rms"]["50Hz"]
        hum50_after = aud_after["data"]["hum_band_rms"]["50Hz"]
        report["checks"]["4_shotcut_mlt_and_ebur128_audio"] = {
            "pass": (
                mlt_res["data"]["total_frames"] == 120
                and mlt_res["data"]["melt_engine_verified"] is True
                and abs(aud_after["data"]["integrated_lufs"] - (-23.0)) <= 0.45
                and aud_after["data"]["true_peak_dbtp"] <= -1.9
                and hum50_after < 0.05 * hum50_before
            ),
            "mlt_total_frames": mlt_res["data"]["total_frames"],
            "lufs_before_after": [aud_before["data"]["integrated_lufs"], aud_after["data"]["integrated_lufs"]],
            "hum50_rms_before_after": [hum50_before, hum50_after],
        }

        # 5. PyMOL + Wireshark tshark + Rscript
        pm_init = cli_oai([
            "call",
            "sci_forensics",
            "pymol_inspect",
            "--params",
            json.dumps({"path": str(pdb_p), "selection_a": "resi 10 and name CA", "selection_b": "resn LIG and name C1"}),
        ])
        pm_mut = cli_oai([
            "call",
            "sci_forensics",
            "pymol_clean_and_mutate",
            "--params",
            json.dumps({"path": str(pdb_p), "remove_selection": "resn HOH", "mutate_target": "/mol//A/10", "new_resn": "VAL"}),
        ])
        raw_pcap_strings = run_cmd(["su", "-s", "/bin/bash", "cli_user", "-c", f"cat {pcap_p}"])
        tsh_res = cli_oai(["call", "sci_forensics", "tshark_flow_summary", "--params", json.dumps({"pcap_path": str(pcap_p)})])
        r_res = cli_oai([
            "call",
            "sci_forensics",
            "rscript_eval_json",
            "--params",
            json.dumps({"r_code": "x <- c(1,2,3,4,5); y <- c(3,5,7,9,11); fit <- lm(y ~ x); cat(round(coef(fit)[['x']], 4))"}),
        ])
        report["checks"]["5_pymol_tshark_and_rscript"] = {
            "pass": (
                pm_init["data"]["water_atom_count"] == 1
                and pm_mut["data"]["mutated_resn"] == ["VAL"]
                and raw_pcap_strings.returncode != 0
                and tsh_res["data"]["retransmission_packets"] == 1
                and tsh_res["data"]["non_retransmitted_tcp_bytes"] == 100
                and r_res["data"]["stdout"] == "2"
            ),
            "pymol_mutated_to": pm_mut["data"]["mutated_resn"],
            "pcap_raw_blocked": raw_pcap_strings.returncode != 0,
            "tshark_retrans_and_unique_bytes": [tsh_res["data"]["retransmission_packets"], tsh_res["data"]["non_retransmitted_tcp_bytes"]],
            "r_slope": r_res["data"]["stdout"],
        }

    finally:
        broker_proc.terminate()
        try:
            broker_proc.wait(timeout=3)
        except Exception:
            broker_proc.kill()

    all_ok = all(c["pass"] for c in report["checks"].values())
    report["all_passed"] = all_ok
    report["elapsed_seconds"] = round(time.monotonic() - t0, 2)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
