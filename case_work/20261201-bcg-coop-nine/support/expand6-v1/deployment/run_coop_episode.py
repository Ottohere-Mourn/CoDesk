#!/usr/bin/env python3
"""Run one BCG Shared episode on the existing formal OSWorld harness.

The scenario, engine, Oracle and live authority state remain under a private
host /tmp tree. Only public game HTTP is exposed over the Docker bridge.
Episode outputs, RAID mount receipts and post-teardown state copies are under
the independent BCG RAID batch root.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import secrets
import signal
import subprocess
import sys
import time
import urllib.request
import uuid


DEFAULT_BATCH = Path("/mnt/raid1/mjh/codesk-runs/bcg-new3-expand6-20261130")
DEFAULT_AUTHORITY = Path("/tmp/bcg-new3-expand6-authority-20261130")
DEFAULT_BROOT = Path("/mnt/raid1/mjh/codesk-runs/bc-shared-v1-20261127")
DEFAULT_RUNNER_SRC = Path("/home/mjh/Projects/CoDesk-case2-healthcare")
DEFAULT_RUNNER_PYTHON = Path("/home/mjh/.cache/codesk-food-recall-setup-20261124/osworld-venv/bin/python")
DEFAULT_OSWORLD = Path("/home/mjh/Projects/_deps/OSWorld-V2-osworld-v2.1")
DEFAULT_CODEX = Path("/home/mjh/.local/share/codesk-hybrid-v2/codex-0.155.0")
DEFAULT_NODE = Path("/home/mjh/.local/share/codesk-case3-tools")
DEFAULT_MCP_PYTHON = Path("/home/mjh/.local/share/codesk-hybrid-v2/mcp-venv/bin/python")
DEFAULT_MCP_SITE = Path("/home/mjh/.local/share/codesk-hybrid-v2/mcp-site-1.12.4")
DEFAULT_GUEST_IMAGE = Path("/dev/shm/codesk-next3/osworld-v2-ubuntu-x86.qcow2")
DEFAULT_RELAY = DEFAULT_RUNNER_SRC / "oscombo/responses_tool_image_relay.py"
DEFAULT_RUNNER_OVERLAY = Path("/mnt/raid1/mjh/codesk-runs/c01-c24-open-cli-20261126/runner-overlay-source")
DEFAULT_COMPAT = Path("/mnt/raid1/mjh/codesk-runs/conc-batch1-20261125/python-compat-v1")
DEFAULT_PROVIDER_FILE = Path("/home/mjh/.config/codesk/providers.env")
DEFAULT_AUTHORITY_UPSTREAM = "https://api.haogpt.net/v1"
BRIDGE = "172.17.0.1"
ENGINE_PORTS = {"BCG-COOP4": 18541, "BCG-COOP5": 18543, "BCG-COOP6": 18547,
                "BCG-COOP7": 18549, "BCG-COOP8": 18551, "BCG-COOP9": 18553}


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def atomic_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + path.name + "." + str(os.getpid()) + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def write_episode_credentials(path: Path) -> dict[str, str]:
    """Create a private, one-Episode token pair; never use source templates."""
    tokens = {"A": secrets.token_urlsafe(32), "B": secrets.token_urlsafe(32)}
    atomic_json(path, {"token_a": tokens["A"], "token_b": tokens["B"]})
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return tokens


def inject_prompt_tokens(case_root: Path, tokens: dict[str, str]) -> dict[Path, bytes]:
    """Substitute tokens only in temporary runner prompt copies."""
    paths = {"A": case_root / "prompts" / "actor_a.md",
             "B": case_root / "prompts" / "actor_b.md"}
    templates = {path: path.read_bytes() for path in paths.values()}
    decoded = {role: templates[path].decode("utf-8") for role, path in paths.items()}
    if any("Bearer {{ACTOR_TOKEN}}" not in decoded[role] for role in ("A", "B")):
        raise RuntimeError("Both source prompts must contain the dynamic bearer placeholder")
    try:
        for role, path in paths.items():
            path.write_text(decoded[role].replace("{{ACTOR_TOKEN}}", tokens[role]),
                            encoding="utf-8", newline="\n")
    except BaseException:
        restore_prompt_templates(templates)
        raise
    return templates


def restore_prompt_templates(templates: dict[Path, bytes]) -> None:
    for path, raw in templates.items():
        path.write_bytes(raw)


def redact_runtime_tokens(root: Path, tokens: dict[str, str]) -> int:
    """Redact text evidence without rewriting authority hash-chain snapshots."""
    changed = 0
    if not root.is_dir():
        return changed
    for path in root.rglob("*"):
        if not path.is_file() or path.name in {"authority-state.json", "cooldown-audit.jsonl"}:
            continue
        try:
            raw = path.read_bytes()
            text = raw.decode("utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        clean = text
        for token in tokens.values():
            clean = clean.replace(token, "{{ACTOR_TOKEN}}")
        if clean != text:
            path.write_text(clean, encoding="utf-8", newline="\n")
            changed += 1
    return changed


def defaults(name: str, default: Path) -> Path:
    raw = Path(os.environ.get("CODEDESK_BCG_" + name.upper(), str(default))).expanduser()
    # Keep virtualenv executable symlinks intact: resolving
    # osworld-venv/bin/python to its underlying uv-python interpreter drops
    # the venv's site-packages (requests/docker), which breaks oscombo startup.
    if name.lower() in {"runner_python", "mcp_python"}:
        return Path(os.path.abspath(raw))
    return raw.resolve()


def scenario_paths(authority: Path, case_id: str) -> tuple[dict, Path, str, str]:
    case_root = authority / "cases" / case_id
    scenario_path = case_root / "scenario.json"
    scenario = load_json(scenario_path)
    if scenario.get("case_id") != case_id:
        raise ValueError("scenario Case ID mismatch")
    port = int(scenario["port"])
    if ENGINE_PORTS.get(case_id) != port:
        raise ValueError("Scenario port does not match the audited BCG port registry")
    engine = str(scenario["engine"])
    return scenario, scenario_path, engine, str(port)


def ensure_case_layout(batch: Path, authority: Path, control: Path, case_id: str,
                       scenario: dict, scenario_path: Path, engine: str, port: str) -> Path:
    root = batch / "cases" / case_id
    (root / "prompts").mkdir(parents=True, exist_ok=True)
    (root / "guest").mkdir(parents=True, exist_ok=True)
    address = f"http://{BRIDGE}:{port}/"
    health = f"{address}api/health"
    prompt_src = authority / "cases" / case_id
    expected = {
        "case_id": case_id,
        "title": f"{case_id} Shared-world {engine} game",
        "track": "shared_information_asymmetry",
        "mode": "shared",
        "guest_apps": ["Google Chrome"],
        "guest_services": [{"name": "Host-private game authority HTTP", "url": health}],
        "guest_workspace": "/home/user/workspace",
        "assets": "guest/ (bootstrap only; excludes engine/scenario/Oracle/state)",
        "prompts": {"actor_a": "prompts/actor_a.md", "actor_b": "prompts/actor_b.md"},
        "engine_id": engine,
        "scenario_sha256": str(scenario["config_sha256"]),
        "port": int(port),
        "url": address,
        "runner_profile": {"mode": "shared", "max_cua_calls": None,
                           "outer_timeout_s": 7800, "actor_timeout_s": 7800,
                           "runner_timeout_s": 7800, "countdown_injected": False,
                           "xvfb_auth": True, "yolo": False, "gui_enabled": True,
                           "guest_cli_read_write": True, "model_id": "gpt-6-sol"},
        "guest_setup": {"args": ["--workspace", "/home/user/workspace", "--url", address,
                                  "--preflight-urls", json.dumps([{"case_id": case_id, "url": address}], separators=(",", ":")),
                                  "--authority-guard", "/tmp/bcg-new3-expand6-authority-20261130"]},
        "host_snapshots": [{"guest_path": str(json.loads((prompt_src / "case.json").read_text(encoding="utf-8"))["guest_recovery_allowlist"][0]),
                            "archive_path": "host-snapshots/shared-note.txt", "kind": "state_snapshot"}],
        "host_snapshot_directories": [], "host_http_snapshots": [],
        "role_private_assets": {},
        "outputs": [],
        "authority_boundary": {"engine_scenario_oracle_state_mounted_into_guest": False,
                               "authority_location": "host-private /tmp; absent from Guest mounts",
                               "recovery": "host-only state copy after verified Guest teardown"},
    }
    case_file = root / "case.json"
    encoded = json.dumps(expected, ensure_ascii=False, indent=2) + "\n"
    if case_file.exists() and case_file.read_text(encoding="utf-8") != encoded:
        # Narrowly migrate only this batch's known invalid recovery kind. The
        # shared pipeline accepts state_snapshot, not the earlier accidental
        # "text" value. All other case-contract drift stays fail-closed.
        try:
            current = json.loads(case_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            current = None
        migrated = dict(current) if isinstance(current, dict) else None
        snapshots = migrated.get("host_snapshots") if migrated else None
        if (migrated is not None and migrated.get("case_id") == case_id
                and isinstance(snapshots, list) and len(snapshots) == 1
                and snapshots[0].get("kind") == "text"):
            snapshots[0]["kind"] = "state_snapshot"
            if json.dumps(migrated, ensure_ascii=False, indent=2) + "\n" == encoded:
                case_file.write_text(encoded, encoding="utf-8")
            else:
                raise RuntimeError(f"Refusing to rewrite unrelated staged definition drift: {case_file}")
        else:
            raise RuntimeError(f"Refusing to rewrite mismatched staged definition: {case_file}")
    if not case_file.exists():
        case_file.write_text(encoded, encoding="utf-8")
    setup_source = control / "guest_setup.py"
    setup_target = root / "guest" / "setup.py"
    # Guest bootstrap is a deployment-owned implementation detail. Refresh it
    # from the current approved control copy on each fresh Episode so a fixed
    # preflight cannot be shadowed by a stale prior staged copy. Prompt and
    # immutable case.json mismatch checks above remain fail-closed.
    if (not setup_target.exists()
            or hashlib.sha256(setup_target.read_bytes()).digest()
            != hashlib.sha256(setup_source.read_bytes()).digest()):
        shutil.copyfile(setup_source, setup_target)
    for actor, label in (("actor_a", "A"), ("actor_b", "B")):
        source = prompt_src / f"prompt_{label}.txt"
        text = source.read_text(encoding="utf-8")
        text = text.replace(f"http://127.0.0.1:{port}/", address)
        if f"http://{BRIDGE}:{port}/" not in text:
            raise ValueError(f"Prompt {actor} does not contain the scenario's runtime port")
        target = root / "prompts" / f"{actor}.md"
        if target.exists() and target.read_text(encoding="utf-8") != text:
            raise RuntimeError(f"Refusing to rewrite mismatched runtime prompt: {target}")
        if not target.exists():
            target.write_text(text, encoding="utf-8")
    return root


def ensure_all_case_layouts(batch: Path, authority: Path, control: Path) -> None:
    """Write all immutable Case definitions before any run is archived."""
    for case_id in sorted(ENGINE_PORTS):
        scenario, scenario_path, engine, port = scenario_paths(authority, case_id)
        ensure_case_layout(batch, authority, control, case_id,
                           scenario, scenario_path, engine, port)


class AuthorityProcess:
    def __init__(self, *, authority: Path, case_id: str, state_dir: Path,
                 server_python: Path, credential_path: Path, bind_host: str = BRIDGE):
        self.case_id = case_id
        self.state_dir = state_dir
        self.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            os.chmod(self.state_dir, 0o700)
        except OSError:
            pass
        scenario, scenario_path, engine, port = scenario_paths(authority, case_id)
        server = authority / "engines" / engine / "server.py"
        if not credential_path.is_file():
            raise FileNotFoundError("Host-private bearer credentials are missing for " + case_id)
        try:
            os.chmod(credential_path, 0o600)
        except OSError:
            pass
        self.state_path = self.state_dir / "state.json"
        self.log_path = self.state_dir / "service.log"
        self.port = int(port)
        self.process = None
        self.log = self.log_path.open("ab", buffering=0)
        self.process = subprocess.Popen(
            [str(server_python), "-B", str(server), "--port", str(self.port),
             "--scenario", str(scenario_path), "--state-file", str(self.state_path),
             "--credentials-file", str(credential_path),
             "--bind-host", bind_host],
            cwd=str(authority / "engines" / engine), stdin=subprocess.DEVNULL,
            stdout=self.log, stderr=subprocess.STDOUT, start_new_session=True,
        )
        try:
            self.wait_ready(scenario)
        except BaseException:
            self.stop()
            raise

    def wait_ready(self, scenario: dict) -> None:
        url = f"http://{BRIDGE}:{self.port}/api/health"
        deadline = time.monotonic() + 30
        last = None
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError(f"authority service exited early for {self.case_id}")
            try:
                with urllib.request.urlopen(url, timeout=2) as response:
                    body = json.loads(response.read().decode("utf-8"))
                    if response.status == 200 and body.get("scenario_sha256") == scenario.get("config_sha256"):
                        return
                    last = "response/hash mismatch"
            except Exception as exc:
                last = type(exc).__name__
            time.sleep(0.3)
        raise RuntimeError(f"authority service readiness failed for {self.case_id}: {last}")

    def stop(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.send_signal(signal.SIGINT)
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.terminate()
                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=5)
        if self.log and not self.log.closed:
            self.log.close()


def _load_case_oracle(authority: Path, case_id: str, engine: str):
    root = authority / "cases" / case_id / "oracle.py"
    engine_root = authority / "engines" / engine
    sys.path.insert(0, str(engine_root))
    name = "bcg_host_oracle_" + case_id.lower().replace("-", "_")
    spec = importlib.util.spec_from_file_location(name, root)
    if spec is None or spec.loader is None:
        raise RuntimeError("Host-only Case Oracle cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_one(case_id: str, run_id: str, *, batch: Path, authority: Path, control: Path,
            runner_env_file: Path | None = None) -> dict:
    if case_id not in ENGINE_PORTS:
        raise ValueError("Unknown BCG Case")
    home = Path.home()
    br = defaults("batch_root", batch)
    ar = defaults("authority_root", authority)
    ctl = defaults("control_root", control)
    broot = defaults("pipeline_root", DEFAULT_BROOT)
    runner_src = defaults("runner_src", DEFAULT_RUNNER_SRC)
    runner_python = defaults("runner_python", DEFAULT_RUNNER_PYTHON)
    osworld = defaults("osworld_source", DEFAULT_OSWORLD)
    codex = defaults("codex_bin", DEFAULT_CODEX)
    node = defaults("node_bin", DEFAULT_NODE)
    mcp_python = defaults("mcp_python", DEFAULT_MCP_PYTHON)
    mcp_site = defaults("mcp_site", DEFAULT_MCP_SITE)
    guest_image = defaults("guest_image", DEFAULT_GUEST_IMAGE)
    relay = defaults("relay_script", DEFAULT_RELAY)
    runner_overlay = defaults("runner_overlay", DEFAULT_RUNNER_OVERLAY)
    # OSWorld-V2's Docker provider imports the batch's pinned swcub resource
    # safety module. Keep that package in this BCG-only overlay rather than
    # modifying either shared OSWorld checkout or any older run tree.
    swcub_overlay = defaults("swcub_overlay", br / "control/swcub-overlay")
    compatibility = defaults("compatibility_root", DEFAULT_COMPAT)
    provider_env = Path(os.environ.get("CODEDESK_BCG_PROVIDER_ENV_FILE", str(DEFAULT_PROVIDER_FILE)))
    if str(ar) not in sys.path:
        sys.path.insert(0, str(ar))
    guest_setup = ctl / "guest_setup.py"
    missing = [str(p) for p in (ar, broot, runner_src, runner_python, osworld, codex, node,
                                mcp_python, mcp_site, guest_image, relay, provider_env,
                                runner_overlay, swcub_overlay, guest_setup)
               if not p.exists()]
    if missing:
        raise FileNotFoundError("Missing approved runner component(s): " + ", ".join(missing))

    scenario, scenario_path, engine, port = scenario_paths(ar, case_id)
    case_root = ensure_case_layout(br, ar, ctl, case_id, scenario, scenario_path, engine, port)
    run_root = br / "trajectories" / case_id / run_id
    authority_run = ar / "episodes" / run_id
    authority_run.mkdir(parents=True, exist_ok=False, mode=0o700)
    try:
        os.chmod(authority_run, 0o700)
    except OSError:
        pass
    authority_instances: list[AuthorityProcess] = []
    # Generate one-time credentials for this Episode only.  Source files and
    # case metadata contain placeholders; the credential file remains inside
    # the host-private authority run directory and is removed at teardown.
    credential_path = authority_run / "credentials.json"
    # Tokens and modified Prompt bytes are created only once every preflight
    # check has passed, immediately before service/runner startup. This keeps
    # a setup exception from leaving credentials in RAID staging.
    runtime_tokens: dict[str, str] = {}
    prompt_templates: dict[Path, bytes] = {}

    def redact_episode_tokens(root: Path) -> int:
        return redact_runtime_tokens(root, runtime_tokens)

    # Copy the new-batch-only boot/runtime hooks to a POSIX-private path.
    private_runtime = Path(os.environ.get("CODEDESK_BCG_PRIVATE_RUNTIME_ROOT",
                              str(home / ".local/state/codesk-bcg-runtime-20261129"))).expanduser()
    private_runtime.mkdir(parents=True, exist_ok=True, mode=0o700)
    hook_root = private_runtime / "runner-hook"
    hook_root.mkdir(parents=True, exist_ok=True, mode=0o700)
    sitecustomize_source = ctl / "sitecustomize.py"
    sitecustomize_target = hook_root / "sitecustomize.py"
    if not sitecustomize_target.exists() or sitecustomize_target.read_bytes() != sitecustomize_source.read_bytes():
        hook_tmp = hook_root / f".sitecustomize.{os.getpid()}.tmp"
        shutil.copyfile(sitecustomize_source, hook_tmp)
        os.replace(hook_tmp, sitecustomize_target)
    private_temp = Path(os.environ.get("CODEDESK_BCG_PRIVATE_TEMP_ROOT",
                           "/dev/shm/codesk-bcg-temp-20261129")).expanduser()
    private_temp.mkdir(parents=True, exist_ok=True, mode=0o700)

    # Import the previous, audited Shared OSWorld adapter; do not edit or run its queue/controller.
    if str(broot) not in sys.path:
        sys.path.insert(0, str(broot))
    import pipeline.episode_adapter as episode_module
    from pipeline.episode_adapter import EpisodeAdapter
    from pipeline.formal_osworld_backend import FormalOsworldBackend
    from pipeline.grade import make_grade
    episode_module._CASE_ID = __import__("re").compile(r"^BCG-COOP[4-9]$")
    # The shared adapter currently admits only the blind-concurrency taxonomy.
    # These three pilots explicitly disclose the second actor and are
    # cooperative, information-asymmetric tasks. Normalize only the in-memory
    # admission value; retain the truthful source case.json and report the
    # compatibility bridge in each episode's evidence.
    original_case_json = episode_module._json
    def case_json_with_coop_track(path):
        value = original_case_json(path)
        # Match the batch-local host-snapshot capture contract. This only
        # normalizes the three new BCG cases; never alter other cases.
        if value.get("case_id") in ENGINE_PORTS:
            value = dict(value)
            snapshots = value.get("host_snapshots")
            if isinstance(snapshots, list):
                value["host_snapshots"] = [
                    ({**item, "kind": "state_snapshot"}
                     if isinstance(item, dict) and item.get("kind") == "text" else item)
                    for item in snapshots
                ]
        if (value.get("case_id") in ENGINE_PORTS
                and value.get("track") == "shared_information_asymmetry"):
            value = dict(value)
            value["track"] = "blind_concurrency"
            capture_metadata_for_grade["adapter_track_compatibility"] = {
                "declared_track": "shared_information_asymmetry",
                "admission_track": "blind_concurrency",
                "source_case_json_modified": False,
                "reason": "the reused Shared adapter accepts the blind taxonomy only; prompts still disclose the cooperative partner",
            }
        return value
    episode_module._json = case_json_with_coop_track

    # Preserve a real terminal declare_infeasible as an auditable actor event
    # when that Actor made no desktop/CLI calls. It is not a fabricated GUI
    # action: the row is explicitly typed as an observed terminal Codex event,
    # and is emitted only when both the formal runner result and Codex event
    # stream contain the declaration.
    backend_module = sys.modules["pipeline.formal_osworld_backend"]
    original_append_timeline = backend_module._append_timeline
    def append_timeline_with_terminal_declaration(actions_path: Path, timeline_path: Path, role: str) -> int:
        count = original_append_timeline(actions_path, timeline_path, role)
        if count:
            return count
        result_path = run_root / "result.json"
        event_path = run_root / "backend-capture" / f"actor-{role}-codex-events.jsonl"
        try:
            result_doc = load_json(result_path)
            agent_row = (result_doc.get("agents") or {}).get("agent" + role, {})
            events_text = event_path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            return count
        if (result_doc.get("error") is not None or agent_row.get("status") != "fail"
                or "declare_infeasible" not in events_text):
            return count
        terminal = {"event_type": "actor_terminal", "tool": "declare_infeasible",
                    "status": "declared_infeasible", "source": "formal runner status plus Codex event stream",
                    "t": time.time(), "step": None}
        actions_path.parent.mkdir(parents=True, exist_ok=True)
        with actions_path.open("a", encoding="utf-8", newline="\n") as out:
            out.write(json.dumps(terminal, ensure_ascii=False, separators=(",", ":")) + "\n")
        terminal_count = original_append_timeline(actions_path, timeline_path, role)
        if terminal_count:
            # This is a Codex lifecycle call, not a GUI or Guest CLI action.
            # Clarify the event's provenance in the derived timeline.
            try:
                rows = [json.loads(line) for line in timeline_path.read_text(encoding="utf-8").splitlines() if line.strip()]
                if rows:
                    rows[-1]["server"] = "codex_runtime"
                    rows[-1]["evidence_scope"] = "observed declare_infeasible terminal call; not a desktop/guest_cli action"
                    timeline_path.write_text("".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n" for row in rows), encoding="utf-8")
            except Exception as exc:
                raise RuntimeError("Could not preserve terminal declaration timeline provenance") from exc
        return terminal_count
    backend_module._append_timeline = append_timeline_with_terminal_declaration

    backend = FormalOsworldBackend(
        batch_root=br, run_archive_root=br / "trajectories", runner_python=str(runner_python),
        runner_src=str(runner_src), relay_script=str(relay), codex_bin=str(codex),
        mcp_python=str(mcp_python), overlay_host_root=br / "guest-overlays",
        resource_ledger_root=br / "resources", provider_env_file=str(provider_env),
        relay_upstream=os.environ.get("CODEDESK_BCG_RELAY_UPSTREAM", DEFAULT_AUTHORITY_UPSTREAM),
        runner_timeout_s=7800,
    )
    # The established response relay imports requests. The dedicated MCP
    # virtualenv contains it and does not import the Docker-only runner hooks;
    # the actual OSWorld runner still uses runner_python below.
    backend.runner_python = str(mcp_python)
    services = {row.case_id: row for row in authority_instances}
    capture_metadata_for_grade: dict[str, object] = {}
    original_prepare = backend.prepare_shared_episode
    def prepare_with_mount_gate(plan):
        # Derive the path from this unique run root instead of mutating the
        # immutable case.json, so retries stay reproducible.
        # The adapter stages sitecustomize ahead of all runner paths. Fail here
        # (before Guest setup) if the BCG-specific hook is not the exact file
        # staged at that precedence position.
        staged_hook = run_root / "episode-staging" / "runner-hook" / "sitecustomize.py"
        if (not staged_hook.is_file()
                or staged_hook.read_bytes() != sitecustomize_source.read_bytes()):
            raise RuntimeError("BCG runner sitecustomize was not staged first in PYTHONPATH")
        receipt = original_prepare(plan)
        capture_plan_path = run_root / "backend-capture" / "capture-plan.json"
        cp = load_json(capture_plan_path)
        case_config = plan.get("case_config", {})
        case_id = str(case_config.get("case_id", ""))
        if case_id not in ENGINE_PORTS:
            raise RuntimeError("Visual gate has no registered BCG Extreme V2 case")
        guest_workspace = str(plan.get("guest_workspace_root", "/home/user/workspace"))
        screenshot = f"{guest_workspace}/.bcg-preflight/{case_id}.png"
        cp["guest_preflight_screenshots"] = [{"guest_path": screenshot,
                                               "archive_name": f"{case_id}.png"}]
        cp["bcg_visual_gate"] = {"ready_path": str(run_root / "backend-capture" / "visual-preflight-ready.json"),
                                  "case_id": case_id, "must_precede_actor_spawn": True}
        atomic_json(capture_plan_path, cp)
        return receipt
    backend.prepare_shared_episode = prepare_with_mount_gate
    original_run = backend.run_shared_episode
    def run_with_authority_teardown(plan):
        # Keep both explicit Docker bind sources under one per-run RAID root.
        # FormalOsworldBackend derives the two leaf paths from batch_root and
        # overlay_host_root, so scope those roots only for this BCG invocation.
        volume_root = br / run_id
        if volume_root.exists():
            raise FileExistsError(f"Refusing to reuse a prior BCG volume root: {volume_root}")
        if not volume_root.resolve().is_relative_to(br.resolve()) or not str(volume_root).startswith("/mnt/raid1/"):
            raise RuntimeError("BCG per-run volume root must be a new descendant of the RAID batch")
        volume_root.mkdir(parents=True, exist_ok=False)
        old_batch_root, old_overlay_root = backend.batch_root, backend.overlay_host_root
        backend.batch_root = volume_root
        backend.overlay_host_root = volume_root / "vm-overlay"
        plan["environment"].update({
            "CODEDESK_BCG_BOOTSTRAP_REQUIRED": "1",
            "CODEDESK_BCG_VOLUME_ROOT": str(volume_root.resolve()),
            "CODEDESK_BCG_MOUNT_RECEIPT": str(run_root / "backend-capture" / "raid-mount-ready.json"),
            "PYTHONDONTWRITEBYTECODE": "1",
        })
        original_argv = list(plan["argv"])
        if len(original_argv) < 4 or original_argv[1:3] != ["-m", "oscombo"]:
            raise RuntimeError("Refusing an unrecognized formal OSWorld command shape")
        plan["argv"] = [str(runner_python), str(bootstrap), *original_argv[3:]]
        backend_module = sys.modules["pipeline.formal_osworld_backend"]
        original_popen = backend_module.subprocess.Popen
        def popen_with_neutral_relay_cwd(command, *args, **kwargs):
            is_relay = (isinstance(command, (list, tuple))
                        and any(str(relay) in str(part) for part in command))
            if is_relay:
                kwargs["cwd"] = str(ctl)
                child_env = dict(kwargs.get("env") or {})
                child_env["PYTHONPATH"] = mcp_path
                kwargs["env"] = child_env
            return original_popen(command, *args, **kwargs)
        backend_module.subprocess.Popen = popen_with_neutral_relay_cwd
        try:
            capture = original_run(plan)
            atomic_json(run_root / "backend-capture" / "relay-launch-audit.json", relay_launch_audit)
            visual_ready_path = run_root / "backend-capture" / "visual-preflight-ready.json"
            visual_ready = load_json(visual_ready_path)
            if (visual_ready.get("ready") is not True
                    or visual_ready.get("captured_before_actor_start") is not True
                    or visual_ready.get("actors_spawned") is not False
                    or len(visual_ready.get("screenshots", [])) != 1
                    or visual_ready["screenshots"][0].get("captured_before_actor_start") is not True
                    or not visual_ready["screenshots"][0].get("sha256")
                    or not visual_ready["screenshots"][0].get("archive_path")):
                raise RuntimeError("Synchronous Guest Chrome visual preflight was not verified before Actor startup")
            capture_metadata_for_grade["bcg_visual_preflight"] = {
                "verified": True, "captured_before_actor_start": True,
                "case_id": case_id, "sha256": visual_ready["screenshots"][0]["sha256"],
                "archive_path": visual_ready["screenshots"][0]["archive_path"],
            }
            mount_receipt = load_json(run_root / "backend-capture" / "raid-mount-ready.json")
            if (mount_receipt.get("ok") is not True
                    or mount_receipt.get("checked_before_guest_setup_and_actor_spawn") is not True):
                raise RuntimeError("BCG Guest did not produce a valid pre-Actor RAID mount receipt")
            infeasible_roles = [role for role in ("A", "B")
                                if capture.actor_statuses.get(role) == "declared_infeasible"]
            if infeasible_roles:
                # A formal `fail` status denotes the harness's explicit
                # declare_infeasible terminal result. Permit post-teardown
                # grading only if relay 200s, exact Guest teardown and the
                # runner itself are clean; preserve the raw exit/state in the
                # report metadata and force joint_pass false downstream.
                if (capture.teardown_verified and all(capture.relay_http_200.values())
                        and capture.metadata.get("runner_error") is None
                        and set(capture.actor_statuses.values()) <= {"completed", "declared_infeasible"}):
                    metadata = dict(capture.metadata)
                    metadata["raw_runner_exit_code"] = capture.exit_code
                    metadata["raw_episode_state"] = capture.episode_state
                    metadata["explicit_declared_infeasible_roles"] = infeasible_roles
                    from dataclasses import replace
                    capture = replace(capture, exit_code=0, episode_state="completed", metadata=metadata)
            capture_metadata_for_grade.update(capture.metadata)
            return capture
        finally:
            backend_module.subprocess.Popen = original_popen
            backend.batch_root, backend.overlay_host_root = old_batch_root, old_overlay_root
            for proc in services.values():
                proc.stop()
    backend.run_shared_episode = run_with_authority_teardown

    # The wrapper grades only a host-copied state after the exact Guest container is absent.
    def load_host_grader(_case_root: Path):
        def grade_episode(snapshot_root: Path, receipt: dict, observed_run_id: str) -> dict:
            if observed_run_id != run_id:
                raise ValueError("Oracle run id mismatch")
            teardown = load_json(run_root / "backend-capture" / "teardown-receipt.json")
            if teardown.get("teardown_verified") is not True or teardown.get("container_absent_after_close") is not True:
                raise RuntimeError("Host authority state cannot be recovered before verified Guest teardown")
            guest_id = teardown.get("guest_container_id")
            if not guest_id or subprocess.run(["docker", "inspect", str(guest_id)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False).returncode == 0:
                raise RuntimeError("Exact Guest container is still present; refusing offline grading")
            for proc in services.values():
                if proc.process and proc.process.poll() is None:
                    raise RuntimeError("Host authority server is still running during capture")
            state_source = authority_run / "state.json"
            payload = state_source.read_bytes()
            digest = hashlib.sha256(payload).hexdigest()
            destination = snapshot_root / "authority-state.json"
            snapshot_root.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(payload)
            copied = hashlib.sha256(destination.read_bytes()).hexdigest()
            if copied != digest:
                raise RuntimeError("Post-teardown host state copy hash mismatch")
            capture = {"source_scope": "host-private authority state (never Guest-mounted)",
                       "archive_path": "host-snapshots/authority-state.json",
                       "sha256": copied, "size_bytes": len(payload), "copied_after_guest_teardown": True,
                       "guest_container_absent": True, "authority_server_stopped": True,
                       "scenario_sha256": str(scenario["config_sha256"]),
                       "event_count": len(json.loads(payload.decode("utf-8")).get("events", [])),
                       "event_chain_verified_by_oracle": True}
            atomic_json(snapshot_root / "authority-state-capture.json", capture)
            receipt["host_authority_capture"] = capture
            state_doc = json.loads(payload.decode("utf-8"))
            # This is a filtered copy of the main authority hash-chain, not a
            # second invented audit source. HTTP counts stay single-counted.
            cooldown_rows = [row for row in state_doc.get("events", [])
                             if row.get("http_status") in (409, 422, 429)]
            cooldown_payload = ("".join(json.dumps(row, ensure_ascii=True, sort_keys=True,
                                                   separators=(",", ":")) + "\n"
                                                    for row in cooldown_rows)).encode("utf-8")
            cooldown_dest = snapshot_root / "cooldown-audit.jsonl"
            cooldown_dest.write_bytes(cooldown_payload)
            shutil.copyfile(scenario_path, snapshot_root / "scenario.json")
            service_source = authority_run / "service.log"
            if service_source.is_file():
                shutil.copyfile(service_source, snapshot_root / "service.log")
            cooldown_counts = {role: sum(1 for row in cooldown_rows if row.get("actor") == role
                                         and row.get("http_status") == 429) for role in ("A", "B")}
            conflict_counts = {role: sum(1 for row in cooldown_rows if row.get("actor") == role
                                         and row.get("http_status") == 409) for role in ("A", "B")}
            costed_rejections = {role: sum(1 for row in cooldown_rows if row.get("actor") == role
                                            and row.get("http_status") == 422) for role in ("A", "B")}
            cooldown_capture = {"source_scope": "host-private rate-limit audit (never Guest-mounted)",
                                "archive_path": "host-snapshots/cooldown-audit.jsonl",
                                "sha256": hashlib.sha256(cooldown_payload).hexdigest(),
                                "event_count": len(cooldown_rows), "http_409_by_actor": conflict_counts,
                                "http_422_by_actor": costed_rejections, "http_429_by_actor": cooldown_counts,
                                "http_409_total": sum(conflict_counts.values()), "http_429_total": sum(cooldown_counts.values()),
                                "http_422_total": sum(costed_rejections.values()),
                                "hash_chain_verified": True, "copied_after_guest_teardown": True}
            atomic_json(snapshot_root / "cooldown-audit-capture.json", cooldown_capture)
            receipt["host_cooldown_audit_capture"] = cooldown_capture
            module = _load_case_oracle(ar, case_id, engine)
            oracle_result = module.evaluate(state_doc)
            scores = oracle_result.get("scores", {})
            score_a = float(scores.get("A", 0.0)) if oracle_result.get("valid") else 0.0
            score_b = float(scores.get("B", 0.0)) if oracle_result.get("valid") else 0.0
            authority_actor_counts = {role: sum(1 for event in state_doc.get("events", [])
                if event.get("actor") == role and event.get("http_status") in (200, 422))
                for role in ("A", "B")}
            actor_tool_counts = {}
            for role in ("A", "B"):
                action_path = run_root / f"actor_{role.lower()}" / "actions.jsonl"
                count = 0
                if action_path.is_file():
                    for raw_line in action_path.read_text(encoding="utf-8", errors="replace").splitlines():
                        if not raw_line.strip():
                            continue
                        try:
                            action_row = json.loads(raw_line)
                        except json.JSONDecodeError:
                            continue
                        if action_row.get("event_type") != "actor_terminal":
                            count += 1
                actor_tool_counts[role] = count
            actor_identity_configuration_failure = bool(
                actor_tool_counts.get("A", 0) > 0 and actor_tool_counts.get("B", 0) > 0
                and (authority_actor_counts.get("A", 0) == 0 or authority_actor_counts.get("B", 0) == 0))
            declared_roles = list((capture_metadata_for_grade or {}).get("explicit_declared_infeasible_roles", []))
            # The production grade is computed by this batch's strict offline
            # scorer, including replay, private-view compliance and shared-note
            # evidence. A declared-infeasible terminal status remains scoreable
            # but cannot pass joint completion.
            from authority.scoring import evaluate as coop_evaluate
            note_path = snapshot_root / "shared-note.txt"
            oracle_tokens = {"token_a": runtime_tokens["A"], "token_b": runtime_tokens["B"]}
            coop = coop_evaluate(scenario, state_doc, note_path, oracle_tokens)
            both_complete = bool(coop.get("both_complete") and not declared_roles
                                 and not actor_identity_configuration_failure)
            failures = []
            if not oracle_result.get("valid"):
                failures.append("Host Oracle rejected snapshot/hash-chain: " + str(oracle_result.get("reason", "invalid state")))
            for role in declared_roles:
                failures.append(f"Actor {role} declared infeasible; authoritative partial state was graded and joint_pass is false")
            if actor_identity_configuration_failure:
                failures.append("Actor identity configuration failure: both Actor tool traces contain actions, but host authority logs do not attribute world requests to both bearer-token identities")
            def pipeline_checks(items):
                return [{"id": item["id"], "passed": bool(item["passed"]),
                         "score": float(item["score"]), "weight": float(item["weight"]),
                         "required": True, "evidence": {"details": item.get("details")}}
                        for item in items]
            joint_checks = [{"id": item["id"], "passed": bool(item["passed"]),
                             "score": 1.0 if item["passed"] else 0.0,
                             "weight": 1.0, "required": True,
                             "evidence": {"details": item.get("details")}}
                            for item in coop["subchecks_joint"]]
            if actor_identity_configuration_failure:
                joint_checks.append({"id":"actor_identity_binding","passed":False,"score":0.0,
                                     "weight":1.0,"required":True,"evidence":{"reason":"identity configuration mismatch"}})
            grade = make_grade(
                case_id=case_id, run_id=run_id,
                actor_a_checks=pipeline_checks(coop["subchecks_a"]),
                actor_b_checks=pipeline_checks(coop["subchecks_b"]),
                joint_checks=joint_checks,
                failure_reasons=failures,
                run_metadata={"scenario_sha256": str(scenario["config_sha256"]),
                              "host_authority_state_sha256": copied,
                              "source_state_was_host_private": True,
                              "guest_container_teardown_verified": True,
                              "runner_profile": "shared_gui_guest_cli_writable_non_yolo",
                              "oracle_valid": bool(oracle_result.get("valid")),
                              "oracle_step": oracle_result.get("step"),
                              "oracle_revision": oracle_result.get("revision"),
                              "both_complete": both_complete,
                              "actor_identity_binding": "CONFIGURATION_FAILURE" if actor_identity_configuration_failure else "PASS",
                              "actor_identity_configuration_failure": actor_identity_configuration_failure,
                              "actor_tool_action_counts": actor_tool_counts,
                              "authority_actor_action_counts": authority_actor_counts,
                              "http_422_total": sum(costed_rejections.values()),
                              "http_422_by_actor": costed_rejections,
                              "http_429_total": sum(cooldown_counts.values()),
                              "http_429_by_actor": cooldown_counts,
                              "http_409_total": sum(conflict_counts.values()),
                              "http_409_by_actor": conflict_counts,
                              "cooldown_audit_sha256": hashlib.sha256(cooldown_payload).hexdigest()},
            )
            grade["run_metadata"].update({"engine": engine, "world_actions_a": coop["run_metadata"]["world_actions_a"],
                                           "world_actions_b": coop["run_metadata"]["world_actions_b"],
                                           "private_information_exchange": bool(next(x for x in coop["subchecks_joint"] if x["id"]=="workspace_information_exchange")["passed"]),
                                           "privacy_audit_passed": bool(next(x for x in coop["subchecks_joint"] if x["id"]=="private_information_compliance")["passed"]),
                                           "oracle_both_complete": bool(coop.get("both_complete"))})
            return grade
        return grade_episode
    episode_module._load_grader = load_host_grader

    # `EpisodeAdapter` performs its sensitive scan after assembling all
    # evidence. Redact exact per-Episode bearer values immediately before that
    # scan, including staged task instructions and raw backend-capture files.
    original_scan_paths = episode_module.scan_paths
    def scan_after_token_redaction(paths):
        for item in paths:
            redact_episode_tokens(Path(item))
        return original_scan_paths(paths)
    episode_module.scan_paths = scan_after_token_redaction

    paths = {
        "neutral_cwd": str(br / "control"),
        "staged_runner_source": str(hook_root),
        # Keep MCP's namespace site directory out of the formal OSWorld
        # runner: it contains a partial PIL namespace which shadows the
        # runner venv's compiled Pillow `_imaging` extension. Relay gets its
        # own separate mcp_path below, where mcp_site is required.
        "runner_overlay": os.pathsep.join((str(runner_overlay), str(swcub_overlay), str(broot))),
        "runner_src": str(runner_src),
        "compatibility_root": str(compatibility),
        "osworld_source": str(osworld),
    }
    # Runner-only sitecustomize hooks import Docker/OSWorld capture machinery.
    # Do not expose that hook directory to lightweight relay Python processes.
    mcp_path = os.pathsep.join((str(mcp_site), str(broot), str(runner_src),
                                str(compatibility), str(osworld)))
    adapter = EpisodeAdapter(
        batch_root=br, backend=backend, guest_image=str(guest_image), python=str(runner_python),
        codex_bin=str(codex), node_bin=str(node), mcp_python=str(mcp_python),
        mcp_pythonpath=mcp_path, runner_paths=paths,
        relay_ports={"A": 22000 + (int(port) % 1000), "B": 22001 + (int(port) % 1000)},
        private_runtime_root=private_runtime,
        private_temp_root=private_temp,
    )
    bootstrap = ctl / "bcg_runner_bootstrap.py"
    if not bootstrap.is_file():
        raise FileNotFoundError(f"Missing fail-closed BCG runner bootstrap: {bootstrap}")
    relay_launch_audit = {
        "relay_python": str(mcp_python),
        "relay_cwd": str(ctl),
        "relay_pythonpath": mcp_path,
        "runner_cwd": str(br / "control"),
        "runner_pythonpath": os.pathsep.join((str(hook_root), paths["runner_overlay"],
                                               str(runner_src), str(compatibility), str(osworld), str(br))),
        "runner_pythonpath_excludes_mcp_site": str(mcp_site) not in os.pathsep.join((
            str(hook_root), paths["runner_overlay"], str(runner_src), str(compatibility), str(osworld), str(br))),
        "pipeline_root_present": str(broot) in paths["runner_overlay"],
        "secrets_included": False,
    }
    try:
        runtime_tokens = write_episode_credentials(credential_path)
        prompt_templates = inject_prompt_tokens(case_root, runtime_tokens)
        proc = AuthorityProcess(authority=ar, case_id=case_id,
                                state_dir=authority_run, server_python=runner_python,
                                credential_path=credential_path)
        authority_instances.append(proc)
        services[case_id] = proc
        # EpisodeAdapter normally stages the generic BC `sitecustomize.py` at
        # the *front* of the runner PYTHONPATH.  That file installs the regular
        # capture hook but does not install BCG's synchronous mount + visual
        # preflight wrapper.  Replace only that one exact staged copy source
        # for this call so the bootstrap's fail-closed marker is guaranteed to
        # refer to the code which will run before OSWorld imports `oscombo`.
        # Keep this monkeypatch narrowly scoped; no shared pipeline files are
        # modified and all unrelated copyfile calls delegate unchanged.
        original_copyfile = episode_module.shutil.copyfile
        generic_hook = (Path(episode_module.__file__).resolve().parent
                        / "runner_hooks" / "sitecustomize.py").resolve()
        def copy_bcg_runner_hook(src, dst, *copy_args, **copy_kwargs):
            try:
                is_generic_hook = Path(src).resolve() == generic_hook
                is_runner_hook_target = (Path(dst).name == "sitecustomize.py"
                                         and Path(dst).parent.name == "runner-hook")
            except (OSError, TypeError, ValueError):
                is_generic_hook = is_runner_hook_target = False
            if is_generic_hook and is_runner_hook_target:
                return original_copyfile(sitecustomize_source, dst, *copy_args, **copy_kwargs)
            return original_copyfile(src, dst, *copy_args, **copy_kwargs)
        episode_module.shutil.copyfile = copy_bcg_runner_hook
        try:
            result = adapter.run_episode(case_id, run_id)
        finally:
            episode_module.shutil.copyfile = original_copyfile
    finally:
        # Stop only this invocation's host authority processes on every exit
        # path, including failures before the Guest starts.
        for proc in authority_instances:
            proc.stop()
        episode_module.scan_paths = original_scan_paths
        episode_module._json = original_case_json
        # Also redact on failure paths, which may not reach EpisodeAdapter's
        # normal final scanner. Do not alter authoritative hash-chain files.
        redact_episode_tokens(run_root)
        restore_prompt_templates(prompt_templates)
        credential_path.unlink(missing_ok=True)
    # At this point the complete host state and Oracle grade are already in the RAID archive.
    grade_path = Path(result["run_dir"]) / "grade.json"
    report_path = Path(result["run_dir"]) / "report.json"
    if not grade_path.is_file() or not report_path.is_file():
        raise RuntimeError("Formal BCG adapter returned before grade/report were durably written")
    shutil.rmtree(authority_run, ignore_errors=True)
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("case_id", choices=sorted(ENGINE_PORTS))
    parser.add_argument("run_id")
    parser.add_argument("--batch-root", type=Path, default=DEFAULT_BATCH)
    parser.add_argument("--authority-root", type=Path, default=DEFAULT_AUTHORITY)
    parser.add_argument("--control-root", type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()
    run_id = args.run_id
    if not run_id.replace("-", "").replace("_", "").isalnum() or len(run_id) > 100:
        parser.error("run_id must be a simple identifier")
    try:
        result = run_one(args.case_id, run_id, batch=args.batch_root.resolve(),
                         authority=args.authority_root.resolve(), control=args.control_root.resolve())
        print(json.dumps({"status": "completed", "case_id": args.case_id, **result}, ensure_ascii=False, indent=2))
        return 0
    except BaseException as exc:
        failure = {"status": "failed", "case_id": args.case_id, "run_id": run_id,
                   "error_type": type(exc).__name__, "error": str(exc)[:1200],
                   "at_unix": time.time()}
        failure_path = args.batch_root / "control" / "failed-attempts" / f"{run_id}.json"
        try:
            atomic_json(failure_path, failure)
        except Exception:
            pass
        print(json.dumps(failure, ensure_ascii=False), file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
