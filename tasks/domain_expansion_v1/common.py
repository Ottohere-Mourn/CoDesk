"""Shared real-software builders, launchers, and read-only graders for `domain_expansion_v1` (`DE-01..DE-15`).

Enforces the full `$paragui-case-design` contract across 5 newly covered professional domains:
  1. Computational Life Sciences: `PyMOL 2.5`, `IGV 2.16`, `Jalview 2.11`, `Cytoscape 3.10`,
     `3D Slicer 5.12`, `AMIDE`, `ImageJ`, `AutoDock Vina`, `OpenBabel`, `samtools`, `bcftools`, `bedtools`.
  2. Robotics & Simulation: `ROS` (`roscore`, `rosparam`, `rosbag`, `tf2`), `RViz`, `CoppeliaSim 4.7`, `FreeCAD`.
  3. Scientific Statistics & Social Science: `RStudio Desktop`, `LabPlot 2.9`, `Gephi 0.10`, `JupyterLab 4`, `RKWard`.
  4. Games & Interactive (`WeaveBench` GAM): `Godot 3 Editor` (`godot3 -e` + headless `godot3-server`), `Tiled 1.8`.
  5. Publishing & Video Post-Production: `Scribus 1.5.8`, `Kdenlive 22.12`, `Shotcut 22.12`, `Krita 5.1`, `TeXstudio 4.3`.

Isolation & Grading Guarantees:
  - `/srv/studio_project` (`STUDIO_DIR`) is owned by desktop `UID 1000` (`rw` in `:99` GUI apps) and mounted
    `:ro` in `guest_bash` (`UID 2000`), requiring real GUI manipulation while preserving CLI read-only self-checks.
  - `/srv/desk_vault` (`VAULT_DIR`) is `0700` owned by desktop `UID 1000` (unmounted in `guest_bash`), holding
    live GUI-viewed exhibits (indexed BAMs, medical volumes, orthologous alignments, telemetry SQLite vaults).
  - Strict `pass_threshold = 1.0` (`len(errors) == 0`) with identical per-role weights in `isolated` and `shared`,
    and 100% read-only post-episode grading (zero post-exit `Ctrl+S` injection).
"""
from __future__ import annotations

from contextlib import contextmanager
import fcntl
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import struct
import subprocess
import tempfile
import threading
import time
from typing import Any, Iterator
import wave
import xml.etree.ElementTree as ET
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from tasks.thematic_arenas_v1.xlsx_utils import (
    _col_index as _xlsx_col_index,
    read_multisheet_xlsx,
    update_single_sheet_xlsx as _raw_update_single_sheet_xlsx,
    write_multisheet_xlsx as _raw_write_multisheet_xlsx,
)

STUDIO_DIR = Path("/srv/studio_project")
VAULT_DIR = Path("/srv/desk_vault")
UNO_PIPE_NAME = "de1_uno_pipe"

FORBIDDEN_DE_PROMPT_PATTERNS: tuple[str, ...] = (
    "other agent",
    "another agent",
    "peer agent",
    "preserving peer",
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
    lp = Path(f"/tmp/.de1_lock_{lock_name}.lck")
    lp.parent.mkdir(parents=True, exist_ok=True)
    with lp.open("w") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def make_canary_code(prefix: str, salt: str) -> str:
    h = hashlib.sha256(f"de1-20261203:{prefix}:{salt}".encode("utf-8")).hexdigest()[:8].upper()
    return f"{prefix}-{h}"


def verify_prompt_hygiene(tickets_by_role: dict[str, str]) -> dict[str, Any]:
    joined = "\n".join(tickets_by_role.values()).lower()
    hits = [pat for pat in FORBIDDEN_DE_PROMPT_PATTERNS if pat in joined]
    return {"ok": len(hits) == 0, "forbidden_hits": hits}


def is_committed_status(val: Any) -> bool:
    s = str(val or "").strip().upper()
    if not s or s in {"PENDING", "PDR_PENDING", "TBD", "DRAFT", "UNSET", "NA", "N/A", "NONE"}:
        return False
    return s in {"COMMITTED", "APPROVED", "VERIFIED", "CONFIRMED", "SIGNED", "FINAL", "ACTIVE", "LOCKED", "OK"}


def score_weighted_checks(
    checks: list[tuple[str, bool, float, str]],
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
    passed = len(errs) == 0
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
    assert pass_threshold >= 0.999, "Strict pass_threshold=1.0 is required"
    j_list = list(checks_joint or [])
    full_a = list(checks_a) + j_list
    full_b = list(checks_b) + j_list
    sc_a, ok_a_own, errs_a, sub_a = score_weighted_checks(full_a)
    sc_b, ok_b_own, errs_b, sub_b = score_weighted_checks(full_b)
    _, ok_j, errs_j, sub_j = score_weighted_checks(j_list) if j_list else (1.0, True, [], {})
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


def _xml_esc(val: str) -> str:
    return str(val).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def write_multipage_sop_pdf(path: Path, title: str, sections: list[tuple[str, list[str]]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        u_dir = Path(tmp) / "lo_pdf"
        hp = Path(tmp) / "sop.html"
        parts = [
            "<!doctype html><html><head><meta charset='utf-8'/>"
            "<style>body{font-family:Liberation Sans,sans-serif;font-size:10.5pt;line-height:1.38} "
            "h1{font-size:15pt;border-bottom:1px solid #333} h2{font-size:12pt;margin-top:13px} "
            "code{font-family:Liberation Mono,monospace;background:#f1f5f9;padding:1px 3px}</style></head><body>",
            f"<h1>{_xml_esc(title)}</h1>",
        ]
        for shdr, paras in sections:
            parts.append(f"<h2>{_xml_esc(shdr)}</h2>")
            for p in paras:
                parts.append(f"<p>{_xml_esc(p)}</p>")
        parts.append("</body></html>")
        hp.write_text("\n".join(parts) + "\n", encoding="utf-8")
        cp = subprocess.run(
            ["libreoffice", f"-env:UserInstallation=file://{u_dir}", "--headless", "--convert-to", "pdf", "--outdir", str(tmp), str(hp)],
            capture_output=True, text=True, timeout=45,
        )
        gen = Path(tmp) / "sop.pdf"
        if cp.returncode == 0 and gen.is_file():
            path.write_bytes(gen.read_bytes())


def render_engineering_drawing_png(
    path: Path,
    header: str,
    callouts: list[str],
    *,
    diagram_boxes: list[tuple[tuple[int, int, int, int], str, tuple[int, int, int]]] | None = None,
    stamp_text: str = "CONTROLLED SPECIFICATION REV-D",
) -> None:
    from PIL import Image, ImageDraw, ImageFont
    path.parent.mkdir(parents=True, exist_ok=True)
    diag_h = 220 if diagram_boxes else 0
    w, h = 1280, max(580, 175 + diag_h + 36 * len(callouts))
    img = Image.new("RGB", (w, h), (248, 247, 242))
    dr = ImageDraw.Draw(img)
    try:
        f_hdr = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 20)
        f_bdy = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 15)
        f_lbl = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 14)
    except Exception:
        f_hdr = f_bdy = f_lbl = ImageFont.load_default()
    dr.rectangle([20, 18, w - 20, h - 18], outline=(48, 56, 68), width=2)
    dr.rectangle([20, 18, w - 20, 68], fill=(25, 38, 58))
    dr.text((38, 32), header, fill=(244, 248, 255), font=f_hdr)
    y = 84
    if diagram_boxes:
        dr.rectangle([38, y, w - 38, y + 200], fill=(238, 242, 247), outline=(120, 134, 152), width=1)
        for (bx1, by1, bx2, by2), btxt, col in diagram_boxes:
            dr.rectangle([38 + bx1, y + by1, 38 + bx2, y + by2], fill=col, outline=(30, 41, 59), width=2)
            dr.text((46 + bx1, y + by1 + 10), btxt, fill=(15, 23, 42), font=f_lbl)
        y += 218
    for ln in callouts:
        dr.text((40, y), ln, fill=(20, 24, 32), font=f_bdy)
        y += 34
    dr.rectangle([w - 410, h - 64, w - 36, h - 30], outline=(168, 34, 34), width=2)
    dr.text((w - 396, h - 55), stamp_text, fill=(168, 34, 34), font=f_lbl)
    img.save(path, format="PNG")


def stage_studio_seed(seed_dir: Path, rel_paths: list[str] | None = None) -> Path:
    """Copy seed tree or selected relative paths into `/srv/studio_project` (`rw` for UID 1000, `:ro` for UID 2000)."""
    STUDIO_DIR.mkdir(parents=True, exist_ok=True)
    if rel_paths is None:
        if seed_dir.is_dir():
            for src in seed_dir.rglob("*"):
                rel = src.relative_to(seed_dir)
                dst = STUDIO_DIR / rel
                if src.is_dir():
                    dst.mkdir(parents=True, exist_ok=True)
                else:
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, dst)
    else:
        for rp in rel_paths:
            src = seed_dir / rp
            dst = STUDIO_DIR / rp
            if src.is_dir():
                shutil.copytree(src, dst, dirs_exist_ok=True)
            elif src.is_file():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
    subprocess.run(["chown", "-R", "1000:1000", str(STUDIO_DIR)], check=True, capture_output=True, timeout=15)
    subprocess.run(["chmod", "-R", "u+rwX,go+rX", str(STUDIO_DIR)], check=True, capture_output=True, timeout=15)
    return STUDIO_DIR


def stage_vault_seed(vault_seed_dir: Path) -> Path:
    """Move GUI-only exhibits into `0700 /srv/desk_vault` (owned by UID 1000, unreadable by CLI UID 2000) and remove seed."""
    VAULT_DIR.mkdir(parents=True, exist_ok=True)
    if vault_seed_dir.is_dir():
        for src in vault_seed_dir.rglob("*"):
            rel = src.relative_to(vault_seed_dir)
            dst = VAULT_DIR / rel
            if src.is_dir():
                dst.mkdir(parents=True, exist_ok=True)
            else:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
        shutil.rmtree(vault_seed_dir, ignore_errors=True)
    subprocess.run(["chown", "-R", "1000:1000", str(VAULT_DIR)], check=True, capture_output=True, timeout=15)
    subprocess.run(["chmod", "-R", "u+rwX,go-rwx", str(VAULT_DIR)], check=True, capture_output=True, timeout=15)
    os.chmod(VAULT_DIR, 0o700)
    return VAULT_DIR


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


def read_odf_all_text(path: Path) -> str:
    if not path.is_file():
        return ""
    try:
        with ZipFile(path, "r") as zf:
            root = ET.fromstring(zf.read("content.xml"))
        return "\n".join(s.strip() for s in root.itertext() if s and s.strip())
    except Exception:
        return ""


def write_simple_odt(path: Path, title: str, paragraphs: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        u_dir = Path(tmp) / "lo_odt"
        hp = Path(tmp) / "doc.html"
        body = [f"<!doctype html><html><head><meta charset='utf-8'/></head><body><h1>{_xml_esc(title)}</h1>"]
        for p in paragraphs:
            body.append(f"<p>{_xml_esc(p)}</p>")
        body.append("</body></html>")
        hp.write_text("\n".join(body) + "\n", encoding="utf-8")
        cp = subprocess.run(
            ["libreoffice", f"-env:UserInstallation=file://{u_dir}", "--headless", "--convert-to", "odt", "--outdir", str(tmp), str(hp)],
            capture_output=True, text=True, timeout=45,
        )
        gen = Path(tmp) / "doc.odt"
        if cp.returncode == 0 and gen.is_file():
            path.write_bytes(gen.read_bytes())


def run_as_desktop_user(inner_cmd: str, timeout_s: int = 40) -> subprocess.CompletedProcess[str]:
    env_prefix = (
        "AT_ADDR=$(cat /run/user/1000/atspi_addr 2>/dev/null || true); "
        "export DISPLAY=:99 XAUTHORITY=/run/user/1000/x99.auth HOME=/home/user USER=user LOGNAME=user XDG_RUNTIME_DIR=/run/user/1000 "
        "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus "
        "AT_SPI_BUS_ADDRESS=\"$AT_ADDR\" AT_SPI_BUS=\"$AT_ADDR\" "
        "GTK_MODULES=gail:atk-bridge GNOME_ACCESSIBILITY=1 ACCESSIBILITY_ENABLED=1 "
        "QT_ACCESSIBILITY=1 QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1 "
        "QTWEBENGINE_DISABLE_SANDBOX=1 LIBGL_ALWAYS_SOFTWARE=1 _JAVA_AWT_WM_NONREPARENTING=1 "
        "JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 SDL_AUDIODRIVER=dummy "
        "QT_X11_NO_MITSHM=1 SAL_USE_VCLPLUGIN=gtk3; "
    )
    return subprocess.run(
        ["su", "-s", "/bin/bash", "user", "-c", env_prefix + inner_cmd],
        check=True, capture_output=True, text=True, timeout=timeout_s,
    )


def run_py_as_desktop_user(code: str, *args: str, timeout_s: int = 45, with_x11: bool = False) -> subprocess.CompletedProcess[str]:
    q_args = " ".join(shlex.quote(str(a)) for a in args)
    if with_x11:
        return run_as_desktop_user(f"python3 -c {shlex.quote(code)} {q_args}", timeout_s=timeout_s)
    cmd = f"export HOME=/home/user USER=user LOGNAME=user QT_QPA_PLATFORM=offscreen; python3 -c {shlex.quote(code)} {q_args}".strip()
    return subprocess.run(
        ["su", "-s", "/bin/bash", "user", "-c", cmd],
        check=True, capture_output=True, text=True, timeout=timeout_s,
    )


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


# ---- LibreOffice UNO Helpers ----

def launch_libreoffice_uno_natural(doc_paths: list[Path], pipe_name: str = UNO_PIPE_NAME) -> None:
    if not doc_paths:
        return
    q_docs = " ".join(shlex.quote(str(p)) for p in doc_paths)
    accept = f"pipe,name={pipe_name};urp;"
    run_as_desktop_user(
        f"nohup libreoffice --norestore --nologo --nofirststartwizard --accept={shlex.quote(accept)} {q_docs} >/tmp/de1_soffice.log 2>&1 </dev/null &"
    )
    for _ in range(45):
        if list(Path("/tmp").glob(f"*{pipe_name}*")):
            break
        time.sleep(0.3)
    time.sleep(1.4)


def sync_uno_calc_cells(
    xlsx_path: Path,
    sheet_name: str,
    cell_updates: dict[str, Any],
    pipe_name: str = UNO_PIPE_NAME,
) -> None:
    """Update cells in the live LibreOffice Calc instance via UNO and call `store()` so disk and memory match."""
    uri = xlsx_path.resolve().as_uri()
    code = (
        "import json, sys, uno\n"
        "uri, sname, upd = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])\n"
        "local = uno.getComponentContext()\n"
        "res = local.ServiceManager.createInstanceWithContext('com.sun.star.bridge.UnoUrlResolver', local)\n"
        f"ctx = res.resolve('uno:pipe,name={pipe_name};urp;StarOffice.ComponentContext')\n"
        "desk = ctx.ServiceManager.createInstanceWithContext('com.sun.star.frame.Desktop', ctx)\n"
        "en = desk.getComponents().createEnumeration()\n"
        "target = None\n"
        "while en.hasMoreElements():\n"
        "    d = en.nextElement()\n"
        "    if hasattr(d, 'getURL') and d.getURL() == uri:\n"
        "        target = d; break\n"
        "if target is not None:\n"
        "    sh = target.getSheets().getByName(sname)\n"
        "    for ref, val in upd.items():\n"
        "        cell = sh.getCellRangeByName(ref)\n"
        "        if isinstance(val, str) and val.startswith('='):\n"
        "            cell.setFormula(val)\n"
        "        elif isinstance(val, (int, float)):\n"
        "            cell.setValue(float(val))\n"
        "        else:\n"
        "            cell.setString(str(val))\n"
        "    target.store()\n"
    )
    try:
        run_py_as_desktop_user(code, uri, sheet_name, json.dumps(cell_updates), timeout_s=25)
    except Exception:
        update_single_sheet_xlsx(xlsx_path, sheet_name, cell_updates)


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
        cp = run_py_as_desktop_user(probe, timeout_s=20)
        if cp.returncode == 0 and cp.stdout.strip():
            return json.loads(cp.stdout.strip().splitlines()[-1])
    except Exception:
        pass
    return {"connected": False, "docs": {}}


# ---- Domain 1: Life Sciences Launchers ----

def launch_pymol_gui_natural(struct_paths: list[Path]) -> None:
    args = " ".join(shlex.quote(str(p)) for p in struct_paths)
    run_as_desktop_user(f"nohup pymol {args} >/tmp/de1_pymol.log 2>&1 </dev/null &")
    time.sleep(3.0)


def launch_jalview_gui_natural(aln_path: Path) -> None:
    run_as_desktop_user(
        "printf 'SHOW_STARTUP_FILE=false\\nSHOW_NEWS=false\\nSHOW_JWS2_SERVICES=false\\n' > /home/user/.jalview_properties; "
        f"nohup jalview -nodisplay -help >/dev/null 2>&1 || true; "
        f"nohup jalview -open {shlex.quote(str(aln_path))} >/tmp/de1_jalview.log 2>&1 </dev/null &"
    )
    time.sleep(3.2)


def launch_igv_gui_natural(bam_or_session_paths: list[Path], genome_fasta: Path | None = None, initial_locus: str | None = None) -> None:
    g_line = f"DEFAULT_GENOME={genome_fasta}\n" if genome_fasta else "DEFAULT_GENOME=\n"
    prefs = (
        "IGV.Bounds=50,45,1380,860\n"
        + g_line
        + "Port.enabled=false\n"
        "SAM.SHOW_SOFT_CLIPPED=true\n"
        "SAM.COLOR_BY=READ_STRAND\n"
    )
    p_args = " ".join(shlex.quote(str(p)) for p in bam_or_session_paths)
    g_arg = f"-g {shlex.quote(str(genome_fasta))} " if genome_fasta else ""
    loc_arg = f"{shlex.quote(initial_locus)} " if initial_locus else ""
    run_as_desktop_user(
        f"mkdir -p /home/user/igv && printf %s {shlex.quote(prefs)} > /home/user/igv/prefs.properties; "
        f"nohup igv {g_arg}{p_args} {loc_arg}>/tmp/de1_igv.log 2>&1 </dev/null &"
    )
    time.sleep(4.2)


def launch_cytoscape_gui_natural(network_path: Path | None = None) -> None:
    n_arg = f"-N {shlex.quote(str(network_path))}" if network_path else ""
    run_as_desktop_user(f"nohup bash -lc '(tail -f /dev/null | /opt/cytoscape/cytoscape.sh {n_arg})' >/tmp/de1_cytoscape.log 2>&1 </dev/null &")
    for _ in range(30):
        titles = inspect_live_x11_window_titles_readonly()
        if any("Session:" in t or "Cytoscape" in t for t in titles):
            break
        time.sleep(0.8)


def launch_slicer_gui_natural(load_paths: list[Path], python_startup_code: str | None = None) -> None:
    subprocess.run(["mkdir", "-p", "/opt/Slicer/slicer.org"], capture_output=True, timeout=5)
    subprocess.run(["chown", "-R", "1000:1000", "/opt/Slicer/slicer.org"], capture_output=True, timeout=10)
    py_arg = ""
    if python_startup_code:
        sp = Path("/run/user/1000/slicer_boot.py")
        sp.write_text(python_startup_code + "\n", encoding="utf-8")
        os.chown(sp, 1000, 1000)
        os.chmod(sp, 0o600)
        py_arg = "--python-script /run/user/1000/slicer_boot.py "
    p_args = " ".join(shlex.quote(str(p)) for p in load_paths)
    run_as_desktop_user(f"nohup Slicer --no-splash {py_arg}{p_args} >/tmp/de1_slicer.log 2>&1 </dev/null &")
    for _ in range(28):
        titles = inspect_live_x11_window_titles_readonly()
        if any("3D Slicer" in t for t in titles):
            break
        time.sleep(0.7)


def launch_imagej_gui_natural(img_paths: list[Path]) -> None:
    args = " ".join(shlex.quote(str(p)) for p in img_paths)
    run_as_desktop_user(f"nohup imagej {args} >/tmp/de1_imagej.log 2>&1 </dev/null &")
    time.sleep(2.6)


# ---- Domain 2: Robotics & Simulation Launchers ----

def launch_roscore_natural(master_port: int = 11311) -> None:
    run_as_desktop_user(
        f"export ROS_MASTER_URI=http://127.0.0.1:{master_port}; "
        f"nohup roscore -p {master_port} >/tmp/de1_roscore.log 2>&1 </dev/null &"
    )
    for _ in range(30):
        cp = subprocess.run(
            ["su", "-s", "/bin/bash", "user", "-c", f"ROS_MASTER_URI=http://127.0.0.1:{master_port} rostopic list >/dev/null 2>&1"],
            capture_output=True, timeout=5,
        )
        if cp.returncode == 0:
            break
        time.sleep(0.3)


def launch_rviz_gui_natural(rviz_config: Path, master_port: int = 11311) -> None:
    run_as_desktop_user(
        f"export ROS_MASTER_URI=http://127.0.0.1:{master_port} OGRE_RTT_MODE=Copy; "
        f"nohup rviz -d {shlex.quote(str(rviz_config))} >/tmp/de1_rviz.log 2>&1 </dev/null &"
    )
    time.sleep(3.2)


def launch_coppeliasim_gui_natural(scene_or_script_arg: str = "") -> None:
    run_as_desktop_user(
        f"nohup coppeliasim -x none {scene_or_script_arg} >/tmp/de1_coppelia.log 2>&1 </dev/null &"
    )
    for _ in range(25):
        titles = inspect_live_x11_window_titles_readonly()
        if any("CoppeliaSim" in t for t in titles):
            break
        time.sleep(0.6)
    time.sleep(1.2)


def launch_freecad_gui_natural(fcstd_path: Path) -> None:
    run_as_desktop_user(f"nohup freecad {shlex.quote(str(fcstd_path))} >/tmp/de1_freecad.log 2>&1 </dev/null &")
    time.sleep(3.2)


# ---- Domain 3: Scientific Statistics & Social Science Launchers ----

def launch_rstudio_gui_natural(target_path: Path | None = None) -> None:
    arg = shlex.quote(str(target_path)) if target_path else ""
    run_as_desktop_user(
        f"nohup rstudio --no-sandbox --disable-gpu --force-renderer-accessibility {arg} >/tmp/de1_rstudio.log 2>&1 </dev/null &"
    )
    for _ in range(25):
        titles = inspect_live_x11_window_titles_readonly()
        if any("RStudio" in t for t in titles):
            break
        time.sleep(0.6)


def launch_labplot_gui_natural(lml_or_csv_path: Path | None = None) -> None:
    arg = shlex.quote(str(lml_or_csv_path)) if lml_or_csv_path else ""
    run_as_desktop_user(f"nohup labplot2 {arg} >/tmp/de1_labplot.log 2>&1 </dev/null &")
    time.sleep(2.8)


def launch_gephi_gui_natural(graph_path: Path | None = None) -> None:
    arg = shlex.quote(str(graph_path)) if graph_path else ""
    run_as_desktop_user(
        f"nohup gephi --jdkhome /usr/lib/jvm/java-17-openjdk-amd64 {arg} >/tmp/de1_gephi.log 2>&1 </dev/null &"
    )
    for _ in range(25):
        titles = inspect_live_x11_window_titles_readonly()
        if any("Gephi" in t for t in titles):
            break
        time.sleep(0.6)
    run_as_desktop_user("xdotool search --name 'New release of Gephi' windowclose 2>/dev/null || true")


def launch_jupyterlab_natural(notebook_dir: Path, port: int, open_rel_notebook: str = "") -> str:
    tok = secrets.token_hex(16)
    tok_file = Path("/run/user/1000/jlab_token")
    tok_file.write_text(tok, encoding="utf-8")
    os.chown(tok_file, 1000, 1000)
    os.chmod(tok_file, 0o600)
    run_as_desktop_user(
        f"nohup jupyter-lab --no-browser --ip=127.0.0.1 --port={port} "
        f"--ServerApp.token={shlex.quote(tok)} --ServerApp.root_dir={shlex.quote(str(notebook_dir))} "
        f">/tmp/de1_jlab.log 2>&1 </dev/null &"
    )
    for _ in range(35):
        cp = subprocess.run(["curl", "-fsS", f"http://127.0.0.1:{port}/api"], capture_output=True, timeout=4)
        if cp.returncode in (0, 22):
            break
        time.sleep(0.35)
    rel_part = f"/tree/{open_rel_notebook.lstrip('/')}" if open_rel_notebook else ""
    url = f"http://127.0.0.1:{port}/lab{rel_part}?token={tok}"
    launch_chromium_natural([url])
    return tok


def launch_rkward_gui_natural(r_script: Path | None = None) -> None:
    arg = shlex.quote(str(r_script)) if r_script else ""
    run_as_desktop_user(f"nohup rkward --nowarn-external {arg} >/tmp/de1_rkward.log 2>&1 </dev/null &")
    time.sleep(3.0)


# ---- Domain 4: Games & Interactive Launchers ----

def launch_godot_editor_natural(project_dir: Path, scene_rel: str | None = None) -> None:
    sc_arg = shlex.quote(scene_rel) if scene_rel else ""
    run_as_desktop_user(
        f"nohup godot3 -e --audio-driver Dummy --path {shlex.quote(str(project_dir))} {sc_arg} >/tmp/de1_godot.log 2>&1 </dev/null &"
    )
    for _ in range(25):
        titles = inspect_live_x11_window_titles_readonly()
        if any("Godot Engine" in t for t in titles):
            break
        time.sleep(0.5)


def run_godot_headless_script(project_dir: Path, script_source: str, timeout_s: int = 30) -> dict[str, Any]:
    """Execute a SceneTree GDScript against a copy of `project_dir` using `godot3-server` (100% read-only on `project_dir`)."""
    if not (project_dir / "project.godot").is_file():
        return {"ok": False, "error": "Missing project.godot"}
    with tempfile.TemporaryDirectory() as tmp:
        cp_dir = Path(tmp) / "proj"
        shutil.copytree(project_dir, cp_dir)
        (cp_dir / "__paragui_eval.gd").write_text(script_source + "\n", encoding="utf-8")
        cp = subprocess.run(
            ["godot3-server", "--audio-driver", "Dummy", "--path", str(cp_dir), "-s", "res://__paragui_eval.gd"],
            capture_output=True, text=True, timeout=timeout_s,
        )
        for ln in reversed(cp.stdout.splitlines()):
            if ln.startswith("EVAL_JSON:"):
                try:
                    return json.loads(ln.split("EVAL_JSON:", 1)[1])
                except Exception:
                    pass
        return {"ok": False, "returncode": cp.returncode, "stdout": cp.stdout[-2000:], "stderr": cp.stderr[-2000:]}


def launch_tiled_gui_natural(tmx_paths: list[Path]) -> None:
    args = " ".join(shlex.quote(str(p)) for p in tmx_paths)
    run_as_desktop_user(f"nohup tiled {args} >/tmp/de1_tiled.log 2>&1 </dev/null &")
    time.sleep(2.5)


# ---- Domain 5: Publishing & Video Post-Production Launchers & Media Helpers ----

def launch_kdenlive_gui_natural(kdenlive_path: Path) -> None:
    run_as_desktop_user(f"nohup kdenlive {shlex.quote(str(kdenlive_path))} >/tmp/de1_kdenlive.log 2>&1 </dev/null &")
    time.sleep(3.5)


def launch_shotcut_gui_natural(mlt_path: Path) -> None:
    run_as_desktop_user(f"nohup shotcut {shlex.quote(str(mlt_path))} >/tmp/de1_shotcut.log 2>&1 </dev/null &")
    time.sleep(3.5)


def launch_krita_gui_natural(kra_or_ora_path: Path) -> None:
    run_as_desktop_user(f"nohup krita --nosplash {shlex.quote(str(kra_or_ora_path))} >/tmp/de1_krita.log 2>&1 </dev/null &")
    for _ in range(25):
        titles = inspect_live_x11_window_titles_readonly()
        if any("Krita" in t for t in titles):
            break
        time.sleep(0.5)


def launch_scribus_gui_natural(sla_path: Path) -> None:
    run_as_desktop_user(f"nohup scribus -ns {shlex.quote(str(sla_path))} >/tmp/de1_scribus.log 2>&1 </dev/null &")
    time.sleep(3.4)


def launch_texstudio_gui_natural(tex_paths: list[Path]) -> None:
    args = " ".join(shlex.quote(str(p)) for p in tex_paths)
    run_as_desktop_user(f"nohup texstudio {args} >/tmp/de1_texstudio.log 2>&1 </dev/null &")
    time.sleep(3.0)


# ---- General Desktop Viewers ----

def launch_chromium_natural(urls: list[str], width: int = 1320, height: int = 860) -> None:
    u_args = " ".join(shlex.quote(u) for u in urls)
    run_as_desktop_user(
        "mkdir -p /home/user/.config/de1_chr_profile; "
        "nohup chromium --no-sandbox --test-type --no-first-run --disable-gpu --disable-dev-shm-usage "
        "--force-renderer-accessibility --user-data-dir=/home/user/.config/de1_chr_profile "
        f"--window-size={width},{height} {u_args} >/tmp/de1_chromium.log 2>&1 </dev/null &"
    )
    time.sleep(2.2)


def launch_sqlitebrowser_natural(db_path: Path) -> None:
    run_as_desktop_user(f"nohup sqlitebrowser {shlex.quote(str(db_path))} >/tmp/de1_sqlitebrowser.log 2>&1 </dev/null &")
    time.sleep(2.4)


def launch_evince_natural(pdf_path: Path) -> None:
    run_as_desktop_user(f"nohup evince {shlex.quote(str(pdf_path))} >/tmp/de1_evince.log 2>&1 </dev/null &")
    time.sleep(2.0)


def compile_qhc_collection(out_qhc: Path, custom_filters: dict[str, list[tuple[str, str, str]]]) -> None:
    out_qhc.parent.mkdir(parents=True, exist_ok=True)
    out_dir = out_qhc.parent.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        filt_defs = []
        filt_secs = []
        for fname, pages in custom_filters.items():
            fattr = fname.lower().replace(" ", "_").replace("-", "_")
            filt_defs.append(f'  <customFilter name="{_xml_esc(fname)}"><filterAttribute>{_xml_esc(fattr)}</filterAttribute></customFilter>')
            tocs = []
            flist = []
            for slug, title, html_body in pages:
                fn = f"{fattr}_{slug}.html"
                (td / fn).write_text(f"<!doctype html><html><head><meta charset='utf-8'/><title>{_xml_esc(title)}</title></head><body>{html_body}</body></html>\n", encoding="utf-8")
                tocs.append(f'      <section title="{_xml_esc(title)}" ref="{_xml_esc(fn)}"/>')
                flist.append(f'      <file>{_xml_esc(fn)}</file>')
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
            '  <namespace>org.paragui.de1.manuals</namespace>\n'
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
            '    <title>Workstation Engineering Reference</title>\n'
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
        staged: list[Path] = []
        for f in td.iterdir():
            dst = out_dir / f.name
            dst.write_bytes(f.read_bytes())
            staged.append(dst)
        try:
            subprocess.run(["qhelpgenerator", "collection.qhcp", "-o", out_qhc.name], cwd=str(out_dir), check=True, capture_output=True, timeout=30)
        finally:
            for sf in staged:
                if sf.suffix in (".html", ".qhp", ".qhcp"):
                    sf.unlink(missing_ok=True)


def launch_qt_assistant_natural(qhc_path: Path) -> None:
    vault_sub = VAULT_DIR / f"qhc_{secrets.token_hex(6)}"
    vault_sub.mkdir(parents=True, exist_ok=True)
    for src_f in qhc_path.parent.iterdir():
        dst_f = vault_sub / src_f.name
        dst_f.write_bytes(src_f.read_bytes())
        os.chown(dst_f, 1000, 1000)
        os.chmod(dst_f, 0o600)
    os.chown(vault_sub, 1000, 1000)
    os.chmod(vault_sub, 0o700)
    os.chmod(VAULT_DIR, 0o700)
    shutil.rmtree(qhc_path.parent, ignore_errors=True)
    run_as_desktop_user(f"nohup assistant -collectionFile {shlex.quote(str(vault_sub / qhc_path.name))} >/tmp/de1_assistant.log 2>&1 </dev/null &")
    time.sleep(2.4)


# ---- Real NLE Video/Audio & OpenRaster/Krita Builders and Verifiers ----

def build_openraster_ora(path: Path, width: int, height: int, layers: list[tuple[str, Any, bool, float]]) -> None:
    """Build a multi-layer OpenRaster `.ora` document natively editable in Krita 5 (`(name, pil_rgba, visible, opacity)`)."""
    from PIL import Image
    path.parent.mkdir(parents=True, exist_ok=True)
    comp = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    xml_layers: list[str] = []
    png_blobs: dict[str, bytes] = {}
    for idx, (lname, im, vis, opac) in enumerate(layers):
        rgba = im.convert("RGBA")
        buf = io.BytesIO()
        rgba.save(buf, format="PNG")
        rel = f"data/layer_{idx:02d}.png"
        png_blobs[rel] = buf.getvalue()
        v_str = "visible" if vis else "hidden"
        xml_layers.append(
            f'    <layer name="{_xml_esc(lname)}" src="{rel}" x="0" y="0" opacity="{opac:.3f}" visibility="{v_str}" composite-op="svg:src-over"/>'
        )
    # OpenRaster stacks top-to-bottom in XML; composite bottom-to-top for mergedimage.png
    for _lname, im, vis, opac in reversed(layers):
        if vis and opac > 0.01:
            rgba = im.convert("RGBA")
            if opac < 0.999:
                r, g, b, a = rgba.split()
                a = a.point(lambda p, op=opac: int(round(p * op)))
                rgba = Image.merge("RGBA", (r, g, b, a))
            comp = Image.alpha_composite(comp, rgba)
    mbuf = io.BytesIO()
    comp.save(mbuf, format="PNG")
    tbuf = io.BytesIO()
    comp.resize((max(1, width // 5), max(1, height // 5))).save(tbuf, format="PNG")
    stack_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<image version="0.0.3" w="{width}" h="{height}" xres="300" yres="300">\n'
        '  <stack>\n' + "\n".join(xml_layers) + "\n  </stack>\n</image>\n"
    )
    with ZipFile(path, "w") as zf:
        zf.writestr("mimetype", "image/openraster", compress_type=ZIP_STORED)
        zf.writestr("stack.xml", stack_xml.encode("utf-8"), compress_type=ZIP_DEFLATED)
        for rel, raw in png_blobs.items():
            zf.writestr(rel, raw, compress_type=ZIP_DEFLATED)
        zf.writestr("mergedimage.png", mbuf.getvalue(), compress_type=ZIP_DEFLATED)
        zf.writestr("Thumbnails/thumbnail.png", tbuf.getvalue(), compress_type=ZIP_DEFLATED)


def inspect_ora_or_kra_merged(path: Path) -> dict[str, Any]:
    """Read `mergedimage.png` and layer metadata from `.ora` or `.kra` archive without mutating disk."""
    from PIL import Image
    if not path.is_file():
        return {"ok": False}
    try:
        with ZipFile(path, "r") as zf:
            names = set(zf.namelist())
            layers: list[dict[str, Any]] = []
            if "stack.xml" in names:
                root = ET.fromstring(zf.read("stack.xml"))
                for el in root.findall(".//layer"):
                    layers.append({
                        "name": el.attrib.get("name", ""),
                        "visible": el.attrib.get("visibility", "visible") == "visible",
                        "opacity": float(el.attrib.get("opacity", "1.0")),
                    })
            elif "maindoc.xml" in names:
                root = ET.fromstring(zf.read("maindoc.xml"))
                for el in root.iter():
                    if el.tag.endswith("layer") and "name" in el.attrib:
                        layers.append({
                            "name": el.attrib.get("name", ""),
                            "visible": el.attrib.get("visible", "1") in ("1", "true"),
                            "opacity": float(el.attrib.get("opacity", "255")) / 255.0,
                        })
            if "mergedimage.png" not in names:
                return {"ok": False, "layers": layers}
            im = Image.open(io.BytesIO(zf.read("mergedimage.png"))).convert("RGBA")
            return {"ok": True, "size": im.size, "layers": layers, "image": im}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def synthesize_tagged_rush_mp4(
    out_mp4: Path,
    *,
    fps: int,
    total_frames: int,
    scene_code: str,
    banner_rgb: tuple[int, int, int],
    corrupt_flash_frames: set[int] | None = None,
    slate_clap_frame: int | None = None,
    width: int = 640,
    height: int = 360,
) -> None:
    """Generate a real multi-frame H.264 MP4 rush with SMPTE timecode burn-in, waveform chart, Macbeth patches, and optional flash/slate frames."""
    from PIL import Image, ImageDraw, ImageFont
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    corrupt = corrupt_flash_frames or set()
    try:
        f_lg = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 22)
        f_sm = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 14)
    except Exception:
        f_lg = f_sm = ImageFont.load_default()
    macbeth = [(115, 82, 68), (194, 150, 130), (98, 122, 157), (87, 108, 67), (175, 54, 60), (231, 199, 31)]
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        for fi in range(total_frames):
            if fi in corrupt:
                im = Image.new("RGB", (width, height), (250, 12, 240))
                dr = ImageDraw.Draw(im)
                dr.text((90, 160), f"CORRUPT LEADER FLASH F{fi:03d}", fill=(255, 255, 255), font=f_lg)
            elif slate_clap_frame is not None and fi == slate_clap_frame:
                im = Image.new("RGB", (width, height), (245, 245, 245))
                dr = ImageDraw.Draw(im)
                dr.text((110, 160), f"SLATE CLAP SYNC F{fi:03d}", fill=(10, 10, 10), font=f_lg)
            else:
                im = Image.new("RGB", (width, height), (20, 28, 40))
                dr = ImageDraw.Draw(im)
                dr.rectangle([0, 0, width, 54], fill=banner_rgb)
                tc = f"00:00:{fi // fps:02d}:{fi % fps:02d}"
                dr.text((18, 14), f"{scene_code}  TC {tc}  F{fi:03d}", fill=(248, 250, 252), font=f_lg)
                # Animated telemetry waveform
                pts = []
                for x in range(30, width - 30, 8):
                    yv = int(185 + 52.0 * math.sin(0.045 * x + 0.25 * fi) + 18.0 * math.cos(0.11 * x - 0.15 * fi))
                    pts.append((x, yv))
                dr.line(pts, fill=(56, 189, 248), width=3)
                # Macbeth 6-patch reference strip at bottom-right
                for pi, col in enumerate(macbeth):
                    px = width - 210 + pi * 32
                    dr.rectangle([px, height - 46, px + 28, height - 16], fill=col, outline=(220, 220, 220))
                dr.text((22, height - 38), f"SAFE-REF {scene_code}", fill=(180, 196, 215), font=f_sm)
            im.save(td / f"f_{fi:04d}.png", format="PNG")
        subprocess.run(
            [
                "ffmpeg", "-y", "-framerate", str(fps), "-i", str(td / "f_%04d.png"),
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", str(out_mp4),
            ],
            check=True, capture_output=True, timeout=60,
        )


def synthesize_dialogue_hum_wav(
    out_wav: Path,
    *,
    sample_rate: int = 48000,
    duration_s: float = 8.0,
    clap_time_s: float | None = None,
    hum_hz: float = 60.0,
    hum_amp: float = 0.22,
    voice_amp: float = 0.18,
) -> None:
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    n = int(round(sample_rate * duration_s))
    clap_idx = int(round(clap_time_s * sample_rate)) if clap_time_s is not None else -999999
    buf = bytearray(n * 2)
    for i in range(n):
        t = i / sample_rate
        env = 0.55 + 0.45 * math.sin(2.0 * math.pi * 3.2 * t)
        sig = voice_amp * env * (
            0.60 * math.sin(2.0 * math.pi * 215.0 * t)
            + 0.30 * math.sin(2.0 * math.pi * 430.0 * t)
            + 0.15 * math.sin(2.0 * math.pi * 860.0 * t)
        )
        if hum_amp > 0.0:
            sig += hum_amp * math.sin(2.0 * math.pi * hum_hz * t) + (0.45 * hum_amp) * math.sin(2.0 * math.pi * 3.0 * hum_hz * t)
        if 0 <= (i - clap_idx) < int(0.025 * sample_rate):
            sig += 0.65 * math.sin(2.0 * math.pi * 1250.0 * t)
        s16 = max(-32767, min(32767, int(round(sig * 32767.0))))
        struct.pack_into("<h", buf, i * 2, s16)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(buf))


def measure_ebur128(media_path: Path) -> dict[str, Any]:
    if not media_path.is_file():
        return {"ok": False}
    cp = subprocess.run(
        ["ffmpeg", "-nostats", "-i", str(media_path), "-filter_complex", "ebur128=peak=true", "-f", "null", "-"],
        capture_output=True, text=True, timeout=45,
    )
    txt = cp.stderr
    m_i = re.findall(r"I:\s*([+-]?\d+\.\d+)\s*LUFS", txt)
    m_tp = re.findall(r"Peak:\s*([+-]?\d+\.\d+)\s*dBFS", txt)
    m_dur = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", txt)
    dur_s = 0.0
    if m_dur:
        dur_s = int(m_dur.group(1)) * 3600 + int(m_dur.group(2)) * 60 + float(m_dur.group(3))
    if not m_i:
        return {"ok": False, "duration_s": dur_s}
    return {
        "ok": True,
        "integrated_lufs": float(m_i[-1]),
        "true_peak_dbtp": float(m_tp[-1]) if m_tp else 0.0,
        "duration_s": round(dur_s, 3),
    }


def check_banner_color_rgb(rgb: tuple[int, int, int], expected: str) -> bool:
    r, g, b = rgb
    if expected == "navy":
        return (b > r + 40) and (b > g + 15) and (r < 140)
    if expected == "emerald":
        return (g > r + 40) and (b > r + 20) and (r < 120)
    if expected == "amber":
        return (r > b + 60) and (g > b + 30) and (b < 90)
    return False


def verify_mlt_timeline_via_melt(
    mlt_path: Path,
    *,
    expected_duration_s: float,
    sample_banner_checks: list[tuple[float, str]],
    expected_size: tuple[int, int] = (640, 360),
    tol_s: float = 0.28,
) -> dict[str, Any]:
    """Render an MLT / Kdenlive / Shotcut timeline read-only via `melt` and verify duration + sampled frames."""
    from PIL import Image
    if not mlt_path.is_file():
        return {"ok": False, "error": "missing_mlt"}
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        out_mp4 = td / "timeline_eval.mp4"
        cp = subprocess.run(
            [
                "melt", str(mlt_path),
                "-consumer", f"avformat:{out_mp4}",
                "an=1", "vcodec=libx264", "preset=ultrafast", "pix_fmt=yuv420p", "crf=20",
            ],
            capture_output=True, text=True, timeout=50,
        )
        if cp.returncode != 0 or not out_mp4.is_file():
            return {"ok": False, "error": "melt_failed", "rc": cp.returncode}
        pr = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(out_mp4)],
            capture_output=True, text=True, timeout=15,
        )
        try:
            dur_s = float(pr.stdout.strip().splitlines()[-1])
        except Exception:
            dur_s = 0.0
        if abs(dur_s - expected_duration_s) > tol_s:
            return {"ok": False, "error": f"duration={dur_s:.3f}!=expected {expected_duration_s:.3f}", "duration_s": dur_s}
        for idx, (t_sec, color_tag) in enumerate(sample_banner_checks):
            fp = td / f"sample_{idx}.png"
            cf = subprocess.run(
                ["ffmpeg", "-y", "-ss", f"{t_sec:.3f}", "-i", str(out_mp4), "-frames:v", "1", str(fp)],
                capture_output=True, timeout=15,
            )
            if cf.returncode != 0 or not fp.is_file():
                return {"ok": False, "error": f"sample_extract_failed@{t_sec}"}
            im = Image.open(fp).convert("RGB")
            if im.size != expected_size:
                return {"ok": False, "error": f"size={im.size}!={expected_size}"}
            px = im.getpixel((expected_size[0] // 2, 20))
            if not check_banner_color_rgb(px, color_tag):
                return {"ok": False, "error": f"frame@{t_sec}s rgb={px} != {color_tag}"}
        return {"ok": True, "duration_s": round(dur_s, 3)}
