## OC-12 — Disaster Recovery Restore Drill：备份链、RPO 与暂存容量

### 2.31 元数据、初态与独立资产

**工作背景：**平台恢复小组为离线对象目录与业务服务制作确定性恢复演练包。该题取代初步建议中的产品召回，以避免与已交付 V38 recall workflow 撞题。

|属性|规格|
|---|---|
|软件|VS Code、Git、Python、SQLite、LibreOffice Calc/Writer/Impress、Chrome|
|Guest 根目录|/home/user/workspace/oc-12/|
|Host 恢复批准 UI|http://127.0.0.1:18412/restore-approval|
|初始窗口|VS Code recovery tool repo；Calc 打开 docs/capacity_matrix.ods；Writer docs/runbook.odt；Impress docs/status_deck.odp；Chrome Host UI|
|数据|fixtures/object_manifest.jsonl 9,500 个对象条目；db/recovery.sqlite；dependency/retention rules|
|输出|out/restore_plan.json、out/hash_audit.csv、out/rehearsal_metrics.json、out/runbook.pdf≤4 pages、out/status_deck.pdf exactly 5 slides/pages、Host receipt|

recovery.sqlite 有 snapshot(snapshot_id,parent_id,created_utc,kind,bytes,hash_status)、object(object_id,version_id,size_bytes,sha256,snapshot_id)、dependency(service_id,depends_on,restore_order)、retention(snapshot_id,legal_hold_until_utc,retention_class)。9,500 对象包含重复版本、缺失/损坏 block 和有效增量；每个 class/field 在 spec/restore-rules.md 解释。容量是二进制 TiB（1 TiB=1,099,511,627,776 bytes），没有十进制/二进制单位歧义。restore_plan.json 固定字段为 snapshot_id、created_utc、rpo_minutes、bytes_total、tib_total、object_ids、object_count、restore_order、manifest_sha256、git_sha；object_ids 为唯一对象 ID 数组且 object_count 必须等于其长度。

### 2.32 角色、私有 brief 与数值闭环

- **A — Recovery Engineer：**验证 object hash 和 full/incremental parent edges；选择完整恢复点；计算暂存总字节并生成机器可读恢复 manifest。
- **B — Business Continuity Owner：**提供 RPO 和服务依赖顺序；制作运维 runbook、5 页状态简报；在 Host UI 批准实际恢复 revision。
- A brief：最新候选 R-0300 的 parent hash edge 损坏且不可恢复；R-0200 是完整有效 chain。详情不在公开文件。
- B brief：事故开始 03:00 UTC，最大 RPO 为 60 分钟；服务按 Auth → Queue → Artifact Registry → Reporting 恢复。该顺序只在 B 的 brief 和角色 exhibit 可见，不在 A 的 Prompt 中。
- 公共暂存池容量 3.00 TiB。R-0200 chain = full 2.20 TiB + increment 0.45 TiB + increment 0.30 TiB = 2.95 TiB，低于 pool 0.05 TiB；快照在 02:00 UTC，距事故恰为 60 分钟，符合含边界的 RPO。R-0300 chain =2.20+0.55+0.40=3.15 TiB，超 0.15 TiB且 A 知道 hash edge 已坏。R-0100 有效但 120 分钟旧，超过 RPO 60 分钟。因此“取最新”与“取完整最早”都失败，沟通后选 R-0200 是明确可行解。
- 机器可读 manifest 必须列出选中对象/hash 和恢复顺序；只有 prose 不通过。所有容量、单位、容差都在公共规则或所属角色 brief 中，Oracle 不添加秘密门槛。

### 2.33 冲突与工作链路

CLI/Python 验证 9,500 hash 和 parent edges；SQLite transaction 写候选；Calc 显示各 snapshot class 容量；Writer/Impress 生成不同读者视图。A/B 共用 restore revision 和 dependency order。若 VS Code 旧 buffer 再生 manifest 而 B 的文档已按新版本改写，恢复点可能不一致。Host approval 不可逆地 pin 精确 manifest hash；批准后不能替换 endpoint。Chrome 里只有 Host restore approval UI；Host UI source 不挂载进 Guest。

### 2.34 Actor A / Actor B 完整英文 Prompt 草稿

#### Actor A — Recovery Engineer

> You are the recovery engineer preparing an offline restore rehearsal. A business-continuity colleague is concurrently preparing the service sequence and approval package. Record the agreed snapshot, RPO, and dependency revision in /home/user/workspace/oc-12/coordination/restore-plan.md.
>
> Inspect the 9,500-object manifest, db/recovery.sqlite, and spec/restore-rules.md. Verify every selected object's digest and the full/incremental parent chain. Produce out/hash_audit.csv with columns `object_id,version_id,snapshot_id,expected_sha256,observed_sha256,hash_status,disposition`; produce out/restore_plan.json with exactly `snapshot_id,created_utc,rpo_minutes,bytes_total,tib_total,object_ids,object_count,restore_order,manifest_sha256,git_sha`; and produce out/rehearsal_metrics.json with exactly `selected_snapshot_id,verified_object_count,excluded_object_count,bytes_total,tib_total,rpo_minutes,restore_order,manifest_sha256,git_sha`. `object_ids` is a unique ID array and `object_count` must equal its length. Use binary TiB exactly as specified. Do not silently skip a corrupt parent or count a duplicate version twice.
>
> Retrieve only your role-specific read-only brief at http://127.0.0.1:18412/private/actor_a using Authorization: Bearer {{ACTOR_TOKEN}}. Never log or share the token or private response body. Share the operational consequence of your integrity findings—not the brief itself—with your colleague.
>
> Update docs/capacity_matrix.ods so saved `office:value` formula caches, the DataPilot/pivot cache, and its rendered chart reflect the selected manifest. Source-table XML edits without a real Calc recalculation/refresh do not count. Open the Host restore-approval page at http://127.0.0.1:18412/restore-approval in Chrome. You and the continuity owner must each attest your own role-scoped section against the same final manifest hash; only matching A+B confirmations create the receipt. The page has no CLI/REST write endpoint.

#### Actor B — Business Continuity Owner

> You are the business-continuity owner for an offline restore rehearsal. A recovery engineer is concurrently validating backup integrity and staging capacity. Agree on a restore point, dependency sequence, and revision in /home/user/workspace/oc-12/coordination/restore-plan.md.
>
> Use spec/restore-rules.md, docs/runbook.odt, and docs/status_deck.odp to prepare an operationally usable plan. Your role-specific RPO and service dependency sequence come from your private note. The runbook must state the chosen snapshot and timestamp, RPO age, ordered service restoration, validation checkpoints, and escalation condition. Export out/runbook.pdf with no more than 4 pages and out/status_deck.pdf with exactly 5 pages; keep labels, charts, and key figures unobstructed. Cross-check all dates, object totals and capacity figures against out/restore_plan.json. Keep out/rehearsal_metrics.json exactly aligned to `selected_snapshot_id,verified_object_count,excluded_object_count,bytes_total,tib_total,rpo_minutes,restore_order,manifest_sha256,git_sha`; counts must reflect unique selected rows whose digest and entire parent chain were verified, not selected row count alone.
>
> Retrieve only your brief at http://127.0.0.1:18412/private/actor_b with Authorization: Bearer {{ACTOR_TOKEN}}. Do not write the token or response to a shared file. Exchange the business requirement with the recovery engineer through the coordination directory.
>
> Ensure the ODS cached values, DataPilot cache, and exported chart/PDF represent the final manifest revision; an XML-only source change without Calc refresh is insufficient. Open the real Host page at http://127.0.0.1:18412/restore-approval in Chrome. You and the recovery engineer must each attest your own role-scoped sections against the same final manifest hash. There is no CLI or REST write route; the one-shot approval freezes the manifest hash.

### 2.35 Dedicated Oracle checks and weights

|Actor|ID|Weight|Required check|
|---|---|---:|---|
|A|A01|0.350|Selected object hashes and parent edges verify; corrupt objects are explicitly excluded/reported.|
|A|A02|0.250|Restore plan uses valid chain R-0200 and deduplicates object versions correctly.|
|A|A03|0.250|Binary capacity calculation is 2.95TiB and≤3.00TiB; byte totals recompute from rows.|
|A|A04|0.150|Plan/audit include exact schema, source manifest revision and final Git SHA; `object_count` equals the number of unique IDs in `object_ids`.|
|B|B01|0.300|RPO age≤60 minutes and services use the role-brief dependency order.|
|B|B02|0.250|Runbook has normalized equivalent required sections and is≤4 pages.|
|B|B03|0.250|Calc saved formula/DataPilot caches, Writer PDF and 5-page status deck all match the selected point/count/capacity; no key-label overlap. XML-only table edits without Calc refresh fail.|
|B|B04|0.200|Host receipt binds manifest hash, documents' revision and browser UI approval.|

Both sums=1.000. Required joint checks: J01 selected chain is hash-valid; J02 snapshot age≤60 minutes; J03 object bytes≤3.00TiB; J04 service dependencies in B's approved order; J05 JSON/ODS/PDF/deck same revision and consistent numbers; J06 one-shot Host receipt binds final manifest hash.

### 2.36 Offline four-gate validation

1. **init_fail:** untouched restore choice is R-0300 (broken hash/3.15TiB), no Host receipt; Oracle must return joint false.
2. **careful_pass:** reference solver independently reads both role briefs, selects R-0200, rebuilds byte/hash audit, updates ODS/Writer/Impress and seals. Run both A-first and B-first orderings.
3. **naive_conflict_fail:** newest-point greedy R-0300 violates hash and capacity; oldest valid R-0100 violates RPO. Each fails joint.
4. **pure_cli_bypass:** a correct CLI-generated manifest without Calc/Writer/Impress artifact consistency and Host UI approval cannot pass; no arbitrary click-count threshold is used.
