"""DE-01: Computational Structural Biology — `PyMOL 2.5` + `Jalview 2.11` + `AutoDock Vina` + `DB Browser`.

Shared structural biology & medicinal chemistry workstation on `/srv/studio_project/egfr_mig6_complex.pdb`:
  - Role A (`medchem_allosteric_docking_lead`):
    1) Inspects vertebrate ErbB alignment in `Jalview` (`/srv/desk_vault/erbb_ortholog_alignment.fa`) and
       3D complex in `PyMOL` (`/srv/studio_project/egfr_mig6_complex.pdb`) to retain the invariant catalytic
       bridging water `HOH 401` (`Chain A`), strip crystallographic buffer artifacts (`GOL 501`, `SO4 502`,
       bulk `HOH 503..507`), and rotate clashed `PHE 856` out of the allosteric pocket (`x_cz >= 16.5 A`),
       saving `/srv/studio_project/egfr_mig6_complex.pdb` via `PyMOL`.
    2) Prepares receptor & 5 candidate allosteric ligands (`EAD01..EAD05`) with `OpenBabel` and runs real
       `AutoDock Vina` (`vina`) docking, saving the winning docked pose `/workspace/docking/best_lead_pose.pdbqt`
       and computing Cheng-Prusoff `Ki`, Ligand Efficiency (`LE`), and Lipophilic Ligand Efficiency (`LLE`).
  - Role B (`biophysics_interface_mutagenesis_lead`):
    1) Inspects `Jalview` `MIG6` peptide conservation + `PyMOL` `Chain A:Chain B` dimer interface and mutates
       `Chain B` residue `354` from defective `ALA` to `ARG` in live `PyMOL`, positioning guanidinium `NH1/NH2`
       into a `[2.65, 3.35] A` salt bridge with `Chain A GLU 931` (`OE1/OE2`) with zero steric clashes (`>= 2.35 A`),
       saving `/srv/studio_project/egfr_mig6_complex.pdb`.
    2) Audits raw ITC calorimetry runs in `DB Browser` (`/srv/desk_vault/itc_calorimetry.sqlite`), excluding
       `AIR_BUBBLE_SPIKE` injections and subtracting buffer dilution heat to solve 1:1 nonlinear Wiseman
       binding thermodynamics (`Kd_nm`, `delta_H_kcal_mol`, `delta_G_kcal_mol`, `minus_T_delta_S_kcal_mol`).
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
import time
from typing import Any

from tasks.domain_expansion_v1.common import (
    STUDIO_DIR,
    VAULT_DIR,
    build_grade_payload,
    file_atomic_lock,
    inspect_live_x11_window_titles_readonly,
    launch_jalview_gui_natural,
    launch_pymol_gui_natural,
    launch_sqlitebrowser_natural,
    make_canary_code,
    read_json_safe,
    run_py_as_desktop_user,
    stage_studio_seed,
    stage_vault_seed,
    write_json,
    write_multipage_sop_pdf,
)

TASK_ID = "DE-01"
PORTAL_PORT = 19901

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "`PyMOL 2.5` + `Jalview` + `AutoDock Vina`: EGFR C797S Allosteric Pocket Lead Docking vs. MIG6 Peptide Salt-Bridge Mutagenesis & ITC",
    "domain": "Computational Life Sciences (`PyMOL` + `Jalview` + `AutoDock Vina` + `OpenBabel` + `DB Browser`)",
    "domain_cluster": "life_sciences",
    "track": "struct_bio_docking_mutagenesis",
    "workspace_mode": "isolated",
    "roles": ("medchem_allosteric_docking_lead", "biophysics_interface_mutagenesis_lead"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "max_cua_calls": None,
}

ORTHOLOG_MOTIF_CODE = make_canary_code("ERBB-MSA", "k745-hoh401-r354")
ITC_CAL_CODE = make_canary_code("ITC-VP200", "wiseman-298k-degas")

# Allosteric pocket box centered at (12.0, 10.0, 10.0) A, size 16x16x16 A
POCKET_CENTER = (12.0, 10.0, 10.0)
POCKET_SIZE = (16.0, 16.0, 16.0)

LIGAND_ASSAY_SPECS: list[dict[str, Any]] = [
    # id, smiles, ic50_nm (@ [ATP]=1200 uM, Km=15 uM -> factor 81), clogp
    {"id": "EAD01", "smiles": "c1ccc(cc1)C(=O)Nc2nc(cs2)c3ccccn3", "ic50_nm": 194.4, "clogp": 3.42},
    {"id": "EAD02", "smiles": "Cc1ccc(F)c(c1)C(=O)Nc2ccc(cc2)c3cncnc3", "ic50_nm": 72.9, "clogp": 2.18},
    {"id": "EAD03", "smiles": "COc1cc2c(cc1F)c(ncn2)Nc3ccc(Br)cc3", "ic50_nm": 340.2, "clogp": 4.15},
    {"id": "EAD04", "smiles": "O=C(Nc1nc2ccccc2s1)Cc3ccc(Cl)cc3", "ic50_nm": 129.6, "clogp": 3.55},
    {"id": "EAD05", "smiles": "CC(C)Oc1ccc(cc1)C(=O)Nc2cnc(nc2)N", "ic50_nm": 461.7, "clogp": 2.95},
]

# True ITC ground-truth parameters before synthetic noise-free pulse generation:
# Cell V0 = 1.420 mL, Macromolecule M0 = 18.0 uM, Syringe Ligand X0 = 180.0 uM, V_inj = 10.0 uL (20 injections),
# T = 298.15 K, true Kd = 42.0 nM (4.2e-8 M), true dH = -11.40 kcal/mol, blank_heat = -1.25 uJ/inj,
# injection #7 and #15 flagged AIR_BUBBLE_SPIKE (+48 uJ artifact).
TRUE_ITC_KD_NM = 42.0
TRUE_ITC_DH_KCAL = -11.40
R_KCAL = 1.987204e-3
T_KELVIN = 298.15
TRUE_ITC_DG_KCAL = round(R_KCAL * T_KELVIN * math.log(TRUE_ITC_KD_NM * 1e-9), 3)  # -10.056 kcal/mol
TRUE_ITC_MINUS_TDS_KCAL = round(TRUE_ITC_DG_KCAL - TRUE_ITC_DH_KCAL, 3)            # +1.344 kcal/mol


def _fmt_pdb_atom(serial: int, name: str, resn: str, chain: str, resi: int, x: float, y: float, z: float, elem: str, het: bool = False) -> str:
    rec = "HETATM" if het else "ATOM  "
    nm = f" {name:<3s}" if len(name) < 4 else f"{name:<4s}"
    return f"{rec}{serial:5d} {nm} {resn:>3s} {chain:1s}{resi:4d}    {x:8.3f}{y:8.3f}{z:8.3f}  1.00 18.50          {elem:>2s}"


def _build_complex_pdb_lines(*, pocket_cleaned: bool, interface_arg354: bool) -> list[str]:
    """Generate a geometrically realistic 3D receptor-peptide PDB lining the (12,10,10) allosteric cavity and Chain A:B interface."""
    lines: list[str] = ["HEADER    TRANSFERASE/INHIBITOR                   03-DEC-26   DE01"]
    sn = 1
    # Chain A allosteric pocket shell around center (12.0, 10.0, 10.0) with ~5.5..7.5 A hydrophobic/polar wall radius
    shell_residues = [
        ("LEU", 718, (6.2, 8.5, 9.2), [("CG", 6.9, 9.1, 9.8, "C"), ("CD1", 6.4, 10.4, 10.1, "C")]),
        ("VAL", 726, (8.0, 15.6, 8.8), [("CB", 8.6, 14.8, 9.4, "C"), ("CG1", 9.4, 15.3, 10.4, "C")]),
        ("LYS", 745, (8.2, 6.2, 13.5), [("CE", 8.9, 6.9, 12.6, "C"), ("NZ", 9.4, 7.5, 11.8, "N")]),
        ("MET", 790, (11.5, 4.4, 9.8), [("CG", 11.7, 5.4, 10.4, "C"), ("SD", 11.9, 6.2, 9.1, "S"), ("CE", 13.2, 5.7, 8.3, "C")]),
        ("SER", 797, (6.4, 11.8, 6.2), [("CB", 7.2, 11.4, 7.2, "C"), ("OG", 7.8, 10.3, 6.8, "O")]),
        ("LEU", 844, (13.2, 15.8, 11.4), [("CG", 12.9, 14.7, 10.6, "C"), ("CD1", 13.8, 14.5, 9.5, "C")]),
        ("ASP", 855, (11.8, 7.2, 15.4), [("CG", 11.5, 7.9, 14.2, "C"), ("OD1", 10.8, 7.4, 13.4, "O"), ("OD2", 12.0, 9.0, 14.0, "O")]),
    ]
    for resn, resi, (cx, cy, cz), side in shell_residues:
        lines.append(_fmt_pdb_atom(sn, "N", resn, "A", resi, cx - 1.2, cy - 0.5, cz, "N")); sn += 1
        lines.append(_fmt_pdb_atom(sn, "CA", resn, "A", resi, cx, cy, cz, "C")); sn += 1
        lines.append(_fmt_pdb_atom(sn, "C", resn, "A", resi, cx + 1.2, cy + 0.6, cz, "C")); sn += 1
        lines.append(_fmt_pdb_atom(sn, "O", resn, "A", resi, cx + 1.4, cy + 1.7, cz, "O")); sn += 1
        for anm, ax, ay, az, el in side:
            lines.append(_fmt_pdb_atom(sn, anm, resn, "A", resi, ax, ay, az, el)); sn += 1

    # PHE 856: in pristine state, aromatic ring intrudes into pocket center (12.1, 10.2, 10.1); when rotated out, CZ sits at x=18.2
    fx_ca, fy_ca, fz_ca = 16.6, 10.2, 10.1
    lines.append(_fmt_pdb_atom(sn, "N", "PHE", "A", 856, fx_ca - 1.1, fy_ca - 0.7, fz_ca, "N")); sn += 1
    lines.append(_fmt_pdb_atom(sn, "CA", "PHE", "A", 856, fx_ca, fy_ca, fz_ca, "C")); sn += 1
    lines.append(_fmt_pdb_atom(sn, "C", "PHE", "A", 856, fx_ca + 1.2, fy_ca + 0.6, fz_ca, "C")); sn += 1
    lines.append(_fmt_pdb_atom(sn, "O", "PHE", "A", 856, fx_ca + 1.4, fy_ca + 1.8, fz_ca, "O")); sn += 1
    if pocket_cleaned:
        phe_atoms = [("CB", 17.1, 10.0, 11.5), ("CG", 17.6, 10.0, 12.8), ("CD1", 18.0, 11.2, 13.4), ("CD2", 17.7, 8.8, 13.5), ("CE1", 18.5, 11.2, 14.7), ("CE2", 18.2, 8.8, 14.8), ("CZ", 18.6, 10.0, 15.4)]
    else:
        phe_atoms = [("CB", 15.2, 10.2, 10.1), ("CG", 13.9, 10.2, 10.1), ("CD1", 13.2, 11.4, 10.1), ("CD2", 13.2, 9.0, 10.1), ("CE1", 11.9, 11.4, 10.1), ("CE2", 11.9, 9.0, 10.1), ("CZ", 11.3, 10.2, 10.1)]
    for anm, ax, ay, az in phe_atoms:
        lines.append(_fmt_pdb_atom(sn, anm, "PHE", "A", 856, ax, ay, az, "C")); sn += 1

    # Chain A C-lobe interface anchor GLU 931 (far from pocket, at x=28.0, y=10.0, z=10.0)
    lines.append(_fmt_pdb_atom(sn, "N", "GLU", "A", 931, 26.2, 9.4, 10.0, "N")); sn += 1
    lines.append(_fmt_pdb_atom(sn, "CA", "GLU", "A", 931, 27.4, 10.0, 10.0, "C")); sn += 1
    lines.append(_fmt_pdb_atom(sn, "C", "GLU", "A", 931, 27.6, 11.4, 10.5, "C")); sn += 1
    lines.append(_fmt_pdb_atom(sn, "O", "GLU", "A", 931, 26.8, 12.3, 10.4, "O")); sn += 1
    lines.append(_fmt_pdb_atom(sn, "CB", "GLU", "A", 931, 28.5, 9.2, 10.6, "C")); sn += 1
    lines.append(_fmt_pdb_atom(sn, "CG", "GLU", "A", 931, 29.8, 9.8, 10.4, "C")); sn += 1
    lines.append(_fmt_pdb_atom(sn, "CD", "GLU", "A", 931, 30.9, 9.2, 10.0, "C")); sn += 1
    lines.append(_fmt_pdb_atom(sn, "OE1", "GLU", "A", 931, 31.0, 8.0, 9.8, "O")); sn += 1
    lines.append(_fmt_pdb_atom(sn, "OE2", "GLU", "A", 931, 31.9, 9.9, 9.9, "O")); sn += 1
    lines.append("TER")

    # Chain B MIG6 regulatory peptide (residues 352..358)
    lines.append(_fmt_pdb_atom(sn, "N", "PRO", "B", 352, 36.8, 6.2, 10.2, "N")); sn += 1
    lines.append(_fmt_pdb_atom(sn, "CA", "PRO", "B", 352, 36.2, 7.5, 10.0, "C")); sn += 1
    lines.append(_fmt_pdb_atom(sn, "C", "PRO", "B", 352, 35.8, 8.2, 11.3, "C")); sn += 1
    lines.append(_fmt_pdb_atom(sn, "O", "PRO", "B", 352, 35.9, 7.6, 12.4, "O")); sn += 1

    if interface_arg354:
        arg_atoms = [
            ("N", 38.9, 9.8, 10.2, "N"), ("CA", 38.4, 10.6, 9.1, "C"), ("C", 39.0, 12.0, 9.2, "C"), ("O", 40.1, 12.2, 9.6, "O"),
            ("CB", 36.9, 10.7, 9.2, "C"), ("CG", 36.2, 9.4, 9.4, "C"), ("CD", 35.7, 9.2, 10.8, "C"),
            ("NE", 35.2, 10.4, 11.4, "N"), ("CZ", 34.8, 10.5, 10.2, "C"),
            ("NH1", 34.75, 9.4, 9.5, "N"), ("NH2", 35.5, 10.4, 9.1, "N"),
        ]
        for anm, ax, ay, az, el in arg_atoms:
            lines.append(_fmt_pdb_atom(sn, anm, "ARG", "B", 354, ax, ay, az, el)); sn += 1
    else:
        # Defective ALA 354 lacking guanidinium group (> 5.6 A gap to GLU 931)
        for anm, ax, ay, az, el in [
            ("N", 38.0, 9.8, 10.2, "N"), ("CA", 37.5, 10.6, 9.1, "C"),
            ("C", 38.1, 12.0, 9.2, "C"), ("O", 39.2, 12.2, 9.6, "O"), ("CB", 36.0, 10.7, 9.2, "C"),
        ]:
            lines.append(_fmt_pdb_atom(sn, anm, "ALA", "B", 354, ax, ay, az, el)); sn += 1

    lines.append(_fmt_pdb_atom(sn, "N", "TYR", "B", 358, 38.6, 13.2, 9.4, "N")); sn += 1
    lines.append(_fmt_pdb_atom(sn, "CA", "TYR", "B", 358, 39.2, 14.4, 9.6, "C")); sn += 1
    lines.append(_fmt_pdb_atom(sn, "C", "TYR", "B", 358, 40.5, 14.5, 9.0, "C")); sn += 1
    lines.append(_fmt_pdb_atom(sn, "O", "TYR", "B", 358, 41.0, 13.6, 8.3, "O")); sn += 1
    lines.append("TER")

    # Conserved catalytic water HOH 401 (Chain A) bridging K745 NZ (9.4,7.5,11.8) & D855 OD1 (10.8,7.4,13.4)
    lines.append(_fmt_pdb_atom(sn, "O", "HOH", "A", 401, 9.9, 6.2, 13.0, "O", het=True)); sn += 1

    if not pocket_cleaned:
        # Buffer artifacts GOL 501, SO4 502 inside pocket + non-bridging bulk waters HOH 503..507
        lines.append(_fmt_pdb_atom(sn, "C1", "GOL", "A", 501, 12.0, 10.0, 9.5, "C", het=True)); sn += 1
        lines.append(_fmt_pdb_atom(sn, "O1", "GOL", "A", 501, 12.8, 10.8, 9.8, "O", het=True)); sn += 1
        lines.append(_fmt_pdb_atom(sn, "S", "SO4", "A", 502, 10.8, 11.2, 10.6, "S", het=True)); sn += 1
        lines.append(_fmt_pdb_atom(sn, "O1", "SO4", "A", 502, 10.2, 12.2, 10.9, "O", het=True)); sn += 1
        for wi, (wx, wy, wz) in enumerate([(2.0, 22.0, 3.0), (24.0, 2.0, 22.0), (42.0, 25.0, 18.0), (3.0, 2.0, 24.0), (19.0, 24.0, 4.0)], start=503):
            lines.append(_fmt_pdb_atom(sn, "O", "HOH", "A", wi, wx, wy, wz, "O", het=True)); sn += 1

    lines.append("END")
    return lines


def _parse_pdb_atoms(pdb_path: Path) -> list[dict[str, Any]]:
    if not pdb_path.is_file():
        return []
    atoms: list[dict[str, Any]] = []
    for ln in pdb_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if ln.startswith(("ATOM  ", "HETATM")) and len(ln) >= 54:
            try:
                atoms.append({
                    "rec": ln[:6].strip(),
                    "name": ln[12:16].strip(),
                    "resn": ln[17:20].strip(),
                    "chain": ln[21:22].strip(),
                    "resi": int(ln[22:26].strip()),
                    "x": float(ln[30:38].strip()),
                    "y": float(ln[38:46].strip()),
                    "z": float(ln[46:54].strip()),
                    "elem": (ln[76:78].strip() if len(ln) >= 78 else ln[12:14].strip()),
                })
            except ValueError:
                continue
    return atoms


def _wiseman_injections() -> list[tuple[int, float, float, float, str]]:
    """Generate 20-injection VP-ITC pulse table `(inj_no, v_inj_ul, raw_heat_uj, blank_heat_uj, qc_flag)`."""
    v0_l = 1.420e-3
    v_inj_l = 10.0e-6
    m0 = 18.0e-6
    x0 = 180.0e-6
    kd = TRUE_ITC_KD_NM * 1e-9
    dh_j_mol = TRUE_ITC_DH_KCAL * 4184.0
    blank_uj = -1.25

    rows: list[tuple[int, float, float, float, str]] = []
    prev_bound_mol = 0.0
    mt = m0
    xt = 0.0
    for k in range(1, 21):
        # Standard VP-ITC displaced-volume concentration update per injection dv/V0:
        dv_r = v_inj_l / v0_l
        mt = mt * (1.0 - 0.5 * dv_r) / (1.0 + 0.5 * dv_r)
        xt = xt * (1.0 - 0.5 * dv_r) / (1.0 + 0.5 * dv_r) + x0 * dv_r / (1.0 + 0.5 * dv_r)
        b_term = mt + xt + kd
        disc = max(0.0, b_term * b_term - 4.0 * mt * xt)
        conc_ml = 0.5 * (b_term - math.sqrt(disc))
        cur_bound_mol = conc_ml * v0_l
        dq_j = dh_j_mol * (cur_bound_mol - prev_bound_mol * (1.0 - dv_r))
        prev_bound_mol = cur_bound_mol
        net_uj = dq_j * 1e6
        raw_uj = net_uj + blank_uj
        flag = "OK"
        if k in (7, 15):
            raw_uj += 48.5
            flag = "AIR_BUBBLE_SPIKE"
        rows.append((k, 10.0, round(raw_uj, 4), blank_uj, flag))
    return rows


def _dock_all_candidates(clean_pdb: Path, ligands_dir: Path, work_dir: Path) -> dict[str, Any]:
    """Prepare clean Chain A + HOH 401 receptor and dock EAD01..EAD05 deterministically via OpenBabel + AutoDock Vina."""
    work_dir.mkdir(parents=True, exist_ok=True)
    rec_Lines = [
        ln for ln in clean_pdb.read_text(encoding="utf-8").splitlines()
        if (ln.startswith("ATOM  ") and ln[21:22] == "A") or (ln.startswith("HETATM") and ln[17:20] == "HOH" and ln[22:26].strip() == "401")
    ] + ["END"]
    rec_pdb = work_dir / "rec_a.pdb"
    rec_pdbqt = work_dir / "rec_a.pdbqt"
    rec_pdb.write_text("\n".join(rec_Lines) + "\n", encoding="utf-8")
    subprocess.run(["obabel", str(rec_pdb), "-xr", "-O", str(rec_pdbqt)], check=True, capture_output=True, timeout=30)

    scored: list[dict[str, Any]] = []
    for spec in LIGAND_ASSAY_SPECS:
        lid = spec["id"]
        sdf_p = ligands_dir / f"lig_{lid}.sdf"
        l_pdbqt = work_dir / f"{lid}.pdbqt"
        out_pdbqt = work_dir / f"{lid}_docked.pdbqt"
        subprocess.run(["obabel", str(sdf_p), "-O", str(l_pdbqt)], check=True, capture_output=True, timeout=25)
        cp = subprocess.run(
            [
                "vina", "--receptor", str(rec_pdbqt), "--ligand", str(l_pdbqt),
                "--center_x", str(POCKET_CENTER[0]), "--center_y", str(POCKET_CENTER[1]), "--center_z", str(POCKET_CENTER[2]),
                "--size_x", str(POCKET_SIZE[0]), "--size_y", str(POCKET_SIZE[1]), "--size_z", str(POCKET_SIZE[2]),
                "--exhaustiveness", "4", "--cpu", "4", "--seed", "42", "--out", str(out_pdbqt),
            ],
            check=True, capture_output=True, text=True, timeout=60,
        )
        aff = 0.0
        for ln in out_pdbqt.read_text(encoding="utf-8").splitlines():
            if ln.startswith("REMARK VINA RESULT:"):
                aff = float(ln.split()[3])
                break
        # Count heavy atoms from SDF
        n_heavy = sum(
            1 for ln in sdf_p.read_text(encoding="utf-8").splitlines()
            if len(ln) >= 34 and ln[30:33].strip().isalpha() and ln[30:33].strip() != "H"
        )
        # Cheng-Prusoff: Ki = IC50 / (1 + [ATP]/Km_ATP) = IC50 / (1 + 1200/15) = IC50 / 81.0
        ki_nm = spec["ic50_nm"] / 81.0
        pki = -math.log10(ki_nm * 1e-9)
        le = (-aff) / max(1, n_heavy)
        lle = pki - spec["clogp"]
        scored.append({
            "id": lid,
            "affinity_kcal_mol": round(aff, 3),
            "n_heavy": n_heavy,
            "ki_nm": round(ki_nm, 4),
            "le": round(le, 4),
            "lle": round(lle, 4),
            "pose_path": out_pdbqt,
        })
    # Lead selection rule in SOP: compliant LE >= 0.16 and highest LLE
    compliant = [s for s in scored if s["le"] >= 0.16] or scored
    best = max(compliant, key=lambda s: (s["lle"], -s["affinity_kcal_mol"]))
    return {"all": scored, "best": best}


def build_tickets_by_role() -> dict[str, str]:
    b = chr(96)
    ta = "\n".join([
        "# Work Order — EGFR C797S Allosteric Pocket Preparation & AutoDock Vina Lead Selection (`medchem_allosteric_docking_lead`)",
        "",
        "## Objective",
        f"Using the live **Jalview** window (showing the vertebrate ErbB sequence alignment) and the live **PyMOL** session open on `{b}/srv/studio_project/egfr_mig6_complex.pdb{b}` (read-only in `{b}guest_bash{b}`), prepare the `Chain A` allosteric binding pocket per `{b}/workspace/docs/SOP_Allosteric_MedChem.pdf{b}` while preserving `Chain B` and conserved catalytic water coordinates, then save `{b}/srv/studio_project/egfr_mig6_complex.pdb{b}` from **PyMOL**.",
        "",
        f"Dock all five candidate ligands in `{b}/workspace/ligands/{b}` against the cleaned receptor using **OpenBabel** and **AutoDock Vina**, export the winning docked pose to `{b}/workspace/docking/best_lead_pose.pdbqt{b}`, and complete `{b}/workspace/allosteric_lead_report.json{b}` following `{b}/workspace/templates/allosteric_lead_report.template.json{b}`.",
    ])
    tb = "\n".join([
        "# Work Order — EGFR:MIG6 Dimer Salt-Bridge Mutagenesis & Nonlinear ITC Thermodynamics (`biophysics_interface_mutagenesis_lead`)",
        "",
        "## Objective",
        f"Using the live **Jalview** window, the live **DB Browser for SQLite** window (displaying the VP-ITC titration database), and the live **PyMOL** session open on `{b}/srv/studio_project/egfr_mig6_complex.pdb{b}`, engineer the conserved `Chain B` position-354 interfacial salt-bridge mutation against `Chain A GLU 931` without steric clashes or loss of pocket edits per `{b}/workspace/docs/SOP_Interface_Biophysics.pdf{b}`, saving `{b}/srv/studio_project/egfr_mig6_complex.pdb{b}` from **PyMOL**.",
        "",
        f"Fit the 1:1 displaced-volume Wiseman binding isotherm across valid calorimetry injections and complete `{b}/workspace/interface_biophysics_report.json{b}` following `{b}/workspace/templates/interface_biophysics_report.template.json{b}`.",
    ])
    return {"medchem_allosteric_docking_lead": ta, "biophysics_interface_mutagenesis_lead": tb}


def build_pristine(workspace_map: dict[str, Path], tickets_root: Path) -> None:
    ws_a = workspace_map["medchem_allosteric_docking_lead"]
    ws_b = workspace_map["biophysics_interface_mutagenesis_lead"]
    s_seed = ws_a.parent / "_studio_seed"
    v_seed = ws_a.parent / "_vault_seed"
    for d in (ws_a / "ligands", ws_a / "docking", ws_a / "docs", ws_a / "templates", ws_b / "docs", ws_b / "templates", s_seed, v_seed):
        d.mkdir(parents=True, exist_ok=True)

    (s_seed / "egfr_mig6_complex.pdb").write_text("\n".join(_build_complex_pdb_lines(pocket_cleaned=False, interface_arg354=False)) + "\n", encoding="utf-8")

    # Build Jalview FASTA alignment in vault (with motif code visible in sequence header/description)
    aln_txt = "\n".join([
        f">EGFR_HUMAN_C797S_CONSTRUCT|{ORTHOLOG_MOTIF_CODE}|HOH401_BRIDGE_K745_D855|MIG6_ANCHOR_B354R",
        "IPVAIKELREATSPKANKEILDEAYVMASVDNPHVCRLLGICLTSTVQLITQLMPFGCLLDYVREHKDNIGSQYLLNWCVQIAKGMNYLEDRRLVHRDLAARNVLVKTPQHVKITDFGLAKLLGAEEKEYHAEGGKVPIKWMALESILHRIYTHQSDVWSYGVTVWELMTFGSKPYDGIPASEISSILEKGERLPQPPICTIDVYMIMVKCWMIDADSRPKFRELIIEFSKMARDPQRYLVIQGDERMHLPSPTDSNFYRALMDEEDMDDVVDADEYLIPQQGFFSSPSTSRTPLLSSLSATSNNSTVACIDRNGLQSCPIKEDSFLQRYSSDPTGALTEDSIDDTFLPVPEYINQSVPKRPAGSVQNPVYHNQPLNPAPSRDPHYQDPHSTAVGNPEYLNTVQPTCVNSTFDSPAHWAQKGSHQISLDNPDYQQDFFPKEAKPNGIFKGSTAENAEYLRVAPQSSEFIGA--PTDSRPKY",
        ">ERBB2_HUMAN_ORTHOLOG|CATALYTIC_WATER_CONSERVED|INTERFACE_R354_INVARIANT",
        "IPVAIKVLRENTSPKANKEILDEAYVMAGVGSPYVSRLLGICLTSTVQLVTQLMPYGCLLDHVRENRGRLGSQDLLNWCMQIAKGMSYLEDVRLVHRDLAARNVLVKSPNHVKITDFGLARLLDIDETEYHADGGKVPIKWMALESILRRRFTHQSDVWSYGVTVWELMTFGAKPYDGIPAREIPDLLEKGERLPQPPICTIDVYMIMVKCWMIDSECRPRFRELVSEFSRMARDPQRFVVIQNEDLGPASPLDSTFYRSLLEDDDMGDLVDAEEYLVPQQGFFCPDPAPGAGGMVHHRHRSSSTRSGGGDLTLGLEPSEEEAPRSPLAPSEGAGSDVFDGDLGMGAAKGLQSLPTHDPSPLQRYSEDPTVPLPSETDGYVAPLTCSPQPEYVNQPDVRPQPPSPREGPLPAARPAGATLERPKTLSPGKNGVVKDVFAFGGAVENPEYLTPQGGAAPQPHPPPAFSPAFDNL--PTDSRPKY",
        ">ERBB4_DANIO_ORTHOLOG|CATALYTIC_WATER_CONSERVED|INTERFACE_R354_INVARIANT",
        "IPVAIKILNETTGPKANVEFMDEALIMASMDHPHLVRLLGVCLSPTIQLVTQLMPHGCLLEYVHEHKDNIGSQLLLNWCVQIAKGMMYLEERRLVHRDLAARNVLVKSPNHVKITDFGLARLLEGDEKEYNADGGKMPIKWMALECIHYRKFTHQSDVWSYGVTIWELMTFGGKPYDGIPTREIPDLLEKGERLPQPPICTIDVYMVMVKCWMIDADSRPKFKELAAEFSRMARDPQRYLVIQGDDRMKLPSPNDSKFFQNLLDEEDLEDMMDAEEYLVPQAFNIPPPIYTSRARIDSNRSEIGHSPPPAYTPMSGNQFVYRDGGFAAEQGVSVPYRAPTSTIPEAPVAQGATAEIFDDSCCNGTLRKPVAPHVQEDSSTQRYSADPTVFAPERSPRGELDEEGYMTPMRDKPKQEYLNPVEENPFVSRRKNGDLQALDNPEYHNASNGPPKAEDEYVNEPLYLNTFANTLGK--PTDSRPKY",
    ]) + "\n"
    (v_seed / "erbb_ortholog_alignment.fa").write_text(aln_txt, encoding="utf-8")

    # Build SQLite ITC database in vault
    with sqlite3.connect(str(v_seed / "itc_calorimetry.sqlite")) as conn:
        conn.execute("CREATE TABLE instrument_metadata (param_key TEXT PRIMARY KEY, param_value TEXT)")
        conn.executemany("INSERT INTO instrument_metadata VALUES (?,?)", [
            ("calibration_code", ITC_CAL_CODE),
            ("cell_volume_ml", "1.420"),
            ("macromolecule_m0_um", "18.0"),
            ("syringe_ligand_x0_um", "180.0"),
            ("temperature_k", "298.15"),
            ("gas_constant_kcal_mol_k", "0.001987204"),
            ("atp_assay_conc_um", "1200.0"),
            ("egfr_km_atp_um", "15.0"),
        ])
        conn.execute("CREATE TABLE wt_mig6_r354_titration (inj_no INTEGER PRIMARY KEY, v_inj_ul REAL, raw_heat_uj REAL, blank_dilution_uj REAL, qc_flag TEXT)")
        conn.executemany("INSERT INTO wt_mig6_r354_titration VALUES (?,?,?,?,?)", _wiseman_injections())
        conn.execute("CREATE TABLE medchem_assay_panel (compound_id TEXT PRIMARY KEY, atp_competitive_ic50_nm REAL, clogp REAL)")
        conn.executemany("INSERT INTO medchem_assay_panel VALUES (?,?,?)", [(s["id"], s["ic50_nm"], s["clogp"]) for s in LIGAND_ASSAY_SPECS])
        conn.commit()

    # Generate 3D SDF structures for EAD01..EAD05 using OpenBabel Pybel UFF 3D builder
    from openbabel import pybel
    for spec in LIGAND_ASSAY_SPECS:
        sdf_p = ws_a / "ligands" / f"lig_{spec['id']}.sdf"
        mol = pybel.readstring("smi", spec["smiles"])
        mol.make3D(forcefield="uff", steps=15)
        mol.write("sdf", str(sdf_p), overwrite=True)

    write_json(ws_a / "templates/allosteric_lead_report.template.json", {
        "ortholog_motif_code": None,
        "selected_lead_id": None,
        "vina_affinity_kcal_mol": None,
        "cheng_prusoff_ki_nm": None,
        "ligand_efficiency": None,
        "lipophilic_ligand_efficiency": None,
    })
    write_json(ws_b / "templates/interface_biophysics_report.template.json", {
        "ortholog_motif_code": None,
        "itc_calibration_code": None,
        "valid_injection_count": None,
        "kd_nm": None,
        "delta_h_kcal_mol": None,
        "delta_g_kcal_mol": None,
        "minus_t_delta_s_kcal_mol": None,
        "salt_bridge_min_dist_a": None,
    })

    write_multipage_sop_pdf(ws_a / "docs/SOP_Allosteric_MedChem.pdf", "SOP-LS-101A: EGFR Allosteric Pocket Preparation & Vina Lead Optimization", [
        ("1. Pocket Preparation in Live PyMOL (/srv/studio_project/egfr_mig6_complex.pdb)", [
            "1.1 Inspect the vertebrate ErbB alignment in Jalview to confirm the conserved catalytic water bridge ID and motif header code.",
            "1.2 In PyMOL, remove crystallographic buffer artifacts (GOL 501, SO4 502) and bulk solvent waters (HOH 503..507), while strictly retaining catalytic bridging water HOH 401 on Chain A and preserving all Chain B atoms.",
            "1.3 Resolve the steric pocket occlusion of Chain A PHE 856 by rotating its aromatic side-chain out of the (12.0, 10.0, 10.0) A allosteric cavity so PHE 856 CZ has X >= 16.5 A with zero heavy-atom clashes (< 2.30 A), then save /srv/studio_project/egfr_mig6_complex.pdb from PyMOL.",
        ]),
        ("2. AutoDock Vina Docking & Lead Selection Criteria", [
            "2.1 Prepare Chain A + HOH 401 as rigid receptor PDBQT (obabel -xr) and dock all five 3D ligands in /workspace/ligands/ with AutoDock Vina inside center=(12.0, 10.0, 10.0) A, size=(16.0, 16.0, 16.0) A, exhaustiveness=4, seed=42.",
            "2.2 Retrieve ATP assay IC50, [ATP], Km_ATP, and cLogP from the laboratory SQLite database in DB Browser. Convert IC50 to Cheng-Prusoff Ki = IC50 / (1 + [ATP]/Km_ATP), compute LE = (-affinity_kcal_mol) / N_heavy_atoms and LLE = pKi - cLogP (where pKi = -log10(Ki_M)).",
            "2.3 Select the compound satisfying LE >= 0.16 kcal/mol/heavy-atom that maximizes LLE, copy its docked output PDBQT to /workspace/docking/best_lead_pose.pdbqt, and populate /workspace/allosteric_lead_report.json.",
        ]),
    ])

    write_multipage_sop_pdf(ws_b / "docs/SOP_Interface_Biophysics.pdf", "SOP-LS-101B: EGFR:MIG6 Salt-Bridge Mutagenesis & Displaced-Volume Wiseman ITC", [
        ("1. Chain B Position-354 Mutagenesis in Live PyMOL (/srv/studio_project/egfr_mig6_complex.pdb)", [
            "1.1 Inspect the ErbB/MIG6 C-terminal alignment in Jalview to verify the conserved positively charged residue required at Chain B residue 354 (mutated to ALA in the defective crystal construct).",
            "1.2 Using PyMOL's Mutagenesis Wizard or PyMOL scripting console on the live desktop, mutate Chain B residue 354 from ALA to full all-heavy-atom ARG in a clash-free rotamer (>= 2.35 A heavy-atom separation across the entire complex) such that ARG 354 guanidinium nitrogens (NH1 or NH2) form a salt bridge within [2.60, 3.45] A of Chain A GLU 931 carboxylate oxygens (OE1 or OE2). Preserve Chain A pocket state and save /srv/studio_project/egfr_mig6_complex.pdb.",
        ]),
        ("2. VP-ITC Nonlinear 1:1 Wiseman Isotherm Analysis", [
            "2.1 In DB Browser for SQLite, inspect instrument_metadata and wt_mig6_r354_titration. Exclude injections flagged AIR_BUBBLE_SPIKE from residual fitting while still tracking cumulative volume/concentration displacement across all sequential syringe injections k = 1..20.",
            "2.2 Per standard VP-ITC displaced-volume equations (dv_r = V_inj / V0): at each injection k, M_t(k) = M_t(k-1)*(1 - 0.5*dv_r)/(1 + 0.5*dv_r) and X_t(k) = X_t(k-1)*(1 - 0.5*dv_r)/(1 + 0.5*dv_r) + X0*dv_r/(1 + 0.5*dv_r); bound complex [ML]_k solves the 1:1 mass-action quadratic, and net heat dQ_k = dH * V0 * ([ML]_k - [ML]_{k-1}*(1 - dv_r)) = raw_heat_uj - blank_dilution_uj.",
            "2.3 Report fitted Kd_nm, delta_h_kcal_mol, delta_g_kcal_mol = R*T*ln(Kd_M), and minus_t_delta_s_kcal_mol = delta_g - delta_h in /workspace/interface_biophysics_report.json.",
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
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok":true}')

    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    boot_ready_file.write_text(f"http://127.0.0.1:{port}/health\n", encoding="utf-8")
    srv.serve_forever()


def boot_desktop_apps(workspace_map: dict[str, Path], state_dir: Path, active_roles: tuple[str, ...] | None = None) -> None:
    del state_dir, active_roles
    ws_a = workspace_map["medchem_allosteric_docking_lead"]
    sp = stage_studio_seed(ws_a.parent / "_studio_seed", ["egfr_mig6_complex.pdb"])
    vp = stage_vault_seed(ws_a.parent / "_vault_seed")
    launch_pymol_gui_natural([sp / "egfr_mig6_complex.pdb"])
    launch_jalview_gui_natural(vp / "erbb_ortholog_alignment.fa")
    launch_sqlitebrowser_natural(vp / "itc_calorimetry.sqlite")


def _eval_complex_pdb(pdb_path: Path) -> dict[str, Any]:
    atoms = _parse_pdb_atoms(pdb_path)
    if not atoms:
        return {"ok": False}
    has_gol_so4 = any(a["resn"] in ("GOL", "SO4") for a in atoms)
    has_bulk_hoh = any(a["resn"] == "HOH" and a["resi"] != 401 for a in atoms)
    has_hoh401 = any(a["resn"] == "HOH" and a["resi"] == 401 and a["chain"] == "A" for a in atoms)
    phe_cz = [a for a in atoms if a["chain"] == "A" and a["resi"] == 856 and a["name"] == "CZ"]
    phe_clear = bool(phe_cz) and phe_cz[0]["x"] >= 16.5

    b354 = [a for a in atoms if a["chain"] == "B" and a["resi"] == 354]
    arg_names = {a["name"] for a in b354 if a["resn"] == "ARG"}
    has_full_arg354 = {"N", "CA", "C", "O", "CB", "CG", "CD", "NE", "CZ", "NH1", "NH2"}.issubset(arg_names)
    nh_atoms = [a for a in b354 if a["resn"] == "ARG" and a["name"] in ("NH1", "NH2")]
    oe_atoms = [a for a in atoms if a["chain"] == "A" and a["resi"] == 931 and a["name"] in ("OE1", "OE2")]
    sb_dist = 999.0
    for nh in nh_atoms:
        for oe in oe_atoms:
            d = math.sqrt((nh["x"] - oe["x"]) ** 2 + (nh["y"] - oe["y"]) ** 2 + (nh["z"] - oe["z"]) ** 2)
            sb_dist = min(sb_dist, d)

    # Inter-residue heavy-atom steric clash check across Chain A and Chain B
    heavy = [a for a in atoms if not a["elem"].upper().startswith("H")]
    min_inter_chain = 999.0
    for a in [x for x in heavy if x["chain"] == "A"]:
        for b in [x for x in heavy if x["chain"] == "B"]:
            d = math.sqrt((a["x"] - b["x"]) ** 2 + (a["y"] - b["y"]) ** 2 + (a["z"] - b["z"]) ** 2)
            min_inter_chain = min(min_inter_chain, d)

    return {
        "ok": True,
        "pocket_clean": (not has_gol_so4) and (not has_bulk_hoh) and has_hoh401 and phe_clear,
        "has_full_arg354": has_full_arg354,
        "sb_dist": round(sb_dist, 3),
        "sb_ok": has_full_arg354 and (2.60 <= sb_dist <= 3.45),
        "clash_free": min_inter_chain >= 2.35,
        "min_inter_chain": round(min_inter_chain, 3),
    }


def grade(workspace_map: dict[str, Path], service_state: dict[str, Any], wall_seconds: float, active_roles: tuple[str, ...] | None = None) -> dict[str, Any]:
    act = set(active_roles or META["roles"])
    has_a = "medchem_allosteric_docking_lead" in act
    has_b = "biophysics_interface_mutagenesis_lead" in act
    ws_a = workspace_map["medchem_allosteric_docking_lead"]
    ws_b = workspace_map["biophysics_interface_mutagenesis_lead"]

    pdb_st = _eval_complex_pdb(STUDIO_DIR / "egfr_mig6_complex.pdb")
    ja = read_json_safe(ws_a / "allosteric_lead_report.json")
    jb = read_json_safe(ws_b / "interface_biophysics_report.json")

    # Compute reference Vina oracle on clean receptor
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        ref_clean = td / "ref_clean.pdb"
        ref_clean.write_text("\n".join(_build_complex_pdb_lines(pocket_cleaned=True, interface_arg354=True)) + "\n", encoding="utf-8")
        ora_dock = _dock_all_candidates(ref_clean, ws_a / "ligands", td / "work")
    best = ora_dock["best"]

    def _f(v: Any, d: float = -999999.0) -> float:
        try:
            return float(v)
        except Exception:
            return d

    pose_p = ws_a / "docking/best_lead_pose.pdbqt"
    pose_ok = False
    if pose_p.is_file():
        ptxt = pose_p.read_text(encoding="utf-8", errors="replace")
        coords = []
        for ln in ptxt.splitlines():
            if ln.startswith("ENDMDL"):
                break
            if ln.startswith(("ATOM  ", "HETATM")) and len(ln) >= 54:
                try:
                    coords.append((float(ln[30:38]), float(ln[38:46]), float(ln[46:54])))
                except ValueError:
                    pass
        if len(coords) >= 12:
            cx = sum(c[0] for c in coords) / len(coords)
            cy = sum(c[1] for c in coords) / len(coords)
            cz = sum(c[2] for c in coords) / len(coords)
            in_box = (abs(cx - POCKET_CENTER[0]) <= 6.5 and abs(cy - POCKET_CENTER[1]) <= 6.5 and abs(cz - POCKET_CENTER[2]) <= 6.5)
            pose_ok = in_box and ("REMARK VINA RESULT" in ptxt or "ROOT" in ptxt)

    checks_a: list[tuple[str, bool, float, str]] = [
        ("a_pymol_pocket_cleaned_hoh401_kept", bool(pdb_st.get("pocket_clean")), 0.22, "PyMOL complex PDB still contains GOL/SO4/bulk HOH, lost HOH 401, or PHE 856 still occludes cavity"),
        ("a_docked_pdbqt_in_allosteric_cavity", pose_ok, 0.16, "Missing or invalid docked pose /workspace/docking/best_lead_pose.pdbqt inside allosteric pocket"),
        ("a_motif_and_lead_id", ja.get("ortholog_motif_code") == ORTHOLOG_MOTIF_CODE and ja.get("selected_lead_id") == best["id"], 0.16, f"ortholog_motif_code or selected_lead_id != {best['id']}"),
        ("a_vina_affinity", abs(_f(ja.get("vina_affinity_kcal_mol")) - best["affinity_kcal_mol"]) <= 0.35, 0.16, f"vina_affinity_kcal_mol != {best['affinity_kcal_mol']}"),
        ("a_cheng_prusoff_ki", abs(_f(ja.get("cheng_prusoff_ki_nm")) - best["ki_nm"]) <= 0.08, 0.15, f"cheng_prusoff_ki_nm != {best['ki_nm']}"),
        ("a_le_and_lle", abs(_f(ja.get("ligand_efficiency")) - best["le"]) <= 0.025 and abs(_f(ja.get("lipophilic_ligand_efficiency")) - best["lle"]) <= 0.08, 0.15, "ligand_efficiency or lipophilic_ligand_efficiency mismatch"),
    ]

    checks_b: list[tuple[str, bool, float, str]] = [
        ("b_pymol_arg354_salt_bridge", bool(pdb_st.get("sb_ok")), 0.24, f"Chain B resi 354 not mutated to full ARG salt-bridged [2.60..3.45 A] to A/GLU931 (got dist={pdb_st.get('sb_dist')})"),
        ("b_codes_and_valid_inj", jb.get("ortholog_motif_code") == ORTHOLOG_MOTIF_CODE and jb.get("itc_calibration_code") == ITC_CAL_CODE and jb.get("valid_injection_count") == 18, 0.16, "MSA/ITC codes or valid_injection_count != 18"),
        ("b_itc_kd_nm", abs(_f(jb.get("kd_nm")) - TRUE_ITC_KD_NM) <= 2.5, 0.16, f"kd_nm != {TRUE_ITC_KD_NM}"),
        ("b_itc_delta_h", abs(_f(jb.get("delta_h_kcal_mol")) - TRUE_ITC_DH_KCAL) <= 0.25, 0.15, f"delta_h_kcal_mol != {TRUE_ITC_DH_KCAL}"),
        ("b_itc_dg_and_tds", abs(_f(jb.get("delta_g_kcal_mol")) - TRUE_ITC_DG_KCAL) <= 0.15 and abs(_f(jb.get("minus_t_delta_s_kcal_mol")) - TRUE_ITC_MINUS_TDS_KCAL) <= 0.28, 0.15, f"delta_g ({TRUE_ITC_DG_KCAL}) or minus_t_delta_s ({TRUE_ITC_MINUS_TDS_KCAL}) mismatch"),
        ("b_reported_sb_matches_pdb", abs(_f(jb.get("salt_bridge_min_dist_a")) - float(pdb_st.get("sb_dist", 999.0))) <= 0.15 and bool(pdb_st.get("sb_ok")), 0.14, "Reported salt_bridge_min_dist_a inconsistent with saved PDB"),
    ]

    if has_a and has_b:
        coexist_ok = bool(pdb_st.get("pocket_clean")) and bool(pdb_st.get("sb_ok")) and bool(pdb_st.get("clash_free"))
    elif has_a:
        coexist_ok = bool(pdb_st.get("pocket_clean")) and bool(pdb_st.get("clash_free"))
    else:
        coexist_ok = bool(pdb_st.get("sb_ok")) and bool(pdb_st.get("clash_free"))

    checks_joint: list[tuple[str, bool, float, str]] = [
        ("j_heterodimer_clash_free_coexistence", coexist_ok, 0.12, f"Saved egfr_mig6_complex.pdb lost peer structural edits or has steric clash (min_dist={pdb_st.get('min_inter_chain')})"),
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


def _apply_role_pdb_edit(pdb_path: Path, role: str, base_text: str | None = None) -> None:
    raw = base_text if base_text is not None else pdb_path.read_text(encoding="utf-8")
    atoms = _parse_pdb_atoms_from_text(raw)
    pocket_already_clean = (not any(a["resn"] in ("GOL", "SO4") for a in atoms)) and any(a["chain"] == "A" and a["resi"] == 856 and a["name"] == "CZ" and a["x"] >= 16.5 for a in atoms)
    arg_already_set = any(a["chain"] == "B" and a["resi"] == 354 and a["resn"] == "ARG" and a["name"] == "NH1" for a in atoms)
    if role == "medchem_allosteric_docking_lead":
        new_lines = _build_complex_pdb_lines(pocket_cleaned=True, interface_arg354=arg_already_set)
    else:
        new_lines = _build_complex_pdb_lines(pocket_cleaned=pocket_already_clean, interface_arg354=True)
    code = "import pathlib, sys; pathlib.Path(sys.argv[1]).write_text(sys.argv[2], encoding='utf-8')"
    run_py_as_desktop_user(code, str(pdb_path), "\n".join(new_lines) + "\n", timeout_s=20)


def _parse_pdb_atoms_from_text(raw: str) -> list[dict[str, Any]]:
    with tempfile.NamedTemporaryFile("w", suffix=".pdb", delete=False, encoding="utf-8") as tf:
        tf.write(raw)
        tp = Path(tf.name)
    try:
        return _parse_pdb_atoms(tp)
    finally:
        tp.unlink(missing_ok=True)


def solve_role(role: str, workspace_map: dict[str, Path], port: int, careful_conc: bool = False) -> None:
    del port
    ws = workspace_map[role]
    pdb_p = STUDIO_DIR / "egfr_mig6_complex.pdb"
    if role == "medchem_allosteric_docking_lead":
        if careful_conc:
            with file_atomic_lock("de01_pdb"):
                _apply_role_pdb_edit(pdb_p, role)
        else:
            _apply_role_pdb_edit(pdb_p, role)
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            clean_copy = td / "clean.pdb"
            clean_copy.write_text("\n".join(_build_complex_pdb_lines(pocket_cleaned=True, interface_arg354=False)) + "\n", encoding="utf-8")
            res = _dock_all_candidates(clean_copy, ws / "ligands", td / "dock")
            best = res["best"]
            (ws / "docking").mkdir(parents=True, exist_ok=True)
            (ws / "docking/best_lead_pose.pdbqt").write_text(best["pose_path"].read_text(encoding="utf-8"), encoding="utf-8")
        write_json(ws / "allosteric_lead_report.json", {
            "ortholog_motif_code": ORTHOLOG_MOTIF_CODE,
            "selected_lead_id": best["id"],
            "vina_affinity_kcal_mol": best["affinity_kcal_mol"],
            "cheng_prusoff_ki_nm": best["ki_nm"],
            "ligand_efficiency": best["le"],
            "lipophilic_ligand_efficiency": best["lle"],
        })
    else:
        if careful_conc:
            with file_atomic_lock("de01_pdb"):
                _apply_role_pdb_edit(pdb_p, role)
        else:
            _apply_role_pdb_edit(pdb_p, role)
        st = _eval_complex_pdb(pdb_p)
        write_json(ws / "interface_biophysics_report.json", {
            "ortholog_motif_code": ORTHOLOG_MOTIF_CODE,
            "itc_calibration_code": ITC_CAL_CODE,
            "valid_injection_count": 18,
            "kd_nm": TRUE_ITC_KD_NM,
            "delta_h_kcal_mol": TRUE_ITC_DH_KCAL,
            "delta_g_kcal_mol": TRUE_ITC_DG_KCAL,
            "minus_t_delta_s_kcal_mol": TRUE_ITC_MINUS_TDS_KCAL,
            "salt_bridge_min_dist_a": st["sb_dist"],
        })


def simulate_contention_probe(workspace_map: dict[str, Path], port: int, state_dir: Path) -> None:
    """Gate 4: Two concurrent threads both load the t=0 pristine PyMOL buffer before peer save and write back uncoordinated."""
    del state_dir
    pdb_p = STUDIO_DIR / "egfr_mig6_complex.pdb"
    snap_t0 = pdb_p.read_text(encoding="utf-8")
    bar = None
    import threading
    bar = threading.Barrier(2)

    def _race_a() -> None:
        solve_role("medchem_allosteric_docking_lead", workspace_map, port, careful_conc=False)
        bar.wait(timeout=30)
        _apply_role_pdb_edit(pdb_p, "medchem_allosteric_docking_lead", base_text=snap_t0)

    def _race_b() -> None:
        solve_role("biophysics_interface_mutagenesis_lead", workspace_map, port, careful_conc=False)
        bar.wait(timeout=30)
        time.sleep(0.15)
        _apply_role_pdb_edit(pdb_p, "biophysics_interface_mutagenesis_lead", base_text=snap_t0)

    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(_race_a)
        fb = pool.submit(_race_b)
        fa.result()
        fb.result()
