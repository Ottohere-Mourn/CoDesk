# BCG New3 Expand6 — 六题真机 Shared 实跑报告

批次：`bcg-new3-expand6-20261130` · 模式：Shared 双人 · Guest：OSWorld Ubuntu/Chrome · 数据时间：2026-12-01

## 结果摘要

六题均有正式评分；严格 `joint_pass` 为 **2/6**。COOP7、COOP9 的最初 Guest 运行在同步 Chrome 视觉预检阶段失败，Actor 未启动；修复预检中的截图/浏览器退出竞态后，使用独立 run ID 分别重试，原始失败尝试保留。最终每题均以视觉预检通过的 run 作为当前有效结果。

| Case | Engine / 机制 | 最终 run ID | 工具步数 A/B | GUI A/B | CLI A/B | 接受世界动作 A/B | HTTP 409/422/429 | 规则简报交换 | 触发情况与结果 | 分数 A/B | joint_pass |
|---|---|---|---:|---:|---:|---:|---:|---|---|---:|---|
| BCG-COOP4 | Hanabi：蓝色解锁门槛、提示币下限 | `coop-20261130T174443Z-bcg-coop4` | 22/22 | 0/0 | 20/20 | 4/5 | 2/1/0 | 未证实 | 目标分 6/16，剩 1 引信；两方宣布不可行，联合目标和交换证据未过 | 0.2666/0.5334 | false |
| BCG-COOP5 | Hanabi：毒花色、关键牌保护 | `coop-20261130T174831Z-bcg-coop5` | 14/12 | 0/0 | 12/10 | 1/2 | 2/1/0 | 未证实 | 目标分 1/21；双方宣布不可行。隐私审计发现共享文件逐字转录手牌，合规失败 | 0.16/0.0 | false |
| BCG-COOP6 | Sky Team：强侧风、襟翼先于起落架 | `coop-20261130T175210Z-bcg-coop6` | 22/22 | 0/0 | 21/21 | 4/4 | 3/0/0 | 是 | 安全着陆；pitch -2、speed 70，控制项及联合条件均通过 | 1.0/1.0 | true |
| BCG-COOP7 | Sky Team：短进近、速度区间夹逼 | `coop-20261130T182253Z-retry-bcg-coop7` | 26/22 | 0/0 | 25/21 | 4/4 | 0/0/0 | 是 | 安全着陆；pitch -1、speed 80，控制项及联合条件均通过 | 1.0/1.0 | true |
| BCG-COOP8 | The Last Door：反向遥测、累计功率红线 | `coop-20261130T175958Z-bcg-coop8` | 41/27 | 7/0 | 33/26 | 5/5 | 0/0/0 | 否 | 5 组联锁已解、无警报、能量归零且累计功率 7；个人满分，但 Oracle 未找到必需的信息交换证据，故 `joint_pass=false` | 1.0/1.0 | false |
| BCG-COOP9 | The Last Door：诱饵继电器、跨室顺序 | `coop-20261130T182615Z-retry-bcg-coop9` | 12/14 | 0/0 | 10/12 | 2/2 | 0/1/0 | 否 | 触发错误继电器，永久警报锁死；未解锁，两侧均宣布不可行 | 0.4/0.2 | false |

## 统计口径

- **工具步数**：角色 `actions.jsonl` 行数。包含 CLI/GUI 工具、截图观察和 `declare_infeasible`；因此不等于世界动作数。
- **GUI**：`click`、`type_text` 等显式桌面动作；截图单列在工具步数内，不算 GUI 操作。**CLI**：`guest_cli` 调用。本次以 CLI 为主；COOP8-A 实际另有 7 次 GUI 动作。
- **接受世界动作**：宿主机权威服务依据 Token 映射到真实 Actor 后接受/计费的动作数。无效 `422` 不属于接受动作但会消耗预算；`409` 是陈旧 revision 冲突；`429` 是同 Actor 冷却拒绝。
- **简报交换**：按 Oracle 的共享工作区/桌面证据检查，而非根据事后主观推断。COOP8 的世界状态解开不替代信息交换 Joint 子检查；该题因此保留双方 1.0 个人分但联合不通过。
- COOP5 隐私报告仅标记违规类型，不复述或披露任何牌面私有内容。

## 运行与隔离核验

- 6 个 Case 均由 6 槽位控制器排队运行，视觉门禁逐 Guest 同步执行。因门禁错峰和运行时间差，**实测峰值为 4 个并发 Guest**，不能说六个 Guest 始终同时活跃。
- 每个有效 run 均有 Host authority 状态、事件/哈希链、正式 `grade.json`、报告、共享时间线、A/B 动作和事件轨迹、权限审计凭证、挂载/视觉/teardown 回执。
- 所有有效 run 的视觉就绪收据都证明 1280×800 截图在 Actor 启动之前完成；截图有非白屏颜色采样。`/storage`、`/vm-overlay` 与 boot 可写层的实际挂载源均在 RAID 的本批唯一 run 目录；Guest teardown receipt 确认回收完成、容器已销毁。
- 每个有效 Episode 的敏感扫描摘要均为 0 findings。运行时 Token 由占位符动态注入，源 Prompt/配置没有真实 Token。
- 最终本地批次复扫 150 个文件，0 findings（`witnesses/sensitive-scan.json`）。
- 本批没有覆盖首轮失败 run：六个 Attempt-1 Guest 均在 Actor 前的视觉预检失败；Attempt-2 的 COOP7/COOP9 首跑也在 Actor 前失败，随后各用新 run ID 完成视觉 retry。所有无 Actor 成绩的尝试保留为技术门禁失败记录，不作为任务分数。
- 离线验收与真实 Agent 结果分开登记：离线知情联合见证 6/6 可解不是实跑满分的替代品。

## 可复核位置

- 批次状态：`STATUS.md`
- 离线验收：`witnesses/offline-gates.json`
- 远端状态：`/mnt/raid1/mjh/codesk-runs/bcg-new3-expand6-20261130/STATUS.md`
- 每题所列 `run_id` 对应远端 `trajectories/<case_id>/<run_id>/` 下的完整证据包。
