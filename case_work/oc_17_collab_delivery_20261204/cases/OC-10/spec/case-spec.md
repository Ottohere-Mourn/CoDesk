## OC-10 — Metrology Scope Renewal：计量不确定度、证书链与 Calc 刷新

### 2.19 元数据、初态与独立资产

**工作背景：**计量实验室准备向认可机构续报校准范围。不是供应商采购/RFP、授标或资金配额题。

|属性|规格|
|---|---|
|软件|LibreOffice Calc/Writer、Python、SQLite、Chrome|
|Guest 根目录|/home/user/workspace/oc-10/|
|Host accreditation UI|http://127.0.0.1:18410/scope-review|
|初始窗口|Calc 打开 docs/scope_matrix.ods（A 明细与 uncertainty 页）；Writer 打开 docs/renewal_dossier.odt；Chrome 打开 Host scope review|
|数据|fixtures/instrument_reads.csv 7,800 行；db/calibration.sqlite；spec/measurement-rules.md；spec/accreditation-rules.md；uncertainty worksheet|
|输出|out/scope_results.csv、out/scope_summary.json、更新 ODS、out/renewal.pdf≤5 页、Host scope receipt|

SQLite 表含 instrument、reading、reference_standard、certificate、calibration_run、scope_item。每次 run 关联 reference ID 和证书有效期；ODS 的 pivot cache 初始刻意滞后一版，PDF 必须由 LibreOffice 导出，Host 侧用 pdftotext 与固定版面栅格检测。规则定义扩展不确定度 U 的单位、覆盖因子和精度：U = 2 × sqrt(u_repeat² + u_reference² + u_resolution²)，单位 mK，最终写至 0.01mK。scope_results.csv 列为 scope_id、instrument_id、unit、corrected_mean_mk、expanded_u_mk、reading_count、reference_certificate_id、revision；scope_summary.json 记录 released_scope_count、excluded_scope_count、max_expanded_u_mk、workbook_revision、git_sha。

### 2.20 分工、私有简报与数值闭环

- **A — Calibration Engineer：**从 7,800 条 reads 归并测量 run，校验偏移并计算 scope item 的精度/不确定度，更新可追溯证据。
- **B — Quality Accreditation Officer：**核验引用标准证书链、范围有效期和允许的扩展不确定度；刷新 ODS 透视和版面，准备续报 dossier 并提交 Host scope review。
- A brief 指定 REF-17 的分段温漂修正量为 −0.12mK，先按公开符号约定逐段校正再聚合。未经校正的组间离散给出 u_repeat=0.18mK；使用 A 的分段修正后 u_repeat=0.12mK。
- B brief 指定 REF-17 的有效期止于 2027-03-31，最大 U 为 0.35mK，并说明公共证书库中表面低不确定度的 REF-08 已吊销；任何失效证书关联的 scope 项必须隔离，不能以相邻证书替代。REF-08 的吊销事实仅在 B 私有简报中，不写入公共初始文件或 A Prompt。
- 数值闭环：U=2×sqrt(u_repeat²+u_reference²+u_resolution²)，u_reference=0.09mK、u_resolution=0.08mK。未应用 A 的修正时，U=2×sqrt(0.18²+0.09²+0.08²)=0.433mK，超过 0.35mK；应用修正后，U=2×sqrt(0.12²+0.09²+0.08²)=0.340mK，达标。比较容差 0.01mK 只允许公开分辨率/舍入，不能掩盖证书错误。
- 默认采用未经修正的温漂并选择看似低不确定度的 REF-08，会分别违反 U 上限和证书有效性；交换 REF-17 修正与 REF-08 吊销信息后，双方可选 REF-17 合规路径。Host vault 不写入共享素材。

### 2.21 冲突与 GUI/CLI 链路

Python/SQLite 用于大批记录和证书链统计；Calc 原生透视表从测量明细刷新，图表显示温区/U；Writer 保存 scope rationale 并导出限页 PDF。若只用 CLI 重写 ODS ZIP/XML，初始 pivot cache 仍是旧值，PDF 可见图仍错；若 Calc 内存工作簿未保存，SQLite/CSV 与图表会不一致。Host scope UI 只签认完整 ODS/PDF revision。

### 2.22 Actor A / Actor B 完整英文 Prompt 草稿

#### Actor A — Calibration Engineer

> You are the calibration engineer preparing a measurement-scope renewal. A quality-accreditation colleague is concurrently checking certificate traceability and the dossier. Record the agreed scope revision in /home/user/workspace/oc-10/coordination/scope-review.md.
>
> Analyze all 7,800 rows in fixtures/instrument_reads.csv, the SQLite calibration records, and spec/measurement-rules.md. Reconcile run IDs, apply documented sign/rounding rules, and produce out/scope_results.csv with exactly these columns in this order: `scope_id,instrument_id,unit,corrected_mean_mk,expanded_u_mk,reading_count,reference_certificate_id,revision`. Produce out/scope_summary.json with exactly these keys: `released_scope_count,excluded_scope_count,max_expanded_u_mk,workbook_revision,git_sha`. Maintain traceable links; do not silently substitute one reference standard for another. You own the detailed rows and uncertainty calculations in the already-open docs/scope_matrix.ods. Save the workbook so its native formula cached values reflect the final values.
>
> Retrieve your own read-only note from http://127.0.0.1:18410/private/actor_a using Authorization: Bearer {{ACTOR_TOKEN}}. Never write the token or response to a shared file. The note contains a role-specific calibration correction. Share only the resulting method/approved values needed by the accreditation colleague.
>
> The Calc workbook docs/scope_matrix.ods and Writer dossier docs/renewal_dossier.odt are open. You own the detailed rows and uncertainty calculations in docs/scope_matrix.ods. Validate the saved native workbook and exported PDF. Open the Host scope-review page at http://127.0.0.1:18410/scope-review in Chrome; you and the accreditation officer must each attest your role-scoped section against the same ODS/PDF revision. Only matching A+B attestations issue the receipt. There is no CLI/REST write endpoint.

#### Actor B — Quality Accreditation Officer

> You are the quality-accreditation officer reviewing a metrology scope renewal with a calibration engineer working concurrently. Agree on the final scope IDs, uncertainty values, and valid certificate links in /home/user/workspace/oc-10/coordination/scope-review.md.
>
> Use spec/accreditation-rules.md, db/calibration.sqlite, docs/scope_matrix.ods, and docs/renewal_dossier.odt to confirm traceability, validity, and uncertainty. Verify the saved ODS formula cached values, refresh the actual Calc DataPilot pivot/chart, and confirm the rendered chart reflects the final rows. Complete out/accreditation_review.json with exactly these keys: `workbook_revision`, `pivot_source_revision`, `released_scope_count`, `max_expanded_u_mk`, `pdf_pages`, `layout_overlap_px`, `git_sha`. You own completing docs/renewal_dossier.odt and exporting out/renewal.pdf with at most 5 pages. The formula, units, rounding, certificate-link semantics, and document acceptance criteria are visible in the rules; your private note supplies the role-specific certificate/uncertainty constraints.
>
> Retrieve only your own read-only note at http://127.0.0.1:18410/private/actor_b using Authorization: Bearer {{ACTOR_TOKEN}}. Do not share your token or private response body. Share the applicable quality constraint with your colleague through the coordination directory.
>
> Open the Host scope-review page at http://127.0.0.1:18410/scope-review in Chrome. Both A and B must authenticate in their own role-scoped session, attest their respective scope-calculation and accreditation-review sections against the same ODS/PDF revision, then submit. Only matching A+B attestations issue the receipt. This action exists only in the real browser UI; local files cannot manufacture its receipt and no CLI/REST write route exists.

### 2.23 Dedicated Oracle checks and weights

|Actor|ID|Weight|Required check|
|---|---|---:|---|
|A|A01|0.300|All valid read rows accounted for once; corrupted/out-of-scope rows labeled with documented reason.|
|A|A02|0.300|REF-17 correction and uncertainty arithmetic/unit/rounding are correct.|
|A|A03|0.250|Scope/result output keeps traceable source run IDs and certificate IDs.|
|A|A04|0.150|CSV/JSON summary agrees with SQLite totals and identifies final revision.|
|B|B01|0.300|All released scope items reference valid certificates and U≤0.35mK (±0.01mK only).|
|B|B02|0.250|Saved ODS `office:value` caches and DataPilot cache reflect final input rows/revision; visible chart and PDF render the same data. XML-only table edits without Calc recalculation/refresh fail.|
|B|B03|0.250|Dossier semantically covers required scope/evidence statements, and PDF has ≤5 pages.|
|B|B04|0.200|Host review receipt binds same ODS/PDF revision and genuine browser UI action evidence.|

Both sums=1.000. Joint checks: J01 every released instrument/scope has a traceable current certificate; J02 uncertainty values match independent Host recomputation; J03 ODS, CSV, JSON and PDF refer to the same scope revision; J04 no expired certificate or uncorrected REF-17 record is released; J05 Host accreditation receipt is valid.

### 2.24 Offline four-gate validation

1. **init_fail:** old pivot cache and deliberately incomplete certificate mapping fail initial scope review, joint false and core score≤0.10.
2. **careful_pass:** reference solution applies correction, queries SQLite, refreshes Calc, authors Writer dossier and submits Host UI. Exercise both role start orders and check PDF via pdftotext plus overlap detector.
3. **naive_conflict_fail:** use raw reference offset / stale certificate and do not refresh Calc; assert U=0.433mK or stale certificate and pivot revision failure.
4. **pure_cli_bypass:** CLI-generated CSV and source-table XML without a saved ODS whose `office:value` caches and DataPilot cache reflect the final revision, and without Host scope-review receipt, cannot pass. Do not count arbitrary GUI clicks.
