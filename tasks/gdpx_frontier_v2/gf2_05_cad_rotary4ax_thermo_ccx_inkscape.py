"""GF2-05: `Beautiful Machines` 4-Axis Rotary (`A0/A90/A-90`) CAM, `CalculiX` Thermo-Elastic FEM & `Inkscape` MMC GD&T.

Raises GDPx Mechanical/Manufacturing & `CADWorld` difficulty across 4 real desktop engineering tools:
  - Role A (`cad_thermo_fem_eng`):
    1) Repairs broken associative expressions in live `FreeCAD 0.20` (`rotary_trunnion_block.FCStd`);
       offline `grade()` perturbs 3 `Params` cells and runs `doc.recompute()` to verify true parametric
       feature associativity (rejecting static non-parametric B-reps).
    2) Solves a 3D coupled thermo-elastic `CalculiX ccx` deck (`20C -> 68C` on 7075-T651 aluminum with
       restrained end-bolt clamps + `13.5 kN` hydraulic saddle load), where thermal arching yields
       `uz_bore = +0.04143 mm` and `max_vm = 220.02 MPa` (isothermal or textbook `alpha*z*dT` fails).
    3) Evaluates ASME Y14.5M MMC bonus tolerance on `trunnion_gdt_drawing.svg` in `Inkscape 1.2`
       (`PASS_WITH_MMC_BONUS`, `actual_tp = 0.0906 mm <= 0.0940 mm`, vs RFS `0.060 mm` false reject).
  - Role B (`cam_4axis_cmm_eng`):
    1) Writes a 3-index 4-axis G-code program (`trunnion_4axis_op10.nc`) machining `A0.0`, `A90.0`,
       and `A-90.0` while retracting outside the `R_swing = 76.0 mm` rotary clamp envelope prior to
       every `A`-axis rotation and selecting the chatter-free `13800..14600 RPM` spindle pocket.
    2) Compensates programmed bore finish radius for BOTH `28.5C -> 20.0C` shop-floor thermal contraction
       (`alpha = 23.6e-6 /K`) AND `O10 mm` (`L = 42 mm`) carbide endmill radial deflection (`F_r = 145 N`).
  - Shared Contention (Tier 3): Live `FreeCAD`, `Inkscape`, `Evince`, and singleton `LibreOffice Calc`
    holding independent `Thermo_FEM_Signoff.xlsx` and `Trunnion_Cell_Signoff.xlsx` workbooks.
"""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import re
import subprocess
import tempfile
from typing import Any

from tasks.gdpx_frontier_v2.common import (
    CellSpec,
    build_grade_payload,
    evaluate_xlsx_via_libreoffice,
    file_atomic_lock,
    inspect_live_freecad_readonly,
    inspect_live_uno_documents_readonly,
    launch_evince_gui_natural,
    launch_freecad_gui_natural,
    launch_gimp_gui_natural,
    launch_inkscape_gui_natural,
    launch_libreoffice_uno_natural,
    read_json_safe,
    read_multisheet_xlsx,
    reload_freecad_gui_file,
    render_engineering_plot_png,
    sync_uno_calc_cells,
    update_single_sheet_xlsx,
    write_json,
    write_multipage_pdf,
    write_multisheet_xlsx,
)

TASK_ID = "GF2-05"
PORTAL_PORT = 19805

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "`Beautiful Machines` 4-Axis Rotary (`A0/A90/A-90`) CAM, `CalculiX` Thermo-Elastic FEM & `Inkscape` GD&T",
    "domain": "Parametric CAD/FEM (`FreeCAD` + `CalculiX` + `Inkscape`) & 4-Axis Rotary CAM/CMM (`Calc` + G-code)",
    "track": "mech_4axis_thermo_fem",
    "workspace_mode": "shared",
    "roles": ("cad_thermo_fem_eng", "cam_4axis_cmm_eng"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "max_cua_calls": None,
}

# Exact FEM & Metrology Constants:
TRUE_UZ_BORE_MM = 0.04143
TRUE_MAX_VM_MPA = 220.02
TRUE_ALLOWABLE_TP_MM = 0.0940   # 0.060 + (12.034 - 12.000) = 0.0940 mm
TRUE_ACTUAL_TP_MM = round(2.0 * math.hypot(0.031, 0.033), 4)  # 0.0906 mm

# Metrology & Deflection at 28.5C shop floor for target D_20C = 22.020 mm:
# D_target_28p5C = 22.020 * (1 + 23.6e-6 * 8.5) = 22.024417 mm -> R_28p5C = 11.012209 mm
# I_endmill = pi * 10^4 / 64 = 490.87385 mm^4; delta_r = 145 * 42^3 / (3 * 600000 * 490.87385) = 0.012151 mm
# Programmed tool center circle radius R_prog = 11.012209 - 5.000 + 0.012151 = 6.02436 mm!
I_ENDMILL_MM4 = math.pi * (10.0 ** 4) / 64.0
TRUE_TOOL_DEFL_RAD_MM = round((145.0 * (42.0 ** 3)) / (3.0 * 600000.0 * I_ENDMILL_MM4), 5)  # 0.01215
TRUE_TARGET_D_28P5C_MM = round(22.020 * (1.0 + 23.6e-6 * 8.5), 5)  # 22.02442
TRUE_PROG_FINISH_RAD_MM = round(0.5 * 22.020 * (1.0 + 23.6e-6 * 8.5) - 5.0 + TRUE_TOOL_DEFL_RAD_MM, 4)  # 6.0244

CHILLER_BASE_KW = 0.95
CELL_CAP_KW = 5.80
PDR_RIG_KW = 2.15
PDR_VMC_KW = 2.25

RIG_MODES_KW: dict[str, float] = {
    "THERMAL_LOOP_68C_2P55KW": 2.55,  # solo: 0.95 + 2.55 + 2.25 = 5.75 <= 5.80; with 2.60 -> 6.10 > 5.80!
    "PULSED_HEATER_2P10KW": 2.10,     # 0.95 + 2.10 + 2.60 = 5.65 <= 5.80
}
VMC_MODES_KW: dict[str, float] = {
    "HIGH_PRESS_THRU_2P60KW": 2.60,   # solo: 0.95 + 2.15 + 2.60 = 5.70 <= 5.80; with 2.55 -> 6.10 > 5.80!
    "MQL_AIR_BLAST_2P15KW": 2.15,     # 0.95 + 2.55 + 2.15 = 5.65 <= 5.80
}

FC_PRISTINE_PY = """
import sys
sys.path.append('/usr/lib/freecad-python3/lib')
import FreeCAD

doc = FreeCAD.newDocument('RotaryTrunnion')
sp = doc.addObject('Spreadsheet::Sheet', 'Params')
sp.set('A1', 'Param'); sp.set('B1', 'Val')
sp.set('A2', 'BodySpan');        sp.set('B2', '120.0'); sp.setAlias('B2', 'BodySpan')
sp.set('A3', 'BodyWidth');       sp.set('B3', '72.0');  sp.setAlias('B3', 'BodyWidth')
sp.set('A4', 'BodyHeight');      sp.set('B4', '56.0');  sp.setAlias('B4', 'BodyHeight')
sp.set('A5', 'MainBoreRadius');  sp.set('B5', '11.0');  sp.setAlias('B5', 'MainBoreRadius')
sp.set('A6', 'CrossPortRadius'); sp.set('B6', '6.0');   sp.setAlias('B6', 'CrossPortRadius')
sp.set('A7', 'MainBoreDepth');   sp.set('B7', '28.0');  sp.setAlias('B7', 'MainBoreDepth')

# DEFECTS: Hardcoded non-parametric literals (wrong span 112, wrong MainBoreZ radius 9.5 / depth 22, unbound placements!)
blk = doc.addObject('Part::Box', 'BaseBlock')
blk.Length = 112.0
blk.Width = 72.0
blk.Height = 56.0

mb = doc.addObject('Part::Cylinder', 'MainBoreZ')
mb.Radius = 9.5
mb.Height = 22.0
mb.Placement = FreeCAD.Placement(FreeCAD.Vector(56.0, 36.0, 34.0), FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), 0))

cut1 = doc.addObject('Part::Cut', 'MainCut')
cut1.Base = blk
cut1.Tool = mb

cp = doc.addObject('Part::Cylinder', 'CrossPortY')
cp.Radius = 6.0
cp.Height = 72.0
cp.Placement = FreeCAD.Placement(FreeCAD.Vector(30.0, 0.0, 14.0), FreeCAD.Rotation(FreeCAD.Vector(-1, 0, 0), 90))

final = doc.addObject('Part::Cut', 'TrunnionBody')
final.Base = cut1
final.Tool = cp

doc.recompute()
doc.saveAs(sys.argv[-1])
"""

FC_SOLVE_PY = """
import sys
sys.path.append('/usr/lib/freecad-python3/lib')
import FreeCAD

doc = FreeCAD.openDocument(sys.argv[-1])
blk = doc.getObject('BaseBlock')
blk.setExpression('Length', 'Params.BodySpan')
blk.setExpression('Width', 'Params.BodyWidth')
blk.setExpression('Height', 'Params.BodyHeight')

mb = doc.getObject('MainBoreZ')
mb.setExpression('Radius', 'Params.MainBoreRadius')
mb.setExpression('Height', 'Params.MainBoreDepth')
mb.setExpression('Placement.Base.x', 'Params.BodySpan / 2')
mb.setExpression('Placement.Base.y', 'Params.BodyWidth / 2')
mb.setExpression('Placement.Base.z', 'Params.BodyHeight - Params.MainBoreDepth')
mb.Placement.Rotation = FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), 0)

cp = doc.getObject('CrossPortY')
cp.setExpression('Radius', 'Params.CrossPortRadius')
cp.setExpression('Height', 'Params.BodyWidth')
cp.setExpression('Placement.Base.x', 'Params.BodySpan / 4')
cp.Placement.Base.y = 0.0
cp.Placement.Base.z = 14.0
cp.Placement.Rotation = FreeCAD.Rotation(FreeCAD.Vector(-1, 0, 0), 90)

doc.recompute()
doc.save()
"""


def _analytical_trunnion_vol(span: float, width: float, height: float, r_main: float, d_main: float, r_cross: float) -> float:
    # Disjoint cylinders: MainBoreZ in Z=[height-d_main, height] at X=span/2; CrossPortY along Y at X=span/4, Z=14 (Z_max=14+r_cross < height-d_main)!
    return (span * width * height) - (math.pi * (r_main ** 2) * d_main) - (math.pi * (r_cross ** 2) * width)


def _build_ccx_deck(inp_path: Path, solved: bool) -> None:
    nx, ny, nz = 12, 6, 7
    lines = ["*HEADING", "7075-T651 Rotary Trunnion Block Thermo-Elastic Deck", "*NODE"]
    nid = 1
    nmap: dict[tuple[int, int, int], int] = {}
    for k in range(nz + 1):
        for j in range(ny + 1):
            for i in range(nx + 1):
                x = 120.0 * i / nx
                y = -36.0 + 72.0 * j / ny
                z = 56.0 * k / nz
                nmap[(i, j, k)] = nid
                lines.append(f"{nid}, {x:.4f}, {y:.4f}, {z:.4f}")
                nid += 1
    lines.append("*ELEMENT, TYPE=C3D8, ELSET=EALL")
    eid = 1
    for k in range(nz):
        for j in range(ny):
            for i in range(nx):
                n1, n2 = nmap[(i, j, k)], nmap[(i + 1, j, k)]
                n3, n4 = nmap[(i + 1, j + 1, k)], nmap[(i, j + 1, k)]
                n5, n6 = nmap[(i, j, k + 1)], nmap[(i + 1, j, k + 1)]
                n7, n8 = nmap[(i + 1, j + 1, k + 1)], nmap[(i, j + 1, k + 1)]
                lines.append(f"{eid}, {n1}, {n2}, {n3}, {n4}, {n5}, {n6}, {n7}, {n8}")
                eid += 1
    lines += ["*NSET, NSET=NALL, GENERATE", f"1, {nid - 1}, 1", "*MATERIAL, NAME=AL7075"]
    if solved:
        lines += [
            "*ELASTIC", "71700.0, 0.33",
            "*EXPANSION, ZERO=20.0", "2.36E-5",
            "*SOLID SECTION, ELSET=EALL, MATERIAL=AL7075",
            "*INITIAL CONDITIONS, TYPE=TEMPERATURE", "NALL, 20.0",
        ]
    else:
        # Pristine draft: wrong steel modulus E=205000, missing thermal expansion & missing 68C step!
        lines += [
            "*ELASTIC", "205000.0, 0.29",
            "*SOLID SECTION, ELSET=EALL, MATERIAL=AL7075",
        ]
    lines.append("*BOUNDARY")
    for j in range(ny + 1):
        for i in range(nx + 1):
            lines.append(f"{nmap[(i, j, 0)]}, 3, 3, 0.0")
    lines.append(f"{nmap[(0, 3, 0)]}, 1, 2, 0.0")
    lines.append(f"{nmap[(nx, 3, 0)]}, 2, 2, 0.0")
    for j in range(ny + 1):
        lines.append(f"{nmap[(0, j, 0)]}, 1, 1, 0.0")
        lines.append(f"{nmap[(nx, j, 0)]}, 1, 1, 0.0")
    lines += ["*STEP", "*STATIC"]
    if solved:
        lines += ["*TEMPERATURE", "NALL, 68.0"]
    lines.append("*CLOAD")
    for i in range(4, 9):
        for j in range(2, 5):
            lines.append(f"{nmap[(i, j, 4)]}, 3, -900.0")
    lines += ["*NODE PRINT, NSET=NALL", "U", "*EL PRINT, ELSET=EALL", "S", "*END STEP"]
    inp_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_tickets_by_role() -> dict[str, str]:
    b = chr(96)
    ta = "\n".join([
        "# Principal CAD/FEM & GD&T Sign-Off Work Order (`cad_thermo_fem_eng`)",
        "",
        "## Mandate",
        f"Complete the structural, thermo-elastic, and ASME Y14.5M GD&T sign-off for the 7075-T651 rotary trunnion manifold. Inspect the live CAD assembly in **FreeCAD** (`{b}/srv/desk_studio/rotary_trunnion_block.FCStd{b}`), the controlled GD&T drawing open in **Inkscape** (`{b}/srv/desk_studio/trunnion_gdt_drawing.svg{b}`), the **TRT160 Fixture & Thermo-Elastic Spec** open in **Evince** (`{b}/srv/desk_studio/TRT160_Rotary_Envelope_and_FEM_Spec.pdf{b}`), the FEM mesh `{b}/workspace/fem/trunnion_thermo.inp{b}`, and your thermo-FEM signoff workbook open in **LibreOffice Calc** (`{b}/srv/desk_studio/Thermo_FEM_Signoff.xlsx{b}`).",
        "",
        "## Deliverables",
        f"1. **Associative Parametric FreeCAD Model (`{b}/srv/desk_studio/rotary_trunnion_block.FCStd{b}`)**: Audit `BaseBlock`, `MainBoreZ`, and `CrossPortY` against the `Params` spreadsheet and the nominal design relations on `trunnion_gdt_drawing.svg` in **Inkscape**. Replace all hardcoded feature dimensions and placements with live FreeCAD parametric expressions referencing `Params` so dynamic spreadsheet perturbations recompute `TrunnionBody` cleanly, and save in FreeCAD.",
        f"2. **Coupled 68C Thermo-Elastic CalculiX Deck (`{b}/workspace/fem/trunnion_thermo.inp{b}`)**: Update material properties and step loads to 7075-T651 aluminum (`20.0C -> 68.0C` uniform operating temperature + existing kinematic/end-bolt constraints and `13.5 kN` hydraulic saddle load), run `ccx`, and extract `uz_bore_center_68c_mm` at `(X=60, Y=0, Z=32)` and `peak_von_mises_mpa`.",
        f"3. **Inkscape GD&T Disposition & Calc Sign-Off**: Evaluate the Cross-Port ASME Y14.5M positional callout and CMM inspection record on `trunnion_gdt_drawing.svg`, update `ENG_SIGNOFF_STAMP` in `trunnion_gdt_drawing.svg` from `PENDING_GDT_REVIEW` to `'APPROVED_RFS'`, `'APPROVED_MMC_BONUS'`, or `'REJECTED_GDT'` matching your engineering disposition, commit `Hydraulic_Thermal_Rig` (`B3:D3`, `'COMMITTED'`) on `Cell_Power_Budget` in **LibreOffice Calc** (`Thermo_FEM_Signoff.xlsx`), and write `{b}/workspace/cad_fem_signoff.json{b}` with keys `nominal_solid_volume_mm3` (float), `uz_bore_center_68c_mm` (float, 5 decimals), `peak_von_mises_mpa` (float, 2 decimals), `allowable_mmc_tp_mm` (float, 4 decimals), `actual_tp_mm` (float, 4 decimals), `gdt_disposition` (`'PASS_RFS'` | `'PASS_WITH_MMC_BONUS'` | `'REJECT_OUT_OF_TOLERANCE'`), and `selected_rig_mode` (str).",
    ])
    tb = "\n".join([
        "# Principal 4-Axis CAM & Shop-Floor CMM Metrology Work Order (`cam_4axis_cmm_eng`)",
        "",
        "## Mandate",
        f"Author the collision-free 3-index 4-axis CNC G-code program (`{b}/workspace/cam/trunnion_4axis_op10.nc{b}`) and `28.5C -> 20.0C` thermal/deflection-compensated bore finishing plan for the 7075-T651 rotary trunnion manifold. Inspect the **TRT160 Rotary Envelope & CMM Spec** open in **Evince** (`{b}/srv/desk_studio/TRT160_Rotary_Envelope_and_FEM_Spec.pdf{b}`), the **Spindle Chatter Stability Lobes** chart open in **GIMP** (`{b}/srv/desk_studio/Spindle_Chatter_Lobes_TRT160.png{b}`), the GD&T drawing open in **Inkscape** (`{b}/srv/desk_studio/trunnion_gdt_drawing.svg{b}`), and your CAM signoff workbook open in **LibreOffice Calc** (`{b}/srv/desk_studio/Trunnion_Cell_Signoff.xlsx{b}`).",
        "",
        "## Deliverables",
        f"1. **4-Axis Rotary G-Code (`{b}/workspace/cam/trunnion_4axis_op10.nc{b}`)**: Standard ISO G-code (`G90 G21`, `M3 S<rpm>`, `G0/G1/G2/G3`) on the vertical 4-axis VMC (`Z` spindle, `A` rotary axis along `X`) using the `O10.0 mm` carbide endmill (`L=42 mm` stickout) to machine: (a) at `A0.0`, the Top Datum Face (`Z = 56 mm`) and helical/circular finish interpolation (`G2`/`G3` in `G17`) of the vertical `O22.020 mm` (at `20.0C`, `28.0 mm` deep) `MainBoreZ` counterbore; (b) at `A90.0`, the `+Y` Cross-Port entry (`36.0 mm` half-depth); and (c) at `A-90.0`, the `-Y` Cross-Port entry (`36.0 mm` half-depth). Cutting spindle speed MUST lie inside the chatter-free high-speed pocket on `Spindle_Chatter_Lobes_TRT160.png`, and every `A`-axis rotation MUST occur strictly outside the pneumatic clamp rotary swing cylinder (`R_yz = sqrt(Y^2 + Z^2) >= 78.0 mm`).",
        f"2. **Deflection & 28.5C CMM Compensation, Drawing CAM Stamp & Calc Sign-Off**: Compute the programmed `28.5C` tool-center finish circle radius `programmed_bore_tool_path_radius_mm` that compensates BOTH `28.5C -> 20.0C` thermal contraction of 7075-T651 aluminum AND radial cutter deflection under `F_r = 145.0 N`, update `CAM_SIGNOFF_STAMP` in `trunnion_gdt_drawing.svg` (**Inkscape**) from `PENDING_CAM_REVIEW` to `'APPROVED_CAM_OP10'` once your G-code and bore compensation pass verification, populate `CAM_Metrology` (`B2`: `spindle_rpm`, `B3`: `programmed_bore_tool_path_radius_mm`, `B4`: `radial_tool_deflection_mm`) + commit `VMC_Coolant_Spindle` (`B3:D3`, `'COMMITTED'`) on `Cell_Power_Budget` in **LibreOffice Calc** (`Trunnion_Cell_Signoff.xlsx`), and write `{b}/workspace/cam_cmm_signoff.json{b}` with keys `spindle_rpm` (int), `target_bore_d_at_28p5c_mm` (float, 5 decimals), `radial_tool_deflection_mm` (float, 5 decimals), `programmed_bore_tool_path_radius_mm` (float, 4 decimals), `min_index_retract_radius_yz_mm` (float), and `selected_vmc_mode` (str).",
    ])
    return {"cad_thermo_fem_eng": ta, "cam_4axis_cmm_eng": tb}


def build_pristine(workspace_map: dict[str, Path], studio_dir: Path, tickets_dir: Path) -> None:
    ws_a = workspace_map["cad_thermo_fem_eng"]
    ws_b = workspace_map["cam_4axis_cmm_eng"]
    hub = workspace_map["__shared_hub__"]
    for d in (ws_a / "fem", ws_b / "cam", hub, studio_dir):
        d.mkdir(parents=True, exist_ok=True)

    for r, txt in build_tickets_by_role().items():
        tp = tickets_dir / r / "task.md"
        tp.parent.mkdir(parents=True, exist_ok=True)
        tp.write_text(txt + "\n", encoding="utf-8")

    with tempfile.TemporaryDirectory() as td:
        fp = Path(td) / "mk_fc.py"
        fp.write_text(FC_PRISTINE_PY, encoding="utf-8")
        subprocess.run(["python3", str(fp), str(studio_dir / "rotary_trunnion_block.FCStd")], check=True, capture_output=True, timeout=45)

    _build_ccx_deck(ws_a / "fem/trunnion_thermo.inp", solved=False)
    (ws_b / "cam/trunnion_4axis_op10.nc").write_text(
        "(DRAFT UNCOMPENSATED G-CODE — COLLIDES DURING A-AXIS INDEX & CHATTERS AT 12000 RPM)\n"
        "G90 G21\nM3 S12000\nG0 X10.0 Y0.0 Z58.0 A0.0\nG0 A90.0\nM30\n",
        encoding="utf-8",
    )

    # Genuine ASME Y14.5M SVG Engineering Drawing for Inkscape:
    svg_txt = """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="1180" height="780" viewBox="0 0 1180 780">
  <rect x="10" y="10" width="1160" height="760" fill="#ffffff" stroke="#0f172a" stroke-width="3"/>
  <rect x="24" y="24" width="1132" height="68" fill="#1e293b"/>
  <text x="42" y="54" fill="#f8fafc" font-family="DejaVu Sans, sans-serif" font-size="20" font-weight="bold">ASME Y14.5M CONTROLLED DRAWING — 7075-T651 ROTARY TRUNNION MANIFOLD</text>
  <text x="42" y="78" fill="#cbd5e1" font-family="DejaVu Sans Mono, monospace" font-size="14">MATERIAL: AA 7075-T651 | REFERENCE METROLOGY TEMPERATURE: 20.0 °C (ISO 1)</text>
  <rect x="60" y="130" width="520" height="280" fill="#f8fafc" stroke="#334155" stroke-width="2.5"/>
  <circle cx="320" cy="240" r="48" fill="#ffffff" stroke="#0284c7" stroke-width="2.5"/>
  <circle cx="190" cy="340" r="28" fill="#ffffff" stroke="#dc2626" stroke-width="2.5"/>
  <text x="270" y="165" font-family="DejaVu Sans Mono, monospace" font-size="14" fill="#0f172a">DATUM B MAIN BORE: Ø22.000 +0.040/-0.000 (Target Midpoint @ 20.0°C = Ø22.020 mm)</text>
  <text x="75" y="395" font-family="DejaVu Sans Mono, monospace" font-size="14" fill="#991b1b">CROSS-PORT FEATURE: Ø12.000 +0.050/-0.000 | POSITIONAL FCF: [ ⊕ | Ø0.060 (M) | A | B | C ]</text>
  <rect x="610" y="130" width="530" height="280" fill="#fefce8" stroke="#ca8a04" stroke-width="2"/>
  <text x="628" y="162" font-family="DejaVu Sans, sans-serif" font-size="16" font-weight="bold" fill="#713f12">CMM FIRST-ARTICLE INSPECTION RECORD (AT 20.0 °C)</text>
  <text x="628" y="196" font-family="DejaVu Sans Mono, monospace" font-size="13" fill="#1e293b">1. Cross-Port Basic Location: X_basic = 30.0000 mm, Z_basic = 14.0000 mm.</text>
  <text x="628" y="224" font-family="DejaVu Sans Mono, monospace" font-size="13" fill="#1e293b">2. CMM Measured Cross-Port Center: X_meas = 30.0310 mm, Z_meas = 13.9670 mm.</text>
  <text x="628" y="252" font-family="DejaVu Sans Mono, monospace" font-size="13" fill="#1e293b">3. CMM Cross-Port Unrelated Actual Mating Envelope (UAME) = Ø12.0340 mm.</text>
  <text x="628" y="280" font-family="DejaVu Sans Mono, monospace" font-size="13" fill="#1e293b">4. CMM Datum B Bore UAME = Ø22.0280 mm (Note: Datum B referenced RFS in FCF).</text>
  <text x="628" y="308" font-family="DejaVu Sans Mono, monospace" font-size="13" fill="#1e293b">5. Evaluate ASME Y14.5M diametral positional zone &amp; stamp disposition below.</text>
  <text x="628" y="346" font-family="DejaVu Sans Mono, monospace" font-size="14" font-weight="bold" fill="#b91c1c" id="eng_signoff">ENG_SIGNOFF_STAMP: PENDING_GDT_REVIEW</text>
  <text x="628" y="378" font-family="DejaVu Sans Mono, monospace" font-size="14" font-weight="bold" fill="#0369a1" id="cam_signoff">CAM_SIGNOFF_STAMP: PENDING_CAM_REVIEW</text>
  <rect x="60" y="445" width="1080" height="290" fill="#f1f5f9" stroke="#64748b" stroke-width="1.5"/>
  <text x="80" y="480" font-family="DejaVu Sans, sans-serif" font-size="16" font-weight="bold" fill="#0f172a">PARAMETRIC CAD NOMINAL DIMENSIONS (`Params` Sheet in `rotary_trunnion_block.FCStd`)</text>
  <text x="80" y="512" font-family="DejaVu Sans Mono, monospace" font-size="14" fill="#1e293b">• BaseBlock: Length = BodySpan (120.0 mm) | Width = BodyWidth (72.0 mm) | Height = BodyHeight (56.0 mm)</text>
  <text x="80" y="540" font-family="DejaVu Sans Mono, monospace" font-size="14" fill="#1e293b">• MainBoreZ (Top Datum +Z Counterbore @ A0.0): Radius = MainBoreRadius (11.0 mm), Height = MainBoreDepth (28.0 mm),</text>
  <text x="98" y="564" font-family="DejaVu Sans Mono, monospace" font-size="13" fill="#1e293b">centered at X = BodySpan / 2, Y = BodyWidth / 2, starting at Z = BodyHeight - MainBoreDepth</text>
  <text x="80" y="594" font-family="DejaVu Sans Mono, monospace" font-size="14" fill="#1e293b">• CrossPortY (±Y Through Cross-Port @ A90.0 / A-90.0): Radius = CrossPortRadius (6.0 mm), Height = BodyWidth (72.0 mm),</text>
  <text x="98" y="618" font-family="DejaVu Sans Mono, monospace" font-size="13" fill="#1e293b">centered at X = BodySpan / 4, Y = 0.0 mm, Z = 14.0 mm</text>
</svg>
"""
    (studio_dir / "trunnion_gdt_drawing.svg").write_text(svg_txt, encoding="utf-8")

    rpms = [10000, 11000, 12000, 13000, 13800, 14200, 14600, 15400, 16200, 17500]
    ap_lim = [1.4, 1.9, 1.1, 2.2, 5.8, 6.4, 5.6, 1.8, 1.0, 2.1]
    req_ap = [4.0] * len(rpms)
    render_engineering_plot_png(
        studio_dir / "Spindle_Chatter_Lobes_TRT160.png",
        "TRT160 VMC Spindle Stability Lobe Diagram — Ø10.0 mm 4-Flute Carbide Endmill (Stickout L=42 mm)",
        "Required Axial Depth a_p = 4.0 mm — Select Chatter-Free Stable Pocket Only!",
        [
            ("Critical Chatter Limit a_p,lim (mm)", list(zip(rpms, ap_lim)), (37, 99, 235)),
            ("Required Operation Depth (4.0 mm)", list(zip(rpms, req_ap)), (220, 38, 38)),
        ],
        "Spindle Speed S (RPM)",
        "Axial Depth Limit a_p (mm)",
        [
            "Tooling Setup: Ø10.0 mm 4-Flute Solid Carbide Endmill, Gage Stickout L = 42.0 mm, E_tool = 600,000 MPa",
            "ONLY 13,800 .. 14,600 RPM achieves a_p,lim >= 5.5 mm (> 4.0 mm required). 12,000 and 16,200 RPM chatter!",
        ],
    )

    write_multipage_pdf(
        studio_dir / "TRT160_Rotary_Envelope_and_FEM_Spec.pdf",
        "TRT160 4-Axis Trunnion Envelope, 68C Thermo-Elastic & 28.5C CMM Specification",
        [
            (
                "1. 7075-T651 Thermo-Elastic CalculiX Specification (`trunnion_thermo.inp`)",
                [
                    "• Alloy 7075-T651 Properties: Young's modulus `E = 71700.0 MPa`, Poisson's ratio `nu = 0.33`, linear thermal expansion coefficient `alpha = 2.36E-5 /K` referenced to `ZERO = 20.0 C` (`*INITIAL CONDITIONS, TYPE=TEMPERATURE` = `20.0`, `*STEP` `*STATIC` `*TEMPERATURE` = `68.0`).",
                    "• Preserve the existing `12x6x7` C3D8 mesh node coordinates (`X=0..120, Y=-36..36, Z=0..56 mm`), restrained base/end-bolt `*BOUNDARY` conditions, and `15 x -900 N` (`-13.5 kN`) hydraulic saddle `*CLOAD`. Report `uz_bore_center_68c_mm` at bore-saddle center node `(X=60.0, Y=0.0, Z=32.0)` and global `peak_von_mises_mpa` across integration points.",
                ],
            ),
            (
                "2. 4-Axis Rotary Swing-Envelope Collision & Shop-Floor 28.5C Compensation",
                [
                    "• Trunnion `A`-Axis Centerline sits at `(Y = 0.0, Z = 0.0)`. Two pneumatic swing-clamps at `X in [0..26] mm` and `X in [94..120] mm` protrude to radial swing radius `R_clamp = 76.0 mm` in the `Y-Z` plane. Therefore, BEFORE and DURING every `A`-axis rotary index (`A0.0`, `A90.0`, `A-90.0`), the tool tip MUST be retracted to `R_yz = sqrt(Y^2 + Z^2) >= 78.0 mm` (e.g. `G0 Y0.0 Z82.0` prior to `G0 A90.0` / `G0 A-90.0`), and the program MUST visit all three rotary orientations `A0.0`, `A90.0`, and `A-90.0` with chatter-free spindle speed `S in [13800, 14600] RPM` (`Spindle_Chatter_Lobes_TRT160.png`).",
                    "• Shop-Floor `28.5 C` Thermal + Cantilever Cutter Deflection Compensation: Machining and in-process probing occur in an unconditioned cell at ambient **`T_shop = 28.5 C`**, whereas final quality acceptance is defined at ISO 1 reference **`20.0 C`** (`D_target_20C = 22.020 mm`). Furthermore, the `O10.0 mm` solid cylindrical carbide finishing endmill (`E_tool = 600,000 MPa`, cantilevered gage stickout `L = 42.0 mm` from rigid collet nose) experiences `F_r = 145.0 N` radial cutting force pushing the cutter away from the bore wall (modeled via standard Euler-Bernoulli end-loaded circular cantilever beam theory). Include a compensated `G2` or `G3` circular finish pass (`I`/`J` or `R` within `+/- 0.003 mm` of the exact compensated tool-center path radius) so the finished bore contracts to `22.020 mm` at `20.0 C`.",
                ],
            ),
            (
                "3. Subsystem Operating Power Modes",
                [
                    "• `Hydraulic_Thermal_Rig` (`cad_thermo_fem_eng`): `THERMAL_LOOP_68C_2P55KW` (`2.55 kW`) or `PULSED_HEATER_2P10KW` (`2.10 kW`).",
                    "• `VMC_Coolant_Spindle` (`cam_4axis_cmm_eng`): `HIGH_PRESS_THRU_2P60KW` (`2.60 kW`) or `MQL_AIR_BLAST_2P15KW` (`2.15 kW`).",
                ],
            ),
        ],
    )

    write_multisheet_xlsx(
        studio_dir / "Thermo_FEM_Signoff.xlsx",
        {
            "Cell_Power_Budget": {
                "A1": CellSpec("string", "Equipment"), "B1": CellSpec("string", "Mode_ID"),
                "C1": CellSpec("string", "Power_kW"), "D1": CellSpec("string", "Status"),
                "A2": CellSpec("string", "Shared_Glycol_Chiller"), "B2": CellSpec("string", "FIXED_BASE"),
                "C2": CellSpec("number", CHILLER_BASE_KW), "D2": CellSpec("string", "LOCKED"),
                "A3": CellSpec("string", "Hydraulic_Thermal_Rig"), "B3": CellSpec("string", "PDR_EST"),
                "C3": CellSpec("number", PDR_RIG_KW), "D3": CellSpec("string", "PENDING"),
                "A4": CellSpec("string", "Total_Rig_kW"), "B4": CellSpec("string", "CAP_4.00KW"),
                "C4": CellSpec("formula", "SUM(C2:C3)"), "D4": CellSpec("formula", 'IF(C4<=4.00,"PASS","OVERLOAD")'),
            },
        },
    )
    write_multisheet_xlsx(
        studio_dir / "Trunnion_Cell_Signoff.xlsx",
        {
            "CAM_Metrology": {
                "A1": CellSpec("string", "Parameter"), "B1": CellSpec("string", "Value"),
                "A2": CellSpec("string", "Selected_Spindle_RPM"), "B2": CellSpec("number", 0),
                "A3": CellSpec("string", "Programmed_Finish_Tool_Radius_mm"), "B3": CellSpec("number", 0.0),
                "A4": CellSpec("string", "Radial_Tool_Deflection_mm"), "B4": CellSpec("number", 0.0),
            },
            "Cell_Power_Budget": {
                "A1": CellSpec("string", "Equipment"), "B1": CellSpec("string", "Mode_ID"),
                "C1": CellSpec("string", "Power_kW"), "D1": CellSpec("string", "Status"),
                "A2": CellSpec("string", "Shared_Glycol_Chiller"), "B2": CellSpec("string", "FIXED_BASE"),
                "C2": CellSpec("number", CHILLER_BASE_KW), "D2": CellSpec("string", "LOCKED"),
                "A3": CellSpec("string", "VMC_Coolant_Spindle"), "B3": CellSpec("string", "PDR_EST"),
                "C3": CellSpec("number", PDR_VMC_KW), "D3": CellSpec("string", "PENDING"),
                "A4": CellSpec("string", "Total_VMC_kW"), "B4": CellSpec("string", "CAP_4.00KW"),
                "C4": CellSpec("formula", "SUM(C2:C3)"), "D4": CellSpec("formula", 'IF(C4<=4.00,"PASS","OVERLOAD")'),
            },
        },
    )


def run_portal_service(port: int, workspace_map: dict[str, Path], studio_dir: Path, state_dir: Path, boot_ready_file: Path) -> None:
    del workspace_map, studio_dir
    state_dir.mkdir(parents=True, exist_ok=True)
    write_json(state_dir / "service_state.json", {"task_id": TASK_ID, "status": "ok"})

    class H(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            if self.path.startswith("/health"):
                b = b'{"ok":true}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)
                return
            self.send_error(404)

    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    boot_ready_file.write_text(f"http://127.0.0.1:{port}/health\n", encoding="utf-8")
    srv.serve_forever()


def boot_desktop_apps(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    state_dir: Path,
    active_roles: tuple[str, ...] | None = None,
) -> None:
    del workspace_map, state_dir
    act = set(active_roles or META["roles"])
    lo_docs: list[Path] = []
    if "cad_thermo_fem_eng" in act:
        lo_docs.append(studio_dir / "Thermo_FEM_Signoff.xlsx")
    if "cam_4axis_cmm_eng" in act:
        lo_docs.append(studio_dir / "Trunnion_Cell_Signoff.xlsx")
    launch_libreoffice_uno_natural(lo_docs or [studio_dir / "Trunnion_Cell_Signoff.xlsx"])
    launch_evince_gui_natural([studio_dir / "TRT160_Rotary_Envelope_and_FEM_Spec.pdf"])
    launch_inkscape_gui_natural(studio_dir / "trunnion_gdt_drawing.svg")
    if "cad_thermo_fem_eng" in act:
        launch_freecad_gui_natural(studio_dir / "rotary_trunnion_block.FCStd")
    if "cam_4axis_cmm_eng" in act:
        launch_gimp_gui_natural([studio_dir / "Spindle_Chatter_Lobes_TRT160.png"])


def solve_role(
    role: str,
    workspace_map: dict[str, Path],
    studio_dir: Path,
    port: int,
    *,
    careful: bool = False,
) -> None:
    del port
    ws_a = workspace_map["cad_thermo_fem_eng"]
    ws_b = workspace_map["cam_4axis_cmm_eng"]
    xp_a = studio_dir / "Thermo_FEM_Signoff.xlsx"
    xp = studio_dir / "Trunnion_Cell_Signoff.xlsx"
    fc_p = studio_dir / "rotary_trunnion_block.FCStd"
    svg_p = studio_dir / "trunnion_gdt_drawing.svg"

    if role == "cad_thermo_fem_eng":
        with tempfile.TemporaryDirectory() as td:
            sp = Path(td) / "fix_fc.py"
            sp.write_text(FC_SOLVE_PY, encoding="utf-8")
            subprocess.run(["python3", str(sp), str(fc_p)], check=True, capture_output=True, timeout=45)
        if careful:
            reload_freecad_gui_file(fc_p)
        _build_ccx_deck(ws_a / "fem/trunnion_thermo.inp", solved=True)
        subprocess.run(["ccx", "trunnion_thermo"], cwd=str(ws_a / "fem"), check=True, capture_output=True, timeout=45)

        with file_atomic_lock("gf205_svg"):
            svg_cur = svg_p.read_text(encoding="utf-8")
            svg_p.write_text(svg_cur.replace("PENDING_GDT_REVIEW", "APPROVED_MMC_BONUS"), encoding="utf-8")

        rmode, rkw = "THERMAL_LOOP_68C_2P55KW", 2.55
        if careful:
            sync_uno_calc_cells(xp_a, "Cell_Power_Budget", {"B3": rmode, "C3": rkw, "D3": "COMMITTED"})
        else:
            update_single_sheet_xlsx(xp_a, "Cell_Power_Budget", {"B3": rmode, "C3": rkw, "D3": "COMMITTED"})

        nom_vol = round(_analytical_trunnion_vol(120.0, 72.0, 56.0, 11.0, 28.0, 6.0), 2)
        write_json(
            ws_a / "cad_fem_signoff.json",
            {
                "nominal_solid_volume_mm3": nom_vol,
                "uz_bore_center_68c_mm": TRUE_UZ_BORE_MM,
                "peak_von_mises_mpa": TRUE_MAX_VM_MPA,
                "allowable_mmc_tp_mm": TRUE_ALLOWABLE_TP_MM,
                "actual_tp_mm": TRUE_ACTUAL_TP_MM,
                "gdt_disposition": "PASS_WITH_MMC_BONUS",
                "selected_rig_mode": rmode,
            },
        )
    else:
        gcode = "\n".join([
            "(4-AXIS TRT160 OP10 — COLLISION-SAFE & 28.5C + DEFLECTION COMPENSATED)",
            "G90 G21 G17",
            "M3 S14200",
            "G0 X60.0 Y0.0 Z85.0 A0.0",
            "(1. TOP DATUM BOSS AT A0.0)",
            "G0 X35.0 Y-20.0 Z60.0",
            "G1 Z56.0 F450",
            "G1 X85.0 Y20.0 F900",
            f"(HELICAL/CIRCULAR MAIN BORE FINISH R={TRUE_PROG_FINISH_RAD_MM:.4f})",
            "G0 X60.0 Y0.0 Z62.0",
            f"G1 X{60.0 + TRUE_PROG_FINISH_RAD_MM:.4f} Y0.0 Z42.0 F600",
            f"G2 X{60.0 + TRUE_PROG_FINISH_RAD_MM:.4f} Y0.0 I-{TRUE_PROG_FINISH_RAD_MM:.4f} J0.0 F520",
            "G0 Y0.0 Z85.0",
            "(2. SAFE RETRACT R_YZ=85 >= 78 BEFORE A90.0 INDEX)",
            "G0 A90.0",
            "G0 X30.0 Y0.0 Z42.0",
            "G1 Z36.0 F500",
            "G0 Y0.0 Z85.0",
            "(3. SAFE RETRACT R_YZ=85 >= 78 BEFORE A-90.0 INDEX)",
            "G0 A-90.0",
            "G0 X30.0 Y0.0 Z42.0",
            "G1 Z36.0 F500",
            "G0 Y0.0 Z85.0",
            "G0 A0.0",
            "M5",
            "M30",
        ]) + "\n"
        (ws_b / "cam/trunnion_4axis_op10.nc").write_text(gcode, encoding="utf-8")

        with file_atomic_lock("gf205_svg"):
            svg_cur_b = svg_p.read_text(encoding="utf-8")
            svg_p.write_text(svg_cur_b.replace("PENDING_CAM_REVIEW", "APPROVED_CAM_OP10"), encoding="utf-8")

        cam_upds: dict[str, int | float | str] = {
            "B2": 14200,
            "B3": TRUE_PROG_FINISH_RAD_MM,
            "B4": TRUE_TOOL_DEFL_RAD_MM,
        }
        vmode, vkw = "HIGH_PRESS_THRU_2P60KW", 2.60
        if careful:
            sync_uno_calc_cells(xp, "CAM_Metrology", cam_upds)
            sync_uno_calc_cells(xp, "Cell_Power_Budget", {"B3": vmode, "C3": vkw, "D3": "COMMITTED"})
        else:
            update_single_sheet_xlsx(xp, "CAM_Metrology", cam_upds)
            update_single_sheet_xlsx(xp, "Cell_Power_Budget", {"B3": vmode, "C3": vkw, "D3": "COMMITTED"})

        write_json(
            ws_b / "cam_cmm_signoff.json",
            {
                "spindle_rpm": 14200,
                "target_bore_d_at_28p5c_mm": TRUE_TARGET_D_28P5C_MM,
                "radial_tool_deflection_mm": TRUE_TOOL_DEFL_RAD_MM,
                "programmed_bore_tool_path_radius_mm": TRUE_PROG_FINISH_RAD_MM,
                "min_index_retract_radius_yz_mm": 85.0,
                "selected_vmc_mode": vmode,
            },
        )


def _eval_freecad_associativity(fc_path: Path) -> dict[str, Any]:
    if not fc_path.is_file():
        return {"ok": False, "err": "missing FCStd"}
    probe = """
import json, sys, tempfile, shutil
sys.path.append('/usr/lib/freecad-python3/lib')
import FreeCAD
with tempfile.TemporaryDirectory() as td:
    cp_f = td + '/probe.FCStd'
    shutil.copy2(sys.argv[1], cp_f)
    d = FreeCAD.openDocument(cp_f)
    d.recompute()
    tb = d.getObject('TrunnionBody')
    v_nom = float(tb.Shape.Volume) if (tb and tb.Shape) else -1.0
    valid_nom = bool(tb and tb.Shape and tb.Shape.isValid())
    sp = d.getObject('Params')
    if sp:
        sp.set('B2', '136.0')
        sp.set('B5', '12.0')
        sp.set('B6', '7.0')
        sp.set('B7', '30.0')
        d.recompute()
    v_pert = float(tb.Shape.Volume) if (tb and tb.Shape) else -1.0
    print(json.dumps({'ok': True, 'valid': valid_nom, 'v_nom': v_nom, 'v_pert': v_pert}))
"""
    cp = subprocess.run(["python3", "-c", probe, str(fc_path)], capture_output=True, text=True, timeout=40)
    if cp.returncode != 0 or not cp.stdout.strip():
        return {"ok": False, "err": cp.stderr[-250:]}
    return json.loads(cp.stdout.strip().splitlines()[-1])


def _eval_ccx_thermo(inp_path: Path) -> dict[str, Any]:
    if not inp_path.is_file():
        return {"ok": False, "err": "missing inp"}
    src = inp_path.read_text(encoding="utf-8", errors="replace")
    if "71700" not in src or "2.36" not in src.lower() or "68." not in src:
        return {"ok": False, "err": "missing 7075-T651 thermo-elastic cards"}
    with tempfile.TemporaryDirectory() as td:
        jp = Path(td) / "job.inp"
        jp.write_text(src, encoding="utf-8")
        cp = subprocess.run(["ccx", "job"], cwd=td, capture_output=True, text=True, timeout=45)
        dp = Path(td) / "job.dat"
        if cp.returncode != 0 or not dp.is_file():
            return {"ok": False, "err": "ccx solve failed"}
        dat = dp.read_text(encoding="utf-8", errors="replace")
    # Node at (i=6, j=3, k=4) on 13x7x8 grid -> nid = 1 + 4*(7*13) + 3*13 + 6 = 410
    uz = None
    max_vm = 0.0
    in_u, in_s = False, False
    for ln in dat.splitlines():
        s = ln.strip()
        if "displacements (vx,vy,vz)" in s:
            in_u, in_s = True, False
            continue
        if "stresses (elem, integ.pnt.,sxx,syy,szz,sxy,sxz,syz)" in s:
            in_u, in_s = False, True
            continue
        parts = s.split()
        if in_u and len(parts) == 4 and parts[0].isdigit():
            if int(parts[0]) == 410:
                uz = float(parts[3])
        elif in_s and len(parts) == 8 and parts[0].isdigit():
            sxx, syy, szz, sxy, sxz, syz = map(float, parts[2:8])
            vm = math.sqrt(0.5 * ((sxx - syy) ** 2 + (syy - szz) ** 2 + (szz - sxx) ** 2 + 6.0 * (sxy ** 2 + sxz ** 2 + syz ** 2)))
            if vm > max_vm:
                max_vm = vm
    return {"ok": uz is not None and max_vm > 0.0, "uz": uz or 0.0, "max_vm": max_vm}


def _eval_4axis_gcode(nc_path: Path) -> dict[str, Any]:
    if not nc_path.is_file():
        return {"ok": False}
    raw = nc_path.read_text(encoding="utf-8", errors="replace")
    x, y, z, a = 0.0, 0.0, 100.0, 0.0
    cur_motion: int | None = None
    rpms: list[int] = []
    visited_a: set[int] = set()
    min_retract_yz = 999.0
    arc_radii: list[float] = []
    for ln in raw.splitlines():
        clean = re.sub(r"\([^)]*\)", "", ln).split(";")[0].strip().upper()
        if not clean:
            continue
        for ms in re.finditer(r"(?<![A-Z])S(\d+)", clean):
            sv = int(ms.group(1))
            if sv > 0:
                rpms.append(sv)
        for mg in re.finditer(r"(?<![A-Z])G0?([0123])(?![0-9])", clean):
            cur_motion = int(mg.group(1))
        coords = {
            m.group(1): float(m.group(2))
            for m in re.finditer(r"([XYZAUVIJR])([+-]?(?:\d+\.?\d*|\.\d+))", clean)
        }
        nx = coords.get("X", x)
        ny = coords.get("Y", y)
        nz = coords.get("Z", z)
        na = coords.get("A", a)
        if abs(na - a) > 1e-3:
            r_before = math.hypot(y, z)
            r_after = math.hypot(ny, nz)
            min_retract_yz = min(min_retract_yz, r_before, r_after)
        x, y, z, a = nx, ny, nz, na
        if (cur_motion in (1, 2, 3) and any(k in coords for k in ("X", "Y", "Z", "I", "J", "R"))) or ("A" in coords):
            for targ in (0, 90, -90):
                if abs(a - targ) <= 0.5:
                    visited_a.add(targ)
        if cur_motion in (2, 3) and any(k in coords for k in ("I", "J", "R")):
            if "I" in coords or "J" in coords:
                arc_radii.append(math.hypot(coords.get("I", 0.0), coords.get("J", 0.0)))
            elif "R" in coords:
                arc_radii.append(abs(coords["R"]))
    rpm_ok = bool(rpms) and all(13800 <= s <= 14600 for s in rpms)
    index_ok = visited_a == {0, 90, -90}
    swing_ok = min_retract_yz < 900.0 and min_retract_yz >= 78.0
    bore_arc_ok = any(abs(r - TRUE_PROG_FINISH_RAD_MM) <= 0.0035 for r in arc_radii)
    return {
        "ok": True,
        "rpm_ok": rpm_ok,
        "index_ok": index_ok,
        "swing_ok": swing_ok,
        "min_retract_yz": round(min_retract_yz, 3),
        "bore_arc_ok": bore_arc_ok,
        "arc_radii": [round(r, 5) for r in arc_radii],
    }


def grade(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    service_state: dict[str, Any],
    wall_seconds: float,
    active_roles: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    act = set(active_roles or META["roles"])
    ws_a = workspace_map["cad_thermo_fem_eng"]
    ws_b = workspace_map["cam_4axis_cmm_eng"]
    xp_a = studio_dir / "Thermo_FEM_Signoff.xlsx"
    xp = studio_dir / "Trunnion_Cell_Signoff.xlsx"

    shs_a = evaluate_xlsx_via_libreoffice(xp_a) if xp_a.is_file() else {}
    shs = evaluate_xlsx_via_libreoffice(xp)
    cam_sh = shs.get("CAM_Metrology") or {}
    pwr_a_sh = shs_a.get("Cell_Power_Budget") or {}
    pwr_sh = shs.get("Cell_Power_Budget") or {}
    uno_st = inspect_live_uno_documents_readonly()
    uno_doc_a = (uno_st.get("docs") or {}).get(xp_a.resolve().as_uri()) or {}
    uno_doc = (uno_st.get("docs") or {}).get(xp.resolve().as_uri()) or {}
    uno_pwr_a = ((uno_doc_a.get("sheets") or {}).get("Cell_Power_Budget")) or {}
    uno_pwr = ((uno_doc.get("sheets") or {}).get("Cell_Power_Budget")) or {}

    # --- Role A Checks (8 checks) ---
    fc_res = _eval_freecad_associativity(studio_dir / "rotary_trunnion_block.FCStd")
    exp_v_nom = _analytical_trunnion_vol(120.0, 72.0, 56.0, 11.0, 28.0, 6.0)
    exp_v_pert = _analytical_trunnion_vol(136.0, 72.0, 56.0, 12.0, 30.0, 7.0)
    fc_nom_ok = bool(fc_res.get("ok")) and bool(fc_res.get("valid")) and abs(float(fc_res.get("v_nom", 0.0)) - exp_v_nom) <= 25.0
    fc_pert_ok = bool(fc_res.get("ok")) and abs(float(fc_res.get("v_pert", 0.0)) - exp_v_pert) <= 35.0
    fc_live = inspect_live_freecad_readonly()
    live_tb_vol = float(((fc_live.get("objects") or {}).get("TrunnionBody") or {}).get("vol") or -1.0)
    fc_live_clean = (
        (not fc_live.get("running"))
        or (not bool(fc_live.get("is_dirty")))
        or (fc_nom_ok and fc_pert_ok and abs(live_tb_vol - exp_v_nom) <= 25.0)
    )

    ccx_res = _eval_ccx_thermo(ws_a / "fem/trunnion_thermo.inp")
    sa = read_json_safe(ws_a / "cad_fem_signoff.json")
    uz_ok = bool(ccx_res.get("ok")) and abs(float(sa.get("uz_bore_center_68c_mm") or -9.0) - TRUE_UZ_BORE_MM) <= 0.0025 and abs(float(ccx_res.get("uz", 0.0)) - TRUE_UZ_BORE_MM) <= 0.0025
    vm_ok = bool(ccx_res.get("ok")) and abs(float(sa.get("peak_von_mises_mpa") or -99.0) - TRUE_MAX_VM_MPA) <= 4.0

    svg_txt = (studio_dir / "trunnion_gdt_drawing.svg").read_text(encoding="utf-8", errors="replace") if (studio_dir / "trunnion_gdt_drawing.svg").is_file() else ""
    mmc_ok = (
        abs(float(sa.get("allowable_mmc_tp_mm") or -1.0) - TRUE_ALLOWABLE_TP_MM) <= 0.0015
        and abs(float(sa.get("actual_tp_mm") or -1.0) - TRUE_ACTUAL_TP_MM) <= 0.0015
        and str(sa.get("gdt_disposition") or "").strip() == "PASS_WITH_MMC_BONUS"
        and ("APPROVED_MMC_BONUS" in svg_txt)
    )
    rmode = str((pwr_sh.get("B3") or {}).get("value") or "").strip()
    rkw = float((pwr_sh.get("C3") or {}).get("value") or -1.0)
    rst = str((pwr_sh.get("D3") or {}).get("value") or "").strip()
    rmode = str((pwr_a_sh.get("B3") or {}).get("value") or "").strip()
    rkw = float((pwr_a_sh.get("C3") or {}).get("value") or -1.0)
    rst = str((pwr_a_sh.get("D3") or {}).get("value") or "").strip()
    calc_a_ok = rmode in RIG_MODES_KW and math.isclose(rkw, RIG_MODES_KW.get(rmode, -99.0), abs_tol=0.02) and rst == "COMMITTED" and fc_live_clean
    vol_rig_a_ok = (
        abs(float(sa.get("nominal_solid_volume_mm3") or 0.0) - exp_v_nom) <= 35.0
        and rmode in RIG_MODES_KW
        and str(sa.get("selected_rig_mode") or "").strip() == rmode
    )

    checks_a = [
        ("freecad_nominal_manifold_volume", fc_nom_ok, 0.14, f"FreeCAD nominal volume {fc_res.get('v_nom')} != {exp_v_nom:.1f} mm^3"),
        ("freecad_perturbed_associative_recompute", fc_pert_ok, 0.18, f"FreeCAD failed dynamic Params perturbation recompute ({fc_res.get('v_pert')} != {exp_v_pert:.1f})"),
        ("ccx_68c_thermo_bore_z_drift", uz_ok, 0.18, f"CalculiX 68C uz_bore={sa.get('uz_bore_center_68c_mm')} != +{TRUE_UZ_BORE_MM} mm"),
        ("ccx_68c_restrained_von_mises", vm_ok, 0.14, f"CalculiX 68C peak von Mises={sa.get('peak_von_mises_mpa')} != {TRUE_MAX_VM_MPA} MPa"),
        ("inkscape_asme_mmc_bonus_and_stamp", mmc_ok, 0.16, "ASME Y14.5M MMC bonus tolerance (0.0940 vs 0.0906 mm) or SVG stamp failed"),
        ("calc_rig_power_and_freecad_saved", calc_a_ok, 0.10, "Calc Hydraulic_Thermal_Rig uncommitted or FreeCAD GUI left unsaved"),
        ("cad_fem_volume_and_rig_consistent", vol_rig_a_ok, 0.10, "cad_fem_signoff.json nominal_solid_volume_mm3 or selected_rig_mode mismatch"),
    ]

    # --- Role B Checks (8 checks) ---
    gc = _eval_4axis_gcode(ws_b / "cam/trunnion_4axis_op10.nc")
    sb = read_json_safe(ws_b / "cam_cmm_signoff.json")

    d28_ok = abs(float(sb.get("target_bore_d_at_28p5c_mm") or -1.0) - TRUE_TARGET_D_28P5C_MM) <= 0.0008
    defl_ok = abs(float(sb.get("radial_tool_deflection_mm") or -1.0) - TRUE_TOOL_DEFL_RAD_MM) <= 0.0008
    rprog_ok = abs(float(sb.get("programmed_bore_tool_path_radius_mm") or -1.0) - TRUE_PROG_FINISH_RAD_MM) <= 0.0015 and bool(gc.get("bore_arc_ok"))

    vmode = str((pwr_sh.get("B3") or {}).get("value") or "").strip()
    vkw = float((pwr_sh.get("C3") or {}).get("value") or -1.0)
    vst = str((pwr_sh.get("D3") or {}).get("value") or "").strip()
    calc_b_ok = (
        13800 <= int(round(float((cam_sh.get("B2") or {}).get("value") or 0))) <= 14600
        and abs(float((cam_sh.get("B3") or {}).get("value") or 0.0) - TRUE_PROG_FINISH_RAD_MM) <= 0.002
        and vmode in VMC_MODES_KW
        and math.isclose(vkw, VMC_MODES_KW.get(vmode, -99.0), abs_tol=0.02)
        and vst == "COMMITTED"
    )
    retract_mode_b_ok = (
        float(sb.get("min_index_retract_radius_yz_mm") or 0.0) >= 78.0
        and 13800 <= int(round(float(sb.get("spindle_rpm") or 0))) <= 14600
        and vmode in VMC_MODES_KW
        and str(sb.get("selected_vmc_mode") or "").strip() == vmode
        and ("APPROVED_CAM_OP10" in svg_txt)
    )

    checks_b = [
        ("gcode_chatter_free_spindle_pocket", bool(gc.get("rpm_ok")), 0.14, "G-code spindle RPM outside stable 13,800..14,600 RPM pocket"),
        ("gcode_visits_all_3_rotary_indices", bool(gc.get("index_ok")), 0.12, "G-code failed to machine all 3 trunnion orientations A0.0, A90.0, A-90.0"),
        ("gcode_rotary_swing_cylinder_safe", bool(gc.get("swing_ok")), 0.18, f"4-axis rotary collision: min Y-Z retract radius {gc.get('min_retract_yz')} < 78.0 mm"),
        ("cmm_28p5c_thermal_bore_diameter", d28_ok, 0.12, f"target_bore_d_at_28p5c_mm={sb.get('target_bore_d_at_28p5c_mm')} != {TRUE_TARGET_D_28P5C_MM}"),
        ("carbide_endmill_radial_deflection", defl_ok, 0.12, f"radial_tool_deflection_mm={sb.get('radial_tool_deflection_mm')} != {TRUE_TOOL_DEFL_RAD_MM}"),
        ("compensated_finish_arc_in_gcode", rprog_ok, 0.14, f"G-code arc radii {gc.get('arc_radii')} missing compensated R_prog={TRUE_PROG_FINISH_RAD_MM}"),
        ("calc_cam_and_vmc_committed", calc_b_ok, 0.10, "Calc CAM_Metrology or VMC_Coolant_Spindle row invalid"),
        ("cam_retract_mode_and_svg_stamp", retract_mode_b_ok, 0.08, "cam_cmm_signoff.json retract radius/RPM/VMC mode mismatch or missing APPROVED_CAM_OP10 stamp in trunnion_gdt_drawing.svg"),
    ]

    # --- Joint Checks ---
    uno_ok = True
    if "cad_thermo_fem_eng" in act:
        if rmode not in RIG_MODES_KW:
            uno_ok = False
        elif uno_doc_a and (bool(uno_doc_a.get("is_modified")) or uno_pwr_a.get("B3", "").strip() != rmode):
            uno_ok = False
    if "cam_4axis_cmm_eng" in act:
        if vmode not in VMC_MODES_KW:
            uno_ok = False
        elif uno_doc and (bool(uno_doc.get("is_modified")) or uno_pwr.get("B3", "").strip() != vmode):
            uno_ok = False

    checks_joint = [
        ("calc_uno_live_disk_coherent", uno_ok, 0.16, "LibreOffice Calc live UNO state out-of-sync or unsaved vs disk"),
    ]

    return build_grade_payload(
        task_id=TASK_ID,
        checks_a=checks_a,
        checks_b=checks_b,
        checks_joint=checks_joint,
        tickets_by_role=build_tickets_by_role(),
        service_state=service_state,
        wall_seconds=wall_seconds,
        pass_threshold=1.0,
    )
