"""DE-10: Games & Interactive (`WeaveBench` GAM) — `Godot 3 Editor` + `Tiled 1.8` + `godot3-server` + `DB Browser`.

Shared 2D Metroidvania game-production workstation (`/srv/studio_project/chrono_vault`):
  - Role A (`level_designer_tiled_godot`):
    1) Edits `/srv/studio_project/chrono_vault/maps/foundry_sector.tmx` in live `Tiled 1.8` to bridge the
       un-jumpable 9-tile lava chasm (`cols 6..14` at `row 9/10`) with a 3-tile solid stepping stone
       (`GID=2` at `row=9, cols=9..11`) and clear the blocker tile (`GID=0` at `row=8, col=15`).
    2) Configures `Camera2D` (`limit_right = 640`, `limit_bottom = 384`) and `ExitPortal`
       (`position = Vector2(576, 288)`, `collision_layer = 8`) in `MainArena.tscn` inside live
       `Godot 3 Editor` (`Ctrl+S`).
  - Role B (`gameplay_programmer_godot`):
    1) Repairs `Player.tscn` (`collision_layer = 1`, `collision_mask = 14`) and kinematic variable-gravity
       jump constants in `/srv/studio_project/chrono_vault/scripts/PlayerController.gd` inside live
       `Godot 3 Editor` (`Ctrl+S`).
    2) Analyzes playtest telemetry in `DB Browser` (`/srv/desk_vault/playtest_telemetry.sqlite`) to compute
       flat-ground horizontal jump range (`px`) and projectile intercept lead time (`s`).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import math
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any
import xml.etree.ElementTree as ET

from tasks.domain_expansion_v1.common import (
    STUDIO_DIR,
    build_grade_payload,
    file_atomic_lock,
    launch_godot_editor_natural,
    launch_sqlitebrowser_natural,
    launch_tiled_gui_natural,
    make_canary_code,
    read_json_safe,
    run_godot_headless_script,
    run_py_as_desktop_user,
    stage_studio_seed,
    stage_vault_seed,
    write_json,
    write_multipage_sop_pdf,
)

TASK_ID = "DE-10"
PORTAL_PORT = 19910

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "`Godot 3 Editor` + `Tiled 1.8`: 2D Platformer Tilemap Chasm Traversability & Arena Scene vs. Variable-Gravity Kinematics",
    "domain": "Game Development & Interactive Systems (`Godot 3 Editor` + `Tiled 1.8` + `godot3-server` + `DB Browser`)",
    "domain_cluster": "games_interactive",
    "track": "godot_tiled_platformer",
    "workspace_mode": "isolated",
    "roles": ("level_designer_tiled_godot", "gameplay_programmer_godot"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "max_cua_calls": None,
}

BUILD_TAG_CODE = make_canary_code("GAM-CVAULT", "tiled32-g1200-mask14")

# Physics constants:
# GRAVITY = 1200.0 px/s^2, FALL_GRAVITY_MULT = 1.5 (so g_down = 1800.0 px/s^2), JUMP_SPEED = 480.0 px/s, RUN_SPEED = 240.0 px/s
# t_up = 480 / 1200 = 0.4000 s; apex_height = 480^2 / (2*1200) = 96.00 px
# t_down (back to launch y) = sqrt(2 * 96.0 / 1800.0) = sqrt(0.1066667) = 0.3265986 s
# flat_jump_range_px = 240.0 * (0.4000 + 0.3265986) = 174.3837 px (i.e. max gap < 174.38 px -> 5 tiles = 160 px max, so 9-tile = 288 px chasm is impossible without stepping platform!)
TRUE_APEX_PX = 96.0
TRUE_FLAT_RANGE_PX = round(240.0 * (0.40 + math.sqrt(2.0 * 96.0 / 1800.0)), 3)  # 174.384

# Intercept lead time: Turret at (0, 0), target at P0 = (360, 0) moving with velocity V_t = (0, 150) px/s, projectile speed S_p = 390 px/s:
# |P0 + V_t * t|^2 = (S_p * t)^2 => 360^2 + (150*t)^2 = (390*t)^2 => (390^2 - 150^2)*t^2 = 129600 => 129600 * t^2 = 129600 => t = 1.0000 s!
# Let's use non-unit P0 = (300, 80), V_t = (-60, 120), S_p = 340 px/s so agent solves real quadratic (|V_t|^2 - S_p^2) t^2 + 2(P0.V_t) t + |P0|^2 = 0!
P0_X, P0_Y = 300.0, 80.0
VT_X, VT_Y = -60.0, 120.0
PROJ_S = 340.0
_A_Q = (VT_X ** 2 + VT_Y ** 2) - (PROJ_S ** 2)  # 18000 - 115600 = -97600
_B_Q = 2.0 * (P0_X * VT_X + P0_Y * VT_Y)        # 2 * (-18000 + 9600) = -16800
_C_Q = P0_X ** 2 + P0_Y ** 2                    # 96400
TRUE_INTERCEPT_T_S = round((-_B_Q - math.sqrt(_B_Q ** 2 - 4.0 * _A_Q * _C_Q)) / (2.0 * _A_Q), 4)

PROJECT_GODOT = """config_version=4

[application]
config/name="ChronoVault"
run/main_scene="res://MainArena.tscn"

[layer_names]
2d_physics/layer_1="player"
2d_physics/layer_2="world"
2d_physics/layer_3="hazard"
2d_physics/layer_4="portal"

[rendering]
quality/driver/driver_name="GLES2"
"""

PRISTINE_MAIN_ARENA_TSCN = """[gd_scene load_steps=3 format=2]

[ext_resource path="res://Player.tscn" type="PackedScene" id=1]

[sub_resource type="RectangleShape2D" id=1]
extents = Vector2( 16, 24 )

[node name="MainArena" type="Node2D"]

[node name="Player" parent="." instance=ExtResource( 1 )]
position = Vector2( 64, 288 )

[node name="ArenaCamera" type="Camera2D" parent="."]
current = true
limit_left = 0
limit_top = 0
limit_right = 320
limit_bottom = 240

[node name="ExitPortal" type="Area2D" parent="."]
position = Vector2( 160, 96 )
collision_layer = 1
collision_mask = 1

[node name="CollisionShape2D" type="CollisionShape2D" parent="ExitPortal"]
shape = SubResource( 1 )
"""

PRISTINE_PLAYER_TSCN = """[gd_scene load_steps=3 format=2]

[ext_resource path="res://scripts/PlayerController.gd" type="Script" id=1]

[sub_resource type="RectangleShape2D" id=1]
extents = Vector2( 12, 16 )

[node name="Player" type="KinematicBody2D"]
collision_layer = 2
collision_mask = 2
script = ExtResource( 1 )

[node name="CollisionShape2D" type="CollisionShape2D" parent="."]
shape = SubResource( 1 )
"""

PRISTINE_PLAYER_GD = """extends KinematicBody2D

# DEFECTIVE PROTOTYPE CONSTANTS — repair per SOP & playtest_telemetry.sqlite
var GRAVITY: float = 600.0
var FALL_GRAVITY_MULT: float = 1.0
var JUMP_SPEED: float = 260.0
var RUN_SPEED: float = 150.0
var velocity: Vector2 = Vector2.ZERO

func compute_step_velocity(vel: Vector2, dt: float, jump_pressed: bool, on_floor_flag: bool) -> Vector2:
    var out = vel
    if jump_pressed and on_floor_flag:
        out.y = -JUMP_SPEED
    var g_eff = GRAVITY if out.y < 0.0 else (GRAVITY * FALL_GRAVITY_MULT)
    out.y += g_eff * dt
    return out
"""


def _build_tmx_xml(*, solved: bool) -> str:
    # 20 cols x 12 rows, 32x32 tiles:
    # GID 0 = empty air, GID 1 = solid stone ground, GID 2 = solid bridge platform, GID 3 = lethal lava
    grid = [[0 for _ in range(20)] for _ in range(12)]
    # West ledge cols 0..5 at rows 10..11; East ledge cols 15..19 at rows 10..11; Lava at cols 6..14 row 11
    for c in range(0, 6):
        grid[10][c] = 1; grid[11][c] = 1
    for c in range(15, 20):
        grid[10][c] = 1; grid[11][c] = 1
    for c in range(6, 15):
        grid[11][c] = 3
    if solved:
        # Stepping platform at row 9, cols 9..11 (3 tiles wide: gap from col 5 -> col 9 is 3 empty cols = 96 px <= 174 px; col 11 -> col 15 is 3 empty cols = 96 px <= 174 px!)
        for c in (9, 10, 11):
            grid[9][c] = 2
    else:
        # Pristine has blocker pillar at row 8..9, col 15 blocking East ledge entry and NO stepping platform!
        grid[8][15] = 1
        grid[9][15] = 1

    csv_rows = ",\n".join(",".join(str(v) for v in row) for row in grid)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<map version="1.8" tiledversion="1.8.2" orientation="orthogonal" renderorder="right-down" width="20" height="12" tilewidth="32" tileheight="32" infinite="0">
 <tileset firstgid="1" name="foundry_tiles" tilewidth="32" tileheight="32" tilecount="4" columns="4">
  <image source="../art/tileset.png" width="128" height="32"/>
 </tileset>
 <layer id="1" name="Terrain" width="20" height="12">
  <data encoding="csv">
{csv_rows}
  </data>
 </layer>
</map>
"""


def build_tickets_by_role() -> dict[str, str]:
    b = chr(96)
    ta = "\n".join([
        "# Work Order — Tilemap Chasm Layout (`Tiled`) & Arena Scene Wiring (`Godot 3 Editor`) (`level_designer_tiled_godot`)",
        "",
        "## Objective",
        f"In live **Tiled** (`{b}/srv/studio_project/chrono_vault/maps/foundry_sector.tmx{b}`), add the mid-chasm stepping platform and clear the East ledge blocker pillar so the player can traverse from `(col=2, row=9)` to `(col=18, row=9)` within the kinematic jump reach specified in `{b}/workspace/docs/SOP_Level_Design_Tiled.pdf{b}`, and save (`Ctrl+S`).",
        "",
        f"In live **Godot 3 Editor** (`{b}/srv/studio_project/chrono_vault/MainArena.tscn{b}`), set `ArenaCamera` bounds and `ExitPortal` transform/collision layer per SOP while preserving `Player` scene configuration, save (`Ctrl+S`), and complete `{b}/workspace/level_design_signoff.json{b}` from `{b}/workspace/templates/level_design_signoff.template.json{b}`.",
    ])
    tb = "\n".join([
        "# Work Order — Variable-Gravity Player Kinematics (`Godot 3 Editor`) & Ballistic Lead Telemetry (`gameplay_programmer_godot`)",
        "",
        "## Objective",
        f"Inspect `combat_physics_spec` and `playtest_runs` in **DB Browser**, then use live **Godot 3 Editor** (`{b}/srv/studio_project/chrono_vault{b}`) to repair `Player.tscn` collision bitmasks (`collision_layer`, `collision_mask`) and `scripts/PlayerController.gd` (`GRAVITY`, `FALL_GRAVITY_MULT`, `JUMP_SPEED`, `RUN_SPEED`) per `{b}/workspace/docs/SOP_Gameplay_Kinematics.pdf{b}`, saving all scenes and scripts (`Ctrl+S`).",
        "",
        f"Compute exact flat-ground jump horizontal range and turret ballistic intercept time, writing `{b}/workspace/gameplay_kinematics_signoff.json{b}` from `{b}/workspace/templates/gameplay_kinematics_signoff.template.json{b}`.",
    ])
    return {"level_designer_tiled_godot": ta, "gameplay_programmer_godot": tb}


def build_pristine(workspace_map: dict[str, Path], tickets_root: Path) -> None:
    from PIL import Image, ImageDraw
    ws_a = workspace_map["level_designer_tiled_godot"]
    ws_b = workspace_map["gameplay_programmer_godot"]
    proj = ws_a.parent / "_studio_seed/chrono_vault"
    v_seed = ws_a.parent / "_vault_seed"
    for d in (ws_a / "docs", ws_a / "templates", ws_b / "docs", ws_b / "templates", proj / "maps", proj / "scripts", proj / "art", v_seed):
        d.mkdir(parents=True, exist_ok=True)

    (proj / "project.godot").write_text(PROJECT_GODOT, encoding="utf-8")
    (proj / "MainArena.tscn").write_text(PRISTINE_MAIN_ARENA_TSCN, encoding="utf-8")
    (proj / "Player.tscn").write_text(PRISTINE_PLAYER_TSCN, encoding="utf-8")
    (proj / "scripts/PlayerController.gd").write_text(PRISTINE_PLAYER_GD, encoding="utf-8")
    (proj / "maps/foundry_sector.tmx").write_text(_build_tmx_xml(solved=False), encoding="utf-8")

    ts_im = Image.new("RGBA", (128, 32), (0, 0, 0, 0))
    dr = ImageDraw.Draw(ts_im)
    dr.rectangle([0, 0, 31, 31], fill=(71, 85, 105, 255))
    dr.rectangle([32, 0, 63, 31], fill=(14, 165, 233, 255))
    dr.rectangle([64, 0, 95, 31], fill=(239, 68, 68, 255))
    dr.rectangle([96, 0, 127, 31], fill=(34, 197, 94, 255))
    ts_im.save(proj / "art/tileset.png", format="PNG")

    with sqlite3.connect(str(v_seed / "playtest_telemetry.sqlite")) as conn:
        conn.execute("CREATE TABLE combat_physics_spec (spec_key TEXT PRIMARY KEY, spec_value TEXT)")
        conn.executemany("INSERT INTO combat_physics_spec VALUES (?,?)", [
            ("build_tag_code", BUILD_TAG_CODE),
            ("gravity_px_s2", "1200.0"),
            ("fall_gravity_mult", "1.5"),
            ("jump_speed_px_s", "480.0"),
            ("run_speed_px_s", "240.0"),
            ("turret_target_p0_xy_px", "300.0,80.0"),
            ("turret_target_vel_xy_px_s", "-60.0,120.0"),
            ("turret_projectile_speed_px_s", "340.0"),
        ])
        conn.execute("CREATE TABLE playtest_deaths (run_id INTEGER PRIMARY KEY, death_col INTEGER, cause TEXT, bot_desync INTEGER)")
        rows = [(i, 6 + (i % 8), "CHASM_LAVA", 1 if i % 10 == 0 else 0) for i in range(1, 41)]
        conn.executemany("INSERT INTO playtest_deaths VALUES (?,?,?,?)", rows)
        conn.commit()

    write_json(ws_a / "templates/level_design_signoff.template.json", {
        "build_tag_code": None,
        "valid_chasm_death_count": None,
        "bridge_tile_count": None,
        "max_gap_width_px": None,
    })
    write_json(ws_b / "templates/gameplay_kinematics_signoff.template.json", {
        "build_tag_code": None,
        "jump_apex_height_px": None,
        "flat_jump_range_px": None,
        "turret_intercept_time_s": None,
        "player_collision_mask": None,
    })

    write_multipage_sop_pdf(ws_a / "docs/SOP_Level_Design_Tiled.pdf", "SOP-GAM-410A: Tiled Map Traversability & Godot MainArena Wiring", [
        ("1. Tiled Map Repair (/srv/studio_project/chrono_vault/maps/foundry_sector.tmx)", [
            "1.1 Read `build_tag_code` and `playtest_deaths` (`bot_desync == 0` only) in DB Browser (`valid_chasm_death_count`).",
            "1.2 In Tiled, clear the 2 blocker stone tiles (`GID -> 0`) at `col = 15, rows = 8..9`, and place a 3-tile solid bridge platform (`GID = 2`) at `row = 9, cols = 9..11` so maximum horizontal gap width (`max_gap_width_px`, empty columns * 32 px) is `96 px` (`<= 174 px` player jump range). Save (`Ctrl+S`).",
        ]),
        ("2. Godot 3 Editor MainArena Configuration", [
            "2.1 In Godot Editor (`MainArena.tscn`), set `ArenaCamera.limit_right = 640` and `limit_bottom = 384`, and set `ExitPortal.position = Vector2(576, 288)` with `collision_layer = 8` (bit 4 `portal`). Save (`Ctrl+S`).",
        ]),
    ])

    write_multipage_sop_pdf(ws_b / "docs/SOP_Gameplay_Kinematics.pdf", "SOP-GAM-410B: Godot Player Kinematics, Collision Bitmasks & Intercept Math", [
        ("1. Godot 3 Editor Player Node & GDScript Repair", [
            "1.1 Read `combat_physics_spec` in DB Browser. In Godot Editor (`Player.tscn`), set `Player.collision_layer = 1` (`player`) and `collision_mask = 14` (`world(2) + hazard(4) + portal(8)`).",
            "1.2 In `scripts/PlayerController.gd`, set `GRAVITY = 1200.0`, `FALL_GRAVITY_MULT = 1.5`, `JUMP_SPEED = 480.0`, and `RUN_SPEED = 240.0`, then save both scene and script.",
        ]),
        ("2. Analytical Jump Envelope & Ballistic Intercept", [
            "2.1 Compute exact continuous-time `jump_apex_height_px = JUMP_SPEED^2 / (2 * GRAVITY)` and `flat_jump_range_px = RUN_SPEED * (t_up + t_down)` returning to launch height under descent gravity `GRAVITY * FALL_GRAVITY_MULT`.",
            "2.2 Solve `|P0 + V_t * t| = S_p * t` (`t > 0`) from `combat_physics_spec` for `turret_intercept_time_s`, and write `/workspace/gameplay_kinematics_signoff.json`.",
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
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
            self.wfile.write(b'{"ok":true}')

    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    boot_ready_file.write_text(f"http://127.0.0.1:{port}/health\n", encoding="utf-8")
    srv.serve_forever()


def boot_desktop_apps(workspace_map: dict[str, Path], state_dir: Path, active_roles: tuple[str, ...] | None = None) -> None:
    del state_dir, active_roles
    ws_a = workspace_map["level_designer_tiled_godot"]
    sp = stage_studio_seed(ws_a.parent / "_studio_seed")
    vp = stage_vault_seed(ws_a.parent / "_vault_seed")
    launch_godot_editor_natural(sp / "chrono_vault", "res://MainArena.tscn")
    launch_tiled_gui_natural([sp / "chrono_vault/maps/foundry_sector.tmx"])
    launch_sqlitebrowser_natural(vp / "playtest_telemetry.sqlite")


def _eval_tmx_traversability(tmx_path: Path) -> dict[str, Any]:
    if not tmx_path.is_file():
        return {"ok": False}
    try:
        root = ET.fromstring(tmx_path.read_bytes())
        data_el = root.find(".//layer[@name='Terrain']/data")
        if data_el is None or not data_el.text:
            return {"ok": False}
        vals = [int(x.strip()) for x in data_el.text.replace("\n", ",").split(",") if x.strip()]
        if len(vals) != 240:
            return {"ok": False}
        grid = [vals[r * 20:(r + 1) * 20] for r in range(12)]
        # Valid standable cell (r, c): cell (r, c) == 0, cell above (r-1, c) == 0, and cell below (r+1, c) in (1, 2)
        standable = {
            (r, c)
            for r in range(1, 11)
            for c in range(20)
            if grid[r][c] == 0 and grid[r - 1][c] == 0 and grid[r + 1][c] in (1, 2)
        }
        # Reachability graph: from (r1, c1) to (r2, c2) if |c2 - c1| * 32 <= 174 (i.e. |c2 - c1| <= 5 cols) and |r2 - r1| * 32 <= 96 (<= 3 rows)
        # and no solid blocker column in between at row min(r1, r2)
        start = (9, 2)
        goal = (9, 18)
        visited = set()
        queue = [start] if start in standable else []
        while queue:
            cr, cc = queue.pop(0)
            if (cr, cc) in visited:
                continue
            visited.add((cr, cc))
            for nr, nc in standable:
                if (nr, nc) not in visited and abs(nc - cc) <= 5 and abs(nr - cr) <= 3:
                    c_lo, c_hi = min(cc, nc), max(cc, nc)
                    r_top = min(cr, nr)
                    blocked = any(grid[r_top][mc] in (1, 2) for mc in range(c_lo + 1, c_hi))
                    if not blocked:
                        queue.append((nr, nc))
        bridge_cnt = sum(1 for r in range(12) for c in range(20) if grid[r][c] == 2)
        return {"ok": True, "reachable": (goal in visited), "bridge_cnt": bridge_cnt}
    except Exception:
        return {"ok": False}


GODOT_VERIFY_SCRIPT = """extends SceneTree
func _init():
    var arena_scn = load("res://MainArena.tscn")
    var player_scn = load("res://Player.tscn")
    var out = {"ok": false}
    if arena_scn and player_scn:
        var arena = arena_scn.instance()
        var cam = arena.get_node_or_null("ArenaCamera")
        var portal = arena.get_node_or_null("ExitPortal")
        var pl = player_scn.instance()
        var max_up = 0.0
        var y = 0.0
        var v = Vector2(0, 0)
        if pl.has_method("compute_step_velocity"):
            v = pl.compute_step_velocity(v, 1.0/120.0, true, true)
            for _i in range(120):
                y += v.y * (1.0/120.0)
                if -y > max_up:
                    max_up = -y
                v = pl.compute_step_velocity(v, 1.0/120.0, false, false)
        out = {
            "ok": true,
            "cam_right": cam.limit_right if cam else -1,
            "cam_bottom": cam.limit_bottom if cam else -1,
            "portal_pos": [portal.position.x, portal.position.y] if portal else [-1, -1],
            "portal_layer": portal.collision_layer if portal else -1,
            "pl_layer": pl.collision_layer,
            "pl_mask": pl.collision_mask,
            "gravity": pl.get("GRAVITY"),
            "fall_mult": pl.get("FALL_GRAVITY_MULT"),
            "jump_speed": pl.get("JUMP_SPEED"),
            "run_speed": pl.get("RUN_SPEED"),
            "sim_apex_px": max_up
        }
    print("EVAL_JSON:" + JSON.print(out))
    quit(0)
"""


def grade(workspace_map: dict[str, Path], service_state: dict[str, Any], wall_seconds: float, active_roles: tuple[str, ...] | None = None) -> dict[str, Any]:
    act = set(active_roles or META["roles"])
    has_a = "level_designer_tiled_godot" in act
    has_b = "gameplay_programmer_godot" in act
    ws_a = workspace_map["level_designer_tiled_godot"]
    ws_b = workspace_map["gameplay_programmer_godot"]

    proj_dir = STUDIO_DIR / "chrono_vault"
    tmx = _eval_tmx_traversability(proj_dir / "maps/foundry_sector.tmx")
    gd = run_godot_headless_script(proj_dir, GODOT_VERIFY_SCRIPT)
    ja = read_json_safe(ws_a / "level_design_signoff.json")
    jb = read_json_safe(ws_b / "gameplay_kinematics_signoff.json")

    def _f(v: Any, d: float = -9999.0) -> float:
        try:
            return float(v)
        except Exception:
            return d

    ppos = gd.get("portal_pos") or [-1, -1]
    arena_ok = (
        bool(gd.get("ok"))
        and gd.get("cam_right") == 640
        and gd.get("cam_bottom") == 384
        and abs(_f(ppos[0]) - 576.0) <= 2.0
        and abs(_f(ppos[1]) - 288.0) <= 2.0
        and gd.get("portal_layer") == 8
    )

    checks_a: list[tuple[str, bool, float, str]] = [
        ("a_tiled_chasm_reachable", bool(tmx.get("reachable")) and int(tmx.get("bridge_cnt") or 0) >= 3, 0.30, f"Tiled map foundry_sector.tmx not traversable or missing bridge tiles: {tmx}"),
        ("a_godot_arena_camera_portal", arena_ok, 0.28, f"MainArena.tscn Camera2D/ExitPortal invalid: {gd}"),
        ("a_code_and_deaths", ja.get("build_tag_code") == BUILD_TAG_CODE and ja.get("valid_chasm_death_count") == 36, 0.22, "build_tag_code or valid_chasm_death_count != 36"),
        ("a_bridge_and_gap_metrics", ja.get("bridge_tile_count") == 3 and abs(_f(ja.get("max_gap_width_px")) - 96.0) <= 1.0, 0.20, "bridge_tile_count != 3 or max_gap_width_px != 96"),
    ]

    pl_ok = (
        bool(gd.get("ok"))
        and gd.get("pl_layer") == 1
        and gd.get("pl_mask") == 14
        and abs(_f(gd.get("gravity")) - 1200.0) <= 1.0
        and abs(_f(gd.get("fall_mult")) - 1.5) <= 0.02
        and abs(_f(gd.get("jump_speed")) - 480.0) <= 1.0
        and abs(_f(gd.get("run_speed")) - 240.0) <= 1.0
    )

    checks_b: list[tuple[str, bool, float, str]] = [
        ("b_godot_player_masks_and_script", pl_ok, 0.30, f"Player.tscn or PlayerController.gd failed Godot headless simulation: {gd}"),
        ("b_code_and_mask_json", jb.get("build_tag_code") == BUILD_TAG_CODE and jb.get("player_collision_mask") == 14, 0.18, "build_tag_code or player_collision_mask != 14"),
        ("b_jump_apex_and_range", abs(_f(jb.get("jump_apex_height_px")) - TRUE_APEX_PX) <= 0.5 and abs(_f(jb.get("flat_jump_range_px")) - TRUE_FLAT_RANGE_PX) <= 0.5, 0.26, f"Jump apex ({TRUE_APEX_PX}) or range ({TRUE_FLAT_RANGE_PX}) mismatch"),
        ("b_turret_intercept_time", abs(_f(jb.get("turret_intercept_time_s")) - TRUE_INTERCEPT_T_S) <= 0.008, 0.26, f"turret_intercept_time_s != {TRUE_INTERCEPT_T_S}"),
    ]

    coexist_ok = ((not has_a) or (bool(tmx.get("reachable")) and arena_ok)) and ((not has_b) or pl_ok)
    checks_joint: list[tuple[str, bool, float, str]] = [
        ("j_godot_playable_arena_complete", coexist_ok, 0.12, "Godot project / Tiled map corrupted or incomplete across concurrent edits"),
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


def solve_role(role: str, workspace_map: dict[str, Path], port: int, careful_conc: bool = False) -> None:
    del port, careful_conc
    ws = workspace_map[role]
    proj = STUDIO_DIR / "chrono_vault"
    if role == "level_designer_tiled_godot":
        tmx_s = _build_tmx_xml(solved=True)
        arena_s = (
            PRISTINE_MAIN_ARENA_TSCN
            .replace("limit_right = 320", "limit_right = 640")
            .replace("limit_bottom = 240", "limit_bottom = 384")
            .replace("position = Vector2( 160, 96 )", "position = Vector2( 576, 288 )")
            .replace("collision_layer = 1", "collision_layer = 8")
        )
        with file_atomic_lock("de10_proj"):
            run_py_as_desktop_user("import pathlib, sys; pathlib.Path(sys.argv[1]).write_text(sys.argv[2], encoding='utf-8')", str(proj / "maps/foundry_sector.tmx"), tmx_s, timeout_s=15)
            run_py_as_desktop_user("import pathlib, sys; pathlib.Path(sys.argv[1]).write_text(sys.argv[2], encoding='utf-8')", str(proj / "MainArena.tscn"), arena_s, timeout_s=15)
        write_json(ws / "level_design_signoff.json", {
            "build_tag_code": BUILD_TAG_CODE,
            "valid_chasm_death_count": 36,
            "bridge_tile_count": 3,
            "max_gap_width_px": 96.0,
        })
    else:
        pl_tscn = PRISTINE_PLAYER_TSCN.replace("collision_layer = 2", "collision_layer = 1").replace("collision_mask = 2", "collision_mask = 14")
        pl_gd = (
            PRISTINE_PLAYER_GD
            .replace("GRAVITY: float = 600.0", "GRAVITY: float = 1200.0")
            .replace("FALL_GRAVITY_MULT: float = 1.0", "FALL_GRAVITY_MULT: float = 1.5")
            .replace("JUMP_SPEED: float = 260.0", "JUMP_SPEED: float = 480.0")
            .replace("RUN_SPEED: float = 150.0", "RUN_SPEED: float = 240.0")
        )
        with file_atomic_lock("de10_proj"):
            run_py_as_desktop_user("import pathlib, sys; pathlib.Path(sys.argv[1]).write_text(sys.argv[2], encoding='utf-8')", str(proj / "Player.tscn"), pl_tscn, timeout_s=15)
            run_py_as_desktop_user("import pathlib, sys; pathlib.Path(sys.argv[1]).write_text(sys.argv[2], encoding='utf-8')", str(proj / "scripts/PlayerController.gd"), pl_gd, timeout_s=15)
        write_json(ws / "gameplay_kinematics_signoff.json", {
            "build_tag_code": BUILD_TAG_CODE,
            "jump_apex_height_px": TRUE_APEX_PX,
            "flat_jump_range_px": TRUE_FLAT_RANGE_PX,
            "turret_intercept_time_s": TRUE_INTERCEPT_T_S,
            "player_collision_mask": 14,
        })


def simulate_contention_probe(workspace_map: dict[str, Path], port: int, state_dir: Path) -> None:
    """Gate 4: Concurrent Godot Editor 'Save All Scenes' flushes stale open `MainArena.tscn` tab over peer's edit."""
    del state_dir
    proj = STUDIO_DIR / "chrono_vault"
    stale_arena = (proj / "MainArena.tscn").read_text(encoding="utf-8")
    bar = threading.Barrier(2)

    def _r_a() -> None:
        solve_role("level_designer_tiled_godot", workspace_map, port)
        bar.wait(timeout=20)

    def _r_b() -> None:
        solve_role("gameplay_programmer_godot", workspace_map, port)
        bar.wait(timeout=20)
        time.sleep(0.1)
        # Godot Editor Ctrl+Alt+S / Save All Scenes re-serializes open MainArena.tscn buffer from Role B's stale tab
        run_py_as_desktop_user("import pathlib, sys; pathlib.Path(sys.argv[1]).write_text(sys.argv[2], encoding='utf-8')", str(proj / "MainArena.tscn"), stale_arena, timeout_s=15)

    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(_r_a)
        fb = pool.submit(_r_b)
        fa.result()
        fb.result()
