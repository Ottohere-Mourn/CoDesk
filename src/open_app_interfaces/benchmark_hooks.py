"""Plug-and-play integration helpers for ParaGUI/CoDesk, OSWorld, Freehand, OpenAI, and Anthropic."""

from __future__ import annotations

import json
from typing import Any

from open_app_interfaces.registry import list_adapters_metadata


def _filter_catalog(enabled_apps: list[str] | tuple[str, ...] | set[str] | None) -> list[dict[str, Any]]:
    cats = list_adapters_metadata()
    if not enabled_apps:
        return cats
    allow = set(enabled_apps)
    return [c for c in cats if c["app_id"] in allow]


def export_openai_function_tools(enabled_apps: list[str] | tuple[str, ...] | set[str] | None = None) -> list[dict[str, Any]]:
    """Export curated app operations as OpenAI Responses / ChatCompletions function tool schemas."""
    tools: list[dict[str, Any]] = []
    for ad in _filter_catalog(enabled_apps):
        app_id = ad["app_id"]
        for op in ad["operations"]:
            tools.append({
                "type": "function",
                "name": f"oai_{app_id}__{op['name']}",
                "description": f"[{ad['open_source_app']}] {op['summary']}",
                "parameters": op.get("parameters_schema") or {"type": "object", "properties": {}},
            })
    return tools


def export_anthropic_tools(enabled_apps: list[str] | tuple[str, ...] | set[str] | None = None) -> list[dict[str, Any]]:
    """Export curated app operations as Anthropic Messages API `input_schema` tools."""
    tools: list[dict[str, Any]] = []
    for ad in _filter_catalog(enabled_apps):
        app_id = ad["app_id"]
        for op in ad["operations"]:
            tools.append({
                "name": f"oai_{app_id}__{op['name']}",
                "description": f"[{ad['open_source_app']}] {op['summary']}",
                "input_schema": op.get("parameters_schema") or {"type": "object", "properties": {}},
            })
    return tools


def generate_codex_mcp_toml_block(
    *,
    server_name: str = "open_app_interfaces",
    python_bin: str = "python3",
    socket_path: str = "/run/oai/broker.sock",
    enabled_apps: list[str] | tuple[str, ...] | None = None,
    tool_timeout_sec: int = 180,
) -> str:
    """Generate a drop-in Codex `config.toml` MCP server block."""
    args = ["-m", "open_app_interfaces.mcp_server", "--socket", socket_path]
    if enabled_apps:
        args.extend(["--apps", ",".join(enabled_apps)])
    return (
        f"[mcp_servers.{server_name}]\n"
        f"command = {json.dumps(python_bin)}\n"
        f"args = {json.dumps(args)}\n"
        f"tool_timeout_sec = {int(tool_timeout_sec)}\n"
        f'default_tools_approval_mode = "approve"\n'
    )


def generate_agent_runtime_notes(
    *,
    enabled_apps: list[str] | tuple[str, ...] | None = None,
    workspace: str = "/workspace",
    studio_root: str = "/srv/studio_project",
    downloads_dir: str = "~/Downloads",
) -> str:
    """Generate neutral, factual workstation runtime instructions for benchmark prompts."""
    cats = _filter_catalog(enabled_apps)
    app_list = ", ".join(f"`{c['app_id']}` ({c['open_source_app'].split('(')[0].strip()})" for c in cats)
    return (
        f"Workstation interface notes (workspace `{workspace}`, studio directory `{studio_root}`, shared downloads `{downloads_dir}`):\n"
        f"- Interactive Desktop GUI MCP tools operate the live X11 screen (`:99`) for visual inspection, viewport framing, layout tuning, and authenticated browser/client sessions.\n"
        f"- Programmatic App Interfaces (`oai` CLI / `oai_*` MCP tools) are available for: {app_list}.\n"
        f"- Documents currently open in a live desktop GUI window hold an active session lock (`LOCKED_BY_LIVE_GUI`) against blind offline file overwrites; edit/reload in the live GUI window or close the window before running batch file mutations.\n"
    )
