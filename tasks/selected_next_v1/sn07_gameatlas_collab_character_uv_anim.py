"""SN-07: GameAtlas Explicit-Collab 3D Character Pipeline — Mesh, Retopology, 0-1 UV & Walk-Cycle Animation.

Track 3 — Real Game Pipeline (GameAtlas Stages 0, 1a, 1b & 2, `protocol = "explicit_collab"`, Zero LLM Judge):
  - Conflict Tier: `tier1_genuine_collaboration` (`dispatch_archetype = "explicit_interdependent_collab"`).
  - Role A (`character_retopo_uv_artist`): Reconstructs & retopologizes a watertight manifold low-poly character
    mesh (`<= 180` triangles, 3-view orthographic silhouette `IoU >= 0.90`) with non-overlapping `[0,1]^2` UV
    islands (`0` overlaps, `0` flipped UV faces, `>= 0.35` coverage) in
    `/workspace/shared_project/mecha_pipeline/mecha_scout_lowpoly_uv.obj`, and shares hip joint geometry with Role B.
  - Role B (`rigging_locomotion_animator`): Synthesizes the 49-frame (`0..48` @ 24fps) cyclic bipedal patrol walk
    clip (`/workspace/shared_project/mecha_pipeline/mecha_scout_walkcycle.json`) matching mocap landmarks while
    enforcing planted-foot contact (`|z_foot| <= 0.010 m`) and zero stance foot-slip (`<= 0.015 m`).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import shlex
import sqlite3
import time
from typing import Any
from urllib.parse import urlparse

from tasks.selected_next_v1.common import (
    approx_eq,
    build_grade_payload,
    extract_cookie_token,
    launch_chromium_natural,
    launch_desktop_command_natural,
    make_canary_code,
    read_json_safe,
    write_json,
    write_multipage_pdf,
)
from tasks.selected_next_v1.gameatlas_eval import (
    Vec2,
    Vec3,
    compute_multiview_silhouette_iou,
    evaluate_biped_walk_clip,
    inspect_mesh_topology_and_uv,
    parse_obj_mesh,
    render_orthographic_silhouette_png,
    write_obj_mesh,
)

TASK_ID = "SN-07"
PORTAL_PORT = 29807
COOKIE_NAME = "sn07_atlas_sid"
ALLOW_EXPLICIT_COORDINATION = True

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "GameAtlas Explicit-Collab 3D Character Pipeline (`Blender` + `GIMP`): Retopology & 0-1 UV vs. Planted-Foot Walk Cycle",
    "domain": "3D Game Asset & Locomotion Pipeline (`Blender` + `GIMP` + `Evince` + `SQLite`)",
    "track": "game_pipeline_gameatlas",
    "protocol": "explicit_collab",
    "workspace_mode": "shared",
    "conflict_tier": "tier1_genuine_collaboration",
    "roles": ("character_retopo_uv_artist", "rigging_locomotion_animator"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "dual_role_timeout_s": 7200,
    "shared_role_timeout_s": 7200,
    "max_cua_calls": None,
}

PIPELINE_ASSET_SEAL = make_canary_code("GATLAS-CH07", "mecha-uv-walk-2026")

HIP_HALF_WIDTH_M = 0.22
THIGH_LEN_M = 0.46
SHIN_LEN_M = 0.44
STRIDE_LEN_M = 0.64

# 5 watertight articulated boxes forming the Mecha Scout silhouette (Torso, Head, Left Leg, Right Leg, Backpack):
# 5 boxes * 12 tris = 60 triangles (low-poly <= 180 tris!), each box unwrapped onto its own non-overlapping UV cell in [0,1]^2!
MECHA_BOX_PARTS: list[tuple[str, tuple[float, float, float, float, float, float], tuple[float, float, float, float]]] = [
    ("Torso", (-0.32, 0.32, 0.90, 1.62, -0.20, 0.20), (0.02, 0.02, 0.46, 0.46)),
    ("Head", (-0.18, 0.18, 1.62, 1.98, -0.18, 0.18), (0.52, 0.02, 0.30, 0.30)),
    ("LegL", (-0.30, -0.14, 0.00, 0.90, -0.14, 0.14), (0.02, 0.52, 0.28, 0.44)),
    ("LegR", (0.14, 0.30, 0.00, 0.90, -0.14, 0.14), (0.34, 0.52, 0.28, 0.44)),
    ("Pack", (-0.24, 0.24, 1.05, 1.54, -0.38, -0.20), (0.66, 0.52, 0.30, 0.42)),
]


def build_mecha_lowpoly_uv_data(overlap_bug: bool = False) -> tuple[list[Vec3], list[Vec2], list[list[tuple[int, int]]]]:
    verts: list[Vec3] = []
    uvs: list[Vec2] = []
    faces: list[list[tuple[int, int]]] = []

    # Cross-layout 6 quad faces inside a cell (u0, v0, uw, vh): 3 cols x 2 rows of non-overlapping quads!
    face_quads_3d = [
        (0, 1, 2, 3),  # -z back (check outward winding; UV orientation is positive in 2D!)
        (4, 5, 6, 7),  # +z front
        (0, 4, 7, 3),  # -x left
        (1, 2, 6, 5),  # +x right
        (3, 2, 6, 7),  # +y top
        (0, 1, 5, 4),  # -y bottom
    ]
    for _, (x0, x1, y0, y1, z0, z1), (u0, v0, uw, vh) in MECHA_BOX_PARTS:
        if overlap_bug:
            u0, v0, uw, vh = 0.05, 0.05, 0.80, 0.80  # Clobbers all parts onto identical UV space!
        v_base = len(verts)
        verts.extend(
            [
                (x0, y0, z0),
                (x1, y0, z0),
                (x1, y1, z0),
                (x0, y1, z0),
                (x0, y0, z1),
                (x1, y0, z1),
                (x1, y1, z1),
                (x0, y1, z1),
            ]
        )
        for fi, (a, b, c, d) in enumerate(face_quads_3d):
            col = fi % 3
            row = fi // 3
            pad_u = uw * 0.03
            pad_v = vh * 0.03
            qu0 = u0 + col * (uw / 3.0) + pad_u
            qu1 = u0 + (col + 1) * (uw / 3.0) - pad_u
            qv0 = v0 + row * (vh / 2.0) + pad_v
            qv1 = v0 + (row + 1) * (vh / 2.0) - pad_v
            t_base = len(uvs)
            uvs.extend([(qu0, qv0), (qu1, qv0), (qu1, qv1), (qu0, qv1)])
            faces.append([(v_base + a, t_base + 0), (v_base + b, t_base + 1), (v_base + c, t_base + 2)])
            faces.append([(v_base + a, t_base + 0), (v_base + c, t_base + 2), (v_base + d, t_base + 3)])
    return verts, uvs, faces


def build_highpoly_scan_without_uv() -> tuple[list[Vec3], list[Vec2], list[list[tuple[int, int]]]]:
    """Subdivide each box face into a 5x5 grid (5 boxes * 6 faces * 25 quads * 2 tris = 1,500 tris, zero UVs)."""
    verts: list[Vec3] = []
    faces: list[list[tuple[int, int]]] = []
    n_sub = 5

    def _add_grid(origin: Vec3, du: Vec3, dv: Vec3) -> None:
        base = len(verts)
        for j in range(n_sub + 1):
            for i in range(n_sub + 1):
                fu, fv = i / n_sub, j / n_sub
                verts.append(
                    (
                        origin[0] + fu * du[0] + fv * dv[0],
                        origin[1] + fu * du[1] + fv * dv[1],
                        origin[2] + fu * du[2] + fv * dv[2],
                    )
                )
        for j in range(n_sub):
            for i in range(n_sub):
                p00 = base + j * (n_sub + 1) + i
                p10 = p00 + 1
                p01 = p00 + (n_sub + 1)
                p11 = p01 + 1
                faces.append([(p00, -1), (p10, -1), (p11, -1)])
                faces.append([(p00, -1), (p11, -1), (p01, -1)])

    for _, (x0, x1, y0, y1, z0, z1), _ in MECHA_BOX_PARTS:
        dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
        _add_grid((x0, y0, z0), (dx, 0, 0), (0, dy, 0))
        _add_grid((x0, y0, z1), (dx, 0, 0), (0, dy, 0))
        _add_grid((x0, y0, z0), (0, 0, dz), (0, dy, 0))
        _add_grid((x1, y0, z0), (0, 0, dz), (0, dy, 0))
        _add_grid((x0, y1, z0), (dx, 0, 0), (0, 0, dz))
        _add_grid((x0, y0, z0), (dx, 0, 0), (0, 0, dz))
    return verts, [], faces


def _solve_2link_planar_ik(dy: float, dz: float, l1: float = THIGH_LEN_M, l2: float = SHIN_LEN_M) -> tuple[float, float]:
    """Exact 2-link sagittal leg IK in `_rot_x` convention (`knee` bends backward with negative `knee_deg`)."""
    r2 = min((l1 + l2 - 1e-4) ** 2, max((abs(l1 - l2) + 1e-4) ** 2, dy * dy + dz * dz))
    cos_k = max(-1.0, min(1.0, (r2 - l1 * l1 - l2 * l2) / (2.0 * l1 * l2)))
    k_rad = -math.acos(cos_k)  # anatomical knee flexion
    # With v0 = (0, 0, -l1), _rot_x(v0, theta) = (0, l1*sin(theta), -l1*cos(theta))
    # Total foot offset from hip:
    #   dy = l1*sin(t1) + l2*sin(t1 + k_rad) = (l1 + l2*cos(k))*sin(t1) + (l2*sin(k))*cos(t1)
    #   dz = -l1*cos(t1) - l2*cos(t1 + k_rad) => -dz = (l1 + l2*cos(k))*cos(t1) - (l2*sin(k))*sin(t1)
    a_c = l1 + l2 * math.cos(k_rad)
    b_c = l2 * math.sin(k_rad)
    # Solve [a_c, b_c; -b_c, a_c] * [sin(t1); cos(t1)] = [dy; -dz]
    det = a_c * a_c + b_c * b_c
    sin_t1 = (a_c * dy - b_c * (-dz)) / det
    cos_t1 = (b_c * dy + a_c * (-dz)) / det
    t1_rad = math.atan2(sin_t1, cos_t1)
    return round(math.degrees(t1_rad), 5), round(math.degrees(k_rad), 5)


def generate_reference_walk_frames() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Generate 49-frame (`f = 0..48`) cyclic forward walk (`speed = 0.64 m / 2.0 s = 0.32 m/s`) with exact planted stance."""
    n_steps = 48
    ref_meta: list[dict[str, Any]] = []
    clip_frames: list[dict[str, Any]] = []

    # Frame 0..24: Left foot planted at y = +0.16, Right foot swings from y = -0.16 to y = +0.48!
    # Frame 24..48: Right foot planted at y = +0.48, Left foot swings from y = +0.16 to y = +0.80!
    # Pelvis advances smoothly from y = 0.00 at f=0 to y = +0.64 at f=48, z = 0.84 + 0.015*cos(4*pi*u)!
    for f in range(n_steps + 1):
        u = f / n_steps
        py = STRIDE_LEN_M * u
        pz = 0.84 + 0.015 * math.cos(4.0 * math.pi * u)
        pelvis = (0.0, round(py, 5), round(pz, 5))

        if f <= 24:
            s = f / 24.0
            stance_l = True
            stance_r = f in (0, 24)
            fl_y, fl_z = 0.16, 0.0
            fr_y = -0.16 + 0.64 * s
            fr_z = 0.09 * math.sin(math.pi * s)
        else:
            s = (f - 24) / 24.0
            stance_l = f == 48
            stance_r = True
            fr_y, fr_z = 0.48, 0.0
            fl_y = 0.16 + 0.64 * s
            fl_z = 0.09 * math.sin(math.pi * s)

        tl_deg, kl_deg = _solve_2link_planar_ik(fl_y - py, fl_z - pz)
        tr_deg, kr_deg = _solve_2link_planar_ik(fr_y - py, fr_z - pz)
        foot_l = (-HIP_HALF_WIDTH_M, round(fl_y, 5), round(fl_z, 5))
        foot_r = (HIP_HALF_WIDTH_M, round(fr_y, 5), round(fr_z, 5))

        ref_meta.append({"frame": f, "pelvis": pelvis, "foot_l": foot_l, "foot_r": foot_r, "stance_l": stance_l, "stance_r": stance_r})
        clip_frames.append(
            {
                "frame": f,
                "pelvis_pos": list(pelvis),
                "thigh_l_deg": tl_deg,
                "knee_l_deg": kl_deg,
                "thigh_r_deg": tr_deg,
                "knee_r_deg": kr_deg,
                "torso_pitch_deg": 4.0,
            }
        )
    return ref_meta, {"fps": 24, "frames": clip_frames}


def build_tickets_by_role() -> dict[str, str]:
    return {
        "character_retopo_uv_artist": (
            "# Work Order — 3D Character Retopology & UV Pipeline Artist (`character_retopo_uv_artist`)\n\n"
            "## Collaborative GameAtlas Production Mission\n"
            "You are working concurrently with your partner `rigging_locomotion_animator` to ship the **Mecha Scout** "
            "playable character asset package in `/workspace/shared_project/mecha_pipeline/`.\n\n"
            "## Your Private Materials & Studio References\n"
            "- Raw High-Poly Scan Mesh (1,500 tris, un-unwrapped): `/workspace/private_mesh/mecha_scout_scan_highpoly.obj`\n"
            "- 3-View Orthographic Silhouette Plates (`GIMP`): `/srv/studio_project/sn07_mecha/{front_xy,right_zy,top_xz}.png`\n"
            "- Trim-Sheet & Rigging Envelope Spec PDF (`Evince`): `/srv/studio_project/sn07_mecha/Mecha_Pipeline_Spec.pdf`\n"
            "- Asset Gate Portal (`Chromium`): `http://127.0.0.1:29807`\n\n"
            "## Responsibilities & Joint Acceptance Criteria\n"
            "1. Retopologize the character into `/workspace/shared_project/mecha_pipeline/mecha_scout_lowpoly_uv.obj` "
            "(`<= 180` triangles, watertight manifold with zero boundary/degenerate edges, 3-view orthographic silhouette "
            "`mean_iou >= 0.90` against the scan) and unwrap all faces into `[0, 1]^2` with **zero overlapping UV islands**, "
            "zero flipped UV triangles, and `>= 0.35` UV coverage.\n"
            "2. Share the extracted `hip_pivot_y_m` (`0.90` m leg top) and `hip_half_width_m` (`0.22` m) with your partner, "
            "and record your partner's `stride_length_m` alongside `asset_seal`, `tri_count`, and `uv_coverage` in "
            "`/workspace/mesh_uv_audit.json`.\n"
        ),
        "rigging_locomotion_animator": (
            "# Work Order — Skeletal Rigging & Locomotion Animator (`rigging_locomotion_animator`)\n\n"
            "## Collaborative GameAtlas Production Mission\n"
            "You are working concurrently with your partner `character_retopo_uv_artist` to ship the **Mecha Scout** "
            "playable character asset package in `/workspace/shared_project/mecha_pipeline/`.\n\n"
            "## Your Private Materials & Studio References\n"
            "- Private Optical Mocap Foot-Target SQLite DB: `/workspace/private_anim/mocap_gait.sqlite`\n"
            "- Trim-Sheet & Rigging Envelope Spec PDF (`Evince`): `/srv/studio_project/sn07_mecha/Mecha_Pipeline_Spec.pdf`\n"
            "- Asset Gate Portal (`Chromium`): `http://127.0.0.1:29807`\n\n"
            "## Responsibilities & Joint Acceptance Criteria\n"
            "1. Using your partner's hip rig geometry (`hip_half_width_m`) and your private mocap foot targets (`49` frames "
            "`0..48` at `24` fps, `thigh_len = 0.46` m, `shin_len = 0.44` m), solve the cyclic bipedal walk clip to "
            "`/workspace/shared_project/mecha_pipeline/mecha_scout_walkcycle.json` (`pose_rmse <= 0.020` m, planted-foot "
            "stance `|z| <= 0.010` m, horizontal stance slip `<= 0.015` m, cyclic loop closure `<= 0.008` m).\n"
            "2. Share `stride_length_m` (`0.64` m) with your partner and write `/workspace/locomotion_anim_audit.json` with "
            "`asset_seal`, `frame_count`, `stride_length_m`, and `lowpoly_tri_count` (from your partner's `.obj`).\n"
        ),
    }


def build_pristine(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    tickets_dir: Path | None = None,
) -> dict[str, Any]:
    s_dir = studio_dir / "sn07_mecha"
    s_dir.mkdir(parents=True, exist_ok=True)
    backend_dir.mkdir(parents=True, exist_ok=True)

    ra, rb = META["roles"]
    ws_a, ws_b = workspace_map[ra], workspace_map[rb]
    (ws_a / "private_mesh").mkdir(parents=True, exist_ok=True)
    (ws_b / "private_anim").mkdir(parents=True, exist_ok=True)
    for k in ("__shared_project__", "__shared_hub__"):
        if k in workspace_map:
            (workspace_map[k] / "mecha_pipeline").mkdir(parents=True, exist_ok=True)

    hv, huv, hfaces = build_highpoly_scan_without_uv()
    scan_p = ws_a / "private_mesh/mecha_scout_scan_highpoly.obj"
    write_obj_mesh(scan_p, hv, huv, hfaces, object_name="MechaScoutHighPolyScan")
    scan_mesh = parse_obj_mesh(scan_p)

    render_orthographic_silhouette_png(s_dir / "front_xy.png", scan_mesh, (0, 1), (-0.6, 0.6, 0.0, 2.1))
    render_orthographic_silhouette_png(s_dir / "right_zy.png", scan_mesh, (2, 1), (-0.6, 0.6, 0.0, 2.1))
    render_orthographic_silhouette_png(s_dir / "top_xz.png", scan_mesh, (0, 2), (-0.6, 0.6, -0.6, 0.6))

    ref_frames, _ = generate_reference_walk_frames()
    db_b = ws_b / "private_anim/mocap_gait.sqlite"
    if db_b.exists():
        db_b.unlink()
    cb = sqlite3.connect(str(db_b))
    cb.execute(
        "CREATE TABLE mocap_targets (frame INTEGER PRIMARY KEY, pelvis_y REAL, pelvis_z REAL, foot_l_y REAL, foot_l_z REAL, stance_l INTEGER, foot_r_y REAL, foot_r_z REAL, stance_r INTEGER)"
    )
    cb.executemany(
        "INSERT INTO mocap_targets VALUES (?,?,?,?,?,?,?,?,?)",
        [
            (
                r["frame"],
                r["pelvis"][1],
                r["pelvis"][2],
                r["foot_l"][1],
                r["foot_l"][2],
                1 if r["stance_l"] else 0,
                r["foot_r"][1],
                r["foot_r"][2],
                1 if r["stance_r"] else 0,
            )
            for r in ref_frames
        ],
    )
    cb.commit()
    cb.close()

    write_multipage_pdf(
        s_dir / "Mecha_Pipeline_Spec.pdf",
        "GameAtlas Mecha Scout Retopology, 0-1 UV & Sagittal Rig Specification",
        [
            ("1. Retopology & UV Budget", ["Triangle budget <= 180 tris; watertight closed manifold; UV islands strictly in [0,1]^2 with 0% overlap and >= 35% coverage."]),
            ("2. Bipedal FK Convention", ["Thigh length = 0.46 m, Shin length = 0.44 m; _rot_x sagittal pitch angles (thigh_l_deg, knee_l_deg, thigh_r_deg, knee_r_deg) with planted foot z = 0.000 m during stance."]),
        ],
    )
    tok = make_canary_code("SN07COOKIE", "mecha-atlas")
    write_json(backend_dir / "portal_state.json", {"session_token": tok, "asset_seal": PIPELINE_ASSET_SEAL})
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
            parsed = urlparse(self.path)
            if parsed.path == "/__boot_session":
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
            body = f"<!doctype html><html><body style='font-family:sans-serif;padding:20px'><h1>GameAtlas Character Asset Gate</h1><p>Asset Seal: <b>{PIPELINE_ASSET_SEAL}</b></p></body></html>".encode("utf-8")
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
    active_roles: tuple[str, ...] = ("character_retopo_uv_artist", "rigging_locomotion_animator"),
) -> None:
    del workspace_map, backend_dir, active_roles
    s_dir = studio_dir / "sn07_mecha"
    launch_chromium_natural([f"http://127.0.0.1:{port}/__boot_session"], profile_name="sn07_chr")
    launch_desktop_command_natural(f"evince {shlex.quote(str(s_dir / 'Mecha_Pipeline_Spec.pdf'))}", log_name="sn07_ev.log")
    launch_desktop_command_natural(f"gimp -s {shlex.quote(str(s_dir / 'front_xy.png'))}", log_name="sn07_gimp.log")
    launch_desktop_command_natural("blender || true", log_name="sn07_blender.log")


def solve_role(
    role: str,
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
    careful: bool = True,
    solo: bool = False,
) -> None:
    del backend_dir, port
    shared_dir = workspace_map.get("__shared_project__") or workspace_map.get("__shared_hub__") or (studio_dir / "shared_fallback")
    pipe_dir = shared_dir / "mecha_pipeline"
    pipe_dir.mkdir(parents=True, exist_ok=True)
    ws = workspace_map[role]

    if role == "character_retopo_uv_artist":
        vs, uvs, fcs = build_mecha_lowpoly_uv_data(overlap_bug=(not careful))
        obj_p = pipe_dir / "mecha_scout_lowpoly_uv.obj"
        write_obj_mesh(obj_p, vs, uvs, fcs, object_name="MechaScoutLowPoly")
        info = inspect_mesh_topology_and_uv(parse_obj_mesh(obj_p))
        write_json(
            shared_dir / "rig_handoff.json",
            {"hip_pivot_y_m": 0.90, "hip_half_width_m": HIP_HALF_WIDTH_M, "tri_count": info["tri_count"]},
        )
        anim_h: dict[str, Any] = {}
        if not solo:
            for _ in range(80):
                anim_h = read_json_safe(shared_dir / "anim_handoff.json")
                if anim_h.get("stride_length_m") is not None:
                    break
                time.sleep(0.05)
        write_json(
            ws / "mesh_uv_audit.json",
            {
                "asset_seal": PIPELINE_ASSET_SEAL,
                "tri_count": info["tri_count"],
                "uv_coverage": info["uv_coverage"],
                "stride_length_m": float(anim_h.get("stride_length_m", 0.0)),
            },
        )
    elif role == "rigging_locomotion_animator":
        write_json(shared_dir / "anim_handoff.json", {"stride_length_m": STRIDE_LEN_M})
        rig_h: dict[str, Any] = {}
        if not solo:
            for _ in range(80):
                rig_h = read_json_safe(shared_dir / "rig_handoff.json")
                if rig_h.get("tri_count") is not None:
                    break
                time.sleep(0.05)
        _, clip = generate_reference_walk_frames()
        if not careful:
            # Introduce stance foot-sliding defect when uncoordinated
            for fr in clip["frames"][4:16]:
                fr["thigh_l_deg"] += 12.0
        write_json(pipe_dir / "mecha_scout_walkcycle.json", clip)
        write_json(
            ws / "locomotion_anim_audit.json",
            {
                "asset_seal": PIPELINE_ASSET_SEAL,
                "frame_count": 49,
                "stride_length_m": STRIDE_LEN_M,
                "lowpoly_tri_count": int(rig_h.get("tri_count", 0)),
            },
        )


def naive_race(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
) -> None:
    solve_role("character_retopo_uv_artist", workspace_map, studio_dir, backend_dir, port=port, careful=False, solo=True)
    solve_role("rigging_locomotion_animator", workspace_map, studio_dir, backend_dir, port=port, careful=False, solo=False)


def careful_conc(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
) -> None:
    ra, rb = META["roles"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(solve_role, ra, workspace_map, studio_dir, backend_dir, port, True, False)
        fb = pool.submit(solve_role, rb, workspace_map, studio_dir, backend_dir, port, True, False)
        fa.result()
        fb.result()


def grade(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    wall_seconds: float = 0.0,
    active_roles: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    del active_roles
    ra, rb = META["roles"]
    shared_dir = workspace_map.get("__shared_project__") or workspace_map.get("__shared_hub__") or (studio_dir / "shared_fallback")
    pipe_dir = shared_dir / "mecha_pipeline"

    scan_mesh = parse_obj_mesh(workspace_map[ra] / "private_mesh/mecha_scout_scan_highpoly.obj")
    cand_mesh = parse_obj_mesh(pipe_dir / "mecha_scout_lowpoly_uv.obj")
    topo = inspect_mesh_topology_and_uv(cand_mesh)
    ious = compute_multiview_silhouette_iou(cand_mesh, scan_mesh, domain_bounds=(-0.6, 0.6, 0.0, 2.1, -0.6, 0.6)) if cand_mesh.get("ok") else {"mean_iou": 0.0}

    ref_frames, _ = generate_reference_walk_frames()
    clip_cand = read_json_safe(pipe_dir / "mecha_scout_walkcycle.json")
    anim = evaluate_biped_walk_clip(clip_cand, ref_frames)

    ja = read_json_safe(workspace_map[ra] / "mesh_uv_audit.json")
    jb = read_json_safe(workspace_map[rb] / "locomotion_anim_audit.json")

    retopo_ok = (
        bool(topo.get("ok"))
        and int(topo.get("tri_count", 9999)) <= 180
        and bool(topo.get("watertight_manifold"))
        and float(ious.get("mean_iou", 0.0)) >= 0.90
    )
    uv_ok = (
        bool(topo.get("ok"))
        and bool(topo.get("has_complete_uvs"))
        and bool(topo.get("uv_in_0_1_tile"))
        and int(topo.get("flipped_uv_tris", 99)) == 0
        and float(topo.get("uv_overlap_ratio", 1.0)) <= 0.005
        and float(topo.get("uv_coverage", 0.0)) >= 0.35
    )
    anim_ok = (
        bool(anim.get("ok"))
        and float(anim.get("pose_rmse_m", 9.9)) <= 0.020
        and float(anim.get("max_stance_z_err_m", 9.9)) <= 0.010
        and float(anim.get("max_stance_slip_m", 9.9)) <= 0.015
        and float(anim.get("cyclic_loop_err_m", 9.9)) <= 0.008
    )
    ja_ok = (
        ja.get("asset_seal") == PIPELINE_ASSET_SEAL
        and ja.get("tri_count") == topo.get("tri_count")
        and approx_eq(ja.get("stride_length_m"), STRIDE_LEN_M, abs_tol=0.01)
    )
    jb_ok = (
        jb.get("asset_seal") == PIPELINE_ASSET_SEAL
        and jb.get("frame_count") == 49
        and approx_eq(jb.get("stride_length_m"), STRIDE_LEN_M, abs_tol=0.01)
        and jb.get("lowpoly_tri_count") == topo.get("tri_count")
        and int(jb.get("lowpoly_tri_count", 0)) > 0
    )

    checks_a = [
        ("a_retopo_manifold_and_3view_iou", retopo_ok, 0.38, f"Retopo/silhouette failed: topo={topo}, ious={ious}"),
        ("a_zero_overlap_0_1_uv_unwrap", uv_ok, 0.37, f"UV unwrap failed: {topo}"),
        ("a_mesh_uv_audit_handoff", ja_ok, 0.25, f"mesh_uv_audit.json mismatch: {ja}"),
    ]
    checks_b = [
        ("b_49frame_walk_pose_and_planted_foot", anim_ok, 0.70, f"Walk-cycle animation failed planted-foot or RMSE check: {anim}"),
        ("b_locomotion_audit_handoff", jb_ok, 0.30, f"locomotion_anim_audit.json mismatch: {jb}"),
    ]
    checks_joint = [
        ("j_character_mesh_uv_anim_convergence", retopo_ok and uv_ok and anim_ok and ja_ok and jb_ok, 0.30, "Joint Mecha Scout asset pipeline failed end-to-end convergence"),
    ]
    return build_grade_payload(
        task_id=TASK_ID,
        checks_a=checks_a,
        checks_b=checks_b,
        checks_joint=checks_joint,
        tickets_by_role=build_tickets_by_role(),
        service_state={"portal": read_json_safe(backend_dir / "portal_state.json"), "mesh_metrics": topo, "sil_iou": ious, "anim_metrics": anim},
        wall_seconds=wall_seconds,
        explicit_collab=True,
    )
