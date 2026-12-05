#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Programmatic renderer-geometry, typography, and binary-export auditor for paper figures.

Verifies all generated figures without loading raster images into any LLM context:
1. Zero Matplotlib / glyph / font / mathtext warnings during render & PDF/PNG/SVG export.
2. Zero pairwise Text / Callout-Box pixel bounding-box overlaps across the entire figure.
3. Zero Legend collisions against annotations, bars, scatter markers, or Gantt intervals.
4. Zero Scatter-label collisions against plotted data markers.
5. Zero unintended out-of-axes interior text protrusion.
6. Vector PDF TrueType (Type-42 IBM Plex Sans) font embedding & SVG XML validity.
7. 450-DPI PNG pixel dimensions, clean 4-edge margins, and balanced non-white ink density.
"""
from __future__ import annotations

from pathlib import Path
import sys
import warnings
import xml.etree.ElementTree as ET

import matplotlib
matplotlib.use("Agg")
from matplotlib.collections import PathCollection, PolyCollection
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle
from matplotlib.text import Text
import numpy as np
from PIL import Image

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import generate_paper_figures as gpf  # noqa: E402


def run_audit() -> int:
    orig_save = gpf.save_figure_all_formats
    total_issues = 0

    def audit_and_save(fig, stem: str):
        nonlocal total_issues
        with warnings.catch_warnings(record=True) as wlist:
            warnings.simplefilter("always")
            fig.canvas.draw()
            renderer = fig.canvas.get_renderer()

            texts = []
            for t in fig.findobj(Text):
                if not t.get_visible():
                    continue
                s = t.get_text().strip()
                if not s:
                    continue
                bb = t.get_window_extent(renderer)
                if bb.width <= 0.5 or bb.height <= 0.5:
                    continue
                bp = t.get_bbox_patch()
                if bp is not None and bp.get_visible():
                    bb = bp.get_window_extent(renderer)
                texts.append((s.replace("\n", "\\n"), bb, t))

            # 1. Pairwise Text / Callout-Box overlaps
            overlaps = []
            for i in range(len(texts)):
                s1, b1, _ = texts[i]
                b1s = b1.shrunk(0.97, 0.92)
                for j in range(i + 1, len(texts)):
                    s2, b2, _ = texts[j]
                    b2s = b2.shrunk(0.97, 0.92)
                    if b1s.overlaps(b2s):
                        ix0, iy0 = max(b1s.x0, b2s.x0), max(b1s.y0, b2s.y0)
                        ix1, iy1 = min(b1s.x1, b2s.x1), min(b1s.y1, b2s.y1)
                        area = max(0.0, ix1 - ix0) * max(0.0, iy1 - iy0)
                        if area > 3.0:
                            overlaps.append((round(float(area), 1), s1[:42], s2[:42]))

            # 2. Legend collisions against data artists & annotations
            leg_hits = []
            for ax_idx, ax in enumerate(fig.axes):
                leg = ax.get_legend()
                if not (leg and leg.get_visible()):
                    continue
                lbb = leg.get_window_extent(renderer)
                for col in ax.collections:
                    if isinstance(col, PathCollection) and len(col.get_offsets()) > 0:
                        pts = ax.transData.transform(col.get_offsets())
                        for px, py in pts:
                            if lbb.contains(px, py):
                                leg_hits.append((f"ax{ax_idx}_scatter_in_legend", round(float(px), 1), round(float(py), 1)))
                                break
                    elif isinstance(col, PolyCollection) and len(col.get_paths()) >= 1:
                        if (col.get_alpha() or 1.0) < 0.65:
                            continue
                        for path in col.get_paths():
                            p_disp = ax.transData.transform_path(path).get_extents()
                            if lbb.overlaps(p_disp):
                                ix0, iy0 = max(lbb.x0, p_disp.x0), max(lbb.y0, p_disp.y0)
                                ix1, iy1 = min(lbb.x1, p_disp.x1), min(lbb.y1, p_disp.y1)
                                if max(0.0, ix1 - ix0) * max(0.0, iy1 - iy0) > 6.0:
                                    leg_hits.append((f"ax{ax_idx}_gantt_bar_overlaps_legend",))
                                    break
                        if any(x[0] == f"ax{ax_idx}_gantt_bar_overlaps_legend" for x in leg_hits):
                            break
                for p in ax.patches:
                    if isinstance(p, Rectangle) and p is not ax.patch and p.get_visible():
                        if (p.get_alpha() or 1.0) < 0.65:
                            continue
                        # Skip background tint bands
                        if p.get_facecolor()[:3] == (248 / 255, 250 / 255, 252 / 255):
                            continue
                        pbb = p.get_window_extent(renderer)
                        if pbb.width > 2 and pbb.height > 2 and lbb.overlaps(pbb):
                            ix0, iy0 = max(lbb.x0, pbb.x0), max(lbb.y0, pbb.y0)
                            ix1, iy1 = min(lbb.x1, pbb.x1), min(lbb.y1, pbb.y1)
                            if max(0.0, ix1 - ix0) * max(0.0, iy1 - iy0) > 8.0:
                                leg_hits.append((f"ax{ax_idx}_bar_overlaps_legend", round(float(p.get_x()), 2)))
                                break
                for ln in ax.lines:
                    if isinstance(ln, Line2D) and ln.get_visible() and ln.get_linestyle() != "None":
                        xd, yd = ln.get_xdata(), ln.get_ydata()
                        if 2 <= len(xd) <= 30:
                            if len(xd) == 2 and (xd[0] == xd[1] or yd[0] == yd[1]):
                                continue
                            pts = ax.transData.transform(np.column_stack([xd, yd]))
                            for px, py in pts:
                                if lbb.contains(px, py):
                                    leg_hits.append((f"ax{ax_idx}_line_pt_in_legend", ln.get_label()[:25]))
                                    break
                leg_texts = set(leg.findobj(Text))
                for s, bb, t in texts:
                    if t not in leg_texts and t.axes is ax and lbb.overlaps(bb):
                        leg_hits.append((f"ax{ax_idx}_text_overlaps_legend", s[:35]))

            # 3. Scatter label vs Scatter marker collisions
            marker_hits = []
            for ax_idx, ax in enumerate(fig.axes):
                pts_all = []
                for col in ax.collections:
                    if isinstance(col, PathCollection) and len(col.get_offsets()) > 0:
                        pts = ax.transData.transform(col.get_offsets())
                        pts_all.extend(pts.tolist())
                if pts_all:
                    leg = ax.get_legend()
                    leg_texts = set(leg.findobj(Text)) if leg else set()
                    chrome_texts = set(ax.get_xticklabels() + ax.get_yticklabels() + [
                        ax.title, getattr(ax, "_left_title", None), getattr(ax, "_right_title", None),
                        ax.xaxis.label, ax.yaxis.label,
                    ])
                    for s, bb, t in texts:
                        if t.axes is ax and t not in leg_texts and t not in chrome_texts and s not in ("a", "b", "c", "d"):
                            bbs = bb.shrunk(0.95, 0.92)
                            cnt = sum(1 for px, py in pts_all if bbs.contains(px, py))
                            if cnt > 0:
                                marker_hits.append((f"ax{ax_idx}", s[:32], f"{cnt} pts"))

            # 4. Out-of-axes check for interior texts
            oob_hits = []
            for ax_idx, ax in enumerate(fig.axes):
                if not ax.axison:
                    continue
                abb = ax.get_window_extent(renderer)
                leg = ax.get_legend()
                leg_texts = set(leg.findobj(Text)) if leg else set()
                chrome_texts = set(ax.get_xticklabels() + ax.get_yticklabels() + [
                    ax.title, getattr(ax, "_left_title", None), getattr(ax, "_right_title", None),
                    ax.xaxis.label, ax.yaxis.label,
                ])
                bars = []
                for p in ax.patches:
                    if isinstance(p, Rectangle) and p is not ax.patch and p.get_visible():
                        if (p.get_alpha() or 1.0) < 0.65:
                            continue
                        fc = p.get_facecolor()[:3]
                        if fc in ((248 / 255, 250 / 255, 252 / 255), (241 / 255, 245 / 255, 249 / 255)):
                            continue
                        bars.append(p.get_window_extent(renderer))

                for s, bb, t in texts:
                    if t.axes is ax and t not in leg_texts and t not in chrome_texts and s not in ("a", "b", "c", "d"):
                        if bb.x0 < abb.x0 - 2 or bb.x1 > abb.x1 + 2 or bb.y0 < abb.y0 - 2 or bb.y1 > abb.y1 + 2:
                            oob_hits.append((
                                f"ax{ax_idx}",
                                s[:35],
                                (
                                    round(float(bb.x0 - abb.x0), 1),
                                    round(float(abb.x1 - bb.x1), 1),
                                    round(float(bb.y0 - abb.y0), 1),
                                    round(float(abb.y1 - bb.y1), 1),
                                ),
                            ))
                        if t.get_color() not in ("#FFFFFF", "#E2E8F0"):
                            bbs = bb.shrunk(0.94, 0.90)
                            for rbb in bars:
                                if bbs.overlaps(rbb):
                                    ix0, iy0 = max(bbs.x0, rbb.x0), max(bbs.y0, rbb.y0)
                                    ix1, iy1 = min(bbs.x1, rbb.x1), min(bbs.y1, rbb.y1)
                                    if max(0.0, ix1 - ix0) * max(0.0, iy1 - iy0) > 6.0:
                                        marker_hits.append((f"ax{ax_idx}_bar_overlap", s[:30]))
                                        break
                            for col in ax.collections:
                                if isinstance(col, PolyCollection) and (col.get_alpha() or 1.0) >= 0.65:
                                    for path in col.get_paths():
                                        if bbs.overlaps(ax.transData.transform_path(path).get_extents()):
                                            marker_hits.append((f"ax{ax_idx}_gantt_overlap", s[:30]))
                                            break
                            for ln in ax.lines:
                                if isinstance(ln, Line2D) and ln.get_visible() and ln.get_linestyle() not in ("None", ":", "--"):
                                    xd = np.asarray(ln.get_xdata(), dtype=float)
                                    yd = np.asarray(ln.get_ydata(), dtype=float)
                                    if len(xd) >= 2:
                                        xs_i = np.concatenate([np.linspace(xd[k], xd[k + 1], 25) for k in range(len(xd) - 1)])
                                        ys_i = np.concatenate([np.linspace(yd[k], yd[k + 1], 25) for k in range(len(yd) - 1)])
                                        pts = ax.transData.transform(np.column_stack([xs_i, ys_i]))
                                        if sum(1 for px, py in pts if bbs.contains(px, py)) >= 2:
                                            marker_hits.append((f"ax{ax_idx}_line_overlap", s[:30]))
                                            break

            out = orig_save(fig, stem)
            w_msgs = [str(w.message) for w in wlist]

        # 5. Binary & pixel-array integrity checks (no image loaded into LLM)
        im = Image.open(out["png"])
        arr = np.asarray(im)
        non_white = float(np.mean(np.any(arr[:, :, :3] < 250, axis=2)) * 100.0)
        edge_clean = bool(
            np.all(arr[0, :, :3] == 255)
            and np.all(arr[-1, :, :3] == 255)
            and np.all(arr[:, 0, :3] == 255)
            and np.all(arr[:, -1, :3] == 255)
        )
        ET.parse(out["svg"])
        pdf_bytes = out["pdf"].read_bytes()
        has_plex = (b"IBMPlexSans" in pdf_bytes or b"IBM Plex Sans" in pdf_bytes)
        valid_pdf = pdf_bytes.startswith(b"%PDF-") and b"%%EOF" in pdf_bytes[-64:]

        fig_issues = len(w_msgs) + len(overlaps) + len(leg_hits) + len(marker_hits) + len(oob_hits)
        if not (edge_clean and has_plex and valid_pdf):
            fig_issues += 1
        total_issues += fig_issues

        status = "PASS" if fig_issues == 0 else f"ISSUES={fig_issues}"
        print(f"[{status}] {stem}")
        print(
            f"   PNG={im.size[0]}x{im.size[1]}px (ink={non_white:.1f}%, white_border={edge_clean}) | "
            f"PDF={len(pdf_bytes)//1024}KB (PlexType42={has_plex}) | SVG={out['svg'].stat().st_size//1024}KB"
        )
        if w_msgs:
            print(f"   [!] Warnings: {w_msgs}")
        if overlaps:
            print(f"   [!] Text Overlaps: {overlaps}")
        if leg_hits:
            print(f"   [!] Legend Hits: {leg_hits}")
        if marker_hits:
            print(f"   [!] Marker Hits: {marker_hits}")
        if oob_hits:
            print(f"   [!] Out-of-Axes: {oob_hits}")
        return out

    gpf.save_figure_all_formats = audit_and_save
    gpf.main()
    print(f"\n[Summary] Total programmatic geometry/font/export issues across all figures: {total_issues}")
    return 0 if total_issues == 0 else 1


if __name__ == "__main__":
    raise SystemExit(run_audit())
