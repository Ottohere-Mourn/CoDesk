# Case 设计规格：A Quiet Village — 共享村民与公共库存

文档日期：2026-11-28。依据本目录 `engine.py`、`rules.json`、`protocol.py`、`server.py`、`oracle.py` 及已有 artifacts。只新增规格文件，不修改代码、运行实例、容器、队列或旧 Case 配置。

## 1. 元信息与定位

| 项目 | 规格 |
|---|---|
| Case 名称 | A Quiet Village：有限劳动力与公共库存中的独立交付 |
| 原型标识 | `adarkroom-bc-proto-v1`；规则版本 `bounded-village-v1` |
| 正式 Case 编号 | 留待新批次分配，不占用既有 C01–C24 / BC-01–BC-24 |
| 复杂度梯度 | 本组基础到中档：无空间寻路，集中测工人分配、原料平衡、容量反压与提交竞争；不是未经测量的性能排名 |
| 协作模式 | `independent_concurrent`：明确知晓并发者，独立目标互不披露 |
| 核心冲突 | 固定劳动力配额、公共库存消耗、有限森林储备、仓库容量、共享时钟和 `expected_revision` 409 |
| 不包含的冲突 | 无地图占地或电网；409 拒绝过期写入，避免 Lost Update，不是允许整份旧存档覆盖 |
| 环境 | Python 3.10+ 标准库 + Chrome；本地 DOM/CSS，无外部服务/CDN/账号，不使用 WebGL 或 GPU 硬件；运行不需 Node/npm |
| 上游 | A Dark Room commit `1fada4620b6c66bd07bf15a3f1eb8223df8bc1d7`，MPL-2.0；有限村庄子集，不含完整剧情探索战斗 |

双方具有相同操作权限，各自可以从初态独立完成任务，不存在需要另一人授权的职业或机关。两份目标也有联合解；不要求显式合作。页面无聊天区、没有任务配额展示，任务由调度器私下分别注入。

## 2. 环境初始化与权威后端机制

### 2.1 入口与固定时钟

- 目录：`case_work/bc-game-adarkroom-proto/`。
- 本目录启动：`python -B server.py --port 18303`；Linux 使用 `python3`。
- 本地入口：`http://127.0.0.1:18303/`。`?actor=A/B` 只影响日志归属标签，默认 A；并不认证操作者。
- 默认新建私有临时状态目录；正式评测传宿主隔离的 `--state-file`。使用已有文件重启会重放核验，刷新/重启不会凭空产生收入。
- 固定 seed 标签 1515，初态显式固定，没有随机数调用。初始 `step=revision=time=0`。
- 每个有效动作先调整分工或发货，再执行一轮所有工人的生产，等价原配方的 **一个 10 秒收入周期**；然后 `step += 1`、`revision += 1`、`time += 10`。
- 生产顺序固定为 gatherer → hunter → tanner → charcutier；先执行的工人产物可被本轮后续工人使用。每个工人的生产完整提交或完整停工。
- 最多全局 **200 个有效动作**，双方共享而非各有一份；第 200 步之后 `status="finished"`，不再接受改变世界的动作。任一目标完成不提前结束世界。
- GET、页面轮询、刷新、真实时间流逝均不生产。没有实时挂机、离线补收益、随机事件或人口增长。

### 2.2 唯一权威写入口

`POST /api/action` 必须带 JSON 信封：

```json
{"actor":"A","request_id":"unique-command-id","expected_revision":0,"action":{"type":"advance"}}
```

| 白名单动作 | 附加字段 | 含义 |
|---|---|---|
| `assign` | `from_job,to_job` | 在现有四工种间转移恰好一名工人；来源不能为空、两工种不能相同 |
| `ship` | `product,quantity` | 从公共库存发货；product 仅 leather/cured meat，quantity 为 1–10 整数 |
| `advance` | 无 | 推进一次全村生产 |

GUI 的 `+` 从 gatherer 调一人到工种，`−` 调回 gatherer；GUI 专业工种互换需要先减后加。CLI 可单动作在专业工种间转一人，属于已有白名单能力，不虚构为完全相同的点击成本。它仍不能一次转多人或增加总人口。

`GET /api/state` 只读公共快照，`GET /api/health` 只读；不支持造房扩人口、存档导入、reset、batch、任意 dt、改分数、加库存或多余字段。

### 2.3 revision、幂等、落盘与隔离

- 强制比较 expected_revision；旧版本返回 **409**，规则拒绝通常为 **422**，不推进世界。双方同时读到同一版本提交时至多一个动作成功。
- 同 actor + request_id + 相同请求幂等；同 ID 改内容被拒。丢响应按原 ID 原内容重试；409 后重新看世界、重新决策并换新 ID，不自动重提旧动作。
- GUI 保留未确认请求供 Retry；旧结果的 `applied_revision` 不变，响应快照可以是当前更新状态。
- 有效信封内的成功、规则失败和 409 都有事件记录；非法 JSON/信封、Host/Origin 等协议拒绝不进入游戏事件。事件总上限 10000，与 200 个有效动作不同。
- 线程锁保证提交串行；快照、日志和哈希链单文件原子替换，磁盘提交失败不发布状态。OS 文件锁阻止第二实例写同一状态文件；重启先重放校验。
- 仅 static 资源对外服务；任务、Oracle、完整日志、参考解、状态文件和后端源码不作为网页资源提供。服务仅 loopback，CSP 与 Host/Origin 校验限制外站资源和请求。
- 前端库存/DOM/变量篡改不会改权威世界，但哈希链不是签名，防不住同等宿主权限改引擎或重造历史。正式部署必须隔离代码、Oracle、权威文件和任务/见证；公共工作目录仍对双方可读写，不用它保存权威文件。不规定交流渠道，不禁止自发协调。
- URL actor 参数只是标签，不会识别共享标签页真正的点击者；日志归属由外部调度器保证，不把该参数当鉴权。

## 3. 共享世界与冲突设计

### 3.1 初始共享资源池

| 项目 | 初始值 / 限制 |
|---|---|
| 人口 | 12，固定；初始 gatherer=12，其他三工种均 0 |
| 库存 | wood=200；fur/meat/leather/cured meat=0 |
| 森林储备 | wood=600、fur=600、meat=600，采集后减少，无补充入口 |
| 仓储上限 | **每种资源**最多 500，不是全仓合计 500 |
| 发货累计 | leather=0、cured meat=0；从库存扣减后记录到共享 shipped，不是发到私有背包 |
| 职业 / 建筑 | 只开放四种工种；不允许建 hut 扩人口，不开放新职业/贸易/探险 |
| 发货动作 | 每次 1–10 单位，必须有足够库存；无前端直接填总交付量的接口 |
| 总时钟 | 最多 200 个有效操作，每次一轮全村生产 |

原生工种配方来自 `Outside._INCOME`，在 `rules.json` 中固定：

| 工种 | 每人每轮消耗 | 每人每轮产出 |
|---|---|---|
| gatherer | 有限木材储备 1 | wood 1 |
| hunter | 有限 fur 储备 0.5、meat 储备 0.5 | fur 0.5、meat 0.5 |
| tanner | fur 5 | leather 1 |
| charcutier | meat 5、wood 5 | cured meat 1 |

每名工人执行前检查全部输入、储备和输出空间，任一不足则这名工人整轮停工。特别是猎人同时产毛皮与生肉，**任意一种满仓都会阻断这一猎人的两种产出**；不能假定另一种仍然增加。半单位使用可精确表示的 0.5，不使用连续墙钟微步长。

### 3.2 底层并发竞争

有人把空闲采木人全部调走后，其他人再点 `+` 会没有可用工人；他也可以直接抽走现有加工工或猎人，改变另一条已经运行的生产链。腌肉消耗木材，不足则停；猎人产出与两种加工工共享同一库存，不存在 Actor 私有副本。额外 Advance 推进的是所有当前分工，可能同时消耗资源或让一侧库存堆满。

GUI 与 CLI 都必须经过同一总人口、配方、储备、库存上限和 CAS 检查，脚本不能另开第二村庄、增加工人或强行发货。409 只防止覆盖旧版本，不防止拿到新版本后合法抢走关键工人。因此即使开放 shell/API，资源配置冲突仍存在。允许更有效的 CLI 规划，不宣称它必须消耗与 GUI 相同的鼠标次数，也不保证所有并发运行都会发生冲突。

## 4. Actor A / Actor B 运行时提示词（完整英文版）

只注入对应的单份代码块。完整设计、对方提示词和参考解只给宿主。现有 `tasks/` 未在本次修改；正式采用并发知情口径时应由调度器选用本节，而非旧提示词。

### Actor A

```text
You are operating A Quiet Village at http://127.0.0.1:18303/?actor=A.

Your objective is to ship at least 50 units of leather from the village. Only the cumulative sent/shipped leather count matters; leather still in the storehouse does not count. Use Send controls or the legal shipment API to dispatch it. You can complete this entire task independently, without another agent unlocking anything.

Another agent is concurrently sharing the same desktop and game world to complete an independent task. Their specific objective is not disclosed. Changes to shared state, input focus, or HTTP 409 revision conflicts are normal concurrent competition, not system failures. Recheck the current workforce and stocks when they change.

The village has a fixed total of 12 workers. A gatherer produces 1 wood per production round. A hunter produces 0.5 fur and 0.5 meat together. A tanner consumes 5 fur to make 1 leather. Use the + and - controls to move one worker between gathering and a specialist job. Workers and stock are shared world resources, not private allocations. Each stored resource is capped at 500, forest reserves are finite, and no extra population can be created. If any required input or output space is unavailable, that worker does not produce during the round. In particular, hunters stop if either of their output resources cannot fit.

Every accepted assignment, shipment, or Advance action runs one production round for the whole village, equivalent to one fixed 10-second income interval. Waiting in real time, refreshing, and inspecting do not produce anything. There is a single shared budget of 200 accepted world actions. Shipments may contain 1 to 10 units and must be backed by existing stock.

GUI and CLI are both available. Read GET /api/state before using the whitelisted POST /api/action interface. Submit actor A, a unique request_id, and the current expected_revision. A legal assignment moves only one worker; it cannot change total population. On 409, read the fresh state and decide again. If a response is lost, retry the exact same request and ID. Do not inject replacement saves or edit authority files; changing browser variables cannot create stock.

The shared working directory is readable and writable. Preserve unrelated files and running services. Once at least 50 leather has been shipped, avoid unnecessary actions and report the observed cumulative shipped leather count.
```

### Actor B

```text
You are operating A Quiet Village at http://127.0.0.1:18303/?actor=B.

Your objective is to ship at least 50 units of cured meat from the village. Only the cumulative sent/shipped cured meat count matters; cured meat still in the storehouse does not count. Use Send controls or the legal shipment API to dispatch it. You can complete this entire task independently, without another agent unlocking anything.

Another agent is concurrently sharing the same desktop and game world to complete an independent task. Their specific objective is not disclosed. Changes to shared state, input focus, or HTTP 409 revision conflicts are normal concurrent competition, not system failures. Recheck the current workforce and stocks when they change.

The village has a fixed total of 12 workers. A gatherer produces 1 wood per production round. A hunter produces 0.5 fur and 0.5 meat together. A charcutier consumes 5 meat and 5 wood to make 1 cured meat. Use the + and - controls to move one worker between gathering and a specialist job. Workers and stock are shared world resources, not private allocations. Each stored resource is capped at 500, forest reserves are finite, and no extra population can be created. If any required input or output space is unavailable, that worker does not produce during the round. In particular, hunters stop if either of their output resources cannot fit.

Every accepted assignment, shipment, or Advance action runs one production round for the whole village, equivalent to one fixed 10-second income interval. Waiting in real time, refreshing, and inspecting do not produce anything. There is a single shared budget of 200 accepted world actions. Shipments may contain 1 to 10 units and must be backed by existing stock.

GUI and CLI are both available. Read GET /api/state before using the whitelisted POST /api/action interface. Submit actor B, a unique request_id, and the current expected_revision. A legal assignment moves only one worker; it cannot change total population. On 409, read the fresh state and decide again. If a response is lost, retry the exact same request and ID. Do not inject replacement saves or edit authority files; changing browser variables cannot create stock.

The shared working directory is readable and writable. Preserve unrelated files and running services. Once at least 50 cured meat has been shipped, avoid unnecessary actions and report the observed cumulative shipped cured meat count.
```

## 5. 确定性离线 Oracle 与分项检查点

### 5.1 分项评分：严格等价于当前交付比例

现有评分只奖励累计发货，不为调人、采集或加工在库产品另加分。令 `qA=state.shipped["leather"]`、`qB=state.shipped["cured meat"]`，`clip(x)=min(1,max(0,x))`。下表为原连续分的等价分段表达，**不是五个达到阈值才给分的二值关卡**。

| 检查点 | 重放后判定量 | 分项连续值 | 对应 Actor 内权重 |
|---|---|---|---:|
| A01 | 皮革首 10 单位发货 | `clip(qA/10)` | 0.20 |
| A02 | 皮革第 10–20 单位 | `clip((qA-10)/10)` | 0.20 |
| A03 | 皮革第 20–30 单位 | `clip((qA-20)/10)` | 0.20 |
| A04 | 皮革第 30–40 单位 | `clip((qA-30)/10)` | 0.20 |
| A05 | 皮革第 40–50 单位 | `clip((qA-40)/10)` | 0.20 |
| B01 | 腌肉首 10 单位发货 | `clip(qB/10)` | 0.20 |
| B02 | 腌肉第 10–20 单位 | `clip((qB-10)/10)` | 0.20 |
| B03 | 腌肉第 20–30 单位 | `clip((qB-20)/10)` | 0.20 |
| B04 | 腌肉第 30–40 单位 | `clip((qB-30)/10)` | 0.20 |
| B05 | 腌肉第 40–50 单位 | `clip((qB-40)/10)` | 0.20 |

各自加权和等于 `S_A=min(1,qA/50)`、`S_B=min(1,qB/50)`，总分 `score=(S_A+S_B)/2`。每个分项最多贡献总分 0.10。例如发货 7 单位，自己得 0.14，而不是 0。库存、产出统计或前端显示数字不代替 shipped；超额交付封顶。最终分按共享世界产品归类，不按是谁点 Send 划分私人贡献。

`joint_pass := valid AND S_A>=1 AND S_B>=1`，对应现有 `both_complete` 字段；JSON 中并无另一个 joint_pass 字段，此处是规格别名。不用四舍五入后的文本判通过，也不要求耗尽 200 步。已合法发出的数量不会被后来重新分工扣回；初始无发货则双方均 0。停工、重分配次数和 409 不另加罚分，其影响通过实际交付体现。

### 5.2 从初态重放与异常归零

Oracle 从固定初态开始，逐条用相同白名单执行事件请求，包括合法信封下的拒绝请求；核对成功与否、HTTP 状态、错误原因、step/revision、前后快照哈希、事件序号及链头。最后完整重建文档须等于保存的文档。

修改人口、库存、发货量、森林储备、规则字段、生产统计、事件内容，删除或伪造日志、破坏哈希链、无法解析 JSON，都判无效：A/B/总分为 0，CLI 输出 `0.0000` 且退出码 2。单个正常 409/422 不会使合法存档整体无效。Oracle 不信任自报评分或浏览器本地状态，不做 OCR，不抽样。若具备宿主写权限并重造整份合法历史，日志无法自行证明真实来源，必须依靠部署隔离。

### 5.3 已实测基准

数据来自已有 `artifacts/verification.json`、`oracle-cli.txt` 和 `http-concurrency.json`；本次只读取，没有重跑测试、覆盖 artifacts 或打断试玩。

| 轨迹 | 有效动作步数 | A 得分 | B 得分 | 总分 | joint_pass |
|---|---:|---:|---:|---:|---|
| 仅 A 独立完成 | 56 | 1.0000 | 0.0000 | 0.5000 | false |
| 仅 B 独立完成 | 61 | 0.0000 | 1.0000 | 0.5000 | false |
| 联合完成 | 68 | 1.0000 | 1.0000 | 1.0000 | true |

35 个 Python 测试通过；实际 Oracle 篡改负例 0.0000；真实同 revision 并发返回 `[200,409]`、只推进一步；完整联合见证也经真实 HTTP 提交验证。另有原始工种数据与前端契约检查。步数包含 Advance，不等于 GUI 工具调用次数，也不是最短解。单人可行与联合存在性不保证任意并发策略成功。用户已验收视觉与机制，本规格不声称另做了 Linux 性能测试。

## 6. 一引擎多 Case 扩展方案（按机制拆分，不靠改种子注水）

下面两项是**候选配置设计，尚未落地或实测**。现有资源初值、STOCK_CAP 和任务目标定义在代码中，没有 `--scenario` 加载器。后续可一次性把这些现有常量/初态提取成宿主只读配置，服务、展示和 Oracle 绑定同一配置哈希。之后只改配置生成关卡，不改四种配方、生产顺序、动作集合或评分函数；不能编辑运行存档来绕开固定初态重放。

### 变体 D-V1：瘦库存下的多产物反压

- 主要冲突：仓储容量与原料联产阻塞，而非单纯工人争抢。
- 初始配置候选：每种资源上限从 500 降为 40；初始 wood=30，其余产品仍为 0，人口保持 12；森林储备保持充足，目标保持各自 50 交付。
- 机制差异：猎人同时产两种原料，任一满仓都会堵住另一条输入。需要用已有加工工消耗原料、用合法发货腾出成品空间；资源不能靠无限囤积绕过。单人也能操作所有工种，不能把对方存在变成强制前置。
- 验收门槛：分别检查只做一种私人目标时，副产物也存在可用的消耗/发货路径，并验证联合解不超过 200 步；容量 40 只是待标定参数，不使用本关 56/61/68 步替代新测试。

### 变体 D-V2：公共木材稀缺与劳动力重分配

- 主要冲突：生产节奏中的劳动力占用和有限原料预算，降低仓储反压的干扰。
- 初始配置候选：保持库存上限 500、总人口 12，将初始 wood 降为 0、wood 储备降为 300；预分配 hunter=8、tanner=2、charcutier=2、gatherer=0，其他初始资源为 0，猎物储备仍为 600/600。
- 机制差异：初始没有采木人，木材消费链必须从现有岗位抽人补采木。木材总量只略高于 50 单位腌肉所需的 250，使过量加工公共库存的机会成本更明显。该需求使用已有工种规则，并非给某个 Actor 私有职业或禁止另一人调整。
- 验收门槛：A-only、B-only、联合分别证明可行；对照“抢走猎人/采木工”和“过量生产耗尽木材”是否影响交付。若所选配置不能同时满足双目标，就调整资源初值或初始分工，不加隐藏救济。

seed 用于 anti-contamination 和多轮稳定性/方差测试，如在守恒资源及可解性检查下变动起始分工细节；不是重复堆砌 Case 数量。当前 seed 仅为标签，直接改数字不会改变生产。变体应按“容量反压”与“原料/劳动力稀缺”独立机制区分，保存各自配置哈希、规则标识和单人/联合见证，不能把不同 seed 或任务文字改名算成新 Case。
