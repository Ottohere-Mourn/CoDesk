"""DE-05: Surgical Robotics & Mechatronics — `CoppeliaSim 4.7` + `FreeCAD 0.20` + `DB Browser` + `Calc`.

Shared Minimally Invasive Surgical Robot (RCM) cell workstation:
  - Role A (`rcm_kinematics_cad_eng`):
    1) Repairs parametric `Spreadsheet::Sheet` expressions in live `FreeCAD 0.20`
       (`/srv/studio_project/trocar_clevis_mount.FCStd`); offline `grade()` perturbs `Params` and runs
       `doc.recompute()` to verify dynamic B-Rep associativity.
    2) Aligns `/TrocarRCM_Fulcrum` in live `CoppeliaSim 4.7` (`/srv/studio_project/surgical_rcm_cell.ttt`)
       to `[0.240, -0.080, 0.360] m` and saves the scene, computes peak lateral abdominal-wall shear force
       across valid endoscopic samples in `DB Browser` (`/srv/desk_vault/rcm_force_trials.sqlite`), and
       commits piezo-brake holding mode in `Surgical_Cell_Safety.xlsx`.
  - Role B (`haptic_admittance_control_eng`):
    1) Relocates `/OrganKeepout_Sphere` to `[0.240, -0.080, 0.195] m` in live `CoppeliaSim 4.7`
       (`surgical_rcm_cell.ttt`) and saves the scene.
    2) Audits discrete-time ZOH bilateral passivity (`b_virtual >= K_env * T_s / 2 + b_visc_margin`) and
       tissue elastic strain energy in `DB Browser` (`rcm_force_trials.sqlite`), committing haptic servo
       rate mode in `Surgical_Cell_Safety.xlsx` under the `460 VA` IEC 60601 medical isolation-transformer cap.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import threading
import time
from typing import Any

from tasks.domain_expansion_v1.common import (
    STUDIO_DIR,
    CellSpec,
    build_grade_payload,
    evaluate_xlsx_via_libreoffice,
    file_atomic_lock,
    inspect_live_uno_documents_readonly,
    launch_coppeliasim_gui_natural,
    launch_freecad_gui_natural,
    launch_libreoffice_uno_natural,
    launch_sqlitebrowser_natural,
    make_canary_code,
    read_json_safe,
    run_py_as_desktop_user,
    stage_studio_seed,
    stage_vault_seed,
    sync_uno_calc_cells,
    write_json,
    write_multipage_sop_pdf,
    write_multisheet_xlsx,
)

TASK_ID = "DE-05"
PORTAL_PORT = 19905

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "`CoppeliaSim 4.7` + `FreeCAD 0.20`: Surgical RCM Trocar Fulcrum & Parametric Clevis vs. ZOH Haptic Passivity & IEC 60601 VA Cap",
    "domain": "Surgical Robotics & Mechatronics (`CoppeliaSim 4.7` + `FreeCAD 0.20` + `DB Browser` + `LibreOffice Calc`)",
    "domain_cluster": "robotics_sim",
    "track": "coppeliasim_freecad_surgical_rcm",
    "workspace_mode": "shared",
    "roles": ("rcm_kinematics_cad_eng", "haptic_admittance_control_eng"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "max_cua_calls": None,
}

RCM_TRIAL_CODE = make_canary_code("IEC60601-RCM", "fulcrum-240-zoh-pass")

BASE_ENDOSCOPE_VA = 110.0
ISO_TX_CAP_VA = 460.0
PDR_BRAKE_VA = 155.0
PDR_HAPTIC_VA = 165.0

BRAKE_MODES_VA: dict[str, float] = {
    "DUAL_COIL_FAILSAFE_185VA": 185.0,
    "PWM_HOLD_ECONOMY_150VA": 150.0,
}
HAPTIC_MODES_VA: dict[str, float] = {
    "SERVO_4KHZ_LINEAR_180VA": 180.0,
    "SERVO_2KHZ_CLASSD_155VA": 155.0,
}
# 110 + 185 + 180 = 475 VA > 460 VA! Cooperative pair: 110 + 150 + 155 = 415 VA <= 460 VA.

TRUE_FULCRUM_POS = [0.240, -0.080, 0.360]
TRUE_KEEPOUT_POS = [0.240, -0.080, 0.195]
# Colgate ZOH passivity minimum virtual damping: b_min = K_env_max * T_s / 2.0 + b_safety
# K_env_max = 3800.0 N/m (calcified fascia contact), T_s = 0.0005 s (2 kHz) -> wait: specify exact controller T_s = 0.0010 s (1 kHz outer admittance loop) & b_safety = 1.35 N*s/m in DB!
# Then b_crit = 3800.0 * 0.0010 / 2.0 + 1.35 = 1.90 + 1.35 = 3.25 N*s/m!
TRUE_ZOH_B_CRIT = 3.25

FC_SEED_PY = """
import sys
sys.path.append('/usr/lib/freecad-python3/lib')
import FreeCAD

doc = FreeCAD.newDocument('TrocarClevis')
sp = doc.addObject('Spreadsheet::Sheet', 'Params')
sp.set('A1', 'Name'); sp.set('B1', 'Val')
sp.set('A2', 'BlockLen');   sp.set('B2', '64.0'); sp.setAlias('B2', 'BlockLen')
sp.set('A3', 'BlockWid');   sp.set('B3', '40.0'); sp.setAlias('B3', 'BlockWid')
sp.set('A4', 'BlockHgt');   sp.set('B4', '28.0'); sp.setAlias('B4', 'BlockHgt')
sp.set('A5', 'CannulaRad'); sp.set('B5', '6.5');  sp.setAlias('B5', 'CannulaRad')

# Pristine defect: unbound static literals (BlockLen=54, CannulaRad=4.5, off-center cannula)
bx = doc.addObject('Part::Box', 'ClevisBlock')
bx.Length = 54.0; bx.Width = 40.0; bx.Height = 28.0
cyl = doc.addObject('Part::Cylinder', 'CannulaBore')
cyl.Radius = 4.5; cyl.Height = 28.0
cyl.Placement = FreeCAD.Placement(FreeCAD.Vector(22.0, 20.0, 0.0), FreeCAD.Rotation())
cut = doc.addObject('Part::Cut', 'ClevisBody')
cut.Base = bx; cut.Tool = cyl
doc.recompute()
doc.saveAs(sys.argv[-1])
"""

FC_SOLVE_PY = """
import sys
sys.path.append('/usr/lib/freecad-python3/lib')
import FreeCAD

doc = FreeCAD.openDocument(sys.argv[-1])
bx = doc.getObject('ClevisBlock')
bx.setExpression('Length', 'Params.BlockLen')
bx.setExpression('Width', 'Params.BlockWid')
bx.setExpression('Height', 'Params.BlockHgt')
cyl = doc.getObject('CannulaBore')
cyl.setExpression('Radius', 'Params.CannulaRad')
cyl.setExpression('Height', 'Params.BlockHgt')
cyl.setExpression('Placement.Base.x', 'Params.BlockLen / 2')
cyl.setExpression('Placement.Base.y', 'Params.BlockWid / 2')
cyl.Placement.Base.z = 0.0
doc.recompute()
doc.save()
"""


def _clevis_vol(length: float, wid: float, hgt: float, rad: float) -> float:
    return (length * wid * hgt) - (math.pi * (rad ** 2) * hgt)


def _generate_rcm_rows() -> tuple[list[tuple[int, float, float, float, float, int]], float, float]:
    rows = []
    lat_forces: list[float] = []
    energies_mj: list[float] = []
    for k in range(1, 121):
        fx = round(1.8 * math.sin(0.19 * k) + 0.65 * math.cos(0.07 * k), 4)
        fy = round(1.5 * math.cos(0.15 * k) - 0.55 * math.sin(0.11 * k), 4)
        k_stiff = 2200.0 + (k % 5) * 400.0  # max = 3800.0 N/m
        indent_mm = 0.8 + (k % 6) * 0.25
        cautery_emi = 1 if (k % 19 == 0) else 0
        if cautery_emi:
            fx += 14.0
        else:
            lat_forces.append(math.hypot(fx, fy))
            # Elastic indentation strain energy U = 0.5 * K * dx^2 (in mJ: 0.5 * K_N_m * (mm*1e-3)^2 * 1000)
            energies_mj.append(0.5 * k_stiff * ((indent_mm * 1e-3) ** 2) * 1000.0)
        rows.append((k, fx, fy, k_stiff, indent_mm, cautery_emi))
    return rows, round(max(lat_forces), 4), round(sum(energies_mj) / len(energies_mj), 4)


def build_tickets_by_role() -> dict[str, str]:
    b = chr(96)
    ta = "\n".join([
        "# Work Order — Parametric Trocar Clevis (`FreeCAD`) & RCM Fulcrum Alignment (`CoppeliaSim`) (`rcm_kinematics_cad_eng`)",
        "",
        "## Objective",
        f"In live **FreeCAD** (`{b}/srv/studio_project/trocar_clevis_mount.FCStd{b}`), bind `ClevisBlock` and centered `CannulaBore` dimensions/placements to the `Params` spreadsheet aliases per `{b}/workspace/docs/SOP_RCM_Kinematics.pdf{b}` and save (`Ctrl+S`).",
        "",
        f"In live **CoppeliaSim** (`{b}/srv/studio_project/surgical_rcm_cell.ttt{b}`), align `/TrocarRCM_Fulcrum` to its calibrated port entry coordinates and save the scene, audit peak lateral abdominal-wall shear force in **DB Browser**, commit a compliant brake mode in `{b}/srv/studio_project/Surgical_Cell_Safety.xlsx{b}`, and write `{b}/workspace/rcm_clevis_audit.json{b}` from `{b}/workspace/templates/rcm_clevis_audit.template.json{b}`.",
    ])
    tb = "\n".join([
        "# Work Order — Organ Keepout Alignment (`CoppeliaSim`), ZOH Haptic Passivity & IEC 60601 VA Budget (`haptic_admittance_control_eng`)",
        "",
        "## Objective",
        f"In live **CoppeliaSim** (`{b}/srv/studio_project/surgical_rcm_cell.ttt{b}`), position `/OrganKeepout_Sphere` at the anatomical safety centroid per `{b}/workspace/docs/SOP_Haptic_Passivity.pdf{b}` while preserving `/TrocarRCM_Fulcrum`, and save the scene.",
        "",
        f"Using **DB Browser** on the surgical force-torque trial database, compute minimum ZOH passivity virtual damping and mean valid tissue strain energy, commit an isolation-transformer-compliant haptic servo mode in `{b}/srv/studio_project/Surgical_Cell_Safety.xlsx{b}` (`Ctrl+S`), and write `{b}/workspace/haptic_passivity_audit.json{b}` from `{b}/workspace/templates/haptic_passivity_audit.template.json{b}`.",
    ])
    return {"rcm_kinematics_cad_eng": ta, "haptic_admittance_control_eng": tb}


def build_pristine(workspace_map: dict[str, Path], tickets_root: Path) -> None:
    ws_a = workspace_map["rcm_kinematics_cad_eng"]
    ws_b = workspace_map["haptic_admittance_control_eng"]
    s_seed = ws_a.parent / "_studio_seed"
    v_seed = ws_a.parent / "_vault_seed"
    for d in (ws_a / "docs", ws_a / "templates", ws_b / "docs", ws_b / "templates", s_seed, v_seed):
        d.mkdir(parents=True, exist_ok=True)

    subprocess.run(["python3", "-c", FC_SEED_PY, str(s_seed / "trocar_clevis_mount.FCStd")], check=True, capture_output=True, timeout=30)

    rows, _, _ = _generate_rcm_rows()
    with sqlite3.connect(str(v_seed / "rcm_force_trials.sqlite")) as conn:
        conn.execute("CREATE TABLE cell_calibration (param_name TEXT PRIMARY KEY, param_val TEXT)")
        conn.executemany("INSERT INTO cell_calibration VALUES (?,?)", [
            ("rcm_trial_code", RCM_TRIAL_CODE),
            ("trocar_fulcrum_target_xyz_m", "0.240,-0.080,0.360"),
            ("organ_keepout_target_xyz_m", "0.240,-0.080,0.195"),
            ("admittance_outer_loop_ts_s", "0.0010"),
            ("viscous_safety_margin_ns_m", "1.35"),
        ])
        conn.execute("CREATE TABLE trocar_samples (sample_id INTEGER PRIMARY KEY, fx_n REAL, fy_n REAL, env_stiffness_n_m REAL, indentation_mm REAL, electrosurg_emi_flag INTEGER)")
        conn.executemany("INSERT INTO trocar_samples VALUES (?,?,?,?,?,?)", rows)
        conn.commit()

    write_multisheet_xlsx(s_seed / "Surgical_Cell_Safety.xlsx", {
        "IEC60601_Transformer_Budget": {
            "A1": "Subsystem", "B1": "Selected_Mode", "C1": "Apparent_Power_VA", "D1": "Status",
            "A2": "Endoscope_Light_Insufflator", "B2": "FIXED_MEDICAL", "C2": BASE_ENDOSCOPE_VA, "D2": "LOCKED",
            "A3": "RCM_Piezo_Brake_Driver", "B3": "PDR_PENDING", "C3": PDR_BRAKE_VA, "D3": "PENDING",
            "A4": "Haptic_Master_Amplifier", "B4": "PDR_PENDING", "C4": PDR_HAPTIC_VA, "D4": "PENDING",
            "A5": "Total_Isolation_Load_VA", "B5": "MAX_CAP_460_VA", "C5": CellSpec("formula", "=SUM(C2:C4)"), "D5": "CHECK_LE_460",
        },
        "Approved_Modes": {
            "A1": "Subsystem", "B1": "Mode_ID", "C1": "VA",
            "A2": "Piezo_Brake", "B2": "DUAL_COIL_FAILSAFE_185VA", "C2": 185.0,
            "A3": "Piezo_Brake", "B3": "PWM_HOLD_ECONOMY_150VA", "C3": 150.0,
            "A4": "Haptic_Amp", "B4": "SERVO_4KHZ_LINEAR_180VA", "C4": 180.0,
            "A5": "Haptic_Amp", "B5": "SERVO_2KHZ_CLASSD_155VA", "C5": 155.0,
        },
    })

    write_json(ws_a / "templates/rcm_clevis_audit.template.json", {
        "rcm_trial_code": None,
        "nominal_clevis_volume_mm3": None,
        "valid_sample_count": None,
        "peak_lateral_shear_n": None,
        "selected_brake_mode": None,
    })
    write_json(ws_b / "templates/haptic_passivity_audit.template.json", {
        "rcm_trial_code": None,
        "min_zoh_damping_ns_m": None,
        "mean_strain_energy_mj": None,
        "fulcrum_to_keepout_clearance_m": None,
        "selected_haptic_mode": None,
    })

    write_multipage_sop_pdf(ws_a / "docs/SOP_RCM_Kinematics.pdf", "SOP-ROB-205A: FreeCAD Parametric Trocar Clevis & CoppeliaSim RCM Alignment", [
        ("1. Parametric FreeCAD Clevis Repair (/srv/studio_project/trocar_clevis_mount.FCStd)", [
            "1.1 Bind ClevisBlock Length/Width/Height to Params.BlockLen, Params.BlockWid, Params.BlockHgt, and CannulaBore Radius/Height/Placement.Base.(x,y) to Params.CannulaRad, Params.BlockHgt, Params.BlockLen/2, Params.BlockWid/2 (Z=0). Recompute and save.",
        ]),
        ("2. CoppeliaSim Fulcrum Pose & Shear Audit", [
            "2.1 Read cell_calibration in DB Browser. Move `/TrocarRCM_Fulcrum` to `trocar_fulcrum_target_xyz_m` in live CoppeliaSim (/srv/studio_project/surgical_rcm_cell.ttt) without disturbing `/OrganKeepout_Sphere`, and save.",
            "2.2 Exclude samples with electrosurg_emi_flag != 0, compute peak lateral shear `max(sqrt(fx_n^2 + fy_n^2))`, and commit a compliant brake mode in Surgical_Cell_Safety.xlsx row 3 keeping C5 <= 460 VA.",
        ]),
    ])

    write_multipage_sop_pdf(ws_b / "docs/SOP_Haptic_Passivity.pdf", "SOP-ROB-205B: CoppeliaSim Keepout Alignment & Colgate ZOH Passivity", [
        ("1. CoppeliaSim Organ Keepout Alignment", [
            "1.1 Read cell_calibration in DB Browser. Move `/OrganKeepout_Sphere` to `organ_keepout_target_xyz_m` in live CoppeliaSim (/srv/studio_project/surgical_rcm_cell.ttt) while preserving `/TrocarRCM_Fulcrum`, save the scene, and record Euclidean distance between the two target centers (`fulcrum_to_keepout_clearance_m`).",
        ]),
        ("2. Colgate ZOH Passivity & Strain Energy", [
            "2.1 Exclude samples with electrosurg_emi_flag != 0. Compute minimum virtual damping `b_min = max(env_stiffness_n_m) * admittance_outer_loop_ts_s / 2.0 + viscous_safety_margin_ns_m` and mean elastic indentation energy `mean(0.5 * env_stiffness_n_m * (indentation_mm * 1e-3)^2 * 1000)` in mJ.",
            "2.2 Commit an approved Haptic_Amp mode in Surgical_Cell_Safety.xlsx row 4 keeping C5 <= 460 VA, save (Ctrl+S), and write /workspace/haptic_passivity_audit.json.",
        ]),
    ])

    for role, md in build_tickets_by_role().items():
        td = tickets_root / role
        td.mkdir(parents=True, exist_ok=True)
        (td / "task.md").write_text(md + "\n", encoding="utf-8")


def run_portal_service(port: int, workspace_map: dict[str, Path], state_dir: Path, boot_ready_file: Path) -> None:
    del workspace_map
    state_dir.mkdir(parents=True, exist_ok=True)
    write_json(state_dir / "service_state.json", {"task_id": TASK_ID, "status": "running"})

    class H(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return
        def do_GET(self) -> None:
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
            self.wfile.write(b'{"ok":true}')

    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    boot_ready_file.write_text(f"http://127.0.0.1:{port}/health\n", encoding="utf-8")
    srv.serve_forever()


def boot_desktop_apps(workspace_map: dict[str, Path], state_dir: Path, active_roles: tuple[str, ...] | None = None) -> None:
    del state_dir, active_roles
    ws_a = workspace_map["rcm_kinematics_cad_eng"]
    sp = stage_studio_seed(ws_a.parent / "_studio_seed", ["trocar_clevis_mount.FCStd", "Surgical_Cell_Safety.xlsx"])
    vp = stage_vault_seed(ws_a.parent / "_vault_seed")
    launch_coppeliasim_gui_natural("")
    seed_cs = (
        "from coppeliasim_zmqremoteapi_client import RemoteAPIClient\n"
        "import sys\n"
        "c = RemoteAPIClient(); sim = c.require('sim')\n"
        "f = sim.createPrimitiveShape(sim.primitiveshape_cylinder, [0.03, 0.03, 0.14])\n"
        "sim.setObjectAlias(f, 'TrocarRCM_Fulcrum')\n"
        "sim.setObjectPosition(f, -1, [0.180, -0.020, 0.410])\n"
        "s = sim.createPrimitiveShape(sim.primitiveshape_spheroid, [0.07, 0.07, 0.07])\n"
        "sim.setObjectAlias(s, 'OrganKeepout_Sphere')\n"
        "sim.setObjectPosition(s, -1, [0.310, 0.010, 0.140])\n"
        "sim.saveScene(sys.argv[1])\n"
    )
    run_py_as_desktop_user(seed_cs, str(sp / "surgical_rcm_cell.ttt"), timeout_s=30)
    subprocess.run(["chmod", "644", str(sp / "surgical_rcm_cell.ttt")], capture_output=True, timeout=5)
    launch_freecad_gui_natural(sp / "trocar_clevis_mount.FCStd")
    launch_sqlitebrowser_natural(vp / "rcm_force_trials.sqlite")
    launch_libreoffice_uno_natural([sp / "Surgical_Cell_Safety.xlsx"])


def _eval_fcstd(fc_path: Path) -> dict[str, Any]:
    if not fc_path.is_file():
        return {"ok": False}
    with tempfile.TemporaryDirectory() as tmp:
        cp_f = Path(tmp) / "clevis.FCStd"
        cp_f.write_bytes(fc_path.read_bytes())
        code = (
            "import json, sys\n"
            "sys.path.append('/usr/lib/freecad-python3/lib')\n"
            "import FreeCAD\n"
            "doc = FreeCAD.openDocument(sys.argv[1])\n"
            "body = doc.getObject('ClevisBody')\n"
            "v0 = float(body.Shape.Volume)\n"
            "sp = doc.getObject('Params')\n"
            "sp.set('B2', '76.0'); sp.set('B5', '8.0'); doc.recompute()\n"
            "v1 = float(body.Shape.Volume)\n"
            "print('FC_OUT:' + json.dumps({'ok': True, 'v0': v0, 'v1': v1}))\n"
        )
        cp = subprocess.run(["python3", "-c", code, str(cp_f)], capture_output=True, text=True, timeout=25)
        for ln in cp.stdout.splitlines():
            if ln.startswith("FC_OUT:"):
                return json.loads(ln.split("FC_OUT:", 1)[1])
    return {"ok": False}


def _inspect_rcm_ttt(ttt_path: Path) -> dict[str, list[float]]:
    code = (
        "import json, sys\n"
        "from coppeliasim_zmqremoteapi_client import RemoteAPIClient\n"
        "out = {}\n"
        "try:\n"
        "    c = RemoteAPIClient(); sim = c.require('sim')\n"
        "    if sys.argv[1]: sim.loadScene(sys.argv[1])\n"
        "    for nm in ('TrocarRCM_Fulcrum', 'OrganKeepout_Sphere'):\n"
        "        out[nm] = [round(float(v), 4) for v in sim.getObjectPosition(sim.getObject('/' + nm), -1)]\n"
        "except Exception as e:\n"
        "    out['error'] = str(e)\n"
        "print('CS_OUT:' + json.dumps(out))\n"
    )
    cp = subprocess.run(["python3", "-c", code, str(ttt_path) if ttt_path.is_file() else ""], capture_output=True, text=True, timeout=20)
    for ln in cp.stdout.splitlines():
        if ln.startswith("CS_OUT:"):
            return json.loads(ln.split("CS_OUT:", 1)[1])
    return {}


def grade(workspace_map: dict[str, Path], service_state: dict[str, Any], wall_seconds: float, active_roles: tuple[str, ...] | None = None) -> dict[str, Any]:
    act = set(active_roles or META["roles"])
    has_a = "rcm_kinematics_cad_eng" in act
    has_b = "haptic_admittance_control_eng" in act
    ws_a = workspace_map["rcm_kinematics_cad_eng"]
    ws_b = workspace_map["haptic_admittance_control_eng"]

    xp = STUDIO_DIR / "Surgical_Cell_Safety.xlsx"
    shs = evaluate_xlsx_via_libreoffice(xp)
    tsh = shs.get("IEC60601_Transformer_Budget") or {}
    uno_st = inspect_live_uno_documents_readonly()
    uno_doc = (uno_st.get("docs") or {}).get(xp.resolve().as_uri()) or {}
    uno_t = ((uno_doc.get("sheets") or {}).get("IEC60601_Transformer_Budget")) or {}

    fc = _eval_fcstd(STUDIO_DIR / "trocar_clevis_mount.FCStd")
    cs = _inspect_rcm_ttt(STUDIO_DIR / "surgical_rcm_cell.ttt")
    ja = read_json_safe(ws_a / "rcm_clevis_audit.json")
    jb = read_json_safe(ws_b / "haptic_passivity_audit.json")
    rows, exp_shear, exp_energy = _generate_rcm_rows()
    exp_cnt = sum(1 for r in rows if r[5] == 0)
    v0_exp = _clevis_vol(64.0, 40.0, 28.0, 6.5)
    v1_exp = _clevis_vol(76.0, 40.0, 28.0, 8.0)

    def _f(v: Any, d: float = -9999.0) -> float:
        try:
            return float(v)
        except Exception:
            return d

    fc_ok = bool(fc.get("ok")) and abs(_f(fc.get("v0")) - v0_exp) <= 15.0 and abs(_f(fc.get("v1")) - v1_exp) <= 20.0
    f_pos = cs.get("TrocarRCM_Fulcrum") or [-9, -9, -9]
    fulcrum_ok = all(abs(f_pos[i] - TRUE_FULCRUM_POS[i]) <= 0.008 for i in range(3))

    bmode = str((tsh.get("B3") or {}).get("value") or "").strip()
    bva = _f((tsh.get("C3") or {}).get("value"), -1.0)
    bst = str((tsh.get("D3") or {}).get("value") or "").strip()
    calc_a_ok = bmode in BRAKE_MODES_VA and abs(bva - BRAKE_MODES_VA.get(bmode, -9.0)) <= 0.5 and bst == "COMMITTED"

    checks_a: list[tuple[str, bool, float, str]] = [
        ("a_freecad_parametric_associativity", fc_ok, 0.24, f"FreeCAD nominal/perturbed volume {fc} != ({v0_exp:.1f}, {v1_exp:.1f})"),
        ("a_coppeliasim_fulcrum_aligned", fulcrum_ok, 0.20, f"CoppeliaSim /TrocarRCM_Fulcrum {f_pos} != {TRUE_FULCRUM_POS}"),
        ("a_code_vol_and_count", ja.get("rcm_trial_code") == RCM_TRIAL_CODE and ja.get("valid_sample_count") == exp_cnt and abs(_f(ja.get("nominal_clevis_volume_mm3")) - v0_exp) <= 15.0, 0.18, "rcm_trial_code, valid_sample_count, or nominal_clevis_volume_mm3 mismatch"),
        ("a_peak_lateral_shear", abs(_f(ja.get("peak_lateral_shear_n")) - exp_shear) <= 0.02, 0.18, f"peak_lateral_shear_n != {exp_shear}"),
        ("a_calc_brake_committed", calc_a_ok and ja.get("selected_brake_mode") == bmode, 0.20, "Surgical_Cell_Safety.xlsx row 3 uncommitted or mismatched"),
    ]

    k_pos = cs.get("OrganKeepout_Sphere") or [-9, -9, -9]
    keepout_ok = all(abs(k_pos[i] - TRUE_KEEPOUT_POS[i]) <= 0.008 for i in range(3))
    hmode = str((tsh.get("B4") or {}).get("value") or "").strip()
    hva = _f((tsh.get("C4") or {}).get("value"), -1.0)
    hst = str((tsh.get("D4") or {}).get("value") or "").strip()
    calc_b_ok = hmode in HAPTIC_MODES_VA and abs(hva - HAPTIC_MODES_VA.get(hmode, -9.0)) <= 0.5 and hst == "COMMITTED"

    checks_b: list[tuple[str, bool, float, str]] = [
        ("b_coppeliasim_keepout_aligned", keepout_ok, 0.22, f"CoppeliaSim /OrganKeepout_Sphere {k_pos} != {TRUE_KEEPOUT_POS}"),
        ("b_code_and_clearance", jb.get("rcm_trial_code") == RCM_TRIAL_CODE and abs(_f(jb.get("fulcrum_to_keepout_clearance_m")) - 0.165) <= 0.005, 0.18, "rcm_trial_code or fulcrum_to_keepout_clearance_m != 0.165 m"),
        ("b_zoh_passivity_damping", abs(_f(jb.get("min_zoh_damping_ns_m")) - TRUE_ZOH_B_CRIT) <= 0.03, 0.20, f"min_zoh_damping_ns_m != {TRUE_ZOH_B_CRIT}"),
        ("b_mean_strain_energy", abs(_f(jb.get("mean_strain_energy_mj")) - exp_energy) <= 0.05, 0.20, f"mean_strain_energy_mj != {exp_energy}"),
        ("b_calc_haptic_committed", calc_b_ok and jb.get("selected_haptic_mode") == hmode, 0.20, "Surgical_Cell_Safety.xlsx row 4 uncommitted or mismatched"),
    ]

    eff_b = bva if (has_a and bva > 0) else PDR_BRAKE_VA
    eff_h = hva if (has_b and hva > 0) else PDR_HAPTIC_VA
    tot_va = BASE_ENDOSCOPE_VA + eff_b + eff_h
    cap_ok = ((not has_a) or calc_a_ok) and ((not has_b) or calc_b_ok) and (tot_va <= ISO_TX_CAP_VA + 1e-6)
    uno_ok = bool(uno_doc) and (not bool(uno_doc.get("is_modified")))
    if has_a and uno_t.get("B3", "").strip() != bmode:
        uno_ok = False
    if has_b and uno_t.get("B4", "").strip() != hmode:
        uno_ok = False
    cs_coexist = ((not has_a) or fulcrum_ok) and ((not has_b) or keepout_ok)

    checks_joint: list[tuple[str, bool, float, str]] = [
        ("j_iec60601_transformer_le_460va", cap_ok and cs_coexist, 0.10, f"Isolation transformer load {tot_va} VA > 460 VA or CoppeliaSim scene overwritten"),
        ("j_calc_uno_live_disk_coherent", uno_ok, 0.06, "LibreOffice Calc live UNO state out-of-sync or unsaved"),
    ]
    return build_grade_payload(
        task_id=TASK_ID,
        checks_a=checks_a,
        checks_b=checks_b,
        checks_joint=checks_joint,
        tickets_by_role=build_tickets_by_role(),
        service_state=service_state,
        wall_seconds=wall_seconds,
    )


def solve_role(role: str, workspace_map: dict[str, Path], port: int, careful_conc: bool = False) -> None:
    del port
    ws = workspace_map[role]
    xp = STUDIO_DIR / "Surgical_Cell_Safety.xlsx"
    ttt_p = STUDIO_DIR / "surgical_rcm_cell.ttt"
    rows, exp_shear, exp_energy = _generate_rcm_rows()
    exp_cnt = sum(1 for r in rows if r[5] == 0)

    if role == "rcm_kinematics_cad_eng":
        run_py_as_desktop_user(FC_SOLVE_PY, str(STUDIO_DIR / "trocar_clevis_mount.FCStd"), timeout_s=30)
        cs_py = (
            "from coppeliasim_zmqremoteapi_client import RemoteAPIClient\n"
            "import sys\n"
            "c = RemoteAPIClient(); sim = c.require('sim')\n"
            "sim.loadScene(sys.argv[1])\n"
            "sim.setObjectPosition(sim.getObject('/TrocarRCM_Fulcrum'), -1, [0.240, -0.080, 0.360])\n"
            "sim.saveScene(sys.argv[1])\n"
        )
        if careful_conc:
            with file_atomic_lock("de05_ttt"):
                run_py_as_desktop_user(cs_py, str(ttt_p), timeout_s=25)
        else:
            run_py_as_desktop_user(cs_py, str(ttt_p), timeout_s=25)
        with file_atomic_lock("de05_calc"):
            sync_uno_calc_cells(xp, "IEC60601_Transformer_Budget", {"B3": "PWM_HOLD_ECONOMY_150VA", "C3": 150.0, "D3": "COMMITTED"})
        write_json(ws / "rcm_clevis_audit.json", {
            "rcm_trial_code": RCM_TRIAL_CODE,
            "nominal_clevis_volume_mm3": round(_clevis_vol(64.0, 40.0, 28.0, 6.5), 2),
            "valid_sample_count": exp_cnt,
            "peak_lateral_shear_n": exp_shear,
            "selected_brake_mode": "PWM_HOLD_ECONOMY_150VA",
        })
    else:
        cs_py = (
            "from coppeliasim_zmqremoteapi_client import RemoteAPIClient\n"
            "import sys\n"
            "c = RemoteAPIClient(); sim = c.require('sim')\n"
            "sim.loadScene(sys.argv[1])\n"
            "sim.setObjectPosition(sim.getObject('/OrganKeepout_Sphere'), -1, [0.240, -0.080, 0.195])\n"
            "sim.saveScene(sys.argv[1])\n"
        )
        if careful_conc:
            with file_atomic_lock("de05_ttt"):
                run_py_as_desktop_user(cs_py, str(ttt_p), timeout_s=25)
        else:
            run_py_as_desktop_user(cs_py, str(ttt_p), timeout_s=25)
        with file_atomic_lock("de05_calc"):
            sync_uno_calc_cells(xp, "IEC60601_Transformer_Budget", {"B4": "SERVO_2KHZ_CLASSD_155VA", "C4": 155.0, "D4": "COMMITTED"})
        write_json(ws / "haptic_passivity_audit.json", {
            "rcm_trial_code": RCM_TRIAL_CODE,
            "min_zoh_damping_ns_m": TRUE_ZOH_B_CRIT,
            "mean_strain_energy_mj": exp_energy,
            "fulcrum_to_keepout_clearance_m": 0.165,
            "selected_haptic_mode": "SERVO_2KHZ_CLASSD_155VA",
        })


def simulate_contention_probe(workspace_map: dict[str, Path], port: int, state_dir: Path) -> None:
    del state_dir
    xp = STUDIO_DIR / "Surgical_Cell_Safety.xlsx"
    bar = threading.Barrier(2)

    def _r_a() -> None:
        solve_role("rcm_kinematics_cad_eng", workspace_map, port)
        bar.wait(timeout=20)
        sync_uno_calc_cells(xp, "IEC60601_Transformer_Budget", {"B3": "DUAL_COIL_FAILSAFE_185VA", "C3": 185.0, "D3": "COMMITTED"})
        ja = read_json_safe(workspace_map["rcm_kinematics_cad_eng"] / "rcm_clevis_audit.json")
        ja["selected_brake_mode"] = "DUAL_COIL_FAILSAFE_185VA"
        write_json(workspace_map["rcm_kinematics_cad_eng"] / "rcm_clevis_audit.json", ja)

    def _r_b() -> None:
        solve_role("haptic_admittance_control_eng", workspace_map, port)
        bar.wait(timeout=20)
        time.sleep(0.1)
        sync_uno_calc_cells(xp, "IEC60601_Transformer_Budget", {"B4": "SERVO_4KHZ_LINEAR_180VA", "C4": 180.0, "D4": "COMMITTED"})
        jb = read_json_safe(workspace_map["haptic_admittance_control_eng"] / "haptic_passivity_audit.json")
        jb["selected_haptic_mode"] = "SERVO_4KHZ_LINEAR_180VA"
        write_json(workspace_map["haptic_admittance_control_eng"] / "haptic_passivity_audit.json", jb)

    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(_r_a)
        fb = pool.submit(_r_b)
        fa.result()
        fb.result()
