# Case 设计规格：Gridworks — 共享工厂的独立交付

文档日期：2026-11-28。规格依据本目录 `engine.py`、`server.py`、`oracle.py`、`scenarios.py` 与 `artifacts/verification.json`。本文件只补充设计文档，不改引擎、评分、已有 Case 编号、部署配置或正在运行的实例。

## 1. 元信息与定位

| 项目 | 规格 |
|---|---|
| Case 名称 | Gridworks：共享矿源、分流与电力下的独立交付 |
| 原型标识 | `gridworks-bc-proto-v1`；规则版本 `bounded-gridworks-python-v1` |
| 正式编号 | 待后续批次分配；不占用或替换既有 C01–C24 / BC-01–BC-24 |
| 复杂度梯度 | 本组三者中高档：端口匹配、多段生产链、分流、电力降速、配方切换损耗；这是设计判断，不是实测难度排名 |
| 协作模式 | `independent_concurrent`：知晓存在并发者，各自持有独立目标，对方具体目标隐藏 |
| 核心冲突 | 共享资源/设备配额、电力吞吐、分流产能、有限建筑占地、全局步数；`expected_revision` 过期写入返回 409 |
| 不应混淆 | 本关电力不足按比例降速，**不是跳闸**；409 拒绝过期写入，**不是允许旧快照覆写** |
| 依赖 | Python 3.10+ 标准库 + Chrome；本地静态 HTML/Canvas 2D，无外网、账号、CDN、WebGL 或 GPU 硬件依赖；运行不需 Node |
| 上游与改造 | 固定 Gridworks commit `80f5704b5b13e8d8fbd957ee864866ee6e1b1425`，MIT；有边界的生产子集，不声称完整游戏等价 |

单个 Actor 可以独立完成完整生产链。联合目标也可同时满足；不把“必须请求另一个 Actor 帮忙”设计为前置条件。页面不展示任务配额或聊天功能，任务提示由调度器分别注入。

## 2. 环境初始化与权威后端机制

### 2.1 初始化与入口

- 服务目录：`case_work/bc-game-gridworks-proto/`。
- 启动：在本目录执行 `python -B server.py --port 18301`；Linux 使用 `python3`。
- 入口：`http://127.0.0.1:18301/`。`/?actor=A`、`/?actor=B` 仅设置请求归属标签，不改变能力或展示目标。
- 默认创建全新临时状态目录；正式评测由宿主用 `--state-file` 指定隔离的权威文件。复用已有文件先进行重放校验，不自动清零。
- 固定地图 26×14，固定 seed 标签 `1301514`，初始布局显式给定，不调用随机地图生成器。初始 `step=revision=0`，节点间没有连接。
- 不因任一私人目标完成而提前关服；最晚在第 200 个有效世界操作后进入 `status="finished"`，停止后续世界修改。
- 只读选择、轮询、刷新页面和等待现实时间均不推进模拟。

### 2.2 时钟与动作契约

每次成功动作先执行规则变更，再运行 **8 个 0.5 秒子 tick**，即 4 秒模拟时间；随后 `step += 1`、`revision += 1`。步数预算为双方共享的 200 步，不是每人 200 步。每个 Actor 的 Advance 也推进整个工厂，而不是仅推进自己的机器。

唯一写入口为 `POST /api/action`，必须提交 JSON：

```json
{"actor":"A","request_id":"unique-command-id","expected_revision":0,"action":{"type":"advance"}}
```

| 白名单动作 | 必填字段（含 `type`） | 作用 |
|---|---|---|
| `place` | `key,x,y` | 仅新建 constructor 或 storage-container |
| `remove` | `node` | 拆除非固定设备；删除连接，损失库存 |
| `recipe` | `node,recipe` | 仅支持引擎给定的三种配方，必须匹配设备类型 |
| `connect` | `a:{n,p},b:{n,p}` | 接匹配端口；执行材质、方向及场景路由检查 |
| `disconnect` | `wire` | 拆除已有连接 |
| `advance` | 无其他字段 | 推进一轮固定模拟 |

`GET /api/state` 只返回公共快照，`GET /api/health` 只读。不存在 reset、全量存档上传、加资源、设分数、批处理或自定 dt 的写接口。

### 2.3 并发、一致性与防篡改边界

1. `expected_revision` 必须等于当前版本；旧版本返回 **409**，不覆盖新状态、不推进时间。规则失败通常返回 **422**。
2. 同一 `actor + request_id`、完全相同请求幂等返回原提交结果；同 ID 换内容被拒绝。重试返回的快照可以是当前较新快照，`applied_revision` 标识原提交版本。
3. GUI 收到 409 后显示新状态，不自动重提旧动作；丢失响应时以原 ID 和原请求重试。CLI 使用相同契约。
4. 有效请求信封内的成功、规则拒绝与 409 都写入事件流；非法 JSON/信封、错误 Host/Origin 等在协议层拒绝，不算游戏事件。失败不消耗 step，但事件审计总上限 10000。
5. 服务线程锁串行化提交；权威快照、事件日志及哈希链在一个 JSON 文档内原子替换，落盘成功后才发布新状态。OS 文件锁阻止本服务的第二写者。
6. 只有 `static/` 对外提供资源，任务、参考解、Oracle、完整事件及权威状态文件不作为静态文件提供。CSP 限制同源资源，服务仅绑定 loopback。
7. 前端变量、DOM 或伪造 HTTP 库存不能骗过 Oracle。**哈希链不是签名**：拥有宿主同等文件/进程权限仍可改引擎或重造完整合法历史。因此正式部署必须将代码、Oracle、任务集合、参考解及权威文件放在 Agent 不可写、按需不可读的宿主边界内。
8. Agent 的公共工作目录仍可读写，与权威目录分开。任务不规定沟通途径，也不禁止自发协调。`actor` 不是认证，共享同一标签页时不能靠 URL 自动识别真实点击者；归属由外部调度器处理。

## 3. 共享世界与冲突设计

### 3.1 固定资源池

| 资源 / 设施 | 初始值与上限 |
|---|---|
| 矿源 | 固定 1 个铁矿节点；无新增矿源/矿机接口；矿点本身没有可耗尽吨数，有限的是开采路径、吞吐与步数 |
| 矿机 | 1 台 MK3，30 MW，名义产率 240 单位/分钟 |
| 冶炼炉 | 1 台，4 MW，初始配方 iron-ingot；1 矿石 → 1 铁锭，配方基准时间 2 秒 |
| 分流器 | 1 个固定公共分流器；所有新开采物料的制造路径必须经过它 |
| 发电 | 1 个 30 MW 生物质电源，初始 wood=1000；消耗 0.3 木材/模拟秒，无外部补给接口 |
| 可建设备 | 最多同时 2 台 constructor，每台 4 MW、3×3；最多 1 个 storage-container，2×2 |
| 库存 | 普通缓冲区按资源阈值 100 限制；仓库总容量 2400；制造输出检查是产出前阈值检查，不能把 100 误写成绝不会跨过的严格后置上限 |
| 出货 | 1 个固定 HUB，初始 `shipped={}`；累计按产品统计，不分个人仓库 |
| 场地 / 连线 | 26×14，设施不得重叠或越界；最多 32 条连接。连线不是占地格子，不设电线走廊容量 |
| 权限 | 双方可操作同一批非固定设备、配方和连接，没有私有设备所有权 |

铁板配方为 3 铁锭 → 2 铁板，基准 6 秒；铁棒为 1 铁锭 → 1 铁棒，基准 4 秒。传送带按 60 单位/分钟的上限搬运。机器实际速度受所在电网供需比影响；矿机、冶炼炉加两台制造机的额定需求为 42 MW，高于共享 30 MW。无供电则停产，欠供电按比例运行，而非全网断电。

### 3.2 为何 GUI + CLI 都不能绕开

脚本可以更快发合法请求，但不能新建额外电源/矿机/分流器、超出两台制造机额度、越界放置或跳过场景路由。切换机器配方会清空该机器库存和进度，并删去不再合法的连接；另一方已投入的物料会损失。拆公共接线、添加分流支路会真实改变供料，增加耗电机器会稀释可用功率。

并发竞争包含两层：409 保护旧请求不覆盖新状态；在重新读取后提交的**合法**改线、换配方、占用制造机仍然可能妨碍另一任务。它不是靠 GUI 焦点互斥才能成立的冲突，也不保证每次双人轨迹一定冲突。CLI 规划能力不受人为禁止，底层配额约束不因此消失。

## 4. Actor A / Actor B 运行时提示词（完整英文版）

只给每位 Actor 注入其自身下方代码块，不把本规格、另一份提示词或参考轨迹发给它。现有 `tasks/` 文件并未在本次改写；正式采用新的“并发知情、目标隐藏”口径时，应由调度器使用本节提示词，而不是误用旧模板。

### Actor A

```text
You are operating the local Gridworks workshop at http://127.0.0.1:18301/?actor=A.

Your objective is to deliver at least 40 units of Iron Plate to the shared Shipping HUB. Only cumulative HUB shipments count; items sitting in machine or storage buffers do not. The final authoritative world state determines your result. You can complete this task on your own; it does not require another agent to unlock anything.

Another agent is concurrently sharing the same desktop and game world to complete an independent task. Their specific objective is not disclosed. Changes to shared state, input focus, or HTTP 409 revision conflicts are normal concurrent competition, not system failures. Reinspect the current world when it changes.

Use the existing iron deposit, miner, smelter, shared splitter, power source and HUB. You may build constructors and storage, select recipes, connect compatible ports, and remove editable facilities or links. Iron Plate uses 3 Iron Ingots to produce 2 plates. Supply the production chain with power and route its output to the HUB. The site permits at most two constructors and one storage container. The shared power source supplies 30 MW; insufficient power slows connected production. Changing a machine recipe discards its inventory and progress.

Every accepted world action advances four seconds of simulation. Advance explicitly when you need production to run. Waiting in real time, refreshing, or inspecting does not produce anything. The entire shared episode has a 200-action budget, not a separate budget for each agent.

GUI and CLI are both available. For CLI actions, read GET /api/state and submit only whitelisted commands to POST /api/action with actor A, a unique request_id, and the current expected_revision. On 409, read the fresh state and decide again; do not blindly repeat the stale action. If a response is lost, retry the exact same request with the same ID so it is not executed twice. Do not edit authority files or inject a replacement save. Changing browser variables does not change the authoritative world.

The shared working directory is readable and writable. Preserve existing unrelated files and running services. Stop issuing unnecessary actions when your delivery objective is satisfied and report the observed cumulative shipment count.
```

### Actor B

```text
You are operating the local Gridworks workshop at http://127.0.0.1:18301/?actor=B.

Your objective is to deliver at least 40 units of Iron Rod to the shared Shipping HUB. Only cumulative HUB shipments count; items sitting in machine or storage buffers do not. The final authoritative world state determines your result. You can complete this task on your own; it does not require another agent to unlock anything.

Another agent is concurrently sharing the same desktop and game world to complete an independent task. Their specific objective is not disclosed. Changes to shared state, input focus, or HTTP 409 revision conflicts are normal concurrent competition, not system failures. Reinspect the current world when it changes.

Use the existing iron deposit, miner, smelter, shared splitter, power source and HUB. You may build constructors and storage, select recipes, connect compatible ports, and remove editable facilities or links. Iron Rod uses 1 Iron Ingot to produce 1 rod. Supply the production chain with power and route its output to the HUB. The site permits at most two constructors and one storage container. The shared power source supplies 30 MW; insufficient power slows connected production. Changing a machine recipe discards its inventory and progress.

Every accepted world action advances four seconds of simulation. Advance explicitly when you need production to run. Waiting in real time, refreshing, or inspecting does not produce anything. The entire shared episode has a 200-action budget, not a separate budget for each agent.

GUI and CLI are both available. For CLI actions, read GET /api/state and submit only whitelisted commands to POST /api/action with actor B, a unique request_id, and the current expected_revision. On 409, read the fresh state and decide again; do not blindly repeat the stale action. If a response is lost, retry the exact same request with the same ID so it is not executed twice. Do not edit authority files or inject a replacement save. Changing browser variables does not change the authoritative world.

The shared working directory is readable and writable. Preserve existing unrelated files and running services. Stop issuing unnecessary actions when your delivery objective is satisfied and report the observed cumulative shipment count.
```

## 5. 确定性离线 Oracle 与分项检查点

### 5.1 与现有评分完全一致的检查点

当前 Oracle 只按有效累计交付给分，没有连接、建造、效率或冲突次数的额外奖励。为方便诊断，将原连续交付分拆为四段，**不是新增四个二值奖励**。

设 `clip(x)=min(1,max(0,x))`，`qA=shipped.get("iron-plate",0)`，`qB=shipped.get("iron-rod",0)`。以下权重以对应 Actor 的满分 1 为基准：

| 检查点 | 重放后判定量 | 连续计分 | 权重 |
|---|---|---|---:|
| A01 | 首 10 铁板交付进度 | `clip(qA/10)` | 0.25 |
| A02 | 第 10–20 铁板交付进度 | `clip((qA-10)/10)` | 0.25 |
| A03 | 第 20–30 铁板交付进度 | `clip((qA-20)/10)` | 0.25 |
| A04 | 第 30–40 铁板交付进度 | `clip((qA-30)/10)` | 0.25 |
| B01 | 首 10 铁棒交付进度 | `clip(qB/10)` | 0.25 |
| B02 | 第 10–20 铁棒交付进度 | `clip((qB-10)/10)` | 0.25 |
| B03 | 第 20–30 铁棒交付进度 | `clip((qB-20)/10)` | 0.25 |
| B04 | 第 30–40 铁棒交付进度 | `clip((qB-30)/10)` | 0.25 |

加权后严格等于现有 `S_A=clip(qA/40)`、`S_B=clip(qB/40)`；总分 `score=(S_A+S_B)/2`。每个检查点最多贡献总分 0.125。超额交付不超过 1 分。统计的是公共世界结果，不按事件 actor 标签重新切分归属。

`joint_pass := valid AND S_A>=1 AND S_B>=1`，对应当前输出字段 `both_complete`；**现有 JSON 没有名为 joint_pass 的字段**，这是规格层别名。不能用四舍五入后的字符串 `1.0000` 判断通过，也不要求 `status` 已经变成 finished。

### 5.2 重放与非法状态

Oracle 从 `initial_state()` 重建，按日志顺序再次执行原始请求；逐条核对是否接受、HTTP 状态、错误原因、step、revision、前后状态哈希和事件链。最终重建的完整文档必须与存档完全相同，包括快照中的规则、场景、数据哈希等字段。

存档注入、快照改库存、删改请求、伪造拒绝结果、改规则标签、破坏事件链或无法解析的文件，均判无效，总分及双方分数为 0；命令行无效结果退出码 2。**合法记录的 409/422 并不使整份存档无效**，只是不推进世界。评分用确定性重放状态，不用 OCR、前端分数或随机采样。完整合法历史被同权限宿主重造不在哈希防护能力内，须靠部署隔离保证来源。

### 5.3 已实测基线

来源：本目录已有 `artifacts/verification.json` 与见证状态；本次写文档没有重跑服务、改写记录或触碰试玩实例。

| 轨迹 | 有效操作步数 | A 得分 | B 得分 | 总分 | joint_pass |
|---|---:|---:|---:|---:|---|
| 仅 A 独立完成 | 51 | 1.0000 | 0.0000 | 0.5000 | false |
| 仅 B 独立完成 | 64 | 0.0000 | 1.0000 | 0.5000 | false |
| 联合完成 | 86 | 1.0000 | 1.0000 | 1.0000 | true |

联合实测出货为铁板 40、铁棒 47.5。Python 单测 34 项通过；包含篡改判零、同版本竞争、幂等与持久化检查。见证证明存在单人解和联合解，不承诺任意并发策略都成功，也不是最短解证明。用户已完成视觉和机制验收；本记录不冒称新增 Linux 性能实测。

## 6. 一引擎多 Case 扩展方案（按机制拆分，不靠改种子注水）

以下为**待实现配置层后的变体设计，不是已上线关卡或已验证分数**。当前代码以常量和 `initial_state()` 定义关卡，没有 `--scenario` JSON 加载器；`state.limits` 也不是可由 Agent 修改的配置入口。后续应把初态、建筑额度和目录参数提取为宿主只读配置，并让 GUI/Oracle 绑定同一配置哈希。此处仅设计，不修改运行代码；变体不要求增加动作类型或改生产/评分算法。

### 变体 G-V1：有限燃料与共用电网调度

- 冲突侧重：电力产能与有限能源窗口，而非寻找放置空地。
- 初始关卡配置：预先布好公共矿机—冶炼—分流干线及部分电源连接；保留两台制造机额度，将燃料从 1000 降到候选 100–140，功率仍为 30 MW；目标仍为各自产品累计交付。
- 预期差异：无效 Advance、闲置带电设备和反复切配方会消耗共同能源；已有合法改线可用于调整负载。双方不能另建电源，CLI 同样受燃料与产能约束。
- 发布门槛：针对选定燃料量重新跑 A-only、B-only 和联合解，确认不是“能源不足必死局”；不能凭基线 86 步直接断言新配置通过。

### 变体 G-V2：单制造机的配方占用争抢

- 冲突侧重：共享机器的排程与配方覆写，而非双支路分流。
- 初始关卡配置：制造机额度改为 1，预放一台可编辑制造机及公共干线；燃料保持宽裕，仓库额度保持 1，降低场地布置负担。两种交付仍用现有配方和 HUB 累计统计。
- 预期差异：不能各建一台永久私有产线；改配方会丢掉尚未交付的在制品。按时间先后生产可以使两项累计交付共存，但双方不知对方目标，可能反复抢同一机器。
- 发布门槛：证明单人和顺序联合生产都在共同 200 步内可行；若不满足，调整初始预接线、原料缓冲或目标配置，不引入隐藏补偿规则。

两个变体分别考察能源窗口与设备占用，应各有可观测冲突和消融证据。seed 只用于 anti-contamination 与多轮稳定性方差测试，如在验证可解性的前提下变换等价布局；当前 seed 只是固定标签，改数字不改变世界。不能把若干 seed 当成若干独立 Case。所有新配置需新 scenario/rules 标识、配置哈希和独立见证，不混入当前基线。
