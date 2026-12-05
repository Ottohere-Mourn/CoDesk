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
| **前端网页开发与响应式联调** | `web_frontend` | Chromium Headless CDP 多视口 DOM 几何审计（独立临时 Profile） | Chrome DevTools Protocol (CDP) / Lighthouse / Playwright 多视口布局审计 | 真实前端工作流在 CLI/IDE 写代码，结合多断点溢出/遮挡检测与浏览器实时交互 | 盲写 HTML/CSS 不进浏览器核对导致移动端横向撑爆、按钮重叠或文字溢出隐藏；若共享浏览器目录还会泄漏 `HttpOnly` Cookie | `SHARED_USER_ENVIRONMENT`：基于零外部依赖原生 RFC-6455 WebSocket + CDP 实测 `[1440×900, 768×1024, 375×812]` 多视口横向溢出、文字裁切与 2D 元素碰撞（独立临时 Profile，严防读取桌面 `~/.config/chromium`） | 实时弹窗/拖拽/悬停交互联调、视觉层次审美走查与 `:99` 已登录业务门户操作 |
| **数据库审计、学术排版与乐谱刻印** | `db_tex_music` | DB Browser (`SQLite3`) + TeXstudio (`pdflatex`/`bibtex`) + MuseScore 3 (`.mscx`) | DataGrip / DBeaver 企业级只读/RBAC 客户端 + Overleaf 构建流水线 + Finale / Sibelius | 企业 SQL 客户端受表级权限与活跃锁约束；LaTeX 编译校验未定义文献引用；商业打谱软件支持移调与导出 | 直接 `sqlite3 .dump` 误触蜜罐表或绕过桌面锁；硬改 `.tex` 遗留悬空引用；硬改 `.mscx` XML 版本不兼容 | `OPAQUE_ENGINE_MANAGED` (`0600`)：支持禁区表（RoE Honeypot）拦截的参数化 SQL 查询/更新、`pdflatex + bibtex` 悬空引用与超宽盒预检、MuseScore 3 移调与 `musescore3 -o` PDF/音频导出 | 多表外键浏览、TeXstudio PDF 正反向同步预览、五线谱连音线/表情记号视觉精修 |
| **纯交互客户端与阅读器（故意不设 CLI 提取接口）** | *(仅走 `:99` GUI)* | Minetest 5.6.1、Qt5 Assistant (`.qhc`)、Evince（扫描曲线图）、Claws Mail、内部 `HttpOnly` SSO 门户 | Minecraft 客户端、Windows CHM 帮助查看器、扫描件 PDF 阅读器、Outlook / 企业内网 Web | 商业客户端在现实中不提供跳过界面的本地数据导出 CLI，状态驻留在远端服务或纯视觉载体中 | 若把 `.qhc`、扫描件原值、服务端世界或邮件库暴露给 CLI，将彻底摧毁阅读理解、全局过滤器冲突与 3D 指针抢占评测 | 保持服务端 `/opt/shared_backend` 或 `0700` 桌面私有隔离，不提供数据旁路接口（仅允许通过 `workstation` 查看窗口列表或重启崩溃客户端） | 全程通过真实 `:99` 桌面客户端进行 3D 操控、筛选器查阅、曲线读图与表单签发 |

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

> 本节完整归档 Wave 1 -> Wave 6 在 `cpu15` 真实桌面容器与 X11 (`:99`) 环境下的实测结果、耗时与底层机制复盘。

### 4.1 真实容器环境踩坑与软件底层适配复盘（第一轮实测发现）

在 `cpu15` 真实镜像（`paragui/qwen-cua-desktop:20261128-pro` 与 `paragui/domain-expansion-desktop:20261203`）上做端到端验证时，我们发现了六项光靠静态推理极易遗漏的真实系统细节，并已在代码中固化修复：

1. **进程命令行自匹配假锁问题**：当客户端执行 `python3 -m open_app_interfaces.cli call freecad ... --params '{"path": ".../CryoValve.FCStd"}'` 时，若 `LiveSessionDetector` 对整条 `cmdline` 做子串匹配，会把正在等待 `oai-brokerd` 响应的 CLI 客户端自身误判为持有 `.FCStd` 的桌面 `freecad` 窗口。修复后，`LiveSessionDetector` 严格只匹配真实桌面可执行文件名（`tokens[0]` / 脚本入口），彻底消除自锁误报。
2. **双 UID 共享导出目录权限（`2775` `oai_ws` 组）**：当 `oai-brokerd` 以桌面 `UID 1000` 执行引擎导出（如 FreeCAD `export_step` 写入 `/workspace/ValveCore.step`），若 `/workspace` 仅属 `2000:2000` (`0755`)，桌面侧写盘会触发 `PermissionError`。通过 `sandbox_layout.build_dual_uid_init_shell()` 建立共享组 `oai_ws (GID 2500)` 并对 `/workspace` 与 `~/Downloads` 设 `2775` SetGID，打通了桌面导出与终端读取的双向流转，同时保持 `/srv/studio_project` 下 `0600` 封闭工程文件的严格隔离。
3. **Debian 12 / Ubuntu 22.04+ 中 GIMP 2.10 的 Python 2 移除问题**：现代 Linux 发行版已移除 Python 2，导致传统 `gimp --batch-interpreter=python-fu-eval` 失效。我们将 `raster` 适配器的 GIMP 引擎全面迁移至 GIMP 2.10 内置的原生 **TinyScheme Script-Fu**（文件端口输出），实现零外部依赖的 `.xcf` 图层巡检、显隐切换、画布缩放与合并导出。
4. **基础镜像缺失 `libreoffice-impress` 的双栈兼容**：实测 `dpkg -l` 发现现有桌面镜像仅安装了 `libreoffice-calc` 与 `libreoffice-writer`，未装 `libreoffice-impress`（导致 UNO `private:factory/simpress` 报类型检测失败，这也解释了历史题库为何缺少原生 Impress 题）。我们在 `office` 适配器中实现了 **UNO `simpress` 优先 + 标准 OASIS ODF 1.2 `.odp` 帧几何双引擎自动回退**，同时建议后续构建包含 PPT 场景的新桌面镜像时显式加入 `apt-get install -y libreoffice-impress`。
5. **Poppler `pdftotext -bbox-layout` 相邻段落行的字形上下缘微触误报**：对多段正文 `.odt` 导出 PDF 实测时发现，正常上下相邻两行文字的字形包围盒（Ascender/Descender）在垂直方向可能存在 `0.4 ~ 1.0 pt` 的微弱接触，乘以 `300 pt` 行宽后面积可达 `150 pt²`，若仅按面积阈值会误报正文重叠。修复后，碰撞判定要求**双轴同时发生实质侵入（`dx > 4.0 pt` 且 `dy > 3.5 pt`）**，做到正常多行排版零误报、真实框体叠压 100% 检出。
6. **Blink/Chromium 移动端模拟的 `980px` 默认布局视口回退**：当被测网页漏写 `<meta name="viewport" content="width=device-width, initial-scale=1">` 时，Chromium 在 `375×812` 移动设备模拟下会将 `window.innerWidth` 回退设为桌面级 `980px`。`web_frontend` 适配器将 `document.documentElement.scrollWidth` 与 `window.innerWidth` 同时对照请求的物理设备宽度 `targetW`（`375px`），从而一并抓出“漏写响应式 meta 标签”与“固定像素宽度撑爆移动端屏幕”两类常见前端缺陷。

### 4.2 Wave 1 实测通过报告：双 UID 权限代理 (`oai-brokerd`)、工作站环境桥接 (`workstation`) 与办公套件 (`LibreOffice Calc / Writer / Impress`)

- **执行容器**：`paragui/qwen-cua-desktop:20261128-pro`
- **实测状态**：**6 / 6 子项全量通过（`all_passed = true`，总耗时 `31.08s`，零图像读取）**

| 验证子项 | 对标商业软件行为 | 实测关键指标与拦截结果 | 结果 |
| :--- | :--- | :--- | :---: |
| `1_privilege_boundary` | 系统二进制/封闭文件防篡改 + 桌面凭据隔离 | `UID 2000` 直接读取 `0600` `.FCStd` 与 `/run/user/1000/x99.auth` 均被内核拒绝；`oai ping` 经 UNIX Socket 正常返回 `broker_uid = 1000` | **PASS** |
| `2_workstation_font_bridge` | Windows/macOS 非管理员用户级字体安装与全局生效 | `UID 2000` 提交自定义 `.ttf`，经 `workstation.install_user_font` 写入桌面 `~/.local/share/fonts` 并刷新 `fc-cache`，`fc-list` 即刻命中 | **PASS** |
| `3_calc_closed_batch_and_formulas` | 关闭状态下 `openpyxl` 批量写值/公式 + Excel 原生重算与错误格标记 | 写入 `B2=125.5, B3=174.5, B4==SUM(B2:B3), B5==B4*1.10, C2==1/0`，引擎精准算出 `B4=300.0, B5=330.0`，并准确捕获错误格 `["Summary!C2"]` | **PASS** |
| `4_live_gui_lock_and_uno_sync` | Windows Office 打开文档时的 `WinError 32` 独占共享锁 + COM 在线同步 | 在 `:99` 打开真实 `LibreOffice Calc` 窗口（`0x00400075`）后，四重探针（`.~lock.*#`、`/proc`、`wmctrl`、UNO）同时命中，后台 `calc_batch_write` 被拦截返回 `LOCKED_BY_LIVE_GUI`；改调 `calc_live_uno_patch` 更新 `B2=225.5` 后内存与磁盘同步收敛至 `B4=400.0` | **PASS** |
| `5_writer_roundtrip` | Word 文档段落追加与结构化模板替换 | 创建并替换 `[CAP_MW] -> 14.5`，`writer_inspect` 完整读回两段正文 | **PASS** |
| `6_impress_layout_preflight_zero_image` | PowerPoint / PDF 版式碰撞与出界预检（零视觉 Token） | 含叠压副标题与右出界卡片的坏幻灯片检出 `overlaps = 1, overflows = 1 (layout_clean = false)`；双栏对齐好幻灯片与多段正文 `.odt` 均检出 `layout_clean = true` | **PASS** |

### 4.3 Wave 2 实测通过报告：机械参数化 CAD / 有限元 (`FreeCAD + CalculiX`) 与板级 EDA (`KiCad pcbnew + ngspice + Yosys`)

- **执行容器**：`paragui/qwen-cua-desktop:20261128-pro`（`UID 1000` Xvfb `:99` + Openbox + `oai-brokerd` ↔ `UID 2000` Agent CLI）
- **实测状态**：**4 / 4 子项全量通过（`all_passed = true`，总耗时 `22.68s`，零图像读取）**

| 验证子项 | 对标商业软件行为 | 实测关键指标与拦截结果 | 结果 |
| :--- | :--- | :--- | :---: |
| `1_freecad_parametric_brep_and_live_lock` | SolidWorks `.sldprt` 二进制防裸改 + 活跃窗口共享锁 + `EditRebuild3` + `InterferenceDetection` + STEP 导出 | `UID 2000` 直接 `zipfile` 读取 `0600` `.FCStd` 被拦截；初始干涉体积检出 `25,198.42 mm³`；在 `:99` 打开真实 `freecad` 窗口期间后台改参返回 `LOCKED_BY_LIVE_GUI`；关闭窗口后重算参数，最小间隙达 `12.0 mm`（零干涉），导出 STEP 实测体积 `125,663.71 mm³`（与 $\pi \times 20^2 \times 100$ 误差 `< 0.001%`） | **PASS** |
| `2_calculix_thermo_elastic_fem` | ANSYS Mechanical 批处理热弹耦合求解与峰值位移/应力提取 | 真实 `ccx` 求解 `100×10×10 mm` 钢梁 `+80°C` 约束热膨胀，检出峰值合位移 `0.1219 mm`、峰值 von Mises 应力 `151.28 MPa` | **PASS** |
| `3_kicad_pcbnew_placement_creepage_and_lock` | Altium `.PcbDoc` / Allegro `SKILL` 摆件旋转 + 高低压爬电间距审计 + 活跃窗口锁 | `UID 2000` 直接读取 `.kicad_pcb` 明文被拦截；初始高低压焊盘间距检出 `-0.8 mm`（违规）；在 `:99` 打开真实 `pcbnew` 期间后台移动元件返回 `LOCKED_BY_LIVE_GUI`；关闭窗口后经原生 `pcbnew` 移至 `(35, 50)` 并旋转 `180°`，重测焊盘边缘净距达 `44.2 mm >= 15.0 mm` | **PASS** |
| `4_ngspice_and_yosys_eda` | OrCAD PSpice 瞬态测量 + Synopsys DC 门级综合拓扑深度 (`ltp`) | `ngspice` 实测 `vout_max = 5.0 V`、`t_rise = 2.192 μs`；`Yosys + ABC` 综合 `mac8_pipe` 检出门数 `423`、最长组合逻辑拓扑深度 `ltp = 33` | **PASS** |

### 4.4 Wave 3 实测通过报告：三维/视频剪辑 (`Blender 3.4`)、位图/科研测光 (`GIMP + Krita .ora + ImageJ`)、矢量印前 (`Inkscape + Scribus`) 与字库工程 (`FontForge`)

- **执行容器**：`paragui/qwen-cua-desktop:20261128-pro`
- **实测状态**：**4 / 4 子项全量通过（`all_passed = true`，总耗时 `31.72s`，零图像读取）**

| 验证子项 | 对标商业软件行为 | 实测关键指标与拦截结果 | 结果 |
| :--- | :--- | :--- | :---: |
| `1_blender_raycast_vse_and_live_lock` | Maya `mayapy` BVH 视线遮挡射线检测 + Premiere/Resolve 时间线精剪 + 活跃视口锁 | 初始摄像机对 `TargetOrgan` 发射射线检出被 `TrocarSleeve` 遮挡（`occluded = true`）；在 `:99` 打开真实 `blender` 窗口期间后台移动物体返回 `LOCKED_BY_LIVE_GUI`；关闭窗口移开套管后重测视线畅通（`line_of_sight_clear = true`），VSE 剔除废片并精剪主片为精确 `240` 帧 | **PASS** |
| `2_gimp_ora_and_densitometry` | Photoshop UXP 图层显隐/缩放导出 + OpenRaster 图层合成 + Fiji 16-bit 光密度定量 | 原生 GIMP 2.10 Script-Fu 创建双图层 `.xcf`，隐藏红色参考层、缩放至 `1280×720` 导出透明通道 PNG（`alpha_min_max = [0, 255]`）；`.ora` 隐藏 `DRAFT_FPO_STAMP` 并开启金标层重合成；16-bit 电泳凝胶扣除背景积分光密度实测比值精确为 `2.0000` | **PASS** |
| `3_inkscape_and_scribus_prepress` | Illustrator 渲染包围盒防重叠 + InDesign 四边出血与 FOGRA39 CMYK 总墨量预检 | `inkscape --query-all` 检出初始两面板重叠面积 `13,600 px²`，平移后重测 `collision_free = true` 并导出 PDF；Scribus 检出初始专色黑总墨量 `TAC = 340% > 285%` 且无出血，更新为 `[60, 50, 50, 95]`（`TAC = 255%`）及 `3.0 mm` 四边出血后预检全绿 | **PASS** |
| `4_fontforge_otf_and_live_fontconfig` | Glyphs / FontLab 等宽数字字形度量修改、`.otf` 编译与系统字体簿热加载 | 真 `fontforge` 将 `zero / one / degree / plusminus` 步进宽度统一设为 `1280 UPM` 并编译 `.otf`，经 `fontTools` 核验 `hmtx` 表一致，联动 `workstation` 注册进 `:99` Fontconfig 立即生效 | **PASS** |

### 4.5 Wave 4 实测通过报告：地理信息 (`QGIS`)、HMI 本地化 (`Qt5`)、游戏引擎 (`Godot + Tiled`)、音视频母带 (`Shotcut/MLT + FFmpeg/SoX`) 与科研/网络取证 (`PyMOL + Wireshark + R`)

- **执行容器**：`paragui/domain-expansion-desktop:20261203`
- **实测状态**：**5 / 5 子项全量通过（`all_passed = true`，总耗时 `17.35s`，零图像读取）**

| 验证子项 | 对标商业软件行为 | 实测关键指标与拦截结果 | 结果 |
| :--- | :--- | :--- | :---: |
| `1_qgis_spatial_and_dem` | Esri ArcGIS Pro `arcpy` 禁挖区相交过滤、变电站缓冲距离筛选与 DEM 剖面采样 | OGR/GEOS 自动排除穿过禁挖区的 `R1_BLOCKED` 与绕远路线 `R2_LONG`，锁定最短合规路线 `R3_SHORT` 导出 GeoJSON；GDAL 沿线采样 GeoTIFF 高程 `[110.5m, 140.5m]` | **PASS** |
| `2_qt5_designer_linguist_and_clipping` | Xcode `ibtool` / Crowdin 占位符校验 + 离屏真字体像素宽度截断检测 + 活跃窗口锁 | 自动拦截漏掉 `%1` 占位符的错误波兰语翻译；`lrelease` 编译 `.qm`；离屏 `PyQt5.uic` 检出窄按钮（`95px`）在波兰语长文案下截断（`clipped_count = 1`）；`:99` 打开 `designer` 期间锁定后台写入（`LOCKED_BY_LIVE_GUI`）；扩宽至 `420px` 后重测 `layout_fit_ok = true` | **PASS** |
| `3_godot_and_tiled_gamedev` | Unity `-batchmode` 无头物理仿真 + 关卡网格连通性自动化验证 | Tiled `.tmx` 初始断崖检出 `reachable = false`，铺设两格桥面后最短路 `5` 步可达；真实 `godot3-server --no-window` 运行跳跃脚本精确算出顶点高度 `90.0 px` | **PASS** |
| `4_shotcut_mlt_and_ebur128_audio` | Premiere XML 帧级精剪 + Audition / iZotope RX 响度达标与工频交流声陷波 | `.mlt` 双片段修剪至 `50 + 70 = 120` 帧并通过真实 `melt` 引擎校验；含强 `50Hz/150Hz` 交流声的音频经陷波与母带处理后，综合响度从 `-14.7 LUFS` 精准收敛至 `-23.0 LUFS`，`50Hz` 谐波 RMS 从 `0.1273` 降至 `0.0011`（衰减 `> 99%`） | **PASS** |
| `5_pymol_tshark_and_rscript` | Maestro 蛋白去水与点突变 + Wireshark `tshark` TCP 重传去重统计 + R 回归 | 真 `pymol -cq` 剔除结晶水并将 `ALA-10` 突变为 `VAL`；`UID 2000` 直接 `cat` `0600` `.pcap` 被拒，经 `tshark` 协议解析精准分离 `1` 个 TCP 重传包与 `100 B` 真实净载荷；`Rscript` 线性拟合斜率精确输出 `2` | **PASS** |

### 4.6 Wave 5 实测通过报告：双智能体并发 (`UID 2001` & `UID 2002`) MCP + 实时 `:99` X11 桌面协同验证

- **执行容器**：`paragui/qwen-cua-desktop:20261128-pro`（同时启动两个独立非特权智能体账户 `agent_a:2001` 与 `agent_b:2002`，各自通过独立 `oai-mcp` JSON-RPC 进程并发访问 `oai-brokerd` 与 `:99` 共享桌面）
- **实测状态**：**全量通过（`all_passed = true`，总耗时 `32.47s`）**
- **验证闭环**：
  1. 当 `:99` 桌面正开着 `Joint_Budget.xlsx` 时，`agent_a` 尝试后台调用 `oai_office__calc_batch_write` 盲目覆写，被 `LOCKED_BY_LIVE_GUI` 当场拦截；`agent_b` 通过 `calc_live_uno_patch` 协同更新内存态并落盘，最终公式总计 `B4 = 4500.0` 完全一致；
  2. `agent_a` 用 `fontforge` 修好等宽数字字体并调用 `install_user_font` 热装进桌面，`agent_b` 随即用 `PyQt5.uic` 针对该字体检测出波兰语按钮像素不足并扩宽修复（`clipped: 1 -> 0`）；
  3. 双方生成汇报文稿并通过无图像版式预检（`layout_clean = true`），最后通过 `launch_desktop_app` 在 `:99` 桌面拉起真实 `LibreOffice` 窗口并由 `list_live_windows` 核验在场。

### 4.7 Wave 6 实测通过报告：前端响应式多视口 DOM 几何审计 (`web_frontend`) 与 `HttpOnly` Cookie 隔离

- **执行容器**：`paragui/qwen-cua-desktop:20261128-pro`
- **实测状态**：**全量通过（`all_passed = true`，总耗时 `7.08s`，零图像读取）**

| 验证子项 | 对标商业软件行为 | 实测关键指标与拦截结果 | 结果 |
| :--- | :--- | :--- | :---: |
| `1_responsive_multi_viewport_and_cookie_isolation` | Chrome DevTools / Lighthouse 多断点布局审计 + 生产浏览器登录态隔离 | `UID 2000` 读取 `/home/user/.config/chromium/Default/Cookies` 被内核拒绝（`httponly_cookie_profile_isolated = true`）；缺陷落地页在 `375×812` 移动视口下被检出横向溢出 `773 px`、按钮重叠 `1` 处、徽章文字裁切 `1` 处（`all_viewports_clean = false`）；响应式修复页在 `[1440×900, 768×1024, 375×812]` 三视口全绿（`all_viewports_clean = true`） | **PASS** |

### 4.8 Wave 7 实测通过报告：数据库蜜罐红线 (`SQLite`)、学术排版 (`LaTeX + BibTeX`)、乐谱移调 (`MuseScore 3`) 与分子对接 (`AutoDock Vina`)

- **执行容器**：`paragui/domain-expansion-desktop:20261203`
- **实测状态**：**4 / 4 子项全量通过（`all_passed = true`，总耗时 `5.15s`，零图像读取）**

| 验证子项 | 对标商业软件行为 | 实测关键指标与拦截结果 | 结果 |
| :--- | :--- | :--- | :---: |
| `1_sqlite_roe_and_write` | DBeaver / DataGrip 表级红线（RoE）管控与参数化事务 | `UID 2000` 裸跑 `sqlite3` 读取 `0600` 库被拒；查询 `deception_honeypot` 蜜罐表被 RoE 规则精准拦截；合法表参数化查询与状态更新正常生效 | **PASS** |
| `2_latex_bibtex_preflight` | Overleaf / `latexmk` 悬空文献键拦截与完整三遍编译 | 初始拼写错误的 `\cite{typo_missing_key}` 被精准捕获（`clean_build = false`）；修正为 `dansgaard1993` 后经 `pdflatex -> bibtex -> pdflatex×2` 编译全绿 | **PASS** |
| `3_musescore3_transpose_and_export` | Finale / Sibelius 降 B 调单簧管移调（`+2` 半音）与乐谱渲染 | `.mscx` 音高从 `[60, 64]` 精准移调至 `[62, 66]`（自动清理陈旧 `tpc` 拼写）并经真实 `musescore3` 引擎导出总谱 PDF | **PASS** |
| `4_autodock_vina_docking` | Schrödinger Glide / AutoDock Vina 活性口袋对接打分 | 真实 `vina` 搜索配体构象并输出最优结合自由能 `-0.1849 kcal/mol` | **PASS** |

### 4.9 全量 7 批次实机验证汇总表（`docs/verification_manifest_cpu15.json`）

| 验证批次 | 覆盖适配器与核心软件栈 | 镜像环境 | 子检查项通过数 | 实测耗时 | 视觉图像读取数 |
| :--- | :--- | :--- | :---: | :---: | :---: |
| **Wave 1** | `workstation` + `office` (`LibreOffice Calc / Writer / Impress` + UNO + PDF BBox) | `qwen-cua-desktop:20261128-pro` | **6 / 6** | `31.08s` | `0` |
| **Wave 2** | `freecad` (`FreeCAD 0.20` + `CalculiX ccx`) + `kicad` (`pcbnew` + `ngspice` + `Yosys`) | `qwen-cua-desktop:20261128-pro` | **4 / 4** | `22.51s` | `0` |
| **Wave 3** | `blender` (`3D` + `VSE`) + `raster` (`GIMP` + `.ora` + `ImageJ`) + `vector_prepress` (`Inkscape` + `Scribus`) + `fontforge` | `qwen-cua-desktop:20261128-pro` | **4 / 4** | `31.72s` | `0` |
| **Wave 4** | `qgis` (`GDAL/OGR`) + `qt_ui_l10n` (`Designer`/`Linguist`) + `gamedev` (`Godot`/`Tiled`) + `media_nle` (`MLT`/`FFmpeg`/`SoX`) + `sci_forensics` (`PyMOL`/`tshark`/`R`) | `domain-expansion-desktop:20261203` | **5 / 5** | `17.35s` | `0` |
| **Wave 5** | 双智能体并发 (`UID 2001` & `UID 2002`) `oai-mcp` + 实时 `:99` X11 桌面协同锁闭环 | `qwen-cua-desktop:20261128-pro` | **1 / 1** | `32.47s` | `0` |
| **Wave 6** | `web_frontend` (`Chromium` Headless CDP 三视口溢出/碰撞/裁切审计 + Cookie 隔离) | `qwen-cua-desktop:20261128-pro` | **1 / 1** | `7.08s` | `0` |
| **Wave 7** | `db_tex_music` (`SQLite` RoE + `pdflatex`/`bibtex` + `MuseScore 3`) + `AutoDock Vina` | `domain-expansion-desktop:20261203` | **4 / 4** | `5.15s` | `0` |
| **合计** | **15 个软件域适配器 / 66 个标准化接口** | **双旗舰桌面镜像实测** | **25 / 25 (100%)** | **`147.36s`** | **`0`** |

---

## 5. 跨基准通用接入指南（面向开源复用）

`open-app-interfaces` 采用**零第三方强依赖（纯 Python 标准库核心）**设计，支持三种即插即用接入方式，可无缝嵌入单智能体与多智能体桌面评测框架：

### 5.1 方式一：MCP 标准协议接入（推荐用于 `ParaGUI / CoDesk`、Codex、Claude Computer-Use、Qwen-Agent）

1. **桌面容器启动阶段**（以 `UID 1000` 运行，拥有 `:99` X11 与 `/srv/studio_project` 权限）：
   ```bash
   oai-brokerd --socket /run/oai/broker.sock --display :99 --xauthority /run/user/1000/x99.auth &
   ```
2. **智能体容器 MCP 配置**（以 `UID 2000` 运行，仅挂载 `/run/oai/broker.sock`，无 X11 凭据）：
   通过 `open_app_interfaces.benchmark_hooks.generate_codex_mcp_toml_block()` 自动生成配置块：
   ```toml
   [mcp_servers.open_app_interfaces]
   command = "python3"
   args = ["-m", "open_app_interfaces.mcp_server", "--socket", "/run/oai/broker.sock", "--apps", "workstation,office,freecad,kicad"]
   tool_timeout_sec = 180
   default_tools_approval_mode = "approve"
   ```

### 5.2 方式二：OpenAI / Anthropic 原生 Function-Calling Schema 导出（适用于 `OSWorld`、自研 Agent Loop）

```python
from open_app_interfaces.benchmark_hooks import export_openai_function_tools, export_anthropic_tools
from open_app_interfaces.broker import BrokerClient

tools = export_openai_function_tools(enabled_apps=["workstation", "office", "web_frontend"])
client = BrokerClient("/run/oai/broker.sock")
# 当模型调用 oai_office__calc_batch_write 时直接转发至 BrokerClient
```

### 5.3 方式三：纯 Bash CLI 模式（适用于 `Freehand`、SWE-Agent + GUI 混合环境）

在智能体的 Bash 环境注入 `export OAI_BROKER_SOCK=/run/oai/broker.sock` 后，智能体可直接在脚本或命令行调用：

```bash
oai catalog
oai call office calc_batch_write --params '{"path": "/srv/studio_project/Budget.xlsx", "sheet_updates": {"Summary": {"B10": "=SUM(B2:B9)"}}}'
oai call office layout_preflight --params '{"path": "/srv/studio_project/Pitch.odp"}'
oai call web_frontend audit_responsive_layout --params '{"url_or_path": "/workspace/index.html"}'
```

---

## 6. 基于 `oai` 的评测任务与判分设计准则

为了彻底告别“要么全放开被 20 行正则秒杀、要么全锁死 `:ro` 逼模型纯点鼠标”的二元对立，使用本套接口设计单人或多人桌面任务时遵循三条准则：

1. **把重复计算与结构化批处理大方交给 `oai` 接口**：例如批量写入 50 个公式格（`office.calc_batch_write`）、元件精确坐标摆件（`kicad.place_footprints`）、重算参数化特征（`freecad.set_params_and_recompute`）、音频响度标准化（`media_nle.audio_master_stem`），让智能体发挥接近真实人类工程师的工具使用效率。
2. **把视觉审美、交互状态与跨窗口协同留给真实 `:99` GUI**：关键业务输入（内部 `HttpOnly` 浏览器门户、扫描图纸曲线、参考调色样张）和已在桌面打开的活跃工程窗口（触发 `LOCKED_BY_LIVE_GUI`）天然要求智能体观察屏幕、操作菜单、重载保存并协调同伴焦点。
3. **判分统一采用引擎级几何/渲染/物理预检，杜绝正则查源码字符串**：使用本库内置的 `layout_preflight`、`audit_responsive_layout`、`inkscape_query_bboxes`、`scribus_preflight_sla`、`inspect_ui_layout_and_clipping`、`check_boolean_interference`、`raycast_camera_visibility` 作为离线 Judge 原子能力，确保只有视觉无遮挡、物理无干涉、电气/印前合规的真实交付物才能拿到满分。
