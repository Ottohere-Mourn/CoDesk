# OpenAppInterfaces (`oai`)

**Commercial-Parity Programmatic + Live-GUI Co-Execution Interfaces for Linux Open-Source Desktop Applications**

`open-app-interfaces` (`oai`) provides a clean, standalone, benchmark-agnostic interface and privilege-broker layer for desktop AI agent benchmarks (`OSWorld`, `ParaGUI/CoDesk`, `Freehand`, `OmniAct`, and custom X11/Wayland evaluation harnesses).

## Why `open-app-interfaces` Exists

In real-world engineering, design, and enterprise workflows, humans and agents combine **official programmatic automation** (SDKs, macros, headless batch CLIs) with **interactive GUI visual inspection and manipulation**.

On Linux desktop benchmarks, however, open-source software stores native projects in transparent plaintext or ZIP+XML files (`.kicad_pcb` S-expressions, `.sla`/`.svg`/`.tmx`/`.mlt`/`.ui` XML, `.tscn` INI, `.sfd` ASCII, `.FCStd`/`.ods`/`.odt` ZIP+XML) without mandatory OS file locking. Naive benchmarks face a false dilemma:

1. **Unrestricted Raw Filesystem (`open_cli`)**: Coding models bypass the application completely with 15 lines of Python regex/XML string replacement—achieving `0` GUI interactions, creating invalid internal caches, or causing silent memory-vs-disk split-brain behind an already-open GUI window.
2. **Total CLI Lockdown (`:ro` / `0700` bans)**: Models are forced to click hundreds of spreadsheet cells or manually type coordinates by mouse, breaking legitimate automation (`openpyxl`-style table computation, `pcbnew` batch placement, user font installation, `~/Downloads` handoff).

`open-app-interfaces` resolves this from first principles by aligning every Linux open-source application with **its closest commercial closed-source counterpart's real file-format & SDK boundary**:

- **`OPAQUE_ENGINE_MANAGED`** (SolidWorks `.sldprt`, Altium `.PcbDoc`, InDesign `.indd`, Photoshop `.psd`, Maya `.mb`, Glyphs `.glyphs` parity): Raw project files are owned by the desktop/engine user (`0600`) so raw regex/XML tampering from untrusted bash is blocked at the OS level, while curated domain operations execute through the **real open-source application engine** (`freecadcmd`, `pcbnew`, `blender -b`, `fontforge`, `inkscape`, `scribus`, `PyQGIS`, `PyQt5.uic`, `gimp -i -b`, `melt`, `pymol`) via `oai-brokerd`.
- **`OPEN_CONTAINER_WITH_LIVE_LOCK`** (Microsoft Excel / Word / PowerPoint OOXML + Windows `ERROR_SHARING_VIOLATION` parity): Batch read/write and formula recalculation are open when the document is closed, while attempting to clobber a document currently open in a live `:99` GUI window returns `LOCKED_BY_LIVE_GUI` unless synchronized or reloaded cleanly.
- **`SHARED_USER_ENVIRONMENT`** (Windows/macOS non-admin user profile parity): Bridges `~/Downloads`, user font installation (`~/.local/share/fonts` + `fc-cache`), user plugins/macros, and crashed-app relaunch across CLI and GUI while keeping `/usr` binaries read-only and X11/HttpOnly browser credentials isolated.

## Quick Start

```bash
pip install -e .

# List all registered open-source software adapters & commercial counterparts
oai catalog

# Start the desktop-side engine broker (runs as Desktop UID 1000 with X11 visibility)
oai-brokerd --socket /run/oai/broker.sock --display :99

# Invoke from Agent CLI (UID 2000) or expose directly as an MCP server
export OAI_BROKER_SOCK=/run/oai/broker.sock
oai call office calc_inspect --params '{"path": "/srv/studio_project/Model.xlsx"}'
oai-mcp --socket /run/oai/broker.sock
```

## Documentation & Empirical Verification

See [`docs/OPEN_APP_INTERFACES_DESIGN_AND_VERIFICATION_ZH.md`](docs/OPEN_APP_INTERFACES_DESIGN_AND_VERIFICATION_ZH.md) for the complete commercial-vs-open-source comparison matrix, security & concurrency design, and live container + X11 `:99` verification results across all software stacks.
