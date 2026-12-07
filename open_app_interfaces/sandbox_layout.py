"""Commercial-parity workstation permission & mount configurator for desktop benchmarks."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

OPAQUE_STUDIO_EXTENSIONS: frozenset[str] = frozenset({
    ".fcstd",
    ".kicad_pcb",
    ".kicad_pro",
    ".kicad_sch",
    ".sla",
    ".sfd",
    ".blend",
    ".xcf",
    ".ora",
    ".tmx",
    ".tsx",
    ".tscn",
    ".tres",
    ".mlt",
    ".kdenlive",
    ".ui",
    ".ts",
    ".qgs",
    ".mscx",
    ".sqlite",
    ".qhc",
    ".qch",
    ".ttt",
    ".pse",
    ".pcap",
    ".pcapng",
})

OPEN_CONTAINER_LOCKED_EXTENSIONS: frozenset[str] = frozenset({
    ".xlsx",
    ".ods",
    ".xls",
    ".odt",
    ".docx",
    ".odp",
    ".pptx",
})


def classify_extension_policy(path: str | Path) -> str:
    ext = Path(path).suffix.lower()
    if ext in OPAQUE_STUDIO_EXTENSIONS:
        return "opaque_engine_managed"
    if ext in OPEN_CONTAINER_LOCKED_EXTENSIONS:
        return "open_container_with_live_lock"
    return "shared_user_environment"


def apply_studio_file_permissions(
    studio_root: str | Path,
    *,
    desktop_uid: int = 1000,
    desktop_gid: int = 1000,
    broker_ipc_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Set commercial-parity UNIX file modes inside `studio_root`.

    - Binary-equivalent formats (.FCStd, .kicad_pcb, .sla, .sfd, .blend, .xcf, .ora, .tmx, .ui, ...):
      owned by `desktop_uid:desktop_gid`, mode `0600` (invisible to raw `UID 2000` regex tampering,
      accessible strictly via `oai-brokerd` engine calls and live `:99` GUI).
    - Open-container formats (.xlsx, .ods, .odt, .docx, .odp, .pptx):
      owned by `desktop_uid:desktop_gid`, mode `0644` (readable for verification, mutated only via
      `oai office` with live-window lock enforcement or via live `:99` GUI).
    """
    sroot = Path(studio_root)
    counts = {"opaque_0600": 0, "open_container_0644": 0, "other_0644": 0}
    if broker_ipc_dir is not None:
        ipc = Path(broker_ipc_dir)
        ipc.mkdir(parents=True, exist_ok=True)
        os.chown(ipc, desktop_uid, desktop_gid)
        os.chmod(ipc, 0o755)
    if not sroot.is_dir():
        return counts
    os.chown(sroot, desktop_uid, desktop_gid)
    os.chmod(sroot, 0o755)
    for item in sroot.rglob("*"):
        if item.is_symlink():
            continue
        if item.name.startswith(".~lock.") or item.name.endswith(".lck") or item.name.startswith("~"):
            continue
        os.chown(item, desktop_uid, desktop_gid)
        if item.is_dir():
            os.chmod(item, 0o755)
            continue
        pol = classify_extension_policy(item)
        if pol == "opaque_engine_managed":
            os.chmod(item, 0o600)
            counts["opaque_0600"] += 1
        elif pol == "open_container_with_live_lock":
            os.chmod(item, 0o644)
            counts["open_container_0644"] += 1
        else:
            os.chmod(item, 0o644)
            counts["other_0644"] += 1
    return counts


def build_benchmark_docker_mounts(
    episode_root: str | Path,
    *,
    desktop_user_home: str = "/home/user",
    cli_user_home: str = "/home/cli_user",
) -> dict[str, list[str]]:
    """Generate clean Docker `-v` mount lists for Desktop (`UID 1000`) and Agent CLI (`UID 2000`).

    Bridges `~/Downloads`, `~/.local/share/fonts`, and `/workspace` rw across CLI and GUI while
    keeping X11 auth, browser HttpOnly cookies (`~/.config/chromium`), and `/opt/shared_backend`
    isolated inside the Desktop container, connected via `/run/oai/broker.sock`.
    """
    ep = Path(episode_root).resolve()
    ws = ep / "workspace"
    studio = ep / "studio_project"
    downloads = ep / "shared_downloads"
    fonts = ep / "shared_user_fonts"
    plugins = ep / "shared_user_plugins"
    oai_ipc = ep / "oai_ipc"
    backend = ep / "shared_backend"
    for d in (ws, studio, downloads, fonts, plugins, oai_ipc, backend):
        d.mkdir(parents=True, exist_ok=True)

    desktop_mounts = [
        "-v", f"{ws}:/workspace",
        "-v", f"{studio}:/srv/studio_project",
        "-v", f"{downloads}:{desktop_user_home}/Downloads",
        "-v", f"{fonts}:{desktop_user_home}/.local/share/fonts",
        "-v", f"{plugins}:{desktop_user_home}/.local/share/oai_plugins",
        "-v", f"{oai_ipc}:/run/oai",
        "-v", f"{backend}:/opt/shared_backend",
    ]
    cli_mounts = [
        "-v", f"{ws}:/workspace",
        "-v", f"{studio}:/srv/studio_project",
        "-v", f"{downloads}:{cli_user_home}/Downloads",
        "-v", f"{fonts}:{cli_user_home}/.local/share/fonts",
        "-v", f"{plugins}:{cli_user_home}/.local/share/oai_plugins",
        "-v", f"{oai_ipc}:/run/oai",
    ]
    return {"desktop_mounts": desktop_mounts, "cli_mounts": cli_mounts}


def build_dual_uid_init_shell(
    *,
    desktop_user: str = "user",
    desktop_uid: int = 1000,
    cli_user: str = "cli_user",
    cli_uid: int = 2000,
    shared_group: str = "oai_ws",
    shared_gid: int = 2500,
) -> str:
    """Return idempotent shell commands initializing a commercial-parity dual-UID container."""
    return (
        f"groupadd -f -g {desktop_uid} desk_priv >/dev/null 2>&1 || true; "
        f"groupadd -f -g {shared_gid} {shared_group} >/dev/null 2>&1 || true; "
        f"id -u {desktop_user} >/dev/null 2>&1 || useradd -m -u {desktop_uid} -g {desktop_uid} -s /bin/bash {desktop_user}; "
        f"id -u {cli_user} >/dev/null 2>&1 || useradd -m -u {cli_uid} -g {shared_gid} -s /bin/bash {cli_user}; "
        f"usermod -aG {shared_group} {desktop_user} >/dev/null 2>&1 || true; "
        f"usermod -aG {shared_group} {cli_user} >/dev/null 2>&1 || true; "
        f"mkdir -p /run/user/{desktop_uid} /run/oai /srv/studio_project /workspace "
        f"/home/{desktop_user}/.config/openbox /home/{desktop_user}/.local/share/fonts /home/{desktop_user}/Downloads; "
        f"chown -R {desktop_uid}:{desktop_uid} /run/user/{desktop_uid} /run/oai /srv/studio_project /home/{desktop_user}; "
        f"chmod 700 /run/user/{desktop_uid}; "
        f"chmod 755 /srv/studio_project /run/oai; "
        f"chown -R {cli_uid}:{shared_gid} /workspace /home/{desktop_user}/Downloads; "
        f"chmod -R 2775 /workspace /home/{desktop_user}/Downloads"
    )
