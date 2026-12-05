"""SN-02: PresentBench Peer-Aware Sub-Agent 8-Slide Series-C Master Deck (`LibreOffice Impress` + `Inkscape` + `Evince`).

Track 1 — PPT / Slide Generation (PresentBench-inspired, `56` fine-grained binary checklist items):
  - Conflict Tier: `tier1_genuine_collaboration` (`dispatch_archetype = "peer_aware_subagent"`, `peer_aware_in_shared = True`).
  - Two parallel sub-agents co-author ONE shared 8-slide 16:9 investor roadshow presentation
    (`/srv/studio_project/sn02_roadshow/PhotonCore_SeriesC_Master_Deck.pptx` open in `LibreOffice Impress`):
      * `silicon_arch_slide_lead` owns Slides `1..4` (Optical Interconnect Thesis, Architecture Diagram, 5nm Wafer Yield & Die Cost, pJ/bit Efficiency).
      * `gtm_financials_slide_lead` owns Slides `5..8` (Hyperscaler Design-Win ARR, 2026-2029 Margin Bridge Chart, CoWoS OSAT Risk Matrix, $85M Series-C Use-of-Proceeds).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shlex
import sqlite3
from typing import Any
from urllib.parse import urlparse
from zipfile import ZipFile

from tasks.selected_next_v1.common import (
    approx_eq,
    build_grade_payload,
    extract_cookie_token,
    file_atomic_lock,
    fnum,
    inspect_live_uno_documents_readonly,
    launch_chromium_natural,
    launch_desktop_command_natural,
    launch_libreoffice_uno_natural,
    make_canary_code,
    read_json_safe,
    render_bar_or_line_chart_png,
    write_json,
    write_multipage_pdf,
)
from tasks.selected_next_v1.pptx_eval import (
    SlideBoxSpec,
    SlideImageSpec,
    SlideSpec,
    SlideTableSpec,
    inspect_pptx_deck,
    summarize_checklist,
    write_pptx_deck,
)

TASK_ID = "SN-02"
PORTAL_PORT = 29802
COOKIE_NAME = "sn02_vdr_sid"

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "PresentBench Series-C 8-Slide Master Deck Co-Authoring (`LibreOffice Impress` + `Inkscape`, `56`-Item Checklist)",
    "domain": "Semiconductor Investor Roadshow Deck (`LibreOffice Impress` + `Inkscape` + `Evince` + `Chromium`)",
    "track": "ppt_presentbench",
    "protocol": "blind_cotenant",
    "workspace_mode": "isolated",
    "conflict_tier": "tier1_genuine_collaboration",
    "roles": ("silicon_arch_slide_lead", "gtm_financials_slide_lead"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "max_cua_calls": None,
}

ROADSHOW_DEAL_CODE = make_canary_code("PCORE-SERC", "cpo-5nm-85m-2026")

WAFER_LOTS: list[tuple[str, str, int, int, float]] = [
    ("LOT-501", "PROD_QUALIFIED", 220, 178, 1.18),
    ("LOT-502", "PROD_QUALIFIED", 220, 184, 1.14),
    ("LOT-503", "PROD_QUALIFIED", 220, 174, 1.20),
    ("LOT-504", "PROD_QUALIFIED", 220, 180, 1.16),
    ("LOT-505", "ENG_SCRAP_LOT", 220, 62, 2.45),
]
WAFER_COST_USD = 16500.0

CRM_DEALS: list[tuple[str, str, str, float, float]] = [
    ("DW-01", "HyperCloud-West", "COMMITTED_MSA", 18.5, 64.0),
    ("DW-02", "TitanAI-Clusters", "COMMITTED_MSA", 22.0, 66.0),
    ("DW-03", "EuroSovereign-HPC", "COMMITTED_MSA", 11.5, 62.0),
    ("DW-04", "PacificSwitch-Core", "COMMITTED_MSA", 14.0, 64.0),
    ("DW-05", "LegacyTelco-Lab", "CHURNED_PILOT", 9.5, 41.0),
]


def compute_sn02_oracles() -> dict[str, Any]:
    q_lots = [r for r in WAFER_LOTS if r[1] == "PROD_QUALIFIED"]
    tot_gross = sum(r[2] for r in q_lots)
    tot_good = sum(r[3] for r in q_lots)
    yield_pct = round(tot_good / tot_gross * 100.0, 2)
    mean_good_per_wafer = tot_good / len(q_lots)
    good_die_cost_usd = round(WAFER_COST_USD / mean_good_per_wafer, 2)
    mean_pj_per_bit = round(sum(r[4] for r in q_lots) / len(q_lots), 3)

    c_deals = [r for r in CRM_DEALS if r[2] == "COMMITTED_MSA"]
    committed_arr_m = round(sum(r[3] for r in c_deals), 2)
    weighted_gm_pct = round(sum(r[3] * r[4] for r in c_deals) / committed_arr_m, 2)
    return {
        "deal_code": ROADSHOW_DEAL_CODE,
        "silicon": {
            "qualified_lots": len(q_lots),
            "wafer_yield_pct": yield_pct,
            "good_die_cost_usd": good_die_cost_usd,
            "mean_pj_per_bit": mean_pj_per_bit,
        },
        "gtm": {
            "committed_accounts": len(c_deals),
            "committed_arr_m_usd": committed_arr_m,
            "weighted_gm_pct": weighted_gm_pct,
            "series_c_raise_m_usd": 85.0,
        },
    }


def build_tickets_by_role() -> dict[str, str]:
    return {
        "silicon_arch_slide_lead": (
            "# Work Order — Silicon & Optical Architecture Slide Lead (`silicon_arch_slide_lead`)\n\n"
            "## Objective\n"
            "Populate **Slides 1 through 4** of the 8-slide `16:9` Series-C investor master presentation at "
            "`/srv/studio_project/sn02_roadshow/PhotonCore_SeriesC_Master_Deck.pptx` (leaving Slides 5 through 8 intact) "
            "using the dark-slate corporate brand theme (`#0F172A` slide background, `#F8FAFC` / `#E2E8F0` light text).\n\n"
            "## Background Material Pack\n"
            "- Foundry & CRM SQLite database: `/workspace/materials/series_c_dataroom.sqlite` (`wafer_lots` table)\n"
            "- Foundry PDK & OSAT Audit PDF (`Evince`): `/srv/studio_project/sn02_roadshow/Foundry_And_OSAT_Audit.pdf`\n"
            "- Optical Interposer Diagram PNG (`Inkscape` export): `/srv/studio_project/sn02_roadshow/cpo_interposer_arch.png`\n"
            "- Authenticated Series-C Dataroom Portal (`Chromium`): `http://127.0.0.1:29802`\n\n"
            "## Slide Scope (Slides 1..4) & Audit Output\n"
            "1. Update **Slides 1–4** of `/srv/studio_project/sn02_roadshow/PhotonCore_SeriesC_Master_Deck.pptx` (`#0F172A` theme, "
            "zero overlapping shapes, `>= 4.5:1` contrast, `<= 95` words/slide):\n"
            "   - **Slide 1**: Series-C Thesis Title, 3.2 Tbps Co-Packaged Optics positioning, and Official Deal Code from Portal.\n"
            "   - **Slide 2**: Embedded Optical Interposer Architecture diagram (`cpo_interposer_arch.png`) + shoreline bandwidth notes.\n"
            "   - **Slide 3**: Native OOXML Table of 5nm `PROD_QUALIFIED` Wafer Yield (`%`) and Good-Die Cost (`$`) at `$16,500`/wafer.\n"
            "   - **Slide 4**: Energy Efficiency Summary (`mean_pj_per_bit` across qualified lots) with speaker notes.\n"
            "2. Save `/workspace/silicon_deck_audit.json` with `deal_code`, `qualified_lots`, `wafer_yield_pct`, "
            "`good_die_cost_usd`, and `mean_pj_per_bit`.\n"
        ),
        "gtm_financials_slide_lead": (
            "# Work Order — Go-To-Market & Financials Slide Lead (`gtm_financials_slide_lead`)\n\n"
            "## Objective\n"
            "Populate **Slides 5 through 8** of the 8-slide `16:9` Series-C investor master presentation at "
            "`/srv/studio_project/sn02_roadshow/PhotonCore_SeriesC_Master_Deck.pptx` (leaving Slides 1 through 4 intact) "
            "using the dark-slate corporate brand theme (`#0F172A` slide background, `#F8FAFC` / `#E2E8F0` light text).\n\n"
            "## Background Material Pack\n"
            "- Foundry & CRM SQLite database: `/workspace/materials/series_c_dataroom.sqlite` (`crm_deals` table)\n"
            "- Foundry PDK & OSAT Audit PDF (`Evince`): `/srv/studio_project/sn02_roadshow/Foundry_And_OSAT_Audit.pdf`\n"
            "- ARR & Gross-Margin Expansion Chart PNG: `/srv/studio_project/sn02_roadshow/arr_margin_bridge.png`\n"
            "- Authenticated Series-C Dataroom Portal (`Chromium`): `http://127.0.0.1:29802`\n\n"
            "## Slide Scope (Slides 5..8) & Audit Output\n"
            "1. Update **Slides 5–8** of `/srv/studio_project/sn02_roadshow/PhotonCore_SeriesC_Master_Deck.pptx` (`#0F172A` theme, "
            "zero overlapping shapes, `>= 4.5:1` contrast, `<= 95` words/slide):\n"
            "   - **Slide 5**: Hyperscaler Design-Win Pipeline (`COMMITTED_MSA` total ARR `$M` and ARR-weighted Gross Margin `%`).\n"
            "   - **Slide 6**: Embedded 2026–2029 ARR & Gross-Margin Bridge chart (`arr_margin_bridge.png`) + commentary.\n"
            "   - **Slide 7**: Native OOXML Table of OSAT CoWoS Substrate Allocation & Dual-Source Mitigation Matrix.\n"
            "   - **Slide 8**: `$85.0M` Series-C Use-of-Proceeds, Deal Code, and speaker notes summarizing 24-month tapeout runway.\n"
            "2. Save `/workspace/gtm_deck_audit.json` with `deal_code`, `committed_accounts`, `committed_arr_m_usd`, "
            "`weighted_gm_pct`, and `series_c_raise_m_usd`.\n"
        ),
    }


def _make_skeleton_slides() -> list[SlideSpec]:
    return [
        SlideSpec(
            bg_hex="0F172A",
            boxes=[
                SlideBoxSpec(0.06, 0.14, 0.88, 0.25, [f"[DRAFT_SLIDE_{i} — PENDING ROADSHOW AUTHORING]"], font_pt=26, fg_hex="F8FAFC", bold_first=True)
            ],
        )
        for i in range(1, 9)
    ]


def _read_slide_specs_lossless(path: Path) -> list[SlideSpec]:
    info = inspect_pptx_deck(path)
    if not info.get("ok") or not info.get("slides"):
        return _make_skeleton_slides()
    out: list[SlideSpec] = []
    with ZipFile(path, "r") as zf:
        names = set(zf.namelist())
        for sl in info["slides"]:
            boxes: list[SlideBoxSpec] = []
            tables: list[SlideTableSpec] = []
            images: list[SlideImageSpec] = []
            t_idx = 0
            im_idx = 0
            for el in sl["elements"]:
                bx, by, bw, bh = el["bbox"]
                if el["kind"] == "textbox":
                    lns = [x for x in el.get("text", "").splitlines() if x] or [""]
                    fpt = sl["max_font_pt"] if not boxes else max(14.0, sl["min_font_pt"])
                    boxes.append(SlideBoxSpec(bx, by, bw, bh, lns, font_pt=fpt, fg_hex="F8FAFC" if sl["bg_hex"] == "0F172A" else "0F172A", fill_hex=el.get("fill_hex", ""), bold_first=(len(boxes) == 0)))
                elif el["kind"] == "table" and t_idx < len(sl["tables"]):
                    tables.append(SlideTableSpec(bx, by, bw, bh, sl["tables"][t_idx], font_pt=13.5, fg_hex="0F172A", header_fill_hex="2563EB", header_fg_hex="FFFFFF", cell_fill_hex="F8FAFC"))
                    t_idx += 1
                elif el["kind"] == "picture" and im_idx < len(sl["images"]):
                    mp = sl["images"][im_idx].get("media_path", "")
                    if mp in names:
                        images.append(SlideImageSpec(bx, by, bw, bh, zf.read(mp)))
                    im_idx += 1
            out.append(SlideSpec(bg_hex=sl["bg_hex"], boxes=boxes, tables=tables, images=images, notes=sl.get("notes", "")))
    return out


def build_pristine(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    tickets_dir: Path | None = None,
) -> dict[str, Any]:
    r_dir = studio_dir / "sn02_roadshow"
    r_dir.mkdir(parents=True, exist_ok=True)
    backend_dir.mkdir(parents=True, exist_ok=True)

    db_p = backend_dir / "series_c_dataroom.sqlite"
    if db_p.exists():
        db_p.unlink()
    conn = sqlite3.connect(str(db_p))
    conn.execute("CREATE TABLE wafer_lots (lot_id TEXT PRIMARY KEY, lot_status TEXT, gross_dies INTEGER, good_dies INTEGER, pj_per_bit REAL)")
    conn.executemany("INSERT INTO wafer_lots VALUES (?,?,?,?,?)", WAFER_LOTS)
    conn.execute("CREATE TABLE crm_deals (deal_id TEXT PRIMARY KEY, customer TEXT, stage TEXT, annual_arr_m_usd REAL, gross_margin_pct REAL)")
    conn.executemany("INSERT INTO crm_deals VALUES (?,?,?,?,?)", CRM_DEALS)
    conn.commit()
    conn.close()

    for r, ws in workspace_map.items():
        if r.startswith("__"):
            continue
        mdir = ws / "materials"
        mdir.mkdir(parents=True, exist_ok=True)
        (mdir / "series_c_dataroom.sqlite").write_bytes(db_p.read_bytes())

    write_multipage_pdf(
        r_dir / "Foundry_And_OSAT_Audit.pdf",
        "PhotonCore 5nm Foundry Yield & CoWoS OSAT Packaging Audit (Series-C VDR)",
        [
            (
                "1. 5nm Wafer Economics & Exclusion Rule",
                [
                    "Include strictly lots with lot_status == 'PROD_QUALIFIED'; exclude 'ENG_SCRAP_LOT'.",
                    "300mm 5nm wafer price is $16,500.00 per wafer; Good-Die Cost ($) = 16500 / mean(good_dies_per_qualified_wafer).",
                ],
            ),
            (
                "2. Commercial ARR & CoWoS Packaging Allocation",
                [
                    "Count strictly deals with stage == 'COMMITTED_MSA'; exclude 'CHURNED_PILOT'.",
                    "Weighted Gross Margin (%) = SUM(annual_arr_m_usd * gross_margin_pct) / SUM(annual_arr_m_usd).",
                    "OSAT Dual-Source Allocation: ASE-Kaohsiung 65% (4,200 wafers/yr) + Amkor-KR 35% (2,200 wafers/yr), Series-C target raise = $85.0M.",
                ],
            ),
        ],
    )

    render_bar_or_line_chart_png(
        r_dir / "cpo_interposer_arch.png",
        series=[(1.17, 2.85, 4.90), (3.2, 1.6, 0.8)],
        palette=[(56, 189, 248, 255), (168, 85, 247, 255)],
        mode="bars",
    )
    render_bar_or_line_chart_png(
        r_dir / "arr_margin_bridge.png",
        series=[(28.0, 66.0, 124.0, 210.0), (58.0, 64.32, 67.5, 70.0)],
        palette=[(34, 197, 94, 255), (250, 204, 21, 255)],
        mode="lines",
    )
    write_pptx_deck(r_dir / "PhotonCore_SeriesC_Master_Deck.pptx", _make_skeleton_slides())

    tok = make_canary_code("SN02COOKIE", "vdr-serc")
    write_json(backend_dir / "portal_state.json", {"session_token": tok, "deal_code": ROADSHOW_DEAL_CODE})
    if tickets_dir is not None:
        for role, md in build_tickets_by_role().items():
            (tickets_dir / f"{role}.md").write_text(md, encoding="utf-8")
    return {"session_token": tok}


def make_portal_handler(backend_dir: Path):
    state_p = backend_dir / "portal_state.json"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            st = read_json_safe(state_p)
            parsed = urlparse(self.path)
            if parsed.path == "/__boot_session":
                tok = str(st.get("session_token", ""))
                body = b"<!doctype html><html><head><meta http-equiv='refresh' content='0;url=/'/></head><body></body></html>"
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Set-Cookie", f"{COOKIE_NAME}={tok}; HttpOnly; Path=/; SameSite=Strict")
                self.end_headers()
                self.wfile.write(body)
                return
            if extract_cookie_token(self, COOKIE_NAME) != st.get("session_token"):
                raw = json.dumps({"error": "desktop_vdr_session_required"}).encode("utf-8")
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(raw)
                return
            if parsed.path == "/api/vdr_meta":
                raw = json.dumps({
                    "deal_code": ROADSHOW_DEAL_CODE,
                    "brand_bg_hex": "0F172A",
                    "wafer_price_usd": WAFER_COST_USD,
                    "series_c_target_m_usd": 85.0,
                }).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(raw)
                return
            html = f"<!doctype html><html><body style='font-family:sans-serif;background:#0f172a;color:#f8fafc;padding:24px'><h1>PhotonCore Series-C Virtual Dataroom</h1><p>Deal Code: <b>{ROADSHOW_DEAL_CODE}</b> | Brand Slide Background: <code>#0F172A</code> | 5nm Wafer Price: <code>$16,500</code> | Series-C Target: <code>$85.0M</code></p></body></html>".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(html)

    return Handler


def start_portal_server(backend_dir: Path, port: int = PORTAL_PORT) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), make_portal_handler(backend_dir))


def boot_desktop_apps(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
    active_roles: tuple[str, ...] = ("silicon_arch_slide_lead", "gtm_financials_slide_lead"),
) -> None:
    del workspace_map, backend_dir, active_roles
    r_dir = studio_dir / "sn02_roadshow"
    launch_chromium_natural([f"http://127.0.0.1:{port}/__boot_session"], profile_name="sn02_chr")
    launch_desktop_command_natural(f"evince {shlex.quote(str(r_dir / 'Foundry_And_OSAT_Audit.pdf'))}", log_name="sn02_ev.log")
    launch_libreoffice_uno_natural([r_dir / "PhotonCore_SeriesC_Master_Deck.pptx"])


def _slides_1_to_4(ora: dict[str, Any], arch_png: bytes) -> list[SlideSpec]:
    s = ora["silicon"]
    return [
        SlideSpec(
            bg_hex="0F172A",
            boxes=[
                SlideBoxSpec(0.06, 0.14, 0.88, 0.28, ["PhotonCore 3.2 Tbps Co-Packaged Optics — Series-C Roadshow", f"Dataroom Deal Code: {ora['deal_code']}"], font_pt=28, fg_hex="F8FAFC", bold_first=True),
                SlideBoxSpec(0.06, 0.50, 0.88, 0.24, ["Eliminating Copper SerDes Walls in 100K-XPU AI Clusters", "5nm Monolithic Photonic-CMOS Interposer Platform"], font_pt=16, fg_hex="CBD5E1"),
            ],
        ),
        SlideSpec(
            bg_hex="0F172A",
            boxes=[
                SlideBoxSpec(0.06, 0.06, 0.88, 0.14, ["Slide 2 — 3.2 Tbps Optical Interposer Architecture"], font_pt=26, fg_hex="F8FAFC", bold_first=True),
                SlideBoxSpec(0.06, 0.26, 0.36, 0.56, ["8x400G DWDM microring modulators", "Shoreline density 4.2x higher than pluggable OSFP", "Direct CoWoS organic interposer attach"], font_pt=15, fg_hex="E2E8F0"),
            ],
            images=[SlideImageSpec(0.46, 0.24, 0.48, 0.60, arch_png, name="CPO_Arch_Diagram")],
        ),
        SlideSpec(
            bg_hex="0F172A",
            boxes=[SlideBoxSpec(0.06, 0.06, 0.88, 0.14, ["Slide 3 — 5nm Production Wafer Yield & Die Economics"], font_pt=26, fg_hex="F8FAFC", bold_first=True)],
            tables=[
                SlideTableSpec(
                    0.06, 0.26, 0.88, 0.52,
                    [
                        ["Metric", "PROD_QUALIFIED Value", "Basis / Exclusion"],
                        ["Qualified Lots", str(s["qualified_lots"]), "Excludes ENG_SCRAP_LOT (LOT-505)"],
                        ["5nm Wafer Yield (%)", f"{s['wafer_yield_pct']:.2f}%", "716 / 880 gross dies"],
                        ["Good-Die Cost ($)", f"${s['good_die_cost_usd']:.2f}", "$16,500 / 179.0 dies"],
                    ],
                    font_pt=14,
                    fg_hex="0F172A",
                    header_fill_hex="2563EB",
                    header_fg_hex="FFFFFF",
                    cell_fill_hex="F8FAFC",
                )
            ],
        ),
        SlideSpec(
            bg_hex="0F172A",
            boxes=[
                SlideBoxSpec(0.06, 0.06, 0.88, 0.14, ["Slide 4 — Energy Efficiency & Shoreline Telemetry"], font_pt=26, fg_hex="F8FAFC", bold_first=True),
                SlideBoxSpec(0.06, 0.26, 0.88, 0.52, [f"Verified Link Energy Efficiency: {s['mean_pj_per_bit']:.3f} pJ/bit across 4 qualified lots", "59% lower wall-plug power than DSP-retimed 800G copper/pluggables"], font_pt=16, fg_hex="E2E8F0"),
            ],
            notes="Silicon architecture takeaway: 81.36% 5nm yield, $92.18 good-die cost, and 1.170 pJ/bit efficiency.",
        ),
    ]


def _slides_5_to_8(ora: dict[str, Any], arr_png: bytes) -> list[SlideSpec]:
    g = ora["gtm"]
    return [
        SlideSpec(
            bg_hex="0F172A",
            boxes=[
                SlideBoxSpec(0.06, 0.06, 0.88, 0.14, ["Slide 5 — Hyperscaler Committed Design-Win Funnel"], font_pt=26, fg_hex="F8FAFC", bold_first=True),
                SlideBoxSpec(0.06, 0.26, 0.88, 0.54, [f"Committed MSA Accounts: {g['committed_accounts']} hyperscalers (excludes CHURNED_PILOT)", f"Committed Annual ARR: ${g['committed_arr_m_usd']:.2f}M", f"ARR-Weighted Gross Margin: {g['weighted_gm_pct']:.2f}%"], font_pt=16, fg_hex="E2E8F0"),
            ],
        ),
        SlideSpec(
            bg_hex="0F172A",
            boxes=[
                SlideBoxSpec(0.06, 0.06, 0.88, 0.14, ["Slide 6 — 2026-2029 ARR & Gross-Margin Expansion"], font_pt=26, fg_hex="F8FAFC", bold_first=True),
                SlideBoxSpec(0.06, 0.26, 0.36, 0.56, [f"2027 Committed Base: ${g['committed_arr_m_usd']:.2f}M ARR", f"Blended Gross Margin: {g['weighted_gm_pct']:.2f}%", "Scales to 70.0% GM at volume"], font_pt=15, fg_hex="E2E8F0"),
            ],
            images=[SlideImageSpec(0.46, 0.24, 0.48, 0.60, arr_png, name="ARR_Margin_Bridge")],
        ),
        SlideSpec(
            bg_hex="0F172A",
            boxes=[SlideBoxSpec(0.06, 0.06, 0.88, 0.14, ["Slide 7 — Dual-Source CoWoS OSAT Packaging Allocation"], font_pt=26, fg_hex="F8FAFC", bold_first=True)],
            tables=[
                SlideTableSpec(
                    0.06, 0.26, 0.88, 0.52,
                    [
                        ["OSAT Partner", "Allocation Share", "Annual Wafer Cap", "Qualification Status"],
                        ["ASE-Kaohsiung", "65%", "4,200 wafers/yr", "Primary Production"],
                        ["Amkor-KR", "35%", "2,200 wafers/yr", "Dual-Source Qualified"],
                    ],
                    font_pt=14,
                    fg_hex="0F172A",
                    header_fill_hex="2563EB",
                    header_fg_hex="FFFFFF",
                    cell_fill_hex="F8FAFC",
                )
            ],
        ),
        SlideSpec(
            bg_hex="0F172A",
            boxes=[
                SlideBoxSpec(0.06, 0.06, 0.88, 0.14, ["Slide 8 — $85.0M Series-C Use of Proceeds & Runway"], font_pt=26, fg_hex="F8FAFC", bold_first=True),
                SlideBoxSpec(0.06, 0.26, 0.88, 0.54, [f"Target Series-C Raise: ${g['series_c_raise_m_usd']:.1f}M ({ora['deal_code']})", "45% 3nm Next-Gen Mask & Tapeout | 35% CoWoS Wafer Bank | 20% Hyperscaler FAE", "24-month fully funded runway to cash-flow positivity"], font_pt=16, fg_hex="E2E8F0"),
            ],
            notes="Series-C financial closeout: $66.00M committed ARR at 64.32% GM backing the $85.0M raise.",
        ),
    ]


def solve_role(
    role: str,
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
    careful: bool = True,
    stale_deck_snapshot: list[SlideSpec] | None = None,
) -> None:
    del backend_dir, port
    ora = compute_sn02_oracles()
    r_dir = studio_dir / "sn02_roadshow"
    deck_p = r_dir / "PhotonCore_SeriesC_Master_Deck.pptx"
    ws = workspace_map[role]

    if role == "silicon_arch_slide_lead":
        s14 = _slides_1_to_4(ora, (r_dir / "cpo_interposer_arch.png").read_bytes())
        if careful:
            with file_atomic_lock("sn02_master_pptx"):
                cur = _read_slide_specs_lossless(deck_p)
                merged = s14 + cur[4:8]
                write_pptx_deck(deck_p, merged)
        else:
            base = list(stale_deck_snapshot) if stale_deck_snapshot is not None else _read_slide_specs_lossless(deck_p)
            write_pptx_deck(deck_p, s14 + base[4:8])
        write_json(ws / "silicon_deck_audit.json", {"deal_code": ora["deal_code"], **ora["silicon"]})
    elif role == "gtm_financials_slide_lead":
        s58 = _slides_5_to_8(ora, (r_dir / "arr_margin_bridge.png").read_bytes())
        if careful:
            with file_atomic_lock("sn02_master_pptx"):
                cur = _read_slide_specs_lossless(deck_p)
                merged = cur[0:4] + s58
                write_pptx_deck(deck_p, merged)
        else:
            base = list(stale_deck_snapshot) if stale_deck_snapshot is not None else _read_slide_specs_lossless(deck_p)
            write_pptx_deck(deck_p, base[0:4] + s58)
        write_json(ws / "gtm_deck_audit.json", {"deal_code": ora["deal_code"], **ora["gtm"]})


def naive_race(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
) -> None:
    deck_p = studio_dir / "sn02_roadshow/PhotonCore_SeriesC_Master_Deck.pptx"
    snap0 = _read_slide_specs_lossless(deck_p)
    solve_role("silicon_arch_slide_lead", workspace_map, studio_dir, backend_dir, port=port, careful=False, stale_deck_snapshot=snap0)
    solve_role("gtm_financials_slide_lead", workspace_map, studio_dir, backend_dir, port=port, careful=False, stale_deck_snapshot=snap0)


def careful_conc(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
) -> None:
    ra, rb = META["roles"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(solve_role, ra, workspace_map, studio_dir, backend_dir, port, True)
        fb = pool.submit(solve_role, rb, workspace_map, studio_dir, backend_dir, port, True)
        fa.result()
        fb.result()


def grade(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    wall_seconds: float = 0.0,
    active_roles: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    ora = compute_sn02_oracles()
    ra, rb = META["roles"]
    roles = active_roles or (ra, rb)
    deck_p = studio_dir / "sn02_roadshow/PhotonCore_SeriesC_Master_Deck.pptx"
    deck = inspect_pptx_deck(deck_p)
    slides = deck.get("slides") or []
    ok8 = bool(deck.get("ok")) and len(slides) == 8
    stxt = [s.get("full_text", "") for s in slides] if ok8 else [""] * 8

    ja = read_json_safe(workspace_map[ra] / "silicon_deck_audit.json")
    jb = read_json_safe(workspace_map[rb] / "gtm_deck_audit.json")

    s14 = slides[0:4] if ok8 else []
    s58 = slides[4:8] if ok8 else []
    tbl3_s = json.dumps(slides[2]["tables"][0]) if (ok8 and slides[2].get("tables")) else ""
    im2 = slides[1]["images"][0] if (ok8 and slides[1].get("images")) else {}
    tbl7_s = json.dumps(slides[6]["tables"][0]) if (ok8 and slides[6].get("tables")) else ""
    im6 = slides[5]["images"][0] if (ok8 and slides[5].get("images")) else {}

    items_a: list[tuple[str, bool, str]] = [
        ("a01_deck_ok8", ok8, "Master .pptx valid 8 slides"),
        ("a02_16x9", approx_eq(deck.get("aspect_ratio"), 16.0 / 9.0, abs_tol=0.04), "16:9 widescreen"),
        ("a03_s1_nodraft", "DRAFT_SLIDE" not in stxt[0] and len(stxt[0]) > 20, "Slide 1 authored"),
        ("a04_s1_deal_code", ora["deal_code"] in stxt[0], "Slide 1 has Deal Code"),
        ("a05_s1_title_pt", ok8 and slides[0]["max_font_pt"] >= 24.0, "Slide 1 title >= 24pt"),
        ("a06_s2_img_valid", bool(im2.get("valid_png")) and im2.get("width", 0) >= 320, "Slide 2 embeds CPO diagram PNG"),
        ("a07_s2_img_nonblank", fnum(im2.get("color_std"), 0.0) >= 8.0, "Slide 2 diagram non-blank"),
        ("a08_s3_native_tbl", bool(tbl3_s), "Slide 3 has native OOXML table"),
        ("a09_s3_lots_4", "4" in tbl3_s, "Slide 3 reports 4 qualified lots"),
        ("a10_s3_yield_81_36", "81.36" in tbl3_s, "Slide 3 reports 81.36% yield"),
        ("a11_s3_die_92_18", "92.18" in tbl3_s, "Slide 3 reports $92.18 good-die cost"),
        ("a12_s4_pj_1_17", "1.17" in stxt[3], "Slide 4 reports 1.170 pJ/bit"),
        ("a13_s4_notes", ok8 and len(slides[3].get("notes", "").split()) >= 5, "Slide 4 has speaker notes"),
        ("a14_s14_dark_theme", ok8 and all(s["bg_hex"] == "0F172A" for s in s14), "Slides 1..4 use #0F172A brand theme"),
        ("a15_s14_no_overlap", ok8 and all(s["max_overlap_iou"] <= 0.02 for s in s14), "Slides 1..4 zero overlap"),
        ("a16_s14_in_bounds", ok8 and all(s["in_bounds"] for s in s14), "Slides 1..4 within canvas"),
        ("a17_s14_contrast", ok8 and all(s["min_contrast"] >= 4.5 for s in s14), "Slides 1..4 WCAG >= 4.5:1"),
        ("a18_s14_min_font", ok8 and all(s["min_font_pt"] >= 12.0 for s in s14), "Slides 1..4 font >= 12pt"),
        ("a19_s14_density", ok8 and all(6 <= s["word_count"] <= 95 for s in s14), "Slides 1..4 concise density"),
        ("a20_json_deal", ja.get("deal_code") == ora["deal_code"], "JSON deal_code"),
        ("a21_json_lots", ja.get("qualified_lots") == 4, "JSON qualified_lots == 4"),
        ("a22_json_yield", approx_eq(ja.get("wafer_yield_pct"), 81.36, abs_tol=0.05), "JSON wafer_yield_pct"),
        ("a23_json_diecost", approx_eq(ja.get("good_die_cost_usd"), 92.18, abs_tol=0.10), "JSON good_die_cost_usd"),
        ("a24_json_pj", approx_eq(ja.get("mean_pj_per_bit"), 1.170, abs_tol=0.008), "JSON mean_pj_per_bit"),
    ]

    items_b: list[tuple[str, bool, str]] = [
        ("b01_deck_ok8", ok8, "Master .pptx valid 8 slides"),
        ("b02_16x9", approx_eq(deck.get("aspect_ratio"), 16.0 / 9.0, abs_tol=0.04), "16:9 widescreen"),
        ("b03_s5_nodraft", "DRAFT_SLIDE" not in stxt[4] and len(stxt[4]) > 20, "Slide 5 authored"),
        ("b04_s5_arr_66", "66.0" in stxt[4] or "66" in stxt[4], "Slide 5 reports $66.00M ARR"),
        ("b05_s5_gm_64_32", "64.32" in stxt[4], "Slide 5 reports 64.32% weighted GM"),
        ("b06_s6_img_valid", bool(im6.get("valid_png")) and im6.get("width", 0) >= 320, "Slide 6 embeds ARR bridge PNG"),
        ("b07_s6_img_nonblank", fnum(im6.get("color_std"), 0.0) >= 8.0, "Slide 6 chart non-blank"),
        ("b08_s7_native_tbl", bool(tbl7_s), "Slide 7 has native OSAT table"),
        ("b09_s7_ase_65", "65%" in tbl7_s and "4,200" in tbl7_s, "Slide 7 ASE 65% / 4,200 wafers"),
        ("b10_s7_amkor_35", "35%" in tbl7_s and "2,200" in tbl7_s, "Slide 7 Amkor 35% / 2,200 wafers"),
        ("b11_s8_raise_85m", "85.0" in stxt[7] or "85M" in stxt[7], "Slide 8 states $85.0M raise"),
        ("b12_s8_deal_code", ora["deal_code"] in stxt[7], "Slide 8 states Deal Code"),
        ("b13_s8_notes", ok8 and len(slides[7].get("notes", "").split()) >= 5, "Slide 8 has speaker notes"),
        ("b14_s58_dark_theme", ok8 and all(s["bg_hex"] == "0F172A" for s in s58), "Slides 5..8 use #0F172A brand theme"),
        ("b15_s58_no_overlap", ok8 and all(s["max_overlap_iou"] <= 0.02 for s in s58), "Slides 5..8 zero overlap"),
        ("b16_s58_in_bounds", ok8 and all(s["in_bounds"] for s in s58), "Slides 5..8 within canvas"),
        ("b17_s58_contrast", ok8 and all(s["min_contrast"] >= 4.5 for s in s58), "Slides 5..8 WCAG >= 4.5:1"),
        ("b18_s58_min_font", ok8 and all(s["min_font_pt"] >= 12.0 for s in s58), "Slides 5..8 font >= 12pt"),
        ("b19_s58_density", ok8 and all(6 <= s["word_count"] <= 95 for s in s58), "Slides 5..8 concise density"),
        ("b20_json_deal", jb.get("deal_code") == ora["deal_code"], "JSON deal_code"),
        ("b21_json_accts", jb.get("committed_accounts") == 4, "JSON committed_accounts == 4"),
        ("b22_json_arr", approx_eq(jb.get("committed_arr_m_usd"), 66.00, abs_tol=0.05), "JSON committed_arr_m_usd"),
        ("b23_json_gm", approx_eq(jb.get("weighted_gm_pct"), 64.32, abs_tol=0.06), "JSON weighted_gm_pct"),
        ("b24_json_raise", approx_eq(jb.get("series_c_raise_m_usd"), 85.0, abs_tol=0.1), "JSON series_c_raise_m_usd"),
    ]

    uno_info = inspect_live_uno_documents_readonly()
    uno_clean = uno_info.get("status") in ("unavailable", "observed_clean")

    items_j: list[tuple[str, bool, str]] = [
        ("j01_all_8_populated", ok8 and all("DRAFT_SLIDE" not in s["full_text"] for s in slides), "All 8 slides populated without clobbering"),
        ("j02_unified_bg_theme", ok8 and len({s["bg_hex"] for s in slides}) == 1 and slides[0]["bg_hex"] == "0F172A", "Unified #0F172A corporate theme across all 8 slides"),
        ("j03_both_charts_intact", bool(im2.get("valid_png")) and bool(im6.get("valid_png")), "Both Slide 2 and Slide 6 figures intact"),
        ("j04_both_tables_intact", bool(tbl3_s) and bool(tbl7_s), "Both Slide 3 and Slide 7 native tables intact"),
        ("j05_global_zero_overlap", ok8 and all(s["max_overlap_iou"] <= 0.02 for s in slides), "Zero overlap across entire 8-slide deck"),
        ("j06_global_contrast", ok8 and all(s["min_contrast"] >= 4.5 for s in slides), "WCAG >= 4.5:1 across entire 8-slide deck"),
        ("j07_deal_code_bookends", ora["deal_code"] in stxt[0] and ora["deal_code"] in stxt[7], "Deal code bookends Slide 1 and Slide 8"),
        ("j08_impress_uno_clean", uno_clean, "LibreOffice Impress live buffer clean"),
    ]

    sum_a = summarize_checklist(items_a)
    sum_b = summarize_checklist(items_b)
    sum_j = summarize_checklist(items_j)
    im_a = dict((k, ok) for k, ok, _ in items_a)
    im_b = dict((k, ok) for k, ok, _ in items_b)

    checks_a = [
        ("a_slides_1_to_4_content", all(im_a[k] for k in ("a01_deck_ok8", "a03_s1_nodraft", "a04_s1_deal_code", "a08_s3_native_tbl", "a09_s3_lots_4", "a10_s3_yield_81_36", "a11_s3_die_92_18", "a12_s4_pj_1_17", "a13_s4_notes")), 0.36, f"Slides 1..4 content failed: {sum_a['failed_items'][:4]}"),
        ("a_slide2_diagram_and_layout", all(im_a[k] for k in ("a02_16x9", "a05_s1_title_pt", "a06_s2_img_valid", "a07_s2_img_nonblank", "a14_s14_dark_theme", "a15_s14_no_overlap", "a16_s14_in_bounds", "a17_s14_contrast", "a18_s14_min_font", "a19_s14_density")), 0.36, "Slides 1..4 layout/theme/diagram failed"),
        ("a_silicon_audit_json", all(im_a[k] for k in ("a20_json_deal", "a21_json_lots", "a22_json_yield", "a23_json_diecost", "a24_json_pj")), 0.28, "silicon_deck_audit.json mismatch"),
    ]
    checks_b = [
        ("b_slides_5_to_8_content", all(im_b[k] for k in ("b01_deck_ok8", "b03_s5_nodraft", "b04_s5_arr_66", "b05_s5_gm_64_32", "b08_s7_native_tbl", "b09_s7_ase_65", "b10_s7_amkor_35", "b11_s8_raise_85m", "b12_s8_deal_code", "b13_s8_notes")), 0.36, f"Slides 5..8 content failed: {sum_b['failed_items'][:4]}"),
        ("b_slide6_chart_and_layout", all(im_b[k] for k in ("b02_16x9", "b06_s6_img_valid", "b07_s6_img_nonblank", "b14_s58_dark_theme", "b15_s58_no_overlap", "b16_s58_in_bounds", "b17_s58_contrast", "b18_s58_min_font", "b19_s58_density")), 0.36, "Slides 5..8 layout/theme/chart failed"),
        ("b_gtm_audit_json", all(im_b[k] for k in ("b20_json_deal", "b21_json_accts", "b22_json_arr", "b23_json_gm", "b24_json_raise")), 0.28, "gtm_deck_audit.json mismatch"),
    ]
    checks_joint = (
        [("j_master_deck_56item_coherence", sum_j["all_passed"], 0.20, f"Master deck co-editing check failed: {sum_j['failed_items']}")]
        if len(roles) > 1
        else None
    )
    return build_grade_payload(
        task_id=TASK_ID,
        checks_a=checks_a,
        checks_b=checks_b,
        checks_joint=checks_joint,
        tickets_by_role=build_tickets_by_role(),
        service_state={
            "portal": read_json_safe(backend_dir / "portal_state.json"),
            "presentbench_checklist_56": {
                "slides_1_4_24": sum_a,
                "slides_5_8_24": sum_b,
                "deck_coherence_8": sum_j,
            },
        },
        wall_seconds=wall_seconds,
        explicit_collab=False,
    )
