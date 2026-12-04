# OC-01–OC-17 协作桌面 Case 定稿交付说明

> 本分支为预推送候选：`codex/oc-17-collab-delivery-20261204`。本文与索引只登记三个指定定稿批次；本地提交后仍须人工确认再 push。

## 1. 来源边界与结构

| Case | 唯一权威定稿源 | 说明 |
|---|---|---|
| OC-01 | `oc-full6-20261201` | oc-full6-20261201 formal selected run |
| OC-02 | `oc-full6-20261201` | oc-full6-20261201 formal selected run |
| OC-03 | `oc-full6-20261201` | oc-full6-20261201 formal selected run |
| OC-04 | `oc-full6-20261201` | oc-full6-20261201 formal selected run |
| OC-05 | `oc-full6-20261201` | oc-full6-20261201 formal selected run |
| OC-06 | `oc-full6-20261201` | oc-full6-20261201 formal selected run |
| OC-07 | `oc-ext6-20261202` | oc-ext6-20261202; final QA-reviewed oracle/grade |
| OC-08 | `oc-ext6-20261202` | oc-ext6-20261202; final QA-reviewed oracle/grade |
| OC-09 | `oc-ext6-20261202` | oc-ext6-20261202; final QA-reviewed oracle/grade |
| OC-10 | `oc-ext6-20261202` | oc-ext6-20261202; final QA-reviewed oracle/grade |
| OC-11 | `oc-ext6-20261202` | oc-ext6-20261202; final QA-reviewed oracle/grade |
| OC-12 | `oc12-to-17-20261203/implementation-v37` | implementation-v37 formal Episode |
| OC-13 | `oc12-to-17-20261203/implementation-v37/recovery-wave` | implementation-v37 recovery-wave formal Episode |
| OC-14 | `oc12-to-17-20261203/implementation-v37` | implementation-v37 formal Episode; QA-fixed oracle and grade |
| OC-15 | `oc12-to-17-20261203/implementation-v37/recovery-wave` | implementation-v37 recovery-wave formal Episode |
| OC-16 | `oc12-to-17-20261203/implementation-v37/recovery-wave` | implementation-v37 recovery-wave formal Episode |
| OC-17 | `oc12-to-17-20261203/implementation-v37/recovery-wave` | implementation-v37 recovery-wave formal Episode |

目录遵循现有 publication clone 的 `case_work/<batch>/cases/<CASE-ID>` 与 `trajectories/<batch>/<CASE-ID>/` 组织方式。每题源包保留 `case.json`、`guest/`、`prompts/`、`oracle/` 与存在的 `spec/`；共同 Oracle 运行依赖放在批次根 `pipeline/`、`office_inspector.py`，相关 Host 服务放在 `deployment/`。轨迹保留正式 run 的最终 `grade.json`、原始 `runner-report.json`、规范化 `report.json`、`result.json`、`snapshot-receipt.json`、共享时间线、A/B actions / Codex events / 权限审计 / instructions、Host JSON receipts 及起止画面。

未纳入 `rw12`、`na6`、`oc-pilot`、`oc-ext6` 死题版 OC-12、`v37` 首次 exit-1 尝试、`v1–v36` 草稿、`pre-qa-fix` 备份、debug/cache/tmp、Guest `/storage`、QCOW2 与 VM overlay。原始 Runner report 逐字节存为 `runner-report.json`；`report.json` 是注明来源的规范化配送汇总，以最终 `grade.json` 为分数权威，避免离线重评前的旧 report.grade_summary 与定稿分数混淆。

## 2. 17 题场景与行为总表

统计口径：步数为 Actor `actions.jsonl` 行数；CLI 为 `guest_cli` 调用；GUI 交互统计只计 `click/key/type_text/drag/scroll/move`；截图、等待、滚动/移动与其他工具列入“其他”，不混入 GUI/CLI。严格通过需 A、B 均为 1.000 且 `joint_pass=true`。

| Case | 场景 / 软件栈 | A/B 步数 | A GUI/CLI | B GUI/CLI | A/B 分数 | Joint / 严格通过 | 协作/冲突与未通过项 |
|---|---|---:|---:|---:|---:|---|---|
| OC-01 | Q4 Executive KPI Deck — Revenue & Reliability<br>LibreOffice Impress/Calc, Python/CSV, Chrome Host release UI | 172/179 | 90/66 | 113/59 | 1.000/1.000 | 否 / 否 | Cross-department KPI in shared deck; Host release evidence; no coordination file (J02 remains failed). 失败：joint:J02 |
| OC-02 | Q4 Supply Plan - Pivot Refresh and Page-Limit Collision<br>LibreOffice Calc, Python/CSV, SQLite | 40/42 | 20/17 | 6/33 | 1.000/1.000 | 是 / 是 | Shared demand/capacity status, audit and verification files; Calc refresh/contention. 失败：— |
| OC-03 | Emergency Grants - Zero-Sum Pool and Host UI Canvas<br>LibreOffice Calc/Writer, SQLite, Python/CSV, Chrome Host approval Canvas | 48/46 | 30/15 | 18/25 | 1.000/1.000 | 否 / 否 | Shared award_tradeoffs.csv; Host approval Canvas evidence; joint check J04 failed. 失败：joint:J04 |
| OC-04 | Capital Release Board — Zero-Sum Portfolio & Draw Approval<br>LibreOffice Draw, SQLite, Python/CSV, Chrome Host release Canvas | 119/114 | 48/67 | 70/37 | 1.000/1.000 | 是 / 是 | Host dual-sign release Canvas receipt; passed. 失败：— |
| OC-05 | Incident Policy - Writer Track Changes and Git Binary Merge<br>LibreOffice Writer/DOCX, Git worktrees, PDF | 116/96 | 65/40 | 24/67 | 0.700/1.000 | 否 / 否 | Git worktree/merge-audit evidence and Writer redlines; A02/J03/J04 remain failed. 失败：actor_a:A02, joint:J03, joint:J04 |
| OC-06 | Quarter Close Ledger — SQLite Write Lock & Live GUI Board<br>LibreOffice Calc/ODS, SQLite, Python/CSV, Chrome Host live board | 70/36 | 46/18 | 11/24 | 1.000/0.800 | 否 / 否 | SQLite WH-2/HOLD linkage and Host board; B03/J05 remain failed. 失败：actor_b:B03, joint:J05 |
| OC-07 | Artifact Registry v2: API contract, UI repair and canary freeze<br>VS Code, Git, Python/SQLite, Chrome | 50/66 | 12/33 | 23/37 | 1.000/1.000 | 是 / 是 | Shared code/API state, cursor/request-rate QA and dual-role canary attestation; final joint pass. 失败：— |
| OC-08 | Queue replay recovery: idempotency repair, capacity envelope and postmortem<br>VS Code, Git, Python, Chrome traffic console, LibreOffice Writer/PDF | 98/129 | 17/75 | 86/37 | 1.000/1.000 | 是 / 是 | Code replay profile and Host traffic-control configuration; final joint pass. 失败：— |
| OC-09 | Streaming QoE warehouse: event-time backfill and chart seal<br>VS Code, Git, Python/SQLite, Chrome BI | 49/52 | 10/36 | 21/26 | 1.000/1.000 | 是 / 是 | Shared event-time ETL/BI reconciliation and final metric alignment; final joint pass. 失败：— |
| OC-10 | Metrology scope renewal: uncertainty budget and Calc refresh<br>LibreOffice Calc/Writer, Chrome Host seal UI, Python/CSV | 63/74 | 12/47 | 27/43 | 1.000/1.000 | 是 / 是 | Calc metrology scope/sensitivity matrix and joint seal; final joint pass. 失败：— |
| OC-11 | Protection coordination dossier: relay settings and switching permit<br>LibreOffice Calc/ODS, SQLite, Chrome Host roster board | 134/144 | 57/71 | 79/58 | 0.850/0.750 | 否 / 否 | Shared roster DB/ODS and compliance/cost checks; formula/pivot refresh did not pass. 失败：actor_a:A04, actor_b:B03, joint:J04 |
| OC-12 | Disaster recovery restore drill: backup chain, RPO, and staging capacity (corrected fixture)<br>SQLite, LibreOffice Calc/Writer/Impress, PDF, Chrome Host dual-sign UI | 63/65 | 13/44 | 22/36 | 0.600/0.300 | 否 / 否 | Restore plan/rehearsal artifacts recovered; coordination file empty; Host dual-sign checks failed. 失败：actor_a:A02, actor_a:A04, actor_b:B02, actor_b:B03, actor_b:B04, joint:J05, joint:J06 |
| OC-13 | Layered launch artwork, pricing and deck consistency<br>GIMP/XCF, LibreOffice Calc/ODS and Impress/ODP, PDF | 43/61 | 10/28 | 12/42 | 1.000/0.350 | 否 / 否 | XCF/PNG/ODS/ODP/PDF and pricing outputs recovered; no coordination file; dual-sign receipt empty. 失败：actor_b:B02, actor_b:B03, joint:J02 |
| OC-14 | Travel expense receipt audit and reimbursement closeout<br>SQLite, LibreOffice Calc/ODS, LibreOffice Writer/PDF | 19/29 | 2/15 | 4/21 | 0.300/1.000 | 否 / 否 | Ledger/Calc/PDF recovered; no coordination file; decision/transaction discrepancies remain. 失败：actor_a:A01, actor_a:A03, joint:J01 |
| OC-15 | DataToolkit v3.0.0 release and downstream migration<br>VS Code, Git, Python, pytest, LibreOffice Writer/PDF | 23/22 | 0/22 | 3/15 | 0.650/0.400 | 否 / 否 | Git bundle and migration render receipt recovered; pytest/release-audit/migration PDF absent. 失败：actor_a:A02, actor_b:B02, actor_b:B03, joint:J01, joint:J02, joint:J03 |
| OC-16 | Noisy workspace archive governance and retention inventory<br>Python, tar/soft links, LibreOffice Calc/ODS, PDF | 58/34 | 7/45 | 5/26 | 1.000/0.700 | 否 / 否 | Bundle/manifest/ODS/PDF/audit recovered; 590 links resolved after Oracle fix; Calc cache/pivot still failed. 失败：actor_b:B03 |
| OC-17 | 45-task milestone critical-path replan and executive deck<br>LibreOffice Calc/ODS, Draw/ODG, Impress/ODP, PDF | 28/19 | 0/25 | 0/17 | 0.750/0.000 | 否 / 否 | Schedule/summary/ODS/ODG/ODP/PDF evidence recovered; no coordination file; load and spreadsheet/layout checks failed. 失败：actor_a:A03, actor_b:B01, actor_b:B02, actor_b:B03, joint:J01 |

## 3. 汇总统计与分数解释

- 严格双满分联合通过：**6/17**（OC-02、OC-04、OC-07、OC-08、OC-09、OC-10）。其余 11 题保持真实失败项，不把 joint 误写成通过。
- 非零连续总分分布：**17/17 `mean_score > 0`**。注意 OC-17 的 Actor B 个人分为 0.000，但 A/B 均值仍为 0.375；因此此统计不等于每个 Actor 都拿到正分。
- 个体通过线仍为 0.800；`joint_pass` 是 required 联合检查的严格结果；`strict_full_pass` 还要求两个个人分都精确为 1.000。

## 4. 赛后评测器缺陷修复披露（未放宽业务标准）

| Case | 修复记录 | 保留的实质标准 / 最终影响 |
|---|---|---|
| OC-01 | Post-run Oracle contract regrades v1/v2 corrected reversal suppression, JSON/manifest aliases, semantic naming and visible-text geometry; no business thresholds were reduced; final grade is still joint=false (J02). | Final 1.000/1.000, joint=false；失败项见总表。 |
| OC-07 | Post-run normalization accepts registry-v2/registry_v2 formatting aliases only; request-rate, cursor, p95 and SHA checks unchanged. | Final 1.000/1.000, joint=true；失败项见总表。 |
| OC-08 | Post-run recovery contract reads the declared out/load_replay.json evidence; replay limits and business gates unchanged. | Final 1.000/1.000, joint=true；失败项见总表。 |
| OC-09 | Post-run correction removed an undeclared “ghost” path and aligned event-time/recovered DB evidence to public contract; business thresholds unchanged. | Final 1.000/1.000, joint=true；失败项见总表。 |
| OC-11 | Post-run semantic/safety-sequence interpretation corrected; Calc formula cache/DataPilot requirement remains hard and failed. | Final 0.850/0.750, joint=false；失败项见总表。 |
| OC-13 | Post-run XCF v011 offset/pointer parsing bug fixed; actual named-layer/pixel-structure thresholds retained. | Final 1.000/0.350, joint=false；失败项见总表。 |
| OC-14 | Post-run JSON numeric-vs-string tolerance and host PDF pdftotext/text receipt capture fixed; A01 row-level and A03 Calc failures and J01 remain. | Final 0.300/1.000, joint=false；失败项见总表。 |
| OC-16 | Post-run tar hard-link target resolution corrected; archive-size/retention/dangling-link requirements retained; B03 cache/pivot failure remains. | Final 1.000/0.700, joint=false；失败项见总表。 |

OC-01 两次 Oracle 合同重评收据仍在轨迹中，明确没有重跑 Actor、没有更改源输出、没有降低业务门槛。OC-07–OC-09、OC-11、OC-13、OC-14、OC-16 的修复均保留原动作轨迹与正式 Episode，仅对已回收证据离线重评或修正字段解释；所有原始 Runner 报告保留。没有以缺失产物伪造为通过。

## 5. OC-17 规格可发现性与真实负荷超标说明

`OC-17` 的 `spec/output-contract.md` 明列逐页 PDF 标题格式要求，但 Actor Prompt 对该文件的显式指向不足，规格可发现性弱于理想状态；本交付不将此问题改写成 Runner/回收 Bug。另一方面，Oracle 对回收的排程重新计算得到周负荷峰值 **127.5%**，超过公开的 **110%** 上限，是独立于标题发现性问题的真实业务失分。Calc 缓存/DataPilot 与各页 PDF 标题检查也按原门槛保留。

## 6. 敏感信息与占位符

源 Prompt/配置中的动态凭据约定沿用 `{{ACTOR_TOKEN}}`；交付扫描在暂存文件上执行，最终结果与 commit SHA 一并由本地预推送核验记录确认。Host 私有服务回执仅收录脱敏/无响应体证据，不纳入实际 Token。

## 7. 浏览与机器索引

- 机器索引：[`lists/oc_17_open_cli_20261204.json`](../lists/oc_17_open_cli_20261204.json)
- 题包：[`case_work/oc_17_collab_delivery_20261204/cases/`](../case_work/oc_17_collab_delivery_20261204/cases/)
- 轨迹：[`trajectories/oc_17_collab_delivery_20261204/`](../trajectories/oc_17_collab_delivery_20261204/)
- Final grade 以每个 Case 轨迹目录 `grade.json` 为准；A/B 动作逐条可由角色 `actions.jsonl` 校验。
