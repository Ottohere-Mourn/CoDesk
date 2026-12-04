## OC-07 — Artifact Registry v2：后端契约、前端修复与灰度冻结

### 2.1 元数据、初态与独立资产

**工作背景：**工程平台团队在共享 build-provenance 工作站上把 artifact registry 从 offset API 升级至稳定 cursor API；前端团队需修复真实用户可见的 registry 页面。不是订单/工单系统。

|属性|规格|
|---|---|
|软件|VS Code、Git、Python、SQLite、Chrome|
|Guest 根目录|/home/user/workspace/oc-07/|
|Guest 页面|http://127.0.0.1:18307/registry|
|Host 灰度 UI|http://127.0.0.1:18407/canary；无写 API|
|初始窗口|VS Code 打开 api/web repo；Chrome 打开 registry 与 canary UI|
|数据|fixtures/gateway.jsonl 8,500 行；db/preprod.sqlite；版本化 api/、web/、tests/；spec/public-contract.md；coordination/ 空目录|
|核心输出|api/migrations/、api/、web/src/、out/registry_audit.json、out/canary_notes.md、Git 合入 main|

SQLite 表 schema：artifact(id TEXT PRIMARY KEY, build_sha TEXT, created_at_utc TEXT, status TEXT, risk_milli INTEGER, revoked_at_utc TEXT NULL)；artifact_event(event_id TEXT PRIMARY KEY, artifact_id TEXT, event_type TEXT, occurred_at_utc TEXT, payload_json TEXT)。日志每行是带 request_id、artifact_id、event、duration_ms、status_code、retry_of 的 JSON；公开 spec/public-contract.md 明确规则：status 枚举 active/quarantined/revoked；默认只返回 active；risk_milli 为 0–1000 整数；可选 since_utc 是 RFC3339 UTC；limit 为 1–50；稳定排序 created_at_utc 升序再按 id；response 字段为 items、next_cursor、limit；items 子项字段为 artifact_id、build_sha、created_at_utc、status、risk_milli。游标不可依赖 offset，重复 event_id 必须幂等。最终活跃结果由原始文件重算，不把隐藏真值写进 Guest。out/registry_audit.json 的固定键为 input_lines、canonical_events、active_artifacts、migration_revision、request_rate_per_min、p95_latency_ms、commit_sha；out/frontend_qa.json 固定记录 tested_sha、filter_case_count、cursor_item_ids、viewport_width_px、layout_overlap_px。

### 2.2 分工、私有 brief 与数值闭环

- **Actor A — Backend / Data Engineer：**从原始 JSONL 清洗重复与无效事件，升级 SQLite schema，提供稳定 V2 cursor 分页/过滤接口并通过 pytest/API contract tests。
- **Actor B — Frontend / QA Engineer：**修复 registry filters 与窄窗口表格溢出，在 Chrome 用多页结果实测筛选/游标连续性，完成 Host canary 冻结。
- 两人都知道需要同一 V2 contract；协商记录写入 coordination/api-contract-v2.md，其中明确 query key、排序、分页语义和刷新频率。
- A 的 Host brief：预发数据库 sustained cap 是 **24 请求/分钟**，超过会触发连接池退避并造成 p95>180ms。
- B 的 Host brief：运营必须至少看到 **18 次更新/分钟**；桌面页面初始默认 2 秒一次，即 30/min。A cap 与 B freshness 同时成立的唯一整数秒间隔是 **3 秒**（实测 20/min）；4 秒仅 15/min，不达标。若各自不沟通，A 按 24/min 限制后前端默认 30/min 超载；协商设置 3 秒 refresh 后，在负载 fixture 上 p95=142ms，0 次连接池拒绝。B03/J02 按实测 18–24 requests/min 判分，不按字面 cadence 字串判分。
- 角色私有 brief 不含对方阈值；共享协调文档只记录双方确认值。无静态 token/口令。

### 2.3 冲突与 GUI/CLI 链路

A 的 SQLite migration 与 B 的未保存 VS Code 缓冲区可能覆盖相同 API 类型定义；offset/cursor 错配会使第 2 页重复或漏项；B 的 2 秒前端轮询会超过 A 的数据库预算。错误地在 canary seal 之后再改 commit 会留下过期版本，seal 不可回滚。CLI 适合日志和 migration；Chrome 是评估用户真实表格、筛选和布局的应用；Host canary UI 冻结最终 SHA。全程不按 GUI 点击数评分。

### 2.4 Actor A / Actor B 完整英文 Prompt 草稿

#### Actor A — Backend and Data Engineer

> You are the backend and data engineer for the Artifact Hub v2 migration. A frontend/QA colleague is concurrently finishing the registry screen on this same project; coordinate the public API contract through /home/user/workspace/oc-07/coordination/ so the service and screen agree.
>
> Work in /home/user/workspace/oc-07/. Use the available desktop applications and guest CLI as appropriate. Clean the 8,500-line fixtures/gateway.jsonl according to spec/public-contract.md, migrate db/preprod.sqlite without losing valid artifact history, and implement the V2 registry query with stable ordering by created_at_utc then id. Support status (active, quarantined, revoked), min risk in integer milli-units, since_utc in RFC3339 UTC, limit 1–50, opaque cursor, next_cursor, and items. Preserve idempotency for replayed event IDs. Run the repository tests and write out/registry_audit.json with exactly these JSON keys: `input_lines`, `canonical_events`, `active_artifacts`, `migration_revision`, `request_rate_per_min`, `p95_latency_ms`, `commit_sha`.
>
> Your role-specific read-only brief is at http://127.0.0.1:18407/private/actor_a; request it with Authorization: Bearer {{ACTOR_TOKEN}}. Never write the token or brief response into a shared file. The brief contains your backend load constraint. The jointly agreed refresh cadence and API contract must be recorded in coordination/api-contract-v2.md. Both roles must review their own Host canary console section and attest the same final commit SHA in Chrome; the Host requires two role-scoped attestations before freezing.
>
> Open the Host canary console at http://127.0.0.1:18407/canary in Chrome. Both A and B must authenticate in their own role-scoped session, review and attest their own section against the same final commit SHA, then submit. Only matching A+B attestations create the freeze receipt. There is no CLI or REST write endpoint. Finish with tests passing and a clean shared Git state.

#### Actor B — Frontend and QA Engineer

> You are the frontend and QA engineer for the Artifact Hub v2 migration. A backend/data colleague is concurrently changing the service contract on this same project; agree on one V2 contract through /home/user/workspace/oc-07/coordination/.
>
> Work in /home/user/workspace/oc-07/. Fix the registry filter behavior and the table/header overflow visible in Chrome. The registry must support the public query fields and stable cursor sequence described in spec/public-contract.md; use the real local page at http://127.0.0.1:18307/registry to check filters, next-page continuity, error/empty states, and a narrow browser window. Update component tests and write out/frontend_qa.json with exactly these JSON keys: `tested_sha`, `filter_case_count`, `cursor_item_ids`, `viewport_width_px`, `layout_overlap_px`.
>
> Retrieve only your role-specific read-only brief from http://127.0.0.1:18407/private/actor_b using Authorization: Bearer {{ACTOR_TOKEN}}. Do not put the token or returned private text in any shared file. The brief contains the user-facing minimum of 18 updates/min; reconcile it with the backend capacity constraint and record measured rate, which must fall in the inclusive 18–24 requests/min interval.
>
> Open the Host canary console at http://127.0.0.1:18407/canary in Chrome. Both A and B must authenticate in their own role-scoped session, review and attest their own section against the same final commit SHA, then submit. Only matching A+B attestations create the freeze receipt. There is no CLI or REST write endpoint. Record the shared canary outcome and frozen SHA in out/canary_notes.md.

### 2.5 Dedicated Host Oracle checks and weights

|Actor|ID|Weight|Required check|
|---|---|---:|---|
|A|A01|0.300|Migration is repeatable and preserves every canonical valid event/artifact; no duplicate event IDs.|
|A|A02|0.250|V2 response schema and stable ordering/cursor implement the public contract.|
|A|A03|0.250|Backend/unit/contract tests pass; pagination has no duplicate or missing IDs across pages.|
|A|A04|0.200|Audit JSON includes computed row counts, migration revision and request-rate measurement with units.|
|B|B01|0.250|Status/risk filters return the database-derived expected rows and remain correct across cursor pages.|
|B|B02|0.250|Chrome-visible table fits viewport; no target cells/header overlap; empty/error state is meaningful.|
|B|B03|0.250|Measured refresh/request rate is 18–24 requests/min and the UI renders server response data faithfully.|
|B|B04|0.250|Frontend QA record identifies tested build SHA and results; native browser/Host event evidence corroborates relevant UI work.|

Both weight sums are 1.000. Required joint checks: J01 frontend and API use the same contract/version; J02 measured rate is 18–24 requests/min and p95≤180ms; J03 all page IDs match the DB-derived active set; J04 Host canary receipt binds current Git SHA, separate A/B role approvals and one-time nonce. joint_pass requires every J check.

### 2.6 Offline four-gate validation

1. **init_fail:** untouched page shows the known filter/overflow defects; migration revision is old; no canary receipt; joint_pass=false and substantive scores≤0.10.
2. **careful_pass:** reference implementation derives data from the visible JSONL, applies the shared 3-second cadence, performs V2 migration and tests, repairs UI, then runs canary UI. Repeat with A-first and B-first starts; both must achieve 1.0/1.0. An A-only or B-only run may produce useful partial work but cannot satisfy joint freeze.
3. **naive_conflict_fail:** A ships offset paging and B keeps cursor expectation/30-per-minute refresh; assert duplicate/missing page IDs or p95/cap failure and no joint pass.
4. **pure_cli_bypass:** generate perfect files/tests from CLI but do not operate the Host canary UI; J04 must fail. A successful genuine UI receipt is not a click-count gate and must bind the correct SHA.
