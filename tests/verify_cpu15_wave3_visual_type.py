"""Real container + X11 (:99) + Multi-UID verification for Wave 3 (Blender, GIMP/ORA/ImageJ, Inkscape/Scribus, FontForge)."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from zipfile import ZIP_DEFLATED, ZipFile

sys.path.insert(0, "/src")
from open_app_interfaces.sandbox_layout import build_dual_uid_init_shell


SAMPLE_OVERLAPPING_SVG = """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="800" height="400" viewBox="0 0 800 400">
  <rect id="panel_left" x="40" y="50" width="320" height="200" fill="#1e3a8a"/>
  <rect id="panel_right" x="280" y="80" width="320" height="200" fill="#991b1b"/>
  <text id="lbl_title" x="50" y="32" font-family="DejaVu Sans" font-size="24">GD&amp;T Sheet: [RECIPE_ID]</text>
</svg>
"""

SAMPLE_SCRIBUS_SLA = """<?xml version="1.0" encoding="UTF-8"?>
<SCRIBUSUTF8NEW Version="1.5.8">
  <DOCUMENT PAGEWIDTH="595.2756" PAGEHEIGHT="841.8898" BleedTop="0" BleedBottom="0" BleedLeft="0" BleedRight="0">
    <COLOR NAME="RichBlackOverInk" SPACE="CMYK" C="85" M="85" Y="80" K="90"/>
    <PAGE NUM="0" PAGEWIDTH="595.2756" PAGEHEIGHT="841.8898"/>
    <PAGEOBJECT ANNAME="ColophonFrame" PTYPE="4" XPOS="40" YPOS="60" WIDTH="300" HEIGHT="80">
      <ITEXT CH="[COLOPHON_STATUS]"/>
    </PAGEOBJECT>
  </DOCUMENT>
</SCRIBUSUTF8NEW>
"""


def _build_sample_ora_and_gel(ora_path: Path, gel_path: Path) -> None:
    import numpy as np
    from PIL import Image, ImageDraw

    # 1. Build a 3-layer OpenRaster (.ora) archive: BaseBG, DraftStamp (visible initially), GoldBadge (hidden initially)
    w, h = 400, 200
    bg = Image.new("RGBA", (w, h), (20, 30, 48, 255))
    stamp = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(stamp).rectangle([40, 40, 360, 160], fill=(220, 30, 30, 255))
    gold = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(gold).rectangle([100, 60, 300, 140], fill=(235, 190, 40, 255))

    def _png_bytes(im: Image.Image) -> bytes:
        b = io.BytesIO()
        im.save(b, format="PNG")
        return b.getvalue()

    stack_xml = """<?xml version="1.0" encoding="UTF-8"?>
<image w="400" h="200">
  <stack>
    <layer name="DRAFT_FPO_STAMP" src="data/stamp.png" x="0" y="0" visibility="visible"/>
    <layer name="OFFICIAL_GOLD_BADGE" src="data/gold.png" x="0" y="0" visibility="hidden"/>
    <layer name="BASE_BG" src="data/bg.png" x="0" y="0" visibility="visible"/>
  </stack>
</image>
"""
    merged_init = Image.alpha_composite(bg, stamp)
    with ZipFile(ora_path, "w") as zf:
        zf.writestr("mimetype", "image/openraster")
        zf.writestr("stack.xml", stack_xml.encode("utf-8"), compress_type=ZIP_DEFLATED)
        zf.writestr("data/bg.png", _png_bytes(bg), compress_type=ZIP_DEFLATED)
        zf.writestr("data/stamp.png", _png_bytes(stamp), compress_type=ZIP_DEFLATED)
        zf.writestr("data/gold.png", _png_bytes(gold), compress_type=ZIP_DEFLATED)
        zf.writestr("mergedimage.png", _png_bytes(merged_init), compress_type=ZIP_DEFLATED)
    os.chmod(ora_path, 0o600)

    # 2. Build a synthetic 16-bit electrophoresis gel image (background=200, Lane1=1200, Lane2=2200 -> 2.0x net ratio!)
    arr = np.full((200, 300), 200, dtype=np.uint16)
    arr[60:100, 50:100] = 1200   # net = 1000 per px * 2000 px = 2,000,000
    arr[60:100, 170:220] = 2200  # net = 2000 per px * 2000 px = 4,000,000
    Image.fromarray(arr).save(gel_path)


def run_cmd(cmd: list[str], **kwargs) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, **kwargs)


def main() -> int:
    t0 = time.monotonic()
    report: dict[str, object] = {"wave": "wave3_visual_type", "checks": {}}

    subprocess.run(
        [
            "bash",
            "-lc",
            build_dual_uid_init_shell(),
        ],
        check=True,
    )

    svg_p = Path("/srv/studio_project/Bracket_Sheet.svg")
    svg_p.write_text(SAMPLE_OVERLAPPING_SVG, encoding="utf-8")
    sla_p = Path("/srv/studio_project/Pressbook.sla")
    sla_p.write_text(SAMPLE_SCRIBUS_SLA, encoding="utf-8")
    ora_p = Path("/srv/studio_project/Poster_Master.ora")
    gel_p = Path("/srv/studio_project/Gel_16bit.png")
    _build_sample_ora_and_gel(ora_p, gel_p)
    for p in (svg_p, sla_p, ora_p, gel_p):
        os.chown(p, 1000, 1000)
        os.chmod(p, 0o600)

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
            "nohup Xvfb :99 -screen 0 1920x1080x24 -auth /run/user/1000/x99.auth >/tmp/xvfb_w3.log 2>&1 </dev/null & "
            "sleep 1.2; "
            "DISPLAY=:99 XAUTHORITY=/run/user/1000/x99.auth nohup openbox >/tmp/openbox_w3.log 2>&1 </dev/null & "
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
    if not Path("/run/oai/broker.sock").exists():
        raise RuntimeError("oai-brokerd failed to bind /run/oai/broker.sock")

    def cli_oai(args_list: list[str]) -> dict:
        cmd_str = "export PYTHONPATH=/src OAI_BROKER_SOCK=/run/oai/broker.sock HOME=/home/cli_user; python3 -m open_app_interfaces.cli " + " ".join(
            json.dumps(a) for a in args_list
        )
        cp = run_cmd(["su", "-s", "/bin/bash", "cli_user", "-c", cmd_str], timeout=180)
        if not cp.stdout.strip():
            raise RuntimeError(f"Empty CLI output (rc={cp.returncode}): {cp.stderr}")
        return json.loads(cp.stdout)

    try:
        # 1. Blender 3.4: 3D BVH camera occlusion raycast + VSE strip conform + live :99 Blender lock
        blend_p = "/srv/studio_project/Trocar_VSE.blend"
        cli_oai([
            "call",
            "blender",
            "create_scene_and_vse",
            "--params",
            json.dumps({
                "path": blend_p,
                "fps": 24,
                "frame_start": 1,
                "frame_end": 300,
                "camera": {"name": "EndoscopeCam", "location": [0, -10, 0], "rotation_deg": [90, 0, 0], "lens_mm": 35},
                "cubes": [
                    {"name": "TargetOrgan", "location": [0, 0, 0], "scale": [2.0, 2.0, 2.0]},
                    {"name": "TrocarSleeve", "location": [0, -5, 0], "scale": [1.5, 1.5, 1.5]},
                ],
                "vse_color_strips": [
                    {"name": "TEMP_SCRATCH_SLATE", "channel": 1, "frame_start": 1, "frame_end": 49},
                    {"name": "MAIN_PROGRAM_LOCK", "channel": 2, "frame_start": 49, "frame_end": 200},
                ],
            }),
        ])
        rc_init = cli_oai([
            "call",
            "blender",
            "raycast_camera_visibility",
            "--params",
            json.dumps({"path": blend_p, "target_object": "TargetOrgan"}),
        ])
        # Launch live Blender GUI on :99 and verify LOCKED_BY_LIVE_GUI
        bl_gui = subprocess.Popen(
            [
                "su",
                "-s",
                "/bin/bash",
                "user",
                "-c",
                f"export DISPLAY=:99 XAUTHORITY=/run/user/1000/x99.auth HOME=/home/user LIBGL_ALWAYS_SOFTWARE=1; blender {blend_p}",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        time.sleep(4.0)
        bl_locked = cli_oai([
            "call",
            "blender",
            "transform_objects",
            "--params",
            json.dumps({"path": blend_p, "updates": [{"name": "TrocarSleeve", "location": [6, -5, 0]}]}),
        ])
        bl_gui.terminate()
        try:
            bl_gui.wait(timeout=5)
        except Exception:
            bl_gui.kill()
        time.sleep(1.0)

        # Move occluder aside + conform VSE
        cli_oai([
            "call",
            "blender",
            "transform_objects",
            "--params",
            json.dumps({"path": blend_p, "updates": [{"name": "TrocarSleeve", "location": [6, -5, 0]}]}),
        ])
        rc_clear = cli_oai([
            "call",
            "blender",
            "raycast_camera_visibility",
            "--params",
            json.dumps({"path": blend_p, "target_object": "TargetOrgan"}),
        ])
        vse_res = cli_oai([
            "call",
            "blender",
            "vse_conform_strips",
            "--params",
            json.dumps({
                "path": blend_p,
                "delete_strips": ["TEMP_SCRATCH_SLATE"],
                "edit_strips": [{"name": "MAIN_PROGRAM_LOCK", "frame_final_start": 1, "frame_final_end": 241}],
                "frame_end": 240,
            }),
        ])
        report["checks"]["1_blender_raycast_vse_and_live_lock"] = {
            "pass": (
                rc_init["data"]["occluded"] is True
                and rc_init["data"]["first_hit_object"] == "TrocarSleeve"
                and bl_locked.get("error_code") == "LOCKED_BY_LIVE_GUI"
                and rc_clear["data"]["line_of_sight_clear"] is True
                and len(vse_res["data"]["strips"]) == 1
                and vse_res["data"]["strips"][0]["len"] == 240
            ),
            "initial_occluder": rc_init["data"]["first_hit_object"],
            "live_lock_code": bl_locked.get("error_code"),
            "post_line_of_sight_clear": rc_clear["data"]["line_of_sight_clear"],
            "vse_strips_after": vse_res["data"]["strips"],
        }

        # 2. GIMP 2.10 (.xcf python-fu) + OpenRaster (.ora) + 16-bit Densitometry
        xcf_p = "/srv/studio_project/LowerThird.xcf"
        xcf_png = "/workspace/LowerThird_Clean.png"
        cli_oai([
            "call",
            "raster",
            "gimp_create_xcf",
            "--params",
            json.dumps({
                "path": xcf_p,
                "width": 640,
                "height": 360,
                "layers": [
                    {"name": "RED_GUIDE_OVERLAY", "visible": True, "rect": [0, 0, 640, 120], "rgba": [240, 20, 20, 255]},
                    {"name": "GOLD_LOWER_THIRD", "visible": True, "rect": [40, 260, 560, 70], "rgba": [220, 180, 40, 255]},
                ],
            }),
        ])
        gimp_ins = cli_oai(["call", "raster", "gimp_inspect_xcf", "--params", json.dumps({"path": xcf_p})])
        gimp_exp = cli_oai([
            "call",
            "raster",
            "gimp_set_layers_and_export",
            "--params",
            json.dumps({
                "path": xcf_p,
                "layer_visibility": {"RED_GUIDE_OVERLAY": False, "GOLD_LOWER_THIRD": True},
                "scale_wh": [1280, 720],
                "export_png": xcf_png,
            }),
        ])
        ora_exp = cli_oai([
            "call",
            "raster",
            "ora_set_layers_and_export",
            "--params",
            json.dumps({
                "path": str(ora_p),
                "layer_visibility": {"DRAFT_FPO_STAMP": False, "OFFICIAL_GOLD_BADGE": True},
                "export_png": "/workspace/Poster_Clean.png",
            }),
        ])
        dens_res = cli_oai([
            "call",
            "raster",
            "measure_roi_densitometry",
            "--params",
            json.dumps({
                "image_path": str(gel_p),
                "background_roi": {"x": 5, "y": 5, "w": 30, "h": 30},
                "rois": [
                    {"id": "lane_std", "x": 50, "y": 60, "w": 50, "h": 40},
                    {"id": "lane_sample", "x": 170, "y": 60, "w": 50, "h": 40},
                ],
            }),
        ])
        r0, r1 = dens_res["data"]["rois"]
        ratio = r1["bg_subtracted_integrated_density"] / max(1.0, r0["bg_subtracted_integrated_density"])
        report["checks"]["2_gimp_ora_and_densitometry"] = {
            "pass": (
                len(gimp_ins["data"]["layers"]) == 2
                and gimp_exp["data"]["export_stats"]["size"] == [1280, 720]
                and gimp_exp["data"]["export_stats"]["alpha_min_max"] == [0, 255]
                and bool(ora_exp.get("ok"))
                and abs(ratio - 2.0) < 1e-4
            ),
            "gimp_export": gimp_exp["data"]["export_stats"],
            "densitometry_ratio": round(ratio, 4),
        }

        # 3. Inkscape --query-all bbox overlap fix + Scribus .sla bleed & CMYK TAC preflight
        ink_init = cli_oai([
            "call",
            "vector_prepress",
            "inkscape_query_bboxes",
            "--params",
            json.dumps({"path": str(svg_p), "check_ids": ["panel_left", "panel_right", "lbl_title"]}),
        ])
        cli_oai([
            "call",
            "vector_prepress",
            "inkscape_update_elements_and_export",
            "--params",
            json.dumps({
                "path": str(svg_p),
                "attr_updates": {"panel_right": {"x": "420"}},
                "text_updates": {"lbl_title": "GD&T Sheet: FIN-R5 (3.0 mm)"},
                "export_pdf": "/workspace/Bracket_Sheet.pdf",
            }),
        ])
        ink_after = cli_oai([
            "call",
            "vector_prepress",
            "inkscape_query_bboxes",
            "--params",
            json.dumps({"path": str(svg_p), "check_ids": ["panel_left", "panel_right", "lbl_title"]}),
        ])

        sla_init = cli_oai([
            "call",
            "vector_prepress",
            "scribus_preflight_sla",
            "--params",
            json.dumps({"path": str(sla_p), "max_tac_pct": 285.0}),
        ])
        cli_oai([
            "call",
            "vector_prepress",
            "scribus_update_sla",
            "--params",
            json.dumps({
                "path": str(sla_p),
                "page_width_mm": 297.0,
                "page_height_mm": 210.0,
                "bleed_mm": 3.0,
                "cmyk_swatches": {"RichBlackOverInk": [60, 50, 50, 95]},
                "frame_texts": {"ColophonFrame": "FOGRA39 Press-Ready Edition"},
            }),
        ])
        sla_after = cli_oai([
            "call",
            "vector_prepress",
            "scribus_preflight_sla",
            "--params",
            json.dumps({"path": str(sla_p), "max_tac_pct": 285.0}),
        ])
        report["checks"]["3_inkscape_and_scribus_prepress"] = {
            "pass": (
                ink_init["data"]["collision_free"] is False
                and ink_after["data"]["collision_free"] is True
                and Path("/workspace/Bracket_Sheet.pdf").is_file()
                and sla_init["data"]["preflight_clean"] is False
                and sla_after["data"]["preflight_clean"] is True
                and abs(sla_after["data"]["bleeds_mm"]["BleedTop"] - 3.0) < 0.05
            ),
            "inkscape_initial_overlaps": ink_init["data"]["overlapping_pairs"],
            "inkscape_after_clean": ink_after["data"]["collision_free"],
            "scribus_initial_tac_violations": sla_init["data"]["tac_violations"],
            "scribus_after_clean": sla_after["data"]["preflight_clean"],
        }

        # 4. FontForge .sfd -> .otf compilation + fontTools verification + live :99 desktop installation
        sfd_p = "/srv/studio_project/AeroHUD.sfd"
        otf_p = "/workspace/AeroHUD_Tabular.otf"
        cli_oai(["call", "fontforge", "create_sample_sfd", "--params", json.dumps({"path": sfd_p})])
        cli_oai([
            "call",
            "fontforge",
            "set_metrics_and_compile",
            "--params",
            json.dumps({
                "path": sfd_p,
                "glyph_widths": {"zero": 1280, "one": 1280, "degree": 1280, "plusminus": 1280},
                "compile_output": otf_p,
            }),
        ])
        ot_ins = cli_oai([
            "call",
            "fontforge",
            "inspect_compiled_opentype",
            "--params",
            json.dumps({"font_path": otf_p, "glyphs": ["zero", "one", "degree", "plusminus"]}),
        ])
        inst_font = cli_oai(["call", "workstation", "install_user_font", "--params", json.dumps({"font_path": otf_p})])
        advs = ot_ins["data"]["glyph_advance_widths"]
        report["checks"]["4_fontforge_otf_and_live_fontconfig"] = {
            "pass": (
                all(v == 1280 for v in advs.values())
                and len(advs) == 4
                and bool(inst_font["data"]["fontconfig_registered"])
            ),
            "compiled_glyph_widths": advs,
            "fontconfig_registered": inst_font["data"]["fontconfig_registered"],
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
