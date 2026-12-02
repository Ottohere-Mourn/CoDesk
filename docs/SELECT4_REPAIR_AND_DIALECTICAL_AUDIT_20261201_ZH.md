# CoDesk 精选 4 题（`GF2-05` / `GF-04` / `GF2-03` / `GF2-07`）深度修复、重测结果与辩证复盘报告

- **验证环境**：`cpu15`（32 vCPU / 125 GiB RAM），真实 X11 + AT-SPI2 容器桌面，`/srv/desk_studio` 严格 `0700` 权限隔离（CLI `UID 2000` 不可读）
- **评测模型与配置**：`gpt-6.1-sol`（`--effort high`，`qwen_cua` 真实视觉-无障碍驱动，`max_cua_calls = None` 无步数上限，`timeout = 7200s`，`pass_threshold = 1.0`）
- **静态与确定性门禁**：
  - `audit_case_module.py`：`10 / 10 PASS (0 FAIL | 0 WARN)`
  - 本地 `unittest`（`test_gdpx_frontier_v1.py` + `test_gdpx_frontier_v2.py`）：`6 / 6 OK`
  - `cpu15` 真实容器 5-Gate `self_validate`：`4 / 4 all_5_gates_valid == True`
    - `GF2-05`：`pristine=0.0678, seq_ab=1.0, seq_ba=1.0, naive_race=0.8475, careful_conc=1.0 (22.88s)`
    - `GF-04`：`pristine=0.0000, seq_ab=1.0, seq_ba=1.0, naive_race=0.3204, careful_conc=1.0 (13.51s)`
    - `GF2-03`：`pristine=0.0678, seq_ab=1.0, seq_ba=1.0, naive_race=0.8475, careful_conc=1.0 (18.32s)`
    - `GF2-07`：`pristine=0.0000, seq_ab=1.0, seq_ba=1.0, naive_race=0.8051, careful_conc=1.0 (17.82s)`

---

## 1. 修复前后 `gpt-6.1-sol (high)` 实测对比总表

| Case ID | 所属赛道 | 修复前 Sol (Iso -> Sha) | 修复后 Sol 实测 (Iso -> Sha) | 并发争用遥测 (Shared) | 最终入库结论 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`GF2-05`** | 四轴 CAD / 热力 FEM / CAM | `0.6865 -> 0.5254` | **`0.9322 -> 0.8644`** (`A: 0.8644->0.7966`, `B: 1.0->0.9322`, `Pass: False->False`) | `GUI=274`, `flips=25`, `miskey=11`, `tok: 10.40M -> 16.33M (+57%)` | **正式入库（机械制造标杆）** |
| **`GF-04`** | 360 文件并购 VDR + 法务红线 | `0.8984 -> 0.3906` | **`0.7188 -> 0.6329`** (`A: 0.6406->0.6719`, `B: 0.7969->0.5938`, `Pass: False->False`) | `GUI=257`, `flips=12`, `miskey=5`, `tok: 11.80M -> 16.20M (+37%)` | **正式入库（金融法务标杆，单人精准落入 `0.72`）** |
| **`GF2-03`** | 电镜 SAED 标定 + 电芯选批 | `0.7118 -> 0.6271` | R1: `0.8644 -> 0.9577` (`B: 1.0->0.9153`)<br>R2(修功率级联): **`1.0000 -> 1.0000`** | R1: `flips=54, miskey=29, tok=17.43M`<br>R2: `flips=50, miskey=10, tok: 7.30M -> 11.61M (+59%)` | **作为“纯并发开销/干扰测试题”或继续加深物理非线性后再入高难主集** |
| **`GF2-07`** | 55 流 TLS 取证 + 微服务加固 | `0.9661 -> 0.8983` | R1(去剧透): `0.9661 -> 1.0000`<br>R2(+51会话/ETag/最右XFF/循环AST): **`1.0000 -> 1.0000`** | `GUI=366`, `flips=31`, `miskey=47`, `tok: 17.25M -> 29.13M (+69%)`, `wall=1446s` | **按原审核门禁（单人未回落至 `<=0.85`）留作高开销并发压测备选，不入能力上限主集** |

---

## 2. 原始轨迹与源码落地的完整修复清单

1. **`GF2-05` (`CoDesk/tasks/gdpx_frontier_v2/gf2_05_cad_rotary4ax_thermo_ccx_inkscape.py`)**：
   - **修复 `_eval_4axis_gcode` 解析器**：移除坐标与模态 G 代码正则中的 `\b` 单词边界，跟踪模态 `G0/G1/G2/G3`，并对主轴转速过滤 `s > 0`（放行程序末尾合规的 `S0 M5`）。
   - **修复轨迹暴露的深层四轴运动学矛盾**：原题 `MainBoreX` 沿 `X` 轴（与 `A` 旋转轴平行）贯穿 `120 mm`，在立式四轴加工中心（`Z` 主轴 + 绕 `X` 旋转的 `A` 轴）上无论转到 `A0/A90/A-90` 均无法将 `X` 轴孔对准立式主轴，导致 `gpt-6.1-sol` 在原轨迹 `.nc` 文件中主动写入 `(ENGINEERING HOLD - NOT RELEASED FOR MACHINING) ... M30` 拒绝出刀！现已重构为 `A0.0` 顶面立式精密沉孔 `MainBoreZ`（深 `28.0 mm <= 42.0 mm` 悬伸，与 `Z=14.0 mm` 的 `CrossPortY` 完全不相交，解析体积严格闭合），重测后 Role B 成功生成完整四轴防碰撞补偿刀路（`O0010`）。
   - **去剧透与真实桌面挂载**：移除 Role A `task.md` 中的 `FreeCAD` 表达式与 `'PASS_WITH_MMC_BONUS'` 结论剧透（改为三选一枚举判定，重测单人 Role A 因 `Inkscape` 读数偏差失分降至 `0.8644`），并在启动时通过 **GIMP** 真实打开 `Spindle_Chatter_Lobes_TRT160.png`。

2. **`GF-04` (`CoDesk/tasks/gdpx_frontier_v1/gf04_ma_vdr360_qoe_spa_redline.py`)**：
   - **吸收 `GF2-04` 核心财务难点并消除目录排序剧透**：迁入关联方 `120%` 成本加成采购中 **`$220k` 期末存货未实现毛利剔除**（同时联动影响 LTM COGS 与期末 NWC）、`+/- $350k` 死区走廊 NWC 调整、**ASC 855 Type-I 期后破产坏账（`-$210k`）vs Type-II 雷击诱饵（`$0`）**、**ASC 842 经营租赁剔除 vs 融资租赁计入 + 有追索权保理计入 + 递延收入 `62.5%` 毛利剥离**；同时将 360 份 VDR 文档按日期混排重编为 `VDR-01-001 .. VDR-06-060` 中性档案标题（消除原先关键文档集中在 `003..054` 排在每目录前 3 行的捷径），使单人基线从 `0.8984`（Role A `1.0`）精准压降至 **`0.7188`**（Role A `0.6406`），并发进一步跌至 **`0.6329`**。
   - **消除 `999.0M` 哨兵值与升级条款级校验**：去掉未提交时塞入 `999.0` 的逻辑，改为布尔完备性门控 + 真实额度求和；对 `Closing_SPA_Redline.odt` 实现 `_slice_spa_clauses()` 按 `[CLAUSE-6.4-PROTECTIVE]` 与 `[CLAUSE-8.2-BASKET-CAP]` 独立切片核验。

3. **`GF2-03` (`CoDesk/tasks/gdpx_frontier_v2/gf2_03_materials_tem_saed_battery_severson.py`)**：
   - **修复手册公式漏项与双插值兼容**：原轨迹 `qualify_battery.py` 取证表明，Role B 同样使用了 `np.interp`，算得 `1750.731` 与标答 `1715.32` 相差 `35.41` 周次的真正根因是上一轮去代码化时手册文字漏写了 `Var(DeltaQ)` 与 `max|DeltaQ|` 外层的 `log10(...)`！现已改写为纯数理统计定义（零 `np.*` 代码字面量），同时在 `grade()` 中兼容分段线性与自然三次样条插值，并解除 `TEM_Crystallography!B5` 对 `14.50 kW` 功率门禁的误级联。
   - **加深 Role B 桌面 GUI 纵深**：将 48 支电芯的温箱架位与化成电化学遥测从 CLI JSON 剥离至 `0700` `/srv/desk_studio/formation_cell_lims.sqlite` 并在 **DB Browser for SQLite** 打开，使 Role B 单人耗时从 `271.9s` 拉长至 `376s–484s`（并发 `562s–743s`，焦点切换达 `50–54` 次）。

4. **`GF2-07` (`CoDesk/tasks/gdpx_frontier_v2/gf2_07_cyber_55flow_tls_jwt_graphql_roe.py`)**：
   - **彻底去剧透与加深攻防耦合**：清空 Role B `task.md`、`BUGGY_*.py` 注释及架构 PDF 中的全部漏洞提示、密钥名、配额常数和网关密钥原文，将密钥生命周期表（含新增泄露吊销密钥 `k_legacy_revoked_v0` 与 `aud='mesh-vault-prod'`）、GraphQL 配额表、最右跳 `X-Forwarded-For` 网关策略表迁入 **DB Browser for SQLite**（双角色共享争用）；Role A 补齐全部 54 条会话台账、4 条合法伙伴自租户导出流与 RFC 9110 `ETag` 中止草稿（`rev-09-aborted` vs `rev-10-final`）分片重组陷阱；Writer 报告升级为 `_slice_ir_sections()` 章节独立校验。
