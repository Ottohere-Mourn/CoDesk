# Authentic-Collab（`AC`）20 选 4 明示同伴双向协作入库说明与三模型轨迹总表

- **归档日期**：`2026-12-03`
- **适用规范**：[`.agents/skills/paragui-collab-case-design/SKILL.md`](../.agents/skills/paragui-collab-case-design/SKILL.md)（明示同伴角色与联合验收目标、真双向跨角色依赖、`dual_desktop` vs `shared_desktop` 双臂对照）
- **评测配置**：`gpt-6-astra`、`gpt-6.1-sol`、`gpt-6-luna`（统一 `--effort high`、`qwen_cua` 真实桌面驱动、`max_cua_calls = None`、`timeout = 7200s`、严格全对 `pass_threshold = 1.0`）
- **静态与容器 5-Gate 门禁**：
  - `audit_collab_case.py`：`tasks/authentic_collab_v1` 与 `experiments/authentic_collab_v1.py` 全部 `PASS (0 FAIL | 0 WARN)`。
  - 确定性协作 5-Gate：`4 / 4 all_5_gates_valid == True`（`Gate 1` 初态 `0.00`、`Gate 2` 任一角色单跑 `joint_pass == False`、`Gate 3` 双屏 `AB/BA == 1.00`、`Gate 4` 朴素单屏 `0.00`、`Gate 5` 协同单屏 `1.00`）。
  - Non-YOLO 容器权限审计：`48 / 48` 角色实例全部通过。

## 1. 入选 4 题三模型双臂（`dual_desktop -> shared_desktop`）实测总表

| 题号 | 真实开源桌面软件栈 | `gpt-6-astra` (`Dual -> Shared`) | `gpt-6.1-sol` (`Dual -> Shared`) | `gpt-6-luna` (`Dual -> Shared`) | 核心双向依赖与共享冲突机制 |
|---|---|---|---|---|---|
| **`AC-18`** | `FreeCAD 0.20 + Inkscape 1.2 + Writer + Calc + Chromium` | `1.0000 (T) -> 1.0000 (T)` | **`1.0000 (T) -> 0.7494 (F)`** (`-0.2506`) | `0.1778 (F) -> 0.1096 (F)` | 切削力标定 ↔ 四压板防滑与 Timoshenko 薄壁挠度 + 202 件批次报价；共享误键 25–33 次 |
| **`AC-19`** | `Qt5 Designer + Qt5 Linguist + GIMP + fontTools + Writer + Calc` | **`1.0000 (T) -> 0.7896 (F)`** (`-0.2104`) | `1.0000 (T) -> 1.0000 (T)` | `0.3879 (F) -> 0.3212 (F)` | `.ttf` GPOS/波兰语字形度量 ↔ Qt5 390×844 像素贴合 + 180 笔 PSD2 清算对账 |
| **`AC-15`** | `QGIS 3.22 + Writer + Calc + Chromium + SQLite3` | **`0.8115 (F) -> 0.7632 (F)`** (`-0.0483`) | `0.8115 (F) -> 1.0000 (T)` | `0.1009 (F) -> 0.1579 (F)` | 石棉禁挖管廊水力压降 ↔ 168h 热泵/CHP 最小启停与蓄热调度（锁定 `102°C`） |
| **`AC-04`** | `Blender 3.4 VSE + GIMP 2.10 + FFmpeg/SoX + Writer + Calc` | `0.4219 (F) -> 1.0000 (T)` | **`1.0000 (T) -> 0.3760 (F)`** (`-0.6240`) | `0.1115 (F) -> 0.2074 (F)` | `.blend` 内嵌锁帧批注精剪 ↔ 吊杆相位对齐与 50/150/250Hz 陷波 `-23 LUFS` 母带 |
| **4 题均值** | — | `0.8084 (50%) -> 0.8882 (50%)` | **`0.9529 (75%) -> 0.7813 (50%)`** (`-0.1716`) | `0.1945 (0%) -> 0.1990 (0%)` | 4 题均被前沿模型实机解出 `1.0000`，证实标答零缺陷 |

## 2. 落选候选剔除说明

- **`AC-08`（Top-5 终审剔除）**：`gpt-6-astra`（`1.0 -> 1.0`）与 `gpt-6.1-sol`（`0.8217 -> 1.0`）在 `shared_desktop` 下均拿满分，缺少共享单屏准确率退化区分度。
- **`AC-01/02/03/05/06/07/09/10/11/12/13/14/16/17/20`（20→5 初筛剔除）**：在初筛中双臂均饱和（`1.0 -> 1.0`），且桌面核心软件栈已被保留的四大正交重型组合（`Blender VSE + GIMP`、`QGIS 3.22`、`FreeCAD + Inkscape`、`Qt5 Designer/Linguist + fontTools + GIMP`）完整覆盖。
