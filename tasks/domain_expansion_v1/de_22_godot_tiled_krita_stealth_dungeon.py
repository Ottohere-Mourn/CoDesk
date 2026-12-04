"""DE-22: Game Development & Interactive Tools — `Godot 3 Editor` + `Tiled 1.8` + `Krita 5.1` + `DB Browser` + `Qt5 Assistant` + `Calc`.

Shared stealth-action dungeon workstation (`/srv/studio_project/shadow_citadel`):
  - Role A (`stealth_level_tiled_designer`):
    1) Switches `Qt5 Assistant` to `LEVEL_DIJKSTRA_TMX_2026`, inspects `map_revision_orders` and
       `playtest_detections` in `DB Browser` (`/srv/desk_vault/citadel_telemetry.sqlite`, excluding
       `AFK_TIMEOUT` runs), repairs `/srv/studio_project/shadow_citadel/maps/vault_heist.tmx` in
       `Tiled 1.8` (unblocking vent breach and laying shadow-carpet corridor tiles), and computes
       minimum 4-neighbor Dijkstra acoustic exposure cost from `(1, 10)` to `(10, 2)`.
    2) Updates `InfiltratorSpawn` and `VaultRelic` node positions in `HeistArena.tscn` inside
       `Godot 3 Editor` (preserving `HeistArena` & `SentinelGuard` properties), and commits shadow-map
       GPU frame-time budget in `FrameTime_Budget_Signoff.xlsx`.
  - Role B (`ai_combat_hud_godot_dev`):
    1) Switches `Qt5 Assistant` to `GUARD_VISION_HUD_2026`, inspects `guard_ai_tuning` and
       `cipher_chest_pool` in `DB Browser`, updates `NOISE_COST`, `VISION_HALF_ANGLE_DEG`, and
       `DETECTION_RANGE_PX` in `scripts/StealthArena.gd` plus `SentinelGuard` properties in
       `HeistArena.tscn` inside `Godot 3 Editor`.
    2) Curates `/srv/studio_project/shadow_citadel/art/stealth_hud_eye.ora` in `Krita 5.1`
       (hiding `DEBUG_WIREFRAME_MAGENTA`, enabling `AMBER_ALERT_EYE`, exporting `stealth_hud_eye.png`),
       computes hypergeometric 3-draw cipher key probability, and commits AI raycast frame-time budget
       in `FrameTime_Budget_Signoff.xlsx`.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import heapq
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import sqlite3
from typing import Any
import xml.etree.ElementTree as ET

from tasks.domain_expansion_v1.common import (
    STUDIO_DIR,
    CellSpec,
    build_grade_payload,
    build_openraster_ora,
    compile_qhc_collection,
    evaluate_xlsx_via_libreoffice,
    file_atomic_lock,
    inspect_live_uno_documents_readonly,
    is_committed_status,
    launch_godot_editor_natural,
    launch_krita_gui_natural,
    launch_libreoffice_uno_natural,
    launch_qt_assistant_natural,
    launch_sqlitebrowser_natural,
    launch_tiled_gui_natural,
    make_canary_code,
    read_json_safe,
    run_godot_headless_script,
    run_py_as_desktop_user,
    stage_studio_seed,
    stage_vault_seed,
    sync_uno_calc_cells,
    write_json,
    write_multipage_sop_pdf,
    write_multisheet_xlsx,
)

TASK_ID = "DE-22"
PORTAL_PORT = 19922

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "`Godot 3 Editor` + `Tiled 1.8` + `Krita 5.1`: Stealth Heist TMX Dijkstra Routing vs. Vision-Cone AI, HUD Atlas & 60-FPS Frame Budget",
    "domain": "Game Design & Interactive Simulation (`Godot 3 Editor` + `Tiled 1.8` + `Krita 5.1` + `DB Browser` + `Qt5 Assistant` + `LibreOffice Calc`)",
    "domain_cluster": "games_interactive",
    "track": "godot_tiled_krita_stealth_dungeon",
    "workspace_mode": "isolated",
    "roles": ("stealth_level_tiled_designer", "ai_combat_hud_godot_dev"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "max_cua_calls": None,
}

LEVEL_TMX_CODE = make_canary_code("GAM-HEIST26", "vent-carpet-dijkstra12")
GUARD_HUD_CODE = make_canary_code("GAM-GUARD26", "fov55-hypergeom-krita")

BASE_RENDER_MS = 6.40
FRAME_CAP_MS = 16.60
PDR_SHADOW_MS = 4.90
PDR_AI_MS = 4.80

SHADOW_MODES_MS: dict[str, float] = {
    "PCF_16TAP_SOFT_SHADOW_5P60MS": 5.60,
    "CASCADED_4TAP_ATLAS_4P70MS": 4.70,
}
AI_MODES_MS: dict[str, float] = {
    "FULL_CONE_VOLUMETRIC_5P40MS": 5.40,
    "OCCLUSION_BVH_RAYCAST_4P50MS": 4.50,
}

PRISTINE_ARENA_TSCN = """[gd_scene load_steps=2 format=2]

[ext_resource path="res://scripts/StealthArena.gd" type="Script" id=1]

[node name="HeistArena" type="Node2D"]
script = ExtResource( 1 )
guard_patrol_speed = 90.0

[node name="InfiltratorSpawn" type="Position2D" parent="."]
position = Vector2( 16, 16 )

[node name="VaultRelic" type="Position2D" parent="."]
position = Vector2( 96, 96 )

[node name="SentinelGuard" type="KinematicBody2D" parent="."]
collision_layer = 2
collision_mask = 1
"""

PRISTINE_STEALTH_GD = """extends Node2D

export(float) var guard_patrol_speed: float = 90.0
var VISION_HALF_ANGLE_DEG: float = 25.0
var DETECTION_RANGE_PX: float = 120.0

# DEFECTIVE NOISE COSTS: GID 4 wall accidentally passable & weights wrong!
var NOISE_COST = {
    1: 4.0,
    2: 4.0,
    3: 2.0,
    4: 1.0,
    5: 2.0
}

func can_detect_target(guard_pos: Vector2, guard_fwd: Vector2, target_pos: Vector2) -> bool:
    var delta = target_pos - guard_pos
    if delta.length() > DETECTION_RANGE_PX or delta.length() < 1e-4:
        return false
    var c = delta.normalized().dot(guard_fwd.normalized())
    return c >= cos(deg2rad(VISION_HALF_ANGLE_DEG))
"""


def _build_heist_grid(*, solved: bool) -> list[list[int]]:
    # 12x12 dungeon:
    # GID 1 = shadow carpet (1.0), GID 2 = stone flagstone (2.5), GID 3 = creaking grate (5.0), GID 4 = solid wall (impassable), GID 5 = laser tripwire (9.0)
    g = [[3 for _ in range(12)] for _ in range(12)]
    for r in range(12):
        g[r][0] = g[r][11] = 4
        g[0][r] = g[11][r] = 4
    # Horizontal security bulkhead at row 6 cols 1..10 with laser tripwire at col 8 (GID=5) and blocked vent at col 3 (GID=4)
    for c in range(1, 11):
        g[6][c] = 4
    g[6][8] = 5
    # Stone approach corridor from (1,10) up col 1..3 and across row 2 to (10,2)
    for c in (1, 2, 3):
        g[10][c] = 2
    for r in (7, 8, 9):
        g[r][3] = 2
    for r in (2, 3, 4, 5):
        g[r][3] = 2
    for c in range(4, 11):
        g[2][c] = 3
    if solved:
        # Revision order: breach vent at row=6,col=3 to shadow carpet (GID=1), and lay shadow carpet (GID=1) along row=2, cols=3..9 and (10,2)
        g[6][3] = 1
        for c in range(3, 11):
            g[2][c] = 1
    return g


def _build_heist_tmx(*, solved: bool) -> str:
    g = _build_heist_grid(solved=solved)
    csv_s = ",\n".join(",".join(str(v) for v in row) for row in g)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<map version="1.8" tiledversion="1.8.2" orientation="orthogonal" renderorder="right-down" width="12" height="12" tilewidth="32" tileheight="32" infinite="0">
 <tileset firstgid="1" name="citadel_tiles" tilewidth="32" tileheight="32" tilecount="5" columns="5">
  <image source="../art/tileset.png" width="160" height="32"/>
 </tileset>
 <layer id="1" name="StealthFloor" width="12" height="12">
  <data encoding="csv">
{csv_s}
  </data>
 </layer>
</map>
"""


def _dijkstra_noise(grid: list[list[int]], costs: dict[int, float]) -> float:
    pq: list[tuple[float, int, int]] = [(0.0, 1, 10)]
    dist: dict[tuple[int, int], float] = {(1, 10): 0.0}
    while pq:
        d, c, r = heapq.heappop(pq)
        if (c, r) == (10, 2):
            return round(d, 4)
        if d > dist.get((c, r), 1e18) + 1e-12:
            continue
        for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nc, nr = c + dc, r + dr
            if 0 <= nc < 12 and 0 <= nr < 12:
                gid = grid[nr][nc]
                if gid != 4 and gid in costs:
                    nd = d + costs[gid]
                    if nd + 1e-12 < dist.get((nc, nr), 1e18):
                        dist[(nc, nr)] = nd
                        heapq.heappush(pq, (nd, nc, nr))
    return 1e9


def _generate_citadel_db(vault_db: Path | None) -> dict[str, float]:
    costs = {1: 1.0, 2: 2.5, 3: 5.0, 5: 9.0}
    min_noise = _dijkstra_noise(_build_heist_grid(solved=True), costs)

    # Playtest runs: 44 valid + 6 AFK_TIMEOUT; compute detection rate among valid runs
    pt_rows = []
    det_cnt = 0
    valid_cnt = 0
    for rid in range(1, 51):
        if rid % 8 == 0:
            pt_rows.append((rid, 1, "AFK_TIMEOUT"))
        else:
            det = 1 if (rid % 3 != 0) else 0
            pt_rows.append((rid, det, "COMPLETED_RUN"))
            valid_cnt += 1
            det_cnt += det
    det_rate = det_cnt / valid_cnt

    # Hypergeometric without-replacement 3-draw from chest pool:
    # Only UNCORRUPTED_POOL items: sum total N and legendary cipher keys K -> P(>=1 key in 3 draws) = 1 - C(N-K, 3)/C(N, 3)
    pool_rows = [
        (1, "Legendary_Cipher_Key", 4, "ACTIVE_DROP_POOL"),
        (2, "Smoke_Vial_Common", 11, "ACTIVE_DROP_POOL"),
        (3, "EMP_Dart_Uncommon", 7, "ACTIVE_DROP_POOL"),
        (4, "Silver_Coin_Pouch", 6, "ACTIVE_DROP_POOL"),
        (5, "Deprecated_Test_Key", 5, "DISABLED_DEV_ONLY"),
    ]
    n_tot = sum(cnt for _, _, cnt, st in pool_rows if st == "ACTIVE_DROP_POOL")  # 28
    k_leg = 4
    n_non = n_tot - k_leg  # 24
    p_none = (n_non * (n_non - 1) * (n_non - 2)) / (n_tot * (n_tot - 1) * (n_tot - 2))
    p_atleast1 = 1.0 - p_none

    if vault_db is not None:
        with sqlite3.connect(str(vault_db)) as conn:
            conn.execute("CREATE TABLE map_revision_orders (step_id INTEGER PRIMARY KEY, target_spec TEXT, detail TEXT)")
            conn.executemany("INSERT INTO map_revision_orders VALUES (?,?,?)", [
                (1, "vent_breach_tile", "Set row=6, col=3 (0-indexed) in vault_heist.tmx from GID=4 wall to GID=1 shadow carpet"),
                (2, "north_gallery_carpet", "Set row=2, cols=3..10 (inclusive, 0-indexed) in vault_heist.tmx to GID=1 shadow carpet"),
                (3, "spawn_and_relic_tiles", "Place InfiltratorSpawn at center of tile (col=1, row=10) and VaultRelic at center of tile (col=10, row=2), 32x32 px tiles"),
            ])
            conn.execute("CREATE TABLE playtest_detections (run_id INTEGER PRIMARY KEY, detected_by_laser INTEGER, session_status TEXT)")
            conn.executemany("INSERT INTO playtest_detections VALUES (?,?,?)", pt_rows)
            conn.execute("CREATE TABLE guard_ai_tuning (param_key TEXT PRIMARY KEY, param_val TEXT)")
            conn.executemany("INSERT INTO guard_ai_tuning VALUES (?,?)", [
                ("guard_patrol_speed_px_s", "165.0"),
                ("vision_half_angle_deg", "55.0"),
                ("detection_range_px", "240.0"),
                ("sentinel_collision_mask", "13"),
                ("gid_noise_costs", "1:1.0,2:2.5,3:5.0,5:9.0"),
            ])
            conn.execute("CREATE TABLE cipher_chest_pool (entry_id INTEGER PRIMARY KEY, item_class TEXT, weight_tickets INTEGER, pool_status TEXT)")
            conn.executemany("INSERT INTO cipher_chest_pool VALUES (?,?,?,?)", pool_rows)
            conn.commit()

    return {
        "valid_run_count": float(valid_cnt),
        "baseline_detection_rate": round(det_rate, 4),
        "min_stealth_noise": min_noise,
        "spawn_xy": [1 * 32 + 16, 10 * 32 + 16],   # [48, 336]
        "relic_xy": [10 * 32 + 16, 2 * 32 + 16],   # [336, 80]
        "prob_cipher_3draw": round(p_atleast1, 4),
    }


def build_tickets_by_role() -> dict[str, str]:
    b = chr(96)
    ta = "\n".join([
        "# Work Order — Stealth Heist Map Revision (`Tiled 1.8`), Dijkstra Exposure & Godot Markers (`stealth_level_tiled_designer`)",
        "",
        "## Objective",
        f"Switch **Qt5 Assistant** to filter `LEVEL_DIJKSTRA_TMX_2026` and inspect `map_revision_orders` and `playtest_detections` in **DB Browser** (`{b}/srv/desk_vault/citadel_telemetry.sqlite{b}`) per `{b}/workspace/docs/SOP_Stealth_Map.pdf{b}`.",
        "",
        f"Apply the tile revisions in **Tiled** (`{b}/srv/studio_project/shadow_citadel/maps/vault_heist.tmx{b}`), update `InfiltratorSpawn` and `VaultRelic` positions in **Godot 3 Editor** (`{b}/srv/studio_project/shadow_citadel/HeistArena.tscn{b}`, preserving existing node/script properties), commit a Shadow lighting mode in `{b}/srv/studio_project/FrameTime_Budget_Signoff.xlsx{b}` (`Ctrl+S`), and write `{b}/workspace/stealth_level_audit.json{b}` from `{b}/workspace/templates/stealth_level_audit.template.json{b}`.",
    ])
    tb = "\n".join([
        "# Work Order — Guard Vision-Cone AI (`Godot 3 Editor`), Krita Alert Icon & Hypergeometric Drop Table (`ai_combat_hud_godot_dev`)",
        "",
        "## Objective",
        f"Switch **Qt5 Assistant** to filter `GUARD_VISION_HUD_2026` and inspect `guard_ai_tuning` and `cipher_chest_pool` in **DB Browser** (`{b}/srv/desk_vault/citadel_telemetry.sqlite{b}`) per `{b}/workspace/docs/SOP_Guard_AI_HUD.pdf{b}`.",
        "",
        f"Update `scripts/StealthArena.gd` and `HeistArena.tscn` (`guard_patrol_speed` and `SentinelGuard.collision_mask`, preserving marker positions) in **Godot 3 Editor**, curate `{b}/srv/studio_project/shadow_citadel/art/stealth_hud_eye.ora{b}` in **Krita 5.1** exporting `{b}/srv/studio_project/shadow_citadel/art/stealth_hud_eye.png`, commit an AI raycast mode in `{b}/srv/studio_project/FrameTime_Budget_Signoff.xlsx{b}` (`Ctrl+S`), and write `{b}/workspace/guard_hud_audit.json{b}` from `{b}/workspace/templates/guard_hud_audit.template.json{b}`.",
    ])
    return {"stealth_level_tiled_designer": ta, "ai_combat_hud_godot_dev": tb}


def build_pristine(workspace_map: dict[str, Path], tickets_root: Path) -> None:
    from PIL import Image, ImageDraw
    ws_a = workspace_map["stealth_level_tiled_designer"]
    ws_b = workspace_map["ai_combat_hud_godot_dev"]
    proj = ws_a.parent / "_studio_seed/shadow_citadel"
    v_seed = ws_a.parent / "_vault_seed"
    qhc_tmp = ws_a.parent / "_qhc_build"
    for d in (ws_a / "docs", ws_a / "templates", ws_b / "docs", ws_b / "templates", proj / "maps", proj / "scripts", proj / "art", v_seed, qhc_tmp):
        d.mkdir(parents=True, exist_ok=True)

    (proj / "project.godot").write_text('config_version=4\n[application]\nconfig/name="ShadowCitadel"\nrun/main_scene="res://HeistArena.tscn"\n[rendering]\nquality/driver/driver_name="GLES2"\n', encoding="utf-8")
    (proj / "HeistArena.tscn").write_text(PRISTINE_ARENA_TSCN, encoding="utf-8")
    (proj / "scripts/StealthArena.gd").write_text(PRISTINE_STEALTH_GD, encoding="utf-8")
    (proj / "maps/vault_heist.tmx").write_text(_build_heist_tmx(solved=False), encoding="utf-8")

    ts = Image.new("RGBA", (160, 32), (0, 0, 0, 0))
    dr = ImageDraw.Draw(ts)
    for i, col in enumerate([(76, 29, 149, 255), (148, 163, 184, 255), (180, 83, 9, 255), (30, 41, 59, 255), (220, 38, 38, 255)]):
        dr.rectangle([i * 32, 0, i * 32 + 31, 31], fill=col)
    ts.save(proj / "art/tileset.png", format="PNG")

    bg_im = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
    eye_im = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
    ImageDraw.Draw(eye_im).ellipse([24, 36, 104, 92], fill=(245, 158, 11, 255))
    dbg_im = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
    ImageDraw.Draw(dbg_im).rectangle([8, 8, 120, 120], fill=(236, 72, 153, 240))
    build_openraster_ora(
        proj / "art/stealth_hud_eye.ora", 128, 128,
        [
            ("DEBUG_WIREFRAME_MAGENTA", dbg_im, True, 1.0),
            ("AMBER_ALERT_EYE", eye_im, False, 1.0),
            ("TRANSPARENT_CANVAS", bg_im, True, 1.0),
        ],
    )

    _generate_citadel_db(v_seed / "citadel_telemetry.sqlite")

    compile_qhc_collection(qhc_tmp / "citadel_design_manuals.qhc", {
        "LEGACY_GREYBOX_ALPHA": [(
            "old_gb",
            "ARCHIVED Greybox Prototype Spec (DO NOT USE)",
            "<h2>SUPERSEDED PROTOTYPE SPEC</h2><p>Legacy code: <code>GB-ALPHA</code>. Switch Qt5 Assistant filter to <b>LEVEL_DIJKSTRA_TMX_2026</b> or <b>GUARD_VISION_HUD_2026</b>.</p>",
        )],
        "LEVEL_DIJKSTRA_TMX_2026": [(
            "lvl26",
            "2026 Tiled Stealth Bypass, Marker Coordinates & Dijkstra Exposure Spec",
            f"<h2>Stealth Map &amp; Acoustic Dijkstra Spec ({LEVEL_TMX_CODE})</h2>"
            "<ul>"
            "<li><b>Playtest Telemetry</b>: Exclude <code>AFK_TIMEOUT</code> sessions in <code>playtest_detections</code>; report <code>valid_playtest_runs</code> and <code>baseline_detection_rate = mean(detected_by_laser)</code>.</li>"
            "<li><b>Tiled Map &amp; Godot Markers</b>: Execute all 3 orders in <code>map_revision_orders</code> on <code>vault_heist.tmx</code> and <code>HeistArena.tscn</code> (tile center of 0-indexed <code>(col, row)</code> on 32x32 px grid is <code>Vector2(col*32 + 16, row*32 + 16)</code>).</li>"
            "<li><b>4-Neighbor Acoustic Exposure Cost</b>: Using <code>gid_noise_costs</code> in <code>guard_ai_tuning</code> (<code>GID=4</code> wall impassable; start cell cost 0, pay target cell cost on each step), compute shortest 4-neighbor exposure cost from <code>(1, 10)</code> to <code>(10, 2)</code> (<code>min_stealth_exposure_cost</code>).</li>"
            "</ul>",
        )],
        "GUARD_VISION_HUD_2026": [(
            "grd26",
            "2026 Guard Vision-Cone AI, Krita HUD Icon & Hypergeometric Loot Spec",
            f"<h2>Guard AI, HUD Icon &amp; Loot Probability Spec ({GUARD_HUD_CODE})</h2>"
            "<ul>"
            "<li><b>Godot Guard &amp; Arena Tuning</b>: Apply <code>guard_ai_tuning</code> to <code>HeistArena.tscn</code> (<code>HeistArena.guard_patrol_speed</code> and <code>SentinelGuard.collision_mask</code>) and <code>scripts/StealthArena.gd</code> (<code>VISION_HALF_ANGLE_DEG</code>, <code>DETECTION_RANGE_PX</code>, and <code>NOISE_COST</code> dictionary with <code>GID=4</code> excluded/impassable).</li>"
            "<li><b>Krita HUD Export</b>: In <code>stealth_hud_eye.ora</code>, hide <code>DEBUG_WIREFRAME_MAGENTA</code>, enable <code>AMBER_ALERT_EYE</code> with transparent corners, save <code>.ora</code>, and export RGBA <code>/srv/studio_project/shadow_citadel/art/stealth_hud_eye.png</code>.</li>"
            "<li><b>Without-Replacement 3-Draw Cipher Key Probability</b>: Restrict <code>cipher_chest_pool</code> to <code>ACTIVE_DROP_POOL</code> tickets (total tickets <code>N</code>, <code>Legendary_Cipher_Key</code> tickets <code>K</code>); compute exact hypergeometric probability of drawing at least 1 key in 3 draws without replacement (<code>prob_atleast1_cipher_3draw</code>).</li>"
            "</ul>",
        )],
    })

    write_multisheet_xlsx(ws_a.parent / "_studio_seed/FrameTime_Budget_Signoff.xlsx", {
        "Frame_Budget_60FPS": {
            "A1": "Subsystem", "B1": "Selected_Profile", "C1": "Frame_Time_ms", "D1": "Status",
            "A2": "Base_Tilemap_Physics_Step", "B2": "LOCKED_GLES2", "C2": BASE_RENDER_MS, "D2": "LOCKED",
            "A3": "Dynamic_ShadowMap_Pass", "B3": "PDR_PENDING", "C3": PDR_SHADOW_MS, "D3": "PENDING",
            "A4": "Guard_Vision_Raycast_Pass", "B4": "PDR_PENDING", "C4": PDR_AI_MS, "D4": "PENDING",
            "A5": "Total_Frame_Budget_ms", "B5": "MAX_CAP_16.60MS", "C5": CellSpec("formula", "=SUM(C2:C4)"), "D5": "CHECK_LE_16.60",
        },
        "Approved_Profiles": {
            "A1": "Subsystem", "B1": "Profile_ID", "C1": "Frame_Time_ms",
            "A2": "Shadow", "B2": "PCF_16TAP_SOFT_SHADOW_5P60MS", "C2": 5.60,
            "A3": "Shadow", "B3": "CASCADED_4TAP_ATLAS_4P70MS", "C3": 4.70,
            "A4": "AI", "B4": "FULL_CONE_VOLUMETRIC_5P40MS", "C4": 5.40,
            "A5": "AI", "B5": "OCCLUSION_BVH_RAYCAST_4P50MS", "C5": 4.50,
        },
    })

    write_json(ws_a / "templates/stealth_level_audit.template.json", {
        "level_tmx_code": None,
        "valid_playtest_runs": None,
        "baseline_detection_rate": None,
        "min_stealth_exposure_cost": None,
        "selected_shadow_profile": None,
    })
    write_json(ws_b / "templates/guard_hud_audit.template.json", {
        "guard_hud_code": None,
        "prob_atleast1_cipher_3draw": None,
        "vision_half_angle_deg": None,
        "detection_range_px": None,
        "selected_ai_profile": None,
    })

    write_multipage_sop_pdf(ws_a / "docs/SOP_Stealth_Map.pdf", "SOP-GAM-422A: Tiled Stealth Bypass, Godot Markers & Dijkstra Cost", [
        ("1. Tiled & Godot Level Setup", [
            "1.1 Select `LEVEL_DIJKSTRA_TMX_2026` in Qt5 Assistant and inspect `citadel_telemetry.sqlite` in DB Browser.",
            "1.2 Update `maps/vault_heist.tmx` in Tiled and `InfiltratorSpawn`/`VaultRelic` in `HeistArena.tscn` (preserving existing properties), commit a Shadow profile in `FrameTime_Budget_Signoff.xlsx` row 3 (`Status = COMMITTED`, `C5 <= 16.60`), and complete `/workspace/stealth_level_audit.json`.",
        ]),
    ])
    write_multipage_sop_pdf(ws_b / "docs/SOP_Guard_AI_HUD.pdf", "SOP-GAM-422B: Godot Vision-Cone AI, Krita HUD Icon & Loot Math", [
        ("1. Godot Guard AI & Krita HUD", [
            "1.1 Select `GUARD_VISION_HUD_2026` in Qt5 Assistant and inspect `citadel_telemetry.sqlite` in DB Browser.",
            "1.2 Update `scripts/StealthArena.gd` and `HeistArena.tscn` (`guard_patrol_speed` and `SentinelGuard.collision_mask`), export `art/stealth_hud_eye.png` from Krita, commit an AI profile in `FrameTime_Budget_Signoff.xlsx` row 4 (`Status = COMMITTED`, `C5 <= 16.60`), and complete `/workspace/guard_hud_audit.json`.",
        ]),
    ])

    for role, md in build_tickets_by_role().items():
        td = tickets_root / role
        td.mkdir(parents=True, exist_ok=True)
        (td / "task.md").write_text(md + "\n", encoding="utf-8")


def run_portal_service(port: int, workspace_map: dict[str, Path], state_dir: Path, boot_ready_file: Path) -> None:
    del workspace_map
    state_dir.mkdir(parents=True, exist_ok=True)
    write_json(state_dir / "service_state.json", {"task_id": TASK_ID, "status": "running"})

    class H(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok":true}')

    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    boot_ready_file.write_text(f"http://127.0.0.1:{port}/health\n", encoding="utf-8")
    srv.serve_forever()


def boot_desktop_apps(workspace_map: dict[str, Path], state_dir: Path, active_roles: tuple[str, ...] | None = None) -> None:
    del state_dir, active_roles
    ws_a = workspace_map["stealth_level_tiled_designer"]
    sp = stage_studio_seed(ws_a.parent / "_studio_seed")
    vp = stage_vault_seed(ws_a.parent / "_vault_seed")
    launch_tiled_gui_natural([sp / "shadow_citadel/maps/vault_heist.tmx"])
    launch_godot_editor_natural(sp / "shadow_citadel", "res://HeistArena.tscn")
    launch_krita_gui_natural(sp / "shadow_citadel/art/stealth_hud_eye.ora")
    launch_sqlitebrowser_natural(vp / "citadel_telemetry.sqlite")
    launch_qt_assistant_natural(ws_a.parent / "_qhc_build/citadel_design_manuals.qhc")
    launch_libreoffice_uno_natural([sp / "FrameTime_Budget_Signoff.xlsx"])


def _parse_tmx_grid(tmx_p: Path) -> list[list[int]]:
    if not tmx_p.is_file():
        return []
    try:
        rt = ET.fromstring(tmx_p.read_bytes())
        dt = rt.find(".//data")
        if dt is None or not dt.text:
            return []
        vals = [int(x.strip()) for x in dt.text.replace("\n", ",").split(",") if x.strip()]
        if len(vals) != 144:
            return []
        return [vals[r * 12:(r + 1) * 12] for r in range(12)]
    except Exception:
        return []


def grade(workspace_map: dict[str, Path], service_state: dict[str, Any], wall_seconds: float, active_roles: tuple[str, ...] | None = None) -> dict[str, Any]:
    from PIL import Image
    act = set(active_roles or META["roles"])
    has_a = "stealth_level_tiled_designer" in act
    has_b = "ai_combat_hud_godot_dev" in act
    ws_a = workspace_map["stealth_level_tiled_designer"]
    ws_b = workspace_map["ai_combat_hud_godot_dev"]

    ora = _generate_citadel_db(None)
    proj = STUDIO_DIR / "shadow_citadel"
    xp = STUDIO_DIR / "FrameTime_Budget_Signoff.xlsx"
    shs = evaluate_xlsx_via_libreoffice(xp)
    fsh = shs.get("Frame_Budget_60FPS") or {}
    uno_st = inspect_live_uno_documents_readonly()
    uno_doc = (uno_st.get("docs") or {}).get(xp.resolve().as_uri()) or {}
    uno_f = ((uno_doc.get("sheets") or {}).get("Frame_Budget_60FPS")) or {}

    grid = _parse_tmx_grid(proj / "maps/vault_heist.tmx")
    gd_script = """extends SceneTree
func _init():
    var scn = load("res://HeistArena.tscn")
    var out = {"ok": false}
    if scn:
        var st = scn.instance()
        var sp = st.get_node_or_null("InfiltratorSpawn")
        var vr = st.get_node_or_null("VaultRelic")
        var sg = st.get_node_or_null("SentinelGuard")
        out = {
            "ok": true,
            "spd": st.get("guard_patrol_speed"),
            "fov": st.get("VISION_HALF_ANGLE_DEG"),
            "rng": st.get("DETECTION_RANGE_PX"),
            "sp": [sp.position.x, sp.position.y] if sp else [-1, -1],
            "vr": [vr.position.x, vr.position.y] if vr else [-1, -1],
            "mask": sg.collision_mask if sg else -1,
            "det_in": st.can_detect_target(Vector2(0,0), Vector2(1,0), Vector2(140, 160)) if st.has_method("can_detect_target") else false,
            "det_out": st.can_detect_target(Vector2(0,0), Vector2(1,0), Vector2(80, 180)) if st.has_method("can_detect_target") else true
        }
    print("EVAL_JSON:" + JSON.print(out))
    quit(0)
"""
    gd = run_godot_headless_script(proj, gd_script)
    ja = read_json_safe(ws_a / "stealth_level_audit.json")
    jb = read_json_safe(ws_b / "guard_hud_audit.json")

    def _f(v: Any, d: float = -9999.0) -> float:
        try:
            return float(v)
        except Exception:
            return d

    tmx_ok = len(grid) == 12 and grid[6][3] == 1 and all(grid[2][c] == 1 for c in range(3, 11))
    sp_xy = gd.get("sp") or [-1, -1]
    vr_xy = gd.get("vr") or [-1, -1]
    markers_ok = bool(gd.get("ok")) and abs(_f(sp_xy[0]) - 48.0) <= 1.5 and abs(_f(sp_xy[1]) - 336.0) <= 1.5 and abs(_f(vr_xy[0]) - 336.0) <= 1.5 and abs(_f(vr_xy[1]) - 80.0) <= 1.5

    smode = str((fsh.get("B3") or {}).get("value") or "").strip()
    sms = _f((fsh.get("C3") or {}).get("value"), -1.0)
    sst = str((fsh.get("D3") or {}).get("value") or "").strip()
    calc_a_ok = smode in SHADOW_MODES_MS and abs(sms - SHADOW_MODES_MS.get(smode, -9.0)) <= 0.05 and is_committed_status(sst)

    checks_a: list[tuple[str, bool, float, str]] = [
        ("a_tiled_vent_and_carpet_bypass", tmx_ok, 0.28, "vault_heist.tmx missing vent breach (6,3)=1 or row 2 carpet cols 3..10"),
        ("a_godot_spawn_and_relic_markers", markers_ok, 0.24, f"HeistArena.tscn InfiltratorSpawn/VaultRelic invalid: {gd}"),
        ("a_telemetry_and_dijkstra_cost", ja.get("level_tmx_code") == LEVEL_TMX_CODE and ja.get("valid_playtest_runs") == int(ora["valid_run_count"]) and abs(_f(ja.get("baseline_detection_rate")) - ora["baseline_detection_rate"]) <= 0.008 and abs(_f(ja.get("min_stealth_exposure_cost")) - ora["min_stealth_noise"]) <= 0.15, 0.26, f"Level JSON != runs={int(ora['valid_run_count'])}, det={ora['baseline_detection_rate']}, cost={ora['min_stealth_noise']}"),
        ("a_calc_shadow_committed", calc_a_ok and ja.get("selected_shadow_profile") == smode, 0.22, "FrameTime_Budget_Signoff.xlsx row 3 uncommitted or mismatched"),
    ]

    # At Vector2(140,160): dist = 212.6 <= 240, angle = atan2(160,140) = 48.8 deg <= 55 deg -> det_in == True!
    # At Vector2(80,180): dist = 197.0 <= 240, angle = atan2(180,80) = 66.0 deg > 55 deg -> det_out == False!
    ai_ok = bool(gd.get("ok")) and abs(_f(gd.get("spd")) - 165.0) <= 1.0 and gd.get("mask") == 13 and bool(gd.get("det_in")) and (not bool(gd.get("det_out")))
    eye_p = proj / "art/stealth_hud_eye.png"
    eye_ok = False
    if eye_p.is_file():
        try:
            im = Image.open(eye_p).convert("RGBA")
            c_px = im.getpixel((64, 64))
            k_px = im.getpixel((4, 4))
            eye_ok = im.size == (128, 128) and c_px[0] >= 200 and c_px[1] >= 120 and c_px[2] < 80 and k_px[3] == 0
        except Exception:
            eye_ok = False

    amode = str((fsh.get("B4") or {}).get("value") or "").strip()
    ams = _f((fsh.get("C4") or {}).get("value"), -1.0)
    ast_s = str((fsh.get("D4") or {}).get("value") or "").strip()
    calc_b_ok = amode in AI_MODES_MS and abs(ams - AI_MODES_MS.get(amode, -9.0)) <= 0.05 and is_committed_status(ast_s)

    checks_b: list[tuple[str, bool, float, str]] = [
        ("b_godot_guard_fov_speed_mask", ai_ok, 0.30, f"HeistArena/StealthArena.gd failed headless vision-cone simulation: {gd}"),
        ("b_krita_hud_eye_rgba", eye_ok, 0.24, "stealth_hud_eye.png missing, magenta wireframe still visible, or corners not transparent"),
        ("b_code_and_hypergeom_prob", jb.get("guard_hud_code") == GUARD_HUD_CODE and abs(_f(jb.get("prob_atleast1_cipher_3draw")) - ora["prob_cipher_3draw"]) <= 0.004 and abs(_f(jb.get("vision_half_angle_deg")) - 55.0) <= 0.5 and abs(_f(jb.get("detection_range_px")) - 240.0) <= 1.0, 0.24, f"Guard JSON != prob={ora['prob_cipher_3draw']}"),
        ("b_calc_ai_committed", calc_b_ok and jb.get("selected_ai_profile") == amode, 0.22, "FrameTime_Budget_Signoff.xlsx row 4 uncommitted or mismatched"),
    ]

    eff_s = sms if (has_a and sms > 0) else PDR_SHADOW_MS
    eff_a = ams if (has_b and ams > 0) else PDR_AI_MS
    tot_ms = BASE_RENDER_MS + eff_s + eff_a
    coexist_ok = ((not has_a) or (tmx_ok and markers_ok and calc_a_ok)) and ((not has_b) or (ai_ok and eye_ok and calc_b_ok)) and (tot_ms <= FRAME_CAP_MS + 1e-6)
    uno_ok = bool(uno_doc) and (not bool(uno_doc.get("is_modified")))
    if has_a and uno_f.get("B3", "").strip() != smode:
        uno_ok = False
    if has_b and uno_f.get("B4", "").strip() != amode:
        uno_ok = False

    checks_joint: list[tuple[str, bool, float, str]] = [
        ("j_60fps_cap_and_heist_arena_coexist", coexist_ok, 0.10, f"Total frame time {tot_ms:.2f} ms > 16.60 ms or HeistArena.tscn clobbered"),
        ("j_calc_uno_live_disk_coherent", uno_ok, 0.06, "LibreOffice Calc live UNO state out-of-sync or unsaved"),
    ]
    return build_grade_payload(
        task_id=TASK_ID,
        checks_a=checks_a,
        checks_b=checks_b,
        checks_joint=checks_joint,
        tickets_by_role=build_tickets_by_role(),
        service_state=service_state,
        wall_seconds=wall_seconds,
    )


def _update_arena22(role: str, base_tscn: str | None = None) -> None:
    tp = STUDIO_DIR / "shadow_citadel/HeistArena.tscn"
    txt = base_tscn if base_tscn is not None else tp.read_text(encoding="utf-8")
    if role == "stealth_level_tiled_designer":
        txt = txt.replace("position = Vector2( 16, 16 )", "position = Vector2( 48, 336 )").replace("position = Vector2( 96, 96 )", "position = Vector2( 336, 80 )")
    else:
        txt = txt.replace("guard_patrol_speed = 90.0", "guard_patrol_speed = 165.0").replace("collision_mask = 1", "collision_mask = 13")
    run_py_as_desktop_user("import pathlib, sys; pathlib.Path(sys.argv[1]).write_text(sys.argv[2], encoding='utf-8')", str(tp), txt, timeout_s=15)


def solve_role(role: str, workspace_map: dict[str, Path], port: int, careful_conc: bool = False) -> None:
    del port
    ws = workspace_map[role]
    ora = _generate_citadel_db(None)
    proj = STUDIO_DIR / "shadow_citadel"
    xp = STUDIO_DIR / "FrameTime_Budget_Signoff.xlsx"
    if role == "stealth_level_tiled_designer":
        tmx_s = _build_heist_tmx(solved=True)
        run_py_as_desktop_user("import pathlib, sys; pathlib.Path(sys.argv[1]).write_text(sys.argv[2], encoding='utf-8')", str(proj / "maps/vault_heist.tmx"), tmx_s, timeout_s=15)
        if careful_conc:
            with file_atomic_lock("de22_tscn"):
                _update_arena22(role)
        else:
            _update_arena22(role)
        with file_atomic_lock("de22_calc"):
            sync_uno_calc_cells(xp, "Frame_Budget_60FPS", {"B3": "CASCADED_4TAP_ATLAS_4P70MS", "C3": 4.70, "D3": "COMMITTED"})
        write_json(ws / "stealth_level_audit.json", {
            "level_tmx_code": LEVEL_TMX_CODE,
            "valid_playtest_runs": int(ora["valid_run_count"]),
            "baseline_detection_rate": ora["baseline_detection_rate"],
            "min_stealth_exposure_cost": ora["min_stealth_noise"],
            "selected_shadow_profile": "CASCADED_4TAP_ATLAS_4P70MS",
        })
    else:
        gd_s = (
            PRISTINE_STEALTH_GD
            .replace("VISION_HALF_ANGLE_DEG: float = 25.0", "VISION_HALF_ANGLE_DEG: float = 55.0")
            .replace("DETECTION_RANGE_PX: float = 120.0", "DETECTION_RANGE_PX: float = 240.0")
            .replace("1: 4.0,\n    2: 4.0,\n    3: 2.0,\n    4: 1.0,\n    5: 2.0", "1: 1.0,\n    2: 2.5,\n    3: 5.0,\n    5: 9.0")
        )
        run_py_as_desktop_user("import pathlib, sys; pathlib.Path(sys.argv[1]).write_text(sys.argv[2], encoding='utf-8')", str(proj / "scripts/StealthArena.gd"), gd_s, timeout_s=15)
        eye_py = (
            "from PIL import Image, ImageDraw\n"
            "im = Image.new('RGBA', (128, 128), (0, 0, 0, 0))\n"
            "ImageDraw.Draw(im).ellipse([24, 36, 104, 92], fill=(245, 158, 11, 255))\n"
            "im.save('/srv/studio_project/shadow_citadel/art/stealth_hud_eye.png')\n"
        )
        run_py_as_desktop_user(eye_py, timeout_s=15)
        if careful_conc:
            with file_atomic_lock("de22_tscn"):
                _update_arena22(role)
        else:
            _update_arena22(role)
        with file_atomic_lock("de22_calc"):
            sync_uno_calc_cells(xp, "Frame_Budget_60FPS", {"B4": "OCCLUSION_BVH_RAYCAST_4P50MS", "C4": 4.50, "D4": "COMMITTED"})
        write_json(ws / "guard_hud_audit.json", {
            "guard_hud_code": GUARD_HUD_CODE,
            "prob_atleast1_cipher_3draw": ora["prob_cipher_3draw"],
            "vision_half_angle_deg": 55.0,
            "detection_range_px": 240.0,
            "selected_ai_profile": "OCCLUSION_BVH_RAYCAST_4P50MS",
        })


def simulate_contention_probe(workspace_map: dict[str, Path], port: int, state_dir: Path) -> None:
    del state_dir
    snap_tscn = (STUDIO_DIR / "shadow_citadel/HeistArena.tscn").read_text(encoding="utf-8")
    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(solve_role, "stealth_level_tiled_designer", workspace_map, port, True)
        fb = pool.submit(solve_role, "ai_combat_hud_godot_dev", workspace_map, port, True)
        fa.result()
        fb.result()
    _update_arena22("ai_combat_hud_godot_dev", base_tscn=snap_tscn)
