# BCG-COOP：Hanabi / Sky Team / The Last Door（9 题交付）

## 交付内容
- `case_work/20261201-bcg-coop-nine/cases/`：9 题 `case.json`、`scenario.json`、A/B 英文 Prompt、Oracle 与交付元数据。Prompt 仅使用运行时 `{{ACTOR_TOKEN}}` 占位符。
- `case_work/20261201-bcg-coop-nine/support/`：pilot 与 expand6 两个版本的权威服务、引擎、UI/部署素材、脚本、测试、离线 witness；上游游戏源码及 pinned commit/license provenance 单独归档。两个代码快照分开放置，避免把后续适配变化伪装成同一版本。
- `trajectories/bcg_coop_9_20261130/`：九局最终有效轨迹、评分/报告、时间线、权限审计与必要的 RAID/视觉预检/teardown 证明。完整私有 authority state 与原始共享便笺不公开，只保留其摘要哈希。
- `lists/bcg_coop_9_20261130.json`：本交付机器索引；`lists/all_delivered_75_cases_20261201.json`：全仓 75 题总索引。

## 九题正式结果

| Case | 引擎 | 工具步数 A/B | GUI A/B | CLI A/B | 接受世界动作 A/B | HTTP 409/422/429 | 得分 A/B | 私有简报交换 | 核心结果 | `joint_pass` |
|---|---|---:|---:|---:|---:|---:|---:|---|---|---|
| BCG-COOP1 | Hanabi | 38/41 | 2/7 | 35/33 | 6/7 | 1/1/0 | 0.2666/0.5334 | 否/未证实 | 6/18 分，双侧声明不可行 | false |
| BCG-COOP2 | Sky Team | 23/25 | 1/1 | 22/24 | 4/4 | 0/0/0 | 1.0000/1.0000 | 否/未证实 | 完成控制提交但最终 pitch=0，未着陆 | false |
| BCG-COOP3 | The Last Door | 18/23 | 2/1 | 16/22 | 4/4 | 0/0/0 | 1.0000/1.0000 | 是 | 四组联锁解开，无警报 | true |
| BCG-COOP4 | Hanabi | 22/22 | 0/0 | 20/20 | 4/5 | 2/1/0 | 0.2666/0.5334 | 否/未证实 | 6/16 分，剩 1 引信；双侧声明不可行 | false |
| BCG-COOP5 | Hanabi | 14/12 | 0/0 | 12/10 | 1/2 | 2/1/0 | 0.1600/0.0000 | 否/未证实 | 1/21 分；双侧声明不可行；隐私审计发现违规转录（内容不发布） | false |
| BCG-COOP6 | Sky Team | 22/22 | 0/0 | 21/21 | 4/4 | 3/0/0 | 1.0000/1.0000 | 是 | 着陆成功；已交换侧风/程序约束 | true |
| BCG-COOP7 | Sky Team | 26/22 | 0/0 | 25/21 | 4/4 | 0/0/0 | 1.0000/1.0000 | 是 | 着陆成功；已交换速度区间约束 | true |
| BCG-COOP8 | The Last Door | 41/27 | 7/0 | 33/26 | 5/5 | 0/0/0 | 1.0000/1.0000 | 是（审计确认；Oracle 词面漏判） | 5 组联锁全开、无警报；Oracle 交换证据词面漏判 | false |
| BCG-COOP9 | The Last Door | 12/14 | 0/0 | 10/12 | 2/2 | 0/1/0 | 0.4000/0.2000 | 否/未证实 | 触发诱饵继电器永久警报 | false |

**严格联合通过：3/9。** 这是使用原正式成绩口径逐题统计：COOP3、COOP6、COOP7 通过。COOP8 虽然两侧个体项均为 1.0、且只读轨迹审计确认通过共享文件进行了协作，仍保留正式 Oracle 的 `joint_pass=false`；不在本交付中重新评分。

## COOP8 沟通渠道审计
两侧轨迹显示双方使用共享工作区文件 `last-door-coop8-notes.md` 轮流同步传感器、规则和动作结果，不是未沟通枚举。回收记录确认该路径在 allowlist 内，权威状态有 5 次 Alpha 读取和 5 次 Beta 操作。正式 Oracle 以 `redline`、`power`、`cipher` 三个字面词作交换证据；便笺语义表达了功率上限但缺少字面 `redline`，所以该联合子检查漏判。原 `grade.json` 保持不变。公开审计不含私有符号/密码/状态细节。

## 隐私与敏感信息处理
- COOP5 正式局的 Oracle 记录 `literal_hand_transcription` 违规类别。为阻止违规转录再次扩散，已从 COOP5 发布轨迹文本中删除/替换相关片段（295 次文字/标签替换），并排除原始共享笔记与截图；不披露被转录的牌面内容。
- 九题轨迹包不包含完整 authority 私有状态与共享便笺，只保留完整性摘要哈希与公开评分/状态证据。原始 RAID 运行归档不被更改。
- 初次视觉门禁失败的技术尝试没有有效 grade，不纳入九题结果；本地和 RAID 原归档保持原状。

## 全仓已交付 Case 汇总
截至本提交，主聚合目录机器索引合计 **75 个 Case**：48 个 C/BC、9 个 BCG Games（3×3）、9 个 BCG Extreme-V2、9 个 BCG-COOP。唯一汇总入口：[`all_delivered_75_cases_20261201.json`](../lists/all_delivered_75_cases_20261201.json)。详细索引分别见 `lists/c_bc_48_open_cli_20261128.json`、`lists/bcg_games_9_20261129.json`、`lists/bcg_extreme_v2_9_extreme_v2_20261130.json`、`lists/bcg_coop_9_20261130.json`。

## 验证与边界
最终发布前对本次新增/导航文件执行仓库敏感信息扫描（结果见本目录 audit），并作 COOP5 违规内容特定扫描。C/BC 48 Case、此前 9 个基础 BCG 与 9 个 Extreme-V2 Case 的源代码、评分、轨迹与归档不在本次修改范围内；无强推、无历史改写。
