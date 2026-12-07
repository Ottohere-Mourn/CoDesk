"""JSON-RPC 2.0 stdio MCP server (`oai-mcp`) exposing curated per-app tools to any LLM agent."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from open_app_interfaces.broker import BrokerClient


def _build_mcp_tools(catalog: list[dict[str, Any]], enabled_apps: set[str] | None) -> list[dict[str, Any]]:
    tools: list[dict[str, Any]] = []
    for ad in catalog:
        app_id = ad["app_id"]
        if enabled_apps and app_id not in enabled_apps:
            continue
        for op in ad.get("operations", []):
            tool_name = f"oai_{app_id}__{op['name']}"
            tools.append({
                "name": tool_name,
                "description": f"[{ad['open_source_app']}] {op['summary']}",
                "inputSchema": op.get("parameters_schema") or {"type": "object", "properties": {}},
            })
    return tools


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run OpenAppInterfaces stdio MCP server.")
    ap.add_argument("--socket", default=None, help="Broker UNIX socket path (defaults to $OAI_BROKER_SOCK).")
    ap.add_argument("--apps", default="", help="Comma-separated subset of app_ids to expose (empty = all).")
    args = ap.parse_args(argv)

    enabled = {s.strip() for s in args.apps.split(",") if s.strip()} or None
    client = BrokerClient(socket_path=args.socket)

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        req_id = msg.get("id")
        method = msg.get("method", "")
        params = msg.get("params") or {}

        if method == "initialize":
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "open-app-interfaces", "version": "0.1.0"},
                },
            }
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
        elif method.startswith("notifications/"):
            continue
        elif method == "tools/list":
            cat_resp = client.request({"type": "catalog"})
            tools = _build_mcp_tools(cat_resp.get("adapters", []), enabled)
            resp = {"jsonrpc": "2.0", "id": req_id, "result": {"tools": tools}}
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
        elif method == "tools/call":
            tname = str(params.get("name", ""))
            arguments = params.get("arguments") or {}
            if not tname.startswith("oai_") or "__" not in tname:
                err_txt = json.dumps({"ok": False, "error": f"Invalid tool name: {tname}"})
                resp = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"content": [{"type": "text", "text": err_txt}], "isError": True},
                }
            else:
                app_id, op_name = tname[4:].split("__", 1)
                res = client.request({
                    "type": "call",
                    "app_id": app_id,
                    "operation": op_name,
                    "params": arguments,
                })
                resp = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False)}],
                        "isError": not bool(res.get("ok")),
                    },
                }
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
        elif req_id is not None:
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"},
            }
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
