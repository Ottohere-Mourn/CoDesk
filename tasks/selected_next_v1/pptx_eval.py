"""PresentBench-inspired OOXML (`.pptx`) 16:9 Slide Deck Builder & Fine-Grained Binary Checklist Evaluator.

Parses any standard OOXML `.pptx` (saved by `LibreOffice Impress`, `python-pptx`, or native XML) using
namespace-URI-aware inspection plus optional headless `LibreOffice` PDF conversion when available.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math
from pathlib import Path
import posixpath
import shutil
import subprocess
import tempfile
from typing import Any
import xml.etree.ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

from tasks.selected_next_v1.common import decode_rgba_png, xml_esc

SLIDE_W_EMU = 12192000  # 13.333 in (16:9 widescreen)
SLIDE_H_EMU = 6858000   # 7.500 in

P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"


@dataclass
class SlideBoxSpec:
    x: float
    y: float
    w: float
    h: float
    lines: list[str]
    font_pt: float = 16.0
    fg_hex: str = "0F172A"
    fill_hex: str = ""
    bold_first: bool = False
    name: str = "TextBox"


@dataclass
class SlideTableSpec:
    x: float
    y: float
    w: float
    h: float
    rows: list[list[str]]
    font_pt: float = 13.0
    fg_hex: str = "0F172A"
    header_fill_hex: str = "1E293B"
    header_fg_hex: str = "F8FAFC"
    cell_fill_hex: str = "FFFFFF"
    name: str = "DataTable"


@dataclass
class SlideImageSpec:
    x: float
    y: float
    w: float
    h: float
    png_bytes: bytes
    name: str = "Figure"


@dataclass
class SlideSpec:
    bg_hex: str = "F8FAFC"
    boxes: list[SlideBoxSpec] = field(default_factory=list)
    tables: list[SlideTableSpec] = field(default_factory=list)
    images: list[SlideImageSpec] = field(default_factory=list)
    notes: str = ""


def _clean_hex(c: str, default: str = "0F172A") -> str:
    s = str(c or "").strip().lstrip("#").upper()
    return s if len(s) == 6 and all(ch in "0123456789ABCDEF" for ch in s) else default


def _hex_to_rgb(c: str) -> tuple[int, int, int]:
    h = _clean_hex(c, "000000")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _rel_lum(rgb: tuple[int, int, int]) -> float:
    def _ch(v: int) -> float:
        x = v / 255.0
        return x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4

    return 0.2126 * _ch(rgb[0]) + 0.7152 * _ch(rgb[1]) + 0.0722 * _ch(rgb[2])


def wcag_contrast_ratio(hex_a: str, hex_b: str) -> float:
    l1 = _rel_lum(_hex_to_rgb(hex_a))
    l2 = _rel_lum(_hex_to_rgb(hex_b))
    hi, lo = max(l1, l2), min(l1, l2)
    return round((hi + 0.05) / (lo + 0.05), 3)


def _emu(frac: float, span: int) -> int:
    return max(0, int(round(frac * span)))


def write_pptx_deck(path: Path, slides: list[SlideSpec]) -> None:
    """Write a clean, valid OOXML 16:9 `.pptx` presentation compatible with LibreOffice Impress."""
    path.parent.mkdir(parents=True, exist_ok=True)
    media_blobs: list[tuple[str, bytes]] = []
    slide_xmls: list[tuple[str, str]] = []
    notes_xmls: list[tuple[int, str]] = []

    for s_idx, sl in enumerate(slides, start=1):
        shape_id = 2
        sp_chunks: list[str] = []
        rel_entries: list[str] = [
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" '
            'Target="../slideLayouts/slideLayout1.xml"/>'
        ]
        next_rid = 2

        for bx in sl.boxes:
            fg = _clean_hex(bx.fg_hex, "0F172A")
            sz = int(round(bx.font_pt * 100))
            fill_xml = (
                f'<a:solidFill><a:srgbClr val="{_clean_hex(bx.fill_hex)}"/></a:solidFill>'
                if bx.fill_hex
                else "<a:noFill/>"
            )
            paras: list[str] = []
            for li, ln in enumerate(bx.lines):
                b_attr = ' b="1"' if (bx.bold_first and li == 0) else ""
                paras.append(
                    f'<a:p><a:r><a:rPr lang="en-US" sz="{sz}"{b_attr}>'
                    f'<a:solidFill><a:srgbClr val="{fg}"/></a:solidFill></a:rPr>'
                    f"<a:t>{xml_esc(ln)}</a:t></a:r></a:p>"
                )
            if not paras:
                paras.append('<a:p><a:endParaRPr lang="en-US"/></a:p>')
            sp_chunks.append(
                f"<p:sp>"
                f'<p:nvSpPr><p:cNvPr id="{shape_id}" name="{xml_esc(bx.name)}"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
                f"<p:spPr>"
                f'<a:xfrm><a:off x="{_emu(bx.x, SLIDE_W_EMU)}" y="{_emu(bx.y, SLIDE_H_EMU)}"/>'
                f'<a:ext cx="{_emu(bx.w, SLIDE_W_EMU)}" cy="{_emu(bx.h, SLIDE_H_EMU)}"/></a:xfrm>'
                f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>{fill_xml}'
                f"</p:spPr>"
                f"<p:txBody><a:bodyPr wrap=\"square\"/><a:lstStyle/>{''.join(paras)}</p:txBody>"
                f"</p:sp>"
            )
            shape_id += 1

        for tb in sl.tables:
            n_rows = len(tb.rows)
            n_cols = max((len(r) for r in tb.rows), default=1)
            col_w = max(1000, _emu(tb.w, SLIDE_W_EMU) // max(1, n_cols))
            row_h = max(1000, _emu(tb.h, SLIDE_H_EMU) // max(1, n_rows))
            grid_xml = "".join(f'<a:gridCol w="{col_w}"/>' for _ in range(n_cols))
            sz = int(round(tb.font_pt * 100))
            tr_list: list[str] = []
            for ri, rvals in enumerate(tb.rows):
                is_hdr = ri == 0
                c_fg = _clean_hex(tb.header_fg_hex if is_hdr else tb.fg_hex)
                c_bg = _clean_hex(tb.header_fill_hex if is_hdr else tb.cell_fill_hex)
                b_attr = ' b="1"' if is_hdr else ""
                tc_list: list[str] = []
                for ci in range(n_cols):
                    val = rvals[ci] if ci < len(rvals) else ""
                    tc_list.append(
                        f"<a:tc><a:txBody><a:bodyPr/><a:lstStyle/>"
                        f'<a:p><a:r><a:rPr lang="en-US" sz="{sz}"{b_attr}>'
                        f'<a:solidFill><a:srgbClr val="{c_fg}"/></a:solidFill></a:rPr>'
                        f"<a:t>{xml_esc(val)}</a:t></a:r></a:p></a:txBody>"
                        f'<a:tcPr><a:solidFill><a:srgbClr val="{c_bg}"/></a:solidFill></a:tcPr></a:tc>'
                    )
                tr_list.append(f'<a:tr h="{row_h}">{"".join(tc_list)}</a:tr>')
            sp_chunks.append(
                f"<p:graphicFrame>"
                f'<p:nvGraphicFramePr><p:cNvPr id="{shape_id}" name="{xml_esc(tb.name)}"/>'
                f"<p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr>"
                f'<p:xfrm><a:off x="{_emu(tb.x, SLIDE_W_EMU)}" y="{_emu(tb.y, SLIDE_H_EMU)}"/>'
                f'<a:ext cx="{_emu(tb.w, SLIDE_W_EMU)}" cy="{_emu(tb.h, SLIDE_H_EMU)}"/></p:xfrm>'
                f'<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table">'
                f"<a:tbl><a:tblPr firstRow=\"1\" bandRow=\"1\"/><a:tblGrid>{grid_xml}</a:tblGrid>"
                f"{''.join(tr_list)}</a:tbl></a:graphicData></a:graphic></p:graphicFrame>"
            )
            shape_id += 1

        for im in sl.images:
            m_idx = len(media_blobs) + 1
            m_name = f"image{m_idx}.png"
            media_blobs.append((m_name, im.png_bytes))
            rid = f"rId{next_rid}"
            next_rid += 1
            rel_entries.append(
                f'<Relationship Id="{rid}" '
                f'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" '
                f'Target="../media/{m_name}"/>'
            )
            sp_chunks.append(
                f"<p:pic>"
                f'<p:nvPicPr><p:cNvPr id="{shape_id}" name="{xml_esc(im.name)}"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
                f'<p:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
                f"<p:spPr>"
                f'<a:xfrm><a:off x="{_emu(im.x, SLIDE_W_EMU)}" y="{_emu(im.y, SLIDE_H_EMU)}"/>'
                f'<a:ext cx="{_emu(im.w, SLIDE_W_EMU)}" cy="{_emu(im.h, SLIDE_H_EMU)}"/></a:xfrm>'
                f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>'
            )
            shape_id += 1

        if sl.notes.strip():
            rid_n = f"rId{next_rid}"
            next_rid += 1
            rel_entries.append(
                f'<Relationship Id="{rid_n}" '
                f'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide" '
                f'Target="../notesSlides/notesSlide{s_idx}.xml"/>'
            )
            notes_xmls.append(
                (
                    s_idx,
                    f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                    f'<p:notes xmlns:p="{P_NS}" xmlns:a="{A_NS}" xmlns:r="{R_NS}">'
                    f"<p:cSld><p:spTree>"
                    f'<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
                    f"<p:grpSpPr/>"
                    f'<p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                    f"<p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/>"
                    f"<a:p><a:r><a:t>{xml_esc(sl.notes)}</a:t></a:r></a:p></p:txBody></p:sp>"
                    f"</p:spTree></p:cSld></p:notes>",
                )
            )

        bg_c = _clean_hex(sl.bg_hex, "F8FAFC")
        s_xml = (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<p:sld xmlns:p="{P_NS}" xmlns:a="{A_NS}" xmlns:r="{R_NS}">'
            f'<p:cSld><p:bg><p:bgPr><a:solidFill><a:srgbClr val="{bg_c}"/></a:solidFill>'
            f"<a:effectLst/></p:bgPr></p:bg><p:spTree>"
            f'<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            f"<p:grpSpPr><a:xfrm><a:off x=\"0\" y=\"0\"/><a:ext cx=\"0\" cy=\"0\"/>"
            f"<a:chOff x=\"0\" y=\"0\"/><a:chExt cx=\"0\" cy=\"0\"/></a:xfrm></p:grpSpPr>"
            f"{''.join(sp_chunks)}</p:spTree></p:cSld></p:sld>"
        )
        s_rels = (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<Relationships xmlns="{PKG_REL_NS}">{"".join(rel_entries)}</Relationships>'
        )
        slide_xmls.append((s_xml, s_rels))

    ct_overrides = [
        '<Override PartName="/ppt/presentation.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>',
        '<Override PartName="/ppt/slideMasters/slideMaster1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>',
        '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>',
        '<Override PartName="/ppt/theme/theme1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>',
    ]
    for i in range(1, len(slides) + 1):
        ct_overrides.append(
            f'<Override PartName="/ppt/slides/slide{i}.xml" '
            f'ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
        )
    for n_idx, _ in notes_xmls:
        ct_overrides.append(
            f'<Override PartName="/ppt/notesSlides/notesSlide{n_idx}.xml" '
            f'ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"/>'
        )

    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Default Extension="png" ContentType="image/png"/>'
        f"{''.join(ct_overrides)}</Types>"
    )
    root_rels = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{PKG_REL_NS}">'
        f'<Relationship Id="rId1" '
        f'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        f'Target="ppt/presentation.xml"/></Relationships>'
    )
    pres_rels_list = [
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" '
        'Target="slideMasters/slideMaster1.xml"/>',
        '<Relationship Id="rId2" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" '
        'Target="theme/theme1.xml"/>',
    ]
    sld_id_list: list[str] = []
    for i in range(1, len(slides) + 1):
        rid = f"rId{i + 2}"
        pres_rels_list.append(
            f'<Relationship Id="{rid}" '
            f'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" '
            f'Target="slides/slide{i}.xml"/>'
        )
        sld_id_list.append(f'<p:sldId id="{255 + i}" r:id="{rid}"/>')

    pres_xml = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<p:presentation xmlns:p="{P_NS}" xmlns:a="{A_NS}" xmlns:r="{R_NS}">'
        f'<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
        f"<p:sldIdLst>{''.join(sld_id_list)}</p:sldIdLst>"
        f'<p:sldSz cx="{SLIDE_W_EMU}" cy="{SLIDE_H_EMU}" type="screen16x9"/>'
        f'<p:notesSz cx="6858000" cy="9144000"/></p:presentation>'
    )
    pres_rels = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{PKG_REL_NS}">{"".join(pres_rels_list)}</Relationships>'
    )
    master_xml = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<p:sldMaster xmlns:p="{P_NS}" xmlns:a="{A_NS}" xmlns:r="{R_NS}">'
        f"<p:cSld><p:spTree>"
        f'<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        f"<p:grpSpPr/></p:spTree></p:cSld>"
        f'<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" '
        f'accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
        f'<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>'
    )
    master_rels = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{PKG_REL_NS}">'
        f'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
        f'<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>'
        f"</Relationships>"
    )
    layout_xml = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<p:sldLayout xmlns:p="{P_NS}" xmlns:a="{A_NS}" xmlns:r="{R_NS}" type="blank">'
        f"<p:cSld name=\"Blank\"><p:spTree>"
        f'<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        f"<p:grpSpPr/></p:spTree></p:cSld></p:sldLayout>"
    )
    layout_rels = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{PKG_REL_NS}">'
        f'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/>'
        f"</Relationships>"
    )
    theme_xml = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<a:theme xmlns:a="{A_NS}" name="Office Theme"><a:themeElements>'
        f'<a:clrScheme name="Office">'
        f'<a:dk1><a:srgbClr val="0F172A"/></a:dk1><a:lt1><a:srgbClr val="F8FAFC"/></a:lt1>'
        f'<a:dk2><a:srgbClr val="1E293B"/></a:dk2><a:lt2><a:srgbClr val="E2E8F0"/></a:lt2>'
        f'<a:accent1><a:srgbClr val="2563EB"/></a:accent1><a:accent2><a:srgbClr val="0D9488"/></a:accent2>'
        f'<a:accent3><a:srgbClr val="D97706"/></a:accent3><a:accent4><a:srgbClr val="DC2626"/></a:accent4>'
        f'<a:accent5><a:srgbClr val="7C3AED"/></a:accent5><a:accent6><a:srgbClr val="16A34A"/></a:accent6>'
        f'<a:hlink><a:srgbClr val="2563EB"/></a:hlink><a:folHlink><a:srgbClr val="7C3AED"/></a:folHlink>'
        f"</a:clrScheme>"
        f'<a:fontScheme name="Office"><a:majorFont><a:latin typeface="Liberation Sans"/></a:majorFont>'
        f'<a:minorFont><a:latin typeface="Liberation Sans"/></a:minorFont></a:fontScheme>'
        f'<a:fmtScheme name="Office"><a:fillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:fillStyleLst>'
        f'<a:lnStyleLst><a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln></a:lnStyleLst>'
        f"<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>"
        f"<a:bgFillStyleLst><a:solidFill><a:schemeClr val=\"phClr\"/></a:solidFill></a:bgFillStyleLst></a:fmtScheme>"
        f"</a:themeElements></a:theme>"
    )

    with ZipFile(path, "w", compression=ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("ppt/presentation.xml", pres_xml)
        zf.writestr("ppt/_rels/presentation.xml.rels", pres_rels)
        zf.writestr("ppt/slideMasters/slideMaster1.xml", master_xml)
        zf.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels", master_rels)
        zf.writestr("ppt/slideLayouts/slideLayout1.xml", layout_xml)
        zf.writestr("ppt/slideLayouts/_rels/slideLayout1.xml.rels", layout_rels)
        zf.writestr("ppt/theme/theme1.xml", theme_xml)
        for i, (s_xml, s_rels) in enumerate(slide_xmls, start=1):
            zf.writestr(f"ppt/slides/slide{i}.xml", s_xml)
            zf.writestr(f"ppt/slides/_rels/slide{i}.xml.rels", s_rels)
        for n_idx, n_xml in notes_xmls:
            zf.writestr(f"ppt/notesSlides/notesSlide{n_idx}.xml", n_xml)
        for m_name, blob in media_blobs:
            zf.writestr(f"ppt/media/{m_name}", blob)


def _local_tag(el: ET.Element) -> str:
    return el.tag.rsplit("}", 1)[-1]


def _first_srgb(el: ET.Element | None) -> str:
    if el is None:
        return ""
    for ch in el.iter():
        if _local_tag(ch) == "srgbClr":
            v = ch.attrib.get("val", "").strip()
            if v:
                return _clean_hex(v, "")
    return ""


def _box_iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ax0, ay0, aw, ah = a
    bx0, by0, bw, bh = b
    ax1, ay1 = ax0 + aw, ay0 + ah
    bx1, by1 = bx0 + bw, by0 + bh
    ix = max(0.0, min(ax1, bx1) - max(ax0, bx0))
    iy = max(0.0, min(ay1, by1) - max(ay0, by0))
    inter = ix * iy
    if inter <= 0.0:
        return 0.0
    union = aw * ah + bw * bh - inter
    return inter / max(1e-9, union)


def inspect_pptx_deck(path: Path) -> dict[str, Any]:
    """Namespace-agnostic OOXML `.pptx` structural, visual-layout, typography & embedded-media inspector."""
    if not path.is_file():
        return {"ok": False, "error": "missing_file", "slide_count": 0, "slides": []}
    try:
        with ZipFile(path, "r") as zf:
            names = set(zf.namelist())
            if "ppt/presentation.xml" not in names:
                return {"ok": False, "error": "missing_presentation_xml", "slide_count": 0, "slides": []}
            pres_root = ET.fromstring(zf.read("ppt/presentation.xml"))
            cx, cy = SLIDE_W_EMU, SLIDE_H_EMU
            ordered_rids: list[str] = []
            for el in pres_root.iter():
                lt = _local_tag(el)
                if lt == "sldSz":
                    cx = max(1, int(el.attrib.get("cx", str(SLIDE_W_EMU))))
                    cy = max(1, int(el.attrib.get("cy", str(SLIDE_H_EMU))))
                elif lt == "sldId":
                    for k, v in el.attrib.items():
                        if k.endswith("id") and k != "id":
                            ordered_rids.append(v)
            pres_rels_map: dict[str, str] = {}
            if "ppt/_rels/presentation.xml.rels" in names:
                pr_root = ET.fromstring(zf.read("ppt/_rels/presentation.xml.rels"))
                for rel in pr_root.iter():
                    if _local_tag(rel) == "Relationship":
                        rid = rel.attrib.get("Id", "")
                        tgt = rel.attrib.get("Target", "")
                        if rid and tgt:
                            norm = tgt.lstrip("/") if tgt.startswith("/ppt/") else posixpath.normpath(posixpath.join("ppt", tgt))
                            pres_rels_map[rid] = norm
            slide_paths = [pres_rels_map[r] for r in ordered_rids if r in pres_rels_map and pres_rels_map[r] in names]
            if not slide_paths:
                slide_paths = sorted(
                    (n for n in names if n.startswith("ppt/slides/slide") and n.endswith(".xml")),
                    key=lambda s: int("".join(ch for ch in s if ch.isdigit()) or "0"),
                )

            slides_info: list[dict[str, Any]] = []
            for idx, spath in enumerate(slide_paths, start=1):
                s_root = ET.fromstring(zf.read(spath))
                s_dir = posixpath.dirname(spath)
                rels_path = posixpath.join(s_dir, "_rels", posixpath.basename(spath) + ".rels")
                s_rels: dict[str, str] = {}
                notes_target = ""
                if rels_path in names:
                    sr_root = ET.fromstring(zf.read(rels_path))
                    for rel in sr_root.iter():
                        if _local_tag(rel) == "Relationship":
                            rid = rel.attrib.get("Id", "")
                            tgt = rel.attrib.get("Target", "")
                            rtype = rel.attrib.get("Type", "")
                            norm = tgt.lstrip("/") if tgt.startswith("/ppt/") else posixpath.normpath(posixpath.join(s_dir, tgt))
                            s_rels[rid] = norm
                            if rtype.endswith("/notesSlide"):
                                notes_target = norm

                bg_hex = "F8FAFC"
                for el in s_root.iter():
                    if _local_tag(el) == "bg":
                        c = _first_srgb(el)
                        if c:
                            bg_hex = c
                        break

                elements: list[dict[str, Any]] = []
                tables: list[list[list[str]]] = []
                images: list[dict[str, Any]] = []
                texts: list[str] = []
                font_pts: list[float] = []
                contrasts: list[float] = []

                sp_tree = None
                for el in s_root.iter():
                    if _local_tag(el) == "spTree":
                        sp_tree = el
                        break

                for child in (list(sp_tree) if sp_tree is not None else []):
                    ctag = _local_tag(child)
                    if ctag not in ("sp", "graphicFrame", "pic"):
                        continue
                    bx = by = bw = bh = 0.0
                    has_xfrm = False
                    for sub in child.iter():
                        if _local_tag(sub) == "xfrm":
                            for xch in sub:
                                xlt = _local_tag(xch)
                                if xlt == "off":
                                    bx = int(xch.attrib.get("x", "0")) / cx
                                    by = int(xch.attrib.get("y", "0")) / cy
                                elif xlt == "ext":
                                    bw = int(xch.attrib.get("cx", "0")) / cx
                                    bh = int(xch.attrib.get("cy", "0")) / cy
                            has_xfrm = bw > 0 and bh > 0
                            break

                    if ctag == "sp":
                        sp_pr = next((s for s in child if _local_tag(s) == "spPr"), None)
                        fill_hex = _first_srgb(sp_pr)
                        eff_bg = fill_hex or bg_hex
                        sp_lines: list[str] = []
                        for p_el in child.iter():
                            if _local_tag(p_el) == "p":
                                p_txt_parts: list[str] = []
                                for r_el in p_el.iter():
                                    rlt = _local_tag(r_el)
                                    if rlt == "rPr":
                                        if "sz" in r_el.attrib:
                                            try:
                                                font_pts.append(int(r_el.attrib["sz"]) / 100.0)
                                            except ValueError:
                                                pass
                                        rfg = _first_srgb(r_el)
                                        if rfg:
                                            contrasts.append(wcag_contrast_ratio(rfg, eff_bg))
                                    elif rlt == "t" and r_el.text:
                                        p_txt_parts.append(r_el.text)
                                joined_p = "".join(p_txt_parts).strip()
                                if joined_p:
                                    sp_lines.append(joined_p)
                        if sp_lines:
                            texts.extend(sp_lines)
                        if has_xfrm:
                            elements.append(
                                {
                                    "kind": "textbox",
                                    "bbox": (round(bx, 4), round(by, 4), round(bw, 4), round(bh, 4)),
                                    "text": "\n".join(sp_lines),
                                    "fill_hex": fill_hex,
                                }
                            )
                    elif ctag == "graphicFrame":
                        for tbl_el in child.iter():
                            if _local_tag(tbl_el) == "tbl":
                                rows_data: list[list[str]] = []
                                for tr_el in tbl_el:
                                    if _local_tag(tr_el) != "tr":
                                        continue
                                    row_cells: list[str] = []
                                    for tc_el in tr_el:
                                        if _local_tag(tc_el) != "tc":
                                            continue
                                        tc_pr = next((x for x in tc_el if _local_tag(x) == "tcPr"), None)
                                        cell_bg = _first_srgb(tc_pr) or bg_hex
                                        c_txts: list[str] = []
                                        for r_el in tc_el.iter():
                                            rlt = _local_tag(r_el)
                                            if rlt == "rPr":
                                                if "sz" in r_el.attrib:
                                                    try:
                                                        font_pts.append(int(r_el.attrib["sz"]) / 100.0)
                                                    except ValueError:
                                                        pass
                                                rfg = _first_srgb(r_el)
                                                if rfg:
                                                    contrasts.append(wcag_contrast_ratio(rfg, cell_bg))
                                            elif rlt == "t" and r_el.text:
                                                c_txts.append(r_el.text)
                                        cs = "".join(c_txts).strip()
                                        row_cells.append(cs)
                                        if cs:
                                            texts.append(cs)
                                    rows_data.append(row_cells)
                                tables.append(rows_data)
                        if has_xfrm:
                            elements.append(
                                {
                                    "kind": "table",
                                    "bbox": (round(bx, 4), round(by, 4), round(bw, 4), round(bh, 4)),
                                }
                            )
                    elif ctag == "pic":
                        embed_rid = ""
                        for bl in child.iter():
                            if _local_tag(bl) == "blip":
                                for ak, av in bl.attrib.items():
                                    if ak.endswith("embed"):
                                        embed_rid = av
                                        break
                        m_path = s_rels.get(embed_rid, "")
                        im_meta: dict[str, Any] = {"media_path": m_path, "valid_png": False, "width": 0, "height": 0, "color_std": 0.0}
                        if m_path and m_path in names:
                            raw_m = zf.read(m_path)
                            try:
                                iw, ih, rgba = decode_rgba_png(raw_m)
                                step = max(1, (iw * ih) // 400)
                                lum_vals = [
                                    0.299 * rgba[4 * p] + 0.587 * rgba[4 * p + 1] + 0.114 * rgba[4 * p + 2]
                                    for p in range(0, iw * ih, step)
                                ]
                                mean_l = sum(lum_vals) / max(1, len(lum_vals))
                                std_l = math.sqrt(sum((v - mean_l) ** 2 for v in lum_vals) / max(1, len(lum_vals)))
                                im_meta.update({"valid_png": True, "width": iw, "height": ih, "color_std": round(std_l, 2)})
                            except Exception:
                                pass
                        images.append(im_meta)
                        if has_xfrm:
                            elements.append(
                                {
                                    "kind": "picture",
                                    "bbox": (round(bx, 4), round(by, 4), round(bw, 4), round(bh, 4)),
                                    "image": im_meta,
                                }
                            )

                notes_txt = ""
                if notes_target and notes_target in names:
                    n_root = ET.fromstring(zf.read(notes_target))
                    n_parts = [el.text.strip() for el in n_root.iter() if _local_tag(el) == "t" and el.text and el.text.strip()]
                    notes_txt = " ".join(n_parts)

                fg_boxes = [e["bbox"] for e in elements if e["bbox"][2] * e["bbox"][3] < 0.82]
                max_iou = 0.0
                for i_a in range(len(fg_boxes)):
                    for i_b in range(i_a + 1, len(fg_boxes)):
                        max_iou = max(max_iou, _box_iou(fg_boxes[i_a], fg_boxes[i_b]))

                in_bounds = all(
                    b[0] >= -0.015 and b[1] >= -0.015 and (b[0] + b[2]) <= 1.015 and (b[1] + b[3]) <= 1.015
                    for b in fg_boxes
                )
                cov = min(1.0, sum(b[2] * b[3] for b in fg_boxes))
                full_text = "\n".join(texts)
                words = [w for w in full_text.split() if w]

                slides_info.append(
                    {
                        "index": idx,
                        "bg_hex": bg_hex,
                        "elements": elements,
                        "tables": tables,
                        "images": images,
                        "full_text": full_text,
                        "word_count": len(words),
                        "notes": notes_txt,
                        "max_overlap_iou": round(max_iou, 4),
                        "in_bounds": in_bounds,
                        "coverage_ratio": round(cov, 4),
                        "min_font_pt": min(font_pts) if font_pts else 16.0,
                        "max_font_pt": max(font_pts) if font_pts else 28.0,
                        "min_contrast": min(contrasts) if contrasts else wcag_contrast_ratio("0F172A", bg_hex),
                    }
                )

        pdf_pages = len(slides_info)
        if shutil.which("libreoffice") and shutil.which("pdfinfo"):
            with tempfile.TemporaryDirectory() as tmp:
                u_dir = Path(tmp) / "lo_p"
                cp = subprocess.run(
                    ["libreoffice", f"-env:UserInstallation=file://{u_dir}", "--headless", "--convert-to", "pdf", "--outdir", str(tmp), str(path)],
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                pdf_p = Path(tmp) / (path.stem + ".pdf")
                if cp.returncode == 0 and pdf_p.is_file():
                    cpi = subprocess.run(["pdfinfo", str(pdf_p)], capture_output=True, text=True, timeout=15)
                    for ln in cpi.stdout.splitlines():
                        if ln.lower().startswith("pages:"):
                            try:
                                pdf_pages = int(ln.split(":", 1)[1].strip())
                            except ValueError:
                                pass

        return {
            "ok": True,
            "aspect_ratio": round(cx / max(1, cy), 4),
            "slide_count": len(slides_info),
            "pdf_pages": pdf_pages,
            "slides": slides_info,
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc), "slide_count": 0, "slides": []}


def summarize_checklist(items: list[tuple[str, bool, str]]) -> dict[str, Any]:
    passed = sum(1 for _, ok, _ in items if ok)
    failed = [{"id": cid, "reason": msg} for cid, ok, msg in items if not ok]
    return {
        "total_items": len(items),
        "passed_items": passed,
        "pass_rate": round(passed / max(1, len(items)), 4),
        "all_passed": len(failed) == 0,
        "failed_items": failed,
    }
