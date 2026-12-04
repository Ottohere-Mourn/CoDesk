# OpenAppInterfaces (`oai`)：面向真实商业软件对标的开源桌面软件接口与 GUI 协同机制设计及实证报告

> **分支**：`codex/open-app-interfaces`（独立零污染纯净分支，可直接独立开源或以 `pip install -e` 接入 `ParaGUI / CoDesk`、`OSWorld`、`Freehand` 等桌面智能体评测基准）
> **验证节点与容器环境**：`cpu15`（32 核 Xeon / 125 GiB RAM），基于真实桌面镜像 `paragui/qwen-cua-desktop:20261128-pro`、`paragui/gdpx-frontier-desktop:20261127-v2` 与 `paragui/domain-expansion-desktop:20261203`，全程采用无图像读取（Zero-Image-Read）确定性几何/引擎/进程态指标验证。

---

## 1. 背景与第一性原理问题定义

在桌面智能体（Computer-Use Agent）评测中，Linux 开源专业软件与 Windows / macOS 商业闭源软件之间存在一个长期被忽视的底层鸿沟：

1. **真实商业软件的工作范式是「受控领域接口（SDK/CLI）+ 实时视觉 GUI」协同**：
   - 在工业界，专业人员既不会纯靠鼠标一格格手敲 500 个 Excel 单元格或手工计算 40 个贴片元件坐标，也无法用正则表达式去直接篡改 `.sldprt`（SolidWorks）、`.PcbDoc`（Altium）、`.indd`（InDesign）、`.psd`（Photoshop）等私有二进制工程文件。
   - 即便对于开放容器格式（如 Microsoft Office 的 `.xlsx / .docx / .pptx` OOXML），当文档已在桌面窗口打开时，Windows 内核会施加独占共享锁（`WinError 32: ERROR_SHARING_VIOLATION`），阻止后台脚本绕过活跃窗口静默覆写磁盘造成内存与磁盘脑裂。
2. **Linux 开源软件的明文格式与无强制文件锁导致评测失真**：
   - Linux 上的主流开源桌面软件（KiCad `.kicad_pcb`、Scribus `.sla`、Inkscape `.svg`、Tiled `.tmx`、Shotcut `.mlt`、Qt `.ui/.ts`、FontForge `.sfd`、FreeCAD `.FCStd`、LibreOffice `.ods/.odt/.odp`）几乎全部采用明文或标准 ZIP+XML 存储，且 POSIX 默认无强制文件锁。
   - 若完全放开底层文件读写（`open_cli`），代码模型会写 20 行 Python 正则/XML 直接改盘交卷，全程 `0` 次 GUI 操作，甚至在桌面窗口已打开时制造严重的内存/磁盘状态分裂；
   - 若一刀切锁死 CLI（`:ro` / `0700` 或容器全局 `--read-only`），又会误伤批量公式写入、自动化DRC/仿真、用户字体安装（`fc-cache`）、插件/宏挂载以及浏览器 `~/Downloads` 跨端流转等合法生产力操作。

为此，我们设计并实现了 **`OpenAppInterfaces`（`oai`）**：逐一对照每款开源桌面软件最贴近的真实商业闭源软件官方接口，构建**“底层明文防绕过 + 真实软件引擎驱动接口 + 桌面活跃窗口锁感知 + 确定性排版/几何预检”**四位一体的通用开源层。

---

## 2. 开源软件 vs. 真实商业闭源软件接口对标总表

| 领域分类 | 适配器 ID | Linux 开源软件栈 | 对标的真实商业闭源软件与官方接口 | 商业软件底层格式与防绕过特性 | 开源软件原始明文风险 | `oai` 定制策略与开放的领域接口 | 保留给实时桌面 GUI 的核心能力 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **工作站用户环境** | `workstation` | X11/Openbox + Fontconfig + 用户配置域 | Windows 11 / macOS 非管理员用户域 (`%LOCALAPPDATA%`, `~/Library/Fonts`) | 系统软件目录 (`/Program Files`, `/Applications`) 只读；用户下载、字体、插件目录可写 | 粗暴 `--read-only` 或双 UID 家目录隔离导致装不上字体、找不到下载文件、挂不上插件 | `SHARED_USER_ENVIRONMENT`：`install_user_font` (`fc-cache`)、`install_user_plugin`、`list_live_windows`、白名单 `launch_desktop_app` | 窗口焦点切换、跨软件拖拽、模态对话框交互与实时视觉巡检 |
| **办公文档三件套** | `office` | LibreOffice 7 (`Calc` / `Writer` / `Impress` + UNO) | Microsoft Excel / Word / PowerPoint (OOXML + COM / VBA / Office Scripts) | OOXML 关闭时允许 `openpyxl`/`python-pptx` 批处理；窗口打开时触发 `WinError 32` 锁死后台覆写 | POSIX 允许后台直接重写 `.xlsx/.odt/.odp` 压缩包，导致桌面已开窗口旧内存回写冲掉改动，或盲填文字不管排版碰撞 | `OPEN_CONTAINER_WITH_LIVE_LOCK`：关闭态开放 `calc_batch_write`（含引擎重算与错误格检测）、`writer_update`、`impress_build_or_update`；窗口打开态自动拦截报 `LOCKED_BY_LIVE_GUI`（可选开启 `calc_live_uno_patch` COM 同步）；内置无图像 `layout_preflight` 版式碰撞/溢出检测 | 幻灯片视觉排版对齐、Word 修订模式（Track Changes）逐条审阅、图表样式微调、共享单例窗口协同 |
| **机械 CAD 与有限元** | `freecad` | FreeCAD 0.20 (`Part` / `Spreadsheet`) + CalculiX `ccx` | SolidWorks (`IModelDoc2` / FeatureManager API) + ANSYS Mechanical Scripting | `.sldprt` / `.sldasm` 为私有二进制特征树，只能经官方 API 或 GUI 驱动特征重算 | `.FCStd` 为 ZIP 内嵌 `Document.xml`，可被解压硬改数值但跳过 B-Rep 拓扑重算制造假模型 | `OPAQUE_ENGINE_MANAGED` (`0600`)：`inspect_model`、`set_params_and_recompute`（强制真引擎重算）、`measure_mass_properties`、`check_boolean_interference`、`export_step_stl`、`run_calculix_fem` | 三维视口装配对齐、倒角/壳体特征交互拾取、干涉区域视觉定位 |
| **PCB EDA 与电路/逻辑综合** | `kicad` | KiCad 6.0 `pcbnew` + `ngspice` + `Yosys` | Altium Designer Scripting / Cadence Allegro (`SKILL`) + PSpice + Synopsys DC | `.PcbDoc` / `.brd` 为私有二进制数据库，自动化必须调用官方 IPC/SKILL 接口 | `.kicad_pcb` 为纯文本 S 表达式，极易被 `re.sub` 改坐标而破坏焊盘网络或覆铜区缓存 | `OPAQUE_ENGINE_MANAGED` (`0600`)：基于原生 `pcbnew` C++ Python 绑定提供 `inspect_board`、`place_footprint`（坐标/旋转/翻面）、`audit_pad_clearance`（爬电/间距几何核验）、`run_ngspice_sim`、`run_yosys_synth_stats` | 交互式差分对绕线、高低压隔离槽视觉避让、覆铜重灌（`B` 键）与丝印防压焊盘调整 |
| **三维场景与非线性视频剪辑** | `blender` | Blender 3.4 (`3D Scene` + `VSE` 序列编辑器) | Autodesk Maya (`mayapy`) + Adobe Premiere / DaVinci Resolve Scripting | `.mb` 二进制场景与达芬奇工程数据库通过官方场景图/时间线 SDK 操作 | 脚本全量静默生成假渲染或绕过已打开的 Blender 视口 | `OPAQUE_ENGINE_MANAGED` (`0600`)：`inspect_scene`、`transform_object`、`raycast_camera_visibility`（BVH 射线遮挡量化）、`vse_inspect_strips`、`vse_conform_strip` | 摄像机交互构图、材质灯光视觉预览、时间线音画同步试播 |
| **位图图像、绘画与科研测光** | `raster` | GIMP 2.10 + Krita 5.1 (`.ora`) + ImageJ | Adobe Photoshop (`ExtendScript` / `UXP`) + Fiji / HALCON Macro | `.psd` 为复杂二进制图层块；自动化通过图层 DOM API 与选区统计完成 | 若不限制或只验三像素，模型直接用 `PIL` 画纯色假图交卷 | `OPAQUE_ENGINE_MANAGED` (`0600`)：真 `gimp -i -b` 图层显隐/缩放导出、`.ora` 图层栈管理、`imagej_roi_densitometry`（真实 ImageJ 宏测量）、无图像 `image_channel_and_alpha_stats` | 参照样张的非线性调色审美判断、选区边缘羽化、手绘蒙版修饰 |
| **矢量图形与专业印前** | `vector_prepress` | Inkscape 1.2 + Scribus 1.5.8 | Adobe Illustrator + Adobe InDesign (`ExtendScript` / Preflight) | `.ai` / `.indd` 为私有对象流；印前通过官方 DOM 修改出血、文本框并跑 CMYK 预检 | `.svg` / `.sla` 为明文 XML，极易被字符串替换且出现文本框重叠、出血缺失或总墨量超标 | `OPAQUE_ENGINE_MANAGED` (`0600`)：基于 `inkscape --query-all` 真实渲染包围盒碰撞检测、`scribus` 页面尺寸/四边出血/CMYK 总墨量（TAC）预检、文本帧更新与印刷 PDF 导出 | 海报多栏视觉均衡、路径节点精修、复杂图文绕排与印前打样核对 |
| **字库工程** | `fontforge` | FontForge + `fontTools` | Glyphs Python SDK / FontLab Scripting | `.glyphs` / `.vfb` 经官方字形度量与编译接口操作并安装至系统字体簿预览 | `.sfd` 明文 ASCII 被正则硬改极易破坏轮廓方向与 OpenType 表结构 | `OPAQUE_ENGINE_MANAGED` (`0600`)：真 `fontforge -lang=py` 度量读取、等宽字形步进与字偶距设置、贝塞尔平坦度细分、`.otf/.ttf` 编译并联动 `workstation` 安装进 `:99` | 字形曲线拐点视觉修整、连字与屏幕抗锯齿渲染效果走查 |
| **地理信息系统 (GIS)** | `qgis` | QGIS 3.22 (`PyQGIS` / `OGR` / `GDAL`) | Esri ArcGIS Pro (`arcpy`) | 企业级 FileGDB / `.aprx` 通过 `arcpy` 执行空间叠加、高程采样与图层属性管理 | `.qgs` 明文 XML 被硬改标题而不做真实空间拓扑计算 | `OPAQUE_ENGINE_MANAGED` (`0600`)：真 `PyQGIS`/`OGR` 图层/CRS 巡检、空间缓冲区与相交筛选、DEM 栅格剖面采样、合规要素导出 GeoJSON | 专题地图符号化配色、图例/比例尺制图布局（Print Layout）框选出图 |
| **HMI 界面与多语言本地化** | `qt_ui_l10n` | Qt5 Designer (`.ui`) + Qt5 Linguist (`.ts` / `lrelease`) | Xcode (`ibtool`) / Android Studio Layout Inspector / Crowdin CLI | 编译态 Nib/Storyboard 与本地化管线支持属性更新及真机字体宽度截断检查 | 直接正则改 `.ui` 宽高而不加载真实字体测量波兰语/德语长词是否截断 | `OPAQUE_ENGINE_MANAGED` (`0600`)：真 `PyQt5.uic` 离屏实例化 + `QFontMetrics` 实测多语言文本像素裁切预检、控件属性更新、`.ts` 翻译更新与 `lrelease` 编译 | 复杂栅格/弹簧布局交互拖拽、深色模式视觉对比度与真实界面走查 |
| **游戏引擎与关卡设计** | `gamedev` | Godot 3 (`godot3-server`) + Tiled 1.8 (`.tmx`) | Unity (`-batchmode -executeMethod`) / Unreal AutomationTool | 商业引擎支持命令行运行自动化关卡连通性测试与批处理构建，编辑器负责视口摆件 | `.tmx` / `.tscn` 明文文本被脚本直接涂改跳过引擎加载验证 | `OPAQUE_ENGINE_MANAGED` (`0600`)：瓦片层区域读取/绘制、关卡可达性最短路拓扑检查、`.tscn` 节点参数巡检与 `godot3-server` 无头物理帧仿真 | 关卡跳跃手感试玩、碰撞体/视野锥实时调试、UI 图集对位 |
| **音视频母带与非线性精剪** | `media_nle` | Shotcut / MLT (`melt`) + FFmpeg / SoX (`ebur128`) | Adobe Premiere XML Conform + Adobe Audition / iZotope RX Batch | 专业音频母带普遍采用批处理响度计（ITU-R BS.1770）配合时间线精剪 | `.mlt` XML 被手改帧号导致音画脱节或未做真峰值限制 | `OPAQUE_ENGINE_MANAGED` (`0600`)：`.mlt` 轨道片段帧级巡检与修剪（经 `melt` 引擎校验）、`ebur128` 综合响度（LUFS）/真峰值（dBTP）/工频谐波频谱检测与陷波标准化 | 多轨转场画面衔接巡检、对白口型对齐、试听质感判断 |
| **科学计算、机器人与网络取证** | `sci_forensics` | PyMOL + AutoDock Vina + CoppeliaSim + Wireshark (`tshark`) | Schrödinger Maestro API + MATLAB Simulink / Splunk / Wireshark CLI | 商业科研与安全平台均提供官方 `pymol`/`tshark` 级结构化查询分析引擎 | 对 `.pcap` 直接跑 `strings/grep` 偷看明文载荷，或手改 `.pdb` 破坏立体化学键长 | `OPAQUE_ENGINE_MANAGED` (`0600`)：真 `pymol -cq` 链/配体/盐桥距离分析与位点突变、`vina` 对接评分、`tshark` 协议流统计与受控 TLS 解密摘要（屏蔽裸字节全文 grep） | 蛋白口袋三维空间构象观察、机械臂运动碰撞视口监控、Wireshark 报文树交互下钻 |

---

## 3. 核心架构设计：双 UID 权限代理（`oai-brokerd`）与活跃窗口锁

```mermaid
flowchart LR
    subgraph AgentContainer["Agent CLI 容器 (UID 2000, 无 X11 凭据)"]
        A["Agent (Codex / Claude / Qwen)"] --> B["guest_bash (/workspace rw)"]
        A --> C["oai CLI / oai-mcp"]
    end

    subgraph SharedVolumes["跨端共享用户层 (rw)"]
        S1["/workspace"]
        S2["~/Downloads"]
        S3["~/.local/share/fonts & plugins"]
    end

    subgraph DesktopContainer["Desktop + Engine 容器 (UID 1000, DISPLAY=:99)"]
        D["oai-brokerd (/run/oai/broker.sock)"]
        E["LiveSessionDetector (/proc + lockfile + wmctrl + UNO)"]
        F["真实软件引擎 (LibreOffice / FreeCAD / pcbnew / Blender / PyQGIS / ...)"]
        G["实时 X11 桌面窗口 (:99 Openbox + GUI Apps)"]
        H["/srv/studio_project (0600 封闭格式 / 0644 开放容器格式)"]
    end

    B <--> S1
    B <--> S2
    C -- "JSON over UNIX Socket" --> D
    D --> E
    E -- "若文件在 :99 已打开" --> D
    D -- "未锁定时调用原生引擎" --> F
    F <--> H
    G <--> H
    G <--> S2
    G <--> S3
    A -- "GUI MCP (视觉与键鼠驱动)" --> G
```

### 3.1 四条统一安全与真实性不变量

1. **软件源码与系统二进制天然不可篡改**：`/usr`、`/lib`、`/opt/<app>/bin` 归 `root:root` 所有，智能体与桌面进程均运行在非特权用户（`no-new-privileges`），无需粗暴挂载全局 `--read-only`，从而保留 `/tmp`、OpenGL 着色器缓存、LaTeX 字形缓存与 `--user` 包安装的完整可用性。
2. **封闭格式 `0600` + 原生引擎代理**：对标商业二进制格式的工程文件在 `/srv/studio_project` 中设为 `1000:1000` `0600`，`UID 2000` 的 `guest_bash` 无法直接用正则或 `zipfile` 篡改底层 XML/S-expr，只能通过 `oai` 经由真实软件引擎读写或通过 `:99` GUI 操作。
3. **开放容器格式的活跃窗口锁（Windows `WinError 32` 对等语义）**：`LiveSessionDetector` 实时联合检测应用锁文件（`.~lock.*#`、`~*.lck`）、非无头 GUI 进程的 `/proc/<pid>/cmdline` 与打开句柄、X11 `wmctrl -lp` 窗口标题以及 LibreOffice UNO 内存态。一旦目标文件正在 `:99` 桌面窗口中打开，后台离线写操作立即返回 `LOCKED_BY_LIVE_GUI`，杜绝静默脑裂。
4. **跨端用户资产无缝打通，鉴权凭据严格隔离**：`~/Downloads`、`~/.local/share/fonts` 与用户插件目录双向打通，而 `:99` 的 `x99.auth` 与浏览器 `~/.config/chromium`（`HttpOnly` Cookie）严格留在桌面侧，既不卡正常办公流转，也不给后台伪造点击或扒库留后门。

---

## 4. 分阶段实机容器与 X11 (`:99`) 验证记录（持续更新）

> 本节按验证批次（Wave 1 -> Wave 5）持续追加在 `cpu15` 真实桌面容器内的实测结果、耗时与设计复盘。

### 4.1 真实容器环境踩坑与软件底层适配复盘（第一轮实测发现）

在 `cpu15` 真实镜像（`paragui/qwen-cua-desktop:20261128-pro` 与 `paragui/domain-expansion-desktop:20261203`）上做首轮端到端验证时，我们发现了四项光靠静态推理极易遗漏的真实系统细节，并已在代码中固化修复：

1. **进程命令行自匹配假锁问题**：当客户端执行 `python3 -m open_app_interfaces.cli call freecad ... --params '{"path": ".../CryoValve.FCStd"}'` 时，若 `LiveSessionDetector` 对整条 `cmdline` 做子串匹配，会把正在等待 `oai-brokerd` 响应的 CLI 客户端自身误判为持有 `.FCStd` 的桌面 `freecad` 窗口。修复后，`LiveSessionDetector` 严格只匹配真实桌面可执行文件名（`tokens[0]` / 脚本入口），彻底消除自锁误报。
2. **双 UID 共享导出目录权限（`2775` `oai_ws` 组）**：当 `oai-brokerd` 以桌面 `UID 1000` 执行引擎导出（如 FreeCAD `export_step` 写入 `/workspace/ValveCore.step`），若 `/workspace` 仅属 `2000:2000` (`0755`)，桌面侧写盘会触发 `PermissionError`。通过 `sandbox_layout.build_dual_uid_init_shell()` 建立共享组 `oai_ws (GID 2500)` 并对 `/workspace` 与 `~/Downloads` 设 `2775` SetGID，打通了桌面导出与终端读取的双向流转，同时保持 `/srv/studio_project` 下 `0600` 封闭工程文件的严格隔离。
3. **Debian 12 / Ubuntu 22.04+ 中 GIMP 2.10 的 Python 2 移除问题**：现代 Linux 发行版已移除 Python 2，导致传统 `gimp --batch-interpreter=python-fu-eval` 失效。我们将 `raster` 适配器的 GIMP 引擎全面迁移至 GIMP 2.10 内置的原生 **TinyScheme Script-Fu**（文件端口输出），实现零外部依赖的 `.xcf` 图层巡检、显隐切换、画布缩放与合并导出。
4. **基础镜像缺失 `libreoffice-impress` 的双栈兼容**：实测 `dpkg -l` 发现现有桌面镜像仅安装了 `libreoffice-calc` 与 `libreoffice-writer`，未装 `libreoffice-impress`（导致 UNO `private:factory/simpress` 报类型检测失败，这也解释了历史题库为何缺少原生 Impress 题）。我们在 `office` 适配器中实现了 **UNO `simpress` 优先 + 标准 OASIS ODF 1.2 `.odp` 帧几何双引擎自动回退**，同时建议后续构建包含 PPT 场景的新桌面镜像时显式加入 `apt-get install -y libreoffice-impress`。

### 4.2 Wave 2 实测通过报告：机械参数化 CAD / 有限元 (`FreeCAD + CalculiX`) 与板级 EDA (`KiCad pcbnew + ngspice + Yosys`)

- **执行容器**：`paragui/qwen-cua-desktop:20261128-pro`（`UID 1000` Xvfb `:99` + Openbox + `oai-brokerd` ↔ `UID 2000` Agent CLI）
- **实测状态**：**4 / 4 子项全量通过（`all_passed = true`，总耗时 `22.68s`，零图像读取）**

| 验证子项 | 对标商业软件行为 | 实测关键指标与拦截结果 | 结果 |
| :--- | :--- | :--- | :---: |
| `1_freecad_parametric_brep_and_live_lock` | SolidWorks `.sldprt` 二进制防裸改 + 活跃窗口共享锁 + `EditRebuild3` + `InterferenceDetection` + STEP 导出 | `UID 2000` 直接 `zipfile` 读取 `0600` `.FCStd` 被拦截；初始干涉体积检出 `25,198.42 mm³`；在 `:99` 打开真实 `freecad` 窗口期间后台改参返回 `LOCKED_BY_LIVE_GUI`；关闭窗口后重算参数，最小间隙达 `12.0 mm`（零干涉），导出 STEP 实测体积 `125,663.71 mm³`（与 $\pi \times 20^2 \times 100$ 误差 `< 0.001%`） | **PASS** |
| `2_calculix_thermo_elastic_fem` | ANSYS Mechanical 批处理热弹耦合求解与峰值位移/应力提取 | 真实 `ccx` 求解 `100×10×10 mm` 钢梁 `+80°C` 约束热膨胀，检出峰值合位移 `0.1219 mm`、峰值 von Mises 应力 `151.28 MPa` | **PASS** |
| `3_kicad_pcbnew_placement_creepage_and_lock` | Altium `.PcbDoc` / Allegro `SKILL` 摆件旋转 + 高低压爬电间距审计 + 活跃窗口锁 | `UID 2000` 直接读取 `.kicad_pcb` 明文被拦截；初始高低压焊盘间距检出 `-0.8 mm`（违规）；在 `:99` 打开真实 `pcbnew` 期间后台移动元件返回 `LOCKED_BY_LIVE_GUI`；关闭窗口后经原生 `pcbnew` 移至 `(35, 50)` 并旋转 `180°`，重测焊盘边缘净距达 `44.2 mm >= 15.0 mm` | **PASS** |
| `4_ngspice_and_yosys_eda` | OrCAD PSpice 瞬态测量 + Synopsys DC 门级综合拓扑深度 (`ltp`) | `ngspice` 实测 `vout_max = 5.0 V`、`t_rise = 2.192 μs`；`Yosys + ABC` 综合 `mac8_pipe` 检出门数 `423`、最长组合逻辑拓扑深度 `ltp = 33` | **PASS** |

*(Waves 1, 3, 4, 5 全量实测结果验证中，完成后立即追加至本节...)*
