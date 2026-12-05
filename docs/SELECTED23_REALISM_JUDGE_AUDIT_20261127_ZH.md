# Selected-23：任务真实性与 Judge 审核（2026-11-27）

**结论：不建议把当前 23 题整体标成「真实工作流、严格判分」。** `pass_threshold=1.0` 只能保证已实现的检查全过，不能保证业务交付正确。能直接证明问题的不是通过率高，而是：没有页面的截屏集拿到整题满分、缺主要工作表的交付拿到角色满分、重复同一场答辩拿到全部日历分。相反，若干逼真的任务值得保留，只需把 Judge 从查字符串换成验交付物。

**范围与方法。** 按 `tasks/curated_23cases_v1/registry.py:11` 的 23 个 ID，核对双方工单、建场、实际 `grade()`、家族入口、92 份顶层轨迹报告，以及本地 Freehand 汇总与论文取数代码。基线为 `codex/selected-23-cases` 工作树（HEAD `523f8ca`）；Freehand 和论文文件按当前工作树检查，不假定它们属于该提交。`CONC-01..08` 不在本次范围。14 个现有测试全过；静态扫描按源模块报 8 个 FAIL，其中历史步数/超时值被精选入口 `tasks/curated_8cases_v1/registry.py:92` 覆盖，**不**据此认定当前 8 题都有步数上限。下列反例用临时文件、未跑模型；没有重放 92 局或重跑桌面五关，也不据此指称历史模型使用了捷径。

## 1. 已实测：坏交付物能得多少分

| Case | 对照实验（其余输入的处理） | 当前 Judge 的实际结果 | 应验证什么 |
|---|---|---|---|
| **RBS3-02** | 保持 QA 和场景清单数值正确；四个断点各交一张纯色图，八个场景只交背景加色带，并用它们合成 GIF。没有打开网页，也没有任何账单、场景文字或遥测画面。 | 直接调用原 `grade()`：**A=1.0，B=1.0，`joint_pass=True`，零错误**。检查只抽色带/背景像素；GIF 查规格和帧数，不核对场景。`tasks/rb_osw2_synth_v3/rbs3_02_cdp_live_frames_vs_8scene_sweep.py:409`、`:441`、`:461`。 | 按断点检查真实页面区域、可读订单或场景代码；逐帧核对 GIF 与提交的场景图，并保留允许字体/缩放差异的容差。 |
| **NF2-05** | A 交正确 JSON；工作簿只留 `Control` 标记，整个 `BusSummary` 都不存在；没有匹配的在线 Calc 文档。 | 原 `grade(..., active_roles=(A,))` 给 **`score_a=1.0, pass_a=True`**。SOP 列出 B2:B7，Judge 不读这些业务格；找不到在线文档时同步初值仍是 True。`tasks/novel_frontier_v2/nf2_05_qtassistant_arinc429_flight_calc.py:307`、`:411`、`:423`。 | 从保存的工作簿读 B2:B7，与独立计算及 JSON 对照。另区分「正常关闭」「干净打开」「探针不可用」。 |
| **RBS2-06** | `.ics` 中同一条 `DEF-01` 重复 12 次，不写 `SUMMARY`、`DTEND`，没有其余 11 人的事件。 | 原 `grade()` 的 **5/5 个 `a_ics_*` 全 True**；这是日历子项，不是整题满分。循环累计命中次数，不校验 UID 唯一性和题面要求的字段。`tasks/rb_osw2_synth_v2/rbs2_06_maildesk_ics_vs_calc_contracts.py:375`、`:573`。另按当前 fixture 穷举约束，排程确实唯一；问题不是参考排程排斥了另一种合法解。 | 用日历解析器并要求 UID 集合与数据库一一对应，逐项核对人名、房间、起止时间。 |
| **AW-14 / NF-14** | 两张分别符合尺寸的黑图，每张只改三个像素；没有显微图像或 Blender 渲染。 | AW-14 的尺寸和图层两个判据均 True；NF-14 的尺寸及红/绿/青检测全部 True。**只证明图像子项**，NF-14 的几何与射线检查仍有效。`tasks/authentic_workstation_v1/aw14_gimp_crop_layers_inkscape_poster.py:350`；`tasks/novel_frontier_v1/nf14_blender_gui_surgical_trocar_dhf.py:483`。 | AW 按源图遮罩/区域核对导出，NF 把标记在场景中的投影位置与图中的连通区域对应，或在独立副本重渲染比对。 |

## 2. 比单题更影响结论的口径问题

1. **同一批 Freehand 有三种通过数。** 原汇总报 **18/23**，其中 `NF-11=0.9254`、`NF-14=0.9480`、`NF2-15=0.9345` 都标 PASS（`docs/SELECTED23_FREEHAND_SOL61_SHARED_20261125.md:22`）。只按归档的 A、B、mean 是否全为 1 计是 **15/23**；论文报 **19/23**：取数脚本把 4 题的指定子项直接置 True，然后重算布尔值，**不是运行新版 Judge 重评产物**；表格还写死了 `82.6`。见 `paper_figures/paper_style_and_data.py:291`、`:306`、`:598`，`paper_figures/paper_summary_metrics.json:98`。删除此前不该存在的检查是合理的，但调整仍有效的数值/尺寸检查不能无条件放行。三者都不应被直接当作新版重评真值。
2. **原始轨迹与重判标签需要分层。** 检查了 92 份顶层报告，未见顶层 PASS 同时有顶层错误或失败子项；但 42 个 `isolated` 局共 84 份有角色明细，对应活动角色的 `(score, pass)` 有 **20/84** 与顶层不同。例如 NF-11 Sol A 的 `iso_biologics_stability_qa/grade.json` 为 `0.8507 / True`，顶层为 `1.0 / True`。差异可以来自已公开的纠错或阈值升级，不等于要把旧分改回去；问题在于消费者读不同层就得到不同口径。`tests/test_selected_23cases_branch.py:37` 检查的是静态阈值写法及顶层历史记录，不是交付物回归或跨版本溯源。
3. **同名的 `mean_score` 和 baseline 并不等价。** EC-01、EC-03 每角色只有 0 或 1；因此 `0.5` 表示一方全过，不能解释为做对一半功能。AW 的 joint 只决定联合通过，不计入角色连续分；有 joint 的 NF/NF2 则把 joint 加进两位角色的分母。见 `tasks/curated_8cases_v1/registry.py:180`，`tasks/authentic_workstation_v1/common.py:115`，`tasks/novel_frontier_v1/common.py:127`，`tasks/novel_frontier_v2/common.py:115`。46 个历史对照局是 **42 isolated + 4 seq_ab**，后 4 局为 EC 两题 × 两模型；论文取数在 `paper_figures/paper_style_and_data.py:213` 合并为 isolated。另外，当前 Curated-8 runner 对共享工作区的 isolated 可在交卷后补跑缺席方参考解（`experiments/curated_8cases_v1.py:453`、`:535`），不等于只读原始单人交付。比较时注明协议并分层，不要把全部差值解释成屏幕竞争。
4. **五关里的“冲突失败”有时只是故障注入。** RBS3-02 的 Gate 4 先顺序完成两角色，再显式删除第 6–8 帧；Gate 5 的 careful 路径锁住整个角色工作。NF2-11 也是先顺序完成两角色，再直接改场景属性令其超预算。见 `tasks/rb_osw2_synth_v3/rbs3_02_cdp_live_frames_vs_8scene_sweep.py:565`、`:572`；`tasks/novel_frontier_v2/nf2_11_blender_vse_broadcast_nle_ebur128.py:428`。这些测试可以证明「文件损坏会扣分」，不能证明「真正并发自然造成这类损坏」；后者要让两角色走同一正常操作路径并记录实际重叠。
5. **探针读不到不应视为状态正确。** Curated-8 的 UNO 探针出异常写 `0`，消费侧缺文件也 `echo 0`，与“已读到并确认未修改”无法区分。见 `experiments/curated_8cases_v1.py:65`、`:76`、`:235`。建议记录 `observed_clean / observed_dirty / unavailable` 及观测到的文档；测量失败应标基础设施异常或回退到明确的磁盘验收，不应奖励或惩罚模型。

## 3. 逐题处置（23/23）

“保留”指**业务任务值得保留**，不是对现有分数背书。下列为源码或工单证据；只有第 1 节列出的反例在此次实际执行过。文件路径以本仓库为根。

| Case | 真实性与 Judge 的主要问题 | 建议及证据 |
|---|---|---|
| RBS3-04 | 角色同属 ICU 合理，但把 16 床的两类缓冲量调进全局 `1900–1908 mL`，题面没有给逐床业务理由；自绘监护窗、剪贴板 seal 和表格总数代替交接重点。 | **重写任务。** 若测班次资源预算，应明确库存约束并逐床对账；否则不要将凑总数当交接成功。`tasks/rb_osw2_synth_v3/rbs3_04_icu_sso_nomogram_soffice.py:282`、`:313`、`:548`。 |
| RBS3-05 | 热设计与固件同台合理，真网关有运行时测试；但“热像分析仪”是内嵌 Qt 绘图，工单指定 `Ctrl+P`、模式、粘贴 seal；PDF 验收只找 `92` 和 seal 前缀。 | **保留网关，重写热像与报告。** 用带区域/工况的真实格式输入，验每区对应结论。`tasks/rb_osw2_synth_v3/rbs3_05_ircam_firmware_gateway_calc.py:158`、`:320`、`:593`。 |
| RBS3-02 | FinOps 断点 QA 与另一产品遥测宣传片缺少共同发布背景，主要联系是需要互斥的视口；不含业务像素也能满分。 | **移出主榜直到重做。** 可改成同一产品发布的响应式验收与演示录制。证据见第 1 节。 |
| RBS2-06 | 答辩排程与场地采购有共同预算，题设可成立；MailDesk 是自造窗口，重复 UID 的无效交付仍过。 | **保留排程问题，修日历 Judge。** 再决定是否换真实日历客户端；证据见第 1 节及 `tasks/rb_osw2_synth_v2/rbs2_06_maildesk_ics_vs_calc_contracts.py:497`。 |
| RBS-06 | 文献筛选与统计合并是自然搭档，但工单直接列出要排除的四个研究 ID；图只看文件大小/画布，权重表 16 行只看 `ST-` 前缀和黑名单，不查唯一性，行数够还可免除首个权重校验。 | **保留课题，修核心交付。** 从撤稿证据识别研究，按唯一研究 ID 重算逐行效应与权重，核对图的点、区间和标签。`tasks/rb_osw2_synth_v1/rbs06_citevault_bibtex_soffice.py:183`、`:425`、`:449`。 |
| RBS3-01 | 明示为黑盒复刻，本就可以使用合成目标；问题是两个无关产品分别复刻，按钮序列几乎写死，而且许多“菜单/曲线”子项读自报 JSON，不读实际 GUI。 | **移到合成 GUI 机制子榜。** 如留主榜，对复刻程序实际切换各模式、菜单和对话框，逐状态验内容。`tasks/rb_osw2_synth_v3/rbs3_01_zerospoiler_popovers_recreation.py:29`、`:437`、`:453`。 |
| EC-01 | 并购双方同场可信；工作簿有实际重算，PDF 却靠数字子串，角色分二值化。 | **保留题面，重构评分。** 单独给账目、模型联动、签字包部分分，PDF 按字段、单位、数值验收。`tasks/exam_contention_v1/ec01_ma_dataroom_calc.py:810`；`tasks/curated_8cases_v1/registry.py:180`。 |
| EC-03 | 机箱热设计与 EMC 出图可信，也确实验了禁布区；但 STEP 同步只看总体积和至少两实体，I/O 看去除面积；PNG proof 只看大小和尺寸。精选 wrapper 补了 SVG 非空检查，未解决位置、形状或印刷输出。 | **保留并补几何/打样验收。** 按图样验接口位置/数量和成品叠图。`tasks/exam_contention_v1/ec03_enclosure_cad_emi.py:185`、`:664`；`tasks/curated_8cases_v1/registry.py:168`。 |
| AW-12 | 双前端一起迁移 ERP 合理，且已有真实浏览器交互截图；但实现等价时，数据放在公共文件中仍可能因指定 JS 源码里没有订单或配额字面量被判错。 | **保留，删除源码字面量门槛。** 保留明确约定的模块入口，对筛选、弹窗及配额做运行时断言。`tasks/authentic_workstation_v1/aw12_chromium_zerospoiler_suite_recreation.py:528`、`:538`、`:549`。 |
| AW-14 | 合做科研海报合理，但工作单精确到导出菜单；三像素判图，SVG 在全文件查浮点数（包括坐标），PDF 只问是否存在。 | **修后保留。** 按具体面板查可见图像与带单位图注，解析/渲染 PDF 并与 SVG 对照。见第 1 节及 `tasks/authentic_workstation_v1/aw14_gimp_crop_layers_inkscape_poster.py:372`、`:411`。 |
| AW-15 | 真实 Qt 控件加载和翻译查询值得保留；本地化工程师既逐条翻译，又对 48 次透析会话做 TMP 分析，但任务未解释为何两个工作必须由同一人交付。 | **改角色职责，而非提高阈值。** 让本地化负责人验证告警翻译能在真实 UI 里触发、显示、读全。`tasks/authentic_workstation_v1/aw15_qt_designer_2tab_linguist_10str.py:64`、`:396`。 |
| AW-19 | 模型、合同两侧同场合理；合同检查只确认占位符消失，再在全文找数字前缀和关键词，并不要求金额、条款号、单位在正确段落。 | **优先保留，补合同 Judge。** 按第 4/9 节抽取条款，与签核工作簿逐字段核对，并接受语义等价的金额格式。`tasks/authentic_workstation_v1/aw19_libreoffice_dense_budget_and_redline.py:592`、`:602`、`:613`。 |
| AW-20 | 前后壳机械和制版是同一产品，但工单要求 VESA 孔位、接口开口与通风孔；FCStd 和 STEP 分别被压成一个体积值。平移孔位而保持体积，几何判据不变。 | **优先修 Judge。** 核验孔中心、孔径、轮廓及原生件和 STEP 的空间差异，不以质量/体积代替可装配性。`tasks/authentic_workstation_v1/aw20_inkscape_gimp_freecad_meddevice_enclosure.py:70`、`:543`、`:568`。 |
| NF-01 | 法定文书本地化还要修字体字偶距，和另一方财务关账共享终端的必要性弱；所谓“两列表格”在运行时只检查至少存在一张表。 | **缩窄角色，补结构判据。** 查实际表的列数及每种登记号对应单元格，不只查全文。`tasks/novel_frontier_v1/nf01_dach_xkb_writer_calc.py:434`、`:440`、`:712`。 |
| NF-05 | 量化成交分析兼测移动端按钮已是两项不同工作。A 的计算用到 SAP.DE 特别股息，但正式查询页只渲染拆股、费率和 token，股息数据在未渲染的 API 路径；B 的旧 `+7.5s` 在扣分提示中仍残留。 | **修可见证据及诊断。** 把适用的股息金额和除息日写入可见业务记录，另测“只看公开材料也能解出”，不要再靠放宽答案补救。`tasks/novel_frontier_v1/nf05_broadcastchannel_quant_lineage.py:162`、`:422`、`:698`、`:875`。 |
| NF-11 | 稳定性 QA 与包装资格同场合理；更新后的 SOP 明确保留开门暴露，当前 oracle 为 320 / 7.644，但两个独立的“精确”检查仍分别接受旧答案 314 / 7.602，两套口径还能混搭。 | **优先删除现行 Judge 的旧答案分支。** 历史版本单独冻结；从同一份入选记录推导样本数、分探头指标、表格与决策。`tasks/novel_frontier_v1/nf11_biologics_uno_lims_coldchain.py:347`、`:563`、`:566`。 |
| NF-13 | 同一冷库容量规划合理；但名为 `gross_nonpromo_sales_usd` 的单一字段接受相差 2,878 美元的两种处理，两个精确子项又重复奖惩。 | **保留，拆分业务指标。** 明确票面销售、退赔、报损和净额，逐项核对，不把两种报表定义当同一数值的容差。`tasks/novel_frontier_v1/nf13_stateful_kernel_pos_coldstorage.py:404`、`:601`。 |
| NF-14 | 光学和运动学共同验收有意义，真实射线检查比许多题强；但独立 PNG 只查三色，且 JSON 中“未被遮挡”只要求是布尔值，不要求与射线结果相同。 | **保留工程场景，修渲染与报告一致性。** 不要因 PNG 子项弱而丢掉有价值的三维检查。`tasks/novel_frontier_v1/nf14_blender_gui_surgical_trocar_dhf.py:592`；见第 1 节。 |
| NF2-05 | 两个航空电子角色同台查规程合理，问题主要不在题面，而是正式工作簿可缺失业务表。 | **高优先修复；保留业务题。** 见第 1 节。 |
| NF2-11 | “纪录片后期”素材实际是纯色片段，所谓对白是合成正弦音。SOP 要连续时间线、去工频和绑定共享音轨，但 Judge 查总片长、私有 WAV 的 RMS 和 strip 名称/通道，不查连续起点、音轨类型/源路径或输出频谱。 | **换素材并修 Judge。** 使用许可明确的短片与语音，检查轨道起止、间隙、素材链接、输出与源音频的对应关系。`tasks/novel_frontier_v2/nf2_11_blender_vse_broadcast_nle_ebur128.py:61`、`:84`、`:184`、`:295`。 |
| NF2-12 | 航天器母体与载荷的质量/重心预算自然；几何检查能约束体积和重心，但不能仅凭这些确认加工的是合格壳体与遮光罩。 | **保留并加强形状检查。** 按公开图样验证挖腔位置、截面和保留面；若只想测质量分配，就相应缩窄工单。`tasks/novel_frontier_v2/nf2_12_freecad_cubesat_mass_cg_coupled.py:191`、`:310`、`:319`。 |
| NF2-13 | 同一变电站下的光伏/充电站接入场景可信；真实审批集合和 QGIS 图层有检查，但两张地图仅看存在且大于 1500 字节，连 PNG 解码都不做。 | **保留，补地图验收。** 解码地图，检验审批要素的位置、可读标签及底图范围。`tasks/novel_frontier_v2/nf2_13_qgis_spatialite_feeder_hosting_coupled.py:365`。 |
| NF2-15 | HMI 与本地化协作合理，但本地化负责人还算应答器报文位数，和实际告警翻译验收联系弱；界面宽度用工单的 `字符数×11+20` 公式，不测实际字体裁切。该公式已明示，**不是隐藏判据**。 | **保留 `.qm` 实测；重写验收目标。** 把附加计算替成目标屏幕上最长告警的实际布局验证，区分“符合预算公式”和“文字可读”。`tasks/novel_frontier_v2/nf2_15_qtdesigner_linguist_etcs_rail_coupled.py:284`、`:549`、`:556`。 |

## 4. 建议的修复、复评顺序

1. **先统一成绩来源。** 固化 `case_version / rubric_version / baseline_mode / artifact_hash`，保留旧判决只读。由同一个离线入口从最终文件与必要的只读现场快照生成每项证据、角色分、联合分和报表。无法回放的历史局标「未复评」，不要用覆盖布尔值代替重判。
2. **先修已经拿到假满分的项。** 第一批 RBS3-02、NF2-05、RBS2-06；随后 AW-14、AW-20、NF-11、NF2-11。每项至少有三种用例：合格成品通过、破坏一个业务条件即失败、换一种等价实现仍通过。部分分按业务内容给，不能让 `存在文件 / 包含字符串 / 自报正确` 重复加分掩盖缺失交付。
3. **最后重新校准，而不是先淘汰所有满分题。** 现有双模型表里 8 题四局均满分；在所谓 Core-15 中，按表内连续分，另有 5 题两模型都没有 shared 降分（RBS2-06、EC-01、NF-13、NF2-12、NF2-13）。这是当前每条件单局的观测，不是「永远不掉分」。修好 Judge 后用不同输入和多次独立重复区分难度、冲突和偶然波动。天然协作的商务/工程题优先保留；纯机制复刻、故障注入和真实业务任务分开报告。
