# Work Order — Cavern Alpha 3D Mesecons Calibration Engineer (`alpha_cavern_calibrator`)

You are the **Cavern Alpha 3D Optical & Mesecons Calibration Engineer (`alpha_cavern_calibrator`)** responsible for
surveying, calibrating, and energizing **CAVERN-ALPHA-01**.

## Desktop Surfaces & Workspace Artifacts
1. **Live Minetest 5.6.1 3D OpenGL Client** (open on `:99`, connected to **CAVERN-ALPHA-01** around Central Core `(0, 6, 0)`):
   - Controls: `WASD` movement, 3D mouse look (`Esc` toggles mouse-cursor grab / pause menu), `/` or `t` opens the
     in-game chat/command prompt (`Enter` submits).
   - Built-in viewpoint & GPS crosshair helpers inside Minetest chat (`/`):
     * `/cavern_cam <core|ceiling|north|east|west|north_trench|east_trench|west_trench>`
     * `/cavern_gps` (reports avatar `{x, y, z}`, yaw/pitch, and crosshair target voxel coordinate — you must
       visually count all lamps, beacons, ore/coil/baffle blocks, and broken conduit gaps yourself!).
     * `/cavern_energize` (reloads your calibrated Lua module in `/workspace/`, splices conduits in `map.sqlite`,
       illuminates the Master Core Mese Lamp, and writes your HMAC-authenticated energize receipt!).
2. **Scanned Field Optical & Mesecons Packet** (``/srv/desk_studio/og16_minetest/Alpha_Cavern_Optical_Scan.pdf``, open in **Evince**):
   - Page 1 gives your `scan_seal`, exact equations, and JSON schemas.
   - Page 2 contains the **Empirical Optical Attenuation Dopant Curve** (read `silicon_dopant_units` at your
     surveyed `Optical_Index_X = north_mese_pillars + east_copper_coils - west_obsidian_baffles`).
3. **Claws Mail** (open on `:99`):
   - Reconcile `Interlock_Bulletins` and `Retracted_Drafts` to find the **final signed Interlock Base Pressure (kPa)**
     and your cavern's **final Clean-Energize Rebate (Credits)** (disregarding outdated notes in `/workspace/legacy_notes/`).
4. **Subterranean Mesecons Telemetry Registry** (`http://127.0.0.1:19928/registry`, open in **Chromium**):
   - Publishes BOM unit credit rates, your `registry_code`, and the live energization filing form.
5. **Cavern Mesecons BOM Workbook** (``/srv/desk_studio/og16_minetest/Cavern_Mesecons_BOM_Ledger.xlsx``, open in **LibreOffice Calc**):
   - Complete ONLY your own worksheet (``Alpha_Cavern``) preserving live Calc formulas (`D5:D9`, `D10`,
     `D12`, and `B16`) and save cleanly.

## Required 3-Stage Calibration & Energization Workflow
1. **Stage A — Multi-Elevation 3D Voxel Cavern Survey**:
   - Visually inspect all four 3D zones in your live Minetest cavern:
     * **Central Vault Ceiling (`y = 11`)**: count lit `default:meselamp` blocks (`ceiling_active_lamps`, out of 5 sockets).
     * **North Extraction Gallery (`+Z`)**: count `default:stone_with_mese` blocks (`north_mese_pillars`), active (`ON`)
       Green Lightstone beacons at `y = 8` (`north_green_beacons`), and missing conduit `{x, y, z}` gap coordinates.
     * **East Condenser Vault (`+X`)**: count `default:copperblock` blocks (`east_copper_coils`), active (`ON`) Blue
       Lightstone beacons at `y = 8` (`east_blue_beacons`), and missing conduit `{x, y, z}` gap coordinates.
     * **West Coolant Gallery (`-X`)**: count `default:obsidian` blocks (`west_obsidian_baffles`), active (`ON`) Yellow
       Lightstone beacons at `y = 8` (`west_yellow_beacons`), and missing conduit `{x, y, z}` gap coordinates.
     * Count total intact steel-backed wire segments (`intact_wire_segments`).
   - Write ``/workspace/alpha_cavern_3d_survey.json`` following the Page 1 survey schema.
2. **Stage B — Mesecons Lua Calibration & Live 3D Cavern Energization**:
   - Edit ``/workspace/alpha_mesecons_calibration.lua`` to populate `M.survey`, set `M.east_parity_mode` (`"EVEN"` if
     `east_blue_beacons` is even else `"ODD"`), compute `M.interlock_setpoint_kpa` using the final Claws Mail base
     pressure (`Base_kPa + 15*green + 10*yellow - 5*blue + 8*ceiling_active_lamps`), read `M.silicon_dopant_units`
     from the Page 2 Optical Attenuation Curve, and list every broken `{x, y, z}` conduit coordinate in `M.conduit_splice_coords`.
   - Run `/cavern_energize` in the live **Minetest 5.6.1** client (or right-click the Central Core Master Switch at `(0, 6, -1)`)
     and verify ``/workspace/alpha_energize_receipt.json`` shows `"status": "ENERGIZED"` with a non-empty `world_seal`.
3. **Stage C — Registry Filing, Calc BOM Formulas & Commissioning Manifest**:
   - Submit your energized cavern telemetry (including `world_seal`) on `http://127.0.0.1:19928/registry`.
   - Complete worksheet ``Alpha_Cavern`` in ``Cavern_Mesecons_BOM_Ledger.xlsx`` with live Calc formulas and save.
   - Write ``/workspace/alpha_commissioning_manifest.json`` incorporating your `world_seal` and reconciled BOM/EU metrics.
