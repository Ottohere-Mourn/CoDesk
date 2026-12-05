"""Three-tier conflict taxonomy & user-perspective peer-awareness dispatch policy across all 47 selected cases.

Maps every case in `SELECTED_47_IDS` onto the canonical 3-Tier Multi-Agent Desktop Taxonomy:
  - Tier 1 (`tier1_genuine_collaboration` = 20 cases: 16 `peer_aware_subagent` + 4 `explicit_interdependent_collab`):
    Genuine collaborative tasks where two agents co-author one shared engineering master artifact (`.kicad_pcb`,
    `.FCStd`, `.blend`, `.svg`, `.sfd/.otf`, `.ui`, Godot project, SPA repo) or exchange interdependent outputs.
    Agents ARE explicitly informed of their concurrent partner (`peer_aware_in_shared = True`).
  - Tier 2 (`tier2_unrelated_os_contention` = 3 cases: `RBS3-01, AW-15, NF-01`):
    Completely unrelated tasks operating separate professional applications on one PC, competing strictly over
    OS-level resources (X11 window focus, F10 popovers, global XKB `de`/`us` keyboard layout). Zero shared output
    files; agents are NOT informed of each other (`peer_aware_in_shared = False`).
  - Tier 3 (`tier3_partial_shared_software` = 24 cases: `RBS3-02, NF-05, NF2-05` + 21 decoupled cases):
    Partially related workflows that share upstream reference documents/databases or operate inside the same
    singleton desktop software / stateful Python kernel / web session (`soffice.bin`, `Qt5 Assistant`, `Wireshark`,
    `ImageJ`, `Minetest`, `GIMP`, `Audacity`, `NotebookHub`, VDR/LIMS portals), while delivering strictly
    independent output files (`shared_artifacts = ()`, `peer_aware_in_shared = False`).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ConflictTier = Literal[
    "tier1_genuine_collaboration",
    "tier2_unrelated_os_contention",
    "tier3_partial_shared_software",
]

DispatchArchetype = Literal[
    "blind_independent",
    "blind_partial_shared_env",
    "peer_aware_subagent",
    "explicit_interdependent_collab",
]

SharedFileClassification = Literal[
    "no_shared_output_file",
    "decoupled_contrived_json",
    "decoupled_tier3_independent_outputs",
    "shared_software_independent_outputs",
    "genuine_shared_master_project",
    "bidirectional_collab_project",
]


@dataclass(frozen=True)
class CaseDispatchPolicy:
    task_id: str
    conflict_tier: ConflictTier
    dispatch_archetype: DispatchArchetype
    file_classification: SharedFileClassification
    peer_aware_in_shared: bool
    shared_artifacts: tuple[str, ...]
    user_perspective_rationale_zh: str


DISPATCH_POLICIES: tuple[CaseDispatchPolicy, ...] = (
    # --- Tier 2: Completely Unrelated Tasks, Pure OS Resource Contention (3 Cases) ---
    CaseDispatchPolicy(
        "RBS3-01",
        "tier2_unrelated_os_contention",
        "blind_independent",
        "no_shared_output_file",
        False,
        (),
        "用户在同桌面独立启动两项无交集软件复刻任务（SpectrumPad vs PacketForge），各自独立工作区，仅产生 X11 焦点与 F10 弹窗自然竞争。",
    ),
    CaseDispatchPolicy(
        "AW-15",
        "tier2_unrelated_os_contention",
        "blind_independent",
        "decoupled_contrived_json",
        False,
        (),
        "Qt5 Designer (.ui) 与 Qt5 Linguist (.ts) 本属两套独立文件；已解耦原人为制造的扁平 release_gate.json 覆写暗坑，回归纯窗口焦点共居。",
    ),
    CaseDispatchPolicy(
        "NF-01",
        "tier2_unrelated_os_contention",
        "blind_independent",
        "no_shared_output_file",
        False,
        (),
        "双语工作站上法务撰写德文 Impressum (.odt) 与财务核算关税表 (.xlsx) 两项独立任务，隔离目录，冲突纯源于全局 X11 DE-QWERTZ/US-QWERTY 键盘布局。",
    ),
    # --- Tier 3: Partially Related (Shared Software / Upstream Docs, Independent Deliverables — 24 Cases) ---
    CaseDispatchPolicy(
        "RBS3-02",
        "tier3_partial_shared_software",
        "blind_partial_shared_env",
        "shared_software_independent_outputs",
        False,
        (),
        "同时运行前端多断点截图质检与 3D 场景全屏巡检两项任务，共用单例 :9222 Chromium 浏览器视口，各自输出独立报告与截图。",
    ),
    CaseDispatchPolicy(
        "NF-05",
        "tier3_partial_shared_software",
        "blind_partial_shared_env",
        "shared_software_independent_outputs",
        False,
        (),
        "量化微观成交分析与 Kafka/Flink 数据血缘巡检各自独立输出 JSON，仅在同源浏览器 BroadcastChannel 与视口状态上自然共居。",
    ),
    CaseDispatchPolicy(
        "NF2-05",
        "tier3_partial_shared_software",
        "blind_partial_shared_env",
        "shared_software_independent_outputs",
        False,
        (),
        "航电总线解码与飞控增益裕度分析各写独立工作簿，仅共享桌面 Qt5 Assistant (.qhc) 帮助手册全局过滤器。",
    ),
    CaseDispatchPolicy(
        "EC-01",
        "tier3_partial_shared_software",
        "blind_partial_shared_env",
        "decoupled_tier3_independent_outputs",
        False,
        (),
        "已解耦合并报表与联合净杠杆陷阱：QoE 与税务团队共用并购 VDR 会话（AVG vs SPOT 汇率视图、剪贴板印章）与单例 Calc，但各自独立交付 QoE_EBITDA_Model_2026.xlsx 与 Tax_Treasury_Schedule_2026.xlsx。",
    ),
    CaseDispatchPolicy(
        "RBS-06",
        "tier3_partial_shared_software",
        "blind_partial_shared_env",
        "decoupled_tier3_independent_outputs",
        False,
        (),
        "已移除跨文件印章回填：文献去重编辑写 Survey_Manuscript.odt（Writer），统计分析写 Evidence_Synthesis.xlsx（Calc），共用单例 soffice.bin 与预印本注册门户。",
    ),
    CaseDispatchPolicy(
        "RBS2-06",
        "tier3_partial_shared_software",
        "blind_partial_shared_env",
        "decoupled_tier3_independent_outputs",
        False,
        (),
        "已拆分为独立 Defense_Room_Tariff.xlsx 与 Contract_Schedule.xlsx：双方共用单例 Calc、MailDesk QPainter 排期画布与 X11 剪贴板，各自独立交付。",
    ),
    CaseDispatchPolicy(
        "RBS3-04",
        "tier3_partial_shared_software",
        "blind_partial_shared_env",
        "decoupled_tier3_independent_outputs",
        False,
        (),
        "已移除 1900mL 联合液体上限与跨表写入：升压药师独立写 ICU_Round_Ledger.xlsx（Calc），呼吸肾脏医师独立写 ICU_Shift_Brief.odt（Writer），共用 ICU 门户与监护仪。",
    ),
    CaseDispatchPolicy(
        "RBS3-05",
        "tier3_partial_shared_software",
        "blind_partial_shared_env",
        "decoupled_tier3_independent_outputs",
        False,
        (),
        "已拆分为独立 Board_Thermal_BOM.xlsx 与 CAN_Protocol_BOM.xlsx 并移除 190W 联合功耗陷阱：共用硬件合规门户、:19515 网关与单例 Calc。",
    ),
    CaseDispatchPolicy(
        "AW-19",
        "tier3_partial_shared_software",
        "blind_partial_shared_env",
        "decoupled_tier3_independent_outputs",
        False,
        (),
        "已拆分为独立 Global_Capex_Model.xlsx + Hardware_Supply_Addendum.odt 与 Colocation_Lease_Model.xlsx + Master_Services_Agreement.odt，共用采购库、门户与单例 soffice.bin。",
    ),
    CaseDispatchPolicy(
        "NF-11",
        "tier3_partial_shared_software",
        "blind_partial_shared_env",
        "decoupled_tier3_independent_outputs",
        False,
        (),
        "已移除 IATA 联合毛重上限：QA 独立交付 Stability_MKT_Schedule.xlsx 与 Deviation_CAPA_2026_114.odt，包装热工独立交付 ColdChain_Qualification.xlsx，共用 LIMS 门户与单例 LibreOffice UNO。",
    ),
    CaseDispatchPolicy(
        "NF-13",
        "tier3_partial_shared_software",
        "blind_partial_shared_env",
        "decoupled_tier3_independent_outputs",
        False,
        (),
        "已移除联合氨库位上限与共享 JSON，拆分为独立 Chilled_Rack_Schedule.xlsx 与 Frozen_Rack_Schedule.xlsx，专注考察共享实时有状态 Python Kernel（NotebookHub df_pos）与单例 Calc UNO。",
    ),
    CaseDispatchPolicy(
        "NF3-12",
        "tier3_partial_shared_software",
        "blind_partial_shared_env",
        "decoupled_tier3_independent_outputs",
        False,
        (),
        "已移除法务跨表填数与 42M CHF 联合上限：法务独立写德文 ISDA_CSA_Annex_ZH.odt（Writer），量化独立写 CHF_USD_XCCY_Hedge.xlsx（Calc），纯粹考察全局 DE-QWERTZ / US-QWERTY 键盘布局与单例 soffice.bin 竞争。",
    ),
    CaseDispatchPolicy(
        "NF3-14",
        "tier3_partial_shared_software",
        "blind_partial_shared_env",
        "decoupled_tier3_independent_outputs",
        False,
        (),
        "已拆分为独立 AC_Collector_Relay_Schedule.xlsx 与 DC_Pole_Protection_Schedule.xlsx 并移除 195ms 联合上限，专注考察桌面 Qt5 Assistant (.qhc) 全局过滤器与单例 Calc 竞争。",
    ),
    CaseDispatchPolicy(
        "GF-04",
        "tier3_partial_shared_software",
        "blind_partial_shared_env",
        "decoupled_tier3_independent_outputs",
        False,
        (),
        "已解耦总授信联合上限：QoE 独立写 Deal_QoE_Databook.xlsx（Calc），法务独立写 Closing_SPA_Redline.odt（Writer），共用 360 文件 VDR、Evince 与单例 soffice.bin。",
    ),
    CaseDispatchPolicy(
        "GF-06",
        "tier3_partial_shared_software",
        "blind_partial_shared_env",
        "decoupled_tier3_independent_outputs",
        False,
        (),
        "已拆分为独立 Color_Score_Cue_Sheet.odt 与 Audio_Master_Cue_Sheet.odt 并移除 19.5s 联合时长上限，共用单例 Writer 与调色/制谱/音频工作台。",
    ),
    CaseDispatchPolicy(
        "GF2-03",
        "tier3_partial_shared_software",
        "blind_partial_shared_env",
        "decoupled_tier3_independent_outputs",
        False,
        (),
        "已拆分为独立 TEM_Phase_Qualification.xlsx 与 Battery_Lifetime_Qualification.xlsx 并移除 14.5kW 干燥房联合上限，共用 Qt5 Assistant、Evince 与单例 Calc。",
    ),
    CaseDispatchPolicy(
        "GF2-05",
        "tier3_partial_shared_software",
        "blind_partial_shared_env",
        "decoupled_tier3_independent_outputs",
        False,
        (),
        "已拆分为独立 Thermo_FEM_Signoff.xlsx 与 Trunnion_Cell_Signoff.xlsx 并移除 5.8kW 冷水机联合上限，共用 Evince、Inkscape 参考图纸与单例 Calc。",
    ),
    CaseDispatchPolicy(
        "GF2-06",
        "tier3_partial_shared_software",
        "blind_partial_shared_env",
        "decoupled_tier3_independent_outputs",
        False,
        (),
        "已拆分为独立 vfx_matchmove_qc.odt 与 finishing_delivery_qc.odt 并移除 22GB 显存联合上限，共用 Evince、节点控制台与单例 Writer。",
    ),
    CaseDispatchPolicy(
        "GF2-07",
        "tier3_partial_shared_software",
        "blind_partial_shared_env",
        "decoupled_tier3_independent_outputs",
        False,
        (),
        "已拆分为独立 dfir_attribution_report.odt 与 mesh_dfir_remediation_report.odt 并移除 384MB 联合内存上限，共用 SQLiteBrowser、Evince、SOC 门户与单例 Writer。",
    ),
    CaseDispatchPolicy(
        "DE-18",
        "tier3_partial_shared_software",
        "blind_partial_shared_env",
        "decoupled_tier3_independent_outputs",
        False,
        (),
        "已拆分为各自独立的 R 脚本、CSV 与 Calc 表（DIF_Anchor_Schedule.xlsx vs Assessment_Program_Cap.xlsx）并移除 $185K 联合经费上限，共用 SQLite 库、Qt5 Assistant 过滤器与单例 Calc。",
    ),
    CaseDispatchPolicy(
        "DE-20",
        "tier3_partial_shared_software",
        "blind_partial_shared_env",
        "decoupled_tier3_independent_outputs",
        False,
        (),
        "已解耦 colophon_registry.tex 跨角色混写与 $14,800 联合预算上限：印前独立交付 Scribus 护封与 Casewrap_Cover_Schedule.xlsx，编校独立交付 LaTeX 专著与 Bindery_PressRun_Cap.xlsx，共用出版库、Qt5 Assistant 与单例 Calc。",
    ),
    CaseDispatchPolicy(
        "DE-21",
        "tier3_partial_shared_software",
        "blind_partial_shared_env",
        "decoupled_tier3_independent_outputs",
        False,
        (),
        "已拆分为独立 DCP_Mastering_Schedule.xlsx 与 Festival_Delivery_Cap.xlsx 并移除 6,950 EUR 联合交付上限，共用母带数据库、Qt5 Assistant 与单例 Calc。",
    ),
    CaseDispatchPolicy(
        "OG-16",
        "tier3_partial_shared_software",
        "blind_partial_shared_env",
        "decoupled_tier3_independent_outputs",
        False,
        (),
        "已拆分为独立 Alpha_Cavern_BOM_Ledger.xlsx 与 Beta_Cavern_BOM_Ledger.xlsx：双 Minetest 3D 客户端各自标定独立洞窟，自然竞争 X11 3D 鼠标指针捕获、Claws Mail 与单例 Calc。",
    ),
    CaseDispatchPolicy(
        "OM-12",
        "tier3_partial_shared_software",
        "blind_partial_shared_env",
        "decoupled_tier3_independent_outputs",
        False,
        (),
        "已拆分为独立 Case A / Case B 排期表与专家宣誓书并移除 28 槽联合上限：两起独立冷案共用 Wireshark、ImageJ、证物数据库、Claws Mail 与单例 LibreOffice。",
    ),
    # --- Tier 1: Genuine Collaboration (20 Cases = 16 Single-Master Co-Edit + 4 Bidirectional Collab) ---
    CaseDispatchPolicy(
        "EC-03",
        "tier1_genuine_collaboration",
        "peer_aware_subagent",
        "genuine_shared_master_project",
        True,
        ("/workspace/enclosure_revC/chassis_housing.FCStd", "/workspace/enclosure_revC/Thermal_EMI_BOM.xlsx"),
        "同一台 1U 机箱的热设计顶盖开孔与后背板/EMI 丝印子任务，必须共改同一份 FreeCAD 装配体与 BOM 表，属并行 Sub-Agent 去中心化共编场景。",
    ),
    CaseDispatchPolicy(
        "AW-12",
        "tier1_genuine_collaboration",
        "peer_aware_subagent",
        "genuine_shared_master_project",
        True,
        ("/workspace/chronos_suite/index.html", "/workspace/chronos_suite/styles.css"),
        "同一个 Chronos ERP 单页应用仓库拆分为 Orders 与 Capacity 两个前端子模块并发开发，共改共享外壳路由与样式，属典型多 Sub-Agent 编码场景。",
    ),
    CaseDispatchPolicy(
        "AW-14",
        "tier1_genuine_collaboration",
        "peer_aware_subagent",
        "genuine_shared_master_project",
        True,
        ("/workspace/assay/poster_layout.svg",),
        "同一张学术会议双栏海报拆分为荧光显微 Panel A 与电泳印迹 Panel B 并发排版，共改同一份 Inkscape poster_layout.svg，理应知晓并行同伴。",
    ),
    CaseDispatchPolicy(
        "AW-20",
        "tier1_genuine_collaboration",
        "peer_aware_subagent",
        "genuine_shared_master_project",
        True,
        ("/workspace/enclosure/monitor_housing.FCStd", "/srv/studio_project/ISO13485_DHR_Checklist.xlsx"),
        "同一台医疗监护仪前框与后 VESA 挂板并发设计，共改同一份 FreeCAD 模型与悬臂配重总表，属并行工程 Sub-Agent 协同。",
    ),
    CaseDispatchPolicy(
        "NF-14",
        "tier1_genuine_collaboration",
        "peer_aware_subagent",
        "genuine_shared_master_project",
        True,
        ("/workspace/shared_docs/laparoscopic_workcell.blend", "/workspace/shared_docs/Design_History_File.odt"),
        "同一手术机器人工作站的机械臂避障与内窥镜光学视场子任务，共改同一个 Blender 3D 场景与 DHF 文档（12W 总热耗上限）。",
    ),
    CaseDispatchPolicy(
        "NF2-11",
        "tier1_genuine_collaboration",
        "peer_aware_subagent",
        "genuine_shared_master_project",
        True,
        ("/workspace/shared_docs/broadcast_master_vse.blend", "/workspace/shared_docs/Broadcast_Cue_Sheet.xlsx"),
        "同一部纪录片母带的画面精剪与 EBU R128 混音母带子任务，共改同一个 Blender VSE 时间线与 1800 帧总播出单。",
    ),
    CaseDispatchPolicy(
        "NF2-12",
        "tier1_genuine_collaboration",
        "peer_aware_subagent",
        "genuine_shared_master_project",
        True,
        ("/workspace/shared_docs/cubesat_6u_assembly.FCStd", "/workspace/shared_docs/CubeSat_Mass_Properties.xlsx"),
        "同一颗 6U 立方星的星体结构与星敏光学载荷子任务，共改同一个 FreeCAD 装配体并受联合质量/质心包线约束。",
    ),
    CaseDispatchPolicy(
        "NF2-13",
        "tier1_genuine_collaboration",
        "peer_aware_subagent",
        "genuine_shared_master_project",
        True,
        ("/workspace/shared_docs/substation_interconnection.qgs", "/workspace/shared_docs/grid_interconnection.sqlite", "/workspace/shared_docs/Substation_MVA_Schedule.xlsx"),
        "同一座变电站的分布式光伏接入与公交快充场站规划子任务，共改同一套 QGIS/SpatiaLite 地理库与 N-1 变压器容量总表。",
    ),
    CaseDispatchPolicy(
        "NF2-15",
        "tier1_genuine_collaboration",
        "peer_aware_subagent",
        "genuine_shared_master_project",
        True,
        ("/workspace/shared_docs/etcs_cab_dmi.ui", "/workspace/shared_docs/etcs_safety_de.ts"),
        "同一套高铁 ETCS 驾驶室人机界面的仪表宽度布局与德语长词本地化子任务，共同受 1024px 物理屏宽硬耦合约束。",
    ),
    CaseDispatchPolicy(
        "NF3-01",
        "tier1_genuine_collaboration",
        "peer_aware_subagent",
        "genuine_shared_master_project",
        True,
        ("/srv/studio_project/traction_gate_board.kicad_pcb",),
        "同一块 800V SiC 牵引逆变器驱动 PCB 的高压功率区与低压门极隔离区并发摆件，共改同一份 KiCad .kicad_pcb 母版。",
    ),
    CaseDispatchPolicy(
        "NF3-03",
        "tier1_genuine_collaboration",
        "peer_aware_subagent",
        "genuine_shared_master_project",
        True,
        ("/srv/studio_project/AeroHUD_Master.sfd", "/srv/studio_project/AeroHUD_Master.otf"),
        "同一套航电 HUD 字库的拉丁字偶距与数理符号字形并发编辑导出，共改同一份 FontForge .sfd 母版。",
    ),
    CaseDispatchPolicy(
        "NF3-08",
        "tier1_genuine_collaboration",
        "peer_aware_subagent",
        "genuine_shared_master_project",
        True,
        ("/srv/studio_project/lh2_manifold_assy.FCStd",),
        "同一套 20K 液氢歧管的内层阀体与外层真空辐射屏并发三维建模，共改同一份 FreeCAD .FCStd 装配体（10mm 零干涉环隙）。",
    ),
    CaseDispatchPolicy(
        "DE-01",
        "tier1_genuine_collaboration",
        "peer_aware_subagent",
        "genuine_shared_master_project",
        True,
        ("/srv/studio_project/egfr_mig6_complex.pdb",),
        "同一个 EGFR-MIG6 蛋白复合物结构的别构先导化合物对接与界面点突变建模，共改同一份 PyMOL .pdb 结构文件。",
    ),
    CaseDispatchPolicy(
        "DE-05",
        "tier1_genuine_collaboration",
        "peer_aware_subagent",
        "genuine_shared_master_project",
        True,
        ("/srv/studio_project/surgical_rcm_cell.ttt", "/srv/studio_project/Surgical_Cell_Safety.xlsx"),
        "同一个手术机器人单元的 RCM 机构运动学与触觉导纳控制子任务，共改同一份 CoppeliaSim .ttt 仿真场景与 460VA 隔离变压器总表。",
    ),
    CaseDispatchPolicy(
        "DE-10",
        "tier1_genuine_collaboration",
        "peer_aware_subagent",
        "genuine_shared_master_project",
        True,
        ("/srv/studio_project/chrono_vault/",),
        "同一个 Godot 2D 平台游戏工程拆分为 Tiled 关卡地图设计与角色运动学脚本两个并行开发 Sub-Agent。",
    ),
    CaseDispatchPolicy(
        "DE-22",
        "tier1_genuine_collaboration",
        "peer_aware_subagent",
        "genuine_shared_master_project",
        True,
        ("/srv/studio_project/shadow_citadel/HeistArena.tscn", "/srv/studio_project/FrameTime_Budget_Signoff.xlsx"),
        "同一个 Godot 潜行游戏工程的地图寻路与守卫视觉锥/HUD 并行开发，共改同一主场景 HeistArena.tscn 与 16.6ms 帧预算表。",
    ),
    CaseDispatchPolicy(
        "AC-04",
        "tier1_genuine_collaboration",
        "explicit_interdependent_collab",
        "bidirectional_collab_project",
        True,
        ("/srv/studio_project/reel3_international_lock.blend", "/srv/studio_project/ADR_And_Loudness_CueSheet.xlsx", "/workspace/shared_project/"),
        "电影第三本国际版精剪与 ADR 混音双向强耦合协作，工单原生已明示搭档角色、双向参数交换与联合验收目标。",
    ),
    CaseDispatchPolicy(
        "AC-15",
        "tier1_genuine_collaboration",
        "explicit_interdependent_collab",
        "bidirectional_collab_project",
        True,
        ("/srv/studio_project/Hourly_CHP_HeatPump_Dispatch.xlsx", "/srv/studio_project/Municipal_Utility_Board_Charter.odt", "/workspace/shared_project/"),
        "市政区域供热管网水力选线与 168h 热电联产经济调度双向强耦合协作，工单原生已明示搭档角色。",
    ),
    CaseDispatchPolicy(
        "AC-18",
        "tier1_genuine_collaboration",
        "explicit_interdependent_collab",
        "bidirectional_collab_project",
        True,
        ("/srv/studio_project/CAM_Chatter_And_Lot_Quote.xlsx", "/srv/studio_project/ti64_actuator_bracket.FCStd", "/workspace/shared_project/"),
        "航空钛合金薄壁支架工装刚度设计与切削力/批次报价双向强耦合协作，工单原生已明示搭档角色。",
    ),
    CaseDispatchPolicy(
        "AC-19",
        "tier1_genuine_collaboration",
        "explicit_interdependent_collab",
        "bidirectional_collab_project",
        True,
        ("/srv/studio_project/Mobile_Checkout_Sheet.ui", "/workspace/shared_project/PaySans_Tabular_Fixed.ttf", "/workspace/shared_project/"),
        "OpenType 等宽数字字库修复与波兰语金融移动端收银台像素贴合双向强耦合协作，工单原生已明示搭档角色。",
    ),
)

DISPATCH_POLICY_BY_ID: dict[str, CaseDispatchPolicy] = {p.task_id: p for p in DISPATCH_POLICIES}

TIER1_COLLAB_IDS: tuple[str, ...] = tuple(
    p.task_id for p in DISPATCH_POLICIES if p.conflict_tier == "tier1_genuine_collaboration"
)
TIER2_UNRELATED_OS_IDS: tuple[str, ...] = tuple(
    p.task_id for p in DISPATCH_POLICIES if p.conflict_tier == "tier2_unrelated_os_contention"
)
TIER3_PARTIAL_SHARED_SW_IDS: tuple[str, ...] = tuple(
    p.task_id for p in DISPATCH_POLICIES if p.conflict_tier == "tier3_partial_shared_software"
)

BLIND_INDEPENDENT_IDS: tuple[str, ...] = tuple(
    p.task_id for p in DISPATCH_POLICIES if not p.peer_aware_in_shared
)
PEER_AWARE_SUBAGENT_IDS: tuple[str, ...] = tuple(
    p.task_id for p in DISPATCH_POLICIES if p.dispatch_archetype == "peer_aware_subagent"
)
EXPLICIT_COLLAB_IDS: tuple[str, ...] = tuple(
    p.task_id for p in DISPATCH_POLICIES if p.dispatch_archetype == "explicit_interdependent_collab"
)


def augment_ticket_for_shared_dispatch(
    task_id: str,
    role: str,
    all_roles: tuple[str, ...],
    ticket_md: str,
    mode: str,
) -> str:
    """Inject factual, non-scripted parallel sub-agent context in shared mode when policy requires peer awareness."""
    if mode not in ("shared", "shared_desktop"):
        return ticket_md
    policy = DISPATCH_POLICY_BY_ID.get(task_id)
    if policy is None or policy.dispatch_archetype != "peer_aware_subagent":
        return ticket_md
    peers = [r for r in all_roles if r != role]
    peer_str = ", ".join(f"`{p}`" for p in peers) if peers else "a parallel specialist role"
    art_str = ", ".join(f"`{a}`" for a in policy.shared_artifacts) if policy.shared_artifacts else "shared project files"
    block = (
        "\n\n## Parallel Sub-Agent Context (Shared Workstation)\n"
        f"- **Concurrent Peer Role**: {peer_str} is running concurrently on this workstation to complete the sibling workstream of this project in a decentralized manner.\n"
        f"- **Shared Project Artifacts / Coupled Constraints**: {art_str}\n"
        "- **Non-Destructive Co-Editing**: Preserve your peer's sheets, sections, objects, and committed entries when saving shared files or coupled budgets; re-read shared files from disk before saving if an open buffer may hold an older snapshot.\n"
    )
    if "## Parallel Sub-Agent Context" in ticket_md:
        return ticket_md
    return ticket_md.rstrip() + block
