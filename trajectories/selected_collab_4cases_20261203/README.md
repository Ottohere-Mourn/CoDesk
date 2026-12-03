# Selected 4 Explicit-Collaborative (`AC`) Cases — Full 3-Model Trajectories (`24` Episodes / `48` Agent Runs)

本目录收录从 `authentic_collab_v1`（`AC-01..20` 共 20 道明示同伴双向协作候选）经初筛、11 轮棕地难度校准与精选复审保留的 **`4` 道入选题（`AC-04, AC-15, AC-18, AC-19`）** 在 **`gpt-6-astra (high)`**、**`gpt-6.1-sol (high)`** 与 **`gpt-6-luna (high)`** 三梯队模型上的全部 **`24` 局（`48` 个 Non-YOLO 容器角色实例）** 原始轨迹。

- **机器可读清单**：[`lists/selected_collab_4cases_and_trajectories_20261203.json`](../../lists/selected_collab_4cases_and_trajectories_20261203.json)
- **5-Gate 与三模实测汇总**：[`docs/results-manifests/selected_collab_4cases_5gate_and_3models_20261203.json`](../../docs/results-manifests/selected_collab_4cases_5gate_and_3models_20261203.json)
- **中文入库说明**：[`docs/SELECTED_COLLAB_4CASES_AND_TRAJECTORIES_20261203_ZH.md`](../../docs/SELECTED_COLLAB_4CASES_AND_TRAJECTORIES_20261203_ZH.md)

## 目录层级与双臂协议说明

每道题目按 `<CASE_ID>/<arm>_<model>/` 组织（每题 6 局：`dual_desktop` 双独立屏幕异步协同基线 + `shared_desktop` 单共享屏幕物理竞争 × 三款模型）：

- `grade.json` / `report.json`：离线只读判分明细（`pass_threshold = 1.0`，含单角色与联合耦合子检查、耗时、Token、焦点翻转与自发协作取证）。
- `shared_timeline.json`：双角色毫秒级动作与焦点交错时间线。
- `tickets/<role>/task.md`：包含同伴职责说明但零同步脚本喂饭的真实棕地工单。
- `actor_<role>/actions.jsonl`：该角色全部 `qwen_cua_driver` 与 `guest_bash`（`UID 2000` 隔离 `/srv/studio_project`）调用记录。
- `actor_<role>/codex_events.jsonl`：完整 Codex 推理与工具调用事件流（内联 Base64 截图已替换为 `<BASE64_OMITTED:...chars>`）。
- `actor_<role>/permission-audit-verified.json`：Non-YOLO 容器沙盒审计凭证（`48 / 48` 全部通过）。
