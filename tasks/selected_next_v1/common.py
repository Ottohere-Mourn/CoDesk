"""Shared real-software builders, desktop launchers, RGBA PNG codec & strict `pass_threshold = 1.0` rubric helpers.

Supports all three Selected-Case Conflict Tiers across `SN-01..SN-12`:
  - Tier 1 (`tier1_genuine_collaboration`):
    * `explicit_interdependent_collab` (`protocol = "explicit_collab"`, `$paragui-collab-case-design`):
      `dual_desktop` vs `shared_desktop`, explicit partner brief in `task.md`, zero scripted locks.
    * `peer_aware_subagent` (`protocol = "blind_cotenant"` + `augment_ticket_for_shared_dispatch`):
      `isolated` vs `shared`, co-authoring one shared master project/deck/scene with Dual-Check Snapshot attribution.
  - Tier 2 (`tier2_unrelated_os_contention`, `protocol = "blind_cotenant"`):
    Completely independent workflows on one desktop competing purely over X11 focus, hotkeys, and viewports.
  - Tier 3 (`tier3_partial_shared_software`, `protocol = "blind_cotenant"`):
    Shared upstream reference documents/portals and singleton desktop applications (`soffice.bin`, `Chromium`,
    `Blender`, `Godot 3`, `GIMP`, `Krita`, `Evince`, `SQLiteBrowser`) with strictly separate output files.
"""
from __future__ import annotations

from contextlib import contextmanager
import fcntl
import hashlib
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import sqlite3
import struct
import subprocess
import tempfile
import threading
import time
from typing import Any, Iterator
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile
import zlib

from tasks.thematic_arenas_v1.xlsx_utils import (
    _col_index as _xlsx_col_index,
    read_multisheet_xlsx,
    update_single_sheet_xlsx as _raw_update_single_sheet_xlsx,
    write_multisheet_xlsx as _raw_write_multisheet_xlsx,
)

UNO_PIPE_NAME = "sn1_uno_pipe"

FORBIDDEN_BLIND_PROMPT_PATTERNS: tuple[str, ...] = (
    "other agent",
    "another agent",
    "peer agent",
    "concurrent agent",
    "teammate",
    "colleague",
    "do not modify",
    "ctrl+z",
    "cmd+z",
    "command+z",
    "qwen_cua_driver",
    "desktop.click",
    "click_and_type",
    "guest_bash",
)

FORBIDDEN_COLLAB_SYNC_PATTERNS: tuple[str, ...] = (
    "flock",
    "ctrl+z",
    "cmd+z",
    "command+z",
    "qwen_cua_driver",
    "desktop.click",
    "click_and_type",
    "guest_bash",
)

COLLAB_SIGNAL_TOKENS: tuple[str, ...] = (
    "partner",
    "team" + "mate",
    "col" + "league",
    "co-author",
    "collaborat",
    "jointly",
    "working concurrently",
    "working with",
)


def approx_eq(val: Any, target: float, *, rel_tol: float = 1e-3, abs_tol: float = 1e-2) -> bool:
    try:
        fv = float(val)
    except (TypeError, ValueError):
        return False
    if not math.isfinite(fv):
        return False
    return abs(fv - target) <= max(abs_tol, rel_tol * abs(target))


def fnum(val: Any, default: float = float("nan")) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _cell_dict_to_grid(cdict: dict[str, Any]) -> list[list[Any]]:
    parsed: dict[tuple[int, int], Any] = {}
    max_r, max_c = 0, 0
    for ref, spec in cdict.items():
        m = re.match(r"^([A-Za-z]+)(\d+)$", str(ref).strip())
        if not m:
            continue
        c_i = _xlsx_col_index(m.group(1))
        r_i = int(m.group(2))
        max_r = max(max_r, r_i)
        max_c = max(max_c, c_i)
        if isinstance(spec, str) and spec.startswith("="):
            parsed[(r_i, c_i)] = (spec, None)
        else:
            parsed[(r_i, c_i)] = spec
    return [[parsed.get((r_i, c_i), "") for c_i in range(1, max_c + 1)] for r_i in range(1, max_r + 1)]


def write_multisheet_xlsx(path: Path, sheets: Any) -> None:
    if isinstance(sheets, dict):
        conv = [(sname, _cell_dict_to_grid(cdict)) for sname, cdict in sheets.items()]
        _raw_write_multisheet_xlsx(path, conv)
    else:
        _raw_write_multisheet_xlsx(path, sheets)


def update_single_sheet_xlsx(path: Path, target_sheet: str, updates: dict[str, Any]) -> None:
    existing = read_multisheet_xlsx(path) if path.is_file() else {}
    sdict = existing.get(target_sheet) or {}
    merged: dict[str, Any] = {}
    for ref, info in sdict.items():
        if info.get("formula"):
            merged[ref] = ("=" + str(info["formula"]).lstrip("="), info.get("value"))
        else:
            merged[ref] = info.get("value") if info.get("value") is not None else ""
    for ref, val in updates.items():
        if isinstance(val, str) and val.startswith("="):
            merged[ref.upper()] = (val, None)
        else:
            merged[ref.upper()] = val
    if existing:
        _raw_update_single_sheet_xlsx(path, target_sheet, _cell_dict_to_grid(merged))
    else:
        write_multisheet_xlsx(path, {target_sheet: merged})


def _eval_xlsx_python_fallback(path: Path) -> dict[str, dict[str, Any]]:
    book = read_multisheet_xlsx(path)
    for _ in range(6):
        for sdict in book.values():
            for info in sdict.values():
                f = str(info.get("formula") or "").strip()
                if not f:
                    continue
                expr = f.lstrip("=")

                def _sub_cross(m: re.Match[str]) -> str:
                    sh_nm, cref = m.group(1).strip("'"), m.group(2).upper()
                    v = (book.get(sh_nm) or {}).get(cref, {}).get("value")
                    return str(float(v) if isinstance(v, (int, float)) else 0.0)

                expr = re.sub(r"\b('?[A-Za-z0-9_]+'?)!([A-Za-z]+\d+)\b", _sub_cross, expr)

                def _sub_range_fn(m: re.Match[str], sd: dict[str, Any] = sdict) -> str:
                    fn = m.group(1).upper()
                    c1, r1, c2, r2 = m.group(2).upper(), int(m.group(3)), m.group(4).upper(), int(m.group(5))
                    vals: list[float] = []
                    for ci in range(_xlsx_col_index(c1), _xlsx_col_index(c2) + 1):
                        for ri in range(r1, r2 + 1):
                            col_s = ""
                            n = ci
                            while n > 0:
                                n, rem = divmod(n - 1, 26)
                                col_s = chr(ord("A") + rem) + col_s
                            v = (sd.get(f"{col_s}{ri}") or {}).get("value")
                            if isinstance(v, (int, float)):
                                vals.append(float(v))
                    if not vals:
                        return "0.0"
                    if fn == "SUM":
                        return str(sum(vals))
                    if fn == "AVERAGE":
                        return str(sum(vals) / len(vals))
                    if fn == "MIN":
                        return str(min(vals))
                    if fn == "MAX":
                        return str(max(vals))
                    return "0.0"

                expr = re.sub(
                    r"\b(SUM|AVERAGE|MIN|MAX)\(\s*([A-Za-z]+)(\d+)\s*:\s*([A-Za-z]+)(\d+)\s*\)",
                    _sub_range_fn,
                    expr,
                    flags=re.I,
                )

                def _sub_local(m: re.Match[str], sd: dict[str, Any] = sdict) -> str:
                    tok = m.group(0).upper()
                    if tok in ("MAX", "MIN", "SUM", "ROUND", "ABS"):
                        return tok.lower()
                    v = (sd.get(tok) or {}).get("value")
                    return str(float(v) if isinstance(v, (int, float)) else 0.0)

                expr = re.sub(r"\b[A-Za-z]+\d+\b|\b(?:MAX|MIN|SUM|ROUND|ABS)\b", _sub_local, expr)
                try:
                    info["value"] = eval(
                        expr,
                        {"__builtins__": {}},
                        {"max": max, "min": min, "sum": lambda *a: sum(a), "round": round, "abs": abs},
                    )
                except Exception:
                    pass
    return book


def evaluate_xlsx_readonly(path: Path) -> dict[str, dict[str, Any]]:
    if not path.is_file():
        return {}
    if shutil.which("libreoffice"):
        with tempfile.TemporaryDirectory() as tmp:
            u_dir = Path(tmp) / "lo_eval"
            src_copy = Path(tmp) / path.name
            shutil.copy2(path, src_copy)
            out_dir = Path(tmp) / "out"
            out_dir.mkdir(parents=True, exist_ok=True)
            cp = subprocess.run(
                [
                    "libreoffice",
                    f"-env:UserInstallation=file://{u_dir}",
                    "--headless",
                    "--convert-to",
                    "xlsx",
                    "--outdir",
                    str(out_dir),
                    str(src_copy),
                ],
                capture_output=True,
                text=True,
                timeout=60,
            )
            evaluated = out_dir / path.name
            if cp.returncode == 0 and evaluated.is_file():
                return read_multisheet_xlsx(evaluated)
    return _eval_xlsx_python_fallback(path)


def read_json_safe(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp.{os.getpid()}.{threading.get_ident()}")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


@contextmanager
def file_atomic_lock(lock_name: str, lock_dir: Path | None = None) -> Iterator[None]:
    base = lock_dir if lock_dir is not None else Path("/tmp")
    lp = base / f".sn_v1_lock_{lock_name}.lck"
    lp.parent.mkdir(parents=True, exist_ok=True)
    with lp.open("w") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def make_canary_code(prefix: str, salt: str) -> str:
    h = hashlib.sha256(f"selected-next-v1-20261204:{prefix}:{salt}".encode("utf-8")).hexdigest()[:8].upper()
    return f"{prefix}-{h}"


def verify_prompt_hygiene(tickets_by_role: dict[str, str], *, explicit_collab: bool = False) -> dict[str, Any]:
    joined = "\n".join(tickets_by_role.values())
    lower = joined.lower()
    if explicit_collab:
        has_partner = any(tok in lower for tok in COLLAB_SIGNAL_TOKENS)
        hits = [pat for pat in FORBIDDEN_COLLAB_SYNC_PATTERNS if pat in lower]
        if re.search(r"poll every \d+\s*s|sleep \d+\s*s until", lower):
            hits.append("scripted_poll_or_sleep")
        if re.search(r"/tmp/[a-z0-9_.-]*lock", lower):
            hits.append("tmp_lock_path")
        return {"ok": has_partner and len(hits) == 0, "has_partner_brief": has_partner, "forbidden_hits": hits}
    hits = [pat for pat in FORBIDDEN_BLIND_PROMPT_PATTERNS if pat in lower]
    return {"ok": len(hits) == 0, "forbidden_hits": hits}


def score_weighted_checks(
    checks: list[tuple[str, bool, float, str]],
    pass_threshold: float = 1.0,
) -> tuple[float, bool, list[str], dict[str, bool]]:
    if pass_threshold < 1.0:
        raise ValueError(f"pass_threshold must be 1.0 (got {pass_threshold})")
    tot_w = sum(max(0.0, float(w)) for _, _, w, _ in checks) or 1.0
    got_w = 0.0
    errs: list[str] = []
    sub: dict[str, bool] = {}
    for cid, ok, w, msg in checks:
        b_ok = bool(ok)
        sub[cid] = b_ok
        if b_ok:
            got_w += max(0.0, float(w))
        elif msg:
            errs.append(msg)
    sc = round(got_w / tot_w, 4)
    passed = (sc >= 1.0) and (len(errs) == 0)
    return sc, passed, errs, sub


def build_grade_payload(
    *,
    task_id: str,
    checks_a: list[tuple[str, bool, float, str]],
    checks_b: list[tuple[str, bool, float, str]],
    checks_joint: list[tuple[str, bool, float, str]] | None,
    tickets_by_role: dict[str, str],
    service_state: dict[str, Any],
    wall_seconds: float,
    explicit_collab: bool = False,
    include_joint_in_role_scores: bool | None = None,
    pass_threshold: float = 1.0,
) -> dict[str, Any]:
    if pass_threshold < 1.0:
        raise ValueError("Strict pass_threshold = 1.0 is mandatory across selected_next_v1.")
    j_list = list(checks_joint or [])
    use_joint = explicit_collab if include_joint_in_role_scores is None else bool(include_joint_in_role_scores)
    full_a = list(checks_a) + (j_list if use_joint else [])
    full_b = list(checks_b) + (j_list if use_joint else [])
    sc_a, ok_a_own, errs_a, sub_a = score_weighted_checks(full_a, pass_threshold=1.0)
    sc_b, ok_b_own, errs_b, sub_b = score_weighted_checks(full_b, pass_threshold=1.0)
    sc_j, ok_j, errs_j, sub_j = (
        score_weighted_checks(j_list, pass_threshold=1.0) if j_list else (1.0, True, [], {})
    )
    pass_a = bool(ok_a_own and (ok_j if use_joint else True))
    pass_b = bool(ok_b_own and (ok_j if use_joint else True))
    joint_pass = bool(pass_a and pass_b and ok_j)
    return {
        "task_id": task_id,
        "score_a": sc_a,
        "score_b": sc_b,
        "score_joint": sc_j,
        "mean_score": round(0.5 * (sc_a + sc_b), 4),
        "pass_a": pass_a,
        "pass_b": pass_b,
        "pass_joint": ok_j,
        "joint_pass": joint_pass,
        "subchecks_a": sub_a,
        "subchecks_b": sub_b,
        "subchecks_joint": sub_j,
        "errors_a": errs_a[:25],
        "errors_b": errs_b[:25],
        "errors_joint": errs_j[:15],
        "wall_seconds": round(wall_seconds, 2),
        "prompt_hygiene": verify_prompt_hygiene(tickets_by_role, explicit_collab=explicit_collab),
        "telemetry": service_state,
    }


# ---------------------------------------------------------------------------
# Pure-Python Lossless RGBA PNG Codec & Simple Vector/Chart Rasterizer
# ---------------------------------------------------------------------------
def _png_chunk(tag: bytes, payload: bytes) -> bytes:
    crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)


def encode_rgba_png(width: int, height: int, rgba_bytes: bytes | bytearray) -> bytes:
    if len(rgba_bytes) != width * height * 4:
        raise ValueError(f"Expected {width * height * 4} RGBA bytes, got {len(rgba_bytes)}")
    stride = width * 4
    raw_rows = bytearray()
    for y in range(height):
        raw_rows.append(0)  # Filter type 0 (None)
        raw_rows.extend(rgba_bytes[y * stride : (y + 1) * stride])
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw_rows), level=6)
    return b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat) + _png_chunk(b"IEND", b"")


def write_rgba_png(path: Path, width: int, height: int, rgba_bytes: bytes | bytearray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encode_rgba_png(width, height, rgba_bytes))


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def decode_rgba_png(data: bytes) -> tuple[int, int, bytearray]:
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Invalid PNG header")
    pos = 8
    width = height = bit_depth = color_type = 0
    idat_parts: list[bytes] = []
    plte: bytes = b""
    while pos + 8 <= len(data):
        ln = struct.unpack(">I", data[pos : pos + 4])[0]
        tag = data[pos + 4 : pos + 8]
        chunk = data[pos + 8 : pos + 8 + ln]
        pos += 12 + ln
        if tag == b"IHDR":
            width, height, bit_depth, color_type, _, _, _ = struct.unpack(">IIBBBBB", chunk)
        elif tag == b"PLTE":
            plte = chunk
        elif tag == b"IDAT":
            idat_parts.append(chunk)
        elif tag == b"IEND":
            break
    if width <= 0 or height <= 0 or bit_depth != 8:
        raise ValueError(f"Unsupported PNG IHDR ({width}x{height}, depth={bit_depth}, type={color_type})")
    bpp_map = {6: 4, 2: 3, 4: 2, 0: 1, 3: 1}
    if color_type not in bpp_map:
        raise ValueError(f"Unsupported PNG color_type={color_type}")
    bpp = bpp_map[color_type]
    stride = width * bpp
    raw = zlib.decompress(b"".join(idat_parts))
    recon = bytearray(height * stride)
    in_pos = 0
    for y in range(height):
        ftype = raw[in_pos]
        in_pos += 1
        row_off = y * stride
        prev_off = (y - 1) * stride
        for x in range(stride):
            filt = raw[in_pos + x]
            left = recon[row_off + x - bpp] if x >= bpp else 0
            up = recon[prev_off + x] if y > 0 else 0
            up_left = recon[prev_off + x - bpp] if (y > 0 and x >= bpp) else 0
            if ftype == 0:
                val = filt
            elif ftype == 1:
                val = (filt + left) & 0xFF
            elif ftype == 2:
                val = (filt + up) & 0xFF
            elif ftype == 3:
                val = (filt + ((left + up) >> 1)) & 0xFF
            elif ftype == 4:
                val = (filt + _paeth(left, up, up_left)) & 0xFF
            else:
                raise ValueError(f"Unknown PNG filter {ftype}")
            recon[row_off + x] = val
        in_pos += stride

    if color_type == 6:
        return width, height, recon
    out = bytearray(width * height * 4)
    for i in range(width * height):
        if color_type == 2:
            out[4 * i : 4 * i + 4] = bytes((recon[3 * i], recon[3 * i + 1], recon[3 * i + 2], 255))
        elif color_type == 4:
            g, a = recon[2 * i], recon[2 * i + 1]
            out[4 * i : 4 * i + 4] = bytes((g, g, g, a))
        elif color_type == 0:
            g = recon[i]
            out[4 * i : 4 * i + 4] = bytes((g, g, g, 255))
        elif color_type == 3:
            idx = recon[i] * 3
            r = plte[idx] if idx + 2 < len(plte) else 0
            g = plte[idx + 1] if idx + 2 < len(plte) else 0
            b = plte[idx + 2] if idx + 2 < len(plte) else 0
            out[4 * i : 4 * i + 4] = bytes((r, g, b, 255))
    return width, height, out


def render_bar_or_line_chart_png(
    path: Path,
    *,
    width: int = 800,
    height: int = 450,
    bg_rgba: tuple[int, int, int, int] = (248, 250, 252, 255),
    series: list[tuple[float, ...]],
    palette: list[tuple[int, int, int, int]],
    mode: str = "bars",
) -> None:
    buf = bytearray(width * height * 4)
    for i in range(0, len(buf), 4):
        buf[i : i + 4] = bytes(bg_rgba)

    def _rect(x0: int, y0: int, x1: int, y1: int, col: tuple[int, int, int, int]) -> None:
        xa, xb = max(0, min(x0, x1)), min(width, max(x0, x1))
        ya, yb = max(0, min(y0, y1)), min(height, max(y0, y1))
        c_b = bytes(col)
        for yy in range(ya, yb):
            off = yy * width * 4
            for xx in range(xa, xb):
                buf[off + 4 * xx : off + 4 * xx + 4] = c_b

    def _line(x0: int, y0: int, x1: int, y1: int, col: tuple[int, int, int, int], thick: int = 3) -> None:
        steps = max(1, abs(x1 - x0), abs(y1 - y0))
        for s in range(steps + 1):
            cx = int(round(x0 + (x1 - x0) * s / steps))
            cy = int(round(y0 + (y1 - y0) * s / steps))
            _rect(cx - thick // 2, cy - thick // 2, cx + thick // 2 + 1, cy + thick // 2 + 1, col)

    ml, mr, mt, mb = 72, 36, 40, 56
    pw, ph = width - ml - mr, height - mt - mb
    # Gridlines & axes
    for g in range(5):
        gy = mt + int(ph * g / 4)
        _rect(ml, gy, ml + pw, gy + 1, (203, 213, 225, 255))
    _rect(ml, mt, ml + 2, mt + ph, (51, 65, 85, 255))
    _rect(ml, mt + ph, ml + pw, mt + ph + 2, (51, 65, 85, 255))

    flat_vals = [v for s in series for v in s] or [1.0]
    vmin = min(0.0, min(flat_vals))
    vmax = max(flat_vals)
    span = max(1e-6, vmax - vmin)
    zero_y = mt + int(ph * (vmax - 0.0) / span)

    if mode == "bars" and series:
        n_pts = len(series[0])
        n_ser = len(series)
        slot_w = max(8, pw // max(1, n_pts))
        bar_w = max(4, int(slot_w * 0.68) // max(1, n_ser))
        for si, vals in enumerate(series):
            col = palette[si % len(palette)]
            for i, v in enumerate(vals):
                bx = ml + i * slot_w + int(slot_w * 0.16) + si * bar_w
                vy = mt + int(ph * (vmax - v) / span)
                _rect(bx, min(vy, zero_y), bx + max(3, bar_w - 2), max(vy, zero_y), col)
    else:
        for si, vals in enumerate(series):
            col = palette[si % len(palette)]
            n_pts = len(vals)
            pts = [
                (
                    ml + int(pw * i / max(1, n_pts - 1)),
                    mt + int(ph * (vmax - v) / span),
                )
                for i, v in enumerate(vals)
            ]
            for p0, p1 in zip(pts, pts[1:]):
                _line(p0[0], p0[1], p1[0], p1[1], col, thick=4)
            for px, py in pts:
                _rect(px - 4, py - 4, px + 5, py + 5, col)

    write_rgba_png(path, width, height, buf)


# ---------------------------------------------------------------------------
# PDF & ODT Builders (Headless LibreOffice + Pure-Stdlib PDF 1.4 Fallback)
# ---------------------------------------------------------------------------
def xml_esc(val: Any) -> str:
    return str(val).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _write_minimal_pdf14(path: Path, title: str, sections: list[tuple[str, list[str]]]) -> None:
    lines: list[str] = [title, "=" * min(72, len(title))]
    for shdr, paras in sections:
        lines.append("")
        lines.append(shdr)
        for p in paras:
            clean = re.sub(r"<[^>]+>", " ", p)
            lines.extend(clean[i : i + 92] for i in range(0, max(1, len(clean)), 92))
    text_ops = ["BT", "/F1 10 Tf", "42 752 Td", "13 TL"]
    for ln in lines[:52]:
        esc_ln = ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        text_ops.append(f"({esc_ln}) Tj T*")
    text_ops.append("ET")
    stream_bytes = ("\n".join(text_ops) + "\n").encode("latin-1", errors="replace")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream_bytes)} >> stream\n".encode("ascii") + stream_bytes + b"endstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for ob in objs:
        offsets.append(len(out))
        out.extend(ob)
    xref_off = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_off}\n%%EOF\n".encode("ascii")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(out))


def write_multipage_pdf(path: Path, title: str, sections: list[tuple[str, list[str]]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if shutil.which("libreoffice"):
        with tempfile.TemporaryDirectory() as tmp:
            u_dir = Path(tmp) / "lo_pdf"
            hp = Path(tmp) / "doc.html"
            parts = [
                "<!doctype html><html><head><meta charset='utf-8'/>"
                "<style>body{font-family:Liberation Sans,sans-serif;font-size:10.5pt;line-height:1.42} "
                "h1{font-size:15pt;border-bottom:2px solid #1e293b;padding-bottom:4px} "
                "h2{font-size:12pt;margin-top:14px;color:#0f172a} "
                "table{border-collapse:collapse;width:100%;margin:8px 0} "
                "td,th{border:1px solid #475569;padding:5px;font-size:9.5pt}</style></head><body>",
                f"<h1>{xml_esc(title)}</h1>",
            ]
            for shdr, paras in sections:
                parts.append(f"<h2>{xml_esc(shdr)}</h2>")
                for p in paras:
                    parts.append(p if p.lstrip().startswith(("<table", "<pre", "<ul", "<ol")) else f"<p>{xml_esc(p)}</p>")
            parts.append("</body></html>")
            hp.write_text("\n".join(parts) + "\n", encoding="utf-8")
            cp = subprocess.run(
                [
                    "libreoffice",
                    f"-env:UserInstallation=file://{u_dir}",
                    "--headless",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    str(tmp),
                    str(hp),
                ],
                capture_output=True,
                text=True,
                timeout=60,
            )
            gen = Path(tmp) / "doc.pdf"
            if cp.returncode == 0 and gen.is_file():
                path.write_bytes(gen.read_bytes())
                return
    _write_minimal_pdf14(path, title, sections)


# ---------------------------------------------------------------------------
# Authenticated HttpOnly Portal Helpers & Natural X11 Desktop Launchers
# ---------------------------------------------------------------------------
def extract_cookie_token(handler: BaseHTTPRequestHandler, cookie_name: str) -> str:
    raw = handler.headers.get("Cookie", "")
    if not raw:
        return ""
    jar = SimpleCookie()
    try:
        jar.load(raw)
    except Exception:
        return ""
    morsel = jar.get(cookie_name)
    return morsel.value if morsel is not None else ""


def http_json_request(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    cookie_header: str = "",
    timeout_s: float = 10.0,
) -> tuple[int, dict[str, Any]]:
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers: dict[str, str] = {}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if cookie_header:
        headers["Cookie"] = cookie_header
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            txt = resp.read().decode("utf-8", errors="replace")
            return int(resp.status), (json.loads(txt) if txt.strip() else {})
    except urllib.error.HTTPError as exc:
        txt = exc.read().decode("utf-8", errors="replace")
        try:
            data = json.loads(txt) if txt.strip() else {}
        except Exception:
            data = {"raw": txt}
        return int(exc.code), data


def is_desktop_runtime_available() -> bool:
    return Path("/run/user/1000/x99.auth").is_file() or bool(os.environ.get("DISPLAY"))


def launch_desktop_command_natural(cmd_str: str, log_name: str = "sn_app.log", settle_s: float = 1.2) -> None:
    """Launch real X11 software as desktop `UID 1000` with natural Openbox placement (no split-screen tiling)."""
    if not Path("/run/user/1000").exists():
        return
    inner = (
        "AT_ADDR=$(cat /run/user/1000/atspi_addr 2>/dev/null || true); "
        "export DISPLAY=:99 XAUTHORITY=/run/user/1000/x99.auth HOME=/home/user USER=user LOGNAME=user "
        "XDG_RUNTIME_DIR=/run/user/1000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus "
        "AT_SPI_BUS_ADDRESS=\"$AT_ADDR\" AT_SPI_BUS=\"$AT_ADDR\" "
        "GTK_MODULES=gail:atk-bridge GNOME_ACCESSIBILITY=1 ACCESSIBILITY_ENABLED=1 "
        "QT_ACCESSIBILITY=1 QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1 LIBGL_ALWAYS_SOFTWARE=1 "
        "SDL_AUDIODRIVER=dummy SAL_USE_VCLPLUGIN=gtk3; "
        f"nohup bash -lc {shlex.quote(cmd_str)} >/tmp/{shlex.quote(log_name)} 2>&1 </dev/null &"
    )
    subprocess.run(
        ["su", "-s", "/bin/bash", "user", "-c", inner],
        check=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=30,
    )
    if settle_s > 0:
        time.sleep(settle_s)


def launch_chromium_natural(urls: list[str], width: int = 1360, height: int = 880, profile_name: str = "sn_chr_profile") -> None:
    if not urls or not Path("/run/user/1000").exists():
        return
    u_args = " ".join(shlex.quote(u) for u in urls)
    cmd = (
        f"mkdir -p /home/user/.config/{shlex.quote(profile_name)} && "
        "chromium --no-sandbox --test-type --no-first-run --disable-gpu --disable-dev-shm-usage "
        f"--force-renderer-accessibility --user-data-dir=/home/user/.config/{shlex.quote(profile_name)} "
        f"--window-size={width},{height} {u_args}"
    )
    launch_desktop_command_natural(cmd, log_name=f"{profile_name}.log", settle_s=2.0)


def launch_libreoffice_uno_natural(doc_paths: list[Path], pipe_name: str = UNO_PIPE_NAME) -> None:
    if not doc_paths or not Path("/run/user/1000").exists():
        return
    q_docs = " ".join(shlex.quote(str(p)) for p in doc_paths if p.exists())
    if not q_docs:
        return
    accept = f"pipe,name={pipe_name};urp;"
    cmd = f"libreoffice --norestore --nologo --nofirststartwizard --accept={shlex.quote(accept)} {q_docs}"
    launch_desktop_command_natural(cmd, log_name="sn_soffice.log", settle_s=0.6)
    for _ in range(35):
        if list(Path("/tmp").glob(f"*{pipe_name}*")):
            break
        time.sleep(0.25)
    time.sleep(0.8)


def inspect_live_uno_documents_readonly(pipe_name: str = UNO_PIPE_NAME) -> dict[str, Any]:
    if not Path("/run/user/1000").exists():
        return {"status": "unavailable", "connected": False, "docs": {}}
    probe = (
        "import json, uno\n"
        "out = {'status': 'unavailable', 'connected': False, 'docs': {}}\n"
        "try:\n"
        "    local = uno.getComponentContext()\n"
        "    res = local.ServiceManager.createInstanceWithContext('com.sun.star.bridge.UnoUrlResolver', local)\n"
        f"    ctx = res.resolve('uno:pipe,name={pipe_name};urp;StarOffice.ComponentContext')\n"
        "    desk = ctx.ServiceManager.createInstanceWithContext('com.sun.star.frame.Desktop', ctx)\n"
        "    out['connected'] = True\n"
        "    any_dirty = False\n"
        "    en = desk.getComponents().createEnumeration()\n"
        "    while en.hasMoreElements():\n"
        "        d = en.nextElement()\n"
        "        url = d.getURL() if hasattr(d, 'getURL') else ''\n"
        "        dirty = bool(d.isModified()) if hasattr(d, 'isModified') else False\n"
        "        any_dirty = any_dirty or dirty\n"
        "        out['docs'][url] = {'is_modified': dirty}\n"
        "    out['status'] = 'observed_dirty' if any_dirty else 'observed_clean'\n"
        "except Exception as e:\n"
        "    out['error'] = str(e)\n"
        "print(json.dumps(out))\n"
    )
    try:
        inner = f"export HOME=/home/user USER=user LOGNAME=user; python3 -c {shlex.quote(probe)}"
        cp = subprocess.run(["su", "-s", "/bin/bash", "user", "-c", inner], capture_output=True, text=True, timeout=20)
        if cp.returncode == 0 and cp.stdout.strip():
            return json.loads(cp.stdout.strip().splitlines()[-1])
    except Exception as exc:
        return {"status": "unavailable", "connected": False, "docs": {}, "error": str(exc)}
    return {"status": "unavailable", "connected": False, "docs": {}}
