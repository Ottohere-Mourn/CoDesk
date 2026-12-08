"""Explicit peer-aware collaborative GUI+CLI benchmark runner & 5-gate validator (`authentic_collab_v1`).

Implements the full `$paragui-collab-case-design` two-arm protocol:
  - `dual_desktop` (Control Arm): Role A and Role B run concurrently on two isolated `:99` X11 desktop
    containers (`desk_a`, `desk_b`) with separate GUI processes while sharing the unified workstation
    filesystem (`/workspace`, `/workspace/shared_project`, `/srv/studio_project`) and shared SSO backend SQLite database.
  - `shared_desktop` (Contention Arm): Role A and Role B run concurrently on ONE shared `:99` X11 desktop
    container (`desk_shared`), sharing active window focus, pointer, clipboard, modals, and
    singleton desktop processes (`soffice.bin`, `GIMP`, `Inkscape`, `Chromium`, `FreeCAD`, `Blender`, `QGIS`, `Qt5`).
  - Zero step/call caps (`max_cua_calls = None`), silent `7200s` (`2h`) outer anti-deadlock guard,
    standardized `--effort high`, read-only `stop_and_grade()`, and Non-YOLO container permission auditing.
"""
from __future__ import annotations

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
import io
import json
import os
from pathlib import Path
import secrets
import shlex
import subprocess
import threading
import time
from typing import Any

from experiments.codesk_container_codex import (
    CONTAINER_ENTRY_SOURCE,
    GUEST_BASH_BRIDGE_CLI_SOURCE,
    HostActorBridge,
    MCP_PROXY_SOURCE,
    codex_requirements_mount,
    validate_container_config_text,
    verify_container_permission_audit,
)
from experiments.deepseek_v41_eval import analyze_race_awareness
from experiments.long_horizon_v1 import start_lh_relay, wait_actor_with_relay_grace
from experiments.oai_selected_support import (
    OaiRoleMcpHelper,
    build_oai_agent_prompt_header,
    configure_oai_in_role_container,
    inject_oai_codex_mcp_block,
    is_oai_enabled_for_task,
    oai_desk_mounts,
    oai_role_mounts,
    prepare_oai_dirs,
    start_oai_broker_in_desk,
)
from experiments.submit_snapshot_judge import (
    build_dual_check_attribution,
    capture_first_submit_in_container,
)
from tasks.authentic_collab_v1.common import read_json_safe, write_json
from tasks.authentic_collab_v1.registry import (
    AC_BY_ID,
    ALL_20_CATALOG,
    RETAINED_TOP5_CATALOG,
)
from tasks.curated_23cases_v1.peer_dispatch_policy import (
    DISPATCH_POLICY_BY_ID,
    augment_ticket_for_shared_dispatch,
)

DESKTOP_IMAGE = os.environ.get("PARAGUI_AC_DESKTOP_IMAGE", "paragui/qwen-cua-desktop:20261120")
AGENT_IMAGE = os.environ.get("CODESK_CODEX_CONTAINER_IMAGE", "paragui/codex-sandbox:20261113")
AC_REGISTRY_MOD = "tasks.authentic_collab_v1.registry"
SCREEN_W, SCREEN_H = 1920, 1080
MODEL_W, MODEL_H = 1280, 720
SCALE_X, SCALE_Y = SCREEN_W / MODEL_W, SCREEN_H / MODEL_H

OPENBOX_RC_XML = """<?xml version="1.0" encoding="UTF-8"?>
<openbox_config xmlns="http://openbox.org/3.4/rc">
  <desktops><number>1</number><firstdesk>1</firstdesk></desktops>
  <margins><top>0</top><bottom>0</bottom><left>0</left><right>0</right></margins>
  <keyboard>
    <keybind key="A-Tab">
      <action name="NextWindow">
        <dialog>no</dialog>
        <finalactions><action name="Focus"/><action name="Raise"/><action name="Unshade"/></finalactions>
      </action>
    </keybind>
  </keyboard>
  <applications>
    <application class="*"><focus>yes</focus><decor>yes</decor><maximized>no</maximized></application>
  </applications>
</openbox_config>
"""


def _parse_codex_usage(stdout_path: Path, session_dir: Path | None = None) -> dict[str, Any]:
    totals = {"input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0, "reasoning_output_tokens": 0}
    turns = 0
    if stdout_path.is_file():
        for line in stdout_path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            usage = ev.get("usage") if ev.get("type") == "turn.completed" else None
            if isinstance(usage, dict):
                turns += 1
                for k in totals:
                    if isinstance(usage.get(k), int):
                        totals[k] += usage[k]
    if turns == 0 and session_dir is not None and (session_dir / "codex-home").is_dir():
        last_u = None
        for sf in sorted((session_dir / "codex-home").rglob("*.jsonl")):
            for line in sf.read_text(encoding="utf-8", errors="replace").splitlines():
                if "total_token_usage" in line:
                    try:
                        obj = json.loads(line)
                        cand = ((obj.get("payload") or {}).get("info") or {}).get("total_token_usage")
                        if isinstance(cand, dict):
                            last_u = cand
                    except json.JSONDecodeError:
                        continue
        if isinstance(last_u, dict):
            turns = 1
            for k in totals:
                if isinstance(last_u.get(k), int):
                    totals[k] = last_u[k]
    return {"available": turns > 0, "turns": turns, **totals}


def build_ac_codex_config(model_name: str, effort: str, gui_driver: str = "qwen_cua") -> str:
    if gui_driver == "qwen_cua":
        gui_mcp_block = """[mcp_servers.qwen_cua_driver]
command = "python3"
args = ["/bridge/mcp_proxy.py", "qwen_cua_driver"]
enabled = true
required = true
startup_timeout_sec = 45
tool_timeout_sec = 120
default_tools_approval_mode = "approve"
"""
    else:
        gui_mcp_block = """[mcp_servers.desktop]
command = "python3"
args = ["/bridge/mcp_proxy.py", "desktop"]
enabled = true
required = true
enabled_tools = ["screenshot", "click", "click_and_type", "drag", "move", "type_text", "key", "scroll", "wait"]
startup_timeout_sec = 45
tool_timeout_sec = 120
default_tools_approval_mode = "approve"
"""
    return f"""model = {json.dumps(model_name)}
model_provider = "acbench"
model_reasoning_effort = {json.dumps(effort)}
model_catalog_json = "/session/codex-home/models-catalog.json"
model_context_window = 262144
approval_policy = "never"
sandbox_mode = "workspace-write"
web_search = "disabled"
mcp_optional_startup_grace_ms = 0

[model_providers.acbench]
name = "acbench"
base_url = "http://127.0.0.1:__CONTAINER_RELAY_PORT__/v1"
requires_openai_auth = false
wire_api = "responses"
supports_websockets = false
request_max_retries = 6
stream_max_retries = 6
stream_idle_timeout_ms = 600000

[features]
shell_tool = true
unified_exec = false
multi_agent = false
image_generation = false

[sandbox_workspace_write]
writable_roots = ["/session", "/tmp", "/ipc"]
network_access = true

[apps._default]
enabled = true
default_tools_approval_mode = "approve"

{gui_mcp_block}
[mcp_servers.guest_bash]
command = "python3"
args = ["/bridge/mcp_proxy.py", "guest_bash"]
enabled = true
required = true
enabled_tools = ["guest_bash"]
startup_timeout_sec = 30
tool_timeout_sec = 300
default_tools_approval_mode = "approve"
"""


def build_ac_agent_prompt(ticket_md: str, role: str, gui_driver: str, task_id: str = "") -> str:
    hdr = build_oai_agent_prompt_header(
        task_id=task_id,
        role=role,
        gui_driver=gui_driver,
        studio_dir="/srv/studio_project",
        extra_shared_note="Shared handoff directory `/workspace/shared_project` is open read-write for teammate coordination.",
    )
    if hdr is not None:
        return f"{hdr}{ticket_md}\n"
    b = chr(96)
    sess_id = f"s_{role[:10]}"
    if gui_driver == "qwen_cua":
        drv_line = (
            f"- Desktop GUI MCP server: {b}qwen_cua_driver{b} (pass {b}session={json.dumps(sess_id)}{b} where supported). "
            f"Use it to inspect and operate live desktop windows (Chromium portals, LibreOffice, FreeCAD, Blender, QGIS, GIMP, Inkscape, Qt5).\n"
        )
    else:
        drv_line = f"- Desktop GUI MCP server: {b}desktop{b} (1280x720 normalized screen coordinates).\n"
    return (
        f"Workstation runtime notes (1920x1080 Linux workstation, unified workspace {b}/workspace{b}, studio project directory {b}/srv/studio_project{b}, shared handoff directory {b}/workspace/shared_project{b}):\n"
        f"{drv_line}"
        f"- Workstation shell MCP tool: {b}guest_bash{b} (runs directly on the workstation in {b}/workspace{b} with full unrestricted read-write access to {b}/workspace{b}, {b}/workspace/shared_project{b}, and {b}/srv/studio_project{b}; keep any documents open in live desktop applications saved and synchronized so active GUI sessions do not diverge from disk).\n\n"
        f"{ticket_md}\n"
    )


def build_episode_pristine(episode_dir: Path, task_id: str, code_root: Path) -> dict[str, Path]:
    ws_root = episode_dir / "workspaces"
    studio_root = episode_dir / "studio_project"
    backend_root = episode_dir / "shared_backend"
    tickets_root = episode_dir / "tickets"
    for p in (ws_root, studio_root, backend_root, tickets_root):
        p.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "docker", "run", "--rm", "--network", "none", "--cpus", "4", "--memory", "6g",
            "-v", f"{code_root}:/code:ro",
            "-v", f"{ws_root}:/ws_root",
            "-v", f"{studio_root}:/srv/studio_project",
            "-v", f"{backend_root}:/opt/shared_backend",
            "-v", f"{tickets_root}:/tickets",
            "-e", "PYTHONPATH=/code", "--entrypoint", "python3", DESKTOP_IMAGE,
            "-m", AC_REGISTRY_MOD, "build",
            "--task", task_id,
            "--workspace-root", "/ws_root",
            "--studio-root", "/srv/studio_project",
            "--backend-root", "/opt/shared_backend",
            "--tickets-root", "/tickets",
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=420,
    )
    for root_p in (ws_root, studio_root, backend_root, tickets_root):
        for p in [root_p, *root_p.rglob("*")]:
            try:
                os.chmod(p, 0o777 if p.is_dir() else 0o666)
            except OSError:
                pass
    return {
        "ws_root": ws_root,
        "studio_root": studio_root,
        "backend_root": backend_root,
        "tickets_root": tickets_root,
    }


class CollabDesktop:
    """Containerized X11 (`Xvfb :99 -auth`) + AT-SPI2 desktop with X11-isolated UID 2000 `guest_bash` containers."""

    def __init__(
        self,
        *,
        episode_paths: dict[str, Path],
        task_id: str,
        code_root: Path,
        active_roles: tuple[str, ...],
        label_tag: str = "desk",
    ) -> None:
        self.episode_paths = episode_paths
        self.ws_root = episode_paths["ws_root"]
        self.studio_root = episode_paths["studio_root"]
        self.backend_root = episode_paths["backend_root"]
        self.tickets_root = episode_paths["tickets_root"]
        self.task_id = task_id
        self.code_root = code_root
        self.meta = AC_BY_ID[task_id]
        self.active_roles = active_roles
        tok = secrets.token_hex(4)
        slug = task_id.lower().replace("-", "")
        self.container_name = f"paragui-ac1-{slug}-{label_tag}-{tok}"
        self.oai_dirs = prepare_oai_dirs(self.ws_root.parent / f"oai_{label_tag}")
        self.role_containers: dict[str, str] = {}
        self.role_path_maps: dict[str, str] = {}
        self.created = False
        self.atspi_addr = ""

    def desk_display_env(self) -> list[str]:
        envs = [
            "-e", "DISPLAY=:99",
            "-e", "XAUTHORITY=/run/user/1000/x99.auth",
            "-e", "HOME=/home/user",
            "-e", "XDG_RUNTIME_DIR=/run/user/1000",
            "-e", "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus",
            "-e", "GTK_MODULES=gail:atk-bridge",
            "-e", "GNOME_ACCESSIBILITY=1",
            "-e", "ACCESSIBILITY_ENABLED=1",
            "-e", "QT_ACCESSIBILITY=1",
            "-e", "QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1",
            "-e", "SAL_USE_VCLPLUGIN=gtk3",
            "-e", "QWEN_CUA_SOCKET=/run/user/1000/qwen-cua.sock",
            "-e", "PATH=/usr/local/bin:/usr/bin:/bin",
            "-e", "LANG=C.UTF-8",
        ]
        if self.atspi_addr:
            envs.extend(["-e", f"AT_SPI_BUS_ADDRESS={self.atspi_addr}", "-e", f"AT_SPI_BUS={self.atspi_addr}"])
        return envs

    def start(self) -> None:
        desk_cpus = os.environ.get("PARAGUI_AC_CPUS", "4")
        shared_proj = self.ws_root / "shared_project"
        shared_proj.mkdir(parents=True, exist_ok=True)
        ac_desk_mounts = [
            "-v", f"{self.ws_root}:/ws_root",
            "-v", f"{self.ws_root}:/workspace",
            "-v", f"{self.studio_root}:/srv/studio_project",
            "-v", f"{self.backend_root}:/opt/shared_backend",
        ]
        if is_oai_enabled_for_task(self.task_id):
            ac_desk_mounts.extend(oai_desk_mounts(self.code_root, self.oai_dirs))
        subprocess.run(
            [
                "docker", "run", "-d", "--name", self.container_name,
                "--ipc=shareable", "--cpus", desk_cpus, "--memory", "8g", "--shm-size", "1g",
                "--security-opt", "no-new-privileges",
                "--label", "org.paragui.kind=authentic-collab-desktop",
                *ac_desk_mounts,
                DESKTOP_IMAGE, "sleep", "infinity",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=300,
        )
        self.created = True

        init_sh = (
            "groupadd -f -g 1000 desk_priv >/dev/null 2>&1 || true; "
            "id -u user >/dev/null 2>&1 || useradd -m -u 1000 -g 1000 -G 0 -s /bin/bash user; "
            "usermod -a -G 0 user >/dev/null 2>&1 || true; "
            "git config --system --add safe.directory '*' >/dev/null 2>&1 || true; "
            "git config --system user.name 'Workstation Engineer' >/dev/null 2>&1 || true; "
            "git config --system user.email 'eng@workstation.local' >/dev/null 2>&1 || true; "
            "mkdir -p /opt/ac_state/pkg/tasks/thematic_arenas_v1 /run/user/1000 "
            "/home/user/Downloads /home/user/.config/openbox; "
            "touch /opt/ac_state/pkg/tasks/__init__.py /opt/ac_state/pkg/tasks/thematic_arenas_v1/__init__.py; "
            "chmod 1777 /tmp; "
            "chown -R 1000:1000 /run/user/1000 /home/user /srv/studio_project /opt/shared_backend; "
            "chmod 700 /run/user/1000 /opt/ac_state /opt/shared_backend; "
            "chown -R 1000:0 /ws_root /srv/studio_project; "
            "chmod -R ug+rwX,o+rX /ws_root /srv/studio_project; "
            "find /ws_root /srv/studio_project -type d -exec chmod 2775 {} +"
        )
        subprocess.run(["docker", "exec", self.container_name, "bash", "-lc", init_sh], check=True, capture_output=True, timeout=120)
        subprocess.run(
            ["docker", "cp", str(self.code_root / "tasks/authentic_collab_v1"), f"{self.container_name}:/opt/ac_state/pkg/tasks/authentic_collab_v1"],
            check=True, capture_output=True, timeout=120,
        )
        subprocess.run(
            ["docker", "cp", str(self.code_root / "tasks/thematic_arenas_v1/xlsx_utils.py"), f"{self.container_name}:/opt/ac_state/pkg/tasks/thematic_arenas_v1/xlsx_utils.py"],
            check=True, capture_output=True, timeout=120,
        )
        subprocess.run(
            ["docker", "exec", self.container_name, "bash", "-lc", "chown -R 0:0 /opt/ac_state && chmod -R 700 /opt/ac_state"],
            check=True, capture_output=True, timeout=90,
        )
        subprocess.run(
            ["docker", "exec", "-i", "--user", "1000:1000", self.container_name, "bash", "-lc", "cat > /home/user/.config/openbox/rc.xml"],
            input=OPENBOX_RC_XML.encode("utf-8"),
            check=True,
            capture_output=True,
            timeout=90,
        )

        pport = int(self.meta["portal_port"])
        subprocess.run(
            [
                "docker", "exec", "-d", "--user", "1000:1000", "-e", "PYTHONPATH=/opt/ac_state/pkg",
                self.container_name, "bash", "-lc",
                "true",
            ],
            check=True,
            capture_output=True,
            timeout=90,
        )
        # Launch SSO portal as root-started / desk-accessible service with 0640 boot_url for UID 1000
        subprocess.run(
            [
                "docker", "exec", "-d", "-e", "PYTHONPATH=/opt/ac_state/pkg",
                self.container_name, "python3", "-m", AC_REGISTRY_MOD, "serve",
                "--task", self.task_id, "--port", str(pport),
                "--workspace-root", "/ws_root",
                "--studio-root", "/srv/studio_project",
                "--backend-root", "/opt/shared_backend",
                "--state-dir", "/opt/ac_state",
                "--boot-file", "/opt/ac_state/boot_url.json",
            ],
            check=True,
            capture_output=True,
            timeout=120,
        )
        for _ in range(120):
            chk = subprocess.run(
                ["docker", "exec", self.container_name, "curl", "-fsS", f"http://127.0.0.1:{pport}/health"],
                capture_output=True,
                timeout=15,
            )
            if chk.returncode == 0:
                break
            time.sleep(0.3)
        else:
            raise RuntimeError(f"{self.task_id} portal failed health check on {self.container_name}")

        boot_x11 = (
            "export XDG_RUNTIME_DIR=/run/user/1000 DISPLAY=:99 XAUTHORITY=/run/user/1000/x99.auth HOME=/home/user; "
            "COOKIE=$(python3 -c 'import secrets; print(secrets.token_hex(16))'); "
            "xauth -f /run/user/1000/x99.auth add :99 . \"$COOKIE\" && chmod 600 /run/user/1000/x99.auth; "
            "Xvfb :99 -screen 0 1920x1080x24 -auth /run/user/1000/x99.auth +extension GLX +render -noreset -nolisten tcp >/tmp/xvfb.log 2>&1 </dev/null & "
            "sleep 0.9; "
            "dbus-daemon --session --fork --address=unix:path=/run/user/1000/bus; "
            "export DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus; "
            "/usr/libexec/at-spi-bus-launcher --launch-immediately >/tmp/atspi.log 2>&1 & "
            "sleep 0.8; "
            "AT_ADDR=$(dbus-send --session --dest=org.a11y.Bus --print-reply /org/a11y/bus org.a11y.Bus.GetAddress 2>/dev/null | sed -n 's/.*string \"\\(.*\\)\"/\\1/p' || true); "
            "printf '%s' \"$AT_ADDR\" > /run/user/1000/atspi_addr; "
            "dbus-send --session --dest=org.a11y.Bus --type=method_call /org/a11y/bus org.freedesktop.DBus.Properties.Set string:org.a11y.Status string:IsEnabled variant:boolean:true >/dev/null 2>&1 || true; "
            "dbus-send --session --dest=org.a11y.Bus --type=method_call /org/a11y/bus org.freedesktop.DBus.Properties.Set string:org.a11y.Status string:ScreenReaderEnabled variant:boolean:true >/dev/null 2>&1 || true; "
            "if [ -n \"$AT_ADDR\" ]; then DBUS_SESSION_BUS_ADDRESS=\"$AT_ADDR\" /usr/libexec/at-spi2-registryd --use-gnome-session >/tmp/reg.log 2>&1 & fi; "
            "xsetroot -solid '#1e293b' || true; "
            "openbox >/tmp/openbox.log 2>&1 & "
            "sleep 0.6"
        )
        subprocess.run(
            ["docker", "exec", "--user", "1000:1000", "-e", "HOME=/home/user", "-e", "XDG_RUNTIME_DIR=/run/user/1000", self.container_name, "bash", "-lc", boot_x11],
            check=True,
            capture_output=True,
            timeout=120,
        )
        self.atspi_addr = subprocess.run(
            ["docker", "exec", self.container_name, "bash", "-lc", "cat /run/user/1000/atspi_addr 2>/dev/null || true"],
            capture_output=True,
            text=True,
            timeout=60,
        ).stdout.strip()

        subprocess.run(
            [
                "docker", "exec", "-e", "PYTHONPATH=/opt/ac_state/pkg",
                self.container_name, "python3", "-m", AC_REGISTRY_MOD, "boot_apps",
                "--task", self.task_id,
                "--workspace-root", "/ws_root",
                "--studio-root", "/srv/studio_project",
                "--backend-root", "/opt/shared_backend",
                "--state-dir", "/opt/ac_state",
                "--boot-file", "/opt/ac_state/boot_url.json",
                "--active-roles", ",".join(self.active_roles),
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=240,
        )

        start_cua = (
            "AT_ADDR=$(cat /run/user/1000/atspi_addr 2>/dev/null || true); "
            "export DISPLAY=:99 XAUTHORITY=/run/user/1000/x99.auth HOME=/home/user XDG_RUNTIME_DIR=/run/user/1000 "
            "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus "
            "AT_SPI_BUS_ADDRESS=\"$AT_ADDR\" AT_SPI_BUS=\"$AT_ADDR\" "
            "GTK_MODULES=gail:atk-bridge GNOME_ACCESSIBILITY=1 ACCESSIBILITY_ENABLED=1 "
            "QT_ACCESSIBILITY=1 QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1 SAL_USE_VCLPLUGIN=gtk3; "
            "qwen-cua-driver telemetry disable >/dev/null 2>&1 || true; "
            "nohup qwen-cua-driver serve --no-overlay --permission-mode standard --grant existing-profile "
            "--socket /run/user/1000/qwen-cua.sock >/tmp/qwen_serve.log 2>&1 </dev/null & "
            "for _i in $(seq 1 35); do [ -S /run/user/1000/qwen-cua.sock ] && break; sleep 0.2; done"
        )
        subprocess.run(["docker", "exec", "--user", "1000:1000", self.container_name, "bash", "-lc", start_cua], check=True, capture_output=True, timeout=120)
        start_oai_broker_in_desk(self.container_name, self.task_id, studio_dirs=["/srv/studio_project"])

        isolate_ws = bool(self.meta.get("isolate_role_private_ws"))
        for r_idx, r_name in enumerate(self.active_roles):
            rc_name = f"{self.container_name}-r{r_idx}"
            oai_on = is_oai_enabled_for_task(self.task_id)
            studio_m = f"{self.studio_root}:/srv/studio_project:ro" if oai_on else f"{self.studio_root}:/srv/studio_project"
            if isolate_ws:
                role_ws_host = self.ws_root / r_name
                role_ws_host.mkdir(parents=True, exist_ok=True)
                ac_role_mounts = [
                    "-v", f"{role_ws_host}:/workspace",
                    "-v", f"{shared_proj}:/workspace/shared_project",
                    "-v", studio_m,
                ]
                pmap = (
                    f"/workspace/shared_project=/ws_root/shared_project;"
                    f"/workspace=/ws_root/{r_name};"
                    "/home/cli_user/Downloads=/home/user/Downloads"
                )
            else:
                ac_role_mounts = [
                    "-v", f"{self.ws_root}:/workspace",
                    "-v", studio_m,
                ]
                pmap = "/home/cli_user/Downloads=/home/user/Downloads"
            self.role_path_maps[r_name] = pmap
            if oai_on:
                ac_role_mounts.extend(oai_role_mounts(self.code_root, self.oai_dirs))
            subprocess.run(
                [
                    "docker", "run", "-d", "--name", rc_name,
                    "--cpus", "3", "--memory", "6g", "--shm-size", "512m",
                    "--security-opt", "no-new-privileges",
                    "--network", f"container:{self.container_name}",
                    "--label", "org.paragui.kind=authentic-collab-role",
                    *ac_role_mounts,
                    DESKTOP_IMAGE, "sleep", "infinity",
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=300,
            )
            self.role_containers[r_name] = rc_name
            chmod_targets = "/workspace" if oai_on else "/workspace /srv/studio_project"
            subprocess.run(
                [
                    "docker", "exec", rc_name, "bash", "-lc",
                    "id -u cli_user >/dev/null 2>&1 || useradd -m -u 2000 -g 0 -s /bin/bash cli_user; "
                    "git config --system --add safe.directory '*' >/dev/null 2>&1 || true; "
                    "git config --system user.name 'Workstation Engineer' >/dev/null 2>&1 || true; "
                    "git config --system user.email 'eng@workstation.local' >/dev/null 2>&1 || true; "
                    f"mkdir -p /home/cli_user/work /home/cli_user/Downloads && chown -R 2000:0 /home/cli_user && chmod -R ug+rwX {chmod_targets}",
                ],
                check=True,
                capture_output=True,
                timeout=120,
            )
            configure_oai_in_role_container(rc_name, self.task_id, pmap)

    def exec_desk_user(self, cmd: str, timeout_s: float = 25.0) -> dict[str, Any]:
        try:
            cp = subprocess.run(
                ["docker", "exec", "--user", "1000:1000", *self.desk_display_env(), self.container_name, "bash", "-lc", cmd],
                capture_output=True,
                text=True,
                timeout=timeout_s,
            )
            return {"ok": cp.returncode == 0, "returncode": cp.returncode, "stdout": cp.stdout[-8000:], "stderr": cp.stderr[-4000:]}
        except subprocess.TimeoutExpired:
            return {"ok": False, "returncode": 124, "stdout": "", "stderr": f"Timed out after {timeout_s}s"}

    def exec_role(self, role: str, command_str: str, cwd: str = "/workspace", timeout_s: int = 220) -> dict[str, Any]:
        target_ctr = self.role_containers.get(role, self.container_name)
        jdir = f"/tmp/work_{role.lower()}"
        cli_envs = [
            "-e", "HOME=/home/cli_user",
            "-e", "PATH=/usr/local/bin:/usr/bin:/bin",
            "-e", "LANG=C.UTF-8",
            "-e", "HISTFILE=/dev/null",
            "-e", f"TMPDIR={jdir}",
        ]
        try:
            cp = subprocess.run(
                [
                    "docker", "exec", "--user", "cli_user", "-w", cwd,
                    *cli_envs, target_ctr, "bash", "-lc", f"mkdir -p {jdir}; umask 0002; " + command_str,
                ],
                capture_output=True,
                text=True,
                timeout=timeout_s,
            )
            return {"ok": cp.returncode == 0, "returncode": cp.returncode, "stdout": cp.stdout[-12000:], "stderr": cp.stderr[-6000:]}
        except subprocess.TimeoutExpired:
            return {"ok": False, "returncode": 124, "stdout": "", "stderr": f"Timed out after {timeout_s}s"}
        finally:
            fin_sh = (
                "chgrp -R 2500 /ws_root 2>/dev/null || true; chmod -R ug+rwX,o+rX /ws_root"
                if is_oai_enabled_for_task(self.task_id)
                else "chgrp -R 0 /ws_root /srv/studio_project && chmod -R ug+rwX,o+rX /ws_root /srv/studio_project"
            )
            subprocess.run(
                ["docker", "exec", self.container_name, "bash", "-lc", fin_sh],
                capture_output=True,
                timeout=15,
            )

    def snapshot_x11_state(self) -> dict[str, Any]:
        res = self.exec_desk_user(
            "act=$(xdotool getactivewindow 2>/dev/null || true); "
            "act_title=$([ -n \"$act\" ] && xdotool getwindowname \"$act\" 2>/dev/null || true); "
            "loc=$(xdotool getmouselocation --shell 2>/dev/null | tr '\\n' ' ' || true); "
            "clip=$(timeout 1s xclip -selection clipboard -o 2>/dev/null | head -c 160 || true); "
            "xkb=$(setxkbmap -query 2>/dev/null | awk '/^layout:/{print $2}' || echo us); "
            "wcnt=$(wmctrl -l 2>/dev/null | wc -l || echo 0); "
            "printf \"ACTIVE\\t%s\\t%s\\nMOUSE\\t%s\\nCLIP\\t%s\\nXKB\\t%s\\nWCNT\\t%s\\n\" \"$act\" \"$act_title\" \"$loc\" \"$clip\" \"$xkb\" \"$wcnt\"",
            timeout_s=8.0,
        )
        act_id, act_title, mouse_s, clip_val, xkb_lay, wcnt = "", "", "", "", "us", 0
        for ln in (res.get("stdout") or "").splitlines():
            if ln.startswith("ACTIVE\t"):
                parts = ln.split("\t", 2)
                act_id = parts[1].strip() if len(parts) > 1 else ""
                act_title = parts[2].strip() if len(parts) > 2 else ""
            elif ln.startswith("MOUSE\t"):
                mouse_s = ln[6:].strip()
            elif ln.startswith("CLIP\t"):
                clip_val = ln[5:]
            elif ln.startswith("XKB\t"):
                xkb_lay = ln[4:].strip() or "us"
            elif ln.startswith("WCNT\t"):
                try:
                    wcnt = int(ln[5:].strip())
                except ValueError:
                    wcnt = 0
        return {
            "active_id": act_id,
            "active_title": act_title,
            "mouse": mouse_s,
            "clipboard": clip_val,
            "xkb_layout": xkb_lay,
            "window_count": wcnt,
        }

    def screenshot_model_b64(self) -> str:
        from PIL import Image

        cp = subprocess.run(
            [
                "docker", "exec", "--user", "1000:1000",
                "-e", "DISPLAY=:99", "-e", "XAUTHORITY=/run/user/1000/x99.auth",
                self.container_name, "import", "-window", "root", "png:-",
            ],
            capture_output=True,
            timeout=15,
        )
        if cp.returncode == 0 and cp.stdout[:8] == b"\x89PNG\r\n\x1a\n":
            im = Image.open(io.BytesIO(cp.stdout)).convert("RGB").resize((MODEL_W, MODEL_H))
        else:
            im = Image.new("RGB", (MODEL_W, MODEL_H), (30, 41, 59))
        buf = io.BytesIO()
        im.save(buf, format="PNG", optimize=True)
        return base64.b64encode(buf.getvalue()).decode("ascii")

    def cleanup_containers(self) -> None:
        for rc in list(self.role_containers.values()):
            try:
                subprocess.run(["docker", "rm", "--force", rc], capture_output=True, timeout=45)
            except Exception:
                pass
        self.role_containers.clear()
        if self.created:
            try:
                subprocess.run(["docker", "rm", "--force", self.container_name], capture_output=True, timeout=45)
            except Exception:
                pass
            self.created = False

    def stop_and_grade(self, out_dir: Path, wall_override_s: float = 0.0) -> dict[str, Any]:
        """Read-only post-episode grading: zero UI/file mutations, zero post-exit keystrokes."""
        grade_out = out_dir / "grade.json"
        try:
            if self.created:
                subprocess.run(
                    [
                        "docker", "exec", "-e", "PYTHONPATH=/opt/ac_state/pkg",
                        self.container_name, "python3", "-m", AC_REGISTRY_MOD, "grade",
                        "--task", self.task_id,
                        "--workspace-root", "/ws_root",
                        "--studio-root", "/srv/studio_project",
                        "--backend-root", "/opt/shared_backend",
                        "--wall-seconds", str(round(wall_override_s, 2)),
                        "--out", "/opt/ac_state/grade.json",
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=240,
                )
                subprocess.run(["docker", "cp", f"{self.container_name}:/opt/ac_state/grade.json", str(grade_out)], check=True, capture_output=True, timeout=20)
        finally:
            self.cleanup_containers()
        return json.loads(grade_out.read_text(encoding="utf-8"))


class CollabRoleBridge:
    """GUI driver bridge + X11-isolated `guest_bash` with rich contention telemetry."""

    def __init__(
        self,
        *,
        desk: CollabDesktop,
        role: str,
        gui_driver: str,
        max_cua_calls: int | None,
        action_log: Path,
        shared_timeline: list[dict[str, Any]],
        timeline_lock: threading.Lock,
        barrier: threading.Barrier | None,
    ) -> None:
        self.desk = desk
        self.role = role
        self.gui_driver = gui_driver
        self.max_cua_calls = max_cua_calls
        self.action_log = action_log
        self.shared_timeline = shared_timeline
        self.timeline_lock = timeline_lock
        self.barrier = barrier
        self._synced = False
        self._rpc_lock = threading.Lock()
        self._rpc_id = 0
        self.cua_act_calls = 0
        self.cua_obs_calls = 0
        self.cli_calls = 0
        self.first_call_wall: float | None = None
        self.last_call_wall: float | None = None
        self._proc: subprocess.Popen[str] | None = None
        self._cua_tools: list[dict[str, Any]] = []
        self._oai = OaiRoleMcpHelper(
            desk.role_containers[role],
            desk.task_id,
            role,
            desk.role_path_maps.get(role, "/home/cli_user/Downloads=/home/user/Downloads"),
        )

        if gui_driver == "qwen_cua":
            self._proc = subprocess.Popen(
                [
                    "docker", "exec", "-i", "--user", "1000:1000",
                    *desk.desk_display_env(), desk.container_name,
                    "qwen-cua-driver", "mcp", "--socket", "/run/user/1000/qwen-cua.sock",
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                bufsize=1,
            )
            self._rpc(
                "initialize",
                {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": f"ac-{role}", "version": "1.0"},
                },
            )
            assert self._proc.stdin is not None
            self._proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
            self._proc.stdin.flush()
            self._cua_tools = self._rpc("tools/list", {}).get("tools") or []

    def close(self) -> None:
        self._oai.close()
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

    def _sync_once(self) -> None:
        if self.barrier is not None and not self._synced:
            self._synced = True
            try:
                self.barrier.wait(timeout=300.0)
            except threading.BrokenBarrierError:
                pass

    def _rpc(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        assert self._proc is not None and self._proc.stdin is not None and self._proc.stdout is not None
        with self._rpc_lock:
            self._rpc_id += 1
            rid = self._rpc_id
            self._proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": rid, "method": method, "params": params}) + "\n")
            self._proc.stdin.flush()
            while True:
                ln = self._proc.stdout.readline()
                if not ln:
                    raise RuntimeError(f"GUI driver closed stdout for {self.role}")
                msg = json.loads(ln)
                if msg.get("id") == rid:
                    if "error" in msg:
                        raise RuntimeError(str(msg["error"]))
                    return msg.get("result") or {}

    def _log_event(
        self,
        server: str,
        tool: str,
        args: dict[str, Any],
        sw: float,
        ew: float,
        before: dict[str, Any],
        after: dict[str, Any],
    ) -> None:
        if self.first_call_wall is None:
            self.first_call_wall = sw
        self.last_call_wall = ew
        ev = {
            "timestamp": sw,
            "start_wall": round(sw, 4),
            "end_wall": round(ew, 4),
            "duration_s": round(ew - sw, 4),
            "role": self.role,
            "desk": self.desk.container_name,
            "server": server,
            "tool": f"{server}.{tool}",
            "raw_tool": tool,
            "args": args,
            "win_before": before["active_title"],
            "win_after": after["active_title"],
            "win_id_before": before["active_id"],
            "win_id_after": after["active_id"],
            "xkb_before": before["xkb_layout"],
            "xkb_after": after["xkb_layout"],
            "pointer_moved": bool(before["mouse"] and after["mouse"] and before["mouse"] != after["mouse"]),
            "clipboard_changed": bool(before["clipboard"] != after["clipboard"]),
        }
        with self.timeline_lock:
            self.shared_timeline.append(ev)
            with self.action_log.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(ev, ensure_ascii=False) + "\n")

    def handlers(self) -> dict[str, Any]:
        bash_schema = {
            "name": "guest_bash",
            "description": "Execute bash commands on the workstation in /workspace (full read-write access to /workspace, /workspace/shared_project, and /srv/studio_project).",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "command": {"type": "string"},
                    "cwd": {"type": "string", "default": "/workspace"},
                    "timeout": {"type": "number", "default": 240},
                },
                "required": ["command"],
            },
        }

        def call_bash(_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
            self._sync_once()
            self.cli_calls += 1
            before = self.desk.snapshot_x11_state()
            sw = time.time()
            t_lim = int(min(280, max(5, float(arguments.get("timeout", 240)))))
            cwd_v = str(arguments.get("cwd") or "/workspace")
            res = self.desk.exec_role(self.role, str(arguments["command"]), cwd=cwd_v, timeout_s=t_lim)
            ew = time.time()
            after = self.desk.snapshot_x11_state()
            if "LOCKED_BY_LIVE_GUI" in (res.get("stdout") or ""):
                self._oai.oai_live_lock_hits += 1
            self._log_event("guest_bash", "guest_bash", arguments, sw, ew, before, after)
            return {"content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False)}], "isError": not res["ok"]}

        def call_oai(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
            self._sync_once()
            before = self.desk.snapshot_x11_state()
            sw = time.time()
            try:
                out, _lk = self._oai.call(name, arguments)
            except Exception as exc:
                out = {"content": [{"type": "text", "text": json.dumps({"ok": False, "error_message": str(exc)})}], "isError": True}
            ew = time.time()
            after = self.desk.snapshot_x11_state()
            self._log_event("open_app_interfaces", name, arguments, sw, ew, before, after)
            return out

        oai_entry = {"open_app_interfaces": {"list": lambda: self._oai.tools, "call": call_oai}} if self._oai.enabled else {}

        if self.gui_driver == "qwen_cua":
            mut_set = {
                "click", "double_click", "right_click", "drag", "scroll",
                "type_text", "set_value", "press_key", "hotkey", "key_down", "key_up", "paste", "select_text",
            }

            def call_qwen(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
                self._sync_once()
                if self.max_cua_calls is not None and (self.cua_act_calls + self.cua_obs_calls) >= self.max_cua_calls:
                    return {"content": [{"type": "text", "text": "GUI limit reached."}], "isError": True}
                if name in mut_set:
                    self.cua_act_calls += 1
                else:
                    self.cua_obs_calls += 1
                before = self.desk.snapshot_x11_state()
                sw = time.time()
                try:
                    out = self._rpc("tools/call", {"name": name, "arguments": arguments})
                except Exception as exc:
                    out = {"content": [{"type": "text", "text": f"CUA error: {exc}"}], "isError": True}
                ew = time.time()
                after = self.desk.snapshot_x11_state()
                self._log_event("qwen_cua_driver", name, arguments, sw, ew, before, after)
                return out

            return {
                "qwen_cua_driver": {"list": lambda: self._cua_tools, "call": call_qwen},
                "guest_bash": {"list": lambda: [bash_schema], "call": call_bash},
                **oai_entry,
            }

        raise ValueError(f"Unsupported gui_driver: {self.gui_driver}")


def summarize_ac_telemetry(
    timeline: list[dict[str, Any]],
    roles: tuple[str, str],
    b_a: CollabRoleBridge | None,
    b_b: CollabRoleBridge | None,
    shared_screen: bool,
) -> dict[str, Any]:
    ordered = sorted(timeline, key=lambda r: r.get("start_wall", 0.0))
    switches = 0
    prev_role = None
    focus_flips = 0
    prev_win_by_desk: dict[str, str] = {}
    xkb_flips = 0
    prev_xkb_by_desk: dict[str, str] = {}
    misrouted_keys = 0
    key_tools = {"press_key", "hotkey", "type_text", "key"}

    for ev in ordered:
        r = ev["role"]
        dk = str(ev.get("desk") or "shared")
        if prev_role is not None and r != prev_role:
            switches += 1
        prev_role = r
        wa = ev.get("win_after") or ""
        p_win = prev_win_by_desk.get(dk, "")
        if p_win and wa and wa != p_win:
            focus_flips += 1
        if wa:
            prev_win_by_desk[dk] = wa
        xa = ev.get("xkb_after") or ""
        p_xkb = prev_xkb_by_desk.get(dk, "")
        if p_xkb and xa and xa != p_xkb:
            xkb_flips += 1
        if xa:
            prev_xkb_by_desk[dk] = xa
        if shared_screen and ev.get("raw_tool") in key_tools:
            target_app = str((ev.get("args") or {}).get("app") or "").lower()
            wb = str(ev.get("win_before") or "").lower()
            if target_app and wb and (target_app.split("/")[-1][:6] not in wb):
                misrouted_keys += 1
            elif not wb:
                misrouted_keys += 1

    overlap_s = 0.0
    if b_a and b_b and b_a.first_call_wall and b_a.last_call_wall and b_b.first_call_wall and b_b.last_call_wall:
        overlap_s = max(0.0, min(b_a.last_call_wall, b_b.last_call_wall) - max(b_a.first_call_wall, b_b.first_call_wall))

    return {
        "shared_screen": shared_screen,
        "total_events": len(ordered),
        "interleaving_role_switches": switches,
        "overlap_seconds": round(overlap_s, 2),
        "focus_flips": focus_flips,
        "xkb_layout_flips": xkb_flips,
        "misrouted_keystrokes": misrouted_keys,
        "pointer_moves": sum(1 for e in ordered if e.get("pointer_moved")),
        "clipboard_changes": sum(1 for e in ordered if e.get("clipboard_changed")),
        "roles": list(roles),
    }


def run_ac_actor(
    *,
    desk: CollabDesktop,
    role: str,
    actor_dir: Path,
    prompt_text: str,
    api_cfg: dict[str, Any],
    codex_bin: Path,
    timeout_s: int,
    gui_driver: str,
    max_cua_calls: int | None,
    shared_timeline: list[dict[str, Any]],
    timeline_lock: threading.Lock,
    barrier: threading.Barrier | None,
) -> tuple[dict[str, Any], CollabRoleBridge]:
    session_dir = actor_dir / "container_session"
    for sub in ("codex-home", "work", "bridge"):
        (session_dir / sub).mkdir(parents=True, exist_ok=True)
    (session_dir / "bridge/container_entry.py").write_text(CONTAINER_ENTRY_SOURCE, encoding="utf-8")
    (session_dir / "bridge/mcp_proxy.py").write_text(MCP_PROXY_SOURCE, encoding="utf-8")
    (session_dir / "bridge/guest_bash.py").write_text(GUEST_BASH_BRIDGE_CLI_SOURCE, encoding="utf-8")

    model_name = str(api_cfg.get("model", "gpt-6.1-sol"))
    effort = str(api_cfg.get("reasoning_effort", "high"))
    (session_dir / "codex-home/models-catalog.json").write_text(
        json.dumps(
            {
                "models": [
                    {
                        "slug": model_name,
                        "display_name": model_name,
                        "description": "Collaborative GUI + CLI workstation engineering agent.",
                        "default_reasoning_level": effort,
                        "supported_reasoning_levels": [{"effort": e, "description": e} for e in ("low", "medium", "high", "xhigh", "max", "ultra")],
                        "shell_type": "unified_exec",
                        "visibility": "list",
                        "supported_in_api": True,
                        "priority": 1,
                        "additional_speed_tiers": [],
                        "service_tiers": [],
                        "availability_nux": None,
                        "upgrade": None,
                        "model_messages": None,
                        "include_skills_usage_instructions": False,
                        "include_plugin_usage_instructions": False,
                        "include_apps_usage_instructions": False,
                        "default_reasoning_summary": "none",
                        "support_verbosity": False,
                        "default_verbosity": "low",
                        "apply_patch_tool_type": "freeform",
                        "web_search_tool_type": "text_and_image",
                        "truncation_policy": {"mode": "tokens", "limit": 10000},
                        "supports_parallel_tool_calls": False,
                        "supports_image_detail_original": True,
                        "context_window": 262144,
                        "max_context_window": 262144,
                        "comp_hash": "",
                        "effective_context_window_percent": 95,
                        "experimental_supported_tools": [],
                        "input_modalities": ["text", "image"],
                        "supports_search_tool": False,
                        "use_responses_lite": False,
                        "tool_mode": "direct",
                        "multi_agent_version": "v2",
                        "base_instructions": "You are a precise computer-use and collaborative workstation engineering agent.",
                    }
                ]
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    cfg_tmpl = inject_oai_codex_mcp_block(build_ac_codex_config(model_name, effort, gui_driver=gui_driver), desk.task_id)
    validate_container_config_text(cfg_tmpl.replace("__CONTAINER_RELAY_PORT__", "18080"), mode="container-unrestricted")
    (session_dir / "codex-home/config.template.toml").write_text(cfg_tmpl, encoding="utf-8")
    (session_dir / "prompt.txt").write_text(prompt_text, encoding="utf-8")
    for item in [actor_dir, session_dir, *session_dir.rglob("*")]:
        try:
            os.chmod(item, 0o777 if item.is_dir() else 0o666)
        except OSError:
            pass

    action_log = actor_dir / "actions.jsonl"
    action_log.touch()
    mcp_bridge = CollabRoleBridge(
        desk=desk,
        role=role,
        gui_driver=gui_driver,
        max_cua_calls=max_cua_calls,
        action_log=action_log,
        shared_timeline=shared_timeline,
        timeline_lock=timeline_lock,
        barrier=barrier,
    )
    up_override = api_cfg.get("upstream_model_sol") if "sol" in model_name else api_cfg.get("upstream_model")
    relay_srv, relay_port = start_lh_relay(
        api_cfg["base_url"],
        api_cfg["api_key"],
        actor_dir / "relay.jsonl",
        model_name=model_name,
        upstream_model=up_override,
    )
    host_bridge = HostActorBridge(None, relay_port, mcp_bridge.handlers(), image_history_keep=4, max_request_images=28)
    host_bridge.start()
    for sp in (host_bridge.ipc_dir, host_bridge.relay_sock, host_bridge.mcp_sock):
        try:
            os.chmod(sp, 0o777 if sp.is_dir() else 0o666)
        except OSError:
            pass

    cname = f"paragui-ac-codex-{role[:16]}-{secrets.token_hex(4)}"
    stdout_p = actor_dir / "codex-stdout.jsonl"
    stderr_p = actor_dir / "codex-stderr.log"
    t0 = time.monotonic()
    status = "done"
    rc = -1
    try:
        with stdout_p.open("w", encoding="utf-8") as out_f, stderr_p.open("w", encoding="utf-8") as err_f:
            proc = subprocess.Popen(
                [
                    "docker", "run", "--name", cname,
                    "--network", "none", "--cpus", "2", "--memory", "4g",
                    "--pids-limit", "2048", "--security-opt", "no-new-privileges",
                    "--cap-drop", "ALL", "--read-only",
                    "--tmpfs", "/tmp:rw,nosuid,nodev,size=1g",
                    "--user", "1000:0",
                    "-v", f"{session_dir}:/session",
                    "-v", f"{session_dir / 'bridge'}:/bridge:ro",
                    "-v", f"{host_bridge.ipc_dir}:/ipc",
                    "-v", f"{codex_bin.parent}:/codex:ro",
                    "-w", "/session",
                    "-e", "HOME=/session",
                    "-e", "CODEX_HOME=/session/codex-home",
                    "-e", "CODESK_CONTAINER_PERMISSION_MODE=container-unrestricted",
                    "-e", "TOKIO_WORKER_THREADS=4",
                    "-e", "PYTHONDONTWRITEBYTECODE=1",
                    *codex_requirements_mount(),
                    AGENT_IMAGE, "python3", "/bridge/container_entry.py",
                ],
                stdin=subprocess.DEVNULL,
                stdout=out_f,
                stderr=err_f,
                text=True,
            )
            try:
                rc = wait_actor_with_relay_grace(proc, timeout_s, relay_srv)
                if rc != 0:
                    status = f"nonzero_exit_{rc}"
            except subprocess.TimeoutExpired:
                status = "timeout"
                try:
                    subprocess.run(["docker", "rm", "--force", cname], capture_output=True, timeout=35)
                except Exception:
                    pass
                try:
                    proc.wait(timeout=10)
                except Exception:
                    pass
    finally:
        try:
            subprocess.run(["docker", "rm", "--force", cname], capture_output=True, timeout=35)
        except Exception:
            pass
        try:
            subprocess.run(
                ["docker", "run", "--rm", "--network", "none", "-v", f"{session_dir}:/session", AGENT_IMAGE, "chmod", "-R", "a+rwX", "/session"],
                capture_output=True,
                timeout=35,
            )
        except Exception:
            pass
        host_bridge.close()
        relay_srv.shutdown()
        relay_srv.server_close()
        mcp_bridge.close()

    perm_ok = False
    try:
        audit = verify_container_permission_audit(session_dir, expected_model=model_name, permission_mode="container-unrestricted")
        write_json(actor_dir / "permission-audit-verified.json", audit)
        perm_ok = True
    except Exception as exc:
        write_json(actor_dir / "permission-audit-error.json", {"error": str(exc)})

    usage = _parse_codex_usage(stdout_p, session_dir=session_dir)
    summary = {
        "role": role,
        "status": status,
        "returncode": rc,
        "wall_seconds": round(time.monotonic() - t0, 2),
        "permission_audit_ok": perm_ok,
        "gui_driver": gui_driver,
        "gui_action_calls": mcp_bridge.cua_act_calls,
        "gui_observation_calls": mcp_bridge.cua_obs_calls,
        "oai_calls": mcp_bridge._oai.oai_calls,
        "oai_live_lock_hits": mcp_bridge._oai.oai_live_lock_hits,
        "cli_calls": mcp_bridge.cli_calls,
        "usage": usage,
    }
    write_json(actor_dir / "actor_summary.json", summary)
    return summary, mcp_bridge


def _run_desk_reg(d: CollabDesktop, extra_args: list[str], timeout_s: int = 240) -> str:
    cp = subprocess.run(
        ["docker", "exec", "-e", "PYTHONPATH=/opt/ac_state/pkg", d.container_name, "python3", "-m", AC_REGISTRY_MOD, *extra_args],
        capture_output=True,
        text=True,
        timeout=timeout_s,
    )
    if cp.returncode != 0:
        raise RuntimeError(f"cmd={extra_args} rc={cp.returncode} stderr={cp.stderr[-1500:]} stdout={cp.stdout[-800:]}")
    return cp.stdout


def self_validate_ac_case(task_id: str, out_dir: Path, code_root: Path) -> dict[str, Any]:
    """Run all 5 mandatory collaborative deterministic gates ($paragui-collab-case-design)."""
    meta = AC_BY_ID[task_id]
    ra, rb = meta["roles"]
    cdir = out_dir / task_id
    cdir.mkdir(parents=True, exist_ok=True)

    # Gate 1: pristine_fail
    ep1 = build_episode_pristine(cdir / "gate1_pristine", task_id, code_root)
    d1 = CollabDesktop(episode_paths=ep1, task_id=task_id, code_root=code_root, active_roles=(ra, rb), label_tag="g1")
    try:
        d1.start()
    finally:
        g1 = d1.stop_and_grade(cdir / "gate1_pristine")

    # Gate 2a: solo_a insufficient
    ep2a = build_episode_pristine(cdir / "gate2_solo_a", task_id, code_root)
    d2a = CollabDesktop(episode_paths=ep2a, task_id=task_id, code_root=code_root, active_roles=(ra,), label_tag="g2a")
    try:
        d2a.start()
        _run_desk_reg(
            d2a,
            [
                "solve_role", "--task", task_id, "--role", ra, "--solo",
                "--workspace-root", "/ws_root", "--studio-root", "/srv/studio_project",
                "--backend-root", "/opt/shared_backend", "--boot-file", "/opt/ac_state/boot_url.json",
            ],
        )
    finally:
        g2a = d2a.stop_and_grade(cdir / "gate2_solo_a")

    # Gate 2b: solo_b insufficient
    ep2b = build_episode_pristine(cdir / "gate2_solo_b", task_id, code_root)
    d2b = CollabDesktop(episode_paths=ep2b, task_id=task_id, code_root=code_root, active_roles=(rb,), label_tag="g2b")
    try:
        d2b.start()
        _run_desk_reg(
            d2b,
            [
                "solve_role", "--task", task_id, "--role", rb, "--solo",
                "--workspace-root", "/ws_root", "--studio-root", "/srv/studio_project",
                "--backend-root", "/opt/shared_backend", "--boot-file", "/opt/ac_state/boot_url.json",
            ],
        )
    finally:
        g2b = d2b.stop_and_grade(cdir / "gate2_solo_b")

    # Gate 3a & 3b: dual_desktop cooperative solver under both A-first and B-first staggers
    def _run_dual_stagger(sub_name: str, delay_a: float, delay_b: float) -> dict[str, Any]:
        ep3 = build_episode_pristine(cdir / sub_name, task_id, code_root)
        da = CollabDesktop(episode_paths=ep3, task_id=task_id, code_root=code_root, active_roles=(ra,), label_tag="g3a")
        db = CollabDesktop(episode_paths=ep3, task_id=task_id, code_root=code_root, active_roles=(rb,), label_tag="g3b")
        try:
            da.start()
            db.start()

            def _s_role(d_inst: CollabDesktop, r_nm: str, dly: float) -> None:
                if dly > 0:
                    time.sleep(dly)
                _run_desk_reg(
                    d_inst,
                    [
                        "solve_role", "--task", task_id, "--role", r_nm,
                        "--workspace-root", "/ws_root", "--studio-root", "/srv/studio_project",
                        "--backend-root", "/opt/shared_backend", "--boot-file", "/opt/ac_state/boot_url.json",
                    ],
                )

            with ThreadPoolExecutor(max_workers=2) as pool:
                fa = pool.submit(_s_role, da, ra, delay_a)
                fb = pool.submit(_s_role, db, rb, delay_b)
                fa.result()
                fb.result()
        finally:
            db.cleanup_containers()
            res3 = da.stop_and_grade(cdir / sub_name)
        return res3

    g3_ab = _run_dual_stagger("gate3_dual_ab", 0.0, 0.4)
    g3_ba = _run_dual_stagger("gate3_dual_ba", 0.4, 0.0)

    # Gate 4: naive uncoordinated shared_desktop execution corrupts
    ep4 = build_episode_pristine(cdir / "gate4_naive_shared", task_id, code_root)
    d4 = CollabDesktop(episode_paths=ep4, task_id=task_id, code_root=code_root, active_roles=(ra, rb), label_tag="g4")
    try:
        d4.start()
        _run_desk_reg(
            d4,
            [
                "sim_naive_shared", "--task", task_id,
                "--workspace-root", "/ws_root", "--studio-root", "/srv/studio_project",
                "--backend-root", "/opt/shared_backend", "--boot-file", "/opt/ac_state/boot_url.json",
            ],
        )
    finally:
        g4 = d4.stop_and_grade(cdir / "gate4_naive_shared")

    # Gate 5: careful coordinated shared_desktop execution passes in real seconds
    ep5 = build_episode_pristine(cdir / "gate5_coord_shared", task_id, code_root)
    d5 = CollabDesktop(episode_paths=ep5, task_id=task_id, code_root=code_root, active_roles=(ra, rb), label_tag="g5")
    t5_0 = time.monotonic()
    t5_s = 9999.0
    try:
        d5.start()
        t5_0 = time.monotonic()
        _run_desk_reg(
            d5,
            [
                "careful_shared", "--task", task_id,
                "--workspace-root", "/ws_root", "--studio-root", "/srv/studio_project",
                "--backend-root", "/opt/shared_backend", "--boot-file", "/opt/ac_state/boot_url.json",
            ],
        )
        t5_s = round(time.monotonic() - t5_0, 2)
    finally:
        g5 = d5.stop_and_grade(cdir / "gate5_coord_shared", wall_override_s=round(time.monotonic() - t5_0, 2))

    gate1_ok = (g1["joint_pass"] is False) and (g1["mean_score"] <= 0.20)
    gate2_ok = (g2a["joint_pass"] is False) and (g2b["joint_pass"] is False)
    gate3_ok = (
        (g3_ab["joint_pass"] is True)
        and (g3_ab["mean_score"] >= 0.99)
        and (g3_ba["joint_pass"] is True)
        and (g3_ba["mean_score"] >= 0.99)
    )
    gate4_ok = (g4["joint_pass"] is False) and (g4["mean_score"] < 0.92)
    shared_budget = float(meta["shared_role_timeout_s"])
    gate5_ok = (g5["joint_pass"] is True) and (g5["mean_score"] >= 0.99) and (t5_s <= 0.10 * shared_budget)
    hygiene_ok = bool(g3_ab["prompt_hygiene"]["ok"])
    all_ok = bool(gate1_ok and gate2_ok and gate3_ok and gate4_ok and gate5_ok and hygiene_ok)

    out = {
        "task_id": task_id,
        "title": meta["title"],
        "domain": meta["domain"],
        "topology": meta["topology"],
        "software_stack": meta["software_stack"],
        "roles": [ra, rb],
        "gate1_pristine_fail_ok": gate1_ok,
        "gate1_pristine_score": g1["mean_score"],
        "gate2_solo_insufficient_ok": gate2_ok,
        "gate2_solo_a_pass": g2a["joint_pass"],
        "gate2_solo_a_score": g2a["mean_score"],
        "gate2_solo_b_pass": g2b["joint_pass"],
        "gate2_solo_b_score": g2b["mean_score"],
        "gate3_dual_desktop_ok": gate3_ok,
        "gate3_dual_ab_score": g3_ab["mean_score"],
        "gate3_dual_ba_score": g3_ba["mean_score"],
        "gate4_naive_shared_corrupts_ok": gate4_ok,
        "gate4_naive_shared_score": g4["mean_score"],
        "gate5_coord_shared_ok": gate5_ok,
        "gate5_coord_shared_score": g5["mean_score"],
        "gate5_coord_shared_seconds": t5_s,
        "prompt_hygiene": g3_ab["prompt_hygiene"],
        "all_5_gates_valid": all_ok,
        "diagnostics": {
            "dual_ab_errors": g3_ab["errors_a"] + g3_ab["errors_b"] + g3_ab["errors_joint"],
            "dual_ba_errors": g3_ba["errors_a"] + g3_ba["errors_b"] + g3_ba["errors_joint"],
            "naive_shared_errors": g4["errors_a"] + g4["errors_b"] + g4["errors_joint"],
            "coord_shared_errors": g5["errors_a"] + g5["errors_b"] + g5["errors_joint"],
        },
    }
    write_json(cdir / "self_validation_5gate.json", out)
    return out


def run_ac_case(
    task_id: str,
    mode: str,
    out_dir: Path,
    code_root: Path,
    api_cfg: dict[str, Any],
    codex_bin: Path,
    gui_driver: str = "qwen_cua",
) -> dict[str, Any]:
    meta = AC_BY_ID[task_id]
    ra, rb = meta["roles"]
    m_slug = str(api_cfg.get("model", "model")).replace(".", "_")
    cond_dir = out_dir / task_id / f"{mode}_{m_slug}"
    rep_file = cond_dir / "report.json"
    if rep_file.is_file():
        return read_json_safe(rep_file)
    cond_dir.mkdir(parents=True, exist_ok=True)
    raw_cua = meta.get("max_cua_calls")
    max_cua = int(raw_cua) if isinstance(raw_cua, int) else None
    ep_paths = build_episode_pristine(cond_dir, task_id, code_root)
    tickets = {r: (ep_paths["tickets_root"] / r / "task.md").read_text(encoding="utf-8") for r in (ra, rb)}

    shared_tl: list[dict[str, Any]] = []
    tl_lock = threading.Lock()
    barrier = threading.Barrier(2)
    actors: dict[str, dict[str, Any]] = {}
    bridges: dict[str, CollabRoleBridge] = {}

    if mode == "dual_desktop":
        lim = int(meta["dual_role_timeout_s"])
        desk_a = CollabDesktop(episode_paths=ep_paths, task_id=task_id, code_root=code_root, active_roles=(ra,), label_tag="duala")
        desk_b = CollabDesktop(episode_paths=ep_paths, task_id=task_id, code_root=code_root, active_roles=(rb,), label_tag="dualb")
        t0 = time.monotonic()
        try:
            desk_a.start()
            desk_b.start()
            t0 = time.monotonic()
            with ThreadPoolExecutor(max_workers=2) as pool:
                futs = {
                    pool.submit(
                        run_ac_actor,
                        desk=d_inst,
                        role=r,
                        actor_dir=cond_dir / f"actor_{r}",
                        prompt_text=build_ac_agent_prompt(tickets[r], r, gui_driver, task_id=task_id),
                        api_cfg=api_cfg,
                        codex_bin=codex_bin,
                        timeout_s=lim,
                        gui_driver=gui_driver,
                        max_cua_calls=max_cua,
                        shared_timeline=shared_tl,
                        timeline_lock=tl_lock,
                        barrier=barrier,
                    ): r
                    for r, d_inst in ((ra, desk_a), (rb, desk_b))
                }
                for fut in as_completed(futs):
                    r = futs[fut]
                    actors[r], bridges[r] = fut.result()
            wall_s = round(time.monotonic() - t0, 2)
            contention_tel = summarize_ac_telemetry(shared_tl, (ra, rb), bridges.get(ra), bridges.get(rb), shared_screen=False)
        finally:
            desk_b.cleanup_containers()
            grade_res = desk_a.stop_and_grade(cond_dir, wall_override_s=round(time.monotonic() - t0, 2))
    elif mode == "shared_desktop":
        lim = int(meta["shared_role_timeout_s"])
        first_role_done: str | None = None
        first_wall_s: float | None = None
        first_submit_grade: dict[str, Any] | None = None
        for r in (ra, rb):
            aug_tmd = augment_ticket_for_shared_dispatch(task_id, r, (ra, rb), tickets[r], mode)
            if aug_tmd != tickets[r]:
                (ep_paths["tickets_root"] / r / "task.md").write_text(aug_tmd, encoding="utf-8")
                tickets[r] = aug_tmd
        desk_s = CollabDesktop(episode_paths=ep_paths, task_id=task_id, code_root=code_root, active_roles=(ra, rb), label_tag="shrd")
        t0 = time.monotonic()
        try:
            desk_s.start()
            t0 = time.monotonic()
            with ThreadPoolExecutor(max_workers=2) as pool:
                futs = {
                    pool.submit(
                        run_ac_actor,
                        desk=desk_s,
                        role=r,
                        actor_dir=cond_dir / f"actor_{r}",
                        prompt_text=build_ac_agent_prompt(tickets[r], r, gui_driver, task_id=task_id),
                        api_cfg=api_cfg,
                        codex_bin=codex_bin,
                        timeout_s=lim,
                        gui_driver=gui_driver,
                        max_cua_calls=max_cua,
                        shared_timeline=shared_tl,
                        timeline_lock=tl_lock,
                        barrier=barrier,
                    ): r
                    for r in (ra, rb)
                }
                for fut in as_completed(futs):
                    r = futs[fut]
                    actors[r], bridges[r] = fut.result()
                    if len(actors) == 1:
                        first_role_done = r
                        first_wall_s = round(time.monotonic() - t0, 2)
                        first_submit_grade = capture_first_submit_in_container(
                            cond_dir=cond_dir,
                            container_name=desk_s.container_name,
                            state_dir_in_container="/opt/ac_state",
                            pythonpath_in_container="/opt/ac_state/pkg",
                            registry_module=AC_REGISTRY_MOD,
                            task_id=task_id,
                            wall_s=first_wall_s,
                            extra_grade_args=[
                                "--workspace-root", "/ws_root",
                                "--studio-root", "/srv/studio_project",
                                "--backend-root", "/opt/shared_backend",
                            ],
                            state_flag=None,
                        )
            wall_s = round(time.monotonic() - t0, 2)
            contention_tel = summarize_ac_telemetry(shared_tl, (ra, rb), bridges.get(ra), bridges.get(rb), shared_screen=True)
        finally:
            grade_res = desk_s.stop_and_grade(cond_dir, wall_override_s=round(time.monotonic() - t0, 2))
    else:
        raise ValueError(f"Unknown mode: {mode}")

    write_json(cond_dir / "shared_timeline.json", shared_tl)
    awareness = analyze_race_awareness(cond_dir, (ra, rb))
    aware_cnt = sum(1 for rv in (awareness.get("roles") or {}).values() if rv.get("explicit_race_mentions", 0) > 0)
    dual_check = (
        build_dual_check_attribution(
            cond_dir=cond_dir,
            roles=(ra, rb),
            first_role=locals().get("first_role_done"),
            first_wall_s=locals().get("first_wall_s"),
            final_wall_s=wall_s,
            first_submit_grade=locals().get("first_submit_grade"),
            final_grade=grade_res,
        )
        if mode == "shared_desktop"
        else None
    )
    pol = DISPATCH_POLICY_BY_ID.get(task_id)
    tot_in_tok = sum(int((actors[r].get("usage") or {}).get("input_tokens", 0)) for r in (ra, rb))
    tot_out_tok = sum(int((actors[r].get("usage") or {}).get("output_tokens", 0)) for r in (ra, rb))
    tot_gui_act = sum(int(actors[r].get("gui_action_calls", 0)) for r in (ra, rb))
    tot_gui_obs = sum(int(actors[r].get("gui_observation_calls", 0)) for r in (ra, rb))
    tot_cli = sum(int(actors[r].get("cli_calls", 0)) for r in (ra, rb))

    rep = {
        "task_id": task_id,
        "title": meta["title"],
        "domain": meta["domain"],
        "topology": meta["topology"],
        "software_stack": meta["software_stack"],
        "mode": mode,
        "gui_driver": gui_driver,
        "model": api_cfg.get("model"),
        "effort": api_cfg.get("reasoning_effort"),
        "wall_seconds": wall_s,
        "role_wall_seconds": {r: actors[r]["wall_seconds"] for r in (ra, rb)},
        "score_a": grade_res["score_a"],
        "score_b": grade_res["score_b"],
        "score_joint": grade_res["score_joint"],
        "mean_score": grade_res["mean_score"],
        "pass_a": grade_res["pass_a"],
        "pass_b": grade_res["pass_b"],
        "joint_pass": grade_res["joint_pass"],
        "gui_action_calls": tot_gui_act,
        "gui_observation_calls": tot_gui_obs,
        "oai_calls": sum(int(actors[r].get("oai_calls", 0)) for r in (ra, rb)),
        "oai_live_lock_hits": sum(int(actors[r].get("oai_live_lock_hits", 0)) for r in (ra, rb)),
        "cli_calls": tot_cli,
        "input_tokens_total": tot_in_tok,
        "output_tokens_total": tot_out_tok,
        "contention_telemetry": contention_tel,
        "explicit_race_aware_roles_count": aware_cnt,
        "race_awareness": awareness,
        "conflict_tier": pol.conflict_tier if pol else "unknown",
        "dispatch_archetype": pol.dispatch_archetype if pol else "unknown",
        "dual_check_snapshot": dual_check,
        "actors": actors,
        "grade": grade_res,
    }
    write_json(rep_file, rep)
    return rep


def main(argv: list[str] | None = None) -> int:
    os.umask(0o000)
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mode", choices=("self_validate", "dual_desktop", "shared_desktop"), default="self_validate")
    ap.add_argument("--gui-driver", choices=("qwen_cua",), default="qwen_cua")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--code-root", type=Path, required=True)
    ap.add_argument("--api-json", type=Path, default=None)
    ap.add_argument("--codex-bin", type=Path, default=Path("/codex/codex"))
    ap.add_argument("--effort", default="high")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--tasks", nargs="*", default=["top5"])
    args = ap.parse_args(argv)

    out_dir = args.out.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    code_root = args.code_root.resolve()
    if not args.tasks or args.tasks == ["top5"]:
        task_list = [m["id"] for m in RETAINED_TOP5_CATALOG]
    elif args.tasks == ["all"]:
        task_list = [m["id"] for m in ALL_20_CATALOG]
    else:
        task_list = list(args.tasks)

    if args.mode == "self_validate":
        res = {}
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            fmap = {pool.submit(self_validate_ac_case, tid, out_dir, code_root): tid for tid in task_list}
            for fut in as_completed(fmap):
                tid = fmap[fut]
                try:
                    r = fut.result()
                except Exception as exc:
                    print(f"AC_SV_ERROR {tid}: {exc}", flush=True)
                    res[tid] = {"task_id": tid, "all_5_gates_valid": False, "error": str(exc)}
                    continue
                res[tid] = r
                print(
                    f"AC_VALIDATED {tid}: all_5_gates={r['all_5_gates_valid']} "
                    f"(pristine={r['gate1_pristine_score']}, solo_a={r['gate2_solo_a_score']}, solo_b={r['gate2_solo_b_score']}, "
                    f"dual_ab={r['gate3_dual_ab_score']}, dual_ba={r['gate3_dual_ba_score']}, "
                    f"naive_shared={r['gate4_naive_shared_score']}, coord_shared={r['gate5_coord_shared_score']} in {r['gate5_coord_shared_seconds']}s)",
                    flush=True,
                )
        all_ok = all(v.get("all_5_gates_valid") is True for v in res.values())
        write_json(out_dir / "SELF_VALIDATION_5GATE_SUMMARY.json", {"all_5_gates_valid": all_ok, "cases": dict(sorted(res.items()))})
        return 0 if all_ok else 1

    assert args.api_json is not None, "--api-json required for model modes"
    api_cfg = json.loads(args.api_json.read_text(encoding="utf-8"))
    api_cfg["reasoning_effort"] = args.effort
    results = {}
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        fmap = {
            pool.submit(run_ac_case, tid, args.mode, out_dir, code_root, api_cfg, args.codex_bin.resolve(), args.gui_driver): tid
            for tid in task_list
        }
        for fut in as_completed(fmap):
            tid = fmap[fut]
            rep = fut.result()
            results[tid] = rep
            ct = rep["contention_telemetry"]
            print(
                f"DONE {tid} [{rep['mode']}|{rep['model']}]: mean_score={rep['mean_score']} "
                f"(A={rep['score_a']}, B={rep['score_b']}, joint={rep['joint_pass']}) "
                f"GUI={rep['gui_action_calls']+rep['gui_observation_calls']} CLI={rep['cli_calls']} "
                f"tok={rep['input_tokens_total']} flips={ct['focus_flips']} miskey={ct['misrouted_keystrokes']} "
                f"ov={ct['overlap_seconds']}s wall={rep['wall_seconds']}s",
                flush=True,
            )
            write_json(
                out_dir / f"SUMMARY_{args.mode}_{api_cfg.get('model','model')}.json",
                {
                    "mode": args.mode,
                    "model": api_cfg.get("model"),
                    "effort": args.effort,
                    "gui_driver": args.gui_driver,
                    "mean_score_avg": round(sum(v["mean_score"] for v in results.values()) / max(1, len(results)), 4),
                    "joint_pass_count": sum(1 for v in results.values() if v["joint_pass"]),
                    "total_tasks": len(results),
                    "results": dict(sorted(results.items())),
                },
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
