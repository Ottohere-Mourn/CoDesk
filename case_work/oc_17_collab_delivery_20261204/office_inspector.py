"""Host-only, three-stage LibreOffice/DOCX/PDF evidence inspection.

No UNO extension or actor-visible evaluator is used.  The three stages are:
1) observed GUI actions from the formal runner's actions.jsonl;
2) offline package/XML inspection of ODS or DOCX;
3) pinned PDF page/text/bounding-box inspection using Poppler or PyMuPDF.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

NS = {
    "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
    "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
    "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
}


def read_json(path: str | Path, default: Any = None) -> Any:
    p = Path(path)
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else default


def normalize_audit_text(value: Any) -> str:
    """Normalize line wraps and layout whitespace before semantic text checks."""
    return re.sub(r"\s+", " ", str(value or "")).strip()


def action_summary(action_paths: list[str | Path], *, required_app: str | None = None) -> dict[str, Any]:
    gui = cli = total = 0
    gui_rows: list[dict[str, Any]] = []
    for path in action_paths:
        p = Path(path)
        if not p.is_file():
            continue
        for raw in p.read_text(encoding="utf-8", errors="replace").splitlines():
            if not raw.strip():
                continue
            try:
                row = json.loads(raw)
            except json.JSONDecodeError:
                continue
            total += 1
            tool = str(row.get("tool", row.get("name", row.get("action", "")))).lower()
            server = str(row.get("server", row.get("tool_server", ""))).lower()
            args = row.get("args", row.get("arguments", {}))
            details = json.dumps(args, ensure_ascii=False, default=str).lower() if isinstance(args, (dict, list)) else str(args).lower()
            # The formal OSWorld runner records the focused X11 title as
            # `window_before`; accept its canonical emitted field first and
            # keep compatibility with normalized/older action streams.
            title_fields = (
                row.get("window_title"), row.get("active_window_title"),
                row.get("title"), row.get("window_before"),
                row.get("application"), row.get("app"), row.get("process_name"),
            )
            title = " ".join(str(value) for value in title_fields if value)
            mutating_gui = any(x in tool for x in ("click", "drag", "type", "key", "scroll", "move"))
            is_cli = any(x in server or x in tool for x in ("guest_cli", "terminal", "shell", "exec_command"))
            if mutating_gui:
                gui += 1
                app_match = required_app is None or required_app.lower() in title.lower() or required_app.lower() in details
                gui_rows.append({"tool": tool, "title": title, "app_match": app_match, "timestamp": row.get("timestamp", row.get("t"))})
            elif is_cli:
                cli += 1
    return {"total_actor_actions": total, "gui_interactions": gui, "cli_calls": cli,
            "required_app": required_app, "required_app_gui_interactions": sum(bool(x["app_match"]) for x in gui_rows),
            "gui_samples": gui_rows[:30]}


def ods_audit(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    with zipfile.ZipFile(p) as zf:
        names = set(zf.namelist())
        if "content.xml" not in names:
            return {"valid_package": False, "reason": "content.xml missing", "has_data_pilot": False}
        root = ET.fromstring(zf.read("content.xml"))
    pilot_tables = root.findall(".//table:data-pilot-table", NS)
    sheets: dict[str, list[list[str]]] = {}
    for table in root.findall(".//table:table", NS):
        name = table.attrib.get(f"{{{NS['table']}}}name", "")
        rows: list[list[str]] = []
        for tr in table.findall("table:table-row", NS):
            row_values: list[str] = []
            for cell in list(tr):
                if cell.tag not in (f"{{{NS['table']}}}table-cell", f"{{{NS['table']}}}covered-table-cell"):
                    continue
                repeat = int(cell.attrib.get(f"{{{NS['table']}}}number-columns-repeated", "1"))
                text_value = "".join(t.text or "" for t in cell.findall(".//text:p", NS))
                value = cell.attrib.get(f"{{{NS['office']}}}value", text_value)
                row_values.extend([str(value)] * min(repeat, 1000))
            rows.append(row_values)
        if name:
            sheets[name] = rows
    cached_pivot_rows = sheets.get("Pivot_View", [])
    source_rows = sheets.get("Pivot_Source", [])
    pivot_data_rows = cached_pivot_rows[1:] if cached_pivot_rows else []
    populated_pivot_rows = [row for row in pivot_data_rows if any(str(v).strip() for v in row)]
    stale_revision_rows = [row for row in populated_pivot_rows
                           if any("prior-revision" in str(v).lower() for v in row)]
    pivot_source_range = None
    if pilot_tables:
        pivot_source_range = pilot_tables[0].attrib.get(
            "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}source-cell-range-address")
    return {"valid_package": True, "has_data_pilot": bool(pilot_tables),
            "data_pilot_count": len(pilot_tables), "data_pilot_names": [x.attrib.get(f"{{{NS['table']}}}name") for x in pilot_tables],
            "sheet_names": sorted(sheets), "pivot_view_rows": cached_pivot_rows,
            "pivot_source_rows": len([r for r in source_rows[1:] if any(str(v).strip() for v in r)]),
            "pivot_view_data_rows": len(populated_pivot_rows),
            "pivot_stale_revision_rows": len(stale_revision_rows),
            "pivot_source_range": pivot_source_range,
            "pivot_view_nonempty": bool(populated_pivot_rows)}


def odf_page_audit(path: str | Path) -> dict[str, Any]:
    """Read page names/text from ODP/ODG package XML without UNO extensions."""
    p = Path(path)
    try:
        with zipfile.ZipFile(p) as zf:
            names=set(zf.namelist())
            if "content.xml" not in names:
                return {"valid_package":False,"page_count":0,"page_names":[],"text":""}
            root=ET.fromstring(zf.read("content.xml"))
    except Exception as exc:
        return {"valid_package":False,"page_count":0,"page_names":[],"text":"","error":type(exc).__name__}
    pages=root.findall(".//draw:page",{"draw":"urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"})
    labels=[];texts=[]
    for page in pages:
        labels.append(page.attrib.get("{urn:oasis:names:tc:opendocument:xmlns:drawing:1.0}name",""))
        texts.extend(x.text or "" for x in page.findall(".//text:p",NS))
    return {"valid_package":True,"page_count":len(pages),"page_names":labels,"text":" ".join(texts)}


def docx_audit(path: str | Path) -> dict[str, Any]:
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        if "word/document.xml" not in names:
            return {"valid_package": False, "reason": "word/document.xml missing"}
        document = ET.fromstring(zf.read("word/document.xml"))
        comments = ET.fromstring(zf.read("word/comments.xml")) if "word/comments.xml" in names else None
    ins = len(document.findall(".//w:ins", NS))
    dele = len(document.findall(".//w:del", NS))
    comment_ids = {x.attrib.get(f"{{{NS['w']}}}id") for x in document.findall(".//w:commentRangeStart", NS)}
    comment_payloads = len(comments.findall(".//w:comment", NS)) if comments is not None else 0
    comment_ids_declared = {x.attrib.get(f"{{{NS['w']}}}id") for x in comments.findall(".//w:comment", NS)} if comments is not None else set()
    text = " ".join(x.text or "" for x in document.findall(".//w:t", NS))
    return {"valid_package": True, "tracked_insertions": ins, "tracked_deletions": dele,
            "comments_xml": comments is not None, "comment_payloads": comment_payloads,
            "anchored_comment_ids": sorted(x for x in comment_ids if x),
            "declared_comment_ids": sorted(x for x in comment_ids_declared if x),
            "comment_anchors_valid": bool(comment_ids) and comment_ids <= comment_ids_declared,
            "text_chars": len(text), "text": text}


def pdf_audit(path: str | Path, *, required_terms: list[str] | None = None,
              page_limit: int | None = None) -> dict[str, Any]:
    p = Path(path)
    pdfinfo = shutil.which("pdfinfo")
    pdftotext = shutil.which("pdftotext")
    if pdfinfo and pdftotext:
        info = subprocess.run([pdfinfo, str(p)], capture_output=True, text=True, timeout=60, check=True).stdout
        match = re.search(r"^Pages:\s+(\d+)", info, re.M)
        if not match:
            raise ValueError("pdfinfo returned no page count")
        pages = int(match.group(1))
        text = subprocess.run([pdftotext, "-layout", str(p), "-"], capture_output=True, text=True, timeout=90, check=True).stdout
        # Poppler's word boxes include font ascent/descent extents.  On stacked
        # title/subtitle lines those boxes may overlap even when the rendered
        # glyphs do not (false-positive layout failures).  Keep Poppler for
        # fixed-version text/page extraction, but prefer the narrower actual
        # word boxes from the same pinned PyMuPDF build used by offline tests.
        try:
            import fitz
            doc = fitz.open(p)
            geometry_pages = [(page_no, [(tuple(map(float, r[:4])), r[4]) for r in page.get_text("words")])
                              for page_no, page in enumerate(doc, 1)]
        except Exception:
            bbox = subprocess.run([pdftotext, "-bbox", str(p), "-"], capture_output=True, text=True, timeout=90, check=True).stdout
            geometry_pages = []
            for page_no, page_match in enumerate(re.finditer(r'<page\b[^>]*>(.*?)</page>', bbox, re.S), 1):
                words = re.findall(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">([^<]*)</word>', page_match.group(1))
                geometry_pages.append((page_no, [(tuple(map(float, b[:4])), b[4]) for b in words]))
        overlaps = []
        page_words = []
        for page_no, rows in geometry_pages:
            rows.sort(key=lambda r: (r[0][0], r[0][1]))
            page_words.extend(rows)
            for i, (a, wa) in enumerate(rows):
                for b, wb in rows[i + 1:]:
                    if b[0] >= a[2]:
                        break
                    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
                    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
                    inter = ix * iy
                    if inter > 0 and inter / max(1.0, min((a[2]-a[0])*(a[3]-a[1]), (b[2]-b[0])*(b[3]-b[1]))) > 0.15:
                        overlaps.append({"page": page_no, "word_a": wa, "word_b": wb, "intersection": round(inter, 2)})
                        if len(overlaps) >= 100:
                            break
                if len(overlaps) >= 100:
                    break
            if len(overlaps) >= 100:
                break
        word_boxes = page_words
    else:
        import fitz
        doc = fitz.open(p)
        pages = len(doc)
        text = "\n".join(page.get_text() for page in doc)
        word_boxes = []
        overlaps = []
        for page_no, page in enumerate(doc, 1):
            rows = [(tuple(map(float, r[:4])), r[4]) for r in page.get_text("words")]
            rows.sort(key=lambda r: (r[0][0], r[0][1]))
            word_boxes.extend(rows)
            for i, (a, wa) in enumerate(rows):
                for b, wb in rows[i + 1:]:
                    if b[0] >= a[2]:
                        break
                    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
                    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
                    inter = ix * iy
                    if inter and inter / max(1.0, min((a[2]-a[0])*(a[3]-a[1]), (b[2]-b[0])*(b[3]-b[1]))) > 0.15:
                        overlaps.append({"page": page_no, "word_a": wa, "word_b": wb, "intersection": round(inter, 2)})
                        if len(overlaps) >= 100:
                            break
                if len(overlaps) >= 100:
                    break
            if len(overlaps) >= 100:
                break
    # Text extraction from PDF can split a phrase over line wraps (for example
    # ``13\nmonths``).  Compare normalized text, while preserving the original
    # extracted text in evidence for diagnosis.
    normalized_text = normalize_audit_text(text).casefold()
    terms = required_terms or []
    term_hits = {term: normalize_audit_text(term).casefold() in normalized_text for term in terms}
    return {"pages": pages, "page_limit": page_limit, "within_page_limit": page_limit is None or pages <= page_limit,
            "required_terms": term_hits, "text_chars": len(text), "text": text,
            "word_box_count": len(word_boxes), "overlap_count": len(overlaps), "overlap_samples": overlaps[:25],
            "layout_nonoverlap": len(overlaps) == 0}


def three_stage_office_witness(*, action_paths: list[str | Path], application: str,
                               office_path: str | Path, office_kind: str,
                               pdf_path: str | Path, page_limit: int,
                               required_terms: list[str]) -> dict[str, Any]:
    actions = action_summary(action_paths, required_app=application)
    structural = ods_audit(office_path) if office_kind == "ods" else docx_audit(office_path)
    rendered = pdf_audit(pdf_path, required_terms=required_terms, page_limit=page_limit)
    valid_gui = actions["required_app_gui_interactions"] >= 1
    valid_structure = bool(structural.get("valid_package"))
    valid_render = rendered["within_page_limit"] and all(rendered["required_terms"].values()) and rendered["layout_nonoverlap"]
    return {"actions": actions, "structure": structural, "render": rendered,
            "passed": valid_gui and valid_structure and valid_render,
            "stage_passes": {"observed_gui": valid_gui, "office_internal_xml": valid_structure,
                             "pinned_pdf_render_ocr_geometry": valid_render}}
