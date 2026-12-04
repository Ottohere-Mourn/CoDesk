"""FontForge + `fontTools` adapter modeled on Glyphs Python SDK & FontLab Scripting."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
from typing import Any, Callable

from open_app_interfaces.types import (
    AppAdapter,
    CommercialCounterpartSpec,
    FormatPolicy,
    OperationSpec,
)

_FONTFORGE_WORKER = r"""
import json, os, sys
from pathlib import Path
import fontforge

def count_glyph_segments(glyph):
    total = 0
    fg = glyph.foreground
    for contour in fg:
        total += len(contour)
    return total

def main():
    req = json.loads(sys.stdin.read())
    op = req["op"]
    target = Path(req["path"]).resolve()

    if op == "create_sample_sfd":
        src_ttf = Path(req.get("seed_ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"))
        f = fontforge.open(str(src_ttf))
        f.fontname = req.get("fontname", "AeroHUDMaster")
        f.familyname = req.get("familyname", "AeroHUD Master")
        f.fullname = req.get("fullname", "AeroHUD Master Regular")
        target.parent.mkdir(parents=True, exist_ok=True)
        f.save(str(target))
        f.close()
        os.chmod(target, 0o600)
        print(json.dumps({"saved_sfd": str(target)}))
        return

    if not target.is_file():
        raise FileNotFoundError(str(target))
    f = fontforge.open(str(target))
    try:
        if op == "inspect_sfd":
            glyph_names = req.get("glyphs") or ["zero", "one", "two", "degree", "plusminus", "A", "V"]
            g_out = {}
            for gname in glyph_names:
                if gname in f:
                    g = f[gname]
                    g_out[gname] = {
                        "unicode": g.unicode,
                        "width": int(g.width),
                        "segments": count_glyph_segments(g),
                    }
            print(json.dumps({
                "fontname": f.fontname,
                "familyname": f.familyname,
                "em": int(f.em),
                "ascent": int(f.ascent),
                "descent": int(f.descent),
                "glyphs": g_out,
            }))
            return

        if op == "set_metrics_and_compile":
            if "ascent" in req:
                f.ascent = int(req["ascent"])
            if "descent" in req:
                f.descent = int(req["descent"])
            updated = {}
            for gname, width_val in (req.get("glyph_widths") or {}).items():
                if gname not in f:
                    raise KeyError(f"Glyph '{gname}' not found in font")
                f[gname].width = int(width_val)
                updated[gname] = int(f[gname].width)
            f.save(str(target))
            os.chmod(target, 0o600)
            compiled_path = None
            if req.get("compile_output"):
                out_p = Path(str(req["compile_output"])).resolve()
                out_p.parent.mkdir(parents=True, exist_ok=True)
                f.generate(str(out_p))
                compiled_path = str(out_p)
            print(json.dumps({"saved_sfd": str(target), "updated_widths": updated, "compiled_output": compiled_path}))
            return

        raise ValueError(f"Unknown FontForge op: {op}")
    finally:
        f.close()

if __name__ == "__main__":
    main()
"""


class FontForgeAdapter(AppAdapter):
    spec = CommercialCounterpartSpec(
        app_id="fontforge",
        open_source_app="FontForge (.sfd Native Typeface Engine) + fontTools (.otf/.ttf Inspector)",
        commercial_counterparts=(
            "Glyphs 3 Python SDK (`GSFont` / `GSGlyph` / `GSLayer`)",
            "FontLab 8 Python Scripting API",
        ),
        commercial_format_and_sdk=(
            "Glyphs and FontLab expose glyph advance-width, vertical OS/2 metrics, kerning, "
            "and OpenType binary generation via official Python objects."
        ),
        oss_raw_bypass_risk=(
            ".sfd is plaintext ASCII; regex-editing `Width:` lines skips spline validation, "
            "leaves compiled .otf/.ttf out of sync, or corrupts `hmtx`/`OS/2` tables."
        ),
        format_policy=FormatPolicy.OPAQUE_ENGINE_MANAGED,
        interface_scope=(
            "create_sample_sfd & inspect_sfd (UPM, ascent/descent, glyph widths & contour segment counts)",
            "set_metrics_and_compile (updates widths & vertical metrics via native FontForge and compiles .otf/.ttf)",
            "inspect_compiled_opentype (verifies binary `head`, `OS/2`, and `hmtx` tables via `fontTools`)",
        ),
        gui_indispensable_scope=(
            "Bezier outline optical curve tuning, kerning pair visual proofing, and live UI rendering verification.",
        ),
    )

    def operations(self) -> list[OperationSpec]:
        return [
            OperationSpec(
                name="create_sample_sfd",
                summary="Create a native FontForge .sfd master from a seed font for studio workflows.",
                mutates_file=True,
                respects_live_gui_lock=True,
                parameters_schema={"type": "object", "required": ["path"], "properties": {"path": {"type": "string"}}},
            ),
            OperationSpec(
                name="inspect_sfd",
                summary="Inspect UPM, ascent, descent, glyph advance widths, and contour segments in .sfd.",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={"type": "object", "required": ["path"], "properties": {"path": {"type": "string"}, "glyphs": {"type": "array", "items": {"type": "string"}}}},
            ),
            OperationSpec(
                name="set_metrics_and_compile",
                summary="Set glyph advance widths and vertical metrics in .sfd and compile .otf/.ttf (blocked if open in live FontForge GUI).",
                mutates_file=True,
                respects_live_gui_lock=True,
                parameters_schema={
                    "type": "object",
                    "required": ["path"],
                    "properties": {
                        "path": {"type": "string"},
                        "ascent": {"type": "integer"},
                        "descent": {"type": "integer"},
                        "glyph_widths": {"type": "object"},
                        "compile_output": {"type": "string"},
                    },
                },
            ),
            OperationSpec(
                name="inspect_compiled_opentype",
                summary="Verify binary .otf/.ttf `head`, `hhea`, `OS/2`, and `hmtx` glyph metrics via `fontTools`.",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["font_path"],
                    "properties": {"font_path": {"type": "string"}, "glyphs": {"type": "array", "items": {"type": "string"}}},
                },
            ),
        ]

    def _dispatch_map(self) -> dict[str, Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]]:
        return {
            "create_sample_sfd": lambda p, c: self._run_ff({"op": "create_sample_sfd", **p}),
            "inspect_sfd": lambda p, c: self._run_ff({"op": "inspect_sfd", **p}),
            "set_metrics_and_compile": lambda p, c: self._run_ff({"op": "set_metrics_and_compile", **p}),
            "inspect_compiled_opentype": self._inspect_opentype,
        }

    def _run_ff(self, payload: dict[str, Any], timeout_s: int = 90) -> dict[str, Any]:
        runner = ["python3", "-c", _FONTFORGE_WORKER]
        try:
            __import__("fontforge")
        except Exception:
            ff_bin = shutil.which("fontforge")
            if not ff_bin:
                raise RuntimeError("Neither Python `fontforge` module nor `fontforge` CLI is installed")
            runner = [ff_bin, "-quiet", "-lang=py", "-c", _FONTFORGE_WORKER]
        cp = subprocess.run(
            runner,
            input=json.dumps(payload, ensure_ascii=False),
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
        if cp.returncode != 0:
            raise RuntimeError(f"FontForge worker failed (rc={cp.returncode}): {(cp.stdout + cp.stderr)[-800:]}")
        lines = [ln for ln in cp.stdout.splitlines() if ln.strip().startswith("{")]
        if not lines:
            raise RuntimeError(f"FontForge emitted no JSON: {cp.stdout[-400:]}")
        return json.loads(lines[-1])

    def _inspect_opentype(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        from fontTools.ttLib import TTFont

        fp = Path(str(params["font_path"])).resolve()
        if not fp.is_file():
            raise FileNotFoundError(str(fp))
        tt = TTFont(str(fp))
        try:
            upm = int(tt["head"].unitsPerEm)
            os2 = tt["OS/2"]
            hmtx = tt["hmtx"].metrics
            g_list = params.get("glyphs") or ["zero", "one", "degree", "plusminus"]
            widths = {g: int(hmtx[g][0]) for g in g_list if g in hmtx}
            return {
                "units_per_em": upm,
                "os2_win_ascent": int(os2.usWinAscent),
                "os2_win_descent": int(os2.usWinDescent),
                "tables": sorted(tt.keys()),
                "glyph_advance_widths": widths,
            }
        finally:
            tt.close()
