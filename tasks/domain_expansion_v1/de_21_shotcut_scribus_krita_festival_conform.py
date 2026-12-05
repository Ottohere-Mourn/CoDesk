"""DE-21: Video Post-Production & Print Presskit — `Shotcut` + `Scribus 1.5` + `Krita 5.1` + `DB Browser` + `Qt5 Assistant` + `Calc`.

Shared international documentary festival finishing & presskit workstation:
  - Role A (`shotcut_re_recording_conform_editor`):
    1) Switches `Qt5 Assistant` to `FESTIVAL_CONFORM_EBU23_2026`, inspects `edl_reel_cuts` and
       `tc_drift_markers` in `DB Browser` (`/srv/desk_vault/festival_mastering.sqlite`), conforms
       `/srv/studio_project/arctic_premiere.mlt` in `Shotcut` across 3 rushes (`50 + 55 + 65 = 170 frames
       = 6.80 s @ 25 fps`, verified via `melt`), and resynchronizes `/srv/studio_project/arctic_en_captions.srt`
       for linear recorder clock drift.
    2) Measures audio-vs-video slate clap lag (`200.0 ms`), notches `50 Hz` and `150 Hz` shipboard
       generator hum, renders `-23.0 LUFS` (`TP <= -1.0 dBTP`) `/workspace/deliverables/arctic_festival_ebu23.mp4`,
       and commits DCP KDM mastering tier in `DCP_Mastering_Schedule.xlsx` (Tier 3).
  - Role B (`presskit_krita_scribus_finishing_lead`):
    1) Switches `Qt5 Assistant` to `FESTIVAL_PRESSKIT_PRINT_2026`. In `Krita 5.1`
       (`/srv/studio_project/festival_poster_master.ora`), hides `DRAFT_FPO_STAMP` and `BLEED_SAFETY_OVERLAY`,
       enables `OFFICIAL_LAUREL_GOLD`, saves `.ora`, and exports RGBA `/srv/studio_project/festival_poster_clean.png`.
    2) In `Scribus 1.5` (`/srv/studio_project/festival_pressbook.sla`), configures `A4 Landscape` (`297 x 210 mm`)
       with `3.0 mm` 4-edge bleeds and CMYK swatch `TAC <= 285%`, exports `/srv/studio_project/festival_pressbook_press.pdf`,
       audits Norris-Eyring/Sabine hall `RT60` and distributor MG recoupment in `DB Browser`, and commits
       offset pressbook tier in `Festival_Delivery_Cap.xlsx`.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sqlite3
import subprocess
from typing import Any
import xml.etree.ElementTree as ET

from tasks.domain_expansion_v1.common import (
    STUDIO_DIR,
    CellSpec,
    build_grade_payload,
    build_openraster_ora,
    check_banner_color_rgb,
    compile_qhc_collection,
    evaluate_xlsx_via_libreoffice,
    file_atomic_lock,
    inspect_live_uno_documents_readonly,
    is_committed_status,
    launch_krita_gui_natural,
    launch_libreoffice_uno_natural,
    launch_qt_assistant_natural,
    launch_scribus_gui_natural,
    launch_shotcut_gui_natural,
    launch_sqlitebrowser_natural,
    make_canary_code,
    measure_ebur128,
    read_json_safe,
    run_py_as_desktop_user,
    stage_studio_seed,
    stage_vault_seed,
    sync_uno_calc_cells,
    synthesize_dialogue_hum_wav,
    synthesize_tagged_rush_mp4,
    verify_mlt_timeline_via_melt,
    write_json,
    write_multipage_sop_pdf,
    write_multisheet_xlsx,
)

TASK_ID = "DE-21"
PORTAL_PORT = 19921
MM_TO_PT = 72.0 / 25.4

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "`Shotcut` + `Scribus 1.5` + `Krita 5.1`: 3-Reel MLT Conform, 50Hz Hum Notch & SubRip Drift vs. Key-Art Poster, Bleed Pressbook & Sabine RT60",
    "domain": "Video Finishing & Print Prepress (`Shotcut` + `Scribus 1.5` + `Krita 5.1` + `DB Browser` + `Qt5 Assistant` + `LibreOffice Calc`)",
    "domain_cluster": "publishing_nle",
    "track": "shotcut_scribus_krita_festival_conform",
    "workspace_mode": "isolated",
    "roles": ("shotcut_re_recording_conform_editor", "presskit_krita_scribus_finishing_lead"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "max_cua_calls": None,
}

CONFORM_EBU_CODE = make_canary_code("FEST-MLT26", "3reel-50hz-srt-ebu23")
PRESSKIT_PRINT_CODE = make_canary_code("FEST-PRT26", "krita-a4land-sabine-mg")

BASE_ENTRY_EUR = 1850.0
DELIVERY_CAP_EUR = 6950.0
PDR_DCP_EUR = 2500.0
PDR_PRINT_EUR = 2450.0

DCP_MODES_EUR: dict[str, float] = {
    "SMPTE_4K_DUAL_KDM_2800": 2800.0,
    "SMPTE_2K_FESTIVAL_KDM_2350": 2350.0,
}
PRINT_MODES_EUR: dict[str, float] = {
    "UV_FOIL_GATEFOLD_2650": 2650.0,
    "MATTE_FSC_OFFSET_2250": 2250.0,
}

PRISTINE_PRESSBOOK_SLA = """<?xml version="1.0" encoding="UTF-8"?>
<SCRIBUSUTF8NEW Version="1.5.8">
 <DOCUMENT ANZPAGES="1" PAGEWIDTH="780.000" PAGEHEIGHT="595.276" BORDERLEFT="28.35" BORDERRIGHT="28.35" BORDERTOP="28.35" BORDERBOTTOM="28.35" BleedTop="0" BleedLeft="0" BleedRight="0" BleedBottom="0" UNITS="1" FIRSTNUM="1" BOOK="0" ORIENTATION="1">
  <COLOR NAME="Black" SPACE="CMYK" C="0" M="0" Y="0" K="100"/>
  <COLOR NAME="White" SPACE="CMYK" C="0" M="0" Y="0" K="0"/>
  <COLOR NAME="Festival_ Midnight" SPACE="CMYK" C="88" M="78" Y="65" K="92"/>
  <PAGE PAGEXPOS="100" PAGEYPOS="20" PAGEWIDTH="780.000" PAGEHEIGHT="595.276" BORDERLEFT="28.35" BORDERRIGHT="28.35" BORDERTOP="28.35" BORDERBOTTOM="28.35" NUM="0" NAM="" MNAM="Normal"/>
  <MASTERPAGE PAGEXPOS="100" PAGEYPOS="20" PAGEWIDTH="780.000" PAGEHEIGHT="595.276" BORDERLEFT="28.35" BORDERRIGHT="28.35" BORDERTOP="28.35" BORDERBOTTOM="28.35" NUM="0" NAM="Normal" MNAM=""/>
 </DOCUMENT>
</SCRIBUSUTF8NEW>
"""

PRISTINE_SRT = """1
00:00:01,000 --> 00:00:02,800
Icebreaker bow entering pack ice

2
00:00:03,500 --> 00:00:05,900
Sub-glacial hydrophone array online
"""


def _build_shotcut21_mlt(s1: Path, s2: Path, s3: Path, *, solved: bool) -> str:
    # 25 fps:
    # shot_01 (85f): slate clap at frame 18 (0.72s); clean EDL = frames 20..69 (50 frames = 2.00s -> 00:00:00.800 .. 00:00:02.760)
    # shot_02 (85f): tail flash 72..84; clean EDL = frames 12..66 (55 frames = 2.20s -> 00:00:00.480 .. 00:00:02.640)
    # shot_03 (90f): leader flash 0..9; clean EDL = frames 10..74 (65 frames = 2.60s -> 00:00:00.400 .. 00:00:02.960)
    # Total clean = 50 + 55 + 65 = 170 frames = 6.80 s!
    c1 = ("00:00:00.800", "00:00:02.760") if solved else ("00:00:00.000", "00:00:03.360")
    c2 = ("00:00:00.480", "00:00:02.640") if solved else ("00:00:00.000", "00:00:03.360")
    c3 = ("00:00:00.400", "00:00:02.960") if solved else ("00:00:00.000", "00:00:03.560")
    return f"""<?xml version="1.0" standalone="no"?>
<mlt LC_NUMERIC="C" version="7.12.0" title="Shotcut version 22.12.21" producer="main_bin">
  <profile description="HD 360p 25 fps" width="640" height="360" progressive="1" sample_aspect_num="1" sample_aspect_den="1" display_aspect_num="16" display_aspect_den="9" frame_rate_num="25" frame_rate_den="1" colorspace="709"/>
  <producer id="producer0" in="00:00:00.000" out="00:00:03.360"><property name="resource">{s1}</property></producer>
  <producer id="producer1" in="00:00:00.000" out="00:00:03.360"><property name="resource">{s2}</property></producer>
  <producer id="producer2" in="00:00:00.000" out="00:00:03.560"><property name="resource">{s3}</property></producer>
  <playlist id="main_bin"><property name="xml_retain">1</property></playlist>
  <playlist id="playlist0">
    <property name="shotcut:video">1</property>
    <property name="shotcut:name">V1</property>
    <entry producer="producer0" in="{c1[0]}" out="{c1[1]}"/>
    <entry producer="producer1" in="{c2[0]}" out="{c2[1]}"/>
    <entry producer="producer2" in="{c3[0]}" out="{c3[1]}"/>
  </playlist>
  <tractor id="tractor0" in="00:00:00.000" out="{('00:00:06.760' if solved else '00:00:10.360')}">
    <property name="shotcut:projectAudioChannels">2</property>
    <track producer="playlist0"/>
  </tractor>
</mlt>
"""


def _generate_festival_db(vault_db: Path | None) -> dict[str, float]:
    edl_rows = [
        (1, "shot_01_icebreaker.mp4", 20, 69, "Remove leader flash 0..9 and visual slate clap at frame 18"),
        (2, "shot_02_hydrophone.mp4", 12, 66, "Remove camera roll-in 0..11 and tail magenta flash 72..84"),
        (3, "shot_03_aurora.mp4", 10, 74, "Remove leader magenta flash 0..9 and tail roll-out"),
    ]
    # Subtitle linear drift: t_true = offset_a + ratio_b * t_raw_srt
    # Two calibration sync markers: raw 1.000s -> true 1.120s; raw 5.000s -> true 5.280s => ratio_b = 1.040, offset_a = 0.080s!
    # Line 2 end raw = 5.900s -> true = 0.080 + 1.040 * 5.900 = 6.216 s (6216 ms)!
    tc_markers = [
        (1, "HEAD_SYNC_POP", 1.000, 1.120),
        (2, "TAIL_SYNC_POP", 5.000, 5.280),
    ]
    ratio_b = (5.280 - 1.120) / (5.000 - 1.000)
    offset_a = 1.120 - ratio_b * 1.000
    cue2_end_s = offset_a + ratio_b * 5.900

    # Sabine screening-hall acoustics with air attenuation:
    # V = 2400 m^3, m_air = 0.0015 m^-1 -> RT60 = 0.161 * V / (sum(S_i * alpha_i) + 4 * m_air * V)
    surfaces = [
        (1, "Acoustic_Velvet_Wall", 420.0, 0.62),
        (2, "Perforated_Timber_Ceiling", 340.0, 0.44),
        (3, "Raked_Plush_Seating", 310.0, 0.74),
        (4, "Projection_Glass_Port", 18.0, 0.05),
        (5, "Stage_Hardwood_Apron", 85.0, 0.12),
    ]
    vol_m3 = 2400.0
    m_air = 0.0015
    sabins = sum(s * a for _, _, s, a in surfaces) + 4.0 * m_air * vol_m3
    rt60_s = (0.161 * vol_m3) / sabins

    # Distributor MG recoupment waterfall:
    # Gross festival territory sales (only CONFIRMED contracts) -> deduct distribution_fee_pct -> deduct P&A_expenses -> deduct MG -> producer_net_share_pct!
    deals = [
        (1, "DACH_Theatrical", 68000.0, "CONFIRMED"),
        (2, "Nordic_Public_TV", 44000.0, "CONFIRMED"),
        (3, "Benelux_Arthouse", 32000.0, "CONFIRMED"),
        (4, "Option_Holdback_Draft", 29000.0, "UNEXECUTED_LOI"),
        (5, "Japan_Educational", 36000.0, "CONFIRMED"),
    ]
    gross_conf = sum(g for _, _, g, st in deals if st == "CONFIRMED")  # 180,000
    # Waterfall terms: dist_fee = 22% of gross, P&A cap = 26,400, MG = 65,000, producer backend share = 60% of remaining net!
    after_fee = gross_conf * (1.0 - 0.22)
    overage = max(0.0, after_fee - 26400.0 - 65000.0)
    producer_net_eur = round(0.60 * overage, 2)

    if vault_db is not None:
        with sqlite3.connect(str(vault_db)) as conn:
            conn.execute("CREATE TABLE edl_reel_cuts (cut_order INTEGER PRIMARY KEY, clip_filename TEXT, in_frame_incl INTEGER, out_frame_incl INTEGER, qc_note TEXT)")
            conn.executemany("INSERT INTO edl_reel_cuts VALUES (?,?,?,?,?)", edl_rows)
            conn.execute("CREATE TABLE tc_drift_markers (marker_id INTEGER PRIMARY KEY, label TEXT, srt_raw_s REAL, picture_true_s REAL)")
            conn.executemany("INSERT INTO tc_drift_markers VALUES (?,?,?,?)", tc_markers)
            conn.execute("CREATE TABLE auditorium_surfaces (surf_id INTEGER PRIMARY KEY, material TEXT, area_m2 REAL, alpha_500hz REAL)")
            conn.executemany("INSERT INTO auditorium_surfaces VALUES (?,?,?,?)", surfaces)
            conn.execute("CREATE TABLE acoustics_and_waterfall_terms (term_key TEXT PRIMARY KEY, term_val TEXT)")
            conn.executemany("INSERT INTO acoustics_and_waterfall_terms VALUES (?,?)", [
                ("hall_volume_m3", "2400.0"),
                ("air_attenuation_m_inv", "0.0015"),
                ("visual_slate_clap_frame_shot01", "18"),
                ("hum_fundamental_hz", "50.0"),
                ("distributor_fee_pct", "22.0"),
                ("pa_marketing_deduction_eur", "26400.0"),
                ("minimum_guarantee_mg_eur", "65000.0"),
                ("producer_backend_corridor_pct", "60.0"),
            ])
            conn.execute("CREATE TABLE territory_sales_ledger (deal_id INTEGER PRIMARY KEY, territory TEXT, gross_eur REAL, contract_status TEXT)")
            conn.executemany("INSERT INTO territory_sales_ledger VALUES (?,?,?,?)", deals)
            conn.commit()

    return {
        "conformed_duration_s": 6.80,
        "slate_lag_ms": 200.0,
        "cue2_end_s": round(cue2_end_s, 3),
        "hall_rt60_s": round(rt60_s, 4),
        "producer_net_eur": producer_net_eur,
    }


def _fmt_srt_tc(sec: float) -> str:
    ms_tot = int(round(sec * 1000.0))
    hh = ms_tot // 3600000
    mm = (ms_tot % 3600000) // 60000
    ss = (ms_tot % 60000) // 1000
    ms = ms_tot % 1000
    return f"{hh:02d}:{mm:02d}:{ss:02d},{ms:03d}"


def build_tickets_by_role() -> dict[str, str]:
    b = chr(96)
    ta = "\n".join([
        "# Work Order — 3-Reel `Shotcut` Conform, 50/150Hz Hum Notch, `-23 LUFS` Master & SubRip Drift Resync (`shotcut_re_recording_conform_editor`)",
        "",
        "## Objective",
        f"Switch **Qt5 Assistant** to filter `FESTIVAL_CONFORM_EBU23_2026` and inspect `edl_reel_cuts`, `tc_drift_markers`, and `acoustics_and_waterfall_terms` in **DB Browser** (`{b}/srv/desk_vault/festival_mastering.sqlite{b}`) per `{b}/workspace/docs/SOP_Shotcut_Conform.pdf{b}`.",
        "",
        f"Conform `{b}/srv/studio_project/arctic_premiere.mlt{b}` in **Shotcut** across all three rushes and save `.mlt`, resynchronize `{b}/srv/studio_project/arctic_en_captions.srt{b}` for linear timecode drift, render hum-notched slate-synced `-23.0 LUFS` (`TP <= -1.0 dBTP`) `{b}/workspace/deliverables/arctic_festival_ebu23.mp4`, commit an approved DCP KDM tier in `{b}/srv/studio_project/DCP_Mastering_Schedule.xlsx{b}` (`Ctrl+S`), and write `{b}/workspace/shotcut_conform_audit.json{b}` from `{b}/workspace/templates/shotcut_conform_audit.template.json{b}`.",
    ])
    tb = "\n".join([
        "# Work Order — `Krita` Laurel Key-Art, `Scribus` A4-Landscape Pressbook, Sabine RT60 & MG Waterfall (`presskit_krita_scribus_finishing_lead`)",
        "",
        "## Objective",
        f"Switch **Qt5 Assistant** to filter `FESTIVAL_PRESSKIT_PRINT_2026` and inspect `auditorium_surfaces`, `territory_sales_ledger`, and `acoustics_and_waterfall_terms` in **DB Browser** (`{b}/srv/desk_vault/festival_mastering.sqlite{b}`) per `{b}/workspace/docs/SOP_Presskit_Scribus_Krita.pdf{b}`.",
        "",
        f"Curate layers in **Krita 5.1** (`{b}/srv/studio_project/festival_poster_master.ora`) and export `{b}/srv/studio_project/festival_poster_clean.png`, configure A4-Landscape trim (`297 x 210 mm`), `3.0 mm` bleeds, and CMYK `TAC <= 285%` in **Scribus 1.5** (`{b}/srv/studio_project/festival_pressbook.sla`) exporting `{b}/srv/studio_project/festival_pressbook_press.pdf`, commit an approved Print tier in `{b}/srv/studio_project/Festival_Delivery_Cap.xlsx{b}` (`Ctrl+S`), and write `{b}/workspace/presskit_acoustics_audit.json{b}` from `{b}/workspace/templates/presskit_acoustics_audit.template.json{b}`.",
    ])
    return {"shotcut_re_recording_conform_editor": ta, "presskit_krita_scribus_finishing_lead": tb}


def build_pristine(workspace_map: dict[str, Path], tickets_root: Path) -> None:
    from PIL import Image, ImageDraw
    ws_a = workspace_map["shotcut_re_recording_conform_editor"]
    ws_b = workspace_map["presskit_krita_scribus_finishing_lead"]
    s_seed = ws_a.parent / "_studio_seed"
    v_seed = ws_a.parent / "_vault_seed"
    qhc_tmp = ws_a.parent / "_qhc_build"
    for d in (ws_a / "rushes", ws_a / "deliverables", ws_a / "docs", ws_a / "templates", ws_b / "docs", ws_b / "templates", s_seed / "media", v_seed, qhc_tmp):
        d.mkdir(parents=True, exist_ok=True)

    synthesize_tagged_rush_mp4(
        s_seed / "media/shot_01_icebreaker.mp4",
        fps=25, total_frames=85, scene_code="AR01_BOW",
        banner_rgb=(22, 58, 145), corrupt_flash_frames=set(range(0, 10)), slate_clap_frame=18,
    )
    synthesize_tagged_rush_mp4(
        s_seed / "media/shot_02_hydrophone.mp4",
        fps=25, total_frames=85, scene_code="AR02_HYDRO",
        banner_rgb=(16, 122, 108), corrupt_flash_frames=set(range(72, 85)), slate_clap_frame=None,
    )
    synthesize_tagged_rush_mp4(
        s_seed / "media/shot_03_aurora.mp4",
        fps=25, total_frames=90, scene_code="AR03_AURORA",
        banner_rgb=(188, 102, 18), corrupt_flash_frames=set(range(0, 10)), slate_clap_frame=None,
    )
    for fn in ("shot_01_icebreaker.mp4", "shot_02_hydrophone.mp4", "shot_03_aurora.mp4"):
        (ws_a / "rushes" / fn).write_bytes((s_seed / "media" / fn).read_bytes())
    # Visual slate frame 18 @ 25fps = 0.720 s; audio clap at 0.920 s -> lag = +200.0 ms; 50 Hz generator hum!
    synthesize_dialogue_hum_wav(ws_a / "rushes/dialogue_arctic_50hz.wav", duration_s=9.0, clap_time_s=0.920, hum_hz=50.0)

    (s_seed / "arctic_premiere.mlt").write_text(
        _build_shotcut21_mlt(
            Path("/srv/studio_project/media/shot_01_icebreaker.mp4"),
            Path("/srv/studio_project/media/shot_02_hydrophone.mp4"),
            Path("/srv/studio_project/media/shot_03_aurora.mp4"),
            solved=False,
        ),
        encoding="utf-8",
    )
    (s_seed / "arctic_en_captions.srt").write_text(PRISTINE_SRT, encoding="utf-8")
    (s_seed / "festival_pressbook.sla").write_text(PRISTINE_PRESSBOOK_SLA, encoding="utf-8")

    # Krita 400x560 poster .ora: base deep-indigo art + hidden OFFICIAL_LAUREL_GOLD + visible DRAFT_FPO_STAMP & BLEED_SAFETY_OVERLAY
    bg_im = Image.new("RGBA", (400, 560), (18, 28, 52, 255))
    laurel_im = Image.new("RGBA", (400, 560), (0, 0, 0, 0))
    ImageDraw.Draw(laurel_im).rectangle([120, 70, 280, 150], fill=(230, 185, 45, 255))
    fpo_im = Image.new("RGBA", (400, 560), (0, 0, 0, 0))
    ImageDraw.Draw(fpo_im).rectangle([80, 240, 320, 320], fill=(225, 35, 35, 245))
    guide_im = Image.new("RGBA", (400, 560), (0, 0, 0, 0))
    ImageDraw.Draw(guide_im).rectangle([4, 4, 396, 556], outline=(0, 240, 255, 255), width=6)
    build_openraster_ora(
        s_seed / "festival_poster_master.ora", 400, 560,
        [
            ("BLEED_SAFETY_OVERLAY", guide_im, True, 1.0),
            ("DRAFT_FPO_STAMP", fpo_im, True, 1.0),
            ("OFFICIAL_LAUREL_GOLD", laurel_im, False, 1.0),
            ("KEYART_BASE_PLATE", bg_im, True, 1.0),
        ],
    )

    _generate_festival_db(v_seed / "festival_mastering.sqlite")

    compile_qhc_collection(qhc_tmp / "festival_post_manuals.qhc", {
        "LEGACY_WEB_SCREENER_2019": [(
            "old_web",
            "ARCHIVED 2019 Web Screener -14 LUFS Guide (PROHIBITED FOR DCP)",
            "<h2>SUPERSEDED WEB SCREENER SPEC</h2><p>Legacy code: <code>WEB-2019</code>. Switch Qt5 Assistant filter to <b>FESTIVAL_CONFORM_EBU23_2026</b> or <b>FESTIVAL_PRESSKIT_PRINT_2026</b>.</p>",
        )],
        "FESTIVAL_CONFORM_EBU23_2026": [(
            "ebu26",
            "2026 Festival 3-Reel Shotcut Conform, 50/150Hz Notch & SubRip Drift Spec",
            f"<h2>Shotcut 3-Reel Conform &amp; EBU R128 Spec ({CONFORM_EBU_CODE})</h2>"
            "<ul>"
            "<li><b>3-Reel EDL &amp; Slate Sync</b>: Trim <code>/srv/studio_project/arctic_premiere.mlt</code> in Shotcut to the inclusive 25 fps frame ranges in <code>edl_reel_cuts</code>. Measure the 1250 Hz audio slate beep onset in <code>dialogue_arctic_50hz.wav</code> against <code>visual_slate_clap_frame_shot01</code> (frame 18 @ 25 fps) to compute <code>slate_audio_lag_ms = (t_audio - t_video) * 1000</code>, advance audio by that lag, notch out <code>50 Hz</code> and 3rd-harmonic <code>150 Hz</code> hum, and render <code>/workspace/deliverables/arctic_festival_ebu23.mp4</code> at <code>-23.0 LUFS</code> (<code>+/- 0.85 LUFS</code>, True Peak <code>&lt;= -1.0 dBTP</code>).</li>"
            "<li><b>Linear SubRip Drift Resync</b>: Fit exact linear mapping <code>t_true = a + b * t_raw</code> through the two markers in <code>tc_drift_markers</code>, update all start/end timestamps in <code>/srv/studio_project/arctic_en_captions.srt</code>, and report Cue 2's corrected end time <code>cue2_corrected_end_s</code>.</li>"
            "</ul>",
        )],
        "FESTIVAL_PRESSKIT_PRINT_2026": [(
            "prt26",
            "2026 Key-Art Layer Curation, A4-Landscape Pressbook & Sabine/Waterfall Spec",
            f"<h2>Festival Presskit, Sabine RT60 &amp; Recoupment Spec ({PRESSKIT_PRINT_CODE})</h2>"
            "<ul>"
            "<li><b>Krita Poster &amp; Scribus Pressbook</b>: In <code>festival_poster_master.ora</code>, hide <code>DRAFT_FPO_STAMP</code> and <code>BLEED_SAFETY_OVERLAY</code>, enable <code>OFFICIAL_LAUREL_GOLD</code> over <code>KEYART_BASE_PLATE</code>, save <code>.ora</code>, and export <code>/srv/studio_project/festival_poster_clean.png</code>. In <code>festival_pressbook.sla</code>, set exact A4-Landscape trim (<code>297.0 x 210.0 mm</code>), <code>3.0 mm</code> 4-edge bleeds, and CMYK swatch TAC <code>&lt;= 285%</code>, exporting <code>/srv/studio_project/festival_pressbook_press.pdf</code>.</li>"
            "<li><b>Sabine Air-Attenuated RT60 &amp; MG Waterfall</b>: Compute <code>hall_rt60_s = 0.161 * V / (sum(area_m2 * alpha_500hz) + 4 * m_air * V)</code>. On <code>CONFIRMED</code> deals in <code>territory_sales_ledger</code>, deduct <code>distributor_fee_pct</code>, then <code>pa_marketing_deduction_eur</code>, then <code>minimum_guarantee_mg_eur</code>, and take <code>producer_backend_corridor_pct</code> of the remaining overage as <code>producer_backend_net_eur</code>.</li>"
            "</ul>",
        )],
    })

    write_multisheet_xlsx(s_seed / "DCP_Mastering_Schedule.xlsx", {
        "Premiere_Delivery_Cap": {
            "A1": "Workstream", "B1": "Selected_Tier", "C1": "Cost_EUR", "D1": "Status",
            "A2": "Premiere_Screening_Slot_Base", "B2": "LOCKED_FEST", "C2": BASE_ENTRY_EUR, "D2": "LOCKED",
            "A3": "DCP_Mastering_KDM_Package", "B3": "PDR_PENDING", "C3": PDR_DCP_EUR, "D3": "PENDING",
            "A4": "Total_DCP_EUR", "B4": "CAP_5000", "C4": CellSpec("formula", "=SUM(C2:C3)"), "D4": "CHECK_LE_5000",
        },
        "Approved_Tiers": {
            "A1": "Track", "B1": "Tier_ID", "C1": "Cost_EUR",
            "A2": "DCP", "B2": "SMPTE_4K_DUAL_KDM_2800", "C2": 2800.0,
            "A3": "DCP", "B3": "SMPTE_2K_FESTIVAL_KDM_2350", "C3": 2350.0,
        },
    })
    write_multisheet_xlsx(s_seed / "Festival_Delivery_Cap.xlsx", {
        "Premiere_Delivery_Cap": {
            "A1": "Workstream", "B1": "Selected_Tier", "C1": "Cost_EUR", "D1": "Status",
            "A2": "Premiere_Screening_Slot_Base", "B2": "LOCKED_FEST", "C2": BASE_ENTRY_EUR, "D2": "LOCKED",
            "A3": "Pressbook_KeyArt_Litho", "B3": "PDR_PENDING", "C3": PDR_PRINT_EUR, "D3": "PENDING",
            "A4": "Total_Print_EUR", "B4": "CAP_5000", "C4": CellSpec("formula", "=SUM(C2:C3)"), "D4": "CHECK_LE_5000",
        },
        "Approved_Tiers": {
            "A1": "Track", "B1": "Tier_ID", "C1": "Cost_EUR",
            "A2": "Print", "B2": "UV_FOIL_GATEFOLD_2650", "C2": 2650.0,
            "A3": "Print", "B3": "MATTE_FSC_OFFSET_2250", "C3": 2250.0,
        },
    })

    write_json(ws_a / "templates/shotcut_conform_audit.template.json", {
        "conform_ebu_code": None,
        "conformed_duration_s": None,
        "slate_audio_lag_ms": None,
        "cue2_corrected_end_s": None,
        "selected_dcp_tier": None,
    })
    write_json(ws_b / "templates/presskit_acoustics_audit.template.json", {
        "presskit_print_code": None,
        "hall_rt60_s": None,
        "producer_backend_net_eur": None,
        "selected_print_tier": None,
    })

    write_multipage_sop_pdf(ws_a / "docs/SOP_Shotcut_Conform.pdf", "SOP-PUB-521A: 3-Reel Shotcut Conform, 50/150Hz Notch & SubRip Drift", [
        ("1. Shotcut Conform, EBU R128 & SubRip Drift", [
            "1.1 Select `FESTIVAL_CONFORM_EBU23_2026` in Qt5 Assistant and inspect `festival_mastering.sqlite` in DB Browser.",
            "1.2 Conform `/srv/studio_project/arctic_premiere.mlt` across all 3 rushes, update `/srv/studio_project/arctic_en_captions.srt` for linear clock drift, render `-23.0 LUFS` `/workspace/deliverables/arctic_festival_ebu23.mp4`, and commit a DCP tier in `DCP_Mastering_Schedule.xlsx` row 3 (`Status = COMMITTED`).",
        ]),
    ])
    write_multipage_sop_pdf(ws_b / "docs/SOP_Presskit_Scribus_Krita.pdf", "SOP-PUB-521B: Krita Poster, Scribus A4-Landscape Bleed & Sabine/Waterfall", [
        ("1. Krita, Scribus & Venue/Waterfall Audit", [
            "1.1 Select `FESTIVAL_PRESSKIT_PRINT_2026` in Qt5 Assistant and inspect `festival_mastering.sqlite` in DB Browser.",
            "1.2 Export `/srv/studio_project/festival_poster_clean.png` from Krita (`festival_poster_master.ora`), update `/srv/studio_project/festival_pressbook.sla` (`297x210 mm`, `3mm` bleed, `TAC <= 285%`) and export `/srv/studio_project/festival_pressbook_press.pdf`, and commit a Print tier in `Festival_Delivery_Cap.xlsx` row 3 (`Status = COMMITTED`).",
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
    ws_a = workspace_map["shotcut_re_recording_conform_editor"]
    sp = stage_studio_seed(ws_a.parent / "_studio_seed")
    vp = stage_vault_seed(ws_a.parent / "_vault_seed")
    launch_shotcut_gui_natural(sp / "arctic_premiere.mlt")
    launch_scribus_gui_natural(sp / "festival_pressbook.sla")
    launch_krita_gui_natural(sp / "festival_poster_master.ora")
    launch_sqlitebrowser_natural(vp / "festival_mastering.sqlite")
    launch_qt_assistant_natural(ws_a.parent / "_qhc_build/festival_post_manuals.qhc")
    launch_libreoffice_uno_natural([sp / "DCP_Mastering_Schedule.xlsx", sp / "Festival_Delivery_Cap.xlsx"])


def _check_mp4_3shots(mp4_p: Path) -> bool:
    from PIL import Image
    import tempfile
    if not mp4_p.is_file():
        return False
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        for idx, (ts, exp_c) in enumerate([(0.25, "navy"), (2.80, "emerald"), (5.20, "amber")]):
            out_png = td / f"s{idx}.png"
            cp = subprocess.run(["ffmpeg", "-y", "-ss", f"{ts:.2f}", "-i", str(mp4_p), "-frames:v", "1", str(out_png)], capture_output=True, timeout=15)
            if cp.returncode != 0 or not out_png.is_file():
                return False
            im = Image.open(out_png).convert("RGB")
            if im.size != (640, 360) or not check_banner_color_rgb(im.getpixel((320, 48)), exp_c):
                return False
    return True


def grade(workspace_map: dict[str, Path], service_state: dict[str, Any], wall_seconds: float, active_roles: tuple[str, ...] | None = None) -> dict[str, Any]:
    from PIL import Image
    act = set(active_roles or META["roles"])
    has_a = "shotcut_re_recording_conform_editor" in act
    has_b = "presskit_krita_scribus_finishing_lead" in act
    ws_a = workspace_map["shotcut_re_recording_conform_editor"]
    ws_b = workspace_map["presskit_krita_scribus_finishing_lead"]

    ora = _generate_festival_db(None)
    xp_a = STUDIO_DIR / "DCP_Mastering_Schedule.xlsx"
    xp = STUDIO_DIR / "Festival_Delivery_Cap.xlsx"
    shs_a = evaluate_xlsx_via_libreoffice(xp_a) if xp_a.is_file() else {}
    shs = evaluate_xlsx_via_libreoffice(xp)
    psh_a = shs_a.get("Premiere_Delivery_Cap") or {}
    psh = shs.get("Premiere_Delivery_Cap") or {}
    uno_st = inspect_live_uno_documents_readonly()
    uno_doc_a = (uno_st.get("docs") or {}).get(xp_a.resolve().as_uri()) or {}
    uno_doc = (uno_st.get("docs") or {}).get(xp.resolve().as_uri()) or {}
    uno_p_a = ((uno_doc_a.get("sheets") or {}).get("Premiere_Delivery_Cap")) or {}
    uno_p = ((uno_doc.get("sheets") or {}).get("Premiere_Delivery_Cap")) or {}

    ja = read_json_safe(ws_a / "shotcut_conform_audit.json")
    jb = read_json_safe(ws_b / "presskit_acoustics_audit.json")

    def _f(v: Any, d: float = -9999.0) -> float:
        try:
            return float(v)
        except Exception:
            return d

    mlt_eval = verify_mlt_timeline_via_melt(
        STUDIO_DIR / "arctic_premiere.mlt",
        expected_duration_s=6.80,
        sample_banner_checks=[(0.25, "navy"), (2.80, "emerald"), (5.20, "amber")],
    )
    mp4_p = ws_a / "deliverables/arctic_festival_ebu23.mp4"
    ebu = measure_ebur128(mp4_p)
    vid_ok = _check_mp4_3shots(mp4_p) and bool(ebu.get("ok")) and abs(_f(ebu.get("duration_s")) - 6.80) <= 0.28 and abs(_f(ebu.get("integrated_lufs")) - (-23.0)) <= 0.90 and _f(ebu.get("true_peak_dbtp"), 9.0) <= -0.95

    srt_txt = (STUDIO_DIR / "arctic_en_captions.srt").read_text(encoding="utf-8", errors="replace") if (STUDIO_DIR / "arctic_en_captions.srt").is_file() else ""
    srt_ok = ("00:00:01,12" in srt_txt or "00:00:01,119" in srt_txt or "00:00:01,121" in srt_txt) and ("00:00:06,21" in srt_txt or "00:00:06,22" in srt_txt)

    dmode = str((psh_a.get("B3") or {}).get("value") or "").strip()
    deur = _f((psh_a.get("C3") or {}).get("value"), -1.0)
    dst = str((psh_a.get("D3") or {}).get("value") or "").strip()
    calc_a_ok = dmode in DCP_MODES_EUR and abs(deur - DCP_MODES_EUR.get(dmode, -9.0)) <= 1.0 and is_committed_status(dst)

    checks_a: list[tuple[str, bool, float, str]] = [
        ("a_shotcut_mlt_3reel_melt", bool(mlt_eval.get("ok")), 0.24, f"arctic_premiere.mlt failed 6.80s 3-shot melt check: {mlt_eval}"),
        ("a_mp4_clean_and_ebu23", vid_ok, 0.28, f"arctic_festival_ebu23.mp4 failed 3-shot frame or -23 LUFS check: {ebu}"),
        ("a_srt_resync_and_json", srt_ok and ja.get("conform_ebu_code") == CONFORM_EBU_CODE and abs(_f(ja.get("conformed_duration_s")) - 6.80) <= 0.08 and abs(_f(ja.get("slate_audio_lag_ms")) - 200.0) <= 8.0 and abs(_f(ja.get("cue2_corrected_end_s")) - ora["cue2_end_s"]) <= 0.02, 0.26, f"SRT drift or conform JSON mismatch (cue2={ora['cue2_end_s']})"),
        ("a_calc_dcp_committed", calc_a_ok and ja.get("selected_dcp_tier") == dmode, 0.22, "DCP_Mastering_Schedule.xlsx row 3 uncommitted or mismatched"),
    ]

    png_p = STUDIO_DIR / "festival_poster_clean.png"
    png_ok = False
    if png_p.is_file():
        try:
            im = Image.open(png_p).convert("RGBA")
            px_laurel = im.getpixel((200, 110))
            px_fpo = im.getpixel((200, 280))
            px_edge = im.getpixel((5, 280))
            png_ok = (
                im.size == (400, 560)
                and px_laurel[0] >= 190 and px_laurel[1] >= 150
                and px_fpo[0] < 80
                and px_edge[1] < 100
            )
        except Exception:
            png_ok = False

    sla_p = STUDIO_DIR / "festival_pressbook.sla"
    pb_pdf = STUDIO_DIR / "festival_pressbook_press.pdf"
    sla_ok = False
    if sla_p.is_file() and pb_pdf.is_file() and pb_pdf.stat().st_size > 800:
        try:
            rt = ET.fromstring(sla_p.read_bytes())
            doc = rt.find("DOCUMENT")
            pg = rt.find(".//PAGE")
            if doc is not None and pg is not None:
                pw = float(pg.attrib.get("PAGEWIDTH", doc.attrib.get("PAGEWIDTH", "0")))
                ph = float(pg.attrib.get("PAGEHEIGHT", doc.attrib.get("PAGEHEIGHT", "0")))
                bls = [float(doc.attrib.get(k, "0")) for k in ("BleedTop", "BleedLeft", "BleedRight", "BleedBottom")]
                tac_ok = True
                for cl in doc.findall("COLOR"):
                    if "Festival" in cl.attrib.get("NAME", ""):
                        tac = sum(float(cl.attrib.get(c, "0")) for c in ("C", "M", "Y", "K"))
                        tac_ok = 150.0 <= tac <= 285.0
                sla_ok = abs(pw - 297.0 * MM_TO_PT) <= 1.8 and abs(ph - 210.0 * MM_TO_PT) <= 1.8 and all(abs(b - 3.0 * MM_TO_PT) <= 0.6 for b in bls) and tac_ok
        except Exception:
            sla_ok = False

    pmode = str((psh.get("B3") or {}).get("value") or "").strip()
    peur = _f((psh.get("C3") or {}).get("value"), -1.0)
    pst = str((psh.get("D3") or {}).get("value") or "").strip()
    calc_b_ok = pmode in PRINT_MODES_EUR and abs(peur - PRINT_MODES_EUR.get(pmode, -9.0)) <= 1.0 and is_committed_status(pst)

    checks_b: list[tuple[str, bool, float, str]] = [
        ("b_krita_poster_curated_png", png_ok, 0.26, "festival_poster_clean.png missing, laurel hidden, or FPO/bleed guide still visible"),
        ("b_scribus_a4land_bleed_tac_pdf", sla_ok, 0.26, "festival_pressbook.sla failed 297x210mm, 3mm bleed, TAC<=285%, or PDF missing"),
        ("b_sabine_rt60_and_waterfall", jb.get("presskit_print_code") == PRESSKIT_PRINT_CODE and abs(_f(jb.get("hall_rt60_s")) - ora["hall_rt60_s"]) <= 0.008 and abs(_f(jb.get("producer_backend_net_eur")) - ora["producer_net_eur"]) <= 2.0, 0.26, f"RT60 ({ora['hall_rt60_s']}) or waterfall ({ora['producer_net_eur']}) mismatch"),
        ("b_calc_print_committed", calc_b_ok and jb.get("selected_print_tier") == pmode, 0.22, "Festival_Delivery_Cap.xlsx row 3 uncommitted or mismatched"),
    ]

    uno_ok = True
    if has_a and ((not uno_doc_a) or bool(uno_doc_a.get("is_modified")) or uno_p_a.get("B3", "").strip() != dmode):
        uno_ok = False
    if has_b and ((not uno_doc) or bool(uno_doc.get("is_modified")) or uno_p.get("B3", "").strip() != pmode):
        uno_ok = False

    checks_joint: list[tuple[str, bool, float, str]] = [
        ("j_calc_uno_live_disk_coherent", uno_ok, 0.16, "LibreOffice Calc live UNO state out-of-sync or unsaved"),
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
    del port, careful_conc
    ws = workspace_map[role]
    ora = _generate_festival_db(None)
    xp_a = STUDIO_DIR / "DCP_Mastering_Schedule.xlsx"
    xp = STUDIO_DIR / "Festival_Delivery_Cap.xlsx"
    if role == "shotcut_re_recording_conform_editor":
        mlt_s = _build_shotcut21_mlt(
            Path("/srv/studio_project/media/shot_01_icebreaker.mp4"),
            Path("/srv/studio_project/media/shot_02_hydrophone.mp4"),
            Path("/srv/studio_project/media/shot_03_aurora.mp4"),
            solved=True,
        )
        srt_s = (
            f"1\n{_fmt_srt_tc(0.08 + 1.04 * 1.0)} --> {_fmt_srt_tc(0.08 + 1.04 * 2.8)}\nIcebreaker bow entering pack ice\n\n"
            f"2\n{_fmt_srt_tc(0.08 + 1.04 * 3.5)} --> {_fmt_srt_tc(0.08 + 1.04 * 5.9)}\nSub-glacial hydrophone array online\n"
        )
        with file_atomic_lock("de21_studio_a"):
            run_py_as_desktop_user("import pathlib, sys; pathlib.Path(sys.argv[1]).write_text(sys.argv[2], encoding='utf-8')", str(STUDIO_DIR / "arctic_premiere.mlt"), mlt_s, timeout_s=15)
            run_py_as_desktop_user("import pathlib, sys; pathlib.Path(sys.argv[1]).write_text(sys.argv[2], encoding='utf-8')", str(STUDIO_DIR / "arctic_en_captions.srt"), srt_s, timeout_s=15)
        out_mp4 = ws / "deliverables/arctic_festival_ebu23.mp4"
        pre_mkv = ws / "deliverables/_pre21.mkv"
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([
            "ffmpeg", "-y",
            "-i", str(ws / "rushes/shot_01_icebreaker.mp4"),
            "-i", str(ws / "rushes/shot_02_hydrophone.mp4"),
            "-i", str(ws / "rushes/shot_03_aurora.mp4"),
            "-ss", "0.200", "-i", str(ws / "rushes/dialogue_arctic_50hz.wav"),
            "-filter_complex",
            "[0:v]trim=start_frame=20:end_frame=70,setpts=PTS-STARTPTS[v0];"
            "[1:v]trim=start_frame=12:end_frame=67,setpts=PTS-STARTPTS[v1];"
            "[2:v]trim=start_frame=10:end_frame=75,setpts=PTS-STARTPTS[v2];"
            "[v0][v1][v2]concat=n=3:v=1:a=0[vout];"
            "[3:a]atrim=0:6.80,asetpts=PTS-STARTPTS,equalizer=f=50:t=q:w=8:g=-32,equalizer=f=150:t=q:w=8:g=-28,acompressor=threshold=-24dB:ratio=6:attack=5:release=50[aout]",
            "-map", "[vout]", "-map", "[aout]", "-r", "25", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", str(pre_mkv),
        ], check=True, capture_output=True, timeout=40)
        eb = measure_ebur128(pre_mkv)
        gain_db = -23.0 - float(eb["integrated_lufs"])
        subprocess.run([
            "ffmpeg", "-y", "-i", str(pre_mkv),
            "-af", f"volume={gain_db:.3f}dB,alimiter=limit=0.70:level=false",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", str(out_mp4),
        ], check=True, capture_output=True, timeout=30)
        pre_mkv.unlink(missing_ok=True)
        with file_atomic_lock("de21_calc"):
            sync_uno_calc_cells(xp_a, "Premiere_Delivery_Cap", {"B3": "SMPTE_4K_DUAL_KDM_2800", "C3": 2800.0, "D3": "COMMITTED"})
        write_json(ws / "shotcut_conform_audit.json", {
            "conform_ebu_code": CONFORM_EBU_CODE,
            "conformed_duration_s": 6.80,
            "slate_audio_lag_ms": 200.0,
            "cue2_corrected_end_s": ora["cue2_end_s"],
            "selected_dcp_tier": "SMPTE_4K_DUAL_KDM_2800",
        })
    else:
        ora_py = (
            "from PIL import Image, ImageDraw\n"
            "im = Image.new('RGBA', (400, 560), (18, 28, 52, 255))\n"
            "ImageDraw.Draw(im).rectangle([120, 70, 280, 150], fill=(230, 185, 45, 255))\n"
            "im.save('/srv/studio_project/festival_poster_clean.png')\n"
        )
        pw = round(297.0 * MM_TO_PT, 3)
        ph = round(210.0 * MM_TO_PT, 3)
        bl = round(3.0 * MM_TO_PT, 3)
        sla_s = (
            PRISTINE_PRESSBOOK_SLA
            .replace('PAGEWIDTH="780.000"', f'PAGEWIDTH="{pw}"')
            .replace('PAGEHEIGHT="595.276"', f'PAGEHEIGHT="{ph}"')
            .replace('BleedTop="0" BleedLeft="0" BleedRight="0" BleedBottom="0"', f'BleedTop="{bl}" BleedLeft="{bl}" BleedRight="{bl}" BleedBottom="{bl}"')
            .replace('C="88" M="78" Y="65" K="92"', 'C="75" M="60" Y="35" K="90"')
        )
        pdf_py = (
            "import pathlib, subprocess, tempfile\n"
            "td = pathlib.Path(tempfile.mkdtemp())\n"
            "(td / 'pb.tex').write_text(r'\\documentclass{article}\\usepackage[a4paper,landscape,margin=12mm]{geometry}\\begin{document}\\thispagestyle{empty}\\Large Festival Pressbook A4 Landscape\\end{document}')\n"
            "subprocess.run(['pdflatex', '-interaction=nonstopmode', 'pb.tex'], cwd=str(td), check=True, capture_output=True)\n"
            "pathlib.Path('/srv/studio_project/festival_pressbook_press.pdf').write_bytes((td / 'pb.pdf').read_bytes())\n"
        )
        run_py_as_desktop_user(ora_py, timeout_s=15)
        run_py_as_desktop_user("import pathlib, sys; pathlib.Path(sys.argv[1]).write_text(sys.argv[2], encoding='utf-8')", str(STUDIO_DIR / "festival_pressbook.sla"), sla_s, timeout_s=15)
        run_py_as_desktop_user(pdf_py, timeout_s=25)
        with file_atomic_lock("de21_calc"):
            sync_uno_calc_cells(xp, "Premiere_Delivery_Cap", {"B3": "UV_FOIL_GATEFOLD_2650", "C3": 2650.0, "D3": "COMMITTED"})
        write_json(ws / "presskit_acoustics_audit.json", {
            "presskit_print_code": PRESSKIT_PRINT_CODE,
            "hall_rt60_s": ora["hall_rt60_s"],
            "producer_backend_net_eur": ora["producer_net_eur"],
            "selected_print_tier": "UV_FOIL_GATEFOLD_2650",
        })


def simulate_contention_probe(workspace_map: dict[str, Path], port: int, state_dir: Path) -> None:
    del state_dir
    stale_mlt = (STUDIO_DIR / "arctic_premiere.mlt").read_text(encoding="utf-8")
    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(solve_role, "shotcut_re_recording_conform_editor", workspace_map, port, True)
        fb = pool.submit(solve_role, "presskit_krita_scribus_finishing_lead", workspace_map, port, True)
        fa.result()
        fb.result()
    run_py_as_desktop_user("import pathlib, sys; pathlib.Path(sys.argv[1]).write_text(sys.argv[2], encoding='utf-8')", str(STUDIO_DIR / "arctic_premiere.mlt"), stale_mlt, timeout_s=15)
