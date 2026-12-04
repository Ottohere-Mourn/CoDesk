"""Minimal runnable example showing schema export & local broker execution for OSWorld / ParaGUI."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from open_app_interfaces.benchmark_hooks import (
    export_openai_function_tools,
    generate_agent_runtime_notes,
    generate_codex_mcp_toml_block,
)
from open_app_interfaces.broker import BrokerClient, BrokerServer


def main() -> None:
    subset = ["workstation", "office", "freecad", "kicad"]
    print("=== Codex MCP TOML Snippet ===")
    print(generate_codex_mcp_toml_block(enabled_apps=subset))
    print("=== Agent Runtime Notes ===")
    print(generate_agent_runtime_notes(enabled_apps=subset))
    oa_tools = export_openai_function_tools(enabled_apps=subset)
    print(f"Exported {len(oa_tools)} OpenAI function tools across {subset}.")

    with tempfile.TemporaryDirectory() as td:
        sock = Path(td) / "demo.sock"
        srv = BrokerServer(sock)
        srv.start(background=True)
        try:
            cli = BrokerClient(sock)
            print("Broker ping:", json.dumps(cli.request({"type": "ping"})))
        finally:
            srv.stop()


if __name__ == "__main__":
    main()
