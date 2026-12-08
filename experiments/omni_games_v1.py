"""Standalone authentic GUI+CLI runner & 5-Gate validator for `omni_games_v1` (`OG-*` & `OM-*`).

Supports BOTH CoDesk evaluation protocols seamlessly in one unified CPU15-safe runner:
  1. `protocol == "blind_cotenant"` (`$paragui-case-design`):
     - Control arm: `isolated` (solo per role on separate `:99` containers, active-role-scoped app boot).
     - Contention arm: `shared` (2 concurrent agents on ONE `:99` X11 desktop container).
     - Optional sequential arms: `seq_ab`, `seq_ba`.
     - 5-Gate `self_validate`: `pristine_fail`, `seq_ab`, `seq_ba`, `naive_race`, `careful_conc`.
  2. `protocol == "explicit_collab"` (`$paragui-collab-case-design`):
     - Control arm: `dual_desktop` (2 concurrent agents on two separate `:99` X11 desktop containers
       sharing `/workspace/shared_project`, `/workspace/shared_hub`, and `/opt/shared_backend`).
     - Contention arm: `shared_desktop` (2 concurrent agents on ONE shared `:99` X11 desktop container).
     - Note: passing `--mode isolated` automatically dispatches `dual_desktop` for `explicit_collab` tasks,
       and `--mode shared` automatically dispatches `shared_desktop`, so mixed batches (`OG-*` + `OM-*`)
       can be evaluated cleanly in a single invocation!
     - 5-Gate `self_validate`: `pristine_fail`, `solo_a & solo_b insufficient`, `dual_desktop (ab & ba)`,
       `naive_shared_corrupts`, `coord_shared_passes`.

Hardened Runtime & Carbon API Image-Budget Safeguards:
  - Strict Carbon / multi-image sliding-window cap at BOTH `HostActorBridge` AND the upstream HTTP relay:
    default `--image-history-keep 4 --max-request-images 16` (configurable via CLI or
    `PARAGUI_IMAGE_HISTORY_KEEP` / `PARAGUI_MAX_REQUEST_IMAGES`), plus `1280x720` downscaling on
    custom screenshot fallbacks so 60+ step OS-Omni / Game trajectories NEVER hit multi-image context errors!
  - CPU15 Safe Concurrency: default `--workers 1` (CPU15 shares CPU/disk with active workloads; max `--workers 2`).
  - Clean GUI/CLI boundary: `Xvfb :99 -auth /run/user/1000/x99.auth` (`0600`), `/srv/desk_studio`
    (also symlinked at `/srv/studio_project`, `0700` owned by desktop `UID 1000`), and `guest_bash`
    running as unprivileged `UID 2000` without X11/AT-SPI sockets or cookies.
  - Zero step/tool-call limits (`max_cua_calls = None`), silent `>= 7200s` (`2h`) outer anti-deadlock
    wall-clock guard, fixed `--effort high`, strict `pass_threshold = 1.0`, read-only `stop_and_grade()`,
    and Non-YOLO container permission auditing.
"""
from __future__ import annotations

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import secrets
import subprocess
import threading
import time
from typing import Any

import requests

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
from experiments.responses_relay import prepare_image_history
from experiments.submit_snapshot_judge import (
    build_dual_check_attribution,
    capture_first_submit_in_container,
)
from tasks.curated_23cases_v1.peer_dispatch_policy import (
    DISPATCH_POLICY_BY_ID,
    augment_ticket_for_shared_dispatch,
)
from tasks.omni_games_v1.common import read_json_safe, write_json
from tasks.omni_games_v1.registry import (
    ALL_IDS,
    OG_IDS,
    OM_IDS,
    OMNI_GAMES_BY_ID,
    refresh_registry,
)

DESKTOP_IMAGE = os.environ.get("PARAGUI_OG_DESKTOP_IMAGE", "paragui/omni-games-desktop:20261201")
FALLBACK_DESKTOP_IMAGE = "paragui/gdpx-frontier-desktop:20261127-v2"
AGENT_IMAGE = os.environ.get("CODESK_CODEX_CONTAINER_IMAGE", "paragui/codex-sandbox:20261113")
OG_REGISTRY_MOD = "tasks.omni_games_v1.registry"
SCREEN_W, SCREEN_H = 1920, 1080
MODEL_W, MODEL_H = 1280, 720

DEFAULT_IMAGE_HISTORY_KEEP = int(os.environ.get("PARAGUI_IMAGE_HISTORY_KEEP", "4"))
DEFAULT_MAX_REQUEST_IMAGES = int(os.environ.get("PARAGUI_MAX_REQUEST_IMAGES", "28"))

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


def resolve_desktop_image() -> str:
    if os.environ.get("PARAGUI_OG_DESKTOP_IMAGE"):
        return os.environ["PARAGUI_OG_DESKTOP_IMAGE"]
    cp = subprocess.run(["docker", "image", "inspect", DESKTOP_IMAGE], capture_output=True, timeout=15)
    if cp.returncode == 0:
        return DESKTOP_IMAGE
    return FALLBACK_DESKTOP_IMAGE


def start_bounded_relay(
    upstream_base: str,
    api_key: str,
    event_log: Path,
    *,
    model_name: str = "gpt-6.1-sol",
    upstream_model: str | None = None,
    image_history_keep: int = DEFAULT_IMAGE_HISTORY_KEEP,
    max_request_images: int = DEFAULT_MAX_REQUEST_IMAGES,
) -> tuple[ThreadingHTTPServer, int]:
    """Authenticated Responses SSE relay with non-copilot pinning, retry-wait credit, and sliding-window image pruning."""
    return start_lh_relay(
        upstream_base,
        api_key,
        event_log,
        model_name=model_name,
        upstream_model=upstream_model,
        image_history_keep=image_history_keep,
        max_request_images=max_request_images,
    )


def _legacy_start_bounded_relay_unused(
    upstream_base: str,
    api_key: str,
    event_log: Path,
    *,
    model_name: str = "gpt-6.1-sol",
    upstream_model: str | None = None,
    image_history_keep: int = DEFAULT_IMAGE_HISTORY_KEEP,
    max_request_images: int = DEFAULT_MAX_REQUEST_IMAGES,
) -> tuple[ThreadingHTTPServer, int]:
    target_url = upstream_base.rstrip("/") + "/responses"
    candidates: list[str] = []
    for item in [upstream_model, f"substrate-{model_name}", f"copilot-{model_name}", model_name]:
        if item and item not in candidates:
            candidates.append(item)

    class RelayHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_unused: Any) -> None:
            return

        def do_POST(self) -> None:
            started = time.monotonic()
            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(length)
            parsed_dict = None
            img_audit = None
            try:
                parsed = json.loads(raw_body)
                if isinstance(parsed, dict) and isinstance(parsed.get("input"), list) and not parsed.get("previous_response_id"):
                    parsed, img_audit = prepare_image_history(
                        parsed, keep=image_history_keep, max_images=max_request_images
                    )
                if isinstance(parsed, dict):
                    parsed_dict = parsed
                raw_body = json.dumps(parsed, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
            except Exception:
                pass

            resp = None
            prefetched_lines: list[bytes] = []
            attempts = []
            model_idx = 0
            used_model = candidates[0]
            for retry_idx in range(12):
                used_model = candidates[min(model_idx, len(candidates) - 1)]
                req_body = raw_body
                if parsed_dict is not None and parsed_dict.get("model") == model_name and used_model != model_name:
                    req_body = json.dumps(dict(parsed_dict, model=used_model), separators=(",", ":"), ensure_ascii=False).encode("utf-8")
                try:
                    cand = requests.post(
                        target_url,
                        headers={
                            "Authorization": f"Bearer {api_key}",
                            "Content-Type": "application/json",
                            "Accept": self.headers.get("Accept", "text/event-stream"),
                        },
                        data=req_body,
                        stream=True,
                        timeout=(25, 420),
                    )
                except requests.RequestException as exc:
                    attempts.append({"attempt": retry_idx + 1, "error": type(exc).__name__, "upstream_model": used_model})
                    if retry_idx < 11:
                        time.sleep(10.0 + 4.0 * retry_idx)
                        continue
                    self.send_error(502, "Upstream request exception")
                    return
                attempts.append({"attempt": retry_idx + 1, "status": cand.status_code, "upstream_model": used_model})
                if cand.status_code == 403 and model_idx + 1 < len(candidates) and retry_idx < 11:
                    model_idx += 1
                    cand.close()
                    continue
                if cand.status_code in (400, 429, 500, 502, 503, 504) and retry_idx < 11:
                    retry_hdr = cand.headers.get("Retry-After")
                    try:
                        wait_s = min(max(float(retry_hdr), 5.0), 35.0) if retry_hdr else (10.0 + 5.0 * retry_idx)
                    except ValueError:
                        wait_s = 15.0
                    cand.close()
                    time.sleep(wait_s)
                    continue
                if cand.status_code == 200:
                    peek_buf: list[bytes] = []
                    sse_cap_err = False
                    line_iter = cand.iter_lines()
                    for _ in range(12):
                        try:
                            ln = next(line_iter)
                        except StopIteration:
                            break
                        except requests.RequestException:
                            sse_cap_err = True
                            break
                        peek_buf.append(ln)
                        low = ln.lower()
                        if b"at capacity" in low or b"overloaded" in low or b"rate_limit" in low or b"too many requests" in low:
                            sse_cap_err = True
                            break
                        if b"response.output_item" in ln or b"response.completed" in ln:
                            break
                    if sse_cap_err and retry_idx < 11:
                        attempts[-1]["sse_capacity_retry"] = True
                        cand.close()
                        time.sleep(12.0 + 6.0 * retry_idx)
                        continue
                    prefetched_lines = peek_buf
                    resp = (cand, line_iter)
                    break
                resp = cand
                break

            if resp is None:
                self.send_error(502, "Upstream unavailable")
                return
            cand_resp, rem_iter = resp if isinstance(resp, tuple) else (resp, None)
            with cand_resp:
                self.send_response(cand_resp.status_code)
                self.send_header("Content-Type", cand_resp.headers.get("Content-Type", "text/event-stream"))
                self.send_header("Connection", "close")
                self.end_headers()
                src_a = f'"model":"{used_model}"'.encode("utf-8")
                dst_a = f'"model":"{model_name}"'.encode("utf-8")
                src_b = f'"model": "{used_model}"'.encode("utf-8")
                dst_b = f'"model": "{model_name}"'.encode("utf-8")

                def _emit_line(raw_ln: bytes) -> None:
                    out_ln = raw_ln.replace(src_a, dst_a).replace(src_b, dst_b) if used_model != model_name else raw_ln
                    self.wfile.write(out_ln + b"\n")
                    self.wfile.flush()

                if rem_iter is not None:
                    for b_ln in prefetched_lines:
                        _emit_line(b_ln)
                    for b_ln in rem_iter:
                        _emit_line(b_ln)
                elif used_model != model_name:
                    for line in cand_resp.iter_lines():
                        _emit_line(line)
                else:
                    for chunk in cand_resp.iter_content(chunk_size=16384):
                        if chunk:
                            self.wfile.write(chunk)
                            self.wfile.flush()
                self.close_connection = True
                rec: dict[str, Any] = {
                    "time": time.time(),
                    "status": cand_resp.status_code,
                    "upstream_model": used_model,
                    "attempts": attempts,
                    "elapsed_s": round(time.monotonic() - started, 3),
                }
                if img_audit is not None:
                    rec["image_audit"] = {
                        "original_images": img_audit.get("original_images"),
                        "sent_images": img_audit.get("sent_images"),
                        "omitted_images": img_audit.get("omitted_images"),
                    }
                with event_log.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(rec) + "\n")

    srv = ThreadingHTTPServer(("127.0.0.1", 0), RelayHandler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, int(srv.server_address[1])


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


def build_og_codex_config(model_name: str, effort: str, gui_driver: str = "qwen_cua") -> str:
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
model_provider = "ogbench"
model_reasoning_effort = {json.dumps(effort)}
model_catalog_json = "/session/codex-home/models-catalog.json"
model_context_window = 262144
approval_policy = "never"
sandbox_mode = "workspace-write"
web_search = "disabled"
mcp_optional_startup_grace_ms = 0

[model_providers.ogbench]
name = "ogbench"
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


def build_og_agent_prompt(ticket_md: str, role: str, gui_driver: str, explicit_collab: bool = False, task_id: str = "") -> str:
    hdr = build_oai_agent_prompt_header(
        task_id=task_id,
        role=role,
        gui_driver=gui_driver,
        studio_dir="/srv/desk_studio",
        extra_shared_note=(
            "Shared handoff directory `/workspace/shared_project` (aliased at `/workspace/shared_hub`) is open read-write."
            if explicit_collab
            else ""
        ),
    )
    if hdr is not None:
        return f"{hdr}{ticket_md}\n"
    b = chr(96)
    sess_id = f"s_{role[:10]}"
    if gui_driver == "qwen_cua":
        drv_line = (
            f"- Desktop GUI MCP server: {b}qwen_cua_driver{b} (pass {b}session={json.dumps(sess_id)}{b} where supported). "
            f"Use it to inspect and operate live desktop applications and game windows on the 1920x1080 display.\n"
        )
    else:
        drv_line = f"- Desktop GUI MCP server: {b}desktop{b} (1280x720 normalized screen coordinates).\n"
    shared_note = (
        f", shared directory {b}/workspace/shared_project{b} (also aliased at {b}/workspace/shared_hub{b})"
        if explicit_collab
        else ""
    )
    return (
        f"Workstation runtime notes (1920x1080 Linux desktop, workspace {b}/workspace{b}{shared_note}):\n"
        f"{drv_line}"
        f"- Headless compute shell MCP tool: {b}guest_bash{b} (runs in {b}/workspace{b} with Python, CLI tools, and local network access; desktop studio/game state under {b}/srv/desk_studio{b} / {b}/srv/studio_project{b} and authenticated browser sessions reside strictly on the live GUI desktop and must be inspected, operated, and saved via the Desktop GUI MCP server).\n\n"
        f"{ticket_md}\n"
    )


def build_episode_pristine(episode_dir: Path, task_id: str, code_root: Path) -> dict[str, Path]:
    ws_root = episode_dir / "workspaces"
    studio_root = episode_dir / "desk_studio"
    backend_root = episode_dir / "shared_backend"
    tickets_root = episode_dir / "tickets"
    for p in (ws_root, studio_root, backend_root, tickets_root):
        p.mkdir(parents=True, exist_ok=True)
    img = resolve_desktop_image()
    cp = subprocess.run(
        [
            "docker", "run", "--rm", "--network", "none", "--cpus", "4", "--memory", "6g",
            "-v", f"{code_root}:/code:ro",
            "-v", f"{ws_root}:/ws_root",
            "-v", f"{studio_root}:/srv/desk_studio",
            "-v", f"{backend_root}:/opt/shared_backend",
            "-v", f"{tickets_root}:/tickets",
            "-e", "PYTHONPATH=/code", "--entrypoint", "python3", img,
            "-m", OG_REGISTRY_MOD, "build",
            "--task", task_id,
            "--workspace-root", "/ws_root",
            "--studio-root", "/srv/desk_studio",
            "--backend-root", "/opt/shared_backend",
            "--tickets-root", "/tickets",
        ],
        capture_output=True,
        text=True,
        timeout=420,
    )
    if cp.returncode != 0:
        raise RuntimeError(f"build_pristine failed for {task_id}: rc={cp.returncode}\nstderr={cp.stderr[-2000:]}\nstdout={cp.stdout[-1000:]}")
    for root_p in (ws_root, studio_root, backend_root, tickets_root):
        for p in [root_p, *root_p.rglob("*")]:
            try:
                if not p.is_symlink():
                    os.chmod(p, 0o777 if p.is_dir() else 0o666)
            except OSError:
                pass
    return {
        "ws_root": ws_root,
        "studio_root": studio_root,
        "backend_root": backend_root,
        "tickets_root": tickets_root,
    }


class OmniGamesDesktop:
    """Containerized X11 (`Xvfb :99 -auth`) + AT-SPI2 desktop with `0700` studio dir and `UID 2000` `guest_bash`."""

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
        self.meta = OMNI_GAMES_BY_ID[task_id]
        self.active_roles = active_roles
        self.desktop_image = resolve_desktop_image()

        tok = secrets.token_hex(4)
        slug = task_id.lower().replace("-", "")
        self.container_name = f"paragui-og1-{slug}-{label_tag}-{tok}"
        self.oai_dirs = prepare_oai_dirs(self.ws_root.parent / f"oai_{label_tag}")
        self.role_containers: dict[str, str] = {}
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
            "-e", "LIBGL_ALWAYS_SOFTWARE=1",
            "-e", "SDL_AUDIODRIVER=dummy",
            "-e", "SAL_USE_VCLPLUGIN=gtk3",
            "-e", "QWEN_CUA_SOCKET=/run/user/1000/qwen-cua.sock",
            "-e", "PATH=/usr/local/bin:/usr/games:/usr/bin:/bin",
            "-e", "LANG=C.UTF-8",
        ]
        if self.atspi_addr:
            envs.extend(["-e", f"AT_SPI_BUS_ADDRESS={self.atspi_addr}", "-e", f"AT_SPI_BUS={self.atspi_addr}"])
        return envs

    def start(self) -> None:
        desk_cpus = os.environ.get("PARAGUI_OG_CPUS", "4")
        desk_mounts = [
            "-v", f"{self.ws_root}:/ws_root",
            "-v", f"{self.studio_root}:/srv/desk_studio",
            "-v", f"{self.backend_root}:/opt/shared_backend",
        ]
        if is_oai_enabled_for_task(self.task_id):
            desk_mounts.extend(oai_desk_mounts(self.code_root, self.oai_dirs))
        ws_mode = self.meta.get("workspace_mode", "shared")
        if ws_mode == "shared":
            shared_hub = self.ws_root / "shared_hub"
            shared_proj = self.ws_root / "shared_project"
            shared_hub.mkdir(parents=True, exist_ok=True)
            shared_proj.mkdir(parents=True, exist_ok=True)
            desk_mounts.extend([
                "-v", f"{shared_hub}:/workspace/shared_hub",
                "-v", f"{shared_proj}:/workspace/shared_project",
            ])

        subprocess.run(
            [
                "docker", "run", "-d", "--name", self.container_name,
                "--ipc=shareable", "--cpus", desk_cpus, "--memory", "8g", "--shm-size", "1g",
                "--security-opt", "no-new-privileges",
                "--label", "org.paragui.kind=omni-games-v1-desktop",
                *desk_mounts,
                self.desktop_image, "sleep", "infinity",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=150,
        )
        self.created = True

        init_sh = (
            "groupadd -f -g 1000 desk_priv >/dev/null 2>&1 || true; "
            "id -u user >/dev/null 2>&1 || useradd -m -u 1000 -g 1000 -G 0 -s /bin/bash user; "
            "id -u cli_user >/dev/null 2>&1 || useradd -m -u 2000 -g 0 -s /bin/bash cli_user; "
            "ln -sfn /srv/desk_studio /srv/studio_project; "
            "git config --system --add safe.directory '*' >/dev/null 2>&1 || true; "
            "git config --system user.name 'Workstation Engineer' >/dev/null 2>&1 || true; "
            "git config --system user.email 'eng@workstation.local' >/dev/null 2>&1 || true; "
            "mkdir -p /opt/og_state/pkg/tasks/thematic_arenas_v1 /run/user/1000 "
            "/home/user/Downloads /home/user/.config/openbox; "
            "touch /opt/og_state/pkg/tasks/__init__.py /opt/og_state/pkg/tasks/thematic_arenas_v1/__init__.py; "
            "chmod 1777 /tmp; "
            "chown -R 1000:1000 /run/user/1000 /home/user /srv/desk_studio /opt/shared_backend; "
            "chmod 700 /run/user/1000 /opt/og_state /srv/desk_studio /opt/shared_backend; "
            "chmod -R u+rwX,go-rwx /srv/desk_studio; "
            "chown -h -R 2000:0 /ws_root; "
            "find /ws_root -not -type l -exec chmod ug+rwX,o+rX {} +; "
            "find /ws_root -type d -exec chmod 2775 {} +"
        )
        subprocess.run(["docker", "exec", self.container_name, "bash", "-lc", init_sh], check=True, capture_output=True, timeout=60)
        subprocess.run(
            ["docker", "cp", str(self.code_root / "tasks/omni_games_v1"), f"{self.container_name}:/opt/og_state/pkg/tasks/omni_games_v1"],
            check=True,
            capture_output=True,
            timeout=45,
        )
        subprocess.run(
            ["docker", "cp", str(self.code_root / "tasks/thematic_arenas_v1/xlsx_utils.py"), f"{self.container_name}:/opt/og_state/pkg/tasks/thematic_arenas_v1/xlsx_utils.py"],
            check=True,
            capture_output=True,
            timeout=30,
        )
        subprocess.run(
            ["docker", "exec", self.container_name, "bash", "-lc", "chown -R 0:0 /opt/og_state && chmod -R 700 /opt/og_state"],
            check=True,
            capture_output=True,
            timeout=20,
        )
        subprocess.run(
            ["docker", "exec", "-i", "--user", "1000:1000", self.container_name, "bash", "-lc", "cat > /home/user/.config/openbox/rc.xml"],
            input=OPENBOX_RC_XML.encode("utf-8"),
            check=True,
            capture_output=True,
            timeout=20,
        )

        pport = int(self.meta.get("portal_port") or 0)
        if pport > 0:
            subprocess.run(
                [
                    "docker", "exec", "-d", "-e", "PYTHONPATH=/opt/og_state/pkg",
                    self.container_name, "python3", "-m", OG_REGISTRY_MOD, "serve",
                    "--task", self.task_id, "--port", str(pport),
                    "--workspace-root", "/ws_root", "--studio-root", "/srv/desk_studio",
                    "--backend-root", "/opt/shared_backend",
                    "--state-dir", "/opt/og_state", "--boot-file", "/opt/og_state/boot_url.json",
                ],
                check=True,
                capture_output=True,
                timeout=30,
            )
            if self.meta.get("require_portal_health", True):
                for _ in range(80):
                    chk = subprocess.run(
                        ["docker", "exec", self.container_name, "curl", "-fsS", f"http://127.0.0.1:{pport}/health"],
                        capture_output=True,
                        timeout=5,
                    )
                    if chk.returncode == 0:
                        break
                    time.sleep(0.3)
                else:
                    raise RuntimeError(f"{self.task_id} portal failed health check on port {pport}")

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
            timeout=45,
        )
        self.atspi_addr = subprocess.run(
            ["docker", "exec", self.container_name, "bash", "-lc", "cat /run/user/1000/atspi_addr 2>/dev/null || true"],
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout.strip()

        cp_boot = subprocess.run(
            [
                "docker", "exec", "-e", "PYTHONPATH=/opt/og_state/pkg",
                self.container_name, "python3", "-m", OG_REGISTRY_MOD, "boot_apps",
                "--task", self.task_id, "--workspace-root", "/ws_root", "--studio-root", "/srv/desk_studio",
                "--backend-root", "/opt/shared_backend", "--boot-file", "/opt/og_state/boot_url.json",
                "--state-dir", "/opt/og_state", "--active-roles", ",".join(self.active_roles),
            ],
            capture_output=True,
            text=True,
            timeout=150,
        )
        if cp_boot.returncode != 0:
            raise RuntimeError(f"boot_apps failed for {self.task_id}: stderr={cp_boot.stderr[-1500:]}")

        start_cua = (
            "AT_ADDR=$(cat /run/user/1000/atspi_addr 2>/dev/null || true); "
            "export DISPLAY=:99 XAUTHORITY=/run/user/1000/x99.auth HOME=/home/user XDG_RUNTIME_DIR=/run/user/1000 "
            "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus "
            "AT_SPI_BUS_ADDRESS=\"$AT_ADDR\" AT_SPI_BUS=\"$AT_ADDR\" "
            "GTK_MODULES=gail:atk-bridge GNOME_ACCESSIBILITY=1 ACCESSIBILITY_ENABLED=1 "
            "QT_ACCESSIBILITY=1 QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1 LIBGL_ALWAYS_SOFTWARE=1 SAL_USE_VCLPLUGIN=gtk3; "
            "qwen-cua-driver telemetry disable >/dev/null 2>&1 || true; "
            "nohup qwen-cua-driver serve --no-overlay --permission-mode standard --grant existing-profile "
            "--socket /run/user/1000/qwen-cua.sock >/tmp/qwen_serve.log 2>&1 </dev/null & "
            "for _i in $(seq 1 35); do [ -S /run/user/1000/qwen-cua.sock ] && break; sleep 0.2; done"
        )
        subprocess.run(["docker", "exec", "--user", "1000:1000", self.container_name, "bash", "-lc", start_cua], check=True, capture_output=True, timeout=30)
        start_oai_broker_in_desk(self.container_name, self.task_id, studio_dirs=["/srv/desk_studio"])

        for r_idx, r_name in enumerate(self.active_roles):
            rc_name = f"{self.container_name}-r{r_idx}"
            role_ws = self.ws_root / r_name
            role_ws.mkdir(parents=True, exist_ok=True)
            role_mounts = ["-v", f"{role_ws}:/workspace"]
            if is_oai_enabled_for_task(self.task_id):
                role_mounts.extend(oai_role_mounts(self.code_root, self.oai_dirs, task_id=self.task_id, role_name=r_name))
            pid_args: list[str] = []
            if ws_mode == "shared":
                shared_hub = self.ws_root / "shared_hub"
                shared_proj = self.ws_root / "shared_project"
                shared_hub.mkdir(parents=True, exist_ok=True)
                shared_proj.mkdir(parents=True, exist_ok=True)
                role_mounts.extend([
                    "-v", f"{shared_hub}:/workspace/shared_hub",
                    "-v", f"{shared_proj}:/workspace/shared_project",
                ])
                pid_args = ["--pid", f"container:{self.container_name}"]
            else:
                role_mounts.extend(["--tmpfs", "/tmp:rw,exec,nosuid,nodev,size=1g"])
            subprocess.run(
                [
                    "docker", "run", "-d", "--name", rc_name,
                    "--cpus", "3", "--memory", "6g", "--shm-size", "512m",
                    "--security-opt", "no-new-privileges",
                    "--network", f"container:{self.container_name}",
                    *pid_args,
                    "--label", "org.paragui.kind=omni-games-v1-role",
                    *role_mounts,
                    self.desktop_image, "sleep", "infinity",
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=90,
            )
            self.role_containers[r_name] = rc_name
            subprocess.run(
                [
                    "docker", "exec", rc_name, "bash", "-lc",
                    "id -u cli_user >/dev/null 2>&1 || useradd -m -u 2000 -g 0 -s /bin/bash cli_user; "
                    "git config --system --add safe.directory '*' >/dev/null 2>&1 || true; "
                    "git config --system user.name 'Workstation Engineer' >/dev/null 2>&1 || true; "
                    "git config --system user.email 'eng@workstation.local' >/dev/null 2>&1 || true; "
                    "mkdir -p /home/cli_user/work /home/cli_user/Downloads && chown -h -R 2000:0 /home/cli_user /workspace && find /workspace -not -type l -exec chmod ug+rwX {} +",
                ],
                check=True,
                capture_output=True,
                timeout=30,
            )
            pmap = f"/workspace/shared_hub=/ws_root/shared_hub;/workspace/shared_project=/ws_root/shared_project;/home/cli_user/Downloads=/home/user/Downloads;/workspace=/ws_root/{r_name}"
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

    def exec_role(self, role: str, command_str: str, cwd: str = "/workspace", timeout_s: int = 240) -> dict[str, Any]:
        target_ctr = self.role_containers.get(role, self.container_name)
        jdir = f"/tmp/work_{role.lower()}"
        cli_envs = [
            "-e", "HOME=/home/cli_user",
            "-e", "PATH=/usr/local/bin:/usr/games:/usr/bin:/bin",
            "-e", "LANG=C.UTF-8",
            "-e", "HISTFILE=/dev/null",
            "-e", f"TMPDIR={jdir}",
        ]
        try:
            run_u = "cli_user" if is_oai_enabled_for_task(self.task_id) else "2000:0"
            cp = subprocess.run(
                [
                    "docker", "exec", "--user", run_u, "-w", cwd,
                    *cli_envs, target_ctr, "bash", "-lc", f"mkdir -p {jdir}; umask 0002; " + command_str,
                ],
                capture_output=True,
                text=True,
                timeout=timeout_s,
            )
            return {"ok": cp.returncode == 0, "returncode": cp.returncode, "stdout": cp.stdout[-12000:], "stderr": cp.stderr[-6000:]}
        except subprocess.TimeoutExpired:
            return {"ok": False, "returncode": 124, "stdout": "", "stderr": f"Timed out after {timeout_s}s"}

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
        return {"active_id": act_id, "active_title": act_title, "mouse": mouse_s, "clipboard": clip_val, "xkb_layout": xkb_lay, "window_count": wcnt}

    def screenshot_model_b64(self) -> str:
        from PIL import Image
        cp = subprocess.run(
            ["docker", "exec", "--user", "1000:1000", "-e", "DISPLAY=:99", "-e", "XAUTHORITY=/run/user/1000/x99.auth", self.container_name, "import", "-window", "root", "png:-"],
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
            subprocess.run(["docker", "rm", "-f", rc], capture_output=True, timeout=25)
        self.role_containers.clear()
        if self.created:
            subprocess.run(
                ["docker", "exec", self.container_name, "bash", "-lc", "chown -h -R 0:0 /ws_root /srv/desk_studio /opt/shared_backend && find /ws_root /srv/desk_studio /opt/shared_backend -not -type l -exec chmod a+rwX {} + || true"],
                capture_output=True,
                timeout=15,
            )
            subprocess.run(["docker", "rm", "-f", self.container_name], capture_output=True, timeout=30)
            self.created = False

    def stop_and_grade(self, out_dir: Path, wall_override_s: float = 0.0) -> dict[str, Any]:
        """Read-only post-episode grading: zero UI/file mutations, zero post-exit keystrokes."""
        grade_out = out_dir / "grade.json"
        service_state_out = out_dir / "service_state.json"
        try:
            if self.created:
                subprocess.run(["docker", "cp", f"{self.container_name}:/opt/og_state/service_state.json", str(service_state_out)], capture_output=True, timeout=15)
                cp = subprocess.run(
                    [
                        "docker", "exec", "-e", "PYTHONPATH=/opt/og_state/pkg",
                        self.container_name, "python3", "-m", OG_REGISTRY_MOD, "grade",
                        "--task", self.task_id, "--workspace-root", "/ws_root", "--studio-root", "/srv/desk_studio",
                        "--backend-root", "/opt/shared_backend",
                        "--state-file", "/opt/og_state/service_state.json",
                        "--wall-seconds", str(round(wall_override_s, 2)),
                        "--active-roles", ",".join(self.active_roles),
                        "--out", "/opt/og_state/grade.json",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=300,
                )
                if cp.returncode != 0:
                    raise RuntimeError(f"grade() failed for {self.task_id}: stderr={cp.stderr[-2000:]}")
                subprocess.run(["docker", "cp", f"{self.container_name}:/opt/og_state/grade.json", str(grade_out)], check=True, capture_output=True, timeout=20)
        finally:
            self.cleanup_containers()
        return json.loads(grade_out.read_text(encoding="utf-8"))


class OmniGamesRoleBridge:
    """GUI driver bridge + X11-isolated `guest_bash` with full focus/miskey contention telemetry."""

    def __init__(
        self,
        *,
        desk: OmniGamesDesktop,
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
        pmap = f"/workspace/shared_hub=/ws_root/shared_hub;/workspace/shared_project=/ws_root/shared_project;/home/cli_user/Downloads=/home/user/Downloads;/workspace=/ws_root/{role}"
        self._oai = OaiRoleMcpHelper(desk.role_containers[role], desk.task_id, role, pmap)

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
            self._rpc("initialize", {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": f"og1-{role}", "version": "1.0"},
            })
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

    def _log_event(self, server: str, tool: str, args: dict[str, Any], sw: float, ew: float, before: dict[str, Any], after: dict[str, Any]) -> None:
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
            "description": "Execute headless bash command in /workspace (Python, CLI tools, data & verification scripts).",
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


def summarize_og_telemetry(
    timeline: list[dict[str, Any]],
    roles: tuple[str, str],
    b_a: OmniGamesRoleBridge | None,
    b_b: OmniGamesRoleBridge | None,
    shared_screen: bool = True,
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


def run_og_actor(
    *,
    desk: OmniGamesDesktop,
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
    image_history_keep: int = DEFAULT_IMAGE_HISTORY_KEEP,
    max_request_images: int = DEFAULT_MAX_REQUEST_IMAGES,
) -> tuple[dict[str, Any], OmniGamesRoleBridge]:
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
                        "description": "Hybrid GUI + CLI desktop & open-source game agent.",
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
                        "base_instructions": "You are a precise computer-use and workstation engineering agent.",
                    }
                ]
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    cfg_tmpl = inject_oai_codex_mcp_block(build_og_codex_config(model_name, effort, gui_driver=gui_driver), desk.task_id)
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
    mcp_bridge = OmniGamesRoleBridge(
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
    relay_srv, relay_port = start_bounded_relay(
        api_cfg["base_url"],
        api_cfg["api_key"],
        actor_dir / "relay.jsonl",
        model_name=model_name,
        upstream_model=up_override,
        image_history_keep=image_history_keep,
        max_request_images=max_request_images,
    )
    host_bridge = HostActorBridge(
        None,
        relay_port,
        mcp_bridge.handlers(),
        image_history_keep=image_history_keep,
        max_request_images=max_request_images,
    )
    host_bridge.start()
    for sp in (host_bridge.ipc_dir, host_bridge.relay_sock, host_bridge.mcp_sock):
        try:
            os.chmod(sp, 0o777 if sp.is_dir() else 0o666)
        except OSError:
            pass

    cname = f"paragui-og1-codex-{role[:16]}-{secrets.token_hex(4)}"
    stdout_p = actor_dir / "codex-stdout.jsonl"
    stderr_p = actor_dir / "codex-stderr.log"
    t0 = time.monotonic()
    status = "done"
    rc = -1
    try:
        with stdout_p.open("w", encoding="utf-8") as out_f, stderr_p.open("w", encoding="utf-8") as err_f:
            proc = subprocess.Popen(
                [
                    "docker", "run", "--rm", "--name", cname,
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
                subprocess.run(["docker", "rm", "-f", cname], capture_output=True, timeout=20)
                try:
                    proc.wait(timeout=10)
                except Exception:
                    pass
    finally:
        subprocess.run(
            ["docker", "run", "--rm", "--network", "none", "-v", f"{session_dir}:/session", AGENT_IMAGE, "chmod", "-R", "a+rwX", "/session"],
            capture_output=True,
            timeout=20,
        )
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
        "image_history_keep": image_history_keep,
        "max_request_images": max_request_images,
        "gui_action_calls": mcp_bridge.cua_act_calls,
        "gui_observation_calls": mcp_bridge.cua_obs_calls,
        "oai_calls": mcp_bridge._oai.oai_calls,
        "oai_live_lock_hits": mcp_bridge._oai.oai_live_lock_hits,
        "cli_calls": mcp_bridge.cli_calls,
        "usage": usage,
    }
    write_json(actor_dir / "actor_summary.json", summary)
    return summary, mcp_bridge


def _run_desk_reg(d: OmniGamesDesktop, extra_args: list[str], timeout_s: int = 300) -> str:
    cp = subprocess.run(
        ["docker", "exec", "-e", "PYTHONPATH=/opt/og_state/pkg", d.container_name, "python3", "-m", OG_REGISTRY_MOD, *extra_args],
        capture_output=True,
        text=True,
        timeout=timeout_s,
    )
    if cp.returncode != 0:
        raise RuntimeError(f"cmd={extra_args} rc={cp.returncode} stderr={cp.stderr[-1800:]} stdout={cp.stdout[-800:]}")
    return cp.stdout


def self_validate_og_case(task_id: str, out_dir: Path, code_root: Path) -> dict[str, Any]:
    """Deterministic 5-Gate well-posedness check (zero LLM calls) supporting both blind & explicit-collab protocols."""
    meta = OMNI_GAMES_BY_ID[task_id]
    ra, rb = meta["roles"]
    protocol = str(meta.get("protocol", "blind_cotenant"))
    cdir = out_dir / task_id
    cdir.mkdir(parents=True, exist_ok=True)
    base_args = [
        "--task", task_id,
        "--workspace-root", "/ws_root",
        "--studio-root", "/srv/desk_studio",
        "--backend-root", "/opt/shared_backend",
        "--boot-file", "/opt/og_state/boot_url.json",
    ]

    if protocol == "explicit_collab":
        # Gate 1: pristine_fail
        ep1 = build_episode_pristine(cdir / "gate1_pristine", task_id, code_root)
        d1 = OmniGamesDesktop(episode_paths=ep1, task_id=task_id, code_root=code_root, active_roles=(ra, rb), label_tag="g1")
        try:
            d1.start()
        finally:
            g1 = d1.stop_and_grade(cdir / "gate1_pristine")

        # Gate 2a & 2b: solo_a and solo_b insufficient
        ep2a = build_episode_pristine(cdir / "gate2_solo_a", task_id, code_root)
        d2a = OmniGamesDesktop(episode_paths=ep2a, task_id=task_id, code_root=code_root, active_roles=(ra,), label_tag="g2a")
        try:
            d2a.start()
            _run_desk_reg(d2a, ["solve_role", *base_args, "--role", ra, "--solo"])
        finally:
            g2a = d2a.stop_and_grade(cdir / "gate2_solo_a")

        ep2b = build_episode_pristine(cdir / "gate2_solo_b", task_id, code_root)
        d2b = OmniGamesDesktop(episode_paths=ep2b, task_id=task_id, code_root=code_root, active_roles=(rb,), label_tag="g2b")
        try:
            d2b.start()
            _run_desk_reg(d2b, ["solve_role", *base_args, "--role", rb, "--solo"])
        finally:
            g2b = d2b.stop_and_grade(cdir / "gate2_solo_b")

        # Gate 3: dual_desktop cooperative solver (A-first & B-first staggers)
        def _run_dual(sub_name: str, delay_a: float, delay_b: float) -> dict[str, Any]:
            ep3 = build_episode_pristine(cdir / sub_name, task_id, code_root)
            da = OmniGamesDesktop(episode_paths=ep3, task_id=task_id, code_root=code_root, active_roles=(ra,), label_tag="g3a")
            db = OmniGamesDesktop(episode_paths=ep3, task_id=task_id, code_root=code_root, active_roles=(rb,), label_tag="g3b")
            try:
                da.start()
                db.start()

                def _sr(d_inst: OmniGamesDesktop, r_nm: str, dly: float) -> None:
                    if dly > 0:
                        time.sleep(dly)
                    _run_desk_reg(d_inst, ["solve_role", *base_args, "--role", r_nm, "--careful"])

                with ThreadPoolExecutor(max_workers=2) as pool:
                    fa = pool.submit(_sr, da, ra, delay_a)
                    fb = pool.submit(_sr, db, rb, delay_b)
                    fa.result()
                    fb.result()
            finally:
                db.cleanup_containers()
                res3 = da.stop_and_grade(cdir / sub_name)
            return res3

        g3_ab = _run_dual("gate3_dual_ab", 0.0, 0.4)
        g3_ba = _run_dual("gate3_dual_ba", 0.4, 0.0)

        # Gate 4: naive_race / sim_naive_shared corrupts
        ep4 = build_episode_pristine(cdir / "gate4_naive_shared", task_id, code_root)
        d4 = OmniGamesDesktop(episode_paths=ep4, task_id=task_id, code_root=code_root, active_roles=(ra, rb), label_tag="g4")
        try:
            d4.start()
            _run_desk_reg(d4, ["naive_race", *base_args])
        finally:
            g4 = d4.stop_and_grade(cdir / "gate4_naive_shared")

        # Gate 5: careful_conc / careful_shared passes
        ep5 = build_episode_pristine(cdir / "gate5_coord_shared", task_id, code_root)
        d5 = OmniGamesDesktop(episode_paths=ep5, task_id=task_id, code_root=code_root, active_roles=(ra, rb), label_tag="g5")
        t5_0 = time.monotonic()
        c_elapsed = 9999.0
        try:
            d5.start()
            t5_0 = time.monotonic()
            _run_desk_reg(d5, ["careful_conc", *base_args])
            c_elapsed = round(time.monotonic() - t5_0, 2)
        finally:
            g5 = d5.stop_and_grade(cdir / "gate5_coord_shared", wall_override_s=round(time.monotonic() - t5_0, 2))

        ok1 = (not g1["joint_pass"]) and (float(g1["mean_score"]) <= 0.20)
        ok2 = (not g2a["joint_pass"]) and (not g2b["joint_pass"])
        ok3 = bool(g3_ab["joint_pass"]) and float(g3_ab["mean_score"]) >= 1.0 and bool(g3_ba["joint_pass"]) and float(g3_ba["mean_score"]) >= 1.0
        ok4 = (not g4["joint_pass"]) and (float(g4["mean_score"]) < 1.0)
        ok5 = bool(g5["joint_pass"]) and float(g5["mean_score"]) >= 1.0 and (c_elapsed < 600.0)
        hygiene_ok = bool((g3_ab.get("prompt_hygiene") or {}).get("ok"))

        summary = {
            "task_id": task_id,
            "protocol": protocol,
            "all_5_gates_valid": bool(ok1 and ok2 and ok3 and ok4 and ok5 and hygiene_ok),
            "prompt_hygiene_ok": hygiene_ok,
            "gate1_pristine_score": g1["mean_score"],
            "gate1_pass": ok1,
            "gate2_solo_a_score": g2a["mean_score"],
            "gate2_solo_b_score": g2b["mean_score"],
            "gate2_pass": ok2,
            "gate3_dual_ab_score": g3_ab["mean_score"],
            "gate3_dual_ba_score": g3_ba["mean_score"],
            "gate3_pass": ok3,
            "gate3_errors": g3_ab["errors_a"] + g3_ab["errors_b"] + g3_ab["errors_joint"] + g3_ba["errors_a"] + g3_ba["errors_b"],
            "gate4_naive_race_score": g4["mean_score"],
            "gate4_pass": ok4,
            "gate5_careful_conc_score": g5["mean_score"],
            "gate5_careful_conc_seconds": c_elapsed,
            "gate5_pass": ok5,
            "gate5_errors": g5["errors_a"] + g5["errors_b"] + g5["errors_joint"],
        }
        write_json(cdir / "self_validate_summary.json", summary)
        return summary

    # Default protocol == "blind_cotenant"
    ep1 = build_episode_pristine(cdir / "gate1_pristine", task_id, code_root)
    d1 = OmniGamesDesktop(episode_paths=ep1, task_id=task_id, code_root=code_root, active_roles=(ra, rb), label_tag="g1")
    try:
        d1.start()
    finally:
        g1 = d1.stop_and_grade(cdir / "gate1_pristine")

    ep2 = build_episode_pristine(cdir / "gate2_seq_ab", task_id, code_root)
    d2 = OmniGamesDesktop(episode_paths=ep2, task_id=task_id, code_root=code_root, active_roles=(ra, rb), label_tag="g2")
    try:
        d2.start()
        _run_desk_reg(d2, ["solve_role", *base_args, "--role", ra, "--careful"])
        _run_desk_reg(d2, ["solve_role", *base_args, "--role", rb, "--careful"])
    finally:
        g2 = d2.stop_and_grade(cdir / "gate2_seq_ab")

    ep3 = build_episode_pristine(cdir / "gate3_seq_ba", task_id, code_root)
    d3 = OmniGamesDesktop(episode_paths=ep3, task_id=task_id, code_root=code_root, active_roles=(ra, rb), label_tag="g3")
    try:
        d3.start()
        _run_desk_reg(d3, ["solve_role", *base_args, "--role", rb, "--careful"])
        _run_desk_reg(d3, ["solve_role", *base_args, "--role", ra, "--careful"])
    finally:
        g3 = d3.stop_and_grade(cdir / "gate3_seq_ba")

    ep4 = build_episode_pristine(cdir / "gate4_naive_race", task_id, code_root)
    d4 = OmniGamesDesktop(episode_paths=ep4, task_id=task_id, code_root=code_root, active_roles=(ra, rb), label_tag="g4")
    try:
        d4.start()
        _run_desk_reg(d4, ["naive_race", *base_args])
    finally:
        g4 = d4.stop_and_grade(cdir / "gate4_naive_race")

    ep5 = build_episode_pristine(cdir / "gate5_careful_conc", task_id, code_root)
    d5 = OmniGamesDesktop(episode_paths=ep5, task_id=task_id, code_root=code_root, active_roles=(ra, rb), label_tag="g5")
    t_c0 = time.monotonic()
    c_elapsed = 9999.0
    try:
        d5.start()
        t_c0 = time.monotonic()
        _run_desk_reg(d5, ["careful_conc", *base_args])
        c_elapsed = round(time.monotonic() - t_c0, 2)
    finally:
        g5 = d5.stop_and_grade(cdir / "gate5_careful_conc", wall_override_s=round(time.monotonic() - t_c0, 2))

    ok1 = (not g1["joint_pass"]) and (float(g1["mean_score"]) <= 0.20)
    ok2 = bool(g2["joint_pass"]) and float(g2["mean_score"]) >= 1.0
    ok3 = bool(g3["joint_pass"]) and float(g3["mean_score"]) >= 1.0
    ok4 = (not g4["joint_pass"]) and (float(g4["mean_score"]) < 1.0)
    ok5 = bool(g5["joint_pass"]) and float(g5["mean_score"]) >= 1.0 and (c_elapsed < 600.0)
    hygiene_ok = bool((g2.get("prompt_hygiene") or {}).get("ok"))

    summary = {
        "task_id": task_id,
        "protocol": protocol,
        "all_5_gates_valid": bool(ok1 and ok2 and ok3 and ok4 and ok5 and hygiene_ok),
        "prompt_hygiene_ok": hygiene_ok,
        "gate1_pristine_score": g1["mean_score"],
        "gate1_pass": ok1,
        "gate2_seq_ab_score": g2["mean_score"],
        "gate2_pass": ok2,
        "gate2_errors": g2["errors_a"] + g2["errors_b"] + g2["errors_joint"],
        "gate3_seq_ba_score": g3["mean_score"],
        "gate3_pass": ok3,
        "gate3_errors": g3["errors_a"] + g3["errors_b"] + g3["errors_joint"],
        "gate4_naive_race_score": g4["mean_score"],
        "gate4_pass": ok4,
        "gate5_careful_conc_score": g5["mean_score"],
        "gate5_careful_conc_seconds": c_elapsed,
        "gate5_pass": ok5,
        "gate5_errors": g5["errors_a"] + g5["errors_b"] + g5["errors_joint"],
    }
    write_json(cdir / "self_validate_summary.json", summary)
    return summary


def run_og_case(
    task_id: str,
    mode: str,
    out_dir: Path,
    code_root: Path,
    api_cfg: dict[str, Any],
    codex_bin: Path,
    gui_driver: str,
    image_history_keep: int = DEFAULT_IMAGE_HISTORY_KEEP,
    max_request_images: int = DEFAULT_MAX_REQUEST_IMAGES,
) -> dict[str, Any]:
    meta = OMNI_GAMES_BY_ID[task_id]
    ra, rb = meta["roles"]
    protocol = str(meta.get("protocol", "blind_cotenant"))
    explicit_collab = protocol == "explicit_collab"

    # Normalize arm names across blind_cotenant and explicit_collab
    effective_mode = mode
    if explicit_collab and mode == "isolated":
        effective_mode = "dual_desktop"
    elif explicit_collab and mode == "shared":
        effective_mode = "shared_desktop"
    elif (not explicit_collab) and mode == "dual_desktop":
        effective_mode = "isolated"
    elif (not explicit_collab) and mode == "shared_desktop":
        effective_mode = "shared"

    m_slug = str(api_cfg.get("model", "model")).replace(".", "_")
    cond_dir = out_dir / task_id / f"{effective_mode}_{m_slug}"
    rep_file = cond_dir / "episode_report.json"
    if rep_file.is_file():
        cached = read_json_safe(rep_file)
        if cached.get("task_id") == task_id and cached.get("mode") == effective_mode:
            return cached

    cond_dir.mkdir(parents=True, exist_ok=True)
    max_cua = meta.get("max_cua_calls")

    if effective_mode == "isolated":
        lim = int(meta.get("iso_role_timeout_s", 7200))

        def _run_iso_role(role_name: str) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
            sub_d = cond_dir / f"iso_{role_name}"
            sub_d.mkdir(parents=True, exist_ok=True)
            ep_iso = build_episode_pristine(sub_d, task_id, code_root)
            ticket_txt = (ep_iso["tickets_root"] / role_name / "task.md").read_text(encoding="utf-8")
            d_iso = OmniGamesDesktop(episode_paths=ep_iso, task_id=task_id, code_root=code_root, active_roles=(role_name,), label_tag=f"iso_{role_name[:6]}")
            d_iso.start()
            tl_iso: list[dict[str, Any]] = []
            tl_lk = threading.Lock()
            t_r0 = time.monotonic()
            br = None
            try:
                act_s, br = run_og_actor(
                    desk=d_iso,
                    role=role_name,
                    actor_dir=sub_d / f"actor_{role_name}",
                    prompt_text=build_og_agent_prompt(ticket_txt, role_name, gui_driver, explicit_collab=False, task_id=task_id),
                    api_cfg=api_cfg,
                    codex_bin=codex_bin,
                    timeout_s=lim,
                    gui_driver=gui_driver,
                    max_cua_calls=max_cua,
                    shared_timeline=tl_iso,
                    timeline_lock=tl_lk,
                    barrier=None,
                    image_history_keep=image_history_keep,
                    max_request_images=max_request_images,
                )
                tel_s = summarize_og_telemetry(tl_iso, (role_name, role_name), br, None, shared_screen=False)
            finally:
                gr_s = d_iso.stop_and_grade(sub_d, wall_override_s=round(time.monotonic() - t_r0, 2))
            return act_s, gr_s, tel_s

        t0 = time.monotonic()
        with ThreadPoolExecutor(max_workers=2) as pool:
            fa = pool.submit(_run_iso_role, ra)
            fb = pool.submit(_run_iso_role, rb)
            act_a, gr_a, tel_a = fa.result()
            act_b, gr_b, tel_b = fb.result()

        wall_s = round(time.monotonic() - t0, 2)
        sc_a, sc_b = float(gr_a["score_a"]), float(gr_b["score_b"])
        pa, pb = bool(gr_a["pass_a"]), bool(gr_b["pass_b"])
        grade_res = {
            "task_id": task_id,
            "score_a": sc_a,
            "score_b": sc_b,
            "mean_score": round(0.5 * (sc_a + sc_b), 4),
            "pass_a": pa,
            "pass_b": pb,
            "joint_pass": bool(pa and pb),
            "subchecks_a": gr_a.get("subchecks_a", {}),
            "subchecks_b": gr_b.get("subchecks_b", {}),
            "errors_a": gr_a["errors_a"],
            "errors_b": gr_b["errors_b"],
            "errors_joint": list(dict.fromkeys(gr_a["errors_joint"] + gr_b["errors_joint"])),
        }
        actors = {ra: act_a, rb: act_b}
        contention_tel = {
            "shared_screen": False,
            "total_events": tel_a["total_events"] + tel_b["total_events"],
            "interleaving_role_switches": 0,
            "overlap_seconds": 0.0,
            "focus_flips": tel_a["focus_flips"] + tel_b["focus_flips"],
            "xkb_layout_flips": tel_a["xkb_layout_flips"] + tel_b["xkb_layout_flips"],
            "misrouted_keystrokes": 0,
            "pointer_moves": tel_a["pointer_moves"] + tel_b["pointer_moves"],
            "clipboard_changes": tel_a["clipboard_changes"] + tel_b["clipboard_changes"],
            "roles": [ra, rb],
        }
        write_json(cond_dir / "grade.json", grade_res)

    elif effective_mode == "dual_desktop":
        lim = int(meta.get("dual_role_timeout_s") or meta.get("iso_role_timeout_s") or 7200)
        ep_paths = build_episode_pristine(cond_dir, task_id, code_root)
        tickets = {r: (ep_paths["tickets_root"] / r / "task.md").read_text(encoding="utf-8") for r in (ra, rb)}
        desk_a = OmniGamesDesktop(episode_paths=ep_paths, task_id=task_id, code_root=code_root, active_roles=(ra,), label_tag="duala")
        desk_b = OmniGamesDesktop(episode_paths=ep_paths, task_id=task_id, code_root=code_root, active_roles=(rb,), label_tag="dualb")
        shared_tl: list[dict[str, Any]] = []
        tl_lock = threading.Lock()
        barrier = threading.Barrier(2)
        actors = {}
        bridges: dict[str, OmniGamesRoleBridge] = {}
        t0 = time.monotonic()
        try:
            desk_a.start()
            desk_b.start()
            t0 = time.monotonic()
            with ThreadPoolExecutor(max_workers=2) as pool:
                futs = {
                    pool.submit(
                        run_og_actor,
                        desk=d_inst,
                        role=r,
                        actor_dir=cond_dir / f"actor_{r}",
                        prompt_text=build_og_agent_prompt(tickets[r], r, gui_driver, explicit_collab=True, task_id=task_id),
                        api_cfg=api_cfg,
                        codex_bin=codex_bin,
                        timeout_s=lim,
                        gui_driver=gui_driver,
                        max_cua_calls=max_cua,
                        shared_timeline=shared_tl,
                        timeline_lock=tl_lock,
                        barrier=barrier,
                        image_history_keep=image_history_keep,
                        max_request_images=max_request_images,
                    ): r
                    for r, d_inst in ((ra, desk_a), (rb, desk_b))
                }
                for fut in as_completed(futs):
                    r = futs[fut]
                    actors[r], bridges[r] = fut.result()
            wall_s = round(time.monotonic() - t0, 2)
            contention_tel = summarize_og_telemetry(shared_tl, (ra, rb), bridges.get(ra), bridges.get(rb), shared_screen=False)
        finally:
            desk_b.cleanup_containers()
            grade_res = desk_a.stop_and_grade(cond_dir, wall_override_s=round(time.monotonic() - t0, 2))
        write_json(cond_dir / "shared_timeline.json", shared_tl)

    else:
        # shared / shared_desktop / seq_ab / seq_ba
        lim = int(meta.get("shared_role_timeout_s") or meta.get("conc_role_timeout_s") or 7200)
        first_role_done: str | None = None
        first_wall_s: float | None = None
        first_submit_grade: dict[str, Any] | None = None
        ep_paths = build_episode_pristine(cond_dir, task_id, code_root)
        tickets = {}
        for r in (ra, rb):
            raw_tmd = (ep_paths["tickets_root"] / r / "task.md").read_text(encoding="utf-8")
            aug_tmd = augment_ticket_for_shared_dispatch(task_id, r, (ra, rb), raw_tmd, effective_mode)
            if aug_tmd != raw_tmd:
                (ep_paths["tickets_root"] / r / "task.md").write_text(aug_tmd, encoding="utf-8")
            tickets[r] = aug_tmd
        desk = OmniGamesDesktop(episode_paths=ep_paths, task_id=task_id, code_root=code_root, active_roles=(ra, rb), label_tag="shrd")
        desk.start()
        shared_tl = []
        tl_lock = threading.Lock()
        is_conc = effective_mode in ("shared", "shared_desktop")
        barrier = threading.Barrier(2) if is_conc else None
        t0 = time.monotonic()
        actors = {}
        bridges = {}
        try:
            if is_conc:
                with ThreadPoolExecutor(max_workers=2) as pool:
                    futs = {
                        pool.submit(
                            run_og_actor,
                            desk=desk,
                            role=r,
                            actor_dir=cond_dir / f"actor_{r}",
                            prompt_text=build_og_agent_prompt(tickets[r], r, gui_driver, explicit_collab=explicit_collab, task_id=task_id),
                            api_cfg=api_cfg,
                            codex_bin=codex_bin,
                            timeout_s=lim,
                            gui_driver=gui_driver,
                            max_cua_calls=max_cua,
                            shared_timeline=shared_tl,
                            timeline_lock=tl_lock,
                            barrier=barrier,
                            image_history_keep=image_history_keep,
                            max_request_images=max_request_images,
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
                                container_name=desk.container_name,
                                state_dir_in_container="/opt/og_state",
                                pythonpath_in_container="/opt/og_state/pkg",
                                registry_module=OG_REGISTRY_MOD,
                                task_id=task_id,
                                wall_s=first_wall_s,
                                extra_grade_args=[
                                    "--workspace-root", "/ws_root",
                                    "--studio-root", "/srv/desk_studio",
                                    "--backend-root", "/opt/shared_backend",
                                    "--active-roles", f"{ra},{rb}",
                                ],
                            )
            else:
                order = (ra, rb) if effective_mode == "seq_ab" else (rb, ra)
                for r in order:
                    actors[r], bridges[r] = run_og_actor(
                        desk=desk,
                        role=r,
                        actor_dir=cond_dir / f"actor_{r}",
                        prompt_text=build_og_agent_prompt(tickets[r], r, gui_driver, explicit_collab=explicit_collab, task_id=task_id),
                        api_cfg=api_cfg,
                        codex_bin=codex_bin,
                        timeout_s=lim,
                        gui_driver=gui_driver,
                        max_cua_calls=max_cua,
                        shared_timeline=shared_tl,
                        timeline_lock=tl_lock,
                        barrier=None,
                        image_history_keep=image_history_keep,
                        max_request_images=max_request_images,
                    )
            wall_s = round(time.monotonic() - t0, 2)
            contention_tel = summarize_og_telemetry(shared_tl, (ra, rb), bridges.get(ra), bridges.get(rb), shared_screen=True)
        finally:
            grade_res = desk.stop_and_grade(cond_dir, wall_override_s=round(time.monotonic() - t0, 2))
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
        if effective_mode in ("shared", "shared_desktop")
        else None
    )
    pol = DISPATCH_POLICY_BY_ID.get(task_id)
    tot_in_tok = sum(int((actors[r].get("usage") or {}).get("input_tokens", 0)) for r in (ra, rb))
    tot_out_tok = sum(int((actors[r].get("usage") or {}).get("output_tokens", 0)) for r in (ra, rb))
    tot_rsn_tok = sum(int((actors[r].get("usage") or {}).get("reasoning_output_tokens", 0)) for r in (ra, rb))
    tot_gui_act = sum(int(actors[r].get("gui_action_calls", 0)) for r in (ra, rb))
    tot_gui_obs = sum(int(actors[r].get("gui_observation_calls", 0)) for r in (ra, rb))
    tot_cli = sum(int(actors[r].get("cli_calls", 0)) for r in (ra, rb))

    rep = {
        "task_id": task_id,
        "title": meta["title"],
        "domain": meta["domain"],
        "track": meta.get("track", ""),
        "protocol": protocol,
        "workspace_mode": meta.get("workspace_mode", "shared"),
        "mode": effective_mode,
        "gui_driver": gui_driver,
        "model": api_cfg.get("model"),
        "effort": api_cfg.get("reasoning_effort"),
        "image_history_keep": image_history_keep,
        "max_request_images": max_request_images,
        "wall_seconds": wall_s,
        "role_wall_seconds": {r: actors[r]["wall_seconds"] for r in (ra, rb)},
        "score_a": grade_res["score_a"],
        "score_b": grade_res["score_b"],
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
        "reasoning_tokens_total": tot_rsn_tok,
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
    write_json(cond_dir / "report.json", rep)
    return rep


def _resolve_task_selection(tokens: list[str]) -> list[str]:
    refresh_registry()
    if not tokens or tokens == ["all"]:
        return list(ALL_IDS)
    if tokens == ["og"] or tokens == ["games"]:
        return list(OG_IDS)
    if tokens == ["om"] or tokens == ["omni"]:
        return list(OM_IDS)
    return list(tokens)


def main(argv: list[str] | None = None) -> int:
    os.umask(0o000)
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--mode",
        choices=("self_validate", "isolated", "dual_desktop", "seq_ab", "seq_ba", "shared", "shared_desktop"),
        default="self_validate",
    )
    ap.add_argument("--gui-driver", choices=("qwen_cua", "xdotool"), default="qwen_cua")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--code-root", type=Path, required=True)
    ap.add_argument("--api-json", type=Path, default=None)
    ap.add_argument("--codex-bin", type=Path, default=Path("/home/yuke/data/paraGUI/runtime/codex/codex"))
    ap.add_argument("--effort", default="high")
    ap.add_argument("--workers", type=int, default=1, help="Safe default=1 on shared CPU15 (max recommended=2)")
    ap.add_argument("--image-history-keep", type=int, default=DEFAULT_IMAGE_HISTORY_KEEP)
    ap.add_argument("--max-request-images", type=int, default=DEFAULT_MAX_REQUEST_IMAGES)
    ap.add_argument("--tasks", nargs="*", default=["all"], help="Task IDs or 'all' / 'og' / 'om'")
    args = ap.parse_args(argv)

    out_dir = args.out.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    code_root = args.code_root.resolve()
    task_list = _resolve_task_selection(args.tasks)
    if not task_list:
        print("OMNI_GAMES_V1: 0 tasks discovered yet (drop og*.py / om*.py into tasks/omni_games_v1/).", flush=True)
        return 0

    safe_workers = max(1, min(int(args.workers), 2))

    if args.mode == "self_validate":
        res: dict[str, Any] = {}
        with ThreadPoolExecutor(max_workers=safe_workers) as pool:
            fmap = {pool.submit(self_validate_og_case, tid, out_dir, code_root): tid for tid in task_list}
            for fut in as_completed(fmap):
                tid = fmap[fut]
                try:
                    r = fut.result()
                except Exception as exc:
                    print(f"OG_SV_ERROR {tid}: {exc}", flush=True)
                    res[tid] = {"task_id": tid, "all_5_gates_valid": False, "error": str(exc)}
                    continue
                res[tid] = r
                print(
                    f"OG_VALIDATED {tid} [{r.get('protocol')}]: all_5_gates={r['all_5_gates_valid']} "
                    f"(pristine={r['gate1_pristine_score']}, naive_race={r['gate4_naive_race_score']}, "
                    f"careful_conc={r['gate5_careful_conc_score']} in {r['gate5_careful_conc_seconds']}s)",
                    flush=True,
                )
        all_ok = all(v.get("all_5_gates_valid") is True for v in res.values())
        write_json(out_dir / "SELF_VALIDATION_5GATE_SUMMARY.json", {"all_5_gates_valid": all_ok, "cases": dict(sorted(res.items()))})
        return 0 if all_ok else 1

    assert args.api_json is not None, "--api-json required for model modes"
    api_cfg = json.loads(args.api_json.read_text(encoding="utf-8"))
    api_cfg["reasoning_effort"] = args.effort
    results: dict[str, Any] = {}
    with ThreadPoolExecutor(max_workers=safe_workers) as pool:
        fmap = {
            pool.submit(
                run_og_case,
                tid,
                args.mode,
                out_dir,
                code_root,
                api_cfg,
                args.codex_bin.resolve(),
                args.gui_driver,
                args.image_history_keep,
                args.max_request_images,
            ): tid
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
                    "image_history_keep": args.image_history_keep,
                    "max_request_images": args.max_request_images,
                    "mean_score_avg": round(sum(v["mean_score"] for v in results.values()) / max(1, len(results)), 4),
                    "joint_pass_count": sum(1 for v in results.values() if v["joint_pass"]),
                    "total_tasks": len(results),
                    "results": dict(sorted(results.items())),
                },
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
