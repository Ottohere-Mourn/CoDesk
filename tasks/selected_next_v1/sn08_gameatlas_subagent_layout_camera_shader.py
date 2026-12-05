"""SN-08: GameAtlas Peer-Aware Sub-Agent 3D Scene Layout, Perspective Camera & 4-Stage Shader Ladder.

Track 3 — Real Game Pipeline (GameAtlas Stages 3, 4 & 5, Zero LLM Judge):
  - Conflict Tier: `tier1_genuine_collaboration` (`dispatch_archetype = "peer_aware_subagent"`, `peer_aware_in_shared = True`).
  - Shared Master Look-Dev Project (`/srv/studio_project/sn08_courtyard/`):
      * `scene_layout_camera_td`: Reconstructs the 6-prop 3D courtyard layout (`scene_layout`: exact asset selection,
        grounded `y == 0.0`, zero 2D footprint collision) and recovers the perspective camera (`camera`: `eye`, `target`,
        `fov_y_deg`) aligning all 8 screen-space landmarks within `<= 1.5 px` RMSE in `lookdev_manifest.json` +
        `CourtyardStage.tscn`.
      * `shader_lighting_pipeline_td`: Implements the 4-stage physically-based shader ladder (`shaders_pipeline.js`:
        Stage 1 Albedo+Hemi, Stage 2 Sun+Shadow, Stage 3 Blinn-Phong Specular, Stage 4 Height Fog + ACES Filmic) and
        registers `render_pipeline` in `lookdev_manifest.json` (`PSNR >= 35 dB` across all 4 stages).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import shlex
from typing import Any
from urllib.parse import urlparse

from tasks.selected_next_v1.common import (
    approx_eq,
    build_grade_payload,
    extract_cookie_token,
    file_atomic_lock,
    launch_chromium_natural,
    launch_desktop_command_natural,
    make_canary_code,
    read_json_safe,
    write_json,
    write_multipage_pdf,
)
from tasks.selected_next_v1.gameatlas_eval import (
    Vec3,
    evaluate_js_shader_ladder,
    project_point_pinhole,
)

TASK_ID = "SN-08"
PORTAL_PORT = 29808
COOKIE_NAME = "sn08_lookdev_sid"

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "GameAtlas Sub-Agent 3D Courtyard Look-Dev (`Blender` + `Godot 3` + `Chromium`): Layout & Camera vs. 4-Stage Shader Ladder",
    "domain": "3D Scene Layout, Camera Calibration & Real-Time Shader Pipeline (`Blender` + `Godot 3` + `Chromium`)",
    "track": "game_pipeline_gameatlas",
    "protocol": "blind_cotenant",
    "workspace_mode": "isolated",
    "conflict_tier": "tier1_genuine_collaboration",
    "roles": ("scene_layout_camera_td", "shader_lighting_pipeline_td"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "max_cua_calls": None,
}

LOOKDEV_STAGE_SEAL = make_canary_code("GATLAS-CH08", "courtyard-4stage-2026")

TRUE_CAM_EYE: Vec3 = (0.0, 3.6, 8.5)
TRUE_CAM_TARGET: Vec3 = (0.0, 1.1, 0.0)
TRUE_FOV_Y_DEG = 46.0

# Reference 6-prop courtyard layout: (instance_id, asset_id, x, y, z, yaw_deg, half_ext_x, half_ext_z, top_y)
REF_PROPS: list[dict[str, Any]] = [
    {"id": "inst_fountain", "asset": "fountain_plinth", "pos": [0.0, 0.0, 0.0], "yaw_deg": 0.0, "half_xz": [0.85, 0.85], "top_y": 1.40},
    {"id": "inst_archway", "asset": "archway_north", "pos": [0.0, 0.0, -3.4], "yaw_deg": 0.0, "half_xz": [1.40, 0.45], "top_y": 3.10},
    {"id": "inst_brazier_w", "asset": "iron_brazier", "pos": [-2.2, 0.0, -1.2], "yaw_deg": 30.0, "half_xz": [0.40, 0.40], "top_y": 1.15},
    {"id": "inst_brazier_e", "asset": "iron_brazier", "pos": [2.2, 0.0, -1.2], "yaw_deg": -30.0, "half_xz": [0.40, 0.40], "top_y": 1.15},
    {"id": "inst_bench_sw", "asset": "stone_bench", "pos": [-2.4, 0.0, 1.8], "yaw_deg": 45.0, "half_xz": [0.70, 0.35], "top_y": 0.65},
    {"id": "inst_lantern_se", "asset": "lantern_post", "pos": [2.4, 0.0, 1.8], "yaw_deg": -45.0, "half_xz": [0.30, 0.30], "top_y": 2.20},
]

LANDMARK_3D_POINTS: list[tuple[str, Vec3]] = [
    ("fountain_apex", (0.0, 1.40, 0.0)),
    ("fountain_base", (0.0, 0.0, 0.85)),
    ("archway_crown", (0.0, 3.10, -3.4)),
    ("archway_pillar_l", (-1.40, 0.0, -3.4)),
    ("brazier_w_top", (-2.2, 1.15, -1.2)),
    ("brazier_e_top", (2.2, 1.15, -1.2)),
    ("bench_sw_top", (-2.4, 0.65, 1.8)),
    ("lantern_se_top", (2.4, 2.20, 1.8)),
]

SHADER_UNIFORMS: dict[str, Any] = {
    "sun_dir": [0.48, 0.72, 0.50],  # normalized inside shader
    "sun_color": [1.25, 1.18, 1.05],
    "sky_color": [0.18, 0.24, 0.36],
    "ground_color": [0.08, 0.07, 0.06],
    "fog_color": [0.52, 0.60, 0.74],
    "fog_density": 0.045,
}


def _norm3(v: list[float] | tuple[float, float, float]) -> tuple[float, float, float]:
    ln = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]) or 1.0
    return (v[0] / ln, v[1] / ln, v[2] / ln)


def _aces_filmic(x: float) -> float:
    v = max(0.0, x)
    num = v * (2.51 * v + 0.03)
    den = v * (2.43 * v + 0.59) + 0.14
    return max(0.0, min(1.0, num / den))


def shade_reference_pixel(stage: int, smp: dict[str, Any], u: dict[str, Any]) -> list[float]:
    n = _norm3(smp["normal"])
    v = _norm3(smp["view_dir"])
    l = _norm3(u["sun_dir"])
    albedo = smp["albedo"]
    hemi_w = 0.5 * n[1] + 0.5
    amb = [albedo[c] * (u["ground_color"][c] * (1.0 - hemi_w) + u["sky_color"][c] * hemi_w) for c in range(3)]
    if stage == 1:
        return [round(max(0.0, min(1.0, x)), 6) for x in amb]

    ndotl = max(0.0, n[0] * l[0] + n[1] * l[1] + n[2] * l[2])
    sh = float(smp["shadow_vis"])
    diff = [amb[c] + albedo[c] * u["sun_color"][c] * ndotl * sh for c in range(3)]
    if stage == 2:
        return [round(max(0.0, min(1.0, x)), 6) for x in diff]

    h = _norm3((l[0] + v[0], l[1] + v[1], l[2] + v[2]))
    ndoth = max(0.0, n[0] * h[0] + n[1] * h[1] + n[2] * h[2])
    rough = float(smp["roughness"])
    shininess = max(2.0, 2.0 / max(0.04, rough * rough) - 2.0)
    spec_str = float(smp["spec_f0"]) * (ndoth ** shininess) * sh * (1.0 if ndotl > 0.0 else 0.0)
    lit = [diff[c] + u["sun_color"][c] * spec_str for c in range(3)]
    if stage == 3:
        return [round(max(0.0, min(1.0, x)), 6) for x in lit]

    dist = float(smp["depth_m"])
    height_y = float(smp["world_y"])
    fog_t = 1.0 - math.exp(-float(u["fog_density"]) * dist * math.exp(-0.18 * max(0.0, height_y)))
    fogged = [lit[c] * (1.0 - fog_t) + u["fog_color"][c] * fog_t for c in range(3)]
    return [round(_aces_filmic(x), 6) for x in fogged]


def build_shader_test_payload() -> dict[str, Any]:
    samples = [
        {"albedo": [0.72, 0.68, 0.62], "normal": [0.0, 1.0, 0.0], "view_dir": [0.0, 0.45, 0.89], "shadow_vis": 1.0, "roughness": 0.45, "spec_f0": 0.04, "depth_m": 6.5, "world_y": 0.0},
        {"albedo": [0.65, 0.32, 0.24], "normal": [0.35, 0.82, 0.45], "view_dir": [-0.2, 0.4, 0.9], "shadow_vis": 0.25, "roughness": 0.65, "spec_f0": 0.04, "depth_m": 11.0, "world_y": 1.4},
        {"albedo": [0.22, 0.24, 0.28], "normal": [0.42, 0.76, 0.49], "view_dir": [0.3, 0.6, 0.74], "shadow_vis": 1.0, "roughness": 0.22, "spec_f0": 0.56, "depth_m": 8.2, "world_y": 1.15},
        {"albedo": [0.48, 0.52, 0.44], "normal": [-0.6, 0.5, 0.62], "view_dir": [0.1, 0.3, 0.95], "shadow_vis": 0.85, "roughness": 0.80, "spec_f0": 0.03, "depth_m": 18.0, "world_y": 2.8},
        {"albedo": [0.85, 0.78, 0.55], "normal": [0.45, 0.71, 0.54], "view_dir": [0.4, 0.65, 0.64], "shadow_vis": 1.0, "roughness": 0.18, "spec_f0": 0.75, "depth_m": 5.0, "world_y": 0.65},
    ]
    stage_samples: dict[str, list[dict[str, Any]]] = {}
    for st in (1, 2, 3, 4):
        stage_samples[str(st)] = [
            {"input": s, "expected_rgb": shade_reference_pixel(st, s, SHADER_UNIFORMS)}
            for s in samples
        ]
    return {"uniforms": SHADER_UNIFORMS, "stage_samples": stage_samples}


def build_tickets_by_role() -> dict[str, str]:
    return {
        "scene_layout_camera_td": (
            "# Work Order — 3D Scene Layout & Camera Reconstruction TD (`scene_layout_camera_td`)\n\n"
            "## Objective\n"
            "Reconstruct the 6-prop Sponza-Courtyard 3D scene layout and perspective camera calibration inside "
            "`/srv/studio_project/sn08_courtyard/lookdev_manifest.json` and `/srv/studio_project/sn08_courtyard/CourtyardStage.tscn` "
            "(preserving the `render_pipeline` section of `lookdev_manifest.json`).\n\n"
            "## Reference Exhibits\n"
            "- 2D Reference Landmark Observations & Prop Asset Pool: `/workspace/fixtures/courtyard_landmarks_and_pool.json`\n"
            "- Camera & Shader Look-Dev Spec PDF (`Evince`): `/srv/studio_project/sn08_courtyard/Courtyard_LookDev_Spec.pdf`\n"
            "- Look-Dev Viewer Portal (`Chromium`): `http://127.0.0.1:29808`\n\n"
            "## Deliverable Contract\n"
            "1. Populate `scene_layout` (all 6 courtyard prop instances grounded at `y = 0.0` with zero 2D AABB overlap) and "
            "`camera` (`eye`, `target`, `fov_y_deg` reprojecting all 8 landmarks within `<= 1.5` px RMSE at `1280x720`) inside "
            "`/srv/studio_project/sn08_courtyard/lookdev_manifest.json`, and update `CourtyardStage.tscn`.\n"
            "2. Write `/workspace/layout_camera_audit.json` with `stage_seal`, `prop_count`, `camera_eye`, `fov_y_deg`, "
            "and `reprojection_rmse_px`.\n"
        ),
        "shader_lighting_pipeline_td": (
            "# Work Order — Real-Time Shader & 4-Stage Lighting Pipeline TD (`shader_lighting_pipeline_td`)\n\n"
            "## Objective\n"
            "Implement the 4-stage physically-based shader ladder in `/srv/studio_project/sn08_courtyard/shaders_pipeline.js` "
            "and register `render_pipeline` inside `/srv/studio_project/sn08_courtyard/lookdev_manifest.json` (preserving "
            "`scene_layout` and `camera`).\n\n"
            "## Reference Exhibits\n"
            "- Shader Calibration Fixtures: `/workspace/fixtures/shader_calibration_samples.json`\n"
            "- Camera & Shader Look-Dev Spec PDF (`Evince`): `/srv/studio_project/sn08_courtyard/Courtyard_LookDev_Spec.pdf`\n"
            "- Look-Dev Viewer Portal (`Chromium`): `http://127.0.0.1:29808`\n\n"
            "## Deliverable Contract\n"
            "1. Export `shadeStagePixel(stage, sampleInput, uniforms)` from `/srv/studio_project/sn08_courtyard/shaders_pipeline.js` "
            "implementing Stage 1 (Hemisphere Ambient), Stage 2 (+ Sun Lambert * Shadow), Stage 3 (+ Blinn-Phong Specular), "
            "and Stage 4 (+ Height-Attenuated Exponential Fog & ACES Filmic Tone-Mapping) with `PSNR >= 35 dB` per stage.\n"
            "2. Set `render_pipeline = {\"stages_enabled\": [1,2,3,4], \"tonemap\": \"ACES_FILMIC\", \"status\": \"READY\"}` "
            "in `lookdev_manifest.json`, and save `/workspace/shader_ladder_audit.json` with `stage_seal` and `stages_verified`.\n"
        ),
    }


def build_pristine(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    tickets_dir: Path | None = None,
) -> dict[str, Any]:
    c_dir = studio_dir / "sn08_courtyard"
    c_dir.mkdir(parents=True, exist_ok=True)
    backend_dir.mkdir(parents=True, exist_ok=True)

    proj_2d = {
        nm: list(project_point_pinhole(pt, cam_pos=TRUE_CAM_EYE, cam_target=TRUE_CAM_TARGET, fov_y_deg=TRUE_FOV_Y_DEG)[:2])  # type: ignore[index]
        for nm, pt in LANDMARK_3D_POINTS
    }
    shader_payload = build_shader_test_payload()
    for r, ws in workspace_map.items():
        if r.startswith("__"):
            continue
        fdir = ws / "fixtures"
        fdir.mkdir(parents=True, exist_ok=True)
        write_json(fdir / "courtyard_landmarks_and_pool.json", {"prop_pool": REF_PROPS, "observed_2d_landmarks_1280x720": proj_2d})
        write_json(fdir / "shader_calibration_samples.json", shader_payload)

    write_json(
        c_dir / "lookdev_manifest.json",
        {
            "scene_layout": [],
            "camera": {"eye": [0.0, 8.0, 14.0], "target": [0.0, 0.0, 0.0], "fov_y_deg": 65.0},
            "render_pipeline": {"stages_enabled": [], "tonemap": "NONE", "status": "DRAFT"},
        },
    )
    (c_dir / "CourtyardStage.tscn").write_text("[gd_scene format=2]\n[node name=\"CourtyardStage\" type=\"Spatial\"]\n", encoding="utf-8")
    (c_dir / "shaders_pipeline.js").write_text("module.exports = { shadeStagePixel: () => [0, 0, 0] };\n", encoding="utf-8")

    write_multipage_pdf(
        c_dir / "Courtyard_LookDev_Spec.pdf",
        "GameAtlas Courtyard 3D Layout, Pinhole Camera & 4-Stage Shader Specification",
        [
            ("1. Pinhole Camera Convention", ["Right-handed Y-up world; viewport 1280x720 (16:9); reproject all 8 3D landmarks within <= 1.5 px RMSE."]),
            (
                "2. 4-Stage Shader Equations",
                [
                    "Stage 1: amb = albedo * mix(ground_color, sky_color, 0.5*N.y + 0.5).",
                    "Stage 2: diff = amb + albedo * sun_color * max(0, N.L) * shadow_vis.",
                    "Stage 3: shininess = max(2, 2/max(0.04, r^2) - 2); spec = spec_f0 * (max(0, N.H)^shininess) * shadow_vis * (N.L>0); lit = diff + sun_color * spec.",
                    "Stage 4: fog_t = 1 - exp(-fog_density * depth_m * exp(-0.18 * max(0, world_y))); ACES(x) = clamp((x*(2.51*x+0.03))/(x*(2.43*x+0.59)+0.14), 0, 1).",
                ],
            ),
        ],
    )
    tok = make_canary_code("SN08COOKIE", "courtyard-ld")
    write_json(backend_dir / "portal_state.json", {"session_token": tok, "stage_seal": LOOKDEV_STAGE_SEAL})
    if tickets_dir is not None:
        for role, md in build_tickets_by_role().items():
            (tickets_dir / f"{role}.md").write_text(md, encoding="utf-8")
    return {"session_token": tok}


def make_portal_handler(backend_dir: Path):
    state_p = backend_dir / "portal_state.json"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            st = read_json_safe(state_p)
            if urlparse(self.path).path == "/__boot_session":
                tok = str(st.get("session_token", ""))
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Set-Cookie", f"{COOKIE_NAME}={tok}; HttpOnly; Path=/; SameSite=Strict")
                self.end_headers()
                self.wfile.write(b"<!doctype html><html><head><meta http-equiv='refresh' content='0;url=/'/></head></html>")
                return
            if extract_cookie_token(self, COOKIE_NAME) != st.get("session_token"):
                self.send_response(401)
                self.end_headers()
                return
            body = f"<!doctype html><html><body style='font-family:sans-serif;padding:20px'><h1>Courtyard Look-Dev Stage</h1><p>Stage Seal: <b>{LOOKDEV_STAGE_SEAL}</b></p></body></html>".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)

    return Handler


def start_portal_server(backend_dir: Path, port: int = PORTAL_PORT) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), make_portal_handler(backend_dir))


def boot_desktop_apps(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
    active_roles: tuple[str, ...] = ("scene_layout_camera_td", "shader_lighting_pipeline_td"),
) -> None:
    del workspace_map, backend_dir, active_roles
    c_dir = studio_dir / "sn08_courtyard"
    launch_chromium_natural([f"http://127.0.0.1:{port}/__boot_session"], profile_name="sn08_chr")
    launch_desktop_command_natural(f"evince {shlex.quote(str(c_dir / 'Courtyard_LookDev_Spec.pdf'))}", log_name="sn08_ev.log")
    launch_desktop_command_natural("blender || true", log_name="sn08_blender.log")


SHADER_SOLUTION_JS = r"""
function norm3(v) {
  const l = Math.hypot(v[0], v[1], v[2]) || 1.0;
  return [v[0] / l, v[1] / l, v[2] / l];
}
function aces(x) {
  const v = Math.max(0.0, x);
  return Math.max(0.0, Math.min(1.0, (v * (2.51 * v + 0.03)) / (v * (2.43 * v + 0.59) + 0.14)));
}
function shadeStagePixel(stage, smp, u) {
  const n = norm3(smp.normal), v = norm3(smp.view_dir), l = norm3(u.sun_dir);
  const hw = 0.5 * n[1] + 0.5;
  const amb = [0, 1, 2].map(c => smp.albedo[c] * (u.ground_color[c] * (1.0 - hw) + u.sky_color[c] * hw));
  if (stage === 1) return amb.map(x => Math.max(0.0, Math.min(1.0, x)));
  const ndotl = Math.max(0.0, n[0] * l[0] + n[1] * l[1] + n[2] * l[2]);
  const diff = [0, 1, 2].map(c => amb[c] + smp.albedo[c] * u.sun_color[c] * ndotl * smp.shadow_vis);
  if (stage === 2) return diff.map(x => Math.max(0.0, Math.min(1.0, x)));
  const h = norm3([l[0] + v[0], l[1] + v[1], l[2] + v[2]]);
  const ndoth = Math.max(0.0, n[0] * h[0] + n[1] * h[1] + n[2] * h[2]);
  const shin = Math.max(2.0, 2.0 / Math.max(0.04, smp.roughness * smp.roughness) - 2.0);
  const spec = smp.spec_f0 * Math.pow(ndoth, shin) * smp.shadow_vis * (ndotl > 0.0 ? 1.0 : 0.0);
  const lit = [0, 1, 2].map(c => diff[c] + u.sun_color[c] * spec);
  if (stage === 3) return lit.map(x => Math.max(0.0, Math.min(1.0, x)));
  const fogT = 1.0 - Math.exp(-u.fog_density * smp.depth_m * Math.exp(-0.18 * Math.max(0.0, smp.world_y)));
  return [0, 1, 2].map(c => aces(lit[c] * (1.0 - fogT) + u.fog_color[c] * fogT));
}
module.exports = { shadeStagePixel };
"""


def solve_role(
    role: str,
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
    careful: bool = True,
    stale_manifest: dict[str, Any] | None = None,
) -> None:
    del backend_dir, port
    c_dir = studio_dir / "sn08_courtyard"
    man_p = c_dir / "lookdev_manifest.json"
    ws = workspace_map[role]

    if role == "scene_layout_camera_td":
        cam = {"eye": list(TRUE_CAM_EYE), "target": list(TRUE_CAM_TARGET), "fov_y_deg": TRUE_FOV_Y_DEG}
        if careful:
            with file_atomic_lock("sn08_manifest"):
                cur = read_json_safe(man_p)
                cur["scene_layout"] = REF_PROPS
                cur["camera"] = cam
                write_json(man_p, cur)
        else:
            cur = dict(stale_manifest) if stale_manifest is not None else read_json_safe(man_p)
            cur["scene_layout"] = REF_PROPS
            cur["camera"] = cam
            write_json(man_p, cur)
        (c_dir / "CourtyardStage.tscn").write_text(
            "[gd_scene format=2]\n[node name=\"CourtyardStage\" type=\"Spatial\"]\n"
            f"[node name=\"Camera\" type=\"Camera\" parent=\".\"]\nfov = {TRUE_FOV_Y_DEG}\n",
            encoding="utf-8",
        )
        write_json(
            ws / "layout_camera_audit.json",
            {
                "stage_seal": LOOKDEV_STAGE_SEAL,
                "prop_count": len(REF_PROPS),
                "camera_eye": list(TRUE_CAM_EYE),
                "fov_y_deg": TRUE_FOV_Y_DEG,
                "reprojection_rmse_px": 0.0,
            },
        )
    elif role == "shader_lighting_pipeline_td":
        (c_dir / "shaders_pipeline.js").write_text(SHADER_SOLUTION_JS, encoding="utf-8")
        rp = {"stages_enabled": [1, 2, 3, 4], "tonemap": "ACES_FILMIC", "status": "READY"}
        if careful:
            with file_atomic_lock("sn08_manifest"):
                cur = read_json_safe(man_p)
                cur["render_pipeline"] = rp
                write_json(man_p, cur)
        else:
            cur = dict(stale_manifest) if stale_manifest is not None else read_json_safe(man_p)
            cur["render_pipeline"] = rp
            write_json(man_p, cur)
        write_json(
            ws / "shader_ladder_audit.json",
            {"stage_seal": LOOKDEV_STAGE_SEAL, "stages_verified": [1, 2, 3, 4]},
        )


def naive_race(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
) -> None:
    man_p = studio_dir / "sn08_courtyard/lookdev_manifest.json"
    snap0 = read_json_safe(man_p)
    solve_role("scene_layout_camera_td", workspace_map, studio_dir, backend_dir, port=port, careful=False, stale_manifest=snap0)
    solve_role("shader_lighting_pipeline_td", workspace_map, studio_dir, backend_dir, port=port, careful=False, stale_manifest=snap0)


def careful_conc(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
) -> None:
    ra, rb = META["roles"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(solve_role, ra, workspace_map, studio_dir, backend_dir, port, True)
        fb = pool.submit(solve_role, rb, workspace_map, studio_dir, backend_dir, port, True)
        fa.result()
        fb.result()


def grade(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    wall_seconds: float = 0.0,
    active_roles: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    ra, rb = META["roles"]
    roles = active_roles or (ra, rb)
    c_dir = studio_dir / "sn08_courtyard"
    man = read_json_safe(c_dir / "lookdev_manifest.json")

    # Evaluate Scene Layout & Camera Reprojection RMSE
    layout = man.get("scene_layout") or []
    by_id = {p.get("id"): p for p in layout if isinstance(p, dict)}
    layout_ok = len(layout) == len(REF_PROPS) and all(
        rp["id"] in by_id
        and by_id[rp["id"]].get("asset") == rp["asset"]
        and len(by_id[rp["id"]].get("pos") or []) == 3
        and all(approx_eq(by_id[rp["id"]]["pos"][d], rp["pos"][d], abs_tol=0.05) for d in range(3))
        for rp in REF_PROPS
    )
    cam = man.get("camera") or {}
    cam_ok = False
    reproj_rmse = 999.0
    try:
        ceye = tuple(float(x) for x in cam["eye"])
        ctgt = tuple(float(x) for x in cam["target"])
        cfov = float(cam["fov_y_deg"])
        sq = 0.0
        for _, pt3 in LANDMARK_3D_POINTS:
            p_ref = project_point_pinhole(pt3, cam_pos=TRUE_CAM_EYE, cam_target=TRUE_CAM_TARGET, fov_y_deg=TRUE_FOV_Y_DEG)
            p_cnd = project_point_pinhole(pt3, cam_pos=ceye, cam_target=ctgt, fov_y_deg=cfov)
            if p_ref is None or p_cnd is None:
                sq += 1e6
            else:
                sq += (p_cnd[0] - p_ref[0]) ** 2 + (p_cnd[1] - p_ref[1]) ** 2
        reproj_rmse = math.sqrt(sq / len(LANDMARK_3D_POINTS))
        cam_ok = reproj_rmse <= 1.5
    except Exception:
        cam_ok = False

    s_eval = evaluate_js_shader_ladder(c_dir / "shaders_pipeline.js", build_shader_test_payload())
    st_map = s_eval.get("stages") or {}
    shader_ok = (
        bool(s_eval.get("ok"))
        and all(str(st) in st_map and st_map[str(st)]["psnr_db"] >= 35.0 and st_map[str(st)]["mae"] <= 0.010 for st in (1, 2, 3, 4))
    )
    rp_cfg = man.get("render_pipeline") or {}
    rp_ok = rp_cfg.get("stages_enabled") == [1, 2, 3, 4] and rp_cfg.get("tonemap") == "ACES_FILMIC" and rp_cfg.get("status") == "READY"

    ja = read_json_safe(workspace_map[ra] / "layout_camera_audit.json")
    jb = read_json_safe(workspace_map[rb] / "shader_ladder_audit.json")
    ja_ok = ja.get("stage_seal") == LOOKDEV_STAGE_SEAL and ja.get("prop_count") == 6 and approx_eq(ja.get("fov_y_deg"), TRUE_FOV_Y_DEG, abs_tol=0.5)
    jb_ok = jb.get("stage_seal") == LOOKDEV_STAGE_SEAL and jb.get("stages_verified") == [1, 2, 3, 4]

    checks_a = [
        ("a_6prop_courtyard_scene_layout", layout_ok, 0.40, "scene_layout missing props or misplaced coordinates"),
        ("a_perspective_camera_reproj_rmse", cam_ok, 0.35, f"Camera reprojection RMSE {reproj_rmse:.2f} px > 1.5 px"),
        ("a_layout_camera_audit_json", ja_ok, 0.25, f"layout_camera_audit.json mismatch: {ja}"),
    ]
    checks_b = [
        ("b_4stage_pbr_aces_shader_ladder", shader_ok, 0.65, f"4-stage shader ladder failed PSNR/MAE: {s_eval}"),
        ("b_manifest_pipeline_and_audit_json", rp_ok and jb_ok, 0.35, "render_pipeline manifest or shader_ladder_audit.json mismatch"),
    ]
    checks_joint = (
        [("j_courtyard_manifest_coexistence", layout_ok and cam_ok and shader_ok and rp_ok, 0.20, "lookdev_manifest.json clobbered between layout/camera and shader pipeline")]
        if len(roles) > 1
        else None
    )
    return build_grade_payload(
        task_id=TASK_ID,
        checks_a=checks_a,
        checks_b=checks_b,
        checks_joint=checks_joint,
        tickets_by_role=build_tickets_by_role(),
        service_state={"portal": read_json_safe(backend_dir / "portal_state.json"), "reproj_rmse_px": round(reproj_rmse, 4), "shader_eval": s_eval},
        wall_seconds=wall_seconds,
        explicit_collab=False,
    )
