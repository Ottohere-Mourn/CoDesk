# ParaGUI / CoDesk (`codex/selected-23-cases`) 论文图表集与深度实证分析

本目录提供一套直接面向顶会论文（NeurIPS / ICLR / OSDI / UIST / CHI / ACL）排版的 **7 张旗舰组合图（20 个子面板）**、**3 张 LaTeX `booktabs` 标准三线表** 以及 **全量统计汇总资产**。全套图表统一使用 **IBM Plex Sans** 出版字体（PDF Type-42 TrueType 矢量内嵌，可在 Illustrator / Inkscape 无损编辑文字）与色盲友好学术配色（Nature / Okabe-Ito 衍生色系），并通过 `audit_paper_figures.py` 完成了渲染器像素级包围盒（Renderer Bounding-Box）零重叠、零越界、零缺字警告校验。

---

## 一、生成产物总索引

### 1. 论文主图与附录图（各提供 `pdf/` 矢量、`png/` 450 DPI 高清、`svg/` 矢量三格式）

| 图号 | 文件名主干 | 面板构成与核心科学问题 | 建议论文位置 |
|---|---|---|---|
| **Figure 1** | `fig1_benchmark_curation_and_taxonomy` | **(a)** `84 → 69 → 23 → 15 (+8 CONC)` 四阶工程筛选与五门禁（5-Gate）审计漏斗；**(b)** `5 类并发冲突机制 × 4 大专业领域` 覆盖热力图（跨 14+ 真实 Linux 桌面引擎）；**(c)** 按底层冲突机制拆解的严格通过率断崖（`τ = 1.0`）。 | Section 3（Benchmark Design & Taxonomy） |
| **Figure 2** | `fig2_main_degradation_and_threshold_cliff` | **(a)** `All-23` 与 `Core-15` 主实验：相同单人基线（`73.9%` / `60.0%`）在共享桌面下显著分化（含 10,000 次 Bootstrap 95% CI 与 Wilcoxon 检验）；**(b)** 判分阈值敏感性曲线 `τ ∈ [0.50, 1.00]`；**(c)** 局内双角色非对称“单边踩踏”（Victim vs. Survivor）散点分布。 | Section 4.1（Headline Contention Gap & Strict Grading） |
| **Figure 3** | `fig3_case_level_landscape_matrix` | **23 题全量配对三联矩阵**：**(a)** 逐题 `Isolated → Shared` 得分迁移箭头图（区分 `Core-15` 与 `Ceiling-Saturated 8`，标注 `7` 处 Oracle 误伤修正 `†`）；**(b)** 物理冲突遥测（X11 焦点抢占与误路由按键）；**(c)** 自愈算力税（`Shared ÷ Isolated` 输入 Token 倍率）。 | Section 4.2（Per-Case Landscape & Telemetry） |
| **Figure 4** | `fig4_behavioral_adaptation_and_race_awareness` | **(a)** 工具通道与推理 Token 并发扩张倍率；**(b)** 归一化时间轴（`7,770` 条工具事件，10 分位 `u = t/T`）上的焦点冲突衰减与 Astra 交卷前 CLI 对账洪峰（`u ∈ [0.7, 0.8]` 达 `44.4%`）；**(c)** 盲并发自发察觉率齐平 vs. 察觉后自愈成功率鸿沟（`+24.7 pp`）。 | Section 4.3（Behavioral Adaptation & Emergent Race Awareness） |
| **Figure 5** | `fig5_harness_agency_and_budget_ablations` | **(a)** 三种执行框架权限谱系（只读 CLI `0%` → 标准 Dual-MCP `52.2%/65.2%` → Freehand 1.1.1 `82.6%`）；**(b)** 临界区并发重叠窗口压缩（`11.3 min → 3.1 min`，`3.59×` 压缩）；**(c)** `AW-v1` 步数/时间上限（`25m/140步` vs `120m/无上限`）引发的模型排名反转。 | Section 5.1（Harness Agency & Evaluation Protocol Laws） |
| **Figure 6** | `fig6_failure_mode_and_conc_pathology` | **(a)** `595` 项子检查、`92` 局诊断错误的四类因果演化（`2.05×–2.45×` 错误膨胀完全由共享态脑裂与跨角色耦合越界驱动）；**(b)** `Mourn-Case (CONC-01..08)` 在只读 CLI + 纯像素 GUI 下的全面崩溃（`0/8` 通过，均分 `10.3%`）。 | Section 5.2（Failure Causality & Pure-GUI Pathology） |
| **Figure 7** | `fig7_micro_trajectory_and_hidden_tax` | **(a, b)** `NF-11` 真实事件级双角色甘特微轨迹对比（`GPT-6.1-Sol` 终局未保存 GUI 按键致 Calc UNO 与磁盘 `.xlsx` 脑裂失败 `0.700` vs. `GPT-6-Astra` 终局 `Ctrl+S` + CLI XML/JSON 校验自愈满分 `1.000`）；**(c)** 满平 8 题（`1.0 → 1.0`）的“零退化幻觉”隐性算力税与 `Core-15` 上 Astra 的 **`6.98×` 推理爆发**。 | Section 5.3 / Case Study（Micro-Timeline & Hidden Tax） |

### 2. 数据表与复现脚本

- **LaTeX 三线表源码**：`paper_tables.tex`（内含 `Table 1` 主结果与框架对比、`Table 2` 冲突机制与错误分类、`Table 3` 23 题逐题全量账本，可直接 `\input{paper_tables.tex}`）。
- **机器可读汇总表**：`paper_selected23_master_table.csv`、`paper_summary_metrics.json`。
- **一键生成与像素包围盒审计**：
  ```bash
  /tmp/paragui_paper_plot_venv/bin/python CoDesk-selected-23-cases/paper_figures/audit_paper_figures.py
  ```

---

## 二、八大深度实证发现（供论文正文 Argumentation 直接引用）

### 发现 1：单人桌面能力齐平的模型，在盲并发共享桌面下出现显著“抗争用分化”
在严格全对标准（`τ = 1.0`，`595` 个子检查零容错）下，`GPT-6.1-Sol` 与 `GPT-6-Astra` 的单人 `Isolated` 严格通过率完全一致：全量 23 题均为 **`17/23 (73.9%)`**，15 题非饱和核心集（`Core-15`）均为 **`9/15 (60.0%)`**。然而进入双角色盲并发 `Shared` 模式后：
- **`GPT-6.1-Sol` 遭遇统计显著的性能断崖**：全量通过率跌至 **`12/23 (52.2%, −21.7 pp)`**，核心集跌至 **`4/15 (26.7%, −33.3 pp)`**；连续均分从 `0.9370` 降至 `0.8907`（配对差值 `Δ = −0.0463`，95% Bootstrap CI `[−0.0892, −0.0097]`，配对 Wilcoxon 精确检验 `p = 0.0391*`）。
- **`GPT-6-Astra` 展现出显著更强的并发韧性**：全量通过率保持 **`15/23 (65.2%, −8.7 pp)`**，核心集保持 **`7/15 (46.7%, −13.3 pp)`**，在共享桌面下对 `Sol` 建立 **`+13.0 pp`（全量）/ `+20.0 pp`（核心集）** 的严格通过率优势（`Wilcoxon p = 0.4258`，退化未达显著性阈值）。

### 发现 2：宽松及格线（`τ ∈ [0.78, 0.88]`）会系统性掩盖共享桌面脑裂与状态丢失
传统基准常采用 `0.80` 或部分得分阈值。敏感性曲线（Figure 2b）证明：在 `τ = 0.80` 处，`GPT-6.1-Sol` 的表观共享通过率被虚高至 **`69.6%`**（与单人 `82.6%` 差距看似温和），掩盖了诸如 `AW-19`（`0.8889`，Writer 修订红线在并发保存中丢失）、`RBS3-04`（`0.8899`，共享 `.ods`/UNO 内存态与落盘脱节）以及 `NF2-05`（`0.9400`，Qt Assistant 并发检索偏航）等致命生产级事故。唯有 `τ = 1.0` 能忠实暴露多智能体桌面共居的真实可靠性边界。

### 发现 3：并发失效并非“双输退化”，而是高度非对称的“单边受害者踩踏（One-Sided Peer Clobbering）”
将每局双角色拆解为局内高分者 $\max(s_A, s_B)$ 与低分者 $\min(s_A, s_B)$（Figure 2c）可见：绝大多数失败局的高分角色仍接近 `1.000`，而同伴角色单独跌入 `[0.00, 0.78]`。从 `Isolated` 到 `Shared`，局内角色分差均值 $|s_A - s_B|$ 在 `Astra` 上膨胀 **`2.71×`**（`0.035 → 0.095`），在 `Sol` 上高达 **`0.172`**（`10/23` 局出现显著偏科）。例如 `AW-15` 中 UI 工程师在 Qt Designer 执行 107 次 GUI 动作抢占 X11 焦点（满分 `1.000`），而本地化工程师在 Qt Linguist 中的按键流被截断，仅完成 `4/8` 条翻译（`0.5435`）。

### 发现 4：底层机制脆弱性呈现清晰物理分层——X11 输入焦点与单例 UNO 缓冲是头号杀手
按 5 类操作系统/应用级争用机制拆解（Figure 1c & Table 2）：
1. **Qt5 / XKB / X11 输入与焦点争用（`n = 5`）是跨模型共同瓶颈**：双模严格通过率均暴跌 **`−60.0 pp`**（`Astra: 100% → 40%`，`Sol: 80% → 20%`），平均每局产生 `20–35` 次窗口焦点翻转与高达 `46` 次误路由按键。
2. **单例 LibreOffice / UNO 脑裂（`n = 6`）与 CAD / 3D / NLE 引擎（`n = 5`）是模型分化的主战场**：`Sol` 分别下跌 **`−33.3 pp`** 与 **`−20.0 pp`**，而 `Astra` 凭借交卷前落盘校验实现 **`0.0 pp`** 净退化。
3. **浏览器独立标签页 / BroadcastChannel（`n = 3`）已完全饱和（`100% → 100%`）**，而共享内核/GIS/排程类任务中 `Astra` 甚至因并发期的二次复核出现正向修正（`NF-13: 0.889 → 1.000`）。

### 发现 5：“盲并发察觉率齐平”不等于“有效自愈”——胜负手在交卷前 CLI 对账洪峰与 `6.98×` 推理爆发
全量 92 局均采用**零提示盲并发**（Prompt 不告知同伴存在）。轨迹信号挖掘（Figure 4 & Figure 7）揭示了一个反直觉结论：
- **察觉能力几乎相同**：`Sol` 在 **`15/23 (65.2%)`** 局、`Astra` 在 **`14/23 (60.9%)`** 局中自发触发了进程探测、文件锁或哈希复核信号；个体角色动用锁/哈希探测的比例也接近（`32.6%` vs `37.0%`）。
- **察觉后的恢复率相差 `+24.7 pp`**：一旦察觉并发异常，`Astra` 最终零错通过率达 **`71.4% (10/14)`**，而 `Sol` 仅为 **`46.7% (7/15)`**。
- **微观机理（Figure 4b & Figure 7）**：对 `7,770` 条带时间戳工具事件做十分位归一化后可见，物理焦点抢占集中在早期探索段（`u ∈ [0.1, 0.3]` 达 `2.95` 次/局·分位），而 `Astra` 在终局交卷前 `u ∈ [0.7, 0.8]` 主动掀起一轮 **CLI 对账洪峰（CLI 占比飙升至 `44.4%`，同期 `Sol` 仅 `26.3%`）**，并在 `Core-15` 困难题上将单题推理 Token 动态放大 **`6.98×`**（`Sol` 仅 `2.27×`）。`NF-11` 微轨迹（Figure 7a–b）直观展示了这一差异：`Sol` 在 `17.9 min` 以未保存的 `GUI press_key` 仓促收尾导致 Calc UNO 内存与 `.xlsx` 脱节；`Astra` 则在 `17.7 min` 显式执行 `Ctrl+S` 并运行自编写的 `verify_stability_deliverables.py` 完成 XML/JSON 交叉核验。

### 发现 6：“零退化幻觉（Zero-Drop Illusion）”——满平 `1.0 → 1.0` 任务背后仍背负 `1.76×` 隐性争用税
即使在双模均取得 `1.000 → 1.000`（表观通过率退化 `0.0 pp`）的 **8 道天花板满平题（`Sat-8`）** 上（Figure 3c & Figure 7c），智能体绝非“互不干扰”：它们平均每局依然承受 **`19.6–20.9` 次 X11 焦点抢占** 与 **`7.2–12.5 分钟` 并发重叠**，并为此额外支付 **`1.76×` 输入 Token 膨胀**、**`2.25×–2.38×` 推理 Token 膨胀** 以及 **`1.48×–1.73×` CLI 复核调用**。这一发现证明：在多智能体桌面评测中，仅看任务成功率会严重低估共享环境带来的系统级延迟与算力税。

### 发现 7：执行器权限谱系定律——压缩 GUI 临界区比单纯堆叠事后重试更高效
同一底座模型 `GPT-6.1-Sol` 在三种执行框架（Harness）下横跨了从全灭到高可靠的全谱系（Figure 5a–b）：
1. **只读 CLI + 纯像素 GUI（`CONC-01..08`）**：剥夺程序化探针与文件修复能力后，智能体陷入“截图—失焦—重敲”死循环（累计 `1,073` 张截图，平均耗时 `32.6 分钟`），联合通过率 **`0/8 (0.0%)`**，均分仅 **`10.3%`**。
2. **标准 Dual-MCP（`guest_bash + CUA MCP`）**：恢复完整 CLI 后，严格通过率升至 **`12/23 (52.2%)`**（均分 `0.8907`，耗时 `909s`，输入 `6.66M` tokens/局）。
3. **高权限 Freehand 1.1.1（原生 Bash + 轻量 `cua_Client` Socket RPC）**：同为 `GPT-6.1-Sol`，对齐审计口径后严格通过率跃升至 **`19/23 (82.6%, +30.4 pp)`**（均分 `0.9570`），平均耗时缩至 **`381s`（提速 `2.38×`）**，输入 Token 降至 **`1.94M`（节省 `3.43×`）**。其核心物理机制是**临界区压缩（Critical-Section Compression）**：双角色 GUI 并发重叠窗口从 `11.3 分钟（677s）` 压缩至 **`3.1 分钟（189s，缩短 3.59×）`**，窗口焦点抢占减少 **`28.4%`**，从源头规避了碰撞概率。

### 发现 8：评测协议预算截断会引发“模型排名假性反转（Step-Cap Ranking Inversion）”
在 `AW-v1` 共享模式消融实验（Figure 5c）中，当采用常见的紧预算协议（`25 分钟 / 140 CUA 步数上限`）时，`GPT-6-Astra` 因在重度冲突局（如 `AW-19` 需 `64.9 分钟 / 307 次 GUI 调用` 完成自愈重做）被中途强行截断，均分反落后于快速交卷但未自愈的 `GPT-6.1-Sol`（`88.2` vs `92.2`）。解除步数上限并放宽至 `120 分钟` 后，`Astra` 跃升至 **`97.8`（严格通过率 `80%`）** 并反超 `Sol`（`93.2`，严格通过率 `60%`）。这为多智能体基准设计确立了一条关键准则：**紧步数上限会惩罚具备冲突检测与重做自愈能力的强模型**。

---

## 三、可直接粘贴的英文论文图注（Ready-to-Use LaTeX `\caption{...}`）

### Figure 1
```latex
\caption{\textbf{ParaGUI / CoDesk Selected-23 benchmark curation, taxonomy, and mechanism vulnerability.}
\textbf{(a)} Four-stage engineering and five-gate validation funnel distilling 84 multi-agent candidates down to 23 dual-model tasks (92 episodes, 184 trajectories, 595 subchecks under strict $\tau = 1.0$ grading, with 7 audited Oracle false-negative fixes) plus 8 shared-only stress companions (\texttt{CONC-01..08}).
\textbf{(b)} Task distribution across five OS/application contention mechanisms and four professional domains spanning 14+ real Linux desktop engines.
\textbf{(c)} Shift in strict zero-error joint pass rate from isolated solo execution (open circles) to shared concurrent desktops (solid circles), identifying X11/Qt5 input-focus contention ($-60$\,pp for both models) and singleton LibreOffice/UNO split-brain ($-33$\,pp on GPT-6.1-Sol) as primary failure bottlenecks.}
```

### Figure 2
```latex
\caption{\textbf{Shared-desktop contention diverges models with identical solo baselines, masks errors under lenient thresholds, and clobbers peers asymmetrically.}
\textbf{(a)} Strict joint pass rates (bars) and continuous mean scores with 10,000-resample bootstrap 95\% CIs (diamonds) on All-23 and the Core-15 non-saturated subset. Despite identical solo pass rates (73.9\% and 60.0\%), GPT-6.1-Sol suffers a statistically significant contention drop ($p = 0.039$, paired Wilcoxon test), while GPT-6-Astra maintains a $+20.0$\,pp Core-15 pass-rate lead.
\textbf{(b)} Apparent joint pass rate as a function of the grading threshold $\tau \in [0.50, 1.00]$; conventional lenient thresholds ($\tau \in [0.78, 0.88]$) conceal live UNO split-brain states and lost document redlines.
\textbf{(c)} Intra-episode score asymmetry ($\max(s_A, s_B)$ vs.\ $\min(s_A, s_B)$) in shared mode, showing that contention predominantly inflicts one-sided peer clobbering rather than uniform degradation.}
```

### Figure 3
```latex
\caption{\textbf{Case-level paired performance landscape and aligned contention telemetry across all 23 curated tasks.}
\textbf{(a)} Per-case mean score transitions from isolated baselines (open circles) to shared concurrent execution (solid circles = strict pass; $\times$ = failed $\tau = 1.0$), partitioned into the Core-15 discriminating subset (top) and 8 ceiling-saturated tasks (bottom; $\dagger$ marks audited Oracle false-negative fixes).
\textbf{(b)} Physical X11 window focus flips (bars) and misrouted keystrokes (crimson circles) recorded during shared execution.
\textbf{(c)} Concurrent compute overhead measured as the Shared-to-Isolated input token ratio (dotted segments denote wall-clock ratios for legacy \texttt{EC} traces), revealing up to $3.6\times$ token inflation even when tasks ultimately pass.}
```

### Figure 4
```latex
\caption{\textbf{Macro behavioral scaling, temporal collision dynamics, and the gap between race detection and recovery.}
\textbf{(a)} Concurrent scaling factors (Shared $\div$ Isolated) across tool channels, wall-clock time, and token budgets.
\textbf{(b)} Normalized episode timeline ($u = t/T$ across 7,770 tool events in 42 shared episodes), contrasting early X11 focus-flip storms against GPT-6-Astra's late pre-hand-in CLI reconciliation surge ($44.4\%$ CLI share at $u \in [0.7, 0.8]$).
\textbf{(c)} Blind race-awareness telemetry: although both models autonomously detect peer interference at similar episode rates ($65.2\%$ vs.\ $60.9\%$), GPT-6-Astra achieves a $+24.7$\,pp higher post-detection strict pass rate ($71.4\%$ vs.\ $46.7\%$).}
```

### Figure 5
```latex
\caption{\textbf{Harness agency regimes, critical-section compression, and step-cap ranking inversion.}
\textbf{(a)} Shared-mode performance across three harness agency regimes: read-only CLI + pixel GUI (\texttt{CONC}, $0.0\%$ pass), standard Dual-MCP ($52.2\%$ Sol; $65.2\%$ Astra), and Freehand 1.1.1 native Bash + socket RPC ($82.6\%$ aligned pass on GPT-6.1-Sol, $2.38\times$ faster and $3.43\times$ more token-efficient).
\textbf{(b)} Paired concurrent GUI overlap duration ($n = 21$), demonstrating that Freehand compresses the multi-agent collision window by $3.59\times$ ($11.3 \to 3.1$\,min) and cuts focus flips by $28.4\%$.
\textbf{(c)} Protocol ablation on \texttt{AW-v1} ($n = 5$): imposing a 25-minute / 140-step CUA cap truncates Astra's self-healing trajectories and inverts model ranking relative to uncapped 120-minute evaluation.}
```

### Figure 6
```latex
\caption{\textbf{Causal escalation of subcheck failures and pure-GUI collapse under read-only CLI constraints.}
\textbf{(a)} Diagnostic failure counts across 595 subchecks (92 episodes) categorized by root cause; shared execution amplifies total failures by $2.05\times$--$2.45\times$, driven almost exclusively by live GUI/UNO split-brain drift and cross-role coupled constraint clashes.
\textbf{(b)} Actor-level partial credit, GUI/CLI call volume, and primary failure mechanisms on the 8 shared-only \texttt{CONC-01..08} stress tasks, where restricting CLI write/probe agency yields $0/8$ joint passes ($10.3\%$ mean completion across 1,073 screenshots).}
```

### Figure 7
```latex
\caption{\textbf{Empirical event-level contention micro-trajectories on \texttt{NF-11} and the ``zero-drop illusion'' on ceiling-saturated tasks.}
\textbf{(a, b)} Real dual-actor tool timelines (Role A: Stability QA; Role B: Thermal Packaging) and X11 window focus-flip events on \texttt{NF-11} in shared mode: GPT-6.1-Sol \textbf{(a)} terminates on an unsaved GUI keystroke at $17.9$\,min, leaving the singleton LibreOffice Calc UNO buffer out-of-sync with disk \texttt{.xlsx} ($0.700$, FAIL), whereas GPT-6-Astra \textbf{(b)} flushes state via \texttt{Ctrl+S} and runs a \texttt{guest\_bash} XML/JSON integrity audit at $17.7$\,min ($1.000$, PASS).
\textbf{(c)} Per-case Shared-to-Isolated resource multipliers on ceiling-saturated tasks (\texttt{Sat-8}, $1.0 \to 1.0$) versus \texttt{Core-15}: even at zero apparent pass-rate loss, concurrent agents pay a $1.76\times$ input-token tax and absorb ${\sim}20$ focus flips per episode, while GPT-6-Astra scales per-case reasoning tokens by $6.98\times$ on \texttt{Core-15} to power self-healing.}
```
