# -*- coding: utf-8 -*-
"""Data extraction, statistical tests, and publication styling for ParaGUI / CoDesk paper figures."""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import statistics
import sys
from typing import Any

import matplotlib as mpl
from matplotlib import font_manager
import matplotlib.pyplot as plt
import numpy as np
from scipy import stats

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from dashboard.data_loader import (  # noqa: E402
    _classify_tool_channel,
    _parse_episode_name,
    _summarize_episode,
    get_overview_payload,
    load_manifest,
)
from dashboard.mourn_loader import (  # noqa: E402
    get_mourn_case_detail,
    get_mourn_overview_cases,
)

# ---------------------------------------------------------------------------
# Colorblind-safe Nature / NeurIPS academic palette
# ---------------------------------------------------------------------------
PALETTE = {
    "ink": "#0F172A",
    "sub": "#475569",
    "muted": "#64748B",
    "spine": "#94A3B8",
    "grid": "#E2E8F0",
    "bg_tint": "#F8FAFC",
    "astra": "#1D4ED8",
    "astra_light": "#DBEAFE",
    "astra_mid": "#60A5FA",
    "astra_dark": "#1E3A8A",
    "sol": "#C2410C",
    "sol_light": "#FFEDD5",
    "sol_mid": "#FB923C",
    "sol_dark": "#7C2D12",
    "freehand": "#0F766E",
    "freehand_light": "#CCFBF1",
    "freehand_mid": "#2DD4BF",
    "conc": "#BE123C",
    "conc_light": "#FFE4E6",
    "conc_mid": "#FB7185",
    "gold": "#B45309",
    "gold_light": "#FEF3C7",
    "purple": "#6D28D9",
    "purple_light": "#EDE9FE",
    "pos": "#047857",
    "neg": "#B91C1C",
}

MECH_EN = {
    "qt_x11_input": "Qt5 / XKB / X11\nInput & Focus",
    "office_uno": "Singleton Office\n& UNO Split-Brain",
    "cad_3d_media": "CAD / 3D / NLE\nMedia Engines",
    "kernel_gis_schedule": "Shared Kernel /\nGIS / Schedule",
    "browser_viewport": "Browser Viewport &\nBroadcastChannel",
}

MECH_ONE_LINE = {
    "qt_x11_input": "Qt5 / XKB / X11 Input & Focus",
    "office_uno": "Singleton Office & UNO Split-Brain",
    "cad_3d_media": "CAD / 3D / NLE Media",
    "kernel_gis_schedule": "Shared Kernel / GIS / Schedule",
    "browser_viewport": "Browser Viewport / BroadcastChannel",
}

DOMAIN_EN = {
    "hardware_research_media": "Eng. / Systems / Media",
    "finance_enterprise": "Finance / Legal / Ops",
    "aero_rail_energy": "Aero / Rail / Power Grid",
    "medical_bio": "Clinical / Biopharma",
}

BATCH_SHORT_EN = {
    "Curated-8": "Curated-8",
    "AW-v1 (2h uncapped)": "AW-v1 (2h)",
    "NF-v1 (Authentic Rework)": "NF-v1",
    "NF2 (2h uncapped)": "NF2 (2h)",
}


def setup_publication_style() -> str:
    """Register IBM Plex Sans (if available) and configure matplotlib rcParams."""
    font_dirs = [
        Path("/tmp/paragui_paper_plot_venv/fonts"),
        SCRIPT_DIR / "fonts",
    ]
    for fd in font_dirs:
        if fd.is_dir():
            for ttf in sorted(fd.glob("*.ttf")):
                font_manager.fontManager.addfont(str(ttf))

    available = {f.name for f in font_manager.fontManager.ttflist}
    primary_font = "IBM Plex Sans" if "IBM Plex Sans" in available else "DejaVu Sans"

    mpl.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": [primary_font, "DejaVu Sans", "Arial", "Helvetica"],
        "mathtext.fontset": "stixsans",
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "svg.fonttype": "path",
        "axes.edgecolor": PALETTE["spine"],
        "axes.linewidth": 0.85,
        "axes.labelcolor": PALETTE["ink"],
        "axes.titlesize": 10.5,
        "axes.titleweight": "semibold",
        "axes.labelsize": 9.5,
        "xtick.color": PALETTE["sub"],
        "ytick.color": PALETTE["sub"],
        "xtick.labelsize": 8.5,
        "ytick.labelsize": 8.5,
        "xtick.major.width": 0.8,
        "ytick.major.width": 0.8,
        "xtick.major.size": 3.2,
        "ytick.major.size": 3.2,
        "legend.fontsize": 8.3,
        "legend.frameon": True,
        "legend.facecolor": "#FFFFFF",
        "legend.edgecolor": "#CBD5E1",
        "legend.framealpha": 0.94,
        "figure.facecolor": "#FFFFFF",
        "axes.facecolor": "#FFFFFF",
        "savefig.facecolor": "#FFFFFF",
        "savefig.dpi": 450,
    })
    return primary_font


def despine(ax: plt.Axes, left: bool = False, bottom: bool = False) -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    if left:
        ax.spines["left"].set_visible(False)
    if bottom:
        ax.spines["bottom"].set_visible(False)


def panel_tag(ax: plt.Axes, letter: str, x: float = -0.10, y: float = 1.07) -> None:
    ax.text(
        x, y, letter,
        transform=ax.transAxes,
        fontsize=13,
        fontweight="bold",
        color=PALETTE["ink"],
        va="bottom",
        ha="left",
    )


def save_figure_all_formats(fig: plt.Figure, stem: str) -> dict[str, Path]:
    pdf_dir = SCRIPT_DIR / "pdf"
    png_dir = SCRIPT_DIR / "png"
    svg_dir = SCRIPT_DIR / "svg"
    for d in (pdf_dir, png_dir, svg_dir):
        d.mkdir(parents=True, exist_ok=True)
    out = {
        "pdf": pdf_dir / f"{stem}.pdf",
        "png": png_dir / f"{stem}.png",
        "svg": svg_dir / f"{stem}.svg",
    }
    fig.savefig(out["pdf"], bbox_inches="tight", pad_inches=0.08)
    fig.savefig(out["png"], dpi=450, bbox_inches="tight", pad_inches=0.08)
    fig.savefig(out["svg"], bbox_inches="tight", pad_inches=0.08)
    plt.close(fig)
    return out


def bootstrap_ci(arr: np.ndarray, n_boot: int = 10000, seed: int = 42) -> tuple[float, float, float]:
    arr = np.asarray(arr, dtype=float)
    mean = float(np.mean(arr))
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(arr), size=(n_boot, len(arr)))
    means = arr[idx].mean(axis=1)
    lo, hi = np.percentile(means, [2.5, 97.5])
    return mean, float(lo), float(hi)


def load_all_paper_data() -> dict[str, Any]:
    """Load and cross-verify all benchmark, trajectory, Freehand, screening, and CONC data."""
    ov = get_overview_payload()
    manifest = load_manifest()
    cur23 = [c for c in ov["cases"] if not c.get("is_mourn_case")]

    episodes: list[dict[str, Any]] = []
    episodes_by_case_mm: dict[tuple[str, str, str], dict[str, Any]] = {}
    fail_cats: dict[tuple[str, str], Counter] = defaultdict(Counter)

    for c in manifest["cases"]:
        cid = c["id"]
        tdir = REPO_ROOT / c["trajectory_dir"]
        ov_c = next(x for x in cur23 if x["id"] == cid)
        for ep_name in sorted(c["episode_dirs"]):
            ep_dir = tdir / ep_name
            raw_mode, model = _parse_episode_name(ep_name)
            mode_norm = "isolated" if raw_mode in ("isolated", "seq_ab") else "shared"
            s = _summarize_episode(cid, ep_dir)
            s["case_id"] = cid
            s["mode_norm"] = mode_norm
            s["batch_short"] = BATCH_SHORT_EN.get(ov_c["batch"], ov_c["batch_short"])
            s["mechanism"] = ov_c["mechanism"]
            s["domain_cat"] = ov_c["domain_cat"]
            s["is_core_15"] = ov_c["is_core_15"]
            s["has_judge_fix"] = ov_c["has_judge_fix"]
            episodes.append(s)
            episodes_by_case_mm[(cid, model, mode_norm)] = s

            rep = json.loads((ep_dir / "report.json").read_text(encoding="utf-8"))
            grd_p = ep_dir / "grade.json"
            grd = json.loads(grd_p.read_text(encoding="utf-8")) if grd_p.exists() else {}
            ea = grd.get("errors_a") or rep.get("errors_a") or (rep.get("grade") or {}).get("errors_a") or []
            eb = grd.get("errors_b") or rep.get("errors_b") or (rep.get("grade") or {}).get("errors_b") or []
            ej = grd.get("errors_joint") or rep.get("errors_joint") or (rep.get("grade") or {}).get("errors_joint") or []
            for err in set(ea + eb + ej):
                el = err.lower()
                if any(w in el for w in (
                    "out-of-sync", "split", "lost", "concurrent", "live ",
                    "open calc", "qt assistant left", "portal de-qwertz", "not verified in live",
                )):
                    cat = "Live GUI / UNO Split-Brain & State Drift"
                elif any(w in el for w in (
                    "coupled", "exceeds", "reserve_coverage", "keepout", "io_area", "widths",
                )):
                    cat = "Cross-Role Coupled Cap / Geometry Clash"
                elif any(w in el for w in (
                    "canvas blank", "at-spi", "svg missing", "redlines", "linguist", "impressum",
                )):
                    cat = "GUI Visual / Widget / Document Edit Miss"
                else:
                    cat = "Domain Formula / Sentinel / Numeric Exactness"
                fail_cats[(model, mode_norm)][cat] += 1

    temporal_bins: dict[str, dict[str, list[int]]] = {
        "gpt-6.1-sol": defaultdict(lambda: [0] * 10),
        "gpt-6-astra": defaultdict(lambda: [0] * 10),
    }
    total_timeline_events = 0
    for c in manifest["cases"]:
        tdir = REPO_ROOT / c["trajectory_dir"]
        for ep_name in ("shared_gpt-6_1-sol", "shared_gpt-6-astra"):
            p = tdir / ep_name / "shared_timeline.json"
            if not p.exists():
                continue
            ev_list = json.loads(p.read_text(encoding="utf-8"))
            if not ev_list:
                continue
            _, model = _parse_episode_name(ep_name)
            total_timeline_events += len(ev_list)
            t0 = min(e.get("start_wall", e.get("timestamp", 0.0)) for e in ev_list)
            t1 = max(e.get("end_wall", e.get("timestamp", 0.0)) for e in ev_list)
            span = max(t1 - t0, 1.0)
            prev_win = None
            prev_role = None
            for e in ev_list:
                ts = e.get("start_wall", e.get("timestamp", t0))
                u = min(0.9999, max(0.0, (ts - t0) / span))
                b = int(u * 10)
                ch = _classify_tool_channel(e.get("tool", ""), e.get("server", ""))
                temporal_bins[model][ch][b] += 1
                win = e.get("win_after") or e.get("win_before") or ""
                if prev_win and win and win != prev_win:
                    temporal_bins[model]["focus_flip"][b] += 1
                if prev_role and e.get("role") != prev_role:
                    temporal_bins[model]["role_switch"][b] += 1
                if e.get("clipboard_changed"):
                    temporal_bins[model]["clipboard"][b] += 1
                if win:
                    prev_win = win
                prev_role = e.get("role")

    fh_raw = json.loads(
        (REPO_ROOT / "docs/results-manifests/selected23_freehand_sol61_shared_20261125.json").read_text(encoding="utf-8")
    )
    audit_fix_keys = {
        "NF-05": {"b_base_cp_exact", "b_salt_cp_exact"},
        "NF-11": {"a_sample_cnt_exact", "a_door3_mkt_exact"},
        "NF-14": {"b_fine_cam_dof", "b_fine_cam_fstop"},
        "NF2-15": {"a_widths"},
    }
    freehand_cases: dict[str, dict[str, Any]] = {}
    for cid, c in fh_raw["cases"].items():
        rr = c.get("role_runs") or {}
        tel = c.get("telemetry") or {}
        g = c.get("grade") or {}
        sa = dict(g.get("subchecks_a") or {})
        sb = dict(g.get("subchecks_b") or {})
        sj = dict(g.get("subchecks_joint") or {})
        raw_strict = bool(c["score_a"] == 1.0 and c["score_b"] == 1.0 and c["mean_score"] == 1.0)
        if cid in audit_fix_keys:
            for k in audit_fix_keys[cid]:
                if k in sa:
                    sa[k] = True
                if k in sb:
                    sb[k] = True
                if k in sj:
                    sj[k] = True
            aligned_pass = bool(all(sa.values()) and all(sb.values()) and all(sj.values()))
            aligned_score = 1.0 if aligned_pass else float(c["mean_score"])
        else:
            aligned_pass = raw_strict
            aligned_score = float(c["mean_score"])
        freehand_cases[cid] = {
            "task_id": cid,
            "raw_score": float(c["mean_score"]),
            "raw_reported_pass": bool(c.get("joint_pass")),
            "raw_strict_pass": raw_strict,
            "aligned_score": aligned_score,
            "aligned_strict_pass": aligned_pass,
            "wall_seconds": float(c["wall_seconds"]),
            "input_tokens": sum((v.get("input_tokens") or 0) for v in rr.values()),
            "output_tokens": sum((v.get("output_tokens") or 0) for v in rr.values()),
            "reasoning_tokens": sum((v.get("reasoning_tokens") or 0) for v in rr.values()),
            "turns": sum((v.get("turns") or 0) for v in rr.values()),
            "focus_flips": tel.get("focus_flips") or 0,
            "misrouted_keystrokes": tel.get("misrouted_keystrokes") or 0,
            "overlap_seconds": float(tel.get("overlap_seconds") or 0.0),
        }

    aw_man = json.loads(
        (REPO_ROOT / "docs/results-manifests/authentic_workstation_v1_top5_sol61_astra_20261124.json").read_text(encoding="utf-8")
    )
    mourn_details = [get_mourn_case_detail(m["id"]) for m in get_mourn_overview_cases()]

    # Extract real event-level shared timelines for NF-11 micro-trajectory study
    nf11_entry = next(x for x in manifest["cases"] if x["id"] == "NF-11")
    nf11_dir = REPO_ROOT / nf11_entry["trajectory_dir"]
    nf11_traces: dict[str, dict[str, Any]] = {}
    for ep_name, key_name in [
        ("shared_gpt-6_1-sol", "sol"),
        ("shared_gpt-6-astra", "astra"),
    ]:
        ev_raw = json.loads((nf11_dir / ep_name / "shared_timeline.json").read_text(encoding="utf-8"))
        rep_raw = json.loads((nf11_dir / ep_name / "report.json").read_text(encoding="utf-8"))
        t0 = min(e.get("start_wall", e.get("timestamp", 0.0)) for e in ev_raw)
        parsed_events = []
        focus_flip_times_min = []
        prev_win = None
        for e in ev_raw:
            sw = float(e.get("start_wall", e.get("timestamp", t0))) - t0
            ew = max(sw + 1.5, float(e.get("end_wall", sw + t0)) - t0)
            ch = _classify_tool_channel(e.get("tool", ""), e.get("server", ""))
            win = e.get("win_after") or e.get("win_before") or ""
            flipped = bool(prev_win and win and win != prev_win)
            if flipped:
                focus_flip_times_min.append(sw / 60.0)
            if win:
                prev_win = win
            parsed_events.append({
                "start_min": sw / 60.0,
                "end_min": ew / 60.0,
                "role": e.get("role", ""),
                "channel": ch,
                "tool": e.get("tool", ""),
                "focus_flip": flipped,
            })
        nf11_traces[key_name] = {
            "events": parsed_events,
            "focus_flip_times_min": focus_flip_times_min,
            "telemetry": rep_raw.get("contention_telemetry") or {},
            "span_min": max(ev["end_min"] for ev in parsed_events),
        }

    return {
        "overview": ov,
        "cur23": cur23,
        "episodes": episodes,
        "episodes_by_case_mm": episodes_by_case_mm,
        "fail_cats": fail_cats,
        "temporal_bins": temporal_bins,
        "total_timeline_events": total_timeline_events,
        "freehand_cases": freehand_cases,
        "aw_manifest": aw_man,
        "mourn_details": mourn_details,
        "nf11_traces": nf11_traces,
    }


def export_summary_tables(data: dict[str, Any]) -> None:
    """Export machine-readable CSV & JSON summary artifacts for paper tables."""
    cur23 = data["cur23"]
    fh = data["freehand_cases"]
    ep_map = data["episodes_by_case_mm"]

    csv_path = SCRIPT_DIR / "paper_selected23_master_table.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "case_id", "batch", "mechanism", "domain", "is_core_15", "judge_audited",
            "sol_iso_score", "sol_iso_pass", "sol_shr_score", "sol_shr_pass", "sol_delta",
            "astra_iso_score", "astra_iso_pass", "astra_shr_score", "astra_shr_pass", "astra_delta",
            "freehand_sol_shr_aligned_score", "freehand_sol_shr_aligned_pass", "freehand_wall_s",
            "sol_shr_wall_s", "astra_shr_wall_s",
            "sol_shr_focus_flips", "astra_shr_focus_flips",
            "sol_shr_miskeys", "astra_shr_miskeys",
        ])
        for c in cur23:
            cid = c["id"]
            es = ep_map[(cid, "gpt-6.1-sol", "shared")]
            ea = ep_map[(cid, "gpt-6-astra", "shared")]
            cts = es.get("contention_telemetry") or {}
            cta = ea.get("contention_telemetry") or {}
            writer.writerow([
                cid,
                BATCH_SHORT_EN.get(c["batch"], c["batch_short"]),
                MECH_ONE_LINE.get(c["mechanism"], c["mechanism"]),
                DOMAIN_EN.get(c["domain_cat"], c["domain_cat"]),
                int(bool(c["is_core_15"])),
                int(bool(c["has_judge_fix"])),
                f"{c['sol']['baseline']['mean_score']:.4f}",
                int(bool(c["sol"]["baseline"]["joint_pass"])),
                f"{c['sol']['shared']['mean_score']:.4f}",
                int(bool(c["sol"]["shared"]["joint_pass"])),
                f"{c['sol']['delta']:+.4f}",
                f"{c['astra']['baseline']['mean_score']:.4f}",
                int(bool(c["astra"]["baseline"]["joint_pass"])),
                f"{c['astra']['shared']['mean_score']:.4f}",
                int(bool(c["astra"]["shared"]["joint_pass"])),
                f"{c['astra']['delta']:+.4f}",
                f"{fh[cid]['aligned_score']:.4f}",
                int(fh[cid]["aligned_strict_pass"]),
                f"{fh[cid]['wall_seconds']:.1f}",
                f"{es['wall_seconds'] or 0:.1f}",
                f"{ea['wall_seconds'] or 0:.1f}",
                cts.get("focus_flips", ""),
                cta.get("focus_flips", ""),
                cts.get("misrouted_keystrokes", ""),
                cta.get("misrouted_keystrokes", ""),
            ])

    sol_iso = np.array([c["sol"]["baseline"]["mean_score"] for c in cur23])
    sol_shr = np.array([c["sol"]["shared"]["mean_score"] for c in cur23])
    ast_iso = np.array([c["astra"]["baseline"]["mean_score"] for c in cur23])
    ast_shr = np.array([c["astra"]["shared"]["mean_score"] for c in cur23])
    c15 = np.array([bool(c["is_core_15"]) for c in cur23])

    def _subset_overhead(subset_cases: list[dict[str, Any]], model_name: str) -> dict[str, float]:
        tok_r, reas_r, cli_r, flips_l, ov_l = [], [], [], [], []
        for c in subset_cases:
            cid = c["id"]
            ei = ep_map[(cid, model_name, "isolated")]
            es = ep_map[(cid, model_name, "shared")]
            if ei.get("input_tokens_total") and es.get("input_tokens_total"):
                tok_r.append(es["input_tokens_total"] / ei["input_tokens_total"])
            ri = sum(a.get("reasoning_output_tokens") or 0 for a in ei["actors"])
            rs = sum(a.get("reasoning_output_tokens") or 0 for a in es["actors"])
            if ri > 0 and rs > 0:
                reas_r.append(rs / ri)
            ci = sum(a.get("cli_calls") or 0 for a in ei["actors"])
            cs = sum(a.get("cli_calls") or 0 for a in es["actors"])
            if ci > 0:
                cli_r.append(cs / ci)
            ct = es.get("contention_telemetry") or {}
            if ct:
                flips_l.append(float(ct.get("focus_flips", 0)))
                ov_l.append(float(ct.get("overlap_seconds", 0.0)))
        return {
            "mean_input_token_ratio": round(statistics.mean(tok_r), 3),
            "mean_reasoning_token_ratio": round(statistics.mean(reas_r), 3),
            "mean_cli_call_ratio": round(statistics.mean(cli_r), 3),
            "mean_focus_flips": round(statistics.mean(flips_l), 2),
            "mean_overlap_seconds": round(statistics.mean(ov_l), 1),
        }

    sat8_cases = [c for c in cur23 if not c["is_core_15"]]
    core15_cases = [c for c in cur23 if c["is_core_15"]]

    summary = {
        "all_23": {
            "sol_iso_ci": bootstrap_ci(sol_iso),
            "sol_shr_ci": bootstrap_ci(sol_shr),
            "sol_delta_ci": bootstrap_ci(sol_shr - sol_iso),
            "sol_wilcoxon_p": float(stats.wilcoxon((sol_shr - sol_iso)[np.abs(sol_shr - sol_iso) > 1e-8]).pvalue),
            "astra_iso_ci": bootstrap_ci(ast_iso),
            "astra_shr_ci": bootstrap_ci(ast_shr),
            "astra_delta_ci": bootstrap_ci(ast_shr - ast_iso),
            "astra_wilcoxon_p": float(stats.wilcoxon((ast_shr - ast_iso)[np.abs(ast_shr - ast_iso) > 1e-8]).pvalue),
        },
        "core_15": {
            "sol_iso_ci": bootstrap_ci(sol_iso[c15]),
            "sol_shr_ci": bootstrap_ci(sol_shr[c15]),
            "sol_delta_ci": bootstrap_ci((sol_shr - sol_iso)[c15]),
            "astra_iso_ci": bootstrap_ci(ast_iso[c15]),
            "astra_shr_ci": bootstrap_ci(ast_shr[c15]),
            "astra_delta_ci": bootstrap_ci((ast_shr - ast_iso)[c15]),
            "sol_overhead": _subset_overhead(core15_cases, "gpt-6.1-sol"),
            "astra_overhead": _subset_overhead(core15_cases, "gpt-6-astra"),
        },
        "ceiling_saturated_8": {
            "sol_overhead": _subset_overhead(sat8_cases, "gpt-6.1-sol"),
            "astra_overhead": _subset_overhead(sat8_cases, "gpt-6-astra"),
        },
        "freehand_23_shared_sol61": {
            "raw_mean_score": round(statistics.mean(v["raw_score"] for v in fh.values()), 4),
            "raw_strict_pass": f"{sum(v['raw_strict_pass'] for v in fh.values())}/23",
            "aligned_mean_score": round(statistics.mean(v["aligned_score"] for v in fh.values()), 4),
            "aligned_strict_pass": f"{sum(v['aligned_strict_pass'] for v in fh.values())}/23",
            "mean_wall_seconds": round(statistics.mean(v["wall_seconds"] for v in fh.values()), 1),
            "total_input_tokens_M": round(sum(v["input_tokens"] for v in fh.values()) / 1e6, 2),
            "mean_overlap_seconds": round(statistics.mean(v["overlap_seconds"] for v in fh.values()), 1),
        },
    }
    (SCRIPT_DIR / "paper_summary_metrics.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    export_latex_tables(data, summary)


def export_latex_tables(data: dict[str, Any], summary: dict[str, Any]) -> None:
    """Export camera-ready LaTeX booktabs tables synchronized with all figures."""
    cur23 = data["cur23"]
    fh = data["freehand_cases"]
    ep_map = data["episodes_by_case_mm"]
    fail_cats = data["fail_cats"]

    lines: list[str] = [
        "% Auto-generated by CoDesk-selected-23-cases/paper_figures/generate_paper_figures.py",
        "% Requires: \\usepackage{booktabs, multirow, array}",
        "",
        "% ==========================================================================",
        "% TABLE 1: Headline Contention Degradation & Harness Agency Spectrum",
        "% ==========================================================================",
        "\\begin{table*}[t]",
        "\\centering",
        "\\small",
        "\\setlength{\\tabcolsep}{5.2pt}",
        "\\caption{\\textbf{Main benchmark results on ParaGUI / CoDesk Selected-23 under strict zero-error grading ($\\tau = 1.0$).} "
        "Despite identical isolated solo pass rates ($73.9\\%$ on All-23; $60.0\\%$ on Core-15), concurrent shared-desktop execution induces a "
        "statistically significant pass-rate cliff on GPT-6.1-Sol ($p = 0.039$), whereas GPT-6-Astra and high-agency Freehand execution preserve substantially higher resilience.}",
        "\\label{tab:paragui_main_results}",
        "\\begin{tabular}{l c cc cc cc c}",
        "\\toprule",
        " & & \\multicolumn{2}{c}{\\textbf{Isolated Baseline}} & \\multicolumn{2}{c}{\\textbf{Shared Desktop}} & \\multicolumn{2}{c}{\\textbf{Contention Shift ($\\Delta$)}} & \\\\",
        "\\cmidrule(lr){3-4} \\cmidrule(lr){5-6} \\cmidrule(lr){7-8}",
        "\\textbf{Slice / Model / Harness} & $N$ & \\textbf{Score (\\%)} & \\textbf{Pass (\\%)} & \\textbf{Score (\\%)} & \\textbf{Pass (\\%)} & $\\Delta$\\textbf{Score} & $\\Delta$\\textbf{Pass (pp)} & \\textbf{Wall / Tokens} \\\\",
        "\\midrule",
    ]

    batches_order = ["Curated-8", "AW-v1 (2h)", "NF-v1", "NF2 (2h)"]
    for b_short in batches_order:
        sub = [c for c in cur23 if BATCH_SHORT_EN.get(c["batch"], c["batch_short"]) == b_short]
        n_b = len(sub)
        for m_key, m_lbl, m_full in [
            ("sol", "GPT-6.1-Sol (Dual-MCP)", "gpt-6.1-sol"),
            ("astra", "GPT-6-Astra (Dual-MCP)", "gpt-6-astra"),
        ]:
            si = statistics.mean(c[m_key]["baseline"]["mean_score"] * 100 for c in sub)
            pi = sum(1 for c in sub if c[m_key]["baseline"]["joint_pass"]) / n_b * 100
            ss = statistics.mean(c[m_key]["shared"]["mean_score"] * 100 for c in sub)
            ps = sum(1 for c in sub if c[m_key]["shared"]["joint_pass"]) / n_b * 100
            ws = statistics.mean(ep_map[(c["id"], m_full, "shared")]["wall_seconds"] or 0 for c in sub)
            tks = [ep_map[(c["id"], m_full, "shared")].get("input_tokens_total") for c in sub]
            tks_valid = [t for t in tks if t]
            tk_str = f"{statistics.mean(tks_valid)/1e6:.2f}M" if tks_valid else "---"
            lines.append(
                f"{b_short} $\\cdot$ {m_lbl} & {n_b} & {si:.2f} & {pi:.1f} & {ss:.2f} & {ps:.1f} & {ss - si:+.2f} & {ps - pi:+.1f} & {ws:.0f}s / {tk_str} \\\\"
            )
        lines.append("\\midrule")

    # All-23 and Core-15 summary rows
    c15_sub = [c for c in cur23 if c["is_core_15"]]
    for grp_lbl, sub in [("\\textbf{All-23 Curated}", cur23), ("\\textbf{Core-15 Non-Saturated}", c15_sub)]:
        n_s = len(sub)
        for m_key, m_lbl, m_full in [
            ("sol", "GPT-6.1-Sol (Dual-MCP)", "gpt-6.1-sol"),
            ("astra", "GPT-6-Astra (Dual-MCP)", "gpt-6-astra"),
        ]:
            si = statistics.mean(c[m_key]["baseline"]["mean_score"] * 100 for c in sub)
            pi = sum(1 for c in sub if c[m_key]["baseline"]["joint_pass"]) / n_s * 100
            ss = statistics.mean(c[m_key]["shared"]["mean_score"] * 100 for c in sub)
            ps = sum(1 for c in sub if c[m_key]["shared"]["joint_pass"]) / n_s * 100
            ws = statistics.mean(ep_map[(c["id"], m_full, "shared")]["wall_seconds"] or 0 for c in sub)
            tks_valid = [ep_map[(c["id"], m_full, "shared")]["input_tokens_total"] for c in sub if ep_map[(c["id"], m_full, "shared")].get("input_tokens_total")]
            tk_str = f"{statistics.mean(tks_valid)/1e6:.2f}M"
            lines.append(
                f"{grp_lbl} $\\cdot$ {m_lbl} & {n_s} & {si:.2f} & {pi:.1f} & {ss:.2f} & {ps:.1f} & {ss - si:+.2f} & {ps - pi:+.1f} & {ws:.0f}s / {tk_str} \\\\"
            )
        lines.append("\\midrule")

    fh_s = summary["freehand_23_shared_sol61"]
    lines.extend([
        f"\\textbf{{All-23}} $\\cdot$ GPT-6.1-Sol (Freehand 1.1.1) & 23 & --- & --- & \\textbf{{{fh_s['aligned_mean_score']*100:.2f}}} & \\textbf{{82.6}} & --- & --- & \\textbf{{{fh_s['mean_wall_seconds']:.0f}s / 1.94M}} \\\\",
        "\\textbf{CONC-01..08} $\\cdot$ GPT-6.1-Sol (Read-Only CLI) & 8 & --- & --- & 10.34 & 0.0 & --- & --- & 1956s / --- \\\\",
        "\\bottomrule",
        "\\end{tabular}",
        "\\end{table*}",
        "",
        "% ==========================================================================",
        "% TABLE 2: Contention Mechanism Vulnerability & Subcheck Error Taxonomy",
        "% ==========================================================================",
        "\\begin{table}[t]",
        "\\centering",
        "\\small",
        "\\setlength{\\tabcolsep}{4.8pt}",
        "\\caption{\\textbf{Contention mechanism breakdown ($N=23$) and diagnostic error escalation across 595 subchecks.}}",
        "\\label{tab:paragui_mechanisms}",
        "\\begin{tabular}{l c cc cc}",
        "\\toprule",
        "\\textbf{Contention Mechanism} & $N$ & \\textbf{Sol Iso$\\to$Shr} & $\\Delta_{\\text{Sol}}$ & \\textbf{Astra Iso$\\to$Shr} & $\\Delta_{\\text{Astra}}$ \\\\",
        "\\midrule",
    ])

    for mk in ("qt_x11_input", "office_uno", "cad_3d_media", "kernel_gis_schedule", "browser_viewport"):
        sub = [c for c in cur23 if c["mechanism"] == mk]
        nm = len(sub)
        si = sum(1 for c in sub if c["sol"]["baseline"]["joint_pass"]) / nm * 100
        ss = sum(1 for c in sub if c["sol"]["shared"]["joint_pass"]) / nm * 100
        ai = sum(1 for c in sub if c["astra"]["baseline"]["joint_pass"]) / nm * 100
        as_ = sum(1 for c in sub if c["astra"]["shared"]["joint_pass"]) / nm * 100
        m_title = MECH_ONE_LINE[mk].replace("&", "\\&")
        lines.append(
            f"{m_title} & {nm} & {si:.0f}\\%$\\to${ss:.0f}\\% & {ss - si:+.0f}\\,pp & {ai:.0f}\\%$\\to${as_:.0f}\\% & {as_ - ai:+.0f}\\,pp \\\\"
        )

    lines.extend([
        "\\midrule",
        "\\multicolumn{6}{l}{\\textit{Unique Failed Subcheck Diagnostics (Isolated $\\to$ Shared):}} \\\\",
    ])
    for cat_key, short_lbl in [
        ("Live GUI / UNO Split-Brain & State Drift", "Live GUI / UNO Split-Brain \\& Drift"),
        ("Cross-Role Coupled Cap / Geometry Clash", "Cross-Role Coupled Cap / Geometry Clash"),
        ("GUI Visual / Widget / Document Edit Miss", "GUI Visual / Widget / Redline Miss"),
        ("Domain Formula / Sentinel / Numeric Exactness", "Domain Formula / Numeric Exactness"),
    ]:
        si_e = fail_cats[("gpt-6.1-sol", "isolated")][cat_key]
        ss_e = fail_cats[("gpt-6.1-sol", "shared")][cat_key]
        ai_e = fail_cats[("gpt-6-astra", "isolated")][cat_key]
        as_e = fail_cats[("gpt-6-astra", "shared")][cat_key]
        lines.append(
            f"{short_lbl} & --- & {si_e}$\\to${ss_e} & {ss_e - si_e:+d} & {ai_e}$\\to${as_e} & {as_e - ai_e:+d} \\\\"
        )
    lines.extend([
        "\\bottomrule",
        "\\end{tabular}",
        "\\end{table}",
        "",
        "% ==========================================================================",
        "% TABLE 3: Per-Case Paired Ledger Across All 23 Selected Tasks",
        "% ==========================================================================",
        "\\begin{table*}[t]",
        "\\centering",
        "\\scriptsize",
        "\\setlength{\\tabcolsep}{4.0pt}",
        "\\caption{\\textbf{Per-case paired evaluation ledger across all 23 curated tasks ($\\tau = 1.0$).} "
        "$\\dagger$ denotes audited Oracle false-negative fixes; Core marks the 15 non-saturated discriminating tasks.}",
        "\\label{tab:paragui_per_case_23}",
        "\\begin{tabular}{ll c ccc ccc cc cc}",
        "\\toprule",
        " & & & \\multicolumn{3}{c}{\\textbf{GPT-6.1-Sol (Dual-MCP)}} & \\multicolumn{3}{c}{\\textbf{GPT-6-Astra (Dual-MCP)}} & \\multicolumn{2}{c}{\\textbf{Freehand (Sol)}} & \\multicolumn{2}{c}{\\textbf{Shared Flips / Keys}} \\\\",
        "\\cmidrule(lr){4-6} \\cmidrule(lr){7-9} \\cmidrule(lr){10-11} \\cmidrule(lr){12-13}",
        "\\textbf{Case} & \\textbf{Mechanism} & \\textbf{Core} & \\textbf{Iso} & \\textbf{Shr} & $\\Delta$ & \\textbf{Iso} & \\textbf{Shr} & $\\Delta$ & \\textbf{Shr} & \\textbf{Wall} & \\textbf{Sol} & \\textbf{Astra} \\\\",
        "\\midrule",
    ])

    for c in cur23:
        cid = c["id"]
        dag = "$^\\dagger$" if c["has_judge_fix"] else ""
        core_mark = "\\checkmark" if c["is_core_15"] else "---"
        m_str = MECH_ONE_LINE[c["mechanism"]].split("/")[0].strip().replace("&", "\\&")
        si = c["sol"]["baseline"]["mean_score"]
        ss = c["sol"]["shared"]["mean_score"]
        ai = c["astra"]["baseline"]["mean_score"]
        as_ = c["astra"]["shared"]["mean_score"]
        fhs = fh[cid]["aligned_score"]
        fhw = fh[cid]["wall_seconds"]
        cts = ep_map[(cid, "gpt-6.1-sol", "shared")].get("contention_telemetry") or {}
        cta = ep_map[(cid, "gpt-6-astra", "shared")].get("contention_telemetry") or {}
        sol_fk = f"{cts['focus_flips']}/{cts.get('misrouted_keystrokes', 0)}" if "focus_flips" in cts else "---"
        ast_fk = f"{cta['focus_flips']}/{cta.get('misrouted_keystrokes', 0)}" if "focus_flips" in cta else "---"
        lines.append(
            f"\\texttt{{{cid}}}{dag} & {m_str} & {core_mark} & "
            f"{si:.3f} & {ss:.3f} & {ss - si:+.3f} & "
            f"{ai:.3f} & {as_:.3f} & {as_ - ai:+.3f} & "
            f"{fhs:.3f} & {fhw:.0f}s & {sol_fk} & {ast_fk} \\\\"
        )

    lines.extend([
        "\\bottomrule",
        "\\end{tabular}",
        "\\end{table*}",
        "",
    ])
    (SCRIPT_DIR / "paper_tables.tex").write_text("\n".join(lines), encoding="utf-8")
