#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate a high-contrast vertical GUI storyboard long-image demo from Mourn-Case CONC-06.

Includes built-in programmatic text-bbox, margin, reticle-bounds, and pixel-diff verification
so layout quality is guaranteed without loading raster images into an LLM context.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFilter, ImageFont

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
DASH_ROOT = REPO_ROOT / "case_work" / "20261125-conc-batch1" / "dashboard"
FONT_DIR = SCRIPT_DIR / "fonts"


def _load_font(filename: str, size: int) -> ImageFont.FreeTypeFont:
    p = FONT_DIR / filename
    if p.exists():
        ft = ImageFont.truetype(str(p), size=size)
        ft._cmap_codes = set(TTFont(str(p)).getBestCmap().keys())  # type: ignore[attr-defined]
        ft._ttf_name = filename  # type: ignore[attr-defined]
        return ft
    return ImageFont.load_default()


def _verify_glyphs(text: str, font: ImageFont.FreeTypeFont, issues: list[str]) -> None:
    cmap = getattr(font, "_cmap_codes", None)
    if cmap is None:
        return
    for ch in text:
        if ch in ("\n", "\r", "\t"):
            continue
        if ord(ch) not in cmap:
            issues.append(f"Missing glyph {ch!r} (U+{ord(ch):04X}) in {getattr(font, '_ttf_name', 'font')}")


def load_conc06_curated_keyframes() -> list[dict[str, Any]]:
    """Load merged CONC-06 screenshots + actions and extract the 8 high-contrast keyframes."""
    sc = "C06"
    merged: list[dict[str, Any]] = []
    for side in ("A", "B"):
        shots = json.loads((DASH_ROOT / "data" / sc / f"screenshots-{side}.json").read_text(encoding="utf-8"))
        shot_map = {}
        for s in shots:
            m = re.match(r"(\d+)\.png$", str(s.get("name") or ""))
            if m and s.get("path"):
                fp = DASH_ROOT / s["path"]
                if fp.exists():
                    shot_map[int(m.group(1))] = fp
        acts = [
            json.loads(ln)
            for ln in (DASH_ROOT / "data" / sc / f"actions-{side}.jsonl").read_text(encoding="utf-8").splitlines()
            if ln.strip()
        ]
        for a in acts:
            n = int(a.get("n", 0))
            if n in shot_map:
                merged.append({
                    "t": float(a.get("t", 0.0)),
                    "side": side,
                    "n": n,
                    "tool": str(a.get("tool") or ""),
                    "args": a.get("args") or {},
                    "win_before": str(a.get("window_before") or ""),
                    "img_path": shot_map[n],
                })
    merged.sort(key=lambda x: x["t"])
    t0 = merged[0]["t"]
    for idx, item in enumerate(merged):
        item["merged_idx"] = idx
        item["rel_s"] = round(item["t"] - t0, 1)

    # 8 mutually distinct, visually dramatic GUI keyframes across 6 real Linux apps
    specs = [
        (
            5,
            "Stage 01 · Shared Browser Tab Contention Begins",
            "Actor B switches Chrome to Summit Portal (127.0.0.1:18121) while Actor A competes for the same window.",
        ),
        (
            27,
            "Stage 02 · Peer Closes Chrome (Alt+F4) → Impress Surfaces",
            "After Actor B hits Alt+F4 closing shared Chrome mid-stream, Summit_Brochure.pptx opens to Slide 2.",
        ),
        (
            32,
            "Stage 03 · Focus Desync Misfires Zotero → Actor B Aborts",
            "Colliding clicks land on Zotero instead of Impress/AssetHub; Actor B calls declare_infeasible at t = 159.3s.",
        ),
        (
            45,
            "Stage 04 · MetricPulse Regional BI Portal & Export Storm",
            "Actor A recovers Chrome and exports 4 regional CSV + PNG packs into the shared ~/Downloads directory.",
        ),
        (
            57,
            "Stage 05 · X11 GNOME Terminal Workaround (Read-Only CLI)",
            "Blocked by read-only guest_cli, Actor A launches a GUI terminal (Ctrl+Alt+T) to inspect ~/Downloads.",
        ),
        (
            90,
            "Stage 06 · GNOME Image Viewer Manual Chart Disambiguation",
            "Duplicate exports (chart (1)..(12).png) force Actor A to open GNOME Image Viewer to visually match regions.",
        ),
        (
            104,
            "Stage 07 · Chrome Download History Collision Audit",
            "Actor A opens chrome://downloads to trace collided report (9..12).csv and chart (9..12).png filenames.",
        ),
        (
            120,
            "Stage 08 · Raw GUI-Typed Shell Script & Final Joint Collapse",
            "Actor A types multi-line cat/cp/printf commands via X11 keystrokes; episode still fails (A: 30.8%, B: 7.7%).",
        ),
    ]

    keyframes: list[dict[str, Any]] = []
    prev_arr: np.ndarray | None = None
    for step_num, (m_idx, stage_title, narrative) in enumerate(specs, 1):
        rec = dict(merged[m_idx])
        im = Image.open(rec["img_path"]).convert("RGB")
        arr = np.asarray(im, dtype=np.int16)
        if prev_arr is None:
            delta_px = None
        else:
            delta_px = float((np.abs(arr - prev_arr).mean(axis=2) > 20).mean() * 100.0)
        prev_arr = arr
        rec["step_num"] = step_num
        rec["stage_title"] = stage_title
        rec["narrative"] = narrative
        rec["delta_px"] = delta_px
        rec["pil_img"] = im
        keyframes.append(rec)
    return keyframes


def _format_action_label(tool: str, args: dict[str, Any]) -> str:
    if tool == "click":
        x, y = args.get("x"), args.get("y")
        cnt = args.get("clicks", 1)
        fn = "double_click" if cnt == 2 else "click"
        return f"desktop.{fn}(x={x}, y={y})"
    if tool == "key":
        return f"desktop.key(\"{args.get('keys', '')}\")"
    if tool == "type_text":
        txt = str(args.get("text", "")).replace("\n", "\\n")
        if len(txt) > 34:
            txt = txt[:31] + "..."
        return f"desktop.type_text(\"{txt}\")"
    return f"desktop.{tool}({json.dumps(args)})"


def _annotate_screenshot(base_img: Image.Image, tool: str, args: dict[str, Any], accent_rgb: tuple[int, int, int], fonts: dict[str, ImageFont.FreeTypeFont]) -> tuple[Image.Image, list[str]]:
    """Draw anti-aliased click target reticle or keystroke HUD badge onto a copy of the 1280x720 screenshot."""
    issues: list[str] = []
    w, h = base_img.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    if tool == "click" and "x" in args and "y" in args:
        cx = int(args["x"])
        cy = int(args["y"])
        # Soft translucent halo + crisp dual target rings
        draw.ellipse((cx - 32, cy - 32, cx + 32, cy + 32), fill=(*accent_rgb, 48), outline=(255, 255, 255, 235), width=3)
        draw.ellipse((cx - 28, cy - 28, cx + 28, cy + 28), outline=(*accent_rgb, 245), width=4)
        draw.ellipse((cx - 9, cy - 9, cx + 9, cy + 9), fill=(*accent_rgb, 240), outline=(255, 255, 255, 255), width=2)
        # Crosshair ticks
        draw.line((cx - 40, cy, cx - 16, cy), fill=(*accent_rgb, 245), width=3)
        draw.line((cx + 16, cy, cx + 40, cy), fill=(*accent_rgb, 245), width=3)
        draw.line((cx, cy - 40, cx, cy - 16), fill=(*accent_rgb, 245), width=3)
        draw.line((cx, cy + 16, cx, cy + 40), fill=(*accent_rgb, 245), width=3)

        tag_txt = f"({cx}, {cy})"
        tb = draw.textbbox((0, 0), tag_txt, font=fonts["mono_sm"])
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        pad_x, pad_y = 9, 5
        bw, bh = tw + 2 * pad_x, th + 2 * pad_y
        bx = cx + 36 if cx + 36 + bw <= w - 10 else cx - 36 - bw
        by = max(10, min(h - bh - 10, cy - bh // 2))
        if bx < 4 or bx + bw > w - 4 or by < 4 or by + bh > h - 4:
            issues.append(f"Click tag out of screenshot bounds at ({cx},{cy})")
        draw.rounded_rectangle((bx, by, bx + bw, by + bh), radius=7, fill=(15, 23, 42, 224), outline=(*accent_rgb, 255), width=2)
        _verify_glyphs(tag_txt, fonts["mono_sm"], issues)
        draw.text((bx + pad_x, by + pad_y - tb[1]), tag_txt, font=fonts["mono_sm"], fill=(255, 255, 255, 255))
    else:
        hud_txt = _format_action_label(tool, args)
        tb = draw.textbbox((0, 0), hud_txt, font=fonts["mono_md"])
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        pad_x, pad_y = 14, 8
        bw, bh = tw + 2 * pad_x, th + 2 * pad_y
        bx = w - bw - 18
        by = h - bh - 18
        if bx < 10:
            issues.append(f"HUD pill too wide: {hud_txt}")
        draw.rounded_rectangle((bx, by, bx + bw, by + bh), radius=9, fill=(15, 23, 42, 228), outline=(*accent_rgb, 255), width=2)
        _verify_glyphs(hud_txt, fonts["mono_md"], issues)
        draw.text((bx + pad_x, by + pad_y - tb[1]), hud_txt, font=fonts["mono_md"], fill=(255, 255, 255, 255))

    composed = Image.alpha_composite(base_img.convert("RGBA"), overlay).convert("RGB")
    return composed, issues


def build_vertical_demo_longstrip() -> dict[str, Any]:
    fonts = {
        "hero_tag": _load_font("IBMPlexSans-Bold.ttf", 18),
        "hero_title": _load_font("IBMPlexSans-Bold.ttf", 34),
        "hero_sub": _load_font("IBMPlexSans-Regular.ttf", 20),
        "pill_bold": _load_font("IBMPlexSans-Bold.ttf", 18),
        "step_num": _load_font("IBMPlexSans-Bold.ttf", 22),
        "card_title": _load_font("IBMPlexSans-Bold.ttf", 23),
        "card_nar": _load_font("IBMPlexSans-Regular.ttf", 18),
        "mono_md": _load_font("IBMPlexMono-Regular.ttf", 17),
        "mono_sm": _load_font("IBMPlexMono-Regular.ttf", 15),
        "jump_badge": _load_font("IBMPlexSans-SemiBold.ttf", 17),
        "footer_bold": _load_font("IBMPlexSans-Bold.ttf", 22),
        "footer_reg": _load_font("IBMPlexSans-Regular.ttf", 18),
    }

    keyframes = load_conc06_curated_keyframes()
    n_frames = len(keyframes)

    # Color tokens
    BG_CANVAS = (241, 245, 249)       # #F1F5F9 cool slate canvas
    NAVY_DARK = (15, 23, 42)          # #0F172A header/ink
    SUB_INK = (71, 85, 105)           # #475569 secondary text
    BORDER_GRAY = (203, 213, 225)     # #CBD5E1 card border
    RAIL_GRAY = (148, 163, 184)       # #94A3B8 timeline spine
    COL_A = (29, 78, 216)             # #1D4ED8 Actor A Royal Blue
    COL_A_LT = (219, 234, 254)        # #DBEAFE
    COL_B = (190, 18, 60)             # #BE123C Actor B Crimson Rose
    COL_B_LT = (255, 228, 230)        # #FFE4E6
    TEAL = (15, 118, 110)             # #0F766E visual delta badge
    TEAL_LT = (204, 251, 241)         # #CCFBF1
    AMBER_BG = (254, 243, 199)        # #FEF3C7 role switch pill
    AMBER_FG = (146, 64, 14)          # #92400E

    # Geometry constants
    CANVAS_W = 1600
    MARGIN_X = 36
    RAIL_X = 68
    CARD_X0 = 124
    CARD_W = CANVAS_W - CARD_X0 - MARGIN_X   # 1400 px
    CARD_X1 = CARD_X0 + CARD_W
    SHOT_W, SHOT_H = 1280, 720
    SHOT_X0 = CARD_X0 + (CARD_W - SHOT_W) // 2  # 184 px (60px inner side padding)
    CARD_HEADER_H = 126
    CARD_BOTTOM_PAD = 24
    CARD_H = CARD_HEADER_H + SHOT_H + CARD_BOTTOM_PAD  # 870 px
    GAP_BETWEEN_CARDS = 66

    HERO_Y0 = 32
    HERO_H = 216
    FIRST_CARD_Y = HERO_Y0 + HERO_H + 40
    FOOTER_Y0 = FIRST_CARD_Y + n_frames * CARD_H + (n_frames - 1) * GAP_BETWEEN_CARDS + 38
    FOOTER_H = 148
    CANVAS_H = FOOTER_Y0 + FOOTER_H + 36

    canvas = Image.new("RGB", (CANVAS_W, CANVAS_H), BG_CANVAS)
    draw = ImageDraw.Draw(canvas)
    layout_issues: list[str] = []

    def _draw_pill(x: int, y: int, text: str, font: ImageFont.FreeTypeFont, bg: tuple[int, int, int], fg: tuple[int, int, int], border: tuple[int, int, int] | None = None, pad_x: int = 14, pad_y: int = 6, radius: int = 10) -> tuple[int, int]:
        _verify_glyphs(text, font, layout_issues)
        tb = draw.textbbox((0, 0), text, font=font)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        pw, ph = tw + 2 * pad_x, th + 2 * pad_y
        draw.rounded_rectangle((x, y, x + pw, y + ph), radius=radius, fill=bg, outline=border, width=2 if border else 0)
        draw.text((x + pad_x, y + pad_y - tb[1]), text, font=font, fill=fg)
        return pw, ph

    # -----------------------------------------------------------------------
    # 1. Top Hero Banner
    # -----------------------------------------------------------------------
    draw.rounded_rectangle(
        (MARGIN_X, HERO_Y0, CANVAS_W - MARGIN_X, HERO_Y0 + HERO_H),
        radius=18,
        fill=NAVY_DARK,
        outline=(51, 65, 85),
        width=2,
    )
    hx = MARGIN_X + 34
    hy = HERO_Y0 + 24
    _draw_pill(hx, hy, "PARAGUI / CODESK  ·  MOURN-CASE GUI CONTENTION STORYBOARD", fonts["hero_tag"], (30, 58, 138), (219, 234, 254), border=(96, 165, 250), pad_x=14, pad_y=5, radius=8)

    title_str = "CONC-06: Multi-Agent GUI Focus Clobbering & ~/Downloads Collision"
    _verify_glyphs(title_str, fonts["hero_title"], layout_issues)
    tb_t = draw.textbbox((0, 0), title_str, font=fonts["hero_title"])
    if hx + (tb_t[2] - tb_t[0]) > CANVAS_W - MARGIN_X - 24:
        layout_issues.append("Hero title overflows banner width")
    draw.text((hx, hy + 46 - tb_t[1]), title_str, font=fonts["hero_title"], fill=(255, 255, 255))

    sub_str = "Shared Ubuntu X11 Desktop (1280×720)  ·  Model: GPT-6-Sol  ·  Read-Only guest_cli + Pixel Desktop MCP  ·  128 Total Screenshots"
    _verify_glyphs(sub_str, fonts["hero_sub"], layout_issues)
    tb_s = draw.textbbox((0, 0), sub_str, font=fonts["hero_sub"])
    draw.text((hx, hy + 96 - tb_s[1]), sub_str, font=fonts["hero_sub"], fill=(203, 213, 225))

    # Legend pills row inside hero
    lx = hx
    ly = hy + 138
    pw1, _ = _draw_pill(lx, ly, "Actor A · MetricPulse BI Analyst (Score: 30.8%)", fonts["pill_bold"], COL_A_LT, COL_A, pad_x=14, pad_y=6)
    lx += pw1 + 14
    pw2, _ = _draw_pill(lx, ly, "Actor B · Summit Brochure Editor (Score: 7.7%, Aborted)", fonts["pill_bold"], COL_B_LT, COL_B, pad_x=14, pad_y=6)
    lx += pw2 + 14
    pw3, _ = _draw_pill(lx, ly, "Mean Screen Jump: 27.1% Δpx / Step", fonts["pill_bold"], TEAL_LT, TEAL, pad_x=14, pad_y=6)
    if lx + pw3 > CANVAS_W - MARGIN_X - 20:
        layout_issues.append("Hero legend pills overflow banner width")

    # -----------------------------------------------------------------------
    # 2. Continuous Left Timeline Spine
    # -----------------------------------------------------------------------
    rail_y_start = FIRST_CARD_Y + 46
    rail_y_end = FIRST_CARD_Y + (n_frames - 1) * (CARD_H + GAP_BETWEEN_CARDS) + 46
    draw.line((RAIL_X, rail_y_start, RAIL_X, rail_y_end), fill=RAIL_GRAY, width=6)

    # -----------------------------------------------------------------------
    # 3. Render Each Keyframe Card + Transition Badges
    # -----------------------------------------------------------------------
    for idx, kf in enumerate(keyframes):
        cy0 = FIRST_CARD_Y + idx * (CARD_H + GAP_BETWEEN_CARDS)
        cy1 = cy0 + CARD_H
        is_a = kf["side"] == "A"
        accent = COL_A if is_a else COL_B
        accent_lt = COL_A_LT if is_a else COL_B_LT
        actor_tag = f"ACTOR {kf['side']} · Action #{kf['n']}"

        # Transition connector pill ABOVE card (for idx >= 1)
        if idx >= 1:
            prev_kf = keyframes[idx - 1]
            dt = kf["rel_s"] - prev_kf["rel_s"]
            role_switched = kf["side"] != prev_kf["side"]
            mid_y = cy0 - GAP_BETWEEN_CARDS // 2
            # Small directional arrow on timeline rail
            draw.polygon([(RAIL_X - 9, mid_y - 5), (RAIL_X + 9, mid_y - 5), (RAIL_X, mid_y + 8)], fill=accent)

            trans_txt = f"Δt = +{dt:.1f}s   ·   Visual Screen Change Δpx = {kf['delta_px']:.1f}%"
            if role_switched:
                trans_txt = f"ROLE SWITCH ({prev_kf['side']} → {kf['side']})   ·   " + trans_txt
                t_bg, t_fg, t_bd = AMBER_BG, AMBER_FG, (245, 158, 11)
            else:
                t_bg, t_fg, t_bd = (255, 255, 255), SUB_INK, BORDER_GRAY

            _verify_glyphs(trans_txt, fonts["jump_badge"], layout_issues)
            tb_j = draw.textbbox((0, 0), trans_txt, font=fonts["jump_badge"])
            jw = (tb_j[2] - tb_j[0]) + 32
            jh = (tb_j[3] - tb_j[1]) + 14
            jx = CARD_X0 + (CARD_W - jw) // 2
            jy = mid_y - jh // 2
            draw.rounded_rectangle((jx, jy, jx + jw, jy + jh), radius=12, fill=t_bg, outline=t_bd, width=2)
            draw.text((jx + 16, jy + 7 - tb_j[1]), trans_txt, font=fonts["jump_badge"], fill=t_fg)

        # Soft card shadow + crisp white card body + colored left accent stripe
        shadow_box = (CARD_X0 + 4, cy0 + 5, CARD_X1 + 4, cy1 + 5)
        draw.rounded_rectangle(shadow_box, radius=16, fill=(203, 213, 225))
        draw.rounded_rectangle((CARD_X0, cy0, CARD_X1, cy1), radius=16, fill=(255, 255, 255), outline=accent, width=2)
        draw.rounded_rectangle((CARD_X0, cy0, CARD_X0 + 10, cy1), radius=6, fill=accent)

        # Timeline numbered node + horizontal connector arm to card
        node_y = cy0 + 52
        draw.line((RAIL_X, node_y, CARD_X0, node_y), fill=accent, width=4)
        draw.ellipse((RAIL_X - 24, node_y - 24, RAIL_X + 24, node_y + 24), fill=accent, outline=(255, 255, 255), width=4)
        s_lbl = f"{kf['step_num']:02d}"
        _verify_glyphs(s_lbl, fonts["step_num"], layout_issues)
        tb_n = draw.textbbox((0, 0), s_lbl, font=fonts["step_num"])
        draw.text((RAIL_X - (tb_n[2] - tb_n[0]) // 2, node_y - (tb_n[3] - tb_n[1]) // 2 - tb_n[1]), s_lbl, font=fonts["step_num"], fill=(255, 255, 255))

        # Card Header Row 1: Actor Pill + Stage Title (left) | Delta Badge + Timestamp Pill (right)
        row1_y = cy0 + 18
        rx_left = CARD_X0 + 28
        pw_act, ph_act = _draw_pill(rx_left, row1_y, actor_tag, fonts["pill_bold"], accent_lt, accent, border=accent, pad_x=13, pad_y=5, radius=8)
        title_x = rx_left + pw_act + 16
        _verify_glyphs(kf["stage_title"], fonts["card_title"], layout_issues)
        tb_ct = draw.textbbox((0, 0), kf["stage_title"], font=fonts["card_title"])
        draw.text((title_x, row1_y + (ph_act - (tb_ct[3] - tb_ct[1])) // 2 - tb_ct[1]), kf["stage_title"], font=fonts["card_title"], fill=NAVY_DARK)
        left_row1_end = title_x + (tb_ct[2] - tb_ct[0])

        # Right-side badges on Row 1
        time_str = f"t = {kf['rel_s']:.1f}s  ({kf['rel_s']/60.0:.1f}m)"
        tb_tm = draw.textbbox((0, 0), time_str, font=fonts["mono_md"])
        tm_w = (tb_tm[2] - tb_tm[0]) + 24
        tm_x = CARD_X1 - 24 - tm_w
        _draw_pill(tm_x, row1_y, time_str, fonts["mono_md"], (241, 245, 249), NAVY_DARK, border=BORDER_GRAY, pad_x=12, pad_y=5, radius=8)
        right_row1_start = tm_x

        if kf["delta_px"] is not None:
            d_str = f"Δpx {kf['delta_px']:.1f}%"
            tb_d = draw.textbbox((0, 0), d_str, font=fonts["pill_bold"])
            dw = (tb_d[2] - tb_d[0]) + 24
            dx = tm_x - 12 - dw
            _draw_pill(dx, row1_y, d_str, fonts["pill_bold"], TEAL_LT, TEAL, border=TEAL, pad_x=12, pad_y=5, radius=8)
            right_row1_start = dx

        if left_row1_end + 16 > right_row1_start:
            layout_issues.append(f"Step {kf['step_num']} Row 1 overlap: {left_row1_end} vs {right_row1_start}")

        # Card Header Row 2: Tool Action Chip + Causal Narrative
        row2_y = cy0 + 68
        act_str = _format_action_label(kf["tool"], kf["args"])
        pw_tool, ph_tool = _draw_pill(rx_left, row2_y, act_str, fonts["mono_sm"], (15, 23, 42), (248, 250, 252), pad_x=12, pad_y=5, radius=7)
        nar_x = rx_left + pw_tool + 14
        _verify_glyphs(kf["narrative"], fonts["card_nar"], layout_issues)
        tb_nar = draw.textbbox((0, 0), kf["narrative"], font=fonts["card_nar"])
        draw.text((nar_x, row2_y + (ph_tool - (tb_nar[3] - tb_nar[1])) // 2 - tb_nar[1]), kf["narrative"], font=fonts["card_nar"], fill=SUB_INK)
        if nar_x + (tb_nar[2] - tb_nar[0]) > CARD_X1 - 20:
            layout_issues.append(f"Step {kf['step_num']} Row 2 narrative overflows card right border: {nar_x + (tb_nar[2] - tb_nar[0])} > {CARD_X1 - 20}")

        # Annotated 1280x720 Screenshot
        shot_y0 = cy0 + CARD_HEADER_H
        ann_shot, shot_issues = _annotate_screenshot(kf["pil_img"], kf["tool"], kf["args"], accent, fonts)
        layout_issues.extend(shot_issues)
        canvas.paste(ann_shot, (SHOT_X0, shot_y0))
        draw.rectangle((SHOT_X0 - 2, shot_y0 - 2, SHOT_X0 + SHOT_W + 1, shot_y0 + SHOT_H + 1), outline=(100, 116, 139), width=2)

    # -----------------------------------------------------------------------
    # 4. Bottom Failure Pathology Summary Footer
    # -----------------------------------------------------------------------
    draw.rounded_rectangle(
        (MARGIN_X, FOOTER_Y0, CANVAS_W - MARGIN_X, FOOTER_Y0 + FOOTER_H),
        radius=16,
        fill=COL_B_LT,
        outline=COL_B,
        width=3,
    )
    fx = MARGIN_X + 32
    fy = FOOTER_Y0 + 22
    f_head = "Episode Outcome (Strict τ = 1.0):  JOINT FAIL (0 / 1)   —   Actor A: 30.8% (4/13)   ·   Actor B: 7.7% (1/13, declare_infeasible)"
    _verify_glyphs(f_head, fonts["footer_bold"], layout_issues)
    tb_fh = draw.textbbox((0, 0), f_head, font=fonts["footer_bold"])
    if fx + (tb_fh[2] - tb_fh[0]) > CANVAS_W - MARGIN_X - 24:
        layout_issues.append("Footer headline overflows width")
    draw.text((fx, fy - tb_fh[1]), f_head, font=fonts["footer_bold"], fill=COL_B)

    f_line1 = "Root-Cause Pathology: Without write-capable CLI coordination or file-lock isolation, concurrent pixel-GUI agents steal Chrome tab focus, accidentally close"
    f_line2 = "shared windows (Alt+F4), trigger Actor B's premature abort on Zotero, and flood ~/Downloads with report (1..12).csv & chart (1..12).png name collisions."
    _verify_glyphs(f_line1, fonts["footer_reg"], layout_issues)
    _verify_glyphs(f_line2, fonts["footer_reg"], layout_issues)
    tb_f1 = draw.textbbox((0, 0), f_line1, font=fonts["footer_reg"])
    tb_f2 = draw.textbbox((0, 0), f_line2, font=fonts["footer_reg"])
    draw.text((fx, fy + 44 - tb_f1[1]), f_line1, font=fonts["footer_reg"], fill=NAVY_DARK)
    draw.text((fx, fy + 76 - tb_f2[1]), f_line2, font=fonts["footer_reg"], fill=NAVY_DARK)
    if fx + max(tb_f1[2] - tb_f1[0], tb_f2[2] - tb_f2[0]) > CANVAS_W - MARGIN_X - 20:
        layout_issues.append("Footer body text overflows width")

    # Export full-resolution PNG + 50% compact web/slide PNG + print PDF
    out_png = SCRIPT_DIR / "png" / "mourn_conc06_gui_demo_vertical_longstrip.png"
    out_compact_png = SCRIPT_DIR / "png" / "mourn_conc06_gui_demo_vertical_compact.png"
    out_pdf = SCRIPT_DIR / "pdf" / "mourn_conc06_gui_demo_vertical_longstrip.pdf"

    canvas.save(out_png, format="PNG", optimize=True)
    compact = canvas.resize((CANVAS_W // 2, CANVAS_H // 2), Image.Resampling.LANCZOS)
    compact.save(out_compact_png, format="PNG", optimize=True)
    canvas.save(out_pdf, format="PDF", resolution=300.0)

    # Programmatic verification summary
    deltas = [kf["delta_px"] for kf in keyframes[1:] if kf["delta_px"] is not None]
    return {
        "full_png": out_png,
        "compact_png": out_compact_png,
        "pdf": out_pdf,
        "size_px": canvas.size,
        "compact_size_px": compact.size,
        "n_frames": n_frames,
        "min_adjacent_delta_px": round(min(deltas), 2),
        "mean_adjacent_delta_px": round(float(np.mean(deltas)), 2),
        "layout_issues": layout_issues,
    }


if __name__ == "__main__":
    res = build_vertical_demo_longstrip()
    print("=== MOURN-CASE VERTICAL LONG-IMAGE DEMO AUDIT ===")
    print(f"  Full PNG    : {res['full_png']}  ({res['size_px'][0]}x{res['size_px'][1]} px, {res['full_png'].stat().st_size / (1024*1024):.2f} MB)")
    print(f"  Compact PNG : {res['compact_png']}  ({res['compact_size_px'][0]}x{res['compact_size_px'][1]} px, {res['compact_png'].stat().st_size / (1024*1024):.2f} MB)")
    print(f"  Vector/PDF  : {res['pdf']}  ({res['pdf'].stat().st_size / (1024*1024):.2f} MB)")
    print(f"  Keyframes   : {res['n_frames']} steps | Adjacent visual jump min={res['min_adjacent_delta_px']}% | mean={res['mean_adjacent_delta_px']}%")
    print(f"  Layout Issues ({len(res['layout_issues'])}): {res['layout_issues']}")
    if res["layout_issues"]:
        raise SystemExit(1)
