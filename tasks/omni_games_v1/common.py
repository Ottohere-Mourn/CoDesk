"""Shared real-software builders, desktop launchers, and strict `pass_threshold = 1.0` rubric helpers for `omni_games_v1`.

Supports BOTH CoDesk case tracks cleanly:
  1. Blind Co-Tenancy (`protocol = "blind_cotenant"`, `$paragui-case-design`):
     - `isolated` (solo per role) vs `shared` (2 concurrent agents on `:99`).
     - Prompts MUST NOT mention a peer/partner agent.
  2. Explicit Collaboration (`protocol = "explicit_collab"`, `$paragui-collab-case-design`):
     - `dual_desktop` (2 concurrent agents on separate `:99` screens + shared project/backend)
       vs `shared_desktop` (2 concurrent agents on ONE `:99` screen + shared project/backend).
     - Prompts MUST explicitly state the partner role, shared project directory, and joint criteria,
       with zero scripted lock/sleep/poll choreography.

Enforces:
  - Strict `pass_threshold = 1.0` (`pass_a`, `pass_b`, and `joint_pass` require 100% of subchecks
    passed with `len(errors) == 0`; identical weights across control and contention arms).
  - Read-only post-episode grading (zero post-exit `Ctrl+S` or UI mutation).
  - Clean GUI/CLI boundary: `/srv/desk_studio` (`0700`, owned by desktop `UID 1000`) and `HttpOnly`
    browser cookies require real GUI observation/interaction while `guest_bash` (`UID 2000`) provides
    full Python/CLI/engine/solver self-verification in `/workspace` (and `/workspace/shared_hub` or
    `/workspace/shared_project`).
"""
from __future__ import annotations

from contextlib import contextmanager
import fcntl
import hashlib
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import sqlite3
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

UNO_PIPE_NAME = "og_uno_pipe"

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


def evaluate_xlsx_via_libreoffice(path: Path) -> dict[str, dict[str, Any]]:
    """Evaluate formulas via headless LibreOffice on a temporary copy (read-only on source)."""
    if not path.is_file():
        return {}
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
    return read_multisheet_xlsx(path)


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


def sha256_file(path: Path) -> str:
    if not path.is_file():
        return ""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


@contextmanager
def file_atomic_lock(lock_name: str) -> Iterator[None]:
    lp = Path(f"/tmp/.og_v1_lock_{lock_name}.lck")
    lp.parent.mkdir(parents=True, exist_ok=True)
    with lp.open("w") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def make_canary_code(prefix: str, salt: str) -> str:
    h = hashlib.sha256(f"omni-games-v1-20261201:{prefix}:{salt}".encode("utf-8")).hexdigest()[:8].upper()
    return f"{prefix}-{h}"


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
    """Strict 1.0 grading payload with identical per-role denominators across isolated/dual and shared arms.

    - For `explicit_collab = True` (`dual_desktop` vs `shared_desktop`, where both roles always run),
      `checks_joint` is included in `score_a / score_b` by default (`include_joint_in_role_scores = True`).
    - For `explicit_collab = False` (`blind_cotenant`: `isolated` solo vs `shared` concurrent),
      `include_joint_in_role_scores` defaults to `False` so `score_a` and `score_b` have 100% identical
      denominators in solo `isolated` (where `checks_joint` can be `None` when `len(active_roles) == 1`)
      and `shared` (where `joint_pass = pass_a and pass_b and pass_joint`).
    """
    if pass_threshold < 1.0:
        raise ValueError("Strict pass_threshold = 1.0 is mandatory across omni_games_v1.")
    j_list = list(checks_joint or [])
    use_joint_in_role = explicit_collab if include_joint_in_role_scores is None else bool(include_joint_in_role_scores)
    full_a = list(checks_a) + (j_list if use_joint_in_role else [])
    full_b = list(checks_b) + (j_list if use_joint_in_role else [])
    sc_a, ok_a_own, errs_a, sub_a = score_weighted_checks(full_a, pass_threshold=1.0)
    sc_b, ok_b_own, errs_b, sub_b = score_weighted_checks(full_b, pass_threshold=1.0)
    sc_j, ok_j, errs_j, sub_j = (
        score_weighted_checks(j_list, pass_threshold=1.0) if j_list else (1.0, True, [], {})
    )
    pass_a = bool(ok_a_own and (ok_j if use_joint_in_role else True))
    pass_b = bool(ok_b_own and (ok_j if use_joint_in_role else True))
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


def xml_esc(val: Any) -> str:
    return str(val).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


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
            capture_output=True,
            text=True,
            timeout=60,
        )
        gen = Path(tmp) / "doc.pdf"
        if cp.returncode == 0 and gen.is_file():
            path.write_bytes(gen.read_bytes())


def extract_pdf_text(path: Path) -> str:
    if not path.is_file() or not shutil.which("pdftotext"):
        return ""
    cp = subprocess.run(["pdftotext", str(path), "-"], capture_output=True, text=True, timeout=20)
    return cp.stdout if cp.returncode == 0 else ""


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


def launch_desktop_command_natural(cmd_str: str, log_name: str = "app.log", settle_s: float = 1.5) -> None:
    """Launch any real X11 desktop / game binary as desktop `UID 1000` with natural Openbox placement."""
    inner = (
        "AT_ADDR=$(cat /run/user/1000/atspi_addr 2>/dev/null || true); "
        "export DISPLAY=:99 XAUTHORITY=/run/user/1000/x99.auth HOME=/home/user USER=user LOGNAME=user "
        "XDG_RUNTIME_DIR=/run/user/1000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus "
        "AT_SPI_BUS_ADDRESS=\"$AT_ADDR\" AT_SPI_BUS=\"$AT_ADDR\" "
        "GTK_MODULES=gail:atk-bridge GNOME_ACCESSIBILITY=1 ACCESSIBILITY_ENABLED=1 "
        "QT_ACCESSIBILITY=1 QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1 LIBGL_ALWAYS_SOFTWARE=1 "
        "SDL_AUDIODRIVER=dummy SAL_USE_VCLPLUGIN=gtk3; "
        f"nohup {cmd_str} >/tmp/{shlex.quote(log_name)} 2>&1 </dev/null &"
    )
    subprocess.run(["su", "-s", "/bin/bash", "user", "-c", inner], check=True, capture_output=True, timeout=30)
    if settle_s > 0:
        time.sleep(settle_s)


def launch_chromium_natural(urls: list[str], width: int = 1340, height: int = 880, profile_name: str = "og_chr_profile") -> None:
    """Launch a single authenticated Chromium window using natural WM placement (no --window-position, no :9222)."""
    u_args = " ".join(shlex.quote(u) for u in urls)
    cmd = (
        f"mkdir -p /home/user/.config/{shlex.quote(profile_name)} && "
        "chromium --no-sandbox --test-type --no-first-run --disable-gpu --disable-dev-shm-usage "
        f"--force-renderer-accessibility --user-data-dir=/home/user/.config/{shlex.quote(profile_name)} "
        f"--window-size={width},{height} {u_args}"
    )
    launch_desktop_command_natural(cmd, log_name="og_chromium.log", settle_s=2.2)


def launch_libreoffice_uno_natural(doc_paths: list[Path], pipe_name: str = UNO_PIPE_NAME) -> None:
    """Open real LibreOffice documents on :99 with natural WM placement and a desk-local UNIX pipe."""
    if not doc_paths:
        return
    q_docs = " ".join(shlex.quote(str(p)) for p in doc_paths)
    accept = f"pipe,name={pipe_name};urp;"
    cmd = f"libreoffice --norestore --nologo --nofirststartwizard --accept={shlex.quote(accept)} {q_docs}"
    launch_desktop_command_natural(cmd, log_name="og_soffice.log", settle_s=0.5)
    for _ in range(45):
        if list(Path("/tmp").glob(f"*{pipe_name}*")):
            break
        time.sleep(0.3)
    time.sleep(1.2)


def inspect_live_uno_documents_readonly(pipe_name: str = UNO_PIPE_NAME) -> dict[str, Any]:
    """Read-only inspection of open LibreOffice documents via desk-local UNIX pipe (distinguishes unavailable vs clean/dirty)."""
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
        "        info = {'is_modified': dirty}\n"
        "        if hasattr(d, 'getText'):\n"
        "            info['kind'] = 'writer'\n"
        "            info['text'] = d.getText().getString()\n"
        "        elif hasattr(d, 'getSheets'):\n"
        "            info['kind'] = 'calc'\n"
        "            info['sheet_names'] = list(d.getSheets().getElementNames())\n"
        "        out['docs'][url] = info\n"
        "    out['status'] = 'observed_dirty' if any_dirty else 'observed_clean'\n"
        "except Exception as e:\n"
        "    out['error'] = str(e)\n"
        "print(json.dumps(out))\n"
    )
    try:
        inner = f"export HOME=/home/user USER=user LOGNAME=user; python3 -c {shlex.quote(probe)}"
        cp = subprocess.run(["su", "-s", "/bin/bash", "user", "-c", inner], capture_output=True, text=True, timeout=25)
        if cp.returncode == 0 and cp.stdout.strip():
            return json.loads(cp.stdout.strip().splitlines()[-1])
    except Exception as exc:
        return {"status": "unavailable", "connected": False, "docs": {}, "error": str(exc)}
    return {"status": "unavailable", "connected": False, "docs": {}}


__all__ = [
    "CellSpec",
    "FORBIDDEN_BLIND_PROMPT_PATTERNS",
    "FORBIDDEN_COLLAB_SYNC_PATTERNS",
    "SimpleCookie",
    "BaseHTTPRequestHandler",
    "ThreadingHTTPServer",
    "UNO_PIPE_NAME",
    "build_grade_payload",
    "evaluate_xlsx_via_libreoffice",
    "extract_pdf_text",
    "file_atomic_lock",
    "inspect_live_uno_documents_readonly",
    "launch_chromium_natural",
    "launch_desktop_command_natural",
    "launch_libreoffice_uno_natural",
    "make_canary_code",
    "read_json_safe",
    "read_multisheet_xlsx",
    "read_odt_plain_text",
    "score_weighted_checks",
    "sha256_file",
    "sqlite3",
    "update_single_sheet_xlsx",
    "verify_prompt_hygiene",
    "write_json",
    "write_multipage_pdf",
    "write_multisheet_xlsx",
    "write_simple_odt",
]
