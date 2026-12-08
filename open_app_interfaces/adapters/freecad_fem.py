"""FreeCAD 0.20 + CalculiX (`ccx`) adapter modeled on SolidWorks FeatureManager API & ANSYS Scripting."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Any, Callable

from open_app_interfaces.types import (
    AppAdapter,
    CommercialCounterpartSpec,
    FormatPolicy,
    OperationSpec,
)

_FREECAD_WORKER = r"""
import json, os, sys
from pathlib import Path

for p in ("/usr/lib/freecad-python3/lib", "/usr/lib/freecad/lib", "/usr/lib64/freecad/lib"):
    if os.path.isdir(p) and p not in sys.path:
        sys.path.append(p)

import FreeCAD
import Part

def obj_summary(obj):
    rec = {
        "name": obj.Name,
        "label": obj.Label,
        "type_id": obj.TypeId,
    }
    if hasattr(obj, "Shape") and obj.Shape and not obj.Shape.isNull():
        sh = obj.Shape
        bb = sh.BoundBox
        rec["is_valid"] = bool(sh.isValid())
        rec["volume_mm3"] = round(float(sh.Volume), 4)
        rec["area_mm2"] = round(float(sh.Area), 4)
        if sh.Volume > 1e-9 and hasattr(sh, "CenterOfMass"):
            cm = sh.CenterOfMass
            rec["center_of_mass_mm"] = [round(float(cm.x), 4), round(float(cm.y), 4), round(float(cm.z), 4)]
        rec["bbox_mm"] = {
            "xMin": round(float(bb.XMin), 4),
            "yMin": round(float(bb.YMin), 4),
            "zMin": round(float(bb.ZMin), 4),
            "xMax": round(float(bb.XMax), 4),
            "yMax": round(float(bb.YMax), 4),
            "zMax": round(float(bb.ZMax), 4),
        }
    return rec

def main():
    req = json.loads(sys.stdin.read())
    op = req["op"]
    target = Path(req["path"]).resolve()

    if op == "create_parametric_assembly":
        target.parent.mkdir(parents=True, exist_ok=True)
        doc = FreeCAD.newDocument("ParametricAssy")
        sp = doc.addObject("Spreadsheet::Sheet", "Params")
        for cell_ref, val in (req.get("spreadsheet_cells") or {}).items():
            sp.set(str(cell_ref), str(val))
        for alias_name, cell_ref in (req.get("spreadsheet_aliases") or {}).items():
            sp.setAlias(str(cell_ref), str(alias_name))
        doc.recompute()
        for prim in (req.get("primitives") or []):
            kind = prim["kind"]
            name = prim["name"]
            if kind == "cylinder":
                o = doc.addObject("Part::Cylinder", name)
                if "radius_expr" in prim:
                    o.setExpression("Radius", str(prim["radius_expr"]))
                elif "radius_mm" in prim:
                    o.Radius = float(prim["radius_mm"])
                if "height_expr" in prim:
                    o.setExpression("Height", str(prim["height_expr"]))
                elif "height_mm" in prim:
                    o.Height = float(prim["height_mm"])
            elif kind == "box":
                o = doc.addObject("Part::Box", name)
                for attr, k_expr, k_val in (("Length", "length_expr", "length_mm"), ("Width", "width_expr", "width_mm"), ("Height", "height_expr", "height_mm")):
                    if k_expr in prim:
                        o.setExpression(attr, str(prim[k_expr]))
                    elif k_val in prim:
                        setattr(o, attr, float(prim[k_val]))
            else:
                raise ValueError(f"Unsupported primitive kind: {kind}")
            if "offset_xyz" in prim:
                ox, oy, oz = [float(v) for v in prim["offset_xyz"]]
                o.Placement.Base = FreeCAD.Vector(ox, oy, oz)
        doc.recompute()
        doc.saveAs(str(target))
        FreeCAD.closeDocument(doc.Name)
        if req.get("enforce_0600", True):
            os.chmod(target, 0o600)
        print(json.dumps({"saved_path": str(target)}))
        return

    if not target.is_file():
        raise FileNotFoundError(str(target))
    doc = FreeCAD.openDocument(str(target))
    try:
        if op == "inspect_model":
            doc.recompute()
            objs = [obj_summary(o) for o in doc.Objects]
            sheets = {}
            for o in doc.Objects:
                if o.TypeId == "Spreadsheet::Sheet":
                    cells = {}
                    for col in "ABCDEF":
                        for row in range(1, 35):
                            ref = f"{col}{row}"
                            try:
                                val = o.getContents(ref)
                            except Exception:
                                val = ""
                            if val:
                                ev = None
                                try:
                                    ev = o.get(ref)
                                    if hasattr(ev, "Value"):
                                        ev = float(ev.Value)
                                except Exception:
                                    ev = None
                                cells[ref] = {"contents": val, "evaluated": ev}
                    sheets[o.Name] = cells
            print(json.dumps({"object_count": len(objs), "objects": objs, "spreadsheets": sheets}))
            return

        if op == "set_params_and_recompute":
            sheet_name = req.get("sheet_name", "Params")
            sp = doc.getObject(sheet_name)
            for k, v in (req.get("spreadsheet_updates") or {}).items():
                if sp is None:
                    raise ValueError(f"Spreadsheet '{sheet_name}' not found")
                sp.set(str(k), str(v))
            for obj_name, prop_map in (req.get("object_updates") or {}).items():
                o = doc.getObject(obj_name)
                if o is None:
                    raise ValueError(f"Object '{obj_name}' not found")
                for pk, pv in prop_map.items():
                    if pk == "offset_xyz":
                        ox, oy, oz = [float(x) for x in pv]
                        o.Placement.Base = FreeCAD.Vector(ox, oy, oz)
                    elif pk == "rotation_axis_deg":
                        ax, ay, az, deg = [float(x) for x in pv]
                        o.Placement.Rotation = FreeCAD.Rotation(FreeCAD.Vector(ax, ay, az), deg)
                    elif pk == "expressions" and isinstance(pv, dict):
                        for ek, ev in pv.items():
                            o.setExpression(str(ek), str(ev))
                    else:
                        setattr(o, pk, pv)
            recomp_count = doc.recompute()
            bad = [o.Name for o in doc.Objects if "Invalid" in list(o.State)]
            if bad:
                raise RuntimeError(f"FreeCAD recompute produced invalid objects: {bad}")
            doc.save()
            if req.get("enforce_0600", True):
                os.chmod(target, 0o600)
            objs = [obj_summary(o) for o in doc.Objects]
            print(json.dumps({"recomputed_objects": int(recomp_count), "objects": objs}))
            return

        if op == "check_boolean_interference":
            oa = doc.getObject(req["object_a"])
            ob = doc.getObject(req["object_b"])
            if oa is None or ob is None:
                raise ValueError("Both object_a and object_b must exist in document")
            doc.recompute()
            sa, sb = oa.Shape, ob.Shape
            common_sh = sa.common(sb)
            clash_vol = round(float(common_sh.Volume), 5)
            min_dist = round(float(sa.distToShape(sb)[0]), 5)
            print(json.dumps({
                "object_a": oa.Name,
                "object_b": ob.Name,
                "interference_volume_mm3": clash_vol,
                "min_clearance_mm": min_dist,
                "interference_free": clash_vol <= 1e-4,
            }))
            return

        if op == "export_step":
            out_step = Path(req["output_step"]).resolve()
            out_step.parent.mkdir(parents=True, exist_ok=True)
            names = req.get("object_names") or [o.Name for o in doc.Objects if hasattr(o, "Shape") and not o.Shape.isNull()]
            exp_objs = [doc.getObject(n) for n in names if doc.getObject(n) is not None]
            if not exp_objs:
                raise ValueError("No exportable solid objects matched")
            doc.recompute()
            Part.export(exp_objs, str(out_step))
            re_sh = Part.read(str(out_step))
            print(json.dumps({
                "output_step": str(out_step),
                "exported_count": len(exp_objs),
                "step_verified_volume_mm3": round(float(re_sh.Volume), 4),
                "step_is_valid": bool(re_sh.isValid()),
            }))
            return

        raise ValueError(f"Unknown FreeCAD worker op: {op}")
    finally:
        FreeCAD.closeDocument(doc.Name)

if __name__ == "__main__":
    main()
"""


class FreeCADFemAdapter(AppAdapter):
    spec = CommercialCounterpartSpec(
        app_id="freecad",
        open_source_app="FreeCAD 0.20 (OpenCASCADE B-Rep + Spreadsheet) + CalculiX ccx 2.x",
        commercial_counterparts=(
            "SolidWorks (IModelDoc2 / FeatureManager COM API)",
            "Autodesk Inventor API / ANSYS Mechanical Batch Scripting",
        ),
        commercial_format_and_sdk=(
            "Proprietary binary .sldprt/.sldasm feature trees cannot be text-edited; parameter updates "
            "must invoke EditRebuild3() on the B-Rep kernel, InterferenceDetection(), and STEP translator."
        ),
        oss_raw_bypass_risk=(
            ".FCStd is a plain ZIP archive containing Document.xml; raw XML edits bypass OpenCASCADE "
            "topological recomputation and produce stale or self-intersecting B-Rep brep caches."
        ),
        format_policy=FormatPolicy.OPAQUE_ENGINE_MANAGED,
        interface_scope=(
            "inspect_model (objects, Spreadsheet aliases/values, B-Rep volume/area/CoM/bbox)",
            "create_parametric_assembly & set_params_and_recompute (enforces real OpenCASCADE doc.recompute())",
            "check_boolean_interference (exact B-Rep common volume & minimum clearance distance)",
            "export_step (ISO-10303 STEP export with roundtrip B-Rep volume verification)",
            "run_calculix_fem (executes real CalculiX ccx solver on .inp and extracts peak nodal displacement & stress)",
        ),
        gui_indispensable_scope=(
            "Interactive 3D viewport inspection, face/edge topological selection, assembly alignment, "
            "and visual clash localization.",
        ),
    )

    def operations(self) -> list[OperationSpec]:
        return [
            OperationSpec(
                name="inspect_model",
                summary="Inspect B-Rep solids (volume, area, CoM, bbox, validity) and Spreadsheet parameters in .FCStd.",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={"type": "object", "required": ["path"], "properties": {"path": {"type": "string"}}},
            ),
            OperationSpec(
                name="create_parametric_assembly",
                summary="Create a parametric .FCStd document with a Spreadsheet and expression-driven B-Rep primitives.",
                mutates_file=True,
                respects_live_gui_lock=True,
                parameters_schema={
                    "type": "object",
                    "required": ["path"],
                    "properties": {
                        "path": {"type": "string"},
                        "spreadsheet_cells": {"type": "object"},
                        "spreadsheet_aliases": {"type": "object"},
                        "primitives": {"type": "array", "items": {"type": "object"}},
                    },
                },
            ),
            OperationSpec(
                name="set_params_and_recompute",
                summary="Update Spreadsheet cells or object properties in .FCStd, run OpenCASCADE recompute(), and save.",
                mutates_file=True,
                respects_live_gui_lock=True,
                parameters_schema={
                    "type": "object",
                    "required": ["path"],
                    "properties": {
                        "path": {"type": "string"},
                        "sheet_name": {"type": "string", "default": "Params"},
                        "spreadsheet_updates": {"type": "object"},
                        "object_updates": {"type": "object"},
                    },
                },
            ),
            OperationSpec(
                name="check_boolean_interference",
                summary="Compute exact B-Rep boolean intersection volume (mm^3) and minimum clearance (mm) between two objects.",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["path", "object_a", "object_b"],
                    "properties": {
                        "path": {"type": "string"},
                        "object_a": {"type": "string"},
                        "object_b": {"type": "string"},
                    },
                },
            ),
            OperationSpec(
                name="export_step",
                summary="Export solid objects from .FCStd to ISO-10303 STEP and verify roundtrip B-Rep volume.",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["path", "output_step"],
                    "properties": {
                        "path": {"type": "string"},
                        "output_step": {"type": "string"},
                        "object_names": {"type": "array", "items": {"type": "string"}},
                    },
                },
            ),
            OperationSpec(
                name="run_calculix_fem",
                summary="Run CalculiX (ccx) thermo-elastic/structural solver on an .inp deck and parse peak displacement & von Mises stress.",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["inp_path"],
                    "properties": {"inp_path": {"type": "string"}},
                },
            ),
        ]

    def _dispatch_map(self) -> dict[str, Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]]:
        return {
            "inspect_model": lambda p, c: self._run_fc({"op": "inspect_model", **p}),
            "create_parametric_assembly": lambda p, c: self._run_fc({"op": "create_parametric_assembly", **p}),
            "set_params_and_recompute": lambda p, c: self._run_fc({"op": "set_params_and_recompute", **p}),
            "check_boolean_interference": lambda p, c: self._run_fc({"op": "check_boolean_interference", **p}),
            "export_step": lambda p, c: self._run_fc({"op": "export_step", **p}),
            "run_calculix_fem": self._run_calculix,
        }

    def _run_fc(self, payload: dict[str, Any], timeout_s: int = 90) -> dict[str, Any]:
        cp = subprocess.run(
            ["python3", "-c", _FREECAD_WORKER],
            input=json.dumps(payload, ensure_ascii=False),
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
        if cp.returncode != 0:
            raise RuntimeError(f"FreeCAD engine failed (rc={cp.returncode}): {cp.stderr.strip()[-800:]}")
        lines = [ln for ln in cp.stdout.splitlines() if ln.strip().startswith("{")]
        if not lines:
            raise RuntimeError(f"FreeCAD worker emitted no JSON: {cp.stdout[-400:]}")
        return json.loads(lines[-1])

    def _run_calculix(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        inp = Path(str(params["inp_path"])).resolve()
        if not inp.is_file():
            raise FileNotFoundError(str(inp))
        max_disp_mag = 0.0
        max_uz_abs = 0.0
        max_vm_mpa = 0.0
        with tempfile.TemporaryDirectory(prefix="oai_ccx_") as td:
            tmp_inp = Path(td) / inp.name
            shutil.copy2(inp, tmp_inp)
            job_stem = tmp_inp.with_suffix("")
            cp = subprocess.run(
                ["ccx", str(job_stem)],
                cwd=td,
                capture_output=True,
                text=True,
                timeout=120,
            )
            if cp.returncode != 0 or "Job finished" not in cp.stdout:
                raise RuntimeError(f"CalculiX ccx failed (rc={cp.returncode}): {(cp.stdout + cp.stderr)[-800:]}")
            dat_p = tmp_inp.with_suffix(".dat")
            if dat_p.is_file():
                section = ""
                for raw in dat_p.read_text(encoding="utf-8", errors="replace").splitlines():
                    low = raw.strip().lower()
                    if "displacements" in low:
                        section = "disp"
                        continue
                    if "stresses" in low:
                        section = "stress"
                        continue
                    nums = re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", raw)
                    if section == "disp" and len(nums) >= 4:
                        ux, uy, uz = float(nums[1]), float(nums[2]), float(nums[3])
                        mag = math.sqrt(ux * ux + uy * uy + uz * uz)
                        max_disp_mag = max(max_disp_mag, mag)
                        max_uz_abs = max(max_uz_abs, abs(uz))
                    elif section == "stress" and len(nums) >= 8:
                        sxx, syy, szz, sxy, sxz, syz = [float(x) for x in nums[2:8]]
                        vm = math.sqrt(0.5 * ((sxx - syy) ** 2 + (syy - szz) ** 2 + (szz - sxx) ** 2 + 6.0 * (sxy**2 + sxz**2 + syz**2)))
                        max_vm_mpa = max(max_vm_mpa, vm)

        return {
            "job": str(inp.with_suffix("")),
            "job_finished": True,
            "max_displacement_mag_mm": round(max_disp_mag, 6),
            "max_abs_uz_mm": round(max_uz_abs, 6),
            "max_von_mises_mpa": round(max_vm_mpa, 4),
        }
