# CoDesk 40 题主力集交接说明（正式封板版）

> 逐题题面、文件路径、评分检查点与轨迹详情见：[40_mourn_cases_catalog.md](40_mourn_cases_catalog.md)。

- 发布分支：`codex/our-selected40-hardened-20261212`
- 代码与清单封板 Commit：`3e79ebce67c326104b1d2001e1cffce39b126594`
- 权威清单：`cases/selected_40_main_cases.json`（40 题；其中 28 题 Oracle 已加固并完成 Golden 样本验证）。
- 本文与权威 JSON 清单逐题同序；软件栈与机制摘要直接取自清单。

## 选品与覆盖口径

从我方 58 道真实桌面软件题中保留 40 道 S/A 主力题：CONC 12、BC 15、OC 13。排除 15 道 B 级弱耦合备选，并淘汰 `CONC-19`、`BC-11`、`OC-08`。

对看板旧 `CONC-01..08` 的覆盖建议：以本清单中的升级版 `CONC-01/04/06/07/08` 为保留候选；旧 `CONC-02/03/05` 因耦合偏弱建议撤下。注意本清单仅收录升级筛选结果，不能把旧版运行归档成绩当作新版成绩。

## 工程与验证结果

- 已将 `pg_cases` 判分依赖完整纳入发布题包，并修复 CONC/BC/OC 选定题目中的 Judge 契约、输出检查、回收核验与解析边界。
- OC-03/09/10/11/12/13/15/16 完成真值重算、 revision/回执链、ODS/PDF/XCF/tar/Git 产物核验加固；CONC-21 修正缩放后图像对比；其余第一批 BC/CONC 修复明细见外部 `FIX_LOG_BATCH1_CONC_BC.md`。
- 离线 Empty Gate：40/40 题原生评分均为 0 分/未通过。
- 离线 Golden Gate：28/28 加固 Oracle 的合规样本均通过原生满分判定。21 题原生双角色 schema 返回 A=1.0、B=1.0、`joint_pass=true`；7 题 CONC-16/17/18/20/21/22/24 仍使用旧版单一团队 `score` 接口，均返回 `score=1.0`，没有把该分数伪装为个人分或 joint 字段。
- Golden 样本是离线 Oracle 验证，不等于桌面实跑；XCF parser-contract 样本亦不声称由 GIMP 实际生成。

## 为什么不沿用旧版单局分数

早期归档没有完整保存 Guest 内二进制交付快照，不能对本版加固后的 Oracle 做可信离线重评；旧分数也未覆盖统一的 Solo/Dual 与 Shared 双臂及第二模型。后续正式对照应统一绑定本 Commit SHA，按预先定义的 Solo/Dual + Shared、双模型矩阵重跑，再发布新成绩。

## 40 题一页清单

评级与模式按 `selected_40_main_cases.json`：S/A；盲并发/明示协作。

| 题号 | 评级 | 模式 | 核心软件栈 | A/B 任务与共享机制摘要 |
|---|---|---|---|---|
| CONC-01 | A | 盲并发 | Chromium、遥测门户 | A 查结账页多断点，B 查服务遥测；共用浏览器视口但业务表分开。 |
| CONC-04 | A | 盲并发 | Chromium、FlowCanvas、MetricAnnotator | A 搭流程节点、B 标异常框；共用画布与坐标系，按最终节点、连线、标签和框选几何结果验收。 |
| CONC-06 | A | 盲并发 | BI 门户、Downloads、Impress | A 下载 BI 图表，B 下载宣传素材；共用下载目录/应用，同名文件有碰撞风险。 |
| CONC-07 | S | 盲并发 | SupplierPortal、AdPulse、SQLite、LO | A 结供应商账，B 算广告 ROI；共享账本服务、路径和桌面状态。 |
| CONC-08 | A | 盲并发 | Calc、HR/财务门户、Office | A 核收入备忘、B 核薪酬成本；双方共写同一年度工作簿并将汇总与财务门户数据对齐。 |
| CONC-16 | A | 盲并发 | LibreOffice Calc、XLSX | A 改实验原始数据，B 补同表公式汇总；共享工作簿公式真引用。 |
| CONC-17 | S | 盲并发 | Impress、PPTX | A 填前两页指标，B 用其值完成后两页；共写一份演示稿。 |
| CONC-18 | A | 盲并发 | Calc、Writer、XLSX/DOCX | A 算 GPU 账单，B 把实时值写 memo；存在 Calc→Writer 传值。 |
| CONC-20 | A | 盲并发 | VLC、SRT、ffmpeg | A 修字幕，B 按相位取证；共享字幕版本和播放器重载状态。 |
| CONC-21 | S | 盲并发 | GIMP、XCF、PNG | A 调背景，B 加文字层；同一画布/源文件有先后编辑交集。 |
| CONC-22 | A | 盲并发 | Draw、SVG、Python | A 改节点几何，B 改标签并导出；同一 SVG 是共享源文件。 |
| CONC-24 | A | 盲并发 | GIMP、Impress、PNG/PPTX | A 产处理图，B 把图嵌入 deck；共享目录有单向交付依赖。 |
| BC-02 | A | 盲并发 | LibreOffice Calc、XLSX | A 改收入、B 改费用和汇总；同一工作簿内存态会撞 CLI 磁盘态。 |
| BC-03 | S | 盲并发 | YAML、SQLite、Gateway 服务 | A 配 rate limits，B 配 alerts；整文件覆盖会清空队友配置并改变服务态。 |
| BC-05 | A | 盲并发 | GIMP、ORA/XCF、SQLite | A 选商品，B 加促销/脚注；同一分层海报有保存覆盖风险。 |
| BC-06 | A | 盲并发 | Writer、ODT/XML | A/B 修不同合同条款并批注；同一修订文档要保留双方内容。 |
| BC-08 | A | 盲并发 | Git、Python Web、SQLite | A 加 metrics、B 加 incident；共改 main 工作树和运行门户。 |
| BC-10 | S | 盲并发 | Calendar Web、SQLite、ICS | A/B 预约不同会议，争有限房间时段；一方预订改另一方余量。 |
| BC-12 | S | 盲并发 | GIMP、PNG、QA Portal、manifest | A/B 制作两份图像并冻结同一 release revision；manifest、图像哈希与双角色 QA 回执相互绑定。 |
| BC-13 | A | 盲并发 | Writer、ODT、PDF | A/B 在同一双语发布包中补齐各自章节与修订结构，最终文档与 PDF 一起交付。 |
| BC-15 | S | 盲并发 | Git、双服务 API | A/B 改 main 服务配置；reset/replay 会改写队友提交基线。 |
| BC-16 | S | 盲并发 | LibreOffice Draw、ODG、PDF | A/B 改同一四页图不同页；旧内存后保存可覆盖队友页面。 |
| BC-18 | A | 盲并发 | Ticket Web、SQLite、状态机 | A/B 更新不同工单并共用升级状态机；分类、责任队伍、证据和事件顺序组成闭环。 |
| BC-20 | A | 盲并发 | Calc、ODS、PDF | A/B 完成不同半年度预算页，ODS 公式引用源数据并与 PDF 汇总值一致。 |
| BC-21 | A | 盲并发 | 文档索引服务、搜索 API | A/B 更新业务文档后重建全局索引，以源文档关键词验证查询覆盖。 |
| BC-22 | S | 盲并发 | Scheduler API、YAML、单 worker | A/B 共改调度 YAML 并轮流运行单 worker 作业，配置、输出及 reload revision 需一致。 |
| BC-23 | S | 盲并发 | Git/素材包、manifest、QA | A 交客户端素材、B 交服务端 ZIP；共同 manifest 逐项绑定来源、路径、大小、哈希及 QA 回执。 |
| OC-01 | S | 明示协作 | Impress、CSV/FX、遥测、Host Canvas | A 清交易、B 清遥测；联合 KPI 与同一 deck/hash 要合并双方结果。 |
| OC-02 | A | 明示协作 | Calc、ODS、DataPilot、PDF | A 清订单、B 清库存；同一透视表要汇总两侧并刷新冻结。 |
| OC-03 | S | 明示协作 | SQLite、PDF、Host Canvas | A/B 持不同预算约束，共预留资金并对同一 PDF hash 双签。 |
| OC-04 | A | 明示协作 | Draw、SQLite、Host Canvas | A/B 持设施/安全私有成本线，共用池、Draw 文件和签批。 |
| OC-05 | A | 明示协作 | Writer、DOCX Track Changes、Git | A/B 分支修同一政策 DOCX，合并保留修订批注和双父提交。 |
| OC-07 | A | 明示协作 | VS Code、Git、Chrome、SQLite | A 改分页 API、B 修前端筛选；同一 repo/DB 和 commit SHA 双签。 |
| OC-09 | A | 明示协作 | Python、SQLite、Chrome Dashboard | A 做 event-time 回填，B 修 QoE 看板；共用 DB/revision 与封账状态。 |
| OC-10 | S | 明示协作 | Calc、SQLite、Writer、Host attestation | A 算 REF-17 修正、B 排 REF-08 吊销；同一范围表/修订版共同签核。 |
| OC-11 | A | 明示协作 | Python、Calc、Writer、PDF | A 算继电器曲线、B 给清除时间和倒闸顺序；共定 settings 并签版。 |
| OC-12 | S | 明示协作 | SQLite、JSON、Calc、Writer、Impress | A 查父链容量、B 持 RPO；共选恢复点并签同一 manifest hash。 |
| OC-13 | A | 明示协作 | GIMP、Calc、Impress | A 做分层 banner、B 清多币种报价；共同 deck 使用 A 的最终图哈希。 |
| OC-15 | A | 明示协作 | Python、Git、Writer | A 发 API/tag、B 迁移 consumer；同一 tag 绑定测试真值和下游结果。 |
| OC-16 | S | 明示协作 | Python、tar、Calc、ODS | A 归档去重并保法务原件，B 审 hash/清册；共享表出现真实覆盖冲突。 |
