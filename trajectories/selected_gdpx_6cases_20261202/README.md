# Selected 6 GDPx-Frontier (`GF` / `GF2`) Cases — Full `gpt-6.1-sol (high)` Trajectories (`12` Episodes / `24` Agent Runs)

本目录收录从 `gdpx_frontier_v1`（`GF-01..08`）与 `gdpx_frontier_v2`（`GF2-01..08`）共 16 道第一性原理真实桌面基准中严格审计、深修并复测通过的 **`6` 道入选题目（`GF-04, GF-06, GF2-03, GF2-05, GF2-06, GF2-07`）** 在 **`gpt-6.1-sol (high)`** 上的全部 **`12` 局（`24` 个 Non-YOLO 容器角色实例）** 原始轨迹。

- **机器可读清单**：[`lists/selected_gdpx_6cases_and_trajectories_20261202.json`](../../lists/selected_gdpx_6cases_and_trajectories_20261202.json)
- **5-Gate 与实测汇总清单**：[`docs/results-manifests/selected_gdpx_6cases_5gate_and_sol61_20261202.json`](../../docs/results-manifests/selected_gdpx_6cases_5gate_and_sol61_20261202.json)
- **中文遴选与复盘说明**：[`docs/SELECTED_GDPX_6CASES_AND_TRAJECTORIES_20261202_ZH.md`](../../docs/SELECTED_GDPX_6CASES_AND_TRAJECTORIES_20261202_ZH.md)
- **精选 4 题深修与重测报告**：[`docs/SELECT4_REPAIR_AND_DIALECTICAL_AUDIT_20261201_ZH.md`](../../docs/SELECT4_REPAIR_AND_DIALECTICAL_AUDIT_20261201_ZH.md)

## 目录层级与字段说明

每道题目按 `<CASE_ID>/<mode>_gpt-6_1-sol/` 组织（每题 2 局：`isolated_gpt-6_1-sol` 单人基线 + `shared_gpt-6_1-sol` 共享桌面并发）：

- `grade.json` / `report.json`：离线只读判分明细（`pass_threshold = 1.0`，逐子项布尔结果、错误信息、墙钟耗时、Token 与并发争用遥测）。
- `shared_timeline.json`（并发局）：双角色毫秒级交错时间线（含每次动作前后的 X11 活动窗口、光标位移、剪贴板、焦点翻转与误路由按键统计）。
- `tickets/<role>/task.md`：对应角色实际收到的零剧透任务工单。
- `actor_<role>/actions.jsonl`：该角色全部 `qwen_cua_driver` 调用与 `guest_bash`（`UID 2000` 物理隔离）命令的参数、起止时间戳与耗时。
- `actor_<role>/codex_events.jsonl`：完整 Codex 事件流（内联 Base64 截图已替换为 `<BASE64_OMITTED:...chars>`）。
- `actor_<role>/permission-audit-verified.json`：Non-YOLO 容器沙盒审计凭证（`24 / 24` 全部通过）。
