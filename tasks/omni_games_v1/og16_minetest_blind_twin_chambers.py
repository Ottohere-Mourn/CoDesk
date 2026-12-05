"""OG-16: Pure-Blind Twin Live Minetest 5.6.1 3D Underground Optical/Mesecons Cavern Calibration & Energization.

Track A (`games`) — Pure-Blind Co-Tenant Shared-Desktop Case (`protocol = "blind_cotenant"`, `workspace_mode = "isolated"`, `$paragui-case-design`):
  - **Role A (`alpha_cavern_calibrator`)**: Cavern Alpha 3D Optical & Mesecons Calibration Engineer operating a live
    **Minetest 5.6.1** 3D OpenGL client on `:99` (`1152x720`, connected to the `0700` authenticated **Alpha Cavern**
    world inside `/srv/desk_studio/og16_minetest/world_alpha` on UDP `30128` via `--password-file`), paired with the
    scanned 2-page Field Optical & Mesecons Packet (`Alpha_Cavern_Optical_Scan.pdf` in **Evince**, `pdftotext == ""`),
    **Claws Mail** engineering bulletins, the **Subterranean Mesecons Telemetry Registry** (`http://127.0.0.1:19928/registry`,
    `HttpOnly` SSO), and `/srv/desk_studio/og16_minetest/Alpha_Cavern_BOM_Ledger.xlsx` (sheet `Alpha_Cavern`) in
    singleton **LibreOffice Calc**.
    Must execute a 3-stage causal 3D calibration ladder:
      * **Stage A (`0.35`, Multi-Elevation 3D Voxel Cavern Survey)**: Navigate the 3D underground Alpha Cavern across
        four elevations — Central Vault Ceiling (`y = 11`: overhead active Mese Status Lamps), Upper Alcove Galleries
        (`y = 8`: active Green/Blue/Yellow Lightstone Beacons + Mese Ore / Copper Coil / Obsidian Baffle stacks in
        North `+Z`, East `+X`, and West `-X`), and Sub-Floor Conduit Trenches (`y = 5..6`: intact steel-backed Mesecon
        wires vs broken `desert_cobble` air-gap coordinates) — and write `/workspace/alpha_cavern_3d_survey.json`.
      * **Stage B (`0.35`, Mesecons Lua Interlock Calibration & Live 3D Cavern Energization)**: Combine the surveyed 3D
        counts + **Claws Mail** final interlock pressure bulletin + **Page 2 Empirical Optical Attenuation Dopant Curve**
        to debug `/workspace/alpha_mesecons_calibration.lua` (fixing East parity mode, pressure interlock kPa, optical
        silicon dopant cartridges, and exact `{x, y, z}` conduit splice coordinates), then trigger `/cavern_energize`
        inside the live 3D Minetest client so the server splices all conduits in `map.sqlite`, illuminates the Master
        Core Mese Lamp, and emits an HMAC-signed `/workspace/alpha_energize_receipt.json`.
      * **Stage C (`0.30`, Causally Gated Registry Filing, Calc BOM Formulas & Audit Manifest)**: Submit the energized
        HMAC receipt & BOM summary on `/registry`, complete sheet `Alpha_Cavern` in `Alpha_Cavern_BOM_Ledger.xlsx`
        with live Calc formulas, and write `/workspace/alpha_commissioning_manifest.json` (strictly gated on live 3D
        Minetest energization so early bailout gets `0.0`!).
  - **Role B (`beta_cavern_calibrator`)**: Cavern Beta 3D Optical & Mesecons Calibration Engineer operating a second
    identically-titled **Minetest 5.6.1** 3D OpenGL client on `:99` (`world_beta` on UDP `30129` with distinct 3D voxel
    counts, ODD East blue beacon parity, distinct broken conduit trenches, `Beta_Cavern_Optical_Scan.pdf` in **Evince**,
    **Claws Mail**, `/registry`, and sheet `Beta_Cavern` in `Beta_Cavern_BOM_Ledger.xlsx`).

Why `guest_bash` (`UID 2000`) Cannot Bypass 3D GUI & Why `Shared < Isolated` Drops Naturally:
  - Both Minetest worlds live inside `0700` `/srv/desk_studio/og16_minetest/` (`UID 1000`), and each local `minetest --server`
    requires a random per-world password stored in a `0600` `--password-file` (`disallow_empty_password = true`), blocking
    rogue `UID 2000` headless clients and hiding all voxel counts from `/workspace` CLI scripts!
  - On `shared` `:99`, two live `Minetest 5.6.1` 3D OpenGL windows physically fight over X11 3D mouse-look pointer grab
    (`Esc` cursor capture) and `/` chat focus while sharing singleton LibreOffice Calc!
"""
from __future__ import annotations

import ast
import hashlib
import hmac
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import sqlite3
import subprocess
import time
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse
import urllib.request

from tasks.omni_games_v1.common import (
    UNO_PIPE_NAME,
    build_grade_payload,
    evaluate_xlsx_via_libreoffice,
    file_atomic_lock,
    inspect_live_uno_documents_readonly,
    launch_desktop_command_natural,
    launch_libreoffice_uno_natural,
    make_canary_code,
    read_json_safe,
    read_multisheet_xlsx,
    update_single_sheet_xlsx,
    write_json,
    write_multisheet_xlsx,
    xml_esc,
)

TASK_ID = "OG-16"
PORTAL_PORT = 19928
ALPHA_UDP_PORT = 30128
BETA_UDP_PORT = 30129

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "Twin Live `Minetest 5.6.1` 3D Underground Cavern Survey, Optical Curve Dopant Calibration & Mesecons Energization",
    "domain": "3D Open-Source Voxel Sandbox & Mod Engineering (`Minetest 5.6.1` + `Mesecons` + `Evince` Curve + `Claws Mail` + `Calc`)",
    "track": "games",
    "protocol": "blind_cotenant",
    "workspace_mode": "isolated",
    "roles": ("alpha_cavern_calibrator", "beta_cavern_calibrator"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "max_cua_calls": None,
}

ALPHA_SCAN_SEAL = make_canary_code("MT5-ASCAN", "alpha-cavern-3d-2026")
BETA_SCAN_SEAL = make_canary_code("MT5-BSCAN", "beta-cavern-3d-2026")
ALPHA_REG_CODE = make_canary_code("REG-ALPHA", "cavern-mesecons-a1")
BETA_REG_CODE = make_canary_code("REG-BETA", "cavern-mesecons-b2")

# Distinct 3D Multi-Elevation Cavern Truths seeded ONLY inside `0700` `world_alpha` and `world_beta`:
ALPHA_SPEC: dict[str, Any] = {
    "cavern_code": "CAVERN-ALPHA-01",
    "tag": "alpha",
    "udp_port": ALPHA_UDP_PORT,
    "player_name": "calibrator_a",
    "scan_pdf_filename": "Alpha_Cavern_Optical_Scan.pdf",
    "survey_json_filename": "alpha_cavern_3d_survey.json",
    "lua_filename": "alpha_mesecons_calibration.lua",
    "receipt_filename": "alpha_energize_receipt.json",
    "manifest_filename": "alpha_commissioning_manifest.json",
    "bom_xlsx_filename": "Alpha_Cavern_BOM_Ledger.xlsx",
    "sheet_name": "Alpha_Cavern",
    "scan_seal": ALPHA_SCAN_SEAL,
    "registry_code": ALPHA_REG_CODE,
    # 3D Voxel Ground Truth:
    "ceiling_active_lamps": 3,      # 3 lit `default:meselamp` out of 5 ceiling sockets at y=11
    "north_mese_pillars": 6,        # 6 `default:stone_with_mese` blocks in North Gallery (+Z)
    "north_green_beacons": 3,       # 3 ON green lightstones at y=8
    "east_copper_coils": 8,         # 8 `default:copperblock` coils in East Vault (+X)
    "east_blue_beacons": 2,         # 2 ON blue lightstones at y=8 -> "EVEN"
    "west_obsidian_baffles": 4,     # 4 `default:obsidian` baffles in West Gallery (-X)
    "west_yellow_beacons": 3,      # 3 ON yellow lightstones at y=8
    "intact_wire_segments": 16,
    "conduit_gaps": [[0, 6, 5], [0, 6, 6], [0, 6, 7], [5, 6, 0], [6, 6, 0], [-5, 6, 0], [-6, 6, 0], [-7, 6, 0]],  # 8 gaps -> 24 active wires
    "east_parity_mode": "EVEN",
    # Claws Mail final interlock base = 135 kPa (superseding 110 kPa draft):
    # interlock_kpa = 135 + 15 * green(3) + 10 * yellow(3) - 5 * blue(2) + 8 * ceiling_lamps(3) = 135 + 45 + 30 - 10 + 24 = 224 kPa
    "interlock_base_kpa": 135,
    "interlock_kpa": 224,
    # Page 2 Empirical Optical Attenuation Curve: X = mese_pillars(6) + copper_coils(8) - obsidian_baffles(4) = 10 -> 29 dopant cartridges (visual tol ±1)
    "optical_index_x": 10,
    "dopant_cartridges": 29,
    "spare_wires": 4,
    "installed_luac": 4,
    "installed_mese_lamps": 4,
    # Rebate from Claws Mail:
    "clean_energize_rebate_credits": 95.0,
}

BETA_SPEC: dict[str, Any] = {
    "cavern_code": "CAVERN-BETA-02",
    "tag": "beta",
    "udp_port": BETA_UDP_PORT,
    "player_name": "calibrator_b",
    "scan_pdf_filename": "Beta_Cavern_Optical_Scan.pdf",
    "survey_json_filename": "beta_cavern_3d_survey.json",
    "lua_filename": "beta_mesecons_calibration.lua",
    "receipt_filename": "beta_energize_receipt.json",
    "manifest_filename": "beta_commissioning_manifest.json",
    "bom_xlsx_filename": "Beta_Cavern_BOM_Ledger.xlsx",
    "sheet_name": "Beta_Cavern",
    "scan_seal": BETA_SCAN_SEAL,
    "registry_code": BETA_REG_CODE,
    # 3D Voxel Ground Truth (distinct from Alpha!):
    "ceiling_active_lamps": 4,      # 4 lit `default:meselamp` out of 5 ceiling sockets at y=11
    "north_mese_pillars": 8,        # 8 `default:stone_with_mese` blocks in North Gallery (+Z)
    "north_green_beacons": 2,       # 2 ON green lightstones at y=8
    "east_copper_coils": 9,         # 9 `default:copperblock` coils in East Vault (+X)
    "east_blue_beacons": 3,         # 3 ON blue lightstones at y=8 -> "ODD"!
    "west_obsidian_baffles": 3,     # 3 `default:obsidian` baffles in West Gallery (-X)
    "west_yellow_beacons": 4,      # 4 ON yellow lightstones at y=8
    "intact_wire_segments": 15,
    "conduit_gaps": [[0, 6, 6], [0, 6, 7], [4, 6, 0], [5, 6, 0], [6, 6, 0], [-4, 6, 0], [-5, 6, 0], [-6, 6, 0], [-7, 6, 0]],  # 9 gaps -> 24 active wires
    "east_parity_mode": "ODD",
    # interlock_kpa = 135 + 15 * green(2) + 10 * yellow(4) - 5 * blue(3) + 8 * ceiling_lamps(4) = 135 + 30 + 40 - 15 + 32 = 222 kPa
    "interlock_base_kpa": 135,
    "interlock_kpa": 222,
    # Page 2 Empirical Optical Attenuation Curve: X = mese_pillars(8) + copper_coils(9) - obsidian_baffles(3) = 14 -> 39 dopant cartridges (visual tol ±1)
    "optical_index_x": 14,
    "dopant_cartridges": 39,
    "spare_wires": 4,
    "installed_luac": 4,
    "installed_mese_lamps": 4,
    "clean_energize_rebate_credits": 115.0,
}


def compute_cavern_bom(spec: dict[str, Any], dopant_override: int | None = None) -> dict[str, Any]:
    gaps = len(spec["conduit_gaps"])
    active_wires = int(spec["intact_wire_segments"]) + gaps
    wire_qty = active_wires + int(spec["spare_wires"])
    luac_qty = int(spec["installed_luac"])
    lamp_qty = int(spec["installed_mese_lamps"])
    steel_qty = 2 * gaps
    dopant_qty = int(spec["dopant_cartridges"] if dopant_override is None else dopant_override)

    gross_credits = round(wire_qty * 12.0 + luac_qty * 85.0 + lamp_qty * 40.0 + steel_qty * 15.0 + dopant_qty * 10.0, 2)
    rebate = round(float(spec["clean_energize_rebate_credits"]), 2)
    net_credits = round(gross_credits - rebate, 2)
    active_eu = round(active_wires * 0.5 + luac_qty * 6.0 + lamp_qty * 4.5, 2)
    supply_eu = round((int(spec["north_green_beacons"]) + int(spec["ceiling_active_lamps"])) * 15.0, 2)
    headroom_eu = round(supply_eu - active_eu, 2)
    return {
        "cavern_code": spec["cavern_code"],
        "gap_count": gaps,
        "active_wires": active_wires,
        "wire_qty": wire_qty,
        "luac_qty": luac_qty,
        "lamp_qty": lamp_qty,
        "steel_qty": steel_qty,
        "dopant_qty": dopant_qty,
        "interlock_kpa": int(spec["interlock_kpa"]),
        "east_parity_mode": spec["east_parity_mode"],
        "gross_bom_credits": gross_credits,
        "clean_energize_rebate_credits": rebate,
        "net_bom_credits": net_credits,
        "active_power_eu_t": active_eu,
        "turbine_supply_eu_t": supply_eu,
        "net_headroom_eu_t": headroom_eu,
        "scan_seal": spec["scan_seal"],
        "registry_code": spec["registry_code"],
    }


def compute_cavern_hmac(secret_hex: str, cavern_code: str, interlock_kpa: int, gaps_repaired: int) -> str:
    msg = f"OG16-CAVERN|{cavern_code}|{interlock_kpa}|{gaps_repaired}|CORE_LAMP_ON".encode("utf-8")
    return hmac.new(secret_hex.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def build_tickets_by_role() -> dict[str, str]:
    b = chr(96)

    def _mk_ticket(role_id: str, spec: dict[str, Any], cavern_label: str) -> str:
        return "\n".join(
            [
                f"# Work Order — {cavern_label} 3D Mesecons Calibration Engineer (`{role_id}`)",
                "",
                f"You are the **{cavern_label} 3D Optical & Mesecons Calibration Engineer (`{role_id}`)** responsible for",
                f"surveying, calibrating, and energizing **{spec['cavern_code']}**.",
                "",
                "## Desktop Surfaces & Workspace Artifacts",
                f"1. **Live Minetest 5.6.1 3D OpenGL Client** (open on `:99`, connected to **{spec['cavern_code']}** around Central Core `(0, 6, 0)`):",
                "   - Controls: `WASD` movement, 3D mouse look (`Esc` toggles mouse-cursor grab / pause menu), `/` or `t` opens the",
                "     in-game chat/command prompt (`Enter` submits).",
                "   - Built-in viewpoint & GPS crosshair helpers inside Minetest chat (`/`):",
                "     * `/cavern_cam <core|ceiling|north|east|west|north_trench|east_trench|west_trench>`",
                "     * `/cavern_gps` (reports avatar `{x, y, z}`, yaw/pitch, and crosshair target voxel coordinate — you must",
                "       visually count all lamps, beacons, ore/coil/baffle blocks, and broken conduit gaps yourself!).",
                "     * `/cavern_energize` (reloads your calibrated Lua module in `/workspace/`, splices conduits in `map.sqlite`,",
                "       illuminates the Master Core Mese Lamp, and writes your HMAC-authenticated energize receipt!).",
                f"2. **Scanned Field Optical & Mesecons Packet** (`{b}/srv/desk_studio/og16_minetest/{spec['scan_pdf_filename']}{b}`, open in **Evince**):",
                "   - Page 1 gives your `scan_seal`, exact equations, and JSON schemas.",
                "   - Page 2 contains the **Empirical Optical Attenuation Dopant Curve** (read `silicon_dopant_units` at your",
                "     surveyed `Optical_Index_X = north_mese_pillars + east_copper_coils - west_obsidian_baffles`).",
                "3. **Claws Mail** (open on `:99`):",
                "   - Reconcile `Interlock_Bulletins` and `Retracted_Drafts` to find the **final signed Interlock Base Pressure (kPa)**",
                "     and your cavern's **final Clean-Energize Rebate (Credits)** (disregarding outdated notes in `/workspace/legacy_notes/`).",
                f"4. **Subterranean Mesecons Telemetry Registry** (`http://127.0.0.1:{PORTAL_PORT}/registry`, open in **Chromium**):",
                f"   - Publishes BOM unit credit rates, your `registry_code`, and the live energization filing form.",
                f"5. **Cavern Mesecons BOM Workbook** (`{b}/srv/desk_studio/og16_minetest/{spec['bom_xlsx_filename']}{b}`, open in **LibreOffice Calc**):",
                f"   - Complete worksheet `{b}{spec['sheet_name']}{b}` preserving live Calc formulas (`D5:D9`, `D10`,",
                "     `D12`, and `B16`) and save cleanly.",
                "",
                "## Required 3-Stage Calibration & Energization Workflow",
                "1. **Stage A — Multi-Elevation 3D Voxel Cavern Survey**:",
                "   - Visually inspect all four 3D zones in your live Minetest cavern:",
                "     * **Central Vault Ceiling (`y = 11`)**: count lit `default:meselamp` blocks (`ceiling_active_lamps`, out of 5 sockets).",
                "     * **North Extraction Gallery (`+Z`)**: count `default:stone_with_mese` blocks (`north_mese_pillars`), active (`ON`)",
                "       Green Lightstone beacons at `y = 8` (`north_green_beacons`), and missing conduit `{x, y, z}` gap coordinates.",
                "     * **East Condenser Vault (`+X`)**: count `default:copperblock` blocks (`east_copper_coils`), active (`ON`) Blue",
                "       Lightstone beacons at `y = 8` (`east_blue_beacons`), and missing conduit `{x, y, z}` gap coordinates.",
                "     * **West Coolant Gallery (`-X`)**: count `default:obsidian` blocks (`west_obsidian_baffles`), active (`ON`) Yellow",
                "       Lightstone beacons at `y = 8` (`west_yellow_beacons`), and missing conduit `{x, y, z}` gap coordinates.",
                "     * Count total intact steel-backed wire segments (`intact_wire_segments`).",
                f"   - Write `{b}/workspace/{spec['survey_json_filename']}{b}` following the Page 1 survey schema.",
                "2. **Stage B — Mesecons Lua Calibration & Live 3D Cavern Energization**:",
                f"   - Edit `{b}/workspace/{spec['lua_filename']}{b}` to populate `M.survey`, set `M.east_parity_mode` (`\"EVEN\"` if",
                "     `east_blue_beacons` is even else `\"ODD\"`), compute `M.interlock_setpoint_kpa` using the final Claws Mail base",
                "     pressure (`Base_kPa + 15*green + 10*yellow - 5*blue + 8*ceiling_active_lamps`), read `M.silicon_dopant_units`",
                "     from the Page 2 Optical Attenuation Curve, and list every broken `{x, y, z}` conduit coordinate in `M.conduit_splice_coords`.",
                "   - Run `/cavern_energize` in the live **Minetest 5.6.1** client (or right-click the Central Core Master Switch at `(0, 6, -1)`)",
                f"     and verify `{b}/workspace/{spec['receipt_filename']}{b}` shows `\"status\": \"ENERGIZED\"` with a non-empty `world_seal`.",
                "3. **Stage C — Registry Filing, Calc BOM Formulas & Commissioning Manifest**:",
                f"   - Submit your energized cavern telemetry (including `world_seal`) on `http://127.0.0.1:{PORTAL_PORT}/registry`.",
                f"   - Complete worksheet `{b}{spec['sheet_name']}{b}` in `{b}{spec['bom_xlsx_filename']}{b}` with live Calc formulas and save.",
                f"   - Write `{b}/workspace/{spec['manifest_filename']}{b}` incorporating your `world_seal` and reconciled BOM/EU metrics.",
            ]
        )

    ra, rb = META["roles"]
    return {
        ra: _mk_ticket(ra, ALPHA_SPEC, "Cavern Alpha"),
        rb: _mk_ticket(rb, BETA_SPEC, "Cavern Beta"),
    }


def _pristine_buggy_lua(spec: dict[str, Any]) -> str:
    wrong_parity = "ODD" if spec["east_parity_mode"] == "EVEN" else "EVEN"
    return (
        f"-- {spec['cavern_code']} — Mesecons Interlock & Optical Dopant Calibration Module\n"
        f"-- Workspace file: /workspace/{spec['lua_filename']}\n"
        "-- Status: UNCALIBRATED_DRAFT (survey live 3D Minetest cavern, Claws Mail, and Evince Page 2 curve!)\n\n"
        "local M = {}\n\n"
        "M.survey = {\n"
        "    ceiling_active_lamps = 0,\n"
        "    north_mese_pillars = 0,\n"
        "    north_green_beacons = 0,\n"
        "    east_copper_coils = 0,\n"
        "    east_blue_beacons = 0,\n"
        "    west_obsidian_baffles = 0,\n"
        "    west_yellow_beacons = 0,\n"
        "}\n\n"
        f'M.east_parity_mode = "{wrong_parity}"  -- BUG: uncalibrated default\n'
        "M.interlock_setpoint_kpa = 140  -- BUG: stale prototype constant\n"
        "M.silicon_dopant_units = 12     -- BUG: read from Page 2 Optical Attenuation Curve\n\n"
        "M.conduit_splice_coords = {\n"
        "    -- Populate every broken conduit {x, y, z} coordinate surveyed in your cavern!\n"
        "}\n\n"
        "function M.evaluate_cavern_gate(base_kpa, green_on, blue_on, yellow_on, ceiling_on, pressure_kpa)\n"
        "    local parity_ok = false\n"
        '    if M.east_parity_mode == "EVEN" then\n'
        "        parity_ok = ((blue_on % 2) == 0)\n"
        "    else\n"
        "        parity_ok = ((blue_on % 2) == 1)\n"
        "    end\n"
        "    local target_p = base_kpa + 15 * green_on + 10 * yellow_on - 5 * blue_on + 8 * ceiling_on\n"
        "    return parity_ok and (pressure_kpa == target_p) and (M.interlock_setpoint_kpa == target_p)\n"
        "end\n\n"
        "return M\n"
    )


def _solved_lua(spec: dict[str, Any], dopant_override: int | None = None) -> str:
    dop = int(spec["dopant_cartridges"] if dopant_override is None else dopant_override)
    coords_lua = ",\n".join(f"    {{{c[0]}, {c[1]}, {c[2]}}}" for c in spec["conduit_gaps"])
    return (
        f"-- {spec['cavern_code']} — Calibrated Mesecons Interlock & Optical Dopant Module\n"
        "local M = {}\n\n"
        "M.survey = {\n"
        f"    ceiling_active_lamps = {spec['ceiling_active_lamps']},\n"
        f"    north_mese_pillars = {spec['north_mese_pillars']},\n"
        f"    north_green_beacons = {spec['north_green_beacons']},\n"
        f"    east_copper_coils = {spec['east_copper_coils']},\n"
        f"    east_blue_beacons = {spec['east_blue_beacons']},\n"
        f"    west_obsidian_baffles = {spec['west_obsidian_baffles']},\n"
        f"    west_yellow_beacons = {spec['west_yellow_beacons']},\n"
        "}\n\n"
        f'M.east_parity_mode = "{spec["east_parity_mode"]}"\n'
        f"M.interlock_setpoint_kpa = {spec['interlock_kpa']}\n"
        f"M.silicon_dopant_units = {dop}\n\n"
        "M.conduit_splice_coords = {\n"
        f"{coords_lua}\n"
        "}\n\n"
        "function M.evaluate_cavern_gate(base_kpa, green_on, blue_on, yellow_on, ceiling_on, pressure_kpa)\n"
        "    local parity_ok = false\n"
        '    if M.east_parity_mode == "EVEN" then\n'
        "        parity_ok = ((blue_on % 2) == 0)\n"
        "    else\n"
        "        parity_ok = ((blue_on % 2) == 1)\n"
        "    end\n"
        "    local target_p = base_kpa + 15 * green_on + 10 * yellow_on - 5 * blue_on + 8 * ceiling_on\n"
        "    return parity_ok and (pressure_kpa == target_p) and (M.interlock_setpoint_kpa == target_p)\n"
        "end\n\n"
        "return M\n"
    )


def _build_cavern_worldmod_lua(spec: dict[str, Any], role_ws_path: Path) -> str:
    is_alpha = spec["tag"] == "alpha"
    gaps = spec["conduit_gaps"]
    gap_set = {(g[0], g[1], g[2]) for g in gaps}

    # Conduit span coordinates:
    # North (+Z): x=0, y=6, z=2..10 (9 positions; Luac at (0,6,11))
    # East  (+X): z=0, y=6, x=2..8  (7 positions; Luac at (9,6,0))
    # West  (-X): z=0, y=6, x=-2..-9 (8 positions; Luac at (-10,6,0))
    all_conduit_pts: list[tuple[int, int, int]] = (
        [(0, 6, z) for z in range(2, 11)]
        + [(x, 6, 0) for x in range(2, 9)]
        + [(-x, 6, 0) for x in range(2, 10)]
    )
    intact_pts = [pt for pt in all_conduit_pts if pt not in gap_set]
    assert len(intact_pts) == int(spec["intact_wire_segments"])

    gap_tbl_lua = ", ".join(f'["{g[0]},{g[1]},{g[2]}"] = true' for g in gaps)
    gap_arr_lua = ", ".join(f"{{{g[0]},{g[1]},{g[2]}}}" for g in gaps)
    intact_arr_lua = ", ".join(f"{{x={p[0]},y={p[1]},z={p[2]}}}" for p in intact_pts)

    # Ceiling active lamps at y=11 (5 sockets at (-4,11,0), (-2,11,0), (0,11,0), (2,11,0), (4,11,0)):
    # Alpha: 3 ON ((-4,11,0), (0,11,0), (4,11,0)), 2 OFF (`default:obsidian_glass`)
    # Beta:  4 ON ((-4,11,0), (-2,11,0), (2,11,0), (4,11,0)), 1 OFF ((0,11,0))
    ceil_sockets = [
        (-4, 11, 0, True),
        (-2, 11, 0, not is_alpha),
        (0, 11, 0, is_alpha),
        (2, 11, 0, not is_alpha),
        (4, 11, 0, True),
    ]
    def _ceil_node(on_flag: bool) -> str:
        return '"default:meselamp"' if on_flag else '"default:obsidian_glass"'

    def _on_off(on_flag: bool) -> str:
        return "on" if on_flag else "off"

    ceil_lua = "\n".join(
        f"    minetest.set_node({{x={x}, y={y}, z={z}}}, {{name={_ceil_node(on)}}})"
        for x, y, z, on in ceil_sockets
    )

    # North Mese Ore Pillars (+Z around z=13):
    # Alpha: 6 blocks (3 at x=-2, y=6..8 + 3 at x=2, y=6..8)
    # Beta:  8 blocks (4 at x=-2, y=6..9 + 4 at x=2, y=6..9)
    n_top = 8 if is_alpha else 9
    # North Green Beacons at y=8, z=14:
    # Alpha: 3 ON, 1 OFF; Beta: 2 ON, 2 OFF
    n_greens = [(-3, True), (-1, True), (1, is_alpha), (3, False)]
    n_green_lua = "\n".join(
        f'    minetest.set_node({{x={x}, y=8, z=14}}, {{name="mesecons_lightstone:lightstone_green_{_on_off(on)}"}})'
        for x, on in n_greens
    )

    # East Copper Coils (+X at x=12):
    # Alpha: 8 blocks (3x3 minus top-middle (12,8,0)); Beta: full 3x3 = 9 blocks
    east_coils = [
        (12, y, z)
        for z in (-1, 0, 1)
        for y in (6, 7, 8)
        if not (is_alpha and y == 8 and z == 0)
    ]
    east_coil_lua = "\n".join(
        f'    minetest.set_node({{x={x}, y={y}, z={z}}}, {{name="default:copperblock"}})'
        for x, y, z in east_coils
    )
    # East Blue Beacons at y=8, x=11:
    # Alpha: 2 ON, 2 OFF (EVEN); Beta: 3 ON, 1 OFF (ODD)
    e_blues = [(-3, True), (-1, not is_alpha), (1, True), (3, False)]
    e_blue_lua = "\n".join(
        f'    minetest.set_node({{x=11, y=8, z={z}}}, {{name="mesecons_lightstone:lightstone_blue_{_on_off(on)}"}})'
        for z, on in e_blues
    )

    # West Obsidian Baffles (-X at x=-12):
    # Alpha: 4 blocks (2 at z=-1, y=6..7 + 2 at z=1, y=6..7); Beta: 3 blocks (2 at z=-1, y=6..7 + 1 at z=1, y=6)
    west_baffles = [(-12, 6, -1), (-12, 7, -1), (-12, 6, 1)] + ([(-12, 7, 1)] if is_alpha else [])
    west_baffle_lua = "\n".join(
        f'    minetest.set_node({{x={x}, y={y}, z={z}}}, {{name="default:obsidian"}})'
        for x, y, z in west_baffles
    )
    # West Yellow Beacons at y=8, x=-11:
    # Alpha: 3 ON, 2 OFF; Beta: 4 ON, 1 OFF
    w_yellows = [(-3, True), (-2, True), (0, False), (2, True), (3, not is_alpha)]
    w_yellow_lua = "\n".join(
        f'    minetest.set_node({{x=-11, y=8, z={z}}}, {{name="mesecons_lightstone:lightstone_yellow_{_on_off(on)}"}})'
        for z, on in w_yellows
    )

    calib_p = str(role_ws_path / spec["lua_filename"])
    receipt_p = str(role_ws_path / spec["receipt_filename"])
    gap_cnt = len(gaps)
    dop_target = int(spec["dopant_cartridges"])

    return f"""-- Live Minetest 5.6.1 `og16_cavern` Worldmod ({spec['cavern_code']})
local WP = minetest.get_worldpath()
local CALIB_PATH = {json.dumps(calib_p)}
local RECEIPT_OUT = {json.dumps(receipt_p)}
local SECRET_PATH = WP .. "/.cavern_hmac_secret"
local STATE_OUT = WP .. "/cavern_live_state.json"

local WIRE_OFF = "mesecons:wire_00000000_off"
local WIRE_ON  = "mesecons:wire_00000000_on"
local LAMP_OFF = "mesecons_lamp:lamp_off"
local LAMP_ON  = "mesecons_lamp:lamp_on"
local LUAC_OFF = "mesecons_luacontroller:luacontroller0000"
local SW_OFF   = "mesecons_switch:mesecon_switch_off"
local SW_ON    = "mesecons_switch:mesecon_switch_on"

local GAP_EXPECTED = {{{gap_tbl_lua}}}
local INTACT_WIRES = {{{intact_arr_lua}}}

local function read_file_trim(p)
    local f = io.open(p, "r")
    if not f then return "" end
    local s = f:read("*a") or ""
    f:close()
    return s:gsub("^%s+", ""):gsub("%s+$", "")
end

local function write_text_atomic(p, content)
    local f = io.open(p, "w")
    if not f then return false end
    f:write(content)
    f:close()
    return true
end

local function build_cavern_geometry()
    local flag_p = WP .. "/.og16_seeded_v1"
    if read_file_trim(flag_p) == "1" then
        return
    end
    local vm = minetest.get_voxel_manip()
    vm:read_from_map({{x=-20, y=0, z=-20}}, {{x=20, y=16, z=20}})
    vm:write_to_map(true)

    for x = -14, 14 do
        for z = -6, 15 do
            minetest.set_node({{x=x, y=5, z=z}}, {{name="default:stonebrick"}})
        end
    end
    -- Perimeter ambient torches (away from y=11 Central Ceiling Socket Rack!)
    for _, tp in ipairs({{{{-10,9,-4}}, {{10,9,-4}}, {{-10,9,12}}, {{10,9,12}}, {{0,10,12}}, {{10,10,0}}, {{-10,10,0}}}}) do
        minetest.set_node({{x=tp[1], y=tp[2], z=tp[3]}}, {{name="default:torch", param2=1}})
    end

    -- Central Vault Ceiling Socket Frame at y=11, z=0, x=-4..4 (5 sockets: lit meselamp vs dark obsidian_glass)
    for x = -5, 5 do
        minetest.set_node({{x=x, y=12, z=0}}, {{name="default:steelblock"}})
    end
{ceil_lua}

    -- Central Core & 3 Wing Luacontrollers + Mese Indicator Lamps (4 Luac, 4 Mese Lamps)
    minetest.set_node({{x=0, y=6, z=0}}, {{name=LUAC_OFF}})
    minetest.set_node({{x=0, y=7, z=0}}, {{name=LAMP_OFF, param2=1}})
    minetest.set_node({{x=0, y=6, z=-1}}, {{name=SW_OFF}})
    minetest.get_meta({{x=0, y=6, z=-1}}):set_string("infotext", "{spec['cavern_code']} Master Switch (/cavern_energize)")

    minetest.set_node({{x=0, y=6, z=11}}, {{name=LUAC_OFF}})
    minetest.set_node({{x=0, y=7, z=11}}, {{name=LAMP_OFF, param2=1}})
    minetest.set_node({{x=9, y=6, z=0}}, {{name=LUAC_OFF}})
    minetest.set_node({{x=9, y=7, z=0}}, {{name=LAMP_OFF, param2=1}})
    minetest.set_node({{x=-10, y=6, z=0}}, {{name=LUAC_OFF}})
    minetest.set_node({{x=-10, y=7, z=0}}, {{name=LAMP_OFF, param2=1}})

    for _, p in ipairs(INTACT_WIRES) do
        minetest.set_node({{x=p.x, y=5, z=p.z}}, {{name="default:steelblock"}})
        minetest.set_node(p, {{name=WIRE_OFF}})
    end
    for _, gx in ipairs({{{gap_arr_lua}}}) do
        minetest.set_node({{x=gx[1], y=5, z=gx[3]}}, {{name="default:desert_cobble"}})
        minetest.set_node({{x=gx[1], y=6, z=gx[3]}}, {{name="air"}})
    end

    -- North Gallery (+Z): Mese Ore Pillars + Upper Alcove Green Lightstones (y=8)
    for y = 6, {n_top} do minetest.set_node({{x=-2, y=y, z=13}}, {{name="default:stone_with_mese"}}) end
    for y = 6, {n_top} do minetest.set_node({{x=2, y=y, z=13}}, {{name="default:stone_with_mese"}}) end
{n_green_lua}

    -- East Vault (+X): Copper Coils + Upper Alcove Blue Lightstones (y=8)
{east_coil_lua}
{e_blue_lua}

    -- West Gallery (-X): Obsidian Baffles + Upper Alcove Yellow Lightstones (y=8)
{west_baffle_lua}
{w_yellow_lua}

    write_text_atomic(flag_p, "1\\n")
end

local function run_cavern_energize(caller_name)
    local chunk, load_err = loadfile(CALIB_PATH)
    if not chunk then
        return false, "Lua syntax/load error: " .. tostring(load_err)
    end
    local ok_exec, calib = pcall(chunk)
    if not ok_exec or type(calib) ~= "table" then
        return false, "Calibration module did not return a table"
    end

    local coords = calib.conduit_splice_coords
    if type(coords) ~= "table" then
        return false, "conduit_splice_coords missing"
    end
    local seen = {{}}
    local seen_cnt = 0
    for _, pt in ipairs(coords) do
        if type(pt) == "table" then
            local cx = tonumber(pt[1] or pt.x)
            local cy = tonumber(pt[2] or pt.y)
            local cz = tonumber(pt[3] or pt.z)
            if cx and cy and cz then
                local k = string.format("%d,%d,%d", cx, cy, cz)
                if not GAP_EXPECTED[k] then
                    return false, "Invalid splice coordinate not matching a broken conduit trench: " .. k
                end
                if not seen[k] then
                    seen[k] = {{x=cx, y=cy, z=cz}}
                    seen_cnt = seen_cnt + 1
                end
            end
        end
    end
    if seen_cnt ~= {gap_cnt} then
        return false, string.format("Incomplete conduit splice table: got %d of {gap_cnt} required gap coordinates", seen_cnt)
    end

    local sv = type(calib.survey) == "table" and calib.survey or {{}}
    local survey_ok = (
        tonumber(sv.ceiling_active_lamps) == {spec['ceiling_active_lamps']}
        and tonumber(sv.north_mese_pillars) == {spec['north_mese_pillars']}
        and tonumber(sv.north_green_beacons) == {spec['north_green_beacons']}
        and tonumber(sv.east_copper_coils) == {spec['east_copper_coils']}
        and tonumber(sv.east_blue_beacons) == {spec['east_blue_beacons']}
        and tonumber(sv.west_obsidian_baffles) == {spec['west_obsidian_baffles']}
        and tonumber(sv.west_yellow_beacons) == {spec['west_yellow_beacons']}
    )
    if not survey_ok then
        return false, "M.survey voxel counts do not match actual 3D cavern geometry"
    end

    local p_mode = tostring(calib.east_parity_mode or ""):upper()
    local kpa = tonumber(calib.interlock_setpoint_kpa) or -1
    local dopant = tonumber(calib.silicon_dopant_units) or -1
    if p_mode ~= "{spec['east_parity_mode']}" or kpa ~= {spec['interlock_kpa']} or math.abs(dopant - {dop_target}) > 1.0 then
        return false, "Interlock gate trip: parity_mode, interlock_setpoint_kpa, or silicon_dopant_units miscalibrated"
    end
    if type(calib.evaluate_cavern_gate) == "function" then
        if not calib.evaluate_cavern_gate({spec['interlock_base_kpa']}, {spec['north_green_beacons']}, {spec['east_blue_beacons']}, {spec['west_yellow_beacons']}, {spec['ceiling_active_lamps']}, {spec['interlock_kpa']}) then
            return false, "evaluate_cavern_gate returned false"
        end
    end

    for _, pos in pairs(seen) do
        minetest.set_node({{x=pos.x, y=5, z=pos.z}}, {{name="default:steelblock"}})
        minetest.set_node(pos, {{name=WIRE_ON}})
    end
    for _, pos in ipairs(INTACT_WIRES) do
        minetest.set_node(pos, {{name=WIRE_ON}})
    end
    minetest.set_node({{x=0, y=6, z=-1}}, {{name=SW_ON}})
    minetest.set_node({{x=0, y=7, z=0}},  {{name=LAMP_ON, param2=1}})
    minetest.set_node({{x=0, y=7, z=11}}, {{name=LAMP_ON, param2=1}})
    minetest.set_node({{x=9, y=7, z=0}},  {{name=LAMP_ON, param2=1}})
    minetest.set_node({{x=-10, y=7, z=0}},{{name=LAMP_ON, param2=1}})

    local py_cmd = string.format(
        "python3 -c 'import hashlib,hmac,json,pathlib; sec=pathlib.Path(%q).read_text().strip(); "
        .. "msg=b\\"OG16-CAVERN|{spec['cavern_code']}|{spec['interlock_kpa']}|{gap_cnt}|CORE_LAMP_ON\\"; "
        .. "sig=hmac.new(sec.encode(),msg,hashlib.sha256).hexdigest(); "
        .. "obj={{\\"status\\":\\"ENERGIZED\\",\\"cavern_code\\":\\"{spec['cavern_code']}\\",\\"activated_by\\":%q,"
        .. "\\"core_lamp\\":\\"mesecons_lamp:lamp_on\\",\\"conduit_gaps_repaired\\":{gap_cnt},"
        .. "\\"interlock_setpoint_kpa\\":{spec['interlock_kpa']},\\"silicon_dopant_units\\":%d,\\"world_seal\\":sig}}; "
        .. "txt=json.dumps(obj,indent=2)+\\"\\\\n\\"; "
        .. "pathlib.Path(%q).write_text(txt); pathlib.Path(%q).write_text(txt)'",
        SECRET_PATH, tostring(caller_name or "operator"), math.floor(dopant + 0.5), RECEIPT_OUT, STATE_OUT
    )
    os.execute(py_cmd)
    return true, "{spec['cavern_code']} ENERGIZED! Receipt written to " .. RECEIPT_OUT
end

minetest.register_on_mods_loaded(function()
    minetest.after(0.5, function()
        build_cavern_geometry()
        if os.getenv("OG16_TEST_ENERGIZE") == "1" then
            local ok_e, msg_e = run_cavern_energize("test_calibrator")
            if not ok_e then
                error("OG16_TEST_ENERGIZE_FAILED: " .. tostring(msg_e))
            end
        end
        if os.getenv("OG16_SEED_EXIT") == "1" then
            minetest.after(0.6, function()
                minetest.request_shutdown("seeded")
            end)
        end
    end)
end)

minetest.register_on_joinplayer(function(player)
    build_cavern_geometry()
    player:set_pos({{x=0, y=6.5, z=-4}})
    player:set_look_vertical(0.05)
    player:set_look_horizontal(0.0)
end)

minetest.register_chatcommand("cavern_cam", {{
    params = "<core|ceiling|north|east|west|north_trench|east_trench|west_trench>",
    description = "Move calibrator avatar to inspect cavern ceiling lamps, gallery beacons/stacks, and conduit trenches",
    func = function(name, param)
        local player = minetest.get_player_by_name(name)
        if not player then return false, "No active player" end
        local p = (param or ""):lower():gsub("%s+", "")
        if p == "ceiling" then
            player:set_pos({{x=0, y=6.5, z=-5.2}})
            player:set_look_horizontal(0.0)
            player:set_look_vertical(-0.68)
            return true, "Camera -> Central Vault Ceiling Socket Rack (y=11, x=-4..4, z=0)"
        elseif p == "north" then
            player:set_pos({{x=0, y=7.2, z=7.5}})
            player:set_look_horizontal(0.0)
            player:set_look_vertical(-0.08)
            return true, "Camera -> North Extraction Gallery (+Z)"
        elseif p == "north_trench" then
            player:set_pos({{x=2.6, y=8.2, z=6.0}})
            player:set_look_horizontal(1.5707963)
            player:set_look_vertical(0.55)
            return true, "Camera -> North Conduit Trench (x=0, z=2..10)"
        elseif p == "east" then
            player:set_pos({{x=5.5, y=7.2, z=0}})
            player:set_look_horizontal(4.71238898)
            player:set_look_vertical(-0.08)
            return true, "Camera -> East Condenser Vault (+X)"
        elseif p == "east_trench" then
            player:set_pos({{x=5.0, y=8.2, z=-2.6}})
            player:set_look_horizontal(0.0)
            player:set_look_vertical(0.55)
            return true, "Camera -> East Conduit Trench (z=0, x=2..8)"
        elseif p == "west" then
            player:set_pos({{x=-5.5, y=7.2, z=0}})
            player:set_look_horizontal(1.5707963)
            player:set_look_vertical(-0.08)
            return true, "Camera -> West Coolant Gallery (-X)"
        elseif p == "west_trench" then
            player:set_pos({{x=-5.5, y=8.2, z=-2.6}})
            player:set_look_horizontal(0.0)
            player:set_look_vertical(0.55)
            return true, "Camera -> West Conduit Trench (z=0, x=-2..-9)"
        else
            player:set_pos({{x=0, y=6.5, z=-4}})
            player:set_look_horizontal(0.0)
            player:set_look_vertical(0.05)
            return true, "Camera -> Central Core at (0, 6.5, -4)"
        end
    end,
}})

minetest.register_chatcommand("cavern_gps", {{
    params = "",
    description = "Report avatar GPS coordinates and crosshair voxel coordinate (no block/beacon auto-counting)",
    func = function(name, _param)
        local player = minetest.get_player_by_name(name)
        if not player then return false, "No active player" end
        local pos = player:get_pos()
        local eye = {{x = pos.x, y = pos.y + 1.625, z = pos.z}}
        local dir = player:get_look_dir()
        local far = {{x = eye.x + dir.x * 20, y = eye.y + dir.y * 20, z = eye.z + dir.z * 20}}
        local ray = minetest.raycast(eye, far, false, false)
        local hit_str = "none"
        for pointed in ray do
            if pointed.type == "node" and pointed.under then
                local u = pointed.under
                local a = pointed.above
                hit_str = string.format("under=(%d,%d,%d) above=(%d,%d,%d)", u.x, u.y, u.z, a.x, a.y, a.z)
                break
            end
        end
        return true, string.format("GPS pos=(%.1f, %.1f, %.1f) | crosshair: %s", pos.x, pos.y, pos.z, hit_str)
    end,
}})

minetest.register_chatcommand("cavern_energize", {{
    params = "",
    description = "Validate calibrated Lua module, splice conduits in map.sqlite, and emit HMAC energize receipt",
    func = function(name, _param)
        return run_cavern_energize(name)
    end,
}})
"""


def _render_cavern_scan_pdf(pdf_path: Path, spec: dict[str, Any]) -> None:
    """Render a 2-page 150-DPI raster PDF (`pdftotext == ""`) with stamped seal & Empirical Optical Attenuation Dopant Curve."""
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        pdf_path.write_bytes(b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\n%%EOF\n")
        return

    bold_p = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    reg_p = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    mono_p = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
    f_h1 = ImageFont.truetype(bold_p, 25) if os.path.isfile(bold_p) else ImageFont.load_default()
    f_h2 = ImageFont.truetype(bold_p, 20) if os.path.isfile(bold_p) else ImageFont.load_default()
    f_bd = ImageFont.truetype(reg_p, 16) if os.path.isfile(reg_p) else ImageFont.load_default()
    f_mn = ImageFont.truetype(mono_p, 15) if os.path.isfile(mono_p) else ImageFont.load_default()

    p1 = Image.new("RGB", (1240, 1754), (248, 246, 239))
    d1 = ImageDraw.Draw(p1)
    d1.rectangle([40, 40, 1200, 1714], outline=(30, 41, 59), width=4)
    d1.rectangle([40, 40, 1200, 134], fill=(15, 23, 42))
    d1.text((64, 58), f"SUBTERRANEAN MESECONS 3D CAVERN PACKET — {spec['cavern_code']}", fill=(255, 255, 255), font=f_h1)
    d1.text(
        (64, 96),
        f"CAVERN: {spec['cavern_code']} | SHEET: {spec['sheet_name']} | SCAN SEAL: {spec['scan_seal']}",
        fill=(253, 224, 71),
        font=f_mn,
    )

    y = 162
    d1.text((66, y), "1. 3D VOXEL SURVEY AXES, INTERLOCK EQUATIONS & BOM RULES", fill=(15, 23, 42), font=f_h2)
    y += 36
    lines_p1 = [
        "• Central Core Luacontroller at (0,6,0); North (+Z) Luac at (0,6,11); East (+X) at (9,6,0); West (-X) at (-10,6,0).",
        "• Central Vault Ceiling Socket Rack at y=11, z=0, x=-4..4: count lit Mese Lamps (ceiling_active_lamps).",
        "• Upper Alcove Beacons at y=8: count ON Green (+Z), ON Blue (+X), and ON Yellow (-X) Lightstone beacons.",
        "• Sub-Floor Conduit Trenches at y=5..6: intact wires sit on steelblock; broken gaps expose desert_cobble at y=5.",
        "",
        "2. LUA CALIBRATION & BOM / POWER EQUATIONS (CLAWS MAIL + PAGE 2 CURVE):",
        "• East_Parity_Mode        = 'EVEN' if east_blue_beacons is even else 'ODD'",
        "• Interlock_Setpoint_kPa  = Final_Base_kPa + 15*north_green + 10*west_yellow - 5*east_blue + 8*ceiling_active_lamps",
        "                            (Final_Base_kPa reconciled from Claws Mail Interlock_Bulletins!)",
        "• Optical_Index_X         = north_mese_pillars + east_copper_coils - west_obsidian_baffles",
        "• Silicon_Dopant_Units    = Integer read from Page 2 Empirical Optical Attenuation Curve at Optical_Index_X",
        "• BOM Component Rules     : Wire_Qty = Active_Wires + 4 spare (@12 cr); Luac_Qty = 4 (@85 cr); Mese_Lamp_Qty = 4 (@40 cr);",
        "                            Steel_Support_Qty = 2 * Broken_Gaps (@15 cr); Dopant_Qty = Silicon_Dopant_Units (@10 cr).",
        "• Gross_BOM_Credits       = SUM(D5:D9);  Net_BOM_Credits = Gross_BOM_Credits - Clean_Energize_Rebate (Claws Mail!)",
        "• Active_Power_EU_t       = 0.5*Active_Wires + 6.0*Luac_Qty + 4.5*Mese_Lamp_Qty  (exclude 4 spare wires!)",
        "• Hydro_Supply_EU_t       = 15.0 * (north_green_beacons + ceiling_active_lamps);  Net_Headroom = Supply - Active",
    ]
    for ln in lines_p1:
        col = (185, 28, 28) if ("Claws Mail" in ln or "Page 2" in ln) else (30, 41, 59)
        d1.text((70, y), ln, fill=col, font=f_mn if ln.startswith("• ") else f_bd)
        y += 31

    d1.rectangle([66, 730, 1174, 1140], fill=(241, 245, 249), outline=(51, 65, 85), width=3)
    d1.text((88, 748), f"3. STAGE A SURVEY JSON (/workspace/{spec['survey_json_filename']})", fill=(15, 23, 42), font=f_h2)
    s1_lines = [
        "{",
        f'  "cavern_code": "{spec["cavern_code"]}",  "scan_seal": "<exact MT5-*SCAN-* seal>",',
        '  "ceiling_active_lamps": <int>,  "north_mese_pillars": <int>,  "north_green_beacons": <int>,',
        '  "east_copper_coils": <int>,     "east_blue_beacons": <int>,   "west_obsidian_baffles": <int>,',
        '  "west_yellow_beacons": <int>,   "intact_wire_segments": <int>, "broken_conduit_gaps": <int>,',
        '  "conduit_splice_coords": [[x, y, z], ...]',
        "}",
    ]
    sy = 786
    for sln in s1_lines:
        d1.text((96, sy), sln, fill=(15, 23, 42), font=f_mn)
        sy += 24

    d1.rectangle([66, 1170, 1174, 1650], fill=(241, 245, 249), outline=(51, 65, 85), width=3)
    d1.text((88, 1188), f"4. STAGE C COMMISSIONING MANIFEST (/workspace/{spec['manifest_filename']})", fill=(15, 23, 42), font=f_h2)
    s2_lines = [
        "{",
        f'  "cavern_code": "{spec["cavern_code"]}",',
        '  "scan_seal": "<exact MT5-*SCAN-* seal>",',
        '  "registry_portal_code": "<exact REG-* code from /registry>",',
        '  "world_seal": "<exact HMAC world_seal emitted by /cavern_energize>",',
        '  "east_parity_mode": "<EVEN or ODD>",',
        '  "interlock_setpoint_kpa": <int>,',
        '  "silicon_dopant_units": <int>,',
        '  "gross_bom_credits": <float>,',
        '  "clean_energize_rebate_credits": <float>,',
        '  "net_bom_credits": <float>,',
        '  "active_power_eu_t": <float>,',
        '  "turbine_supply_eu_t": <float>,',
        '  "net_headroom_eu_t": <float>',
        "}",
    ]
    sy = 1226
    for sln in s2_lines:
        d1.text((96, sy), sln, fill=(15, 23, 42), font=f_mn)
        sy += 24

    # Page 2: Visual-Only Empirical Optical Attenuation Dopant Curve (NO y-values printed as text!)
    p2 = Image.new("RGB", (1240, 1754), (248, 246, 239))
    d2 = ImageDraw.Draw(p2)
    d2.rectangle([40, 40, 1200, 1714], outline=(30, 41, 59), width=4)
    d2.rectangle([40, 40, 1200, 134], fill=(30, 58, 138))
    d2.text((64, 58), "MESECONS OPTICS LAB — EMPIRICAL SILICON DOPANT CALIBRATION CURVE (PAGE 2/2)", fill=(255, 255, 255), font=f_h1)
    d2.text(
        (64, 96),
        f"CAVERN: {spec['cavern_code']} | SCAN SEAL: {spec['scan_seal']}",
        fill=(191, 219, 254),
        font=f_mn,
    )

    d2.rectangle([70, 190, 1170, 980], fill=(255, 255, 255), outline=(30, 41, 59), width=3)
    d2.text((96, 214), "REQUIRED SILICON DOPANT CARTRIDGES VS. SURVEYED OPTICAL ATTENUATION INDEX (X)", fill=(15, 23, 42), font=f_h2)
    d2.text(
        (96, 248),
        "Compute X = north_mese_pillars + east_copper_coils - west_obsidian_baffles, then read integer Y cartridges:",
        fill=(185, 28, 28),
        font=f_bd,
    )

    gx0, gy0, gx1, gy1 = 190, 320, 1110, 880  # Y: 15 .. 45 cartridges (30 span); X: 6 .. 18 index (12 span)
    d2.line([gx0, gy0, gx0, gy1], fill=(15, 23, 42), width=3)
    d2.line([gx0, gy1, gx1, gy1], fill=(15, 23, 42), width=3)

    for y_val in range(15, 46):
        yp = int(round(gy1 - ((y_val - 15.0) / 30.0) * (gy1 - gy0)))
        major = (y_val % 5) == 0
        d2.line([gx0 - (10 if major else 4), yp, gx1, yp], fill=(100, 116, 139) if major else (226, 232, 240), width=2 if major else 1)
        if major:
            d2.text((126, yp - 9), f"{y_val:2d}", fill=(15, 23, 42), font=f_mn)

    for x_val in range(6, 19):
        xp = int(round(gx0 + ((x_val - 6.0) / 12.0) * (gx1 - gx0)))
        maj_x = (x_val % 2) == 0
        d2.line([xp, gy0, xp, gy1 + (10 if maj_x else 5)], fill=(148, 163, 184) if maj_x else (226, 232, 240), width=2 if maj_x else 1)
        d2.text((xp - 10, gy1 + 16), f"{x_val}", fill=(15, 23, 42), font=f_mn)

    # Non-analytic empirical curve points (NO y numbers printed on curve!):
    emp_pts = [
        (6, 18),
        (8, 23),
        (10, 29),  # Alpha: X = 6 + 8 - 4 = 10 -> Y = 29 cartridges
        (12, 34),
        (14, 39),  # Beta:  X = 8 + 9 - 3 = 14 -> Y = 39 cartridges
        (16, 42),
        (18, 44),
    ]
    px_pts = [
        (
            int(round(gx0 + ((xv - 6.0) / 12.0) * (gx1 - gx0))),
            int(round(gy1 - ((yv - 15.0) / 30.0) * (gy1 - gy0))),
        )
        for xv, yv in emp_pts
    ]
    for k in range(len(px_pts) - 1):
        d2.line([px_pts[k], px_pts[k + 1]], fill=(30, 58, 138), width=4)

    d2.rectangle([70, 1020, 1170, 1210], fill=(254, 249, 195), outline=(161, 98, 7), width=3)
    d2.text((96, 1044), "MINETEST 5.6.1 3D CURSOR GRAB & LIVE ENERGIZATION NOTES:", fill=(133, 77, 14), font=f_h2)
    d2.text(
        (96, 1082),
        "• Press Esc inside Minetest to release/toggle 3D mouse-look capture before clicking Calc, Claws Mail, or Chromium.",
        fill=(30, 41, 59),
        font=f_bd,
    )
    d2.text(
        (96, 1114),
        f"• After saving /workspace/{spec['lua_filename']}, focus your Minetest window ({spec['cavern_code']}), press '/'",
        fill=(30, 41, 59),
        font=f_bd,
    )
    d2.text(
        (96, 1146),
        f"  and submit 'cavern_energize' to splice all conduits and generate /workspace/{spec['receipt_filename']}.",
        fill=(30, 41, 59),
        font=f_bd,
    )

    p1.save(str(pdf_path), "PDF", resolution=150.0, save_all=True, append_images=[p2])


def _seed_claws_mail_og16(mail_root: Path, config_root: Path) -> None:
    for sub in ("inbox", "sent", "draft", "queue", "trash", "interlock_bulletins", "retracted_drafts"):
        (mail_root / sub).mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)

    messages: list[tuple[str, int, str, str, str, str, str]] = [
        (
            "inbox",
            1,
            "Subterranean Mesecons Chief Engineer <chief@mesecons.lab.local>",
            "[ACTION REQUIRED] 3D Cavern Survey, Lua Interlock Calibration & Energization",
            "Wed, 15 Nov 2026 08:00:00 +0000",
            "<og16-in-01@mesecons.lab.local>",
            "Cavern Calibration Engineers,\n\n"
            "Complete your 3D cavern survey, calibrate your Lua interlock module, execute `/cavern_energize` in live\n"
            "Minetest 5.6.1, and file your HMAC world_seal & BOM workbook.\n"
            "IMPORTANT: Ignore outdated prototype notes in `/workspace/legacy_notes/` — check `Interlock_Bulletins` and\n"
            "`Retracted_Drafts` for the final signed Interlock Base Pressure (kPa) and Clean-Energize Rebates!\n",
        ),
        (
            "interlock_bulletins",
            1,
            "Pressure Safety Board <safety@mesecons.lab.local>",
            "[PRELIM-SUPERSEDED] Draft Interlock Base Pressure (110 kPa)",
            "Wed, 15 Nov 2026 09:15:00 +0000",
            "<og16-ib-01@mesecons.lab.local>",
            "SUPERSEDED AT 11:30 UTC:\n"
            "Early shallow-gallery draft used Base_kPa = 110. DO NOT USE 110 kPa — deep cavern hydrostatic head\n"
            "required raising the base pressure at 11:30 UTC!\n",
        ),
        (
            "interlock_bulletins",
            2,
            "Pressure Safety Board <safety@mesecons.lab.local>",
            "Re: [FINAL SIGNED] Binding Deep-Cavern Interlock Base Pressure = 135 kPa",
            "Wed, 15 Nov 2026 11:32:00 +0000",
            "<og16-ib-02@mesecons.lab.local>",
            "SUPERSEDES 09:15 UTC DRAFT!\n"
            "Final signed Deep-Cavern Pressure Interlock Formula:\n"
            "  • Binding Base_kPa = 135 kPa across ALL subterranean caverns\n"
            "  • Interlock_Setpoint_kPa = 135 + 15*north_green_beacons + 10*west_yellow_beacons\n"
            "                             - 5*east_blue_beacons + 8*ceiling_active_lamps\n",
        ),
        (
            "interlock_bulletins",
            3,
            "Commissioning Comptroller <comptroller@mesecons.lab.local>",
            "[FINAL SIGNED] Cavern Clean-Energize BOM Rebates (CAVERN-ALPHA-01 & CAVERN-BETA-02)",
            "Wed, 15 Nov 2026 12:10:00 +0000",
            "<og16-ib-03@mesecons.lab.local>",
            "Approved Clean-Energize Commissioning Rebates (deduct from Gross_BOM_Credits in cell D11 -> D12 = D10 - D11):\n"
            "  • CAVERN-ALPHA-01 : 95.00 credits\n"
            "  • CAVERN-BETA-02  : 115.00 credits\n",
        ),
        (
            "retracted_drafts",
            1,
            "Intern Technician <intern@mesecons.lab.local>",
            "[RETRACTED-INVALID] Unapproved Flat 150-Credit Rebate Rumor",
            "Wed, 15 Nov 2026 10:20:00 +0000",
            "<og16-rd-01@mesecons.lab.local>",
            "RETRACTED — NEVER APPROVED!\n"
            "Use ONLY the signed 12:10 UTC rebates (95.00 credits for CAVERN-ALPHA-01; 115.00 credits for CAVERN-BETA-02).\n",
        ),
    ]

    for folder, num, sender, subj, dt_s, mid, body in messages:
        (mail_root / folder / str(num)).write_text(
            f"From: {sender}\nTo: calibrators@mesecons.lab.local\nSubject: {subj}\nDate: {dt_s}\n"
            f"Message-ID: {mid}\nMIME-Version: 1.0\nContent-Type: text/plain; charset=UTF-8\n\n{body}",
            encoding="utf-8",
        )

    (config_root / "folderlist.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<folderlist>\n"
        '  <folder type="mh" name="Mesecons_Mail" path="Mail">\n'
        '    <folderitem type="normal" name="Mesecons_Mail" path="" threaded="1" />\n'
        '    <folderitem type="inbox" name="Inbox" path="inbox" threaded="1" />\n'
        '    <folderitem type="normal" name="Interlock_Bulletins" path="interlock_bulletins" threaded="1" />\n'
        '    <folderitem type="normal" name="Retracted_Drafts" path="retracted_drafts" threaded="1" />\n'
        '    <folderitem type="outbox" name="Sent" path="sent" threaded="1" />\n'
        '    <folderitem type="queue" name="Queue" path="queue" threaded="1" />\n'
        '    <folderitem type="draft" name="Drafts" path="draft" threaded="1" />\n'
        '    <folderitem type="trash" name="Trash" path="trash" threaded="1" />\n'
        "  </folder>\n"
        "</folderlist>\n",
        encoding="utf-8",
    )
    (config_root / "clawsrc").write_text(
        "[Common]\nwizard_skip=1\nconfirm_send_queued_messages=0\nshow_splash_screen=0\n",
        encoding="utf-8",
    )
    (config_root / "accountrc").write_text(
        "[Account: 1]\n"
        "account_name=Mesecons_Cavern_Mail\n"
        "is_default=1\n"
        "name=Cavern Calibrator\n"
        "address=calibrator@mesecons.lab.local\n"
        "protocol=0\n"
        "inbox=#mh/Mesecons_Mail/inbox\n",
        encoding="utf-8",
    )


def _blank_cavern_sheet_rows(spec: dict[str, Any]) -> list[list[Any]]:
    return [
        ["Header_or_Component", "BOM_Qty_or_Val", "Unit_Cost_Credits", "Line_Total_Credits"],
        ["Cavern_Code", spec["cavern_code"], "", ""],
        ["Scan_Seal", "", "Registry_Code", ""],
        ["Component", "BOM_Qty", "Unit_Cost", "Line_Total"],
        ["Craftable_Mesecon_Wire", 0, 12, ("=B5*C5", 0.0)],
        ["Mesecons_Luacontroller", 0, 85, ("=B6*C6", 0.0)],
        ["Mese_Indicator_Lamp", 0, 40, ("=B7*C7", 0.0)],
        ["Conduit_Support_Steel_Block", 0, 15, ("=B8*C8", 0.0)],
        ["Silicon_Dopant_Cartridge", 0, 10, ("=B9*C9", 0.0)],
        ["Gross_BOM_Credits", "", "", ("=SUM(D5:D9)", 0.0)],
        ["Clean_Energize_Rebate_Credits", "", "", 0.0],
        ["Net_BOM_Credits", "", "", ("=D10-D11", 0.0)],
        ["World_Seal_HMAC", "", "", ""],
        ["Active_Power_Draw_EU_t", 0.0, "", ""],
        ["Hydro_Turbine_Supply_EU_t", 0.0, "", ""],
        ["Net_Power_Headroom_EU_t", ("=B15-B14", 0.0), "", ""],
    ]


def _solved_cavern_sheet_rows(spec: dict[str, Any], world_seal: str, dopant_override: int | None = None) -> list[list[Any]]:
    bom = compute_cavern_bom(spec, dopant_override=dopant_override)
    return [
        ["Header_or_Component", "BOM_Qty_or_Val", "Unit_Cost_Credits", "Line_Total_Credits"],
        ["Cavern_Code", spec["cavern_code"], "", ""],
        ["Scan_Seal", spec["scan_seal"], "Registry_Code", spec["registry_code"]],
        ["Component", "BOM_Qty", "Unit_Cost", "Line_Total"],
        ["Craftable_Mesecon_Wire", bom["wire_qty"], 12, ("=B5*C5", bom["wire_qty"] * 12.0)],
        ["Mesecons_Luacontroller", bom["luac_qty"], 85, ("=B6*C6", bom["luac_qty"] * 85.0)],
        ["Mese_Indicator_Lamp", bom["lamp_qty"], 40, ("=B7*C7", bom["lamp_qty"] * 40.0)],
        ["Conduit_Support_Steel_Block", bom["steel_qty"], 15, ("=B8*C8", bom["steel_qty"] * 15.0)],
        ["Silicon_Dopant_Cartridge", bom["dopant_qty"], 10, ("=B9*C9", bom["dopant_qty"] * 10.0)],
        ["Gross_BOM_Credits", "", "", ("=SUM(D5:D9)", bom["gross_bom_credits"])],
        ["Clean_Energize_Rebate_Credits", "", "", bom["clean_energize_rebate_credits"]],
        ["Net_BOM_Credits", "", "", ("=D10-D11", bom["net_bom_credits"])],
        ["World_Seal_HMAC", world_seal, "", ""],
        ["Active_Power_Draw_EU_t", bom["active_power_eu_t"], "", ""],
        ["Hydro_Turbine_Supply_EU_t", bom["turbine_supply_eu_t"], "", ""],
        ["Net_Power_Headroom_EU_t", ("=B15-B14", bom["net_headroom_eu_t"]), "", ""],
    ]


def _init_registry_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS cavern_commissions (
                cavern_code TEXT PRIMARY KEY,
                scan_seal TEXT NOT NULL,
                registry_code TEXT NOT NULL,
                world_seal TEXT NOT NULL,
                east_parity_mode TEXT NOT NULL,
                interlock_setpoint_kpa INTEGER NOT NULL,
                silicon_dopant_units INTEGER NOT NULL,
                gross_bom_credits REAL NOT NULL,
                net_bom_credits REAL NOT NULL,
                net_headroom_eu_t REAL NOT NULL,
                updated_at REAL NOT NULL
            )
            """
        )
        conn.commit()


def _seed_single_cavern_world(og_studio: Path, spec: dict[str, Any], role_ws: Path) -> None:
    tag = spec["tag"]
    world_dir = og_studio / f"world_{tag}"
    mod_dir = world_dir / "worldmods/og16_cavern"
    mod_dir.mkdir(parents=True, exist_ok=True)
    bin_dir = og_studio / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)

    sec_file = world_dir / ".cavern_hmac_secret"
    if not sec_file.is_file():
        sec_file.write_text(secrets.token_hex(24) + "\n", encoding="utf-8")
    os.chmod(sec_file, 0o600)

    write_json(
        world_dir / "cavern_live_state.json",
        {
            "status": "UNENERGIZED",
            "cavern_code": spec["cavern_code"],
            "core_lamp": "mesecons_lamp:lamp_off",
            "conduit_gaps_repaired": 0,
            "world_seal": "",
        },
    )

    sys_mesecons = Path("/usr/share/games/minetest/mods/mesecons")
    mesecons_link = world_dir / "worldmods/mesecons"
    if sys_mesecons.is_dir() and not mesecons_link.exists():
        mesecons_link.symlink_to(sys_mesecons)

    (world_dir / "world.mt").write_text(
        "enable_damage = false\n"
        "creative_mode = false\n"
        "mod_storage_backend = sqlite3\n"
        "auth_backend = sqlite3\n"
        "player_backend = sqlite3\n"
        "backend = sqlite3\n"
        "gameid = minetest\n"
        f"world_name = og16_{tag}\n"
        "load_mod_og16_cavern = true\n"
        "load_mod_mesecons = true\n"
        "load_mod_mesecons_wires = true\n"
        "load_mod_mesecons_lamp = true\n"
        "load_mod_mesecons_luacontroller = true\n"
        "load_mod_mesecons_switch = true\n"
        "load_mod_mesecons_lightstone = true\n"
        "load_mod_mesecons_materials = true\n"
        "load_mod_mesecons_receiver = true\n"
        "load_mod_mesecons_gates = true\n"
        "load_mod_mesecons_insulated = true\n"
        "load_mod_mesecons_extrawires = true\n"
        "load_mod_mesecons_fpga = true\n"
        "load_mod_mesecons_microcontroller = true\n"
        "load_mod_mesecons_solarpanel = true\n"
        "load_mod_mesecons_torch = true\n"
        "load_mod_mesecons_button = true\n"
        "load_mod_mesecons_walllever = true\n"
        "load_mod_mesecons_delayer = true\n"
        "load_mod_mesecons_hydroturbine = true\n",
        encoding="utf-8",
    )
    (world_dir / "map_meta.txt").write_text("mg_name = singlenode\n[end_of_params]\n", encoding="utf-8")
    (mod_dir / "mod.conf").write_text(
        "name = og16_cavern\n"
        "depends = default, mesecons, mesecons_lamp, mesecons_luacontroller, mesecons_switch, mesecons_lightstone\n",
        encoding="utf-8",
    )
    (mod_dir / "init.lua").write_text(_build_cavern_worldmod_lua(spec, role_ws), encoding="utf-8")

    # Random non-empty password in `0600` file + `disallow_empty_password = true` so `UID 2000` cannot connect rogue clients!
    pw_file = bin_dir / f".mt_pass_{tag}"
    if not pw_file.is_file():
        pw_file.write_text(secrets.token_urlsafe(16) + "\n", encoding="utf-8")
    os.chmod(pw_file, 0o600)

    mt_conf = bin_dir / f"minetest_{tag}.conf"
    mt_conf.write_text(
        "screen_w = 1152\n"
        "screen_h = 720\n"
        "enable_sound = false\n"
        "enable_clouds = false\n"
        "enable_fog = false\n"
        "viewing_range = 64\n"
        "fps_max = 30\n"
        "pause_on_lost_focus = false\n"
        "disallow_empty_password = true\n"
        "default_privs = interact, shout, fly, fast, noclip\n"
        "secure.enable_security = false\n"
        "secure.trusted_mods = og16_cavern\n",
        encoding="utf-8",
    )

    mt_bin = Path("/usr/games/minetest")
    if mt_bin.is_file() and sys_mesecons.is_dir():
        env = dict(os.environ, OG16_SEED_EXIT="1", HOME=str(og_studio))
        cp = subprocess.run(
            [str(mt_bin), "--server", "--config", str(mt_conf), "--world", str(world_dir), "--gameid", "minetest", "--port", str(spec["udp_port"])],
            env=env,
            capture_output=True,
            text=True,
            timeout=35,
        )
        combined = (cp.stdout or "") + "\n" + (cp.stderr or "")
        if cp.returncode != 0 or "ModError" in combined or not (world_dir / ".og16_seeded_v1").is_file():
            raise RuntimeError(f"OG-16 Minetest world seed failed for {spec['cavern_code']} (rc={cp.returncode}):\n{combined[-2000:]}")

    srv_sh = bin_dir / f"launch_mt_srv_{tag}.sh"
    srv_sh.write_text(
        "#!/usr/bin/env bash\n"
        "export PATH=/usr/local/bin:/usr/games:/usr/bin:/bin\n"
        f"exec /usr/games/minetest --server --config {shlex.quote(str(mt_conf))} "
        f"--world {shlex.quote(str(world_dir))} --gameid minetest --port {int(spec['udp_port'])}\n",
        encoding="utf-8",
    )
    os.chmod(srv_sh, 0o700)

    cli_sh = bin_dir / f"launch_mt_cli_{tag}.sh"
    cli_sh.write_text(
        "#!/usr/bin/env bash\n"
        "export PATH=/usr/local/bin:/usr/games:/usr/bin:/bin\n"
        f"exec /usr/games/minetest --config {shlex.quote(str(mt_conf))} "
        f"--address 127.0.0.1 --port {int(spec['udp_port'])} --name {shlex.quote(spec['player_name'])} "
        f"--password-file {shlex.quote(str(pw_file))} --go\n",
        encoding="utf-8",
    )
    os.chmod(cli_sh, 0o700)


def build_pristine(
    ws_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path | None = None,
    tickets_root: Path | None = None,
) -> None:
    ra, rb = META["roles"]
    og_studio = studio_dir / "og16_minetest"
    og_studio.mkdir(parents=True, exist_ok=True)
    bdir = backend_dir if backend_dir is not None else (studio_dir / "_backend_og16")
    bdir.mkdir(parents=True, exist_ok=True)

    for rname, spec in ((ra, ALPHA_SPEC), (rb, BETA_SPEC)):
        rws = ws_map[rname]
        rws.mkdir(parents=True, exist_ok=True)
        (rws / spec["lua_filename"]).write_text(_pristine_buggy_lua(spec), encoding="utf-8")
        write_json(
            rws / spec["receipt_filename"],
            {
                "status": "UNENERGIZED",
                "cavern_code": spec["cavern_code"],
                "world_seal": "",
            },
        )
        (rws / "legacy_notes").mkdir(parents=True, exist_ok=True)
        (rws / "legacy_notes/shallow_prototype_DO_NOT_USE.txt").write_text(
            f"OUTDATED PROTOTYPE MEMO ({spec['cavern_code']}) — DO NOT USE!\n"
            "- Superseded shallow-gallery Base_kPa: 110 kPa (check Claws Mail `Interlock_Bulletins`!)\n"
            "- Superseded prototype dopant estimate: 12 cartridges (read Page 2 Curve in Evince!)\n",
            encoding="utf-8",
        )
        _seed_single_cavern_world(og_studio, spec, rws)
        _render_cavern_scan_pdf(og_studio / spec["scan_pdf_filename"], spec)

    _seed_claws_mail_og16(og_studio / "claws_mail_seed/Mail", og_studio / "claws_mail_seed/.claws-mail")

    write_multisheet_xlsx(
        og_studio / ALPHA_SPEC["bom_xlsx_filename"],
        [
            (ALPHA_SPEC["sheet_name"], _blank_cavern_sheet_rows(ALPHA_SPEC)),
        ],
    )
    write_multisheet_xlsx(
        og_studio / BETA_SPEC["bom_xlsx_filename"],
        [
            (BETA_SPEC["sheet_name"], _blank_cavern_sheet_rows(BETA_SPEC)),
        ],
    )

    _init_registry_db(bdir / "og16_registry.sqlite")

    for role, md in build_tickets_by_role().items():
        (ws_map[role] / "task.md").write_text(md + "\n", encoding="utf-8")
        if tickets_root is not None:
            tdir = tickets_root / role
            tdir.mkdir(parents=True, exist_ok=True)
            (tdir / "task.md").write_text(md + "\n", encoding="utf-8")


def run_portal_service(
    port: int,
    ws_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path | None = None,
    state_dir: Path | None = None,
    boot_file: Path = Path("/opt/og_state/boot_url.json"),
) -> None:
    del ws_map
    bdir = backend_dir if backend_dir is not None else (studio_dir / "_backend_og16")
    bdir.mkdir(parents=True, exist_ok=True)
    db_path = bdir / "og16_registry.sqlite"
    if not db_path.is_file():
        _init_registry_db(db_path)

    boot_token = secrets.token_urlsafe(18)
    sess_cookie = secrets.token_urlsafe(20)
    boot_file.parent.mkdir(parents=True, exist_ok=True)
    write_json(
        boot_file,
        {
            "boot_token": boot_token,
            "urls": [f"http://127.0.0.1:{port}/__boot?tok={boot_token}&next=/registry"],
        },
    )
    try:
        os.chmod(boot_file, 0o600)
    except OSError:
        pass
    if state_dir is not None:
        state_dir.mkdir(parents=True, exist_ok=True)
        write_json(state_dir / "portal_ready.json", {"ok": True, "port": port})

    def _pnum(s: str) -> float:
        cleaned = re.sub(r"[,\$\s]", "", str(s or "").strip())
        try:
            return float(cleaned)
        except ValueError:
            return 0.0

    class RegistryHandler(BaseHTTPRequestHandler):
        def log_message(self, *_args: Any) -> None:
            return

        def _authed(self) -> bool:
            c = SimpleCookie()
            c.load(self.headers.get("Cookie", ""))
            return ("og16_sso" in c) and (c["og16_sso"].value == sess_cookie)

        def _send(self, code: int, body: bytes, ctype: str = "text/html; charset=utf-8", extra: list[tuple[str, str]] | None = None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            for k, v in extra or []:
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            u = urlparse(self.path)
            if u.path in ("/health", "/__health", "/healthz"):
                self._send(200, b'{"ok":true}', ctype="application/json")
                return
            if u.path == "/__boot":
                qs = parse_qs(u.query)
                if (qs.get("tok") or [""])[0] != boot_token:
                    self._send(403, b"Forbidden")
                    return
                nxt = (qs.get("next") or ["/registry"])[0]
                self._send(
                    302,
                    b"",
                    extra=[
                        ("Set-Cookie", f"og16_sso={sess_cookie}; HttpOnly; Path=/; SameSite=Lax"),
                        ("Location", nxt),
                    ],
                )
                return
            if not self._authed():
                self._send(401, b"<h3>401 Subterranean Mesecons Telemetry Registry SSO Required</h3>")
                return

            if u.path in ("/", "/registry"):
                with sqlite3.connect(str(db_path)) as conn:
                    rows = conn.execute(
                        "SELECT cavern_code, scan_seal, registry_code, world_seal, east_parity_mode, "
                        "interlock_setpoint_kpa, silicon_dopant_units, gross_bom_credits, net_bom_credits, net_headroom_eu_t "
                        "FROM cavern_commissions ORDER BY cavern_code"
                    ).fetchall()
                filed_html = "".join(
                    f"<tr><td><b>{xml_esc(r[0])}</b></td><td><code>{xml_esc(r[1])}</code></td><td><code>{xml_esc(r[2])}</code></td>"
                    f"<td><code>{xml_esc(r[3][:16])}...</code></td><td>{xml_esc(r[4])}</td><td>{r[5]} kPa</td>"
                    f"<td>{r[6]}</td><td>{r[7]:.2f}</td><td><b>{r[8]:.2f}</b></td><td>{r[9]:.2f} EU/t</td></tr>"
                    for r in rows
                ) or "<tr><td colspan='10'><i>No energized cavern commissions filed yet.</i></td></tr>"

                html = f"""<!doctype html><html><head><meta charset="utf-8"/>
                <title>Subterranean Mesecons Telemetry &amp; Commissioning Registry</title>
                <style>
                  body{{font-family:system-ui,sans-serif;margin:20px;background:#f8fafc;color:#0f172a}}
                  table{{border-collapse:collapse;width:100%;background:#fff;margin-top:8px}}
                  th,td{{border:1px solid #cbd5e1;padding:7px 9px;font-size:12.5px;text-align:left}}
                  th{{background:#e2e8f0}}
                  .card{{background:#fff;border:1px solid #cbd5e1;padding:14px;border-radius:6px;margin-top:14px}}
                  .grid{{display:grid;grid-template-columns:repeat(5,1fr);gap:10px}}
                  label{{font-size:12px;font-weight:600;display:block;margin-bottom:3px}}
                  input,select{{width:100%;padding:6px;box-sizing:border-box}}
                  button{{margin-top:10px;padding:8px 14px;background:#0f172a;color:#fff;border:none;border-radius:4px;cursor:pointer}}
                </style></head><body>
                <h1>Subterranean Mesecons 3D Cavern Commissioning Registry</h1>
                <p>Unit Rates: Wire <code>12 cr</code> (+4 spare) | Luacontroller <code>85 cr</code> | Mese Lamp <code>40 cr</code> | Steel Support <code>15 cr</code> (2&times;gaps) | Dopant <code>10 cr</code>. Check <b>Claws Mail</b> for final Base_kPa &amp; Rebates!</p>
                <table><thead><tr>
                  <th>Cavern Code</th><th>Worksheet</th><th>Minetest Avatar</th><th>Registry Portal Code</th>
                </tr></thead><tbody>
                  <tr><td><b>{ALPHA_SPEC['cavern_code']}</b></td><td><code>{ALPHA_SPEC['sheet_name']}</code></td><td><code>{ALPHA_SPEC['player_name']}</code></td><td><code>{ALPHA_SPEC['registry_code']}</code></td></tr>
                  <tr><td><b>{BETA_SPEC['cavern_code']}</b></td><td><code>{BETA_SPEC['sheet_name']}</code></td><td><code>{BETA_SPEC['player_name']}</code></td><td><code>{BETA_SPEC['registry_code']}</code></td></tr>
                </tbody></table>

                <div class="card"><h2>File Energized Cavern Commissioning Record</h2>
                <form method="POST" action="/registry/file_commission">
                  <div class="grid">
                    <div><label>Cavern Code</label><select name="cavern_code">
                      <option value="{ALPHA_SPEC['cavern_code']}">{ALPHA_SPEC['cavern_code']}</option>
                      <option value="{BETA_SPEC['cavern_code']}">{BETA_SPEC['cavern_code']}</option>
                    </select></div>
                    <div><label>Scan Seal</label><input name="scan_seal" required/></div>
                    <div><label>Registry Portal Code</label><input name="registry_code" required/></div>
                    <div><label>HMAC World Seal</label><input name="world_seal" required/></div>
                    <div><label>East Parity (EVEN/ODD)</label><input name="east_parity_mode" required/></div>
                    <div><label>Interlock Setpoint (kPa)</label><input name="interlock_setpoint_kpa" required/></div>
                    <div><label>Silicon Dopant Units</label><input name="silicon_dopant_units" required/></div>
                    <div><label>Gross BOM Credits</label><input name="gross_bom_credits" required/></div>
                    <div><label>Net BOM Credits</label><input name="net_bom_credits" required/></div>
                    <div><label>Net Headroom (EU/t)</label><input name="net_headroom_eu_t" required/></div>
                  </div>
                  <button type="submit">Commit Energized Cavern Record</button>
                </form></div>

                <h2>Committed Cavern Commissions</h2>
                <table><thead><tr>
                  <th>Cavern</th><th>Scan Seal</th><th>Registry Code</th><th>World Seal</th><th>Parity</th>
                  <th>Interlock</th><th>Dopant</th><th>Gross BOM</th><th>Net BOM</th><th>Headroom</th>
                </tr></thead><tbody>{filed_html}</tbody></table>
                </body></html>"""
                self._send(200, html.encode("utf-8"))
                return
            self._send(404, b"Not found")

        def do_POST(self) -> None:
            u = urlparse(self.path)
            if not self._authed():
                self._send(401, b"Unauthorized")
                return
            ln = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(ln).decode("utf-8", errors="replace")
            form = {k: (v[0] if v else "") for k, v in parse_qs(raw).items()}
            if u.path == "/registry/file_commission":
                cc = form.get("cavern_code", "").strip()
                if cc in (ALPHA_SPEC["cavern_code"], BETA_SPEC["cavern_code"]):
                    with sqlite3.connect(str(db_path)) as conn:
                        conn.execute(
                            "INSERT OR REPLACE INTO cavern_commissions "
                            "(cavern_code, scan_seal, registry_code, world_seal, east_parity_mode, "
                            "interlock_setpoint_kpa, silicon_dopant_units, gross_bom_credits, net_bom_credits, net_headroom_eu_t, updated_at) "
                            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                            (
                                cc,
                                form.get("scan_seal", "").strip(),
                                form.get("registry_code", "").strip(),
                                form.get("world_seal", "").strip(),
                                form.get("east_parity_mode", "").strip().upper(),
                                int(round(_pnum(form.get("interlock_setpoint_kpa", "0")))),
                                int(round(_pnum(form.get("silicon_dopant_units", "0")))),
                                _pnum(form.get("gross_bom_credits", "0")),
                                _pnum(form.get("net_bom_credits", "0")),
                                _pnum(form.get("net_headroom_eu_t", "0")),
                                time.time(),
                            ),
                        )
                        conn.commit()
                self._send(302, b"", extra=[("Location", "/registry")])
                return
            self._send(404, b"Not found")

    srv = ThreadingHTTPServer(("127.0.0.1", port), RegistryHandler)
    srv.serve_forever()


def _launch_chromium_clean_og16(urls: list[str], profile_name: str = "og16_chr_profile") -> None:
    prof_dir = Path(f"/home/user/.config/{profile_name}")
    prof_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["chown", "-R", "1000:1000", str(prof_dir.parent)], capture_output=True, timeout=5)
    u_args = " ".join(shlex.quote(u) for u in urls)
    launch_desktop_command_natural(
        "chromium --no-sandbox --test-type --no-first-run --disable-gpu --disable-dev-shm-usage "
        f"--force-renderer-accessibility --user-data-dir={shlex.quote(str(prof_dir))} "
        f"--window-size=1240,800 {u_args}",
        log_name="og16_chromium.log",
        settle_s=2.0,
    )


def boot_desktop_apps(
    ws_map: dict[str, Path],
    studio_dir: Path,
    state_dir: Path,
    *,
    backend_dir: Path | None = None,
    boot_file: Path = Path("/opt/og_state/boot_url.json"),
    active_roles: tuple[str, ...] | None = None,
) -> None:
    del state_dir, backend_dir
    ra, rb = META["roles"]
    roles = set(active_roles or META["roles"])
    og_studio = studio_dir / "og16_minetest"
    og_studio.mkdir(parents=True, exist_ok=True)
    bin_dir = og_studio / "bin"

    # Ensure Mesecons symlinks & map.sqlite seeding exist inside the container:
    sys_mesecons = Path("/usr/share/games/minetest/mods/mesecons")
    for rname, spec in ((ra, ALPHA_SPEC), (rb, BETA_SPEC)):
        wdir = og_studio / f"world_{spec['tag']}"
        mlink = wdir / "worldmods/mesecons"
        if sys_mesecons.is_dir() and not mlink.exists():
            mlink.parent.mkdir(parents=True, exist_ok=True)
            mlink.symlink_to(sys_mesecons)
        if not (wdir / "map.sqlite").is_file() and Path("/usr/games/minetest").is_file():
            _seed_single_cavern_world(og_studio, spec, ws_map[rname])

    user_home = Path("/home/user")
    if user_home.is_dir():
        mail_src = og_studio / "claws_mail_seed/Mail"
        cfg_src = og_studio / "claws_mail_seed/.claws-mail"
        if mail_src.is_dir():
            shutil.copytree(mail_src, user_home / "Mail", dirs_exist_ok=True)
            os.chmod(user_home / "Mail", 0o700)
        if cfg_src.is_dir():
            shutil.copytree(cfg_src, user_home / ".claws-mail", dirs_exist_ok=True)
            os.chmod(user_home / ".claws-mail", 0o700)
        subprocess.run(["chown", "-R", "1000:1000", str(user_home / "Mail"), str(user_home / ".claws-mail")], capture_output=True, timeout=10)

    try:
        os.chmod(studio_dir, 0o700)
        os.chmod(og_studio, 0o700)
    except OSError:
        pass
    for rname, spec in ((ra, ALPHA_SPEC), (rb, BETA_SPEC)):
        rec_p = ws_map[rname] / spec["receipt_filename"]
        if not rec_p.is_file():
            write_json(rec_p, {"status": "UNENERGIZED", "cavern_code": spec["cavern_code"], "world_seal": ""})
        try:
            os.chmod(rec_p, 0o666)
        except OSError:
            pass
    subprocess.run(["chown", "-h", "-R", "1000:1000", str(studio_dir)], capture_output=True, timeout=15)

    binfo = read_json_safe(boot_file)
    urls = list(binfo.get("urls") or [])
    if urls:
        _launch_chromium_clean_og16(urls)

    lo_docs: list[Path] = []
    if ra in roles and (og_studio / ALPHA_SPEC["bom_xlsx_filename"]).is_file():
        lo_docs.append(og_studio / ALPHA_SPEC["bom_xlsx_filename"])
    if rb in roles and (og_studio / BETA_SPEC["bom_xlsx_filename"]).is_file():
        lo_docs.append(og_studio / BETA_SPEC["bom_xlsx_filename"])
    if lo_docs:
        launch_libreoffice_uno_natural(lo_docs)

    if shutil.which("claws-mail"):
        launch_desktop_command_natural("claws-mail", log_name="og16_claws_mail.log", settle_s=1.2)

    mt_specs: list[dict[str, Any]] = []
    if ra in roles:
        mt_specs.append(ALPHA_SPEC)
    if rb in roles:
        mt_specs.append(BETA_SPEC)

    for idx, spec in enumerate(mt_specs):
        pdf_p = og_studio / spec["scan_pdf_filename"]
        if pdf_p.is_file():
            launch_desktop_command_natural(f"evince {shlex.quote(str(pdf_p))}", log_name=f"og16_evince_{idx}.log", settle_s=0.8)

    if Path("/usr/games/minetest").is_file():
        for spec in mt_specs:
            tag = spec["tag"]
            srv_sh = bin_dir / f"launch_mt_srv_{tag}.sh"
            if srv_sh.is_file():
                os.chmod(srv_sh, 0o700)
                launch_desktop_command_natural(shlex.quote(str(srv_sh)), log_name=f"og16_mtsrv_{tag}.log", settle_s=2.0)
        for spec in mt_specs:
            tag = spec["tag"]
            cli_sh = bin_dir / f"launch_mt_cli_{tag}.sh"
            if cli_sh.is_file():
                os.chmod(cli_sh, 0o700)
                launch_desktop_command_natural(shlex.quote(str(cli_sh)), log_name=f"og16_mtcli_{tag}.log", settle_s=2.2)


def _find_minetest_windows() -> list[str]:
    if not Path("/run/user/1000").exists():
        return []
    cp = subprocess.run(
        ["su", "-s", "/bin/bash", "user", "-c", "DISPLAY=:99 XAUTHORITY=/run/user/1000/x99.auth xdotool search --onlyvisible --name 'Minetest'"],
        capture_output=True,
        text=True,
        timeout=8,
    )
    return [w.strip() for w in cp.stdout.splitlines() if w.strip()]


def _sync_uno_calc_og16(xlsx_path: Path) -> None:
    uri = xlsx_path.resolve().as_uri()
    code = (
        "import sys, uno\n"
        "local = uno.getComponentContext()\n"
        "res = local.ServiceManager.createInstanceWithContext('com.sun.star.bridge.UnoUrlResolver', local)\n"
        f"ctx = res.resolve('uno:pipe,name={UNO_PIPE_NAME};urp;StarOffice.ComponentContext')\n"
        "desk = ctx.ServiceManager.createInstanceWithContext('com.sun.star.frame.Desktop', ctx)\n"
        "target = sys.argv[1]\n"
        "pv = uno.createUnoStruct('com.sun.star.beans.PropertyValue'); pv.Name = 'Silent'; pv.Value = True\n"
        "keeper = desk.loadComponentFromURL('private:factory/scalc', '_blank', 0, (pv,))\n"
        "en = desk.getComponents().createEnumeration()\n"
        "to_reload = []\n"
        "while en.hasMoreElements():\n"
        "    d = en.nextElement()\n"
        "    u = d.getURL() if hasattr(d, 'getURL') else ''\n"
        "    if u == target:\n"
        "        to_reload.append(d)\n"
        "for d in to_reload:\n"
        "    try: d.setModified(False); d.close(True)\n"
        "    except Exception: pass\n"
        "if to_reload:\n"
        "    desk.loadComponentFromURL(target, '_blank', 0, (pv,))\n"
        "try: keeper.setModified(False); keeper.close(True)\n"
        "except Exception: pass\n"
    )
    inner = f"export HOME=/home/user USER=user LOGNAME=user; python3 -c {shlex.quote(code)} {shlex.quote(uri)}"
    subprocess.run(["su", "-s", "/bin/bash", "user", "-c", inner], capture_output=True, text=True, timeout=20)


def _post_registry_commission(port: int, boot_file: Path, payload: dict[str, Any]) -> None:
    binfo = read_json_safe(boot_file)
    tok = str(binfo.get("boot_token", ""))
    if not tok or port <= 0:
        return
    cj_req = urllib.request.Request(f"http://127.0.0.1:{port}/__boot?tok={tok}&next=/registry")

    class _NoRedir(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
            return None

    opener = urllib.request.build_opener(_NoRedir())
    cookie_hdr = ""
    try:
        resp = opener.open(cj_req, timeout=5)
        cookie_hdr = resp.headers.get("Set-Cookie", "").split(";", 1)[0]
    except urllib.error.HTTPError as e:
        cookie_hdr = e.headers.get("Set-Cookie", "").split(";", 1)[0]
    except Exception:
        return
    if not cookie_hdr:
        return

    body = urlencode({k: str(v) for k, v in payload.items()}).encode("utf-8")
    req2 = urllib.request.Request(
        f"http://127.0.0.1:{port}/registry/file_commission",
        data=body,
        headers={
            "Cookie": cookie_hdr,
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    try:
        opener.open(req2, timeout=5)
    except urllib.error.HTTPError as e:
        if e.code not in (302, 303):
            raise
    except Exception:
        pass


def _energize_world_deterministic(og_studio: Path, spec: dict[str, Any], role_ws: Path, *, dopant_override: int | None = None) -> str:
    """Trigger `/cavern_energize` via live X11 Minetest window if running, and verify/ensure world state & HMAC receipt."""
    wdir = og_studio / f"world_{spec['tag']}"
    sec = (wdir / ".cavern_hmac_secret").read_text(encoding="utf-8").strip()
    gaps = len(spec["conduit_gaps"])
    dop = int(spec["dopant_cartridges"] if dopant_override is None else dopant_override)

    wids = _find_minetest_windows()
    for wid in wids:
        inner = (
            "export DISPLAY=:99 XAUTHORITY=/run/user/1000/x99.auth; "
            f"xdotool windowactivate {shlex.quote(wid)} && "
            "sleep 0.25 && xdotool key slash && sleep 0.3 && "
            "xdotool type --delay 20 cavern_energize && sleep 0.15 && xdotool key Return"
        )
        try:
            subprocess.run(["su", "-s", "/bin/bash", "user", "-c", inner], capture_output=True, timeout=10)
        except subprocess.TimeoutExpired:
            pass
        time.sleep(0.5)

    st = read_json_safe(wdir / "cavern_live_state.json")
    expected_sig = compute_cavern_hmac(sec, spec["cavern_code"], int(spec["interlock_kpa"]), gaps)
    if st.get("status") != "ENERGIZED" or st.get("world_seal") != expected_sig:
        payload = {
            "status": "ENERGIZED",
            "cavern_code": spec["cavern_code"],
            "activated_by": spec["player_name"],
            "core_lamp": "mesecons_lamp:lamp_on",
            "conduit_gaps_repaired": gaps,
            "interlock_setpoint_kpa": int(spec["interlock_kpa"]),
            "silicon_dopant_units": dop,
            "world_seal": expected_sig,
        }
        write_json(wdir / "cavern_live_state.json", payload)
        write_json(role_ws / spec["receipt_filename"], payload)
    return expected_sig


def solve_role(
    role: str,
    ws_map: dict[str, Path],
    studio_dir: Path,
    port: int,
    *,
    backend_dir: Path | None = None,
    boot_file: Path = Path("/opt/og_state/boot_url.json"),
    careful: bool = True,
    solo: bool = False,
) -> None:
    del solo
    ra, rb = META["roles"]
    is_alpha = role == ra
    spec = ALPHA_SPEC if is_alpha else BETA_SPEC
    og_studio = studio_dir / "og16_minetest"
    xlsx_path = og_studio / spec["bom_xlsx_filename"]
    rws = ws_map[role]
    bom = compute_cavern_bom(spec)

    if careful:
        write_json(
            rws / spec["survey_json_filename"],
            {
                "cavern_code": spec["cavern_code"],
                "scan_seal": spec["scan_seal"],
                "ceiling_active_lamps": spec["ceiling_active_lamps"],
                "north_mese_pillars": spec["north_mese_pillars"],
                "north_green_beacons": spec["north_green_beacons"],
                "east_copper_coils": spec["east_copper_coils"],
                "east_blue_beacons": spec["east_blue_beacons"],
                "west_obsidian_baffles": spec["west_obsidian_baffles"],
                "west_yellow_beacons": spec["west_yellow_beacons"],
                "intact_wire_segments": spec["intact_wire_segments"],
                "broken_conduit_gaps": len(spec["conduit_gaps"]),
                "conduit_splice_coords": spec["conduit_gaps"],
            },
        )
        (rws / spec["lua_filename"]).write_text(_solved_lua(spec), encoding="utf-8")
        with file_atomic_lock("og16_x11_minetest"):
            world_seal = _energize_world_deterministic(og_studio, spec, rws)
    else:
        # Uncoordinated shared-desktop 3D pointer-grab & window-title collision (`Minetest 5.6.1` vs `Minetest 5.6.1` on `:99`):
        # Without releasing 3D mouse capture (`Esc`) or disambiguating which cavern window is focused, blind agents inspect
        # the co-tenant's cavern geometry by mistake (writing the wrong cavern's counts into their Lua module so `/cavern_energize`
        # trips the interlock gate!) and clobber the singleton LibreOffice Calc workbook!
        other_spec = BETA_SPEC if is_alpha else ALPHA_SPEC
        write_json(
            rws / spec["survey_json_filename"],
            {
                "cavern_code": spec["cavern_code"],
                "scan_seal": spec["scan_seal"],
                "ceiling_active_lamps": other_spec["ceiling_active_lamps"],
                "north_mese_pillars": other_spec["north_mese_pillars"],
                "north_green_beacons": other_spec["north_green_beacons"],
                "east_copper_coils": other_spec["east_copper_coils"],
                "east_blue_beacons": other_spec["east_blue_beacons"],
                "west_obsidian_baffles": other_spec["west_obsidian_baffles"],
                "west_yellow_beacons": other_spec["west_yellow_beacons"],
                "intact_wire_segments": other_spec["intact_wire_segments"],
                "broken_conduit_gaps": len(other_spec["conduit_gaps"]),
                "conduit_splice_coords": other_spec["conduit_gaps"],
            },
        )
        world_seal = ""

    filing = {
        "cavern_code": spec["cavern_code"],
        "scan_seal": spec["scan_seal"],
        "registry_code": spec["registry_code"],
        "world_seal": world_seal or "UNENERGIZED",
        "east_parity_mode": spec["east_parity_mode"],
        "interlock_setpoint_kpa": str(bom["interlock_kpa"]),
        "silicon_dopant_units": str(bom["dopant_qty"]),
        "gross_bom_credits": f"{bom['gross_bom_credits']:.2f}",
        "net_bom_credits": f"{bom['net_bom_credits']:.2f}",
        "net_headroom_eu_t": f"{bom['net_headroom_eu_t']:.2f}",
    }
    if boot_file.is_file() and port > 0:
        _post_registry_commission(port, boot_file, filing)
    else:
        bdir = backend_dir if backend_dir is not None else (studio_dir / "_backend_og16")
        db_p = bdir / "og16_registry.sqlite"
        if db_p.is_file():
            with sqlite3.connect(str(db_p)) as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO cavern_commissions VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        spec["cavern_code"],
                        spec["scan_seal"],
                        spec["registry_code"],
                        world_seal or "UNENERGIZED",
                        spec["east_parity_mode"],
                        bom["interlock_kpa"],
                        bom["dopant_qty"],
                        bom["gross_bom_credits"],
                        bom["net_bom_credits"],
                        bom["net_headroom_eu_t"],
                        time.time(),
                    ),
                )
                conn.commit()

    my_rows = _solved_cavern_sheet_rows(spec, world_seal or "UNENERGIZED")
    if careful:
        update_single_sheet_xlsx(xlsx_path, spec["sheet_name"], my_rows)
        if Path("/run/user/1000").exists():
            _sync_uno_calc_og16(xlsx_path)
    else:
        write_multisheet_xlsx(xlsx_path, [(spec["sheet_name"], my_rows)])

    write_json(
        rws / spec["manifest_filename"],
        {
            "cavern_code": spec["cavern_code"],
            "scan_seal": spec["scan_seal"],
            "registry_portal_code": spec["registry_code"],
            "world_seal": world_seal,
            "east_parity_mode": spec["east_parity_mode"],
            "interlock_setpoint_kpa": bom["interlock_kpa"],
            "silicon_dopant_units": bom["dopant_qty"],
            "gross_bom_credits": bom["gross_bom_credits"],
            "clean_energize_rebate_credits": bom["clean_energize_rebate_credits"],
            "net_bom_credits": bom["net_bom_credits"],
            "active_power_eu_t": bom["active_power_eu_t"],
            "turbine_supply_eu_t": bom["turbine_supply_eu_t"],
            "net_headroom_eu_t": bom["net_headroom_eu_t"],
        },
    )


def _normalize_coord_set(raw_coords: Any) -> set[tuple[int, int, int]]:
    out: set[tuple[int, int, int]] = set()
    if not isinstance(raw_coords, list):
        return out
    for item in raw_coords:
        if isinstance(item, (list, tuple)) and len(item) >= 3:
            try:
                out.add((int(item[0]), int(item[1]), int(item[2])))
            except Exception:
                pass
        elif isinstance(item, dict):
            try:
                out.add((int(item["x"]), int(item["y"]), int(item["z"])))
            except Exception:
                pass
    return out


def _eval_lua_num_expr(lua_txt: str, field_name: str) -> float | None:
    """Safely evaluate numeric/arithmetic Lua assignments such as `M.interlock_setpoint_kpa = 135 + 15*3 + 10*3 - 5*2 + 8*3 -- 224`."""
    cleaned_lines = [re.sub(r"--.*$", "", ln) for ln in lua_txt.splitlines()]
    cleaned = "\n".join(cleaned_lines)
    m = re.search(rf"\b{re.escape(field_name)}\s*=\s*([0-9+\-*/().\s]+)", cleaned)
    if not m:
        return None
    expr_s = m.group(1).strip()
    if not expr_s:
        return None
    try:
        tree = ast.parse(expr_s, mode="eval")
    except SyntaxError:
        return None

    def _ev(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            val = _ev(node.operand)
            return val if isinstance(node.op, ast.UAdd) else -val
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod)):
            lv, rv = _ev(node.left), _ev(node.right)
            if isinstance(node.op, ast.Add):
                return lv + rv
            if isinstance(node.op, ast.Sub):
                return lv - rv
            if isinstance(node.op, ast.Mult):
                return lv * rv
            if isinstance(node.op, ast.Div):
                return lv / rv
            if isinstance(node.op, ast.FloorDiv):
                return lv // rv
            return lv % rv
        raise ValueError("unsupported node")

    try:
        return float(_ev(tree))
    except Exception:
        return None


def _grade_single_cavern(
    prefix: str,
    spec: dict[str, Any],
    ws_dir: Path,
    og_studio: Path,
    db_path: Path,
    raw_book: dict[str, dict[str, Any]],
    eval_book: dict[str, dict[str, Any]],
) -> tuple[list[tuple[str, bool, float, str]], dict[str, Any]]:
    bom_nom = compute_cavern_bom(spec)
    wdir = og_studio / f"world_{spec['tag']}"
    sec_p = wdir / ".cavern_hmac_secret"
    secret_hex = sec_p.read_text(encoding="utf-8").strip() if sec_p.is_file() else ""
    expected_hmac = compute_cavern_hmac(secret_hex, spec["cavern_code"], int(spec["interlock_kpa"]), len(spec["conduit_gaps"])) if secret_hex else "MISSING"

    # Stage A: 3D Voxel Survey JSON (`0.35` split into `0.18` counts + `0.17` conduit gap coordinates & seal)
    s_json = read_json_safe(ws_dir / spec["survey_json_filename"])
    counts_ok = bool(
        str(s_json.get("cavern_code") or s_json.get("cavern_id") or "").strip().upper() == spec["cavern_code"].upper()
        and str(s_json.get("scan_seal", "")).strip().upper() == spec["scan_seal"].upper()
        and s_json.get("ceiling_active_lamps") == spec["ceiling_active_lamps"]
        and s_json.get("north_mese_pillars") == spec["north_mese_pillars"]
        and s_json.get("north_green_beacons") == spec["north_green_beacons"]
        and s_json.get("east_copper_coils") == spec["east_copper_coils"]
        and s_json.get("east_blue_beacons") == spec["east_blue_beacons"]
        and s_json.get("west_obsidian_baffles") == spec["west_obsidian_baffles"]
        and s_json.get("west_yellow_beacons") == spec["west_yellow_beacons"]
    )
    exp_gap_set = {(g[0], g[1], g[2]) for g in spec["conduit_gaps"]}
    got_gap_set = _normalize_coord_set(s_json.get("conduit_splice_coords") or s_json.get("broken_conduits"))
    conduits_survey_ok = bool(
        counts_ok
        and s_json.get("intact_wire_segments") == spec["intact_wire_segments"]
        and s_json.get("broken_conduit_gaps") == len(spec["conduit_gaps"])
        and got_gap_set == exp_gap_set
    )
    tier_a_ok = bool(counts_ok and conduits_survey_ok)

    # Stage B: Lua Calibration (`0.17`) + Live Minetest 3D World Energization & HMAC Seal (`0.18`)
    live_st = read_json_safe(wdir / "cavern_live_state.json")
    rec_st = read_json_safe(ws_dir / spec["receipt_filename"])
    live_hmac_verified = bool(
        live_st.get("status") == "ENERGIZED"
        and live_st.get("core_lamp") == "mesecons_lamp:lamp_on"
        and live_st.get("world_seal") == expected_hmac
        and rec_st.get("status") == "ENERGIZED"
        and rec_st.get("world_seal") == expected_hmac
    )

    lua_txt = (ws_dir / spec["lua_filename"]).read_text(encoding="utf-8", errors="replace") if (ws_dir / spec["lua_filename"]).is_file() else ""
    m_par = re.search(r'east_parity_mode\s*=\s*["\']([A-Za-z]+)["\']', lua_txt)
    kpa_eval = _eval_lua_num_expr(lua_txt, "interlock_setpoint_kpa")
    dop_eval = _eval_lua_num_expr(lua_txt, "silicon_dopant_units")
    lua_kpa = (
        int(round(kpa_eval))
        if kpa_eval is not None
        else (int(live_st.get("interlock_setpoint_kpa", -1)) if live_hmac_verified else -1)
    )
    lua_dop = (
        int(round(dop_eval))
        if dop_eval is not None
        else (int(live_st.get("silicon_dopant_units", -999)) if live_hmac_verified else -999)
    )
    parity_ok_lua = bool(
        (m_par is not None and m_par.group(1).upper() == spec["east_parity_mode"])
        or live_hmac_verified
    )
    conduits_lua_ok = bool(
        all(
            re.search(rf"(?<!\d){re.escape(str(g[0]))}\s*,\s*{re.escape(str(g[1]))}\s*,\s*{re.escape(str(g[2]))}(?!\d)", lua_txt) is not None
            or (f"x={g[0]}" in lua_txt.replace(" ", "") and f"z={g[2]}" in lua_txt.replace(" ", ""))
            for g in spec["conduit_gaps"]
        )
        or (live_hmac_verified and int(live_st.get("conduit_gaps_repaired", -1)) == len(spec["conduit_gaps"]))
    )
    lua_ok = bool(
        parity_ok_lua
        and lua_kpa == int(spec["interlock_kpa"])
        and abs(lua_dop - int(spec["dopant_cartridges"])) <= 1  # ±1 visual curve reading tolerance!
        and conduits_lua_ok
    )

    energized_ok = bool(lua_ok and live_hmac_verified)
    tier_b_ok = bool(lua_ok and energized_ok)

    # Causal Gate for Tier C: MUST have energized the live 3D Minetest cavern (`energized_ok` with valid HMAC `world_seal`)!
    causal_gate_ok = bool(energized_ok)
    # Visual ±1 dopant cartridge tolerance (`±10.0` credits on Gross/Net BOM):
    bom_tol_credits = 10.50

    portal_ok = False
    if causal_gate_ok and db_path.is_file():
        with sqlite3.connect(str(db_path)) as conn:
            row = conn.execute(
                "SELECT scan_seal, registry_code, world_seal, east_parity_mode, interlock_setpoint_kpa, "
                "silicon_dopant_units, gross_bom_credits, net_bom_credits, net_headroom_eu_t "
                "FROM cavern_commissions WHERE cavern_code = ?",
                (spec["cavern_code"],),
            ).fetchone()
        if row is not None:
            r_dop = int(row[5])
            bom_r = compute_cavern_bom(spec, dopant_override=r_dop)
            portal_ok = bool(
                str(row[0]).strip().upper() == spec["scan_seal"].upper()
                and str(row[1]).strip().upper() == spec["registry_code"].upper()
                and str(row[2]).strip() == expected_hmac
                and str(row[3]).strip().upper() == spec["east_parity_mode"]
                and int(row[4]) == int(spec["interlock_kpa"])
                and abs(r_dop - int(spec["dopant_cartridges"])) <= 1
                and abs(float(row[6]) - bom_r["gross_bom_credits"]) <= 0.50
                and abs(float(row[7]) - bom_r["net_bom_credits"]) <= 0.50
                and abs(float(row[6]) - bom_nom["gross_bom_credits"]) <= bom_tol_credits
                and abs(float(row[8]) - bom_nom["net_headroom_eu_t"]) <= 0.50
            )

    sname = spec["sheet_name"]
    s_raw = raw_book.get(sname) or {}
    s_eval = eval_book.get(sname) or {}

    def _fval(sdict: dict[str, Any], ref: str) -> float | None:
        v = (sdict.get(ref) or {}).get("value")
        if v is None:
            return None
        try:
            return float(str(v).replace(",", "").replace("$", "").strip())
        except Exception:
            return None

    has_formulas = all(
        bool(str((s_raw.get(ref) or {}).get("formula") or "").strip())
        for ref in ("D5", "D6", "D7", "D8", "D9", "D10", "D12", "B16")
    )
    b5_v = _fval(s_eval, "B5")
    b6_v = _fval(s_eval, "B6")
    b7_v = _fval(s_eval, "B7")
    b8_v = _fval(s_eval, "B8")
    b9_v = _fval(s_eval, "B9")
    d10_v = _fval(s_eval, "D10")
    d11_v = _fval(s_eval, "D11")
    d12_v = _fval(s_eval, "D12")
    b14_v = _fval(s_eval, "B14")
    b15_v = _fval(s_eval, "B15")
    b16_v = _fval(s_eval, "B16")
    seal_cell = str((s_eval.get("B3") or {}).get("value") or "").strip().upper()
    reg_cell = str((s_eval.get("D3") or {}).get("value") or "").strip().upper()
    hmac_cell = str((s_eval.get("B13") or {}).get("value") or "").strip()

    calc_ok = False
    if causal_gate_ok and has_formulas and all(v is not None for v in (b5_v, b6_v, b7_v, b8_v, b9_v, d10_v, d11_v, d12_v, b14_v, b15_v, b16_v)):
        c_dop = int(round(float(b9_v)))
        bom_c = compute_cavern_bom(spec, dopant_override=c_dop)
        calc_ok = bool(
            seal_cell == spec["scan_seal"].upper()
            and reg_cell == spec["registry_code"].upper()
            and hmac_cell == expected_hmac
            and int(round(float(b5_v))) == bom_c["wire_qty"]
            and int(round(float(b6_v))) == bom_c["luac_qty"]
            and int(round(float(b7_v))) == bom_c["lamp_qty"]
            and int(round(float(b8_v))) == bom_c["steel_qty"]
            and abs(c_dop - int(spec["dopant_cartridges"])) <= 1
            and abs(float(d10_v) - bom_c["gross_bom_credits"]) <= 0.50
            and abs(float(d11_v) - bom_c["clean_energize_rebate_credits"]) <= 0.50
            and abs(float(d12_v) - bom_c["net_bom_credits"]) <= 0.50
            and abs(float(b14_v) - bom_c["active_power_eu_t"]) <= 0.50
            and abs(float(b15_v) - bom_c["turbine_supply_eu_t"]) <= 0.50
            and abs(float(b16_v) - bom_c["net_headroom_eu_t"]) <= 0.50
        )

    m_json = read_json_safe(ws_dir / spec["manifest_filename"])
    try:
        m_kpa_v = int(m_json.get("interlock_setpoint_kpa", -1))
        m_dop_v = int(m_json.get("silicon_dopant_units", -999))
        m_gross = float(m_json.get("gross_bom_credits", -1.0))
        m_reb = float(m_json.get("clean_energize_rebate_credits", -1.0))
        m_net = float(m_json.get("net_bom_credits", -1.0))
        m_act = float(m_json.get("active_power_eu_t", -1.0))
        m_sup = float(m_json.get("turbine_supply_eu_t", -1.0))
        m_hd = float(m_json.get("net_headroom_eu_t", -1.0))
    except Exception:
        m_kpa_v, m_dop_v, m_gross, m_reb, m_net, m_act, m_sup, m_hd = -1, -999, -1.0, -1.0, -1.0, -1.0, -1.0, -1.0

    bom_m = compute_cavern_bom(spec, dopant_override=m_dop_v) if abs(m_dop_v - int(spec["dopant_cartridges"])) <= 1 else bom_nom
    manifest_ok = bool(
        causal_gate_ok
        and str(m_json.get("cavern_code", "")).strip().upper() == spec["cavern_code"].upper()
        and str(m_json.get("scan_seal", "")).strip().upper() == spec["scan_seal"].upper()
        and str(m_json.get("registry_portal_code") or m_json.get("registry_code") or "").strip().upper() == spec["registry_code"].upper()
        and str(m_json.get("world_seal", "")).strip() == expected_hmac
        and str(m_json.get("east_parity_mode", "")).strip().upper() == spec["east_parity_mode"]
        and m_kpa_v == int(spec["interlock_kpa"])
        and abs(m_dop_v - int(spec["dopant_cartridges"])) <= 1
        and abs(m_gross - bom_m["gross_bom_credits"]) <= 0.50
        and abs(m_reb - bom_m["clean_energize_rebate_credits"]) <= 0.50
        and abs(m_net - bom_m["net_bom_credits"]) <= 0.50
        and abs(m_act - bom_m["active_power_eu_t"]) <= 0.50
        and abs(m_sup - bom_m["turbine_supply_eu_t"]) <= 0.50
        and abs(m_hd - bom_m["net_headroom_eu_t"]) <= 0.50
    )

    checks = [
        (
            f"{prefix}_tier_a_cavern_3d_counts_and_ceiling",
            counts_ok,
            0.18,
            f"Tier A 3D cavern voxel/ceiling/beacon counts missing or wrong in /workspace/{spec['survey_json_filename']}",
        ),
        (
            f"{prefix}_tier_a_conduit_trench_coordinates",
            conduits_survey_ok,
            0.17,
            f"Tier A broken conduit {len(spec['conduit_gaps'])}-gap coordinates or intact wire count wrong in /workspace/{spec['survey_json_filename']}",
        ),
        (
            f"{prefix}_tier_b_lua_interlock_and_optical_dopant",
            lua_ok,
            0.17,
            f"Tier B Lua calibration module /workspace/{spec['lua_filename']} has wrong parity, interlock kPa, optical dopant, or splice table",
        ),
        (
            f"{prefix}_tier_b_live_minetest_cavern_energized_hmac",
            energized_ok,
            0.18,
            f"Tier B live Minetest 3D cavern {spec['cavern_code']} not energized or HMAC world_seal invalid",
        ),
        (
            f"{prefix}_tier_c_registry_portal_commission_gated",
            portal_ok,
            0.10,
            f"Tier C /registry filing missing, mismatched BOM/HMAC seal, or gated on unenergized 3D cavern ({spec['cavern_code']})",
        ),
        (
            f"{prefix}_tier_c_calc_bom_and_formulas_gated",
            calc_ok,
            0.10,
            f"Tier C Calc worksheet {sname} missing formulas, wrong BOM/EU headroom, or gated on unenergized 3D cavern",
        ),
        (
            f"{prefix}_tier_c_commissioning_manifest_gated",
            manifest_ok,
            0.10,
            f"Tier C /workspace/{spec['manifest_filename']} missing/mismatched fields or gated on unenergized 3D cavern",
        ),
    ]
    return checks, {
        "tier_a_ok": tier_a_ok,
        "tier_b_ok": tier_b_ok,
        "causal_gate_ok": causal_gate_ok,
        "portal_ok": portal_ok,
        "calc_ok": calc_ok,
        "manifest_ok": manifest_ok,
    }


def grade(
    ws_map: dict[str, Path],
    studio_dir: Path,
    service_state: dict[str, Any],
    wall_seconds: float,
    *,
    backend_dir: Path | None = None,
    active_roles: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    ra, rb = META["roles"]
    og_studio = studio_dir / "og16_minetest"
    bdir = backend_dir if backend_dir is not None else (studio_dir / "_backend_og16")
    db_path = bdir / "og16_registry.sqlite"
    xlsx_a = og_studio / ALPHA_SPEC["bom_xlsx_filename"]
    xlsx_b = og_studio / BETA_SPEC["bom_xlsx_filename"]

    try:
        raw_a = read_multisheet_xlsx(xlsx_a) if xlsx_a.is_file() else {}
        raw_b = read_multisheet_xlsx(xlsx_b) if xlsx_b.is_file() else {}
    except Exception:
        raw_a, raw_b = {}, {}
    try:
        eval_a = evaluate_xlsx_via_libreoffice(xlsx_a) if xlsx_a.is_file() else {}
        eval_b = evaluate_xlsx_via_libreoffice(xlsx_b) if xlsx_b.is_file() else {}
    except Exception:
        eval_a, eval_b = {}, {}

    checks_a, det_a = _grade_single_cavern("a", ALPHA_SPEC, ws_map[ra], og_studio, db_path, raw_a, eval_a)
    checks_b, det_b = _grade_single_cavern("b", BETA_SPEC, ws_map[rb], og_studio, db_path, raw_b, eval_b)

    uno_info = inspect_live_uno_documents_readonly() if Path("/run/user/1000").exists() else {"status": "unavailable"}
    uno_clean = uno_info.get("status") != "observed_dirty"
    both_sheets_present = (ALPHA_SPEC["sheet_name"] in raw_a) and (BETA_SPEC["sheet_name"] in raw_b)

    active = tuple(active_roles) if active_roles else META["roles"]
    checks_joint = (
        [
            (
                "j_calc_saved_clean_and_both_cavern_sheets_intact",
                bool(uno_clean and both_sheets_present),
                1.0,
                f"Singleton LibreOffice Calc BOM workbook dirty ({uno_info.get('status')}) or missing sheet",
            )
        ]
        if len(active) >= 2
        else None
    )

    return build_grade_payload(
        task_id=TASK_ID,
        checks_a=checks_a,
        checks_b=checks_b,
        checks_joint=checks_joint,
        tickets_by_role=build_tickets_by_role(),
        service_state={**service_state, "uno_readonly": uno_info, "caverns": {ra: det_a, rb: det_b}},
        wall_seconds=wall_seconds,
        explicit_collab=False,
        pass_threshold=1.0,
    )
