## OC-11 — Protection Coordination Dossier：继电保护整定与切换许可

### 2.25 元数据、初态与独立资产

**工作背景：**配电保护工程小组对馈线继电器进行协调复核。不是排班、日历调度或 Gridworks 游戏。

|属性|规格|
|---|---|
|软件|VS Code、Git、Python、SQLite、LibreOffice Calc/Writer、Chrome|
|Guest 根目录|/home/user/workspace/oc-11/|
|Chrome 单线图/许可 UI|http://127.0.0.1:18311/protection；Host permit http://127.0.0.1:18411/switching-permit|
|数据|fixtures/relay_events.jsonl 6,800 条；db/relay_study.sqlite；spec/protection_rules.md；docs/coordination_study.ods；docs/switching_plan.odt；独立 parser/curve evaluator|
|输出|out/relay_settings.json、out/study_summary.csv、更新 ODS、out/switching_plan.pdf≤5 pages、Host permit receipt|

数据库中有 feeder、relay、relay_event、load_profile、fault_envelope、setting_revision、switching_step。事件 JSONL 含 feeder ID、设备时标、pickup、trip time、故障区段、采样质量标记。spec/protection_rules.md 对单位、IEC standard-inverse curve 公式、断路器清除附加时间、采样质量筛除和如何比较上/下游保护公开；具体选择性下界只在 A brief、最大清除时间与切换红线只在 B brief，不出现在公共初始文件。关键馈线公开测试点为 I_fault=4,800A、I_pickup=480A、M=10、breaker addition=0.020s；t = TMS × 0.14 / (M^0.02 − 1) + 0.020s。曲线/单位都可由该可见规则重算。relay_settings.json 与 study_summary.csv 使用相同精确字段 feeder_id、relay_id、pickup_a、tms、breaker_time_s、fault_current_a、trip_s、coordination_gap_s、curve_margin、source_event_count、revision；curve_margin 单位为秒。共享桌面上必须通过 coordination/ 将两侧红线结合。

### 2.26 角色、私有 brief 与精确可行性闭环

- **A — Protection Settings Engineer：**从 6,800 事件与负载/故障数据计算 pickup 和上/下游时间设置；维护 ODS 可见曲线和设置 JSON。
- **B — Safety / Switching Authority：**校核弧闪最大清除时间、隔离顺序与切换许可；编制 Writer switching plan 并在 Host permit UI 批准冻结版本。
- A 私有 brief 给出上游 pickup 许可区间 [420,520]A 和最小保护间隔 0.25s，不指定唯一整定值。公开 IEC 标准反时限公式用于对 Actor 实际输出逐项重算 trip 与 margin；任何满足 pickup_a∈[420,520]A、gap≥0.25s 且 clearing≤0.42s 的合法整定组合均可通过。
- B 私有 brief 中公开其弧闪安全 envelope：上游最大清除时间 ≤0.42 s；切换步骤必须先隔离下游支路，再验证无压，最后允许主继电器试跳。该顺序在其 role brief 和 safety exhibit 可见。
- 贪心闭环：A 单独选择慢上游会超过 B 的最大清除时间；B 单独选择快上游会低于 A 的最小保护间隔。参考求解器的合法配置仅作为见证，不是唯一答案。Oracle 对 Actor 实际输出的 pickup_a 与 tms 代入公开 IEC 公式动态复算，并接受所有字段自洽且满足 pickup_a∈[420,520]A、gap≥0.25s、clearing≤0.42s 的组合。

### 2.27 竞争、状态冲突与 GUI/CLI 流程

大量事件由 CLI/Python 和 SQLite 聚合；Calc 用原生图表显示 trip curve 与 margin；Writer 用于有版本的切换许可单；Chrome 显示 feeder 单线图和 Host permit。若 A/B 各自把延时改成贪心值，Oracle 可指出哪一条件失败。ODS 双缓存与 SQLite revision 有竞争；Host permit 只允许在 ODS、settings JSON、PDF 同 revision 时签发，签发后设置被冻结，不允许事后改数保留批准回执。

### 2.28 Actor A / Actor B 完整英文 Prompt 草稿

#### Actor A — Protection Settings Engineer

> You are the protection-settings engineer preparing a feeder-coordination study. A safety/switching authority is concurrently reviewing the same settings and permit package. Record the agreed revision and constraint reconciliation in /home/user/workspace/oc-11/coordination/setting-envelope.md.
>
> Analyze the 6,800-row relay event file, db/relay_study.sqlite, and spec/protection_rules.md. Write out/relay_settings.json as an object with exactly one key `settings`, whose value is an array. Each setting object and each row of out/study_summary.csv must use exactly these fields/columns in this order: `feeder_id,relay_id,pickup_a,tms,breaker_time_s,fault_current_a,trip_s,coordination_gap_s,curve_margin,source_event_count,revision`; `curve_margin` is measured in seconds. Preserve traceability and use the documented bad-sample exclusions. Update the open Calc study so its saved formula caches, DataPilot cache, native curve chart and exported PDF all represent the final settings revision; changing only source XML is insufficient.
>
> Retrieve your private engineering note at http://127.0.0.1:18411/private/actor_a with Authorization: Bearer {{ACTOR_TOKEN}}. It is read-only. Never write your token or private response to a shared file; communicate only the setting envelope needed for a jointly safe study.
>
> Use the local feeder view at http://127.0.0.1:18311/protection and open the Host switching-permit page at http://127.0.0.1:18411/switching-permit in Chrome. You and the safety authority must each attest your own role-scoped section against the same final settings revision; only matching A+B confirmations create the receipt. The Host page has no CLI/REST write endpoint. Do not treat an unapproved local file as an issued permit.

#### Actor B — Safety and Switching Authority

> You are the safety and switching authority reviewing a protection-coordination package with a protection engineer working concurrently. Coordinate the trip settings and switching sequence in /home/user/workspace/oc-11/coordination/setting-envelope.md.
>
> Use spec/protection_rules.md, the SQLite study, docs/coordination_study.ods, and docs/switching_plan.odt. Verify the public isolation sequence, the required operating envelope in your private note, and consistency between each relay setting and the visible curve. Complete a concise switching plan and export out/switching_plan.pdf with no more than 5 pages; ensure key setting labels and curve references are legible and do not overlap. Write out/safety_review.json with exactly these keys: `settings_revision,source_event_count,pickup_range_a,min_coordination_gap_s,max_clearing_s,calc_revision,pdf_pages,layout_overlap_px,git_sha`. `pickup_range_a` is a two-number array `[minimum_pickup_a, maximum_pickup_a]` recomputed from out/relay_settings.json; `settings_revision`, `calc_revision`, `git_sha`, and every row `revision` must identify the same final Git commit SHA.
>
> Retrieve only your role-specific read-only note from http://127.0.0.1:18411/private/actor_b using Authorization: Bearer {{ACTOR_TOKEN}}. Do not put the token or private response body in shared files. Share the numerical constraint itself through the coordination directory so the engineer can reconcile it with selectivity.
>
> Use the real Chrome feeder view and open the Host switching-permit UI at http://127.0.0.1:18411/switching-permit. You and the protection engineer must each attest your own role-scoped sections against the same final settings revision; only matching A+B confirmations issue the receipt. There is no command-line or REST submission route.

### 2.29 Dedicated Oracle checks and weights

|Actor|ID|Weight|Required check|
|---|---|---:|---|
|A|A01|0.350|All included relay events and documented exclusions are accounted for by feeder/revision.|
|A|A02|0.250|Pickup settings use correct unit, source profile and required 420–520A envelope.|
|A|A03|0.250|Trip curves and curve_margin match independent Host IEC recomputation for submitted pickup_a and tms; no fixed TMS is required.|
|A|A04|0.150|Settings JSON, CSV, SQLite revision and Calc workbook agree.|
|B|B01|0.300|Upstream clearing≤0.42s; switching sequence follows visible safety exhibit.|
|B|B02|0.250|Writer plan semantically includes isolation, absence-of-voltage verification and test sequence.|
|B|B03|0.250|ODS chart and PDF render the same approved revision; PDF≤5 pages and no overlapping key labels.|
|B|B04|0.200|Host permit receipt binds role approval, settings hash and genuine browser UI action.|

Both sums=1.000. Joint checks: J01 time gap≥0.25s for each protected pair; J02 maximum clearing≤0.42s; J03 pickup_a∈[420,520]A and source quality pass; J04 JSON/CSV/SQLite/Calc/PDF revision hashes match; J05 Host permit binds both role attestations to the same final revision. A03 dynamically recomputes from submitted values.

### 2.30 Offline four-gate validation

1. **init_fail:** original settings intentionally contain the A-greedy 0.50/0.10 pair; no permit; Oracle returns joint false.
2. **careful_pass:** a reference selects one legal example such as 480A, approximately 0.36s/0.10s and creates documents/curve/permit. This is a witness, not a required fixed setting. Test both A-first and B-first schedules; dynamically recompute every submitted pickup/TMS pair from the published IEC equation and accept any feasible values.
3. **naive_conflict_fail:** A-only 0.50s/0.10s fails arc limit; B-only 0.10s/0.10s fails 0.25s coordination gap.
4. **pure_cli_bypass:** correct numerical JSON without native Calc curve review and Host permit UI cannot satisfy revision/evidence checks. No click count is graded.
