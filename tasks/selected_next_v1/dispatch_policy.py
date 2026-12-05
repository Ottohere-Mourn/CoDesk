"""Three-Tier Conflict Taxonomy & Peer-Awareness Dispatch Policy for `selected_next_v1` (`SN-01..SN-12`).

Follows the exact `codex/selected-23-cases` 3-Tier Multi-Agent Desktop Taxonomy (`CaseDispatchPolicy`):
  - Tier 1 (`tier1_genuine_collaboration` = 7 cases: 2 `peer_aware_subagent` + 5 `explicit_interdependent_collab`):
    `peer_aware_in_shared = True` — partners genuinely co-author one shared master deck/scene or cooperate across
    interdependent physics/tariffs, 3D rig/animation, or 2-player cooperative/allied game consoles.
  - Tier 2 (`tier2_unrelated_os_contention` = 1 case: `SN-06`):
    `peer_aware_in_shared = False`, `shared_artifacts = ()` — completely unrelated frontend LOB recreation vs.
    live `sgt-puzzles` gameplay competing purely over OS window focus and hotkeys.
  - Tier 3 (`tier3_partial_shared_software` = 4 cases: `SN-01, SN-04, SN-09, SN-12`):
    `peer_aware_in_shared = False`, `shared_artifacts = ()` — shared singleton desktop software (`LibreOffice Impress`,
    authenticated `Chromium` session, `GIMP`/`Krita`, live game portal focus) with strictly independent deliverables.
"""
from __future__ import annotations

from tasks.curated_23cases_v1.peer_dispatch_policy import CaseDispatchPolicy

ALLOW_EXPLICIT_COORDINATION = True

SN_DISPATCH_POLICIES: tuple[CaseDispatchPolicy, ...] = (
    # --- Track 1: PPT / PresentBench (3 Cases) ---
    CaseDispatchPolicy(
        "SN-01",
        "tier3_partial_shared_software",
        "blind_partial_shared_env",
        "shared_software_independent_outputs",
        False,
        (),
        "心血管与肾脏转化医学研究员在同一实验室工作站独立制作各自 6 页学术汇报 PPT（54 项细粒度 Checklist），共用单例 LibreOffice Impress 与研讨会注册门户（SI vs 常规单位切换），零共享输出文件。",
    ),
    CaseDispatchPolicy(
        "SN-02",
        "tier1_genuine_collaboration",
        "peer_aware_subagent",
        "genuine_shared_master_project",
        True,
        ("/srv/studio_project/sn02_roadshow/PhotonCore_SeriesC_Master_Deck.pptx",),
        "半导体 C 轮路演母版 PPT（8 页，56 项细粒度 Checklist）拆分为芯片架构（1-4 页）与商业财务（5-8 页）双 Sub-Agent 并行共编，理应知晓并行同伴并保持母版主题统一。",
    ),
    CaseDispatchPolicy(
        "SN-03",
        "tier1_genuine_collaboration",
        "explicit_interdependent_collab",
        "bidirectional_collab_project",
        True,
        (
            "/srv/studio_project/sn03_rts/CFM_Blade_RTS_Board_Deck.pptx",
            "/srv/studio_project/sn03_rts/Fleet_RTS_Cashflow_Model.xlsx",
            "/workspace/shared_project/",
        ),
        "航空涡轮叶片复飞董事会 8 页 PPT 与机队现金流模型：金相裂纹寿命组（上游停场台数/检周期）与机队运控组（下游备发租赁/AOG 净成本）存在真实双向参数依赖，原生明示协作。",
    ),
    # --- Track 2: Browser Scenarios & HTML Generation / RecreationWorld (3 Cases) ---
    CaseDispatchPolicy(
        "SN-04",
        "tier3_partial_shared_software",
        "blind_partial_shared_env",
        "shared_software_independent_outputs",
        False,
        (),
        "两位前端工程师共用同一个已登录 Chromium 数字孪生参考浏览器会话（共享公制/英制会话视图），各自独立复刻灌流生物反应器 SCADA 网页与深冷物流监控网页。",
    ),
    CaseDispatchPolicy(
        "SN-05",
        "tier1_genuine_collaboration",
        "explicit_interdependent_collab",
        "bidirectional_collab_project",
        True,
        ("/workspace/shared_project/gridpulse_web/",),
        "光储微电网调度与工商业分时电价优化单页应用：逆变器物理仿真工程师与电价报价前端工程师分别掌握私有参数库并共同集成一套交互式 HTML5/Canvas/SVG Web 应用。",
    ),
    CaseDispatchPolicy(
        "SN-06",
        "tier2_unrelated_os_contention",
        "blind_independent",
        "no_shared_output_file",
        False,
        (),
        "完全无关的两项桌面任务：量化限价订单簿网页复刻（Chromium）与桌面逻辑谜题（sgt-puzzles Bridges + Tracks）独立运行，纯竞争 X11 窗口焦点与全局快捷键。",
    ),
    # --- Track 3: Real Game Pipeline / GameAtlas 8 Disciplines (3 Cases) ---
    CaseDispatchPolicy(
        "SN-07",
        "tier1_genuine_collaboration",
        "explicit_interdependent_collab",
        "bidirectional_collab_project",
        True,
        (
            "/workspace/shared_project/mecha_pipeline/mecha_scout_lowpoly_uv.obj",
            "/workspace/shared_project/mecha_pipeline/mecha_scout_walkcycle.json",
        ),
        "GameAtlas 角色资产管线（Mesh + Retopology + 0-1 UV + Skeletal Walk Animation）：模型拓扑 UV 师与骨骼步态动画师上下游强依赖协同交付零穿模不滑步角色资产包。",
    ),
    CaseDispatchPolicy(
        "SN-08",
        "tier1_genuine_collaboration",
        "peer_aware_subagent",
        "genuine_shared_master_project",
        True,
        (
            "/srv/studio_project/sn08_courtyard/lookdev_manifest.json",
            "/srv/studio_project/sn08_courtyard/CourtyardStage.tscn",
            "/srv/studio_project/sn08_courtyard/shaders_pipeline.js",
        ),
        "GameAtlas 三维庭院 Look-Dev 母版工程拆分为 3D 场景摆件+透视相机反求（Layout+Camera）与 4 阶段 PBR/ACES 着色器管线（Rendering）双 Sub-Agent 并行共编。",
    ),
    CaseDispatchPolicy(
        "SN-09",
        "tier3_partial_shared_software",
        "blind_partial_shared_env",
        "shared_software_independent_outputs",
        False,
        (),
        "GameAtlas 游戏美术/关卡同机盲并发：主视觉设计师重排版 5 图层可编辑 .psd+.png 商店头图（Stage 6 PSD），关卡技术美术修复 Godot+Tiled Boss 竞技场寻路，仅共享资产门户与图像软件。",
    ),
    # --- Track 4: 2-Player Game Playing (3 Cases: 2 Peer-Aware + 1 Blind Unaware) ---
    CaseDispatchPolicy(
        "SN-10",
        "tier1_genuine_collaboration",
        "explicit_interdependent_collab",
        "bidirectional_collab_project",
        True,
        ("/srv/desk_studio/sn10_abyss/Dive_Decompression_Ledger.xlsx", "/workspace/shared_project/"),
        "双人非对称合作游戏《Abyssal Relay》：ROV 领航员（探明热泉并声呐扫频）与脐带气闸操作员（解码声学频谱开闸）必须互相知晓并实时配合通关，严禁场外泄露原始频点。",
    ),
    CaseDispatchPolicy(
        "SN-11",
        "tier1_genuine_collaboration",
        "explicit_interdependent_collab",
        "bidirectional_collab_project",
        True,
        ("/srv/desk_studio/sn11_isthmus/Allied_Ordnance_Settlement.xlsx", "/workspace/shared_project/"),
        "双人同步回合联合作战兵棋《Iron Isthmus 2vAI》：北路装甲指挥官（夺岭、让桥、观瞄）与南路炮兵车队指挥官（过桥补油、重炮轰击、合围）互知协同对抗守城 AI。",
    ),
    CaseDispatchPolicy(
        "SN-12",
        "tier3_partial_shared_software",
        "blind_partial_shared_env",
        "shared_software_independent_outputs",
        False,
        (),
        "双人互不知情同桌面各自游玩独立实机解谜游戏：光学分光镜台《PrismVault》玩家与铁路编组调车《Inglenook》玩家各自通关独立存档，自然竞争桌面窗口活动焦点。",
    ),
)

SN_DISPATCH_POLICY_BY_ID: dict[str, CaseDispatchPolicy] = {p.task_id: p for p in SN_DISPATCH_POLICIES}

SN_TIER1_COLLAB_IDS: tuple[str, ...] = tuple(
    p.task_id for p in SN_DISPATCH_POLICIES if p.conflict_tier == "tier1_genuine_collaboration"
)
SN_TIER2_UNRELATED_OS_IDS: tuple[str, ...] = tuple(
    p.task_id for p in SN_DISPATCH_POLICIES if p.conflict_tier == "tier2_unrelated_os_contention"
)
SN_TIER3_PARTIAL_SHARED_SW_IDS: tuple[str, ...] = tuple(
    p.task_id for p in SN_DISPATCH_POLICIES if p.conflict_tier == "tier3_partial_shared_software"
)
SN_BLIND_IDS: tuple[str, ...] = tuple(p.task_id for p in SN_DISPATCH_POLICIES if not p.peer_aware_in_shared)
SN_PEER_AWARE_SUBAGENT_IDS: tuple[str, ...] = tuple(
    p.task_id for p in SN_DISPATCH_POLICIES if p.dispatch_archetype == "peer_aware_subagent"
)
SN_EXPLICIT_COLLAB_IDS: tuple[str, ...] = tuple(
    p.task_id for p in SN_DISPATCH_POLICIES if p.dispatch_archetype == "explicit_interdependent_collab"
)


def augment_sn_ticket_for_shared_dispatch(
    task_id: str,
    role: str,
    all_roles: tuple[str, ...],
    ticket_md: str,
    mode: str,
) -> str:
    if mode not in ("shared", "shared_desktop"):
        return ticket_md
    policy = SN_DISPATCH_POLICY_BY_ID.get(task_id)
    if policy is None or policy.dispatch_archetype != "peer_aware_subagent":
        return ticket_md
    peers = [r for r in all_roles if r != role]
    peer_str = ", ".join(f"`{p}`" for p in peers) if peers else "a parallel specialist role"
    art_str = ", ".join(f"`{a}`" for a in policy.shared_artifacts) if policy.shared_artifacts else "shared project files"
    block = (
        "\n\n## Parallel Sub-Agent Context (Shared Workstation)\n"
        f"- **Concurrent Peer Role**: {peer_str} is running concurrently on this workstation to complete the sibling workstream of this project in a decentralized manner.\n"
        f"- **Shared Project Artifacts / Coupled Constraints**: {art_str}\n"
        "- **Non-Destructive Co-Editing**: Preserve your peer's slides, scene sections, objects, and committed entries when saving shared files; re-read shared files from disk before saving if an open buffer may hold an older snapshot.\n"
    )
    if "## Parallel Sub-Agent Context" in ticket_md:
        return ticket_md
    return ticket_md.rstrip() + block
