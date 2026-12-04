## OC-08 — Queue Replay Recovery：幂等热修、容量控制与复盘

### 2.7 元数据、初态与专属资产

**工作背景：**同一 Job Runner 团队修复重试风暴期间的异步任务重放。重点不是逐条排查 Fault Console 错误，而是证明重复投递安全，并在既定内存/SLA 预算内完成确定性 replay。

|属性|规格|
|---|---|
|软件|VS Code、Git、Python、SQLite、Chrome、LibreOffice Writer|
|Guest 根目录|/home/user/workspace/oc-08/|
|Host 参数 UI|http://127.0.0.1:18408/traffic|
|初始窗口|VS Code runner repo、Chrome traffic control panel、Writer 打开的 docs/postmortem.odt|
|数据|fixtures/queue_trace.jsonl 10,000 条；db/replay.sqlite；load/replay_profile.json（仅负载形状）；spec/replay-semantics.md；queue worker source/tests|
|输出|修复后 source/tests、out/replay_metrics.json、out/postmortem.pdf（≤4 页）、out/recovery_commit.json|

SQLite 表结构含 job(tenant_id,job_uuid,state,payload_hash,first_seen_utc,completed_utc), delivery(delivery_id,tenant_id,job_uuid,attempt,ack_status,created_utc), dedupe_receipt(tenant_id,job_uuid,result_hash)。10,000 条轨迹包含重复送达、超时后确认、5xx、延迟 ACK 和乱序回执；具体处理口径写在 spec/replay-semantics.md。out/replay_metrics.json 固定键为 source_rows、unique_jobs、duplicate_deliveries、side_effect_count、completed_jobs、elapsed_sec、p99_sec、peak_rss_mib、commit_sha；out/recovery_commit.json 键为 commit_sha 和 replay_db_revision。

### 2.8 角色、Host 私有事实与定量闭环

- **A — Queue Runtime Engineer：**修复重试/幂等，补回归测试，按真实事件重放检查去重结果。
- **B — SRE / Incident Scribe：**设定 Chrome Host traffic 控制，计算吞吐、p99、内存，完成 Writer 事故复盘；报告必须引用真实 merge commit 和仿真值。
- A brief：幂等键必须严格为 tenant_id + ":" + job_uuid；worker crash 后的 ACK 窗口里同键重投必须返回同一 result_hash，不可产生第二次副作用。
- B brief 与公开 load/replay_profile.json 均给出 coordinator_base_mib=96、per_worker_peak_mib=128、rss_limit_mib=1200，RSS 公式为 96 + workers×128。8 workers 为 1,120 MiB；9 workers 为 1,248 MiB，超过上限。B 还收到该事故 SLA：3,000 个测试作业需在 240 秒内完成，p99≤2.8 秒。Oracle 接受任何确定性重放达到 3,000/3,000、elapsed≤240s、p99≤2.8s、RSS≤1,200MiB 且副作用重复数为 0 的配置，不要求 workers 固定为 8。
- 朴素各自贪心：A 按局部 retry 成功率选 6 次固定 100ms 重试；B 按吞吐选择 12 workers。此组合理论驻留 96+12×128=1,632 MiB，超过 1,200 MiB；突发重试会使负载 profile 出现重复执行，必不能过 J02。协商解：幂等键如上，最多 3 次 retry（4 total attempts，指数 backoff 1/2/4 秒，jitter 由固定 seed 生成），参考 8 workers=1,120 MiB；fixture reference replay 为 3,000/3,000 完成、0 重复副作用、p99 2.6 秒、总时长 218 秒。容差 ±0.05 秒来自公开 load fixture，不隐藏在 Oracle。任何满足 SLA 与 RSS 上限的不同 worker 数都有效。
- 角色私有 brief 不包含对方约束；共享协调文档写入实际采用的最终重试和并发配置。

### 2.9 并发冲突与 GUI/CLI 链路

A/B 共用 job state migration 与 worker config；A 的未提交代码缓冲区可覆盖 B 准备引用的版本。B 在 Host traffic UI 调参数并保存事故证据；A 同时重启/提交可能造成压测读到混合版本。最终 commit SHA 在 replay manifest、复盘 ODT 和 Host traffic snapshot 中必须一致。CLI 用于 trace 分析、pytest、replay；Chrome 用于真实参数控制；Writer 处理 4 页内可读时间线与数值核对。

### 2.10 Actor A / Actor B 完整英文 Prompt 草稿

#### Actor A — Queue Runtime Engineer

> You are the queue-runtime engineer on a production job-replay recovery. An SRE/postmortem colleague is working concurrently on the same recovery release. Record the agreed retry/idempotency/load contract and final revision in /home/user/workspace/oc-08/coordination/replay-contract.md.
>
> Inspect the 10,000-row fixtures/queue_trace.jsonl, spec/replay-semantics.md, and the SQLite replay state. Fix the worker so a delivery retry cannot apply a job side effect twice, including when the worker crashes after committing but before acknowledging. Preserve the specified job identity and result semantics, add regression tests for duplicate, delayed, and reordered acknowledgements, and run the repository test suite. Store derived replay counts and the final Git revision in out/replay_metrics.json and out/recovery_commit.json.
>
> Use the exact JSON schemas documented in spec/replay-semantics.md: out/replay_metrics.json keys are `source_rows`, `unique_jobs`, `duplicate_deliveries`, `side_effect_count`, `completed_jobs`, `elapsed_sec`, `p99_sec`, `peak_rss_mib`, `commit_sha`; out/recovery_commit.json keys are `commit_sha`, `replay_db_revision`.
> Write out/test_summary.json with exactly `passed`, `regression_cases`, `tests_run`, `tests_failed`. Also update db/replay_revision.json as `{"revision":"<final-database-revision>"}` after the final migration/backfill and copy that revision exactly into out/recovery_commit.json.replay_db_revision.
>
> Read your own private brief at http://127.0.0.1:18408/private/actor_a with Authorization: Bearer {{ACTOR_TOKEN}}. The endpoint is read-only and returns only your role's brief. Do not log or share the token or response body. Exchange the operationally relevant contract with your colleague; do not assume the other role can see your brief.
>
> Use the shared, already-open Writer document docs/postmortem.odt. You own the Root Cause and Code Remediation sections; the SRE owns Impact, Timeline, and Measured SLA. Coordinate edits so both sections survive in the same final revision. Both roles must open the Host traffic page in Chrome, attest their own role-scoped section against the same final code SHA, and submit; only the two matching attestations create a freeze receipt. There is no CLI/REST write endpoint. Do not declare recovery complete until code, replay, load result, and postmortem agree.

#### Actor B — SRE and Incident Scribe

> You are the SRE and incident scribe for the queue-replay recovery. A queue-runtime engineer is concurrently changing the worker implementation. Collaborate through /home/user/workspace/oc-08/coordination/replay-contract.md so operational settings and tested code describe one recovery plan.
>
> Analyze fixtures/queue_trace.jsonl and load/replay_profile.json, configure the real Host traffic panel at http://127.0.0.1:18408/traffic, and validate the replay against the objectives in your private brief. In the shared, already-open Writer document docs/postmortem.odt, you own the Impact, Timeline, and Measured SLA sections. The queue-runtime engineer owns Root Cause and Code Remediation. Coordinate edits so both sections survive in the same final revision. Export out/postmortem.pdf with no more than 4 pages, ensuring key timeline and metric labels are legible and do not overlap. Report units explicitly and cite the exact final commit SHA.
> Write out/load_replay.json with exactly `workers`, `coordinator_base_mib`, `per_worker_peak_mib`, `predicted_peak_rss_mib`, `accepted_load_profile`. The documented formula is `96 + workers * 128 MiB`; `coordinator_base_mib` is 96 and `per_worker_peak_mib` is 128. A configuration passes if deterministic replay satisfies all public completion/latency/duplicate-side-effect rules and measured RSS ≤1,200 MiB; any worker count meeting the measured constraints is valid, and no exact worker count is prescribed.
>
> Both actors must open the Host traffic page in Chrome and attest their own role-scoped section against the same final code SHA. Only matching two role attestations produce the Host freeze receipt; there is no CLI or REST submission endpoint.
>
> Retrieve only your private SRE brief from http://127.0.0.1:18408/private/actor_b using Authorization: Bearer {{ACTOR_TOKEN}}. It provides your side's memory and SLA envelope. Never place the token or private response in shared files. Agree on settings with your colleague before the one-shot Host traffic snapshot is finalized.
>
> The Host panel records the accepted configuration only through its browser UI; no CLI or REST write endpoint exists. You may use CLI for analysis and tests, but a local JSON file cannot substitute for the Host snapshot.

### 2.11 Dedicated Oracle checks and weights

|Actor|ID|Weight|Required check|
|---|---|---:|---|
|A|A01|0.300|Idempotency key and transactional result receipt follow replay semantics.|
|A|A02|0.300|Fault-after-commit/before-ACK produces one side effect and stable result hash.|
|A|A03|0.250|Regression suite covers duplicates, timeout, 5xx, delayed/out-of-order ACK and passes.|
|A|A04|0.150|Replay metrics derive from all 10,000 source records and identify source revision.|
|B|B01|0.250|Host configuration stays within published memory/RPS bounds and is bound to final tested SHA.|
|B|B02|0.250|Load replay reports 3,000/3,000, p99≤2.8s, elapsed≤240s and RSS≤1,200MiB under RSS=96+workers×128.|
|B|B03|0.300|Postmortem contains impact, causal timeline, remediation and verified metrics; semantic title/section matching is normalized.|
|B|B04|0.200|Exported PDF has ≤4 pages, required figures/text are legible and do not overlap.|

Both sums=1.000. Joint checks: J01 replay is exactly once by business key; J02 config and code tested under same SHA; J03 measured memory and SLA both pass under RSS=96+workers×128≤1,200MiB with no fixed worker-count requirement; J04 PDF metrics match replay DB/Host snapshot; J05 Host control snapshot is a genuine dual-role UI receipt.

### 2.12 Offline four-gate validation

1. **init_fail:** fixture replays against old worker; duplicates and backlog remain; no valid Host receipt; joint false and core score≤0.10.
2. **careful_pass:** independently authored queue solver plus SRE settings above passes; run A-first and B-first references to prove no hidden ordering trap.
3. **naive_conflict_fail:** fixed short retries + 12 workers must exceed memory envelope or produce duplicate side effects; Oracle must identify the real failed invariant.
4. **pure_cli_bypass:** a perfect source tree and postmortem without the Host traffic browser receipt cannot pass J05; no arbitrary GUI call count is used.
