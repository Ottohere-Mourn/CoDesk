"""Inkscape 1.2 + Scribus 1.5.8 vector/prepress adapter modeled on Illustrator & InDesign Scripting."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
from typing import Any, Callable
import xml.etree.ElementTree as ET

from open_app_interfaces.types import (
    AppAdapter,
    CommercialCounterpartSpec,
    FormatPolicy,
    OperationSpec,
)


def _rect_overlap(a: dict[str, float], b: dict[str, float]) -> float:
    dx = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])
    dy = min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
    if dx <= 0.0 or dy <= 0.0:
        return 0.0
    return round(dx * dy, 2)


class VectorPrepressAdapter(AppAdapter):
    spec = CommercialCounterpartSpec(
        app_id="vector_prepress",
        open_source_app="Inkscape 1.2 (--query-all / CLI Export) + Scribus 1.5.8 (.sla Prepress & CMYK TAC)",
        commercial_counterparts=(
            "Adobe Illustrator ExtendScript (PageItems / GeometricBounds / Export)",
            "Adobe InDesign ExtendScript & Live Preflight (DocumentPreference Bleed / Swatches CMYK TAC)",
        ),
        commercial_format_and_sdk=(
            "Illustrator .ai and InDesign .indd enforce layout bounds, 4-edge print bleeds, "
            "and FOGRA39 CMYK Total Area Coverage (TAC <= 300%) via official DOM & Preflight."
        ),
        oss_raw_bypass_risk=(
            ".svg and .sla are raw XML files; blind string replacements create overlapping text labels, "
            "missing bleeds, or over-inked CMYK swatches without ever rendering geometry."
        ),
        format_policy=FormatPolicy.OPAQUE_ENGINE_MANAGED,
        interface_scope=(
            "inkscape_query_bboxes (runs real `inkscape --query-all` rendered bounding-box & collision check)",
            "inkscape_update_elements_and_export (updates element text/attrs by id & exports PDF/PNG via Inkscape engine)",
            "scribus_preflight_sla (audits page dimensions, 4-edge bleeds, CMYK swatch TAC %, and frame collisions)",
            "scribus_update_sla (updates page size, bleeds, CMYK swatches, and text frame contents)",
        ),
        gui_indispensable_scope=(
            "Multi-column poster visual hierarchy, Bezier path editing, typography kerning/leading polish, and press proof review.",
        ),
    )

    def operations(self) -> list[OperationSpec]:
        return [
            OperationSpec(
                name="inkscape_query_bboxes",
                summary="Run real `inkscape --query-all` on .svg to extract rendered bounding boxes and detect overlaps (zero image reads).",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["path"],
                    "properties": {
                        "path": {"type": "string"},
                        "check_ids": {"type": "array", "items": {"type": "string"}},
                    },
                },
            ),
            OperationSpec(
                name="inkscape_update_elements_and_export",
                summary="Update SVG text/attributes by element id and export PNG/PDF through real Inkscape CLI.",
                mutates_file=True,
                respects_live_gui_lock=True,
                parameters_schema={
                    "type": "object",
                    "required": ["path"],
                    "properties": {
                        "path": {"type": "string"},
                        "text_updates": {"type": "object"},
                        "attr_updates": {"type": "object"},
                        "export_png": {"type": "string"},
                        "export_pdf": {"type": "string"},
                        "dpi": {"type": "integer", "default": 150},
                    },
                },
            ),
            OperationSpec(
                name="scribus_preflight_sla",
                summary="Audit Scribus .sla page dimensions (pt/mm), 4-edge bleeds, CMYK swatch TAC %, and frame overlaps.",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["path"],
                    "properties": {
                        "path": {"type": "string"},
                        "max_tac_pct": {"type": "number", "default": 300.0},
                    },
                },
            ),
            OperationSpec(
                name="scribus_update_sla",
                summary="Update page geometry, bleeds, CMYK swatches, or named text frames in Scribus .sla.",
                mutates_file=True,
                respects_live_gui_lock=True,
                parameters_schema={
                    "type": "object",
                    "required": ["path"],
                    "properties": {
                        "path": {"type": "string"},
                        "page_width_mm": {"type": "number"},
                        "page_height_mm": {"type": "number"},
                        "bleed_mm": {"type": "number"},
                        "cmyk_swatches": {"type": "object"},
                        "frame_texts": {"type": "object"},
                    },
                },
            ),
        ]

    def _dispatch_map(self) -> dict[str, Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]]:
        return {
            "inkscape_query_bboxes": self._inkscape_query_bboxes,
            "inkscape_update_elements_and_export": self._inkscape_update_and_export,
            "scribus_preflight_sla": self._scribus_preflight_sla,
            "scribus_update_sla": self._scribus_update_sla,
        }

    def _inkscape_query_bboxes(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        target = Path(str(params["path"])).resolve()
        if not target.is_file():
            raise FileNotFoundError(str(target))
        cp = subprocess.run(
            ["inkscape", "--query-all", str(target)],
            capture_output=True,
            text=True,
            timeout=45,
        )
        if cp.returncode != 0:
            raise RuntimeError(f"inkscape --query-all failed: {cp.stderr[-600:]}")
        items: dict[str, dict[str, float]] = {}
        for ln in cp.stdout.splitlines():
            parts = ln.strip().split(",")
            if len(parts) == 5:
                eid = parts[0]
                try:
                    items[eid] = {
                        "id": eid,
                        "x": round(float(parts[1]), 3),
                        "y": round(float(parts[2]), 3),
                        "w": round(float(parts[3]), 3),
                        "h": round(float(parts[4]), 3),
                    }
                except ValueError:
                    continue
        check_ids = params.get("check_ids") or [k for k in items if not k.startswith(("svg", "layer", "defs"))]
        target_boxes = [items[k] for k in check_ids if k in items]
        overlaps = []
        for i in range(len(target_boxes)):
            for j in range(i + 1, len(target_boxes)):
                area = _rect_overlap(target_boxes[i], target_boxes[j])
                if area > 1.0:
                    overlaps.append({
                        "id_a": target_boxes[i]["id"],
                        "id_b": target_boxes[j]["id"],
                        "overlap_area": area,
                    })
        return {
            "element_count": len(items),
            "elements": items,
            "checked_ids": check_ids,
            "overlapping_pairs": overlaps,
            "collision_free": len(overlaps) == 0,
        }

    def _inkscape_update_and_export(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        target = Path(str(params["path"])).resolve()
        if not target.is_file():
            raise FileNotFoundError(str(target))
        ET.register_namespace("", "http://www.w3.org/2000/svg")
        tree = ET.parse(target)
        root = tree.getroot()
        by_id = {el.attrib["id"]: el for el in root.iter() if "id" in el.attrib}

        for eid, new_txt in (params.get("text_updates") or {}).items():
            if eid not in by_id:
                raise KeyError(f"SVG element id '{eid}' not found")
            el = by_id[eid]
            tspans = [ch for ch in el.iter() if ch is not el and ch.tag.endswith("tspan")]
            if tspans:
                tspans[0].text = str(new_txt)
            else:
                el.text = str(new_txt)

        for eid, amap in (params.get("attr_updates") or {}).items():
            if eid not in by_id:
                raise KeyError(f"SVG element id '{eid}' not found")
            for k, v in amap.items():
                by_id[eid].set(str(k), str(v))

        tree.write(target, encoding="utf-8", xml_declaration=True)
        if params.get("enforce_0600", False):
            os.chmod(target, 0o600)

        dpi = int(params.get("dpi", 150))
        exported: dict[str, Any] = {}
        for key, exp_flag in (("export_png", "png"), ("export_pdf", "pdf")):
            out_s = params.get(key)
            if out_s:
                out_p = Path(str(out_s)).resolve()
                out_p.parent.mkdir(parents=True, exist_ok=True)
                cp = subprocess.run(
                    ["inkscape", str(target), f"--export-type={exp_flag}", f"--export-filename={out_p}", f"--export-dpi={dpi}"],
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                if cp.returncode != 0 or not out_p.is_file():
                    raise RuntimeError(f"Inkscape {exp_flag} export failed: {cp.stderr[-500:]}")
                exported[key] = str(out_p)
        return {"saved_svg": str(target), "exports": exported}

    def _scribus_preflight_sla(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        target = Path(str(params["path"])).resolve()
        if not target.is_file():
            raise FileNotFoundError(str(target))
        max_tac = float(params.get("max_tac_pct", 300.0))
        pt_to_mm = 25.4 / 72.0
        root = ET.parse(target).getroot()
        doc_el = root.find("DOCUMENT")
        if doc_el is None:
            raise ValueError("Invalid Scribus .sla: missing DOCUMENT element")

        pw_pt = float(doc_el.attrib.get("PAGEWIDTH", "0"))
        ph_pt = float(doc_el.attrib.get("PAGEHEIGHT", "0"))
        bleeds_mm = {
            k: round(float(doc_el.attrib.get(k, "0")) * pt_to_mm, 3)
            for k in ("BleedTop", "BleedBottom", "BleedLeft", "BleedRight")
        }

        swatches = []
        over_tac = []
        for col_el in doc_el.findall("COLOR"):
            if "C" in col_el.attrib or "M" in col_el.attrib:
                c = float(col_el.attrib.get("C", "0"))
                m = float(col_el.attrib.get("M", "0"))
                y = float(col_el.attrib.get("Y", "0"))
                k = float(col_el.attrib.get("K", "0"))
                # Scribus 1.5 stores CMYK either as [0..100] % or [0..255] depending on color attr
                if max(c, m, y, k) > 100.0:
                    c, m, y, k = [v * 100.0 / 255.0 for v in (c, m, y, k)]
                tac = round(c + m + y + k, 2)
                rec = {"name": col_el.attrib.get("NAME", ""), "cmyk_pct": [round(c, 1), round(m, 1), round(y, 1), round(k, 1)], "tac_pct": tac}
                swatches.append(rec)
                if tac > max_tac:
                    over_tac.append(rec)

        frames = []
        for pob in doc_el.findall("PAGEOBJECT"):
            nm = pob.attrib.get("ANNAME", "")
            x = float(pob.attrib.get("XPOS", "0"))
            y = float(pob.attrib.get("YPOS", "0"))
            w = float(pob.attrib.get("WIDTH", "0"))
            h = float(pob.attrib.get("HEIGHT", "0"))
            texts = [it.attrib.get("CH", "") for it in pob.findall("ITEXT")]
            frames.append({"name": nm, "ptype": pob.attrib.get("PTYPE"), "x": x, "y": y, "w": w, "h": h, "text": "".join(texts)})

        overlaps = []
        for i in range(len(frames)):
            for j in range(i + 1, len(frames)):
                area = _rect_overlap(frames[i], frames[j])
                if area > 4.0:
                    overlaps.append({"frame_a": frames[i]["name"] or f"obj_{i}", "frame_b": frames[j]["name"] or f"obj_{j}", "overlap_pt2": area})

        return {
            "page_width_mm": round(pw_pt * pt_to_mm, 3),
            "page_height_mm": round(ph_pt * pt_to_mm, 3),
            "bleeds_mm": bleeds_mm,
            "cmyk_swatches": swatches,
            "tac_violations": over_tac,
            "frame_overlaps": overlaps,
            "preflight_clean": (len(over_tac) == 0) and (len(overlaps) == 0),
        }

    def _scribus_update_sla(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        target = Path(str(params["path"])).resolve()
        if not target.is_file():
            raise FileNotFoundError(str(target))
        mm_to_pt = 72.0 / 25.4
        tree = ET.parse(target)
        root = tree.getroot()
        doc_el = root.find("DOCUMENT")
        if doc_el is None:
            raise ValueError("Invalid Scribus .sla: missing DOCUMENT element")

        if "page_width_mm" in params:
            pw_pt = round(float(params["page_width_mm"]) * mm_to_pt, 4)
            doc_el.set("PAGEWIDTH", str(pw_pt))
            for pg in doc_el.findall("PAGE"):
                pg.set("PAGEWIDTH", str(pw_pt))
        if "page_height_mm" in params:
            ph_pt = round(float(params["page_height_mm"]) * mm_to_pt, 4)
            doc_el.set("PAGEHEIGHT", str(ph_pt))
            for pg in doc_el.findall("PAGE"):
                pg.set("PAGEHEIGHT", str(ph_pt))
        if "bleed_mm" in params:
            b_pt = round(float(params["bleed_mm"]) * mm_to_pt, 4)
            for bk in ("BleedTop", "BleedBottom", "BleedLeft", "BleedRight"):
                doc_el.set(bk, str(b_pt))

        for sw_name, cmyk in (params.get("cmyk_swatches") or {}).items():
            c, m, y, k = [float(v) for v in cmyk]
            matched = None
            for col_el in doc_el.findall("COLOR"):
                if col_el.attrib.get("NAME") == sw_name:
                    matched = col_el
                    break
            if matched is None:
                matched = ET.SubElement(doc_el, "COLOR", {"NAME": sw_name, "SPACE": "CMYK"})
            matched.set("SPACE", "CMYK")
            matched.set("C", str(c))
            matched.set("M", str(m))
            matched.set("Y", str(y))
            matched.set("K", str(k))

        for fname, ftxt in (params.get("frame_texts") or {}).items():
            for pob in doc_el.findall("PAGEOBJECT"):
                if pob.attrib.get("ANNAME") == fname:
                    for old_it in list(pob.findall("ITEXT")):
                        pob.remove(old_it)
                    ET.SubElement(pob, "ITEXT", {"CH": str(ftxt)})

        tree.write(target, encoding="utf-8", xml_declaration=True)
        os.chmod(target, 0o600)
        return {"saved_sla": str(target)}
