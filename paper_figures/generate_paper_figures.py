#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate 7 publication-grade figures (PDF + PNG + SVG) for the ParaGUI / CoDesk paper."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import statistics
import sys
from typing import Any

import matplotlib.gridspec as gridspec
from matplotlib.lines import Line2D
import matplotlib.patches as mpatches
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
import matplotlib.pyplot as plt
import numpy as np

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from paper_style_and_data import (  # noqa: E402
    BATCH_SHORT_EN,
    MECH_EN,
    PALETTE,
    bootstrap_ci,
    despine,
    export_summary_tables,
    load_all_paper_data,
    panel_tag,
    save_figure_all_formats,
    setup_publication_style,
)


# ===========================================================================
# FIGURE 1: Benchmark Curation Funnel, Multi-Axis Taxonomy & Mechanism Cliff
# ===========================================================================
def build_fig1_curation_and_taxonomy(data: dict[str, Any]) -> dict[str, Path]:
    cur23 = data["cur23"]
    fig = plt.figure(figsize=(16.0, 5.0))
    gs = gridspec.GridSpec(1, 3, width_ratios=[1.18, 1.02, 1.28], wspace=0.40)

    # -----------------------------------------------------------------------
    # Panel a: Multi-Stage Benchmark Engineering & Audit Funnel
    # -----------------------------------------------------------------------
    ax_a = fig.add_subplot(gs[0, 0])
    ax_a.set_xlim(0, 100)
    ax_a.set_ylim(0, 100)
    ax_a.axis("off")
    panel_tag(ax_a, "a", x=-0.03, y=1.03)
    ax_a.set_title(
        "Benchmark Engineering & Audit Funnel",
        loc="left", pad=10, fontsize=11, fontweight="bold", color=PALETTE["ink"],
    )

    stages = [
        (84, "84 Engineered Candidates", "EC-v1 (5) · RBS v1–v3 (17) · AW-v1 (22) · NF-v1/v2 (40)", "#E2E8F0", PALETTE["ink"], 82.5, 95.5, 47.5),
        (69, "69 Real-Software 5-Gate Validated", "15 toy mockups cut · 100% pass Gates 1–5 & UID/X11 seal", "#DBEAFE", PALETTE["astra_dark"], 62.5, 75.5, 44.5),
        (23, "23 Selected Dual-Model Suite", "92 episodes · 184 traces · 595 checks · 7 fixes (τ = 1.0)", "#C7D2FE", "#1E1B4B", 42.5, 55.5, 41.0),
        (15, "15 Non-Saturated Core Subset", "Filters 8 ceiling-saturated (1.0→1.0) tasks; sharpens Δ", "#FFEDD5", PALETTE["sol_dark"], 22.5, 35.5, 37.5),
    ]

    for _, title, sub, fill, txt_col, y0, y1, half_w in stages:
        box = FancyBboxPatch(
            (50 - half_w, y0), 2 * half_w, y1 - y0,
            boxstyle="round,pad=0.5,rounding_size=2.2",
            facecolor=fill, edgecolor=PALETTE["spine"], linewidth=0.9,
        )
        ax_a.add_patch(box)
        ax_a.text(
            50, (y0 + y1) / 2 + 2.1, title,
            ha="center", va="center", fontsize=8.9, fontweight="bold", color=txt_col,
        )
        ax_a.text(
            50, (y0 + y1) / 2 - 2.5, sub,
            ha="center", va="center", fontsize=6.95, color=PALETTE["sub"],
        )

    for y_top, y_bot in [(81.6, 76.4), (61.6, 56.4), (41.6, 36.4)]:
        arr = FancyArrowPatch(
            (50, y_top), (50, y_bot),
            arrowstyle="-|>,head_length=4.5,head_width=3.2",
            lw=1.2, color=PALETTE["muted"],
        )
        ax_a.add_patch(arr)

    stress_box = FancyBboxPatch(
        (2.5, 2.8), 95.0, 13.5,
        boxstyle="round,pad=0.4,rounding_size=2.0",
        facecolor=PALETTE["conc_light"], edgecolor=PALETTE["conc"], linewidth=0.95, linestyle="--",
    )
    ax_a.add_patch(stress_box)
    ax_a.text(
        50, 11.8, "+ 8 Stress Companion Cases (Mourn-Case CONC-01..08)",
        ha="center", va="center", fontsize=8.1, fontweight="bold", color=PALETTE["conc"],
    )
    ax_a.text(
        50, 6.8, "Shared-Only · Read-only guest_cli + pixel GUI MCP · 1,073 screenshots",
        ha="center", va="center", fontsize=6.95, color=PALETTE["sub"],
    )

    # -----------------------------------------------------------------------
    # Panel b: Mechanism x Domain Coverage Heatmap
    # -----------------------------------------------------------------------
    ax_b = fig.add_subplot(gs[0, 1])
    panel_tag(ax_b, "b", x=-0.22, y=1.03)
    ax_b.set_title(
        "Mechanism × Domain Matrix (n = 23)",
        loc="left", pad=10, fontsize=11, fontweight="bold", color=PALETTE["ink"],
    )

    mech_order = [
        "office_uno",
        "qt_x11_input",
        "cad_3d_media",
        "kernel_gis_schedule",
        "browser_viewport",
    ]
    dom_order = [
        "hardware_research_media",
        "finance_enterprise",
        "aero_rail_energy",
        "medical_bio",
    ]
    dom_short = ["Eng./Media", "Finance/Ops", "Aero/Grid", "Clinical/Bio"]
    mech_short = [
        "Office / UNO (6)",
        "Qt5 / XKB / X11 (5)",
        "CAD / 3D / NLE (5)",
        "Kernel / GIS (4)",
        "Browser / Web (3)",
    ]

    mat = np.zeros((len(mech_order), len(dom_order)), dtype=int)
    mat_core = np.zeros((len(mech_order), len(dom_order)), dtype=int)
    for c in cur23:
        mi = mech_order.index(c["mechanism"])
        di = dom_order.index(c["domain_cat"])
        mat[mi, di] += 1
        if c["is_core_15"]:
            mat_core[mi, di] += 1

    ax_b.imshow(mat, cmap=plt.cm.Blues, vmin=0, vmax=4.2, aspect="auto")
    for i in range(len(mech_order)):
        for j in range(len(dom_order)):
            v = mat[i, j]
            vc = mat_core[i, j]
            if v > 0:
                tc = "#FFFFFF" if v >= 3 else PALETTE["ink"]
                ax_b.text(
                    j, i - 0.09, f"{v}",
                    ha="center", va="center", fontsize=10.5, fontweight="bold", color=tc,
                )
                ax_b.text(
                    j, i + 0.24, f"({vc} core)",
                    ha="center", va="center", fontsize=6.9,
                    color="#E2E8F0" if v >= 3 else PALETTE["sub"],
                )
            else:
                ax_b.text(j, i, "·", ha="center", va="center", fontsize=11, color="#94A3B8")

    ax_b.set_xticks(range(len(dom_order)))
    ax_b.set_xticklabels(dom_short, rotation=22, ha="right", fontsize=8.2)
    ax_b.set_yticks(range(len(mech_order)))
    ax_b.set_yticklabels(mech_short, fontsize=8.2)
    ax_b.set_xticks(np.arange(-0.5, len(dom_order), 1), minor=True)
    ax_b.set_yticks(np.arange(-0.5, len(mech_order), 1), minor=True)
    ax_b.grid(which="minor", color="#FFFFFF", linestyle="-", linewidth=1.8)
    ax_b.tick_params(which="minor", bottom=False, left=False)
    ax_b.set_xlabel(
        "14+ real Linux engines (Calc/Writer, Chromium,\nBlender, FreeCAD, QGIS, Qt5, GIMP, Inkscape)",
        fontsize=7.6, color=PALETTE["sub"], labelpad=6,
    )

    # -----------------------------------------------------------------------
    # Panel c: Mechanism Vulnerability (Strict Pass Rate Iso -> Shared)
    # -----------------------------------------------------------------------
    ax_c = fig.add_subplot(gs[0, 2])
    panel_tag(ax_c, "c", x=-0.16, y=1.03)
    ax_c.set_title(
        "Strict Pass Cliff by Contention Mechanism",
        loc="left", pad=10, fontsize=11, fontweight="bold", color=PALETTE["ink"],
    )

    mech_plot_order = [
        "qt_x11_input",
        "office_uno",
        "cad_3d_media",
        "kernel_gis_schedule",
        "browser_viewport",
    ]
    y_pos = np.arange(len(mech_plot_order))[::-1]
    ax_c.grid(axis="x", color=PALETTE["grid"], lw=0.7, zorder=0)

    for idx, mech in enumerate(mech_plot_order):
        y = y_pos[idx]
        sub = [c for c in cur23 if c["mechanism"] == mech]
        n_m = len(sub)
        sol_i = sum(1 for c in sub if c["sol"]["baseline"]["joint_pass"]) / n_m * 100
        sol_s = sum(1 for c in sub if c["sol"]["shared"]["joint_pass"]) / n_m * 100
        ast_i = sum(1 for c in sub if c["astra"]["baseline"]["joint_pass"]) / n_m * 100
        ast_s = sum(1 for c in sub if c["astra"]["shared"]["joint_pass"]) / n_m * 100

        ya = y + 0.16
        ax_c.plot([ast_i, ast_s], [ya, ya], color=PALETTE["astra"], lw=2.2, zorder=3)
        if abs(ast_s - ast_i) > 1.5:
            ax_c.annotate(
                "", xy=(ast_s, ya), xytext=(ast_i, ya),
                arrowprops=dict(arrowstyle="-|>,head_length=0.45,head_width=0.25", color=PALETTE["astra"], lw=1.8),
            )
        ax_c.scatter([ast_i], [ya], s=52, facecolor="#FFFFFF", edgecolor=PALETTE["astra"], lw=1.7, zorder=4)
        ax_c.scatter([ast_s], [ya], s=58, facecolor=PALETTE["astra"], edgecolor="#FFFFFF", lw=0.8, zorder=5)

        ys = y - 0.16
        ax_c.plot([sol_i, sol_s], [ys, ys], color=PALETTE["sol"], lw=2.2, zorder=3)
        if abs(sol_s - sol_i) > 1.5:
            ax_c.annotate(
                "", xy=(sol_s, ys), xytext=(sol_i, ys),
                arrowprops=dict(arrowstyle="-|>,head_length=0.45,head_width=0.25", color=PALETTE["sol"], lw=1.8),
            )
        ax_c.scatter([sol_i], [ys], s=52, facecolor="#FFFFFF", edgecolor=PALETTE["sol"], lw=1.7, zorder=4)
        ax_c.scatter([sol_s], [ys], s=58, facecolor=PALETTE["sol"], edgecolor="#FFFFFF", lw=0.8, zorder=5)

        if mech == "qt_x11_input":
            ax_c.text(ast_s - 3.2, ya, "−60 pp", ha="right", va="center", fontsize=7.6, fontweight="bold", color=PALETTE["astra"])
            ax_c.text(sol_s - 3.2, ys, "−60 pp", ha="right", va="center", fontsize=7.6, fontweight="bold", color=PALETTE["sol"])
        elif mech == "office_uno":
            ax_c.text(sol_s - 3.2, ys, "−33 pp", ha="right", va="center", fontsize=7.6, fontweight="bold", color=PALETTE["sol"])
            ax_c.text(ast_s + 3.2, ya, "0 pp (resilient)", ha="left", va="center", fontsize=7.3, color=PALETTE["astra"])
        elif mech == "cad_3d_media":
            ax_c.text(sol_s - 3.2, ys, "−20 pp", ha="right", va="center", fontsize=7.5, fontweight="bold", color=PALETTE["sol"])
            ax_c.text(ast_s + 3.2, ya, "0 pp", ha="left", va="center", fontsize=7.3, color=PALETTE["astra"])
        elif mech == "kernel_gis_schedule":
            ax_c.text(max(ast_i, ast_s) + 3.2, ya, "+25 pp", ha="left", va="center", fontsize=7.5, fontweight="bold", color=PALETTE["pos"])
            ax_c.text(max(sol_i, sol_s) + 3.2, ys, "+25 pp", ha="left", va="center", fontsize=7.5, fontweight="bold", color=PALETTE["pos"])

    ax_c.set_yticks(y_pos)
    ax_c.set_yticklabels([MECH_EN[m] for m in mech_plot_order], fontsize=8.1)
    ax_c.set_xlim(-2, 115)
    ax_c.set_xticks([0, 25, 50, 75, 100])
    ax_c.set_xticklabels(["0%", "25%", "50%", "75%", "100%"])
    ax_c.set_xlabel("Strict Zero-Error Joint Pass Rate (τ = 1.0)", fontsize=9.2)
    despine(ax_c)

    legend_elems = [
        Line2D([0], [0], marker="o", color="none", markerfacecolor="#FFFFFF", markeredgecolor=PALETTE["ink"], markeredgewidth=1.6, markersize=6.5, label="Isolated (Solo)"),
        Line2D([0], [0], marker="o", color="none", markerfacecolor=PALETTE["ink"], markeredgecolor="#FFFFFF", markersize=7.0, label="Shared (Concurrent)"),
        Line2D([0], [0], color=PALETTE["astra"], lw=2.2, label="GPT-6-Astra"),
        Line2D([0], [0], color=PALETTE["sol"], lw=2.2, label="GPT-6.1-Sol"),
    ]
    ax_c.legend(handles=legend_elems, loc="lower left", fontsize=7.3, ncol=2, columnspacing=0.8, handletextpad=0.4)

    return save_figure_all_formats(fig, "fig1_benchmark_curation_and_taxonomy")


# ===========================================================================
# FIGURE 2: Main Contention Gap, Pass-Threshold Sensitivity & Actor Asymmetry
# ===========================================================================
def build_fig2_degradation_and_threshold(data: dict[str, Any]) -> dict[str, Path]:
    cur23 = data["cur23"]
    fig = plt.figure(figsize=(15.8, 5.05))
    gs = gridspec.GridSpec(1, 3, width_ratios=[1.25, 1.13, 1.04], wspace=0.30)

    # -----------------------------------------------------------------------
    # Panel a: Equal Isolated Baselines Diverge Sharply Under Shared Desktops
    # -----------------------------------------------------------------------
    ax_a = fig.add_subplot(gs[0, 0])
    panel_tag(ax_a, "a", x=-0.12, y=1.03)
    ax_a.set_title(
        "Equal Solo Baselines Diverge in Shared Mode",
        loc="left", pad=10, fontsize=11, fontweight="bold", color=PALETTE["ink"],
    )
    ax_a.grid(axis="y", color=PALETTE["grid"], lw=0.7, zorder=0)

    c15 = [c for c in cur23 if c["is_core_15"]]
    groups = [("All-23 Selected\n(n = 23)", cur23, 0.0), ("Core-15 Non-Saturated\n(n = 15)", c15, 1.38)]

    bar_w = 0.22
    offsets = [-1.5 * bar_w - 0.02, -0.5 * bar_w - 0.02, 0.5 * bar_w + 0.02, 1.5 * bar_w + 0.02]
    specs = [
        ("sol", "baseline", "Sol · Isolated", PALETTE["sol_light"], PALETTE["sol"], "//"),
        ("sol", "shared", "Sol · Shared", PALETTE["sol"], PALETTE["sol_dark"], ""),
        ("astra", "baseline", "Astra · Isolated", PALETTE["astra_light"], PALETTE["astra"], "//"),
        ("astra", "shared", "Astra · Shared", PALETTE["astra"], PALETTE["astra_dark"], ""),
    ]

    for g_idx, (_, subset, gx) in enumerate(groups):
        n_s = len(subset)
        for s_idx, (m_key, md_key, lbl, fc, ec, hatch) in enumerate(specs):
            pass_pct = sum(1 for c in subset if c[m_key][md_key]["joint_pass"]) / n_s * 100.0
            mean_sc, lo_sc, hi_sc = bootstrap_ci([c[m_key][md_key]["mean_score"] * 100.0 for c in subset])
            xpos = gx + offsets[s_idx]
            ax_a.bar(
                xpos, pass_pct, width=bar_w,
                facecolor=fc, edgecolor=ec, linewidth=1.2, hatch=hatch,
                label=lbl if g_idx == 0 else None, zorder=3,
            )
            ax_a.errorbar(
                [xpos], [mean_sc], yerr=[[mean_sc - lo_sc], [hi_sc - mean_sc]],
                fmt="D", markersize=4.6, color=PALETTE["ink"], ecolor=PALETTE["ink"],
                elinewidth=1.0, capsize=2.3, zorder=5,
                label="Mean Score (95% CI)" if (g_idx == 0 and s_idx == 0) else None,
            )
            ax_a.text(
                xpos, pass_pct + 1.8, f"{pass_pct:.1f}%",
                ha="center", va="bottom", fontsize=7.4, fontweight="bold",
                color=PALETTE["ink"] if md_key == "baseline" else ec,
            )

    # Clean non-overlapping callouts above the Core-15 bars
    ax_a.annotate(
        "Sol Δ = −33.3 pp\n(p = 0.039*)",
        xy=(1.38 + offsets[1], 32.5), xytext=(0.91, 69.5),
        fontsize=7.2, fontweight="bold", color=PALETTE["sol_dark"], ha="center",
        bbox=dict(boxstyle="round,pad=0.25", facecolor="#FFF7ED", edgecolor=PALETTE["sol"], lw=0.75),
        arrowprops=dict(arrowstyle="->", color=PALETTE["sol"], lw=1.05, connectionstyle="arc3,rad=0.14"),
        zorder=6,
    )
    ax_a.annotate(
        "+20.0 pp Astra\nresilience lead",
        xy=(1.38 + offsets[3], 52.5), xytext=(1.70, 71.0),
        fontsize=7.2, fontweight="bold", color=PALETTE["astra_dark"], ha="center",
        bbox=dict(boxstyle="round,pad=0.25", facecolor=PALETTE["astra_light"], edgecolor=PALETTE["astra"], lw=0.75),
        arrowprops=dict(arrowstyle="->", color=PALETTE["astra"], lw=1.05),
        zorder=6,
    )

    ax_a.set_xticks([g[2] for g in groups])
    ax_a.set_xticklabels([g[0] for g in groups], fontsize=8.8, fontweight="medium")
    ax_a.set_ylim(0, 124)
    ax_a.set_yticks([0, 20, 40, 60, 80, 100])
    ax_a.set_ylabel("Strict Pass Rate (%)  &  Mean Score × 100", fontsize=9.2)
    despine(ax_a)
    ax_a.legend(loc="upper center", ncol=3, fontsize=6.9, columnspacing=0.7, handletextpad=0.35, framealpha=0.96)

    # -----------------------------------------------------------------------
    # Panel b: Pass-Threshold Sensitivity Curve (Why tau = 1.0 Matters)
    # -----------------------------------------------------------------------
    ax_b = fig.add_subplot(gs[0, 1])
    panel_tag(ax_b, "b", x=-0.13, y=1.03)
    ax_b.set_title(
        "Lenient Thresholds Mask Shared Failures",
        loc="left", pad=10, fontsize=11, fontweight="bold", color=PALETTE["ink"],
    )
    ax_b.grid(True, color=PALETTE["grid"], lw=0.65, zorder=0)

    taus = np.linspace(0.50, 1.00, 101)
    curves = {
        ("astra", "baseline"): ("GPT-6-Astra · Isolated", PALETTE["astra"], "--", 1.8),
        ("astra", "shared"): ("GPT-6-Astra · Shared", PALETTE["astra"], "-", 2.4),
        ("sol", "baseline"): ("GPT-6.1-Sol · Isolated", PALETTE["sol"], "--", 1.8),
        ("sol", "shared"): ("GPT-6.1-Sol · Shared", PALETTE["sol"], "-", 2.4),
    }

    ax_b.axvspan(0.78, 0.88, color="#FEF3C7", alpha=0.55, zorder=1)
    ax_b.text(
        0.83, 32.5,
        r"Lenient $\tau \in [0.78, 0.88]$" + "\nmasks UNO split-brain\n& lost redline edits",
        ha="center", va="bottom", fontsize=7.4, color="#92400E",
        bbox=dict(boxstyle="round,pad=0.3", facecolor="#FFFBEB", edgecolor="#F59E0B", lw=0.7),
    )

    for (m_key, md_key), (lbl, col, ls, lw) in curves.items():
        ys = []
        for t in taus:
            cnt = 0
            for c in cur23:
                d = c[m_key][md_key]
                if t >= 0.9999:
                    ok = bool(d["joint_pass"])
                else:
                    ok = (d["score_a"] >= t and d["score_b"] >= t and d["mean_score"] >= t)
                if ok:
                    cnt += 1
            ys.append(cnt / len(cur23) * 100.0)
        ax_b.plot(taus, ys, label=lbl, color=col, linestyle=ls, linewidth=lw, zorder=4)
        ax_b.scatter([1.0], [ys[-1]], s=42, color=col, zorder=5)

    ax_b.axvline(1.0, color=PALETTE["ink"], lw=1.1, ls=":", zorder=3)
    ax_b.text(0.992, 98.5, "Strict τ = 1.0\n(Zero-Error)", ha="right", va="top", fontsize=7.5, fontweight="bold", color=PALETTE["ink"])

    ax_b.set_xlim(0.49, 1.025)
    ax_b.set_ylim(28, 105)
    ax_b.set_xlabel("Grading Pass Threshold  τ  (min role & mean score)", fontsize=9.2)
    ax_b.set_ylabel("Apparent Joint Pass Rate (%)", fontsize=9.2)
    despine(ax_b)
    ax_b.legend(loc="lower left", fontsize=7.3)

    # -----------------------------------------------------------------------
    # Panel c: Intra-Episode Actor Asymmetry (Victim vs. Survivor Collapse)
    # -----------------------------------------------------------------------
    ax_c = fig.add_subplot(gs[0, 2])
    panel_tag(ax_c, "c", x=-0.15, y=1.03)
    ax_c.set_title(
        "Asymmetric One-Sided Peer Clobbering",
        loc="left", pad=10, fontsize=11, fontweight="bold", color=PALETTE["ink"],
    )
    ax_c.grid(True, color=PALETTE["grid"], lw=0.65, zorder=0)

    ax_c.plot([0.38, 1.03], [0.38, 1.03], ls="--", lw=1.0, color=PALETTE["spine"], zorder=2)
    ax_c.fill_between([0.38, 1.04], [-0.05, -0.05], [0.38, 1.04], color="#FFF1F2", alpha=0.45, zorder=1)
    ax_c.text(
        0.65, 0.20,
        "One-Sided Victim Zone\n" + r"$(s_{\min} \ll s_{\max})$",
        ha="center", va="center", fontsize=7.7, color=PALETTE["conc"], fontweight="medium",
    )

    rng = np.random.default_rng(7)
    for m_key, col, marker, name in [
        ("astra", PALETTE["astra"], "o", "GPT-6-Astra (Shared)"),
        ("sol", PALETTE["sol"], "s", "GPT-6.1-Sol (Shared)"),
    ]:
        xs, ys = [], []
        for c in cur23:
            sa = float(c[m_key]["shared"]["score_a"])
            sb = float(c[m_key]["shared"]["score_b"])
            hi, lo = max(sa, sb), min(sa, sb)
            if hi == 1.0 and lo == 1.0:
                hi += rng.uniform(-0.013, 0.013)
                lo += rng.uniform(-0.013, 0.013)
            xs.append(hi)
            ys.append(lo)
        ax_c.scatter(xs, ys, s=44, marker=marker, facecolor=col, edgecolor="#FFFFFF", lw=0.7, alpha=0.88, label=name, zorder=4)

    # Hand-placed non-overlapping annotations for key asymmetric episodes
    manual_labels = [
        (0.982, 0.815, "RBS3-04", PALETTE["astra"], "right"),
        (0.982, 0.748, "NF2-13", PALETTE["astra"], "right"),
        (0.892, 0.706, "NF-01", PALETTE["astra"], "right"),
        (0.904, 0.646, "NF2-11", PALETTE["sol"], "right"),
        (0.862, 0.586, "NF2-05", PALETTE["astra"], "right"),
        (0.860, 0.514, "NF-11", PALETTE["sol"], "right"),
        (0.982, 0.548, "AW-15", PALETTE["sol"], "right"),
        (0.982, 0.430, "RBS3-01", PALETTE["sol"], "right"),
        (0.978, 0.032, "EC-01 & EC-03", PALETTE["ink"], "right"),
    ]
    for lx, ly, txt, col, ha in manual_labels:
        ax_c.text(lx, ly, txt, ha=ha, va="center", fontsize=6.9, fontweight="semibold", color=col, zorder=6)

    ax_c.text(
        0.04, 0.96,
        "Mean |Score_A − Score_B|:\n"
        "• Astra: 0.035 (Iso) → 0.095 (Shr)\n"
        "• Sol:   0.110 (Iso) → 0.172 (Shr)\n"
        "  (10/23 Sol episodes asymmetric)",
        transform=ax_c.transAxes, va="top", ha="left", fontsize=7.2, color=PALETTE["ink"],
        bbox=dict(boxstyle="round,pad=0.34", facecolor="#FFFFFF", edgecolor="#CBD5E1", lw=0.8),
    )

    ax_c.set_xlim(0.38, 1.05)
    ax_c.set_ylim(-0.05, 1.06)
    ax_c.set_xlabel(r"Higher-Scoring Actor  $\max(s_A, s_B)$", fontsize=9.0)
    ax_c.set_ylabel(r"Lower-Scoring Actor  $\min(s_A, s_B)$", fontsize=9.0)
    despine(ax_c)
    ax_c.legend(loc="lower left", fontsize=7.2)

    return save_figure_all_formats(fig, "fig2_main_degradation_and_threshold_cliff")


# ===========================================================================
# FIGURE 3: Full 23-Case Paired Landscape + Aligned Telemetry Matrix
# ===========================================================================
def build_fig3_case_landscape_matrix(data: dict[str, Any]) -> dict[str, Path]:
    cur23 = list(data["cur23"])
    ep_map = data["episodes_by_case_mm"]

    cur23.sort(key=lambda c: (
        0 if c["is_core_15"] else 1,
        min(c["sol"]["delta"], c["astra"]["delta"]),
        c["sol"]["shared"]["mean_score"] + c["astra"]["shared"]["mean_score"],
    ))

    fig = plt.figure(figsize=(16.0, 8.8))
    gs = gridspec.GridSpec(1, 3, width_ratios=[1.85, 0.78, 0.78], wspace=0.14)

    n_cases = len(cur23)
    y_rows = np.arange(n_cases)[::-1]

    # -----------------------------------------------------------------------
    # Panel a: Paired Isolated -> Shared Dumbbell / Arrow Landscape
    # -----------------------------------------------------------------------
    ax_a = fig.add_subplot(gs[0, 0])
    panel_tag(ax_a, "a", x=-0.22, y=1.02)
    ax_a.set_title(
        "Per-Case Score Shift: Isolated Baseline (open) → Shared Concurrent Desktop (solid)",
        loc="left", pad=10, fontsize=10.6, fontweight="bold", color=PALETTE["ink"],
    )

    core_count = sum(1 for c in cur23 if c["is_core_15"])
    sep_y = y_rows[core_count - 1] - 0.5
    for idx, y in enumerate(y_rows):
        if idx % 2 == 0:
            ax_a.axhspan(y - 0.46, y + 0.46, color="#F1F5F9", alpha=0.55, zorder=0)
    ax_a.axhline(sep_y, color=PALETTE["ink"], lw=1.1, ls="--", zorder=3)
    ax_a.text(
        0.44, sep_y + 0.14, "Core-15 Non-Saturated Subset (15 cases above line)",
        fontsize=7.4, fontweight="bold", color=PALETTE["ink"], va="bottom",
        bbox=dict(boxstyle="round,pad=0.15", facecolor="#FFFFFF", edgecolor="none", alpha=0.88),
        zorder=4,
    )
    ax_a.text(
        0.44, sep_y - 0.16, "Ceiling-Saturated Subset (8 cases below, 1.0 → 1.0; hidden overhead remains)",
        fontsize=7.2, color=PALETTE["sub"], va="top",
        bbox=dict(boxstyle="round,pad=0.15", facecolor="#FFFFFF", edgecolor="none", alpha=0.88),
        zorder=4,
    )

    ax_a.grid(axis="x", color=PALETTE["grid"], lw=0.65, zorder=1)

    y_labels = []
    for idx, c in enumerate(cur23):
        y = y_rows[idx]
        cid = c["id"]
        dag = r"$^\dagger$" if c["has_judge_fix"] else ""
        b_short = BATCH_SHORT_EN.get(c["batch"], c["batch_short"])
        y_labels.append(f"{cid}{dag}  [{b_short}]")

        for m_key, col, dy in [("astra", PALETTE["astra"], +0.15), ("sol", PALETTE["sol"], -0.15)]:
            bi = float(c[m_key]["baseline"]["mean_score"])
            sh = float(c[m_key]["shared"]["mean_score"])
            sp = bool(c[m_key]["shared"]["joint_pass"])
            ym = y + dy

            ax_a.plot([bi, sh], [ym, ym], color=col, lw=1.8, zorder=3)
            if abs(sh - bi) >= 0.025:
                ax_a.annotate(
                    "", xy=(sh, ym), xytext=(bi, ym),
                    arrowprops=dict(arrowstyle="-|>,head_length=0.38,head_width=0.22", color=col, lw=1.5),
                )
            ax_a.scatter([bi], [ym], s=34, facecolor="#FFFFFF", edgecolor=col, lw=1.4, zorder=4)
            marker_sh = "o" if sp else "X"
            ax_a.scatter([sh], [ym], s=42 if sp else 46, marker=marker_sh, facecolor=col, edgecolor="#FFFFFF", lw=0.6, zorder=5)

            if sh - bi <= -0.055:
                ax_a.text(
                    min(bi, sh) - 0.008, ym, f"{sh - bi:+.2f}",
                    ha="right", va="center", fontsize=6.8, fontweight="bold", color=col,
                )
            elif sh - bi >= 0.055:
                ax_a.text(
                    max(bi, sh) + 0.008, ym, f"{sh - bi:+.2f}",
                    ha="left", va="center", fontsize=6.8, fontweight="bold", color=PALETTE["pos"],
                )

    ax_a.set_yticks(y_rows)
    ax_a.set_yticklabels(y_labels, fontsize=8.0, fontweight="medium")
    ax_a.set_ylim(-0.7, n_cases - 0.3)
    ax_a.set_xlim(0.42, 1.065)
    ax_a.set_xticks([0.5, 0.6, 0.7, 0.8, 0.9, 1.0])
    ax_a.set_xlabel(r"Episode Mean Score  ($^\dagger$ = audited Oracle false-negative fix;  × marker = failed strict τ = 1.0)", fontsize=8.6)
    despine(ax_a)

    leg_a = [
        Line2D([0], [0], marker="o", color="none", markerfacecolor="#FFFFFF", markeredgecolor=PALETTE["ink"], markeredgewidth=1.4, markersize=6, label="Isolated Baseline"),
        Line2D([0], [0], marker="o", color="none", markerfacecolor=PALETTE["ink"], markersize=6.5, label="Shared PASS (τ=1.0)"),
        Line2D([0], [0], marker="X", color="none", markerfacecolor=PALETTE["ink"], markersize=6.8, label="Shared FAIL (τ=1.0)"),
        Line2D([0], [0], color=PALETTE["astra"], lw=2.0, label="GPT-6-Astra"),
        Line2D([0], [0], color=PALETTE["sol"], lw=2.0, label="GPT-6.1-Sol"),
    ]
    ax_a.legend(handles=leg_a, loc="lower left", fontsize=7.2, ncol=2, framealpha=0.95)

    # -----------------------------------------------------------------------
    # Panel b: Physical Contention Intensity (Focus Flips & Misrouted Keys)
    # -----------------------------------------------------------------------
    ax_b = fig.add_subplot(gs[0, 1], sharey=ax_a)
    panel_tag(ax_b, "b", x=-0.06, y=1.02)
    ax_b.set_title(
        "Physical Collisions\n(Focus Flips & Miskeys)",
        loc="left", pad=8, fontsize=9.8, fontweight="bold", color=PALETTE["ink"],
    )
    ax_b.axhline(sep_y, color=PALETTE["ink"], lw=1.1, ls="--", zorder=3)
    ax_b.grid(axis="x", color=PALETTE["grid"], lw=0.65, zorder=1)

    for idx, c in enumerate(cur23):
        y = y_rows[idx]
        if idx % 2 == 0:
            ax_b.axhspan(y - 0.46, y + 0.46, color="#F1F5F9", alpha=0.55, zorder=0)
        cid = c["id"]
        cts = (ep_map[(cid, "gpt-6.1-sol", "shared")].get("contention_telemetry") or {})
        cta = (ep_map[(cid, "gpt-6-astra", "shared")].get("contention_telemetry") or {})
        if not cts and not cta:
            ax_b.text(35, y, "Legacy EC trace", ha="center", va="center", fontsize=6.8, style="italic", color=PALETTE["muted"])
            continue
        fa = cta.get("focus_flips") or 0
        fs = cts.get("focus_flips") or 0
        ma = cta.get("misrouted_keystrokes") or 0
        ms = cts.get("misrouted_keystrokes") or 0

        ax_b.barh(y + 0.16, fa, height=0.26, color=PALETTE["astra_mid"], alpha=0.85, zorder=3)
        ax_b.barh(y - 0.16, fs, height=0.26, color=PALETTE["sol_mid"], alpha=0.85, zorder=3)
        if ma > 0:
            ax_b.scatter([fa + 2.4], [y + 0.16], s=14 + ma * 1.3, color=PALETTE["conc"], zorder=5)
            if ma >= 14:
                ax_b.text(fa + 5.2, y + 0.16, f"{ma} keys", va="center", fontsize=6.4, fontweight="bold", color=PALETTE["conc"])
        if ms > 0:
            ax_b.scatter([fs + 2.4], [y - 0.16], s=14 + ms * 1.3, color=PALETTE["conc"], zorder=5)
            if ms >= 14:
                ax_b.text(fs + 5.2, y - 0.16, f"{ms} keys", va="center", fontsize=6.4, fontweight="bold", color=PALETTE["conc"])

    plt.setp(ax_b.get_yticklabels(), visible=False)
    ax_b.tick_params(axis="y", length=0)
    ax_b.set_xlim(0, 78)
    ax_b.set_xlabel("Focus Flips (bars) · Miskeys (red dots)", fontsize=8.2)
    despine(ax_b)

    # -----------------------------------------------------------------------
    # Panel c: Self-Healing Overhead Tax (Shared / Isolated Input Token Ratio)
    # -----------------------------------------------------------------------
    ax_c = fig.add_subplot(gs[0, 2], sharey=ax_a)
    panel_tag(ax_c, "c", x=-0.06, y=1.02)
    ax_c.set_title(
        "Self-Healing Overhead\n(Shared / Iso Tokens)",
        loc="left", pad=8, fontsize=9.8, fontweight="bold", color=PALETTE["ink"],
    )
    ax_c.axhline(sep_y, color=PALETTE["ink"], lw=1.1, ls="--", zorder=3)
    ax_c.axvline(1.0, color=PALETTE["ink"], lw=0.9, ls=":", zorder=2)
    ax_c.grid(axis="x", color=PALETTE["grid"], lw=0.65, zorder=1)

    for idx, c in enumerate(cur23):
        y = y_rows[idx]
        if idx % 2 == 0:
            ax_c.axhspan(y - 0.46, y + 0.46, color="#F1F5F9", alpha=0.55, zorder=0)
        cid = c["id"]
        for m_full, col, dy in [
            ("gpt-6-astra", PALETTE["astra"], +0.16),
            ("gpt-6.1-sol", PALETTE["sol"], -0.16),
        ]:
            ti = ep_map[(cid, m_full, "isolated")].get("input_tokens_total")
            ts = ep_map[(cid, m_full, "shared")].get("input_tokens_total")
            wi = ep_map[(cid, m_full, "isolated")].get("wall_seconds")
            ws = ep_map[(cid, m_full, "shared")].get("wall_seconds")
            if ti and ts and ti > 0:
                ratio = ts / ti
                is_wall_fallback = False
            elif wi and ws and wi > 0:
                ratio = ws / wi
                is_wall_fallback = True
            else:
                continue
            ax_c.plot([1.0, ratio], [y + dy, y + dy], color=col, lw=1.7, ls=":" if is_wall_fallback else "-", zorder=3)
            ax_c.scatter([ratio], [y + dy], s=28, color=col, zorder=4)
            if ratio >= 2.05:
                ax_c.text(ratio + 0.07, y + dy, f"{ratio:.2f}×", va="center", fontsize=6.6, fontweight="bold", color=col)

    plt.setp(ax_c.get_yticklabels(), visible=False)
    ax_c.tick_params(axis="y", length=0)
    ax_c.set_xlim(0.28, 4.25)
    ax_c.set_xticks([0.5, 1.0, 2.0, 3.0, 4.0])
    ax_c.set_xticklabels(["0.5×", "1.0×", "2.0×", "3.0×", "4.0×"])
    ax_c.set_xlabel("Token Ratio  (dotted = wall ratio)", fontsize=8.2)
    despine(ax_c)

    return save_figure_all_formats(fig, "fig3_case_level_landscape_matrix")


# ===========================================================================
# FIGURE 4: Behavioral Scaling, Temporal Collision Profile & Race Awareness
# ===========================================================================
def build_fig4_behavioral_and_race_awareness(data: dict[str, Any]) -> dict[str, Path]:
    episodes = data["episodes"]
    tbins = data["temporal_bins"]
    cur23 = data["cur23"]
    ep_map = data["episodes_by_case_mm"]

    fig = plt.figure(figsize=(16.0, 4.95))
    gs = gridspec.GridSpec(1, 3, width_ratios=[1.08, 1.22, 1.10], wspace=0.40)

    # -----------------------------------------------------------------------
    # Panel a: Tool-Channel & Reasoning Scaling Ratios (Shared / Isolated)
    # -----------------------------------------------------------------------
    ax_a = fig.add_subplot(gs[0, 0])
    panel_tag(ax_a, "a", x=-0.16, y=1.03)
    ax_a.set_title(
        "Adaptive Tool & Reasoning Scaling",
        loc="left", pad=10, fontsize=10.8, fontweight="bold", color=PALETTE["ink"],
    )
    ax_a.grid(axis="x", color=PALETTE["grid"], lw=0.65, zorder=0)
    ax_a.axvline(1.0, color=PALETTE["ink"], lw=1.0, ls=":", zorder=2)

    def _agg(model: str, mode: str) -> dict[str, float]:
        sub = [e for e in episodes if e["model"] == model and e["mode_norm"] == mode]
        return {
            "gui_act": sum(sum(a["gui_action_calls"] or 0 for a in e["actors"]) for e in sub),
            "gui_obs": sum(sum(a["gui_observation_calls"] or 0 for a in e["actors"]) for e in sub),
            "cli": sum(sum(a["cli_calls"] or 0 for a in e["actors"]) for e in sub),
            "in_tok": sum(e["input_tokens_total"] or 0 for e in sub),
            "reas_tok": sum(sum(a["reasoning_output_tokens"] or 0 for a in e["actors"]) for e in sub),
            "wall": sum(e["wall_seconds"] or 0 for e in sub),
        }

    ast_i, ast_s = _agg("gpt-6-astra", "isolated"), _agg("gpt-6-astra", "shared")
    sol_i, sol_s = _agg("gpt-6.1-sol", "isolated"), _agg("gpt-6.1-sol", "shared")

    metrics_order = [
        ("cli", "CLI Verification\n(guest_bash)"),
        ("reas_tok", "Reasoning Output\nTokens"),
        ("in_tok", "Total Input\nTokens"),
        ("gui_obs", "GUI State / Screen\nObservations"),
        ("wall", "Episode Wall-Clock\nDuration"),
        ("gui_act", "GUI Pointer / Key\nActions"),
    ]
    ym = np.arange(len(metrics_order))[::-1]
    h = 0.32

    for idx, (k, _) in enumerate(metrics_order):
        y = ym[idx]
        ra = ast_s[k] / max(ast_i[k], 1e-6)
        rs = sol_s[k] / max(sol_i[k], 1e-6)
        ax_a.barh(y + h / 2, ra, height=h, color=PALETTE["astra"], edgecolor="#FFFFFF", lw=0.6, zorder=3, label="GPT-6-Astra" if idx == 0 else None)
        ax_a.barh(y - h / 2, rs, height=h, color=PALETTE["sol"], edgecolor="#FFFFFF", lw=0.6, zorder=3, label="GPT-6.1-Sol" if idx == 0 else None)
        ax_a.text(ra + 0.03, y + h / 2, f"{ra:.2f}×", va="center", fontsize=7.6, fontweight="bold", color=PALETTE["astra"])
        ax_a.text(rs + 0.03, y - h / 2, f"{rs:.2f}×", va="center", fontsize=7.6, fontweight="bold", color=PALETTE["sol"])

    ax_a.set_yticks(ym)
    ax_a.set_yticklabels([m[1] for m in metrics_order], fontsize=8.2)
    ax_a.set_xlim(0.0, 2.34)
    ax_a.set_xticks([0.0, 0.5, 1.0, 1.5, 2.0])
    ax_a.set_xticklabels(["0×", "0.5×", "1.0×\n(Parity)", "1.5×", "2.0×"])
    ax_a.set_xlabel("Concurrent Scaling Factor  (Shared ÷ Isolated)", fontsize=9.0)
    despine(ax_a)
    ax_a.legend(loc="lower right", fontsize=7.8)

    # -----------------------------------------------------------------------
    # Panel b: Temporal Trajectory Dynamics Across Normalized Episode Time
    # -----------------------------------------------------------------------
    ax_b = fig.add_subplot(gs[0, 1])
    panel_tag(ax_b, "b", x=-0.13, y=1.03)
    ax_b.set_title(
        "Temporal Collision Decay vs. Astra CLI Surge",
        loc="left", pad=10, fontsize=10.8, fontweight="bold", color=PALETTE["ink"],
    )
    ax_b.grid(True, color=PALETTE["grid"], lw=0.65, zorder=0)

    deciles = np.arange(5, 100, 10)
    b_ast = tbins["gpt-6-astra"]
    b_sol = tbins["gpt-6.1-sol"]

    cli_pct_ast = [
        b_ast["cli"][i] / max(1, b_ast["cli"][i] + b_ast["gui_act"][i] + b_ast["gui_obs"][i]) * 100.0
        for i in range(10)
    ]
    cli_pct_sol = [
        b_sol["cli"][i] / max(1, b_sol["cli"][i] + b_sol["gui_act"][i] + b_sol["gui_obs"][i]) * 100.0
        for i in range(10)
    ]
    mean_flips = [(b_ast["focus_flip"][i] + b_sol["focus_flip"][i]) / 42.0 for i in range(10)]

    ax_b2 = ax_b.twinx()
    ax_b2.bar(
        deciles, mean_flips, width=7.2, color="#CBD5E1", alpha=0.48, zorder=1,
        label="Window Focus Flips / Ep",
    )
    ax_b2.set_ylim(0, 4.2)
    ax_b2.set_ylabel("Focus Flips per Episode / Decile", fontsize=8.2, color=PALETTE["muted"], labelpad=6)
    ax_b2.tick_params(axis="y", colors=PALETTE["muted"], labelsize=7.9)
    ax_b2.spines["top"].set_visible(False)
    ax_b2.spines["left"].set_visible(False)
    ax_b2.spines["right"].set_color(PALETTE["spine"])

    ax_b.set_zorder(ax_b2.get_zorder() + 1)
    ax_b.patch.set_visible(False)
    ax_b.plot(deciles, cli_pct_ast, "-o", color=PALETTE["astra"], lw=2.3, markersize=5.2, label="GPT-6-Astra CLI Share (%)", zorder=5)
    ax_b.plot(deciles, cli_pct_sol, "-s", color=PALETTE["sol"], lw=2.1, markersize=5.0, label="GPT-6.1-Sol CLI Share (%)", zorder=4)

    ax_b.annotate(
        "Pre-hand-in CLI\nreconciliation surge\n" + r"(44.4% at $u \in [0.7, 0.8]$)",
        xy=(75.0, cli_pct_ast[7] + 0.6), xytext=(75.5, 52.8),
        ha="center", va="center",
        fontsize=7.1, fontweight="bold", color=PALETTE["astra_dark"],
        bbox=dict(boxstyle="round,pad=0.28", facecolor=PALETTE["astra_light"], edgecolor=PALETTE["astra"], lw=0.8),
        arrowprops=dict(arrowstyle="->", color=PALETTE["astra"], lw=1.2),
    )

    ax_b.set_xlim(0, 100)
    ax_b.set_ylim(10, 59)
    ax_b.set_xticks([0, 20, 40, 60, 80, 100])
    ax_b.set_xticklabels(["0%", "20%", "40%", "60%", "80%", "100%"])
    ax_b.set_xlabel("Normalized Episode Timeline  u = t / T  (7,770 events)", fontsize=9.0)
    ax_b.set_ylabel("CLI Share of Tool Calls (%)", fontsize=9.0)
    ax_b.spines["top"].set_visible(False)
    ax_b.spines["right"].set_visible(False)

    h1, l1 = ax_b.get_legend_handles_labels()
    h2, l2 = ax_b2.get_legend_handles_labels()
    ax_b.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=6.9, framealpha=0.95)

    # -----------------------------------------------------------------------
    # Panel c: Emergent Race Awareness: Detection Parity vs Recovery Gap
    # -----------------------------------------------------------------------
    ax_c = fig.add_subplot(gs[0, 2])
    panel_tag(ax_c, "c", x=-0.15, y=1.03)
    ax_c.set_title(
        "Blind Race Detection ≠ Effective Recovery",
        loc="left", pad=10, fontsize=10.8, fontweight="bold", color=PALETTE["ink"],
    )
    ax_c.grid(axis="y", color=PALETTE["grid"], lw=0.65, zorder=0)

    metrics_c = []
    for m_full in ("gpt-6.1-sol", "gpt-6-astra"):
        eps_s = [ep_map[(c["id"], m_full, "shared")] for c in cur23]
        aware_eps = [e for e in eps_s if (e.get("race_awareness") or {}).get("autonomous_race_aware")]
        det_rate = len(aware_eps) / len(eps_s) * 100.0
        pass_given_aware = sum(1 for e in aware_eps if e["joint_pass"]) / max(1, len(aware_eps)) * 100.0
        lock_actors = 0
        tot_actors = 0
        for e in eps_s:
            roles_d = (e.get("race_awareness") or {}).get("roles") or {}
            for r_info in roles_d.values():
                tot_actors += 1
                cs = r_info.get("command_signals") or {}
                if (cs.get("lock_or_handoff_ipc") or 0) > 0 or (cs.get("hash_or_mtime_recheck") or 0) > 0:
                    lock_actors += 1
        ipc_rate = lock_actors / max(1, tot_actors) * 100.0
        metrics_c.append((det_rate, ipc_rate, pass_given_aware))

    sol_vals = metrics_c[0]
    ast_vals = metrics_c[1]
    x_c = np.arange(3)
    bw = 0.33

    b1 = ax_c.bar(x_c - bw / 2, sol_vals, width=bw, color=PALETTE["sol"], edgecolor=PALETTE["sol_dark"], lw=1.0, label="GPT-6.1-Sol", zorder=3)
    b2 = ax_c.bar(x_c + bw / 2, ast_vals, width=bw, color=PALETTE["astra"], edgecolor=PALETTE["astra_dark"], lw=1.0, label="GPT-6-Astra", zorder=3)

    for bars, col in [(b1, PALETTE["sol_dark"]), (b2, PALETTE["astra_dark"])]:
        for rect in bars:
            v = rect.get_height()
            ax_c.text(
                rect.get_x() + rect.get_width() / 2, v + 1.8, f"{v:.1f}%",
                ha="center", va="bottom", fontsize=7.8, fontweight="bold", color=col,
            )

    ax_c.annotate(
        "+24.7 pp post-detection\nself-healing advantage\n(10/14 vs 7/15 pass)",
        xy=(2 + bw / 2, ast_vals[2] + 6.5), xytext=(1.38, 92.5),
        ha="center", fontsize=7.2, fontweight="bold", color=PALETTE["astra_dark"],
        bbox=dict(boxstyle="round,pad=0.28", facecolor=PALETTE["astra_light"], edgecolor=PALETTE["astra"], lw=0.8),
        arrowprops=dict(arrowstyle="->", color=PALETTE["astra"], lw=1.1),
    )

    ax_c.set_xticks(x_c)
    ax_c.set_xticklabels([
        "Autonomous Race\nDetection (Ep %)",
        "Lock / Hash Probe\nActors (%)",
        "Strict Pass Given\nRace Detected (%)",
    ], fontsize=8.0)
    ax_c.set_ylim(0, 114)
    ax_c.set_ylabel("Percentage (%)", fontsize=9.0)
    despine(ax_c)
    ax_c.legend(loc="upper left", fontsize=7.6)

    return save_figure_all_formats(fig, "fig4_behavioral_adaptation_and_race_awareness")


# ===========================================================================
# FIGURE 5: Harness Agency Regimes, Critical-Section Compression & Step Caps
# ===========================================================================
def build_fig5_harness_and_budget_laws(data: dict[str, Any]) -> dict[str, Path]:
    cur23 = data["cur23"]
    fh = data["freehand_cases"]
    ep_map = data["episodes_by_case_mm"]
    aw_man = data["aw_manifest"]
    mourn_details = data["mourn_details"]

    fig = plt.figure(figsize=(15.8, 5.05))
    gs = gridspec.GridSpec(1, 3, width_ratios=[1.24, 1.08, 1.08], wspace=0.30)

    # -----------------------------------------------------------------------
    # Panel a: Three Harness Agency Regimes in Shared Desktop Mode
    # -----------------------------------------------------------------------
    ax_a = fig.add_subplot(gs[0, 0])
    panel_tag(ax_a, "a", x=-0.12, y=1.03)
    ax_a.set_title(
        "Harness Agency Spectrum in Shared Contention",
        loc="left", pad=10, fontsize=10.8, fontweight="bold", color=PALETTE["ink"],
    )
    ax_a.grid(axis="y", color=PALETTE["grid"], lw=0.65, zorder=0)

    m_scores_conc = [
        d["episodes"][0]["mean_score"] * 100.0
        for d in mourn_details if d["episodes"][0]["mean_score"] is not None
    ] + [0.0]

    regimes = [
        ("Read-Only CLI\n+ Pixel GUI (CONC)\n[1,956s wall]", 0.0, statistics.mean(m_scores_conc), PALETTE["conc"], PALETTE["conc_light"]),
        ("Standard Dual-MCP\n(Sol, n = 23)\n[909s · 6.66M tok]", 12 / 23 * 100, statistics.mean(c["sol"]["shared"]["mean_score"] * 100 for c in cur23), PALETTE["sol"], PALETTE["sol_light"]),
        ("Standard Dual-MCP\n(Astra, n = 23)\n[1,143s · 5.97M tok]", 15 / 23 * 100, statistics.mean(c["astra"]["shared"]["mean_score"] * 100 for c in cur23), PALETTE["astra"], PALETTE["astra_light"]),
        ("Freehand 1.1.1\nBash + RPC (Sol)\n[381s · 1.94M tok]", sum(v["aligned_strict_pass"] for v in fh.values()) / 23 * 100, statistics.mean(v["aligned_score"] * 100 for v in fh.values()), PALETTE["freehand"], PALETTE["freehand_light"]),
    ]

    x_r = np.arange(len(regimes))
    bw = 0.34
    for i, (_, p_rate, m_sc, col, col_lt) in enumerate(regimes):
        ax_a.bar(i - bw / 2, p_rate, width=bw, color=col, edgecolor=PALETTE["ink"], lw=0.8, zorder=3)
        ax_a.bar(i + bw / 2, m_sc, width=bw, color=col_lt, edgecolor=col, lw=1.2, hatch="//", zorder=3)
        ax_a.text(i - bw / 2, p_rate + 1.8, f"{p_rate:.1f}%", ha="center", va="bottom", fontsize=7.6, fontweight="bold", color=col)
        ax_a.text(i + bw / 2, m_sc + 1.8, f"{m_sc:.1f}", ha="center", va="bottom", fontsize=7.4, color=PALETTE["sub"])

    ax_a.annotate(
        "Same model (GPT-6.1-Sol):\n+30.4 pp strict pass, 2.38× faster,\n3.43× fewer input tokens",
        xy=(3 - bw / 2, 89.0), xytext=(2.46, 120.5),
        ha="center", va="center", fontsize=6.9, fontweight="bold", color=PALETTE["freehand"],
        bbox=dict(boxstyle="round,pad=0.28", facecolor=PALETTE["freehand_light"], edgecolor=PALETTE["freehand"], lw=0.85),
        arrowprops=dict(arrowstyle="->", color=PALETTE["freehand"], lw=1.15, connectionstyle="arc3,rad=-0.14"),
        zorder=6,
    )

    leg_patches = [
        mpatches.Patch(facecolor="#475569", edgecolor=PALETTE["ink"], lw=0.8, label="Strict τ = 1.0 Joint Pass (%)"),
        mpatches.Patch(facecolor="#F1F5F9", edgecolor="#475569", lw=1.1, hatch="//", label="Continuous Mean Score × 100"),
    ]
    ax_a.legend(handles=leg_patches, loc="upper left", fontsize=6.9, framealpha=0.96)

    ax_a.set_xticks(x_r)
    ax_a.set_xticklabels([r[0] for r in regimes], fontsize=7.2)
    ax_a.set_ylim(0, 138)
    ax_a.set_yticks([0, 20, 40, 60, 80, 100])
    ax_a.set_ylabel("Score / Strict Pass Rate (%)", fontsize=9.0)
    despine(ax_a)

    # -----------------------------------------------------------------------
    # Panel b: Critical-Section Compression (Why Freehand Prevents Races)
    # -----------------------------------------------------------------------
    ax_b = fig.add_subplot(gs[0, 1])
    panel_tag(ax_b, "b", x=-0.14, y=1.03)
    ax_b.set_title(
        "Critical-Section Overlap Compression (n = 21)",
        loc="left", pad=10, fontsize=10.8, fontweight="bold", color=PALETTE["ink"],
    )
    ax_b.grid(True, color=PALETTE["grid"], lw=0.65, zorder=0)

    mcp_ov, fh_ov, gain, cids_21 = [], [], [], []
    for c in cur23:
        cid = c["id"]
        ct = ep_map[(cid, "gpt-6.1-sol", "shared")].get("contention_telemetry") or {}
        if "overlap_seconds" not in ct:
            continue
        cids_21.append(cid)
        mcp_ov.append(float(ct["overlap_seconds"]) / 60.0)
        fh_ov.append(float(fh[cid]["overlap_seconds"]) / 60.0)
        gain.append(fh[cid]["aligned_score"] - c["sol"]["shared"]["mean_score"])

    ax_b.plot([0, 25], [0, 25], ls="--", lw=1.0, color=PALETTE["spine"], zorder=2)
    ax_b.fill_between([0, 25], [0, 0], [0, 25], color=PALETTE["freehand_light"], alpha=0.35, zorder=1)

    custom_offsets = {
        "RBS3-01": (-0.35, +0.68, "center"),
        "NF2-05": (0.0, +0.68, "center"),
        "AW-19": (+0.75, +0.58, "left"),
        "AW-15": (-0.65, +0.02, "right"),
        "NF-01": (-0.65, +0.62, "right"),
        "NF2-11": (+0.65, -0.45, "left"),
        "NF-14": (+0.65, +0.52, "left"),
        "NF-11": (-0.65, +0.18, "right"),
        "NF2-13": (-0.25, +0.68, "center"),
    }
    for x_m, y_f, g_val, cid in zip(mcp_ov, fh_ov, gain, cids_21):
        col = PALETTE["freehand"] if g_val > 0.01 else PALETTE["muted"]
        sz = 42 + max(0.0, g_val) * 230
        ax_b.scatter([x_m], [y_f], s=sz, facecolor=col, edgecolor="#FFFFFF", lw=0.8, alpha=0.9, zorder=4)
        if cid in custom_offsets:
            dx, dy, ha = custom_offsets[cid]
            lbl_txt = f"{cid} (+{g_val:.2f})" if g_val >= 0.05 else cid
            ax_b.text(x_m + dx, y_f + dy, lbl_txt, ha=ha, va="center", fontsize=6.8, fontweight="semibold", color=col, zorder=6)

    ax_b.text(
        0.04, 0.96,
        "Mean Concurrent GUI Overlap:\n"
        "• Dual-MCP: 11.3 min (677s)\n"
        "• Freehand:  3.1 min (189s)\n"
        "→ 3.59× shorter collision window\n"
        "→ −28.4% window focus flips",
        transform=ax_b.transAxes, va="top", ha="left", fontsize=7.3, color=PALETTE["ink"],
        bbox=dict(boxstyle="round,pad=0.34", facecolor="#FFFFFF", edgecolor="#CBD5E1", lw=0.8),
    )

    ax_b.set_xlim(0, 25)
    ax_b.set_ylim(0, 14)
    ax_b.set_xlabel("Dual-MCP Concurrent Overlap (minutes)", fontsize=9.0)
    ax_b.set_ylabel("Freehand 1.1.1 Overlap (minutes)", fontsize=9.0)
    despine(ax_b)

    # -----------------------------------------------------------------------
    # Panel c: Step-Cap / Timeout Ranking Inversion on AW-v1
    # -----------------------------------------------------------------------
    ax_c = fig.add_subplot(gs[0, 2])
    panel_tag(ax_c, "c", x=-0.14, y=1.03)
    ax_c.set_title(
        "Step-Cap Inversion on AW-v1 Shared (n = 5)",
        loc="left", pad=10, fontsize=10.8, fontweight="bold", color=PALETTE["ink"],
    )
    ax_c.grid(True, color=PALETTE["grid"], lw=0.65, zorder=0)

    ref25 = aw_man.get("v2_25min_140cap_reference") or {}
    sol_25 = statistics.mean(v["mean_score"] * 100 for k, v in ref25.items() if "|gpt-6.1-sol|shared" in k)
    ast_25 = statistics.mean(v["mean_score"] * 100 for k, v in ref25.items() if "|gpt-6-astra|shared" in k)

    aw_cur = [c for c in cur23 if c["id"].startswith("AW-")]
    sol_2h = statistics.mean(c["sol"]["shared"]["mean_score"] * 100 for c in aw_cur)
    ast_2h = statistics.mean(c["astra"]["shared"]["mean_score"] * 100 for c in aw_cur)

    sol_25_p = sum(1 for k, v in ref25.items() if "|gpt-6.1-sol|shared" in k and v["score_a"] == 1.0 and v["score_b"] == 1.0) / 5 * 100
    ast_25_p = sum(1 for k, v in ref25.items() if "|gpt-6-astra|shared" in k and v["score_a"] == 1.0 and v["score_b"] == 1.0) / 5 * 100
    sol_2h_p = sum(1 for c in aw_cur if c["sol"]["shared"]["joint_pass"]) / 5 * 100
    ast_2h_p = sum(1 for c in aw_cur if c["astra"]["shared"]["joint_pass"]) / 5 * 100

    x_ab = [0, 1]
    ax_c.plot(x_ab, [sol_25, sol_2h], "-s", color=PALETTE["sol"], lw=2.4, markersize=7.5, label="GPT-6.1-Sol Mean Score")
    ax_c.plot(x_ab, [ast_25, ast_2h], "-o", color=PALETTE["astra"], lw=2.6, markersize=7.8, label="GPT-6-Astra Mean Score")
    ax_c.plot(x_ab, [sol_25_p, sol_2h_p], "--s", color=PALETTE["sol"], lw=1.5, alpha=0.75, markersize=5.5, label="GPT-6.1-Sol Strict Pass %")
    ax_c.plot(x_ab, [ast_25_p, ast_2h_p], "--o", color=PALETTE["astra"], lw=1.5, alpha=0.75, markersize=5.5, label="GPT-6-Astra Strict Pass %")

    ax_c.text(-0.05, sol_25 + 1.2, f"{sol_25:.1f}", ha="right", fontsize=8.0, fontweight="bold", color=PALETTE["sol"])
    ax_c.text(-0.05, ast_25 - 2.3, f"{ast_25:.1f}", ha="right", fontsize=8.0, fontweight="bold", color=PALETTE["astra"])
    ax_c.text(1.05, ast_2h + 0.8, f"{ast_2h:.1f} (80%)", ha="left", fontsize=8.0, fontweight="bold", color=PALETTE["astra"])
    ax_c.text(1.05, sol_2h - 2.2, f"{sol_2h:.1f} (60%)", ha="left", fontsize=8.0, fontweight="bold", color=PALETTE["sol"])

    ax_c.annotate(
        "Model ranking inverts!\nTight 140-step / 25m cap\ntruncates Astra self-healing\n(up to 64.9m / 307 GUI calls)",
        xy=(0.45, 92.4), xytext=(0.10, 54.0),
        fontsize=7.2, fontweight="semibold", color=PALETTE["ink"],
        bbox=dict(boxstyle="round,pad=0.3", facecolor="#FFFBEB", edgecolor="#F59E0B", lw=0.8),
        arrowprops=dict(arrowstyle="->", color="#D97706", lw=1.1),
    )

    ax_c.set_xticks(x_ab)
    ax_c.set_xticklabels(["Capped Protocol\n(25 min / 140 CUA calls)", "Uncapped Protocol\n(120 min / ∞ calls)"], fontsize=8.3)
    ax_c.tick_params(axis="x", pad=5)
    ax_c.set_xlim(-0.38, 1.48)
    ax_c.set_ylim(36, 105)
    ax_c.set_yticks([40, 55, 70, 85, 100])
    ax_c.set_ylabel("AW-v1 Shared Score / Strict Pass (%)", fontsize=9.0)
    despine(ax_c)
    ax_c.legend(loc="lower right", fontsize=6.9)

    return save_figure_all_formats(fig, "fig5_harness_agency_and_budget_ablations")


# ===========================================================================
# FIGURE 6: Subcheck Failure Causality & Mourn-Case (CONC-01..08) Pathology
# ===========================================================================
def build_fig6_failure_taxonomy_and_conc(data: dict[str, Any]) -> dict[str, Path]:
    fail_cats = data["fail_cats"]
    mourn_details = data["mourn_details"]

    fig = plt.figure(figsize=(16.0, 5.2))
    gs = gridspec.GridSpec(1, 2, width_ratios=[1.05, 1.32], wspace=0.38)

    # -----------------------------------------------------------------------
    # Panel a: Subcheck Failure Taxonomy Amplification (Isolated -> Shared)
    # -----------------------------------------------------------------------
    ax_a = fig.add_subplot(gs[0, 0])
    panel_tag(ax_a, "a", x=-0.14, y=1.03)
    ax_a.set_title(
        "Error Taxonomy Escalation (595 Subchecks, 92 Episodes)",
        loc="left", pad=10, fontsize=10.8, fontweight="bold", color=PALETTE["ink"],
    )
    ax_a.grid(axis="x", color=PALETTE["grid"], lw=0.65, zorder=0)

    arms = [
        ("gpt-6-astra", "isolated", "GPT-6-Astra\nIsolated"),
        ("gpt-6-astra", "shared", "GPT-6-Astra\nShared"),
        ("gpt-6.1-sol", "isolated", "GPT-6.1-Sol\nIsolated"),
        ("gpt-6.1-sol", "shared", "GPT-6.1-Sol\nShared"),
    ]
    cat_specs = [
        ("Domain Formula / Sentinel / Numeric Exactness", "Domain Formula / Numeric", "#64748B"),
        ("GUI Visual / Widget / Document Edit Miss", "GUI Visual / Widget / Redline", "#F59E0B"),
        ("Cross-Role Coupled Cap / Geometry Clash", "Cross-Role Coupled Clash", "#7C3AED"),
        ("Live GUI / UNO Split-Brain & State Drift", "Live GUI / UNO Split-Brain", PALETTE["conc"]),
    ]

    y_pos = np.arange(len(arms))[::-1]
    lefts = np.zeros(len(arms))
    for cat_key, cat_lbl, col in cat_specs:
        vals = np.array([fail_cats[(m, md)][cat_key] for m, md, _ in arms], dtype=float)
        ax_a.barh(y_pos, vals, left=lefts, height=0.50, color=col, edgecolor="#FFFFFF", lw=0.9, label=cat_lbl, zorder=3)
        for i, v in enumerate(vals):
            if v >= 2:
                ax_a.text(lefts[i] + v / 2, y_pos[i], f"{int(v)}", ha="center", va="center", fontsize=8.0, fontweight="bold", color="#FFFFFF")
        lefts += vals

    for i, tot in enumerate(lefts):
        extra = ""
        if i == 1:
            extra = "  (2.45× vs Iso)"
        elif i == 3:
            extra = "  (2.05× vs Iso)"
        ax_a.text(tot + 0.7, y_pos[i], f"{int(tot)} errors{extra}", va="center", fontsize=8.0, fontweight="bold", color=PALETTE["ink"])

    ax_a.set_yticks(y_pos)
    ax_a.set_yticklabels([a[2] for a in arms], fontsize=8.8, fontweight="medium")
    ax_a.set_ylim(-0.55, 4.15)
    ax_a.set_xlim(0, 56)
    ax_a.set_xlabel("Unique Failed Subcheck Diagnostics Across 23 Tasks", fontsize=9.0)
    despine(ax_a)
    ax_a.legend(loc="upper center", ncol=2, fontsize=7.2, columnspacing=0.9, handletextpad=0.4, framealpha=0.96)

    # -----------------------------------------------------------------------
    # Panel b: Mourn-Case (CONC-01..08) Pure-GUI / Read-Only CLI Pathology
    # -----------------------------------------------------------------------
    ax_b = fig.add_subplot(gs[0, 1])
    panel_tag(ax_b, "b", x=-0.22, y=1.03)
    ax_b.set_title(
        "Collapse Under Read-Only CLI (Mourn-Case CONC-01..08, 0/8 Pass)",
        loc="left", pad=10, fontsize=10.8, fontweight="bold", color=PALETTE["ink"],
    )
    ax_b.grid(axis="x", color=PALETTE["grid"], lw=0.65, zorder=0)

    conc_labels = [
        ("CONC-01", "CONC-01 · Chrome Viewport", "Tab / Scroll Steal"),
        ("CONC-02", "CONC-02 · Singleton Impress", "Slide Focus Race"),
        ("CONC-03", "CONC-03 · Auto-Hide Dialog", "Modal Dismiss Loop"),
        ("CONC-04", "CONC-04 · 2D Drag & Z-Order", "Pointer Drag Clash"),
        ("CONC-05", "CONC-05 · MDI & Clipboard", "Clipboard Clobber"),
        ("CONC-06", "CONC-06 · ~/Downloads Clash", "Export Path Overwrite"),
        ("CONC-07", "CONC-07 · 2.5× Supplier Close", "Dense Calc Cell Race"),
        ("CONC-08", "CONC-08 · 2.5× Ledger Close", "UNO Save Timeout"),
    ]
    det_by_id = {d["case"]["id"]: d["episodes"][0] for d in mourn_details}
    yc = np.arange(len(conc_labels))[::-1]
    bh = 0.34

    for idx, (cid, _, root_tag) in enumerate(conc_labels):
        y = yc[idx]
        ep = det_by_id[cid]
        sa = (ep["score_a"] or 0.0) * 100.0
        sb = (ep["score_b"] or 0.0) * 100.0
        ga = ep["gui_action_calls"] or 0
        cl = ep["cli_calls"] or 0
        wall_m = (ep["wall_seconds"] or 0.0) / 60.0

        ax_b.barh(y + bh / 2, sa, height=bh, color=PALETTE["conc"], edgecolor="#FFFFFF", lw=0.6, label="Actor A Partial Credit (%)" if idx == 0 else None, zorder=3)
        ax_b.barh(y - bh / 2, sb, height=bh, color=PALETTE["conc_mid"], edgecolor="#FFFFFF", lw=0.6, label="Actor B Partial Credit (%)" if idx == 0 else None, zorder=3)

        max_s = max(sa, sb)
        note = f"A:{sa:.0f}% / B:{sb:.0f}%  [{ga} GUI · {cl} RO-CLI · {wall_m:.1f}m]  —  {root_tag}"
        if cid == "CONC-01":
            note = f"0% / 0% (declare_infeasible)  [{ga} GUI · {cl} RO-CLI]  —  {root_tag}"
        ax_b.text(max_s + 1.2, y, note, va="center", fontsize=7.1, color=PALETTE["sub"], fontweight="medium")

    ax_b.axvline(100.0, color=PALETTE["ink"], lw=1.0, ls=":", zorder=2)
    ax_b.text(98.5, 8.18, "Strict Pass (100%)", ha="right", va="top", fontsize=7.4, fontweight="bold", color=PALETTE["ink"])

    ax_b.set_yticks(yc)
    ax_b.set_yticklabels([c[1] for c in conc_labels], fontsize=8.0, fontweight="medium")
    ax_b.set_ylim(-0.65, 8.45)
    ax_b.set_xlim(0, 106)
    ax_b.set_xlabel("Subcheck Completion (%)  —  Mean = 10.3% (All 8) / 11.8% (Scored 7), Joint Pass = 0/8", fontsize=8.8)
    despine(ax_b)
    ax_b.legend(loc="upper left", ncol=2, fontsize=7.4, framealpha=0.96)

    return save_figure_all_formats(fig, "fig6_failure_mode_and_conc_pathology")


# ===========================================================================
# FIGURE 7: Real Event-Level Micro-Timeline (NF-11) & Zero-Drop Hidden Tax
# ===========================================================================
def build_fig7_micro_trajectory_and_hidden_tax(data: dict[str, Any]) -> dict[str, Path]:
    nf11 = data["nf11_traces"]
    cur23 = data["cur23"]
    ep_map = data["episodes_by_case_mm"]

    fig = plt.figure(figsize=(16.2, 5.35))
    gs = gridspec.GridSpec(
        2, 2,
        width_ratios=[1.54, 1.06],
        height_ratios=[1.0, 1.0],
        wspace=0.28,
        hspace=0.52,
    )

    ch_colors = {
        "gui_act": "#EA580C",
        "gui_obs": "#64748B",
        "cli": PALETTE["freehand"],
    }

    def _plot_nf11_gantt(ax: plt.Axes, trace: dict[str, Any], tag: str, title_str: str, is_bottom: bool, is_pass: bool, y_top: float) -> None:
        panel_tag(ax, tag, x=-0.11, y=1.06)
        ax.set_title(title_str, loc="left", pad=8, fontsize=10.3, fontweight="bold", color=PALETTE["ink"])
        ax.axhspan(0.72, 1.28, color="#F8FAFC", zorder=0)
        ax.axhspan(-0.28, 0.28, color="#F8FAFC", zorder=0)
        ax.axhline(0.50, color=PALETTE["grid"], lw=0.8, ls="--", zorder=1)
        ax.grid(axis="x", color=PALETTE["grid"], lw=0.6, zorder=0)

        for ev in trace["events"]:
            y_lane = 1.0 if ev["role"] == "biologics_stability_qa" else 0.0
            col = ch_colors.get(ev["channel"], PALETTE["muted"])
            w_min = max(0.085, ev["end_min"] - ev["start_min"])
            ax.broken_barh(
                [(ev["start_min"], w_min)],
                (y_lane - 0.22, 0.44),
                facecolors=col,
                edgecolors="none",
                alpha=0.88,
                zorder=3,
            )

        flips = trace["focus_flip_times_min"]
        if flips:
            ax.scatter(
                flips,
                [0.50] * len(flips),
                marker="d",
                s=24,
                facecolor=PALETTE["conc"],
                edgecolor="#FFFFFF",
                lw=0.4,
                zorder=5,
            )

        if not is_pass:
            ax.annotate(
                "17.9m: Unsaved GUI key\nCalc UNO != .xlsx\n→ 0.700 FAIL",
                xy=(17.91, 1.0),
                xytext=(18.65, 0.55),
                ha="left", va="center",
                fontsize=6.7, fontweight="bold", color=PALETTE["conc"],
                bbox=dict(boxstyle="round,pad=0.24", facecolor=PALETTE["conc_light"], edgecolor=PALETTE["conc"], lw=0.75),
                arrowprops=dict(arrowstyle="->", color=PALETTE["conc"], lw=1.05, connectionstyle="arc3,rad=-0.15"),
                zorder=6,
            )
        else:
            ax.annotate(
                "17.7m: Ctrl+S flush +\nCLI XML/JSON audit\n→ 1.000 PASS",
                xy=(17.72, 1.0),
                xytext=(18.65, 0.55),
                ha="left", va="center",
                fontsize=6.7, fontweight="bold", color=PALETTE["freehand"],
                bbox=dict(boxstyle="round,pad=0.24", facecolor=PALETTE["freehand_light"], edgecolor=PALETTE["freehand"], lw=0.75),
                arrowprops=dict(arrowstyle="->", color=PALETTE["freehand"], lw=1.05, connectionstyle="arc3,rad=-0.15"),
                zorder=6,
            )

        ax.set_yticks([0.0, 0.5, 1.0])
        ax.set_yticklabels(["Role B\n(Thermal)", "X11 Flip", "Role A\n(QA LIMS)"], fontsize=7.8)
        ax.set_ylim(-0.38, y_top)
        ax.set_xlim(-0.2, 24.0)
        ax.set_xticks([0, 3, 6, 9, 12, 15, 18])
        if is_bottom:
            ax.set_xticklabels(["0m", "3m", "6m", "9m", "12m", "15m", "18m"])
            ax.set_xlabel("Shared Workstation Wall-Clock Timeline on NF-11 (minutes)", fontsize=9.0)
        else:
            ax.set_xticklabels(["0m", "3m", "6m", "9m", "12m", "15m", "18m"])
        despine(ax)

    ax_a = fig.add_subplot(gs[0, 0])
    _plot_nf11_gantt(
        ax_a,
        nf11["sol"],
        "a",
        "NF-11 Micro-Trace · GPT-6.1-Sol Shared (Score 0.700, 20 Flips, 14 Miskeys)",
        is_bottom=False,
        is_pass=False,
        y_top=1.82,
    )
    leg_gantt = [
        mpatches.Patch(facecolor=ch_colors["gui_act"], label="GUI Action"),
        mpatches.Patch(facecolor=ch_colors["gui_obs"], label="GUI Obs"),
        mpatches.Patch(facecolor=ch_colors["cli"], label="CLI (guest_bash)"),
        Line2D([0], [0], marker="d", color="none", markerfacecolor=PALETTE["conc"], markersize=6.0, label="X11 Focus Flip"),
    ]
    ax_a.legend(
        handles=leg_gantt,
        loc="upper left",
        ncol=4,
        fontsize=6.7,
        framealpha=0.94,
        columnspacing=0.8,
        handletextpad=0.4,
    )

    ax_b = fig.add_subplot(gs[1, 0])
    _plot_nf11_gantt(
        ax_b,
        nf11["astra"],
        "b",
        "NF-11 Micro-Trace · GPT-6-Astra Shared (Score 1.000, 22 Flips, 3 Miskeys)",
        is_bottom=True,
        is_pass=True,
        y_top=1.38,
    )

    # -----------------------------------------------------------------------
    # Panel c: The "Zero-Drop Illusion" & Reasoning Elasticity
    # -----------------------------------------------------------------------
    ax_c = fig.add_subplot(gs[:, 1])
    panel_tag(ax_c, "c", x=-0.16, y=1.03)
    ax_c.set_title(
        "Hidden Tax at 1.0→1.0 & Core-15 Reasoning Surge",
        loc="left", pad=10, fontsize=10.6, fontweight="bold", color=PALETTE["ink"],
    )
    ax_c.grid(axis="x", color=PALETTE["grid"], lw=0.65, zorder=0)
    ax_c.axvline(1.0, color=PALETTE["ink"], lw=1.0, ls=":", zorder=2)

    sat8 = [c for c in cur23 if not c["is_core_15"]]
    core15 = [c for c in cur23 if c["is_core_15"]]

    def _case_ratios(subset: list[dict[str, Any]], model_name: str) -> tuple[float, float, float]:
        tok_r, cli_r, reas_r = [], [], []
        for c in subset:
            cid = c["id"]
            ei = ep_map[(cid, model_name, "isolated")]
            es = ep_map[(cid, model_name, "shared")]
            if ei.get("input_tokens_total") and es.get("input_tokens_total"):
                tok_r.append(es["input_tokens_total"] / ei["input_tokens_total"])
            ci = sum(a.get("cli_calls") or 0 for a in ei["actors"])
            cs = sum(a.get("cli_calls") or 0 for a in es["actors"])
            if ci > 0:
                cli_r.append(cs / ci)
            ri = sum(a.get("reasoning_output_tokens") or 0 for a in ei["actors"])
            rs = sum(a.get("reasoning_output_tokens") or 0 for a in es["actors"])
            if ri > 0 and rs > 0:
                reas_r.append(rs / ri)
        return statistics.mean(tok_r), statistics.mean(cli_r), statistics.mean(reas_r)

    s8_sol = _case_ratios(sat8, "gpt-6.1-sol")
    s8_ast = _case_ratios(sat8, "gpt-6-astra")
    c15_sol = _case_ratios(core15, "gpt-6.1-sol")
    c15_ast = _case_ratios(core15, "gpt-6-astra")

    rows_c = [
        ("Sat-8 Input\nTokens (1.0→1.0)", s8_sol[0], s8_ast[0]),
        ("Sat-8 CLI\nChecks (1.0→1.0)", s8_sol[1], s8_ast[1]),
        ("Sat-8 Reasoning\nTokens (1.0→1.0)", s8_sol[2], s8_ast[2]),
        ("Core-15 Input\nTokens", c15_sol[0], c15_ast[0]),
        ("Core-15 CLI\nVerification", c15_sol[1], c15_ast[1]),
        ("Core-15 Reasoning\nBurst", c15_sol[2], c15_ast[2]),
    ]
    yc = np.arange(len(rows_c))[::-1]
    bh = 0.34
    ax_c.axhline(2.5, color=PALETTE["spine"], lw=0.9, ls="--", zorder=2)

    for idx, (_, vs, va) in enumerate(rows_c):
        y = yc[idx]
        ax_c.barh(y + bh / 2, va, height=bh, color=PALETTE["astra"], edgecolor="#FFFFFF", lw=0.6, zorder=3, label="GPT-6-Astra" if idx == 0 else None)
        ax_c.barh(y - bh / 2, vs, height=bh, color=PALETTE["sol"], edgecolor="#FFFFFF", lw=0.6, zorder=3, label="GPT-6.1-Sol" if idx == 0 else None)
        ax_c.text(va + 0.10, y + bh / 2, f"{va:.2f}×", va="center", fontsize=7.6, fontweight="bold", color=PALETTE["astra"])
        ax_c.text(vs + 0.10, y - bh / 2, f"{vs:.2f}×", va="center", fontsize=7.6, fontweight="bold", color=PALETTE["sol"])

    ax_c.text(
        4.95, 4.35,
        "Zero-Drop Illusion (Sat-8):\nEven at 1.0 → 1.0 pass rate,\nagents pay 1.76× tokens &\nabsorb ~20 focus flips/ep",
        ha="center", va="center", fontsize=7.1, color=PALETTE["ink"],
        bbox=dict(boxstyle="round,pad=0.30", facecolor="#FFFBEB", edgecolor="#F59E0B", lw=0.8),
        zorder=5,
    )

    ax_c.set_yticks(yc)
    ax_c.set_yticklabels([r[0] for r in rows_c], fontsize=8.0, fontweight="medium")
    ax_c.set_xlim(0.0, 8.15)
    ax_c.set_xticks([0, 1, 2, 4, 6, 8])
    ax_c.set_xticklabels(["0×", "1×", "2×", "4×", "6×", "8×"])
    ax_c.set_xlabel("Per-Case Multiplier  (Shared ÷ Isolated)", fontsize=9.0)
    despine(ax_c)
    ax_c.legend(loc="center right", bbox_to_anchor=(0.99, 0.34), fontsize=7.5)

    return save_figure_all_formats(fig, "fig7_micro_trajectory_and_hidden_tax")


def main() -> None:
    font_used = setup_publication_style()
    print(f"[ParaGUI Paper Figures] Active font family: {font_used}")
    data = load_all_paper_data()
    export_summary_tables(data)

    builders = [
        ("Figure 1", build_fig1_curation_and_taxonomy),
        ("Figure 2", build_fig2_degradation_and_threshold),
        ("Figure 3", build_fig3_case_landscape_matrix),
        ("Figure 4", build_fig4_behavioral_and_race_awareness),
        ("Figure 5", build_fig5_harness_and_budget_laws),
        ("Figure 6", build_fig6_failure_taxonomy_and_conc),
        ("Figure 7", build_fig7_micro_trajectory_and_hidden_tax),
    ]
    for label, fn in builders:
        paths = fn(data)
        print(f"  Generated {label}: {paths['pdf'].name} | {paths['png'].name}")


if __name__ == "__main__":
    main()
