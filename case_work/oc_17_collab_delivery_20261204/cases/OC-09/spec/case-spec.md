## OC-09 — Streaming QoE Warehouse：Event-Time 回填与实时图表封账

### 2.13 元数据、初态与专属资产

**工作背景：**流媒体工程组修复播放片段遥测的服务日滚动汇总，同时让产品体验看板准确显示加权 rebuffer 指标。不是财务 KPI deck，也不复用 OC-06 关账账本。

|属性|规格|
|---|---|
|软件|VS Code、Git、Python、SQLite、Chrome|
|Guest 根目录|/home/user/workspace/oc-09/|
|Chrome 页面|http://127.0.0.1:18309/experience|
|Host 封账 UI|http://127.0.0.1:18409/watermark|
|数据|fixtures/segment_events.jsonl 9,200 行；db/qoe.sqlite；独立 ETL 与 dashboard repo|
|输出|out/qoe_daily.csv、out/qoe_audit.json、materialized DB table、coordination/qoe-contract.md、Host watermark receipt|

事件 schema：event_uuid、retry_parent、session_id、segment_started_at_utc、received_at_utc、play_ms、rebuffer_ms、region、player_version。9,200 行包含规范事件、同 UUID 重投、格式损坏记录与超出发布窗口的记录；公开材料只解释分类规则，不公布各类精确行数、派生总量或最终比例。共享规则公开时间戳字段含义及 90 分钟迟到窗口；服务日归属口径由 B 的私有 brief 提供，必须经协调写入共享契约。发布水位线由最终纳入的 event-time 决定。spec/qoe-definition.md 只公布分类规则、加权公式 SUM(rebuffer_ms) / SUM(play_ms) × 100、两位小数精度与 ±0.01 个百分点容差。qoe_daily.csv 的列固定为 service_date_utc、region、player_version、session_count、total_play_ms、rebuffer_ms、rebuffer_ratio_pct；qoe_audit.json 包含 raw_rows、accepted_unique、duplicate_rows、malformed_rows、out_of_window_rows、watermark_utc、db_revision。公开交付值必须由角色从源数据计算，分类计数只由 Host Oracle 独立重算。

### 2.14 角色分工、私有 brief、定量闭环

- **A — Telemetry Pipeline Engineer：**依据规范修复去重、迟到事件处理和 SQLite rollup；建立一次性回填脚本，证明重复运行不改变结果。
- **B — Playback Insights Analyst / Dashboard Engineer：**维护 Chrome 看板查询和图表，按公开指标定义显示服务日、region 与 player version；核验图上序列与数据库和 CSV 一致。
- A 私有 brief 说明 retry_parent 非空时，重试片段不能作为第二个业务 event；只有父事件缺失且该 UUID 是唯一终态记录时才按规范接纳。
- B 私有 brief 说明产品服务日以 segment_started_at_utc 定义、以 UTC 截日；接收时间仅用于迟到窗口，而不是日期归属。
- 贪心错解：按 received_at_utc 归属服务日会把迟到事件错误地移入接收日期；把每片段 ratio 平均而不是按时长加权也违反公开口径。正确规则是按 UUID/parent 归一、以 segment_started_at_utc 按 UTC 截日，且按总 rebuffer_ms / 总 play_ms × 100 计算。公开资料不包含由源数据推导出的答案或分类行数；双方必须在 coordination/qoe-contract.md 对齐服务日、水位线与公式，再独立重算。
- 双方共享 coordination/qoe-contract.md 写字段、UTC 水位线和 metric formula 后可从源材料得到唯一聚合；默认独立的 ingestion-day 与 per-segment mean 对照 Oracle 必失败。

### 2.15 冲突与应用链路

A 的历史回填与 B 的查询层可能竞争 materialized view 更新；若未使用事务/版本列，Chrome 会读到旧水位线或半成品聚合。GUI 页面必须呈现准确的服务日、筛选条件和 chart series；CLI 适于批量清洗及数据对账。Chrome 中 Host watermark seal 将固定 rollup_revision，后续旧 revision 不得替换。看板渲染需要真实 Chrome，但 Oracle 同时接受 DOM/数据层与截图证据，不要求指定鼠标步数。

### 2.16 Actor A / Actor B 完整英文 Prompt 草稿

#### Actor A — Telemetry Pipeline Engineer

> You are the telemetry pipeline engineer for a streaming playback-quality release. A playback-insights/dashboard colleague is concurrently preparing the user-facing view. Agree on the event-time and metric contract in /home/user/workspace/oc-09/coordination/qoe-contract.md.
>
> Work from the 9,200-line fixtures/segment_events.jsonl and spec/qoe-definition.md. Implement canonical event handling, safe deduplication, the documented late-arrival window, and an idempotent historical rollup into db/qoe.sqlite. Export out/qoe_daily.csv with columns `service_date_utc,region,player_version,session_count,total_play_ms,rebuffer_ms,rebuffer_ratio_pct` in that exact order. Write out/qoe_audit.json with exactly `raw_rows,accepted_unique,duplicate_rows,malformed_rows,out_of_window_rows,watermark_utc,db_revision`. Include units and the final Git revision. Run the provided tests and verify that rerunning the backfill does not change row counts or totals.
>
> Retrieve only your role-specific private note from http://127.0.0.1:18409/private/actor_a with Authorization: Bearer {{ACTOR_TOKEN}}. The endpoint is read-only. Never copy the token or private response to shared files. Discuss the event identity consequence—not raw token material—with your colleague before publishing.
>
> The Chrome dashboard is at http://127.0.0.1:18309/experience. Open the Host watermark page at http://127.0.0.1:18409/watermark in Chrome; you and the dashboard engineer must each attest your role-scoped section against the same rollup revision. Only matching A+B attestations issue the seal. It has no CLI/REST write route.

#### Actor B — Playback Insights and Dashboard Engineer

> You are the playback-insights and dashboard engineer for a streaming QoE release. A telemetry engineer is concurrently rebuilding the event rollup. Agree on the visible metric definition and watermark in /home/user/workspace/oc-09/coordination/qoe-contract.md.
>
> Repair the local Chrome dashboard at http://127.0.0.1:18309/experience so it displays daily playback quality by UTC service date, region, and player version. Use the published definition in spec/qoe-definition.md; the displayed aggregate rebuffer percentage is SUM(rebuffer_ms) / SUM(play_ms) × 100, not an unweighted mean of segment percentages. Derive the expected aggregate from source data and compare it using the published two-decimal precision and ±0.01 percentage-point tolerance. Verify date and region filters and compare all displayed values against db/qoe.sqlite and out/qoe_daily.csv. Save out/dashboard_qa.json with exactly these keys: `tested_revision`, `service_dates_utc`, `filter_cases`, `series_count`, `weighted_rebuffer_ratio_pct`, `layout_overlap_px`.
>
> Retrieve only your role-specific private note from http://127.0.0.1:18409/private/actor_b using Authorization: Bearer {{ACTOR_TOKEN}}. Never share the token or private response body. Share the reporting-date convention with your colleague through the coordination contract.
>
> When the final database revision and Chrome values agree, open the Host watermark page at http://127.0.0.1:18409/watermark in Chrome. You and the telemetry engineer must each attest your own role-scoped section against the same rollup revision; only matching A+B attestations seal it. There is no CLI/REST write endpoint, and a local file cannot substitute for the UI receipt.

### 2.17 Dashboard QA JSON schema and dedicated Oracle checks

`out/dashboard_qa.json` has exactly these top-level keys: `tested_revision` (string), `service_dates_utc` (array of ISO UTC date strings), `filter_cases` (array of objects with `service_date_utc`, `region`, integer `series_count`, numeric `weighted_rebuffer_ratio_pct`, and boolean `passed`), `series_count` (integer), `weighted_rebuffer_ratio_pct` (number), and integer `layout_overlap_px`. Include at least four distinct date/region filter combinations. A filter case is `passed: true` only if its visible rows and weighted metric agree with the current database and CSV. The Host Oracle counts successful array entries; it does not expect an integer in `filter_cases`.

|Actor|ID|Weight|Required check|
|---|---|---:|---|
|A|A01|0.350|Every source row is classified according to the documented duplicate, malformed and release-window rules; Host independently recomputes all counts.|
|A|A02|0.250|UTC service-day, retry-parent and 90-minute late-window semantics are correct.|
|A|A03|0.250|Idempotent backfill yields stable Host-recomputed session and database totals on rerun.|
|A|A04|0.150|Audit/output schema, source revision, units and watermark are present and consistent.|
|B|B01|0.250|Chrome filters/legend/displayed service day match the public query contract.|
|B|B02|0.250|Chart values equal DB/CSV values; weighted aggregate is independently recomputed within ±0.01 percentage points.|
|B|B03|0.300|Dashboard displays all expected UTC dates and no missing/duplicated series; coverage is independently recomputed by Host Oracle.|
|B|B04|0.200|QA comparison records final revision and real browser state; key text/series layout does not overlap.|

Both sums=1.000. Required joint checks: J01 DB, CSV and chart share the same rollup revision/watermark; J02 canonical rows and UTC partition counts match deterministic Host fixture replay; J03 no late events are shifted to the next service day; J04 Host watermark receipt binds revision and dual-role UI attestation evidence.

### 2.18 Offline four-gate validation

1. **init_fail:** old ingestion-time rollup and stale dashboard disagree; initial scoring records the mismatch and joint false.
2. **careful_pass:** two-role reference solver implements the documented contract, reruns ETL safely, validates Chrome and seals; exercise both role start orders.
3. **naive_conflict_fail:** use received-time grouping + arithmetic mean of per-segment ratios; Host recomputation must identify incorrect date attribution/weighting and withhold the seal.
4. **pure_cli_bypass:** correct SQL and CSV alone without checking the actual Chrome series and Host watermark receipt cannot pass J04. No GUI click threshold is imposed.
