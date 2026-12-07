"""Non-intrusive, read-only detection of live X11 GUI open-document sessions (zero image reads)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shlex
import subprocess
from typing import Any

GUI_BINARY_HINTS: tuple[str, ...] = (
    "soffice.bin",
    "libreoffice",
    "freecad",
    "pcbnew",
    "kicad",
    "eeschema",
    "blender",
    "gimp",
    "krita",
    "imagej",
    "inkscape",
    "scribus",
    "fontforge",
    "qgis",
    "designer",
    "linguist",
    "assistant",
    "godot",
    "tiled",
    "shotcut",
    "kdenlive",
    "audacity",
    "musescore",
    "pymol",
    "wireshark",
    "sqlitebrowser",
    "coppeliaSim",
)

HEADLESS_FLAGS: tuple[str, ...] = (
    "--headless",
    "--background",
    "freecadcmd",
    "qgis_process",
    "godot3-server",
    "--no-window",
    "oai-brokerd",
    "open_app_interfaces",
    "-lang=py",
    "-cq",
)


def list_x11_windows(display: str = ":99", xauthority: str | None = None) -> list[dict[str, Any]]:
    """Return structured window metadata on X11 without capturing any screenshots."""
    env = dict(os.environ)
    env["DISPLAY"] = display
    xauth = xauthority or env.get("XAUTHORITY") or "/run/user/1000/x99.auth"
    try:
        has_xauth = Path(xauth).is_file()
    except OSError:
        has_xauth = False
    if has_xauth:
        env["XAUTHORITY"] = xauth
    try:
        cp = subprocess.run(
            ["wmctrl", "-lp"],
            env=env,
            capture_output=True,
            text=True,
            timeout=4,
        )
    except Exception:
        return []
    if cp.returncode != 0:
        return []
    windows: list[dict[str, Any]] = []
    for raw in cp.stdout.splitlines():
        parts = raw.split(None, 4)
        if len(parts) < 5:
            continue
        wid, desk_id, pid_s, host, title = parts
        try:
            pid = int(pid_s)
        except ValueError:
            pid = 0
        windows.append({
            "window_id": wid,
            "desktop": desk_id,
            "pid": pid,
            "host": host,
            "title": title.strip(),
        })
    return windows


def probe_uno_open_document(target: Path, uno_pipe: str | None = None) -> dict[str, Any] | None:
    """Query a live LibreOffice UNO pipe (if active) for exact URL match and dirty flag."""
    pipes: list[str] = []
    if uno_pipe:
        pipes.append(uno_pipe)
    else:
        for p in Path("/tmp").glob("OSL_PIPE_*"):
            nm = p.name
            idx = nm.find("_", 9)
            if idx != -1:
                cand = nm[idx + 1 :]
                if cand and cand not in pipes:
                    pipes.append(cand)
    if not pipes:
        return None
    try:
        want_uri = target.resolve().as_uri()
    except Exception:
        want_uri = f"file://{target}"
    for pipe_name in pipes[:3]:
        script = (
            "import json, uno\n"
            "out = {'connected': False, 'matched': False, 'is_modified': False}\n"
            "try:\n"
            "    local = uno.getComponentContext()\n"
            "    res = local.ServiceManager.createInstanceWithContext('com.sun.star.bridge.UnoUrlResolver', local)\n"
            f"    ctx = res.resolve('uno:pipe,name={pipe_name};urp;StarOffice.ComponentContext')\n"
            "    desk = ctx.ServiceManager.createInstanceWithContext('com.sun.star.frame.Desktop', ctx)\n"
            "    out['connected'] = True\n"
            "    en = desk.getComponents().createEnumeration()\n"
            "    while en.hasMoreElements():\n"
            "        d = en.nextElement()\n"
            "        u = d.getURL() if hasattr(d, 'getURL') else ''\n"
            f"        if u == {json.dumps(want_uri)}:\n"
            "            out['matched'] = True\n"
            "            out['is_modified'] = bool(d.isModified()) if hasattr(d, 'isModified') else False\n"
            "            break\n"
            "except Exception as exc:\n"
            "    out['error'] = str(exc)\n"
            "print(json.dumps(out))\n"
        )
        try:
            cp = subprocess.run(
                ["python3", "-c", script],
                capture_output=True,
                text=True,
                timeout=4,
            )
            if cp.returncode == 0 and cp.stdout.strip():
                info = json.loads(cp.stdout.strip().splitlines()[-1])
                if info.get("matched"):
                    info["uno_pipe"] = pipe_name
                    return info
        except Exception:
            continue
    return None


def _is_gui_desktop_pid(pid: int) -> tuple[bool, str]:
    proc = Path(f"/proc/{pid}")
    try:
        raw_cmd = (proc / "cmdline").read_bytes().decode("utf-8", "replace")
    except Exception:
        return False, ""
    tokens = [t for t in raw_cmd.split("\x00") if t]
    if not tokens:
        return False, ""
    joined = " ".join(tokens)
    lower = joined.lower()
    if any(hf.lower() in lower for hf in HEADLESS_FLAGS):
        return False, joined
    # GIMP headless batch check: `-i` alongside `-b`
    if "gimp" in lower and " -i" in f" {lower}" and " -b" in f" {lower}":
        return False, joined
    exe_base = Path(tokens[0]).name.lower()
    script_base = Path(tokens[1]).name.lower() if len(tokens) > 1 and not tokens[1].startswith("-") else ""
    if exe_base in ("su", "sudo", "bash", "sh", "dash", "zsh"):
        return False, joined
    if not any(h.lower() in exe_base or (script_base and h.lower() in script_base) for h in GUI_BINARY_HINTS):
        return False, joined
    try:
        raw_env = (proc / "environ").read_bytes().decode("utf-8", "replace")
        has_display = "DISPLAY=" in raw_env
    except Exception:
        has_display = True
    return has_display, joined


def inspect_live_file_state(
    target_path: Path,
    *,
    display: str = ":99",
    xauthority: str | None = None,
    uno_pipe: str | None = None,
) -> dict[str, Any]:
    """Check whether `target_path` is currently held open by a live GUI desktop application."""
    try:
        resolved = target_path.resolve()
    except Exception:
        resolved = target_path
    fname = resolved.name
    stem = resolved.stem
    parent = resolved.parent

    holders: list[dict[str, Any]] = []

    # 1. Explicit desktop lockfiles (LibreOffice .~lock.<name>#, KiCad ~<name>.lck)
    lo_lock = parent / f".~lock.{fname}#"
    kicad_lock1 = parent / f"~{fname}.lck"
    kicad_lock2 = parent / f"{fname}.lck"
    for lk_kind, lk_path in (("libreoffice_lockfile", lo_lock), ("kicad_lockfile", kicad_lock1), ("kicad_lockfile", kicad_lock2)):
        try:
            is_lk = lk_path.is_file()
        except OSError:
            is_lk = False
        if is_lk:
            holders.append({"source": lk_kind, "lockfile": str(lk_path)})

    # 2. Live /proc scan for non-headless GUI processes referencing the file in cmdline or open fds
    my_pid = os.getpid()
    proc_root = Path("/proc")
    if proc_root.is_dir():
        for entry in proc_root.iterdir():
            if not entry.name.isdigit():
                continue
            pid = int(entry.name)
            if pid == my_pid:
                continue
            is_gui, cmd_str = _is_gui_desktop_pid(pid)
            if not is_gui:
                continue
            if str(resolved) in cmd_str or (fname and fname in cmd_str):
                holders.append({"source": "proc_cmdline", "pid": pid, "cmdline": cmd_str[:240]})
                continue
            fd_dir = entry / "fd"
            try:
                for fd_link in fd_dir.iterdir():
                    try:
                        dest = os.readlink(fd_link)
                    except OSError:
                        continue
                    if dest == str(resolved) or dest.endswith(f"/{fname}"):
                        holders.append({"source": "proc_open_fd", "pid": pid, "cmdline": cmd_str[:240]})
                        break
            except OSError:
                continue

    # 3. X11 window title match via wmctrl
    wins = list_x11_windows(display=display, xauthority=xauthority)
    for w in wins:
        t_low = w["title"].lower()
        if fname.lower() in t_low or (len(stem) >= 4 and stem.lower() in t_low):
            # Exclude plain file-manager / terminal titles unless backed by a GUI app
            holders.append({
                "source": "x11_window_title",
                "window_id": w["window_id"],
                "pid": w["pid"],
                "title": w["title"],
            })

    # 4. Live LibreOffice UNO dirty-state probe (if applicable)
    uno_info = None
    if resolved.suffix.lower() in (".xlsx", ".ods", ".xls", ".odt", ".docx", ".odp", ".pptx"):
        uno_info = probe_uno_open_document(resolved, uno_pipe=uno_pipe)
        if uno_info and uno_info.get("matched"):
            holders.append({
                "source": "libreoffice_uno_live",
                "uno_pipe": uno_info.get("uno_pipe"),
                "is_modified": bool(uno_info.get("is_modified")),
            })

    try:
        exists_flag = resolved.exists()
    except OSError:
        exists_flag = False
    return {
        "path": str(resolved),
        "exists": exists_flag,
        "is_open_in_live_gui": len(holders) > 0,
        "holders": holders,
        "uno_state": uno_info,
    }
