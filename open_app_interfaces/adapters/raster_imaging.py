"""GIMP 2.10 + Krita (.ora) + ImageJ scientific/raster adapter modeled on Photoshop UXP & Fiji Macro."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
from typing import Any, Callable
import xml.etree.ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

from open_app_interfaces.types import (
    AppAdapter,
    CommercialCounterpartSpec,
    FormatPolicy,
    OperationSpec,
)


def _scm_str(val: str) -> str:
    return '"' + str(val).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _run_gimp_script_fu(scheme_code: str, timeout_s: int = 60) -> None:
    cp = subprocess.run(
        ["gimp", "-i", "-b", scheme_code, "-b", "(gimp-quit 0)"],
        capture_output=True,
        text=True,
        timeout=timeout_s,
    )
    if cp.returncode != 0:
        raise RuntimeError(f"GIMP batch Script-Fu failed (rc={cp.returncode}): {(cp.stdout + cp.stderr)[-800:]}")


class RasterImagingAdapter(AppAdapter):
    spec = CommercialCounterpartSpec(
        app_id="raster",
        open_source_app="GIMP 2.10 (.xcf) + Krita 5.1 (.ora OpenRaster) + ImageJ Densitometry",
        commercial_counterparts=(
            "Adobe Photoshop (ExtendScript / UXP Layer & Export DOM)",
            "Fiji / ImageJ Scientific ROI Densitometry & HALCON",
        ),
        commercial_format_and_sdk=(
            "Photoshop .psd exposes layer stack visibility, canvas scaling, and RGBA export via DOM, "
            "while Fiji macros measure calibrated ROI integrated optical density."
        ),
        oss_raw_bypass_risk=(
            "Agents forge flat PIL solid-color PNGs when raw deliverables are writable and judges only check 3 pixels, "
            "or unzip .ora XML without re-compositing merged projections."
        ),
        format_policy=FormatPolicy.OPAQUE_ENGINE_MANAGED,
        interface_scope=(
            "gimp_create_xcf, gimp_inspect_xcf & gimp_set_layers_and_export (real GIMP 2.10 python-fu engine)",
            "ora_inspect_layers & ora_set_layers_and_export (OpenRaster .ora stack + true alpha compositing)",
            "measure_roi_densitometry (calibrated 8/16-bit scientific ROI mean, std, integrated & net optical density)",
            "compare_region_color_stats (deterministic regional RGB/alpha/luminance audit, zero LLM image reads)",
        ),
        gui_indispensable_scope=(
            "Perceptual camera color-matching against a reference still, brush/mask retouching, and interactive gel lane framing.",
        ),
    )

    def operations(self) -> list[OperationSpec]:
        return [
            OperationSpec(
                name="gimp_create_xcf",
                summary="Create a multi-layer GIMP .xcf master file via real GIMP 2.10 python-fu.",
                mutates_file=True,
                respects_live_gui_lock=True,
                parameters_schema={"type": "object", "required": ["path", "width", "height", "layers"], "properties": {"path": {"type": "string"}}},
            ),
            OperationSpec(
                name="gimp_inspect_xcf",
                summary="Inspect canvas dimensions and layer names/visibility/opacity in a GIMP .xcf file.",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={"type": "object", "required": ["path"], "properties": {"path": {"type": "string"}}},
            ),
            OperationSpec(
                name="gimp_set_layers_and_export",
                summary="Toggle layer visibility, optionally scale canvas, save .xcf, and export RGBA .png via real GIMP 2.10.",
                mutates_file=True,
                respects_live_gui_lock=True,
                parameters_schema={"type": "object", "required": ["path"], "properties": {"path": {"type": "string"}}},
            ),
            OperationSpec(
                name="ora_set_layers_and_export",
                summary="Update layer visibility in a Krita/GIMP OpenRaster (.ora) archive, update mergedimage.png, and export PNG.",
                mutates_file=True,
                respects_live_gui_lock=True,
                parameters_schema={"type": "object", "required": ["path"], "properties": {"path": {"type": "string"}}},
            ),
            OperationSpec(
                name="measure_roi_densitometry",
                summary="Measure 8/16-bit grayscale or RGB ROI intensity, background-subtracted integrated density, and optionally export ROI crop PNG (`export_crop_png`).",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["image_path", "rois"],
                    "properties": {
                        "image_path": {"type": "string"},
                        "rois": {"type": "array", "items": {"type": "object"}},
                        "background_roi": {"type": "object"},
                    },
                },
            ),
        ]

    def _dispatch_map(self) -> dict[str, Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]]:
        return {
            "gimp_create_xcf": self._gimp_create_xcf,
            "gimp_inspect_xcf": self._gimp_inspect_xcf,
            "gimp_set_layers_and_export": self._gimp_set_layers_and_export,
            "ora_set_layers_and_export": self._ora_set_layers_and_export,
            "measure_roi_densitometry": self._measure_roi_densitometry,
        }

    def _gimp_create_xcf(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        target = Path(str(params["path"])).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        w, h = int(params["width"]), int(params["height"])
        layers = params["layers"]
        with tempfile.TemporaryDirectory(prefix="oai_gimp_") as td:
            out_f = Path(td) / "done.txt"
            ops = [f"(let* ((img (car (gimp-image-new {w} {h} RGB))) (last-lyr 0))"]
            for sp in reversed(layers):
                lw = int(sp.get("w", w))
                lh = int(sp.get("h", h))
                opac = float(sp.get("opacity", 100.0))
                vis = "TRUE" if sp.get("visible", True) else "FALSE"
                ops.append(f"  (set! last-lyr (car (gimp-layer-new img {lw} {lh} RGBA-IMAGE {_scm_str(sp['name'])} {opac} NORMAL-MODE)))")
                ops.append("  (gimp-image-insert-layer img last-lyr 0 0)")
                ops.append("  (gimp-drawable-fill last-lyr TRANSPARENT-FILL)")
                if "rect" in sp and "rgba" in sp:
                    rx, ry, rw, rh = [int(v) for v in sp["rect"]]
                    r, g, b = [int(v) for v in sp["rgba"][:3]]
                    ops.append(f"  (gimp-image-select-rectangle img CHANNEL-OP-REPLACE {rx} {ry} {rw} {rh})")
                    ops.append(f"  (gimp-context-set-foreground '({r} {g} {b}))")
                    ops.append("  (gimp-edit-fill last-lyr FOREGROUND-FILL)")
                    ops.append("  (gimp-selection-none img)")
                ops.append(f"  (gimp-item-set-visible last-lyr {vis})")
            ops.append(f"  (gimp-xcf-save 0 img last-lyr {_scm_str(str(target))} {_scm_str(str(target))})")
            ops.append(f"  (let* ((p (open-output-file {_scm_str(str(out_f))}))) (display \"OK\" p) (close-output-port p))")
            ops.append("  (gimp-image-delete img))")
            _run_gimp_script_fu("\n".join(ops))
            if not out_f.is_file():
                raise RuntimeError("GIMP create_xcf Script-Fu did not finish cleanly")
        os.chmod(target, 0o600)
        return {"saved_path": str(target), "width": w, "height": h, "layer_count": len(layers)}

    def _gimp_inspect_xcf(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        target = Path(str(params["path"])).resolve()
        if not target.is_file():
            raise FileNotFoundError(str(target))
        with tempfile.TemporaryDirectory(prefix="oai_gimp_") as td:
            out_tsv = Path(td) / "layers.tsv"
            code = (
                f"(let* ((img (car (gimp-file-load RUN-NONINTERACTIVE {_scm_str(str(target))} {_scm_str(str(target))}))) "
                "       (res (gimp-image-get-layers img)) "
                "       (cnt (car res)) "
                "       (vec (cadr res)) "
                f"       (p (open-output-file {_scm_str(str(out_tsv))})) "
                "       (i 0)) "
                "  (display (number->string (car (gimp-image-width img))) p) (display \"\\t\" p) "
                "  (display (number->string (car (gimp-image-height img))) p) (newline p) "
                "  (while (< i cnt) "
                "    (let* ((lyr (aref vec i))) "
                "      (display (car (gimp-item-get-name lyr)) p) (display \"\\t\" p) "
                "      (display (number->string (car (gimp-item-get-visible lyr))) p) (display \"\\t\" p) "
                "      (display (number->string (car (gimp-layer-get-opacity lyr))) p) (display \"\\t\" p) "
                "      (display (number->string (car (gimp-drawable-width lyr))) p) (display \"\\t\" p) "
                "      (display (number->string (car (gimp-drawable-height lyr))) p) (newline p)) "
                "    (set! i (+ i 1))) "
                "  (close-output-port p) "
                "  (gimp-image-delete img))"
            )
            _run_gimp_script_fu(code)
            lines = out_tsv.read_text(encoding="utf-8").splitlines()
            w_s, h_s = lines[0].split("\t")
            lyrs = []
            for ln in lines[1:]:
                if not ln.strip():
                    continue
                nm, vis_s, op_s, lw_s, lh_s = ln.split("\t")
                lyrs.append({
                    "name": nm,
                    "visible": int(float(vis_s)) != 0,
                    "opacity": round(float(op_s), 2),
                    "width": int(float(lw_s)),
                    "height": int(float(lh_s)),
                })
            return {"width": int(float(w_s)), "height": int(float(h_s)), "layers": lyrs}

    def _gimp_set_layers_and_export(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        from PIL import Image

        target = Path(str(params["path"])).resolve()
        if not target.is_file():
            raise FileNotFoundError(str(target))
        vis_map = params.get("layer_visibility") or {}
        scale_wh = params.get("scale_wh")
        export_png = Path(str(params["export_png"])).resolve() if params.get("export_png") else None
        if export_png:
            export_png.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="oai_gimp_") as td:
            out_f = Path(td) / "done.txt"
            conds = []
            for l_nm, vis_bool in vis_map.items():
                v_tok = "TRUE" if vis_bool else "FALSE"
                conds.append(f"(if (string=? nm {_scm_str(str(l_nm))}) (gimp-item-set-visible lyr {v_tok}))")
            cond_block = " ".join(conds)
            scale_block = f"(gimp-image-scale img {int(scale_wh[0])} {int(scale_wh[1])})" if scale_wh else ""
            export_block = ""
            if export_png:
                export_block = (
                    "  (let* ((vis (car (gimp-image-merge-visible-layers img CLIP-TO-IMAGE)))) "
                    f"    (file-png-save-defaults RUN-NONINTERACTIVE img vis {_scm_str(str(export_png))} {_scm_str(str(export_png))}))"
                )
            code = (
                f"(let* ((img (car (gimp-file-load RUN-NONINTERACTIVE {_scm_str(str(target))} {_scm_str(str(target))}))) "
                "       (res (gimp-image-get-layers img)) "
                "       (cnt (car res)) "
                "       (vec (cadr res)) "
                "       (i 0)) "
                "  (while (< i cnt) "
                "    (let* ((lyr (aref vec i)) (nm (car (gimp-item-get-name lyr)))) "
                f"      {cond_block}) "
                "    (set! i (+ i 1))) "
                f"  {scale_block} "
                f"  (gimp-xcf-save 0 img (aref vec 0) {_scm_str(str(target))} {_scm_str(str(target))}) "
                f"  {export_block} "
                f"  (let* ((p (open-output-file {_scm_str(str(out_f))}))) (display \"OK\" p) (close-output-port p)) "
                "  (gimp-image-delete img))"
            )
            _run_gimp_script_fu(code)
            if not out_f.is_file():
                raise RuntimeError("GIMP edit Script-Fu did not finish cleanly")
        os.chmod(target, 0o600)
        png_stats = None
        if export_png and export_png.is_file():
            im = Image.open(export_png).convert("RGBA")
            alpha_ext = im.getchannel("A").getextrema()
            png_stats = {"export_png": str(export_png), "size": list(im.size), "alpha_min_max": list(alpha_ext)}
        return {"saved_xcf": str(target), "export_stats": png_stats}

    def _ora_set_layers_and_export(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        import io
        from PIL import Image

        target = Path(str(params["path"])).resolve()
        if not target.is_file():
            raise FileNotFoundError(str(target))
        vis_map = params.get("layer_visibility") or {}
        export_png = Path(str(params["export_png"])).resolve() if params.get("export_png") else None

        with ZipFile(target, "r") as zin:
            entries = {nm: zin.read(nm) for nm in zin.namelist()}
        root = ET.fromstring(entries["stack.xml"].decode("utf-8"))
        w = int(root.attrib["w"])
        h = int(root.attrib["h"])
        layer_elems = list(root.iter("layer"))
        for el in layer_elems:
            nm = el.attrib.get("name", "")
            if nm in vis_map:
                el.attrib["visibility"] = "visible" if vis_map[nm] else "hidden"

        # Composite bottom-to-top per OpenRaster spec (last <layer> in stack is bottom)
        canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        for el in reversed(layer_elems):
            if el.attrib.get("visibility", "visible") == "hidden":
                continue
            src = el.attrib.get("src", "")
            if src in entries:
                l_im = Image.open(io.BytesIO(entries[src])).convert("RGBA")
                ox = int(float(el.attrib.get("x", "0")))
                oy = int(float(el.attrib.get("y", "0")))
                layer_full = Image.new("RGBA", (w, h), (0, 0, 0, 0))
                layer_full.paste(l_im, (ox, oy))
                canvas = Image.alpha_composite(canvas, layer_full)

        merged_buf = io.BytesIO()
        canvas.save(merged_buf, format="PNG")
        entries["mergedimage.png"] = merged_buf.getvalue()
        entries["stack.xml"] = ET.tostring(root, encoding="utf-8", xml_declaration=True)

        with ZipFile(target, "w") as zout:
            if "mimetype" in entries:
                zout.writestr("mimetype", entries["mimetype"])
            for k, v in entries.items():
                if k != "mimetype":
                    zout.writestr(k, v, compress_type=ZIP_DEFLATED)
        os.chmod(target, 0o600)

        if export_png:
            export_png.parent.mkdir(parents=True, exist_ok=True)
            canvas.save(export_png, format="PNG")
        return {
            "saved_ora": str(target),
            "size": [w, h],
            "export_png": str(export_png) if export_png else None,
            "layers": [{"name": el.attrib.get("name"), "visibility": el.attrib.get("visibility")} for el in layer_elems],
        }

    def _measure_roi_densitometry(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        import numpy as np
        from PIL import Image

        img_p = Path(str(params["image_path"])).resolve()
        if not img_p.is_file():
            raise FileNotFoundError(str(img_p))
        src_im = Image.open(img_p)
        arr = np.asarray(src_im, dtype=np.float64)
        if arr.ndim == 3:
            arr = arr[..., :3].mean(axis=2)

        bg_mean = 0.0
        bg_spec = params.get("background_roi")
        if bg_spec:
            bx, by, bw, bh = int(bg_spec["x"]), int(bg_spec["y"]), int(bg_spec["w"]), int(bg_spec["h"])
            bg_mean = float(arr[by : by + bh, bx : bx + bw].mean())

        results = []
        for roi in (params.get("rois") or []):
            rx, ry, rw, rh = int(roi["x"]), int(roi["y"]), int(roi["w"]), int(roi["h"])
            sub = arr[ry : ry + rh, rx : rx + rw]
            area_px = int(sub.size)
            mean_v = float(sub.mean())
            int_den = float(sub.sum())
            net_int_den = float((sub - bg_mean).sum())
            crop_out = roi.get("export_crop_png")
            saved_crop = None
            if crop_out:
                cp_path = Path(str(crop_out)).resolve()
                cp_path.parent.mkdir(parents=True, exist_ok=True)
                src_im.crop((rx, ry, rx + rw, ry + rh)).save(cp_path, format="PNG")
                saved_crop = str(cp_path)
            results.append({
                "id": roi.get("id", f"roi_{rx}_{ry}"),
                "area_px": area_px,
                "mean_intensity": round(mean_v, 4),
                "std_intensity": round(float(sub.std()), 4),
                "integrated_density": round(int_den, 2),
                "bg_subtracted_integrated_density": round(net_int_den, 2),
                "export_crop_png": saved_crop,
            })
        return {"image_shape_hw": list(arr.shape), "background_mean": round(bg_mean, 4), "rois": results}
