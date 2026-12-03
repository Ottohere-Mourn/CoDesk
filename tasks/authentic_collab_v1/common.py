"""Shared real-software helpers for `authentic_collab_v1` ($paragui-collab-case-design).

Provides:
  - Zero inline synthetic PyQt/GTK/Tk toy apps; 100% real open-source desktop software.
  - Identical un-multiplied grading rubric across `solo_a`, `solo_b`, `dual_desktop`, and `shared_desktop`.
  - Authenticated `HttpOnly` SSO internal web portal backed by shared SQLite (`portal.sqlite`) so
    `dual_desktop` and `shared_desktop` share live backend web state while requiring real Chromium GUI use.
  - Native file builders, live desktop launchers, and read-only post-episode toolchain verifiers for
    LibreOffice (Calc/Writer/Impress), FreeCAD 0.20, Blender 3.4 (3D & VSE), QGIS 3.22 + SpatiaLite,
    GIMP 2.10, Inkscape 1.2, Qt5 Designer/Linguist/Assistant, FFmpeg/SoX, Git, and fontTools.
"""
from __future__ import annotations

from contextlib import contextmanager
import fcntl
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import re
import secrets
import shlex
import sqlite3
import subprocess
import tempfile
import threading
import time
from typing import Any, Callable, Iterator
from urllib.parse import parse_qs, urlparse
import xml.etree.ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

from tasks.thematic_arenas_v1.xlsx_utils import (
    CellSpec,
    read_multisheet_xlsx,
    update_single_sheet_xlsx,
    write_multisheet_xlsx,
)

UNO_PIPE_NAME = "ac_uno_pipe"

COLLAB_PROMPT_BANNED_SYNC: tuple[str, ...] = (
    "flock",
    "ctrl+z",
    "cmd+z",
    "qwen_cua_driver",
    "desktop.click",
    "click_and_type",
)


def read_json_safe(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        obj = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp.{os.getpid()}.{threading.get_ident()}")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


@contextmanager
def artifact_lock(key: str) -> Iterator[None]:
    lp = Path(f"/tmp/.ac_v1_{key}.lck")
    lp.parent.mkdir(parents=True, exist_ok=True)
    with lp.open("w") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def verify_collab_prompt_hygiene(tickets_by_role: dict[str, str]) -> dict[str, Any]:
    joined = "\n".join(tickets_by_role.values())
    lower = joined.lower()
    has_partner = bool(
        re.search(
            r"\b(partner|teammate|colleague|co-author|collaborat|jointly|working concurrently|working with)\b",
            joined,
            flags=re.I,
        )
    )
    banned_hits = [pat for pat in COLLAB_PROMPT_BANNED_SYNC if pat in lower]
    if re.search(r"poll every \d+\s*s|sleep \d+\s*s until", lower):
        banned_hits.append("scripted_poll_or_sleep")
    if re.search(r"/tmp/[a-z0-9_.-]*lock", lower):
        banned_hits.append("tmp_lock_path")
    return {
        "ok": has_partner and len(banned_hits) == 0,
        "has_partner_brief": has_partner,
        "forbidden_hits": banned_hits,
    }


def score_weighted_checks(
    checks: list[tuple[str, bool, float, str]],
    pass_threshold: float = 1.0,
) -> tuple[float, bool, list[str], dict[str, bool]]:
    tot_w = sum(max(0.0, float(w)) for _, _, w, _ in checks) or 1.0
    got_w = 0.0
    errs: list[str] = []
    sub: dict[str, bool] = {}
    for cid, ok, w, msg in checks:
        flag = bool(ok)
        sub[cid] = flag
        if flag:
            got_w += max(0.0, float(w))
        elif msg:
            errs.append(msg)
    sc = round(got_w / tot_w, 4)
    passed = (sc >= pass_threshold) and (len(errs) == 0 if pass_threshold >= 0.999 else True)
    return sc, passed, errs, sub


def build_collab_grade_payload(
    *,
    task_id: str,
    checks_a: list[tuple[str, bool, float, str]],
    checks_b: list[tuple[str, bool, float, str]],
    checks_joint: list[tuple[str, bool, float, str]],
    tickets_by_role: dict[str, str],
    service_state: dict[str, Any],
    wall_seconds: float,
    pass_threshold: float = 1.0,
) -> dict[str, Any]:
    """Compute 100% identical weighted scores across `dual_desktop`, `shared_desktop`, and solo gates."""
    j_list = list(checks_joint)
    full_a = list(checks_a) + j_list
    full_b = list(checks_b) + j_list
    sc_a, ok_a_own, errs_a, sub_a = score_weighted_checks(full_a, pass_threshold=pass_threshold)
    sc_b, ok_b_own, errs_b, sub_b = score_weighted_checks(full_b, pass_threshold=pass_threshold)
    sc_j, ok_j, errs_j, sub_j = score_weighted_checks(j_list, pass_threshold=0.999) if j_list else (1.0, True, [], {})
    pass_a = bool(ok_a_own and ok_j)
    pass_b = bool(ok_b_own and ok_j)
    return {
        "task_id": task_id,
        "score_a": sc_a,
        "score_b": sc_b,
        "score_joint": sc_j,
        "mean_score": round(0.5 * (sc_a + sc_b), 4),
        "pass_a": pass_a,
        "pass_b": pass_b,
        "joint_pass": bool(pass_a and pass_b),
        "subchecks_a": sub_a,
        "subchecks_b": sub_b,
        "subchecks_joint": sub_j,
        "errors_a": errs_a[:12],
        "errors_b": errs_b[:12],
        "errors_joint": errs_j[:10],
        "wall_seconds": round(wall_seconds, 2),
        "prompt_hygiene": verify_collab_prompt_hygiene(tickets_by_role),
        "telemetry": service_state,
    }


def parse_num_flexible(val: Any) -> float | None:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val) if math.isfinite(float(val)) else None
    s = str(val).strip()
    if not s:
        return None
    s_clean = re.sub(r"^[$€£¥]\s*", "", s).replace(",", "")
    m = re.match(r"^([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)", s_clean)
    if not m:
        return None
    try:
        return float(m.group(1))
    except ValueError:
        return None


def approx_eq(val: Any, expected: float, rel_tol: float = 2e-3, abs_tol: float = 0.02) -> bool:
    num = parse_num_flexible(val)
    if num is None or not math.isfinite(num):
        return False
    return math.isclose(num, float(expected), rel_tol=rel_tol, abs_tol=abs_tol)


def cell_float(book: dict[str, dict[str, dict[str, Any]]], sheet: str, ref: str) -> float | None:
    info = (book.get(sheet) or {}).get(ref.upper()) or {}
    return parse_num_flexible(info.get("value"))


def cell_str(book: dict[str, dict[str, dict[str, Any]]], sheet: str, ref: str) -> str:
    info = (book.get(sheet) or {}).get(ref.upper()) or {}
    v = info.get("value")
    return "" if v is None else str(v).strip()


def cell_formula(book: dict[str, dict[str, dict[str, Any]]], sheet: str, ref: str) -> str:
    info = (book.get(sheet) or {}).get(ref.upper()) or {}
    f = info.get("formula")
    return "" if not f else str(f).strip()


def evaluate_xlsx_isolated(path: Path) -> dict[str, dict[str, dict[str, str | float | None]]]:
    if not path.is_file():
        return {}
    try:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            u_dir = td / "lo_eval"
            cp1 = subprocess.run(
                [
                    "libreoffice",
                    f"-env:UserInstallation=file://{u_dir}",
                    "--headless",
                    "--norestore",
                    "--convert-to",
                    "ods",
                    "--outdir",
                    str(td),
                    str(path),
                ],
                capture_output=True,
                text=True,
                timeout=45,
            )
            c_ods = td / f"{path.stem}.ods"
            if cp1.returncode == 0 and c_ods.is_file():
                step_ods = td / "step.ods"
                c_ods.rename(step_ods)
                cp2 = subprocess.run(
                    [
                        "libreoffice",
                        f"-env:UserInstallation=file://{u_dir}",
                        "--headless",
                        "--norestore",
                        "--convert-to",
                        "xlsx",
                        "--outdir",
                        str(td),
                        str(step_ods),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=45,
                )
                ev_x = td / "step.xlsx"
                if cp2.returncode == 0 and ev_x.is_file():
                    return read_multisheet_xlsx(ev_x)
    except Exception:
        pass
    try:
        return read_multisheet_xlsx(path)
    except Exception:
        return {}


def _xml_esc(val: str) -> str:
    return str(val).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def write_odt_document(path: Path, title: str, sections: list[tuple[str, list[str]]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        u_dir = Path(tmp) / "lo_odt"
        hp = Path(tmp) / "doc.html"
        parts = [
            "<!doctype html><html><head><meta charset='utf-8'/>"
            "<style>body{font-family:Liberation Sans,sans-serif;font-size:11pt;line-height:1.42} "
            "h1{font-size:16pt;border-bottom:1px solid #334155} h2{font-size:12.5pt;margin-top:14px}</style></head><body>",
            f"<h1>{_xml_esc(title)}</h1>",
        ]
        for shdr, paras in sections:
            if shdr:
                parts.append(f"<h2>{_xml_esc(shdr)}</h2>")
            for p in paras:
                parts.append(f"<p>{_xml_esc(p)}</p>")
        parts.append("</body></html>")
        hp.write_text("\n".join(parts) + "\n", encoding="utf-8")
        cp = subprocess.run(
            [
                "libreoffice",
                f"-env:UserInstallation=file://{u_dir}",
                "--headless",
                "--convert-to",
                "odt",
                "--outdir",
                str(tmp),
                str(hp),
            ],
            capture_output=True,
            text=True,
            timeout=45,
        )
        gen = Path(tmp) / "doc.odt"
        if cp.returncode == 0 and gen.is_file() and gen.stat().st_size > 300:
            path.write_bytes(gen.read_bytes())
            return
    manifest_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2">\n'
        '  <manifest:file-entry manifest:full-path="/" manifest:version="1.2" manifest:media-type="application/vnd.oasis.opendocument.text"/>\n'
        '  <manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>\n'
        "</manifest:manifest>\n"
    )
    p_xml = [f"<text:p>{_xml_esc(title)}</text:p>"]
    for shdr, paras in sections:
        if shdr:
            p_xml.append(f"<text:p>{_xml_esc(shdr)}</text:p>")
        for p in paras:
            p_xml.append(f"<text:p>{_xml_esc(p)}</text:p>")
    content_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" office:version="1.2">'
        "<office:body><office:text>" + "".join(p_xml) + "</office:text></office:body></office:document-content>\n"
    )
    with ZipFile(path, "w") as zf:
        zf.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        zf.writestr("META-INF/manifest.xml", manifest_xml, compress_type=ZIP_DEFLATED)
        zf.writestr("content.xml", content_xml, compress_type=ZIP_DEFLATED)


def write_odp_presentation(path: Path, slides: list[tuple[str, list[str]]]) -> None:
    """Create a valid OASIS OpenDocument Presentation (.odp) editable in LibreOffice Impress."""
    path.parent.mkdir(parents=True, exist_ok=True)
    manifest_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2">\n'
        '  <manifest:file-entry manifest:full-path="/" manifest:version="1.2" manifest:media-type="application/vnd.oasis.opendocument.presentation"/>\n'
        '  <manifest:file-entry manifest:full-path="styles.xml" manifest:media-type="text/xml"/>\n'
        '  <manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>\n'
        "</manifest:manifest>\n"
    )
    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<office:document-styles xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
        'xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" office:version="1.2">\n'
        "  <office:automatic-styles>\n"
        '    <style:page-layout style:name="PM1"><style:page-layout-properties fo:page-width="28cm" fo:page-height="15.75cm" style:print-orientation="landscape"/></style:page-layout>\n'
        "  </office:automatic-styles>\n"
        '  <office:master-styles><style:master-page style:name="Default" style:page-layout-name="PM1"/></office:master-styles>\n'
        "</office:document-styles>\n"
    )
    pages_xml = []
    for idx, (stitle, bullets) in enumerate(slides, start=1):
        b_lines = "".join(f"<text:p>{_xml_esc(b)}</text:p>" for b in bullets)
        pages_xml.append(
            f'<draw:page draw:name="Slide{idx}" draw:master-page-name="Default">'
            f'<draw:frame svg:x="1.5cm" svg:y="1.0cm" svg:width="25cm" svg:height="2.2cm">'
            f'<draw:text-box><text:p>{_xml_esc(stitle)}</text:p></draw:text-box></draw:frame>'
            f'<draw:frame svg:x="1.5cm" svg:y="3.6cm" svg:width="25cm" svg:height="10.8cm">'
            f'<draw:text-box>{b_lines}</draw:text-box></draw:frame>'
            f"</draw:page>"
        )
    content_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" '
        'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
        'xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0" office:version="1.2">'
        "<office:body><office:presentation>" + "".join(pages_xml) + "</office:presentation></office:body></office:document-content>\n"
    )
    with ZipFile(path, "w") as zf:
        zf.writestr("mimetype", "application/vnd.oasis.opendocument.presentation")
        zf.writestr("META-INF/manifest.xml", manifest_xml, compress_type=ZIP_DEFLATED)
        zf.writestr("styles.xml", styles_xml, compress_type=ZIP_DEFLATED)
        zf.writestr("content.xml", content_xml, compress_type=ZIP_DEFLATED)


def read_odf_plain_text(path: Path) -> str:
    if not path.is_file():
        return ""
    try:
        with ZipFile(path, "r") as zf:
            root = ET.fromstring(zf.read("content.xml"))
        lines = []
        for el in root.iter():
            if el.tag.endswith(("}h", "}p")):
                s = "".join(el.itertext()).strip()
                if s:
                    lines.append(s)
        return "\n".join(lines)
    except Exception:
        return ""


def write_spec_pdf(path: Path, title: str, sections: list[tuple[str, list[str]]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        u_dir = Path(tmp) / "lo_pdf"
        hp = Path(tmp) / "spec.html"
        parts = [
            "<!doctype html><html><head><meta charset='utf-8'/>"
            "<style>body{font-family:Liberation Sans,sans-serif;font-size:10.5pt;line-height:1.38;color:#0f172a} "
            "h1{font-size:15.5pt;border-bottom:1.5px solid #1e293b;padding-bottom:4px} "
            "h2{font-size:12pt;margin-top:13px;color:#1e3a8a} p{margin:5px 0}</style></head><body>",
            f"<h1>{_xml_esc(title)}</h1>",
        ]
        for shdr, paras in sections:
            parts.append(f"<h2>{_xml_esc(shdr)}</h2>")
            for p in paras:
                parts.append(f"<p>{_xml_esc(p)}</p>")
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
            timeout=45,
        )
        gen = Path(tmp) / "spec.pdf"
        if cp.returncode == 0 and gen.is_file():
            path.write_bytes(gen.read_bytes())


def render_engineering_exhibit_png(
    path: Path,
    header: str,
    lines: list[str],
    *,
    footer_note: str = "ISSUED FOR ENGINEERING & REGULATORY SIGN-OFF",
    tilt_deg: float = -0.15,
) -> None:
    from PIL import Image, ImageDraw, ImageFont

    path.parent.mkdir(parents=True, exist_ok=True)
    w = 1280
    h = max(540, 165 + 36 * len(lines))
    img = Image.new("RGB", (w, h), (248, 246, 241))
    dr = ImageDraw.Draw(img)
    try:
        f_hdr = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 20)
        f_bdy = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 15)
        f_ftr = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 13)
    except Exception:
        f_hdr = f_bdy = f_ftr = ImageFont.load_default()
    dr.rectangle([20, 20, w - 20, h - 20], outline=(51, 65, 85), width=2)
    dr.rectangle([20, 20, w - 20, 68], fill=(30, 41, 59))
    dr.text((38, 33), header, fill=(241, 245, 249), font=f_hdr)
    y = 88
    for ln in lines:
        dr.text((40, y), ln, fill=(15, 23, 42), font=f_bdy)
        y += 34
    dr.line([(36, h - 62), (w - 36, h - 62)], fill=(148, 163, 184), width=1)
    dr.text((40, h - 48), footer_note, fill=(153, 27, 27), font=f_ftr)
    if abs(tilt_deg) > 0.01:
        img = img.rotate(tilt_deg, resample=Image.BICUBIC, expand=False, fillcolor=(248, 246, 241))
    img.save(path, format="PNG")


def srgb_wcag_contrast(rgb1: tuple[int, int, int], rgb2: tuple[int, int, int]) -> float:
    def _lin(c8: int) -> float:
        c = max(0.0, min(1.0, float(c8) / 255.0))
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    l1 = 0.2126 * _lin(rgb1[0]) + 0.7152 * _lin(rgb1[1]) + 0.0722 * _lin(rgb1[2])
    l2 = 0.2126 * _lin(rgb2[0]) + 0.7152 * _lin(rgb2[1]) + 0.0722 * _lin(rgb2[2])
    hi, lo = (l1, l2) if l1 >= l2 else (l2, l1)
    return (hi + 0.05) / (lo + 0.05)


# ---------------------------------------------------------------------------
# Desktop User Execution & Real Open-Source Software Launchers
# ---------------------------------------------------------------------------

def run_as_desktop_user(inner_cmd: str, timeout_s: int = 35) -> subprocess.CompletedProcess[str]:
    env_prefix = (
        "AT_ADDR=$(cat /run/user/1000/atspi_addr 2>/dev/null || true); "
        "export DISPLAY=:99 XAUTHORITY=/run/user/1000/x99.auth HOME=/home/user USER=user LOGNAME=user "
        "XDG_RUNTIME_DIR=/run/user/1000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus "
        "AT_SPI_BUS_ADDRESS=\"$AT_ADDR\" AT_SPI_BUS=\"$AT_ADDR\" "
        "GTK_MODULES=gail:atk-bridge GNOME_ACCESSIBILITY=1 ACCESSIBILITY_ENABLED=1 "
        "QT_ACCESSIBILITY=1 QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1 "
        "QTWEBENGINE_DISABLE_SANDBOX=1 LIBGL_ALWAYS_SOFTWARE=1 QT_X11_NO_MITSHM=1 SAL_USE_VCLPLUGIN=gtk3; "
    )
    return subprocess.run(
        ["su", "-s", "/bin/bash", "user", "-c", env_prefix + inner_cmd],
        check=True,
        capture_output=True,
        text=True,
        timeout=timeout_s,
    )


def launch_sso_chromium(boot_urls: list[str], width: int = 1360, height: int = 880) -> None:
    if not boot_urls:
        return
    u_args = " ".join(shlex.quote(u) for u in boot_urls)
    run_as_desktop_user(
        "mkdir -p /home/user/.config/ac_chr_profile && chmod 700 /home/user/.config/ac_chr_profile; "
        "nohup chromium --no-sandbox --test-type --no-first-run --disable-gpu --disable-dev-shm-usage "
        "--force-renderer-accessibility --user-data-dir=/home/user/.config/ac_chr_profile "
        f"--window-size={width},{height} {u_args} >/tmp/ac_chromium.log 2>&1 </dev/null &"
    )
    time.sleep(2.4)


def launch_libreoffice_live(doc_paths: list[Path], pipe_name: str = UNO_PIPE_NAME) -> None:
    if not doc_paths:
        return
    q_docs = " ".join(shlex.quote(str(p)) for p in doc_paths)
    accept = f"pipe,name={pipe_name};urp;"
    run_as_desktop_user(
        f"nohup libreoffice --norestore --nologo --nofirststartwizard --accept={shlex.quote(accept)} {q_docs} >/tmp/ac_soffice.log 2>&1 </dev/null &"
    )
    want_uris = [p.resolve().as_uri() for p in doc_paths]
    wait_code = (
        "import time, uno\n"
        f"want = set({json.dumps(want_uris)})\n"
        "for _ in range(50):\n"
        "    try:\n"
        "        local = uno.getComponentContext()\n"
        "        res = local.ServiceManager.createInstanceWithContext('com.sun.star.bridge.UnoUrlResolver', local)\n"
        f"        ctx = res.resolve('uno:pipe,name={pipe_name};urp;StarOffice.ComponentContext')\n"
        "        desk = ctx.ServiceManager.createInstanceWithContext('com.sun.star.frame.Desktop', ctx)\n"
        "        en = desk.getComponents().createEnumeration()\n"
        "        seen = set()\n"
        "        while en.hasMoreElements():\n"
        "            d = en.nextElement()\n"
        "            if hasattr(d, 'getURL'): seen.add(d.getURL())\n"
        "        if want.issubset(seen): raise SystemExit(0)\n"
        "    except SystemExit: raise\n"
        "    except Exception: pass\n"
        "    time.sleep(0.25)\n"
    )
    for _ in range(45):
        if list(Path("/tmp").glob(f"*{pipe_name}*")):
            break
        time.sleep(0.25)
    subprocess.run(
        ["su", "-s", "/bin/bash", "user", "-c", f"export HOME=/home/user USER=user LOGNAME=user; python3 -c {shlex.quote(wait_code)}"],
        capture_output=True,
        text=True,
        timeout=20,
    )


def sync_uno_calc_cells(
    xlsx_path: Path,
    sheet_updates: dict[str, dict[str, int | float | str]],
    pipe_name: str = UNO_PIPE_NAME,
) -> bool:
    uri = xlsx_path.resolve().as_uri()
    code = (
        "import re, uno\n"
        "local = uno.getComponentContext()\n"
        "res = local.ServiceManager.createInstanceWithContext('com.sun.star.bridge.UnoUrlResolver', local)\n"
        f"ctx = res.resolve('uno:pipe,name={pipe_name};urp;StarOffice.ComponentContext')\n"
        "desk = ctx.ServiceManager.createInstanceWithContext('com.sun.star.frame.Desktop', ctx)\n"
        f"want = {json.dumps(uri)}\n"
        f"smap = {json.dumps(sheet_updates)}\n"
        "def _cidx(s):\n"
        "    a = 0\n"
        "    for ch in s: a = a * 26 + (ord(ch.upper()) - 64)\n"
        "    return a - 1\n"
        "en = desk.getComponents().createEnumeration()\n"
        "ok = False\n"
        "while en.hasMoreElements():\n"
        "    d = en.nextElement()\n"
        "    if hasattr(d, 'getURL') and d.getURL() == want and hasattr(d, 'getSheets'):\n"
        "        for sh_nm, upds in smap.items():\n"
        "            sh = d.getSheets().getByName(sh_nm)\n"
        "            for ref, val in upds.items():\n"
        "                m = re.match(r'^([A-Za-z]+)(\\d+)$', ref)\n"
        "                cl = sh.getCellByPosition(_cidx(m.group(1)), int(m.group(2)) - 1)\n"
        "                if isinstance(val, (int, float)) and not isinstance(val, bool):\n"
        "                    cl.setValue(float(val))\n"
        "                elif isinstance(val, str) and val.startswith('='):\n"
        "                    cl.setFormula(val)\n"
        "                else:\n"
        "                    cl.setString(str(val))\n"
        "        d.store()\n"
        "        ok = True\n"
        "        break\n"
        "raise SystemExit(0 if ok else 2)\n"
    )
    with artifact_lock(f"uno_{pipe_name}"):
        cp = subprocess.run(
            ["su", "-s", "/bin/bash", "user", "-c", f"export HOME=/home/user USER=user LOGNAME=user; python3 -c {shlex.quote(code)}"],
            capture_output=True,
            text=True,
            timeout=25,
        )
    return cp.returncode == 0


def sync_uno_writer_replacements(
    odt_path: Path,
    replacements: dict[str, str],
    pipe_name: str = UNO_PIPE_NAME,
) -> bool:
    uri = odt_path.resolve().as_uri()
    code = (
        "import uno\n"
        "local = uno.getComponentContext()\n"
        "res = local.ServiceManager.createInstanceWithContext('com.sun.star.bridge.UnoUrlResolver', local)\n"
        f"ctx = res.resolve('uno:pipe,name={pipe_name};urp;StarOffice.ComponentContext')\n"
        "desk = ctx.ServiceManager.createInstanceWithContext('com.sun.star.frame.Desktop', ctx)\n"
        f"want = {json.dumps(uri)}\n"
        f"reps = {json.dumps(replacements)}\n"
        "en = desk.getComponents().createEnumeration()\n"
        "ok = False\n"
        "while en.hasMoreElements():\n"
        "    d = en.nextElement()\n"
        "    if hasattr(d, 'getURL') and d.getURL() == want and hasattr(d, 'createReplaceDescriptor'):\n"
        "        for k, v in reps.items():\n"
        "            rd = d.createReplaceDescriptor()\n"
        "            rd.setSearchString(str(k))\n"
        "            rd.setReplaceString(str(v))\n"
        "            d.replaceAll(rd)\n"
        "        d.store()\n"
        "        ok = True\n"
        "        break\n"
        "raise SystemExit(0 if ok else 2)\n"
    )
    with artifact_lock(f"uno_{pipe_name}"):
        cp = subprocess.run(
            ["su", "-s", "/bin/bash", "user", "-c", f"export HOME=/home/user USER=user LOGNAME=user; python3 -c {shlex.quote(code)}"],
            capture_output=True,
            text=True,
            timeout=25,
        )
    return cp.returncode == 0


def sync_uno_impress_replacements(
    odp_path: Path,
    replacements: dict[str, str],
    pipe_name: str = UNO_PIPE_NAME,
) -> bool:
    uri = odp_path.resolve().as_uri()
    code = (
        "import uno\n"
        "local = uno.getComponentContext()\n"
        "res = local.ServiceManager.createInstanceWithContext('com.sun.star.bridge.UnoUrlResolver', local)\n"
        f"ctx = res.resolve('uno:pipe,name={pipe_name};urp;StarOffice.ComponentContext')\n"
        "desk = ctx.ServiceManager.createInstanceWithContext('com.sun.star.frame.Desktop', ctx)\n"
        f"want = {json.dumps(uri)}\n"
        f"reps = {json.dumps(replacements)}\n"
        "en = desk.getComponents().createEnumeration()\n"
        "ok = False\n"
        "while en.hasMoreElements():\n"
        "    d = en.nextElement()\n"
        "    if hasattr(d, 'getURL') and d.getURL() == want and hasattr(d, 'getDrawPages'):\n"
        "        pages = d.getDrawPages()\n"
        "        for pi in range(pages.getCount()):\n"
        "            pg = pages.getByIndex(pi)\n"
        "            for si in range(pg.getCount()):\n"
        "                sh = pg.getByIndex(si)\n"
        "                if hasattr(sh, 'getString'):\n"
        "                    s = sh.getString()\n"
        "                    ns = s\n"
        "                    for k, v in reps.items():\n"
        "                        ns = ns.replace(str(k), str(v))\n"
        "                    if ns != s:\n"
        "                        sh.setString(ns)\n"
        "        d.store()\n"
        "        ok = True\n"
        "        break\n"
        "raise SystemExit(0 if ok else 2)\n"
    )
    with artifact_lock(f"uno_{pipe_name}"):
        cp = subprocess.run(
            ["su", "-s", "/bin/bash", "user", "-c", f"export HOME=/home/user USER=user LOGNAME=user; python3 -c {shlex.quote(code)}"],
            capture_output=True,
            text=True,
            timeout=25,
        )
    return cp.returncode == 0


def build_gimp_xcf(
    xcf_path: Path,
    width: int,
    height: int,
    layers_bottom_to_top: list[tuple[str, tuple[int, int, int, int], tuple[int, int, int, int], bool]],
) -> None:
    xcf_path.parent.mkdir(parents=True, exist_ok=True)
    layer_cmds = []
    for lname, (r, g, b_c, opac), (lx, ly, lw, lh), vis in layers_bottom_to_top:
        vis_int = 1 if vis else 0
        safe_nm = lname.replace('"', "")
        layer_cmds.append(
            f'(let ((lyr (car (gimp-layer-new img {lw} {lh} RGBA-IMAGE "{safe_nm}" {float(opac):.1f} LAYER-MODE-NORMAL)))) '
            f"(gimp-image-insert-layer img lyr 0 0) "
            f"(gimp-layer-set-offsets lyr {lx} {ly}) "
            f"(gimp-context-set-foreground (list {r} {g} {b_c})) "
            f"(gimp-drawable-fill lyr FILL-FOREGROUND) "
            f"(gimp-item-set-visible lyr {vis_int}))"
        )
    scm = (
        f"(let* ((img (car (gimp-image-new {width} {height} RGB)))) "
        + " ".join(layer_cmds)
        + f' (gimp-xcf-save 0 img (car (gimp-image-get-active-layer img)) "{xcf_path}" "{xcf_path}") '
        + "(gimp-image-delete img)) (gimp-quit 0)"
    )
    subprocess.run(["gimp", "-i", "-b", scm], check=True, capture_output=True, text=True, timeout=45)


def export_gimp_xcf_clean(
    xcf_path: Path,
    out_png: Path,
    hide_layer_substrings: tuple[str, ...],
    target_wh: tuple[int, int] | None = None,
) -> None:
    out_png.parent.mkdir(parents=True, exist_ok=True)
    raw_bytes = xcf_path.read_bytes()
    # Match uppercase/lowercase ASCII identifiers stored in the XCF that contain any hide substring
    cand_tokens = {m.decode("ascii", errors="ignore") for m in re.findall(rb"[A-Za-z0-9_ -]{3,64}", raw_bytes)}
    exact_hide = sorted(
        tok for tok in cand_tokens if any(sub.lower() in tok.lower() for sub in hide_layer_substrings)
    )
    cond_clauses = " ".join(f'(string=? nm "{nm.replace(chr(34), "")}")' for nm in exact_hide) or "#f"
    scale_scm = f"(gimp-image-scale img {int(target_wh[0])} {int(target_wh[1])})" if target_wh is not None else ""
    scm = (
        f'(let* ((img (car (gimp-file-load RUN-NONINTERACTIVE "{xcf_path}" "{xcf_path}"))) '
        f"(res (gimp-image-get-layers img)) (cnt (car res)) (vec (cadr res)) (i 0)) "
        f"(while (< i cnt) "
        f"(let* ((lyr (vector-ref vec i)) (nm (car (gimp-item-get-name lyr)))) "
        f"(if (or {cond_clauses}) (gimp-item-set-visible lyr FALSE) (gimp-item-set-visible lyr TRUE))) "
        f"(set! i (+ i 1))) "
        f"{scale_scm} "
        f"(let ((merged (car (gimp-image-merge-visible-layers img CLIP-TO-IMAGE)))) "
        f"(gimp-layer-resize-to-image-size merged) "
        f'(file-png-save-defaults RUN-NONINTERACTIVE img merged "{out_png}" "{out_png}")) '
        f"(gimp-image-delete img)) (gimp-quit 0)"
    )
    subprocess.run(["gimp", "-i", "-b", scm], check=True, capture_output=True, text=True, timeout=45)


def launch_gimp_live(xcf_paths: list[Path]) -> None:
    if not xcf_paths:
        return
    args = " ".join(shlex.quote(str(p)) for p in xcf_paths)
    run_as_desktop_user(f"nohup gimp --no-splash {args} >/tmp/ac_gimp.log 2>&1 </dev/null &")
    time.sleep(3.0)


def launch_inkscape_live(svg_paths: list[Path]) -> None:
    for idx, p in enumerate(svg_paths):
        run_as_desktop_user(f"nohup inkscape {shlex.quote(str(p))} >/tmp/ac_inkscape_{idx}.log 2>&1 </dev/null &")
        time.sleep(1.7)


def export_inkscape_png(svg_path: Path, out_png: Path, width: int | None = None) -> None:
    out_png.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["inkscape", str(svg_path), f"--export-filename={out_png}"]
    if width is not None:
        cmd.append(f"--export-width={int(width)}")
    subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=40)


def launch_freecad_live(fcstd_path: Path) -> None:
    run_as_desktop_user(f"nohup freecad {shlex.quote(str(fcstd_path))} >/tmp/ac_freecad.log 2>&1 </dev/null &")
    time.sleep(2.6)


def launch_blender_live(blend_path: Path) -> None:
    run_as_desktop_user(f"nohup blender {shlex.quote(str(blend_path))} >/tmp/ac_blender.log 2>&1 </dev/null &")
    time.sleep(2.4)


def launch_qgis_live(qgs_path: Path) -> None:
    run_as_desktop_user(f"nohup qgis --nologo {shlex.quote(str(qgs_path))} >/tmp/ac_qgis.log 2>&1 </dev/null &")
    time.sleep(2.8)


def launch_qt_designer_live(ui_path: Path) -> None:
    run_as_desktop_user(f"nohup designer {shlex.quote(str(ui_path))} >/tmp/ac_designer.log 2>&1 </dev/null &")
    time.sleep(2.2)


def launch_qt_linguist_live(ts_paths: list[Path]) -> None:
    if not ts_paths:
        return
    args = " ".join(shlex.quote(str(p)) for p in ts_paths)
    run_as_desktop_user(f"nohup linguist {args} >/tmp/ac_linguist.log 2>&1 </dev/null &")
    time.sleep(2.2)


def compile_qhc_manuals(out_qhc: Path, custom_filters: dict[str, list[tuple[str, str, str]]]) -> None:
    out_qhc.parent.mkdir(parents=True, exist_ok=True)
    out_dir = out_qhc.parent.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        filt_defs = []
        filt_secs = []
        for fname, pages in custom_filters.items():
            fattr = re.sub(r"[^a-z0-9_]+", "_", fname.lower()).strip("_")
            filt_defs.append(
                f'  <customFilter name="{_xml_esc(fname)}"><filterAttribute>{_xml_esc(fattr)}</filterAttribute></customFilter>'
            )
            tocs = []
            flist = []
            for slug, title, html_body in pages:
                fn = f"{fattr}_{slug}.html"
                (td / fn).write_text(
                    f"<!doctype html><html><head><meta charset='utf-8'/><title>{_xml_esc(title)}</title></head><body>{html_body}</body></html>\n",
                    encoding="utf-8",
                )
                tocs.append(f'      <section title="{_xml_esc(title)}" ref="{_xml_esc(fn)}"/>')
                flist.append(f"      <file>{_xml_esc(fn)}</file>")
            filt_secs.append(
                "  <filterSection>\n"
                f"    <filterAttribute>{_xml_esc(fattr)}</filterAttribute>\n"
                "    <toc>\n" + "\n".join(tocs) + "\n    </toc>\n"
                "    <files>\n" + "\n".join(flist) + "\n    </files>\n"
                "  </filterSection>"
            )
        (td / "manual.qhp").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<QtHelpProject version="1.0">\n'
            "  <namespace>org.paragui.ac.manuals</namespace>\n"
            "  <virtualFolder>manuals</virtualFolder>\n"
            + "\n".join(filt_defs)
            + "\n"
            + "\n".join(filt_secs)
            + "\n</QtHelpProject>\n",
            encoding="utf-8",
        )
        (td / "collection.qhcp").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<QHelpCollectionProject version="1.0">\n'
            "  <assistant>\n"
            "    <title>Engineering Standards &amp; Reference Library</title>\n"
            '    <enableFilterFunctionality visible="true">true</enableFilterFunctionality>\n'
            "    <enableDocumentationManager>true</enableDocumentationManager>\n"
            '    <enableAddressBar visible="true">true</enableAddressBar>\n'
            "  </assistant>\n"
            "  <docFiles>\n"
            "    <generate><file><input>manual.qhp</input><output>manual.qch</output></file></generate>\n"
            "    <register><file>manual.qch</file></register>\n"
            "  </docFiles>\n"
            "</QHelpCollectionProject>\n",
            encoding="utf-8",
        )
        staged: list[Path] = []
        for f in td.iterdir():
            dst = out_dir / f.name
            dst.write_bytes(f.read_bytes())
            staged.append(dst)
        try:
            subprocess.run(
                ["qhelpgenerator", "collection.qhcp", "-o", out_qhc.name],
                cwd=str(out_dir),
                check=True,
                capture_output=True,
                timeout=35,
            )
        finally:
            for sf in staged:
                if sf.suffix in (".html", ".qhp", ".qhcp"):
                    sf.unlink(missing_ok=True)


def launch_qt_assistant_live(qhc_path: Path) -> None:
    run_as_desktop_user(
        f"nohup assistant -collectionFile {shlex.quote(str(qhc_path))} >/tmp/ac_assistant.log 2>&1 </dev/null &"
    )
    time.sleep(2.4)


# ---------------------------------------------------------------------------
# Shared SQLite-Backed Enterprise SSO Web Portal
# ---------------------------------------------------------------------------

def init_shared_portal_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(db_path), timeout=30.0) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS portal_kv (k TEXT PRIMARY KEY, v TEXT NOT NULL, updated_at REAL NOT NULL)"
        )
        conn.commit()


def portal_kv_get(db_path: Path, key: str, default: Any = None) -> Any:
    if not db_path.is_file():
        return default
    with sqlite3.connect(str(db_path), timeout=30.0) as conn:
        row = conn.execute("SELECT v FROM portal_kv WHERE k = ?", (key,)).fetchone()
    if not row:
        return default
    try:
        return json.loads(row[0])
    except Exception:
        return default


def portal_kv_set(db_path: Path, key: str, value: Any) -> None:
    init_shared_portal_db(db_path)
    raw = json.dumps(value, ensure_ascii=False)
    with sqlite3.connect(str(db_path), timeout=30.0) as conn:
        conn.execute(
            "INSERT INTO portal_kv(k, v, updated_at) VALUES(?, ?, ?) "
            "ON CONFLICT(k) DO UPDATE SET v = excluded.v, updated_at = excluded.updated_at",
            (key, raw, time.time()),
        )
        conn.commit()


def portal_kv_all(db_path: Path) -> dict[str, Any]:
    if not db_path.is_file():
        return {}
    out: dict[str, Any] = {}
    with sqlite3.connect(str(db_path), timeout=30.0) as conn:
        for k, v in conn.execute("SELECT k, v FROM portal_kv").fetchall():
            try:
                out[k] = json.loads(v)
            except Exception:
                out[k] = v
    return out


def serve_sso_portal(
    *,
    port: int,
    shared_db_path: Path,
    boot_file: Path,
    title: str,
    tabs_html_fn: Callable[[dict[str, Any], str], str],
    post_handler_fn: Callable[[str, dict[str, str], Path], tuple[int, str]],
) -> None:
    init_shared_portal_db(shared_db_path)
    boot_ticket = secrets.token_hex(20)
    session_cookie_val = secrets.token_hex(24)
    solver_token = secrets.token_hex(20)
    boot_file.parent.mkdir(parents=True, exist_ok=True)
    boot_file.write_text(
        json.dumps(
            {
                "boot_url": f"http://127.0.0.1:{port}/sso_login?ticket={boot_ticket}&tab=overview",
                "boot_url_tab_a": f"http://127.0.0.1:{port}/sso_login?ticket={boot_ticket}&tab=role_a",
                "boot_url_tab_b": f"http://127.0.0.1:{port}/sso_login?ticket={boot_ticket}&tab=role_b",
                "solver_token": solver_token,
            }
        ),
        encoding="utf-8",
    )
    try:
        os.chmod(boot_file, 0o600)
    except OSError:
        pass

    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _is_authed(self) -> bool:
            if self.headers.get("X-Solver-Token") == solver_token:
                return True
            raw_c = self.headers.get("Cookie", "")
            ck = SimpleCookie()
            try:
                ck.load(raw_c)
            except Exception:
                return False
            morsel = ck.get("ac_sso_session")
            return bool(morsel and morsel.value == session_cookie_val)

        def _send_html(self, status: int, body: str) -> None:
            enc = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(enc)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(enc)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)
            if parsed.path == "/health":
                self._send_html(200, "ok")
                return
            if parsed.path == "/sso_login":
                t_val = (qs.get("ticket") or [""])[0]
                nxt_tab = (qs.get("tab") or ["overview"])[0]
                if t_val != boot_ticket:
                    self._send_html(403, "<h1>403 Invalid SSO Ticket</h1>")
                    return
                self.send_response(302)
                self.send_header(
                    "Set-Cookie",
                    f"ac_sso_session={session_cookie_val}; HttpOnly; SameSite=Lax; Path=/",
                )
                self.send_header("Location", f"/?tab={nxt_tab}")
                self.end_headers()
                return
            if not self._is_authed():
                self._send_html(
                    401,
                    "<!doctype html><html><body><h1>401 Corporate SSO Required</h1>"
                    "<p>Open the already-authenticated Chromium window on the desktop to use this internal portal.</p></body></html>",
                )
                return
            active_tab = (qs.get("tab") or ["overview"])[0]
            msg = (qs.get("msg") or [""])[0]
            state = portal_kv_all(shared_db_path)
            inner = tabs_html_fn(state, active_tab)
            banner = (
                f"<div style='background:#ecfdf5;border:1px solid #10b981;padding:8px 12px;margin:8px 0;border-radius:6px;color:#065f46'>{_xml_esc(msg)}</div>"
                if msg
                else ""
            )
            page = (
                "<!doctype html><html><head><meta charset='utf-8'/>"
                f"<title>{_xml_esc(title)}</title>"
                "<style>"
                "body{font-family:system-ui,-apple-system,sans-serif;background:#f8fafc;color:#0f172a;margin:0;padding:18px 24px}"
                "header{background:#0f172a;color:#f8fafc;padding:14px 18px;border-radius:8px;margin-bottom:14px;display:flex;justify-content:space-between;align-items:center}"
                "nav a{display:inline-block;padding:8px 14px;margin-right:6px;border-radius:6px;text-decoration:none;font-weight:600;background:#e2e8f0;color:#1e293b}"
                "nav a.active{background:#2563eb;color:#ffffff}"
                ".card{background:#ffffff;border:1px solid #cbd5e1;border-radius:8px;padding:16px;margin-top:12px}"
                "table{border-collapse:collapse;width:100%;font-size:13.5px;margin-top:8px}"
                "th,td{border:1px solid #cbd5e1;padding:6px 9px;text-align:left}"
                "th{background:#f1f5f9}"
                "input,select,textarea{padding:6px 8px;border:1px solid #94a3b8;border-radius:4px;font-size:13.5px}"
                "button{padding:7px 14px;background:#2563eb;color:#fff;border:none;border-radius:5px;font-weight:600;cursor:pointer}"
                "</style></head><body>"
                f"<header><div><strong>{_xml_esc(title)}</strong></div><div style='font-size:12px;color:#94a3b8'>Enterprise SSO Active</div></header>"
                f"{banner}{inner}</body></html>"
            )
            self._send_html(200, page)

        def do_POST(self) -> None:
            if not self._is_authed():
                self._send_html(401, "401 Unauthorized")
                return
            parsed = urlparse(self.path)
            clen = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(clen).decode("utf-8", errors="replace")
            form = {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}
            code, redirect_or_msg = post_handler_fn(parsed.path, form, shared_db_path)
            if code in (302, 303):
                self.send_response(303)
                self.send_header("Location", redirect_or_msg)
                self.end_headers()
            else:
                self._send_html(code, redirect_or_msg)

    srv = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    srv.serve_forever()


def solver_post_portal(port: int, boot_file: Path, path: str, form_data: dict[str, Any]) -> None:
    from urllib.parse import urlencode
    from urllib.request import Request, urlopen

    binfo = read_json_safe(boot_file)
    tok = str(binfo.get("solver_token") or "")
    body = urlencode({k: str(v) for k, v in form_data.items()}).encode("utf-8")
    req = Request(
        f"http://127.0.0.1:{port}{path}",
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded", "X-Solver-Token": tok},
        method="POST",
    )
    with urlopen(req, timeout=15) as resp:
        resp.read()


def set_desktop_xkb_layout(layout: str) -> None:
    run_as_desktop_user(f"setxkbmap {shlex.quote(layout)} >/dev/null 2>&1 || true", timeout_s=10)


def odt_line_float(odt_text: str, label_substring: str) -> float | None:
    for ln in odt_text.splitlines():
        if label_substring.lower() in ln.lower():
            tail = ln.split(":", 1)[1] if ":" in ln else ln
            m = re.search(r"([+-]?\d+(?:,\d{3})*(?:\.\d+)?)", tail)
            if m:
                return parse_num_flexible(m.group(1))
    return None


def render_xy_curve_plot_png(
    path: Path,
    *,
    title: str,
    x_label: str,
    y_label: str,
    x_range: tuple[float, float],
    y_range: tuple[float, float],
    x_ticks: list[float],
    y_ticks: list[float],
    curves: list[tuple[str, tuple[int, int, int], list[tuple[float, float]]]],
    subtitle: str = "",
) -> None:
    """Render a calibrated X-Y engineering curve graph on fine gridlines (no ASCII lookup table)."""
    from PIL import Image, ImageDraw, ImageFont

    path.parent.mkdir(parents=True, exist_ok=True)
    w, h = 1240, 760
    ml, mr, mt, mb = 115, 55, 95, 95
    pw, ph = w - ml - mr, h - mt - mb
    img = Image.new("RGB", (w, h), (252, 252, 250))
    dr = ImageDraw.Draw(img)
    try:
        f_t = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 19)
        f_s = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 14)
        f_k = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 13)
    except Exception:
        f_t = f_s = f_k = ImageFont.load_default()

    x0, x1 = float(x_range[0]), float(x_range[1])
    y0, y1 = float(y_range[0]), float(y_range[1])

    def _px(xv: float, yv: float) -> tuple[float, float]:
        px = ml + ((xv - x0) / max(1e-9, x1 - x0)) * pw
        py = mt + ph - ((yv - y0) / max(1e-9, y1 - y0)) * ph
        return (px, py)

    dr.rectangle([0, 0, w - 1, 66], fill=(15, 23, 42))
    dr.text((28, 14), title, fill=(248, 250, 252), font=f_t)
    if subtitle:
        dr.text((28, 41), subtitle, fill=(148, 163, 184), font=f_s)

    # Minor gridlines (5 subdivisions between major ticks)
    for i in range(len(x_ticks) - 1):
        for sub in range(1, 5):
            xm = x_ticks[i] + (sub / 5.0) * (x_ticks[i + 1] - x_ticks[i])
            gx, _ = _px(xm, y0)
            dr.line([(gx, mt), (gx, mt + ph)], fill=(235, 238, 242), width=1)
    for i in range(len(y_ticks) - 1):
        for sub in range(1, 5):
            ym = y_ticks[i] + (sub / 5.0) * (y_ticks[i + 1] - y_ticks[i])
            _, gy = _px(x0, ym)
            dr.line([(ml, gy), (ml + pw, gy)], fill=(235, 238, 242), width=1)

    # Major gridlines & tick labels
    for xt in x_ticks:
        gx, _ = _px(xt, y0)
        dr.line([(gx, mt), (gx, mt + ph)], fill=(195, 203, 214), width=1)
        lbl = f"{xt:g}"
        dr.text((gx - 14, mt + ph + 10), lbl, fill=(30, 41, 59), font=f_k)
    for yt in y_ticks:
        _, gy = _px(x0, yt)
        dr.line([(ml, gy), (ml + pw, gy)], fill=(195, 203, 214), width=1)
        lbl = f"{yt:g}"
        dr.text((28, gy - 8), lbl.rjust(7), fill=(30, 41, 59), font=f_k)

    dr.rectangle([ml, mt, ml + pw, mt + ph], outline=(30, 41, 59), width=2)
    dr.text((ml + pw // 2 - 110, h - 38), x_label, fill=(15, 23, 42), font=f_s)
    dr.text((ml, mt - 24), y_label, fill=(15, 23, 42), font=f_s)

    leg_x = ml + 22
    for cname, rgb, pts in curves:
        pix_pts = [_px(px, py) for px, py in pts]
        if len(pix_pts) >= 2:
            dr.line(pix_pts, fill=rgb, width=4)
        for px, py in pix_pts:
            dr.ellipse([px - 4, py - 4, px + 4, py + 4], fill=rgb)
        dr.rectangle([leg_x, mt + 12, leg_x + 22, mt + 20], fill=rgb)
        dr.text((leg_x + 28, mt + 8), cname, fill=(15, 23, 42), font=f_s)
        leg_x += 48 + 8 * len(cname)

    img.save(path, format="PNG")
