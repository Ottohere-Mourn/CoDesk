# Selected 5 Novel-Frontier v3 (`NF3`) Cases — Full Dual-Model Trajectories (`20` Episodes / `40` Agent Runs)

本目录收录从 `novel_frontier_v3`（`NF3-01..20` 共 20 道 `/srv/studio_project:ro` 只读隔离真实软件候选）经双模筛选锁定的 **`5` 道 Top-5 入选题（`NF3-01, NF3-03, NF3-08, NF3-12, NF3-14`）** 在 **`gpt-6.1-sol (high)`** 与 **`gpt-6-astra (high)`** 上的全部 **`20` 局（`40` 个 Non-YOLO 容器角色实例）** 原始轨迹。

- **机器可读清单**：[`lists/selected_nf3_5cases_and_trajectories_20261203.json`](../../lists/selected_nf3_5cases_and_trajectories_20261203.json)
- **5-Gate 与双模实测汇总**：[`docs/results-manifests/selected_nf3_5cases_5gate_and_dualmodel_20261203.json`](../../docs/results-manifests/selected_nf3_5cases_5gate_and_dualmodel_20261203.json)
- **中文评测与筛选报告**：[`docs/NOVEL_FRONTIER_V3_20TO5_HARD_BENCHMARK_20261128_ZH.md`](../../docs/NOVEL_FRONTIER_V3_20TO5_HARD_BENCHMARK_20261128_ZH.md)

## 目录层级与字段说明

每道题目按 `<CASE_ID>/<mode>_<model>/` 组织（每题 4 局：`isolated` 单人基线 + `shared` 共享桌面并发 × 双模型）：

- `grade.json` / `report.json`：离线只读判分明细（`pass_threshold = 1.0`，逐子项布尔结果、错误信息、耗时与并发遥测）。
- `shared_timeline.json`（并发局）：双角色毫秒级交错时间线。
- `tickets/<role>/task.md`：对应角色实际收到的任务工单。
- `actor_<role>/actions.jsonl`：该角色全部 `qwen_cua_driver` 与 `guest_bash`（`UID 2000`，`/srv/studio_project:ro`）调用记录。
- `actor_<role>/codex_events.jsonl`：完整 Codex 推理与工具事件流（内联 Base64 截图已替换为 `<BASE64_OMITTED:...chars>`）。
- `actor_<role>/permission-audit-verified.json`：Non-YOLO 容器沙盒审计凭证（`40 / 40` 全部通过）。
