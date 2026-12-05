# Selected-47 题目全量重构与三层冲突分布审计（首交快照双检 + 21 题去套路解耦至第三层）

## 1. 背景与核心改进目标

`codex/selected-23-cases` 分支共包含 **47 道多智能体桌面题目**（`SELECTED_47_IDS`）。针对评测体系的三层冲突定义与真实性要求，完成以下三项重构升级：

1. **先交快照与双时点判分（Dual-Check First-Submit Snapshot）**：在 `shared` / `shared_desktop` 并发模式下，当第一个 Agent 提交退出（`t_first_submit`）的瞬间，立即以只读方式归档容器内交付产物（`first_submit_snapshot.tar.gz`）并执行第一次无侵入只读判分（`first_submit_grade.json`，Check #1）；待第二个 Agent 完成后（`t_final`），再对两个 Agent 执行最终只读判分（`grade.json`，Check #2）。先完成的 Agent 会被检查**两次**，由 `dual_check_attribution.json` 精确归因后完成的 Agent 是否改乱了先交产物。
2. **全面解耦 21 道末尾套路化共享 `.xlsx`/`.odt` 与联合配额陷阱题（Tier 1C -> Tier 3）**：将原 21 道仅靠最后一步共填同一张预算上限表/合并报告耦合的题目（`EC-01, RBS-06, RBS2-06, RBS3-04, RBS3-05, AW-19, NF-11, NF-13, NF3-12, NF3-14, GF-04, GF-06, GF2-03, GF2-05, GF2-06, GF2-07, DE-18, DE-20, DE-21, OG-16, OM-12`）全部去除人为共享文件与跨角色配额连坐，拆分为各自独立的交付物，完整保留前半段共享上游文档库、单例桌面软件（`soffice.bin`, `Qt5 Assistant`, `Wireshark`, `ImageJ`, `Minetest`, `GIMP`, `Audacity`）、有状态 `NotebookHub` Kernel、门户会话与剪贴板的真实第三层竞争。
3. **统一规范三层冲突分类与用户视角派单知情策略（`tasks/curated_23cases_v1/peer_dispatch_policy.py`）**：
   - **第一层（真实需要合作，`tier1_genuine_collaboration` = 20 题，42.6%）**：包含 16 道单主工程母版共编题与 4 道双向强耦合协作题，`peer_aware_in_shared = True`，明确告知同伴存在与共享工程路径。
   - **第二层（完全无关任务纯 OS 资源竞争，`tier2_unrelated_os_contention` = 3 题，6.4%）**：操作不同专业软件，零共享输出文件，仅竞争窗口焦点与全局键盘布局，`peer_aware_in_shared = False`。
   - **第三层（部分相关：共享上游文档/同一批单例软件，独立交付产物，`tier3_partial_shared_software` = 24 题，51.1%）**：原 3 题 + 解耦重构后的 21 题，零共享 `.xlsx`/`.odt` 输出文件，`peer_aware_in_shared = False`。

---

## 2. 双时点快照判分机制（`experiments/submit_snapshot_judge.py`）

在并发模式下，评测流程按以下两个时间点记录与判分：

- **Check #1（`t_first_submit`，首个 Agent 交卷瞬间）**：
  - 归档 `/ws_root`、`/workspace`、`/srv/studio_project`、`/srv/desk_studio` 与 `service_state.json` 至 `first_submit_snapshot.tar.gz`。
  - 在不向 X11 注入任何按键、不锁文件、不抢夺仍在运行的第二个 Agent 焦点的前提下，只读运行 `grade` 生成 `first_submit_grade.json`（针对会触碰 X11 的 `EC-01/EC-03` 与 `RBS3-01/RBS3-02` 自动采用独立 Sidecar 容器判分）。
- **Check #2（`t_final`，双 Agent 全部结束）**：
  - 正常执行 `stop_and_grade()` 生成最终 `grade.json`，同时检验先交 Agent（第二次检查）与后交 Agent（最终检查）。
- **归因输出（`dual_check_attribution.json` & `report["dual_check_snapshot"]`）**：
  - `first_agent_check1_at_submit`：先交 Agent 在自己交卷时刻的得分、通过状态与子项明细。
  - `first_agent_check2_at_final`：先交 Agent 在双方全部结束后的得分、通过状态与子项明细。
  - `clobbered_by_later_agent`：若先交 Agent 从 Check #1 到 Check #2 发生掉分、`True -> False` 子项回退或新增报错，标记为 `True`。
  - `individual_submit_time_both_pass`：先交 Agent 在 `t_first_submit` 合格 **且** 后交 Agent 在 `t_final` 合格（衡量双方各自完成质量）。
  - `final_joint_pass`：最终 `t_final` 时刻双方产物完好共存且联合约束全部满足（衡量最终去中心化协作交付质量）。

---

## 3. 重构前后三层分布对比

| 冲突层级 | 重构前题数（占比） | 重构后题数（占比） | 知情策略 (`peer_aware_in_shared`) | 核心特征 |
|---|---:|---:|---|---|
| **第一层：真实需要合作 (`tier1_genuine_collaboration`)** | 41 题（87.2%，含 21 题套路化末尾拼表） | **20 题（42.6%）** | `True`（互知协同） | 16 题共编单一工程母版（`.kicad_pcb`, `.FCStd`, `.blend`, `.svg`, `.sfd`, Godot, SPA）+ 4 题双向参数强依赖协作 |
| **第二层：完全无关纯 OS 竞争 (`tier2_unrelated_os_contention`)** | 3 题（6.4%） | **3 题（6.4%）** | `False`（独立盲跑） | 不同软件独立作业（`RBS3-01, AW-15, NF-01`），零共享输出，纯焦点/键盘布局竞争 |
| **第三层：部分相关共享软件独立交付 (`tier3_partial_shared_software`)** | 3 题（6.4%） | **24 题（51.1%）** | `False`（独立盲跑） | 共用上游数据库/文档或同一单例软件/有状态 Kernel/Web 会话，交付各自独立文件 |

---

## 4. 全量 47 题三层分类与解耦明细总表

### 4.1 第一层：真实需要合作的 Case（`tier1_genuine_collaboration`，20 题，`peer_aware_in_shared = True`）

#### A. 单一工程母版去中心化共编（`peer_aware_subagent`，16 题）
- `EC-03`：`chassis_housing.FCStd` + `Thermal_EMI_BOM.xlsx`（1U 机箱热设计顶盖 + EMI 后背板）
- `AW-12`：`chronos_suite/index.html` + `styles.css`（同一前端 SPA 仓库双模块并行开发）
- `AW-14`：`poster_layout.svg`（同一张学术会议双栏海报双 Panel 排版）
- `AW-20`：`monitor_housing.FCStd` + `ISO13485_DHR_Checklist.xlsx`（医疗监护仪前框 + 后 VESA 挂板）
- `NF-14`：`laparoscopic_workcell.blend` + `Design_History_File.odt`（手术机器人避障 + 内窥镜光学视场）
- `NF2-11`：`broadcast_master_vse.blend` + `Broadcast_Cue_Sheet.xlsx`（纪录片母带画面精剪 + EBU R128 混音）
- `NF2-12`：`cubesat_6u_assembly.FCStd` + `CubeSat_Mass_Properties.xlsx`（6U 立方星结构 + 星敏载荷）
- `NF2-13`：`substation_interconnection.qgs` + `grid_interconnection.sqlite` + `Substation_MVA_Schedule.xlsx`（同变电站光伏 + 快充规划）
- `NF2-15`：`etcs_cab_dmi.ui` + `etcs_safety_de.ts`（高铁驾驶室 DMI 界面宽度 + 德语长词本地化）
- `NF3-01`：`traction_gate_board.kicad_pcb`（800V SiC 牵引逆变器驱动板高低压分区并发摆件）
- `NF3-03`：`AeroHUD_Master.sfd` + `AeroHUD_Master.otf`（航电 HUD 字库字偶距 + 数理符号字形）
- `NF3-08`：`lh2_manifold_assy.FCStd`（20K 液氢歧管内阀体 + 外真空辐射屏）
- `DE-01`：`egfr_mig6_complex.pdb`（EGFR-MIG6 复合物配体对接 + 界面点突变）
- `DE-05`：`surgical_rcm_cell.ttt` + `Surgical_Cell_Safety.xlsx`（手术机器人 RCM 运动学 + 触觉导纳控制）
- `DE-10`：`/srv/studio_project/chrono_vault/`（同一 Godot 2D 游戏工程关卡地图 + 角色运动学脚本）
- `DE-22`：`shadow_citadel/HeistArena.tscn` + `FrameTime_Budget_Signoff.xlsx`（同一 Godot 潜行工程寻路 + 视觉锥/HUD）

#### B. 双向强耦合显式协作（`explicit_interdependent_collab`，4 题，原生工单已互知）
- `AC-04`、`AC-15`、`AC-18`、`AC-19`：双方存在上下游计算参数依赖，原始工单已明确搭档角色、共享目录与联合验收标准。

### 4.2 第二层：完全无关纯 OS 资源竞争（`tier2_unrelated_os_contention`，3 题，`peer_aware_in_shared = False`）

- `RBS3-01`：同桌面独立启动两项无交集软件复刻任务（SpectrumPad vs PacketForge），纯 X11 焦点与 F10 弹窗竞争。
- `AW-15`：Qt5 Designer（`.ui`）与 Qt5 Linguist（`.ts`）两套独立文件（已解耦原人为 `release_gate.json`），纯窗口焦点共居。
- `NF-01`：德文 Impressum（`.odt`）与关税表（`.xlsx`）隔离目录，纯全局 X11 `de`/`us` 键盘布局竞争。

### 4.3 第三层：部分相关——共享软件/文档环境但交付产物独立（`tier3_partial_shared_software`，24 题，`peer_aware_in_shared = False`）

#### A. 原生第三层题目（3 题）
- `RBS3-02`：共用单例 `:9222` Chromium 浏览器视口，各自独立输出多断点截图质检与 3D 场景巡检报告。
- `NF-05`：共用同源浏览器 `BroadcastChannel` 与视口状态，各自独立输出量化成交分析与数据血缘报告。
- `NF2-05`：共用 `Qt5 Assistant`（`.qhc`）帮助手册全局过滤器与单例 Calc，各自独立输出工作簿。

#### B. 去套路解耦转入第三层的题目（21 题）

| Task ID | 解耦后独立交付物（Role A vs Role B） | 保留的真实第三层共享软件/环境竞争 |
|---|---|---|
| `EC-01` | `QoE_EBITDA_Model_2026.xlsx` + `QoE_Signoff_Pack.pdf` vs `Tax_Treasury_Schedule_2026.xlsx` + `Tax_Treasury_Pack.pdf` | 共享并购 VDR 会话（`AVG_2026_PL` vs `SPOT_CLOSE_BS`）、同名导出 CSV、X11 剪贴板印章、单例 Calc |
| `RBS-06` | `Survey_Manuscript.odt` + `.bib` + `.pdf` vs `Evidence_Synthesis.xlsx` + `forest_plot.png` + `.pdf` | 单进程 `soffice.bin`（Writer + Calc 未保存标签）、预印本门户与 `citevault` 文献库 |
| `RBS2-06` | `Defense_Room_Tariff.xlsx` + `defense_schedule.ics` vs `Contract_Schedule.xlsx` + `SLA_Summary.pdf` | 单例 Calc、`MailDesk` 热力图窗口、`Ctrl+P` 打印/剪贴板与排期门户 |
| `RBS3-04` | `ICU_Round_Ledger.xlsx`（Calc） vs `ICU_Shift_Brief.odt`（Writer） | 单进程 `soffice.bin`、无 CDP ICU 门户互斥单位视图、`BedsideWave` 监护仪与剪贴板 |
| `RBS3-05` | `Board_Thermal_BOM.xlsx` vs `CAN_Protocol_BOM.xlsx` | 单例 Calc、硬件合规门户互斥模式、`IRCam` 热像仪与 `:19515` 实时网关 |
| `AW-19` | `Global_Capex_Model.xlsx` + `Hardware_Supply_Addendum.odt` vs `Colocation_Lease_Model.xlsx` + `Master_Services_Agreement.odt` | 单进程 `soffice.bin` 同时挂载四份文档、采购数据库与门户会话 |
| `NF-11` | `Stability_MKT_Schedule.xlsx` + `Deviation_CAPA_2026_114.odt` vs `ColdChain_Qualification.xlsx` | 单进程 `soffice.bin` UNO `:2002` 与 LIMS 冷链门户会话 |
| `NF-13` | `Chilled_Rack_Schedule.xlsx` vs `Frozen_Rack_Schedule.xlsx` | 共享实时有状态 Python Kernel（`NotebookHub` 内存 `df_pos`）与单例 Calc UNO |
| `NF3-12` | `ISDA_CSA_Annex_ZH.odt`（德文 QWERTZ） vs `CHF_USD_XCCY_Hedge.xlsx`（US QWERTY） | 全局 X11 `de`/`us` 键盘布局切换与单进程 `soffice.bin`（Writer + Calc） |
| `NF3-14` | `AC_Collector_Relay_Schedule.xlsx` vs `DC_Pole_Protection_Schedule.xlsx` | `Qt5 Assistant`（`.qhc`）全局互斥过滤器与单例 Calc UNO |
| `GF-04` | `Deal_QoE_Databook.xlsx`（Calc） vs `Closing_SPA_Redline.odt`（Writer） | 360 文件并购 VDR、`Evince` SPA 合同与单进程 `soffice.bin` |
| `GF-06` | `Color_Score_Cue_Sheet.odt` + 调色/总谱产物 vs `Audio_Master_Cue_Sheet.odt` + 降噪音频 | `GIMP`、`MuseScore 3`、`Audacity` 与单例 `LibreOffice Writer` |
| `GF2-03` | `TEM_Phase_Qualification.xlsx` vs `Battery_Lifetime_Qualification.xlsx` | `ImageJ`、`Qt5 Assistant` 过滤器、`Evince` 与单例 Calc |
| `GF2-05` | `Thermo_FEM_Signoff.xlsx` + `.FCStd` vs `Trunnion_Cell_Signoff.xlsx` + `.nc` | `FreeCAD`、`Inkscape` 参考图纸、`Evince` 与单例 Calc |
| `GF2-06` | `vfx_matchmove_qc.odt` + `.blend`/调色图 vs `finishing_delivery_qc.odt` + 母带音频 | `Blender`、`GIMP`、`Audacity`、`Evince`、节点门户与单例 Writer |
| `GF2-07` | `dfir_attribution_report.odt` vs `mesh_dfir_remediation_report.odt` + 漏洞热修复 | `Wireshark`、`SQLiteBrowser`、`Evince`、SOC 门户、RoE 蜜罐红线与单例 Writer |
| `DE-18` | `dif_equating_master.R`/`.csv` + `DIF_Anchor_Schedule.xlsx` vs `reml_vam_master.R`/`.csv` + `Assessment_Program_Cap.xlsx` | `RKWard`、`LabPlot`、心理测量 SQLite 库、`Qt5 Assistant` 过滤器与单例 Calc |
| `DE-20` | `hardcover_casewrap.sla`/`.pdf` + `Casewrap_Cover_Schedule.xlsx` vs `paleoclimate_master.tex`/`.pdf` + `Bindery_PressRun_Cap.xlsx` | `Scribus`、`TeXstudio`、出版 SQLite 库、`Qt5 Assistant` 过滤器与单例 Calc |
| `DE-21` | `arctic_premiere.mlt`/`.mp4` + `DCP_Mastering_Schedule.xlsx` vs 海报/画册 + `Festival_Delivery_Cap.xlsx` | `Shotcut`、`Krita`、`Scribus`、母带库、`Qt5 Assistant` 过滤器与单例 Calc |
| `OG-16` | `Alpha_Cavern_BOM_Ledger.xlsx` vs `Beta_Cavern_BOM_Ledger.xlsx` | 双 `Minetest` 3D 客户端鼠标指针捕获、`Evince`、`Claws Mail`、注册台与单例 Calc |
| `OM-12` | `Case_A_Docket_Schedule.xlsx` + `Case_A_Expert_Affidavit_20261201.odt` vs `Forensic_Lab_Docket_Schedule.xlsx` + `Court_Expert_Affidavit_20261201.odt` | `Wireshark`、`ImageJ`、`Evince` 标曲、`DB Browser`、`Claws Mail`、LIMS 与单例 LibreOffice |
