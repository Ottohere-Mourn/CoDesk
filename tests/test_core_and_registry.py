"""Local unit tests for OpenAppInterfaces core broker, MCP JSON-RPC server, and sandbox classifier."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SRC_ROOT = Path(__file__).resolve().parents[1] / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from open_app_interfaces.broker import BrokerClient, BrokerServer
from open_app_interfaces.benchmark_hooks import (
    export_anthropic_tools,
    export_openai_function_tools,
    generate_agent_runtime_notes,
    generate_codex_mcp_toml_block,
)
from open_app_interfaces.registry import list_adapters_metadata
from open_app_interfaces.sandbox_layout import (
    apply_studio_file_permissions,
    build_benchmark_docker_mounts,
    classify_extension_policy,
)


class TestCoreAndBroker(unittest.TestCase):
    def test_extension_classification(self) -> None:
        self.assertEqual(classify_extension_policy("part.FCStd"), "opaque_engine_managed")
        self.assertEqual(classify_extension_policy("board.kicad_pcb"), "opaque_engine_managed")
        self.assertEqual(classify_extension_policy("layout.sla"), "opaque_engine_managed")
        self.assertEqual(classify_extension_policy("hud.ui"), "opaque_engine_managed")
        self.assertEqual(classify_extension_policy("model.xlsx"), "open_container_with_live_lock")
        self.assertEqual(classify_extension_policy("deck.pptx"), "open_container_with_live_lock")
        self.assertEqual(classify_extension_policy("notes.md"), "shared_user_environment")

    def test_unix_socket_broker_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sock = Path(td) / "broker.sock"
            srv = BrokerServer(sock, context={"display": ":99"})
            srv.start(background=True)
            try:
                cli = BrokerClient(sock)
                ping = cli.request({"type": "ping"})
                self.assertTrue(ping["ok"])
                cat = cli.request({"type": "catalog"})
                self.assertTrue(cat["ok"])
                ids = {a["app_id"] for a in cat["adapters"]}
                self.assertIn("workstation", ids)
                self.assertIn("office", ids)
            finally:
                srv.stop()
            with self.assertRaises(FileNotFoundError):
                BrokerClient(sock).request({"type": "ping"})

    def test_mcp_stdio_protocol(self) -> None:
        reqs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        ]
        stdin_txt = "\n".join(json.dumps(r) for r in reqs) + "\n"
        env = dict(__import__("os").environ)
        env["PYTHONPATH"] = str(SRC_ROOT)
        cp = subprocess.run(
            [sys.executable, "-m", "open_app_interfaces.mcp_server"],
            input=stdin_txt,
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(cp.returncode, 0, cp.stderr)
        lines = [json.loads(ln) for ln in cp.stdout.splitlines() if ln.strip()]
        self.assertEqual(len(lines), 2)
        tool_names = {t["name"] for t in lines[1]["result"]["tools"]}
        self.assertGreaterEqual(len(tool_names), 60)
        self.assertIn("oai_office__calc_batch_write", tool_names)
        self.assertIn("oai_office__layout_preflight", tool_names)
        self.assertIn("oai_workstation__install_user_font", tool_names)
        self.assertIn("oai_freecad__check_boolean_interference", tool_names)
        self.assertIn("oai_kicad__audit_pad_clearance", tool_names)
        self.assertIn("oai_blender__raycast_camera_visibility", tool_names)
        self.assertIn("oai_qt_ui_l10n__inspect_ui_layout_and_clipping", tool_names)
        self.assertIn("oai_sci_forensics__tshark_flow_summary", tool_names)

    def test_all_14_adapters_have_commercial_counterparts(self) -> None:
        cats = list_adapters_metadata()
        self.assertEqual(len(cats), 14)
        total_ops = 0
        for c in cats:
            self.assertTrue(c["commercial_counterparts"], f"Missing commercial_counterparts on {c['app_id']}")
            self.assertTrue(c["operations"], f"Missing operations on {c['app_id']}")
            self.assertTrue(c["interface_scope"], f"Missing interface_scope on {c['app_id']}")
            self.assertTrue(c["gui_indispensable_scope"], f"Missing gui_indispensable_scope on {c['app_id']}")
            for op in c["operations"]:
                total_ops += 1
                self.assertTrue(op["summary"].strip(), f"Empty summary on {c['app_id']}.{op['name']}")
                schema = op["parameters_schema"]
                self.assertEqual(schema.get("type"), "object")
                self.assertIn("properties", schema)
        self.assertGreaterEqual(total_ops, 61)

    def test_committed_catalog_json_in_sync(self) -> None:
        cat_path = Path(__file__).resolve().parents[1] / "docs/adapter_catalog_v0.1.json"
        self.assertTrue(cat_path.is_file())
        saved = json.loads(cat_path.read_text(encoding="utf-8"))
        live = list_adapters_metadata()
        self.assertEqual(saved["adapter_count"], len(live))
        self.assertEqual(saved["adapters"], live)

    def test_mount_builder(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            mounts = build_benchmark_docker_mounts(td)
            self.assertIn("/home/user/Downloads", " ".join(mounts["desktop_mounts"]))
            self.assertIn("/home/cli_user/Downloads", " ".join(mounts["cli_mounts"]))
            self.assertIn("/opt/shared_backend", " ".join(mounts["desktop_mounts"]))
            self.assertNotIn("/opt/shared_backend", " ".join(mounts["cli_mounts"]))

    def test_benchmark_schema_exporters(self) -> None:
        oa = export_openai_function_tools(["office", "freecad"])
        an = export_anthropic_tools(["office", "freecad"])
        self.assertEqual(len(oa), 14)
        self.assertEqual(len(an), 14)
        toml_blk = generate_codex_mcp_toml_block(enabled_apps=["office", "workstation"])
        self.assertIn("[mcp_servers.open_app_interfaces]", toml_blk)
        notes = generate_agent_runtime_notes(enabled_apps=["office"])
        self.assertIn("LOCKED_BY_LIVE_GUI", notes)


if __name__ == "__main__":
    unittest.main()
