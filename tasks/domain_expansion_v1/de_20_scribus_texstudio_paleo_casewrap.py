"""DE-20: Prepress & Scientific Publishing — `Scribus 1.5` + `TeXstudio 4.3` + `DB Browser` + `Qt5 Assistant` + `Calc`.

Shared university-press hardcover prepress & scientific monograph workstation:
  - Role A (`hardcover_scribus_prepress_lead`):
    1) Switches `Qt5 Assistant` to `FOGRA39_CASEWRAP_2026`, audits `book_chapter_folios` and
       `bindery_board_specs` in `DB Browser` (`/srv/desk_vault/upress_production.sqlite`) to compute
       16-page signature-rounded page count, rounded-back spine width `W_spine_mm`, and full hardcover
       casewrap board-plus-french-joint width `W_case_trim_mm`.
    2) Updates `/srv/studio_project/hardcover_casewrap.sla` in `Scribus 1.5.8` (`PAGEWIDTH`, `PAGEHEIGHT`,
       `15.0 mm` cloth turn-in bleed on all four edges, and both CMYK swatches `TAC <= 290%`), exports
       `/srv/studio_project/hardcover_casewrap_press.pdf`, updates `[COLOPHON_PREPRESS_BLOCK]` in shared
       `/srv/studio_project/monograph/colophon_registry.tex`, and commits cover finish tier in
       `Bindery_PressRun_Cap.xlsx`.
  - Role B (`paleoclimate_texstudio_editor`):
    1) Switches `Qt5 Assistant` to `UPRESS_PALEOCLIMATE_ED_2026`, audits `icecore_isotope_horizons` in
       `DB Browser` (`/srv/desk_vault/upress_production.sqlite`, retaining `CLEAN` horizons to compute
       thickness-weighted Holocene mean `delta18O` and palaeothermometer OLS slope `dT/d(delta18O)`).
    2) Repairs BibTeX keys and Table 1 in `/srv/studio_project/monograph/paleoclimate_master.tex` and
       updates `[COLOPHON_ISOTOPE_BLOCK]` in shared `colophon_registry.tex` inside `TeXstudio 4.3`,
       removes the trailing orphan spill stub, compiles clean 4-page `paleoclimate_master.pdf`, and
       commits interior archival paper stock in `Bindery_PressRun_Cap.xlsx`.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import math
from pathlib import Path
import re
import sqlite3
import subprocess
from typing import Any
import xml.etree.ElementTree as ET

from tasks.domain_expansion_v1.common import (
    STUDIO_DIR,
    CellSpec,
    build_grade_payload,
    compile_qhc_collection,
    evaluate_xlsx_via_libreoffice,
    file_atomic_lock,
    inspect_live_uno_documents_readonly,
    is_committed_status,
    launch_libreoffice_uno_natural,
    launch_qt_assistant_natural,
    launch_scribus_gui_natural,
    launch_sqlitebrowser_natural,
    launch_texstudio_gui_natural,
    make_canary_code,
    read_json_safe,
    run_as_desktop_user,
    run_py_as_desktop_user,
    stage_studio_seed,
    stage_vault_seed,
    sync_uno_calc_cells,
    write_json,
    write_multipage_sop_pdf,
    write_multisheet_xlsx,
)

TASK_ID = "DE-20"
PORTAL_PORT = 19920
MM_TO_PT = 72.0 / 25.4

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "`Scribus 1.5` + `TeXstudio 4.3`: FOGRA39 Hardcover French-Joint Casewrap & Turn-In vs. Ice-Core Paleoclimate Monograph & BibTeX",
    "domain": "Prepress & Academic Publishing (`Scribus 1.5.8` + `TeXstudio 4.3` + `DB Browser` + `Qt5 Assistant` + `LibreOffice Calc`)",
    "domain_cluster": "publishing_nle",
    "track": "scribus_texstudio_paleo_casewrap",
    "workspace_mode": "isolated",
    "roles": ("hardcover_scribus_prepress_lead", "paleoclimate_texstudio_editor"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "max_cua_calls": None,
}

FOGRA_SPEC_CODE = make_canary_code("FOGRA39-CW", "sig16-frenchjoint-turnin15")
UPRESS_ED_CODE = make_canary_code("UPRESS-PAL26", "holocene-wt-d18o-ols")

BASE_BINDERY_USD = 4400.0
PRESS_CAP_USD = 14800.0
PDR_COVER_USD = 5100.0
PDR_PAPER_USD = 5050.0

COVER_MODES_USD: dict[str, float] = {
    "BUCKRAM_FOIL_SPOTUV_5600": 5600.0,
    "LINEN_BLIND_DEBOSS_4950": 4950.0,
}
PAPER_MODES_USD: dict[str, float] = {
    "IMPORTED_COTTON_120GSM_5500": 5500.0,
    "ISO9706_MUNKEN_100GSM_4850": 4850.0,
}

PRISTINE_SLA = """<?xml version="1.0" encoding="UTF-8"?>
<SCRIBUSUTF8NEW Version="1.5.8">
 <DOCUMENT ANZPAGES="1" PAGEWIDTH="900.000" PAGEHEIGHT="680.000" BORDERLEFT="36.0" BORDERRIGHT="36.0" BORDERTOP="36.0" BORDERBOTTOM="36.0" BleedTop="0" BleedLeft="0" BleedRight="0" BleedBottom="0" UNITS="1" FIRSTNUM="1" BOOK="0" ORIENTATION="0">
  <COLOR NAME="Black" SPACE="CMYK" C="0" M="0" Y="0" K="100"/>
  <COLOR NAME="White" SPACE="CMYK" C="0" M="0" Y="0" K="0"/>
  <COLOR NAME="RichBlack_Cloth" SPACE="CMYK" C="85" M="80" Y="78" K="95"/>
  <COLOR NAME="DeepNavy_FoilBacking" SPACE="CMYK" C="95" M="82" Y="55" K="80"/>
  <PAGE PAGEXPOS="100" PAGEYPOS="20" PAGEWIDTH="900.000" PAGEHEIGHT="680.000" BORDERLEFT="36.0" BORDERRIGHT="36.0" BORDERTOP="36.0" BORDERBOTTOM="36.0" NUM="0" NAM="" MNAM="Normal"/>
  <MASTERPAGE PAGEXPOS="100" PAGEYPOS="20" PAGEWIDTH="900.000" PAGEHEIGHT="680.000" BORDERLEFT="36.0" BORDERRIGHT="36.0" BORDERTOP="36.0" BORDERBOTTOM="36.0" NUM="0" NAM="Normal" MNAM=""/>
 </DOCUMENT>
</SCRIBUSUTF8NEW>
"""

PALEO_BIB = """@article{dansgaard1964,
  author = {Dansgaard, Willi},
  title = {Stable Isotopes in Precipitation},
  journal = {Tellus},
  year = {1964},
  volume = {16},
  pages = {436--468}
}

@article{jouzel1997,
  author = {Jouzel, Jean and Alley, Richard B. and Cuffey, Kurt M.},
  title = {Validity of the Temperature Reconstruction from Water Isotopes in Ice Cores},
  journal = {Journal of Geophysical Research},
  year = {1997},
  volume = {102},
  pages = {26471--26487}
}
"""

PRISTINE_COLOPHON_TEX = r"""% Shared University Press Production & Scientific Colophon Registry
% [COLOPHON_PREPRESS_BLOCK]
\newcommand{\PrepressStatus}{PENDING}
\newcommand{\CaseSpineMM}{NA}
% [COLOPHON_ISOTOPE_BLOCK]
\newcommand{\EditorialStatus}{PENDING}
\newcommand{\HoloceneMeanD}{NA}
"""

PRISTINE_MONOGRAPH_TEX = r"""\documentclass[11pt,a4paper]{article}
\usepackage[margin=2.4cm]{geometry}
\usepackage{textcomp}
\usepackage{booktabs}
\input{colophon_registry}
\begin{document}
\title{Chapter 7: Greenland Ice-Core $\delta^{18}\mathrm{O}$ Chronostratigraphy \& Holocene Thermal Optimum}
\author{Polar Paleoclimate Synthesis Group}
\date{December 2026}
\maketitle

\section{Isotopic Palaeothermometry Framework}
Rayleigh distillation links polar snow $\delta^{18}\mathrm{O}$ depletion to condensation temperature \cite{dansgaard_wrong_key}, calibrated against borehole thermometry across glacial-interglacial transitions \cite{jouzel_missing_1997}.
\vspace{5.5cm}
\newpage

\section{Screened Core Horizon Diagnostics}
Table~\ref{tab:paleo} reports compaction-weighted Holocene $\delta^{18}\mathrm{O}$ and the empirical linear palaeothermometer slope across uncontaminated core horizons.

\begin{table}[h!]
\centering
\caption{Screened Ice-Core Isotope Diagnostics}
\label{tab:paleo}
\begin{tabular}{lc}
\toprule
Diagnostic Parameter & Verified Value \\
\midrule
Clean Core Horizons ($N$) & TBD\_CLEAN\_N \\
Thickness-Weighted Holocene $\delta^{18}\mathrm{O}$ (\textperthousand) & TBD\_HOLOCENE\_D18O \\
OLS Slope $dT / d(\delta^{18}\mathrm{O})$ ($^\circ\mathrm{C}$/\textperthousand) & TBD\_OLS\_SLOPE \\
\bottomrule
\end{tabular}
\end{table}
\vspace{6.5cm}
\newpage

\section{Production Colophon \& Archival Signoff}
Bindery Spine Allocation: \CaseSpineMM\,mm (\PrepressStatus). Editorial Synthesis: \HoloceneMeanD\,\textperthousand\ (\EditorialStatus).
\vspace{8.5cm}
\newpage

\bibliographystyle{plain}
\bibliography{paleo_refs}

\newpage
\mbox{}
\newpage
\mbox{DRAFT\_SPILL\_REMOVE\_ME}
\end{document}
"""


def _generate_upress_db(vault_db: Path | None) -> dict[str, float]:
    folios = [
        (1, "Frontmatter_Preface", 18, "FINAL_APPROVED"),
        (2, "Ch1_Stratigraphy", 34, "FINAL_APPROVED"),
        (3, "Ch2_Firn_Densification", 29, "FINAL_APPROVED"),
        (4, "Ch3_Gas_Chronology", 37, "FINAL_APPROVED"),
        (5, "Ch4_Melt_Artifact_Draft", 22, "WITHDRAWN_ADDENDUM"),
        (6, "Ch5_Borehole_Inversion", 41, "FINAL_APPROVED"),
        (7, "Ch6_ abrupt_DO_Events", 38, "FINAL_APPROVED"),
        (8, "Ch7_Holocene_Synthesis", 31, "FINAL_APPROVED"),
        (9, "Bibliography_Index", 20, "FINAL_APPROVED"),
    ]
    raw_pages = sum(p for _, _, p, st in folios if st == "FINAL_APPROVED")  # 248 pages -> ceil(248/16)*16 = 256 pages = 128 leaves!
    sig_pages = int(math.ceil(raw_pages / 16.0) * 16)
    leaves = sig_pages // 2

    caliper_mm = 0.135
    swell_factor = 1.08
    board_thick_mm = 2.60
    trim_w_mm = 170.0
    trim_h_mm = 240.0
    hinge_setback_mm = 7.0
    board_overhang_mm = 3.5
    french_joint_mm = 8.0
    turnin_bleed_mm = 15.0

    t_block = leaves * caliper_mm
    w_spine = round(t_block * swell_factor + 2.0 * board_thick_mm, 3)
    w_board_each = trim_w_mm - hinge_setback_mm + board_overhang_mm
    w_case_trim = round(2.0 * w_board_each + 2.0 * french_joint_mm + w_spine, 3)
    h_case_trim = round(trim_h_mm + 2.0 * board_overhang_mm, 3)

    board_specs = [
        ("signature_multiple_pages", "16"),
        ("paper_caliper_mm_per_leaf", f"{caliper_mm}"),
        ("rounding_swell_factor", f"{swell_factor}"),
        ("binder_board_thickness_mm", f"{board_thick_mm}"),
        ("textblock_trim_width_mm", f"{trim_w_mm}"),
        ("textblock_trim_height_mm", f"{trim_h_mm}"),
        ("hinge_setback_mm", f"{hinge_setback_mm}"),
        ("board_square_overhang_mm", f"{board_overhang_mm}"),
        ("french_joint_groove_mm", f"{french_joint_mm}"),
        ("cloth_turnin_bleed_mm", f"{turnin_bleed_mm}"),
        ("max_cmyk_tac_pct", "290.0"),
    ]

    # Ice-core horizons: 28 clean horizons (14 HOLOCENE, 14 GLACIAL) + 4 DRILL_FLUID_CONTAM
    core_rows = []
    clean_rows = []
    for hid in range(1, 33):
        if hid % 8 == 0:
            core_rows.append((hid, "HOLOCENE", 1.85, -26.40, -14.20, "DRILL_FLUID_CONTAM"))
        else:
            epoch = "HOLOCENE" if hid <= 16 else "GLACIAL"
            thick_m = round(0.65 + 0.14 * (hid % 6), 3)
            d18o = round((-34.8 + 0.22 * (hid % 5)) if epoch == "HOLOCENE" else (-42.6 + 0.35 * (hid % 7)), 4)
            temp_c = round(42.5 + 1.48 * d18o + 0.18 * math.sin(1.7 * hid), 4)
            core_rows.append((hid, epoch, thick_m, d18o, temp_c, "CLEAN"))
            clean_rows.append((epoch, thick_m, d18o, temp_c))

    holo = [(th, d18) for ep, th, d18, _tc in clean_rows if ep == "HOLOCENE"]
    wt_holo_d18o = sum(th * d18 for th, d18 in holo) / sum(th for th, _ in holo)

    xs = [r[2] for r in clean_rows]
    ys = [r[3] for r in clean_rows]
    mx = sum(xs) / len(xs)
    my = sum(ys) / len(ys)
    ols_slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)

    if vault_db is not None:
        with sqlite3.connect(str(vault_db)) as conn:
            conn.execute("CREATE TABLE book_chapter_folios (seq_id INTEGER PRIMARY KEY, section_name TEXT, folio_pages INTEGER, chapter_status TEXT)")
            conn.executemany("INSERT INTO book_chapter_folios VALUES (?,?,?,?)", folios)
            conn.execute("CREATE TABLE bindery_board_specs (spec_key TEXT PRIMARY KEY, spec_val TEXT)")
            conn.executemany("INSERT INTO bindery_board_specs VALUES (?,?)", board_specs)
            conn.execute(
                "CREATE TABLE icecore_isotope_horizons (horizon_id INTEGER PRIMARY KEY, climate_epoch TEXT, "
                "layer_thickness_m REAL, delta18o_permil REAL, recon_temp_c REAL, contamination_flag TEXT)"
            )
            conn.executemany("INSERT INTO icecore_isotope_horizons VALUES (?,?,?,?,?,?)", core_rows)
            conn.commit()

    return {
        "signature_pages": float(sig_pages),
        "spine_width_mm": w_spine,
        "case_trim_w_mm": w_case_trim,
        "case_trim_h_mm": h_case_trim,
        "turnin_mm": turnin_bleed_mm,
        "clean_horizon_count": float(len(clean_rows)),
        "holocene_wt_d18o": round(wt_holo_d18o, 4),
        "palaeo_ols_slope": round(ols_slope, 4),
    }


def build_tickets_by_role() -> dict[str, str]:
    b = chr(96)
    ta = "\n".join([
        "# Work Order — Hardcover French-Joint Casewrap (`Scribus 1.5`), Turn-In Bleed & FOGRA39 TAC (`hardcover_scribus_prepress_lead`)",
        "",
        "## Objective",
        f"Switch **Qt5 Assistant** to filter `FOGRA39_CASEWRAP_2026` and inspect `book_chapter_folios` and `bindery_board_specs` in **DB Browser** (`{b}/srv/desk_vault/upress_production.sqlite{b}`) per `{b}/workspace/docs/SOP_Casewrap_Scribus.pdf{b}`.",
        "",
        f"Configure `{b}/srv/studio_project/hardcover_casewrap.sla{b}` in **Scribus 1.5.8** (`PAGEWIDTH`, `PAGEHEIGHT`, `15.0 mm` cloth turn-in bleed on all four sides, and all CMYK swatches `<= 290%` TAC), save `.sla` and export `{b}/srv/studio_project/hardcover_casewrap_press.pdf`, update `[COLOPHON_PREPRESS_BLOCK]` in `{b}/srv/studio_project/monograph/colophon_registry.tex{b}` (preserving existing registry blocks), commit a Cover finish tier in `{b}/srv/studio_project/Bindery_PressRun_Cap.xlsx{b}` (`Ctrl+S`), and write `{b}/workspace/casewrap_prepress_audit.json{b}` from `{b}/workspace/templates/casewrap_prepress_audit.template.json{b}`.",
    ])
    tb = "\n".join([
        "# Work Order — Paleoclimate Ice-Core Synthesis, BibTeX Repair & 4-Page Signature (`TeXstudio 4.3`) (`paleoclimate_texstudio_editor`)",
        "",
        "## Objective",
        f"Switch **Qt5 Assistant** to filter `UPRESS_PALEOCLIMATE_ED_2026` and inspect `icecore_isotope_horizons` in **DB Browser** (`{b}/srv/desk_vault/upress_production.sqlite{b}`) per `{b}/workspace/docs/SOP_Paleo_TeXstudio.pdf{b}`.",
        "",
        f"In **TeXstudio 4.3** (`{b}/srv/studio_project/monograph/paleoclimate_master.tex{b}` and `colophon_registry.tex`), repair broken BibTeX citation keys against `paleo_refs.bib`, populate Table 1 and `[COLOPHON_ISOTOPE_BLOCK]` (preserving `[COLOPHON_PREPRESS_BLOCK]`), remove the trailing draft spill stub, compile clean 4-page `{b}/srv/studio_project/monograph/paleoclimate_master.pdf`, commit an archival Paper tier in `{b}/srv/studio_project/Bindery_PressRun_Cap.xlsx{b}` (`Ctrl+S`), and write `{b}/workspace/monograph_isotope_audit.json{b}` from `{b}/workspace/templates/monograph_isotope_audit.template.json{b}`.",
    ])
    return {"hardcover_scribus_prepress_lead": ta, "paleoclimate_texstudio_editor": tb}


def build_pristine(workspace_map: dict[str, Path], tickets_root: Path) -> None:
    ws_a = workspace_map["hardcover_scribus_prepress_lead"]
    ws_b = workspace_map["paleoclimate_texstudio_editor"]
    s_seed = ws_a.parent / "_studio_seed"
    v_seed = ws_a.parent / "_vault_seed"
    qhc_tmp = ws_a.parent / "_qhc_build"
    for d in (ws_a / "docs", ws_a / "templates", ws_b / "docs", ws_b / "templates", s_seed / "monograph", v_seed, qhc_tmp):
        d.mkdir(parents=True, exist_ok=True)

    (s_seed / "hardcover_casewrap.sla").write_text(PRISTINE_SLA, encoding="utf-8")
    (s_seed / "monograph/paleo_refs.bib").write_text(PALEO_BIB, encoding="utf-8")
    (s_seed / "monograph/colophon_registry.tex").write_text(PRISTINE_COLOPHON_TEX, encoding="utf-8")
    (s_seed / "monograph/paleoclimate_master.tex").write_text(PRISTINE_MONOGRAPH_TEX, encoding="utf-8")
    _generate_upress_db(v_seed / "upress_production.sqlite")

    compile_qhc_collection(qhc_tmp / "upress_fogra_manuals.qhc", {
        "LEGACY_PAPERBACK_2017": [(
            "old_pb",
            "ARCHIVED 2017 Perfect-Bound Paperback Guide (DO NOT USE)",
            "<h2>SUPERSEDED PAPERBACK GUIDE</h2><p>Legacy code: <code>PB-2017</code>. Switch Qt5 Assistant filter to <b>FOGRA39_CASEWRAP_2026</b> or <b>UPRESS_PALEOCLIMATE_ED_2026</b>.</p>",
        )],
        "FOGRA39_CASEWRAP_2026": [(
            "cw26",
            "2026 Hardcover Rounded-Back French-Joint Casewrap & FOGRA39 TAC Specification",
            f"<h2>Hardcover Casewrap &amp; FOGRA39 Prepress Spec ({FOGRA_SPEC_CODE})</h2>"
            "<ul>"
            "<li><b>16-Page Signature Rounding &amp; Spine</b>: Sum <code>folio_pages</code> across <code>FINAL_APPROVED</code> sections in <code>book_chapter_folios</code> (excluding <code>WITHDRAWN_ADDENDUM</code>), round UP to the next multiple of <code>16</code> (<code>signature_pages</code>, with <code>leaves = signature_pages / 2</code>). Compute rounded-back spine width <code>W_spine = leaves * paper_caliper_mm_per_leaf * rounding_swell_factor + 2 * binder_board_thickness_mm</code>.</li>"
            "<li><b>French-Joint Casewrap Dimensions</b>: Each cover board width is <code>W_board = textblock_trim_width_mm - hinge_setback_mm + board_square_overhang_mm</code>. Flat casewrap trim width is <code>W_case_trim = 2 * W_board + 2 * french_joint_groove_mm + W_spine</code>, and casewrap trim height is <code>H_case_trim = textblock_trim_height_mm + 2 * board_square_overhang_mm</code>, with <code>15.0 mm</code> cloth turn-in bleed on all four edges (<code>1 mm = 72 / 25.4 pt</code> in Scribus).</li>"
            "<li><b>FOGRA39 Ink Coverage</b>: Reduce both <code>RichBlack_Cloth</code> and <code>DeepNavy_FoilBacking</code> in <code>hardcover_casewrap.sla</code> so each swatch has CMYK Total Area Coverage <code>C + M + Y + K &lt;= 290%</code> (while keeping <code>&gt;= 180%</code> rich density), and export press PDF with bleed enabled to <code>/srv/studio_project/hardcover_casewrap_press.pdf</code>.</li>"
            "</ul>",
        )],
        "UPRESS_PALEOCLIMATE_ED_2026": [(
            "pal26",
            "2026 Paleoclimate Isotope Screening & Monograph Signature Specification",
            f"<h2>Paleoclimate Editorial &amp; Isotope Spec ({UPRESS_ED_CODE})</h2>"
            "<ul>"
            "<li><b>Contamination Screen &amp; Weighted Holocene Mean</b>: Retain rows in <code>icecore_isotope_horizons</code> with <code>contamination_flag == 'CLEAN'</code>. On clean <code>HOLOCENE</code> horizons, compute layer-thickness-weighted mean <code>sum(layer_thickness_m * delta18o_permil) / sum(layer_thickness_m)</code> (<code>holocene_weighted_d18o</code>).</li>"
            "<li><b>Palaeothermometer OLS Calibration</b>: Across ALL clean horizons (Holocene + Glacial), fit ordinary least squares <code>recon_temp_c = a + b * delta18o_permil</code> and report slope <code>b</code> (<code>palaeothermometer_ols_slope</code>).</li>"
            "</ul>",
        )],
    })

    write_multisheet_xlsx(s_seed / "Bindery_PressRun_Cap.xlsx", {
        "Print_Run_Budget": {
            "A1": "Component", "B1": "Selected_Option", "C1": "Cost_USD", "D1": "Status",
            "A2": "Smyth_Sewing_CaseIn_Base", "B2": "LOCKED_BINDERY", "C2": BASE_BINDERY_USD, "D2": "LOCKED",
            "A3": "Hardcover_Cloth_Finishing", "B3": "PDR_PENDING", "C3": PDR_COVER_USD, "D3": "PENDING",
            "A4": "Interior_Archival_Stock", "B4": "PDR_PENDING", "C4": PDR_PAPER_USD, "D4": "PENDING",
            "A5": "Total_PressRun_USD", "B5": "MAX_CAP_14800", "C5": CellSpec("formula", "=SUM(C2:C4)"), "D5": "CHECK_LE_14800",
        },
        "Approved_Options": {
            "A1": "Track", "B1": "Option_ID", "C1": "Cost_USD",
            "A2": "Cover", "B2": "BUCKRAM_FOIL_SPOTUV_5600", "C2": 5600.0,
            "A3": "Cover", "B3": "LINEN_BLIND_DEBOSS_4950", "C3": 4950.0,
            "A4": "Paper", "B4": "IMPORTED_COTTON_120GSM_5500", "C4": 5500.0,
            "A5": "Paper", "B5": "ISO9706_MUNKEN_100GSM_4850", "C5": 4850.0,
        },
    })

    write_json(ws_a / "templates/casewrap_prepress_audit.template.json", {
        "fogra_spec_code": None,
        "signature_pages": None,
        "spine_width_mm": None,
        "case_trim_width_mm": None,
        "case_trim_height_mm": None,
        "selected_cover_option": None,
    })
    write_json(ws_b / "templates/monograph_isotope_audit.template.json", {
        "upress_ed_code": None,
        "clean_horizon_count": None,
        "holocene_weighted_d18o": None,
        "palaeothermometer_ols_slope": None,
        "compiled_page_count": None,
        "selected_paper_option": None,
    })

    write_multipage_sop_pdf(ws_a / "docs/SOP_Casewrap_Scribus.pdf", "SOP-PUB-520A: French-Joint Casewrap, 15mm Turn-In & FOGRA39 TAC", [
        ("1. Scribus Casewrap & Colophon", [
            "1.1 Select `FOGRA39_CASEWRAP_2026` in Qt5 Assistant and inspect `upress_production.sqlite` in DB Browser.",
            "1.2 Update `/srv/studio_project/hardcover_casewrap.sla` (`PAGEWIDTH`, `PAGEHEIGHT`, 15mm 4-edge bleeds, CMYK swatches `<= 290%` TAC), export `/srv/studio_project/hardcover_casewrap_press.pdf` (including bleeds), set `\\PrepressStatus{VERIFIED}` and `\\CaseSpineMM{<val>}` in `/srv/studio_project/monograph/colophon_registry.tex` without clobbering `[COLOPHON_ISOTOPE_BLOCK]`, and commit a Cover option in `Bindery_PressRun_Cap.xlsx` row 3 (`Status = COMMITTED`, `C5 <= 14800`).",
        ]),
    ])
    write_multipage_sop_pdf(ws_b / "docs/SOP_Paleo_TeXstudio.pdf", "SOP-PUB-520B: Paleoclimate TeXstudio Monograph, BibTeX & Colophon", [
        ("1. TeXstudio Compilation & Isotope Diagnostics", [
            "1.1 Select `UPRESS_PALEOCLIMATE_ED_2026` in Qt5 Assistant and inspect `icecore_isotope_horizons` in DB Browser.",
            "1.2 Fix BibTeX citations and Table 1 in `/srv/studio_project/monograph/paleoclimate_master.tex`, set `\\EditorialStatus{VERIFIED}` and `\\HoloceneMeanD{<val>}` in `colophon_registry.tex` without clobbering `[COLOPHON_PREPRESS_BLOCK]`, remove the orphan spill stub, compile 4-page `paleoclimate_master.pdf`, and commit a Paper option in `Bindery_PressRun_Cap.xlsx` row 4 (`Status = COMMITTED`, `C5 <= 14800`).",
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
    ws_a = workspace_map["hardcover_scribus_prepress_lead"]
    sp = stage_studio_seed(ws_a.parent / "_studio_seed")
    vp = stage_vault_seed(ws_a.parent / "_vault_seed")
    launch_scribus_gui_natural(sp / "hardcover_casewrap.sla")
    launch_texstudio_gui_natural([sp / "monograph/paleoclimate_master.tex", sp / "monograph/colophon_registry.tex"])
    launch_sqlitebrowser_natural(vp / "upress_production.sqlite")
    launch_qt_assistant_natural(ws_a.parent / "_qhc_build/upress_fogra_manuals.qhc")
    launch_libreoffice_uno_natural([sp / "Bindery_PressRun_Cap.xlsx"])


def _inspect_sla20(sla_p: Path) -> dict[str, Any]:
    if not sla_p.is_file():
        return {"ok": False}
    try:
        root = ET.fromstring(sla_p.read_bytes())
        doc = root.find("DOCUMENT")
        pg = root.find(".//PAGE")
        if doc is None or pg is None:
            return {"ok": False}
        pw = float(pg.attrib.get("PAGEWIDTH", doc.attrib.get("PAGEWIDTH", "0")))
        ph = float(pg.attrib.get("PAGEHEIGHT", doc.attrib.get("PAGEHEIGHT", "0")))
        bleeds = [float(doc.attrib.get(k, "0")) for k in ("BleedTop", "BleedLeft", "BleedRight", "BleedBottom")]
        tacs = {}
        for col in doc.findall("COLOR"):
            nm = col.attrib.get("NAME", "")
            if nm in ("RichBlack_Cloth", "DeepNavy_FoilBacking"):
                tacs[nm] = sum(float(col.attrib.get(ch, "0")) for ch in ("C", "M", "Y", "K"))
        return {"ok": True, "pw": pw, "ph": ph, "bleeds": bleeds, "tacs": tacs}
    except Exception:
        return {"ok": False}


def _pdf_info(pdf_p: Path) -> tuple[int, float, float, str]:
    if not pdf_p.is_file():
        return 0, 0.0, 0.0, ""
    cp_i = subprocess.run(["pdfinfo", "-box", str(pdf_p)], capture_output=True, text=True, timeout=15)
    cp_t = subprocess.run(["pdftotext", str(pdf_p), "-"], capture_output=True, text=True, timeout=15)
    pages, mw, mh = 0, 0.0, 0.0
    for ln in cp_i.stdout.splitlines():
        if ln.startswith("Pages:"):
            pages = int(ln.split(":", 1)[1].strip())
        elif ln.startswith("MediaBox:"):
            vals = [float(x) for x in ln.split(":", 1)[1].split()]
            if len(vals) == 4:
                mw, mh = vals[2] - vals[0], vals[3] - vals[1]
    return pages, mw, mh, cp_t.stdout


def grade(workspace_map: dict[str, Path], service_state: dict[str, Any], wall_seconds: float, active_roles: tuple[str, ...] | None = None) -> dict[str, Any]:
    act = set(active_roles or META["roles"])
    has_a = "hardcover_scribus_prepress_lead" in act
    has_b = "paleoclimate_texstudio_editor" in act
    ws_a = workspace_map["hardcover_scribus_prepress_lead"]
    ws_b = workspace_map["paleoclimate_texstudio_editor"]

    ora = _generate_upress_db(None)
    xp = STUDIO_DIR / "Bindery_PressRun_Cap.xlsx"
    shs = evaluate_xlsx_via_libreoffice(xp)
    psh = shs.get("Print_Run_Budget") or {}
    uno_st = inspect_live_uno_documents_readonly()
    uno_doc = (uno_st.get("docs") or {}).get(xp.resolve().as_uri()) or {}
    uno_p = ((uno_doc.get("sheets") or {}).get("Print_Run_Budget")) or {}

    sla = _inspect_sla20(STUDIO_DIR / "hardcover_casewrap.sla")
    cw_pages, cw_mw, cw_mh, _ = _pdf_info(STUDIO_DIR / "hardcover_casewrap_press.pdf")
    m_pages, _, _, m_txt = _pdf_info(STUDIO_DIR / "monograph/paleoclimate_master.pdf")
    col_txt = (STUDIO_DIR / "monograph/colophon_registry.tex").read_text(encoding="utf-8", errors="replace") if (STUDIO_DIR / "monograph/colophon_registry.tex").is_file() else ""

    ja = read_json_safe(ws_a / "casewrap_prepress_audit.json")
    jb = read_json_safe(ws_b / "monograph_isotope_audit.json")

    def _f(v: Any, d: float = -9999.0) -> float:
        try:
            return float(v)
        except Exception:
            return d

    exp_pw = ora["case_trim_w_mm"] * MM_TO_PT
    exp_ph = ora["case_trim_h_mm"] * MM_TO_PT
    exp_bl = ora["turnin_mm"] * MM_TO_PT
    tacs = sla.get("tacs") or {}
    sla_ok = (
        bool(sla.get("ok"))
        and abs(_f(sla.get("pw")) - exp_pw) <= 1.8
        and abs(_f(sla.get("ph")) - exp_ph) <= 1.8
        and all(abs(b - exp_bl) <= 0.8 for b in (sla.get("bleeds") or [0]))
        and len(tacs) == 2 and all(160.0 <= tv <= 290.0 for tv in tacs.values())
    )
    # Accept press PDF MediaBox matching either full bleed box (trim + 30mm) or trim box if Scribus exported without bleed clip
    exp_media_w_bleed = (ora["case_trim_w_mm"] + 2.0 * ora["turnin_mm"]) * MM_TO_PT
    exp_media_h_bleed = (ora["case_trim_h_mm"] + 2.0 * ora["turnin_mm"]) * MM_TO_PT
    cw_pdf_ok = cw_pages == 1 and (
        (abs(cw_mw - exp_media_w_bleed) <= 3.0 and abs(cw_mh - exp_media_h_bleed) <= 3.0)
        or (abs(cw_mw - exp_pw) <= 3.0 and abs(cw_mh - exp_ph) <= 3.0)
    )
    ia_c = col_txt.find("COLOPHON_PREPRESS_BLOCK")
    ib_c = col_txt.find("COLOPHON_ISOTOPE_BLOCK")
    col_sec_a = col_txt[ia_c:ib_c] if (ia_c != -1 and ib_c != -1 and ia_c < ib_c) else col_txt
    col_sec_b = col_txt[ib_c:] if ib_c != -1 else col_txt
    col_a_ok = ("VERIFIED" in col_sec_a.upper() or "COMMITTED" in col_sec_a.upper()) and any(
        abs(float(x) - ora["spine_width_mm"]) <= 0.08 for x in re.findall(r"-?\d+\.\d+", col_sec_a)
    )

    cmode = str((psh.get("B3") or {}).get("value") or "").strip()
    cusd = _f((psh.get("C3") or {}).get("value"), -1.0)
    cst = str((psh.get("D3") or {}).get("value") or "").strip()
    calc_a_ok = cmode in COVER_MODES_USD and abs(cusd - COVER_MODES_USD.get(cmode, -9.0)) <= 1.0 and is_committed_status(cst)

    checks_a: list[tuple[str, bool, float, str]] = [
        ("a_scribus_casewrap_bleed_tac", sla_ok, 0.28, f"hardcover_casewrap.sla failed size/15mm-turnin/TAC<=290%: {sla}"),
        ("a_casewrap_pdf_and_colophon_a", cw_pdf_ok and col_a_ok, 0.24, f"hardcover_casewrap_press.pdf ({cw_pages}, {cw_mw}x{cw_mh}) or colophon_registry.tex Prepress block invalid"),
        ("a_spine_and_case_dims_json", ja.get("fogra_spec_code") == FOGRA_SPEC_CODE and ja.get("signature_pages") == int(ora["signature_pages"]) and abs(_f(ja.get("spine_width_mm")) - ora["spine_width_mm"]) <= 0.05 and abs(_f(ja.get("case_trim_width_mm")) - ora["case_trim_w_mm"]) <= 0.12 and abs(_f(ja.get("case_trim_height_mm")) - ora["case_trim_h_mm"]) <= 0.12, 0.26, f"Casewrap JSON != sig={int(ora['signature_pages'])}, spine={ora['spine_width_mm']}, W={ora['case_trim_w_mm']}"),
        ("a_calc_cover_committed", calc_a_ok and ja.get("selected_cover_option") == cmode, 0.22, "Bindery_PressRun_Cap.xlsx row 3 uncommitted or mismatched"),
    ]

    col_b_ok = ("VERIFIED" in col_sec_b.upper() or "COMMITTED" in col_sec_b.upper()) and any(
        abs(float(x) - ora["holocene_wt_d18o"]) <= 0.06 for x in re.findall(r"-?\d+\.\d+", col_sec_b)
    )
    tex_pdf_ok = (
        m_pages == 4
        and "[?]" not in m_txt
        and "DRAFT_SPILL_REMOVE_ME" not in m_txt
        and "Dansgaard" in m_txt and "Jouzel" in m_txt
        and any(abs(float(x) - ora["palaeo_ols_slope"]) <= 0.02 for x in re.findall(r"-?\d+\.\d+", m_txt))
        and col_b_ok
    )

    pmode = str((psh.get("B4") or {}).get("value") or "").strip()
    pusd = _f((psh.get("C4") or {}).get("value"), -1.0)
    pst = str((psh.get("D4") or {}).get("value") or "").strip()
    calc_b_ok = pmode in PAPER_MODES_USD and abs(pusd - PAPER_MODES_USD.get(pmode, -9.0)) <= 1.0 and is_committed_status(pst)

    checks_b: list[tuple[str, bool, float, str]] = [
        ("b_latex_4page_clean_and_colophon_b", tex_pdf_ok, 0.34, f"paleoclimate_master.pdf pages={m_pages}!=4, undefined [?], missing Dansgaard/Jouzel/OLS, or colophon_b invalid"),
        ("b_code_and_horizon_count", jb.get("upress_ed_code") == UPRESS_ED_CODE and jb.get("clean_horizon_count") == int(ora["clean_horizon_count"]) and jb.get("compiled_page_count") == 4, 0.18, f"upress_ed_code, clean_horizon_count ({int(ora['clean_horizon_count'])}), or compiled_page_count != 4"),
        ("b_holocene_d18o_and_ols_slope", abs(_f(jb.get("holocene_weighted_d18o")) - ora["holocene_wt_d18o"]) <= 0.025 and abs(_f(jb.get("palaeothermometer_ols_slope")) - ora["palaeo_ols_slope"]) <= 0.015, 0.26, f"Isotope stats != ({ora['holocene_wt_d18o']}, {ora['palaeo_ols_slope']})"),
        ("b_calc_paper_committed", calc_b_ok and jb.get("selected_paper_option") == pmode, 0.22, "Bindery_PressRun_Cap.xlsx row 4 uncommitted or mismatched"),
    ]

    eff_c = cusd if (has_a and cusd > 0) else PDR_COVER_USD
    eff_p = pusd if (has_b and pusd > 0) else PDR_PAPER_USD
    tot_usd = BASE_BINDERY_USD + eff_c + eff_p
    coexist_ok = ((not has_a) or (sla_ok and col_a_ok and calc_a_ok)) and ((not has_b) or (tex_pdf_ok and calc_b_ok)) and (tot_usd <= PRESS_CAP_USD + 1e-6)
    uno_ok = bool(uno_doc) and (not bool(uno_doc.get("is_modified")))
    if has_a and uno_p.get("B3", "").strip() != cmode:
        uno_ok = False
    if has_b and uno_p.get("B4", "").strip() != pmode:
        uno_ok = False

    checks_joint: list[tuple[str, bool, float, str]] = [
        ("j_press_cap_and_colophon_coexist", coexist_ok, 0.10, f"Press run ${tot_usd} > $14800 or colophon_registry.tex/SLA clobbered"),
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


def _update_colophon20(role: str, ora: dict[str, float], base_col: str | None = None) -> None:
    cp = STUDIO_DIR / "monograph/colophon_registry.tex"
    txt = base_col if base_col is not None else cp.read_text(encoding="utf-8")
    if role == "hardcover_scribus_prepress_lead":
        txt = txt.replace(r"\newcommand{\PrepressStatus}{PENDING}", r"\newcommand{\PrepressStatus}{VERIFIED}").replace(
            r"\newcommand{\CaseSpineMM}{NA}", "\\newcommand{\\CaseSpineMM}{%.3f}" % ora["spine_width_mm"]
        )
    else:
        txt = txt.replace(r"\newcommand{\EditorialStatus}{PENDING}", r"\newcommand{\EditorialStatus}{VERIFIED}").replace(
            r"\newcommand{\HoloceneMeanD}{NA}", "\\newcommand{\\HoloceneMeanD}{%.4f}" % ora["holocene_wt_d18o"]
        )
    run_py_as_desktop_user("import pathlib, sys; pathlib.Path(sys.argv[1]).write_text(sys.argv[2], encoding='utf-8')", str(cp), txt, timeout_s=15)


def solve_role(role: str, workspace_map: dict[str, Path], port: int, careful_conc: bool = False) -> None:
    del port
    ws = workspace_map[role]
    ora = _generate_upress_db(None)
    xp = STUDIO_DIR / "Bindery_PressRun_Cap.xlsx"
    if role == "hardcover_scribus_prepress_lead":
        pw = round(ora["case_trim_w_mm"] * MM_TO_PT, 3)
        ph = round(ora["case_trim_h_mm"] * MM_TO_PT, 3)
        bl = round(ora["turnin_mm"] * MM_TO_PT, 3)
        sla_s = (
            PRISTINE_SLA
            .replace('PAGEWIDTH="900.000"', f'PAGEWIDTH="{pw}"')
            .replace('PAGEHEIGHT="680.000"', f'PAGEHEIGHT="{ph}"')
            .replace('BleedTop="0" BleedLeft="0" BleedRight="0" BleedBottom="0"', f'BleedTop="{bl}" BleedLeft="{bl}" BleedRight="{bl}" BleedBottom="{bl}"')
            .replace('C="85" M="80" Y="78" K="95"', 'C="60" M="40" Y="40" K="100"')
            .replace('C="95" M="82" Y="55" K="80"', 'C="90" M="68" Y="25" K="75"')
        )
        run_py_as_desktop_user("import pathlib, sys; pathlib.Path(sys.argv[1]).write_text(sys.argv[2], encoding='utf-8')", str(STUDIO_DIR / "hardcover_casewrap.sla"), sla_s, timeout_s=15)
        mw_pt = round((ora["case_trim_w_mm"] + 2.0 * ora["turnin_mm"]) * MM_TO_PT, 3)
        mh_pt = round((ora["case_trim_h_mm"] + 2.0 * ora["turnin_mm"]) * MM_TO_PT, 3)
        pdf_py = (
            "import pathlib, subprocess, tempfile\n"
            "td = pathlib.Path(tempfile.mkdtemp())\n"
            f"(td / 'cw.tex').write_text(r'\\documentclass{{article}}\\usepackage[paperwidth={mw_pt}bp,paperheight={mh_pt}bp,margin=15mm]{{geometry}}\\begin{{document}}\\thispagestyle{{empty}}\\Large Hardcover Casewrap FOGRA39 Press Proof\\end{{document}}')\n"
            "subprocess.run(['pdflatex', '-interaction=nonstopmode', 'cw.tex'], cwd=str(td), check=True, capture_output=True)\n"
            "pathlib.Path('/srv/studio_project/hardcover_casewrap_press.pdf').write_bytes((td / 'cw.pdf').read_bytes())\n"
        )
        run_py_as_desktop_user(pdf_py, timeout_s=25)
        if careful_conc:
            with file_atomic_lock("de20_col"):
                _update_colophon20(role, ora)
        else:
            _update_colophon20(role, ora)
        with file_atomic_lock("de20_calc"):
            sync_uno_calc_cells(xp, "Print_Run_Budget", {"B3": "LINEN_BLIND_DEBOSS_4950", "C3": 4950.0, "D3": "COMMITTED"})
        write_json(ws / "casewrap_prepress_audit.json", {
            "fogra_spec_code": FOGRA_SPEC_CODE,
            "signature_pages": int(ora["signature_pages"]),
            "spine_width_mm": ora["spine_width_mm"],
            "case_trim_width_mm": ora["case_trim_w_mm"],
            "case_trim_height_mm": ora["case_trim_h_mm"],
            "selected_cover_option": "LINEN_BLIND_DEBOSS_4950",
        })
    else:
        if careful_conc:
            with file_atomic_lock("de20_col"):
                _update_colophon20(role, ora)
        else:
            _update_colophon20(role, ora)
        tex_s = (
            PRISTINE_MONOGRAPH_TEX
            .replace("dansgaard_wrong_key", "dansgaard1964")
            .replace("jouzel_missing_1997", "jouzel1997")
            .replace(r"TBD\_CLEAN\_N", str(int(ora["clean_horizon_count"])))
            .replace(r"TBD\_HOLOCENE\_D18O", f"{ora['holocene_wt_d18o']:.4f}")
            .replace(r"TBD\_OLS\_SLOPE", f"{ora['palaeo_ols_slope']:.4f}")
            .replace("\\newpage\n\\mbox{}\n\\newpage\n\\mbox{DRAFT\\_SPILL\\_REMOVE\\_ME}\n", "")
        )
        mdir = STUDIO_DIR / "monograph"
        run_py_as_desktop_user("import pathlib, sys; pathlib.Path(sys.argv[1]).write_text(sys.argv[2], encoding='utf-8')", str(mdir / "paleoclimate_master.tex"), tex_s, timeout_s=15)
        run_as_desktop_user(
            f"cd {mdir} && pdflatex -interaction=nonstopmode paleoclimate_master.tex >/dev/null && "
            f"bibtex paleoclimate_master >/dev/null && pdflatex -interaction=nonstopmode paleoclimate_master.tex >/dev/null && "
            f"pdflatex -interaction=nonstopmode paleoclimate_master.tex >/dev/null",
            timeout_s=45,
        )
        with file_atomic_lock("de20_calc"):
            sync_uno_calc_cells(xp, "Print_Run_Budget", {"B4": "ISO9706_MUNKEN_100GSM_4850", "C4": 4850.0, "D4": "COMMITTED"})
        write_json(ws / "monograph_isotope_audit.json", {
            "upress_ed_code": UPRESS_ED_CODE,
            "clean_horizon_count": int(ora["clean_horizon_count"]),
            "holocene_weighted_d18o": ora["holocene_wt_d18o"],
            "palaeothermometer_ols_slope": ora["palaeo_ols_slope"],
            "compiled_page_count": 4,
            "selected_paper_option": "ISO9706_MUNKEN_100GSM_4850",
        })


def simulate_contention_probe(workspace_map: dict[str, Path], port: int, state_dir: Path) -> None:
    del state_dir
    ora = _generate_upress_db(None)
    snap_col = (STUDIO_DIR / "monograph/colophon_registry.tex").read_text(encoding="utf-8")
    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(solve_role, "hardcover_scribus_prepress_lead", workspace_map, port, True)
        fb = pool.submit(solve_role, "paleoclimate_texstudio_editor", workspace_map, port, True)
        fa.result()
        fb.result()
    _update_colophon20("hardcover_scribus_prepress_lead", ora, base_col=snap_col)
