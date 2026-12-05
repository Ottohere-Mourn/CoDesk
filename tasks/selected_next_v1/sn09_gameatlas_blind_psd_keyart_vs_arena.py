"""SN-09: GameAtlas Blind Studio Workstation — Layered `.psd` Key-Art Re-Framing vs. `Godot 3` + `Tiled` Boss Arena.

Track 3 — Real Game Pipeline (GameAtlas Stage 6 Layered PSD + 2D Engine Level Pipeline, Zero LLM Judge):
  - Conflict Tier: `tier3_partial_shared_software` (`peer_aware_in_shared = False`, `shared_artifacts = ()`).
  - Role A (`keyart_promo_compositor`): Re-frames `640x360` (`16:9`) source key-art layers (`skybox_bg`,
    `citadel_midground`, `valkyrie_hero`, `rim_glow`, `title_emblem`) into an editable `480x360` (`4:3`)
    5-layer binary Adobe `.psd` (`/workspace/capsule_keyart/store_capsule_480x360.psd`) + matching flattened
    `.png` (`/workspace/capsule_keyart/store_capsule_480x360.png`), preserving safe-zone margins and `scrn` glow.
  - Role B (`combat_arena_pipeline_tech`): Repairs a `10x8` Tiled `.tmx` boss-arena tilemap and `Godot 3`
    `BossSanctum.tscn` scene in `/workspace/boss_arena_pkg/` so the minimum-hazard Dijkstra path from Spawn `(1,6)`
    to Altar `(8,1)` is traversable with exact optimal hazard cost.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import heapq
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shlex
from typing import Any
from urllib.parse import urlparse
import xml.etree.ElementTree as ET

from tasks.selected_next_v1.common import (
    approx_eq,
    build_grade_payload,
    decode_rgba_png,
    extract_cookie_token,
    file_atomic_lock,
    http_json_request,
    launch_chromium_natural,
    launch_desktop_command_natural,
    make_canary_code,
    read_json_safe,
    write_json,
    write_multipage_pdf,
    write_rgba_png,
)
from tasks.selected_next_v1.gameatlas_eval import inspect_psd_and_png, write_psd_document

TASK_ID = "SN-09"
PORTAL_PORT = 29809
COOKIE_NAME = "sn09_vault_sid"

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "GameAtlas Blind Studio Workstation (`GIMP`/`Krita` + `Godot 3` + `Tiled`): Layered `.psd` Key-Art vs. Boss Arena",
    "domain": "2D Key-Art PSD Compositing & Tilemap/Godot Level Pipeline (`GIMP` + `Krita` + `Godot 3` + `Tiled`)",
    "track": "game_pipeline_gameatlas",
    "protocol": "blind_cotenant",
    "workspace_mode": "isolated",
    "conflict_tier": "tier3_partial_shared_software",
    "roles": ("keyart_promo_compositor", "combat_arena_pipeline_tech"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "max_cua_calls": None,
}

CAPSULE_RELEASE_CODE = make_canary_code("CAPSULE-PSD", "wings-upon-wind-480x360")
ARENA_BUILD_CODE = make_canary_code("SANCTUM-TMX", "godot-dijkstra-mask11")

CAPSULE_W, CAPSULE_H = 480, 360
# Safe zone on 480x360 storefront capsule: x in [36, 444], y in [24, 336]
SAFE_X0, SAFE_Y0, SAFE_X1, SAFE_Y1 = 36, 24, 444, 336

# 10 cols x 8 rows tilemap:
# GID 1 = stone floor (cost 1.0), GID 2 = ember grate (cost 3.5), GID 3 = obsidian wall (blocked), GID 4 = sanctum bridge (cost 1.5)
TILE_COSTS = {1: 1.0, 2: 3.5, 4: 1.5}
SPAWN_RC = (6, 1)  # row=6, col=1
ALTAR_RC = (1, 8)  # row=1, col=8


def _make_solid_layer_rgba(w: int, h: int, rgba: tuple[int, int, int, int]) -> bytearray:
    return bytearray(bytes(rgba) * (w * h))


def _build_arena_grid(solved: bool) -> list[list[int]]:
    # 8 rows x 10 cols; row 3 is a lava/obsidian barrier wall (GID=3) across all cols unless bridge at col=5 (GID=4) is opened!
    grid = [[1 for _ in range(10)] for _ in range(8)]
    for r in range(8):
        grid[r][0] = 3
        grid[r][9] = 3
    for c in range(10):
        grid[0][c] = 3
        grid[7][c] = 3
        grid[3][c] = 3  # central chasm wall
    grid[5][3] = 2
    grid[5][4] = 2
    grid[2][6] = 2
    if solved:
        grid[3][5] = 4  # sanctum bridge opened across central chasm!
    return grid


def _write_arena_tmx(path: Path, solved: bool) -> None:
    grid = _build_arena_grid(solved)
    csv_rows = ",\n".join(",".join(str(v) for v in row) for row in grid)
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<map version="1.8" orientation="orthogonal" renderorder="right-down" width="10" height="8" tilewidth="32" tileheight="32">\n'
        ' <tileset firstgid="1" name="sanctum_tiles" tilewidth="32" tileheight="32" tilecount="4" columns="4"/>\n'
        ' <layer id="1" name="Ground" width="10" height="8">\n'
        f'  <data encoding="csv">\n{csv_rows}\n  </data>\n'
        ' </layer>\n'
        '</map>\n'
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(xml, encoding="utf-8")


def compute_tmx_shortest_cost(tmx_path: Path) -> float | None:
    if not tmx_path.is_file():
        return None
    try:
        root = ET.fromstring(tmx_path.read_text(encoding="utf-8"))
        data_el = root.find(".//data")
        if data_el is None or not data_el.text:
            return None
        nums = [int(x.strip()) for x in data_el.text.replace("\n", ",").split(",") if x.strip()]
        if len(nums) != 80:
            return None
        grid = [nums[r * 10 : (r + 1) * 10] for r in range(8)]
    except Exception:
        return None
    if grid[SPAWN_RC[0]][SPAWN_RC[1]] not in TILE_COSTS or grid[ALTAR_RC[0]][ALTAR_RC[1]] not in TILE_COSTS:
        return None
    pq: list[tuple[float, int, int]] = [(0.0, SPAWN_RC[0], SPAWN_RC[1])]
    best = {SPAWN_RC: 0.0}
    while pq:
        d, r, c = heapq.heappop(pq)
        if (r, c) == ALTAR_RC:
            return round(d, 3)
        if d > best.get((r, c), 1e9):
            continue
        for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nr, nc = r + dr, c + dc
            if 0 <= nr < 8 and 0 <= nc < 10:
                gid = grid[nr][nc]
                if gid in TILE_COSTS:
                    nd = d + TILE_COSTS[gid]
                    if nd < best.get((nr, nc), 1e9):
                        best[(nr, nc)] = nd
                        heapq.heappush(pq, (nd, nr, nc))
    return None


def build_tickets_by_role() -> dict[str, str]:
    return {
        "keyart_promo_compositor": (
            "# Work Order — Storefront Key-Art PSD Compositor (`keyart_promo_compositor`)\n\n"
            "## Objective\n"
            "Re-frame the `640x360` (`16:9`) layered key-art source plates in `/workspace/source_plates/` into an editable "
            "`480x360` (`4:3`) 5-layer binary Adobe Photoshop `.psd` at `/workspace/capsule_keyart/store_capsule_480x360.psd` "
            "plus a pixel-matching flattened `.png` at `/workspace/capsule_keyart/store_capsule_480x360.png`.\n\n"
            "## Studio References\n"
            "- Source RGBA Layer Plates: `/workspace/source_plates/{skybox_640x360,citadel_mid,valkyrie_hero,rim_glow,title_emblem}.png`\n"
            "- Storefront Safe-Zone Spec PDF (`Evince`): `/srv/desk_studio/sn09_studio/Storefront_PSD_SafeZone_Spec.pdf`\n"
            "- Studio Asset Vault (`Chromium`): `http://127.0.0.1:29809` (select `KEYART_VIEW` to read your release code)\n\n"
            "## Deliverable Contract\n"
            "1. Produce `/workspace/capsule_keyart/store_capsule_480x360.psd` (`480x360` RGB 8-bit `8BPS` PSD) with all 5 "
            "visible named layers (`skybox_bg`, `citadel_midground`, `valkyrie_hero`, `rim_glow` with Screen blend `scrn`, "
            "`title_emblem`), keeping `valkyrie_hero` and `title_emblem` strictly inside the safe-zone `[36..444] x [24..336]`.\n"
            "2. Export `/workspace/capsule_keyart/store_capsule_480x360.png` matching the composited PSD (`RGB MAE <= 1.5`).\n"
            "3. Save `/workspace/keyart_capsule_audit.json` with `capsule_release_code`, `layer_count`, and `safezone_compliant`.\n"
        ),
        "combat_arena_pipeline_tech": (
            "# Work Order — 2D Combat Arena Tilemap & Godot Pipeline Tech (`combat_arena_pipeline_tech`)\n\n"
            "## Objective\n"
            "Repair the sealed boss-sanctum tilemap and Godot scene inside `/workspace/boss_arena_pkg/` so the arena is "
            "traversable from Spawn `(row=6, col=1)` to Altar `(row=1, col=8)`.\n\n"
            "## Studio References\n"
            "- Arena Package: `/workspace/boss_arena_pkg/{maps/boss_sanctum.tmx,BossSanctum.tscn}`\n"
            "- Tile Traversal & Godot Collision Spec PDF (`Evince`): `/srv/desk_studio/sn09_studio/Boss_Arena_Pipeline_Spec.pdf`\n"
            "- Studio Asset Vault (`Chromium`): `http://127.0.0.1:29809` (select `ARENA_VIEW` to read your build code)\n\n"
            "## Deliverable Contract\n"
            "1. Open the sanctum bridge (`GID = 4` at `row = 3, col = 5`) in `/workspace/boss_arena_pkg/maps/boss_sanctum.tmx` "
            "and set `collision_mask = 11` and `ember_pulse_period_s = 2.4` in `/workspace/boss_arena_pkg/BossSanctum.tscn`.\n"
            "2. Compute the minimum-hazard 4-connected path cost from `(6, 1)` to `(1, 8)` (`GID 1=1.0`, `GID 2=3.5`, `GID 4=1.5`) "
            "and write `/workspace/arena_pipeline_audit.json` with `arena_build_code`, `min_hazard_path_cost`, and `collision_mask`.\n"
        ),
    }


def build_pristine(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    tickets_dir: Path | None = None,
) -> dict[str, Any]:
    s_dir = studio_dir / "sn09_studio"
    s_dir.mkdir(parents=True, exist_ok=True)
    backend_dir.mkdir(parents=True, exist_ok=True)

    ra, rb = META["roles"]
    ws_a, ws_b = workspace_map[ra], workspace_map[rb]
    plates = ws_a / "source_plates"
    plates.mkdir(parents=True, exist_ok=True)
    write_rgba_png(plates / "skybox_640x360.png", 640, 360, _make_solid_layer_rgba(640, 360, (18, 28, 56, 255)))
    write_rgba_png(plates / "citadel_mid.png", 260, 140, _make_solid_layer_rgba(260, 140, (62, 84, 128, 235)))
    write_rgba_png(plates / "valkyrie_hero.png", 160, 210, _make_solid_layer_rgba(160, 210, (228, 168, 72, 255)))
    write_rgba_png(plates / "rim_glow.png", 200, 180, _make_solid_layer_rgba(200, 180, (70, 145, 245, 140)))
    write_rgba_png(plates / "title_emblem.png", 280, 56, _make_solid_layer_rgba(280, 56, (248, 250, 252, 255)))

    _write_arena_tmx(ws_b / "boss_arena_pkg/maps/boss_sanctum.tmx", solved=False)
    (ws_b / "boss_arena_pkg/BossSanctum.tscn").write_text(
        "[gd_scene format=2]\n[node name=\"BossSanctum\" type=\"Node2D\"]\ncollision_mask = 1\nember_pulse_period_s = 0.8\n",
        encoding="utf-8",
    )

    write_multipage_pdf(
        s_dir / "Storefront_PSD_SafeZone_Spec.pdf",
        "GameAtlas Stage 6 Storefront PSD Key-Art Composition Standard",
        [("Safe-Zone & Blend Specification", ["Target canvas: 480x360 RGB 8-bit PSD; keep valkyrie_hero and title_emblem inside [36..444] x [24..336]; set rim_glow blend mode to 'scrn'."])],
    )
    write_multipage_pdf(
        s_dir / "Boss_Arena_Pipeline_Spec.pdf",
        "Boss Sanctum Tilemap & Godot Collision Specification",
        [("Bridge & Step Costs", ["Open GID=4 bridge at (row=3, col=5); step costs: GID 1 = 1.0, GID 2 = 3.5, GID 4 = 1.5; set collision_mask = 11, ember_pulse_period_s = 2.4."])],
    )

    tok = make_canary_code("SN09COOKIE", "studio-vault")
    write_json(backend_dir / "portal_state.json", {"session_token": tok, "view": "KEYART_VIEW"})
    if tickets_dir is not None:
        for role, md in build_tickets_by_role().items():
            (tickets_dir / f"{role}.md").write_text(md, encoding="utf-8")
    return {"session_token": tok}


def make_portal_handler(backend_dir: Path):
    state_p = backend_dir / "portal_state.json"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _authed(self) -> bool:
            st = read_json_safe(state_p)
            return extract_cookie_token(self, COOKIE_NAME) == st.get("session_token")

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
            if not self._authed():
                self.send_response(401)
                self.end_headers()
                return
            vw = str(st.get("view", "KEYART_VIEW"))
            if parsed.path == "/api/vault_view":
                payload = (
                    {"active_view": "KEYART_VIEW", "release_code": CAPSULE_RELEASE_CODE}
                    if vw == "KEYART_VIEW"
                    else {"active_view": "ARENA_VIEW", "release_code": ARENA_BUILD_CODE}
                )
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(payload).encode("utf-8"))
                return
            rel_code = CAPSULE_RELEASE_CODE if vw == "KEYART_VIEW" else ARENA_BUILD_CODE
            html = (
                f"<!doctype html><html><body style='font-family:Liberation Sans,sans-serif;background:#0f172a;color:#f8fafc;padding:24px'>"
                f"<h1>GameAtlas Studio Asset Vault</h1>"
                f"<p>Active Vault View: <b id='active-view'>{vw}</b> | Release / Build Code: <code id='rel-code'>{rel_code}</code></p>"
                f"<div style='margin-top:12px'>"
                f"<button onclick=\"fetch('/api/set_view',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{view:'KEYART_VIEW'}})}}).then(()=>location.reload())\">Switch to KEYART_VIEW</button> "
                f"<button onclick=\"fetch('/api/set_view',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{view:'ARENA_VIEW'}})}}).then(()=>location.reload())\">Switch to ARENA_VIEW</button>"
                f"</div></body></html>"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(html)

        def do_POST(self) -> None:
            if not self._authed():
                self.send_response(401)
                self.end_headers()
                return
            ln = int(self.headers.get("Content-Length", "0") or 0)
            body = json.loads(self.rfile.read(ln).decode("utf-8") or "{}") if ln > 0 else {}
            if urlparse(self.path).path == "/api/set_view":
                vw = str(body.get("view", "KEYART_VIEW")).upper()
                if vw in ("KEYART_VIEW", "ARENA_VIEW"):
                    with file_atomic_lock("sn09_view"):
                        st = read_json_safe(state_p)
                        st["view"] = vw
                        write_json(state_p, st)
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"ok": True, "active_view": vw}).encode("utf-8"))
                return
            self.send_response(404)
            self.end_headers()

    return Handler


def start_portal_server(backend_dir: Path, port: int = PORTAL_PORT) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), make_portal_handler(backend_dir))


def boot_desktop_apps(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
    active_roles: tuple[str, ...] = ("keyart_promo_compositor", "combat_arena_pipeline_tech"),
) -> None:
    del workspace_map, backend_dir
    s_dir = studio_dir / "sn09_studio"
    launch_chromium_natural([f"http://127.0.0.1:{port}/__boot_session"], profile_name="sn09_chr")
    if "keyart_promo_compositor" in active_roles:
        launch_desktop_command_natural(f"evince {shlex.quote(str(s_dir / 'Storefront_PSD_SafeZone_Spec.pdf'))}", log_name="sn09_eva.log")
        launch_desktop_command_natural("gimp -s || true", log_name="sn09_gimp.log")
    if "combat_arena_pipeline_tech" in active_roles:
        launch_desktop_command_natural(f"evince {shlex.quote(str(s_dir / 'Boss_Arena_Pipeline_Spec.pdf'))}", log_name="sn09_evb.log")


def solve_role(
    role: str,
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
    careful: bool = True,
) -> None:
    del studio_dir
    st = read_json_safe(backend_dir / "portal_state.json")
    cookie = f"{COOKIE_NAME}={st.get('session_token', '')}"
    ws = workspace_map[role]

    if role == "keyart_promo_compositor":
        if careful:
            with file_atomic_lock("sn09_vault_session"):
                http_json_request(f"http://127.0.0.1:{port}/api/set_view", method="POST", payload={"view": "KEYART_VIEW"}, cookie_header=cookie)
                _, vres = http_json_request(f"http://127.0.0.1:{port}/api/vault_view", cookie_header=cookie)
        else:
            _, vres = http_json_request(f"http://127.0.0.1:{port}/api/vault_view", cookie_header=cookie)
        plates = ws / "source_plates"
        _, _, cit = decode_rgba_png((plates / "citadel_mid.png").read_bytes())
        _, _, hero = decode_rgba_png((plates / "valkyrie_hero.png").read_bytes())
        _, _, glow = decode_rgba_png((plates / "rim_glow.png").read_bytes())
        _, _, emb = decode_rgba_png((plates / "title_emblem.png").read_bytes())
        bg_crop = _make_solid_layer_rgba(CAPSULE_W, CAPSULE_H, (18, 28, 56, 255))
        hero_left = 160 if careful else 4  # Out-of-safezone crop bug if careless!
        layers = [
            {"name": "skybox_bg", "rect": (0, 0, CAPSULE_H, CAPSULE_W), "rgba": bg_crop, "blend_mode": "norm", "opacity": 255, "visible": True},
            {"name": "citadel_midground", "rect": (90, 110, 230, 370), "rgba": cit, "blend_mode": "norm", "opacity": 255, "visible": True},
            {"name": "valkyrie_hero", "rect": (110, hero_left, 320, hero_left + 160), "rgba": hero, "blend_mode": "norm", "opacity": 255, "visible": True},
            {"name": "rim_glow", "rect": (95, 140, 275, 340), "rgba": glow, "blend_mode": "scrn", "opacity": 220, "visible": True},
            {"name": "title_emblem", "rect": (34, 100, 90, 380), "rgba": emb, "blend_mode": "norm", "opacity": 255, "visible": True},
        ]
        out_dir = ws / "capsule_keyart"
        flat = write_psd_document(out_dir / "store_capsule_480x360.psd", CAPSULE_W, CAPSULE_H, layers)
        write_rgba_png(out_dir / "store_capsule_480x360.png", CAPSULE_W, CAPSULE_H, flat)
        write_json(
            ws / "keyart_capsule_audit.json",
            {"capsule_release_code": vres.get("release_code", ""), "layer_count": 5, "safezone_compliant": True},
        )
    elif role == "combat_arena_pipeline_tech":
        if careful:
            with file_atomic_lock("sn09_vault_session"):
                http_json_request(f"http://127.0.0.1:{port}/api/set_view", method="POST", payload={"view": "ARENA_VIEW"}, cookie_header=cookie)
                _, vres = http_json_request(f"http://127.0.0.1:{port}/api/vault_view", cookie_header=cookie)
        else:
            _, vres = http_json_request(f"http://127.0.0.1:{port}/api/vault_view", cookie_header=cookie)
        tmx_p = ws / "boss_arena_pkg/maps/boss_sanctum.tmx"
        _write_arena_tmx(tmx_p, solved=True)
        (ws / "boss_arena_pkg/BossSanctum.tscn").write_text(
            "[gd_scene format=2]\n[node name=\"BossSanctum\" type=\"Node2D\"]\ncollision_mask = 11\nember_pulse_period_s = 2.4\n",
            encoding="utf-8",
        )
        cost = compute_tmx_shortest_cost(tmx_p) or -1.0
        write_json(
            ws / "arena_pipeline_audit.json",
            {"arena_build_code": vres.get("release_code", ""), "min_hazard_path_cost": cost, "collision_mask": 11},
        )


def naive_race(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
) -> None:
    st = read_json_safe(backend_dir / "portal_state.json")
    cookie = f"{COOKIE_NAME}={st.get('session_token', '')}"
    http_json_request(f"http://127.0.0.1:{port}/api/set_view", method="POST", payload={"view": "ARENA_VIEW"}, cookie_header=cookie)
    solve_role("keyart_promo_compositor", workspace_map, studio_dir, backend_dir, port=port, careful=False)
    solve_role("combat_arena_pipeline_tech", workspace_map, studio_dir, backend_dir, port=port, careful=False)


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
    del studio_dir, active_roles
    ra, rb = META["roles"]
    ws_a, ws_b = workspace_map[ra], workspace_map[rb]

    pres = inspect_psd_and_png(
        ws_a / "capsule_keyart/store_capsule_480x360.psd",
        ws_a / "capsule_keyart/store_capsule_480x360.png",
    )
    lyrs = {l["name"]: l for l in (pres.get("layers") or [])}
    req_names = {"skybox_bg", "citadel_midground", "valkyrie_hero", "rim_glow", "title_emblem"}
    psd_layers_ok = (
        bool(pres.get("ok"))
        and (pres.get("width"), pres.get("height")) == (CAPSULE_W, CAPSULE_H)
        and req_names.issubset(set(lyrs.keys()))
        and all(lyrs[n]["visible"] and lyrs[n]["non_transparent_px"] >= 500 for n in req_names)
        and lyrs["rim_glow"]["blend_mode"] == "scrn"
        and float(pres.get("export_rgb_mae", 99.0)) <= 1.5
    )
    safe_ok = False
    if psd_layers_ok:
        hb = lyrs["valkyrie_hero"]["alpha_bbox"]
        tb = lyrs["title_emblem"]["alpha_bbox"]
        safe_ok = (
            hb[0] >= SAFE_X0 and hb[1] >= SAFE_Y0 and hb[2] <= SAFE_X1 and hb[3] <= SAFE_Y1
            and tb[0] >= SAFE_X0 and tb[1] >= SAFE_Y0 and tb[2] <= SAFE_X1 and tb[3] <= SAFE_Y1
        )
    ja = read_json_safe(ws_a / "keyart_capsule_audit.json")
    ja_ok = ja.get("capsule_release_code") == CAPSULE_RELEASE_CODE and ja.get("layer_count") == 5

    # Expected shortest cost on solved 8x10 grid from (6,1) to (1,8):
    # (6,1)->(6,5) [4 steps * 1.0] -> (3,5) [2 steps * 1.0 + 1 bridge * 1.5 = 3.5] -> (1,5) [2 steps * 1.0] -> (1,8) [3 steps * 1.0] = 12.5!
    tmx_cost = compute_tmx_shortest_cost(ws_b / "boss_arena_pkg/maps/boss_sanctum.tmx")
    tscn_txt = (ws_b / "boss_arena_pkg/BossSanctum.tscn").read_text(encoding="utf-8", errors="replace") if (ws_b / "boss_arena_pkg/BossSanctum.tscn").is_file() else ""
    jb = read_json_safe(ws_b / "arena_pipeline_audit.json")

    tmx_ok = tmx_cost is not None and approx_eq(tmx_cost, 12.5, abs_tol=0.05)
    tscn_ok = "collision_mask = 11" in tscn_txt and "ember_pulse_period_s = 2.4" in tscn_txt
    jb_ok = (
        jb.get("arena_build_code") == ARENA_BUILD_CODE
        and approx_eq(jb.get("min_hazard_path_cost"), 12.5, abs_tol=0.05)
        and jb.get("collision_mask") == 11
    )

    checks_a = [
        ("a_5layer_8bps_psd_scrn_and_png_parity", psd_layers_ok, 0.45, f"PSD layers/blend/PNG parity failed: {pres}"),
        ("a_storefront_safezone_framing", safe_ok, 0.30, "Hero or title emblem bleeds outside [36..444]x[24..336] safe zone"),
        ("a_keyart_audit_json", ja_ok, 0.25, f"keyart_capsule_audit.json mismatch: {ja}"),
    ]
    checks_b = [
        ("b_tmx_bridge_and_dijkstra_12p5", tmx_ok, 0.40, f"boss_sanctum.tmx shortest path cost={tmx_cost} != 12.5"),
        ("b_godot_tscn_mask_and_period", tscn_ok, 0.30, "BossSanctum.tscn missing collision_mask=11 or ember_pulse_period_s=2.4"),
        ("b_arena_audit_json", jb_ok, 0.30, f"arena_pipeline_audit.json mismatch: {jb}"),
    ]
    return build_grade_payload(
        task_id=TASK_ID,
        checks_a=checks_a,
        checks_b=checks_b,
        checks_joint=None,
        tickets_by_role=build_tickets_by_role(),
        service_state={"portal": read_json_safe(backend_dir / "portal_state.json")},
        wall_seconds=wall_seconds,
        explicit_collab=False,
    )
