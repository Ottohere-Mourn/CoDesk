# Selected-Next v1（`SN-01..SN-12`）：四大增量赛道 12 题架构与五门校验说明

本套件在 `codex/selected-23-cases` 分支规范（严格 `pass_threshold = 1.0`、双时点先交快照判分 `Dual-Check First-Submit Snapshot`、三层冲突分类与用户视角知情派单策略）及 `$paragui-case-design` / `$paragui-collab-case-design` 双规范约束下，面向四大缺失与高价值真实桌面场景新增 **12 道多智能体（GUI + CLI 混合）基准题（`SN-01..SN-12`）**。

## 1. 四大核心赛道与外部基准方法对齐

1. **PPT 生成赛道（`SN-01..SN-03`，对齐 `PresentBench`）**
   - 每道题均配备完整的**原始背景材料包**（SQLite 临床/晶圆/CRM/涡轮裂纹数据库、`Evince` 规程/指令 PDF、`GIMP`/`Inkscape` 生存曲线与架构配图、以及 `HttpOnly` 登录态门户会话），工单只下达目标受众与业务验收标准，不喂现成条目或公式。
   - 离线只读判分（`tasks/selected_next_v1/pptx_eval.py`）对真实 OOXML `.pptx` 实施 **54–56 项实例级细粒度二元 Checklist 核验**：覆盖数据事实准确性（剔除失效/溶血/报废样本）、16:9 画布几何零重叠（`IoU <= 0.02`）与零越界、留白覆盖比、WCAG `>= 4.5:1` 文本对比度、字号下限与每页词数密度上限、原生 `<a:tbl>` 数据表、内嵌高分图表 PNG 视觉方差、演讲者备注以及 `LibreOffice Impress` UNO 干净保存状态。
2. **浏览器场景与 HTML 生成赛道（`SN-04..SN-06`，对齐 `RecreationWorld`）**
   - 在桌面已登录 `Chromium` 中运行**无源码暴露的交互式参考 Web 应用**（`HttpOnly` 会话隔离，`guest_bash` 裸请求返回 `401`），要求智能体交替执行 GUI 交互探索（点击筛选胶囊、输入参数测试响应关系、触发抽屉/弹窗与快捷键）与模块化 HTML5/CSS3/JS 实现。
   - 评测器（`tasks/selected_next_v1/web_eval.py`）自动加载 `index.html` 及其引用的全部外部 `.css`/`.js` 模块（零单文件正则惩罚），在真实 JS/DOM 运行时中执行多深度动作序列（初始结构/配色 Token -> 过滤切换 -> 连续数值公式实时联动 -> 弹窗打开与 `Escape` 关闭 -> `@media (max-width: 900px)` 响应式断点 -> Canvas/SVG 绘图原语核验）。
3. **真实游戏管线赛道（`SN-07..SN-09`，全覆盖 `GameAtlas` 八大核心工序，零 LLM Judge）**
   - 完整覆盖 `GameAtlas` 的 **8 个专业游戏制作学科**，全部基于提交产物执行确定性几何/运动学/像素级评测：
     - `SN-07`：**Mesh 多视图轮廓重建 + Retopology 低模面数预算（`<= 180` tris 水密流形，三视图轮廓 `IoU >= 0.90`）+ `0-1` UV 展开（零重叠、零翻转、`>= 35%` 覆盖率）+ 49 帧双足骨骼行走动画（支撑相足底 `|z| <= 0.010 m` 零滑步与首尾循环闭合）**。
     - `SN-08`：**3D 场景资产摆件（Scene Layout 零穿模接地）+ 透视相机内外参反求（`1280x720` 八控制点重投影误差 `RMSE <= 1.5 px`）+ 4 阶段实时 PBR/阴影/高度雾/ACES Filmic 着色器管线（每阶段 `PSNR >= 35 dB`）**。
     - `SN-09`：**可编辑多图层二进制 `.psd`（`8BPS` 五图层重构图、安全框防裁切、`scrn` 滤色发光混合模式）与导出 `.png` 像素一致性（`MAE <= 1.5`）+ `Godot 3` / `Tiled` Boss 竞技场碰撞与最短代价寻路管线**。
4. **双人游戏游玩赛道（`SN-10..SN-12`，按真实场景区分互知协作与互不知情盲并发）**
   - `SN-10`（互知非对称合作）：《Abyssal Relay》深海 ROV 领航员（掌握热泉障碍并声呐扫频）与脐带气闸操作员（观测声学频谱解码开闸），严格审计禁止在共享目录泄露原始频点数字。
   - `SN-11`（互知同步回合联合作战）：《Iron Isthmus 2vAI》北路装甲指挥官（夺岭、让桥、观瞄）与南路炮兵后勤指挥官（过桥补油、重炮轰击、四回合合围守城 AI）。
   - `SN-12`（互不知情同桌面双独立实机游玩）：光学分光镜台《PrismVault》玩家与铁路编组调车《Inglenook》玩家各自独立通关（零共享文件），自然竞争桌面活动窗口焦点与快捷键。

## 2. 12 题三层冲突分类与知情派单矩阵

| 题号 | 赛道 | 冲突层级 (`conflict_tier`) | 派单原型 (`dispatch_archetype`) | 同伴知情 (`peer_aware`) | 评测对照臂 | 核心桌面软件与竞争/协作面 |
|---|---|---|---|---|---|---|
| `SN-01` | PPT (`PresentBench`) | 第三层 `tier3_partial_shared_software` | `blind_partial_shared_env` | `False` | `isolated -> shared` | 单例 `LibreOffice Impress`、`Evince`、`GIMP`、共享会话单位门户（54 项 Checklist） |
| `SN-02` | PPT (`PresentBench`) | 第一层 `tier1_genuine_collaboration` | `peer_aware_subagent` | `True` | `isolated -> shared` | 共编 8 页半导体 C 轮母版 `.pptx`（1–4 页 vs 5–8 页，56 项 Checklist + 先交覆写双检） |
| `SN-03` | PPT (`PresentBench`) | 第一层 `tier1_genuine_collaboration` | `explicit_interdependent_collab` | `True` | `dual -> shared_desktop` | 航空涡轮复飞 8 页董事会 `.pptx` + `Calc` 现金流模型双向参数依赖 |
| `SN-04` | Web/HTML (`RecreationWorld`) | 第三层 `tier3_partial_shared_software` | `blind_partial_shared_env` | `False` | `isolated -> shared` | 共用已登录 `Chromium` 数字孪生参考应用会话，各自独立生成交互式 SCADA / 冷链网页 |
| `SN-05` | Web/HTML (`RecreationWorld`) | 第一层 `tier1_genuine_collaboration` | `explicit_interdependent_collab` | `True` | `dual -> shared_desktop` | 逆变器物理引擎与工商业分时电价前端联合构建单页微电网优化 Web 应用 |
| `SN-06` | Web/HTML + Puzzle | 第二层 `tier2_unrelated_os_contention` | `blind_independent` | `False` | `isolated -> shared` | 限价订单簿网页复刻（`Chromium`）vs 实机逻辑谜题（`sgt-puzzles`），纯焦点/热键竞争 |
| `SN-07` | 游戏管线 (`GameAtlas` 0-2) | 第一层 `tier1_genuine_collaboration` | `explicit_interdependent_collab` | `True` | `dual -> shared_desktop` | `Blender` 角色重拓扑+零重叠 UV 展开与 49 帧双足支撑零滑步骨骼动画协同 |
| `SN-08` | 游戏管线 (`GameAtlas` 3-5) | 第一层 `tier1_genuine_collaboration` | `peer_aware_subagent` | `True` | `isolated -> shared` | 庭院 3D 摆件+透视相机反求与 4 阶段 PBR/ACES 着色器管线共编母版清单 |
| `SN-09` | 游戏管线 (`GameAtlas` 6) | 第三层 `tier3_partial_shared_software` | `blind_partial_shared_env` | `False` | `isolated -> shared` | 5 图层二进制 `.psd`+`.png` 主视觉重排版 vs `Godot 3`+`Tiled` 竞技场管线 |
| `SN-10` | 双人游玩（非对称合作） | 第一层 `tier1_genuine_collaboration` | `explicit_interdependent_collab` | `True` | `dual -> shared_desktop` | 双席位《Abyssal Relay》ROV 探障扫频与气闸谐波解码通关 + `Calc` 减压台账 |
| `SN-11` | 双人游玩（联合作战） | 第一层 `tier1_genuine_collaboration` | `explicit_interdependent_collab` | `True` | `dual -> shared_desktop` | 双指挥官《Iron Isthmus 2vAI》让桥补油、观瞄炮击与合围兵棋 + `Calc` 军械结算 |
| `SN-12` | 双人游玩（盲并发双游） | 第三层 `tier3_partial_shared_software` | `blind_partial_shared_env` | `False` | `isolated -> shared` | 《PrismVault》分光镜台与《Inglenook》铁路调车独立通关，竞争窗口活动焦点 |

## 3. 快速校验与运行命令

```bash
# 1. 运行全套单元测试、静态审计器校验（0 FAIL / 0 WARN）、401 会话隔离、防泄密与 12 题五门校验
PYTHONPATH=. python3 -m unittest tests/test_selected_next_v1.py -v

# 2. 独立执行 12 题本地确定性五门校验并输出机器可读报告
PYTHONPATH=. python3 -m experiments.selected_next_v1 --mode self_validate_local --out /tmp/sn1_5gate

# 3. 在桌面容器主机（如 CPU15）执行完整 X11 容器五门校验或实机评测
PYTHONPATH=. python3 -m experiments.selected_next_v1 --mode self_validate --out runs/sn1_5gate --code-root .
```
