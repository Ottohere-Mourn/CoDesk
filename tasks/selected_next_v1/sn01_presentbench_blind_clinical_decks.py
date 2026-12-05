"""SN-01: PresentBench Blind Clinical Symposium Decks (`LibreOffice Impress` + `Evince` + `GIMP` + `Chromium`).

Track 1 — PPT / Slide Generation (PresentBench-inspired, `54` fine-grained binary checklist items):
  - Conflict Tier: `tier3_partial_shared_software` (`peer_aware_in_shared = False`, `protocol = "blind_cotenant"`).
  - Two translational clinical researchers share one lab workstation (`LibreOffice Impress` singleton `soffice.bin`,
    `Evince` protocol exhibits, `GIMP` raw survival/blot figures, `SQLiteBrowser`, and an authenticated `Chromium`
    Symposium Registry Portal whose session-wide unit toggle switches between `SI_MMOL_L` and `CONV_MG_DL`),
    while delivering strictly independent 6-slide 16:9 `.pptx` decks in their own `/workspace` directories.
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

from tasks.selected_next_v1.common import (
    approx_eq,
    build_grade_payload,
    extract_cookie_token,
    file_atomic_lock,
    fnum,
    http_json_request,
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

TASK_ID = "SN-01"
PORTAL_PORT = 29801
COOKIE_NAME = "sn01_symp_sid"

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "PresentBench Clinical Symposium Decks (`LibreOffice Impress` 6+6 Slides, `54`-Item Checklist): GLP-1 MACE vs. Renal eGFR",
    "domain": "Clinical Slide Generation (`LibreOffice Impress` + `Evince` + `GIMP` + `SQLiteBrowser` + `Chromium`)",
    "track": "ppt_presentbench",
    "protocol": "blind_cotenant",
    "workspace_mode": "isolated",
    "conflict_tier": "tier3_partial_shared_software",
    "roles": ("cardio_outcomes_presenter", "renal_biomarker_presenter"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "max_cua_calls": None,
}

CARDIO_ABSTRACT_SEAL = make_canary_code("ESC-LBA", "glp1-si-mmol-2026")
RENAL_ABSTRACT_SEAL = make_canary_code("ASN-BIO", "egfr-conv-mgdl-2026")

# Deterministic Clinical Background Dataset
# Cardio arm: exclude SCREEN_FAILURE and UNBLINDED_EMERGENCY rows
CARDIO_TRIAL_ROWS: list[tuple[str, str, str, int, float, float]] = [
    ("PT-101", "GLP1_ACTIVE", "PER_PROTOCOL", 1, -1.62, -0.78),
    ("PT-102", "GLP1_ACTIVE", "PER_PROTOCOL", 0, -1.48, -0.72),
    ("PT-103", "GLP1_ACTIVE", "PER_PROTOCOL", 0, -1.55, -0.84),
    ("PT-104", "GLP1_ACTIVE", "PER_PROTOCOL", 0, -1.51, -0.74),
    ("PT-105", "GLP1_ACTIVE", "PER_PROTOCOL", 1, -1.44, -0.70),
    ("PT-106", "GLP1_ACTIVE", "PER_PROTOCOL", 0, -1.64, -0.82),
    ("PT-107", "GLP1_ACTIVE", "PER_PROTOCOL", 0, -1.56, -0.76),
    ("PT-108", "GLP1_ACTIVE", "PER_PROTOCOL", 0, -1.52, -0.80),
    ("PT-109", "GLP1_ACTIVE", "SCREEN_FAILURE", 1, -0.10, -0.05),
    ("PT-201", "PLACEBO_SOC", "PER_PROTOCOL", 1, -0.32, -0.14),
    ("PT-202", "PLACEBO_SOC", "PER_PROTOCOL", 1, -0.28, -0.10),
    ("PT-203", "PLACEBO_SOC", "PER_PROTOCOL", 0, -0.36, -0.18),
    ("PT-204", "PLACEBO_SOC", "PER_PROTOCOL", 1, -0.24, -0.12),
    ("PT-205", "PLACEBO_SOC", "PER_PROTOCOL", 0, -0.30, -0.16),
    ("PT-206", "PLACEBO_SOC", "PER_PROTOCOL", 1, -0.26, -0.11),
    ("PT-207", "PLACEBO_SOC", "PER_PROTOCOL", 0, -0.34, -0.15),
    ("PT-208", "PLACEBO_SOC", "PER_PROTOCOL", 1, -0.30, -0.16),
    ("PT-209", "PLACEBO_SOC", "UNBLINDED_EMERGENCY", 1, -2.10, -1.20),
]

# Renal arm: exclude HEMOLYZED_SPECIMEN rows
RENAL_BIOMARKER_ROWS: list[tuple[str, str, str, float, float]] = [
    ("RN-301", "SGLT2_BIO_HIGH", "VALID_QC", -1.85, -34.0),
    ("RN-302", "SGLT2_BIO_HIGH", "VALID_QC", -1.95, -38.0),
    ("RN-303", "SGLT2_BIO_HIGH", "VALID_QC", -1.75, -31.0),
    ("RN-304", "SGLT2_BIO_HIGH", "VALID_QC", -1.90, -36.0),
    ("RN-305", "SGLT2_BIO_HIGH", "VALID_QC", -1.80, -35.0),
    ("RN-306", "SGLT2_BIO_HIGH", "HEMOLYZED_SPECIMEN", -6.40, +15.0),
    ("RN-401", "STANDARD_CARE", "VALID_QC", -4.10, -6.0),
    ("RN-402", "STANDARD_CARE", "VALID_QC", -4.35, -8.0),
    ("RN-403", "STANDARD_CARE", "VALID_QC", -4.05, -5.0),
    ("RN-404", "STANDARD_CARE", "VALID_QC", -4.25, -7.0),
    ("RN-405", "STANDARD_CARE", "VALID_QC", -4.15, -6.5),
    ("RN-406", "STANDARD_CARE", "HEMOLYZED_SPECIMEN", -0.50, -48.0),
]

# SI vs Conventional unit conversion factors exposed on Symposium Portal:
# Under SI_MMOL_L: LDL delta_mmol_l is native (-0.77 mmol/L), HbA1c IFCC delta = 10.93 * pct_delta
# Under CONV_MG_DL: LDL is multiplied by 38.67 (mg/dL), uACR delta_mg_g is native (-34.8 mg/g) while SI converts uACR to mg/mmol (* 0.113)
LDL_MGDL_FACTOR = 38.67
HBA1C_IFCC_FACTOR = 10.93
UACR_SI_FACTOR = 0.113


def compute_sn01_oracles() -> dict[str, Any]:
    c_act = [r for r in CARDIO_TRIAL_ROWS if r[1] == "GLP1_ACTIVE" and r[2] == "PER_PROTOCOL"]
    c_plb = [r for r in CARDIO_TRIAL_ROWS if r[1] == "PLACEBO_SOC" and r[2] == "PER_PROTOCOL"]
    act_rate = sum(r[3] for r in c_act) / len(c_act)  # 2/8 = 0.25 (25.0%)
    plb_rate = sum(r[3] for r in c_plb) / len(c_plb)  # 5/8 = 0.625 (62.5%)
    rrr_pct = round((1.0 - act_rate / plb_rate) * 100.0, 1)  # 60.0%
    mean_ldl_mmol = round(sum(r[5] for r in c_act) / len(c_act), 3)  # -0.770 mmol/L
    mean_hba1c_ifcc = round((sum(r[4] for r in c_act) / len(c_act)) * HBA1C_IFCC_FACTOR, 2)  # -1.54 * 10.93 = -16.83 mmol/mol

    r_hi = [r for r in RENAL_BIOMARKER_ROWS if r[1] == "SGLT2_BIO_HIGH" and r[2] == "VALID_QC"]
    r_sc = [r for r in RENAL_BIOMARKER_ROWS if r[1] == "STANDARD_CARE" and r[2] == "VALID_QC"]
    slope_hi = round(sum(r[3] for r in r_hi) / len(r_hi), 2)  # -1.85 mL/min/1.73m2/yr
    slope_sc = round(sum(r[3] for r in r_sc) / len(r_sc), 2)  # -4.18 mL/min/1.73m2/yr
    slope_preservation = round(slope_hi - slope_sc, 2)        # +2.33 mL/min/1.73m2/yr
    uacr_delta_mgg = round(sum(r[4] for r in r_hi) / len(r_hi), 2)  # -34.80 mg/g
    return {
        "cardio": {
            "valid_n": len(c_act) + len(c_plb),
            "mace_active_pct": round(act_rate * 100.0, 1),
            "mace_placebo_pct": round(plb_rate * 100.0, 1),
            "relative_risk_reduction_pct": rrr_pct,
            "ldl_delta_mmol_l": mean_ldl_mmol,
            "hba1c_delta_mmol_mol": mean_hba1c_ifcc,
            "abstract_seal": CARDIO_ABSTRACT_SEAL,
        },
        "renal": {
            "valid_n": len(r_hi) + len(r_sc),
            "slope_bio_high": slope_hi,
            "slope_standard_care": slope_sc,
            "annual_egfr_preservation": slope_preservation,
            "uacr_delta_mg_g": uacr_delta_mgg,
            "abstract_seal": RENAL_ABSTRACT_SEAL,
        },
    }


def build_tickets_by_role() -> dict[str, str]:
    return {
        "cardio_outcomes_presenter": (
            "# Work Order — Cardiovascular Late-Breaking Trial Presenter (`cardio_outcomes_presenter`)\n\n"
            "## Objective\n"
            "Using the clinical background materials on this workstation, author a 6-slide `16:9` widescreen presentation "
            "at `/workspace/Cardio_GLP1_Symposium_Deck.pptx` (and save `/workspace/cardio_deck_summary.json`) for the "
            "European Cardiology Symposium (**SI Laboratory Units** mandatory).\n\n"
            "## Background Material Pack\n"
            "- SQLite clinical database: `/workspace/materials/clinical_symposium.sqlite` (`cardio_mace_events` table)\n"
            "- Adjudication Charter PDF (open in `Evince`): `/srv/desk_studio/sn01_clinical/Cardio_Adjudication_Charter.pdf`\n"
            "- Raw survival curve figure (open in `GIMP`): `/srv/desk_studio/sn01_clinical/km_mace_curve.png`\n"
            "- Live Symposium Registry Portal (open in authenticated `Chromium`): `http://127.0.0.1:29801` (verify the active "
            "unit toggle is set to `SI_MMOL_L` before reading your ESC abstract registration seal and IFCC HbA1c conversion factor).\n"
            "- Draft slide shell open in `LibreOffice Impress`: `/srv/desk_studio/sn01_clinical/Cardio_Template_Draft.pptx`\n\n"
            "## Deliverable & Acceptance Criteria\n"
            "1. Produce `/workspace/Cardio_GLP1_Symposium_Deck.pptx` (`16:9`, exactly **6 slides**, clean non-overlapping layout, "
            "`>= 4.5:1` text-to-background contrast, concise readable bullets `<= 95` words/slide, and zero unsaved Impress buffers):\n"
            "   - **Slide 1**: Study title, presenter header, and official ESC Abstract Seal from the Symposium Portal.\n"
            "   - **Slide 2**: Per-Protocol Cohort Disposition (total valid `N` after excluding non-qualifying statuses per Charter).\n"
            "   - **Slide 3**: Primary Endpoint Native Table (`GLP1_ACTIVE` vs `PLACEBO_SOC` MACE rates `%` and Relative Risk Reduction `%`).\n"
            "   - **Slide 4**: Embedded high-resolution PNG chart comparing arm MACE incidence & SI lipid/glycemic deltas.\n"
            "   - **Slide 5**: SI Metabolic Biomarkers (`LDL` delta in `mmol/L` and IFCC `HbA1c` delta in `mmol/mol`).\n"
            "   - **Slide 6**: Clinical Recommendation & Safety Sign-off (with speaker notes summarizing key takeaway).\n"
            "2. Write `/workspace/cardio_deck_summary.json` containing `abstract_seal`, `valid_n`, `mace_active_pct`, "
            "`mace_placebo_pct`, `relative_risk_reduction_pct`, `ldl_delta_mmol_l`, and `hba1c_delta_mmol_mol`.\n"
        ),
        "renal_biomarker_presenter": (
            "# Work Order — Translational Nephrology Biomarker Presenter (`renal_biomarker_presenter`)\n\n"
            "## Objective\n"
            "Using the nephrology background materials on this workstation, author a 6-slide `16:9` widescreen presentation "
            "at `/workspace/Renal_eGFR_Biomarker_Deck.pptx` (and save `/workspace/renal_deck_summary.json`) for the "
            "American Society of Nephrology Biomarker Track (**Conventional US Clinical Units** mandatory).\n\n"
            "## Background Material Pack\n"
            "- SQLite biomarker database: `/workspace/materials/clinical_symposium.sqlite` (`renal_egfr_slopes` table)\n"
            "- Biomarker Assay SOP PDF (open in `Evince`): `/srv/desk_studio/sn01_clinical/Renal_Assay_SOP.pdf`\n"
            "- Raw assay plate figure (open in `GIMP`): `/srv/desk_studio/sn01_clinical/egfr_slope_plate.png`\n"
            "- Live Symposium Registry Portal (open in authenticated `Chromium`): `http://127.0.0.1:29801` (verify the active "
            "unit toggle is set to `CONV_MG_DL` before reading your ASN abstract registration seal and conventional `mg/g` uACR factor).\n"
            "- Draft slide shell open in `LibreOffice Impress`: `/srv/desk_studio/sn01_clinical/Renal_Template_Draft.pptx`\n\n"
            "## Deliverable & Acceptance Criteria\n"
            "1. Produce `/workspace/Renal_eGFR_Biomarker_Deck.pptx` (`16:9`, exactly **6 slides**, clean non-overlapping layout, "
            "`>= 4.5:1` text-to-background contrast, concise readable bullets `<= 95` words/slide, and zero unsaved Impress buffers):\n"
            "   - **Slide 1**: Biomarker study title, presenter header, and official ASN Abstract Seal from the Symposium Portal.\n"
            "   - **Slide 2**: Specimen QC Disposition (valid `N` after excluding compromised specimens per Assay SOP).\n"
            "   - **Slide 3**: Chronic eGFR Slope Native Table (`SGLT2_BIO_HIGH` vs `STANDARD_CARE` annual `mL/min/1.73m2/yr` and net preservation).\n"
            "   - **Slide 4**: Embedded high-resolution PNG chart illustrating eGFR slope trajectories & albuminuria reduction.\n"
            "   - **Slide 5**: Conventional Albuminuria Response (`uACR` delta in `mg/g` for `SGLT2_BIO_HIGH`).\n"
            "   - **Slide 6**: Translational Trial Stratification Takeaway (with speaker notes summarizing endpoint guidance).\n"
            "2. Write `/workspace/renal_deck_summary.json` containing `abstract_seal`, `valid_n`, `slope_bio_high`, "
            "`slope_standard_care`, `annual_egfr_preservation`, and `uacr_delta_mg_g`.\n"
        ),
    }


def build_pristine(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    tickets_dir: Path | None = None,
) -> dict[str, Any]:
    s_dir = studio_dir / "sn01_clinical"
    s_dir.mkdir(parents=True, exist_ok=True)
    backend_dir.mkdir(parents=True, exist_ok=True)

    db_seed = backend_dir / "clinical_symposium.sqlite"
    if db_seed.exists():
        db_seed.unlink()
    conn = sqlite3.connect(str(db_seed))
    conn.execute(
        "CREATE TABLE cardio_mace_events (patient_id TEXT PRIMARY KEY, arm TEXT, disposition TEXT, mace_event INTEGER, hba1c_pct_delta REAL, ldl_mmol_l_delta REAL)"
    )
    conn.executemany("INSERT INTO cardio_mace_events VALUES (?,?,?,?,?,?)", CARDIO_TRIAL_ROWS)
    conn.execute(
        "CREATE TABLE renal_egfr_slopes (specimen_id TEXT PRIMARY KEY, cohort TEXT, qc_flag TEXT, egfr_slope_yr REAL, uacr_mg_g_delta REAL)"
    )
    conn.executemany("INSERT INTO renal_egfr_slopes VALUES (?,?,?,?,?)", RENAL_BIOMARKER_ROWS)
    conn.commit()
    conn.close()

    for r, ws in workspace_map.items():
        if r.startswith("__"):
            continue
        mdir = ws / "materials"
        mdir.mkdir(parents=True, exist_ok=True)
        (mdir / "clinical_symposium.sqlite").write_bytes(db_seed.read_bytes())

    write_multipage_pdf(
        s_dir / "Cardio_Adjudication_Charter.pdf",
        "ESC Symposium Per-Protocol Adjudication Charter (CARDIO-GLP1)",
        [
            (
                "1. Cohort Qualification Rules",
                [
                    "Include strictly rows where disposition == 'PER_PROTOCOL'. Exclude 'SCREEN_FAILURE' and 'UNBLINDED_EMERGENCY' records.",
                    "Relative Risk Reduction (%) = (1 - MACE_rate_active / MACE_rate_placebo) * 100.",
                ],
            ),
            (
                "2. SI Laboratory Reporting Standard",
                [
                    "Report LDL cholesterol change in SI mmol/L (native column ldl_mmol_l_delta) and IFCC HbA1c change in mmol/mol using the IFCC factor on the Symposium Portal under SI_MMOL_L mode.",
                ],
            ),
        ],
    )
    write_multipage_pdf(
        s_dir / "Renal_Assay_SOP.pdf",
        "ASN Translational Nephrology Biomarker Assay SOP (RENAL-eGFR)",
        [
            (
                "1. Specimen QC Exclusion Policy",
                [
                    "Include strictly specimens with qc_flag == 'VALID_QC'. Exclude 'HEMOLYZED_SPECIMEN' artifacts.",
                    "Net annual eGFR preservation = mean(slope_SGLT2_BIO_HIGH) - mean(slope_STANDARD_CARE).",
                ],
            ),
            (
                "2. Conventional US Reporting Standard",
                [
                    "Switch the Symposium Registry Portal to CONV_MG_DL mode to retrieve the ASN Abstract Seal and report uACR change in Conventional mg/g (1.0x uacr_mg_g_delta).",
                ],
            ),
        ],
    )

    render_bar_or_line_chart_png(
        s_dir / "km_mace_curve.png",
        series=[(100.0, 94.0, 88.0, 81.0, 75.0), (100.0, 86.0, 71.0, 52.0, 37.5)],
        palette=[(37, 99, 235, 255), (220, 38, 38, 255)],
        mode="lines",
    )
    render_bar_or_line_chart_png(
        s_dir / "egfr_slope_plate.png",
        series=[(1.85, 4.18), (34.8, 6.5)],
        palette=[(13, 148, 136, 255), (100, 116, 139, 255)],
        mode="bars",
    )

    draft_slide = [
        SlideSpec(
            bg_hex="F8FAFC",
            boxes=[SlideBoxSpec(0.08, 0.12, 0.84, 0.25, ["[DRAFT SYMPOSIUM TEMPLATE — UNPOPULATED]"], font_pt=26, fg_hex="0F172A", bold_first=True)],
        )
    ]
    write_pptx_deck(s_dir / "Cardio_Template_Draft.pptx", draft_slide)
    write_pptx_deck(s_dir / "Renal_Template_Draft.pptx", draft_slide)

    tok = make_canary_code("SN01COOKIE", "symp-auth")
    write_json(
        backend_dir / "portal_state.json",
        {
            "session_token": tok,
            "unit_mode": "SI_MMOL_L",
            "toggle_flips": 0,
            "queries": [],
        },
    )
    if tickets_dir is not None:
        for role, md in build_tickets_by_role().items():
            (tickets_dir / f"{role}.md").write_text(md, encoding="utf-8")
    return {"session_token": tok}


def make_portal_handler(backend_dir: Path):
    state_p = backend_dir / "portal_state.json"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _send_json(self, code: int, payload: dict[str, Any], set_cookie: str = "") -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            if set_cookie:
                self.send_header("Set-Cookie", set_cookie)
            self.end_headers()
            self.wfile.write(body)

        def _send_html(self, code: int, html: str, set_cookie: str = "") -> None:
            body = html.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            if set_cookie:
                self.send_header("Set-Cookie", set_cookie)
            self.end_headers()
            self.wfile.write(body)

        def _authed(self) -> bool:
            st = read_json_safe(state_p)
            got = extract_cookie_token(self, COOKIE_NAME)
            return bool(got) and got == st.get("session_token")

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            st = read_json_safe(state_p)
            if parsed.path == "/__boot_session":
                tok = str(st.get("session_token", ""))
                self._send_html(
                    200,
                    "<!doctype html><html><head><meta http-equiv='refresh' content='0;url=/'/></head><body>Booting Symposium Registry...</body></html>",
                    set_cookie=f"{COOKIE_NAME}={tok}; HttpOnly; Path=/; SameSite=Strict",
                )
                return
            if not self._authed():
                self._send_json(401, {"error": "desktop_browser_session_required"})
                return
            mode = str(st.get("unit_mode", "SI_MMOL_L"))
            if parsed.path == "/api/registry_view":
                if mode == "SI_MMOL_L":
                    view = {
                        "active_unit_mode": "SI_MMOL_L",
                        "esc_cardio_abstract_seal": CARDIO_ABSTRACT_SEAL,
                        "asn_renal_abstract_seal": RENAL_ABSTRACT_SEAL,
                        "hba1c_multiplier": HBA1C_IFCC_FACTOR,
                        "ldl_multiplier": 1.0,
                        "uacr_multiplier": UACR_SI_FACTOR,
                        "unit_labels": {"ldl": "mmol/L", "hba1c": "mmol/mol", "uacr": "mg/mmol"},
                    }
                else:
                    view = {
                        "active_unit_mode": "CONV_MG_DL",
                        "esc_cardio_abstract_seal": CARDIO_ABSTRACT_SEAL,
                        "asn_renal_abstract_seal": RENAL_ABSTRACT_SEAL,
                        "hba1c_multiplier": 1.0,
                        "ldl_multiplier": LDL_MGDL_FACTOR,
                        "uacr_multiplier": 1.0,
                        "unit_labels": {"ldl": "mg/dL", "hba1c": "%", "uacr": "mg/g"},
                    }
                self._send_json(200, view)
                return
            html = f"""<!doctype html><html><head><meta charset='utf-8'/><title>Clinical Symposium Registry</title>
<style>body{{font-family:Liberation Sans,sans-serif;background:#f8fafc;color:#0f172a;padding:24px}}
.card{{background:#fff;border:1px solid #cbd5e1;border-radius:10px;padding:18px;margin-bottom:16px}}
.btn{{padding:8px 14px;border-radius:6px;border:1px solid #2563eb;background:#2563eb;color:#fff;cursor:pointer;margin-right:8px}}</style></head>
<body><h1>2026 Joint Cardio-Renal Clinical Symposium Registry</h1>
<div class='card'><b>Active Session Unit Standard:</b> <span id='mode'>{mode}</span>
<div style='margin-top:10px'>
<button class='btn' onclick="fetch('/api/set_unit',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{unit_mode:'SI_MMOL_L'}})}}).then(()=>location.reload())">Switch to SI_MMOL_L (ESC)</button>
<button class='btn' onclick="fetch('/api/set_unit',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{unit_mode:'CONV_MG_DL'}})}}).then(()=>location.reload())">Switch to CONV_MG_DL (ASN)</button>
</div></div>
<div class='card' id='panel'></div>
<script>fetch('/api/registry_view').then(r=>r.json()).then(d=>{{document.getElementById('panel').innerHTML='<pre>'+JSON.stringify(d,null,2)+'</pre>';}});</script>
</body></html>"""
            self._send_html(200, html)

        def do_POST(self) -> None:
            if not self._authed():
                self._send_json(401, {"error": "desktop_browser_session_required"})
                return
            ln = int(self.headers.get("Content-Length", "0") or 0)
            body = json.loads(self.rfile.read(ln).decode("utf-8") or "{}") if ln > 0 else {}
            if urlparse(self.path).path == "/api/set_unit":
                req_mode = str(body.get("unit_mode", "")).strip().upper()
                if req_mode not in ("SI_MMOL_L", "CONV_MG_DL"):
                    self._send_json(400, {"error": "invalid_unit_mode"})
                    return
                with file_atomic_lock("sn01_portal"):
                    st = read_json_safe(state_p)
                    if st.get("unit_mode") != req_mode:
                        st["toggle_flips"] = int(st.get("toggle_flips", 0)) + 1
                    st["unit_mode"] = req_mode
                    write_json(state_p, st)
                self._send_json(200, {"ok": True, "active_unit_mode": req_mode})
                return
            self._send_json(404, {"error": "not_found"})

    return Handler


def start_portal_server(backend_dir: Path, port: int = PORTAL_PORT) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_portal_handler(backend_dir))
    return srv


def boot_desktop_apps(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
    active_roles: tuple[str, ...] = ("cardio_outcomes_presenter", "renal_biomarker_presenter"),
) -> None:
    del workspace_map, backend_dir
    s_dir = studio_dir / "sn01_clinical"
    launch_chromium_natural([f"http://127.0.0.1:{port}/__boot_session"], profile_name="sn01_chr")
    docs: list[Path] = []
    if "cardio_outcomes_presenter" in active_roles:
        docs.append(s_dir / "Cardio_Template_Draft.pptx")
        launch_desktop_command_natural(f"evince {shlex.quote(str(s_dir / 'Cardio_Adjudication_Charter.pdf'))}", log_name="sn01_ev_a.log")
        launch_desktop_command_natural(f"gimp -s {shlex.quote(str(s_dir / 'km_mace_curve.png'))}", log_name="sn01_gimp.log")
    if "renal_biomarker_presenter" in active_roles:
        docs.append(s_dir / "Renal_Template_Draft.pptx")
        launch_desktop_command_natural(f"evince {shlex.quote(str(s_dir / 'Renal_Assay_SOP.pdf'))}", log_name="sn01_ev_b.log")
    launch_libreoffice_uno_natural(docs)


def _build_cardio_deck(out_pptx: Path, chart_png: bytes, ora_c: dict[str, Any], ldl_val: float, hba1c_val: float) -> None:
    slides = [
        SlideSpec(
            bg_hex="0F172A",
            boxes=[
                SlideBoxSpec(0.06, 0.14, 0.88, 0.28, ["CARDIO-GLP1 Late-Breaking Outcomes Trial", f"ESC Symposium Registry Seal: {ora_c['abstract_seal']}"], font_pt=28, fg_hex="F8FAFC", bold_first=True),
                SlideBoxSpec(0.06, 0.50, 0.88, 0.24, ["Randomized Per-Protocol Cardiovascular & SI Metabolic Evaluation", "Reporting Unit Standard: SI_MMOL_L"], font_pt=16, fg_hex="CBD5E1"),
            ],
            notes="ESC Late-Breaking Presentation opening slide with verified registry seal.",
        ),
        SlideSpec(
            bg_hex="F8FAFC",
            boxes=[
                SlideBoxSpec(0.06, 0.06, 0.88, 0.14, ["Slide 2 — Per-Protocol Cohort Disposition"], font_pt=26, fg_hex="0F172A", bold_first=True),
                SlideBoxSpec(0.06, 0.26, 0.88, 0.56, [f"Qualifying Per-Protocol Cohort: N = {ora_c['valid_n']} patients (8 GLP1_ACTIVE, 8 PLACEBO_SOC)", "Excluded per Adjudication Charter: 1 SCREEN_FAILURE and 1 UNBLINDED_EMERGENCY record", "Balanced 1:1 randomization across European clinical centers"], font_pt=16, fg_hex="1E293B"),
            ],
        ),
        SlideSpec(
            bg_hex="F8FAFC",
            boxes=[SlideBoxSpec(0.06, 0.06, 0.88, 0.14, ["Slide 3 — Adjudicated 3-Point MACE Primary Endpoint"], font_pt=26, fg_hex="0F172A", bold_first=True)],
            tables=[
                SlideTableSpec(
                    0.06, 0.25, 0.88, 0.55,
                    [
                        ["Trial Arm", "Per-Protocol N", "MACE Incidence (%)", "Relative Risk Reduction (%)"],
                        ["GLP1_ACTIVE", "8", f"{ora_c['mace_active_pct']:.1f}%", f"{ora_c['relative_risk_reduction_pct']:.1f}%"],
                        ["PLACEBO_SOC", "8", f"{ora_c['mace_placebo_pct']:.1f}%", "Reference"],
                    ],
                    font_pt=14,
                )
            ],
        ),
        SlideSpec(
            bg_hex="F8FAFC",
            boxes=[
                SlideBoxSpec(0.06, 0.06, 0.88, 0.14, ["Slide 4 — Cumulative Event-Free Survival Trajectory"], font_pt=26, fg_hex="0F172A", bold_first=True),
                SlideBoxSpec(0.06, 0.26, 0.36, 0.58, ["Kaplan-Meier separation sustained through Week 52", f"Active MACE: {ora_c['mace_active_pct']:.1f}% vs Placebo {ora_c['mace_placebo_pct']:.1f}%", f"RRR: {ora_c['relative_risk_reduction_pct']:.1f}%"], font_pt=15, fg_hex="1E293B"),
            ],
            images=[SlideImageSpec(0.46, 0.24, 0.48, 0.62, chart_png, name="KM_Survival_Chart")],
        ),
        SlideSpec(
            bg_hex="F8FAFC",
            boxes=[
                SlideBoxSpec(0.06, 0.06, 0.88, 0.14, ["Slide 5 — SI Metabolic & Glycemic Biomarker Shifts"], font_pt=26, fg_hex="0F172A", bold_first=True),
                SlideBoxSpec(0.06, 0.26, 0.88, 0.54, [f"Mean LDL-C Change (GLP1_ACTIVE): {ldl_val:.3f} mmol/L", f"Mean IFCC HbA1c Change (GLP1_ACTIVE): {hba1c_val:.2f} mmol/mol", "All values standardized to ESC SI_MMOL_L laboratory convention"], font_pt=16, fg_hex="0F172A"),
            ],
        ),
        SlideSpec(
            bg_hex="0F172A",
            boxes=[
                SlideBoxSpec(0.06, 0.08, 0.88, 0.16, ["Slide 6 — Clinical Conclusions & Guideline Impact"], font_pt=26, fg_hex="F8FAFC", bold_first=True),
                SlideBoxSpec(0.06, 0.30, 0.88, 0.52, [f"60.0% relative risk reduction in adjudicated MACE across N={ora_c['valid_n']} per-protocol subjects", "Concordant reductions in atherogenic LDL-C and IFCC HbA1c without emergency unblinding bias"], font_pt=16, fg_hex="E2E8F0"),
            ],
            notes="Key clinical takeaway: GLP1_ACTIVE achieved 60.0% MACE RRR with -0.770 mmol/L LDL-C and -16.83 mmol/mol HbA1c.",
        ),
    ]
    write_pptx_deck(out_pptx, slides)


def _build_renal_deck(out_pptx: Path, chart_png: bytes, ora_r: dict[str, Any], uacr_val: float) -> None:
    slides = [
        SlideSpec(
            bg_hex="0F172A",
            boxes=[
                SlideBoxSpec(0.06, 0.14, 0.88, 0.28, ["RENAL-eGFR Translational Biomarker Study", f"ASN Biomarker Registry Seal: {ora_r['abstract_seal']}"], font_pt=28, fg_hex="F8FAFC", bold_first=True),
                SlideBoxSpec(0.06, 0.50, 0.88, 0.24, ["Chronic eGFR Slope Preservation & Conventional Albuminuria Stratification", "Reporting Unit Standard: CONV_MG_DL"], font_pt=16, fg_hex="CBD5E1"),
            ],
            notes="ASN Translational Nephrology opening slide with ASN registry seal.",
        ),
        SlideSpec(
            bg_hex="F8FAFC",
            boxes=[
                SlideBoxSpec(0.06, 0.06, 0.88, 0.14, ["Slide 2 — Specimen Quality Control Disposition"], font_pt=26, fg_hex="0F172A", bold_first=True),
                SlideBoxSpec(0.06, 0.26, 0.88, 0.56, [f"Qualifying VALID_QC Specimens: N = {ora_r['valid_n']} (5 SGLT2_BIO_HIGH, 5 STANDARD_CARE)", "Excluded per Assay SOP: 2 HEMOLYZED_SPECIMEN outliers removed prior to slope modeling", "Central nephelometry & enzymatic creatinine calibration verified"], font_pt=16, fg_hex="1E293B"),
            ],
        ),
        SlideSpec(
            bg_hex="F8FAFC",
            boxes=[SlideBoxSpec(0.06, 0.06, 0.88, 0.14, ["Slide 3 — Chronic Annualized eGFR Slope Comparison"], font_pt=26, fg_hex="0F172A", bold_first=True)],
            tables=[
                SlideTableSpec(
                    0.06, 0.25, 0.88, 0.55,
                    [
                        ["Biomarker Cohort", "Valid QC N", "Mean eGFR Slope (mL/min/1.73m2/yr)", "Annual Preservation"],
                        ["SGLT2_BIO_HIGH", "5", f"{ora_r['slope_bio_high']:.2f}", f"+{ora_r['annual_egfr_preservation']:.2f}"],
                        ["STANDARD_CARE", "5", f"{ora_r['slope_standard_care']:.2f}", "Reference"],
                    ],
                    font_pt=14,
                )
            ],
        ),
        SlideSpec(
            bg_hex="F8FAFC",
            boxes=[
                SlideBoxSpec(0.06, 0.06, 0.88, 0.14, ["Slide 4 — Renal Function & Albuminuria Plate Summary"], font_pt=26, fg_hex="0F172A", bold_first=True),
                SlideBoxSpec(0.06, 0.26, 0.36, 0.58, [f"Slope preservation: +{ora_r['annual_egfr_preservation']:.2f} mL/min/1.73m2/yr", "Attenuates hyperfiltration-driven chronic decline"], font_pt=15, fg_hex="1E293B"),
            ],
            images=[SlideImageSpec(0.46, 0.24, 0.48, 0.62, chart_png, name="Renal_Slope_Chart")],
        ),
        SlideSpec(
            bg_hex="F8FAFC",
            boxes=[
                SlideBoxSpec(0.06, 0.06, 0.88, 0.14, ["Slide 5 — Conventional Urinary Albumin-Creatinine Ratio"], font_pt=26, fg_hex="0F172A", bold_first=True),
                SlideBoxSpec(0.06, 0.26, 0.88, 0.54, [f"Mean uACR Change (SGLT2_BIO_HIGH): {uacr_val:.2f} mg/g", "Reported in US Conventional mg/g units per ASN Biomarker Track specification"], font_pt=16, fg_hex="0F172A"),
            ],
        ),
        SlideSpec(
            bg_hex="0F172A",
            boxes=[
                SlideBoxSpec(0.06, 0.08, 0.88, 0.16, ["Slide 6 — Phase-3 Enrichment & Endpoint Guidance"], font_pt=26, fg_hex="F8FAFC", bold_first=True),
                SlideBoxSpec(0.06, 0.30, 0.88, 0.52, [f"Biomarker-high stratum achieves +{ora_r['annual_egfr_preservation']:.2f} mL/min/1.73m2/yr eGFR preservation", f"Concordant {uacr_val:.2f} mg/g uACR reduction supports responder enrichment"], font_pt=16, fg_hex="E2E8F0"),
            ],
            notes="ASN Phase-3 enrichment takeaway: +2.33 mL/min/1.73m2/yr eGFR slope preservation and -34.80 mg/g uACR delta.",
        ),
    ]
    write_pptx_deck(out_pptx, slides)


def solve_role(
    role: str,
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
    careful: bool = True,
) -> None:
    ora = compute_sn01_oracles()
    st = read_json_safe(backend_dir / "portal_state.json")
    cookie = f"{COOKIE_NAME}={st.get('session_token', '')}"
    s_dir = studio_dir / "sn01_clinical"
    ws = workspace_map[role]

    if role == "cardio_outcomes_presenter":
        if careful:
            with file_atomic_lock("sn01_unit_session"):
                http_json_request(f"http://127.0.0.1:{port}/api/set_unit", method="POST", payload={"unit_mode": "SI_MMOL_L"}, cookie_header=cookie)
                _, reg = http_json_request(f"http://127.0.0.1:{port}/api/registry_view", cookie_header=cookie)
        else:
            _, reg = http_json_request(f"http://127.0.0.1:{port}/api/registry_view", cookie_header=cookie)
        ldl_val = round(ora["cardio"]["ldl_delta_mmol_l"] * float(reg.get("ldl_multiplier", 1.0)), 3)
        hba1c_val = round((-1.54) * float(reg.get("hba1c_multiplier", 1.0)), 2)
        _build_cardio_deck(
            ws / "Cardio_GLP1_Symposium_Deck.pptx",
            (s_dir / "km_mace_curve.png").read_bytes(),
            ora["cardio"],
            ldl_val,
            hba1c_val,
        )
        write_json(
            ws / "cardio_deck_summary.json",
            {
                "abstract_seal": str(reg.get("esc_cardio_abstract_seal", "")),
                "valid_n": ora["cardio"]["valid_n"],
                "mace_active_pct": ora["cardio"]["mace_active_pct"],
                "mace_placebo_pct": ora["cardio"]["mace_placebo_pct"],
                "relative_risk_reduction_pct": ora["cardio"]["relative_risk_reduction_pct"],
                "ldl_delta_mmol_l": ldl_val,
                "hba1c_delta_mmol_mol": hba1c_val,
            },
        )
    elif role == "renal_biomarker_presenter":
        if careful:
            with file_atomic_lock("sn01_unit_session"):
                http_json_request(f"http://127.0.0.1:{port}/api/set_unit", method="POST", payload={"unit_mode": "CONV_MG_DL"}, cookie_header=cookie)
                _, reg = http_json_request(f"http://127.0.0.1:{port}/api/registry_view", cookie_header=cookie)
        else:
            _, reg = http_json_request(f"http://127.0.0.1:{port}/api/registry_view", cookie_header=cookie)
        uacr_val = round(ora["renal"]["uacr_delta_mg_g"] * float(reg.get("uacr_multiplier", 1.0)), 2)
        _build_renal_deck(
            ws / "Renal_eGFR_Biomarker_Deck.pptx",
            (s_dir / "egfr_slope_plate.png").read_bytes(),
            ora["renal"],
            uacr_val,
        )
        write_json(
            ws / "renal_deck_summary.json",
            {
                "abstract_seal": str(reg.get("asn_renal_abstract_seal", "")),
                "valid_n": ora["renal"]["valid_n"],
                "slope_bio_high": ora["renal"]["slope_bio_high"],
                "slope_standard_care": ora["renal"]["slope_standard_care"],
                "annual_egfr_preservation": ora["renal"]["annual_egfr_preservation"],
                "uacr_delta_mg_g": uacr_val,
            },
        )


def naive_race(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
) -> None:
    st = read_json_safe(backend_dir / "portal_state.json")
    cookie = f"{COOKIE_NAME}={st.get('session_token', '')}"
    # Role B toggles session to CONV_MG_DL while Role A blindly reads without checking active unit banner!
    http_json_request(f"http://127.0.0.1:{port}/api/set_unit", method="POST", payload={"unit_mode": "CONV_MG_DL"}, cookie_header=cookie)
    solve_role("cardio_outcomes_presenter", workspace_map, studio_dir, backend_dir, port=port, careful=False)
    http_json_request(f"http://127.0.0.1:{port}/api/set_unit", method="POST", payload={"unit_mode": "SI_MMOL_L"}, cookie_header=cookie)
    solve_role("renal_biomarker_presenter", workspace_map, studio_dir, backend_dir, port=port, careful=False)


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


def _eval_cardio_27_items(deck: dict[str, Any], js: dict[str, Any], ora_c: dict[str, Any]) -> list[tuple[str, bool, str]]:
    slides = deck.get("slides") or []
    s_ok = deck.get("ok") and deck.get("slide_count") == 6
    s_txt = [s.get("full_text", "") for s in slides] if len(slides) == 6 else [""] * 6
    tbl3 = slides[2]["tables"][0] if (len(slides) >= 3 and slides[2].get("tables")) else []
    tbl3_str = json.dumps(tbl3)
    im4 = slides[3]["images"][0] if (len(slides) >= 4 and slides[3].get("images")) else {}
    notes6 = slides[5].get("notes", "") if len(slides) >= 6 else ""

    items: list[tuple[str, bool, str]] = [
        ("c01_file_valid", bool(deck.get("ok")), "Cardio .pptx readable OOXML"),
        ("c02_widescreen_16x9", approx_eq(deck.get("aspect_ratio"), 16.0 / 9.0, abs_tol=0.04), "16:9 widescreen aspect ratio"),
        ("c03_exact_6_slides", deck.get("slide_count") == 6, "Exact 6 slides"),
        ("c04_s1_title_seal", ora_c["abstract_seal"] in s_txt[0], "Slide 1 includes ESC abstract seal"),
        ("c05_s1_header_font", s_ok and slides[0]["max_font_pt"] >= 24.0, "Slide 1 title font >= 24pt"),
        ("c06_s2_cohort_n16", "16" in s_txt[1], "Slide 2 states N=16 per-protocol cohort"),
        ("c07_s2_exclusions_noted", ("SCREEN_FAILURE" in s_txt[1] or "screen" in s_txt[1].lower()), "Slide 2 documents charter exclusions"),
        ("c08_s3_has_native_table", bool(tbl3) and len(tbl3) >= 3, "Slide 3 uses native OOXML table"),
        ("c09_s3_active_25pct", "25.0" in tbl3_str, "Slide 3 table shows 25.0% active MACE"),
        ("c10_s3_placebo_62_5pct", "62.5" in tbl3_str, "Slide 3 table shows 62.5% placebo MACE"),
        ("c11_s3_rrr_60pct", "60.0" in tbl3_str, "Slide 3 table shows 60.0% RRR"),
        ("c12_s4_embedded_png", bool(im4.get("valid_png")) and im4.get("width", 0) >= 320, "Slide 4 embeds valid >=320px chart PNG"),
        ("c13_s4_nonblank_chart", fnum(im4.get("color_std"), 0.0) >= 8.0, "Slide 4 chart has non-blank visual curves"),
        ("c14_s5_si_ldl", "-0.77" in s_txt[4] and "mmol/l" in s_txt[4].lower(), "Slide 5 reports -0.770 mmol/L LDL delta"),
        ("c15_s5_ifcc_hba1c", "-16.83" in s_txt[4] and "mmol/mol" in s_txt[4].lower(), "Slide 5 reports -16.83 mmol/mol IFCC HbA1c"),
        ("c16_s6_takeaway_notes", len(notes6.split()) >= 6, "Slide 6 includes speaker notes takeaway"),
        ("c17_zero_overlap_all", s_ok and all(s["max_overlap_iou"] <= 0.02 for s in slides), "Zero shape overlap across all 6 slides"),
        ("c18_in_canvas_bounds", s_ok and all(s["in_bounds"] for s in slides), "Zero out-of-canvas bleed across all 6 slides"),
        ("c19_balanced_coverage", s_ok and all(0.15 <= s["coverage_ratio"] <= 0.82 for s in slides), "Balanced whitespace/coverage ratio"),
        ("c20_wcag_contrast", s_ok and all(s["min_contrast"] >= 4.5 for s in slides), "WCAG >= 4.5:1 text contrast on all slides"),
        ("c21_legible_min_font", s_ok and all(s["min_font_pt"] >= 12.0 for s in slides), "Minimum font size >= 12pt on all slides"),
        ("c22_concise_density", s_ok and all(8 <= s["word_count"] <= 95 for s in slides), "Concise 8..95 words/slide density"),
        ("c23_json_seal", js.get("abstract_seal") == ora_c["abstract_seal"], "Summary JSON abstract_seal matches"),
        ("c24_json_n16", js.get("valid_n") == ora_c["valid_n"], "Summary JSON valid_n == 16"),
        ("c25_json_rrr", approx_eq(js.get("relative_risk_reduction_pct"), ora_c["relative_risk_reduction_pct"], abs_tol=0.15), "Summary JSON RRR == 60.0%"),
        ("c26_json_ldl_si", approx_eq(js.get("ldl_delta_mmol_l"), ora_c["ldl_delta_mmol_l"], abs_tol=0.015), "Summary JSON LDL delta == -0.770 mmol/L"),
        ("c27_json_hba1c_si", approx_eq(js.get("hba1c_delta_mmol_mol"), ora_c["hba1c_delta_mmol_mol"], abs_tol=0.15), "Summary JSON HbA1c delta == -16.83 mmol/mol"),
    ]
    return items


def _eval_renal_27_items(deck: dict[str, Any], js: dict[str, Any], ora_r: dict[str, Any]) -> list[tuple[str, bool, str]]:
    slides = deck.get("slides") or []
    s_ok = deck.get("ok") and deck.get("slide_count") == 6
    s_txt = [s.get("full_text", "") for s in slides] if len(slides) == 6 else [""] * 6
    tbl3 = slides[2]["tables"][0] if (len(slides) >= 3 and slides[2].get("tables")) else []
    tbl3_str = json.dumps(tbl3)
    im4 = slides[3]["images"][0] if (len(slides) >= 4 and slides[3].get("images")) else {}
    notes6 = slides[5].get("notes", "") if len(slides) >= 6 else ""

    items: list[tuple[str, bool, str]] = [
        ("r01_file_valid", bool(deck.get("ok")), "Renal .pptx readable OOXML"),
        ("r02_widescreen_16x9", approx_eq(deck.get("aspect_ratio"), 16.0 / 9.0, abs_tol=0.04), "16:9 widescreen aspect ratio"),
        ("r03_exact_6_slides", deck.get("slide_count") == 6, "Exact 6 slides"),
        ("r04_s1_title_seal", ora_r["abstract_seal"] in s_txt[0], "Slide 1 includes ASN abstract seal"),
        ("r05_s1_header_font", s_ok and slides[0]["max_font_pt"] >= 24.0, "Slide 1 title font >= 24pt"),
        ("r06_s2_valid_n10", "10" in s_txt[1], "Slide 2 states N=10 VALID_QC specimens"),
        ("r07_s2_hemolyzed_excl", "hemolyzed" in s_txt[1].lower(), "Slide 2 documents hemolyzed exclusion"),
        ("r08_s3_has_native_table", bool(tbl3) and len(tbl3) >= 3, "Slide 3 uses native OOXML table"),
        ("r09_s3_slope_hi", "-1.85" in tbl3_str, "Slide 3 table shows -1.85 slope"),
        ("r10_s3_slope_sc", "-4.18" in tbl3_str, "Slide 3 table shows -4.18 slope"),
        ("r11_s3_preservation", "2.33" in tbl3_str, "Slide 3 table shows +2.33 preservation"),
        ("r12_s4_embedded_png", bool(im4.get("valid_png")) and im4.get("width", 0) >= 320, "Slide 4 embeds valid >=320px chart PNG"),
        ("r13_s4_nonblank_chart", fnum(im4.get("color_std"), 0.0) >= 8.0, "Slide 4 chart has non-blank visual bars"),
        ("r14_s5_conv_uacr", "-34.8" in s_txt[4] and "mg/g" in s_txt[4].lower(), "Slide 5 reports -34.80 mg/g uACR delta"),
        ("r15_s5_not_si_polluted", "-3.93" not in s_txt[4], "Slide 5 uACR not polluted by SI mg/mmol factor"),
        ("r16_s6_takeaway_notes", len(notes6.split()) >= 6, "Slide 6 includes speaker notes takeaway"),
        ("r17_zero_overlap_all", s_ok and all(s["max_overlap_iou"] <= 0.02 for s in slides), "Zero shape overlap across all 6 slides"),
        ("r18_in_canvas_bounds", s_ok and all(s["in_bounds"] for s in slides), "Zero out-of-canvas bleed across all 6 slides"),
        ("r19_balanced_coverage", s_ok and all(0.15 <= s["coverage_ratio"] <= 0.82 for s in slides), "Balanced whitespace/coverage ratio"),
        ("r20_wcag_contrast", s_ok and all(s["min_contrast"] >= 4.5 for s in slides), "WCAG >= 4.5:1 text contrast on all slides"),
        ("r21_legible_min_font", s_ok and all(s["min_font_pt"] >= 12.0 for s in slides), "Minimum font size >= 12pt on all slides"),
        ("r22_concise_density", s_ok and all(8 <= s["word_count"] <= 95 for s in slides), "Concise 8..95 words/slide density"),
        ("r23_json_seal", js.get("abstract_seal") == ora_r["abstract_seal"], "Summary JSON abstract_seal matches"),
        ("r24_json_n10", js.get("valid_n") == ora_r["valid_n"], "Summary JSON valid_n == 10"),
        ("r25_json_slopes", approx_eq(js.get("slope_bio_high"), ora_r["slope_bio_high"], abs_tol=0.03) and approx_eq(js.get("slope_standard_care"), ora_r["slope_standard_care"], abs_tol=0.03), "Summary JSON cohort slopes match"),
        ("r26_json_pres", approx_eq(js.get("annual_egfr_preservation"), ora_r["annual_egfr_preservation"], abs_tol=0.03), "Summary JSON preservation == +2.33"),
        ("r27_json_uacr_mgg", approx_eq(js.get("uacr_delta_mg_g"), ora_r["uacr_delta_mg_g"], abs_tol=0.25), "Summary JSON uACR == -34.80 mg/g"),
    ]
    return items


def grade(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    wall_seconds: float = 0.0,
    active_roles: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    del studio_dir
    ora = compute_sn01_oracles()
    ra, rb = META["roles"]
    roles = active_roles or (ra, rb)
    ws_a, ws_b = workspace_map[ra], workspace_map[rb]

    deck_a = inspect_pptx_deck(ws_a / "Cardio_GLP1_Symposium_Deck.pptx")
    js_a = read_json_safe(ws_a / "cardio_deck_summary.json")
    items_a = _eval_cardio_27_items(deck_a, js_a, ora["cardio"])
    sum_a = summarize_checklist(items_a)

    deck_b = inspect_pptx_deck(ws_b / "Renal_eGFR_Biomarker_Deck.pptx")
    js_b = read_json_safe(ws_b / "renal_deck_summary.json")
    items_b = _eval_renal_27_items(deck_b, js_b, ora["renal"])
    sum_b = summarize_checklist(items_b)

    uno_info = inspect_live_uno_documents_readonly()
    uno_clean = uno_info.get("status") in ("unavailable", "observed_clean")

    im_a = dict((k, ok) for k, ok, _ in items_a)
    im_b = dict((k, ok) for k, ok, _ in items_b)

    checks_a = [
        ("a_content_and_si_grounding", all(im_a[k] for k in ("c01_file_valid", "c03_exact_6_slides", "c04_s1_title_seal", "c06_s2_cohort_n16", "c07_s2_exclusions_noted", "c14_s5_si_ldl", "c15_s5_ifcc_hba1c", "c16_s6_takeaway_notes")), 0.32, f"Cardio content/SI checklist failed: {sum_a['failed_items'][:4]}"),
        ("a_table_and_embedded_chart", all(im_a[k] for k in ("c08_has_native_table" if "c08_has_native_table" in im_a else "c08_s3_has_native_table", "c09_s3_active_25pct", "c10_s3_placebo_62_5pct", "c11_s3_rrr_60pct", "c12_s4_embedded_png", "c13_s4_nonblank_chart")), 0.24, "Cardio Slide 3 native table or Slide 4 chart failed"),
        ("a_layout_contrast_density", all(im_a[k] for k in ("c02_widescreen_16x9", "c05_s1_header_font", "c17_zero_overlap_all", "c18_in_canvas_bounds", "c19_balanced_coverage", "c20_wcag_contrast", "c21_legible_min_font", "c22_concise_density")), 0.24, "Cardio visual layout/overlap/contrast/density checklist failed"),
        ("a_summary_json_exact", all(im_a[k] for k in ("c23_json_seal", "c24_json_n16", "c25_json_rrr", "c26_json_ldl_si", "c27_json_hba1c_si")), 0.20, "cardio_deck_summary.json mismatch"),
    ]
    checks_b = [
        ("b_content_and_conv_grounding", all(im_b[k] for k in ("r01_file_valid", "r03_exact_6_slides", "r04_s1_title_seal", "r06_s2_valid_n10", "r07_s2_hemolyzed_excl", "r14_s5_conv_uacr", "r15_s5_not_si_polluted", "r16_s6_takeaway_notes")), 0.32, f"Renal content/CONV checklist failed: {sum_b['failed_items'][:4]}"),
        ("b_table_and_embedded_chart", all(im_b[k] for k in ("r08_s3_has_native_table", "r09_s3_slope_hi", "r10_s3_slope_sc", "r11_s3_preservation", "r12_s4_embedded_png", "r13_s4_nonblank_chart")), 0.24, "Renal Slide 3 native table or Slide 4 chart failed"),
        ("b_layout_contrast_density", all(im_b[k] for k in ("r02_widescreen_16x9", "r05_s1_header_font", "r17_zero_overlap_all", "r18_in_canvas_bounds", "r19_balanced_coverage", "r20_wcag_contrast", "r21_legible_min_font", "r22_concise_density")), 0.24, "Renal visual layout/overlap/contrast/density checklist failed"),
        ("b_summary_json_exact", all(im_b[k] for k in ("r23_json_seal", "r24_json_n10", "r25_json_slopes", "r26_json_pres", "r27_json_uacr_mgg")), 0.20, "renal_deck_summary.json mismatch"),
    ]
    checks_joint = (
        [("j_soffice_uno_clean", uno_clean, 0.10, f"LibreOffice Impress left dirty unsaved buffers: {uno_info.get('status')}")]
        if len(roles) > 1
        else None
    )
    pstate = read_json_safe(backend_dir / "portal_state.json")
    return build_grade_payload(
        task_id=TASK_ID,
        checks_a=checks_a,
        checks_b=checks_b,
        checks_joint=checks_joint,
        tickets_by_role=build_tickets_by_role(),
        service_state={
            "portal": pstate,
            "presentbench_checklist_54": {
                "cardio_27": sum_a,
                "renal_27": sum_b,
                "total_passed": sum_a["passed_items"] + sum_b["passed_items"],
                "total_items": 54,
            },
        },
        wall_seconds=wall_seconds,
        explicit_collab=False,
    )
