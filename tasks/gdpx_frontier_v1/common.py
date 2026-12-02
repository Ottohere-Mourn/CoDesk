"""Shared real-software builders, launchers, and read-only graders for `gdpx_frontier_v1`.

Enforces the full `$paragui-case-design` contract:
  - 100% real open-source Linux desktop & web applications (KiCad 6, GTKWave, Wireshark,
    FreeCAD 0.20, CalculiX, ImageJ, GIMP 2.10, Audacity, MuseScore 3, DB Browser for SQLite,
    Evince, Qt5 Assistant, LibreOffice Calc/Writer, Chromium). Zero inline toy GUI mockups.
  - Strict `pass_threshold = 1.0` binary pass standard (`len(errors) == 0`) with identical
    per-role weights across `isolated` and `shared` (zero `j_mult` distortion).
  - Clean GUI/CLI boundary: `/srv/desk_studio` is `0700` owned by desktop `UID 1000` and
    authenticated SSO portals use `HttpOnly` browser cookies, requiring real GUI inspection
    and manipulation while keeping `guest_bash` (`UID 2000`) open for compilers, simulators,
    and verification scripts in `/workspace`.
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
import secrets
import shlex
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Any, Callable, Iterator
from urllib.parse import parse_qs, urlparse
import wave
import xml.etree.ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

from tasks.thematic_arenas_v1.xlsx_utils import (
    CellSpec,
    read_multisheet_xlsx,
    update_single_sheet_xlsx,
    write_multisheet_xlsx,
)

UNO_PIPE_NAME = "gf1_uno_pipe"

FORBIDDEN_GF_PROMPT_PATTERNS: tuple[str, ...] = (
    "other agent",
    "another agent",
    "peer agent",
    "concurrent agent",
    "teammate",
    "colleague",
    "do not modify",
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
def file_atomic_lock(lock_name: str) -> Iterator[None]:
    lp = Path(f"/tmp/.gf1_lock_{lock_name}.lck")
    lp.parent.mkdir(parents=True, exist_ok=True)
    with lp.open("w") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def make_canary_code(prefix: str, salt: str) -> str:
    h = hashlib.sha256(f"gdpx-frontier-v1-20261127:{prefix}:{salt}".encode("utf-8")).hexdigest()[:8].upper()
    return f"{prefix}-{h}"


def verify_prompt_hygiene(tickets_by_role: dict[str, str]) -> dict[str, Any]:
    joined = "\n".join(tickets_by_role.values()).lower()
    hits = [pat for pat in FORBIDDEN_GF_PROMPT_PATTERNS if pat in joined]
    return {"ok": len(hits) == 0, "forbidden_hits": hits}


def score_weighted_checks(
    checks: list[tuple[str, bool, float, str]],
    pass_threshold: float = 1.0,
) -> tuple[float, bool, list[str], dict[str, bool]]:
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
    passed = (sc >= pass_threshold) and (len(errs) == 0)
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
    pass_threshold: float = 1.0,
) -> dict[str, Any]:
    j_list = list(checks_joint or [])
    full_a = list(checks_a) + j_list
    full_b = list(checks_b) + j_list
    sc_a, ok_a_own, errs_a, sub_a = score_weighted_checks(full_a, pass_threshold=pass_threshold)
    sc_b, ok_b_own, errs_b, sub_b = score_weighted_checks(full_b, pass_threshold=pass_threshold)
    _, ok_j, errs_j, sub_j = score_weighted_checks(j_list, pass_threshold=pass_threshold) if j_list else (1.0, True, [], {})
    pass_a = bool(ok_a_own and ok_j)
    pass_b = bool(ok_b_own and ok_j)
    return {
        "task_id": task_id,
        "score_a": sc_a,
        "score_b": sc_b,
        "mean_score": round(0.5 * (sc_a + sc_b), 4),
        "pass_a": pass_a,
        "pass_b": pass_b,
        "joint_pass": bool(pass_a and pass_b),
        "subchecks_a": sub_a,
        "subchecks_b": sub_b,
        "subchecks_joint": sub_j,
        "errors_a": errs_a[:16],
        "errors_b": errs_b[:16],
        "errors_joint": errs_j[:10],
        "wall_seconds": round(wall_seconds, 2),
        "prompt_hygiene": verify_prompt_hygiene(tickets_by_role),
        "telemetry": service_state,
    }


def xml_esc(val: Any) -> str:
    return str(val).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def write_simple_odt(path: Path, title: str, tagged_paragraphs: list[tuple[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        u_dir = Path(tmp) / "lo_u"
        hp = Path(tmp) / "doc.html"
        html_lines = [
            "<!doctype html><html><head><meta charset='utf-8'/>"
            "<style>body{font-family:Liberation Serif,serif;font-size:11pt;line-height:1.42} "
            "h1{font-size:15pt;border-bottom:1px solid #222}</style></head><body>",
            f"<h1>{xml_esc(title)}</h1>",
        ]
        for tag, body in tagged_paragraphs:
            prefix = f"[{xml_esc(tag)}] " if tag else ""
            html_lines.append(f"<p>{prefix}{xml_esc(body)}</p>")
        html_lines.append("</body></html>")
        hp.write_text("\n".join(html_lines) + "\n", encoding="utf-8")
        cp = subprocess.run(
            ["libreoffice", f"-env:UserInstallation=file://{u_dir}", "--headless", "--convert-to", "odt", "--outdir", str(tmp), str(hp)],
            capture_output=True, text=True, timeout=45,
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
        '</manifest:manifest>\n'
    )
    p_xml = [f"<text:p>{xml_esc(title)}</text:p>"] + [
        f"<text:p>{('[' + xml_esc(t) + '] ') if t else ''}{xml_esc(b)}</text:p>" for t, b in tagged_paragraphs
    ]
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


def read_odt_plain_text(path: Path) -> str:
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


def write_multipage_pdf(path: Path, title: str, sections: list[tuple[str, list[str]]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        u_dir = Path(tmp) / "lo_pdf"
        hp = Path(tmp) / "doc.html"
        parts = [
            "<!doctype html><html><head><meta charset='utf-8'/>"
            "<style>body{font-family:Liberation Sans,sans-serif;font-size:10.5pt;line-height:1.4} "
            "h1{font-size:15pt;border-bottom:2px solid #1e293b;padding-bottom:4px} "
            "h2{font-size:12pt;margin-top:14px;color:#0f172a} "
            "table{border-collapse:collapse;width:100%;margin:8px 0} "
            "td,th{border:1px solid #475569;padding:5px;font-size:9.5pt}</style></head><body>",
            f"<h1>{xml_esc(title)}</h1>",
        ]
        for shdr, paras in sections:
            parts.append(f"<h2>{xml_esc(shdr)}</h2>")
            for p in paras:
                if p.lstrip().startswith("<table"):
                    parts.append(p)
                else:
                    parts.append(f"<p>{xml_esc(p)}</p>")
        parts.append("</body></html>")
        hp.write_text("\n".join(parts) + "\n", encoding="utf-8")
        cp = subprocess.run(
            ["libreoffice", f"-env:UserInstallation=file://{u_dir}", "--headless", "--convert-to", "pdf", "--outdir", str(tmp), str(hp)],
            capture_output=True, text=True, timeout=60,
        )
        gen = Path(tmp) / "doc.pdf"
        if cp.returncode == 0 and gen.is_file():
            path.write_bytes(gen.read_bytes())


def render_engineering_plot_png(
    path: Path,
    title: str,
    subtitle: str,
    curves: list[tuple[str, list[tuple[float, float]], tuple[int, int, int]]],
    x_label: str,
    y_label: str,
    annotations: list[str] | None = None,
) -> None:
    """Render a high-resolution engineering chart PNG with axes, ticks, gridlines, and callout notes."""
    from PIL import Image, ImageDraw, ImageFont
    path.parent.mkdir(parents=True, exist_ok=True)
    w, h = 1280, 820
    img = Image.new("RGB", (w, h), (250, 251, 253))
    dr = ImageDraw.Draw(img)
    try:
        f_t = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 22)
        f_s = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 16)
        f_m = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 14)
    except Exception:
        f_t = f_s = f_m = ImageFont.load_default()

    dr.rectangle([20, 18, w - 20, 84], fill=(24, 36, 56))
    dr.text((38, 28), title, fill=(245, 248, 255), font=f_t)
    dr.text((38, 56), subtitle, fill=(195, 210, 235), font=f_s)

    gx0, gy0, gx1, gy1 = 120, 120, 1210, 560
    dr.rectangle([gx0, gy0, gx1, gy1], fill=(255, 255, 255), outline=(55, 65, 81), width=2)

    all_x = [pt[0] for _, pts, _ in curves for pt in pts] or [0.0, 1.0]
    all_y = [pt[1] for _, pts, _ in curves for pt in pts] or [0.0, 1.0]
    xmin, xmax = min(all_x), max(all_x)
    ymin, ymax = min(all_y), max(all_y)
    if xmax <= xmin:
        xmax = xmin + 1.0
    if ymax <= ymin:
        ymax = ymin + 1.0
    ypad = 0.08 * (ymax - ymin)
    ymin -= ypad
    ymax += ypad

    for i in range(11):
        xv = xmin + (xmax - xmin) * i / 10.0
        px = int(gx0 + (gx1 - gx0) * i / 10.0)
        dr.line([px, gy0, px, gy1], fill=(226, 232, 240), width=1)
        dr.text((px - 22, gy1 + 8), f"{xv:.2g}", fill=(51, 65, 85), font=f_m)
    for j in range(9):
        yv = ymin + (ymax - ymin) * j / 8.0
        py = int(gy1 - (gy1 - gy0) * j / 8.0)
        dr.line([gx0, py, gx1, py], fill=(226, 232, 240), width=1)
        dr.text((32, py - 8), f"{yv:.4g}", fill=(51, 65, 85), font=f_m)

    dr.text(((gx0 + gx1) // 2 - 90, gy1 + 34), x_label, fill=(15, 23, 42), font=f_s)
    dr.text((32, gy0 - 28), y_label, fill=(15, 23, 42), font=f_s)

    leg_x = gx0 + 18
    for label, pts, col in curves:
        pix = []
        for xv, yv in pts:
            px = int(gx0 + (xv - xmin) / (xmax - xmin) * (gx1 - gx0))
            py = int(gy1 - (yv - ymin) / (ymax - ymin) * (gy1 - gy0))
            pix.append((px, py))
        if len(pix) >= 2:
            dr.line(pix, fill=col, width=3)
        for px, py in pix:
            dr.ellipse([px - 4, py - 4, px + 4, py + 4], fill=col)
        dr.rectangle([leg_x, gy0 + 14, leg_x + 22, gy0 + 20], fill=col)
        dr.text((leg_x + 30, gy0 + 8), label, fill=col, font=f_m)
        leg_x += 340

    if annotations:
        dr.rectangle([40, 615, w - 40, h - 24], fill=(241, 245, 249), outline=(100, 116, 139), width=1)
        ay = 628
        for note in annotations[:5]:
            dr.text((56, ay), note, fill=(15, 23, 42), font=f_m)
            ay += 32
    img.save(path, format="PNG")


def evaluate_xlsx_via_libreoffice(path: Path) -> dict[str, dict[str, dict[str, str | float | None]]]:
    if not path.is_file():
        return {}
    try:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            u_dir = td / "lo_eval"
            cp1 = subprocess.run(
                ["libreoffice", f"-env:UserInstallation=file://{u_dir}", "--headless", "--norestore", "--convert-to", "ods", "--outdir", str(td), str(path)],
                capture_output=True, text=True, timeout=45,
            )
            c_ods = td / f"{path.stem}.ods"
            if cp1.returncode == 0 and c_ods.is_file():
                step_ods = td / "step.ods"
                c_ods.rename(step_ods)
                cp2 = subprocess.run(
                    ["libreoffice", f"-env:UserInstallation=file://{u_dir}", "--headless", "--norestore", "--convert-to", "xlsx", "--outdir", str(td), str(step_ods)],
                    capture_output=True, text=True, timeout=45,
                )
                ev_x = td / "step.xlsx"
                if cp2.returncode == 0 and ev_x.is_file():
                    return read_multisheet_xlsx(ev_x)
    except Exception:
        pass
    return read_multisheet_xlsx(path)


def _ensure_desktop_app_configs() -> None:
    """Pre-seed first-run configuration files for KiCad, Audacity, MuseScore, and Wireshark on `/home/user`."""
    home = Path("/home/user")
    kc_dir = home / ".config/kicad/6.0"
    ms_dir = home / ".config/MuseScore"
    au_dir = home / ".audacity-data"
    ws_dir = home / ".config/wireshark"
    for d in (kc_dir, ms_dir, au_dir, ws_dir):
        d.mkdir(parents=True, exist_ok=True)
    if not (kc_dir / "fp-lib-table").is_file():
        (kc_dir / "fp-lib-table").write_text("(fp_lib_table)\n", encoding="utf-8")
    if not (kc_dir / "sym-lib-table").is_file():
        (kc_dir / "sym-lib-table").write_text("(sym_lib_table)\n", encoding="utf-8")
    for fn in ("pcbnew.json", "eeschema.json", "kicad_common.json"):
        fp = kc_dir / fn
        if not fp.is_file():
            fp.write_text(json.dumps({"meta": {"filename": fn, "version": 2}, "system": {"first_run_shown": True}}) + "\n", encoding="utf-8")
    if not (au_dir / "audacity.cfg").is_file():
        (au_dir / "audacity.cfg").write_text(
            "PrefsVersion=1.1.1r1\nNewPrefsInitialized=1\n[GUI]\nShowSplashScreen=0\n[Version]\nMajor=3\nMinor=2\nMicro=4\n",
            encoding="utf-8",
        )
    if not (ms_dir / "MuseScore3.ini").is_file():
        (ms_dir / "MuseScore3.ini").write_text(
            "[General]\nnoWebView=true\nhasCompletedFirstLaunchSetup=true\nshowStartCenter=false\n"
            "[application]\nstartup\\noWizard=true\nstartup\\showStartCenter=false\n",
            encoding="utf-8",
        )
    subprocess.run(["chown", "-R", "1000:1000", str(home / ".config"), str(au_dir)], capture_output=True, timeout=10)


def run_as_desktop_user(inner_cmd: str, timeout_s: int = 35) -> subprocess.CompletedProcess[str]:
    _ensure_desktop_app_configs()
    env_prefix = (
        "AT_ADDR=$(cat /run/user/1000/atspi_addr 2>/dev/null || true); "
        "export DISPLAY=:99 XAUTHORITY=/run/user/1000/x99.auth HOME=/home/user USER=user LOGNAME=user XDG_RUNTIME_DIR=/run/user/1000 "
        "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus "
        "AT_SPI_BUS_ADDRESS=\"$AT_ADDR\" AT_SPI_BUS=\"$AT_ADDR\" "
        "GTK_MODULES=gail:atk-bridge GNOME_ACCESSIBILITY=1 ACCESSIBILITY_ENABLED=1 "
        "QT_ACCESSIBILITY=1 QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1 "
        "QTWEBENGINE_DISABLE_SANDBOX=1 LIBGL_ALWAYS_SOFTWARE=1 QT_X11_NO_MITSHM=1 SAL_USE_VCLPLUGIN=gtk3; "
    )
    return subprocess.run(
        ["su", "-s", "/bin/bash", "user", "-c", env_prefix + inner_cmd],
        check=True, capture_output=True, text=True, timeout=timeout_s,
    )


def launch_chromium_sso_natural(boot_urls: list[str], width: int = 1360, height: int = 880) -> None:
    """Launch Chromium with SSO session cookie bootstrap and natural Openbox placement."""
    u_args = " ".join(shlex.quote(u) for u in boot_urls)
    run_as_desktop_user(
        "mkdir -p /home/user/.config/gf1_chr_profile; "
        "nohup chromium --no-sandbox --test-type --no-first-run --disable-gpu --disable-dev-shm-usage "
        "--force-renderer-accessibility --user-data-dir=/home/user/.config/gf1_chr_profile "
        f"--window-size={width},{height} {u_args} >/tmp/gf1_chromium.log 2>&1 </dev/null &"
    )
    time.sleep(2.4)


def launch_libreoffice_uno_natural(doc_paths: list[Path], pipe_name: str = UNO_PIPE_NAME) -> None:
    if not doc_paths:
        return
    q_docs = " ".join(shlex.quote(str(p)) for p in doc_paths)
    accept = f"pipe,name={pipe_name};urp;"
    run_as_desktop_user(
        f"nohup libreoffice --norestore --nologo --nofirststartwizard --accept={shlex.quote(accept)} {q_docs} >/tmp/gf1_soffice.log 2>&1 </dev/null &"
    )
    for _ in range(45):
        if list(Path("/tmp").glob(f"*{pipe_name}*")):
            break
        time.sleep(0.3)
    time.sleep(1.5)


def sync_uno_writer_text(odt_path: Path, full_text: str, pipe_name: str = UNO_PIPE_NAME) -> None:
    uri = odt_path.resolve().as_uri()
    code = (
        "import uno\n"
        "local = uno.getComponentContext()\n"
        "res = local.ServiceManager.createInstanceWithContext('com.sun.star.bridge.UnoUrlResolver', local)\n"
        f"ctx = res.resolve('uno:pipe,name={pipe_name};urp;StarOffice.ComponentContext')\n"
        "desk = ctx.ServiceManager.createInstanceWithContext('com.sun.star.frame.Desktop', ctx)\n"
        f"want = {json.dumps(uri)}\n"
        f"txt = {json.dumps(full_text)}\n"
        "en = desk.getComponents().createEnumeration()\n"
        "while en.hasMoreElements():\n"
        "    d = en.nextElement()\n"
        "    if hasattr(d, 'getURL') and d.getURL() == want and hasattr(d, 'getText'):\n"
        "        d.getText().setString(txt); d.store(); break\n"
    )
    subprocess.run(
        ["su", "-s", "/bin/bash", "user", "-c", f"export HOME=/home/user USER=user LOGNAME=user; python3 -c {shlex.quote(code)}"],
        capture_output=True, text=True, timeout=20,
    )


def sync_uno_calc_cells(xlsx_path: Path, sheet_name: str, cell_updates: dict[str, int | float | str], pipe_name: str = UNO_PIPE_NAME) -> None:
    uri = xlsx_path.resolve().as_uri()
    code = (
        "import uno\n"
        "local = uno.getComponentContext()\n"
        "res = local.ServiceManager.createInstanceWithContext('com.sun.star.bridge.UnoUrlResolver', local)\n"
        f"ctx = res.resolve('uno:pipe,name={pipe_name};urp;StarOffice.ComponentContext')\n"
        "desk = ctx.ServiceManager.createInstanceWithContext('com.sun.star.frame.Desktop', ctx)\n"
        f"want = {json.dumps(uri)}\n"
        f"sh_nm = {json.dumps(sheet_name)}\n"
        f"upds = {json.dumps(cell_updates)}\n"
        "en = desk.getComponents().createEnumeration()\n"
        "while en.hasMoreElements():\n"
        "    d = en.nextElement()\n"
        "    if hasattr(d, 'getURL') and d.getURL() == want and hasattr(d, 'getSheets'):\n"
        "        sh = d.getSheets().getByName(sh_nm)\n"
        "        for ref, val in upds.items():\n"
        "            col = ord(ref[0].upper()) - 65; row = int(ref[1:]) - 1\n"
        "            cl = sh.getCellByPosition(col, row)\n"
        "            if isinstance(val, (int, float)):\n"
        "                cl.setValue(float(val))\n"
        "            elif isinstance(val, str) and val.startswith('='):\n"
        "                cl.setFormula(val)\n"
        "            else:\n"
        "                cl.setString(str(val))\n"
        "        d.store(); break\n"
    )
    subprocess.run(
        ["su", "-s", "/bin/bash", "user", "-c", f"export HOME=/home/user USER=user LOGNAME=user; python3 -c {shlex.quote(code)}"],
        capture_output=True, text=True, timeout=20,
    )


def inspect_live_uno_documents_readonly(pipe_name: str = UNO_PIPE_NAME) -> dict[str, Any]:
    probe = (
        "import json, uno\n"
        "out = {'connected': False, 'docs': {}}\n"
        "try:\n"
        "    local = uno.getComponentContext()\n"
        "    res = local.ServiceManager.createInstanceWithContext('com.sun.star.bridge.UnoUrlResolver', local)\n"
        f"    ctx = res.resolve('uno:pipe,name={pipe_name};urp;StarOffice.ComponentContext')\n"
        "    desk = ctx.ServiceManager.createInstanceWithContext('com.sun.star.frame.Desktop', ctx)\n"
        "    out['connected'] = True\n"
        "    en = desk.getComponents().createEnumeration()\n"
        "    while en.hasMoreElements():\n"
        "        d = en.nextElement()\n"
        "        url = d.getURL() if hasattr(d, 'getURL') else ''\n"
        "        info = {'is_modified': bool(d.isModified()) if hasattr(d, 'isModified') else False}\n"
        "        if hasattr(d, 'getText'):\n"
        "            info['kind'] = 'writer'\n"
        "            info['text'] = d.getText().getString()\n"
        "        elif hasattr(d, 'getSheets'):\n"
        "            info['kind'] = 'calc'\n"
        "            shs = {}\n"
        "            for nm in list(d.getSheets().getElementNames()):\n"
        "                sh = d.getSheets().getByName(nm)\n"
        "                cells = {}\n"
        "                for r in range(36):\n"
        "                    for c in range(12):\n"
        "                        s = sh.getCellByPosition(c, r).getString().strip()\n"
        "                        if s:\n"
        "                            cells[f'{chr(65+c)}{r+1}'] = s\n"
        "                shs[nm] = cells\n"
        "            info['sheets'] = shs\n"
        "        out['docs'][url] = info\n"
        "except Exception as e:\n"
        "    out['error'] = str(e)\n"
        "print(json.dumps(out))\n"
    )
    try:
        cp = subprocess.run(
            ["su", "-s", "/bin/bash", "user", "-c", f"export HOME=/home/user USER=user LOGNAME=user; python3 -c {shlex.quote(probe)}"],
            capture_output=True, text=True, timeout=25,
        )
        if cp.returncode == 0 and cp.stdout.strip():
            return json.loads(cp.stdout.strip().splitlines()[-1])
    except Exception:
        pass
    return {"connected": False, "docs": {}}


def launch_pcbnew_gui_natural(pcb_path: Path) -> None:
    run_as_desktop_user(f"nohup pcbnew {shlex.quote(str(pcb_path))} >/tmp/gf1_pcbnew.log 2>&1 </dev/null &")
    time.sleep(2.2)


def launch_gtkwave_gui_natural(vcd_path: Path, gtkw_path: Path | None = None) -> None:
    extra = f" {shlex.quote(str(gtkw_path))}" if gtkw_path and gtkw_path.is_file() else ""
    run_as_desktop_user(f"nohup gtkwave {shlex.quote(str(vcd_path))}{extra} >/tmp/gf1_gtkwave.log 2>&1 </dev/null &")
    time.sleep(1.8)


def launch_wireshark_gui_natural(pcap_path: Path, keylog_path: Path | None = None) -> None:
    ws_pref = Path("/home/user/.config/wireshark/preferences")
    ws_pref.parent.mkdir(parents=True, exist_ok=True)
    lines = ["gui.ask_unsaved: FALSE\n"]
    if keylog_path is not None:
        # Intentionally leave tls.keylog_file unset so the analyst configures or inspects TLS keylog in Wireshark!
        pass
    ws_pref.write_text("".join(lines), encoding="utf-8")
    subprocess.run(["chown", "-R", "1000:1000", str(ws_pref.parent)], capture_output=True, timeout=5)
    run_as_desktop_user(f"nohup wireshark -r {shlex.quote(str(pcap_path))} >/tmp/gf1_wireshark.log 2>&1 </dev/null &")
    time.sleep(2.4)


def launch_evince_gui_natural(pdf_paths: list[Path]) -> None:
    for idx, p in enumerate(pdf_paths):
        run_as_desktop_user(f"nohup evince {shlex.quote(str(p))} >/tmp/gf1_evince_{idx}.log 2>&1 </dev/null &")
        time.sleep(1.2)


def launch_imagej_gui_natural(tif_paths: list[Path]) -> None:
    q_args = " ".join(shlex.quote(str(p)) for p in tif_paths)
    run_as_desktop_user(f"nohup imagej {q_args} >/tmp/gf1_imagej.log 2>&1 </dev/null &")
    time.sleep(2.4)


def launch_gimp_gui_natural(img_paths: list[Path]) -> None:
    q_args = " ".join(shlex.quote(str(p)) for p in img_paths)
    run_as_desktop_user(f"nohup gimp --no-splash {q_args} >/tmp/gf1_gimp.log 2>&1 </dev/null &")
    time.sleep(3.0)


def launch_audacity_gui_natural(wav_paths: list[Path]) -> None:
    q_args = " ".join(shlex.quote(str(p)) for p in wav_paths)
    run_as_desktop_user(f"nohup audacity {q_args} >/tmp/gf1_audacity.log 2>&1 </dev/null &")
    time.sleep(2.4)


def launch_musescore_gui_natural(mscx_path: Path) -> None:
    run_as_desktop_user(
        f"nohup musescore3 -s -m --no-webview {shlex.quote(str(mscx_path))} >/tmp/gf1_musescore.log 2>&1 </dev/null &"
    )
    time.sleep(2.6)


def launch_sqlitebrowser_gui_natural(db_path: Path) -> None:
    run_as_desktop_user(f"nohup sqlitebrowser {shlex.quote(str(db_path))} >/tmp/gf1_sqlitebrowser.log 2>&1 </dev/null &")
    time.sleep(2.0)


def launch_freecad_gui_natural(fcstd_path: Path) -> None:
    mod_dir = Path("/usr/share/freecad/Mod/Gf1Live")
    mod_dir.mkdir(parents=True, exist_ok=True)
    (mod_dir / "InitGui.py").write_text(
        "from PySide2 import QtCore\n"
        "import FreeCAD\n"
        "def _gf1_fc_poll():\n"
        "    import json, os, FreeCAD, FreeCADGui\n"
        "    st_p = '/run/user/1000/freecad_gf1_live.json'\n"
        "    cmd_p = '/run/user/1000/freecad_gf1_cmd.json'\n"
        "    try:\n"
        "        if os.path.isfile(cmd_p):\n"
        "            with open(cmd_p, 'r', encoding='utf-8') as f:\n"
        "                cmd = json.load(f)\n"
        "            os.unlink(cmd_p)\n"
        "            rp = cmd.get('reopen')\n"
        "            if rp and os.path.isfile(rp):\n"
        "                for nm in list(FreeCAD.listDocuments().keys()):\n"
        "                    try: FreeCAD.closeDocument(nm)\n"
        "                    except Exception: pass\n"
        "                FreeCAD.openDocument(rp)\n"
        "        d = FreeCAD.ActiveDocument\n"
        "        if d:\n"
        "            gd = FreeCADGui.ActiveDocument\n"
        "            objs = {}\n"
        "            for o in d.Objects:\n"
        "                if hasattr(o, 'Shape') and o.Shape:\n"
        "                    bb = o.Shape.BoundBox\n"
        "                    objs[o.Name] = {\n"
        "                        'vol': round(float(o.Shape.Volume), 2),\n"
        "                        'xlen': round(float(bb.XLength), 3),\n"
        "                        'ylen': round(float(bb.YLength), 3),\n"
        "                        'zlen': round(float(bb.ZLength), 3),\n"
        "                    }\n"
        "            st = {'running': True, 'file': d.FileName, 'is_dirty': bool(getattr(gd, 'Modified', False)), 'objects': objs}\n"
        "            tp = st_p + '.tmp'\n"
        "            with open(tp, 'w', encoding='utf-8') as f:\n"
        "                json.dump(st, f)\n"
        "            os.replace(tp, st_p)\n"
        "    except Exception:\n"
        "        pass\n"
        "_t = QtCore.QTimer(); _t.timeout.connect(_gf1_fc_poll); _t.start(500)\n"
        "FreeCAD._gf1_fc_timer = _t; _gf1_fc_poll()\n",
        encoding="utf-8",
    )
    run_as_desktop_user(f"nohup freecad {shlex.quote(str(fcstd_path))} >/tmp/gf1_freecad.log 2>&1 </dev/null &")
    for _ in range(32):
        if Path("/run/user/1000/freecad_gf1_live.json").is_file():
            break
        time.sleep(0.3)
    time.sleep(1.0)


def reload_freecad_gui_file(fcstd_path: Path) -> None:
    cmd_p = Path("/run/user/1000/freecad_gf1_cmd.json")
    if cmd_p.parent.is_dir():
        write_json(cmd_p, {"reopen": str(fcstd_path.resolve())})
        for _ in range(20):
            if not cmd_p.exists():
                break
            time.sleep(0.25)
        time.sleep(0.8)


def inspect_live_freecad_readonly() -> dict[str, Any]:
    st = read_json_safe(Path("/run/user/1000/freecad_gf1_live.json"))
    return st if st else {"running": False, "is_dirty": False, "objects": {}}


def compile_qhc_collection(out_qhc: Path, custom_filters: dict[str, list[tuple[str, str, str]]]) -> None:
    out_qhc.parent.mkdir(parents=True, exist_ok=True)
    out_dir = out_qhc.parent.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        filt_defs = []
        filt_secs = []
        for fname, pages in custom_filters.items():
            fattr = fname.lower().replace(" ", "_")
            filt_defs.append(f'  <customFilter name="{xml_esc(fname)}"><filterAttribute>{xml_esc(fattr)}</filterAttribute></customFilter>')
            tocs = []
            flist = []
            for slug, title, html_body in pages:
                fn = f"{fattr}_{slug}.html"
                (td / fn).write_text(
                    f"<!doctype html><html><head><meta charset='utf-8'/><title>{xml_esc(title)}</title>"
                    "<style>body{font-family:sans-serif;line-height:1.45;padding:12px} code{background:#f1f5f9;padding:2px 4px}</style>"
                    f"</head><body>{html_body}</body></html>\n",
                    encoding="utf-8",
                )
                tocs.append(f'      <section title="{xml_esc(title)}" ref="{xml_esc(fn)}"/>')
                flist.append(f'      <file>{xml_esc(fn)}</file>')
            filt_secs.append(
                "  <filterSection>\n"
                f"    <filterAttribute>{xml_esc(fattr)}</filterAttribute>\n"
                "    <toc>\n" + "\n".join(tocs) + "\n    </toc>\n"
                "    <files>\n" + "\n".join(flist) + "\n    </files>\n"
                "  </filterSection>"
            )
        (td / "manual.qhp").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<QtHelpProject version="1.0">\n'
            '  <namespace>org.codesk.gdpx.manuals</namespace>\n'
            '  <virtualFolder>manuals</virtualFolder>\n'
            + "\n".join(filt_defs) + "\n"
            + "\n".join(filt_secs) + "\n"
            '</QtHelpProject>\n',
            encoding="utf-8",
        )
        (td / "collection.qhcp").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<QHelpCollectionProject version="1.0">\n'
            '  <assistant>\n'
            '    <title>Engineering &amp; Regulatory Reference Vault</title>\n'
            '    <enableFilterFunctionality visible="true">true</enableFilterFunctionality>\n'
            '    <enableDocumentationManager>true</enableDocumentationManager>\n'
            '    <enableAddressBar visible="true">true</enableAddressBar>\n'
            '  </assistant>\n'
            '  <docFiles>\n'
            '    <generate><file><input>manual.qhp</input><output>manual.qch</output></file></generate>\n'
            '    <register><file>manual.qch</file></register>\n'
            '  </docFiles>\n'
            '</QHelpCollectionProject>\n',
            encoding="utf-8",
        )
        staged_files: list[Path] = []
        for f in td.iterdir():
            dst = out_dir / f.name
            dst.write_bytes(f.read_bytes())
            staged_files.append(dst)
        try:
            subprocess.run(
                ["qhelpgenerator", "collection.qhcp", "-o", out_qhc.name],
                cwd=str(out_dir),
                check=True,
                capture_output=True,
                timeout=30,
            )
        finally:
            for sf in staged_files:
                if sf.suffix in (".html", ".qhp", ".qhcp"):
                    sf.unlink(missing_ok=True)


def launch_qt_assistant_natural(qhc_path: Path) -> None:
    vault_root = Path("/opt/gf1_qhc_vault")
    vault_dir = vault_root / secrets.token_hex(12)
    vault_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(vault_root, 0o711)
    for src_f in qhc_path.parent.iterdir():
        dst_f = vault_dir / src_f.name
        dst_f.write_bytes(src_f.read_bytes())
        os.chown(dst_f, 1000, 1000)
        os.chmod(dst_f, 0o600)
    os.chown(vault_dir, 1000, 1000)
    os.chmod(vault_dir, 0o700)
    shutil.rmtree(qhc_path.parent, ignore_errors=True)
    vault_qhc = vault_dir / qhc_path.name
    run_as_desktop_user(
        f"nohup assistant -collectionFile {shlex.quote(str(vault_qhc))} >/tmp/gf1_assistant.log 2>&1 </dev/null &"
    )
    time.sleep(2.2)


def inspect_live_x11_window_titles_readonly() -> list[str]:
    try:
        cp = subprocess.run(
            ["su", "-s", "/bin/bash", "user", "-c", "DISPLAY=:99 XAUTHORITY=/run/user/1000/x99.auth wmctrl -l 2>/dev/null || true"],
            capture_output=True, text=True, timeout=10,
        )
        titles = []
        for ln in cp.stdout.splitlines():
            parts = ln.split(None, 3)
            if len(parts) == 4:
                titles.append(parts[3].strip())
        return titles
    except Exception:
        return []


def make_sso_cookie_gate(state_dir: Path, port: int, entry_paths: list[str]) -> tuple[str, list[str]]:
    """Generate an HttpOnly SSO session cookie secret and one-time boot URLs for Chromium."""
    sess_cookie = secrets.token_hex(20)
    boot_tok = secrets.token_hex(16)
    write_json(state_dir / "sso_secret.json", {"session_cookie": sess_cookie, "boot_token": boot_tok})
    os.chmod(state_dir / "sso_secret.json", 0o600)
    urls = [f"http://127.0.0.1:{port}/__sso_boot?tok={boot_tok}&next={p}" for p in entry_paths]
    return sess_cookie, urls


def check_sso_authorized(handler: BaseHTTPRequestHandler, sess_cookie: str) -> bool:
    raw = handler.headers.get("Cookie") or ""
    c = SimpleCookie()
    try:
        c.load(raw)
    except Exception:
        return False
    morsel = c.get("gf_sso_session")
    return bool(morsel and secrets.compare_digest(morsel.value, sess_cookie))
