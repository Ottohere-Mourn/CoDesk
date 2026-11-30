# BCG Extreme-V2：9题信息不对称游戏交付

本交付合并 bcg-extreme-v2-20261129 的 BCG-EX1-V2–EX3-V2 与 bcg-extreme-v2-expand6-20261130 的 BCG-EX4-V2–EX9-V2。内容以新增目录形式追加到 48 Case 看板交付分支，不覆盖既有 C/BC 48 题或 Standard/Hard/Extreme 基础 9 题。

## 成绩与完赛口径

详见[机器可读 manifest](../case_work/20261130-bcg-extreme-v2-nine-case/manifest.json)与[成绩汇总表](../case_work/20261130-bcg-extreme-v2-nine-case/BCG_EXTREME_V2_9_SUMMARY.md)。严格联合通过率为 **2/9**；排除两局 7200s 并发超时的部分回放后，完赛局为 **2/7**。BCG-EX5-V2 与 BCG-EX6-V2 以 * 标注，表示其成绩来自超时后的部分状态 Oracle 回放，不代表完整 Agent Episode。

## 凭据与来源

EX1-V2–EX3-V2 的源 Prompt 曾含静态 Bearer 值；本次已改为 Authorization: Bearer {{ACTOR_TOKEN}}，运行器为每个 Actor、每个 Episode 动态注入一次性凭据。任何凭据文件均不入库。轨迹导出已移除 Bearer 明文、超长 Base64 截图及不透明加密载荷；普通工具参数与推理文本保留。原始历史批次归档不因本次打包步骤覆盖。

## EX8 B 侧 0 个已接受世界动作的只读核查

只读检查所选 Episode 的 authority-state.json、Actor B actions.jsonl 与共享简报：B 的游戏 API 请求得到 HTTP 422 occupied（Infrastructure already exists），尝试在 A 已占用的 (1,7) 道路格重复建路；未发现 401。缺失或无效 Token 会在动作规则校验前返回 401，而该请求通过身份认证后进入规则校验并得到有代价的 422，所以证据不支持 Token 注入/鉴权故障。权威事件链显示 A 接受 78 次、B 接受 0 次；简报已提及 A 铺设走廊，B 未先核对实时地图。未重跑、未改分。

## 文件索引

- Case 源码、场景、英文 Prompt、Oracle 与 Joint 离线见证：case_work/20261130-bcg-extreme-v2-nine-case/cases/
- 两个来源批次的引擎快照：同目录下 engines/source-extreme-v2-20261129/ 与 engines/source-expand6-20261130/。
- 各题正式成绩、报告、双 Actor 动作/事件/时间线与宿主机回收状态：case_work/20261130-bcg-extreme-v2-nine-case/episodes/。展开 Prompt 的原始 runner result.json 不纳入交付，以免重新引入历史敏感内容。
- 机器索引：lists/bcg_extreme_v2_9_extreme_v2_20261130.json。

静态交付保留原场景 SHA-256 与原 Oracle；未因 Agent 失败而放宽评分。
