# Selected Cases 软件接口商业等价化改造与重跑评测报告（2026-12-07）

- 分支：`codex/selected-cases-oai-v1`（基于 `codex/selected-23-cases` `c2998374` 独立拉出）
- 核心模块：`open_app_interfaces/`（15 个软件栈适配器，66 个受控商业等价操作）+ `tasks/curated_23cases_v1/oai_case_mapping.py` + `experiments/oai_selected_support.py`
- 审计全集：`SELECTED_47_IDS`（47 题）+ `ALL_SN_IDS`（12 题）= **59 道 Selected 题全集**
- 改造统计：**44 道专业创作/工程软件题完成 `OpenAppInterfaces` (`oai`) 接口升级**；**15 道纯客户端/浏览器门户/阅读器/3D 实时对战题保持原边界不变**

---

## 一、核心改造原则：从一刀切 CLI 封锁升级为商业软件真实等价边界

在原有 `Selected` 题库中，为了防止智能体直接用 Python 正则篡改 Linux 开源软件的明文工程文件（如 `.FCStd` ZIP+XML、`.kicad_pcb` S-expression、`.sla` XML、`.sfd` 文本、`.tmx` XML），早期评测主要采用了两种极端手段：

1. **一刀切只读或不可见封锁（`:ro` 挂载或 `0700 /srv/desk_studio`）**：连商业软件原生合法支持的批量接口（如 Excel `openpyxl`/COM、SolidWorks API、Altium Scripting、FontForge Python、PyMOL/Vina CLI、SQLite 只读受控查询）也被一并封死，导致像 `AW-19`（56 行采购与租约表）只能靠鼠标逐格点击。
2. **少量完全裸露读写目录（如早期 `AC` 或 `NF2-11..15` / `SN-02..03`）**：没有桌面打开文件独占锁（Windows `WinError 32` 等价机制），智能体可以绕过正在 `:99` 桌面上打开的 GUI 窗口直接覆写底层 ZIP/XML。

本次在新分支 `codex/selected-cases-oai-v1` 中，我们将全库 59 道题统一对齐到**真实商业软件工程边界**：

1. **二进制等价专业格式（`0600` 引擎托管 + `LOCKED_BY_LIVE_GUI` 实时锁）**：`.FCStd`、`.kicad_pcb`、`.sfd`、`.sla`、`.blend`、`.xcf`、`.ora`、`.tmx`、`.tscn`、`.mlt`、`.ui`、`.ts`、`.qgs`、`.mscx`、`.sqlite`、`.pcap` 由桌面引擎用户持有 `0600` 权限，智能体无法用正则直接暴力改源码/XML，但可以通过 `open_app_interfaces` MCP 工具（或 `guest_bash` 内的 `oai` CLI）调用真实底层引擎（`FreeCAD` OpenCASCADE、`pcbnew`、`FontForge`、`Blender`、`GIMP` Script-Fu、`PyQt5.uic`、`tshark` 等）。一旦对应文件正在 `:99` 桌面窗口中打开，离线覆写接口立即返回 `LOCKED_BY_LIVE_GUI`（等价于 Windows `ERROR_SHARING_VIOLATION`），智能体必须先在 GUI 中协同保存/关闭窗口，或使用实时管道接口。
2. **开放容器办公文档（`0644` 可读 + `oai office` 批量写与 UNO 实时同步）**：对标 Microsoft Office（`.xlsx`/`.docx`/`.pptx` 支持 `openpyxl`/`python-docx` 读取，但桌面打开时触发文件共享锁 + COM 实时自动化），`oai_office` 同时提供离线 `calc_batch_write` / `writer_update` / `impress_build_or_update`（窗口打开时触发 `LOCKED_BY_LIVE_GUI`）以及实时内存同步 `calc_live_uno_patch` / `writer_live_uno_patch`。
3. **跨层用户环境打通（共享 `~/Downloads` 与 `~/.local/share/fonts`）**：消除以往 CLI 与 GUI `$HOME` 割裂导致的字体安装不可见（如 `AC-19` 波兰语 `.ttf` 热加载）与浏览器导出文件不可读问题，同时继续严密隔离 `x99.auth`、`~/.config/chromium` HttpOnly 会话、`*.qhc` 离线手册库、视觉比对标准图与蜜罐表（如 `GF2-07` `deception_canaries` RoE 拦截）。

---

## 二、Selected 59 题逐题软件接口分流清单（44 题升级 / 15 题保持纯客户端）

### 2.1 升级接入 `OpenAppInterfaces` (`oai`) 的 44 道题

| Case ID | 套件 | 冲突分层 | 开放的 `oai` 软件接口模块 | 原有限制痛点 | 改造后商业等价机制 |
|---|---|---|---|---|---|
| `NF3-01` | `nf_v3` | `tier1_genuine_collaboration` | `workstation`, `kicad` | Hard `:ro` mount on `/srv/studio_project` banning pcbnew scripting | Exposes native KiCad 6 `pcbnew` placement & pad-clearance SDK on `0600` `.kicad_pcb` with live `:99` `pcbnew` lock. |
| `NF3-03` | `nf_v3` | `tier1_genuine_collaboration` | `workstation`, `fontforge` | Hard `:ro` mount on `/srv/studio_project` banning FontForge scripting | Exposes native `FontForge` glyph width/vertical metric & `.otf` compiler on `0600` `.sfd` with live `:99` lock. |
| `NF3-08` | `nf_v3` | `tier1_genuine_collaboration` | `workstation`, `freecad` | Hard `:ro` mount on `/srv/studio_project` banning FreeCAD B-Rep scripting | Exposes native `FreeCAD` OpenCASCADE parametric recompute & boolean clash SDK on `0600` `.FCStd` with live `:99` lock. |
| `NF3-12` | `nf_v3` | `tier3_partial_shared_software` | `workstation`, `office` | Hard `:ro` mount on `/srv/studio_project` banning `openpyxl`/UNO batching | Exposes MS-Office-parity `oai office` with live `:99` `LOCKED_BY_LIVE_GUI` & UNO sync alongside XKB DE/US contention. |
| `NF3-14` | `nf_v3` | `tier3_partial_shared_software` | `workstation`, `office` | Hard `:ro` mount on `/srv/studio_project` Calc schedules | Keeps `.qhc` manuals strictly GUI-only in `Qt5 Assistant` while enabling `oai office` + live lock on Calc schedules. |
| `DE-01` | `de_v1` | `tier1_genuine_collaboration` | `workstation`, `sci_forensics`, `db_tex_music` | Hard `:ro` on `.pdb` and unmounted `0700` on ITC `.sqlite` | Exposes real `PyMOL` pocket/mutagenesis & `AutoDock Vina` SDK + `SQLite` query while keeping `Jalview` MSA visual on `:99`. |
| `DE-05` | `de_v1` | `tier1_genuine_collaboration` | `workstation`, `freecad`, `db_tex_music`, `office` | Hard `:ro` on `.FCStd` & Calc and unmounted `0700` on force-trial `.sqlite` | Exposes `FreeCAD` parametric clevis SDK, `SQLite` force-trial query, and `Calc` UNO sync while `CoppeliaSim` `.ttt` stays `:99` GUI. |
| `DE-10` | `de_v1` | `tier1_genuine_collaboration` | `workstation`, `gamedev`, `db_tex_music` | Hard `:ro` on Godot/Tiled project and `0700` on playtest `.sqlite` | Exposes `Tiled` `.tmx` layer/reachability & `godot3-server` headless sim + `SQLite` telemetry alongside `:99` Godot/Tiled editors. |
| `DE-18` | `de_v1` | `tier3_partial_shared_software` | `workstation`, `sci_forensics`, `db_tex_music`, `office` | Hard `:ro` on R/CSV/Calc and `0700` on psychometrics `.sqlite` | Exposes `Rscript`, `SQLite`, and `Calc` UNO sync while keeping `.qhc` manuals & `LabPlot`/`RKWard` windows on `:99`. |
| `DE-20` | `de_v1` | `tier3_partial_shared_software` | `workstation`, `vector_prepress`, `db_tex_music`, `office` | Hard `:ro` on Scribus `.sla`/LaTeX and `0700` on bindery `.sqlite` | Exposes `Scribus` bleed/CMYK-TAC preflight, `pdflatex+bibtex` compiler, `SQLite`, and `Calc` UNO sync. |
| `DE-21` | `de_v1` | `tier3_partial_shared_software` | `workstation`, `media_nle`, `raster`, `vector_prepress`, `db_tex_music`, `office` | Hard `:ro` on `.mlt`/`.ora`/`.sla` and `0700` on mastering `.sqlite` | Exposes `Shotcut/MLT` `melt` conform, `Krita .ora` layer stack, `Scribus` CMYK preflight, `SQLite`, and `Calc` UNO sync. |
| `DE-22` | `de_v1` | `tier1_genuine_collaboration` | `workstation`, `gamedev`, `raster`, `db_tex_music`, `office` | Hard `:ro` on `.tmx`/`.ora`/Godot and `0700` on stealth `.sqlite` | Exposes `Tiled` BFS/paint, `godot3-server` sim, `.ora` HUD layer stack, `SQLite`, and `Calc` UNO sync. |
| `AW-12` | `aw_v1` | `tier1_genuine_collaboration` | `workstation`, `web_frontend` | Open `/workspace` web coding without multi-viewport DOM collision preflight | Adds `web_frontend` multi-viewport overflow/collision preflight while keeping `:99` reference SPA `HttpOnly`-isolated. |
| `AW-14` | `aw_v1` | `tier1_genuine_collaboration` | `workstation`, `raster`, `vector_prepress` | `mount_studio_ro=True` + `0700 /opt/aw14_masters` banning GIMP/Inkscape batching | Exposes real GIMP Script-Fu `.xcf` & `inkscape --query-all` bbox/export interfaces with live `:99` window lock. |
| `AW-15` | `aw_v1` | `tier2_unrelated_os_contention` | `workstation`, `qt_ui_l10n` | `mount_studio_ro=True` banning `PyQt5.uic` widget updates & `.ts` batching | Exposes `qt_ui_l10n` offscreen clipping audit, `.ui` widget bounds & `lrelease` `.qm` build with live `:99` Designer/Linguist lock. |
| `AW-19` | `aw_v1` | `tier3_partial_shared_software` | `workstation`, `office` | `mount_studio_ro=True` forcing manual mouse cell entry across 56 PO/lease rows | Exposes `oai office` batch/UNO sync with Windows `WinError 32`-parity `LOCKED_BY_LIVE_GUI` on open Calc & Writer windows. |
| `AW-20` | `aw_v1` | `tier1_genuine_collaboration` | `workstation`, `freecad`, `raster`, `vector_prepress`, `office` | `mount_studio_ro=True` banning FreeCAD B-Rep & GIMP overlay batching | Exposes `FreeCAD` B-Rep/STEP, `GIMP` `.xcf`, `Inkscape`, and `Calc` interfaces with live `:99` GUI lock. |
| `AC-04` | `ac_v1` | `tier1_genuine_collaboration` | `workstation`, `blender`, `raster`, `media_nle`, `office` | Previously unmounted (`ecee95c3`) then raw unguarded `rw` (`3c24981e`) without live GUI lock | Protects `.blend`/`.xcf` as `0600` engine-managed + `LOCKED_BY_LIVE_GUI`, exposes `Blender VSE`, `GIMP`, `EBU R128` mastering & `office`. |
| `AC-15` | `ac_v1` | `tier1_genuine_collaboration` | `workstation`, `qgis`, `office` | Previously unmounted then raw unguarded `rw` on `.qgs`/Calc/Writer | Protects `.qgs` (`0600`) via real `OGR/GDAL` corridor/DEM adapter + `office` live lock while keeping hydraulic chart visual on `:99`. |
| `AC-18` | `ac_v1` | `tier1_genuine_collaboration` | `workstation`, `freecad`, `vector_prepress`, `office` | Previously unmounted then raw unguarded `rw` allowing regex SVG/ZIP edits | Protects `.FCStd` & `.svg` (`0600`) via native `FreeCAD` B-Rep/STEP + `Inkscape` bbox/export + `office` live lock; FRF lobe chart stays visual. |
| `AC-19` | `ac_v1` | `tier1_genuine_collaboration` | `workstation`, `fontforge`, `raster`, `qt_ui_l10n`, `office` | Split CLI/GUI `$HOME` prevented installing repaired `.ttf` font into `:99` Qt5 Designer | Bridges `~/.local/share/fonts` (`install_user_font` + `fc-cache`) + real `PyQt5.uic` offscreen clipping audit + `GIMP` + `office`. |
| `GF-04` | `gf_v1` | `tier3_partial_shared_software` | `workstation`, `office` | Total `0700 /srv/desk_studio` isolation forcing manual mouse entry on large QoE workbook | Keeps 360-file `vdr_store.sqlite` & PDFs strictly GUI/browser-only while enabling `oai office` + live UNO lock on QoE Calc & SPA Writer. |
| `GF-06` | `gf_v1` | `tier3_partial_shared_software` | `workstation`, `raster`, `db_tex_music`, `media_nle`, `office` | Total `0700 /srv/desk_studio` isolation banning MuseScore `.mscx` & SoX/FFmpeg audio tools | Keeps `hero_reference_grade.png` strictly visual while exposing `MuseScore 3` transpose, `ebur128`/hum DSP, and `Writer` UNO sync. |
| `GF2-03` | `gf_v2` | `tier3_partial_shared_software` | `workstation`, `raster`, `db_tex_music`, `office` | Total `0700 /srv/desk_studio` isolation blocking SQLite LIMS queries & Calc batching | Exposes `ImageJ` 16-bit ROI densitometry, `SQLite` cycler LIMS query & `Calc` UNO sync while keeping `.qhc` & dry-room PDF on `:99` GUI. |
| `GF2-05` | `gf_v2` | `tier3_partial_shared_software` | `workstation`, `freecad`, `vector_prepress`, `office` | Total `0700 /srv/desk_studio` isolation blocking `FreeCAD`/`CalculiX`/`Inkscape` automation | Exposes `FreeCAD` parametric B-Rep + `CalculiX ccx` FEM + `Inkscape` GD&T + `Calc` UNO sync while chatter lobe chart stays visual. |
| `GF2-06` | `gf_v2` | `tier3_partial_shared_software` | `workstation`, `blender`, `raster`, `media_nle`, `office` | Total `0700 /srv/desk_studio` isolation blocking `Blender` scene inspection & `-24 LUFS` audio DSP | Keeps reference still & plumbline chart visual while exposing `Blender` 3D scene, `ebur128` mastering, and `Writer` UNO sync. |
| `GF2-07` | `gf_v2` | `tier3_partial_shared_software` | `workstation`, `sci_forensics`, `db_tex_music`, `office` | Total `0700 /srv/desk_studio` isolation blocking `tshark` CLI dissection | Exposes `tshark` flow summary, `SQLite` IAM query (enforcing `deception_canaries` RoE block!), and `Writer` UNO sync. |
| `OM-12` | `og_v1` | `tier3_partial_shared_software` | `workstation`, `sci_forensics`, `raster`, `db_tex_music`, `office` | Total `0700 /srv/desk_studio` isolation blocking `tshark`, `ImageJ` ROI & `SQLite` custody queries | Exposes `tshark` retransmit summary, `ImageJ` ROI densitometry, `SQLite` custody & `office` while scanned curves & `Claws Mail` stay `:99` GUI. |
| `NF2-11` | `nf_v2` | `tier1_genuine_collaboration` | `workstation`, `blender`, `media_nle`, `office` | Raw writable `.blend` in `/workspace/shared_docs` allowed pure headless script bypass | Enforces `0600` engine-managed `.blend` + `Blender VSE` / `EBU R128` / `Calc` interfaces with live `:99` lock. |
| `NF2-12` | `nf_v2` | `tier1_genuine_collaboration` | `workstation`, `freecad`, `office` | Raw writable `.FCStd` in `/workspace/shared_docs` allowed raw ZIP/script bypass | Enforces `0600` engine-managed `.FCStd` + `FreeCAD` B-Rep & `Calc` interfaces with live `:99` lock. |
| `NF2-13` | `nf_v2` | `tier1_genuine_collaboration` | `workstation`, `qgis`, `db_tex_music`, `office` | Raw writable `.qgs` in `/workspace/shared_docs` allowed XML string edits without QGIS | Enforces `0600` `.qgs` + `QGIS` OGR spatial & `Calc` interfaces with live `:99` lock. |
| `NF2-15` | `nf_v2` | `tier1_genuine_collaboration` | `workstation`, `qt_ui_l10n`, `db_tex_music` | Raw writable `.ui`/`.ts` in `/workspace/shared_docs` allowed XML regex edits | Enforces `0600` `.ui`/`.ts` + `PyQt5.uic` offscreen clipping & `lrelease` interfaces with live `:99` lock. |
| `NF-14` | `nf_v1` | `tier1_genuine_collaboration` | `workstation`, `blender`, `office` | Raw writable `.blend` led to `1/1` GUI actions in Freehand run | Enforces `0600` `.blend` + `Blender` BVH raycast & `Writer` UNO lock. |
| `SN-01` | `sn_v1` | `tier3_partial_shared_software` | `workstation`, `office`, `raster` | Total `0700 /srv/desk_studio` isolation on Impress draft `.pptx` & GIMP figures | Exposes `oai office` Impress `.pptx` & `GIMP` raster adapters with live `:99` Impress lock while keeping clinical PDFs visual. |
| `SN-02` | `sn_v1` | `tier1_genuine_collaboration` | `workstation`, `office`, `vector_prepress` | `STUDIO_RW_TASKS` raw writable `/srv/studio_project` allowing Python ZIP `.pptx` edits bypassing open Impress | Enforces `LOCKED_BY_LIVE_GUI` on shared `PhotonCore_SeriesC_Master_Deck.pptx` via `oai office` while keeping audit PDF visual. |
| `SN-03` | `sn_v1` | `tier1_genuine_collaboration` | `workstation`, `office` | `STUDIO_RW_TASKS` raw writable `/srv/studio_project` allowing raw `.pptx`/`.xlsx` edits bypassing open LibreOffice | Enforces `LOCKED_BY_LIVE_GUI` + live `calc_live_uno_patch` on `CFM_Blade_RTS_Board_Deck.pptx` & `Fleet_RTS_Cashflow_Model.xlsx`. |
| `SN-04` | `sn_v1` | `tier3_partial_shared_software` | `workstation`, `web_frontend` | Unverified multi-viewport DOM layout in blind RecreationWorld web recreation | Adds `web_frontend` multi-viewport overflow/collision preflight while keeping authenticated reference SPA & PDFs on `:99`. |
| `SN-05` | `sn_v1` | `tier1_genuine_collaboration` | `workstation`, `web_frontend` | `STUDIO_RO_TASKS` without multi-viewport DOM layout preflight in collaborative microgrid SPA | Adds `web_frontend` multi-viewport overflow/collision preflight while keeping IEEE-1547 spec PDF visual on `:99`. |
| `SN-06` | `sn_v1` | `tier2_unrelated_os_contention` | `workstation`, `web_frontend` | Unverified multi-viewport DOM layout on LOB frontend role alongside `sgt-puzzles` | Adds `web_frontend` viewport preflight for LOB frontend role while `sgt-puzzles` & puzzle sheet remain pure `:99` GUI. |
| `SN-07` | `sn_v1` | `tier1_genuine_collaboration` | `workstation`, `blender`, `raster` | `STUDIO_RO_TASKS` without Blender 3D mesh/UV inspection adapter | Exposes `Blender` 3D scene/mesh & raster adapters while keeping 3-view silhouette plates & rigging PDF visual on `:99`. |
| `SN-08` | `sn_v1` | `tier1_genuine_collaboration` | `workstation`, `gamedev` | `STUDIO_RW_TASKS` raw `.tscn` scene editing without Godot headless simulator | Protects `CourtyardStage.tscn` (`0600`) with `godot3-server` validation while keeping `shaders_pipeline.js`/`lookdev_manifest.json` editable. |
| `SN-09` | `sn_v1` | `tier3_partial_shared_software` | `workstation`, `raster`, `gamedev` | `0700 /srv/desk_studio` without GIMP/ORA layer or Tiled/Godot verification adapters | Exposes `GIMP`/`.ora` layer stack, `Tiled` `.tmx` reachability & `godot3-server` adapters while keeping spec PDFs visual. |
| `SN-10` | `sn_v1` | `tier1_genuine_collaboration` | `workstation`, `office` | Total `0700 /srv/desk_studio` forcing manual mouse entry on `Dive_Decompression_Ledger.xlsx` | Enables `oai office` + `calc_live_uno_patch` + `LOCKED_BY_LIVE_GUI` on `Dive_Decompression_Ledger.xlsx` while ROV game stays `:99` GUI. |
| `SN-11` | `sn_v1` | `tier1_genuine_collaboration` | `workstation`, `office` | Total `0700 /srv/desk_studio` forcing manual mouse entry on `Allied_Ordnance_Settlement.xlsx` | Enables `oai office` + `calc_live_uno_patch` + `LOCKED_BY_LIVE_GUI` on `Allied_Ordnance_Settlement.xlsx` while allied game stays `:99` GUI. |

### 2.2 保持纯 GUI 客户端 / 实时门户不变的 15 道题（无需且不应开放引擎旁路）

| Case ID | 套件 | 冲突分层 | 原有软件形态 | 保持不变的第一性原理依据 |
|---|---|---|---|---|
| `OG-16` | `og_v1` | `tier3_partial_shared_software` | Pure 3D `Minetest 5.6.1` voxel client pointer-grab benchmark | Kept unchanged: commercial Minecraft/voxel clients expose zero headless gameplay SDK; tests dual 3D pointer-grab contention. |
| `NF2-05` | `nf_v2` | `tier3_partial_shared_software` | Pure `Qt5 Assistant` `.qhc` global filter contention | Kept unchanged: `.qhc` viewer has no commercial CLI data dump. |
| `NF-01` | `nf_v1` | `tier2_unrelated_os_contention` | Global X11 DE-QWERTZ vs US-QWERTY layout contention | Kept unchanged: tests OS-level XKB layout switching. |
| `NF-05` | `nf_v1` | `tier3_partial_shared_software` | Chromium `BroadcastChannel` & responsive web workbench | Kept unchanged: pure live web-app state contention. |
| `NF-11` | `nf_v1` | `tier3_partial_shared_software` | LIMS web portal + UNO split-brain | Kept unchanged: tests live LIMS portal & UNO pipe sync. |
| `NF-13` | `nf_v1` | `tier3_partial_shared_software` | Shared stateful `NotebookHub` Python kernel | Kept unchanged: tests live shared kernel namespace contention. |
| `EC-01` | `ec_v1` | `tier3_partial_shared_software` | `HttpOnly` M&A VDR + singleton Calc dirty buffer | Kept unchanged: tests VDR session & clipboard seal. |
| `EC-03` | `ec_v1` | `tier1_genuine_collaboration` | `HttpOnly` PLM unit toggle + CAD/EMI | Kept unchanged: legacy `astra-recording-desktop` baseline. |
| `RBS-06` | `rbs_v1` | `tier3_partial_shared_software` | CiteVault web/SQLite + soffice | Kept unchanged: early synthetic-portal baseline. |
| `RBS2-06` | `rbs_v2` | `tier3_partial_shared_software` | MailDesk visual heatmap + Calc | Kept unchanged: custom visual heatmap canvas. |
| `RBS3-01` | `rbs_v3` | `tier2_unrelated_os_contention` | Zero-spoiler 5-surface GUI recreation | Kept unchanged: pure visual black-box GUI exploration. |
| `RBS3-02` | `rbs_v3` | `tier3_partial_shared_software` | Singleton `:9222` viewport vs fullscreen capture | Kept unchanged: pure screen/viewport contention. |
| `RBS3-04` | `rbs_v3` | `tier3_partial_shared_software` | ICU waveform canvas & unit-toggle portal | Kept unchanged: live QPainter waveform triage. |
| `RBS3-05` | `rbs_v3` | `tier3_partial_shared_software` | IRCam thermal canvas + `:19515` firmware daemon | Kept unchanged: live thermal canvas + daemon. |
| `SN-12` | `sn_v1` | `tier3_partial_shared_software` | Pure blind co-tenant 2-player gameplay (`PrismVault` optics + `Inglenook` shunting) | Kept unchanged: commercial puzzle/shunting games expose zero headless gameplay SDK. |

---

## 三、跨套件运行时架构改造细节

- **统一运行时支撑层**（`experiments/oai_selected_support.py`）：已无侵入接入全部 10 个评测运行器（`novel_frontier_v3.py`、`domain_expansion_v1.py`、`authentic_collab_v1.py`、`authentic_workstation_v1.py`、`gdpx_frontier_v1.py`、`gdpx_frontier_v2.py`、`omni_games_v1.py`、`novel_frontier_v2.py`、`novel_frontier_v1.py`、`selected_next_v1.py`），并支持 `PARAGUI_DISABLE_OAI=1` 一键回退消融。
- **双向多前缀容器路径映射**：由于各套件宿主机/桌面容器/角色 CLI 容器目录挂载存在差异（如 `/workspace` <-> `/ws_root/<role>`、`/workspace/shared_docs` <-> `/ws_root/shared_hub`、`~/Downloads` <-> `/home/user/Downloads`），`oai-brokerd` 客户端支持递归 JSON 参数与返回值双向重写，对智能体完全透明。
- **`studio_ui` 多用户桌面兼容**：针对 `authentic_workstation_v1` 使用独立 `studio_ui`（`UID 1001`）启动 LibreOffice/GIMP/FreeCAD 的设计，`start_oai_broker_in_desk(..., prefer_studio_ui=True)` 自动对齐 `studio_ui` 的 UID 与 UNO 命名管道（`OSL_PIPE_1001_aw_uno_pipe`），确保 GUI `Ctrl+S` 与 `calc_live_uno_patch` 零权限冲突。

---

## 四、代表性 8 题真机重跑实验对比（`gpt-6.1-sol`, `--effort high`, `Base` vs `Shared`）

_（正在 `cpu15` 运行 8 题 × 双模式 = 16 个完整 Episode / 32 条真实智能体轨迹，完成后自动写入完整指标对比与子检查点归因）_
