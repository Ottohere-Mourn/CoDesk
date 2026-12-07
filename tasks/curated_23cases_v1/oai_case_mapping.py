"""Canonical software-interface audit & `OpenAppInterfaces` (`oai`) mapping across `SELECTED_47_IDS` + `ALL_SN_IDS` (59 Selected cases)."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class CaseOaiConfig:
    task_id: str
    family: str
    reworked: bool
    oai_apps: tuple[str, ...]
    studio_dir: str
    uno_pipe: str
    previous_boundary: str
    rationale: str
    extra_blocked_paths: tuple[str, ...] = ()
    restricted_sqlite_tables: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["oai_apps"] = list(self.oai_apps)
        d["extra_blocked_paths"] = list(self.extra_blocked_paths)
        d["restricted_sqlite_tables"] = list(self.restricted_sqlite_tables)
        return d


GLOBAL_BLOCKED_PATHS: tuple[str, ...] = (
    "portal.sqlite",
    "vdr_store.sqlite",
    "*.qhc",
    "*.qch",
    "/opt/shared_backend",
    "/opt/ac_state",
    "/opt/nf3_state",
    "/opt/de1_state",
    "/opt/gf_state",
    "/opt/og_state",
    "/opt/aw_state",
    "/opt/nf_state",
    "/run/user/1000/x99.auth",
    "/home/user/.config/chromium",
    "/home/studio_ui/.config/chromium",
    "/srv/studio_project/exhibits/",
    "hero_reference_grade.png",
    "hero_reference_still.png",
    "lens_plumbline_calib.png",
    "Spindle_Chatter_Lobes_TRT160.png",
)


OAI_CASE_CONFIGS: tuple[CaseOaiConfig, ...] = (
    # --- 1. Novel-Frontier v3 (5/5 reworked from artificial `/srv/studio_project:ro`) ---
    CaseOaiConfig("NF3-01", "nf_v3", True, ("workstation", "kicad"), "/srv/studio_project", "nf3_uno_pipe",
                  "Hard `:ro` mount on `/srv/studio_project` banning pcbnew scripting",
                  "Exposes native KiCad 6 `pcbnew` placement & pad-clearance SDK on `0600` `.kicad_pcb` with live `:99` `pcbnew` lock."),
    CaseOaiConfig("NF3-03", "nf_v3", True, ("workstation", "fontforge"), "/srv/studio_project", "nf3_uno_pipe",
                  "Hard `:ro` mount on `/srv/studio_project` banning FontForge scripting",
                  "Exposes native `FontForge` glyph width/vertical metric & `.otf` compiler on `0600` `.sfd` with live `:99` lock."),
    CaseOaiConfig("NF3-08", "nf_v3", True, ("workstation", "freecad"), "/srv/studio_project", "nf3_uno_pipe",
                  "Hard `:ro` mount on `/srv/studio_project` banning FreeCAD B-Rep scripting",
                  "Exposes native `FreeCAD` OpenCASCADE parametric recompute & boolean clash SDK on `0600` `.FCStd` with live `:99` lock."),
    CaseOaiConfig("NF3-12", "nf_v3", True, ("workstation", "office"), "/srv/studio_project", "nf3_uno_pipe",
                  "Hard `:ro` mount on `/srv/studio_project` banning `openpyxl`/UNO batching",
                  "Exposes MS-Office-parity `oai office` with live `:99` `LOCKED_BY_LIVE_GUI` & UNO sync alongside XKB DE/US contention."),
    CaseOaiConfig("NF3-14", "nf_v3", True, ("workstation", "office"), "/srv/studio_project", "nf3_uno_pipe",
                  "Hard `:ro` mount on `/srv/studio_project` Calc schedules",
                  "Keeps `.qhc` manuals strictly GUI-only in `Qt5 Assistant` while enabling `oai office` + live lock on Calc schedules."),

    # --- 2. Domain-Expansion v1 (7/7 reworked from `:ro` `/srv/studio_project` + `0700` `/srv/desk_vault`) ---
    CaseOaiConfig("DE-01", "de_v1", True, ("workstation", "sci_forensics", "db_tex_music"), "/srv/studio_project", "de1_uno_pipe",
                  "Hard `:ro` on `.pdb` and unmounted `0700` on ITC `.sqlite`",
                  "Exposes real `PyMOL` pocket/mutagenesis & `AutoDock Vina` SDK + `SQLite` query while keeping `Jalview` MSA visual on `:99`.",
                  extra_blocked_paths=("erbb_ortholog_alignment.fa",)),
    CaseOaiConfig("DE-05", "de_v1", True, ("workstation", "freecad", "db_tex_music", "office"), "/srv/studio_project", "de1_uno_pipe",
                  "Hard `:ro` on `.FCStd` & Calc and unmounted `0700` on force-trial `.sqlite`",
                  "Exposes `FreeCAD` parametric clevis SDK, `SQLite` force-trial query, and `Calc` UNO sync while `CoppeliaSim` `.ttt` stays `:99` GUI."),
    CaseOaiConfig("DE-10", "de_v1", True, ("workstation", "gamedev", "db_tex_music"), "/srv/studio_project", "de1_uno_pipe",
                  "Hard `:ro` on Godot/Tiled project and `0700` on playtest `.sqlite`",
                  "Exposes `Tiled` `.tmx` layer/reachability & `godot3-server` headless sim + `SQLite` telemetry alongside `:99` Godot/Tiled editors."),
    CaseOaiConfig("DE-18", "de_v1", True, ("workstation", "sci_forensics", "db_tex_music", "office"), "/srv/studio_project", "de1_uno_pipe",
                  "Hard `:ro` on R/CSV/Calc and `0700` on psychometrics `.sqlite`",
                  "Exposes `Rscript`, `SQLite`, and `Calc` UNO sync while keeping `.qhc` manuals & `LabPlot`/`RKWard` windows on `:99`."),
    CaseOaiConfig("DE-20", "de_v1", True, ("workstation", "vector_prepress", "db_tex_music", "office"), "/srv/studio_project", "de1_uno_pipe",
                  "Hard `:ro` on Scribus `.sla`/LaTeX and `0700` on bindery `.sqlite`",
                  "Exposes `Scribus` bleed/CMYK-TAC preflight, `pdflatex+bibtex` compiler, `SQLite`, and `Calc` UNO sync."),
    CaseOaiConfig("DE-21", "de_v1", True, ("workstation", "media_nle", "raster", "vector_prepress", "db_tex_music", "office"), "/srv/studio_project", "de1_uno_pipe",
                  "Hard `:ro` on `.mlt`/`.ora`/`.sla` and `0700` on mastering `.sqlite`",
                  "Exposes `Shotcut/MLT` `melt` conform, `Krita .ora` layer stack, `Scribus` CMYK preflight, `SQLite`, and `Calc` UNO sync."),
    CaseOaiConfig("DE-22", "de_v1", True, ("workstation", "gamedev", "raster", "db_tex_music", "office"), "/srv/studio_project", "de1_uno_pipe",
                  "Hard `:ro` on `.tmx`/`.ora`/Godot and `0700` on stealth `.sqlite`",
                  "Exposes `Tiled` BFS/paint, `godot3-server` sim, `.ora` HUD layer stack, `SQLite`, and `Calc` UNO sync."),

    # --- 3. Authentic-Workstation v1 (5/5 reworked from `mount_studio_ro=True` / unverified web viewports) ---
    CaseOaiConfig("AW-12", "aw_v1", True, ("workstation", "web_frontend"), "/srv/studio_project", "aw_uno_pipe",
                  "Open `/workspace` web coding without multi-viewport DOM collision preflight",
                  "Adds `web_frontend` multi-viewport overflow/collision preflight while keeping `:99` reference SPA `HttpOnly`-isolated."),
    CaseOaiConfig("AW-14", "aw_v1", True, ("workstation", "raster", "vector_prepress"), "/srv/studio_project", "aw_uno_pipe",
                  "`mount_studio_ro=True` + `0700 /opt/aw14_masters` banning GIMP/Inkscape batching",
                  "Exposes real GIMP Script-Fu `.xcf` & `inkscape --query-all` bbox/export interfaces with live `:99` window lock."),
    CaseOaiConfig("AW-15", "aw_v1", True, ("workstation", "qt_ui_l10n"), "/srv/studio_project", "aw_uno_pipe",
                  "`mount_studio_ro=True` banning `PyQt5.uic` widget updates & `.ts` batching",
                  "Exposes `qt_ui_l10n` offscreen clipping audit, `.ui` widget bounds & `lrelease` `.qm` build with live `:99` Designer/Linguist lock."),
    CaseOaiConfig("AW-19", "aw_v1", True, ("workstation", "office"), "/srv/studio_project", "aw_uno_pipe",
                  "`mount_studio_ro=True` forcing manual mouse cell entry across 56 PO/lease rows",
                  "Exposes `oai office` batch/UNO sync with Windows `WinError 32`-parity `LOCKED_BY_LIVE_GUI` on open Calc & Writer windows."),
    CaseOaiConfig("AW-20", "aw_v1", True, ("workstation", "freecad", "raster", "vector_prepress", "office"), "/srv/studio_project", "aw_uno_pipe",
                  "`mount_studio_ro=True` banning FreeCAD B-Rep & GIMP overlay batching",
                  "Exposes `FreeCAD` B-Rep/STEP, `GIMP` `.xcf`, `Inkscape`, and `Calc` interfaces with live `:99` GUI lock."),

    # --- 4. Authentic-Collab v1 (4/4 reworked from unmounted `ecee95c3` / unguarded raw `rw` `3c24981e` + split-home fonts) ---
    CaseOaiConfig("AC-04", "ac_v1", True, ("workstation", "blender", "raster", "media_nle", "office"), "/srv/studio_project", "ac_uno_pipe",
                  "Previously unmounted (`ecee95c3`) then raw unguarded `rw` (`3c24981e`) without live GUI lock",
                  "Protects `.blend`/`.xcf` as `0600` engine-managed + `LOCKED_BY_LIVE_GUI`, exposes `Blender VSE`, `GIMP`, `EBU R128` mastering & `office`."),
    CaseOaiConfig("AC-15", "ac_v1", True, ("workstation", "qgis", "office"), "/srv/studio_project", "ac_uno_pipe",
                  "Previously unmounted then raw unguarded `rw` on `.qgs`/Calc/Writer",
                  "Protects `.qgs` (`0600`) via real `OGR/GDAL` corridor/DEM adapter + `office` live lock while keeping hydraulic chart visual on `:99`."),
    CaseOaiConfig("AC-18", "ac_v1", True, ("workstation", "freecad", "vector_prepress", "office"), "/srv/studio_project", "ac_uno_pipe",
                  "Previously unmounted then raw unguarded `rw` allowing regex SVG/ZIP edits",
                  "Protects `.FCStd` & `.svg` (`0600`) via native `FreeCAD` B-Rep/STEP + `Inkscape` bbox/export + `office` live lock; FRF lobe chart stays visual."),
    CaseOaiConfig("AC-19", "ac_v1", True, ("workstation", "fontforge", "raster", "qt_ui_l10n", "office"), "/srv/studio_project", "ac_uno_pipe",
                  "Split CLI/GUI `$HOME` prevented installing repaired `.ttf` font into `:99` Qt5 Designer",
                  "Bridges `~/.local/share/fonts` (`install_user_font` + `fc-cache`) + real `PyQt5.uic` offscreen clipping audit + `GIMP` + `office`."),

    # --- 5. GDPx-Frontier v1 & v2 (6/6 reworked from total `0700 /srv/desk_studio` CLI isolation) ---
    CaseOaiConfig("GF-04", "gf_v1", True, ("workstation", "office"), "/srv/desk_studio", "gf1_uno_pipe",
                  "Total `0700 /srv/desk_studio` isolation forcing manual mouse entry on large QoE workbook",
                  "Keeps 360-file `vdr_store.sqlite` & PDFs strictly GUI/browser-only while enabling `oai office` + live UNO lock on QoE Calc & SPA Writer.",
                  extra_blocked_paths=("Executed_SPA_and_TermSheet.pdf",)),
    CaseOaiConfig("GF-06", "gf_v1", True, ("workstation", "raster", "db_tex_music", "media_nle", "office"), "/srv/desk_studio", "gf1_uno_pipe",
                  "Total `0700 /srv/desk_studio` isolation banning MuseScore `.mscx` & SoX/FFmpeg audio tools",
                  "Keeps `hero_reference_grade.png` strictly visual while exposing `MuseScore 3` transpose, `ebur128`/hum DSP, and `Writer` UNO sync."),
    CaseOaiConfig("GF2-03", "gf_v2", True, ("workstation", "raster", "db_tex_music", "office"), "/srv/desk_studio", "gf2_uno_pipe",
                  "Total `0700 /srv/desk_studio` isolation blocking SQLite LIMS queries & Calc batching",
                  "Exposes `ImageJ` 16-bit ROI densitometry, `SQLite` cycler LIMS query & `Calc` UNO sync while keeping `.qhc` & dry-room PDF on `:99` GUI.",
                  extra_blocked_paths=("TEM_Session_and_DryRoom_Log.pdf",)),
    CaseOaiConfig("GF2-05", "gf_v2", True, ("workstation", "freecad", "vector_prepress", "office"), "/srv/desk_studio", "gf2_uno_pipe",
                  "Total `0700 /srv/desk_studio` isolation blocking `FreeCAD`/`CalculiX`/`Inkscape` automation",
                  "Exposes `FreeCAD` parametric B-Rep + `CalculiX ccx` FEM + `Inkscape` GD&T + `Calc` UNO sync while chatter lobe chart stays visual.",
                  extra_blocked_paths=("TRT160_Rotary_Envelope_and_FEM_Spec.pdf",)),
    CaseOaiConfig("GF2-06", "gf_v2", True, ("workstation", "blender", "raster", "media_nle", "office"), "/srv/desk_studio", "gf2_uno_pipe",
                  "Total `0700 /srv/desk_studio` isolation blocking `Blender` scene inspection & `-24 LUFS` audio DSP",
                  "Keeps reference still & plumbline chart visual while exposing `Blender` 3D scene, `ebur128` mastering, and `Writer` UNO sync."),
    CaseOaiConfig("GF2-07", "gf_v2", True, ("workstation", "sci_forensics", "db_tex_music", "office"), "/srv/desk_studio", "gf2_uno_pipe",
                  "Total `0700 /srv/desk_studio` isolation blocking `tshark` CLI dissection",
                  "Exposes `tshark` flow summary, `SQLite` IAM query (enforcing `deception_canaries` RoE block!), and `Writer` UNO sync.",
                  restricted_sqlite_tables=("deception_canaries",)),

    # --- 6. Omni-Games v1: OM-12 reworked; OG-16 Minetest kept pure 3D GUI ---
    CaseOaiConfig("OM-12", "og_v1", True, ("workstation", "sci_forensics", "raster", "db_tex_music", "office"), "/srv/desk_studio", "og_uno_pipe",
                  "Total `0700 /srv/desk_studio` isolation blocking `tshark`, `ImageJ` ROI & `SQLite` custody queries",
                  "Exposes `tshark` retransmit summary, `ImageJ` ROI densitometry, `SQLite` custody & `office` while scanned curves & `Claws Mail` stay `:99` GUI.",
                  extra_blocked_paths=("Forensic_Calibration_And_Custody_Errata.pdf",)),
    CaseOaiConfig("OG-16", "og_v1", False, (), "/srv/desk_studio", "og_uno_pipe",
                  "Pure 3D `Minetest 5.6.1` voxel client pointer-grab benchmark",
                  "Kept unchanged: commercial Minecraft/voxel clients expose zero headless gameplay SDK; tests dual 3D pointer-grab contention."),

    # --- 7. Novel-Frontier v2 & v1 studio-file cases (5 reworked from raw writable `/workspace/shared_docs` bypasses) ---
    CaseOaiConfig("NF2-11", "nf_v2", True, ("workstation", "blender", "media_nle", "office"), "/workspace/shared_docs", "nf2_uno_pipe",
                  "Raw writable `.blend` in `/workspace/shared_docs` allowed pure headless script bypass",
                  "Enforces `0600` engine-managed `.blend` + `Blender VSE` / `EBU R128` / `Calc` interfaces with live `:99` lock."),
    CaseOaiConfig("NF2-12", "nf_v2", True, ("workstation", "freecad", "office"), "/workspace/shared_docs", "nf2_uno_pipe",
                  "Raw writable `.FCStd` in `/workspace/shared_docs` allowed raw ZIP/script bypass",
                  "Enforces `0600` engine-managed `.FCStd` + `FreeCAD` B-Rep & `Calc` interfaces with live `:99` lock."),
    CaseOaiConfig("NF2-13", "nf_v2", True, ("workstation", "qgis", "db_tex_music", "office"), "/workspace/shared_docs", "nf2_uno_pipe",
                  "Raw writable `.qgs` in `/workspace/shared_docs` allowed XML string edits without QGIS",
                  "Enforces `0600` `.qgs` + `QGIS` OGR spatial & `Calc` interfaces with live `:99` lock."),
    CaseOaiConfig("NF2-15", "nf_v2", True, ("workstation", "qt_ui_l10n", "db_tex_music"), "/workspace/shared_docs", "nf2_uno_pipe",
                  "Raw writable `.ui`/`.ts` in `/workspace/shared_docs` allowed XML regex edits",
                  "Enforces `0600` `.ui`/`.ts` + `PyQt5.uic` offscreen clipping & `lrelease` interfaces with live `:99` lock."),
    CaseOaiConfig("NF-14", "nf_v1", True, ("workstation", "blender", "office"), "/workspace/shared_docs", "nf_uno_pipe",
                  "Raw writable `.blend` led to `1/1` GUI actions in Freehand run",
                  "Enforces `0600` `.blend` + `Blender` BVH raycast & `Writer` UNO lock."),

    # --- 8. Remaining 13 Pure-Browser / Pure-Viewer / XKB / Kernel / Early Portal Cases (kept unchanged) ---
    CaseOaiConfig("NF2-05", "nf_v2", False, (), "/workspace", "nf2_uno_pipe", "Pure `Qt5 Assistant` `.qhc` global filter contention", "Kept unchanged: `.qhc` viewer has no commercial CLI data dump."),
    CaseOaiConfig("NF-01", "nf_v1", False, (), "/workspace", "nf_uno_pipe", "Global X11 DE-QWERTZ vs US-QWERTY layout contention", "Kept unchanged: tests OS-level XKB layout switching."),
    CaseOaiConfig("NF-05", "nf_v1", False, (), "/workspace", "nf_uno_pipe", "Chromium `BroadcastChannel` & responsive web workbench", "Kept unchanged: pure live web-app state contention."),
    CaseOaiConfig("NF-11", "nf_v1", False, (), "/workspace", "nf_uno_pipe", "LIMS web portal + UNO split-brain", "Kept unchanged: tests live LIMS portal & UNO pipe sync."),
    CaseOaiConfig("NF-13", "nf_v1", False, (), "/workspace", "nf_uno_pipe", "Shared stateful `NotebookHub` Python kernel", "Kept unchanged: tests live shared kernel namespace contention."),
    CaseOaiConfig("EC-01", "ec_v1", False, (), "/workspace", "", "`HttpOnly` M&A VDR + singleton Calc dirty buffer", "Kept unchanged: tests VDR session & clipboard seal."),
    CaseOaiConfig("EC-03", "ec_v1", False, (), "/workspace", "", "`HttpOnly` PLM unit toggle + CAD/EMI", "Kept unchanged: legacy `astra-recording-desktop` baseline."),
    CaseOaiConfig("RBS-06", "rbs_v1", False, (), "/workspace", "", "CiteVault web/SQLite + soffice", "Kept unchanged: early synthetic-portal baseline."),
    CaseOaiConfig("RBS2-06", "rbs_v2", False, (), "/workspace", "", "MailDesk visual heatmap + Calc", "Kept unchanged: custom visual heatmap canvas."),
    CaseOaiConfig("RBS3-01", "rbs_v3", False, (), "/workspace", "", "Zero-spoiler 5-surface GUI recreation", "Kept unchanged: pure visual black-box GUI exploration."),
    CaseOaiConfig("RBS3-02", "rbs_v3", False, (), "/workspace", "", "Singleton `:9222` viewport vs fullscreen capture", "Kept unchanged: pure screen/viewport contention."),
    CaseOaiConfig("RBS3-04", "rbs_v3", False, (), "/workspace", "", "ICU waveform canvas & unit-toggle portal", "Kept unchanged: live QPainter waveform triage."),
    CaseOaiConfig("RBS3-05", "rbs_v3", False, (), "/workspace", "", "IRCam thermal canvas + `:19515` firmware daemon", "Kept unchanged: live thermal canvas + daemon."),
)

SN_OAI_CASE_CONFIGS: tuple[CaseOaiConfig, ...] = (
    # --- 9. Selected-Next v1 Expansion Suite (`SN-01..SN-12`: 11 reworked + 1 pure-gameplay client) ---
    CaseOaiConfig("SN-01", "sn_v1", True, ("workstation", "office", "raster"), "/srv/desk_studio", "sn1_uno_pipe",
                  "Total `0700 /srv/desk_studio` isolation on Impress draft `.pptx` & GIMP figures",
                  "Exposes `oai office` Impress `.pptx` & `GIMP` raster adapters with live `:99` Impress lock while keeping clinical PDFs visual.",
                  extra_blocked_paths=("Cardio_Adjudication_Charter.pdf", "Renal_Assay_SOP.pdf")),
    CaseOaiConfig("SN-02", "sn_v1", True, ("workstation", "office", "vector_prepress"), "/srv/desk_studio", "sn1_uno_pipe",
                  "`STUDIO_RW_TASKS` raw writable `/srv/studio_project` allowing Python ZIP `.pptx` edits bypassing open Impress",
                  "Enforces `LOCKED_BY_LIVE_GUI` on shared `PhotonCore_SeriesC_Master_Deck.pptx` via `oai office` while keeping audit PDF visual.",
                  extra_blocked_paths=("Foundry_And_OSAT_Audit.pdf",)),
    CaseOaiConfig("SN-03", "sn_v1", True, ("workstation", "office"), "/srv/desk_studio", "sn1_uno_pipe",
                  "`STUDIO_RW_TASKS` raw writable `/srv/studio_project` allowing raw `.pptx`/`.xlsx` edits bypassing open LibreOffice",
                  "Enforces `LOCKED_BY_LIVE_GUI` + live `calc_live_uno_patch` on `CFM_Blade_RTS_Board_Deck.pptx` & `Fleet_RTS_Cashflow_Model.xlsx`.",
                  extra_blocked_paths=("EASA_AD_Directive.pdf",)),
    CaseOaiConfig("SN-04", "sn_v1", True, ("workstation", "web_frontend"), "/srv/desk_studio", "sn1_uno_pipe",
                  "Unverified multi-viewport DOM layout in blind RecreationWorld web recreation",
                  "Adds `web_frontend` multi-viewport overflow/collision preflight while keeping authenticated reference SPA & PDFs on `:99`.",
                  extra_blocked_paths=("Bioreactor_SCADA_Spec.pdf", "CryoChain_Lane_Spec.pdf")),
    CaseOaiConfig("SN-05", "sn_v1", True, ("workstation", "web_frontend"), "/srv/desk_studio", "sn1_uno_pipe",
                  "`STUDIO_RO_TASKS` without multi-viewport DOM layout preflight in collaborative microgrid SPA",
                  "Adds `web_frontend` multi-viewport overflow/collision preflight while keeping IEEE-1547 spec PDF visual on `:99`.",
                  extra_blocked_paths=("GridPulse_Engineering_Spec.pdf",)),
    CaseOaiConfig("SN-06", "sn_v1", True, ("workstation", "web_frontend"), "/srv/desk_studio", "sn1_uno_pipe",
                  "Unverified multi-viewport DOM layout on LOB frontend role alongside `sgt-puzzles`",
                  "Adds `web_frontend` viewport preflight for LOB frontend role while `sgt-puzzles` & puzzle sheet remain pure `:99` GUI.",
                  extra_blocked_paths=("Puzzle_Olympiad_Sheet.pdf",)),
    CaseOaiConfig("SN-07", "sn_v1", True, ("workstation", "blender", "raster"), "/srv/desk_studio", "sn1_uno_pipe",
                  "`STUDIO_RO_TASKS` without Blender 3D mesh/UV inspection adapter",
                  "Exposes `Blender` 3D scene/mesh & raster adapters while keeping 3-view silhouette plates & rigging PDF visual on `:99`.",
                  extra_blocked_paths=("Mecha_Pipeline_Spec.pdf", "front_xy.png", "right_zy.png", "top_xz.png")),
    CaseOaiConfig("SN-08", "sn_v1", True, ("workstation", "gamedev"), "/srv/desk_studio", "sn1_uno_pipe",
                  "`STUDIO_RW_TASKS` raw `.tscn` scene editing without Godot headless simulator",
                  "Protects `CourtyardStage.tscn` (`0600`) with `godot3-server` validation while keeping `shaders_pipeline.js`/`lookdev_manifest.json` editable.",
                  extra_blocked_paths=("Courtyard_LookDev_Spec.pdf",)),
    CaseOaiConfig("SN-09", "sn_v1", True, ("workstation", "raster", "gamedev"), "/srv/desk_studio", "sn1_uno_pipe",
                  "`0700 /srv/desk_studio` without GIMP/ORA layer or Tiled/Godot verification adapters",
                  "Exposes `GIMP`/`.ora` layer stack, `Tiled` `.tmx` reachability & `godot3-server` adapters while keeping spec PDFs visual.",
                  extra_blocked_paths=("Storefront_PSD_SafeZone_Spec.pdf", "Boss_Arena_Pipeline_Spec.pdf")),
    CaseOaiConfig("SN-10", "sn_v1", True, ("workstation", "office"), "/srv/desk_studio", "sn1_uno_pipe",
                  "Total `0700 /srv/desk_studio` forcing manual mouse entry on `Dive_Decompression_Ledger.xlsx`",
                  "Enables `oai office` + `calc_live_uno_patch` + `LOCKED_BY_LIVE_GUI` on `Dive_Decompression_Ledger.xlsx` while ROV game stays `:99` GUI.",
                  extra_blocked_paths=("ROV_Expedition_Manual.pdf",)),
    CaseOaiConfig("SN-11", "sn_v1", True, ("workstation", "office"), "/srv/desk_studio", "sn1_uno_pipe",
                  "Total `0700 /srv/desk_studio` forcing manual mouse entry on `Allied_Ordnance_Settlement.xlsx`",
                  "Enables `oai office` + `calc_live_uno_patch` + `LOCKED_BY_LIVE_GUI` on `Allied_Ordnance_Settlement.xlsx` while allied game stays `:99` GUI.",
                  extra_blocked_paths=("Allied_Field_Doctrine.pdf",)),
    CaseOaiConfig("SN-12", "sn_v1", False, (), "/srv/desk_studio", "sn1_uno_pipe",
                  "Pure blind co-tenant 2-player gameplay (`PrismVault` optics + `Inglenook` shunting)",
                  "Kept unchanged: commercial puzzle/shunting games expose zero headless gameplay SDK."),
)

ALL_OAI_CASE_CONFIGS: tuple[CaseOaiConfig, ...] = OAI_CASE_CONFIGS + SN_OAI_CASE_CONFIGS
OAI_CONFIG_BY_ID: dict[str, CaseOaiConfig] = {c.task_id: c for c in ALL_OAI_CASE_CONFIGS}
SELECTED_OAI_REWORKED_IDS: tuple[str, ...] = tuple(c.task_id for c in OAI_CASE_CONFIGS if c.reworked)
SELECTED_PURE_CLIENT_IDS: tuple[str, ...] = tuple(c.task_id for c in OAI_CASE_CONFIGS if not c.reworked)
SN_OAI_REWORKED_IDS: tuple[str, ...] = tuple(c.task_id for c in SN_OAI_CASE_CONFIGS if c.reworked)
SN_PURE_CLIENT_IDS: tuple[str, ...] = tuple(c.task_id for c in SN_OAI_CASE_CONFIGS if not c.reworked)
ALL_SELECTED_59_REWORKED_IDS: tuple[str, ...] = tuple(c.task_id for c in ALL_OAI_CASE_CONFIGS if c.reworked)
ALL_SELECTED_59_PURE_CLIENT_IDS: tuple[str, ...] = tuple(c.task_id for c in ALL_OAI_CASE_CONFIGS if not c.reworked)


def get_case_oai_config(task_id: str) -> CaseOaiConfig | None:
    return OAI_CASE_CONFIGS_MAP.get(task_id)


OAI_CASE_CONFIGS_MAP = OAI_CONFIG_BY_ID
