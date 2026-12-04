# CoDesk / ParaGUI — Selected High-Quality Multi-Agent Desktop (GUI + CLI) Cases (`43 Blind Co-Tenancy + 4 Explicit-Collab + 8 Mourn-Case`)

本分支（`codex/selected-23-cases`）是 **只保留严格审计入选的高质量双智能体（`GUI + CLI` 混合）基准任务与完整实测轨迹** 的精选独立分支，统一执行 **严格全对判分标准（`pass_threshold = 1.0`，任意子检查项失败即判 `joint_pass = False`）**，并已完成全部扣分项与第一性原理题库的人工/代码复核修正：

- **中文总览与逐题成绩表（首批 23 题双模）**：[`docs/CURATED_23CASES_AND_TRAJECTORIES_20261125_ZH.md`](docs/CURATED_23CASES_AND_TRAJECTORIES_20261125_ZH.md)
- **Novel-Frontier v3 20 选 5（KiCad / FontForge 只读隔离）双模报告**：[`docs/NOVEL_FRONTIER_V3_20TO5_HARD_BENCHMARK_20261128_ZH.md`](docs/NOVEL_FRONTIER_V3_20TO5_HARD_BENCHMARK_20261128_ZH.md)
- **Domain-Expansion v1 五大缺失领域 A 级及以上 7 题双模入库说明**：[`docs/SELECTED_DE_7CASES_AND_TRAJECTORIES_20261204_ZH.md`](docs/SELECTED_DE_7CASES_AND_TRAJECTORIES_20261204_ZH.md)
- **Omni-Games Wave-3 纯盲 3D 游戏与冷案刑侦 2 题双模入库说明**：[`docs/SELECTED_OG_OM_2CASES_AND_TRAJECTORIES_20261204_ZH.md`](docs/SELECTED_OG_OM_2CASES_AND_TRAJECTORIES_20261204_ZH.md)
- **GDPx-Frontier 16 选 6 入库说明与实测总表**：[`docs/SELECTED_GDPX_6CASES_AND_TRAJECTORIES_20261202_ZH.md`](docs/SELECTED_GDPX_6CASES_AND_TRAJECTORIES_20261202_ZH.md)（深修细节见 [`docs/SELECT4_REPAIR_AND_DIALECTICAL_AUDIT_20261201_ZH.md`](docs/SELECT4_REPAIR_AND_DIALECTICAL_AUDIT_20261201_ZH.md)）
- **Authentic-Collab 20 选 4 明示双向协作入库说明**：[`docs/SELECTED_COLLAB_4CASES_AND_TRAJECTORIES_20261203_ZH.md`](docs/SELECTED_COLLAB_4CASES_AND_TRAJECTORIES_20261203_ZH.md)
- **机器可读 23 题主清单**：[`lists/curated_23cases_and_trajectories_20261125.json`](lists/curated_23cases_and_trajectories_20261125.json)
- **机器可读 NF3 5 题双模清单**：[`lists/selected_nf3_5cases_and_trajectories_20261203.json`](lists/selected_nf3_5cases_and_trajectories_20261203.json)
- **机器可读 DE-v1 7 题双模清单**：[`lists/selected_de_7cases_and_trajectories_20261203.json`](lists/selected_de_7cases_and_trajectories_20261203.json)
- **机器可读 OG/OM-w3 2 题双模清单**：[`lists/selected_og_om_2cases_and_trajectories_20261203.json`](lists/selected_og_om_2cases_and_trajectories_20261203.json)
- **机器可读 GDPx 6 题清单**：[`lists/selected_gdpx_6cases_and_trajectories_20261202.json`](lists/selected_gdpx_6cases_and_trajectories_20261202.json)
- **机器可读明示协作 4 题清单**：[`lists/selected_collab_4cases_and_trajectories_20261203.json`](lists/selected_collab_4cases_and_trajectories_20261203.json)
- **统一 Python 注册表**：[`tasks/curated_23cases_v1/registry.py`](tasks/curated_23cases_v1/registry.py)（`SELECTED_45_IDS` 45 题 + `SELECTED_OMNI_IDS` 2 题 = `SELECTED_47_IDS` 共 47 题）
- **实测轨迹归档**：[`trajectories/curated_23cases_20261125/`](trajectories/curated_23cases_20261125/README.md)（92 局 / 184 角色）、[`trajectories/selected_nf3_5cases_20261203/`](trajectories/selected_nf3_5cases_20261203/README.md)（20 局 / 40 角色）、[`trajectories/selected_de_7cases_20261203/`](trajectories/selected_de_7cases_20261203/README.md)（28 局 / 56 角色）、[`trajectories/selected_og_om_2cases_20261203/`](trajectories/selected_og_om_2cases_20261203/README.md)（8 局 / 16 角色）、[`trajectories/selected_gdpx_6cases_20261202/`](trajectories/selected_gdpx_6cases_20261202/README.md)（12 局 / 24 角色）与 [`trajectories/selected_collab_4cases_20261203/`](trajectories/selected_collab_4cases_20261203/README.md)（24 局 / 48 角色）
- **造题与审计 Skills**：[`.agents/skills/paragui-case-design/`](.agents/skills/paragui-case-design/SKILL.md)（盲并发共居）与 [`.agents/skills/paragui-collab-case-design/`](.agents/skills/paragui-collab-case-design/SKILL.md)（明示同伴双向协作）

## 入选 47 题（`43` 题盲并发 `Isolated -> Shared` + `4` 题明示协作 `Dual -> Shared`，严格 `pass_threshold = 1.0`）整体表现

| 子套件 | 题数 | 入选题号 | `gpt-6.1-sol` (`Base -> Shared`) | `gpt-6-astra` (`Base -> Shared`) | 执行器入口 |
|---|---:|---|---|---|---|
| `Curated-8` | 8 | `EC-01, EC-03, RBS-06, RBS2-06, RBS3-01, RBS3-02, RBS3-04, RBS3-05` | `0.8718 (62.5%) -> 0.8394 (62.5%)` | `1.0000 (100.0%) -> 0.9175 (62.5%)` | `experiments/curated_8cases_v1.py` |
| `AW-v1 (2h)` | 5 | `AW-12, AW-14, AW-15, AW-19, AW-20` | `1.0000 (100.0%) -> 0.9321 (60.0%)` | `0.9778 (80.0%) -> 0.9778 (80.0%)` | `experiments/authentic_workstation_v1.py` |
| `NF-v1` | 5 | `NF-01, NF-05, NF-11, NF-13, NF-14` | `0.9260 (60.0%) -> 0.8762 (20.0%)` | `0.9701 (60.0%) -> 0.9583 (80.0%)` | `experiments/novel_frontier_v1.py` |
| `NF2 (2h)` | 5 | `NF2-05, NF2-11, NF2-12, NF2-13, NF2-15` | `0.9891 (80.0%) -> 0.9458 (60.0%)` | `0.9274 (40.0%) -> 0.9131 (40.0%)` | `experiments/novel_frontier_v2.py` |
| **`NF3 (2h)`** | **5** | `NF3-01, NF3-03, NF3-08, NF3-12, NF3-14` | **`0.9078 (60.0%) -> 0.6943 (20.0%)`** | **`0.9073 (40.0%) -> 0.8202 (20.0%)`** | `experiments/novel_frontier_v3.py` |
| **`DE-v1 (5-Domain)`** | **7** | `DE-01, DE-05, DE-10, DE-18, DE-20, DE-21, DE-22` | **`0.9105 (28.6%) -> 0.5198 (0.0%)`** | **`0.8931 (57.1%) -> 0.4268 (0.0%)`** | `experiments/domain_expansion_v1.py` |
| **`OG/OM-w3 (Pure-Blind)`** | **2** | `OG-16, OM-12` | **`0.6375 (0.0%) -> 0.2500 (0.0%)`** | **`0.7700 (0.0%) -> 0.4000 (0.0%)`** | `experiments/omni_games_v1.py` |
| **`GDPx-v1 (2h)`** | **2** | `GF-04, GF-06` | **`0.8594 (50.0%) -> 0.3634 (0.0%)`** | 待补测 | `experiments/gdpx_frontier_v1.py` |
| **`GDPx-v2 (2h)`** | **4** | `GF2-03, GF2-05, GF2-06, GF2-07` | **`0.9831 (75.0%) -> 0.9449 (50.0%)`** | 待补测 | `experiments/gdpx_frontier_v2.py` |
| **`AC-v1 (Explicit Collab)`** | **4** | `AC-04, AC-15, AC-18, AC-19` | **`0.9529 (75.0%) -> 0.7813 (50.0%)`** | **`0.8084 (50.0%) -> 0.8882 (50.0%)`** | `experiments/authentic_collab_v1.py` |
| **37 题双模盲并发合计** | **37** | `SELECTED_23_IDS + SELECTED_NF3_IDS + SELECTED_DE_IDS + SELECTED_OMNI_IDS` | **`0.9118 (59.5%) -> 0.7593 (35.1%)`** | **`0.9380 (62.2%) -> 0.7966 (43.2%)`** | — |
| **GDPx 精选 6 题合计** | **6** | `GF-04, GF-06, GF2-03, GF2-05, GF2-06, GF2-07` | **`0.9418 (66.7%) -> 0.7511 (33.3%)`** | 待补测 | — |
| **全量 43 题盲并发合计** | **43** | `SELECTED_43_BLIND_IDS` | **`0.9160 (60.5%) -> 0.7582 (34.9%)`** | — | — |
| **全量 47 题精选合计** | **47** | `SELECTED_47_IDS` | **`0.9191 (61.7%) -> 0.7602 (36.2%)`** | — | — |

## 快速校验

```bash
PYTHONPATH=. pytest -q tests/
```
