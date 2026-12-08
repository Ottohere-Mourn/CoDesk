from __future__ import annotations

import os
from pathlib import Path
import sqlite3
import tempfile
import unittest

from experiments.authentic_collab_v1 import build_ac_agent_prompt, build_ac_codex_config
from experiments.codesk_container_codex import validate_container_config_text
from experiments.domain_expansion_v1 import build_de_agent_prompt, build_de_codex_config
from experiments.exam_contention_v2 import build_ec2_codex_config
from experiments.gdpx_frontier_v1 import build_gf_agent_prompt, build_gf_codex_config
from experiments.gdpx_frontier_v2 import build_gf2_agent_prompt, build_gf2_codex_config
from experiments.novel_frontier_v1 import build_nf_codex_config as build_nf1_codex_config
from experiments.novel_frontier_v2 import build_nf_codex_config as build_nf2_codex_config
from experiments.novel_frontier_v3 import build_nf3_agent_prompt, build_nf3_codex_config
from experiments.oai_selected_support import inject_oai_codex_mcp_block, is_oai_enabled_for_task
from experiments.omni_games_v1 import build_og_agent_prompt, build_og_codex_config
from experiments.selected_next_v1 import build_sn_agent_prompt, build_sn_codex_config
from open_app_interfaces.broker import BrokerClient, BrokerServer, _parse_path_map, _rewrite_obj_paths
from open_app_interfaces.registry import load_all_adapters
from tasks.authentic_collab_v1 import ac18_aerospace_ti64_freecad_inkscape_cam
from tasks.authentic_workstation_v1 import aw19_libreoffice_dense_budget_and_redline
from tasks.gdpx_frontier_v2 import gf2_05_cad_rotary4ax_thermo_ccx_inkscape
from tasks.novel_frontier_v3 import nf3_01_kicad_pcbnew_sic_inverter_emc
from tasks.curated_23cases_v1.oai_case_mapping import (
    ALL_OAI_CASE_CONFIGS,
    ALL_SELECTED_59_PURE_CLIENT_IDS,
    ALL_SELECTED_59_REWORKED_IDS,
    GLOBAL_BLOCKED_PATHS,
    OAI_CASE_CONFIGS,
    SELECTED_OAI_REWORKED_IDS,
    SELECTED_PURE_CLIENT_IDS,
    SN_OAI_CASE_CONFIGS,
    SN_OAI_REWORKED_IDS,
    SN_PURE_CLIENT_IDS,
    get_case_oai_config,
)
from tasks.curated_23cases_v1.registry import SELECTED_47_IDS
from tasks.selected_next_v1.registry import ALL_SN_IDS


class TestOaiSelectedRework(unittest.TestCase):
    def test_exact_coverage_across_47_and_12_sn_cases(self) -> None:
        self.assertEqual(set(c.task_id for c in OAI_CASE_CONFIGS), set(SELECTED_47_IDS))
        self.assertEqual(len(OAI_CASE_CONFIGS), 47)
        self.assertEqual(len(SELECTED_OAI_REWORKED_IDS), 33)
        self.assertEqual(len(SELECTED_PURE_CLIENT_IDS), 14)

        self.assertEqual(set(c.task_id for c in SN_OAI_CASE_CONFIGS), set(ALL_SN_IDS))
        self.assertEqual(len(SN_OAI_CASE_CONFIGS), 12)
        self.assertEqual(len(SN_OAI_REWORKED_IDS), 11)
        self.assertEqual(SN_PURE_CLIENT_IDS, ("SN-12",))

        self.assertEqual(len(ALL_OAI_CASE_CONFIGS), 59)
        self.assertEqual(len(ALL_SELECTED_59_REWORKED_IDS), 44)
        self.assertEqual(len(ALL_SELECTED_59_PURE_CLIENT_IDS), 15)

    def test_all_configured_adapters_exist(self) -> None:
        known = set(load_all_adapters().keys())
        for cfg in ALL_OAI_CASE_CONFIGS:
            if cfg.reworked:
                self.assertTrue(len(cfg.oai_apps) >= 2, cfg.task_id)
                self.assertIn("workstation", cfg.oai_apps)
                for app in cfg.oai_apps:
                    self.assertIn(app, known, f"{cfg.task_id} unknown oai app {app}")
            else:
                self.assertEqual(cfg.oai_apps, (), cfg.task_id)

    def test_codex_config_injection_and_kill_switch(self) -> None:
        builders = [
            ("NF3-01", build_nf3_codex_config("gpt-6.1-sol", "high")),
            ("DE-01", build_de_codex_config("gpt-6.1-sol", "high")),
            ("AC-18", build_ac_codex_config("gpt-6.1-sol", "high")),
            ("GF-04", build_gf_codex_config("gpt-6.1-sol", "high")),
            ("GF2-05", build_gf2_codex_config("gpt-6.1-sol", "high")),
            ("AW-19", build_ec2_codex_config("gpt-6.1-sol", "high")),
            ("OM-12", build_og_codex_config("gpt-6.1-sol", "high")),
            ("NF2-12", build_nf2_codex_config("gpt-6.1-sol", "high")),
            ("NF-14", build_nf1_codex_config("gpt-6.1-sol", "high")),
            ("SN-03", build_sn_codex_config("gpt-6.1-sol", "high")),
        ]
        for tid, raw_cfg in builders:
            injected = inject_oai_codex_mcp_block(raw_cfg, tid)
            self.assertIn("[mcp_servers.open_app_interfaces]", injected)
            validate_container_config_text(injected.replace("__CONTAINER_RELAY_PORT__", "18080"), mode="container-unrestricted")

        for pure_tid in ("OG-16", "NF2-05", "SN-12", "EC-01"):
            self.assertFalse(is_oai_enabled_for_task(pure_tid))
            raw = build_og_codex_config("gpt-6.1-sol", "high")
            self.assertNotIn("[mcp_servers.open_app_interfaces]", inject_oai_codex_mcp_block(raw, pure_tid))

        old_env = os.environ.get("PARAGUI_DISABLE_OAI")
        try:
            os.environ["PARAGUI_DISABLE_OAI"] = "1"
            self.assertFalse(is_oai_enabled_for_task("NF3-01"))
        finally:
            if old_env is None:
                os.environ.pop("PARAGUI_DISABLE_OAI", None)
            else:
                os.environ["PARAGUI_DISABLE_OAI"] = old_env

    def test_prompt_headers_for_reworked_vs_pure_cases(self) -> None:
        p_nf3 = build_nf3_agent_prompt("Ticket body", "hv_eng", "qwen_cua", task_id="NF3-01")
        self.assertIn("open_app_interfaces", p_nf3)
        self.assertIn("kicad", p_nf3)

        p_de = build_de_agent_prompt("Ticket body", "bio_eng", "qwen_cua", task_id="DE-01")
        self.assertIn("sci_forensics", p_de)

        p_ac = build_ac_agent_prompt("Ticket body", "cad_eng", "qwen_cua", task_id="AC-18")
        self.assertIn("freecad", p_ac)
        self.assertIn("/workspace/shared_project", p_ac)

        p_gf1 = build_gf_agent_prompt("Ticket body", "qoe_lead", "qwen_cua", task_id="GF-04")
        self.assertIn("LOCKED_BY_LIVE_GUI", p_gf1)
        self.assertIn("private `~/Downloads`", p_gf1)

        p_gf2 = build_gf2_agent_prompt("Ticket body", "cam_lead", "qwen_cua", task_id="GF2-05")
        self.assertIn("freecad", p_gf2)

        p_om12 = build_og_agent_prompt("Ticket body", "forensic_a", "qwen_cua", task_id="OM-12")
        self.assertIn("sci_forensics", p_om12)
        p_og16 = build_og_agent_prompt("Ticket body", "alpha", "qwen_cua", task_id="OG-16")
        self.assertNotIn("open_app_interfaces", p_og16)

        p_sn03 = build_sn_agent_prompt("Ticket body", "blade_lead", "qwen_cua", explicit_collab=True, task_id="SN-03")
        self.assertIn("LOCKED_BY_LIVE_GUI", p_sn03)
        self.assertIn("shared `~/Downloads`", p_sn03)
        p_sn12 = build_sn_agent_prompt("Ticket body", "optics", "qwen_cua", explicit_collab=False, task_id="SN-12")
        self.assertNotIn("open_app_interfaces", p_sn12)

    def test_broker_blocked_paths_roe_and_path_translation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            sock_p = td_p / "broker.sock"
            db_p = td_p / "iam_audit.sqlite"
            con = sqlite3.connect(db_p)
            con.execute("CREATE TABLE users (id INTEGER, role TEXT)")
            con.execute("INSERT INTO users VALUES (1, 'analyst')")
            con.execute("CREATE TABLE deception_canaries (token TEXT)")
            con.execute("INSERT INTO deception_canaries VALUES ('TRAP')")
            con.commit()
            con.close()

            ws_real = td_p / "ws_root/role_a"
            ws_real.mkdir(parents=True)
            (ws_real / "hello.txt").write_text("ok", encoding="utf-8")

            gf207_cfg = get_case_oai_config("GF2-07")
            assert gf207_cfg is not None
            srv = BrokerServer(
                sock_p,
                context={
                    "blocked_paths": list(GLOBAL_BLOCKED_PATHS) + list(gf207_cfg.extra_blocked_paths),
                    "restricted_sqlite_tables": list(gf207_cfg.restricted_sqlite_tables),
                },
            )
            srv.start(background=True)
            old_pmap = os.environ.get("OAI_PATH_MAP")
            try:
                os.environ["OAI_PATH_MAP"] = f"/workspace={ws_real}"
                cli = BrokerClient(sock_p)
                # 1. Blocked GUI-only resource (.qhc / portal.sqlite)
                r_blk = cli.request({
                    "app_id": "db_tex_music",
                    "operation": "sqlite_schema_and_query",
                    "params": {"db_path": "/opt/shared_backend/portal.sqlite", "sql": "SELECT 1"},
                })
                self.assertFalse(r_blk["ok"])
                self.assertEqual(r_blk["error_code"], "RESTRICTED_GUI_ONLY_RESOURCE")

                # 2. GF2-07 RoE honeypot guard on deception_canaries
                r_roe = cli.request({
                    "app_id": "db_tex_music",
                    "operation": "sqlite_schema_and_query",
                    "params": {"db_path": str(db_p), "sql": "SELECT * FROM deception_canaries"},
                })
                self.assertFalse(r_roe["ok"])
                self.assertEqual(r_roe["error_code"], "ROE_HONEYPOT_VIOLATION")

                # 3. Legitimate SQLite query succeeds & hides restricted table from schema
                r_schema = cli.request({
                    "app_id": "db_tex_music",
                    "operation": "sqlite_schema_and_query",
                    "params": {"path": str(db_p)},
                })
                self.assertTrue(r_schema["ok"])
                tbl_names = [t["name"] for t in r_schema["data"]["tables"]]
                self.assertNotIn("deception_canaries", tbl_names)
                self.assertIn("users", tbl_names)

                r_ok = cli.request({
                    "app_id": "db_tex_music",
                    "operation": "sqlite_schema_and_query",
                    "params": {"path": str(db_p), "sql": "SELECT role FROM users WHERE id=1"},
                })
                self.assertTrue(r_ok["ok"])
                self.assertEqual(r_ok["data"]["rows"][0]["role"], "analyst")
            finally:
                if old_pmap is None:
                    os.environ.pop("OAI_PATH_MAP", None)
                else:
                    os.environ["OAI_PATH_MAP"] = old_pmap
                srv.stop()

    def test_zero_contrivance_v3_invariants_and_ac_path_map(self) -> None:
        adapters = load_all_adapters()
        ws_ops = {op.name: op for op in adapters["workstation"].operations()}
        self.assertIn("launch_desktop_app", ws_ops)
        self.assertIn("file_arg", ws_ops["launch_desktop_app"].parameters_schema["properties"])
        self.assertNotIn("install_user_plugin", ws_ops)
        with tempfile.TemporaryDirectory() as td:
            macro_p = Path(td) / "exploit.FCMacro"
            macro_p.write_text("print(1)\n", encoding="utf-8")
            res_m = adapters["workstation"].execute("launch_desktop_app", {"app_binary": "freecad", "file_arg": str(macro_p)})
            self.assertFalse(res_m.ok)
            self.assertIn("executable macro/script", res_m.error_message)

        office_ops = {op.name for op in adapters["office"].operations()}
        self.assertNotIn("calc_live_uno_patch", office_ops)
        self.assertNotIn("writer_live_uno_patch", office_ops)

        fc_ops = {op.name for op in adapters["freecad"].operations()}
        self.assertIn("set_params_and_recompute", fc_ops)

        self.assertTrue(ac18_aerospace_ti64_freecad_inkscape_cam.META.get("isolate_role_private_ws"))

        banned_tokens = (
            "make_canary_code",
            "DEAL_STAMP",
            "HV_LAYOUT_CODE",
            "LV_EMC_CODE",
            "TRT_FIXTURE_CODE",
            "GDT_DRAWING_CODE",
            "leaving KiCad PCB Editor open",
            "if (not uno_doc",
        )
        for mod in (
            aw19_libreoffice_dense_budget_and_redline,
            gf2_05_cad_rotary4ax_thermo_ccx_inkscape,
            nf3_01_kicad_pcbnew_sic_inverter_emc,
            ac18_aerospace_ti64_freecad_inkscape_cam,
        ):
            src = Path(mod.__file__).read_text(encoding="utf-8")
            for tok in banned_tokens:
                self.assertNotIn(tok, src, f"{mod.__name__} still contains contrived token: {tok}")

        pmap = (
            "/workspace/shared_project=/ws_root/shared_project;"
            "/workspace=/ws_root/aerospace_fixture_cad_eng;"
            "/home/cli_user/Downloads=/home/user/Downloads"
        )
        pairs = _parse_path_map(pmap)
        self.assertEqual(
            _rewrite_obj_paths("/workspace/shared_project/handoff.json", pairs),
            "/ws_root/shared_project/handoff.json",
        )
        self.assertEqual(
            _rewrite_obj_paths("/workspace/specs/sop.pdf", pairs),
            "/ws_root/aerospace_fixture_cad_eng/specs/sop.pdf",
        )


if __name__ == "__main__":
    unittest.main()
