"""Wave 5: Concurrent Dual-Agent (UID 2001 & UID 2002) MCP + Live :99 X11 GUI Co-Execution Verification."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, "/src")
from open_app_interfaces.sandbox_layout import build_dual_uid_init_shell

SAMPLE_UI = """<?xml version="1.0" encoding="UTF-8"?>
<ui version="4.0">
 <class>HudPanel</class>
 <widget class="QWidget" name="HudPanel">
  <property name="geometry"><rect><x>0</x><y>0</y><width>320</width><height>180</height></rect></property>
  <layout class="QVBoxLayout" name="vl">
   <item>
    <widget class="QPushButton" name="BtnConfirmWire">
     <property name="minimumSize"><size><width>110</width><height>38</height></size></property>
     <property name="maximumSize"><size><width>110</width><height>48</height></size></property>
     <property name="text"><string>Confirm %1</string></property>
    </widget>
   </item>
  </layout>
 </widget>
</ui>
"""


class McpActorClient:
    """Drives `oai-mcp` over stdio as a specific non-root UNIX user (`agent_a` / `agent_b`)."""

    def __init__(self, user_name: str, enabled_apps: str) -> None:
        self.user_name = user_name
        self._rid = 0
        self.proc = subprocess.Popen(
            [
                "su",
                "-s",
                "/bin/bash",
                user_name,
                "-c",
                f"export PYTHONPATH=/src OAI_BROKER_SOCK=/run/oai/broker.sock; "
                f"python3 -m open_app_interfaces.mcp_server --socket /run/oai/broker.sock --apps {enabled_apps}",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        init_res = self._rpc("initialize", {})
        if "result" not in init_res:
            raise RuntimeError(f"MCP initialize failed for {user_name}: {init_res}")

    def _rpc(self, method: str, params: dict) -> dict:
        self._rid += 1
        assert self.proc.stdin is not None and self.proc.stdout is not None
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self._rid, "method": method, "params": params}) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        if not line:
            err = self.proc.stderr.read() if self.proc.stderr else ""
            raise RuntimeError(f"MCP EOF for {self.user_name}: {err}")
        return json.loads(line)

    def call_tool(self, tool_name: str, arguments: dict) -> dict:
        resp = self._rpc("tools/call", {"name": tool_name, "arguments": arguments})
        txt = resp["result"]["content"][0]["text"]
        return json.loads(txt)

    def close(self) -> None:
        self.proc.terminate()
        try:
            self.proc.wait(timeout=3)
        except Exception:
            self.proc.kill()


def main() -> int:
    t0 = time.monotonic()
    report: dict[str, object] = {"wave": "wave5_e2e_multiagent_mcp_coexec", "checks": {}}

    # Initialize desktop user (1000) + two distinct concurrent agent users: agent_a (2001) & agent_b (2002)
    subprocess.run(
        [
            "bash",
            "-lc",
            build_dual_uid_init_shell()
            + "; id -u agent_a >/dev/null 2>&1 || useradd -m -u 2001 -g 2500 -s /bin/bash agent_a; "
            "id -u agent_b >/dev/null 2>&1 || useradd -m -u 2002 -g 2500 -s /bin/bash agent_b; "
            "usermod -aG oai_ws agent_a >/dev/null 2>&1 || true; "
            "usermod -aG oai_ws agent_b >/dev/null 2>&1 || true",
        ],
        check=True,
    )

    studio = Path("/srv/studio_project")
    ui_p = studio / "HudPanel.ui"
    ui_p.write_text(SAMPLE_UI, encoding="utf-8")
    os.chown(ui_p, 1000, 1000)
    os.chmod(ui_p, 0o600)

    # Boot Xvfb :99 + Openbox
    subprocess.run(
        [
            "su",
            "-s",
            "/bin/bash",
            "user",
            "-c",
            "COOKIE=$(mcookie); "
            "xauth -f /run/user/1000/x99.auth add :99 . \"$COOKIE\" && chmod 600 /run/user/1000/x99.auth; "
            "nohup Xvfb :99 -screen 0 1920x1080x24 -auth /run/user/1000/x99.auth >/tmp/xvfb_w5.log 2>&1 </dev/null & "
            "sleep 1.2; "
            "DISPLAY=:99 XAUTHORITY=/run/user/1000/x99.auth nohup openbox >/tmp/openbox_w5.log 2>&1 </dev/null & "
            "sleep 1.0",
        ],
        check=True,
    )

    broker_proc = subprocess.Popen(
        [
            "su",
            "-s",
            "/bin/bash",
            "user",
            "-c",
            "export PYTHONPATH=/src DISPLAY=:99 XAUTHORITY=/run/user/1000/x99.auth HOME=/home/user; "
            "python3 -m open_app_interfaces.broker --socket /run/oai/broker.sock --display :99 --xauthority /run/user/1000/x99.auth --uno-pipe oai_w5_pipe",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    for _ in range(40):
        if Path("/run/oai/broker.sock").exists():
            break
        time.sleep(0.2)

    mcp_a = McpActorClient("agent_a", "workstation,fontforge,office")
    mcp_b = McpActorClient("agent_b", "workstation,qt_ui_l10n,office")

    try:
        # Phase 1: Seed shared budget workbook, then open it in LIVE :99 Calc while Agent A & B run concurrently
        xlsx_p = "/srv/studio_project/Joint_Budget.xlsx"
        mcp_a.call_tool(
            "oai_office__calc_batch_write",
            {"path": xlsx_p, "sheet_updates": {"Plan": {"A1": "Item", "B1": "Cost", "A2": "Fonts", "B2": 1200, "A3": "UI", "B3": 2800, "B4": "=SUM(B2:B3)"}}},
        )
        lo_gui = subprocess.Popen(
            [
                "su",
                "-s",
                "/bin/bash",
                "user",
                "-c",
                f"export DISPLAY=:99 XAUTHORITY=/run/user/1000/x99.auth HOME=/home/user; "
                f"libreoffice --norestore --nologo --nofirststartwizard --accept='pipe,name=oai_w5_pipe;urp;' {xlsx_p}",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(40):
            if Path("/srv/studio_project/.~lock.Joint_Budget.xlsx#").exists():
                break
            time.sleep(0.25)
        time.sleep(1.8)

        # Concurrent execution: Agent A builds & installs custom OTF font while Agent B tests live-lock & UI clipping!
        def task_a() -> dict:
            sfd_p = "/srv/studio_project/PayHUD.sfd"
            otf_p = "/workspace/PayHUD_Fixed.otf"
            mcp_a.call_tool("oai_fontforge__create_sample_sfd", {"path": sfd_p})
            mcp_a.call_tool(
                "oai_fontforge__set_metrics_and_compile",
                {"path": sfd_p, "glyph_widths": {"zero": 1320, "nine": 1320}, "compile_output": otf_p},
            )
            f_inst = mcp_a.call_tool("oai_workstation__install_user_font", {"font_path": otf_p})
            # Also try offline write on open Joint_Budget.xlsx -> must return LOCKED_BY_LIVE_GUI
            race_attempt = mcp_a.call_tool("oai_office__calc_batch_write", {"path": xlsx_p, "sheet_updates": {"Plan": {"B2": 1500}}})
            return {"font_installed": f_inst["data"]["fontconfig_registered"], "race_blocked": race_attempt.get("error_code")}

        def task_b() -> dict:
            long_label = "Potwierdź przelew natychmiastowy 99,000.00 PLN"
            c_before = mcp_b.call_tool(
                "oai_qt_ui_l10n__inspect_ui_layout_and_clipping",
                {"path": str(ui_p), "font_family": "AeroHUD Master", "text_overrides": {"BtnConfirmWire": long_label}},
            )
            req_w = c_before["data"]["clipped_widgets"][0]["required_width_px"]
            mcp_b.call_tool(
                "oai_qt_ui_l10n__update_ui_widgets",
                {"path": str(ui_p), "widget_updates": {"BtnConfirmWire": {"min_width": req_w + 12, "min_height": 44}}},
            )
            c_after = mcp_b.call_tool(
                "oai_qt_ui_l10n__inspect_ui_layout_and_clipping",
                {"path": str(ui_p), "font_family": "AeroHUD Master", "text_overrides": {"BtnConfirmWire": long_label}},
            )
            # Live UNO coordinated update on open Calc workbook
            live_upd = mcp_b.call_tool("oai_office__calc_live_uno_patch", {"path": xlsx_p, "sheet_updates": {"Plan": {"B3": 3300}}})
            return {
                "clipped_before": c_before["data"]["clipped_count"],
                "clipped_after": c_after["data"]["clipped_count"],
                "live_uno_ok": live_upd.get("ok"),
            }

        with ThreadPoolExecutor(max_workers=2) as pool:
            fa = pool.submit(task_a)
            fb = pool.submit(task_b)
            res_a = fa.result()
            res_b = fb.result()

        lo_gui.terminate()
        try:
            lo_gui.wait(timeout=5)
        except Exception:
            lo_gui.kill()
        time.sleep(1.0)

        calc_final = mcp_a.call_tool("oai_office__calc_inspect", {"path": xlsx_p})
        b4_sum = calc_final["data"]["sheets"]["Plan"]["cells"]["B4"]["numeric_value"]

        # Phase 2: Build executive Impress slide deck, preflight layout, and launch live Impress window on :99
        odp_p = "/srv/studio_project/Release_Review.odp"
        mcp_a.call_tool(
            "oai_office__impress_build_or_update",
            {
                "path": odp_p,
                "overwrite_deck": True,
                "slides": [{
                    "width_mm": 280,
                    "height_mm": 157.5,
                    "text_boxes": [
                        {"x_mm": 20, "y_mm": 15, "w_mm": 240, "h_mm": 24, "font_pt": 24, "text": "Fintech PSD2 Release Sign-Off"},
                        {"x_mm": 20, "y_mm": 52, "w_mm": 230, "h_mm": 60, "font_pt": 16, "text": f"Total Approved Budget: {int(b4_sum)} EUR | UI Clipping: 0"},
                    ],
                }],
            },
        )
        pf_deck = mcp_b.call_tool("oai_office__layout_preflight", {"path": odp_p})
        odt_signoff = "/srv/studio_project/Release_Charter.odt"
        mcp_a.call_tool("oai_office__writer_update", {"path": odt_signoff, "append_paragraphs": [f"Approved Budget: {int(b4_sum)} EUR"]})
        pf_writer = mcp_b.call_tool("oai_office__layout_preflight", {"path": odt_signoff})
        launch_lo = mcp_b.call_tool("oai_workstation__launch_desktop_app", {"app_binary": "libreoffice", "file_arg": odt_signoff})
        time.sleep(3.5)
        wins = mcp_a.call_tool("oai_workstation__list_live_windows", {})
        titles = [w["title"] for w in wins["data"]["windows"]]

        report["checks"]["1_concurrent_dual_agent_mcp_coexec"] = {
            "pass": (
                res_a["font_installed"] is True
                and res_a["race_blocked"] == "LOCKED_BY_LIVE_GUI"
                and res_b["clipped_before"] == 1
                and res_b["clipped_after"] == 0
                and res_b["live_uno_ok"] is True
                and abs(b4_sum - 4500.0) < 1e-6
                and pf_deck["data"]["layout_clean"] is True
                and pf_writer["data"]["layout_clean"] is True
                and launch_lo.get("ok") is True
                and any("Release_Charter" in t or "LibreOffice" in t for t in titles)
            ),
            "agent_a": res_a,
            "agent_b": res_b,
            "final_budget_b4": b4_sum,
            "deck_preflight_clean": pf_deck["data"]["layout_clean"],
            "live_x11_titles": titles,
        }

    finally:
        mcp_a.close()
        mcp_b.close()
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
