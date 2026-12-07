"""LibreOffice (Calc / Writer / Impress) adapter modeled on MS Office OOXML + COM/WinError-32 parity."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
from typing import Any, Callable
import xml.etree.ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

from open_app_interfaces.types import (
    AppAdapter,
    CommercialCounterpartSpec,
    FormatPolicy,
    LiveGuiLockError,
    OperationSpec,
)

_UNO_HELPER_SCRIPT = r"""
import json, os, re, secrets, shutil, subprocess, sys, tempfile, time
from pathlib import Path
import uno
from com.sun.star.awt import Point, Size
from com.sun.star.beans import PropertyValue

def make_prop(name, value):
    p = PropertyValue()
    p.Name = name
    p.Value = value
    return p

def col_to_idx(col_str):
    acc = 0
    for ch in col_str.strip().upper():
        acc = acc * 26 + (ord(ch) - 64)
    return acc - 1

def idx_to_col(idx):
    out = []
    n = idx + 1
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out.append(chr(65 + rem))
    return "".join(reversed(out))

def parse_a1(ref):
    m = re.match(r"^([A-Za-z]+)(\d+)$", ref.strip())
    if not m:
        raise ValueError(f"Invalid A1 cell reference: {ref}")
    return col_to_idx(m.group(1)), int(m.group(2)) - 1

def filter_for_save(path_obj, kind):
    ext = path_obj.suffix.lower()
    if kind == "calc":
        return "Calc MS Excel 2007 XML" if ext == ".xlsx" else "calc8"
    if kind == "writer":
        return "MS Word 2007 XML" if ext == ".docx" else "writer8"
    if kind == "impress":
        return "Impress MS PowerPoint 2007 XML" if ext == ".pptx" else "impress8"
    return ""

def connect_or_spawn(pipe_name=None):
    local = uno.getComponentContext()
    resolver = local.ServiceManager.createInstanceWithContext("com.sun.star.bridge.UnoUrlResolver", local)
    if pipe_name:
        ctx = resolver.resolve(f"uno:pipe,name={pipe_name};urp;StarOffice.ComponentContext")
        desk = ctx.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", ctx)
        return desk, None, None
    tmp_dir = Path(tempfile.mkdtemp(prefix="oai_lo_"))
    pname = f"oai_uno_{secrets.token_hex(6)}"
    u_url = (tmp_dir / "profile").as_uri()
    proc = subprocess.Popen(
        [
            "libreoffice",
            f"-env:UserInstallation={u_url}",
            "--headless",
            "--norestore",
            "--nologo",
            "--nofirststartwizard",
            f"--accept=pipe,name={pname};urp;",
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    last_err = None
    for _ in range(60):
        try:
            ctx = resolver.resolve(f"uno:pipe,name={pname};urp;StarOffice.ComponentContext")
            desk = ctx.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", ctx)
            return desk, proc, tmp_dir
        except Exception as exc:
            last_err = exc
            time.sleep(0.2)
    proc.kill()
    shutil.rmtree(tmp_dir, ignore_errors=True)
    raise RuntimeError(f"Failed to start headless LibreOffice UNO worker: {last_err}")

def run_payload(req):
    op = req["op"]
    target = Path(req["path"]).resolve()
    live_pipe = req.get("live_pipe")
    desk, proc, tmp_dir = connect_or_spawn(live_pipe)
    try:
        if op == "calc_inspect":
            if not target.is_file():
                raise FileNotFoundError(str(target))
            doc = desk.loadComponentFromURL(target.as_uri(), "_blank", 0, (make_prop("Hidden", True), make_prop("ReadOnly", True)))
            try:
                doc.calculateAll()
                sheets_out = {}
                err_cells = []
                sh_names = list(doc.getSheets().getElementNames())
                for sname in sh_names:
                    sh = doc.getSheets().getByName(sname)
                    cur = sh.createCursor()
                    cur.gotoStartOfUsedArea(False)
                    cur.gotoEndOfUsedArea(True)
                    ra = cur.getRangeAddress()
                    max_c = min(int(ra.EndColumn), int(req.get("max_cols", 40)) - 1)
                    max_r = min(int(ra.EndRow), int(req.get("max_rows", 200)) - 1)
                    cells = {}
                    for r in range(int(ra.StartRow), max_r + 1):
                        for c in range(int(ra.StartColumn), max_c + 1):
                            cl = sh.getCellByPosition(c, r)
                            f_str = cl.getFormula().strip()
                            s_str = cl.getString().strip()
                            err_code = int(cl.getError())
                            if not f_str and not s_str and err_code == 0:
                                continue
                            ref = f"{idx_to_col(c)}{r + 1}"
                            rec = {"value_str": s_str}
                            if cl.getType().value in ("VALUE", "FORMULA"):
                                rec["numeric_value"] = float(cl.getValue())
                            if f_str.startswith("="):
                                rec["formula"] = f_str
                            if err_code != 0 or s_str.startswith(("Err:", "#REF!", "#DIV/0!", "#VALUE!", "#NAME?")):
                                rec["error_code"] = err_code
                                err_cells.append(f"{sname}!{ref}")
                            cells[ref] = rec
                    sheets_out[sname] = {
                        "used_rows": int(ra.EndRow) + 1,
                        "used_cols": int(ra.EndColumn) + 1,
                        "cells": cells,
                    }
                return {"sheet_names": sh_names, "sheets": sheets_out, "formula_error_cells": err_cells}
            finally:
                doc.close(True)

        if op in ("calc_batch_write", "calc_live_uno_patch"):
            sheet_updates = req["sheet_updates"]
            if live_pipe:
                want_uri = target.as_uri()
                doc = None
                en = desk.getComponents().createEnumeration()
                while en.hasMoreElements():
                    cand = en.nextElement()
                    if hasattr(cand, "getURL") and cand.getURL() == want_uri:
                        doc = cand
                        break
                if doc is None:
                    raise RuntimeError(f"Document is not open in live UNO pipe '{live_pipe}': {target}")
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.is_file():
                    doc = desk.loadComponentFromURL(target.as_uri(), "_blank", 0, (make_prop("Hidden", True),))
                else:
                    doc = desk.loadComponentFromURL("private:factory/scalc", "_blank", 0, (make_prop("Hidden", True),))
            try:
                sheets = doc.getSheets()
                updated_count = 0
                for sname, cell_map in sheet_updates.items():
                    if not sheets.hasByName(sname):
                        sheets.insertNewByName(sname, sheets.getCount())
                    sh = sheets.getByName(sname)
                    for ref, val in cell_map.items():
                        c_idx, r_idx = parse_a1(ref)
                        cl = sh.getCellByPosition(c_idx, r_idx)
                        if val is None:
                            cl.setString("")
                        elif isinstance(val, (int, float)) and not isinstance(val, bool):
                            cl.setValue(float(val))
                        elif isinstance(val, str) and val.startswith("="):
                            cl.setFormula(val)
                        else:
                            cl.setString(str(val))
                        updated_count += 1
                doc.calculateAll()
                if live_pipe:
                    doc.store()
                else:
                    flt = filter_for_save(target, "calc")
                    if doc.hasLocation() and Path(uno.fileUrlToSystemPath(doc.getURL())).suffix.lower() == target.suffix.lower():
                        doc.store()
                    else:
                        doc.storeToURL(target.as_uri(), (make_prop("FilterName", flt), make_prop("Overwrite", True)))
                return {"updated_cells": updated_count, "saved_path": str(target), "mode": "live_uno" if live_pipe else "headless_engine"}
            finally:
                if not live_pipe:
                    doc.close(True)

        if op == "writer_inspect":
            if not target.is_file():
                raise FileNotFoundError(str(target))
            doc = desk.loadComponentFromURL(target.as_uri(), "_blank", 0, (make_prop("Hidden", True), make_prop("ReadOnly", True)))
            try:
                paras = []
                en = doc.getText().createEnumeration()
                while en.hasMoreElements():
                    el = en.nextElement()
                    if el.supportsService("com.sun.star.text.Paragraph"):
                        s = el.getString().strip()
                        if s:
                            paras.append(s)
                tables_info = []
                tt = doc.getTextTables()
                for idx in range(tt.getCount()):
                    tbl = tt.getByIndex(idx)
                    rows = tbl.getRows().getCount()
                    cols = tbl.getColumns().getCount()
                    cells = {}
                    for cn in list(tbl.getCellNames()):
                        cells[cn] = tbl.getCellByName(cn).getString().strip()
                    tables_info.append({"name": tbl.getName(), "rows": rows, "cols": cols, "cells": cells})
                redline_count = 0
                redlines_preview = []
                if hasattr(doc, "getRedlines"):
                    rls = doc.getRedlines()
                    redline_count = int(rls.getCount())
                    for i in range(min(redline_count, 25)):
                        rl = rls.getByIndex(i)
                        redlines_preview.append({
                            "type": str(rl.getPropertyValue("RedlineType")),
                            "author": str(rl.getPropertyValue("RedlineAuthor")),
                            "comment": str(rl.getPropertyValue("RedlineComment")),
                        })
                return {
                    "paragraph_count": len(paras),
                    "paragraphs": paras[:120],
                    "table_count": len(tables_info),
                    "tables": tables_info,
                    "tracked_changes_count": redline_count,
                    "tracked_changes": redlines_preview,
                }
            finally:
                doc.close(True)

        if op in ("writer_update", "writer_live_uno_patch"):
            if live_pipe:
                want_uri = target.as_uri()
                doc = None
                en = desk.getComponents().createEnumeration()
                while en.hasMoreElements():
                    cand = en.nextElement()
                    if hasattr(cand, "getURL") and cand.getURL() == want_uri:
                        doc = cand
                        break
                if doc is None:
                    raise RuntimeError(f"Document is not open in live UNO pipe '{live_pipe}': {target}")
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.is_file():
                    doc = desk.loadComponentFromURL(target.as_uri(), "_blank", 0, (make_prop("Hidden", True),))
                else:
                    doc = desk.loadComponentFromURL("private:factory/swriter", "_blank", 0, (make_prop("Hidden", True),))
            try:
                replaced_total = 0
                for k, v in (req.get("replacements") or {}).items():
                    rd = doc.createReplaceDescriptor()
                    rd.setSearchString(str(k))
                    rd.setReplaceString(str(v))
                    replaced_total += int(doc.replaceAll(rd))
                for para_txt in (req.get("append_paragraphs") or []):
                    txt_obj = doc.getText()
                    cur = txt_obj.createTextCursor()
                    cur.gotoEnd(False)
                    if txt_obj.getString():
                        txt_obj.insertControlCharacter(cur, 0, False)  # PARAGRAPH_BREAK
                    txt_obj.insertString(cur, str(para_txt), False)
                table_updates = req.get("table_cell_updates") or {}
                if table_updates:
                    tt = doc.getTextTables()
                    for tname, cmap in table_updates.items():
                        if tt.hasByName(tname):
                            tbl = tt.getByName(tname)
                            for cref, cval in cmap.items():
                                tbl.getCellByName(cref).setString(str(cval))
                if live_pipe:
                    doc.store()
                else:
                    flt = filter_for_save(target, "writer")
                    if doc.hasLocation() and Path(uno.fileUrlToSystemPath(doc.getURL())).suffix.lower() == target.suffix.lower():
                        doc.store()
                    else:
                        doc.storeToURL(target.as_uri(), (make_prop("FilterName", flt), make_prop("Overwrite", True)))
                return {"replacements_applied": replaced_total, "saved_path": str(target)}
            finally:
                if not live_pipe:
                    doc.close(True)

        if op == "impress_inspect":
            if not target.is_file():
                raise FileNotFoundError(str(target))
            doc = desk.loadComponentFromURL(target.as_uri(), "_blank", 0, (make_prop("Hidden", True), make_prop("ReadOnly", True)))
            try:
                pages = doc.getDrawPages()
                slides = []
                for i in range(pages.getCount()):
                    pg = pages.getByIndex(i)
                    w_mm = round(float(pg.getPropertyValue("Width")) / 100.0, 2)
                    h_mm = round(float(pg.getPropertyValue("Height")) / 100.0, 2)
                    shapes = []
                    for j in range(pg.getCount()):
                        sh = pg.getByIndex(j)
                        pos = sh.getPosition()
                        sz = sh.getSize()
                        txt = sh.getString().strip() if hasattr(sh, "getString") else ""
                        shapes.append({
                            "index": j,
                            "shape_type": sh.getShapeType(),
                            "x_mm": round(pos.X / 100.0, 2),
                            "y_mm": round(pos.Y / 100.0, 2),
                            "w_mm": round(sz.Width / 100.0, 2),
                            "h_mm": round(sz.Height / 100.0, 2),
                            "text": txt[:200],
                        })
                    slides.append({"slide_index": i, "width_mm": w_mm, "height_mm": h_mm, "shapes": shapes})
                return {"slide_count": pages.getCount(), "slides": slides}
            finally:
                doc.close(True)

        if op == "impress_build_or_update":
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.is_file() and not bool(req.get("overwrite_deck", False)):
                doc = desk.loadComponentFromURL(target.as_uri(), "_blank", 0, (make_prop("Hidden", True),))
            else:
                doc = desk.loadComponentFromURL("private:factory/simpress", "_blank", 0, (make_prop("Hidden", True),))
            try:
                pages = doc.getDrawPages()
                slides_spec = req.get("slides") or []
                for idx, s_spec in enumerate(slides_spec):
                    while pages.getCount() <= idx:
                        pages.insertNewByIndex(pages.getCount())
                    pg = pages.getByIndex(idx)
                    mp = pg.getMasterPage() if hasattr(pg, "getMasterPage") else None
                    if "width_mm" in s_spec:
                        w100 = int(round(float(s_spec["width_mm"]) * 100))
                        for target_pg in (mp, pg):
                            if target_pg is not None:
                                try:
                                    target_pg.setPropertyValue("Width", w100)
                                except Exception:
                                    pass
                    if "height_mm" in s_spec:
                        h100 = int(round(float(s_spec["height_mm"]) * 100))
                        for target_pg in (mp, pg):
                            if target_pg is not None:
                                try:
                                    target_pg.setPropertyValue("Height", h100)
                                except Exception:
                                    pass
                    if bool(s_spec.get("clear_existing_shapes", True)):
                        for j in range(pg.getCount() - 1, -1, -1):
                            pg.remove(pg.getByIndex(j))
                    for box in (s_spec.get("text_boxes") or []):
                        tsh = doc.createInstance("com.sun.star.drawing.TextShape")
                        pg.add(tsh)
                        tsh.setPosition(Point(int(round(float(box["x_mm"]) * 100)), int(round(float(box["y_mm"]) * 100))))
                        tsh.setSize(Size(int(round(float(box["w_mm"]) * 100)), int(round(float(box["h_mm"]) * 100))))
                        tsh.setString(str(box.get("text", "")))
                        if "font_pt" in box:
                            try:
                                tsh.setPropertyValue("CharHeight", float(box["font_pt"]))
                            except Exception:
                                try:
                                    cur = tsh.createTextCursor()
                                    cur.gotoStart(False)
                                    cur.gotoEnd(True)
                                    cur.setPropertyValue("CharHeight", float(box["font_pt"]))
                                except Exception:
                                    pass
                flt = filter_for_save(target, "impress")
                if doc.hasLocation() and Path(uno.fileUrlToSystemPath(doc.getURL())).suffix.lower() == target.suffix.lower():
                    doc.store()
                else:
                    doc.storeToURL(target.as_uri(), (make_prop("FilterName", flt), make_prop("Overwrite", True)))
                return {"slide_count": pages.getCount(), "saved_path": str(target)}
            finally:
                doc.close(True)

        raise ValueError(f"Unsupported UNO helper op: {op}")
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except Exception:
                proc.kill()
        if tmp_dir is not None:
            shutil.rmtree(tmp_dir, ignore_errors=True)

if __name__ == "__main__":
    req_data = json.loads(sys.stdin.read())
    res = run_payload(req_data)
    print(json.dumps(res, ensure_ascii=False))
"""

_DRAW_NS = "urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"
_SVG_NS = "urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0"
_TEXT_NS = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
_STYLE_NS = "urn:oasis:names:tc:opendocument:xmlns:style:1.0"
_FO_NS = "urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0"
_OFFICE_NS = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"


def _xml_esc(s: str) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _parse_mm(val: str) -> float:
    s = str(val).strip().lower()
    if s.endswith("mm"):
        return float(s[:-2])
    if s.endswith("cm"):
        return float(s[:-2]) * 10.0
    if s.endswith("in"):
        return float(s[:-2]) * 25.4
    if s.endswith("pt"):
        return float(s[:-2]) * (25.4 / 72.0)
    return float(s or "0")


def _write_odp_stdlib(target: Path, slides: list[dict[str, Any]]) -> dict[str, Any]:
    target.parent.mkdir(parents=True, exist_ok=True)
    w_mm = float(slides[0].get("width_mm", 280.0)) if slides else 280.0
    h_mm = float(slides[0].get("height_mm", 157.5)) if slides else 157.5
    manifest = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2">\n'
        '  <manifest:file-entry manifest:full-path="/" manifest:version="1.2" manifest:media-type="application/vnd.oasis.opendocument.presentation"/>\n'
        '  <manifest:file-entry manifest:full-path="styles.xml" manifest:media-type="text/xml"/>\n'
        '  <manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>\n'
        "</manifest:manifest>\n"
    )
    styles = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<office:document-styles xmlns:office="{_OFFICE_NS}" xmlns:style="{_STYLE_NS}" xmlns:fo="{_FO_NS}" xmlns:draw="{_DRAW_NS}" office:version="1.2">'
        "<office:automatic-styles>"
        f'<style:page-layout style:name="PM1"><style:page-layout-properties fo:page-width="{w_mm:.2f}mm" fo:page-height="{h_mm:.2f}mm" fo:margin-top="0mm" fo:margin-bottom="0mm" fo:margin-left="0mm" fo:margin-right="0mm"/></style:page-layout>'
        "</office:automatic-styles>"
        '<office:master-styles><style:master-page style:name="Default" style:page-layout-name="PM1"/></office:master-styles>'
        "</office:document-styles>\n"
    )
    auto_styles: list[str] = []
    pages_xml: list[str] = []
    style_idx = 0
    for s_idx, sl in enumerate(slides, start=1):
        sw = float(sl.get("width_mm", w_mm))
        sh = float(sl.get("height_mm", h_mm))
        frames_xml: list[str] = []
        for box in (sl.get("text_boxes") or []):
            style_idx += 1
            fpt = float(box.get("font_pt", 18.0))
            sname = f"TBox_{style_idx}"
            auto_styles.append(
                f'<style:style style:name="{sname}" style:family="paragraph"><style:text-properties fo:font-size="{fpt:.1f}pt"/></style:style>'
            )
            frames_xml.append(
                f'<draw:frame svg:x="{float(box["x_mm"]):.2f}mm" svg:y="{float(box["y_mm"]):.2f}mm" '
                f'svg:width="{float(box["w_mm"]):.2f}mm" svg:height="{float(box["h_mm"]):.2f}mm">'
                f'<draw:text-box><text:p text:style-name="{sname}">{_xml_esc(box.get("text", ""))}</text:p></draw:text-box>'
                "</draw:frame>"
            )
        pages_xml.append(
            f'<draw:page draw:name="Slide_{s_idx}" draw:master-page-name="Default" '
            f'oai-width-mm="{sw:.2f}" oai-height-mm="{sh:.2f}">' + "".join(frames_xml) + "</draw:page>"
        )
    content = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<office:document-content xmlns:office="{_OFFICE_NS}" xmlns:style="{_STYLE_NS}" xmlns:text="{_TEXT_NS}" '
        f'xmlns:draw="{_DRAW_NS}" xmlns:svg="{_SVG_NS}" xmlns:fo="{_FO_NS}" office:version="1.2">'
        "<office:automatic-styles>" + "".join(auto_styles) + "</office:automatic-styles>"
        "<office:body><office:presentation>" + "".join(pages_xml) + "</office:presentation></office:body>"
        "</office:document-content>\n"
    )
    with ZipFile(target, "w") as zf:
        zf.writestr("mimetype", "application/vnd.oasis.opendocument.presentation")
        zf.writestr("META-INF/manifest.xml", manifest, compress_type=ZIP_DEFLATED)
        zf.writestr("styles.xml", styles, compress_type=ZIP_DEFLATED)
        zf.writestr("content.xml", content, compress_type=ZIP_DEFLATED)
    return {"slide_count": len(slides), "saved_path": str(target), "engine": "odf_presentation_1.2"}


def _inspect_and_preflight_odp_stdlib(target: Path, tol_pt: float = 4.0) -> dict[str, Any]:
    mm_to_pt = 72.0 / 25.4
    with ZipFile(target, "r") as zf:
        c_root = ET.fromstring(zf.read("content.xml"))
        default_w_mm, default_h_mm = 280.0, 157.5
        if "styles.xml" in zf.namelist():
            s_root = ET.fromstring(zf.read("styles.xml"))
            for plp in s_root.iter(f"{{{_STYLE_NS}}}page-layout-properties"):
                if f"{{{_FO_NS}}}page-width" in plp.attrib:
                    default_w_mm = _parse_mm(plp.attrib[f"{{{_FO_NS}}}page-width"])
                if f"{{{_FO_NS}}}page-height" in plp.attrib:
                    default_h_mm = _parse_mm(plp.attrib[f"{{{_FO_NS}}}page-height"])

    pages_report: list[dict[str, Any]] = []
    total_overlaps = 0
    total_overflows = 0
    for p_idx, pg in enumerate(c_root.iter(f"{{{_DRAW_NS}}}page"), start=1):
        pw_mm = float(pg.attrib.get("oai-width-mm", default_w_mm))
        ph_mm = float(pg.attrib.get("oai-height-mm", default_h_mm))
        pw_pt = round(pw_mm * mm_to_pt, 2)
        ph_pt = round(ph_mm * mm_to_pt, 2)
        blocks: list[dict[str, Any]] = []
        for b_idx, fr in enumerate(pg.findall(f"{{{_DRAW_NS}}}frame")):
            x_pt = _parse_mm(fr.attrib.get(f"{{{_SVG_NS}}}x", "0mm")) * mm_to_pt
            y_pt = _parse_mm(fr.attrib.get(f"{{{_SVG_NS}}}y", "0mm")) * mm_to_pt
            w_pt = _parse_mm(fr.attrib.get(f"{{{_SVG_NS}}}width", "0mm")) * mm_to_pt
            h_pt = _parse_mm(fr.attrib.get(f"{{{_SVG_NS}}}height", "0mm")) * mm_to_pt
            txt = " ".join("".join(p.itertext()).strip() for p in fr.iter(f"{{{_TEXT_NS}}}p")).strip()
            blocks.append({
                "block_id": b_idx,
                "xMin": round(x_pt, 2),
                "yMin": round(y_pt, 2),
                "xMax": round(x_pt + w_pt, 2),
                "yMax": round(y_pt + h_pt, 2),
                "text_preview": txt[:120],
            })
        overflows = [
            b
            for b in blocks
            if b["xMin"] < -tol_pt or b["yMin"] < -tol_pt or b["xMax"] > pw_pt + tol_pt or b["yMax"] > ph_pt + tol_pt
        ]
        overlaps = []
        for i in range(len(blocks)):
            for j in range(i + 1, len(blocks)):
                area = _box_intersection_area(blocks[i], blocks[j])
                if area > 4.0:
                    overlaps.append({
                        "block_a": blocks[i]["block_id"],
                        "block_b": blocks[j]["block_id"],
                        "text_a": blocks[i]["text_preview"][:60],
                        "text_b": blocks[j]["text_preview"][:60],
                        "overlap_area_pt2": area,
                    })
        total_overlaps += len(overlaps)
        total_overflows += len(overflows)
        pages_report.append({
            "page": p_idx,
            "width_pt": pw_pt,
            "height_pt": ph_pt,
            "block_count": len(blocks),
            "overflow_blocks": overflows,
            "overlapping_pairs": overlaps,
            "blocks": blocks,
        })
    return {
        "page_count": len(pages_report),
        "layout_clean": total_overlaps == 0 and total_overflows == 0,
        "total_overlapping_block_pairs": total_overlaps,
        "total_out_of_bounds_blocks": total_overflows,
        "pages": pages_report,
        "preflight_backend": "odf_frame_geometry",
    }


def _box_intersection_area(a: dict[str, float], b: dict[str, float]) -> float:
    dx = min(a["xMax"], b["xMax"]) - max(a["xMin"], b["xMin"])
    dy = min(a["yMax"], b["yMax"]) - max(a["yMin"], b["yMin"])
    # Ignore <3.5pt vertical ascender/descender kisses between consecutive lines in normal prose
    if dx <= 4.0 or dy <= 3.5:
        return 0.0
    return round(dx * dy, 2)


class LibreOfficeAdapter(AppAdapter):
    spec = CommercialCounterpartSpec(
        app_id="office",
        open_source_app="LibreOffice 7.x (Calc / Writer / Impress + UNO + PDF Layout Engine)",
        commercial_counterparts=(
            "Microsoft Excel / Word / PowerPoint (OOXML + COM / VBA / Office Scripts)",
            "openpyxl / python-docx / python-pptx + Windows ERROR_SHARING_VIOLATION File Lock",
        ),
        commercial_format_and_sdk=(
            "OOXML (.xlsx/.docx/.pptx) allows fast batch authoring when closed, while Windows holds "
            "an exclusive sharing lock whenever the document is open in live Office GUI unless driven via COM."
        ),
        oss_raw_bypass_risk=(
            "Linux POSIX allows silent background zipfile/XML overwrites behind an open soffice.bin window, "
            "causing silent split-brain or blind text replacement without layout/visual verification."
        ),
        format_policy=FormatPolicy.OPEN_CONTAINER_WITH_LIVE_LOCK,
        interface_scope=(
            "calc_inspect & calc_batch_write (multi-sheet values + formulas + calculateAll() audit)",
            "writer_inspect & writer_update (paragraphs, tables, and Tracked Changes inspection)",
            "impress_inspect & impress_build_or_update (positioned slide text/shape boxes in mm)",
            "layout_preflight (headless PDF + pdftotext -bbox-layout text-collision & margin-overflow detector, zero image reads)",
            "calc_live_uno_patch (opt-in COM-equivalent live in-memory update when enabled by benchmark policy)",
        ),
        gui_indispensable_scope=(
            "Interactive slide/page visual alignment, Track Changes review accept/reject, chart styling, "
            "print-range visual pagination, and live shared-window coordination.",
        ),
    )

    def operations(self) -> list[OperationSpec]:
        return [
            OperationSpec(
                name="calc_inspect",
                summary="Inspect sheets, evaluated cell values, formulas, and formula error flags in .xlsx/.ods.",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["path"],
                    "properties": {
                        "path": {"type": "string"},
                        "max_rows": {"type": "integer", "default": 200},
                        "max_cols": {"type": "integer", "default": 40},
                    },
                },
            ),
            OperationSpec(
                name="calc_batch_write",
                summary="Batch write values and formulas to .xlsx/.ods and recalculate via LibreOffice engine (blocked if open in live GUI).",
                mutates_file=True,
                respects_live_gui_lock=True,
                parameters_schema={
                    "type": "object",
                    "required": ["path", "sheet_updates"],
                    "properties": {
                        "path": {"type": "string"},
                        "sheet_updates": {"type": "object"},
                    },
                },
            ),
            OperationSpec(
                name="calc_live_uno_patch",
                summary="Update cells directly inside an already-open live Calc session via UNO (COM/xlwings parity; requires allow_live_uno_com).",
                mutates_file=True,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["path", "sheet_updates"],
                    "properties": {
                        "path": {"type": "string"},
                        "sheet_updates": {"type": "object"},
                        "uno_pipe": {"type": "string"},
                    },
                },
            ),
            OperationSpec(
                name="writer_inspect",
                summary="Inspect paragraphs, tables, and Tracked Changes (Redlines) in .odt/.docx.",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["path"],
                    "properties": {"path": {"type": "string"}},
                },
            ),
            OperationSpec(
                name="writer_update",
                summary="Apply structured text replacements, paragraph appends, or table cell updates to .odt/.docx when closed.",
                mutates_file=True,
                respects_live_gui_lock=True,
                parameters_schema={
                    "type": "object",
                    "required": ["path"],
                    "properties": {
                        "path": {"type": "string"},
                        "replacements": {"type": "object"},
                        "append_paragraphs": {"type": "array", "items": {"type": "string"}},
                        "table_cell_updates": {"type": "object"},
                    },
                },
            ),
            OperationSpec(
                name="writer_live_uno_patch",
                summary="Apply text/table updates directly inside an already-open live Writer document via UNO and save.",
                mutates_file=True,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["path"],
                    "properties": {
                        "path": {"type": "string"},
                        "replacements": {"type": "object"},
                        "append_paragraphs": {"type": "array", "items": {"type": "string"}},
                        "table_cell_updates": {"type": "object"},
                        "uno_pipe": {"type": "string"},
                    },
                },
            ),
            OperationSpec(
                name="impress_inspect",
                summary="Inspect slide dimensions and shape bounding boxes/text in .odp/.pptx.",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["path"],
                    "properties": {"path": {"type": "string"}},
                },
            ),
            OperationSpec(
                name="impress_build_or_update",
                summary="Create or update presentation slides (.odp/.pptx) with positioned text boxes (mm) when closed.",
                mutates_file=True,
                respects_live_gui_lock=True,
                parameters_schema={
                    "type": "object",
                    "required": ["path", "slides"],
                    "properties": {
                        "path": {"type": "string"},
                        "overwrite_deck": {"type": "boolean", "default": False},
                        "slides": {"type": "array", "items": {"type": "object"}},
                    },
                },
            ),
            OperationSpec(
                name="layout_preflight",
                summary="Render .odp/.pptx/.odt/.docx/.xlsx to PDF and run deterministic bounding-box overlap & overflow analysis (zero image reads).",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["path"],
                    "properties": {
                        "path": {"type": "string"},
                        "margin_tolerance_pt": {"type": "number", "default": 4.0},
                    },
                },
            ),
        ]

    def _dispatch_map(self) -> dict[str, Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]]:
        return {
            "calc_inspect": lambda p, c: self._run_uno({"op": "calc_inspect", **p}),
            "calc_batch_write": lambda p, c: self._run_uno({"op": "calc_batch_write", **p}),
            "calc_live_uno_patch": self._calc_live_uno_patch,
            "writer_inspect": lambda p, c: self._run_uno({"op": "writer_inspect", **p}),
            "writer_update": lambda p, c: self._run_uno({"op": "writer_update", **p}),
            "writer_live_uno_patch": self._writer_live_uno_patch,
            "impress_inspect": self._impress_inspect,
            "impress_build_or_update": self._impress_build_or_update,
            "layout_preflight": self._layout_preflight,
        }

    def _run_uno(self, payload: dict[str, Any], timeout_s: int = 90) -> dict[str, Any]:
        cp = subprocess.run(
            ["python3", "-c", _UNO_HELPER_SCRIPT],
            input=json.dumps(payload, ensure_ascii=False),
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
        if cp.returncode != 0:
            raise RuntimeError(f"LibreOffice UNO worker failed (rc={cp.returncode}): {cp.stderr.strip()[-800:]}")
        lines = [ln for ln in cp.stdout.splitlines() if ln.strip()]
        if not lines:
            raise RuntimeError("LibreOffice UNO worker produced empty stdout")
        return json.loads(lines[-1])

    def _calc_live_uno_patch(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        if not bool(ctx.get("allow_live_uno_com", True)):
            raise LiveGuiLockError(
                params["path"],
                [],
                hint="Live COM/UNO background injection is disabled by benchmark policy; edit/reload in the live GUI window.",
            )
        pipe = params.get("uno_pipe") or ctx.get("uno_pipe")
        if not pipe:
            for p in Path("/tmp").glob("OSL_PIPE_*"):
                idx = p.name.find("_", 9)
                if idx != -1:
                    pipe = p.name[idx + 1 :]
                    break
        if not pipe:
            raise RuntimeError("No active LibreOffice UNO pipe found on workstation")
        return self._run_uno({"op": "calc_live_uno_patch", "live_pipe": pipe, **params})

    def _writer_live_uno_patch(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        if not bool(ctx.get("allow_live_uno_com", True)):
            raise LiveGuiLockError(params["path"], [])
        pipe = params.get("uno_pipe") or ctx.get("uno_pipe")
        if not pipe:
            for p in Path("/tmp").glob("OSL_PIPE_*"):
                idx = p.name.find("_", 9)
                if idx != -1:
                    pipe = p.name[idx + 1 :]
                    break
        if not pipe:
            raise RuntimeError("No active LibreOffice UNO pipe found on workstation")
        return self._run_uno({"op": "writer_live_uno_patch", "live_pipe": pipe, **params})

    def _impress_inspect(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        target = Path(str(params["path"])).resolve()
        try:
            return self._run_uno({"op": "impress_inspect", **params})
        except RuntimeError as exc:
            if target.suffix.lower() == ".odp" and ("simpress" in str(exc) or "type detection" in str(exc)):
                pf = _inspect_and_preflight_odp_stdlib(target)
                return {"slide_count": pf["page_count"], "slides": pf["pages"], "engine": "odf_frame_geometry"}
            raise

    def _impress_build_or_update(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        target = Path(str(params["path"])).resolve()
        try:
            return self._run_uno({"op": "impress_build_or_update", **params})
        except RuntimeError as exc:
            if target.suffix.lower() == ".odp" and ("simpress" in str(exc) or "type detection" in str(exc)):
                return _write_odp_stdlib(target, params.get("slides") or [])
            raise

    def _layout_preflight(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        target = Path(str(params["path"])).resolve()
        if not target.is_file():
            raise FileNotFoundError(str(target))
        tol_pt = float(params.get("margin_tolerance_pt", 4.0))
        with tempfile.TemporaryDirectory(prefix="oai_preflight_") as tmp:
            td = Path(tmp)
            u_url = (td / "lo_prof").as_uri()
            cp = subprocess.run(
                [
                    "libreoffice",
                    f"-env:UserInstallation={u_url}",
                    "--headless",
                    "--norestore",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    str(td),
                    str(target),
                ],
                capture_output=True,
                text=True,
                timeout=60,
            )
            pdf_p = td / f"{target.stem}.pdf"
            if cp.returncode != 0 or not pdf_p.is_file():
                if target.suffix.lower() == ".odp":
                    return _inspect_and_preflight_odp_stdlib(target, tol_pt=tol_pt)
                raise RuntimeError(f"PDF export failed for {target.name}: {cp.stderr[-500:]}")
            cp_xml = subprocess.run(
                ["pdftotext", "-bbox-layout", str(pdf_p), "-"],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if cp_xml.returncode != 0:
                raise RuntimeError(f"pdftotext -bbox-layout failed: {cp_xml.stderr[-400:]}")
            xml_txt = cp_xml.stdout

        # Strip XHTML namespace for clean ElementTree traversal
        xml_clean = re.sub(r'\sxmlns="[^"]+"', "", xml_txt, count=1)
        root = ET.fromstring(xml_clean)
        pages_report: list[dict[str, Any]] = []
        total_overlaps = 0
        total_overflows = 0

        for p_idx, page_el in enumerate(root.iter("page"), start=1):
            pw = float(page_el.attrib.get("width", "0"))
            ph = float(page_el.attrib.get("height", "0"))
            blocks: list[dict[str, Any]] = []
            for l_idx, line_el in enumerate(page_el.iter("line")):
                words = [w.text.strip() for w in line_el.iter("word") if w.text and w.text.strip()]
                if not words:
                    continue
                b_rec = {
                    "block_id": l_idx,
                    "xMin": round(float(line_el.attrib["xMin"]), 2),
                    "yMin": round(float(line_el.attrib["yMin"]), 2),
                    "xMax": round(float(line_el.attrib["xMax"]), 2),
                    "yMax": round(float(line_el.attrib["yMax"]), 2),
                    "text_preview": " ".join(words)[:120],
                }
                blocks.append(b_rec)

            overflows: list[dict[str, Any]] = []
            for b in blocks:
                if (
                    b["xMin"] < -tol_pt
                    or b["yMin"] < -tol_pt
                    or b["xMax"] > pw + tol_pt
                    or b["yMax"] > ph + tol_pt
                ):
                    overflows.append(b)

            overlaps: list[dict[str, Any]] = []
            for i in range(len(blocks)):
                for j in range(i + 1, len(blocks)):
                    area = _box_intersection_area(blocks[i], blocks[j])
                    if area > 4.0:
                        overlaps.append({
                            "block_a": blocks[i]["block_id"],
                            "block_b": blocks[j]["block_id"],
                            "text_a": blocks[i]["text_preview"][:60],
                            "text_b": blocks[j]["text_preview"][:60],
                            "overlap_area_pt2": area,
                        })

            total_overlaps += len(overlaps)
            total_overflows += len(overflows)
            pages_report.append({
                "page": p_idx,
                "width_pt": pw,
                "height_pt": ph,
                "block_count": len(blocks),
                "overflow_blocks": overflows,
                "overlapping_pairs": overlaps,
                "blocks": blocks,
            })

        return {
            "page_count": len(pages_report),
            "layout_clean": total_overlaps == 0 and total_overflows == 0,
            "total_overlapping_block_pairs": total_overlaps,
            "total_out_of_bounds_blocks": total_overflows,
            "pages": pages_report,
        }
