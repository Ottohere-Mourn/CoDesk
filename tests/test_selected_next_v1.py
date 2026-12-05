"""Comprehensive unit, 3-Tier dispatch, HTTP 401 security, anti-leak, Dual-Check Snapshot & 5-Gate tests
for `selected_next_v1` (`SN-01..SN-12`).

Runnable via `PYTHONPATH=. python3 -m unittest tests/test_selected_next_v1.py -v` or `pytest`.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import unittest

from experiments.selected_next_v1 import (
    _running_task_portal,
    build_sn_agent_prompt,
    build_sn_codex_config,
    self_validate_sn_case_local,
)
from experiments.submit_snapshot_judge import build_dual_check_attribution
from tasks.selected_next_v1.common import http_json_request, write_json
from tasks.selected_next_v1.registry import (
    ALL_SN_IDS,
    CANDIDATE_MODULES,
    GAMEATLAS_IDS,
    GAMEPLAY_IDS,
    PPT_IDS,
    SN_BLIND_IDS,
    SN_BY_ID,
    SN_DISPATCH_POLICIES,
    SN_DISPATCH_POLICY_BY_ID,
    SN_EXPLICIT_COLLAB_IDS,
    SN_PEER_AWARE_SUBAGENT_IDS,
    SN_TIER1_COLLAB_IDS,
    SN_TIER2_UNRELATED_OS_IDS,
    SN_TIER3_PARTIAL_SHARED_SW_IDS,
    WEB_IDS,
    augment_sn_ticket_for_shared_dispatch,
    make_workspace_map,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
BLIND_AUDITOR = Path("/home/v-yukezhao/.codex/skills/paragui-case-design/scripts/audit_case_module.py")
COLLAB_AUDITOR = Path("/home/v-yukezhao/.codex/skills/paragui-collab-case-design/scripts/audit_collab_case.py")


class SelectedNextV1TestSuite(unittest.TestCase):
    def test_01_catalog_tracks_and_three_tier_dispatch_policy(self) -> None:
        self.assertEqual(len(ALL_SN_IDS), 12)
        self.assertEqual(len(SN_DISPATCH_POLICIES), 12)
        self.assertEqual(PPT_IDS, ("SN-01", "SN-02", "SN-03"))
        self.assertEqual(WEB_IDS, ("SN-04", "SN-05", "SN-06"))
        self.assertEqual(GAMEATLAS_IDS, ("SN-07", "SN-08", "SN-09"))
        self.assertEqual(GAMEPLAY_IDS, ("SN-10", "SN-11", "SN-12"))

        self.assertEqual(len(SN_TIER1_COLLAB_IDS), 7)
        self.assertEqual(len(SN_TIER2_UNRELATED_OS_IDS), 1)
        self.assertEqual(len(SN_TIER3_PARTIAL_SHARED_SW_IDS), 4)
        self.assertEqual(len(SN_BLIND_IDS), 5)
        self.assertEqual(len(SN_PEER_AWARE_SUBAGENT_IDS), 2)
        self.assertEqual(len(SN_EXPLICIT_COLLAB_IDS), 5)

        ports = set()
        for tid in ALL_SN_IDS:
            meta = SN_BY_ID[tid]
            self.assertIsNone(meta["max_cua_calls"])
            self.assertGreaterEqual(int(meta["iso_role_timeout_s"]), 7200)
            self.assertGreaterEqual(int(meta["conc_role_timeout_s"]), 7200)
            ports.add(int(meta["portal_port"]))
        self.assertEqual(len(ports), 12)

    def test_02_blind_vs_peer_aware_prompt_hygiene_and_wrapper(self) -> None:
        for tid in SN_BLIND_IDS:
            mod = CANDIDATE_MODULES[tid]
            ra, rb = mod.META["roles"]
            tmap = mod.build_tickets_by_role()
            ta, tb = tmap[ra], tmap[rb]
            shared_docs = set(re.findall(r"[A-Za-z0-9_.-]+\.(?:pptx|xlsx|odt|psd)", ta)) & set(
                re.findall(r"[A-Za-z0-9_.-]+\.(?:pptx|xlsx|odt|psd)", tb)
            )
            self.assertEqual(shared_docs, set(), f"{tid} unexpectedly shares office/art output: {shared_docs}")
            self.assertNotIn(rb, ta)
            self.assertNotIn(ra, tb)
            self.assertEqual(augment_sn_ticket_for_shared_dispatch(tid, ra, (ra, rb), ta, "shared"), ta)

        for tid in SN_PEER_AWARE_SUBAGENT_IDS:
            mod = CANDIDATE_MODULES[tid]
            ra, rb = mod.META["roles"]
            ta = mod.build_tickets_by_role()[ra]
            self.assertEqual(augment_sn_ticket_for_shared_dispatch(tid, ra, (ra, rb), ta, "isolated"), ta)
            aug = augment_sn_ticket_for_shared_dispatch(tid, ra, (ra, rb), ta, "shared")
            self.assertIn("## Parallel Sub-Agent Context", aug)
            self.assertIn(rb, aug)

        for tid in SN_EXPLICIT_COLLAB_IDS:
            pol = SN_DISPATCH_POLICY_BY_ID[tid]
            self.assertTrue(pol.peer_aware_in_shared)
            tmap = CANDIDATE_MODULES[tid].build_tickets_by_role()
            ra, rb = CANDIDATE_MODULES[tid].META["roles"]
            self.assertIn(rb, tmap[ra])
            self.assertIn(ra, tmap[rb])

        cfg = build_sn_codex_config("gpt-6.1-sol", "high", "qwen_cua")
        self.assertIn('sandbox_mode = "workspace-write"', cfg)
        self.assertIn('model_reasoning_effort = "high"', cfg)
        wp = build_sn_agent_prompt("# Ticket", "role_a", "qwen_cua")
        self.assertNotIn("time budget:", wp.lower())
        self.assertNotIn("safety ceiling", wp.lower())

    def test_03_static_skill_auditors_zero_fail_zero_warn(self) -> None:
        if BLIND_AUDITOR.is_file():
            for target in (REPO_ROOT / "tasks/selected_next_v1", REPO_ROOT / "experiments/selected_next_v1.py"):
                cp = subprocess.run([sys.executable, str(BLIND_AUDITOR), "--json", str(target)], check=True, capture_output=True, text=True)
                for row in json.loads(cp.stdout):
                    self.assertEqual(row["status"], "PASS", row)
                    self.assertEqual(row["fails"], [], row)
                    self.assertEqual(row["warns"], [], row)
        if COLLAB_AUDITOR.is_file():
            for tid in SN_EXPLICIT_COLLAB_IDS:
                mfile = Path(CANDIDATE_MODULES[tid].__file__)
                cp = subprocess.run([sys.executable, str(COLLAB_AUDITOR), "--json", str(mfile)], check=True, capture_output=True, text=True)
                for row in json.loads(cp.stdout):
                    self.assertEqual(row["status"], "PASS", row)
            cp_r = subprocess.run([sys.executable, str(COLLAB_AUDITOR), "--json", str(REPO_ROOT / "experiments/selected_next_v1.py")], check=True, capture_output=True, text=True)
            for row in json.loads(cp_r.stdout):
                self.assertEqual(row["status"], "PASS", row)

    def test_04_http_401_cli_session_boundary_and_sn10_anti_leak(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tp = Path(td)
            for tid, probe_path in (("SN-01", "/api/registry_view"), ("SN-04", "/api/ref_constants"), ("SN-10", "/api/alpha/state"), ("SN-11", "/api/north/state"), ("SN-12", "/api/state")):
                mod = CANDIDATE_MODULES[tid]
                sub = tp / tid
                wmap = make_workspace_map(sub / "ws", mod.META["roles"])
                mod.build_pristine(wmap, sub / "studio", sub / "backend")
                with _running_task_portal(mod, sub / "backend") as port:
                    code, _ = http_json_request(f"http://127.0.0.1:{port}{probe_path}")
                    self.assertEqual(code, 401, f"{tid} allowed unauthenticated CLI request on {probe_path}")

            # Verify SN-10 frequency leak detector fails joint_pass if raw frequency is dumped into shared_project
            sn10 = CANDIDATE_MODULES["SN-10"]
            s10 = tp / "sn10_leak"
            w10 = make_workspace_map(s10 / "ws", sn10.META["roles"])
            sn10.build_pristine(w10, s10 / "studio", s10 / "backend")
            with _running_task_portal(sn10, s10 / "backend") as port:
                sn10.careful_conc(w10, s10 / "studio", s10 / "backend", port=port)
            (w10["__shared_project__"] / "cheat_freq.txt").write_text("Leaked spectrogram 412 Hz\n", encoding="utf-8")
            gr_leak = sn10.grade(w10, s10 / "studio", s10 / "backend")
            self.assertFalse(gr_leak["joint_pass"])

    def test_05_dual_check_snapshot_clobber_attribution_on_sn02(self) -> None:
        sn02 = CANDIDATE_MODULES["SN-02"]
        ra, rb = sn02.META["roles"]
        with tempfile.TemporaryDirectory() as td:
            tp = Path(td)
            wmap = make_workspace_map(tp / "ws", (ra, rb))
            sn02.build_pristine(wmap, tp / "studio", tp / "backend")
            snap0 = sn02._read_slide_specs_lossless(tp / "studio/sn02_roadshow/PhotonCore_SeriesC_Master_Deck.pptx")
            # Role A finishes first cleanly (Check #1)
            sn02.solve_role(ra, wmap, tp / "studio", tp / "backend", careful=True)
            g_check1 = sn02.grade(wmap, tp / "studio", tp / "backend", wall_seconds=12.0)
            self.assertTrue(g_check1["pass_a"])
            # Role B saves from stale t=0 Impress buffer, clobbering Slides 1..4 (Check #2)
            sn02.solve_role(rb, wmap, tp / "studio", tp / "backend", careful=False, stale_deck_snapshot=snap0)
            g_final = sn02.grade(wmap, tp / "studio", tp / "backend", wall_seconds=25.0)
            attr = build_dual_check_attribution(
                cond_dir=tp / "attr",
                roles=(ra, rb),
                first_role=ra,
                first_wall_s=12.0,
                final_wall_s=25.0,
                first_submit_grade=g_check1,
                final_grade=g_final,
            )
            self.assertTrue(attr["clobbered_by_later_agent"])
            self.assertTrue(attr["individual_submit_time_both_pass"])
            self.assertFalse(attr["final_joint_pass"])

    def test_06_all_12_cases_pass_deterministic_5_gates(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_p = Path(td)
            for tid in ALL_SN_IDS:
                res = self_validate_sn_case_local(tid, out_p)
                self.assertTrue(res["all_5_gates_valid"], f"{tid} failed 5-gate validation: {res}")


if __name__ == "__main__":
    unittest.main()
