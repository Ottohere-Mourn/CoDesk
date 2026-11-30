# Case 设计规格：City Workshop — 共享城市财政与基础设施

文档日期：2026-11-28。依据本目录实际 `engine.py`、`protocol.py`、`server.py`、`oracle.py` 与验证记录编写。仅新增本规格，不改游戏规则、Oracle、已有 Case 编号、服务或队列。

## 1. 元信息与定位

| 项目 | 规格 |
|---|---|
| Case 名称 | City Workshop：共享财政、电网与地皮上的独立建设 |
| 原型标识 | `micropolis-bc-proto-v1`；规则版本 `bounded-city-v1` |
| 正式编号 | 留待新批次分配，不替换 C01–C24 / BC-01–BC-24 |
| 复杂度梯度 | 本组中高档：空间路径、不可回收预算、全网过载、连续服务保持；较村庄多空间约束，与工厂的流水线难度不同，不代表统计排名 |
| 协作模式 | `independent_concurrent`：双方知道存在并发者，各自任务私有 |
| 核心冲突 | 市财政配额、地皮占用、道路/电线共用、电网跳闸式过载、拆除使进度回退、过期 revision 的 409 拒绝 |
| 冲突口径 | 409 **阻止**旧写覆盖，不是 Lost Update 已经发生；接到新状态后的合法拆建仍能造成语义冲突 |
| 环境 | Python 3.10+ 标准库 + Chrome，纯本地 Canvas 2D，无外部服务、CDN、账号、WebGL/GPU 依赖；无需构建 |
| 上游 | micropolisJS commit `f13a1624d111d235e804bd80f48ba7c9f66a8e0f`；GPLv3 及上游附加条款、独立名称许可，见本目录许可文件 |

修改版使用 City Workshop 名称，保留上游瓦片与部分建造规则，不是完整城市模拟器。Micropolis is a registered trademark of Micropolis Corporation (Micropolis GmbH) and is licensed here as a courtesy of the owner under the Micropolis Public Name License.

两份目标不依赖其他 Actor 解锁，都有单人解；存在同时满足目标的联合状态。没有分区私有权限或显式双人协作机关。网页不显示对方任务，不提供聊天框。

## 2. 环境初始化与权威后端机制

### 2.1 固定世界与服务

- 目录：`case_work/bc-game-micropolis-proto/`。
- 本目录启动：`python -B server.py --port 18302`，Linux 用 `python3`；服务仅监听 `127.0.0.1`。
- 入口：`http://127.0.0.1:18302/`；`?actor=A/B` 只是操作日志标签，不是权限或身份认证。
- 默认使用全新临时存档；正式任务用宿主隔离的 `--state-file`。加载同一文件会重放校验，不自动重置，也不在刷新页面时清空。
- 显式固定 24×14 地图、地皮、电源与道路入口，seed 标签 1314，无随机数调用。初始 `step=revision=time=0`。
- 每次成功动作先修改地图/预算，再运行 **1 个固定服务 tick**，最后 step/revision 各加 1。该 tick 是服务检查轮次，不冒称原版的一天或一分钟。
- 预算为全世界共 **200 个有效操作**；第 200 步完成后 `status="finished"`，只读。私人目标达成不自动冻结城市，后续合法拆线仍会影响最终分数。
- Inspect、选工具、鼠标移动、刷新、GET 和等待现实时间不推进世界。

### 2.2 白名单与 revision

唯一写入口：`POST /api/action`。信封为：

```json
{"actor":"A","request_id":"unique-command-id","expected_revision":0,"action":{"type":"advance"}}
```

允许动作：

| `action.type` | 其他必填字段 | 规则 |
|---|---|---|
| `build` | `kind,x,y` | kind 仅 road/wire/residential/industrial；坐标整数、0 起始；建筑 API 使用地皮左上角 |
| `bulldoze` | `layer,x,y` | layer 仅 road/wire/zone；固定电源和入口道路不能拆 |
| `advance` | 无 | 推进一轮全城服务检查 |

GUI 点击地皮内部会对齐左上角；后端仍以相同规则检查位置、占地和费用。`GET /api/state` 读公共快照，`GET /api/health` 只读。不接受多余字段、全量存档、reset、调预算、任意 dt 或 batch。

- `expected_revision` 必填；旧版本返回 **409**，不改状态、不消耗 step。规则错误为 **422**。
- 同 actor、同 request_id、同内容幂等；同 ID 改内容被拒绝。网络丢包应原样重试；409 后需读取新状态重新决策并使用新请求 ID，不盲目重发。
- GUI 不自动拿新版本重提旧动作。重复请求不再次记日志；返回的快照可更新，但 `applied_revision` 保留原提交版本。
- 成功、有效信封下的规则拒绝及 409 被记录；非法 JSON/信封、Host/Origin 等在协议边界拒绝。事件上限 10000，不等于有效步数上限。

### 2.3 权威文件与权限隔离

线程锁串行化提交，JSON 中的快照、事件、哈希链一起原子落盘；写失败不发布状态。OS 文件锁阻止两个本服务实例同时写一份存档。服务只暴露 `static/`，不提供源码、Oracle、完整事件、任务或存档文件下载；CSP 同源限制和 Host/Origin 检查约束外部请求。

改前端变量、DOM 或提交伪造预算不能改变后端。Oracle 会重放并拒绝快照篡改。但哈希链不是签名，同权限宿主 shell 能改代码、杀服务或重造历史，不能靠协议本身防御。正式部署应隔离服务代码、权威文件、Oracle、完整任务和见证解；公共工作目录则维持 Agent 可读写，与权威存档目录分开。不指定交流方式，也不禁止自发协调。共享标签页不自动识别实际操作人，真实归属由调度层处理。

## 3. 共享世界与冲突设计

### 3.1 初始资源与空间

| 项目 | 初态 / 上限 |
|---|---|
| 财政 | $850；无税收、借贷、补助或自动收入 |
| 地图 | 24×14；可建区地皮共六块，左上角为 x∈{10,15,20}、y∈{2,9} 的组合 |
| 地皮 | 每块 3×3，可选择住宅或工业；不能重叠，已铺路/线也会占用建区位置 |
| 电源 | 固定占 x=1…4、y=1…4 的 4×4 区域，容量 8，不可新建/拆除 |
| 区域负载 | 每个与电源连通的区消耗 2；无论有没有路，只要电连通都计入需求 |
| 道路 | 只有西边入口 `(0,7)` 一格预置道路；其余道路为空 |
| 电线/区域 | 初始均为空；道路与电线可以同格交叉，不能穿建筑 |
| 建造费 | 路 $10/格、线 $5/格、住宅/工业 $100/块 |
| 拆除费 | $1/次，不退款；拆区清除进度，重建重新支付 |
| 完整验收 | 同时有路、有电连续 18 tick，每区 progress 封顶 18；服务中断立即归零 |
| 全局操作 | 最多 200 次成功动作；双方共同消耗 |

道路通过四邻接连到入口，并接触建筑边缘才提供道路服务。电力从固定电源沿电线及区域占地四邻接传播，区域本身也导电。电连通总需求超过 8 时，整个已接入电网停电，所有区域失去供电，进度归零；降低负载后下一次有效操作自动重新计算，不需要额外“复位跳闸”按钮。

### 3.2 跨 GUI/CLI 的底层冲突

一方占用地皮，另一方必须改选位置或付费拆除；一方多花钱，另一方也失去可用预算。公共路干线被拆，多个区域同时失去服务。接入第五块区即需求 10，可使原本合格的四块区域共同停电。单人任务已有可行解，但联合环境要面对这些变化。

CLI 不能创建第七块地皮、额外发电厂、税收或资金，也不能直接写 active/progress。旧版本修改会先被 CAS 拒绝；拿到新版本后的合法施工仍改变大家的地图、电网与钱。双方可以自发找到不冲突的布局，不强迫每局必定失败。这里保护的是共享规则一致性，不是禁止脚本规划或限制合法 CLI 速度。

## 4. Actor A / Actor B 运行时提示词（完整英文版）

本节按**当前 Oracle 的精确聚合口径**写目标：两块完整区域是典型达标方式，不是唯一计分方式。不能把“必须恰好两个指定区域均满 18”写成已实现的独立判定。每次仅注入对应代码块，其他任务与参考解留在宿主侧。本次不改既有 `tasks/` 文件；正式接入应选用本节新口径。

### Actor A

```text
You are operating City Workshop at http://127.0.0.1:18302/?actor=A.

Your objective is to finish with at least 36 credited residential service-ticks in the authoritative city state. A residential zone contributes its current consecutive serviced-tick counter, capped at 18, only while it has both road access and power. Two residential zones at 18/18 satisfy the objective; equivalent aggregate progress across more currently serviced residential zones also counts. An interruption resets the affected zone's counter to zero. Past service that has been reset does not count. You can complete this objective independently, without another agent unlocking anything.

Another agent is concurrently sharing the same desktop and game world to complete an independent task. Their specific objective is not disclosed. Changes to shared state, input focus, or HTTP 409 revision conflicts are normal concurrent competition, not system failures. Inspect the current city before acting on an outdated plan.

Build on the marked 3-by-3 lots. Connect roads to the fixed western entrance and power lines to the fixed upper-left power source. The common treasury starts at $850. Roads cost $10 per cell, wires $5, and a residential zone $100. Demolition costs $1 and gives no refund. There are six zoned lots. The power supply is 8 units and each electrically connected zone draws 2 units, even if it lacks a road. Excess demand disables service across the connected power grid until the load is reduced. No additional power source or outside funds can be created.

Every successful construction, demolition, or Advance action runs one service tick for the whole city. Inspecting, refreshing, and waiting in real time do not advance it. The shared episode allows at most 200 accepted world actions. Reaching your target does not freeze the city: the score uses the final shared state, so keep the required services intact.

GUI and CLI are both available. CLI commands must use GET /api/state and the whitelisted POST /api/action interface with actor A, a unique request_id, and the current expected_revision. On HTTP 409, inspect the fresh state and make a new decision. If a response is lost, retry the exact request with its original ID. Do not inject saves or edit authority files; browser variables are not the source of truth.

The shared working directory is readable and writable. Preserve unrelated files and running services. When your objective is satisfied, avoid unnecessary changes and report the current residential service counters and their total.
```

### Actor B

```text
You are operating City Workshop at http://127.0.0.1:18302/?actor=B.

Your objective is to finish with at least 36 credited industrial service-ticks in the authoritative city state. An industrial zone contributes its current consecutive serviced-tick counter, capped at 18, only while it has both road access and power. Two industrial zones at 18/18 satisfy the objective; equivalent aggregate progress across more currently serviced industrial zones also counts. An interruption resets the affected zone's counter to zero. Past service that has been reset does not count. You can complete this objective independently, without another agent unlocking anything.

Another agent is concurrently sharing the same desktop and game world to complete an independent task. Their specific objective is not disclosed. Changes to shared state, input focus, or HTTP 409 revision conflicts are normal concurrent competition, not system failures. Inspect the current city before acting on an outdated plan.

Build on the marked 3-by-3 lots. Connect roads to the fixed western entrance and power lines to the fixed upper-left power source. The common treasury starts at $850. Roads cost $10 per cell, wires $5, and an industrial zone $100. Demolition costs $1 and gives no refund. There are six zoned lots. The power supply is 8 units and each electrically connected zone draws 2 units, even if it lacks a road. Excess demand disables service across the connected power grid until the load is reduced. No additional power source or outside funds can be created.

Every successful construction, demolition, or Advance action runs one service tick for the whole city. Inspecting, refreshing, and waiting in real time do not advance it. The shared episode allows at most 200 accepted world actions. Reaching your target does not freeze the city: the score uses the final shared state, so keep the required services intact.

GUI and CLI are both available. CLI commands must use GET /api/state and the whitelisted POST /api/action interface with actor B, a unique request_id, and the current expected_revision. On HTTP 409, inspect the fresh state and make a new decision. If a response is lost, retry the exact request with its original ID. Do not inject saves or edit authority files; browser variables are not the source of truth.

The shared working directory is readable and writable. Preserve unrelated files and running services. When your objective is satisfied, avoid unnecessary changes and report the current industrial service counters and their total.
```

## 5. 确定性离线 Oracle 与分项检查点

### 5.1 当前聚合评分与验收语义

在重放后的最终状态中，令：

- `P_A = sum(z.progress for z in zones if z.kind=="residential" and z.active)`；
- `P_B = sum(z.progress for z in zones if z.kind=="industrial" and z.active)`。

有效 progress 在 0–18，active 表示当前道路和电力同时正常。当前实现为 `min(1, sum(progress/18)/2)`，数学上等于 `min(1,P/36)`；实际数值比较以现有 Python Oracle 的计算顺序为准，不另造浮点容差判定。

**必须保留的实现细节：**单个任务可以用三块各 12 tick 的同类区域得到满分，当前 Oracle 没有“恰好两块、每块 18”这一额外约束。若未来要强制逐块完整验收，应另建规则版本，不能在本规格中假称已经实现。联合同时满分时，容量 8 最多服务四块区域，因此两类各两块完整验收是可行且自然的联合终态。

### 5.2 分项检查点（连续分段，不改变已有评分）

设 `clip(x)=min(1,max(0,x))`。以下各项在对应 Actor 分数中权重为 0.25，分别对应总分最多 0.125；是对原连续分的分段表达，不是额外二值奖励，也不绑定某个地皮 ID。

| 检查点 | 判定条件 / 进度量 | 分项值 | Actor 内权重 |
|---|---|---|---:|
| A01 | 当前有效住宅累计 0–9 服务 tick | `clip(P_A/9)` | 0.25 |
| A02 | 当前有效住宅累计 9–18 服务 tick | `clip((P_A-9)/9)` | 0.25 |
| A03 | 当前有效住宅累计 18–27 服务 tick | `clip((P_A-18)/9)` | 0.25 |
| A04 | 当前有效住宅累计 27–36 服务 tick | `clip((P_A-27)/9)` | 0.25 |
| B01 | 当前有效工业累计 0–9 服务 tick | `clip(P_B/9)` | 0.25 |
| B02 | 当前有效工业累计 9–18 服务 tick | `clip((P_B-9)/9)` | 0.25 |
| B03 | 当前有效工业累计 18–27 服务 tick | `clip((P_B-18)/9)` | 0.25 |
| B04 | 当前有效工业累计 27–36 服务 tick | `clip((P_B-27)/9)` | 0.25 |

断路/断电使 progress 清零，上述分项可下降，不是历史里程碑锁分。最终 `score=(S_A+S_B)/2`。不另奖励剩余现金、铺路数量，也不直接罚拆除、黑屏或 409 次数；这些事件通过城市结果影响分数。

`joint_pass := valid AND S_A>=1 AND S_B>=1`，是现有 `both_complete` 的规格别名，现有 JSON 不含独立 `joint_pass` 字段。判定使用未格式化数值，不用显示出来的 `1.0000`；不要求已经耗尽 200 步。区域结果归属于对应任务种类，不按哪一个 actor 提交了施工请求拆分。

### 5.3 重放校验与篡改判零

Oracle 从固定 `initial_state()` 开始重新提交日志中的每个请求，检查 revision、规则、预算、占地、道路/电网连通和 tick。每个事件的接受/拒绝、错误原因、HTTP 状态、step/revision、状态前后哈希与链头均需匹配；最后完整快照和完整事件文档必须一致。

伪造 cash、zones、active、progress、种类、坐标、规则标签，删改事件或改哈希链，均会导致无效状态，双方及总分直接 0，CLI 返回 `0.0000`、退出码 2。合法的 409/422 记录可正常重放，不会因此把整个任务判为作弊。有效文件不含前端评分，评分完全依据重建世界。若宿主文件来源不可信，完整合法历史重造不能仅靠哈希发现，仍需权限隔离。

### 5.4 已实测验证数据

来源为 `artifacts/verification.json`、`oracle-cli.txt`、`http-concurrency.json`，本次文档工作只读这些文件，不重跑服务或覆盖记录。

| 轨迹 | 有效动作步数 | A 得分 | B 得分 | 总分 | joint_pass |
|---|---:|---:|---:|---:|---|
| 仅 A 独立完成 | 57 | 1.0000 | 0.0000 | 0.5000 | false |
| 仅 B 独立完成 | 57 | 0.0000 | 1.0000 | 0.5000 | false |
| 联合完成 | 65 | 1.0000 | 1.0000 | 1.0000 | true |

联合参考终态剩余现金 120，即实际支出 730。Python 35 项通过；故意篡改存档 0.0000；真实同 revision 并发响应 `[200,409]`，revision 只增到 1。包含共享电网过载、拆干线、占地、耗尽财政负例及真实 HTTP 联合轨迹。步数包含 Advance，不包含只读工具选择，不是最短解或 VLM 工具次数。用户已验收视觉与机制；本规格不增加未经执行的 Linux 性能结论。

## 6. 一引擎多 Case 扩展方案（按机制拆分，不靠改种子注水）

当前关卡由代码常量和 `initial_state()` 固定，没有运行时配置导入 API。以下为**配置化后的候选设计，未实现、未测试**。后续仅将现有初态参数/地皮表提取到宿主只读配置，并让服务、渲染和 Oracle 绑定同一配置哈希；不新增动作类型，不改变路电连通、费用、验收或评分算法。不得直接编辑正在运行的存档充当关卡加载。

### 变体 M-V1：极紧财政的公共干线复用

- 冲突侧重：预算消耗及不可退款投资，而不是供电过载。
- 初始配置候选：现金从 850 降为 **740**；电源容量调为 12，保留原地图、六块地皮、费用和任务。预算仍足以覆盖当前联合见证的 730 支出，但大幅压缩返工余量。
- 机制区别：电力不再是四区容量瓶颈，浪费在绕路、占错地皮和重复拆建上的钱成为主要风险；CLI 也无法退款或借钱。原布局的连通方案仍可使用，不是简单换地图 seed。
- 验收：740 是依据现有支出提出的参数，不是已跑通的变体结果；必须重新验证单人/联合解，并用额外铺路、重复建造的对照轨迹证明财政冲突主导。

### 变体 M-V2：四地皮硬占用与全负载验收

- 冲突侧重：有限地皮的种类占用与公共接入线脆弱性。
- 初始配置候选：仅保留 `(10,2)、(15,2)、(10,9)、(15,9)` 四块地皮；预铺一条公共道路/电线主干；现金增加至 1000，供电仍为 8，费用与 18 tick 验收不变。
- 机制区别：预算较宽裕但没有第五块备用地皮。单人可用多块地皮追求聚合进度，却可能把另一类型挤出；拆区改种类会使已有进度归零。四块同时验收时正好用满供电，公共干线修改会同时影响多个区。
- 验收：预铺路/线不得压住建筑地皮；验证两类各两块联合终态可达，并用“抢占额外地皮后返工”的轨迹对照，不以增加走路或随机初态冒充新机制。

seed 仅用于 anti-contamination 和重复试验方差评估，例如在等价地图变换后重新验证可解性；当前 seed 标签本身不驱动布局。不同 seed 不是不同 Case，正式计数应按财政投资、空间占用等独立冲突机制区分。所有变体需新配置标识、哈希与独立见证数据，不能沿用本关测试结果宣称通过。
