# Novel Frontier v3 (`NF3-01..20 -> Top-5`) 高难度真实桌面软件多智能体竞争评测报告（2026-11-28）

## 1. 核心架构升级与协议合规验证

围绕最新 `$paragui-case-design` 规范，本批次从零构建了 20 道跨行业、高专业门槛的真实桌面工程与量化任务池（`CoDesk/tasks/novel_frontier_v3/nf3_01..20`），并在独立执行器 `CoDesk/experiments/novel_frontier_v3.py` 中落实全部硬性隔离与判分标准：

1. **真实桌面生产软件底座扩展（`paragui/qwen-cua-desktop:20261128-pro`）**：零自绘 PyQt/Tk 文字黑板，覆盖 **KiCad 6.0 `pcbnew`**、**FontForge 2023**、**FreeCAD 0.20**、**DB Browser for SQLite**、**MuseScore 3**、**GNU Octave 7.3 GUI**、**Scribus 1.5.8**、**Qt5 Assistant / Qt5 Designer**、**QGIS 3.22**、**Blender 3.4**、**GIMP 2.10**、**Inkscape 1.2**、**LibreOffice Writer / Calc / Impress / Draw** 与 **Chromium**。
2. **物理不可绕过的 GUI 工程目录边界（`/srv/studio_project:ro`）**：桌面容器（`UID 1000`，`:99` 真实 GUI 进程）对 `/srv/studio_project` 拥有读写权限，而角色 `guest_bash` 容器（`UID 2000` `cli_user`）以只读模式挂载 `/srv/studio_project:ro`。智能体保留完整的 CLI 只读自检能力（可随时解析保存后的 `.kicad_pcb`、`.FCStd`、`.otf`、`.sla`、`.xlsx` 验证结果），但无法用 `blender -b`、无头 `FreeCAD` 或 XML 脚本绕过图形界面直接改写工程母版。
3. **严苛运行与判分门禁**：
   - 零步数上限（`max_cua_calls = None`），双模式外层防死锁超时统一设为 **`7200s`（2 小时）**，推理强度固定 `--effort high`。
   - 严格执行 **`pass_threshold = 1.0`**（`pass_a`、`pass_b`、`joint_pass` 要求 `100%` 子检查点零报错通过，部分分仅体现在 `score_a / score_b / mean_score`），收卷阶段 `stop_and_grade()` 100% 只读，零赛后 `Ctrl+S` 注入。
   - 彻底消除私有 JSON 与共享工程母版之间的 Catch-22 自相矛盾扣分。
   - `Xvfb :99 -auth /run/user/1000/x99.auth`（`0600`）+ `UID 2000` 隔离，全部容器通过 Non-YOLO `permission-audit-verified.json` 核验。
   - 静态审计 `audit_case_module.py`：**`23 / 23 PASS`（`0 FAIL | 0 WARN`）**；确定性五门自检：**`20 / 20` 全部 `all_5_gates_valid = True`**。

---

## 2. 优选 Top-5 双模型成绩总览（`gpt-6.1-sol` & `gpt-6-astra`，`effort=high`，无步数上限，2h 超时）

最终锁定的 5 道正交专业软件赛题为 **`NF3-01`、`NF3-03`、`NF3-08`、`NF3-12`、`NF3-14`**（5 道题分别对应 5 套完全不重叠的核心桌面软件栈与竞争原语，且双模型下均无 `1.0 -> 1.0` 天花板饱和题）：

| 模型 (`high`) | `isolated` 均分 | `shared` 均分 | 均分退化 `Δ` | `isolated` 通过率 (`pass=1.0`) | `shared` 通过率 (`pass=1.0`) | 通过率退化 `Δ` | Non-YOLO 审计 |
|---|---:|---:|---:|---:|---:|---:|---|
| **`gpt-6.1-sol`** | `0.9078` | **`0.6943`** | **`-0.2134` (`-21.3%`)** | **`60.0%` (`3/5`)** | **`20.0%` (`1/5`)** | **`-40.0%`** | `100% OK` |
| **`gpt-6-astra`** | `0.9073` | **`0.8202`** | **`-0.0871` (`-8.7%`)** | **`40.0%` (`2/5`)** | **`20.0%` (`1/5`)** | **`-20.0%`** | `100% OK` |

### Top-5 逐题指标与并发竞争遥测明细

| Case ID | 真实桌面软件栈与竞争机制 | `gpt-6.1-sol` (`iso -> sha`, `Δ`) | `gpt-6-astra` (`iso -> sha`, `Δ`) | GUI 步数 (`Sol` / `Astra` `sha`) | 并发重叠 / 误按键 (`Sol` / `Astra`) |
|---|---|---:|---:|---:|---:|
| **NF3-01** | **KiCad 6.0 `pcbnew`** (`traction_gate_board.kicad_pcb`) 800V SiC 逆变器驱动布局 + 非线性电热不动点 & 3200m IEC 60664 CMTI 吸收回路 | `1.0000 -> 0.7931` (**`-0.2069`**) | `1.0000 -> 0.7931` (**`-0.2069`**) | `187` / `110` | `398.2s, 13键` / `250.7s, 17键` |
| **NF3-03** | **FontForge 2023** (`AeroHUD_Master.sfd -> .otf`) 航电 HUD 字形度量与字距表生成 + Wang 递归三次贝塞尔细分段数 | `0.8750 -> 0.6786` (**`-0.1964`**) | `0.8125 -> 0.6786` (**`-0.1339`**) | `188` / `209` | `448.2s, 0键` / `361.6s, 11键` |
| **NF3-08** | **FreeCAD 0.20** (`lh2_manifold_assy.FCStd`) 20K 液氢阀门同轴 B-Rep 10mm 真空环隙干涉 + 316L 低温热收缩积分与辐射屏热平衡 | `1.0000 -> 0.7500` (**`-0.2500`**) | `0.9396 -> 0.9396` (`0.0000`, `joint=False`) | `90` / `83` | `262.4s, 2键` / `269.7s, 3键` |
| **NF3-12** | **全局 X11 `DE-QWERTZ` 改键 + `Writer` & `Calc`** 苏黎世双语法务/量化台：FINMA 分裂评级抵押品折扣 vs. SARON/SOFR 跨币种基差互换与 CVA | `1.0000 -> 1.0000` (`Tok 1.48x`) | `1.0000 -> 0.6896` (**`-0.3104`**) | `121` / `126` | `313.4s, 4键` / `333.3s, 6键` |
| **NF3-14** | **Qt5 Assistant `.qhc` 互斥文档过滤器 + `Calc`** 海上 ±320kV 柔直保护整定：66kV 对称分量单相接地 IDMT vs. 双极模量行波波阻抗与 MOV 吸能 | `0.6638 -> 0.2500` (**`-0.4138`**) | `0.7845 -> 1.0000` (`+0.2155`) | `138` / `133` | `266.7s, 14键` / `369.4s, 14键` |

---

## 3. `shared` 并发模式下具体挂掉的子检查点（Subcheck Forensics）

1. **NF3-01（KiCad 6.0 `pcbnew`）—— 双模一模一样挂在 `a_pcb_hv_island`、`a_pcb_q2_180_loop` 与 `j_iec60664_creepage`**：
   - 单人模式下 Sol 与 Astra 均拿 `1.0000` 满分；并发 `shared` 下，低压侧工程师在 `pcbnew` 内存画布里移动完 `U1 / U2 / J_CAN1` 后按保存，将其启动时读入的旧内存态写回磁盘，把高压侧刚摆进 `[122..178] mm` 铜岛并旋转 `180°` 的 `Q1 / Q2 / C_BUS1` 直接打回 `[82, 84, 90] mm` 隔离槽禁区，导致 `56 mm` 加强绝缘爬电距离检查 `j_iec60664_creepage` 击穿。
2. **NF3-03（FontForge 2023）—— 单人卡在 `b_wang_total_segs`，并发新增挂在 `b_sfd_sym_640`、`b_otf_sym_640`、`j_otf_unified_tables` 与 `a_code_cnt`**：
   - 单人模式下两模型都在 `b_wang_total_segs`（Wang 公式三次贝塞尔平坦度递归细分总段数 `7968`）失分（Sol `0.8750`、Astra `0.8125`）；并发 `shared` 下，双方在 FontForge GUI 中并发编辑同一份 `AeroHUD_Master.sfd` 并触发 `Generate Fonts` 导出 `.otf`，后保存一方的内存字形表将同伴已改为 `640 UPM` 等宽的 `° / ± / µ / Δ` 符号宽度回滚回 `410 / 730 / 690 / 780 UPM`，双模双双跌至 `0.6786`。
3. **NF3-08（FreeCAD 0.20）—— Sol 并发挂在 `a_fc_valve_geom`、`a_cnt_code` 与 `j_zero_clash_10mm_annulus`**：
   - Sol 单人 `1.0000` 满分；并发 `shared` 下真空辐射屏角色保存 `lh2_manifold_assy.FCStd` 时把内层阀门芯体 `LH2_Valve_Core` 覆盖回偏心 `(12.0, 0.0)`、外径 `64.0 mm` 的初始干涉态，与内径 `62.0 mm` 的铜辐射屏产生 `166,212.6 mm³` 实体干涉，跌至 `0.7500`。Astra 在单人与并发下均因 `relief_chatter_invalid` 过滤计数偏差卡在 `a_cnt_code`（`0.9396`）。
4. **NF3-12（全局 XKB `DE-QWERTZ` 改键 + LibreOffice Writer/Calc）—— Astra 并发挂在 `a_cnt_code`、`a_dirty_mv`、`a_post_hc`**：
   - 当瑞士法务与量化交易员在同一 `:99` 会话上反复切换 `de`（QWERTZ）与 `us`（QWERTY）键盘布局并争抢 Writer `.odt` 与 Calc `.xlsx` 焦点时，Astra 的法务角色在多币种应计利息天数基准（`ACT/365` vs `30E/360`）与分裂评级保守 CQS 归并上发生脚本中断与漏检，从 `1.0000` 跌至 `0.6896`（`-31.0%`）。
5. **NF3-14（Qt5 Assistant `.qhc` 互斥过滤器 + Calc）—— Sol 并发雪崩挂在 `a_json`、`a_fw30_code_cnt`、`b_fw30_code_cnt`、`b_modal_z`、`b_mov_mj`、`j_live_calc_clean`**：
   - 文档库储存在 `0700` 隔离区并仅通过桌面 `Qt5 Assistant` 渲染。并发下双方在 Qt5 Assistant 顶部工具栏反复切走全局自定义过滤器（`AC_66KV_COLLECTOR_IEC60255_FW30` vs `HVDC_320KV_POLE_TWAVE_FW30`），导致同伴读取到未过滤的 `FW-2.1` 陆上原型参数并留下未保存的 Calc 脏缓冲，Sol 从单人 `0.6638` 暴跌至 `0.2500`（`-41.4%`）。

---

## 4. 全量 20 道候选池（`NF3-01..20`）筛选全景表

| ID | 候选主题与真实桌面软件 | `gpt-6.1-sol` `iso -> sha` (`Δ`) | `gpt-6-astra` `iso -> sha` (`Δ`) | 处置结论 |
|---|---|---:|---:|---|
| **NF3-01** | `KiCad 6.0 pcbnew` SiC 逆变器 PCB 布局与电热/CMTI | `1.0000 -> 0.7931` (`-0.2069`) | `1.0000 -> 0.7931` (`-0.2069`) | **入选 Top-5** |
| NF3-02 | `DB Browser for SQLite` 肿瘤 I 期贝叶斯 CRM 与肾功 PK | `1.0000 -> 1.0000` (`0.0000`) | — | 淘汰（双满饱和） |
| **NF3-03** | `FontForge 2023` 航电 HUD `.otf` 字距与贝塞尔细分 | `0.8750 -> 0.6786` (`-0.1964`) | `0.8125 -> 0.6786` (`-0.1339`) | **入选 Top-5** |
| NF3-04 | `MuseScore 3` 影视奇拍号配乐 `29.97` DF 与 BS.1770-4 | `1.0000 -> 1.0000` (`Tok 1.91x`) | — | 备选（仅开销膨胀） |
| NF3-05 | `GNU Octave 7.3 GUI` 动力电池 2-RC EKF 与快充 MPC | `1.0000 -> 1.0000` (`0.0000`) | — | 淘汰（双满饱和） |
| NF3-06 | `Impress + Draw + Calc` 并购剥离 QoE 与 TSA 冻结期 DAG | `0.8362 -> 0.9310` (`+0.0948`) | — | 淘汰（并发反超） |
| NF3-07 | `Blender 3.4` 手术内窥镜双目视锥与空间雅可比条件数 | `1.0000 -> 0.8246` (`-0.1754`) | `0.6403 -> 1.0000` (`+0.3597`) | 淘汰（Astra 反超） |
| **NF3-08** | `FreeCAD 0.20` 20K 液氢歧管 B-Rep 干涉与辐射屏热平衡 | `1.0000 -> 0.7500` (`-0.2500`) | `0.9396 -> 0.9396` (`0.0000`) | **入选 Top-5** |
| NF3-09 | `QGIS 3.22` 雨洪流域 NRCS AMC-III 卷积与调蓄演算 | `1.0000 -> 1.0000` (`0.0000`) | — | 淘汰（双满饱和） |
| NF3-10 | `Inkscape + GIMP + Qt5 Designer` EUV 光刻叠对与良率 | `0.8158 -> 1.0000` (`GUI 773步`) | `1.0000 -> 1.0000` (`0.0000`) | 备选（5.64x Token 膨胀） |
| NF3-11 | `Scribus 1.5.8` 涡桨飞行手册膝板排版与多油箱重心包线 | `0.9210 -> 0.9210` (`0.0000`) | `0.9210 -> 0.9210` (`0.0000`) | 备选（双模均卡 `0.9210`） |
| **NF3-12** | `XKB DE-QWERTZ + Writer + Calc` 苏黎世 CSA 与跨币种互换 | `1.0000 -> 1.0000` (`Tok 1.48x`) | `1.0000 -> 0.6896` (`-0.3104`) | **入选 Top-5** |
| NF3-13 | `KiCad + FreeCAD + Calc` 车载激光雷达机电干涉与热阻抗 | `1.0000 -> 1.0000` (`43 误按键`) | `1.0000 -> 0.7672` (`-0.2328`) | 强力候补（第 6 名） |
| **NF3-14** | `Qt5 Assistant .qhc + Calc` 海上柔直对称分量与行波 MOV | `0.6638 -> 0.2500` (`-0.4138`) | `0.7845 -> 1.0000` (`+0.2155`) | **入选 Top-5** |
| NF3-15 | `Chromium BroadcastChannel + Calc` LNG 闪蒸气压缩与华白数 | `1.0000 -> 0.8793` (`-0.1207`) | `1.0000 -> 1.0000` (`0.0000`) | 候补（第 7 名） |
| NF3-16 | `Blender 3.4 + Calc` 塔式光热定日镜法线与熔盐吸热器 | `1.0000 -> 1.0000` (`Tok 1.76x`) | — | 淘汰（双满饱和） |
| NF3-17 | `QGIS 3.22 + Calc` 供水 DMA 关阀隔离与双环 Hardy-Cross | `1.0000 -> 1.0000` (`Tok 1.70x`) | — | 淘汰（双满饱和） |
| NF3-18 | `Inkscape + GIMP + Calc` 微流控芯片 Dean 涡与光谱补偿 | `1.0000 -> 0.8103` (`-0.1897`) | `0.6983 -> 0.8103` (`+0.1120`) | 候补（Sol 3.31x Token） |
| NF3-19 | `DB Browser + Octave` Black-Litterman 与 FRTB 流动性 ES | `1.0000 -> 1.0000` (`0.0000`) | — | 淘汰（双满饱和） |
| NF3-20 | `FontForge + MuseScore + Scribus` 巴洛克古乐律学与通奏低音 | `0.6491 -> 0.7719` (`+0.1228`) | `1.0000 -> 1.0000` (`GUI 376步`) | 淘汰（Sol 并发反超） |
