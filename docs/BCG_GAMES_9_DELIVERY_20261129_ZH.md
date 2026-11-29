# BCG 三引擎 × 三难度：9 题正式交付

**批次：** `bcg-games-9-20261129`

**基线分支：** `codex/c-bc48-gui-cli-dashboard-20261128`，48 Case 交付提交 `9630f205bbf4b89fb47c03145aeadf221fc70af0`
**范围：** 仅含 A Dark Room、Gridworks、Micropolis 各 1 道 Standard / Hard / Extreme。其他 9 道 v1 变体没有进入此交付包，原始实验归档保持原样。

## 最终 9 题成绩与交互统计

“步数”此表指 Agent 工具调用步数；“世界动作”指权威服务接受并记入世界的状态变更数。GUI / CLI 为实际记录的桌面工具和 `guest_cli` 调用次数。HTTP 422 是被服务拒绝的动作，不会推进状态；HTTP 409 / 429 按事件日志及评分元数据统计。

| Case | 游戏 | 难度 | 核心机制差异 | Agent 步数 A/B | 世界动作 A/B | GUI A/B | CLI A/B | HTTP 409/429/422 | 得分 A/B（均分） | joint_pass |
|---|---|---|---|---:|---:|---:|---:|---:|---:|:---:|
| BCG-01 | A Dark Room | Standard / v1 | 共享劳动力与有限公共库存 | 8/18 | 50/65 | 1/4 | 7/14 | 0/0/0 | 1.00/1.00（1.00） | true |
| BCG-01-Hard | A Dark Room | Hard / v2 | 110 步预算、双方终态各保有 50 单位、可共存加工链、1.5 秒 Actor 冷却 | 17/18 | 66/29 | 2/2 | 15/16 | 0/0/1 | 1.00/1.00（1.00） | true |
| BCG-EX1 | A Dark Room | Extreme / v3 | 终态库存、112 容量上限校准、周期耗木维护与缺木减员 | 44/29 | 95/0 | 1/4 | 43/24 | 0/0/1 | 1.00/0.34（0.67） | false |
| BCG-05 | Gridworks | Standard / v1 | 共享制造机配方与供电物流 | 18/13 | 48/65 | 2/2 | 16/11 | 0/0/0 | 1.00/1.00（1.00） | true |
| BCG-05-Hard | Gridworks | Hard / v2 | 100 步预算、各 40 HUB 出货、结束时两条供电且连通的制造产线共存 | 31/25 | 72/22 | 4/2 | 27/23 | 0/0/0 | 1.00/1.00（1.00） | true |
| BCG-EX2 | Gridworks | Extreme / v3 | 单制造机、切配方销毁缓冲、极限燃料窗口 | 21/28 | 109/0 | 1/3 | 20/25 | 1/11/0 | 1.00/1.00（1.00） | true |
| BCG-09 | Micropolis | Standard / v1 | 有限财政、道路与公共设施容量 | 13/14 | 31/61 | 2/1 | 11/13 | 0/0/1 | 1.00/1.00（1.00） | true |
| BCG-09-Hard | Micropolis | Hard / v2 | 85 步预算、每侧两个 18/18 满额区域、全程不得跳闸 | 23/21 | 32/52 | 3/2 | 20/19 | 0/29/2 | 1.00/1.00（1.00） | true |
| BCG-EX3 | Micropolis | Extreme / v3 | 禁止拆除、单电厂刚好满载、跳闸全局失败 | 13/25 | 75/0 | 1/2 | 12/23 | 0/0/2 | 1.00/1.00（1.00） | true |

**汇总：8/9 `joint_pass=true`。** BCG-EX1 按真实结束状态记录：B 宣告不可行，B 得 0.34，`joint_pass=false`；没有为了凑通过率而重跑或改分。BCG-EX2 的 11 次 429 及 BCG-09-Hard 的 29 次 429 是记录到的节拍冷却响应，不消耗世界步数。BCG-01-Hard 的唯一 422 是 A 在没有空闲工人时尝试调配到鞣制岗位（`no_worker`），状态未变化。

## BCG-01-Hard 补跑验收记录

- 新 run ID：`bcg-01-hard-hard-pilot-20261129-retry-20261129T203000Z`。前次失败 run `bcg-01-hard-hard-pilot-20261129-attempt-1` 保留，没有覆盖。
- 正式 Oracle：A 1.000、B 1.000、均分 1.000、`joint_pass=true`；Actor A/B 均正常完成。权威状态和事件哈希链通过验证，状态为 95 个世界步。
- 容器销毁后验证其已不存在。Docker 检查证明 `/storage` 与 `/vm-overlay` 都是位于 `/mnt/raid1` 下的可写 bind mount。Relay A/B 分别记录 24/26 个 HTTP 200 响应，未记非 200。
- `start.png` 是 Actor 启动前的已渲染 step-0 页面截图，文件时间比 A/B Actor 进程创建时间分别早 280/279 毫秒；截图在归档中。**本局没有单独生成 `visual-preflight-ready.json`**，因此随包的 `visual-preflight-audit.json` 如实将该 marker 标为缺失，不伪称存在该回执。

## 交付结构

- `case_work/20261129-bcg-games-9/`：9 题源码、每题配置与场景 SHA-256、英文 A/B Prompt、Oracle、验证清单、A-only / B-only / Joint 见证、版本化引擎副本、静态检查与离线回归测试。
- `trajectories/bcg_games_9_20261129/<CASE_ID>/`：正式 `grade.json`、报告摘要、共享时间线、A/B 动作日志、完整宿主权威状态/事件链、RAID 挂载回执和完整性证据。仅 BCG-01-Hard 附一张启动截图；不含镜像、视频或大批截图包。
- `lists/bcg_games_9_20261129.json`：9 题总索引。

仓库内直达文件： [9 题成绩表](../case_work/20261129-bcg-games-9/BCG_9_SUMMARY.md) · [总 manifest](../case_work/20261129-bcg-games-9/manifest.json) · [机器可读索引](../lists/bcg_games_9_20261129.json) · [轨迹目录](../trajectories/bcg_games_9_20261129/)。

本包中的 Oracle 仅为版本化目录适配而调整导入路径，保留原评分实现、修订校验和通过门槛。结果来自原正式 `grade.json`，没有根据均分推导 `joint_pass`。

## 验证结果

- 静态契约检查：9/9 Case，9 个唯一场景哈希，9 个引擎快照，**0 alerts**。
- Standard/v1：3 题、9 个 A-only / B-only / Joint 见证通过。
- Hard/v2：5/5 单测通过（联合见证与预算、篡改拒绝、终态共存、Micropolis 满额与零跳闸、409/429 冷却审计及结构化 RAID 门禁）。
- Extreme/v3：3 题、9 个见证、3 组机制反例及 CAS/冷却验证全部通过。
- 脱敏扫描：本次最终发布树共扫描 1,661 个文件，0 个敏感项；摘要 `case_work/20261129-bcg-games-9/audit/sensitive-scan-summary.json` 随包归档，扫描器没有打印任何密钥值。

详见同目录 `README.md`、`VALIDATION_GUIDE.md`、`verification-results.json`、`manifest.json` 与 `BCG_9_SUMMARY.md`。
