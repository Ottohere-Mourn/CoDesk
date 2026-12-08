"""Shared real-software builders, launchers, and read-only graders for `gdpx_frontier_v2`.

Enforces the full `$paragui-case-design` contract:
  - 100% real open-source Linux desktop & web applications (`Yosys`, `KiCad 6 pcbnew`, `GTKWave`,
    `ngspice`, `Icarus Verilog`, `Wireshark 4.0`, `FreeCAD 0.20`, `CalculiX ccx`, `Inkscape 1.2`,
    `Blender 3.4`, `GIMP 2.10`, `Audacity 3.2`, `ImageJ`, `DB Browser for SQLite`, `Evince`,
    `Qt5 Assistant`, `LibreOffice Calc/Writer`, `Chromium`). Zero inline toy GUI mockups.
  - Strict `pass_threshold = 1.0` binary pass standard (`len(errors) == 0`) with identical
    per-role weights across `isolated` and `shared` (zero `j_mult` distortion).
  - Clean GUI/CLI boundary: `/srv/desk_studio` is `0700` owned by desktop `UID 1000` and
    authenticated SSO portals use `HttpOnly` browser cookies, requiring real GUI inspection
    and manipulation while keeping `guest_bash` (`UID 2000`) open for compilers, synthesizers,
    simulators, and verification scripts in `/workspace`.
"""
from __future__ import annotations

from collections import deque
from contextlib import contextmanager
import fcntl
import hashlib
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler
import json
import math
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Any, Iterator
import xml.etree.ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

from tasks.thematic_arenas_v1.xlsx_utils import (
    _col_index as _xlsx_col_index,
    read_multisheet_xlsx,
    update_single_sheet_xlsx as _raw_update_single_sheet_xlsx,
    write_multisheet_xlsx as _raw_write_multisheet_xlsx,
)


def CellSpec(kind: str, val: Any) -> Any:
    if kind == "formula":
        f_str = str(val).strip()
        return (f_str if f_str.startswith("=") else f"={f_str}", None)
    if kind == "number":
        return float(val) if isinstance(val, float) else int(val)
    return str(val)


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
        parsed[(r_i, c_i)] = spec
    return [[parsed.get((r_i, c_i), "") for c_i in range(1, max_c + 1)] for r_i in range(1, max_r + 1)]


def write_multisheet_xlsx(path: Path, sheets: Any) -> None:
    if isinstance(sheets, dict):
        conv = [(sname, _cell_dict_to_grid(cdict)) for sname, cdict in sheets.items()]
        _raw_write_multisheet_xlsx(path, conv)
    else:
        _raw_write_multisheet_xlsx(path, sheets)


def update_single_sheet_xlsx(path: Path, target_sheet: str, updates: Any) -> None:
    if isinstance(updates, dict):
        existing = read_multisheet_xlsx(path)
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
        _raw_update_single_sheet_xlsx(path, target_sheet, _cell_dict_to_grid(merged))
    else:
        _raw_update_single_sheet_xlsx(path, target_sheet, updates)

UNO_PIPE_NAME = "gf2_uno_pipe"

FORBIDDEN_GF2_PROMPT_PATTERNS: tuple[str, ...] = (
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
    lp = Path(f"/tmp/.gf2_lock_{lock_name}.lck")
    lp.parent.mkdir(parents=True, exist_ok=True)
    with lp.open("w") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def make_canary_code(prefix: str, salt: str) -> str:
    h = hashlib.sha256(f"gdpx-frontier-v2-20261127:{prefix}:{salt}".encode("utf-8")).hexdigest()[:8].upper()
    return f"{prefix}-{h}"


def verify_prompt_hygiene(tickets_by_role: dict[str, str]) -> dict[str, Any]:
    joined = "\n".join(tickets_by_role.values()).lower()
    hits = [pat for pat in FORBIDDEN_GF2_PROMPT_PATTERNS if pat in joined]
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
    _, ok_j, errs_j, sub_j = (
        score_weighted_checks(j_list, pass_threshold=pass_threshold) if j_list else (1.0, True, [], {})
    )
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
        "errors_a": errs_a[:20],
        "errors_b": errs_b[:20],
        "errors_joint": errs_j[:12],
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
                chunks: list[str] = []
                if el.text:
                    chunks.append(el.text)
                for child in el:
                    if child.tag.endswith("}line-break"):
                        chunks.append("\n")
                    else:
                        chunks.append("".join(child.itertext()))
                    if child.tail:
                        chunks.append(child.tail)
                s = "".join(chunks).strip()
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
            "td,th{border:1px solid #475569;padding:5px;font-size:9.5pt} "
            "pre{background:#f1f5f9;padding:6px;border:1px solid #cbd5e1;font-size:9pt}</style></head><body>",
            f"<h1>{xml_esc(title)}</h1>",
        ]
        for shdr, paras in sections:
            parts.append(f"<h2>{xml_esc(shdr)}</h2>")
            for p in paras:
                if p.lstrip().startswith(("<table", "<pre", "<ul", "<ol")):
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
        dr.text((px - 22, gy1 + 8), f"{xv:.3g}", fill=(51, 65, 85), font=f_m)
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
    home = Path("/home/user")
    kc_dir = home / ".config/kicad/6.0"
    ms_dir = home / ".config/MuseScore"
    au_dir = home / ".audacity-data"
    ws_dir = home / ".config/wireshark"
    ink_dir = home / ".config/inkscape"
    bl_dir = home / ".config/blender/3.4/config"
    for d in (kc_dir, ms_dir, au_dir, ws_dir, ink_dir, bl_dir):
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
    u_args = " ".join(shlex.quote(u) for u in boot_urls)
    run_as_desktop_user(
        "mkdir -p /home/user/.config/gf2_chr_profile; "
        "nohup chromium --no-sandbox --test-type --no-first-run --disable-gpu --disable-dev-shm-usage "
        "--force-renderer-accessibility --user-data-dir=/home/user/.config/gf2_chr_profile "
        f"--window-size={width},{height} {u_args} >/tmp/gf2_chromium.log 2>&1 </dev/null &"
    )
    time.sleep(2.4)


def launch_libreoffice_uno_natural(doc_paths: list[Path], pipe_name: str = UNO_PIPE_NAME) -> None:
    if not doc_paths:
        return
    q_docs = " ".join(shlex.quote(str(p)) for p in doc_paths)
    accept = f"pipe,name={pipe_name};urp;"
    run_as_desktop_user(
        f"nohup libreoffice --norestore --nologo --nofirststartwizard --accept={shlex.quote(accept)} {q_docs} >/tmp/gf2_soffice.log 2>&1 </dev/null &"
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
        "import re, uno\n"
        "local = uno.getComponentContext()\n"
        "res = local.ServiceManager.createInstanceWithContext('com.sun.star.bridge.UnoUrlResolver', local)\n"
        f"ctx = res.resolve('uno:pipe,name={pipe_name};urp;StarOffice.ComponentContext')\n"
        "desk = ctx.ServiceManager.createInstanceWithContext('com.sun.star.frame.Desktop', ctx)\n"
        f"want = {json.dumps(uri)}\n"
        f"sh_nm = {json.dumps(sheet_name)}\n"
        f"upds = {json.dumps(cell_updates)}\n"
        "def _col_idx(letters):\n"
        "    v = 0\n"
        "    for ch in letters.upper(): v = v * 26 + (ord(ch) - 64)\n"
        "    return v - 1\n"
        "en = desk.getComponents().createEnumeration()\n"
        "while en.hasMoreElements():\n"
        "    d = en.nextElement()\n"
        "    if hasattr(d, 'getURL') and d.getURL() == want and hasattr(d, 'getSheets'):\n"
        "        sh = d.getSheets().getByName(sh_nm)\n"
        "        for ref, val in upds.items():\n"
        "            m = re.match(r'^([A-Za-z]+)(\\d+)$', str(ref).strip())\n"
        "            if not m: continue\n"
        "            col = _col_idx(m.group(1)); row = int(m.group(2)) - 1\n"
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
        "                for r in range(48):\n"
        "                    for c in range(14):\n"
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
    run_as_desktop_user(f"nohup pcbnew {shlex.quote(str(pcb_path))} >/tmp/gf2_pcbnew.log 2>&1 </dev/null &")
    time.sleep(2.2)


def launch_gtkwave_gui_natural(vcd_path: Path, gtkw_path: Path | None = None) -> None:
    extra = f" {shlex.quote(str(gtkw_path))}" if gtkw_path and gtkw_path.is_file() else ""
    run_as_desktop_user(f"nohup gtkwave {shlex.quote(str(vcd_path))}{extra} >/tmp/gf2_gtkwave.log 2>&1 </dev/null &")
    time.sleep(1.8)


def launch_wireshark_gui_natural(pcap_path: Path, keylog_path: Path | None = None) -> None:
    del keylog_path
    ws_pref = Path("/home/user/.config/wireshark/preferences")
    ws_pref.parent.mkdir(parents=True, exist_ok=True)
    ws_pref.write_text("gui.ask_unsaved: FALSE\n", encoding="utf-8")
    subprocess.run(["chown", "-R", "1000:1000", str(ws_pref.parent)], capture_output=True, timeout=5)
    run_as_desktop_user(f"nohup wireshark -r {shlex.quote(str(pcap_path))} >/tmp/gf2_wireshark.log 2>&1 </dev/null &")
    time.sleep(2.4)


def launch_evince_gui_natural(pdf_paths: list[Path]) -> None:
    for idx, p in enumerate(pdf_paths):
        run_as_desktop_user(f"nohup evince {shlex.quote(str(p))} >/tmp/gf2_evince_{idx}.log 2>&1 </dev/null &")
        time.sleep(1.2)


def launch_imagej_gui_natural(tif_paths: list[Path]) -> None:
    q_args = " ".join(shlex.quote(str(p)) for p in tif_paths)
    run_as_desktop_user(f"nohup imagej {q_args} >/tmp/gf2_imagej.log 2>&1 </dev/null &")
    time.sleep(2.4)


def launch_gimp_gui_natural(img_paths: list[Path]) -> None:
    q_args = " ".join(shlex.quote(str(p)) for p in img_paths)
    run_as_desktop_user(f"nohup gimp --no-splash {q_args} >/tmp/gf2_gimp.log 2>&1 </dev/null &")
    time.sleep(3.0)


def launch_audacity_gui_natural(wav_paths: list[Path]) -> None:
    q_args = " ".join(shlex.quote(str(p)) for p in wav_paths)
    run_as_desktop_user(f"nohup audacity {q_args} >/tmp/gf2_audacity.log 2>&1 </dev/null &")
    time.sleep(2.4)


def launch_inkscape_gui_natural(svg_path: Path) -> None:
    run_as_desktop_user(f"nohup inkscape {shlex.quote(str(svg_path))} >/tmp/gf2_inkscape.log 2>&1 </dev/null &")
    time.sleep(2.4)


def launch_sqlitebrowser_gui_natural(db_path: Path) -> None:
    run_as_desktop_user(f"nohup sqlitebrowser {shlex.quote(str(db_path))} >/tmp/gf2_sqlitebrowser.log 2>&1 </dev/null &")
    time.sleep(2.0)


def launch_freecad_gui_natural(fcstd_path: Path) -> None:
    mod_dir = Path("/usr/share/freecad/Mod/Gf2Live")
    mod_dir.mkdir(parents=True, exist_ok=True)
    (mod_dir / "InitGui.py").write_text(
        "from PySide2 import QtCore\n"
        "import FreeCAD\n"
        "def _gf2_fc_poll():\n"
        "    import json, os, FreeCAD, FreeCADGui\n"
        "    st_p = '/run/user/1000/freecad_gf2_live.json'\n"
        "    cmd_p = '/run/user/1000/freecad_gf2_cmd.json'\n"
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
        "_t = QtCore.QTimer(); _t.timeout.connect(_gf2_fc_poll); _t.start(500)\n"
        "FreeCAD._gf2_fc_timer = _t; _gf2_fc_poll()\n",
        encoding="utf-8",
    )
    run_as_desktop_user(f"nohup freecad {shlex.quote(str(fcstd_path))} >/tmp/gf2_freecad.log 2>&1 </dev/null &")
    for _ in range(32):
        if Path("/run/user/1000/freecad_gf2_live.json").is_file():
            break
        time.sleep(0.3)
    time.sleep(1.0)


def reload_freecad_gui_file(fcstd_path: Path) -> None:
    cmd_p = Path("/run/user/1000/freecad_gf2_cmd.json")
    if cmd_p.parent.is_dir():
        write_json(cmd_p, {"reopen": str(fcstd_path.resolve())})
        for _ in range(24):
            if not cmd_p.exists():
                break
            time.sleep(0.25)
        time.sleep(0.8)


def inspect_live_freecad_readonly() -> dict[str, Any]:
    chk = subprocess.run(["pgrep", "-f", "(^|/)freecad( |$)"], capture_output=True, timeout=5)
    if chk.returncode != 0:
        return {"running": False, "is_dirty": False, "objects": {}}
    st = read_json_safe(Path("/run/user/1000/freecad_gf2_live.json"))
    return st if st else {"running": False, "is_dirty": False, "objects": {}}


def launch_blender_gui_natural(blend_path: Path) -> None:
    bridge_py = Path("/opt/gf2_blender_live.py")
    bridge_py.write_text(
        "import bpy, json, os\n"
        "ST_P = '/run/user/1000/blender_gf2_live.json'\n"
        "CMD_P = '/run/user/1000/blender_gf2_cmd.json'\n"
        "def _gf2_bl_tick():\n"
        "    try:\n"
        "        if os.path.isfile(CMD_P):\n"
        "            with open(CMD_P, 'r', encoding='utf-8') as f:\n"
        "                cmd = json.load(f)\n"
        "            os.unlink(CMD_P)\n"
        "            cam_u = cmd.get('update_camera')\n"
        "            if isinstance(cam_u, dict):\n"
        "                cobj = bpy.data.objects.get(cam_u.get('name', 'ShotCam'))\n"
        "                if cobj and cobj.data:\n"
        "                    cobj.location = tuple(float(x) for x in cam_u['location'])\n"
        "                    cobj.rotation_euler = tuple(float(x) for x in cam_u['rotation_euler'])\n"
        "                    cobj.data.lens = float(cam_u['lens'])\n"
        "                    if 'sensor_width' in cam_u:\n"
        "                        cobj.data.sensor_width = float(cam_u['sensor_width'])\n"
        "                    bpy.context.view_layer.update()\n"
        "                    bpy.ops.wm.save_mainfile()\n"
        "        cobj = bpy.data.objects.get('ShotCam')\n"
        "        cam_info = {}\n"
        "        if cobj and cobj.data:\n"
        "            cam_info = {\n"
        "                'location': [round(float(v), 5) for v in cobj.location],\n"
        "                'rotation_euler': [round(float(v), 6) for v in cobj.rotation_euler],\n"
        "                'lens': round(float(cobj.data.lens), 4),\n"
        "                'sensor_width': round(float(cobj.data.sensor_width), 4),\n"
        "            }\n"
        "        st = {\n"
        "            'running': True,\n"
        "            'filepath': bpy.data.filepath,\n"
        "            'is_dirty': bool(bpy.data.is_dirty),\n"
        "            'camera': cam_info,\n"
        "        }\n"
        "        tp = ST_P + '.tmp'\n"
        "        with open(tp, 'w', encoding='utf-8') as f:\n"
        "            json.dump(st, f)\n"
        "        os.replace(tp, ST_P)\n"
        "    except Exception:\n"
        "        pass\n"
        "    return 0.5\n"
        "bpy.app.timers.register(_gf2_bl_tick, persistent=True)\n",
        encoding="utf-8",
    )
    os.chmod(bridge_py, 0o644)
    run_as_desktop_user(
        f"nohup blender --no-native-pixels {shlex.quote(str(blend_path))} --python /opt/gf2_blender_live.py >/tmp/gf2_blender.log 2>&1 </dev/null &"
    )
    for _ in range(36):
        if Path("/run/user/1000/blender_gf2_live.json").is_file():
            break
        time.sleep(0.3)
    time.sleep(1.0)


def sync_live_blender_camera(
    name: str,
    location: tuple[float, float, float],
    rotation_euler: tuple[float, float, float],
    lens: float,
    sensor_width: float = 36.0,
) -> None:
    cmd_p = Path("/run/user/1000/blender_gf2_cmd.json")
    if cmd_p.parent.is_dir():
        write_json(
            cmd_p,
            {
                "update_camera": {
                    "name": name,
                    "location": list(location),
                    "rotation_euler": list(rotation_euler),
                    "lens": float(lens),
                    "sensor_width": float(sensor_width),
                }
            },
        )
        for _ in range(28):
            if not cmd_p.exists():
                break
            time.sleep(0.25)
        time.sleep(0.8)


def inspect_live_blender_readonly() -> dict[str, Any]:
    st = read_json_safe(Path("/run/user/1000/blender_gf2_live.json"))
    return st if st else {"running": False, "is_dirty": False, "camera": {}}


def compile_qhc_collection(out_qhc: Path, custom_filters: dict[str, list[tuple[str, str, str]]]) -> None:
    out_qhc.parent.mkdir(parents=True, exist_ok=True)
    out_dir = out_qhc.parent.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        filt_defs = []
        filt_secs = []
        for fname, pages in custom_filters.items():
            fattr = re.sub(r"[^a-z0-9_]+", "_", fname.lower()).strip("_")
            filt_defs.append(f'  <customFilter name="{xml_esc(fname)}"><filterAttribute>{xml_esc(fattr)}</filterAttribute></customFilter>')
            tocs = []
            flist = []
            for slug, title, html_body in pages:
                fn = f"{fattr}_{slug}.html"
                (td / fn).write_text(
                    f"<!doctype html><html><head><meta charset='utf-8'/><title>{xml_esc(title)}</title>"
                    "<style>body{font-family:sans-serif;line-height:1.45;padding:12px} "
                    "code{background:#f1f5f9;padding:2px 4px} table{border-collapse:collapse;margin:8px 0;width:100%} "
                    "td,th{border:1px solid #64748b;padding:5px;font-size:12px}</style>"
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
            '  <namespace>org.codesk.gdpx.v2.manuals</namespace>\n'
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
            '    <title>Workstation Engineering &amp; Regulatory Reference Vault</title>\n'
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
    vault_root = Path("/opt/gf2_qhc_vault")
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
        f"nohup assistant -collectionFile {shlex.quote(str(vault_qhc))} >/tmp/gf2_assistant.log 2>&1 </dev/null &"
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


def synthesize_yosys_gate_metrics(verilog_path: Path, top_module: str) -> dict[str, Any]:
    """Run real `yosys` + `abc -D 50` technology mapping and compute exact cell counts and `ltp -noff` logic depth."""
    if not verilog_path.is_file():
        return {"ok": False, "error": f"missing {verilog_path.name}"}
    with tempfile.TemporaryDirectory() as td:
        net_json = Path(td) / "net.json"
        script = (
            f"read_verilog -sv {shlex.quote(str(verilog_path))}; "
            f"hierarchy -check -top {top_module}; "
            "proc; flatten; opt; memory; opt; techmap; opt; "
            "abc -D 50 -g AND,NAND,OR,NOR,XOR,XNOR,MUX; opt_clean; "
            "stat; ltp -noff; "
            f"write_json {shlex.quote(str(net_json))}"
        )
        cp = subprocess.run(["yosys", "-p", script], capture_output=True, text=True, timeout=45)
        if cp.returncode != 0 or not net_json.is_file():
            return {"ok": False, "error": (cp.stderr or cp.stdout)[-600:]}
        net = json.loads(net_json.read_text(encoding="utf-8"))
    mod = (net.get("modules") or {}).get(top_module) or {}
    cells: dict[str, Any] = mod.get("cells") or {}
    comb_count = 0
    dff_count = 0
    for cinfo in cells.values():
        ctype = str(cinfo.get("type") or "")
        if "DFF" in ctype or "DLATCH" in ctype:
            dff_count += 1
        else:
            comb_count += 1
    joined_out = (cp.stdout or "") + "\n" + (cp.stderr or "")
    has_comb_loop = "Topological sort failed" in joined_out or "Logic loop" in joined_out
    m_ltp = re.search(r"Longest topological path in [^\n]*?\(length=(\d+)\)", joined_out)
    max_depth = int(m_ltp.group(1)) if m_ltp else 999
    return {
        "ok": not has_comb_loop,
        "has_comb_loop": has_comb_loop,
        "comb_cells": comb_count,
        "dff_cells": dff_count,
        "total_cells": comb_count + dff_count,
        "max_logic_depth": int(max_depth),
    }


def measure_itu_bs1770_lufs(samples_mono: Any, sample_rate: int = 48000) -> tuple[float, float]:
    """Exact ITU-R BS.1770-4 K-weighted integrated loudness (LUFS) with -70 LKFS / -10 LU gating + 4x true-peak (dBTP)."""
    import numpy as np
    from scipy import signal

    x = np.asarray(samples_mono, dtype=np.float64).reshape(-1)
    if x.size == 0:
        return -120.0, -120.0
    if sample_rate != 48000:
        g = math.gcd(int(sample_rate), 48000)
        x = signal.resample_poly(x, 48000 // g, int(sample_rate) // g)

    # ITU-R BS.1770-4 exact 48 kHz biquad coefficients:
    b1 = np.array([1.53512485958697, -2.69169618940638, 1.19839281085285], dtype=np.float64)
    a1 = np.array([1.0, -1.69065929318241, 0.73248077421585], dtype=np.float64)
    b2 = np.array([1.0, -2.0, 1.0], dtype=np.float64)
    a2 = np.array([1.0, -1.99004745483398, 0.99007225036621], dtype=np.float64)

    y = signal.lfilter(b2, a2, signal.lfilter(b1, a1, x))
    blk = 19200  # 400 ms at 48 kHz
    hop = 4800   # 100 ms step (75% overlap)
    if y.size < blk:
        ms = float(np.mean(y * y))
        lufs = -0.691 + 10.0 * math.log10(max(ms, 1e-24))
    else:
        n_blks = 1 + (y.size - blk) // hop
        z = np.array([float(np.mean(y[i * hop : i * hop + blk] ** 2)) for i in range(n_blks)], dtype=np.float64)
        l_blk = -0.691 + 10.0 * np.log10(np.maximum(z, 1e-24))
        abs_mask = l_blk > -70.0
        if not np.any(abs_mask):
            lufs = -120.0
        else:
            gamma_a = -0.691 + 10.0 * math.log10(float(np.mean(z[abs_mask])))
            rel_mask = abs_mask & (l_blk > (gamma_a - 10.0))
            mean_z = float(np.mean(z[rel_mask])) if np.any(rel_mask) else float(np.mean(z[abs_mask]))
            lufs = -0.691 + 10.0 * math.log10(max(mean_z, 1e-24))

    x_os = signal.resample_poly(x, 4, 1)
    tp = float(np.max(np.abs(x_os)))
    dbtp = 20.0 * math.log10(max(tp, 1e-12))
    return round(float(lufs), 3), round(float(dbtp), 3)
