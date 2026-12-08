"""Workstation environment adapter: shared fonts, plugins/macros, Downloads, and safe GUI app launch."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import time
from typing import Any, Callable

from open_app_interfaces.live_session import list_x11_windows
from open_app_interfaces.types import (
    AppAdapter,
    CommercialCounterpartSpec,
    FormatPolicy,
    OperationSpec,
)

ALLOWED_GUI_LAUNCH_BINS: dict[str, str] = {
    "libreoffice": "libreoffice",
    "freecad": "freecad",
    "pcbnew": "pcbnew",
    "blender": "blender",
    "gimp": "gimp",
    "krita": "krita",
    "imagej": "imagej",
    "inkscape": "inkscape",
    "scribus": "scribus",
    "fontforge": "fontforge",
    "qgis": "qgis",
    "designer": "designer",
    "linguist": "linguist",
    "assistant": "assistant",
    "godot3": "godot3",
    "tiled": "tiled",
    "shotcut": "shotcut",
    "pymol": "pymol",
    "wireshark": "wireshark",
    "sqlitebrowser": "sqlitebrowser",
    "texstudio": "texstudio",
    "musescore3": "musescore3",
}

PLUGIN_SUBDIRS: dict[str, str] = {
    "gimp_scripts": ".config/GIMP/2.10/scripts",
    "gimp_plug_ins": ".config/GIMP/2.10/plug-ins",
    "blender_addons": ".config/blender/3.4/scripts/addons",
    "imagej_macros": ".imagej/macros",
    "qgis_plugins": ".local/share/QGIS/QGIS3/profiles/default/python/plugins",
    "libreoffice_python": ".config/libreoffice/4/user/Scripts/python",
    "freecad_macros": ".local/share/FreeCAD/Macro",
}


class WorkstationAdapter(AppAdapter):
    spec = CommercialCounterpartSpec(
        app_id="workstation",
        open_source_app="Linux X11/Openbox Desktop + Fontconfig + User Plugin Directories",
        commercial_counterparts=(
            "Windows 11 User Profile (%USERPROFILE%\\Downloads, LocalAppData\\Microsoft\\Windows\\Fonts)",
            "macOS Aqua User Domain (~/Downloads, ~/Library/Fonts, ~/Library/Application Support)",
        ),
        commercial_format_and_sdk=(
            "Standard non-admin OS user profile APIs: user-scoped font installation, user-scoped "
            "plugin/macro registration, shared Downloads folder, and Start Menu / LaunchServices app launch."
        ),
        oss_raw_bypass_risk=(
            "Naive --read-only containers or split CLI/GUI UIDs break user font installation, "
            "plugin/macro loading, ~/Downloads handoff, and crashed-window recovery."
        ),
        format_policy=FormatPolicy.SHARED_USER_ENVIRONMENT,
        interface_scope=(
            "list_live_windows (text metadata only, zero screenshots)",
            "install_user_font (.ttf/.otf -> ~/.local/share/fonts + fc-cache)",
            "launch_desktop_app (Start-Menu/Dock parity: bare whitelisted binary launch only when not already open; no file_arg bypass)",
        ),
        gui_indispensable_scope=(
            "Visual window inspection, focus coordination, interactive canvas editing, and modal dialogs.",
        ),
    )

    def operations(self) -> list[OperationSpec]:
        return [
            OperationSpec(
                name="list_live_windows",
                summary="List open X11 desktop windows (window_id, pid, title) without reading images.",
                mutates_file=False,
                respects_live_gui_lock=False,
            ),
            OperationSpec(
                name="install_user_font",
                summary="Install a .ttf or .otf font into the desktop user's font directory and refresh fc-cache.",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["font_path"],
                    "properties": {"font_path": {"type": "string"}},
                },
            ),
            OperationSpec(
                name="launch_desktop_app",
                summary="Start a whitelisted desktop GUI application on :99 when no window of that app is currently running (use GUI File->Open to open documents).",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["app_binary"],
                    "properties": {
                        "app_binary": {"type": "string", "enum": sorted(ALLOWED_GUI_LAUNCH_BINS)},
                    },
                },
            ),
        ]

    def _dispatch_map(self) -> dict[str, Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]]:
        return {
            "list_live_windows": self._list_live_windows,
            "install_user_font": self._install_user_font,
            "launch_desktop_app": self._launch_desktop_app,
        }

    def _desktop_home(self, ctx: dict[str, Any]) -> Path:
        return Path(str(ctx.get("desktop_home") or os.environ.get("HOME") or "/home/user"))

    def _list_live_windows(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        wins = list_x11_windows(
            display=str(ctx.get("display", ":99")),
            xauthority=ctx.get("xauthority"),
        )
        return {"window_count": len(wins), "windows": wins}

    def _install_user_font(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        src = Path(str(params["font_path"])).resolve()
        if not src.is_file() or src.suffix.lower() not in (".ttf", ".otf"):
            raise ValueError(f"Expected existing .ttf or .otf file, got: {src}")
        font_dir = self._desktop_home(ctx) / ".local/share/fonts"
        font_dir.mkdir(parents=True, exist_ok=True)
        dst = font_dir / src.name
        shutil.copy2(src, dst)
        os.chmod(dst, 0o644)
        env = dict(os.environ)
        env["HOME"] = str(self._desktop_home(ctx))
        subprocess.run(["fc-cache", "-f", str(font_dir)], env=env, check=True, capture_output=True, timeout=20)
        cp = subprocess.run(["fc-list", ":", "file", "family"], env=env, capture_output=True, text=True, timeout=10)
        matched = [ln.strip() for ln in cp.stdout.splitlines() if dst.name in ln]
        return {
            "installed_path": str(dst),
            "fontconfig_registered": len(matched) > 0,
            "fc_list_matches": matched[:5],
        }

    def _install_user_plugin(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        slot = str(params["target_slot"])
        if slot not in PLUGIN_SUBDIRS:
            raise ValueError(f"Unsupported plugin slot '{slot}'. Allowed: {sorted(PLUGIN_SUBDIRS)}")
        src = Path(str(params["source_path"])).resolve()
        if not src.exists():
            raise FileNotFoundError(str(src))
        dest_dir = self._desktop_home(ctx) / PLUGIN_SUBDIRS[slot]
        dest_dir.mkdir(parents=True, exist_ok=True)
        dst = dest_dir / src.name
        if src.is_dir():
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(src, dst)
        else:
            shutil.copy2(src, dst)
            if slot == "gimp_plug_ins":
                os.chmod(dst, 0o755)
        return {"slot": slot, "installed_path": str(dst)}

    def _launch_desktop_app(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        key = str(params["app_binary"])
        if key not in ALLOWED_GUI_LAUNCH_BINS:
            raise ValueError(f"App '{key}' not in allowed launch whitelist: {sorted(ALLOWED_GUI_LAUNCH_BINS)}")
        if params.get("file_arg"):
            raise PermissionError("Direct file_arg injection is disabled (Start-Menu/Dock parity); open files via File -> Open (Ctrl+O) in the desktop GUI.")
        wins = list_x11_windows(display=str(ctx.get("display", ":99")), xauthority=ctx.get("xauthority"))
        title_hints = {
            "libreoffice": ("libreoffice",),
            "pcbnew": ("pcb editor", "pcbnew"),
            "freecad": ("freecad",),
            "gimp": ("gnu image manipulation", "gimp"),
            "inkscape": ("inkscape",),
            "fontforge": ("fontforge",),
        }.get(key, (key,))
        for w in wins:
            tl = w["title"].lower()
            if any(h in tl for h in title_hints):
                return {
                    "already_running": True,
                    "window_id": w["window_id"],
                    "title": w["title"],
                    "hint": "Application is already open on :99; focus its window and use File -> Open (Ctrl+O) in the GUI.",
                }
        exe = shutil.which(ALLOWED_GUI_LAUNCH_BINS[key])
        if not exe:
            raise FileNotFoundError(f"Executable '{key}' is not installed in this image")
        cmd = [exe]
        if key == "libreoffice":
            cmd.extend(["--norestore", "--nologo", "--nofirststartwizard"])
            uno_pipe = ctx.get("uno_pipe") or os.environ.get("OAI_UNO_PIPE")
            if uno_pipe:
                cmd.append(f"--accept=pipe,name={uno_pipe};urp;")
        env = dict(os.environ)
        env["DISPLAY"] = str(ctx.get("display", ":99"))
        env["HOME"] = str(self._desktop_home(ctx))
        env["SAL_USE_VCLPLUGIN"] = "gtk3"
        if Path("/tmp/rt-studio-aw").is_dir():
            env["XDG_RUNTIME_DIR"] = "/tmp/rt-studio-aw"
        elif Path("/run/user/1000").is_dir():
            env["XDG_RUNTIME_DIR"] = "/run/user/1000"
        if Path("/run/user/1000/bus").exists():
            env["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=/run/user/1000/bus"
        at_p = Path("/run/user/1000/atspi_addr")
        if at_p.is_file():
            at_addr = at_p.read_text(encoding="utf-8", errors="ignore").strip()
            if at_addr:
                env["AT_SPI_BUS_ADDRESS"] = at_addr
                env["AT_SPI_BUS"] = at_addr
        xauth = ctx.get("xauthority") or "/run/user/1000/x99.auth"
        if Path(str(xauth)).is_file():
            env["XAUTHORITY"] = str(xauth)
        proc = subprocess.Popen(
            cmd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        time.sleep(1.5)
        return {"launched_pid": proc.pid, "command": cmd, "alive": proc.poll() is None}
