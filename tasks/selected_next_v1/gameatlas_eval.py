"""GameAtlas-inspired Deterministic 8-Discipline Game Pipeline Builders & Evaluators (Zero LLM Judge).

Covers all 8 GameAtlas production disciplines:
  1. Multi-view 3D Mesh Reconstruction (orthographic silhouette raster IoU & proportions)
  2. Retopology (low-poly triangle budget, manifoldness & silhouette preservation)
  3. 0-1 UV Unwrapping (bounds, zero overlap, coverage & Jacobian texel-density consistency)
  4. Skeletal Animation (FK joint pose RMSE, stance-phase planted-foot zero-slip & loop closure)
  5. 3D Scene Layout (asset selection, instance counts, floor contact & AABB non-penetration)
  6. Perspective Camera Recovery (extrinsics, vertical FOV & 1280x720 landmark reprojection RMSE)
  7. Multi-Stage Rendering Ladder (4-stage PBR/shadow/ACES render buffer MAE & PSNR)
  8. Layered 2D Key Art (`.psd` binary `8BPS` raw + PackBits RLE decoder/compositor & `.png` parity)
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import struct
import subprocess
import tempfile
from typing import Any

from tasks.selected_next_v1.common import decode_rgba_png, encode_rgba_png
from tasks.selected_next_v1.web_eval import find_node_binary

Vec3 = tuple[float, float, float]
Vec2 = tuple[float, float]


# ---------------------------------------------------------------------------
# 1-3. Wavefront OBJ / glTF 2.0 Mesh, Orthographic Silhouette & UV Verifier
# ---------------------------------------------------------------------------
def write_obj_mesh(
    path: Path,
    verts: list[Vec3],
    uvs: list[Vec2],
    faces: list[list[tuple[int, int]]],
    object_name: str = "MeshAsset",
) -> None:
    """Write Wavefront `.obj` with 0-based `verts`, `uvs`, and `faces` of `(v_idx, vt_idx)` pairs."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"# GameAtlas Mesh Asset\no {object_name}"]
    for vx, vy, vz in verts:
        lines.append(f"v {vx:.6f} {vy:.6f} {vz:.6f}")
    for u, v in uvs:
        lines.append(f"vt {u:.6f} {v:.6f}")
    for f in faces:
        if uvs:
            toks = [f"{vi + 1}/{ti + 1}" for vi, ti in f]
        else:
            toks = [f"{vi + 1}" for vi, _ in f]
        lines.append("f " + " ".join(toks))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_obj_mesh(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"ok": False, "error": "missing_obj", "verts": [], "uvs": [], "tris": []}
    verts: list[Vec3] = []
    uvs: list[Vec2] = []
    tris: list[tuple[tuple[int, int], tuple[int, int], tuple[int, int]]] = []
    raw_poly_count = 0
    for raw_ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
        ln = raw_ln.strip()
        if not ln or ln.startswith("#"):
            continue
        parts = ln.split()
        if parts[0] == "v" and len(parts) >= 4:
            verts.append((float(parts[1]), float(parts[2]), float(parts[3])))
        elif parts[0] == "vt" and len(parts) >= 3:
            uvs.append((float(parts[1]), float(parts[2])))
        elif parts[0] == "f" and len(parts) >= 4:
            raw_poly_count += 1
            corner_list: list[tuple[int, int]] = []
            for tok in parts[1:]:
                segs = tok.split("/")
                vi = int(segs[0])
                vi = (vi - 1) if vi > 0 else (len(verts) + vi)
                ti = -1
                if len(segs) >= 2 and segs[1]:
                    t_raw = int(segs[1])
                    ti = (t_raw - 1) if t_raw > 0 else (len(uvs) + t_raw)
                corner_list.append((vi, ti))
            for k in range(1, len(corner_list) - 1):
                tris.append((corner_list[0], corner_list[k], corner_list[k + 1]))
    return {
        "ok": len(verts) >= 4 and len(tris) >= 4,
        "verts": verts,
        "uvs": uvs,
        "tris": tris,
        "poly_count": raw_poly_count,
        "tri_count": len(tris),
    }


def _tri_area_3d(a: Vec3, b: Vec3, c: Vec3) -> float:
    ab = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    ac = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
    cx = ab[1] * ac[2] - ab[2] * ac[1]
    cy = ab[2] * ac[0] - ab[0] * ac[2]
    cz = ab[0] * ac[1] - ab[1] * ac[0]
    return 0.5 * math.sqrt(cx * cx + cy * cy + cz * cz)


def _rasterize_2d_tris(
    tris_2d: list[tuple[Vec2, Vec2, Vec2]],
    bounds: tuple[float, float, float, float],
    res: int = 64,
) -> list[int]:
    umin, umax, vmin, vmax = bounds
    uspan = max(1e-6, umax - umin)
    vspan = max(1e-6, vmax - vmin)
    counts = [0] * (res * res)
    for (ax, ay), (bx, by), (cx, cy) in tris_2d:
        p0 = ((ax - umin) / uspan * res, (ay - vmin) / vspan * res)
        p1 = ((bx - umin) / uspan * res, (by - vmin) / vspan * res)
        p2 = ((cx - umin) / uspan * res, (cy - vmin) / vspan * res)
        x0 = max(0, int(math.floor(min(p0[0], p1[0], p2[0]))))
        x1 = min(res - 1, int(math.ceil(max(p0[0], p1[0], p2[0]))))
        y0 = max(0, int(math.floor(min(p0[1], p1[1], p2[1]))))
        y1 = min(res - 1, int(math.ceil(max(p0[1], p1[1], p2[1]))))
        denom = (p1[1] - p2[1]) * (p0[0] - p2[0]) + (p2[0] - p1[0]) * (p0[1] - p2[1])
        if abs(denom) < 1e-9:
            continue
        for py in range(y0, y1 + 1):
            sy = py + 0.5
            for px in range(x0, x1 + 1):
                sx = px + 0.5
                w0 = ((p1[1] - p2[1]) * (sx - p2[0]) + (p2[0] - p1[0]) * (sy - p2[1])) / denom
                w1 = ((p2[1] - p0[1]) * (sx - p2[0]) + (p0[0] - p2[0]) * (sy - p2[1])) / denom
                w2 = 1.0 - w0 - w1
                if w0 >= -1e-4 and w1 >= -1e-4 and w2 >= -1e-4:
                    counts[py * res + px] += 1
    return counts


def compute_multiview_silhouette_iou(
    mesh_cand: dict[str, Any],
    mesh_ref: dict[str, Any],
    domain_bounds: tuple[float, float, float, float, float, float] = (-1.2, 1.2, 0.0, 2.4, -1.2, 1.2),
    res: int = 64,
) -> dict[str, float]:
    xmin, xmax, ymin, ymax, zmin, zmax = domain_bounds

    def _proj(m: dict[str, Any], axes: tuple[int, int]) -> list[tuple[Vec2, Vec2, Vec2]]:
        vs = m["verts"]
        i0, i1 = axes
        return [
            ((vs[a[0]][i0], vs[a[0]][i1]), (vs[b[0]][i0], vs[b[0]][i1]), (vs[c[0]][i0], vs[c[0]][i1]))
            for a, b, c in m["tris"]
        ]

    views = {
        "front_xy": ((0, 1), (xmin, xmax, ymin, ymax)),
        "right_zy": ((2, 1), (zmin, zmax, ymin, ymax)),
        "top_xz": ((0, 2), (xmin, xmax, zmin, zmax)),
    }
    ious: dict[str, float] = {}
    for vname, (ax, bnd) in views.items():
        ca = _rasterize_2d_tris(_proj(mesh_cand, ax), bnd, res=res)
        cr = _rasterize_2d_tris(_proj(mesh_ref, ax), bnd, res=res)
        inter = sum(1 for a, b in zip(ca, cr) if a > 0 and b > 0)
        union = sum(1 for a, b in zip(ca, cr) if a > 0 or b > 0)
        ious[vname] = round(inter / max(1, union), 4)
    ious["mean_iou"] = round(sum(ious.values()) / 3.0, 4)
    return ious


def render_orthographic_silhouette_png(
    path: Path,
    mesh: dict[str, Any],
    axes: tuple[int, int],
    bounds: tuple[float, float, float, float],
    size: int = 256,
    fg_rgba: tuple[int, int, int, int] = (37, 99, 235, 255),
    bg_rgba: tuple[int, int, int, int] = (15, 23, 42, 255),
) -> None:
    vs = mesh["verts"]
    i0, i1 = axes
    tris_2d = [
        ((vs[a[0]][i0], vs[a[0]][i1]), (vs[b[0]][i0], vs[b[0]][i1]), (vs[c[0]][i0], vs[c[0]][i1]))
        for a, b, c in mesh["tris"]
    ]
    occ = _rasterize_2d_tris(tris_2d, bounds, res=size)
    rgba = bytearray(size * size * 4)
    for py in range(size):
        src_y = size - 1 - py
        for px in range(size):
            col = fg_rgba if occ[src_y * size + px] > 0 else bg_rgba
            off = (py * size + px) * 4
            rgba[off : off + 4] = bytes(col)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encode_rgba_png(size, size, rgba))


def inspect_mesh_topology_and_uv(mesh: dict[str, Any], res_uv: int = 128) -> dict[str, Any]:
    if not mesh.get("ok"):
        return {"ok": False, "error": mesh.get("error", "invalid_mesh")}
    verts: list[Vec3] = mesh["verts"]
    uvs: list[Vec2] = mesh["uvs"]
    tris = mesh["tris"]

    edge_counts: dict[tuple[int, int], int] = {}
    degenerate_3d = 0
    total_area_3d = 0.0
    uv_tris: list[tuple[Vec2, Vec2, Vec2]] = []
    uv_in_unit = True
    flipped_uv = 0
    total_uv_area = 0.0
    density_ratios: list[float] = []
    missing_uv = False

    for a, b, c in tris:
        va, vb, vc = verts[a[0]], verts[b[0]], verts[c[0]]
        area3 = _tri_area_3d(va, vb, vc)
        if area3 < 1e-8:
            degenerate_3d += 1
        total_area_3d += area3
        for u_i, v_i in ((a[0], b[0]), (b[0], c[0]), (c[0], a[0])):
            ek = (min(u_i, v_i), max(u_i, v_i))
            edge_counts[ek] = edge_counts.get(ek, 0) + 1
        if a[1] < 0 or b[1] < 0 or c[1] < 0 or max(a[1], b[1], c[1]) >= len(uvs):
            missing_uv = True
            continue
        ua, ub, uc = uvs[a[1]], uvs[b[1]], uvs[c[1]]
        for pu, pv in (ua, ub, uc):
            if pu < -1e-4 or pu > 1.0001 or pv < -1e-4 or pv > 1.0001:
                uv_in_unit = False
        signed_uv2 = (ub[0] - ua[0]) * (uc[1] - ua[1]) - (ub[1] - ua[1]) * (uc[0] - ua[0])
        uv_area = 0.5 * abs(signed_uv2)
        if signed_uv2 <= 1e-9:
            flipped_uv += 1
        total_uv_area += uv_area
        if area3 > 1e-6 and uv_area > 1e-8:
            density_ratios.append(math.sqrt(uv_area / area3))
        uv_tris.append((ua, ub, uc))

    boundary_edges = sum(1 for cnt in edge_counts.values() if cnt == 1)
    nonmanifold_edges = sum(1 for cnt in edge_counts.values() if cnt > 2)
    uv_occ = _rasterize_2d_tris(uv_tris, (0.0, 1.0, 0.0, 1.0), res=res_uv) if uv_tris else []
    overlap_texels = sum(1 for c in uv_occ if c > 1)
    covered_texels = sum(1 for c in uv_occ if c >= 1)
    overlap_ratio = overlap_texels / max(1, covered_texels)

    if density_ratios:
        mean_d = sum(density_ratios) / len(density_ratios)
        std_d = math.sqrt(sum((d - mean_d) ** 2 for d in density_ratios) / len(density_ratios))
        texel_cv = std_d / max(1e-6, mean_d)
    else:
        texel_cv = 9.99

    xs = [v[0] for v in verts]
    ys = [v[1] for v in verts]
    zs = [v[2] for v in verts]
    return {
        "ok": True,
        "vert_count": len(verts),
        "tri_count": len(tris),
        "degenerate_3d": degenerate_3d,
        "watertight_manifold": boundary_edges == 0 and nonmanifold_edges == 0 and degenerate_3d == 0,
        "boundary_edges": boundary_edges,
        "nonmanifold_edges": nonmanifold_edges,
        "bbox_min": (round(min(xs), 4), round(min(ys), 4), round(min(zs), 4)),
        "bbox_max": (round(max(xs), 4), round(max(ys), 4), round(max(zs), 4)),
        "total_area_3d": round(total_area_3d, 5),
        "has_complete_uvs": (not missing_uv) and len(uv_tris) == len(tris),
        "uv_in_0_1_tile": uv_in_unit,
        "flipped_uv_tris": flipped_uv,
        "uv_coverage": round(total_uv_area, 4),
        "uv_overlap_ratio": round(overlap_ratio, 5),
        "texel_density_cv": round(texel_cv, 4),
    }


# ---------------------------------------------------------------------------
# 4. Skeletal Rig Forward Kinematics & Planted-Foot Animation Verifier
# ---------------------------------------------------------------------------
def _rot_x(v: Vec3, rad: float) -> Vec3:
    c, s = math.cos(rad), math.sin(rad)
    return (v[0], v[1] * c - v[2] * s, v[1] * s + v[2] * c)


def _rot_z(v: Vec3, rad: float) -> Vec3:
    c, s = math.cos(rad), math.sin(rad)
    return (v[0] * c - v[1] * s, v[0] * s + v[1] * c, v[2])


def evaluate_biped_walk_clip(
    clip_data: dict[str, Any],
    ref_frames: list[dict[str, Any]],
    *,
    expected_frames: int = 49,
    hip_half_width: float = 0.22,
    thigh_len: float = 0.46,
    shin_len: float = 0.44,
) -> dict[str, Any]:
    """Evaluate a 48-step (`frames 0..48`) cyclic bipedal walk clip with planted-foot contact checks."""
    frames = clip_data.get("frames")
    if not isinstance(frames, list) or len(frames) != expected_frames:
        return {"ok": False, "error": f"expected_{expected_frames}_frames"}

    pose_sq_err = 0.0
    pose_cnt = 0
    max_stance_z_err = 0.0
    max_stance_slip = 0.0
    min_limb_clearance = 999.0

    left_stance_xy: list[tuple[float, float]] = []
    right_stance_xy: list[tuple[float, float]] = []

    fk_world: list[dict[str, Vec3]] = []
    for idx, fr in enumerate(frames):
        try:
            pelvis = tuple(float(x) for x in fr["pelvis_pos"])
            lh_pitch = math.radians(float(fr["thigh_l_deg"]))
            lk_pitch = math.radians(float(fr["knee_l_deg"]))
            rh_pitch = math.radians(float(fr["thigh_r_deg"]))
            rk_pitch = math.radians(float(fr["knee_r_deg"]))
            torso_lean = math.radians(float(fr.get("torso_pitch_deg", 0.0)))
        except Exception as exc:
            return {"ok": False, "error": f"frame_{idx}_invalid:{exc}"}

        hip_l = (pelvis[0] - hip_half_width, pelvis[1], pelvis[2])
        hip_r = (pelvis[0] + hip_half_width, pelvis[1], pelvis[2])
        dk_l = _rot_x((0.0, 0.0, -thigh_len), lh_pitch)
        knee_l = (hip_l[0] + dk_l[0], hip_l[1] + dk_l[1], hip_l[2] + dk_l[2])
        df_l = _rot_x((0.0, 0.0, -shin_len), lh_pitch + lk_pitch)
        foot_l = (knee_l[0] + df_l[0], knee_l[1] + df_l[1], knee_l[2] + df_l[2])

        dk_r = _rot_x((0.0, 0.0, -thigh_len), rh_pitch)
        knee_r = (hip_r[0] + dk_r[0], hip_r[1] + dk_r[1], hip_r[2] + dk_r[2])
        df_r = _rot_x((0.0, 0.0, -shin_len), rh_pitch + rk_pitch)
        foot_r = (knee_r[0] + df_r[0], knee_r[1] + df_r[1], knee_r[2] + df_r[2])

        dt = _rot_x((0.0, 0.0, 0.52), torso_lean)
        chest = (pelvis[0] + dt[0], pelvis[1] + dt[1], pelvis[2] + dt[2])

        fk_world.append({"pelvis": pelvis, "knee_l": knee_l, "foot_l": foot_l, "knee_r": knee_r, "foot_r": foot_r, "chest": chest})
        knee_dist = math.dist(knee_l, knee_r)
        foot_dist = math.dist(foot_l, foot_r)
        min_limb_clearance = min(min_limb_clearance, knee_dist, foot_dist)

        ref = ref_frames[idx]
        for key_pt, cand_pt in (("pelvis", pelvis), ("foot_l", foot_l), ("foot_r", foot_r)):
            rpt = ref[key_pt]
            pose_sq_err += sum((cand_pt[d] - rpt[d]) ** 2 for d in range(3))
            pose_cnt += 3

        if ref.get("stance_l"):
            max_stance_z_err = max(max_stance_z_err, abs(foot_l[2] - 0.0))
            left_stance_xy.append((foot_l[0], foot_l[1]))
        else:
            if len(left_stance_xy) >= 2:
                ax, ay = left_stance_xy[0]
                for bx, by in left_stance_xy[1:]:
                    max_stance_slip = max(max_stance_slip, math.hypot(bx - ax, by - ay))
            left_stance_xy = []

        if ref.get("stance_r"):
            max_stance_z_err = max(max_stance_z_err, abs(foot_r[2] - 0.0))
            right_stance_xy.append((foot_r[0], foot_r[1]))
        else:
            if len(right_stance_xy) >= 2:
                ax, ay = right_stance_xy[0]
                for bx, by in right_stance_xy[1:]:
                    max_stance_slip = max(max_stance_slip, math.hypot(bx - ax, by - ay))
            right_stance_xy = []

    for seg in (left_stance_xy, right_stance_xy):
        if len(seg) >= 2:
            ax, ay = seg[0]
            for bx, by in seg[1:]:
                max_stance_slip = max(max_stance_slip, math.hypot(bx - ax, by - ay))

    # Cyclic loop closure (in pelvis-relative local frame: frame 0 vs frame N-1)
    f0, fN = fk_world[0], fk_world[-1]
    rel0_l = tuple(f0["foot_l"][d] - f0["pelvis"][d] for d in range(3))
    relN_l = tuple(fN["foot_l"][d] - fN["pelvis"][d] for d in range(3))
    rel0_r = tuple(f0["foot_r"][d] - f0["pelvis"][d] for d in range(3))
    relN_r = tuple(fN["foot_r"][d] - fN["pelvis"][d] for d in range(3))
    loop_err = max(
        abs(f0["pelvis"][2] - fN["pelvis"][2]),
        math.dist(rel0_l, relN_l),
        math.dist(rel0_r, relN_r),
    )
    rmse = math.sqrt(pose_sq_err / max(1, pose_cnt))
    return {
        "ok": True,
        "pose_rmse_m": round(rmse, 5),
        "max_stance_z_err_m": round(max_stance_z_err, 5),
        "max_stance_slip_m": round(max_stance_slip, 5),
        "min_limb_clearance_m": round(min_limb_clearance, 4),
        "cyclic_loop_err_m": round(loop_err, 5),
    }


# ---------------------------------------------------------------------------
# 5-6. 3D Scene Layout & Perspective Camera Landmark Projection Verifier
# ---------------------------------------------------------------------------
def project_point_pinhole(
    pt: Vec3,
    *,
    cam_pos: Vec3,
    cam_target: Vec3,
    fov_y_deg: float,
    width: int = 1280,
    height: int = 720,
) -> tuple[float, float, float] | None:
    fx, fy, fz = cam_target[0] - cam_pos[0], cam_target[1] - cam_pos[1], cam_target[2] - cam_pos[2]
    flen = math.sqrt(fx * fx + fy * fy + fz * fz)
    if flen < 1e-8:
        return None
    fwd = (fx / flen, fy / flen, fz / flen)
    up_ref = (0.0, 1.0, 0.0)
    rx = fwd[1] * up_ref[2] - fwd[2] * up_ref[1]
    ry = fwd[2] * up_ref[0] - fwd[0] * up_ref[2]
    rz = fwd[0] * up_ref[1] - fwd[1] * up_ref[0]
    rlen = math.sqrt(rx * rx + ry * ry + rz * rz)
    if rlen < 1e-8:
        return None
    right = (rx / rlen, ry / rlen, rz / rlen)
    up = (
        right[1] * fwd[2] - right[2] * fwd[1],
        right[2] * fwd[0] - right[0] * fwd[2],
        right[0] * fwd[1] - right[1] * fwd[0],
    )
    rel = (pt[0] - cam_pos[0], pt[1] - cam_pos[1], pt[2] - cam_pos[2])
    cx = rel[0] * right[0] + rel[1] * right[1] + rel[2] * right[2]
    cy = rel[0] * up[0] + rel[1] * up[1] + rel[2] * up[2]
    cz = rel[0] * fwd[0] + rel[1] * fwd[1] + rel[2] * fwd[2]
    if cz <= 0.05:
        return None
    tan_half = math.tan(math.radians(fov_y_deg) * 0.5)
    aspect = width / max(1, height)
    ndc_x = cx / (cz * tan_half * aspect)
    ndc_y = cy / (cz * tan_half)
    u_px = (ndc_x * 0.5 + 0.5) * width
    v_px = (0.5 - ndc_y * 0.5) * height
    return (round(u_px, 3), round(v_px, 3), round(cz, 4))


# ---------------------------------------------------------------------------
# 7. Deterministic 4-Stage Shader/Render Ladder Pixel Metrics
# ---------------------------------------------------------------------------
def evaluate_js_shader_ladder(js_module_path: Path, test_harness_payload: dict[str, Any]) -> dict[str, Any]:
    if not js_module_path.is_file():
        return {"ok": False, "error": "missing_shader_module"}
    node_bin = find_node_binary()
    runner_js = r"""
const fs = require('fs');
const payload = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const mod = require(process.argv[2]);
const fn = mod.shadeStagePixel || (mod.default && mod.default.shadeStagePixel);
if (typeof fn !== 'function') {
  console.log(JSON.stringify({ ok: false, error: 'missing_shadeStagePixel_export' }));
  process.exit(0);
}
const stageMetrics = {};
for (const st of [1, 2, 3, 4]) {
  const refs = payload.stage_samples[String(st)];
  let absSum = 0, sqSum = 0, n = 0;
  for (const smp of refs) {
    const out = fn(st, smp.input, payload.uniforms);
    if (!Array.isArray(out) || out.length < 3) {
      console.log(JSON.stringify({ ok: false, error: `invalid_rgb_stage_${st}` }));
      process.exit(0);
    }
    for (let c = 0; c < 3; c++) {
      const diff = Math.abs(Number(out[c]) - Number(smp.expected_rgb[c]));
      absSum += diff;
      sqSum += diff * diff;
      n++;
    }
  }
  const mae = absSum / Math.max(1, n);
  const mse = sqSum / Math.max(1, n);
  const psnr = mse <= 1e-10 ? 99.0 : (10.0 * Math.log10(1.0 / mse));
  stageMetrics[String(st)] = { mae: Number(mae.toFixed(5)), psnr_db: Number(psnr.toFixed(2)) };
}
console.log(JSON.stringify({ ok: true, stages: stageMetrics }));
"""
    with tempfile.TemporaryDirectory() as tmp:
        rp = Path(tmp) / "run_shader.js"
        pp = Path(tmp) / "payload.json"
        rp.write_text(runner_js, encoding="utf-8")
        pp.write_text(json.dumps(test_harness_payload), encoding="utf-8")
        cp = subprocess.run(
            [node_bin, str(rp), str(js_module_path.resolve()), str(pp)],
            capture_output=True,
            text=True,
            timeout=20,
        )
        if cp.returncode != 0 or not cp.stdout.strip():
            return {"ok": False, "error": cp.stderr[-400:] or "shader_eval_failed"}
        return json.loads(cp.stdout.strip().splitlines()[-1])


# ---------------------------------------------------------------------------
# 8. Binary Adobe Photoshop `.psd` (`8BPS` v1) Writer, Decoder & Compositor
# ---------------------------------------------------------------------------
def _composite_layer_onto(
    canvas_rgba: bytearray,
    cw: int,
    ch: int,
    layer: dict[str, Any],
) -> None:
    if not layer.get("visible", True):
        return
    top, left, bottom, right = layer["rect"]
    lw, lh = right - left, bottom - top
    if lw <= 0 or lh <= 0:
        return
    l_rgba: bytes | bytearray = layer["rgba"]
    opacity = max(0, min(255, int(layer.get("opacity", 255)))) / 255.0
    blend = str(layer.get("blend_mode", "norm"))

    for ly in range(lh):
        cy = top + ly
        if cy < 0 or cy >= ch:
            continue
        for lx in range(lw):
            cx = left + lx
            if cx < 0 or cx >= cw:
                continue
            soff = (ly * lw + lx) * 4
            sr, sg, sb, sa_raw = l_rgba[soff], l_rgba[soff + 1], l_rgba[soff + 2], l_rgba[soff + 3]
            sa = (sa_raw / 255.0) * opacity
            if sa <= 1e-5:
                continue
            doff = (cy * cw + cx) * 4
            dr, dg, db, da = (
                canvas_rgba[doff] / 255.0,
                canvas_rgba[doff + 1] / 255.0,
                canvas_rgba[doff + 2] / 255.0,
                canvas_rgba[doff + 3] / 255.0,
            )
            sr_f, sg_f, sb_f = sr / 255.0, sg / 255.0, sb / 255.0
            if blend == "scrn":
                br, bg_c, bb = 1.0 - (1.0 - dr) * (1.0 - sr_f), 1.0 - (1.0 - dg) * (1.0 - sg_f), 1.0 - (1.0 - db) * (1.0 - sb_f)
            elif blend == "mul ":
                br, bg_c, bb = dr * sr_f, dg * sg_f, db * sb_f
            else:
                br, bg_c, bb = sr_f, sg_f, sb_f

            out_a = sa + da * (1.0 - sa)
            if out_a <= 1e-6:
                continue
            out_r = (sa * (1.0 - da) * sr_f + sa * da * br + (1.0 - sa) * da * dr) / out_a
            out_g = (sa * (1.0 - da) * sg_f + sa * da * bg_c + (1.0 - sa) * da * dg) / out_a
            out_b = (sa * (1.0 - da) * sb_f + sa * da * bb + (1.0 - sa) * da * db) / out_a
            canvas_rgba[doff] = max(0, min(255, int(round(out_r * 255.0))))
            canvas_rgba[doff + 1] = max(0, min(255, int(round(out_g * 255.0))))
            canvas_rgba[doff + 2] = max(0, min(255, int(round(out_b * 255.0))))
            canvas_rgba[doff + 3] = max(0, min(255, int(round(out_a * 255.0))))


def composite_layers_rgba(width: int, height: int, layers: list[dict[str, Any]]) -> bytearray:
    canvas = bytearray(width * height * 4)
    for lyr in layers:
        _composite_layer_onto(canvas, width, height, lyr)
    return canvas


def write_psd_document(path: Path, width: int, height: int, layers: list[dict[str, Any]]) -> bytearray:
    """Write a standard binary Adobe Photoshop `.psd` (`8BPS` v1, RGB 8-bit) with named RGBA layers."""
    path.parent.mkdir(parents=True, exist_ok=True)
    flat = composite_layers_rgba(width, height, layers)

    header = struct.pack(">4sH6sHIIHH", b"8BPS", 1, b"\x00" * 6, 4, height, width, 8, 3)
    color_mode_sec = struct.pack(">I", 0)
    image_res_sec = struct.pack(">I", 0)

    layer_records = bytearray()
    channel_blobs: list[bytes] = []
    for lyr in layers:
        top, left, bottom, right = lyr["rect"]
        lw, lh = right - left, bottom - top
        rgba = lyr["rgba"]
        npix = lw * lh
        ch_r = bytearray(npix)
        ch_g = bytearray(npix)
        ch_b = bytearray(npix)
        ch_a = bytearray(npix)
        for p in range(npix):
            ch_r[p] = rgba[4 * p]
            ch_g[p] = rgba[4 * p + 1]
            ch_b[p] = rgba[4 * p + 2]
            ch_a[p] = rgba[4 * p + 3]
        ch_datas = [
            (-1, struct.pack(">H", 0) + bytes(ch_a)),
            (0, struct.pack(">H", 0) + bytes(ch_r)),
            (1, struct.pack(">H", 0) + bytes(ch_g)),
            (2, struct.pack(">H", 0) + bytes(ch_b)),
        ]
        rec = bytearray(struct.pack(">iiiiH", top, left, bottom, right, 4))
        for cid, cbytes in ch_datas:
            rec.extend(struct.pack(">hI", cid, len(cbytes)))
            channel_blobs.append(cbytes)
        blend_raw = str(lyr.get("blend_mode", "norm")).encode("ascii", errors="replace")[:4].ljust(4, b" ")
        opacity = max(0, min(255, int(lyr.get("opacity", 255))))
        flags = 0 if lyr.get("visible", True) else 2
        rec.extend(struct.pack(">4s4sBBBB", b"8BIM", blend_raw, opacity, 0, flags, 0))

        nm_bytes = str(lyr.get("name", "Layer")).encode("utf-8")[:255]
        pascal_len = 1 + len(nm_bytes)
        pad_len = (4 - (pascal_len % 4)) % 4
        extra = struct.pack(">II", 0, 0) + bytes([len(nm_bytes)]) + nm_bytes + (b"\x00" * pad_len)
        rec.extend(struct.pack(">I", len(extra)) + extra)
        layer_records.extend(rec)

    layer_info_payload = bytearray(struct.pack(">h", len(layers)))
    layer_info_payload.extend(layer_records)
    for cb in channel_blobs:
        layer_info_payload.extend(cb)
    if len(layer_info_payload) % 2 == 1:
        layer_info_payload.append(0)

    layer_info_block = struct.pack(">I", len(layer_info_payload)) + layer_info_payload
    global_mask_info = struct.pack(">I", 0)
    lm_payload = layer_info_block + global_mask_info
    layer_mask_sec = struct.pack(">I", len(lm_payload)) + lm_payload

    npix_doc = width * height
    flat_planes = bytearray(struct.pack(">H", 0))
    for ch_idx in (0, 1, 2, 3):
        plane = bytearray(npix_doc)
        for p in range(npix_doc):
            plane[p] = flat[4 * p + ch_idx]
        flat_planes.extend(plane)

    path.write_bytes(header + color_mode_sec + image_res_sec + layer_mask_sec + bytes(flat_planes))
    return flat


def _decode_packbits(src: bytes, expected_len: int) -> bytes:
    out = bytearray()
    i = 0
    n = len(src)
    while i < n and len(out) < expected_len:
        hdr = struct.unpack("b", src[i : i + 1])[0]
        i += 1
        if hdr >= 0:
            cnt = hdr + 1
            out.extend(src[i : i + cnt])
            i += cnt
        elif hdr != -128:
            cnt = 1 - hdr
            if i < n:
                out.extend(src[i : i + 1] * cnt)
                i += 1
    if len(out) < expected_len:
        out.extend(b"\x00" * (expected_len - len(out)))
    return bytes(out[:expected_len])


def inspect_psd_and_png(psd_path: Path, png_path: Path) -> dict[str, Any]:
    """Read binary `.psd` (`8BPS` raw or PackBits RLE), composite visible layers, and compare to `.png`."""
    if not psd_path.is_file():
        return {"ok": False, "error": "missing_psd"}
    if not png_path.is_file():
        return {"ok": False, "error": "missing_png"}
    raw = psd_path.read_bytes()
    if len(raw) < 30 or raw[:4] != b"8BPS":
        return {"ok": False, "error": "invalid_8bps_magic"}
    version, _, channels, height, width, depth, color_mode = struct.unpack(">H6sHIIHH", raw[4:26])
    if version != 1 or depth != 8 or color_mode != 3:
        return {"ok": False, "error": f"unsupported_psd_hdr(v={version},d={depth},cm={color_mode})"}

    pos = 26
    cm_len = struct.unpack(">I", raw[pos : pos + 4])[0]
    pos += 4 + cm_len
    ir_len = struct.unpack(">I", raw[pos : pos + 4])[0]
    pos += 4 + ir_len
    lm_len = struct.unpack(">I", raw[pos : pos + 4])[0]
    pos += 4
    if lm_len == 0:
        return {"ok": False, "error": "psd_has_zero_layers"}
    li_len = struct.unpack(">I", raw[pos : pos + 4])[0]
    p_li = pos + 4
    layer_count_signed = struct.unpack(">h", raw[p_li : p_li + 2])[0]
    layer_count = abs(layer_count_signed)
    p_cur = p_li + 2

    parsed_meta: list[dict[str, Any]] = []
    for _ in range(layer_count):
        top, left, bottom, right, num_ch = struct.unpack(">iiiiH", raw[p_cur : p_cur + 18])
        p_cur += 18
        ch_specs: list[tuple[int, int]] = []
        for _ in range(num_ch):
            cid, clen = struct.unpack(">hI", raw[p_cur : p_cur + 6])
            p_cur += 6
            ch_specs.append((cid, clen))
        sig, blend_raw, opacity, clipping, flags, _ = struct.unpack(">4s4sBBBB", raw[p_cur : p_cur + 12])
        p_cur += 12
        extra_len = struct.unpack(">I", raw[p_cur : p_cur + 4])[0]
        p_cur += 4
        extra_end = p_cur + extra_len
        mask_len = struct.unpack(">I", raw[p_cur : p_cur + 4])[0]
        p_nm = p_cur + 4 + mask_len
        ranges_len = struct.unpack(">I", raw[p_nm : p_nm + 4])[0]
        p_nm += 4 + ranges_len
        nm_len = raw[p_nm] if p_nm < extra_end else 0
        name = raw[p_nm + 1 : p_nm + 1 + nm_len].decode("utf-8", errors="replace")
        p_cur = extra_end
        parsed_meta.append(
            {
                "name": name,
                "rect": (top, left, bottom, right),
                "ch_specs": ch_specs,
                "blend_mode": blend_raw.decode("ascii", errors="replace"),
                "opacity": opacity,
                "visible": (flags & 0x02) == 0,
            }
        )

    layers_full: list[dict[str, Any]] = []
    for lm in parsed_meta:
        top, left, bottom, right = lm["rect"]
        lw, lh = max(0, right - left), max(0, bottom - top)
        npix = lw * lh
        ch_planes: dict[int, bytes] = {}
        for cid, clen in lm["ch_specs"]:
            c_chunk = raw[p_cur : p_cur + clen]
            p_cur += clen
            if npix == 0 or len(c_chunk) < 2:
                ch_planes[cid] = b""
                continue
            comp = struct.unpack(">H", c_chunk[:2])[0]
            if comp == 0:
                ch_planes[cid] = c_chunk[2 : 2 + npix].ljust(npix, b"\x00")
            elif comp == 1:
                rle_hdr_bytes = 2 * lh
                ch_planes[cid] = _decode_packbits(c_chunk[2 + rle_hdr_bytes :], npix)
            else:
                return {"ok": False, "error": f"unsupported_psd_channel_comp_{comp}"}
        rgba = bytearray(npix * 4)
        pr = ch_planes.get(0, b"\x00" * npix)
        pg = ch_planes.get(1, b"\x00" * npix)
        pb = ch_planes.get(2, b"\x00" * npix)
        pa = ch_planes.get(-1, b"\xff" * npix)
        non_transparent = 0
        ax0, ay0, ax1, ay1 = width, height, 0, 0
        for p in range(npix):
            a_v = pa[p]
            rgba[4 * p] = pr[p]
            rgba[4 * p + 1] = pg[p]
            rgba[4 * p + 2] = pb[p]
            rgba[4 * p + 3] = a_v
            if a_v > 16:
                non_transparent += 1
                ly, lx = divmod(p, lw)
                gx, gy = left + lx, top + ly
                ax0, ay0 = min(ax0, gx), min(ay0, gy)
                ax1, ay1 = max(ax1, gx + 1), max(ay1, gy + 1)
        layers_full.append(
            {
                **lm,
                "rgba": rgba,
                "non_transparent_px": non_transparent,
                "alpha_bbox": (ax0, ay0, ax1, ay1) if non_transparent > 0 else (0, 0, 0, 0),
            }
        )

    comp_rgba = composite_layers_rgba(width, height, layers_full)
    pw, ph, png_rgba = decode_rgba_png(png_path.read_bytes())
    if (pw, ph) != (width, height):
        return {"ok": False, "error": f"png_size_{pw}x{ph}_mismatch_psd_{width}x{height}"}

    step = max(1, (width * height) // 8000)
    diff_sum = 0.0
    cnt = 0
    for p in range(0, width * height, step):
        for c in range(3):
            diff_sum += abs(int(comp_rgba[4 * p + c]) - int(png_rgba[4 * p + c]))
            cnt += 1
    export_mae = diff_sum / max(1, cnt)

    return {
        "ok": True,
        "width": width,
        "height": height,
        "channels": channels,
        "layer_count": len(layers_full),
        "export_rgb_mae": round(export_mae, 4),
        "layers": [
            {
                "name": l["name"],
                "rect": l["rect"],
                "blend_mode": l["blend_mode"],
                "opacity": l["opacity"],
                "visible": l["visible"],
                "non_transparent_px": l["non_transparent_px"],
                "alpha_bbox": l["alpha_bbox"],
            }
            for l in layers_full
        ],
    }
