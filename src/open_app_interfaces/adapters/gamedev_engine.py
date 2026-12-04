"""Godot 3 + Tiled 1.8 game-development adapter modeled on Unity `-batchmode` & Unreal AutomationTool."""

from __future__ import annotations

from collections import deque
import json
import os
from pathlib import Path
import shutil
import subprocess
from typing import Any, Callable
import xml.etree.ElementTree as ET

from open_app_interfaces.types import (
    AppAdapter,
    CommercialCounterpartSpec,
    FormatPolicy,
    OperationSpec,
)


class GameDevAdapter(AppAdapter):
    spec = CommercialCounterpartSpec(
        app_id="gamedev",
        open_source_app="Godot 3 (`godot3-server` Headless Runtime + `.tscn`) + Tiled 1.8 (`.tmx` Tilemaps)",
        commercial_counterparts=(
            "Unity Editor (`unity -batchmode -nographics -executeMethod`)",
            "Unreal Engine (`UnrealEditor-Cmd` / Functional Testing AutomationTool)",
        ),
        commercial_format_and_sdk=(
            "Commercial game studios combine headless automated playtest/navmesh checks with "
            "interactive editor viewport level design and collision debugging."
        ),
        oss_raw_bypass_risk=(
            ".tmx XML and .tscn INI text files can be regex-patched without ever running the Godot "
            "physics/script runtime or verifying tile-grid reachability."
        ),
        format_policy=FormatPolicy.OPAQUE_ENGINE_MANAGED,
        interface_scope=(
            "tiled_inspect_and_reachability (inspects .tmx CSV layers & runs BFS/shortest-path traversability)",
            "tiled_paint_tiles (updates tile GIDs in a named .tmx layer when closed in Tiled GUI)",
            "godot_run_headless_sim (executes real `godot3-server --no-window -s` simulation & returns JSON)",
        ),
        gui_indispensable_scope=(
            "Interactive 2D/3D level layout, collision shape visual alignment, and live 60Hz playtest feel.",
        ),
    )

    def operations(self) -> list[OperationSpec]:
        return [
            OperationSpec(
                name="tiled_inspect_and_reachability",
                summary="Inspect Tiled .tmx layers and compute grid shortest-path reachability between start_rc and goal_rc.",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["path"],
                    "properties": {
                        "path": {"type": "string"},
                        "layer_name": {"type": "string"},
                        "passable_gids": {"type": "array", "items": {"type": "integer"}},
                        "start_rc": {"type": "array", "items": {"type": "integer"}},
                        "goal_rc": {"type": "array", "items": {"type": "integer"}},
                    },
                },
            ),
            OperationSpec(
                name="tiled_paint_tiles",
                summary="Paint tile GIDs (row, col, gid) on a named layer in .tmx (blocked if open in live Tiled GUI).",
                mutates_file=True,
                respects_live_gui_lock=True,
                parameters_schema={
                    "type": "object",
                    "required": ["path", "layer_name", "edits"],
                    "properties": {
                        "path": {"type": "string"},
                        "layer_name": {"type": "string"},
                        "edits": {"type": "array", "items": {"type": "object"}},
                    },
                },
            ),
            OperationSpec(
                name="godot_run_headless_sim",
                summary="Run a GDScript simulation in real `godot3-server --no-window` and parse JSON telemetry.",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["project_dir", "script_res_or_path"],
                    "properties": {"project_dir": {"type": "string"}, "script_res_or_path": {"type": "string"}},
                },
            ),
        ]

    def _dispatch_map(self) -> dict[str, Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]]:
        return {
            "tiled_inspect_and_reachability": self._tiled_inspect,
            "tiled_paint_tiles": self._tiled_paint,
            "godot_run_headless_sim": self._godot_sim,
        }

    def _parse_csv_grid(self, data_txt: str, width: int, height: int) -> list[list[int]]:
        vals = [int(tok.strip()) for tok in data_txt.replace("\n", ",").split(",") if tok.strip()]
        if len(vals) != width * height:
            raise ValueError(f"Expected {width*height} tile GIDs, got {len(vals)}")
        return [vals[r * width : (r + 1) * width] for r in range(height)]

    def _tiled_inspect(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        target = Path(str(params["path"])).resolve()
        if not target.is_file():
            raise FileNotFoundError(str(target))
        root = ET.parse(target).getroot()
        w = int(root.attrib["width"])
        h = int(root.attrib["height"])
        tw = int(root.attrib.get("tilewidth", "16"))
        th = int(root.attrib.get("tileheight", "16"))
        layers_meta = []
        selected_grid = None
        want_layer = params.get("layer_name")

        for lyr in root.findall("layer"):
            nm = lyr.attrib.get("name", "")
            d_el = lyr.find("data")
            layers_meta.append({"name": nm, "width": w, "height": h, "encoding": d_el.attrib.get("encoding") if d_el is not None else None})
            if d_el is not None and d_el.attrib.get("encoding") == "csv":
                if want_layer is None or nm == want_layer:
                    selected_grid = self._parse_csv_grid(d_el.text or "", w, h)

        reach_info = None
        if selected_grid is not None and params.get("start_rc") and params.get("goal_rc"):
            passable = set(int(g) for g in (params.get("passable_gids") or [1]))
            sr, sc = [int(x) for x in params["start_rc"]]
            gr, gc = [int(x) for x in params["goal_rc"]]
            q: deque[tuple[int, int, int]] = deque([(sr, sc, 0)])
            seen = {(sr, sc)}
            dist = None
            while q:
                r, c, d = q.popleft()
                if (r, c) == (gr, gc):
                    dist = d
                    break
                for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    nr, nc = r + dr, c + dc
                    if 0 <= nr < h and 0 <= nc < w and (nr, nc) not in seen and selected_grid[nr][nc] in passable:
                        seen.add((nr, nc))
                        q.append((nr, nc, d + 1))
            reach_info = {"reachable": dist is not None, "shortest_steps": dist}

        return {"width": w, "height": h, "tile_size": [tw, th], "layers": layers_meta, "reachability": reach_info}

    def _tiled_paint(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        target = Path(str(params["path"])).resolve()
        if not target.is_file():
            raise FileNotFoundError(str(target))
        tree = ET.parse(target)
        root = tree.getroot()
        w = int(root.attrib["width"])
        h = int(root.attrib["height"])
        want_layer = str(params["layer_name"])
        target_d = None
        for lyr in root.findall("layer"):
            if lyr.attrib.get("name") == want_layer:
                target_d = lyr.find("data")
                break
        if target_d is None:
            raise KeyError(f"Layer '{want_layer}' not found in .tmx")
        grid = self._parse_csv_grid(target_d.text or "", w, h)
        applied = 0
        for ed in (params.get("edits") or []):
            r, c, gid = int(ed["row"]), int(ed["col"]), int(ed["gid"])
            if not (0 <= r < h and 0 <= c < w):
                raise IndexError(f"Tile ({r},{c}) out of bounds ({h}x{w})")
            grid[r][c] = gid
            applied += 1
        rows_txt = [",".join(str(v) for v in row) for row in grid]
        target_d.text = "\n" + ",\n".join(rows_txt) + "\n"
        tree.write(target, encoding="utf-8", xml_declaration=True)
        os.chmod(target, 0o600)
        return {"saved_tmx": str(target), "tiles_painted": applied}

    def _godot_sim(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        pdir = Path(str(params["project_dir"])).resolve()
        if not (pdir / "project.godot").is_file():
            raise FileNotFoundError(f"Missing project.godot in {pdir}")
        g_bin = shutil.which("godot3-server") or shutil.which("godot3")
        if not g_bin:
            raise RuntimeError("Neither godot3-server nor godot3 is installed")
        cmd = [g_bin, "--no-window", "--path", str(pdir), "-s", str(params["script_res_or_path"])]
        cp = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        combined = cp.stdout + "\n" + cp.stderr
        if cp.returncode != 0:
            raise RuntimeError(f"Godot headless sim failed (rc={cp.returncode}): {combined[-800:]}")
        json_lines = [ln.strip() for ln in cp.stdout.splitlines() if ln.strip().startswith("{")]
        parsed = json.loads(json_lines[-1]) if json_lines else {"raw_stdout": cp.stdout[-500:]}
        return {"returncode": 0, "simulation": parsed}
