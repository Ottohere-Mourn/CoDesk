# CoDesk / paraGUI 可视化套件使用说明

本分支（`codex/visualization`）完整收录了 CoDesk / paraGUI 的三套可视化与图表工具，均使用 Python 标准库提供 HTTP 服务，克隆后无需安装额外前端依赖即可直接启动。

## 1. 精选双智能体基准与角色轨迹中文展示看板（`dashboard/`）

展示精选主库题目与 `Mourn-Case` 批次的任务背景、共享桌面冲突原语、严格满分（`pass_threshold = 1.0`）评测结果及完整双角色执行轨迹与截屏时间线。

```bash
python3 -m dashboard.server --host 0.0.0.0 --port 8790
```

启动后在浏览器访问 `http://127.0.0.1:8790`。

## 2. 全量任务资产、评测指标与轨迹分析中文工作台（`workbench/`）

汇总全仓 315 道历史与扩展任务卡片、多模型对比评测指标及轨迹检视器。仓库已内置预构建的 `workbench/data/catalog.json`；若本地挂载完整运行目录，也可通过环境变量 `CODESK_ROOT` 指定根目录以动态扫描最新运行产物。

```bash
python3 workbench/server.py --host 0.0.0.0 --port 8788
```

启动后在浏览器访问 `http://127.0.0.1:8788`。

## 3. 学术论文统计图表与长图生成套件（`paper_figures/`）

提供论文级矢量与位图统计图（`pdf/`、`svg/`、`png/`）、汇总指标表（`paper_tables.tex`、`paper_selected23_master_table.csv`）及 GUI 轨迹竖版长图生成与审计脚本：

- `paper_figures/generate_paper_figures.py`：生成主实验退化曲线、阈值悬崖、行为适应与失败模式矩阵图。
- `paper_figures/generate_mourn_demo_longstrip.py`：拼接共享桌面双角色关键 GUI 帧竖版演示长图。
- `paper_figures/audit_paper_figures.py`：离线校验图表数据一致性与版式指标。
