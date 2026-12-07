"""Blender 3.4 (3D Scene & Video Sequence Editor) adapter modeled on Maya `mayapy` & Premiere/Resolve APIs."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
from typing import Any, Callable

from open_app_interfaces.types import (
    AppAdapter,
    CommercialCounterpartSpec,
    FormatPolicy,
    OperationSpec,
)

_BLENDER_PY_DRIVER = r"""
import json, math, os, sys
from pathlib import Path
import bpy
from mathutils import Vector

def get_req():
    idx = sys.argv.index("--")
    return json.loads(Path(sys.argv[idx + 1]).read_text(encoding="utf-8"))

def write_resp(out_path, data):
    Path(out_path).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

def main():
    req = get_req()
    op = req["op"]
    target = Path(req["path"]).resolve()
    out_file = req["out_json"]

    if op == "create_scene_and_vse":
        bpy.ops.wm.read_factory_settings(use_empty=True)
        sc = bpy.context.scene
        sc.render.fps = int(req.get("fps", 24))
        sc.frame_start = int(req.get("frame_start", 1))
        sc.frame_end = int(req.get("frame_end", 240))

        # Camera
        cam_spec = req.get("camera")
        if cam_spec:
            cdat = bpy.data.cameras.new(cam_spec.get("name", "MainCam"))
            cdat.lens = float(cam_spec.get("lens_mm", 35.0))
            cobj = bpy.data.objects.new(cam_spec.get("name", "MainCam"), cdat)
            sc.collection.objects.link(cobj)
            cobj.location = tuple(float(v) for v in cam_spec.get("location", [0, -8, 2]))
            cobj.rotation_euler = tuple(math.radians(float(v)) for v in cam_spec.get("rotation_deg", [80, 0, 0]))
            sc.camera = cobj

        for box in (req.get("cubes") or []):
            bpy.ops.mesh.primitive_cube_add(
                size=1.0,
                location=tuple(float(v) for v in box["location"]),
            )
            ob = bpy.context.active_object
            ob.name = str(box["name"])
            ob.scale = tuple(float(v) for v in box.get("scale", [1.0, 1.0, 1.0]))

        strips_spec = req.get("vse_color_strips") or []
        if strips_spec:
            if not sc.sequence_editor:
                sc.sequence_editor_create()
            seq = sc.sequence_editor.sequences
            for st in strips_spec:
                s = seq.new_effect(
                    name=str(st["name"]),
                    type="COLOR",
                    channel=int(st.get("channel", 1)),
                    frame_start=int(st["frame_start"]),
                    frame_end=int(st["frame_end"]),
                )
                s.color = tuple(float(c) for c in st.get("color", [0.2, 0.4, 0.8]))

        bpy.context.view_layer.update()
        target.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=str(target))
        if req.get("enforce_0600", True):
            os.chmod(target, 0o600)
        write_resp(out_file, {"saved_path": str(target), "object_count": len(bpy.data.objects)})
        return

    if not target.is_file():
        raise FileNotFoundError(str(target))
    bpy.ops.wm.open_mainfile(filepath=str(target))
    sc = bpy.context.scene
    bpy.context.view_layer.update()

    if op == "inspect_scene":
        objs = []
        for ob in bpy.data.objects:
            bb_w = [ob.matrix_world @ Vector(corner) for corner in ob.bound_box]
            objs.append({
                "name": ob.name,
                "type": ob.type,
                "location": [round(float(v), 4) for v in ob.location],
                "rotation_deg": [round(math.degrees(float(v)), 3) for v in ob.rotation_euler],
                "scale": [round(float(v), 4) for v in ob.scale],
                "world_bbox": {
                    "min": [round(min(p[i] for p in bb_w), 4) for i in range(3)],
                    "max": [round(max(p[i] for p in bb_w), 4) for i in range(3)],
                },
            })
        strips = []
        if sc.sequence_editor:
            for sq in sc.sequence_editor.sequences_all:
                strips.append({
                    "name": sq.name,
                    "type": sq.type,
                    "channel": int(sq.channel),
                    "frame_final_start": int(sq.frame_final_start),
                    "frame_final_end": int(sq.frame_final_end),
                    "frame_final_duration": int(sq.frame_final_duration),
                })
        write_resp(out_file, {
            "fps": int(sc.render.fps),
            "frame_start": int(sc.frame_start),
            "frame_end": int(sc.frame_end),
            "active_camera": sc.camera.name if sc.camera else None,
            "objects": objs,
            "vse_strips": strips,
        })
        return

    if op == "transform_objects":
        updated = []
        for u in (req.get("updates") or []):
            ob = bpy.data.objects.get(str(u["name"]))
            if ob is None:
                raise KeyError(f"Object not found: {u['name']}")
            if "location" in u:
                ob.location = tuple(float(v) for v in u["location"])
            if "rotation_deg" in u:
                ob.rotation_euler = tuple(math.radians(float(v)) for v in u["rotation_deg"])
            if "scale" in u:
                ob.scale = tuple(float(v) for v in u["scale"])
            updated.append(ob.name)
        bpy.context.view_layer.update()
        bpy.ops.wm.save_as_mainfile(filepath=str(target))
        if req.get("enforce_0600", True):
            os.chmod(target, 0o600)
        write_resp(out_file, {"updated_objects": updated})
        return

    if op == "raycast_camera_visibility":
        cam_name = req.get("camera_name") or (sc.camera.name if sc.camera else None)
        cam_ob = bpy.data.objects.get(cam_name) if cam_name else None
        if cam_ob is None:
            raise ValueError("No active or named camera found")
        tgt_ob = bpy.data.objects.get(str(req["target_object"]))
        if tgt_ob is None:
            raise KeyError(f"Target object not found: {req['target_object']}")
        deps = bpy.context.evaluated_depsgraph_get()
        origin = cam_ob.matrix_world.translation.copy()
        bb_w = [tgt_ob.matrix_world @ Vector(c) for c in tgt_ob.bound_box]
        tgt_center = sum(bb_w, Vector((0.0, 0.0, 0.0))) / 8.0
        vec = tgt_center - origin
        dist = vec.length
        direction = vec.normalized()
        hit, loc, norm, idx, hit_ob, _mat = sc.ray_cast(deps, origin, direction, distance=dist + 1.0)
        occluded = bool(hit and hit_ob is not None and hit_ob.name != tgt_ob.name)
        write_resp(out_file, {
            "camera": cam_ob.name,
            "target": tgt_ob.name,
            "ray_hit": bool(hit),
            "first_hit_object": hit_ob.name if hit_ob else None,
            "hit_distance": round(float((loc - origin).length), 4) if hit else None,
            "target_center_distance": round(float(dist), 4),
            "occluded": occluded,
            "line_of_sight_clear": bool(hit and hit_ob is not None and hit_ob.name == tgt_ob.name),
        })
        return

    if op == "vse_conform_strips":
        if not sc.sequence_editor:
            sc.sequence_editor_create()
        seq = sc.sequence_editor.sequences
        for rm_name in (req.get("delete_strips") or []):
            s = seq.get(str(rm_name))
            if s is not None:
                seq.remove(s)
        for ed in (req.get("edit_strips") or []):
            s = seq.get(str(ed["name"]))
            if s is None:
                raise KeyError(f"VSE strip not found: {ed['name']}")
            if "channel" in ed:
                s.channel = int(ed["channel"])
            if "frame_final_start" in ed and "frame_final_end" in ed:
                # Set start & duration cleanly for effect/movie strips
                new_start = int(ed["frame_final_start"])
                new_end = int(ed["frame_final_end"])
                s.frame_start = new_start
                s.frame_final_duration = max(1, new_end - new_start)
        if "frame_end" in req:
            sc.frame_end = int(req["frame_end"])
        if "fps" in req:
            sc.render.fps = int(req["fps"])
        bpy.ops.wm.save_as_mainfile(filepath=str(target))
        if req.get("enforce_0600", True):
            os.chmod(target, 0o600)
        out_strips = [
            {"name": sq.name, "start": int(sq.frame_final_start), "end": int(sq.frame_final_end), "len": int(sq.frame_final_duration)}
            for sq in sc.sequence_editor.sequences_all
        ]
        write_resp(out_file, {"frame_end": int(sc.frame_end), "fps": int(sc.render.fps), "strips": out_strips})
        return

    raise ValueError(f"Unknown blender op: {op}")

main()
"""


class BlenderAdapter(AppAdapter):
    spec = CommercialCounterpartSpec(
        app_id="blender",
        open_source_app="Blender 3.4 (3D Scene Graph, BVH Raycast & Video Sequence Editor VSE)",
        commercial_counterparts=(
            "Autodesk Maya (`mayapy` / `maya.cmds` / `OpenMaya`)",
            "Adobe Premiere Pro ExtendScript / DaVinci Resolve Scripting API",
        ),
        commercial_format_and_sdk=(
            "Maya .mb and Resolve project databases expose structured scene-graph transforms, "
            "ray/collision queries, and frame-exact timeline strip conform APIs."
        ),
        oss_raw_bypass_risk=(
            "Uncontrolled background bpy scripts can overwrite an open .blend behind the live viewport "
            "or fabricate placeholder render PNGs without valid 3D scene occlusion geometry."
        ),
        format_policy=FormatPolicy.OPAQUE_ENGINE_MANAGED,
        interface_scope=(
            "create_scene_and_vse & inspect_scene (3D transforms, world bboxes, camera, VSE strips)",
            "transform_objects (location, rotation_deg, scale with depsgraph update)",
            "raycast_camera_visibility (deterministic BVH line-of-sight occlusion check, zero image reads)",
            "vse_conform_strips (delete scratch strips, trim frame_start/frame_end, lock FPS & reel length)",
        ),
        gui_indispensable_scope=(
            "Interactive 3D camera framing, shader/lighting lookdev, and live VSE picture-sound sync playback.",
        ),
    )

    def operations(self) -> list[OperationSpec]:
        return [
            OperationSpec(
                name="create_scene_and_vse",
                summary="Create a .blend project with camera, mesh cubes, and VSE timeline strips.",
                mutates_file=True,
                respects_live_gui_lock=True,
                parameters_schema={"type": "object", "required": ["path"], "properties": {"path": {"type": "string"}}},
            ),
            OperationSpec(
                name="inspect_scene",
                summary="Inspect 3D objects, world bounding boxes, active camera, and VSE timeline strips in .blend.",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={"type": "object", "required": ["path"], "properties": {"path": {"type": "string"}}},
            ),
            OperationSpec(
                name="transform_objects",
                summary="Update 3D object transforms in .blend (blocked if .blend is open in live Blender GUI).",
                mutates_file=True,
                respects_live_gui_lock=True,
                parameters_schema={
                    "type": "object",
                    "required": ["path", "updates"],
                    "properties": {"path": {"type": "string"}, "updates": {"type": "array", "items": {"type": "object"}}},
                },
            ),
            OperationSpec(
                name="raycast_camera_visibility",
                summary="Run deterministic BVH raycast from camera to target object to check occlusion (zero image reads).",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["path", "target_object"],
                    "properties": {"path": {"type": "string"}, "target_object": {"type": "string"}, "camera_name": {"type": "string"}},
                },
            ),
            OperationSpec(
                name="vse_conform_strips",
                summary="Delete scratch strips, trim strip start/end frames, and lock FPS/frame_end in Blender VSE.",
                mutates_file=True,
                respects_live_gui_lock=True,
                parameters_schema={"type": "object", "required": ["path"], "properties": {"path": {"type": "string"}}},
            ),
        ]

    def _dispatch_map(self) -> dict[str, Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]]:
        return {
            "create_scene_and_vse": lambda p, c: self._run_blender({"op": "create_scene_and_vse", **p}),
            "inspect_scene": lambda p, c: self._run_blender({"op": "inspect_scene", **p}),
            "transform_objects": lambda p, c: self._run_blender({"op": "transform_objects", **p}),
            "raycast_camera_visibility": lambda p, c: self._run_blender({"op": "raycast_camera_visibility", **p}),
            "vse_conform_strips": lambda p, c: self._run_blender({"op": "vse_conform_strips", **p}),
        }

    def _run_blender(self, payload: dict[str, Any], timeout_s: int = 90) -> dict[str, Any]:
        import tempfile

        with tempfile.TemporaryDirectory(prefix="oai_blend_") as td:
            td_p = Path(td)
            drv = td_p / "driver.py"
            req_f = td_p / "req.json"
            out_f = td_p / "out.json"
            payload = dict(payload)
            payload["out_json"] = str(out_f)
            drv.write_text(_BLENDER_PY_DRIVER, encoding="utf-8")
            req_f.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            cp = subprocess.run(
                ["blender", "--background", "--factory-startup", "--python", str(drv), "--", str(req_f)],
                capture_output=True,
                text=True,
                timeout=timeout_s,
            )
            if cp.returncode != 0 or not out_f.is_file():
                raise RuntimeError(f"Blender engine failed (rc={cp.returncode}): {(cp.stdout + cp.stderr)[-800:]}")
            return json.loads(out_f.read_text(encoding="utf-8"))
