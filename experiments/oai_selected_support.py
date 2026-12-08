"""Shared `OpenAppInterfaces` (`oai`) runtime integration helpers for Selected-Cases runners."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shlex
import subprocess
import threading
from typing import Any

from open_app_interfaces.benchmark_hooks import generate_agent_runtime_notes
from tasks.curated_23cases_v1.oai_case_mapping import (
    GLOBAL_BLOCKED_PATHS,
    CaseOaiConfig,
    get_case_oai_config,
)
from tasks.curated_23cases_v1.peer_dispatch_policy import DISPATCH_POLICY_BY_ID
from tasks.selected_next_v1.dispatch_policy import SN_DISPATCH_POLICY_BY_ID

OAI_MCP_TOML_BLOCK = """
[mcp_servers.open_app_interfaces]
command = "python3"
args = ["/bridge/mcp_proxy.py", "open_app_interfaces"]
enabled = true
required = true
startup_timeout_sec = 45
tool_timeout_sec = 240
default_tools_approval_mode = "approve"
"""


def is_oai_enabled_for_task(task_id: str) -> bool:
    if os.environ.get("PARAGUI_DISABLE_OAI", "").strip() == "1":
        return False
    cfg = get_case_oai_config(task_id)
    return bool(cfg and cfg.reworked and cfg.oai_apps)


def is_blind_cotenant_task(task_id: str) -> bool:
    pol = DISPATCH_POLICY_BY_ID.get(task_id) or SN_DISPATCH_POLICY_BY_ID.get(task_id)
    if pol is None:
        return False
    return not bool(pol.peer_aware_in_shared)


def inject_oai_codex_mcp_block(config_toml: str, task_id: str) -> str:
    if not is_oai_enabled_for_task(task_id):
        return config_toml
    if "[mcp_servers.open_app_interfaces]" in config_toml:
        return config_toml
    return config_toml.rstrip() + "\n" + OAI_MCP_TOML_BLOCK


def build_oai_agent_prompt_header(
    *,
    task_id: str,
    role: str,
    gui_driver: str,
    studio_dir: str | None = None,
    extra_shared_note: str = "",
) -> str | None:
    if not is_oai_enabled_for_task(task_id):
        return None
    cfg = get_case_oai_config(task_id)
    assert cfg is not None
    b = chr(96)
    sess_id = f"s_{role[:10]}"
    s_dir = studio_dir or cfg.studio_dir
    notes = generate_agent_runtime_notes(
        enabled_apps=list(cfg.oai_apps),
        workspace="/workspace",
        studio_root=s_dir,
        downloads_dir="~/Downloads",
    )
    if gui_driver == "qwen_cua":
        drv_line = (
            f"- Desktop GUI MCP server: {b}qwen_cua_driver{b} (pass {b}session={json.dumps(sess_id)}{b} where supported) "
            f"for live 1920x1080 desktop inspection, window focus/close/save, visual exhibits, reference manuals, and authenticated browser portals.\n"
        )
    else:
        drv_line = f"- Desktop GUI MCP server: {b}desktop{b} (1280x720 normalized screen coordinates).\n"

    dl_desc = f"private {b}~/Downloads{b}" if is_blind_cotenant_task(task_id) else f"shared {b}~/Downloads{b}"
    extra_line = f"- {extra_shared_note.strip()}\n" if extra_shared_note.strip() else ""
    return (
        f"{notes}"
        f"{drv_line}"
        f"- Programmatic App Interfaces MCP server: {b}open_app_interfaces{b} ({b}oai_<app>__<op>{b} tools; {b}oai{b} CLI is also in {b}PATH{b} inside {b}guest_bash{b}). Mutating adapters enforce {b}LOCKED_BY_LIVE_GUI{b} while a file is open on the live desktop.\n"
        f"- Workstation shell MCP tool: {b}guest_bash{b} (runs in {b}/workspace{b} with {dl_desc} and {b}~/.local/share/fonts{b}).\n"
        f"{extra_line}\n"
    )


def prepare_oai_dirs(base_dir: Path) -> dict[str, Path]:
    ipc = base_dir / "oai_ipc"
    dl = base_dir / "oai_shared_downloads"
    fonts = base_dir / "oai_shared_fonts"
    for p in (ipc, dl, fonts):
        p.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(p, 0o777)
        except OSError:
            pass
    return {"oai_ipc": ipc, "oai_downloads": dl, "oai_fonts": fonts}


def oai_desk_mounts(code_root: Path, oai_dirs: dict[str, Path], mount_downloads_and_fonts: bool = True) -> list[str]:
    mounts = [
        "-v", f"{code_root / 'open_app_interfaces'}:/opt/oai_pkg/open_app_interfaces:ro",
        "-v", f"{oai_dirs['oai_ipc']}:/run/oai",
        "-v", f"{oai_dirs['oai_fonts']}:/home/user/.local/share/fonts",
    ]
    if mount_downloads_and_fonts:
        mounts.extend(["-v", f"{oai_dirs['oai_downloads']}:/home/user/Downloads"])
    return mounts


def oai_role_mounts(
    code_root: Path,
    oai_dirs: dict[str, Path],
    mount_downloads_and_fonts: bool = True,
    *,
    task_id: str = "",
    role_name: str = "",
) -> list[str]:
    mounts = [
        "-v", f"{code_root / 'open_app_interfaces'}:/opt/oai_pkg/open_app_interfaces:ro",
        "-v", f"{oai_dirs['oai_ipc']}:/run/oai",
        "-v", f"{oai_dirs['oai_fonts']}:/home/cli_user/.local/share/fonts",
    ]
    if mount_downloads_and_fonts:
        if task_id and role_name and is_blind_cotenant_task(task_id):
            role_dl = oai_dirs["oai_downloads"].parent / f"oai_role_dl_{role_name}"
            role_dl.mkdir(parents=True, exist_ok=True)
            try:
                os.chmod(role_dl, 0o777)
            except OSError:
                pass
            mounts.extend(["-v", f"{role_dl}:/home/cli_user/Downloads"])
        else:
            mounts.extend(["-v", f"{oai_dirs['oai_downloads']}:/home/cli_user/Downloads"])
    return mounts


def start_oai_broker_in_desk(
    container_name: str,
    task_id: str,
    *,
    studio_dirs: list[str] | None = None,
    uno_pipe: str | None = None,
    xauthority: str = "/run/user/1000/x99.auth",
    prefer_studio_ui: bool = False,
) -> None:
    if not is_oai_enabled_for_task(task_id):
        return
    cfg: CaseOaiConfig | None = get_case_oai_config(task_id)
    assert cfg is not None
    s_dirs = studio_dirs if studio_dirs is not None else [cfg.studio_dir]
    u_pipe = uno_pipe if uno_pipe is not None else cfg.uno_pipe
    blocked = sorted(set(GLOBAL_BLOCKED_PATHS) | set(cfg.extra_blocked_paths))
    roe_tables = sorted(set(cfg.restricted_sqlite_tables))

    desk_u = "user"
    desk_uid = 1000
    desk_gid = 1000
    desk_home = "/home/user"
    if prefer_studio_ui:
        chk_u = subprocess.run(
            ["docker", "exec", container_name, "bash", "-lc", "id -u studio_ui 2>/dev/null && id -g studio_ui 2>/dev/null"],
            capture_output=True, text=True, timeout=10,
        )
        if chk_u.returncode == 0:
            pts = chk_u.stdout.strip().splitlines()
            if len(pts) >= 2 and pts[0].isdigit() and pts[1].isdigit():
                desk_u = "studio_ui"
                desk_uid = int(pts[0])
                desk_gid = int(pts[1])
                desk_home = "/home/studio_ui"

    perm_py = (
        "import os\n"
        "from pathlib import Path\n"
        "from open_app_interfaces.sandbox_layout import apply_studio_file_permissions\n"
        f"for sd in {json.dumps(s_dirs)}:\n"
        "    if os.path.isdir(sd):\n"
        f"        apply_studio_file_permissions(sd, desktop_uid={desk_uid}, desktop_gid={desk_gid}, broker_ipc_dir='/run/oai')\n"
        "        exp_d = Path(sd) / 'exports'\n"
        "        if exp_d.is_dir():\n"
        f"            os.chown(exp_d, {desk_uid}, 2500)\n"
        "            os.chmod(exp_d, 0o2775)\n"
    )
    setup_sh = (
        "groupadd -f -g 2500 oai_ws >/dev/null 2>&1 || true; "
        f"usermod -aG oai_ws {desk_u} >/dev/null 2>&1 || true; "
        f"usermod -aG 0 {desk_u} >/dev/null 2>&1 || true; "
        "mkdir -p /run/oai /home/user/Downloads /home/user/.local/share/fonts; "
        f"chown {desk_uid}:{desk_gid} /run/oai && chmod 755 /run/oai; "
        f"chown -R {desk_uid}:2500 /home/user/Downloads /home/user/.local/share/fonts; "
        "chmod -R 2775 /home/user/Downloads /home/user/.local/share/fonts; "
        "if [ -d /ws_root ]; then chgrp -R 2500 /ws_root 2>/dev/null || true; chmod -R ug+rwX,o+rX /ws_root 2>/dev/null || true; find /ws_root -type d -exec chmod 2775 {} + 2>/dev/null || true; fi; "
        f"PYTHONPATH=/opt/oai_pkg python3 -c {shlex.quote(perm_py)}"
    )
    cp_s = subprocess.run(["docker", "exec", container_name, "bash", "-lc", setup_sh], capture_output=True, text=True, timeout=45)
    if cp_s.returncode != 0:
        raise RuntimeError(f"oai setup_sh failed ({cp_s.returncode}): {cp_s.stderr[-800:]}")

    broker_cmd = [
        "docker", "exec", "-d", "--user", f"{desk_uid}:2500",
        "-e", "PYTHONPATH=/opt/oai_pkg",
        "-e", "DISPLAY=:99",
        "-e", f"XAUTHORITY={xauthority}",
        "-e", f"HOME={desk_home}",
        "-e", f"OAI_UNO_PIPE={u_pipe}",
        container_name,
        "python3", "-m", "open_app_interfaces.broker",
        "--socket", "/run/oai/broker.sock",
        "--display", ":99",
        "--xauthority", xauthority,
        "--uno-pipe", u_pipe,
        "--blocked-paths", ",".join(blocked),
        "--restricted-sqlite-tables", ",".join(roe_tables),
    ]
    subprocess.run(broker_cmd, check=True, capture_output=True, timeout=20)
    subprocess.run(
        ["docker", "exec", container_name, "bash", "-lc", "for _i in $(seq 1 40); do [ -S /run/oai/broker.sock ] && break; sleep 0.2; done; test -S /run/oai/broker.sock"],
        check=True,
        capture_output=True,
        timeout=15,
    )


def post_exec_oai_ws_sync(container_name: str, task_id: str, studio_dirs: list[str] | None = None) -> None:
    """Sync `/ws_root` group permissions after `guest_bash` while preserving `0600` opaque studio files."""
    if not is_oai_enabled_for_task(task_id):
        return
    cfg = get_case_oai_config(task_id)
    assert cfg is not None
    s_dirs = studio_dirs if studio_dirs is not None else [cfg.studio_dir]
    perm_py = (
        "import os\n"
        "from open_app_interfaces.sandbox_layout import apply_studio_file_permissions\n"
        f"for sd in {json.dumps(s_dirs)}:\n"
        "    if os.path.isdir(sd):\n"
        "        apply_studio_file_permissions(sd, desktop_uid=1000, desktop_gid=1000)\n"
    )
    sh = (
        "if [ -d /ws_root ]; then chgrp -R 2500 /ws_root 2>/dev/null || true; chmod -R ug+rwX,o+rX /ws_root 2>/dev/null || true; fi; "
        f"PYTHONPATH=/opt/oai_pkg python3 -c {shlex.quote(perm_py)}"
    )
    subprocess.run(["docker", "exec", container_name, "bash", "-lc", sh], capture_output=True, timeout=15)


def configure_oai_in_role_container(rc_name: str, task_id: str, path_map: str) -> None:
    if not is_oai_enabled_for_task(task_id):
        return
    wrapper = (
        "#!/bin/sh\n"
        "export PYTHONPATH=/opt/oai_pkg\n"
        "export OAI_BROKER_SOCK=/run/oai/broker.sock\n"
        f"export OAI_PATH_MAP={shlex.quote(path_map)}\n"
        "exec python3 -m open_app_interfaces.cli \"$@\"\n"
    )
    sh = (
        "groupadd -f -g 2500 oai_ws >/dev/null 2>&1 || true; "
        "id -u cli_user >/dev/null 2>&1 || useradd -m -u 2000 -g 0 -s /bin/bash cli_user; "
        "usermod -aG oai_ws cli_user >/dev/null 2>&1 || true; "
        "mkdir -p /home/cli_user/Downloads /home/cli_user/.local/share/fonts; "
        "chmod -R ug+rwX /workspace 2>/dev/null || true; "
        f"printf '%s' {shlex.quote(wrapper)} > /usr/local/bin/oai && chmod 755 /usr/local/bin/oai"
    )
    subprocess.run(["docker", "exec", rc_name, "bash", "-lc", sh], check=True, capture_output=True, timeout=25)


class OaiRoleMcpHelper:
    """Manages per-role `open_app_interfaces.mcp_server` over stdio inside `rc_name` (`UID 2000`)."""

    def __init__(self, rc_name: str, task_id: str, role: str, path_map: str) -> None:
        self.enabled = is_oai_enabled_for_task(task_id)
        self.oai_calls = 0
        self.oai_live_lock_hits = 0
        self._proc: subprocess.Popen[str] | None = None
        self._lock = threading.Lock()
        self._rid = 0
        self.tools: list[dict[str, Any]] = []

        if not self.enabled:
            return
        cfg = get_case_oai_config(task_id)
        assert cfg is not None
        self._proc = subprocess.Popen(
            [
                "docker", "exec", "-i", "--user", "2000:2500",
                "-e", "PYTHONPATH=/opt/oai_pkg",
                "-e", "OAI_BROKER_SOCK=/run/oai/broker.sock",
                "-e", f"OAI_PATH_MAP={path_map}",
                "-e", "HOME=/home/cli_user",
                rc_name,
                "python3", "-m", "open_app_interfaces.mcp_server",
                "--socket", "/run/oai/broker.sock",
                "--apps", ",".join(cfg.oai_apps),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
        )
        self._rpc("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": f"oai-{role[:12]}", "version": "1.0"},
        })
        self.tools = self._rpc("tools/list", {}).get("tools") or []

    def _rpc(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        assert self._proc is not None and self._proc.stdin is not None and self._proc.stdout is not None
        with self._lock:
            self._rid += 1
            rid = self._rid
            self._proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": rid, "method": method, "params": params}) + "\n")
            self._proc.stdin.flush()
            while True:
                ln = self._proc.stdout.readline()
                if not ln:
                    raise RuntimeError(f"oai-mcp closed stdout ({method})")
                msg = json.loads(ln)
                if msg.get("id") == rid:
                    if "error" in msg:
                        raise RuntimeError(str(msg["error"]))
                    return msg.get("result") or {}

    def call(self, name: str, arguments: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        self.oai_calls += 1
        out = self._rpc("tools/call", {"name": name, "arguments": arguments or {}})
        raw_txt = ((out.get("content") or [{}])[0]).get("text", "")
        hit_lock = "LOCKED_BY_LIVE_GUI" in raw_txt
        if hit_lock:
            self.oai_live_lock_hits += 1
        return out, hit_lock

    def close(self) -> None:
        if self._proc is not None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=3)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
            self._proc = None
