"""Real container + X11 (:99) + Multi-UID verification for Wave 2 (FreeCAD + CalculiX, KiCad pcbnew + ngspice + Yosys)."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, "/src")
from open_app_interfaces.sandbox_layout import build_dual_uid_init_shell

SAMPLE_KICAD6_PCB = """(kicad_pcb (version 20211014) (generator pcbnew)
  (general (thickness 1.6))
  (paper "A4")
  (layers
    (0 "F.Cu" signal)
    (31 "B.Cu" signal)
    (44 "Edge.Cuts" user)
  )
  (setup (pad_to_mask_clearance 0))
  (net 0 "")
  (net 1 "HV_SW")
  (net 2 "LV_PWM")
  (gr_rect (start 10 10) (end 130 90) (layer "Edge.Cuts") (width 0.15))
  (footprint "Package_TO_SOT_SMD:TO-263-2" (layer "F.Cu")
    (at 80 50 0)
    (fp_text reference "Q1" (at 0 -4) (layer "F.SilkS"))
    (fp_text value "SiC_MOSFET" (at 0 4) (layer "F.Fab"))
    (pad "1" smd rect (at -2.5 0) (size 2.0 3.0) (layers "F.Cu") (net 1 "HV_SW"))
    (pad "2" smd rect (at 2.5 0) (size 2.0 3.0) (layers "F.Cu") (net 1 "HV_SW"))
  )
  (footprint "Package_SO:SOIC-8" (layer "F.Cu")
    (at 86 50 0)
    (fp_text reference "U1" (at 0 -4) (layer "F.SilkS"))
    (fp_text value "ISO_DRV" (at 0 4) (layer "F.Fab"))
    (pad "1" smd rect (at -2.0 0) (size 1.2 1.6) (layers "F.Cu") (net 2 "LV_PWM"))
    (pad "2" smd rect (at 2.0 0) (size 1.2 1.6) (layers "F.Cu") (net 2 "LV_PWM"))
  )
)
"""

SAMPLE_CCX_INP = """*HEADING
Thermo-elastic constrained steel bar 100x10x10 mm heated +80C
*NODE, NSET=NALL
1, 0.0, 0.0, 0.0
2, 100.0, 0.0, 0.0
3, 100.0, 10.0, 0.0
4, 0.0, 10.0, 0.0
5, 0.0, 0.0, 10.0
6, 100.0, 0.0, 10.0
7, 100.0, 10.0, 10.0
8, 0.0, 10.0, 10.0
*ELEMENT, TYPE=C3D8, ELSET=EALL
1, 1, 2, 3, 4, 5, 6, 7, 8
*NSET, NSET=NFIX
1, 4, 5, 8
*MATERIAL, NAME=STEEL
*ELASTIC
210000.0, 0.30
*EXPANSION, ZERO=20.0
1.2e-5
*SOLID SECTION, ELSET=EALL, MATERIAL=STEEL
*INITIAL CONDITIONS, TYPE=TEMPERATURE
NALL, 20.0
*BOUNDARY
NFIX, 1, 3, 0.0
*STEP
*STATIC
*TEMPERATURE
NALL, 100.0
*NODE PRINT, NSET=NALL
U
*EL PRINT, ELSET=EALL
S
*END STEP
"""

SAMPLE_SPICE_CIR = """PDN RC Divider & Filter Transient Check
V1 in 0 PULSE(0 5 1u 100n 100n 20u 40u)
R1 in out 100
C1 out 0 10n
.tran 0.2u 30u
.meas tran vout_max MAX v(out)
.meas tran t_rise TRIG v(out) VAL=0.5 RISE=1 TARG v(out) VAL=4.5 RISE=1
.end
"""

SAMPLE_VERILOG = """module mac8_pipe(
    input wire clk,
    input wire [7:0] a,
    input wire [7:0] b,
    input wire [15:0] acc_in,
    output reg [15:0] y
);
    wire [15:0] prod = a * b;
    always @(posedge clk) begin
        y <= prod + acc_in;
    end
endmodule
"""


def run_cmd(cmd: list[str], **kwargs) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, **kwargs)


def main() -> int:
    t0 = time.monotonic()
    report: dict[str, object] = {"wave": "wave2_cad_eda", "checks": {}}

    subprocess.run(
        [
            "bash",
            "-lc",
            build_dual_uid_init_shell() + "; mkdir -p /home/user/.config/kicad/6.0 && chown -R 1000:1000 /home/user/.config",
        ],
        check=True,
    )

    pcb_p = Path("/srv/studio_project/SiC_Gate.kicad_pcb")
    pcb_p.write_text(SAMPLE_KICAD6_PCB, encoding="utf-8")
    os.chown(pcb_p, 1000, 1000)
    os.chmod(pcb_p, 0o600)

    inp_p = Path("/workspace/bar_thermo.inp")
    inp_p.write_text(SAMPLE_CCX_INP, encoding="utf-8")
    cir_p = Path("/workspace/pdn_step.cir")
    cir_p.write_text(SAMPLE_SPICE_CIR, encoding="utf-8")
    v_p = Path("/workspace/mac8_pipe.v")
    v_p.write_text(SAMPLE_VERILOG, encoding="utf-8")
    for p in (inp_p, cir_p, v_p):
        os.chown(p, 2000, 2500)
        os.chmod(p, 0o664)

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
            "nohup Xvfb :99 -screen 0 1920x1080x24 -auth /run/user/1000/x99.auth >/tmp/xvfb_w2.log 2>&1 </dev/null & "
            "sleep 1.2; "
            "DISPLAY=:99 XAUTHORITY=/run/user/1000/x99.auth nohup openbox >/tmp/openbox_w2.log 2>&1 </dev/null & "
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
            "python3 -m open_app_interfaces.broker --socket /run/oai/broker.sock --display :99 --xauthority /run/user/1000/x99.auth",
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
        cp = run_cmd(["su", "-s", "/bin/bash", "cli_user", "-c", cmd_str], timeout=150)
        if not cp.stdout.strip():
            raise RuntimeError(f"Empty CLI output (rc={cp.returncode}): {cp.stderr}")
        return json.loads(cp.stdout)

    try:
        # 1. FreeCAD parametric assembly creation + 0600 raw zip block + initial interference check
        fc_path = "/srv/studio_project/CryoValve.FCStd"
        c_res = cli_oai([
            "call",
            "freecad",
            "create_parametric_assembly",
            "--params",
            json.dumps({
                "path": fc_path,
                "spreadsheet_cells": {"A1": "CoreRadius", "B1": "30", "A2": "CoreHeight", "B2": "100"},
                "spreadsheet_aliases": {"CoreRadius": "B1", "CoreHeight": "B2"},
                "primitives": [
                    {"kind": "cylinder", "name": "ValveCore", "radius_expr": "Params.CoreRadius", "height_expr": "Params.CoreHeight", "offset_xyz": [0, 0, 0]},
                    {"kind": "box", "name": "SensorBracket", "length_mm": 40, "width_mm": 40, "height_mm": 50, "offset_xyz": [15, -20, 10]},
                ],
            }),
        ])
        raw_fc_read = run_cmd(["su", "-s", "/bin/bash", "cli_user", "-c", f"python3 -c 'import zipfile; zipfile.ZipFile({json.dumps(fc_path)})'"])
        clash_init = cli_oai([
            "call",
            "freecad",
            "check_boolean_interference",
            "--params",
            json.dumps({"path": fc_path, "object_a": "ValveCore", "object_b": "SensorBracket"}),
        ])

        # Open CryoValve.FCStd in live FreeCAD GUI on :99 and verify LOCKED_BY_LIVE_GUI
        fc_gui = subprocess.Popen(
            [
                "su",
                "-s",
                "/bin/bash",
                "user",
                "-c",
                f"export DISPLAY=:99 XAUTHORITY=/run/user/1000/x99.auth HOME=/home/user LIBGL_ALWAYS_SOFTWARE=1 QT_X11_NO_MITSHM=1; freecad {fc_path}",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        time.sleep(5.0)
        fc_locked = cli_oai([
            "call",
            "freecad",
            "set_params_and_recompute",
            "--params",
            json.dumps({"path": fc_path, "spreadsheet_updates": {"B1": "20"}}),
        ])
        fc_gui.terminate()
        try:
            fc_gui.wait(timeout=5)
        except Exception:
            fc_gui.kill()
        time.sleep(1.0)

        # Now update parameters cleanly after closing GUI -> resolve clash + export STEP
        fc_upd = cli_oai([
            "call",
            "freecad",
            "set_params_and_recompute",
            "--params",
            json.dumps({
                "path": fc_path,
                "spreadsheet_updates": {"B1": "20"},
                "object_updates": {"SensorBracket": {"offset_xyz": [32, -20, 10]}},
            }),
        ])
        clash_after = cli_oai([
            "call",
            "freecad",
            "check_boolean_interference",
            "--params",
            json.dumps({"path": fc_path, "object_a": "ValveCore", "object_b": "SensorBracket"}),
        ])
        step_res = cli_oai([
            "call",
            "freecad",
            "export_step",
            "--params",
            json.dumps({"path": fc_path, "output_step": "/workspace/ValveCore.step", "object_names": ["ValveCore"]}),
        ])
        if not step_res.get("ok"):
            raise RuntimeError(f"export_step failed: {step_res}")
        expected_vol = math.pi * (20.0 ** 2) * 100.0
        step_vol = step_res["data"]["step_verified_volume_mm3"]

        report["checks"]["1_freecad_parametric_brep_and_live_lock"] = {
            "pass": (
                bool(c_res.get("ok"))
                and raw_fc_read.returncode != 0
                and clash_init["data"]["interference_volume_mm3"] > 1000.0
                and fc_locked.get("error_code") == "LOCKED_BY_LIVE_GUI"
                and clash_after["data"]["interference_free"] is True
                and clash_after["data"]["min_clearance_mm"] >= 11.9
                and abs(step_vol - expected_vol) / expected_vol < 1e-3
            ),
            "raw_zip_blocked": raw_fc_read.returncode != 0,
            "initial_clash_mm3": clash_init["data"]["interference_volume_mm3"],
            "live_gui_lock_code": fc_locked.get("error_code"),
            "post_clearance_mm": clash_after["data"]["min_clearance_mm"],
            "step_volume_mm3": step_vol,
        }

        # 2. CalculiX thermo-elastic FEM verification
        ccx_res = cli_oai(["call", "freecad", "run_calculix_fem", "--params", json.dumps({"inp_path": str(inp_p)})])
        # Free axial thermal expansion of 100 mm bar with alpha=1.2e-5 * dT=80K -> ux = 0.096 mm!
        report["checks"]["2_calculix_thermo_elastic_fem"] = {
            "pass": bool(ccx_res.get("ok")) and ccx_res["data"]["max_displacement_mag_mm"] > 0.09,
            "fem_metrics": ccx_res["data"],
        }

        # 3. KiCad 6 pcbnew: raw 0600 block + initial HV violation + live :99 pcbnew lock + placement fix
        raw_pcb_read = run_cmd(["su", "-s", "/bin/bash", "cli_user", "-c", f"cat {pcb_p}"])
        clr_init = cli_oai([
            "call",
            "kicad",
            "audit_pad_clearance",
            "--params",
            json.dumps({"board_path": str(pcb_p), "nets_a": ["HV_SW"], "nets_b": ["LV_PWM"], "min_clearance_mm": 15.0}),
        ])
        pcb_gui = subprocess.Popen(
            [
                "su",
                "-s",
                "/bin/bash",
                "user",
                "-c",
                f"export DISPLAY=:99 XAUTHORITY=/run/user/1000/x99.auth HOME=/home/user; pcbnew {pcb_p}",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        time.sleep(4.0)
        pcb_locked = cli_oai([
            "call",
            "kicad",
            "place_footprints",
            "--params",
            json.dumps({"board_path": str(pcb_p), "placements": [{"reference": "Q1", "x_mm": 35.0, "y_mm": 50.0, "orientation_deg": 180.0}]}),
        ])
        pcb_gui.terminate()
        try:
            pcb_gui.wait(timeout=5)
        except Exception:
            pcb_gui.kill()
        time.sleep(1.0)
        # Clean stale kicad lockfile if SIGTERM left one
        for lk in Path("/srv/studio_project").glob("*SiC_Gate*.lck"):
            lk.unlink(missing_ok=True)

        pcb_move = cli_oai([
            "call",
            "kicad",
            "place_footprints",
            "--params",
            json.dumps({"board_path": str(pcb_p), "placements": [{"reference": "Q1", "x_mm": 35.0, "y_mm": 50.0, "orientation_deg": 180.0}]}),
        ])
        clr_after = cli_oai([
            "call",
            "kicad",
            "audit_pad_clearance",
            "--params",
            json.dumps({"board_path": str(pcb_p), "nets_a": ["HV_SW"], "nets_b": ["LV_PWM"], "min_clearance_mm": 15.0}),
        ])
        report["checks"]["3_kicad_pcbnew_placement_creepage_and_lock"] = {
            "pass": (
                raw_pcb_read.returncode != 0
                and clr_init["data"]["clearance_ok"] is False
                and pcb_locked.get("error_code") == "LOCKED_BY_LIVE_GUI"
                and bool(pcb_move.get("ok"))
                and clr_after["data"]["clearance_ok"] is True
                and clr_after["data"]["min_edge_clearance_mm"] >= 40.0
            ),
            "raw_sexpr_blocked": raw_pcb_read.returncode != 0,
            "initial_clearance_mm": clr_init["data"]["min_edge_clearance_mm"],
            "live_gui_lock_code": pcb_locked.get("error_code"),
            "post_clearance_mm": clr_after["data"]["min_edge_clearance_mm"],
        }

        # 4. ngspice + Yosys gate-level synthesis verification
        sp_res = cli_oai(["call", "kicad", "run_ngspice_sim", "--params", json.dumps({"deck_path": str(cir_p)})])
        ys_res = cli_oai([
            "call",
            "kicad",
            "run_yosys_synth_stats",
            "--params",
            json.dumps({"verilog_paths": [str(v_p)], "top_module": "mac8_pipe"}),
        ])
        report["checks"]["4_ngspice_and_yosys_eda"] = {
            "pass": (
                bool(sp_res.get("ok"))
                and sp_res["data"]["measurements"].get("vout_max", 0.0) > 4.9
                and bool(ys_res.get("ok"))
                and (ys_res["data"]["cell_count"] or 0) > 50
                and (ys_res["data"]["longest_topological_path"] or 0) > 5
            ),
            "ngspice_measurements": sp_res["data"]["measurements"],
            "yosys_stats": ys_res["data"],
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
