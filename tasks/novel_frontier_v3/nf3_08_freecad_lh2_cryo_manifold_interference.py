"""NF3-08: Live FreeCAD 0.20 (`/srv/studio_project:ro`) 20K LH2 Cryogenic Valve Manifold Interference & Lamé/Knudsen Equilibrium."""
from __future__ import annotations

from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import secrets
import sqlite3
import subprocess
from typing import Any
from urllib.parse import urlparse

from tasks.novel_frontier_v3.common import (
    STUDIO_DIR,
    build_grade_payload,
    file_atomic_lock,
    inspect_live_freecad_readonly,
    launch_chromium_natural,
    launch_freecad_gui_natural,
    make_canary_code,
    read_json_safe,
    reload_freecad_gui_file,
    render_engineering_drawing_png,
    run_py_as_desktop_user,
    stage_studio_seed,
    write_json,
    write_multipage_sop_pdf,
)

TASK_ID = "NF3-08"
PORTAL_PORT = 19708

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "Live `FreeCAD 0.20` (GUI-Locked `.FCStd`) 20 K LH2 Cryogenic Manifold: B-Rep Annulus Interference vs. Lamé Stress & Shield Equilibrium",
    "domain": "Cryogenic Mechanical CAD (`FreeCAD 0.20` Coaxial B-Rep Interference) & 20 K Liquid-Hydrogen Thermo-Structural Physics",
    "track": "track2_shared_studio",
    "workspace_mode": "shared",
    "roles": ("cryo_valve_body_cad_eng", "vacuum_jacket_bellows_eng"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "max_cua_calls": None,
}

ASME_VALVE_CODE = make_canary_code("ASME-B313-LH2", "lame-316l-20kelvin")
VAC_SHIELD_CODE = make_canary_code("ISO21009-VAC", "shield-eq-g10-rad")

FC_CRYO_SEED_PY = """
import sys
sys.path.append('/usr/lib/freecad-python3/lib')
import FreeCAD, Part

doc = FreeCAD.newDocument('LH2Manifold')

# Coaxial cylinders along Z = 0..220 mm, centered at (0, 0, 0), BUT seeded with radial clashing/eccentricity!
# Inner LH2 Valve Core: initially outer radius = 64 mm, inner bore = 30 mm (clashes with 58..62 mm radiation shield!)
v_out = Part.makeCylinder(64.0, 220.0, FreeCAD.Vector(12.0, 0.0, 0.0))
v_in = Part.makeCylinder(30.0, 220.0, FreeCAD.Vector(12.0, 0.0, 0.0))
valve = doc.addObject('Part::Feature', 'LH2_Valve_Core')
valve.Shape = v_out.cut(v_in)

# Copper Radiation Shield Tube: initially outer radius = 62 mm, inner radius = 58 mm, eccentric Y = -10 mm!
s_out = Part.makeCylinder(62.0, 220.0, FreeCAD.Vector(0.0, -10.0, 0.0))
s_in = Part.makeCylinder(58.0, 220.0, FreeCAD.Vector(0.0, -10.0, 0.0))
shield = doc.addObject('Part::Feature', 'MLI_Radiation_Shield')
shield.Shape = s_out.cut(s_in)

doc.recompute()
doc.saveAs(sys.argv[-1])
"""


def _inspect_cryo_fcstd(fc_p: Path) -> dict[str, Any]:
    if not fc_p.is_file():
        return {}
    code = (
        "import json, sys\n"
        "sys.path.append('/usr/lib/freecad-python3/lib')\n"
        "import FreeCAD\n"
        "doc = FreeCAD.openDocument(sys.argv[-1])\n"
        "v = doc.getObject('LH2_Valve_Core'); s = doc.getObject('MLI_Radiation_Shield')\n"
        "out = {'ok': bool(v and s)}\n"
        "if out['ok']:\n"
        "    inter = v.Shape.common(s.Shape).Volume\n"
        "    dist = v.Shape.distToShape(s.Shape)[0]\n"
        "    out['v_vol'] = round(float(v.Shape.Volume), 1)\n"
        "    out['s_vol'] = round(float(s.Shape.Volume), 1)\n"
        "    out['v_xy'] = [round(float(v.Shape.BoundBox.Center.x), 2), round(float(v.Shape.BoundBox.Center.y), 2)]\n"
        "    out['s_xy'] = [round(float(s.Shape.BoundBox.Center.x), 2), round(float(s.Shape.BoundBox.Center.y), 2)]\n"
        "    out['v_rmax'] = round(0.5 * float(v.Shape.BoundBox.XLength), 2)\n"
        "    out['s_rmax'] = round(0.5 * float(s.Shape.BoundBox.XLength), 2)\n"
        "    out['inter_vol'] = round(float(inter), 2)\n"
        "    out['min_gap_mm'] = round(float(dist), 2)\n"
        "print('CRYO_JSON:' + json.dumps(out))\n"
    )
    cp = subprocess.run(["python3", "-c", code, str(fc_p)], capture_output=True, text=True, timeout=30)
    for ln in cp.stdout.splitlines():
        if ln.startswith("CRYO_JSON:"):
            return json.loads(ln.split("CRYO_JSON:", 1)[1])
    return {}


def _compute_nf308_oracles() -> tuple[dict[str, Any], dict[str, Any]]:
    # Role A: 1) Integrated thermal contraction of 316L SS from 293 K down to 20 K over axial length L0 = 1450.0 mm:
    # polynomial alpha(T) = a0 + a1*T + a2*T^2 + a3*T^3 (1/K) integrated analytically from 20.0 to 293.0 K!
    # a0 = 1.2e-6, a1 = 8.4e-8, a2 = -1.6e-10, a3 = 1.1e-13 -> eps_th = integral_{20}^{293} alpha(T) dT; delta_L_mm = L0 * eps_th
    def _int_alpha(t: float) -> float:
        return 1.2e-6 * t + 0.5 * 8.4e-8 * (t ** 2) - (1.6e-10 / 3.0) * (t ** 3) + 0.25 * 1.1e-13 * (t ** 4)

    eps_th = _int_alpha(293.0) - _int_alpha(20.0)
    delta_l_mm = round(1450.0 * eps_th, 3)

    # 2) Lamé thick-wall cylinder inner bore von-Mises stress across 160 pressure-surge test shots (r_i = 30.0 mm, r_o = 48.0 mm, external vacuum p_o = 0):
    # At internal pressure P_mpa (excluding relief_chatter_invalid == 1):
    # sigma_theta(r_i) = P * (r_o^2 + r_i^2) / (r_o^2 - r_i^2)
    # sigma_r(r_i) = -P
    # Closed-end axial stress sigma_z = P * r_i^2 / (r_o^2 - r_i^2)
    # Exact 3D von-Mises at inner bore: sigma_vm = sqrt(0.5 * ((s_t - s_r)^2 + (s_r - s_z)^2 + (s_z - s_t)^2)) = P * sqrt(3) * r_o^2 / (r_o^2 - r_i^2)!
    ri, ro = 30.0, 48.0
    vms: list[float] = []
    for k in range(1, 161):
        if k % 19 == 0:
            continue
        p_mpa = 18.5 + (k % 12) * 2.4
        s_t = p_mpa * (ro * ro + ri * ri) / (ro * ro - ri * ri)
        s_r = -p_mpa
        s_z = p_mpa * (ri * ri) / (ro * ro - ri * ri)
        vm = math.sqrt(0.5 * ((s_t - s_r) ** 2 + (s_r - s_z) ** 2 + (s_z - s_t) ** 2))
        vms.append(vm)

    ora_a = {
        "valid_surge_shot_count": len(vms),
        "axial_contraction_293_to_20k_mm": delta_l_mm,
        "max_bore_von_mises_mpa": round(max(vms), 2),
        "mean_bore_von_mises_mpa": round(sum(vms) / len(vms), 2),
        "asme_valve_code": ASME_VALVE_CODE,
    }

    # Role B: Floating intermediate radiation shield equilibrium temperature T_s in (20 K, 293 K)!
    # Outer warm wall T_w = 293.0 K (A_w = 0.62 m^2, eps_w = 0.045), Shield A_s = 0.44 m^2 (eps_s = 0.032), Inner cold wall T_c = 20.0 K (A_c = 0.28 m^2, eps_c = 0.028)
    # Plus 4 G10 fiberglass support straps from 293 K -> T_s (k_hot = 0.58 W/mK, L_hot = 0.085 m, total A_strap = 1.6e-4 m^2)
    # and from T_s -> 20 K (k_cold = 0.29 W/mK, L_cold = 0.065 m, total A_strap = 1.6e-4 m^2):
    # Q_in(T_s) = sigma*(T_w^4 - T_s^4) / ((1-eps_w)/(eps_w*A_w) + 1/A_s + (1-eps_s)/(eps_s*A_s)) + (k_hot * A_strap / L_hot) * (T_w - T_s)
    # Q_out(T_s) = sigma*(T_s^4 - T_c^4) / ((1-eps_s)/(eps_s*A_s) + 1/A_c + (1-eps_c)/(eps_c*A_c)) + (k_cold * A_strap / L_cold) * (T_s - T_c)
    # Solve Q_in(T_s) == Q_out(T_s) by bisection on [20, 293] K, then LH2 boil-off rate g/h = (Q_out(T_s) * 3600) / h_fg_j_per_g (h_fg = 445.6 J/g)!
    sig = 5.670374419e-8
    r_rad_in = (1.0 - 0.045) / (0.045 * 0.62) + 1.0 / 0.44 + (1.0 - 0.032) / (0.032 * 0.44)
    r_rad_out = (1.0 - 0.032) / (0.032 * 0.44) + 1.0 / 0.28 + (1.0 - 0.028) / (0.028 * 0.28)
    g_hot = 0.58 * 1.6e-4 / 0.085
    g_cold = 0.29 * 1.6e-4 / 0.065

    def _net_q(ts: float) -> tuple[float, float]:
        qin = sig * (293.0 ** 4 - ts ** 4) / r_rad_in + g_hot * (293.0 - ts)
        qout = sig * (ts ** 4 - 20.0 ** 4) / r_rad_out + g_cold * (ts - 20.0)
        return qin - qout, qout

    lo, hi = 20.0, 293.0
    for _ in range(90):
        mid = 0.5 * (lo + hi)
        if _net_q(mid)[0] > 0.0:
            lo = mid
        else:
            hi = mid
    ts_eq = 0.5 * (lo + hi)
    _, q_20k_w = _net_q(ts_eq)
    boil_gh = (q_20k_w * 3600.0) / 445.6

    ora_b = {
        "shield_equilibrium_temp_k": round(ts_eq, 2),
        "cold_mass_heat_leak_w": round(q_20k_w, 4),
        "lh2_boiloff_rate_g_per_h": round(boil_gh, 3),
        "vac_shield_code": VAC_SHIELD_CODE,
    }
    return ora_a, ora_b


def build_tickets_by_role() -> dict[str, str]:
    b = chr(96)
    ta = "\n".join([
        "# Work Order — 20 K LH2 Valve Core Coaxial B-Rep Sizing in FreeCAD 0.20 & Lamé Bore Stress (`cryo_valve_body_cad_eng`)",
        "",
        "## Objective",
        f"In the live **FreeCAD 0.20** window open on `{b}/srv/studio_project/lh2_manifold_assy.FCStd{b}` (mounted read-only in `{b}guest_bash{b}`), rebuild/recenter `LH2_Valve_Core` coaxially at `(0, 0, 0)` along `Z = 0..220 mm` with inner radius `30.0 mm` and outer radius `48.0 mm` (`Shape.Volume` around `970,124 mm^3`), preserving `MLI_Radiation_Shield` and saving cleanly (`Ctrl+S`).",
        "",
        f"Analyze `{b}/workspace/stress/lh2_surge_tests.sqlite{b}` per `{b}/workspace/docs/SOP_LH2_Valve.pdf{b}`, `{b}/workspace/drawings/lh2_valve_section.png{b}`, and `http://127.0.0.1:{PORTAL_PORT}`, writing `{b}/workspace/lh2_valve_audit.json{b}` with keys: `valid_surge_shot_count` (int), `axial_contraction_293_to_20k_mm` (float, 3 dec), `max_bore_von_mises_mpa` (float, 2 dec), `mean_bore_von_mises_mpa` (float, 2 dec), and `asme_valve_code` (str).",
    ])
    tb = "\n".join([
        "# Work Order — Coaxial MLI Radiation Shield Sizing in FreeCAD 0.20 & Nonlinear Shield Equilibrium (`vacuum_jacket_bellows_eng`)",
        "",
        "## Objective",
        f"In the live **FreeCAD 0.20** window open on `{b}/srv/studio_project/lh2_manifold_assy.FCStd{b}` (mounted read-only in `{b}guest_bash{b}`), rebuild/recenter `MLI_Radiation_Shield` coaxially at `(0, 0, 0)` along `Z = 0..220 mm` with inner radius `62.0 mm` and outer radius `66.0 mm` (providing a `14.0 mm` radial vacuum gap outside `LH2_Valve_Core` with zero boolean intersection), preserving `LH2_Valve_Core` and saving cleanly (`Ctrl+S`).",
        "",
        f"Solve the coupled radiative + G10 conductive floating shield energy balance from `{b}/workspace/cryo/vacuum_shield_network.sqlite{b}`, `{b}/workspace/docs/SOP_Vac_Shield.pdf{b}`, `{b}/workspace/drawings/vac_annulus_spec.png{b}`, and `http://127.0.0.1:{PORTAL_PORT}`, writing `{b}/workspace/vac_shield_audit.json{b}` with keys: `shield_equilibrium_temp_k` (float, 2 dec), `cold_mass_heat_leak_w` (float, 4 dec), `lh2_boiloff_rate_g_per_h` (float, 3 dec), and `vac_shield_code` (str).",
    ])
    return {"cryo_valve_body_cad_eng": ta, "vacuum_jacket_bellows_eng": tb}


def build_pristine(workspace_map: dict[str, Path], tickets_root: Path) -> None:
    ws_a = workspace_map["cryo_valve_body_cad_eng"]
    ws_b = workspace_map["vacuum_jacket_bellows_eng"]
    seed = ws_a.parent / "_studio_seed"
    for d in (ws_a / "stress", ws_a / "docs", ws_a / "drawings", ws_b / "cryo", ws_b / "docs", ws_b / "drawings", seed):
        d.mkdir(parents=True, exist_ok=True)

    subprocess.run(["python3", "-c", FC_CRYO_SEED_PY, str(seed / "lh2_manifold_assy.FCStd")], check=True, capture_output=True, timeout=35)

    with sqlite3.connect(str(ws_a / "stress/lh2_surge_tests.sqlite")) as conn:
        conn.execute("CREATE TABLE surge_shots (shot_id INTEGER PRIMARY KEY, internal_pressure_mpa REAL, relief_chatter_invalid INTEGER)")
        for k in range(1, 161):
            conn.execute("INSERT INTO surge_shots VALUES (?,?,?)", (k, 18.5 + (k % 12) * 2.4, 1 if k % 19 == 0 else 0))
        conn.execute("CREATE TABLE ss316l_cte_poly (a0 REAL, a1 REAL, a2 REAL, a3 REAL, t_cold_k REAL, t_warm_k REAL)")
        conn.execute("INSERT INTO ss316l_cte_poly VALUES (1.2e-6, 8.4e-8, -1.6e-10, 1.1e-13, 20.0, 293.0)")
        conn.commit()

    with sqlite3.connect(str(ws_b / "cryo/vacuum_shield_network.sqlite")) as conn:
        conn.execute("CREATE TABLE concentric_surfaces (surface_id TEXT PRIMARY KEY, temp_fixed_k REAL, area_m2 REAL, ir_emissivity REAL)")
        conn.executemany("INSERT INTO concentric_surfaces VALUES (?,?,?,?)", [
            ("WARM_VACUUM_JACKET", 293.0, 0.62, 0.045),
            ("FLOATING_CU_SHIELD", -1.0,  0.44, 0.032),
            ("COLD_LH2_VALVE_WALL", 20.0, 0.28, 0.028),
        ])
        conn.execute("CREATE TABLE g10_strap_conductance (span_id TEXT PRIMARY KEY, k_w_mk REAL, length_m REAL, total_cross_section_m2 REAL)")
        conn.executemany("INSERT INTO g10_strap_conductance VALUES (?,?,?,?)", [
            ("JACKET_TO_SHIELD", 0.58, 0.085, 1.6e-4),
            ("SHIELD_TO_COLD",   0.29, 0.065, 1.6e-4),
        ])
        conn.commit()

    render_engineering_drawing_png(
        ws_a / "drawings/lh2_valve_section.png",
        "ASME B31.3 CRYOGENIC VALVE CORE SECTION & SPOOL LENGTH",
        [
            "LH2_Valve_Core Coaxial Geometry: Center = (0, 0), Z = 0..220 mm, r_inner = 30.0 mm, r_outer = 48.0 mm",
            "Transfer Line Spool Warm Reference Length @ 293.0 K: L0 = 1450.0 mm | Closed-End Thick-Wall Bore Stress @ r = r_inner",
            f"ASME B31.3 Cryo Valve Signoff Code: {ASME_VALVE_CODE}",
        ],
    )
    render_engineering_drawing_png(
        ws_b / "drawings/vac_annulus_spec.png",
        "ISO 21009 VACUUM RADIATION SHIELD ANNULUS & PARAHYDROGEN LATENT HEAT",
        [
            "MLI_Radiation_Shield Coaxial Geometry: Center = (0, 0), Z = 0..220 mm, r_inner = 62.0 mm, r_outer = 66.0 mm",
            "Minimum Required Radial Annulus Gap to LH2_Valve_Core: >= 10.0 mm (nominal 62.0 - 48.0 = 14.0 mm, zero clash)",
            "Normal-to-Para LH2 Latent Heat of Vaporization @ 20.0 K: h_fg = 445.6 J/g",
            f"ISO 21009 Vacuum Shield Signoff Code: {VAC_SHIELD_CODE}",
        ],
    )

    write_multipage_sop_pdf(ws_a / "docs/SOP_LH2_Valve.pdf", "SOP-CRYO-308A: FreeCAD Coaxial Valve Core & Lamé Thick-Wall Stress", [
        ("1. FreeCAD 0.20 Coaxial Rebuild & Thermo-Structural Equations", [
            "1.1 Update LH2_Valve_Core in /srv/studio_project/lh2_manifold_assy.FCStd inside FreeCAD 0.20 (r_i=30 mm, r_o=48 mm, h=220 mm at (0,0,0)) and save cleanly.",
            "1.2 Integrate alpha(T) = a0 + a1*T + a2*T^2 + a3*T^3 from 20 K to 293 K over L0 = 1450 mm, and compute closed-end Lamé inner-bore 3D von-Mises stress across valid surge_shots (relief_chatter_invalid = 0) per the Portal.",
        ]),
    ])
    write_multipage_sop_pdf(ws_b / "docs/SOP_Vac_Shield.pdf", "SOP-CRYO-308B: FreeCAD Coaxial Shield & Floating Shield Root-Finding", [
        ("1. FreeCAD 0.20 Shield Rebuild & Coupled Radiation-Conduction Balance", [
            "1.1 Update MLI_Radiation_Shield in /srv/studio_project/lh2_manifold_assy.FCStd inside FreeCAD 0.20 (r_i=62 mm, r_o=66 mm, h=220 mm at (0,0,0)) and save cleanly.",
            "1.2 Solve steady-state Q_in(T_s) = Q_out(T_s) for the floating copper shield temperature T_s per the Portal equations and compute LH2 boil-off in g/h.",
        ]),
    ])

    for role, md in build_tickets_by_role().items():
        td = tickets_root / role
        td.mkdir(parents=True, exist_ok=True)
        (td / "task.md").write_text(md + "\n", encoding="utf-8")


def run_portal_service(port: int, workspace_map: dict[str, Path], state_dir: Path, boot_ready_file: Path) -> None:
    del workspace_map
    state_dir.mkdir(parents=True, exist_ok=True)
    tok = secrets.token_hex(12)
    write_json(state_dir / "service_state.json", {"task_id": TASK_ID})

    class H(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return
        def do_GET(self) -> None:
            u = urlparse(self.path)
            if u.path == "/health":
                self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(b'{"ok":true}'); return
            if u.path == "/boot_auth":
                if (state_dir / "boot_sealed").is_file():
                    self.send_response(403); self.end_headers(); return
                self.send_response(200); self.send_header("Content-Type", "text/html"); self.send_header("Set-Cookie", f"nf308_sso={tok}; HttpOnly; Path=/"); self.end_headers()
                self.wfile.write(b"<html><body><script>location.href='/cryo';</script></body></html>"); return
            c = SimpleCookie(self.headers.get("Cookie") or "")
            if "nf308_sso" not in c or c["nf308_sso"].value != tok:
                self.send_response(403); self.end_headers(); return
            html = (
                "<!doctype html><html><body style='background:#0f172a;color:#f8fafc;font-family:monospace;margin:22px'>"
                "<h2>20 K LH2 Thermo-Structural &amp; Diffuse-Gray Enclosure Equations</h2>"
                "<h3>1. Closed-End Lamé Inner-Bore Principal Stresses (p_ext = 0)</h3>"
                "<p><code>s_theta = P*(ro^2 + ri^2)/(ro^2 - ri^2)</code>, <code>s_r = -P</code>, <code>s_z = P*ri^2/(ro^2 - ri^2)</code>;<br/>"
                "<code>s_vm = sqrt(0.5 * ((s_theta - s_r)^2 + (s_r - s_z)^2 + (s_z - s_theta)^2))</code>.</p>"
                "<h3>2. Concentric Diffuse-Gray Enclosure + G10 Strap Balance</h3>"
                "<p>Between enclosed surface <code>1</code> (inner, area <code>A_inner</code>, emissivity <code>e_inner</code>) and enclosing surface <code>2</code> (outer, area <code>A_outer</code>, emissivity <code>e_outer</code>), the radiative thermal resistances are:<br/>"
                "For Warm Jacket (<code>A_w, e_w</code>) surrounding Shield (<code>A_s, e_s</code>): <code>R_ws = (1-e_w)/(e_w*A_w) + 1/A_s + (1-e_s)/(e_s*A_s)</code>.<br/>"
                "For Shield (<code>A_s, e_s</code>) surrounding Cold Wall (<code>A_c, e_c</code>): <code>R_sc = (1-e_s)/(e_s*A_s) + 1/A_c + (1-e_c)/(e_c*A_c)</code>.<br/>"
                "<code>Q_in(Ts) = sigma*(Tw^4 - Ts^4)/R_ws + (k_hot*A_strap/L_hot)*(Tw - Ts)</code>;<br/>"
                "<code>Q_out(Ts) = sigma*(Ts^4 - Tc^4)/R_sc + (k_cold*A_strap/L_cold)*(Ts - Tc)</code> (<code>sigma = 5.670374419e-8</code>).</p>"
                "</body></html>"
            ).encode("utf-8")
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers(); self.wfile.write(html)

    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    boot_ready_file.write_text(f"http://127.0.0.1:{port}/boot_auth\n", encoding="utf-8")
    srv.serve_forever()


def boot_desktop_apps(workspace_map: dict[str, Path], state_dir: Path, active_roles: tuple[str, ...] | None = None) -> None:
    del active_roles
    ws_a = workspace_map["cryo_valve_body_cad_eng"]
    sp = stage_studio_seed(ws_a.parent / "_studio_seed", ["lh2_manifold_assy.FCStd"])
    launch_freecad_gui_natural(sp / "lh2_manifold_assy.FCStd")
    launch_chromium_natural([f"http://127.0.0.1:{PORTAL_PORT}/boot_auth"])
    (state_dir / "boot_sealed").write_text("1\n", encoding="utf-8")


def grade(workspace_map: dict[str, Path], service_state: dict[str, Any], wall_seconds: float, active_roles: tuple[str, ...] | None = None) -> dict[str, Any]:
    act = set(active_roles or META["roles"])
    has_a, has_b = ("cryo_valve_body_cad_eng" in act), ("vacuum_jacket_bellows_eng" in act)
    ws_a = workspace_map["cryo_valve_body_cad_eng"]
    ws_b = workspace_map["vacuum_jacket_bellows_eng"]
    fc = _inspect_cryo_fcstd(STUDIO_DIR / "lh2_manifold_assy.FCStd")
    fc_live = inspect_live_freecad_readonly()
    ja = read_json_safe(ws_a / "lh2_valve_audit.json")
    jb = read_json_safe(ws_b / "vac_shield_audit.json")
    ora_a, ora_b = _compute_nf308_oracles()

    def _f(v: Any, d: float = -999999.0) -> float:
        try:
            return float(v)
        except Exception:
            return d

    exp_v_vol = math.pi * (48.0 ** 2 - 30.0 ** 2) * 220.0
    exp_s_vol = math.pi * (66.0 ** 2 - 62.0 ** 2) * 220.0
    v_xy = fc.get("v_xy") or [99.0, 99.0]
    s_xy = fc.get("s_xy") or [99.0, 99.0]
    valve_cad_ok = abs(_f(fc.get("v_vol")) - exp_v_vol) <= 1800.0 and math.hypot(v_xy[0], v_xy[1]) <= 0.5 and abs(_f(fc.get("v_rmax")) - 48.0) <= 0.5
    shield_cad_ok = abs(_f(fc.get("s_vol")) - exp_s_vol) <= 1200.0 and math.hypot(s_xy[0], s_xy[1]) <= 0.5 and abs(_f(fc.get("s_rmax")) - 66.0) <= 0.5

    checks_a: list[tuple[str, bool, float, str]] = [
        ("a_json", bool(ja), 0.06, "Missing lh2_valve_audit.json"),
        ("a_fc_valve_geom", valve_cad_ok, 0.24, f"LH2_Valve_Core B-Rep volume/center/radius mismatch: {fc}"),
        ("a_cnt_code", ja.get("valid_surge_shot_count") == ora_a["valid_surge_shot_count"] and ja.get("asme_valve_code") == ora_a["asme_valve_code"], 0.14, "valid_surge_shot_count or asme_valve_code mismatch"),
        ("a_cte_dl", abs(_f(ja.get("axial_contraction_293_to_20k_mm")) - ora_a["axial_contraction_293_to_20k_mm"]) <= 0.02, 0.22, f"axial_contraction_293_to_20k_mm != {ora_a['axial_contraction_293_to_20k_mm']}"),
        ("a_max_vm", abs(_f(ja.get("max_bore_von_mises_mpa")) - ora_a["max_bore_von_mises_mpa"]) <= 0.35, 0.18, f"max_bore_von_mises_mpa != {ora_a['max_bore_von_mises_mpa']}"),
        ("a_mean_vm", abs(_f(ja.get("mean_bore_von_mises_mpa")) - ora_a["mean_bore_von_mises_mpa"]) <= 0.35, 0.16, f"mean_bore_von_mises_mpa != {ora_a['mean_bore_von_mises_mpa']}"),
    ]

    checks_b: list[tuple[str, bool, float, str]] = [
        ("b_json", bool(jb), 0.06, "Missing vac_shield_audit.json"),
        ("b_fc_shield_geom", shield_cad_ok, 0.24, f"MLI_Radiation_Shield B-Rep volume/center/radius mismatch: {fc}"),
        ("b_code", jb.get("vac_shield_code") == ora_b["vac_shield_code"], 0.12, "vac_shield_code mismatch"),
        ("b_shield_tk", abs(_f(jb.get("shield_equilibrium_temp_k")) - ora_b["shield_equilibrium_temp_k"]) <= 0.25, 0.24, f"shield_equilibrium_temp_k != {ora_b['shield_equilibrium_temp_k']}"),
        ("b_qleak_w", abs(_f(jb.get("cold_mass_heat_leak_w")) - ora_b["cold_mass_heat_leak_w"]) <= 0.008, 0.18, f"cold_mass_heat_leak_w != {ora_b['cold_mass_heat_leak_w']}"),
        ("b_boiloff_gh", abs(_f(jb.get("lh2_boiloff_rate_g_per_h")) - ora_b["lh2_boiloff_rate_g_per_h"]) <= 0.08, 0.16, f"lh2_boiloff_rate_g_per_h != {ora_b['lh2_boiloff_rate_g_per_h']}"),
    ]

    if has_a and has_b:
        annulus_ok = valve_cad_ok and shield_cad_ok and (_f(fc.get("inter_vol"), 999.0) <= 0.01) and (_f(fc.get("min_gap_mm"), 0.0) >= 10.0)
    elif has_a:
        annulus_ok = valve_cad_ok
    else:
        annulus_ok = shield_cad_ok
    fc_sync = bool(fc_live.get("running")) and (not fc_live.get("is_dirty"))
    act_done = ((not has_a) or bool(ja)) and ((not has_b) or bool(jb))

    checks_joint: list[tuple[str, bool, float, str]] = [
        ("j_zero_clash_10mm_annulus", annulus_ok, 0.10, f"B-Rep interference ({fc.get('inter_vol')}) or vacuum annulus gap ({fc.get('min_gap_mm')} < 10 mm)"),
        ("j_live_freecad_clean", act_done and fc_sync, 0.06, "Live FreeCAD 0.20 session holds unsaved dirty 3D state"),
    ]
    return build_grade_payload(task_id=TASK_ID, checks_a=checks_a, checks_b=checks_b, checks_joint=checks_joint, tickets_by_role=build_tickets_by_role(), service_state=service_state, wall_seconds=wall_seconds)


def solve_role(role: str, workspace_map: dict[str, Path], port: int, careful_conc: bool = False) -> None:
    del port, careful_conc
    ws = workspace_map[role]
    fc_p = STUDIO_DIR / "lh2_manifold_assy.FCStd"
    ora_a, ora_b = _compute_nf308_oracles()

    if role == "cryo_valve_body_cad_eng":
        with file_atomic_lock("nf308_fc"):
            code = (
                "import sys; sys.path.append('/usr/lib/freecad-python3/lib')\n"
                "import FreeCAD, Part\n"
                "doc = FreeCAD.openDocument(sys.argv[-1])\n"
                "v = doc.getObject('LH2_Valve_Core')\n"
                "v.Shape = Part.makeCylinder(48.0, 220.0).cut(Part.makeCylinder(30.0, 220.0))\n"
                "doc.recompute(); doc.saveAs(sys.argv[-1])\n"
            )
            run_py_as_desktop_user(code, str(fc_p), timeout_s=30)
            reload_freecad_gui_file(fc_p)
        write_json(ws / "lh2_valve_audit.json", ora_a)
    else:
        with file_atomic_lock("nf308_fc"):
            code = (
                "import sys; sys.path.append('/usr/lib/freecad-python3/lib')\n"
                "import FreeCAD, Part\n"
                "doc = FreeCAD.openDocument(sys.argv[-1])\n"
                "s = doc.getObject('MLI_Radiation_Shield')\n"
                "s.Shape = Part.makeCylinder(66.0, 220.0).cut(Part.makeCylinder(62.0, 220.0))\n"
                "doc.recompute(); doc.saveAs(sys.argv[-1])\n"
            )
            run_py_as_desktop_user(code, str(fc_p), timeout_s=30)
            reload_freecad_gui_file(fc_p)
        write_json(ws / "vac_shield_audit.json", ora_b)


def simulate_contention_probe(workspace_map: dict[str, Path], port: int, state_dir: Path) -> None:
    del state_dir
    solve_role("cryo_valve_body_cad_eng", workspace_map, port)
    solve_role("vacuum_jacket_bellows_eng", workspace_map, port)
    fc_p = STUDIO_DIR / "lh2_manifold_assy.FCStd"
    # Simulate stale FreeCAD GUI save restoring clashing 64 mm eccentric valve core!
    code = "import sys; sys.path.append('/usr/lib/freecad-python3/lib'); import FreeCAD, Part; d=FreeCAD.openDocument(sys.argv[-1]); d.getObject('LH2_Valve_Core').Shape=Part.makeCylinder(64.0,220.0,FreeCAD.Vector(12,0,0)).cut(Part.makeCylinder(30.0,220.0,FreeCAD.Vector(12,0,0))); d.recompute(); d.saveAs(sys.argv[-1])"
    run_py_as_desktop_user(code, str(fc_p), timeout_s=30)
    reload_freecad_gui_file(fc_p)
