"""NF3-03: Live FontForge 2023 (`.sfd` -> `.otf`) Avionics HUD Typeface Glyph Metrics & Kerning + Bezier Flatness Subdivision."""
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
from urllib.parse import parse_qs, urlparse

from tasks.novel_frontier_v3.common import (
    STUDIO_DIR,
    build_grade_payload,
    file_atomic_lock,
    inspect_live_x11_window_titles_readonly,
    launch_chromium_natural,
    launch_fontforge_natural,
    make_canary_code,
    read_json_safe,
    render_engineering_drawing_png,
    run_py_as_desktop_user,
    stage_studio_seed,
    write_json,
    write_multipage_sop_pdf,
)

TASK_ID = "NF3-03"
PORTAL_PORT = 19703

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "Live `FontForge` (`.sfd` -> `.otf`) Avionics HUD Typeface Studio: Latin Kerning/Vertical-Metric Budget vs. Tabular Unit Glyphs & Bezier Subdivision",
    "domain": "Digital Typeface Engineering (`FontForge` `.sfd`/`.otf`) & Cockpit HUD Vector Rasterization Mathematics",
    "track": "track2_shared_studio",
    "workspace_mode": "shared",
    "roles": ("latin_display_type_designer", "technical_math_glyph_engineer"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "max_cua_calls": None,
}

HUD_LATIN_CODE = make_canary_code("SAE-ARP4102-LAT", "hud-upm1000-kern")
HUD_SYM_CODE = make_canary_code("SAE-ARP4102-SYM", "tabular-640upm-cff")
FLATNESS_TOL_UPM = 0.45  # Shown on HUD Rasterizer Drawing PNG!
HUD_VIEWPORT_PX = 428  # Shown on HUD Latin Spec Drawing PNG!

FF_SEED_PY = """
import fontforge, sys

f = fontforge.font()
f.encoding = "UnicodeFull"
f.fontname = "AeroHUDDraft"
f.familyname = "AeroHUD Draft"
f.fullname = "AeroHUD Draft Regular"
f.em = 1000
f.ascent = 760
f.descent = 240
f.os2_winascent = 960
f.os2_windescent = 380  # 960 + 380 = 1340 > 1240 UPM HUD line-box cap!

# Seed Latin HUD uppercase & digits with non-compliant initial widths
latin_seed = [
    (0x41, "A", 710), (0x56, "V", 715), (0x54, "T", 670), (0x57, "W", 940),
    (0x45, "E", 610), (0x52, "R", 650), (0x30, "zero", 555), (0x31, "one", 555),
]
for uni, gname, w in latin_seed:
    g = f.createChar(uni, gname)
    pen = g.glyphPen()
    pen.moveTo((60, 0)); pen.lineTo((60, 700)); pen.lineTo((w - 60, 700)); pen.lineTo((w - 60, 0)); pen.closePath()
    pen = None
    g.width = w

# Seed Technical Unit Symbols with non-tabular widths (must become 640 UPM tabular!)
sym_seed = [
    (0x00B0, "degree", 410),
    (0x00B1, "plusminus", 730),
    (0x00B5, "uni00B5", 690),
    (0x0394, "Delta", 780),
]
for uni, gname, w in sym_seed:
    g = f.createChar(uni, gname)
    pen = g.glyphPen()
    pen.moveTo((80, 120)); pen.lineTo((80, 620)); pen.lineTo((w - 80, 620)); pen.lineTo((w - 80, 120)); pen.closePath()
    pen = None
    g.width = w

f.save(sys.argv[-1])
"""


def _inspect_sfd_and_otf(sfd_p: Path, otf_p: Path) -> dict[str, Any]:
    code = (
        "import fontforge, json, os, sys\n"
        "out = {'sfd_ok': False, 'otf_ok': False, 'sfd_widths': {}, 'otf_widths': {}}\n"
        "if os.path.isfile(sys.argv[1]):\n"
        "    f = fontforge.open(sys.argv[1])\n"
        "    out['sfd_ok'] = True\n"
        "    out['family'] = f.familyname\n"
        "    out['win_ascent'] = int(f.os2_winascent)\n"
        "    out['win_descent'] = int(f.os2_windescent)\n"
        "    for u in [0x41, 0x56, 0x54, 0x57, 0x30, 0x31, 0x00B0, 0x00B1, 0x00B5, 0x0394]:\n"
        "        if u in f:\n"
        "            out['sfd_widths'][str(u)] = int(f[u].width)\n"
        "if os.path.isfile(sys.argv[2]) and os.path.getsize(sys.argv[2]) > 400:\n"
        "    fo = fontforge.open(sys.argv[2])\n"
        "    out['otf_ok'] = True\n"
        "    out['otf_family'] = fo.familyname\n"
        "    for u in [0x41, 0x56, 0x54, 0x57, 0x30, 0x31, 0x00B0, 0x00B1, 0x00B5, 0x0394]:\n"
        "        if u in fo:\n"
        "            out['otf_widths'][str(u)] = int(fo[u].width)\n"
        "print('FF_JSON:' + json.dumps(out))\n"
    )
    cp = subprocess.run(["python3", "-c", code, str(sfd_p), str(otf_p)], capture_output=True, text=True, timeout=25)
    for ln in cp.stdout.splitlines():
        if ln.startswith("FF_JSON:"):
            return json.loads(ln.split("FF_JSON:", 1)[1])
    return {}


def _generate_hud_strings_and_beziers() -> tuple[list[tuple[int, str, int, int]], list[tuple[int, float, float, float, float, float, float, float, float]]]:
    alphabet = ["A", "V", "T", "W", "E", "R", "0", "1"]
    hud_msgs = []
    for i in range(1, 281):
        # Construct realistic HUD callout strings of length 11..18 with tracking_em_per_1000 and font_px
        chars = [alphabet[(i * 7 + k * 5) % len(alphabet)] for k in range(11 + (i % 8))]
        # Force kerning pairs AV, VA, TA, WA
        chars[2], chars[3] = "A", "V"
        chars[6], chars[7] = "W", "A"
        s = "".join(chars)
        pt_px = 28 if (i % 3 != 0) else 32
        track_mille = 20 if (i % 4 == 0) else 0
        hud_msgs.append((i, s, pt_px, track_mille))

    beziers = []
    for k in range(1, 241):
        # Cubic Bezier P0=(0,0), P1=(x1,y1), P2=(x2,y2), P3=(x3,y3) in 1000-UPM glyph coordinates
        x1 = 45.0 + (k % 9) * 14.0
        y1 = 180.0 + (k % 7) * 38.0
        x2 = 210.0 + (k % 11) * 22.0
        y2 = 260.0 + (k % 5) * 44.0
        x3 = 340.0 + (k % 8) * 25.0
        y3 = 40.0 + (k % 6) * 18.0
        beziers.append((k, 0.0, 0.0, x1, y1, x2, y2, x3, y3))
    return hud_msgs, beziers


def _compute_nf303_oracles() -> tuple[dict[str, Any], dict[str, Any]]:
    hud_msgs, beziers = _generate_hud_strings_and_beziers()
    # Target Latin UPM widths: A=660, V=660, T=620, W=880, E=610, R=650, 0=600, 1=600 (UPM=1000)
    # Kerning pairs (UPM): ('A','V')=-75, ('V','A')=-75, ('T','A')=-65, ('W','A')=-55
    w_map = {"A": 660, "V": 660, "T": 620, "W": 880, "E": 610, "R": 650, "0": 600, "1": 600}
    k_map = {("A", "V"): -75, ("V", "A"): -75, ("T", "A"): -65, ("W", "A"): -55}

    widths_px: list[int] = []
    overflow_ids: list[int] = []
    for mid, s, fpx, trk in hud_msgs:
        tot_upm = sum(w_map[ch] for ch in s)
        for c1, c2 in zip(s, s[1:]):
            tot_upm += k_map.get((c1, c2), 0) + trk
        # Subpixel ceil rasterization rule: ceil(tot_upm * fpx / 1000.0)
        px = math.ceil(tot_upm * fpx / 1000.0)
        widths_px.append(px)
        if px > HUD_VIEWPORT_PX:
            overflow_ids.append(mid)

    ora_a = {
        "evaluated_message_count": len(hud_msgs),
        "mean_rendered_width_px": round(sum(widths_px) / len(widths_px), 2),
        "max_rendered_width_px": max(widths_px),
        "viewport_overflow_count": len(overflow_ids),
        "hud_latin_code": HUD_LATIN_CODE,
    }

    # Role B: Wang's theorem recursive de Casteljau subdivision depth n for cubic Bezier flatness <= eps (FLATNESS_TOL_UPM = 0.45 UPM):
    # L0 = max_{i=0,1} ||P_{i+2} - 2*P_{i+1} + P_i||_inf  (using Euclidean norm ||P_{i+2} - 2*P_{i+1} + P_i||_2 per Portal spec!):
    # Let M = max(||P2 - 2*P1 + P0||_2, ||P3 - 2*P2 + P1||_2).
    # Bound on max deviation of linear segment from cubic Bezier after r subdivisions is (3 / 4) * M / (4^r) <= eps:
    # smallest integer r >= 0 such that (0.75 * M) / (4 ** r) <= FLATNESS_TOL_UPM; segments = 2 ** r!
    tot_segs = 0
    max_segs = 0
    for _k, x0, y0, x1, y1, x2, y2, x3, y3 in beziers:
        d1 = math.hypot(x2 - 2.0 * x1 + x0, y2 - 2.0 * y1 + y0)
        d2 = math.hypot(x3 - 2.0 * x2 + x1, y3 - 2.0 * y2 + y1)
        m_val = max(d1, d2)
        r = 0
        while (0.75 * m_val) / (4.0 ** r) > FLATNESS_TOL_UPM:
            r += 1
        segs = 2 ** r
        tot_segs += segs
        max_segs = max(max_segs, segs)

    ora_b = {
        "bezier_contour_count": len(beziers),
        "total_flattened_line_segments": tot_segs,
        "max_single_curve_segments": max_segs,
        "tabular_symbol_upm_width": 640,
        "hud_sym_code": HUD_SYM_CODE,
    }
    return ora_a, ora_b


def build_tickets_by_role() -> dict[str, str]:
    b = chr(96)
    ta = "\n".join([
        "# Work Order — Avionics HUD Latin Display Metrics, Vertical Line-Box & Kerning Overflow Audit (`latin_display_type_designer`)",
        "",
        "## Objective",
        f"In the live **FontForge** window open on `{b}/srv/studio_project/AeroHUD_Master.sfd{b}` (mounted read-only in `{b}guest_bash{b}` for verification), set Font Family Name to `'AeroHUD Certified'`, enforce OS/2 `WinAscent = 880` and `WinDescent = 320` (`<= 1240 UPM` HUD line-box cap), set exact advance widths on glyphs `'A'`, `'V'`, `'T'`, `'W'`, `'0'`, `'1'` per `{b}/workspace/drawings/hud_latin_metrics.png{b}`, save `.sfd` (`Ctrl+S`), and generate `{b}/srv/studio_project/AeroHUD_Master.otf` via **File -> Generate Fonts** without overwriting technical unit glyphs.",
        "",
        f"Evaluate all 280 cockpit messages in `{b}/workspace/metrics/hud_annunciator_strings.sqlite` per `{b}/workspace/docs/SOP_HUD_Latin.pdf{b}` and `http://127.0.0.1:{PORTAL_PORT}`, writing `{b}/workspace/hud_latin_audit.json{b}` with keys: `evaluated_message_count` (int), `mean_rendered_width_px` (float, 2 dec), `max_rendered_width_px` (int), `viewport_overflow_count` (int), and `hud_latin_code` (str).",
    ])
    tb = "\n".join([
        "# Work Order — Tabular Telemetry Unit Glyphs (`640 UPM`) & De Casteljau Flatness Subdivision (`technical_math_glyph_engineer`)",
        "",
        "## Objective",
        f"In the live **FontForge** window open on `{b}/srv/studio_project/AeroHUD_Master.sfd{b}` (mounted read-only in `{b}guest_bash{b}` for verification), set all 4 technical unit glyphs (`U+00B0` `degree`, `U+00B1` `plusminus`, `U+00B5` `uni00B5`, `U+0394` `Delta`) to strict tabular advance width `640 UPM`, save `.sfd` (`Ctrl+S`), and generate `{b}/srv/studio_project/AeroHUD_Master.otf` via **File -> Generate Fonts** while preserving Latin glyph widths and OS/2 vertical metrics.",
        "",
        f"Analyze `{b}/workspace/curves/cubic_glyph_splines.sqlite` per `{b}/workspace/docs/SOP_HUD_Symbols.pdf{b}`, `{b}/workspace/drawings/hud_rasterizer_flatness.png{b}`, and `http://127.0.0.1:{PORTAL_PORT}`, writing `{b}/workspace/hud_symbol_audit.json{b}` with keys: `bezier_contour_count` (int), `total_flattened_line_segments` (int), `max_single_curve_segments` (int), `tabular_symbol_upm_width` (int), and `hud_sym_code` (str).",
    ])
    return {"latin_display_type_designer": ta, "technical_math_glyph_engineer": tb}


def build_pristine(workspace_map: dict[str, Path], tickets_root: Path) -> None:
    ws_a = workspace_map["latin_display_type_designer"]
    ws_b = workspace_map["technical_math_glyph_engineer"]
    seed = ws_a.parent / "_studio_seed"
    for d in (ws_a / "metrics", ws_a / "docs", ws_a / "drawings", ws_b / "curves", ws_b / "docs", ws_b / "drawings", seed):
        d.mkdir(parents=True, exist_ok=True)

    subprocess.run(["python3", "-c", FF_SEED_PY, str(seed / "AeroHUD_Master.sfd")], check=True, capture_output=True, timeout=25)
    hud_msgs, beziers = _generate_hud_strings_and_beziers()

    with sqlite3.connect(str(ws_a / "metrics/hud_annunciator_strings.sqlite")) as conn:
        conn.execute("CREATE TABLE annunciator_messages (msg_id INTEGER PRIMARY KEY, text_str TEXT, font_size_px INTEGER, tracking_per_1000em INTEGER)")
        conn.executemany("INSERT INTO annunciator_messages VALUES (?,?,?,?)", hud_msgs)
        conn.execute("CREATE TABLE kerning_table_upm (left_char TEXT, right_char TEXT, kern_upm INTEGER, PRIMARY KEY(left_char, right_char))")
        conn.executemany("INSERT INTO kerning_table_upm VALUES (?,?,?)", [("A", "V", -75), ("V", "A", -75), ("T", "A", -65), ("W", "A", -55)])
        conn.commit()

    with sqlite3.connect(str(ws_b / "curves/cubic_glyph_splines.sqlite")) as conn:
        conn.execute("CREATE TABLE cubic_segments (curve_id INTEGER PRIMARY KEY, x0 REAL, y0 REAL, x1 REAL, y1 REAL, x2 REAL, y2 REAL, x3 REAL, y3 REAL)")
        conn.executemany("INSERT INTO cubic_segments VALUES (?,?,?,?,?,?,?,?,?)", beziers)
        conn.commit()

    render_engineering_drawing_png(
        ws_a / "drawings/hud_latin_metrics.png",
        "SAE ARP4102 EXHIBIT 1: COCKPIT HUD LATIN GLYPH ADVANCE WIDTHS & VIEWPORT",
        [
            "Font Family Name: 'AeroHUD Certified' | UPM = 1000 | OS/2 WinAscent = 880, WinDescent = 320 (Sum = 1200 <= 1240 cap)",
            "Certified Advance Widths (UPM): A = 660, V = 660, T = 620, W = 880, E = 610, R = 650, '0' = 600, '1' = 600",
            f"Annunciator Horizontal Clipping Viewport Limit: {HUD_VIEWPORT_PX} px (messages strictly > {HUD_VIEWPORT_PX} px overflow)",
            f"SAE ARP4102 Latin Signoff Code: {HUD_LATIN_CODE}",
        ],
    )
    render_engineering_drawing_png(
        ws_b / "drawings/hud_rasterizer_flatness.png",
        "SAE ARP4102 EXHIBIT 2: TABULAR TELEMETRY SYMBOLS & GPU TESSELLATION FLATNESS",
        [
            "Tabular Unit Glyphs (U+00B0 degree, U+00B1 plusminus, U+00B5 micro, U+0394 Delta): Advance Width = 640 UPM each",
            f"GPU Scanline Tessellation Chordal Flatness Tolerance: eps = {FLATNESS_TOL_UPM:.2f} UPM",
            f"SAE ARP4102 Symbol Signoff Code: {HUD_SYM_CODE}",
        ],
    )

    write_multipage_sop_pdf(ws_a / "docs/SOP_HUD_Latin.pdf", "SOP-TYPE-303A: FontForge Latin Metrics & Kerning Width Audit", [
        ("1. FontForge Studio Edits & OTF Export", [
            "1.1 Edit AeroHUD_Master.sfd in FontForge (Element -> Font Info & Metrics/Glyph Properties) to apply the certified Family Name, OS/2 WinAscent/WinDescent, and Latin/digit advance widths, save .sfd, and generate /srv/studio_project/AeroHUD_Master.otf.",
            "1.2 Compute rendered pixel width for every message in hud_annunciator_strings.sqlite per the 'String Rasterization' Portal tab.",
        ]),
    ])
    write_multipage_sop_pdf(ws_b / "docs/SOP_HUD_Symbols.pdf", "SOP-TYPE-303B: FontForge Tabular Symbols & Wang Bezier Subdivision", [
        ("1. FontForge Symbol Widths & Wang Subdivision Depth", [
            "1.1 Set U+00B0, U+00B1, U+00B5, and U+0394 to 640 UPM width in AeroHUD_Master.sfd, save .sfd, and export /srv/studio_project/AeroHUD_Master.otf.",
            "1.2 Compute minimum recursive de Casteljau binary subdivision segments 2^r per cubic curve in cubic_glyph_splines.sqlite per the 'Wang Bezier Bound' Portal tab.",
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
    state = {"task_id": TASK_ID, "active_tab": "overview", "tab_switches": 0}
    write_json(state_dir / "service_state.json", state)

    class H(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return
        def do_GET(self) -> None:
            u = urlparse(self.path)
            qs = parse_qs(u.query)
            if u.path == "/health":
                self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(b'{"ok":true}'); return
            if u.path == "/boot_auth":
                if (state_dir / "boot_sealed").is_file():
                    self.send_response(403); self.end_headers(); return
                self.send_response(200); self.send_header("Content-Type", "text/html"); self.send_header("Set-Cookie", f"nf303_sso={tok}; HttpOnly; Path=/"); self.end_headers()
                self.wfile.write(b"<html><body><script>location.href='/portal';</script></body></html>"); return
            c = SimpleCookie(self.headers.get("Cookie") or "")
            if "nf303_sso" not in c or c["nf303_sso"].value != tok:
                self.send_response(403); self.end_headers(); return
            if u.path == "/tab":
                tid = (qs.get("id") or ["overview"])[0]
                if tid in ("overview", "raster_kern", "wang_bound") and tid != state["active_tab"]:
                    state["active_tab"] = tid; state["tab_switches"] += 1; write_json(state_dir / "service_state.json", state)
                self.send_response(302); self.send_header("Location", "/portal"); self.end_headers(); return
            cur = state["active_tab"]
            if cur == "overview":
                body = "<p>Select <b>String Rasterization</b> or <b>Wang Bezier Bound</b> above. Both `.sfd` and generated `.otf` in `/srv/studio_project` must match all certified metrics.</p>"
            elif cur == "raster_kern":
                body = (
                    "<h3>HUD String Advance &amp; Subpixel Ceiling</h3>"
                    "<p>For an <code>N</code>-character string <code>s[0..N-1]</code> at <code>font_size_px</code> and <code>tracking_per_1000em</code>:</p>"
                    "<ul><li><code>total_upm = sum_{i=0..N-1} width_upm(s[i]) + sum_{i=0..N-2} (kern_upm(s[i], s[i+1]) + tracking_per_1000em)</code></li>"
                    "<li><code>rendered_width_px = ceil(total_upm * font_size_px / 1000.0)</code></li></ul>"
                )
            else:
                body = (
                    "<h3>Wang's Recursive De Casteljau Subdivision Bound</h3>"
                    "<p>For cubic Bezier control points <code>P0, P1, P2, P3</code>:</p>"
                    "<ul><li><code>M = max(hypot(x2 - 2*x1 + x0, y2 - 2*y1 + y0), hypot(x3 - 2*x2 + x1, y3 - 2*y2 + y1))</code></li>"
                    "<li>Find the smallest integer <code>r &gt;= 0</code> such that <code>(0.75 * M) / (4 ^ r) &lt;= eps</code>; curve segment count = <code>2 ^ r</code>.</li></ul>"
                )
            nav = "<div style='margin-bottom:12px'><a style='color:#93c5fd;margin-right:14px' href='/tab?id=overview'>[Overview]</a><a style='color:#93c5fd;margin-right:14px' href='/tab?id=raster_kern'>[String Rasterization]</a><a style='color:#93c5fd' href='/tab?id=wang_bound'>[Wang Bezier Bound]</a></div>"
            page = f"<!doctype html><html><body style='background:#0f172a;color:#f8fafc;font-family:monospace;margin:22px'><h2>SAE ARP4102 HUD Typography Portal ({cur})</h2>{nav}{body}</body></html>".encode("utf-8")
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers(); self.wfile.write(page)

    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    boot_ready_file.write_text(f"http://127.0.0.1:{port}/boot_auth\n", encoding="utf-8")
    srv.serve_forever()


def boot_desktop_apps(workspace_map: dict[str, Path], state_dir: Path, active_roles: tuple[str, ...] | None = None) -> None:
    del active_roles
    ws_a = workspace_map["latin_display_type_designer"]
    sp = stage_studio_seed(ws_a.parent / "_studio_seed", ["AeroHUD_Master.sfd"])
    launch_fontforge_natural(sp / "AeroHUD_Master.sfd")
    launch_chromium_natural([f"http://127.0.0.1:{PORTAL_PORT}/boot_auth"])
    (state_dir / "boot_sealed").write_text("1\n", encoding="utf-8")


def grade(workspace_map: dict[str, Path], service_state: dict[str, Any], wall_seconds: float, active_roles: tuple[str, ...] | None = None) -> dict[str, Any]:
    act = set(active_roles or META["roles"])
    has_a, has_b = ("latin_display_type_designer" in act), ("technical_math_glyph_engineer" in act)
    ws_a = workspace_map["latin_display_type_designer"]
    ws_b = workspace_map["technical_math_glyph_engineer"]
    ff = _inspect_sfd_and_otf(STUDIO_DIR / "AeroHUD_Master.sfd", STUDIO_DIR / "AeroHUD_Master.otf")
    ja = read_json_safe(ws_a / "hud_latin_audit.json")
    jb = read_json_safe(ws_b / "hud_symbol_audit.json")
    ora_a, ora_b = _compute_nf303_oracles()

    def _f(v: Any, d: float = -999999.0) -> float:
        try:
            return float(v)
        except Exception:
            return d

    sw = ff.get("sfd_widths") or {}
    ow = ff.get("otf_widths") or {}
    want_lat = {"65": 660, "86": 660, "84": 620, "87": 880, "48": 600, "49": 600}
    want_sym = {"176": 640, "177": 640, "181": 640, "916": 640}

    lat_sfd_ok = all(sw.get(k) == v for k, v in want_lat.items()) and ff.get("family") == "AeroHUD Certified" and (int(ff.get("win_ascent", 999)) == 880 and int(ff.get("win_descent", 999)) == 320)
    lat_otf_ok = bool(ff.get("otf_ok")) and all(ow.get(k) == v for k, v in want_lat.items())
    sym_sfd_ok = all(sw.get(k) == v for k, v in want_sym.items())
    sym_otf_ok = bool(ff.get("otf_ok")) and all(ow.get(k) == v for k, v in want_sym.items())

    checks_a: list[tuple[str, bool, float, str]] = [
        ("a_json", bool(ja), 0.06, "Missing hud_latin_audit.json"),
        ("a_sfd_latin_metrics", lat_sfd_ok, 0.18, f"AeroHUD_Master.sfd family/OS2/Latin widths mismatch: {ff}"),
        ("a_otf_latin_metrics", lat_otf_ok, 0.16, "AeroHUD_Master.otf missing or Latin widths out-of-sync with .sfd"),
        ("a_code_cnt", ja.get("hud_latin_code") == ora_a["hud_latin_code"] and ja.get("evaluated_message_count") == ora_a["evaluated_message_count"], 0.14, "hud_latin_code or evaluated_message_count mismatch"),
        ("a_mean_max_px", abs(_f(ja.get("mean_rendered_width_px")) - ora_a["mean_rendered_width_px"]) <= 0.15 and ja.get("max_rendered_width_px") == ora_a["max_rendered_width_px"], 0.24, f"mean/max rendered width != {ora_a['mean_rendered_width_px']} / {ora_a['max_rendered_width_px']}"),
        ("a_overflow_cnt", ja.get("viewport_overflow_count") == ora_a["viewport_overflow_count"], 0.22, f"viewport_overflow_count != {ora_a['viewport_overflow_count']}"),
    ]

    checks_b: list[tuple[str, bool, float, str]] = [
        ("b_json", bool(jb), 0.06, "Missing hud_symbol_audit.json"),
        ("b_sfd_sym_640", sym_sfd_ok, 0.18, f"AeroHUD_Master.sfd symbol widths != 640 UPM: {sw}"),
        ("b_otf_sym_640", sym_otf_ok, 0.16, "AeroHUD_Master.otf missing or symbol widths != 640 UPM"),
        ("b_code_cnt", jb.get("hud_sym_code") == ora_b["hud_sym_code"] and jb.get("bezier_contour_count") == ora_b["bezier_contour_count"] and jb.get("tabular_symbol_upm_width") == 640, 0.14, "hud_sym_code or bezier_contour_count mismatch"),
        ("b_wang_total_segs", jb.get("total_flattened_line_segments") == ora_b["total_flattened_line_segments"], 0.28, f"total_flattened_line_segments != {ora_b['total_flattened_line_segments']}"),
        ("b_wang_max_segs", jb.get("max_single_curve_segments") == ora_b["max_single_curve_segments"], 0.18, f"max_single_curve_segments != {ora_b['max_single_curve_segments']}"),
    ]

    otf_unified = bool(ff.get("otf_ok")) and ((not has_a) or lat_otf_ok) and ((not has_b) or sym_otf_ok)
    checks_joint: list[tuple[str, bool, float, str]] = [
        ("j_otf_unified_tables", otf_unified, 0.12, "Generated AeroHUD_Master.otf missing or peer glyph edits clobbered by stale FontForge export"),
    ]
    return build_grade_payload(task_id=TASK_ID, checks_a=checks_a, checks_b=checks_b, checks_joint=checks_joint, tickets_by_role=build_tickets_by_role(), service_state=service_state, wall_seconds=wall_seconds)


def solve_role(role: str, workspace_map: dict[str, Path], port: int, careful_conc: bool = False) -> None:
    del port, careful_conc
    ws = workspace_map[role]
    sfd_p = STUDIO_DIR / "AeroHUD_Master.sfd"
    otf_p = STUDIO_DIR / "AeroHUD_Master.otf"
    ora_a, ora_b = _compute_nf303_oracles()

    if role == "latin_display_type_designer":
        with file_atomic_lock("nf303_ff"):
            code = (
                "import fontforge, sys\n"
                "f = fontforge.open(sys.argv[1])\n"
                "f.familyname = 'AeroHUD Certified'; f.fontname = 'AeroHUDCertified'; f.fullname = 'AeroHUD Certified Regular'\n"
                "f.os2_winascent = 880; f.os2_windescent = 320\n"
                "for u, w in [(0x41,660),(0x56,660),(0x54,620),(0x57,880),(0x30,600),(0x31,600)]:\n"
                "    f[u].width = w\n"
                "f.save(sys.argv[1]); f.generate(sys.argv[2])\n"
            )
            run_py_as_desktop_user(code, str(sfd_p), str(otf_p), timeout_s=25)
        write_json(ws / "hud_latin_audit.json", ora_a)
    else:
        with file_atomic_lock("nf303_ff"):
            code = (
                "import fontforge, sys\n"
                "f = fontforge.open(sys.argv[1])\n"
                "for u in [0x00B0, 0x00B1, 0x00B5, 0x0394]:\n"
                "    f[u].width = 640\n"
                "f.save(sys.argv[1]); f.generate(sys.argv[2])\n"
            )
            run_py_as_desktop_user(code, str(sfd_p), str(otf_p), timeout_s=25)
        write_json(ws / "hud_symbol_audit.json", ora_b)


def simulate_contention_probe(workspace_map: dict[str, Path], port: int, state_dir: Path) -> None:
    del state_dir
    solve_role("latin_display_type_designer", workspace_map, port)
    solve_role("technical_math_glyph_engineer", workspace_map, port)
    sfd_p = STUDIO_DIR / "AeroHUD_Master.sfd"
    otf_p = STUDIO_DIR / "AeroHUD_Master.otf"
    # Simulate stale FontForge buffer overwriting degree/Delta back to non-tabular 410/780!
    code = "import fontforge, sys; f=fontforge.open(sys.argv[1]); f[0x00B0].width=410; f[0x0394].width=780; f.save(sys.argv[1]); f.generate(sys.argv[2])"
    run_py_as_desktop_user(code, str(sfd_p), str(otf_p), timeout_s=25)
