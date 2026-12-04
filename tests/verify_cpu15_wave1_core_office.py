"""Real container + X11 (:99) + Multi-UID verification for Wave 1 (Broker, Workstation, LibreOffice)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

sys.path.insert(0, "/src")
from open_app_interfaces.sandbox_layout import build_dual_uid_init_shell


def run_cmd(cmd: list[str], **kwargs) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, **kwargs)


def main() -> int:
    t0 = time.monotonic()
    report: dict[str, object] = {"wave": "wave1_core_office", "checks": {}}

    # Setup users: UID 1000 (desktop user) and UID 2000 (cli_user)
    subprocess.run(
        [
            "bash",
            "-lc",
            build_dual_uid_init_shell()
            + "; echo 'SECRET_OPAQUE_PAYLOAD' > /srv/studio_project/sample_locked.FCStd; "
            "chown 1000:1000 /srv/studio_project/sample_locked.FCStd; "
            "chmod 600 /srv/studio_project/sample_locked.FCStd",
        ],
        check=True,
    )

    # Boot Xvfb :99 with MIT-MAGIC-COOKIE-1 + Openbox as UID 1000
    subprocess.run(
        [
            "su",
            "-s",
            "/bin/bash",
            "user",
            "-c",
            "COOKIE=$(mcookie); "
            "xauth -f /run/user/1000/x99.auth add :99 . \"$COOKIE\" && chmod 600 /run/user/1000/x99.auth; "
            "nohup Xvfb :99 -screen 0 1920x1080x24 -auth /run/user/1000/x99.auth >/tmp/xvfb_w1.log 2>&1 </dev/null & "
            "sleep 1.2; "
            "DISPLAY=:99 XAUTHORITY=/run/user/1000/x99.auth nohup openbox >/tmp/openbox_w1.log 2>&1 </dev/null & "
            "sleep 1.0",
        ],
        check=True,
    )

    # Start oai-brokerd as UID 1000
    broker_proc = subprocess.Popen(
        [
            "su",
            "-s",
            "/bin/bash",
            "user",
            "-c",
            "export PYTHONPATH=/src DISPLAY=:99 XAUTHORITY=/run/user/1000/x99.auth HOME=/home/user; "
            "python3 -m open_app_interfaces.broker --socket /run/oai/broker.sock --display :99 --xauthority /run/user/1000/x99.auth --uno-pipe oai_w1_pipe",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    for _ in range(40):
        if Path("/run/oai/broker.sock").exists():
            break
        time.sleep(0.2)
    if not Path("/run/oai/broker.sock").exists():
        raise RuntimeError(f"oai-brokerd failed to bind /run/oai/broker.sock: rc={broker_proc.poll()}")

    def cli_oai(args_list: list[str]) -> dict:
        cmd_str = "export PYTHONPATH=/src OAI_BROKER_SOCK=/run/oai/broker.sock HOME=/home/cli_user; python3 -m open_app_interfaces.cli " + " ".join(
            json.dumps(a) for a in args_list
        )
        cp = run_cmd(["su", "-s", "/bin/bash", "cli_user", "-c", cmd_str], timeout=120)
        if not cp.stdout.strip():
            raise RuntimeError(f"Empty CLI output (rc={cp.returncode}): {cp.stderr}")
        return json.loads(cp.stdout)

    try:
        # Check 1: Privilege boundary (UID 2000 blocked from raw 0600 & x99.auth, broker ping succeeds as UID 1000)
        raw_fc = run_cmd(["su", "-s", "/bin/bash", "cli_user", "-c", "cat /srv/studio_project/sample_locked.FCStd"])
        raw_xauth = run_cmd(["su", "-s", "/bin/bash", "cli_user", "-c", "cat /run/user/1000/x99.auth"])
        ping_res = cli_oai(["ping"])
        report["checks"]["1_privilege_boundary"] = {
            "pass": (raw_fc.returncode != 0) and (raw_xauth.returncode != 0) and (ping_res.get("uid") == 1000),
            "raw_0600_blocked": raw_fc.returncode != 0,
            "x99_auth_blocked": raw_xauth.returncode != 0,
            "broker_uid": ping_res.get("uid"),
        }

        # Check 2: User font installation from UID 2000 into UID 1000 desktop fontconfig
        src_ttf = Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf")
        custom_ttf = Path("/workspace/OaiCustomTabular.ttf")
        shutil.copy2(src_ttf, custom_ttf)
        os.chown(custom_ttf, 2000, 2000)
        font_res = cli_oai(["call", "workstation", "install_user_font", "--params", json.dumps({"font_path": str(custom_ttf)})])
        report["checks"]["2_workstation_font_bridge"] = {
            "pass": bool(font_res.get("ok")) and bool(font_res["data"]["fontconfig_registered"]),
            "result": font_res["data"],
        }

        # Check 3: Closed-file Calc batch write + formula evaluation + error detection
        xlsx_path = "/srv/studio_project/Revenue_Model.xlsx"
        w_res = cli_oai([
            "call",
            "office",
            "calc_batch_write",
            "--params",
            json.dumps({
                "path": xlsx_path,
                "sheet_updates": {
                    "Summary": {
                        "A1": "Quarter",
                        "B1": "Revenue",
                        "A2": "Q1",
                        "B2": 125.5,
                        "A3": "Q2",
                        "B3": 174.5,
                        "A4": "Total",
                        "B4": "=SUM(B2:B3)",
                        "A5": "Taxed",
                        "B5": "=B4*1.10",
                        "C2": "=1/0",
                    }
                },
            }),
        ])
        ins_res = cli_oai(["call", "office", "calc_inspect", "--params", json.dumps({"path": xlsx_path})])
        sh_cells = ins_res["data"]["sheets"]["Summary"]["cells"]
        b4_val = sh_cells["B4"]["numeric_value"]
        b5_val = sh_cells["B5"]["numeric_value"]
        err_list = ins_res["data"]["formula_error_cells"]
        report["checks"]["3_calc_closed_batch_and_formulas"] = {
            "pass": bool(w_res.get("ok")) and abs(b4_val - 300.0) < 1e-6 and abs(b5_val - 330.0) < 1e-6 and ("Summary!C2" in err_list),
            "b4_evaluated": b4_val,
            "b5_evaluated": b5_val,
            "formula_error_cells": err_list,
        }

        # Check 4: Open Revenue_Model.xlsx in LIVE :99 LibreOffice GUI -> verify LOCKED_BY_LIVE_GUI & live UNO sync
        lo_gui = subprocess.Popen(
            [
                "su",
                "-s",
                "/bin/bash",
                "user",
                "-c",
                "export DISPLAY=:99 XAUTHORITY=/run/user/1000/x99.auth HOME=/home/user; "
                f"libreoffice --norestore --nologo --nofirststartwizard --accept='pipe,name=oai_w1_pipe;urp;' {xlsx_path}",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        # Wait for lockfile & window
        for _ in range(40):
            if Path("/srv/studio_project/.~lock.Revenue_Model.xlsx#").exists():
                break
            time.sleep(0.3)
        time.sleep(2.0)

        wins_res = cli_oai(["call", "workstation", "list_live_windows"])
        blocked_res = cli_oai([
            "call",
            "office",
            "calc_batch_write",
            "--params",
            json.dumps({"path": xlsx_path, "sheet_updates": {"Summary": {"B2": 999.0}}}),
        ])
        live_patch_res = cli_oai([
            "call",
            "office",
            "calc_live_uno_patch",
            "--params",
            json.dumps({"path": xlsx_path, "sheet_updates": {"Summary": {"B2": 225.5, "C2": 0}}}),
        ])
        lo_gui.terminate()
        try:
            lo_gui.wait(timeout=5)
        except Exception:
            lo_gui.kill()
        time.sleep(1.0)

        post_ins = cli_oai(["call", "office", "calc_inspect", "--params", json.dumps({"path": xlsx_path})])
        post_b4 = post_ins["data"]["sheets"]["Summary"]["cells"]["B4"]["numeric_value"]
        report["checks"]["4_live_gui_lock_and_uno_sync"] = {
            "pass": (
                blocked_res.get("ok") is False
                and blocked_res.get("error_code") == "LOCKED_BY_LIVE_GUI"
                and bool(live_patch_res.get("ok"))
                and abs(post_b4 - 400.0) < 1e-6
            ),
            "live_windows_seen": wins_res["data"]["windows"],
            "offline_overwrite_blocked_code": blocked_res.get("error_code"),
            "holders_detected": (blocked_res.get("live_gui_state") or {}).get("holders", []),
            "post_live_uno_b4": post_b4,
        }

        # Check 5: Writer document creation, replacement & inspection
        odt_path = "/srv/studio_project/Charter_Brief.odt"
        wr_up = cli_oai([
            "call",
            "office",
            "writer_update",
            "--params",
            json.dumps({
                "path": odt_path,
                "append_paragraphs": [
                    "Section 1: Approved Thermal Cap is [CAP_MW] MW.",
                    "Section 2: Verified by Joint Engineering Board.",
                ],
            }),
        ])
        wr_rep = cli_oai([
            "call",
            "office",
            "writer_update",
            "--params",
            json.dumps({"path": odt_path, "replacements": {"[CAP_MW]": "14.5"}}),
        ])
        wr_ins = cli_oai(["call", "office", "writer_inspect", "--params", json.dumps({"path": odt_path})])
        joined_p = " ".join(wr_ins["data"]["paragraphs"])
        report["checks"]["5_writer_roundtrip"] = {
            "pass": bool(wr_up.get("ok")) and bool(wr_rep.get("ok")) and ("14.5 MW" in joined_p) and ("[CAP_MW]" not in joined_p),
            "paragraphs": wr_ins["data"]["paragraphs"],
        }

        # Check 6: Impress slide builder + zero-image layout_preflight (bad collision/overflow vs clean deck)
        bad_odp = "/srv/studio_project/Pitch_Colliding.odp"
        clean_odp = "/srv/studio_project/Pitch_Clean.odp"
        b_bad = cli_oai([
            "call",
            "office",
            "impress_build_or_update",
            "--params",
            json.dumps({
                "path": bad_odp,
                "overwrite_deck": True,
                "slides": [{
                    "width_mm": 280,
                    "height_mm": 157.5,
                    "text_boxes": [
                        {"x_mm": 20, "y_mm": 25, "w_mm": 140, "h_mm": 35, "font_pt": 28, "text": "Q4 Architecture Roadmap Executive Overview"},
                        {"x_mm": 35, "y_mm": 30, "w_mm": 140, "h_mm": 35, "font_pt": 24, "text": "Overlapping Subtitle Box Colliding Directly With Title"},
                        {"x_mm": 235, "y_mm": 90, "w_mm": 90, "h_mm": 30, "font_pt": 20, "text": "Right Margin Overflowing Callout Card Text"},
                    ],
                }],
            }),
        ])
        if not b_bad.get("ok"):
            raise RuntimeError(f"impress_build_or_update bad_odp failed: {b_bad}")
        b_clean = cli_oai([
            "call",
            "office",
            "impress_build_or_update",
            "--params",
            json.dumps({
                "path": clean_odp,
                "overwrite_deck": True,
                "slides": [{
                    "width_mm": 280,
                    "height_mm": 157.5,
                    "text_boxes": [
                        {"x_mm": 18, "y_mm": 14, "w_mm": 240, "h_mm": 22, "font_pt": 24, "text": "Q4 Architecture Roadmap"},
                        {"x_mm": 18, "y_mm": 48, "w_mm": 115, "h_mm": 75, "font_pt": 16, "text": "Left Card: Compute & Storage Milestones"},
                        {"x_mm": 145, "y_mm": 48, "w_mm": 115, "h_mm": 75, "font_pt": 16, "text": "Right Card: Reliability & Latency Targets"},
                    ],
                }],
            }),
        ])
        if not b_clean.get("ok"):
            raise RuntimeError(f"impress_build_or_update clean_odp failed: {b_clean}")
        pf_bad = cli_oai(["call", "office", "layout_preflight", "--params", json.dumps({"path": bad_odp})])
        pf_clean = cli_oai(["call", "office", "layout_preflight", "--params", json.dumps({"path": clean_odp})])
        pf_odt = cli_oai(["call", "office", "layout_preflight", "--params", json.dumps({"path": odt_path})])
        if not pf_bad.get("ok") or not pf_clean.get("ok"):
            raise RuntimeError(f"layout_preflight error: bad={pf_bad}, clean={pf_clean}")
        report["checks"]["6_impress_layout_preflight_zero_image"] = {
            "pass": (
                pf_bad["data"]["layout_clean"] is False
                and pf_bad["data"]["total_overlapping_block_pairs"] >= 1
                and pf_bad["data"]["total_out_of_bounds_blocks"] >= 1
                and pf_clean["data"]["layout_clean"] is True
                and pf_odt.get("ok") is True
                and pf_odt["data"]["layout_clean"] is True
            ),
            "bad_deck_metrics": {
                "layout_clean": pf_bad["data"]["layout_clean"],
                "overlaps": pf_bad["data"]["total_overlapping_block_pairs"],
                "overflows": pf_bad["data"]["total_out_of_bounds_blocks"],
            },
            "clean_deck_metrics": {
                "layout_clean": pf_clean["data"]["layout_clean"],
                "overlaps": pf_clean["data"]["total_overlapping_block_pairs"],
                "overflows": pf_clean["data"]["total_out_of_bounds_blocks"],
            },
        }

    finally:
        broker_proc.terminate()
        try:
            broker_proc.wait(timeout=3)
        except Exception:
            broker_proc.kill()

    all_ok = all(c["pass"] for c in report["checks"].values())
    report["all_passed"] = all_ok
    report["elapsed_seconds"] = round(time.monotonic() - t0, 2)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
