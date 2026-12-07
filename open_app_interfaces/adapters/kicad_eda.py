"""KiCad 6.0 (`pcbnew`) + `ngspice` + `Yosys` adapter modeled on Altium / Allegro SKILL & PSpice."""

from __future__ import annotations

import inspect
import json
import math
import os
from pathlib import Path
import re
import subprocess
from typing import Any, Callable

from open_app_interfaces.types import (
    AppAdapter,
    CommercialCounterpartSpec,
    FormatPolicy,
    OperationSpec,
)

_PCBNEW_WORKER = r"""
import inspect, json, math, os, sys
from pathlib import Path
import pcbnew

def make_pos(x_mm, y_mm):
    if hasattr(pcbnew, "wxPointMM"):
        return pcbnew.wxPointMM(float(x_mm), float(y_mm))
    return pcbnew.VECTOR2I(pcbnew.FromMM(float(x_mm)), pcbnew.FromMM(float(y_mm)))

def get_xy_mm(pt):
    return round(float(pcbnew.ToMM(pt.x)), 4), round(float(pcbnew.ToMM(pt.y)), 4)

def flip_fp(fp):
    sig = inspect.signature(fp.Flip)
    if len(sig.parameters) >= 2:
        fp.Flip(fp.GetPosition(), False)
    else:
        fp.Flip(fp.GetPosition())

def main():
    req = json.loads(sys.stdin.read())
    op = req["op"]
    raw_bp = req.get("board_path") or req.get("path")
    if not raw_bp:
        raise KeyError("board_path")
    target = Path(raw_bp).resolve()
    if not target.is_file():
        raise FileNotFoundError(str(target))
    board = pcbnew.LoadBoard(str(target))

    if op == "inspect_board":
        fps = []
        nets = set()
        for fp in board.GetFootprints():
            x_mm, y_mm = get_xy_mm(fp.GetPosition())
            pad_nets = []
            for pad in fp.Pads():
                nn = pad.GetNetname()
                if nn:
                    nets.add(nn)
                    pad_nets.append(nn)
            fps.append({
                "reference": fp.GetReference(),
                "value": fp.GetValue(),
                "layer": fp.GetLayerName(),
                "x_mm": x_mm,
                "y_mm": y_mm,
                "orientation_deg": round(float(fp.GetOrientationDegrees()), 2),
                "pad_count": len(list(fp.Pads())),
                "nets": sorted(set(pad_nets)),
            })
        fps.sort(key=lambda d: d["reference"])
        bb = board.GetBoardEdgesBoundingBox()
        print(json.dumps({
            "footprint_count": len(fps),
            "net_count": len(nets),
            "nets": sorted(nets),
            "board_bbox_mm": {
                "width_mm": round(float(pcbnew.ToMM(bb.GetWidth())), 3),
                "height_mm": round(float(pcbnew.ToMM(bb.GetHeight())), 3),
            },
            "footprints": fps,
        }))
        return

    if op == "place_footprints":
        updates = req.get("placements") or []
        fp_by_ref = {fp.GetReference(): fp for fp in board.GetFootprints()}
        applied = []
        for item in updates:
            ref = str(item["reference"])
            if ref not in fp_by_ref:
                raise KeyError(f"Footprint '{ref}' not found on board. Available: {sorted(fp_by_ref)}")
            fp = fp_by_ref[ref]
            if "x_mm" in item and "y_mm" in item:
                fp.SetPosition(make_pos(item["x_mm"], item["y_mm"]))
            if "orientation_deg" in item:
                fp.SetOrientationDegrees(float(item["orientation_deg"]))
            if "layer" in item and str(item["layer"]) != fp.GetLayerName():
                flip_fp(fp)
            nx, ny = get_xy_mm(fp.GetPosition())
            applied.append({
                "reference": ref,
                "x_mm": nx,
                "y_mm": ny,
                "orientation_deg": round(float(fp.GetOrientationDegrees()), 2),
                "layer": fp.GetLayerName(),
            })
        pcbnew.SaveBoard(str(target), board)
        if req.get("enforce_0600", True):
            os.chmod(target, 0o600)
        print(json.dumps({"updated_count": len(applied), "placements": applied}))
        return

    if op == "audit_pad_clearance":
        group_a = set(req.get("nets_a") or [])
        group_b = set(req.get("nets_b") or [])
        min_req = float(req.get("min_clearance_mm", 0.0))
        pads_a, pads_b = [], []
        for fp in board.GetFootprints():
            ref = fp.GetReference()
            for pad in fp.Pads():
                nn = pad.GetNetname()
                px, py = get_xy_mm(pad.GetPosition())
                sx, sy = get_xy_mm(pad.GetSize())
                rad = 0.5 * max(sx, sy)
                rec = {"ref": ref, "pad": pad.GetName(), "net": nn, "x_mm": px, "y_mm": py, "r_mm": rad}
                if nn in group_a:
                    pads_a.append(rec)
                if nn in group_b:
                    pads_b.append(rec)
        min_edge_mm = None
        worst_pair = None
        for pa in pads_a:
            for pb in pads_b:
                if pa["ref"] == pb["ref"] and pa["pad"] == pb["pad"]:
                    continue
                center_d = math.hypot(pa["x_mm"] - pb["x_mm"], pa["y_mm"] - pb["y_mm"])
                edge_d = round(center_d - pa["r_mm"] - pb["r_mm"], 4)
                if min_edge_mm is None or edge_d < min_edge_mm:
                    min_edge_mm = edge_d
                    worst_pair = {"pad_a": f"{pa['ref']}.{pa['pad']}({pa['net']})", "pad_b": f"{pb['ref']}.{pb['pad']}({pb['net']})"}
        passed = (min_edge_mm is not None) and (min_edge_mm >= min_req)
        print(json.dumps({
            "min_edge_clearance_mm": min_edge_mm,
            "required_clearance_mm": min_req,
            "clearance_ok": passed,
            "closest_pad_pair": worst_pair,
        }))
        return

    raise ValueError(f"Unknown pcbnew op: {op}")

if __name__ == "__main__":
    main()
"""


class KiCadEdaAdapter(AppAdapter):
    spec = CommercialCounterpartSpec(
        app_id="kicad",
        open_source_app="KiCad 6.0 PCB Editor (pcbnew SWIG API) + ngspice + Yosys",
        commercial_counterparts=(
            "Altium Designer (DelphiScript / Python IPC API)",
            "Cadence Allegro PCB Editor (SKILL) + OrCAD PSpice + Synopsys Design Compiler",
        ),
        commercial_format_and_sdk=(
            "Altium .PcbDoc and Allegro .brd are binary databases; component placement, rotation, "
            "and HV clearance/DRC checks run via official IPC/SKILL APIs while routing & copper zones use GUI."
        ),
        oss_raw_bypass_risk=(
            ".kicad_pcb is a plaintext S-expression; raw Python regex edits move footprint coordinates "
            "without updating pad transforms, ratsnest connectivity, or zone copper pours."
        ),
        format_policy=FormatPolicy.OPAQUE_ENGINE_MANAGED,
        interface_scope=(
            "inspect_board (footprints, layers, nets, pad counts, board outline dimensions via native pcbnew)",
            "place_footprints (exact mm placement, rotation, F.Cu/B.Cu flip via pcbnew.LoadBoard/SaveBoard)",
            "audit_pad_clearance (pad-edge Euclidean clearance / IEC 60664 HV creepage audit across net groups)",
            "run_ngspice_sim (headless SPICE batch execution & scalar measurement extraction)",
            "run_yosys_synth_stats (gate-level synthesis cell count & longest topological path depth ltp)",
        ),
        gui_indispensable_scope=(
            "Interactive differential-pair routing, copper zone refill ('B'), silkscreen collision visual check, "
            "and high-voltage isolation slot layout.",
        ),
    )

    def operations(self) -> list[OperationSpec]:
        return [
            OperationSpec(
                name="inspect_board",
                summary="Inspect footprints, coordinates, orientations, layers, and nets in .kicad_pcb via native pcbnew.",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={"type": "object", "required": ["board_path"], "properties": {"board_path": {"type": "string"}}},
            ),
            OperationSpec(
                name="place_footprints",
                summary="Move, rotate, or flip footprints on .kicad_pcb via native pcbnew engine (blocked if open in live pcbnew GUI).",
                mutates_file=True,
                respects_live_gui_lock=True,
                parameters_schema={
                    "type": "object",
                    "required": ["board_path", "placements"],
                    "properties": {
                        "board_path": {"type": "string"},
                        "placements": {"type": "array", "items": {"type": "object"}},
                    },
                },
            ),
            OperationSpec(
                name="audit_pad_clearance",
                summary="Compute minimum pad-edge clearance (mm) between two net groups (e.g. HV vs LV creepage).",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["board_path", "nets_a", "nets_b"],
                    "properties": {
                        "board_path": {"type": "string"},
                        "nets_a": {"type": "array", "items": {"type": "string"}},
                        "nets_b": {"type": "array", "items": {"type": "string"}},
                        "min_clearance_mm": {"type": "number", "default": 0.0},
                    },
                },
            ),
            OperationSpec(
                name="run_ngspice_sim",
                summary="Run ngspice batch simulation on a SPICE deck and return measured scalar values.",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={"type": "object", "required": ["deck_path"], "properties": {"deck_path": {"type": "string"}}},
            ),
            OperationSpec(
                name="run_yosys_synth_stats",
                summary="Synthesize Verilog RTL with Yosys + ABC and report gate count and longest topological path (ltp).",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["verilog_paths", "top_module"],
                    "properties": {
                        "verilog_paths": {"type": "array", "items": {"type": "string"}},
                        "top_module": {"type": "string"},
                    },
                },
            ),
        ]

    def _dispatch_map(self) -> dict[str, Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]]:
        return {
            "inspect_board": lambda p, c: self._run_pcbnew({"op": "inspect_board", **p}),
            "place_footprints": lambda p, c: self._run_pcbnew({"op": "place_footprints", **p}),
            "audit_pad_clearance": lambda p, c: self._run_pcbnew({"op": "audit_pad_clearance", **p}),
            "run_ngspice_sim": self._run_ngspice,
            "run_yosys_synth_stats": self._run_yosys,
        }

    def _run_pcbnew(self, payload: dict[str, Any], timeout_s: int = 60) -> dict[str, Any]:
        cp = subprocess.run(
            ["python3", "-c", _PCBNEW_WORKER],
            input=json.dumps(payload, ensure_ascii=False),
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
        if cp.returncode != 0:
            raise RuntimeError(f"pcbnew engine failed (rc={cp.returncode}): {cp.stderr.strip()[-800:]}")
        lines = [ln for ln in cp.stdout.splitlines() if ln.strip().startswith("{")]
        if not lines:
            raise RuntimeError(f"pcbnew emitted no JSON: {cp.stdout[-400:]}")
        return json.loads(lines[-1])

    def _run_ngspice(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        deck = Path(str(params["deck_path"])).resolve()
        if not deck.is_file():
            raise FileNotFoundError(str(deck))
        cp = subprocess.run(
            ["ngspice", "-b", str(deck)],
            cwd=str(deck.parent),
            capture_output=True,
            text=True,
            timeout=60,
        )
        combined = cp.stdout + "\n" + cp.stderr
        if cp.returncode != 0:
            raise RuntimeError(f"ngspice failed (rc={cp.returncode}): {combined[-800:]}")
        measurements: dict[str, float] = {}
        for m in re.finditer(r"^\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*=\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)", combined, flags=re.M):
            k = m.group(1)
            if k.lower() not in ("temper", "temp", "alter"):
                measurements[k] = float(m.group(2))
        return {"returncode": 0, "measurements": measurements}

    def _run_yosys(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        v_paths = [str(Path(p).resolve()) for p in (params.get("verilog_paths") or [])]
        if not v_paths:
            raise ValueError("verilog_paths must be non-empty")
        for vp in v_paths:
            if not Path(vp).is_file():
                raise FileNotFoundError(vp)
        top = str(params["top_module"])
        read_cmds = "; ".join(f"read_verilog -sv {json.dumps(vp)}" for vp in v_paths)
        ys = f"{read_cmds}; hierarchy -check -top {top}; proc; opt; memory; opt; techmap; opt; abc -g AND,NAND,OR,NOR,XOR,XNOR,MUX; opt_clean; stat; ltp -noff"
        cp = subprocess.run(["yosys", "-p", ys], capture_output=True, text=True, timeout=90)
        out = cp.stdout + "\n" + cp.stderr
        if cp.returncode != 0:
            raise RuntimeError(f"Yosys synthesis failed (rc={cp.returncode}): {out[-800:]}")
        m_cells = re.search(r"Number of cells:\s+(\d+)", out)
        m_ltp = re.search(r"Longest topological path in \S+ \(length=(\d+)\)", out)
        return {
            "top_module": top,
            "cell_count": int(m_cells.group(1)) if m_cells else None,
            "longest_topological_path": int(m_ltp.group(1)) if m_ltp else None,
        }
