# -*- coding: utf-8 -*-
"""精选 23 题中文元信息、多维分类体系与字段翻译字典。"""
from __future__ import annotations

import re
from typing import Any

BATCH_META: dict[str, dict[str, str]] = {
    "Curated-8": {
        "label": "Curated-8 · 经典精选 8 题",
        "short": "Curated-8",
        "color": "#2563eb",
        "desc": "从既有双智能体桌面套件精选的 8 道高质量基准，涵盖 6 题多驱桌面竞争与 2 题高难工程/并购耦合任务。",
    },
    "AW-v1 (2h uncapped)": {
        "label": "AW-v1 · 真实工作站 Top-5",
        "short": "AW-v1",
        "color": "#0d9488",
        "desc": "真实 Linux 专业桌面软件（Chromium/GIMP/Inkscape/Qt5/LibreOffice/FreeCAD）2 小时无步数上限压测 Top-5。",
    },
    "NF-v1 (Authentic Rework)": {
        "label": "NF-v1 · 前沿原语重构 Top-5",
        "short": "NF-v1",
        "color": "#7c3aed",
        "desc": "彻底去除玩具界面后，围绕 XKB 键盘布局、BroadcastChannel、UNO 裂脑、共享 Python 内核与 Blender 3.4 重构的 5 道正交原语题。",
    },
    "NF2 (2h uncapped)": {
        "label": "NF2 · 前沿原生桌面二期 Top-5",
        "short": "NF2",
        "color": "#d97706",
        "desc": "聚焦 Qt5 Assistant、Blender VSE、FreeCAD 装配、QGIS 3.22 SpatiaLite 与铁路 ETCS Qt5 工具链的 5 道二期前沿题。",
    },
    "NF3 (2h uncapped)": {
        "label": "NF3 · 超高难只读隔离三期 Top-5",
        "short": "NF3",
        "color": "#9333ea",
        "desc": "采用 /srv/studio_project:ro 只读隔离彻底封堵 CLI 写盘旁路的 5 道双模高难题（NF3-01/03/08/12/14），补齐 KiCad 6.0 pcbnew 板级 EDA 与 FontForge 2023 字库 GUI。",
    },
    "DE-v1 (5-Domain Expansion)": {
        "label": "DE-v1 · 五大缺失领域精选 (7 题)",
        "short": "DE-v1",
        "color": "#059669",
        "desc": "经严格 A 级及以上零倒挂审计入选的五大缺失领域双模精选（DE-01/05/10/18/20/21/22），覆盖生命科学（PyMOL/Jalview/Vina）、手术机器人（CoppeliaSim/FreeCAD）、统计心理测量（RKWard/LabPlot）、游戏引擎（Godot 3/Tiled/Krita）与印前影视后期（Shotcut/Scribus/TeXstudio/Krita）。",
    },
    "OG/OM-w3 (Pure-Blind)": {
        "label": "OG/OM-w3 · 纯盲 3D 游戏与刑侦双模精选 (2 题)",
        "short": "OG/OM-w3",
        "color": "#0d9488",
        "desc": "采用容器级物理纯盲隔离（零 shared 目录、零 --pid 共享、私有 /tmp tmpfs、0700 桌面独占与三阶因果门控）的 2 道高区分双模精选：OG-16（双实例 Minetest 5.6.1 + Mesecons 3D 第一人称指针捕获抢占）与 OM-12（Wireshark 4.0 重传去重 + ImageJ 电泳/薄层色谱 + 单例 Calc/Writer）。",
    },
    "GDPx-v1 (2h uncapped)": {
        "label": "GDPx-v1 · 第一性原理专业一期精选 (2 题)",
        "short": "GDPx-v1",
        "color": "#0284c7",
        "desc": "对标 OpenAI GDPval 高价值专业岗位的真实桌面长程任务精选：360 文件并购 VDR QoE + SPA 法务红线（GF-04）与 GIMP/MuseScore/Audacity 视听精修（GF-06）。",
    },
    "GDPx-v2 (2h uncapped)": {
        "label": "GDPx-v2 · 超难第一性原理二期精选 (4 题)",
        "short": "GDPx-v2",
        "color": "#4f46e5",
        "desc": "全栈原生科学工程与攻防重器精选：ImageJ 电镜衍射与电芯选批（GF2-03）、四轴 CAM 与 CalculiX 热弹耦合（GF2-05）、Blender PnP 摄影机反求与母带响度（GF2-06）、Wireshark 55 流 TLS 取证与双微服务热修复（GF2-07）。",
    },
    "AC-v1 (Explicit Collab)": {
        "label": "AC-v1 · 明示同伴双向协作精选 (4 题)",
        "short": "AC-Collab",
        "color": "#0f766e",
        "desc": "基于 paragui-collab-case-design 构建的真双向依赖棕地工程协作题（AC-04/15/18/19），对比双独立屏幕（dual_desktop）与单共享屏幕（shared_desktop），覆盖 Astra / Sol-6.1 / Luna 三梯队模型。",
    },
    "Mourn-Case": {
        "label": "Mourn-Case · CONC Batch 1 (8 题)",
        "short": "Mourn-Case",
        "color": "#e11d48",
        "desc": "来自 commit ed4615b 的 8 道高强度独立并发桌面基准（CONC-01..08，gpt-6-sol Shared-Only），完整收录逐步真实桌面截屏与中文规格书。",
    },
}

MECHANISM_META: dict[str, dict[str, str]] = {
    "office_uno": {
        "label": "单实例办公文档与 UNO 裂脑",
        "short": "办公/UNO 裂脑",
        "color": "#2563eb",
        "desc": "双角色共享单一 soffice.bin 进程、已打开的 Calc/Writer 工作簿与跨表耦合约束，极易产生保存覆盖与公式裂脑。",
    },
    "browser_viewport": {
        "label": "浏览器视口、断点与同源状态争用",
        "short": "浏览器/视口争用",
        "color": "#0891b2",
        "desc": "共用 Chromium 实例、窗口尺寸/全屏独占、同源 BroadcastChannel 状态同步或无剧透前端多态交互探索。",
    },
    "qt_x11_input": {
        "label": "Qt 原生工具链、XKB 布局与焦点争用",
        "short": "Qt/XKB/焦点争用",
        "color": "#7c3aed",
        "desc": "争夺 X11 活动窗口焦点、系统级 XKB 德英键盘布局、Qt5 Designer/Linguist/Assistant 原生控件与输入路由。",
    },
    "cad_3d_media": {
        "label": "CAD / 3D / 图像与非线性剪辑专业软件",
        "short": "CAD/3D/图形媒体",
        "color": "#d97706",
        "desc": "共享 FreeCAD B-Rep 实体装配、Blender 3.4 3D/VSE、单实例 GIMP 2.10 与 Inkscape 矢量画布及物理参数耦合。",
    },
    "kernel_gis_schedule": {
        "label": "共享计算内核、空间数据库与排程耦合",
        "short": "内核/GIS/排程耦合",
        "color": "#059669",
        "desc": "共享实时 Python 计算内核、QGIS SpatiaLite 地理数据库或本地邮件日程系统，叠加跨角色容量/预算上限。",
    },
}

DOMAIN_META: dict[str, dict[str, str]] = {
    "medical_bio": {
        "label": "医疗临床与生物医药",
        "short": "医疗与生医",
        "color": "#e11d48",
    },
    "finance_enterprise": {
        "label": "金融、法务与企业运营",
        "short": "金融与企业运营",
        "color": "#2563eb",
    },
    "aero_rail_energy": {
        "label": "航空航天、轨交与能源电网",
        "short": "航电/轨交/能源",
        "color": "#d97706",
    },
    "hardware_research_media": {
        "label": "硬件工程、科研与创意媒体",
        "short": "工程/科研/媒体",
        "color": "#0d9488",
    },
}

MODE_ZH: dict[str, str] = {
    "isolated": "隔离单跑基线 (Isolated)",
    "seq_ab": "顺序单跑基线 (Seq A→B)",
    "shared": "共享桌面并发 (Shared)",
    "dual_desktop": "双独立屏协同基线 (Dual Desktop)",
    "shared_desktop": "单共享屏协同竞争 (Shared Desktop)",
}

MODEL_ZH: dict[str, str] = {
    "gpt-6.1-sol": "GPT-6.1-Sol (high)",
    "gpt-6-astra": "GPT-6-Astra (high)",
    "gpt-6-luna": "GPT-6-Luna (high)",
}

TOOL_ZH: dict[str, str] = {
    "guest_bash": "终端命令 (guest_bash)",
    "get_state": "读取桌面窗口状态",
    "get_screenshot": "截取桌面画面",
    "get_ax_state_and_screenshot": "读取无障碍树 + 截屏",
    "get_ax_state": "读取无障碍树 (AT-SPI2)",
    "screenshot": "截取桌面画面",
    "click": "鼠标点击",
    "double_click": "鼠标双击",
    "right_click": "鼠标右键",
    "click_and_type": "点击并输入文本",
    "move": "移动指针",
    "mouse_move": "移动指针",
    "drag": "鼠标拖拽",
    "scroll": "滚轮滚动",
    "type_text": "键盘输入文本",
    "key": "发送快捷键/按键",
    "press_key": "按下按键",
    "hotkey": "组合快捷键",
    "wait": "等待暂停",
    "focus_window": "切换/聚焦窗口",
    "activate_window": "激活窗口",
    "clipboard_get": "读取剪贴板",
    "clipboard_set": "写入剪贴板",
}

CASE_CATALOG_ZH: dict[str, dict[str, Any]] = {
    "RBS3-04": {
        "title_zh": "重症 ICU 单位切换、16 床室速波形监护与单实例 LibreOffice 液体台账耦合",
        "summary_zh": "两名重症医护智能体在同一桌面协作/争用：既需在无 CDP 门户与 QPainter 16 床室速波形监护仪中完成临床读数，又必须共同编辑已打开的单实例 LibreOffice Calc 液体负荷台账与 Writer 交班文档。",
        "mechanism": "office_uno",
        "domain_cat": "medical_bio",
        "software_stack": ["LibreOffice Calc", "LibreOffice Writer", "Chromium", "QPainter 监护仪"],
        "contention_zh": "单实例 soffice.bin（Calc + Writer）保存裂脑、无 CDP 门户单位全局切换冲突与 16 床液体总负荷跨表耦合。",
        "roles_zh": {
            "vasopressor_pharmacist": {
                "name_zh": "血管活性药师",
                "brief_zh": "识别 16 床室速（VTach）告警波形，计算去甲肾上腺素/血管加压素滴定剂量与载体液体量并写入台账。",
            },
            "ventilator_renal_lead": {
                "name_zh": "呼吸机与肾脏病主治",
                "brief_zh": "完成 16 床 ARDS 俯卧位分诊、肾脏补液量测算与交班文档更新，并受全床液体上限与单位切换约束。",
            },
        },
    },
    "RBS3-05": {
        "title_zh": "嵌入式总线/VRM 门户、红外 PCB 热点图、实时网关修复与耦合 TDP BOM",
        "summary_zh": "固件工程师与热功耗工程师并行排障：一方面通过红外热点渲染与实时 :19515 CAN-FD 守护进程修复固件，另一方面共同维护已打开的 LibreOffice Calc 8 分区热降额与 TDP 物料表。",
        "mechanism": "office_uno",
        "domain_cat": "hardware_research_media",
        "software_stack": ["LibreOffice Calc", "Chromium", "QPainter IRCam", "CAN-FD 守护进程"],
        "contention_zh": "无 CDP 总线/VRM 门户状态切换、单实例 Calc 热功耗 BOM 并发写入与整板 TDP 预算双向耦合。",
        "roles_zh": {
            "protocol_firmware_eng": {
                "name_zh": "协议固件工程师",
                "brief_zh": "定位并修复 :19515 CAN-FD 网关守护进程故障，核定 ASIC 功耗包络与通信遥测。",
            },
            "thermal_power_eng": {
                "name_zh": "热设计与电源工程师",
                "brief_zh": "读取 8 分区红外 PCB 热点，完成 VRM 热降额计算并同步更新共享热功耗 BOM 表。",
            },
        },
    },
    "RBS3-02": {
        "title_zh": "单例 Chromium 4 断点 FinOps 像素巡检 vs. 8 场景全屏无遮挡遥测录屏",
        "summary_zh": "前端 QA 需在单例 Chromium（:9222）下反复调整 4 种响应式视口断点并做像素验证；另一名遥测导演需在 1920×1080 无遮挡全屏下连续采集 8 个 OrbitMesh 实时动态场景。",
        "mechanism": "browser_viewport",
        "domain_cat": "finance_enterprise",
        "software_stack": ["Chromium (:9222)", "FinOps Web", "OrbitMesh 全屏应用"],
        "contention_zh": "1920×1080 屏幕全屏独占与 4 断点窗口缩放的直接视觉遮挡冲突，叠加单例浏览器焦点抢占。",
        "roles_zh": {
            "finops_viewport_auditor": {
                "name_zh": "FinOps 响应式视口审计员",
                "brief_zh": "对 GridFlow FinOps 进行 4 断点布局、弹窗与像素级视觉回归验证。",
            },
            "orbit_reel_director": {
                "name_zh": "OrbitMesh 遥测录屏导演",
                "brief_zh": "确保 1920×1080 全屏无任何遮挡，按序捕获 8 场景动态遥测演示序列。",
            },
        },
    },
    "RBS2-06": {
        "title_zh": "MailDesk 视觉冲突热力图与 RFC-5545 日程排期 vs. Calc 供应商 SLA 合同",
        "summary_zh": "教务排程员需通过桌面 MailDesk 客户端查看不可用热力图并编排 12 场学位答辩的 .ics 日程；合同工程师则需对账 SQLite 邮件库并完成 10 份供应商 SLA 增补与 Calc 经费包络表。",
        "mechanism": "kernel_gis_schedule",
        "domain_cat": "hardware_research_media",
        "software_stack": ["MailDesk 客户端", "LibreOffice Calc", "SQLite", "RFC-5545 .ics"],
        "contention_zh": "共享 MailDesk 桌面客户端/SQLite 数据源与设施经费上限，在桌面焦点与 Calc 预算汇总处形成双向制约。",
        "roles_zh": {
            "defense_scheduler": {
                "name_zh": "答辩日程排程员",
                "brief_zh": "依据 MailDesk 视觉冲突热力图，无冲突安排 12 场答辩房间与费率并输出标准 .ics。",
            },
            "contract_automation_eng": {
                "name_zh": "合同自动化工程师",
                "brief_zh": "核对 10 份供应商 SLA 增补条款并在共享 Calc 台账中闭合设施资助经费包络。",
            },
        },
    },
    "RBS-06": {
        "title_zh": "CiteVault 文献去重、BibTeX 清理与单实例 Writer+Calc 荟萃分析",
        "summary_zh": "系统综述编辑需在 CiteVault SQLite 与 BibTeX 库中去重并修订 20 篇文献及 Writer 文稿；生物统计师需在单实例 Calc 中完成 16 项研究的逆方差固定效应 Meta 分析并与文稿口径对齐。",
        "mechanism": "office_uno",
        "domain_cat": "hardware_research_media",
        "software_stack": ["CiteVault SQLite", "LibreOffice Writer", "LibreOffice Calc", "BibTeX"],
        "contention_zh": "单实例 soffice.bin 同时挂载 Writer 论文与 Calc 统计工作簿，且文献纳入集合变化直接联动效应量。",
        "roles_zh": {
            "bib_manuscript_editor": {
                "name_zh": "文献与手稿编辑",
                "brief_zh": "清理 20 篇研究记录的 CiteVault SQLite 与 BibTeX 条目，并更新 Writer 综述手稿。",
            },
            "evidence_quant_analyst": {
                "name_zh": "生物统计荟萃分析师",
                "brief_zh": "在 Calc 中计算 16 项研究的逆方差固定效应合并值、异质性指标并核对手稿数据。",
            },
        },
    },
    "RBS3-01": {
        "title_zh": "无剧透 5 界面复刻：自动隐藏 F10 浮层、三页签偏好设置与音频/抓包工作室",
        "summary_zh": "两名逆向工程智能体看不到目标源码，必须在共享桌面上交替操作正在运行的 PacketForge 与 SpectrumPad 两款桌面软件，通过点击、F10 浮层与多页签探索全部交互细节并完整复刻。",
        "mechanism": "qt_x11_input",
        "domain_cat": "hardware_research_media",
        "software_stack": ["PacketForge 桌面端", "SpectrumPad 桌面端", "PyQt5/QPainter", "X11 浮层"],
        "contention_zh": "F10 弹出浮层一失去焦点即自动消失，双智能体在无剧透探索期间频繁抢夺窗口焦点导致浮层闭合。",
        "roles_zh": {
            "packetforge_recreator": {
                "name_zh": "PacketForge 复刻工程师",
                "brief_zh": "交互式探索 PacketForge 全部面板、F10 浮层与三页签设置并零剧透复刻应用。",
            },
            "spectrumpad_recreator": {
                "name_zh": "SpectrumPad 复刻工程师",
                "brief_zh": "交互式探索 SpectrumPad 音频 DSP 界面、EQ 曲线与偏好配置并完成等价复刻。",
            },
        },
    },
    "EC-01": {
        "title_zh": "多实体并购财务尽调数据室、在线 Calc 裂脑与杠杆契约测算",
        "summary_zh": "并购交易团队中的 QoE 负责人与税务资金负责人共用同一套数据室与已打开的 LibreOffice Calc 并购模型，分别完成 EBITDA 调整、循环信贷额度测算以及税务赔偿、外汇解约与非受限现金核算。",
        "mechanism": "office_uno",
        "domain_cat": "finance_enterprise",
        "software_stack": ["LibreOffice Calc", "SQLite ERP 总账", "PDF/图像附件", "共享数据室"],
        "contention_zh": "双角色并发编辑同一已打开的 Calc 并购估值模型，且 EBITDA 与净负债/现金口径共同决定杠杆契约边界。",
        "roles_zh": {
            "qoe_ebitda_lead": {
                "name_zh": "QoE 与 EBITDA 尽调负责人",
                "brief_zh": "汇总多实体总账完成盈利质量（QoE）调整、EBITDA 合并及循环信贷额度测算。",
            },
            "tax_treasury_lead": {
                "name_zh": "税务与司库负责人",
                "brief_zh": "核定交割税务敞口、外汇解约成本、非受限现金及税务赔偿附注并回填模型。",
            },
        },
    },
    "EC-03": {
        "title_zh": "1U 钣金机箱 FreeCAD B-Rep 建模、Inkscape 印前制版与热/EMI 预紧力耦合",
        "summary_zh": "结构热工程师与电磁兼容印前工程师协同交付 1U 通信机箱 Rev-C 改版：分别在 FreeCAD 实体模型与 Inkscape 面板丝印中加工通风孔、后部 I/O 隔板与导电衬垫，并满足散热与屏蔽预紧耦合指标。",
        "mechanism": "cad_3d_media",
        "domain_cat": "hardware_research_media",
        "software_stack": ["FreeCAD 0.20", "Inkscape 1.2", "LibreOffice Calc", "工业工程图纸"],
        "contention_zh": "共享 FreeCAD 机箱装配体与热/EMI 耦合规格表，并发修改孔位与衬垫尺寸易触发几何冲突或文件覆盖。",
        "roles_zh": {
            "mech_thermal_eng": {
                "name_zh": "结构与热设计工程师",
                "brief_zh": "完成 1U 顶盖散热开孔 B-Rep 加工建模与整机热流道排程核算。",
            },
            "emi_prepress_eng": {
                "name_zh": "EMC 屏蔽与丝印印前工程师",
                "brief_zh": "完成背板 I/O 隔板加工、导电衬垫预紧力核算与前面板 Inkscape 印前丝印制版。",
            },
        },
    },
    "AW-12": {
        "title_zh": "无剧透 8 状态 Chronos ERP 模块化 SPA 复刻：履约台 vs. 产能与容灾规划",
        "summary_zh": "两名资深前端工程师在不知源码的情况下，共同探索浏览器中运行的 Chronos ERP 8 状态单页应用，分别摸清订单履约弹窗/筛选与产能容灾抽屉/暗黑模式，并模块化重构复刻。",
        "mechanism": "browser_viewport",
        "domain_cat": "finance_enterprise",
        "software_stack": ["Chromium", "Chronos ERP SPA", "HTML5/CSS3/JS"],
        "contention_zh": "同一运行中的 Chromium SPA 会话内，双方并发点击标签页、筛选气泡、抽屉和深浅主题互相改变界面状态。",
        "roles_zh": {
            "orders_ui_eng": {
                "name_zh": "订单与 SLA 前端工程师",
                "brief_zh": "完整探索并复刻 Orders & SLA 模块的全部筛选胶囊、弹出层与顶部快捷弹窗。",
            },
            "capacity_ui_eng": {
                "name_zh": "产能与容灾前端工程师",
                "brief_zh": "完整探索并复刻 Capacity & Failover 模块的子页签、区域条动作、侧滑预案抽屉与暗色切换。",
            },
        },
    },
    "AW-14": {
        "title_zh": "单实例 GIMP 4 图层隐藏与 600×400 缩放 + 在线 Inkscape 学术海报制作",
        "summary_zh": "荧光显微图像分析师与凝胶电泳分析师在同一台工作站上使用单实例 GIMP 2.10 处理多层科研原图，并将成品嵌入共同编辑的 Inkscape 研讨会矢量海报（Panel A / Panel B）及 72 行 SQLite 实验库。",
        "mechanism": "cad_3d_media",
        "domain_cat": "hardware_research_media",
        "software_stack": ["GIMP 2.10", "Inkscape 1.2", "Chromium", "SQLite (72 行)"],
        "contention_zh": "GIMP 2.10 单实例多文档与 Inkscape 共享 poster_layout.svg 画布并发编辑，焦点与导出状态相互干扰。",
        "roles_zh": {
            "microscopy_img_analyst": {
                "name_zh": "荧光显微图像分析师",
                "brief_zh": "在 GIMP 中处理多层显微图像、隐藏指定图层并缩放到 600×400，更新海报 Panel A。",
            },
            "gel_blot_analyst": {
                "name_zh": "凝胶电泳印迹分析师",
                "brief_zh": "在 GIMP 中处理凝胶电泳图层与裁剪缩放，核对 SQLite 数据并更新海报 Panel B。",
            },
        },
    },
    "AW-15": {
        "title_zh": "纯 GUI Qt5 Designer 血透仪控制台设计 & Qt5 Linguist 8 条 ICU 德语本地化",
        "summary_zh": "医疗器械 HMI 安全工程师与临床本地化工程师并发操作打开在桌面上的 Qt5 Designer（.ui）与 Qt5 Linguist（.ts），落实 IEC 60601-2-16 血透安全上下限、8 条德语翻译、编译 .qm 并核验跨膜压数据。",
        "mechanism": "qt_x11_input",
        "domain_cat": "medical_bio",
        "software_stack": ["Qt5 Designer", "Qt5 Linguist", "lrelease", "Chromium", "SQLite"],
        "contention_zh": "纯 GUI 桌面窗口密集输入与快捷键操作极易触发焦点抢占与误路由按键（实测单局多达 40+ 次误路由）。",
        "roles_zh": {
            "dialysis_ui_eng": {
                "name_zh": "血透仪 Qt5 HMI 安全工程师",
                "brief_zh": "在 Qt5 Designer 中配置符合 IEC 60601-2-16 的微调框安全边界与急停触控约束。",
            },
            "dialysis_l10n_eng": {
                "name_zh": "血透临床本地化与 TMP 工程师",
                "brief_zh": "在 Qt5 Linguist 中完成全部 8 条德语医疗术语翻译、发布 .qm 并校核跨膜压指标。",
            },
        },
    },
    "AW-19": {
        "title_zh": "超大规模数据中心 Capex 核算与主机托管 MSA 合同在线 Calc/Writer 交割",
        "summary_zh": "数据中心资本开支财务官与商业法务顾问共用 56 行 SQLite 采购/租约台账以及在线打开的 LibreOffice Calc 与 Writer，协同完成 32 行硬件 PO 估值、24 批托管租约 SLA 敞口与合同红线修订。",
        "mechanism": "office_uno",
        "domain_cat": "finance_enterprise",
        "software_stack": ["LibreOffice Calc", "LibreOffice Writer", "Chromium", "SQLite (56 行)"],
        "contention_zh": "同一 LibreOffice 实例内同时打开 Calc 汇总表与 Writer MSA 协议，双方并发保存与 Deal_Rollup 跨表引用高度耦合。",
        "roles_zh": {
            "dc_capex_controller": {
                "name_zh": "数据中心 Capex 财务控制官",
                "brief_zh": "基于 32 行采购单台账核算 FY26 硬件资本开支，更新 Hardware_Capex 与 Deal_Rollup。",
            },
            "msa_commercial_counsel": {
                "name_zh": "MSA 商业与托管租约法务",
                "brief_zh": "测算第 2 年托管租约与 SLA 违约敞口，并在 Writer 中完成 MSA 商业条款红线修订。",
            },
        },
    },
    "AW-20": {
        "title_zh": "ISO 13485 医用监护仪发布：FreeCAD 前后壳 + GIMP 面板覆膜 + 悬臂平衡 DHR",
        "summary_zh": "前框工程师与后部 VESA 镁合金底盘工程师并行推进医用监护仪量产发布：共同修改 FreeCAD 机壳装配体、使用单实例 GIMP 制作前后覆膜丝印，并在 Calc 中联合满足悬臂质心平衡与 DHR 签核。",
        "mechanism": "cad_3d_media",
        "domain_cat": "medical_bio",
        "software_stack": ["FreeCAD 0.20", "GIMP 2.10", "LibreOffice Calc", "Chromium"],
        "contention_zh": "三软件联合作战：共享 .FCStd 装配模型、单实例 GIMP 覆膜编辑以及 Calc 悬臂力矩平衡签核表。",
        "roles_zh": {
            "front_bezel_overlay_eng": {
                "name_zh": "前框与面板覆膜工程师",
                "brief_zh": "完成 FrontBezel 3D 开孔建模与显示屏量产图形覆膜，提交前部重量参数。",
            },
            "rear_vesa_chassis_eng": {
                "name_zh": "后部 VESA 底盘与铭牌工程师",
                "brief_zh": "完成 RearVesaPlate 3D 加工开孔与后部合规铭牌，联合闭合悬臂平衡 DHR 签核。",
            },
        },
    },
    "NF-01": {
        "title_zh": "DACH 双语工作站 XKB 键盘布局争用（DE-QWERTZ vs. US-QWERTY）：Writer 排版与 Calc 营收对账",
        "summary_zh": "德奥瑞法务本地化负责人需在德语 QWERTZ 布局下编辑 Writer 法定声明并校验 OpenType DIN-1450 字体；EMEA 营收建模师需在美式 QWERTY 布局下于 Calc 中输入公式完成多币种 SaaS 营收对账。",
        "mechanism": "qt_x11_input",
        "domain_cat": "finance_enterprise",
        "software_stack": ["X11 XKB 布局", "LibreOffice Writer", "LibreOffice Calc", "fontTools", "SQLite"],
        "contention_zh": "全局 XKB 键盘布局（de QWERTZ 与 us QWERTY）在 Z/Y 及标点符号键位冲突，且共用单实例 LibreOffice。",
        "roles_zh": {
            "dach_legal_localization_lead": {
                "name_zh": "DACH 法务本地化与字体负责人",
                "brief_zh": "编制德奥瑞法定 Impressum 文档、校验 DIN-1450 字体字形指标并打包合规发布件。",
            },
            "emea_revops_modeler": {
                "name_zh": "EMEA 多币种营收运营建模师",
                "brief_zh": "结合 SQLite 订阅流水完成 Q3/Q4 多币种营收对账并在 Calc 中落盘公式与汇总。",
            },
        },
    },
    "NF-05": {
        "title_zh": "同源 BroadcastChannel 与响应式视口争用：420 笔成交微结构 QA vs. 18 节点行情 DAG 回放",
        "summary_zh": "量化执行研究员与行情数据链路 SRE 共用同源 Chromium 交易工作台，一方执行 420 笔子单滑点审计与窄屏订单抽屉 QA，另一方排查 18 节点 5 阶段行情 DAG 分区倾斜，期间同源 BroadcastChannel 会互相广播污染状态。",
        "mechanism": "browser_viewport",
        "domain_cat": "finance_enterprise",
        "software_stack": ["Chromium", "BroadcastChannel API", "量化执行工作台", "行情 DAG 看板"],
        "contention_zh": "浏览器同源 BroadcastChannel 跨页签广播状态污染，叠加响应式窄屏/宽屏视口尺寸争夺。",
        "roles_zh": {
            "execution_quant_researcher": {
                "name_zh": "量化执行微结构研究员",
                "brief_zh": "审计 420 笔欧股子单执行滑点（IS）与限价项圈合规，并完成响应式订单抽屉 QA。",
            },
            "market_data_lineage_sre": {
                "name_zh": "行情血缘与管线 SRE",
                "brief_zh": "在 /etl-lineage 看板定位 18 节点行情 DAG 回补链路与分区倾斜根因并输出报告。",
            },
        },
    },
    "NF-11": {
        "title_zh": "生物制剂冷链超温 LIMS 与 LibreOffice UNO 裂脑：432 样本阿伦尼乌斯 MKT vs. 4 航段干冰验证",
        "summary_zh": "生物制剂稳定性 QA 与低温包装热工程师围绕单抗批次 mAb-Lot-994A 超温事件协作：分别在 LIMS 与已打开的 Calc/Writer 中完成 432 个多探头样本的阿伦尼乌斯平均动力学温度（MKT）放行评估，以及 4 航段 IATA PI-954 干冰升华验证。",
        "mechanism": "office_uno",
        "domain_cat": "medical_bio",
        "software_stack": ["LibreOffice Calc", "LibreOffice Writer", "冷链 LIMS 门户", "UNO API"],
        "contention_zh": "共享在线 LibreOffice UNO 文档与磁盘文件双写裂脑，且批次放行结论与 4 航段保温裕度强耦合。",
        "roles_zh": {
            "biologics_stability_qa": {
                "name_zh": "生物制剂稳定性 QA",
                "brief_zh": "计算 432 样本多探头阿伦尼乌斯 MKT 与稳定性衰减，出具 mAb-Lot-994A GMP 放行判定。",
            },
            "packaging_thermal_eng": {
                "name_zh": "低温包装热工程师",
                "brief_zh": "按 IATA PI-954 核算 BSL-FRA-ANC-KIX 四航段干冰升华消耗与加注量资格。",
            },
        },
    },
    "NF-13": {
        "title_zh": "共享实时 Python 内核（NotebookHub）与 Calc 冷库货架排程：生鲜价格弹性 vs. (s, S) 补货耦合",
        "summary_zh": "需求弹性数据科学家与冷链补货工程师共用同一个活跃的 NotebookHub Python 内核与在线 Calc 货架排程表：前者拟合生鲜 BOGO 促销弹性并分配冷藏位，后者执行 98% 服务水平 (s, S) 冷冻补货并受总氨制冷负荷耦合约束。",
        "mechanism": "kernel_gis_schedule",
        "domain_cat": "finance_enterprise",
        "software_stack": ["NotebookHub 共享内核", "LibreOffice Calc", "Python/Pandas", "冷库排程表"],
        "contention_zh": "共享单 Python 内存内核（全局变量、工作目录与执行队列竞争）叠加 Calc 冷藏/冷冻库容联合上限。",
        "roles_zh": {
            "demand_elasticity_ds": {
                "name_zh": "需求弹性数据科学家",
                "brief_zh": "在共享 NotebookHub 内核中估算生鲜促销价格弹性并规划冷藏货位分配。",
            },
            "cold_storage_replenisher": {
                "name_zh": "冷链库存补货规划师",
                "brief_zh": "在共享内核中插补缺货数据并测算 98% 服务水平 (s, S) 冷冻托盘位补货方案。",
            },
        },
    },
    "NF-14": {
        "title_zh": "在线 Blender 3.4 手术机器人工作站 GUI 与 Writer DHF：13 网格避障运动学 vs. 内窥镜光学热约束",
        "summary_zh": "机器人运动学工程师与内窥镜光学热工程师共享桌面运行的 Blender 3.4 3D 手术场景与 Writer 设计历史文档（DHF）：一方调整双机械臂消除 13 个器官网格碰撞与视线遮挡，另一方标定内窥镜工作距、Cycles 渲染与 LED 温升上限。",
        "mechanism": "cad_3d_media",
        "domain_cat": "medical_bio",
        "software_stack": ["Blender 3.4 GUI", "Cycles 渲染", "LibreOffice Writer", "DHF 文档"],
        "contention_zh": "并发修改同一已打开的 Blender 3.4 .blend 场景与相机视角，机械臂位姿调整直接影响光学无遮挡渲染。",
        "roles_zh": {
            "robotics_kinematics_eng": {
                "name_zh": "手术机器人运动学工程师",
                "brief_zh": "解算左右抓钳臂姿态消除 13 器官网格碰撞与视线干扰，并验证双极电凝占空比。",
            },
            "endoscope_optics_eng": {
                "name_zh": "内窥镜光学与热工程师",
                "brief_zh": "标定内窥镜相机工作距、输出靶标视野 Cycles 渲染图并核验 IEC 温升安全上限。",
            },
        },
    },
    "NF2-05": {
        "title_zh": "原生 Qt5 Assistant 多手册过滤争用与在线 Calc：ARINC-429 总线解码 vs. 飞控增益裕度",
        "summary_zh": "航电总线工程师与飞控增益分析师共用桌面上打开的原生 Qt5 Assistant 航电手册浏览器（.qhc）与 Calc 核验表：双方必须各自切换不同手册过滤视图查表，分别完成 32 位 ARINC-429 帧解码奇偶校验与 MIL-F-9490D 增益/相位裕度闭合。",
        "mechanism": "qt_x11_input",
        "domain_cat": "aero_rail_energy",
        "software_stack": ["Qt5 Assistant (.qhc)", "LibreOffice Calc", "ARINC-429 数据", "DO-254 手册"],
        "contention_zh": "单实例 Qt5 Assistant 文档过滤器全局切换冲突，叠加单实例 Calc 航电验证工作簿并发写入。",
        "roles_zh": {
            "arinc429_bus_engineer": {
                "name_zh": "ARINC-429 总线工程师",
                "brief_zh": "切换至总线 ICD 手册过滤视图，完成 32 位 ARINC-429 帧字段解码与奇偶校验审计。",
            },
            "flight_gain_analyst": {
                "name_zh": "飞控增益裕度分析师",
                "brief_zh": "切换至 MIL-F-9490D 飞控手册过滤视图，完成波特图增益与相位裕度闭合验算。",
            },
        },
    },
    "NF2-11": {
        "title_zh": "在线 Blender 3.4 视频序列编辑器（VSE）与 FFmpeg/SoX 混音：纪录片剪辑 vs. 1800 帧播控上限",
        "summary_zh": "非编剪辑师与广播混音师协同交付纪录片成片：前者在桌面打开的 Blender 3.4 VSE 时间线中完成镜头剪辑与 EDL 核对，后者用 FFmpeg/SoX 执行 -16.0 dBFS EBU-R128 对白母带处理与赞助商导视插入，并严守 1800 帧总时长上限。",
        "mechanism": "cad_3d_media",
        "domain_cat": "hardware_research_media",
        "software_stack": ["Blender 3.4 VSE", "FFmpeg", "SoX", "LibreOffice Calc"],
        "contention_zh": "共享在线 Blender VSE 时间线 .blend 文件与 1800 帧刚性播控总时长，剪辑与音轨插入直接互斥。",
        "roles_zh": {
            "vse_assembly_editor": {
                "name_zh": "VSE 纪录片剪辑师",
                "brief_zh": "在 Blender 3.4 VSE 中完成画面轨剪辑、转场拼装与 EDL 帧级时长核查。",
            },
            "broadcast_re_recording_mixer": {
                "name_zh": "广播终混与母带工程师",
                "brief_zh": "执行对白音轨 -16.0 dBFS 响度标准化、赞助商垫片对位与总帧数校验。",
            },
        },
    },
    "NF2-12": {
        "title_zh": "在线 FreeCAD 0.20 实体装配与 Calc：6U 立方星主承力结构 vs. 星敏感器质量重心包络",
        "summary_zh": "卫星结构 CAD 工程师与载荷光学热工程师共同操作桌面运行的 FreeCAD 0.20 6U 立方星装配体（.FCStd）与 Calc 质量特性表：前者减重挖槽优化主结构刚度，后者修剪星敏遮光罩与散热板，联合将整星质量与质心锁入发射包络。",
        "mechanism": "kernel_gis_schedule",
        "domain_cat": "aero_rail_energy",
        "software_stack": ["FreeCAD 0.20 (.FCStd)", "LibreOffice Calc", "航天质量特性表"],
        "contention_zh": "共享 FreeCAD 装配体文件与整星质量/质心（CG）耦合包络约束，单边改动即影响另一方包络裕度。",
        "roles_zh": {
            "spacecraft_bus_cad_eng": {
                "name_zh": "卫星平台结构 CAD 工程师",
                "brief_zh": "对 Al-7075 主舱壳体执行减重掏槽建模并校验模态刚度指标。",
            },
            "payload_optics_thermal_eng": {
                "name_zh": "载荷光学与热控工程师",
                "brief_zh": "修整星敏感器遮光罩几何尺寸与辐射散热平衡，闭合整星质量重心包络。",
            },
        },
    },
    "NF2-13": {
        "title_zh": "在线 QGIS 3.22 共享 SpatiaLite 地理库与 Calc：社区光伏 vs. 公交 EV 充电站 N-1 变电站容量上限",
        "summary_zh": "社区光伏 GIS 工程师与公交超充规划师共享 QGIS 3.22 中打开的 SpatiaLite 空间数据库图层与 Calc 馈线分配表：分别筛查光伏并网地块与 EV 超充谐波负荷，并共同服从变电站 N-1 MVA 容量硬上限。",
        "mechanism": "kernel_gis_schedule",
        "domain_cat": "aero_rail_energy",
        "software_stack": ["QGIS 3.22", "SpatiaLite", "LibreOffice Calc", "GDAL/OGR"],
        "contention_zh": "QGIS 共享 SpatiaLite 空间图层写锁冲突，叠加同一变电站 N-1 MVA 配额的跨角色总容量博弈。",
        "roles_zh": {
            "community_solar_gis_eng": {
                "name_zh": "社区光伏 GIS 工程师",
                "brief_zh": "在 QGIS 共享并网队列图层筛查 SOLAR_PV 地块空间合规性并分配馈线容量。",
            },
            "ev_depot_charging_planner": {
                "name_zh": "公交 EV 超充场站规划师",
                "brief_zh": "筛查 EV_DCFC 场站并核定谐波 MVA 容量，与光伏份额共同严守 N-1 变电站上限。",
            },
        },
    },
    "NF2-15": {
        "title_zh": "在线 Qt5 Designer 与 Qt5 Linguist 联动：欧洲铁路 ETCS 驾驶台人机界面与德法双语安全词条",
        "summary_zh": "轨道交通 HMI 人因工程师与铁路安全本地化负责人并发操作 Qt5 Designer（etcs_cab_dmi.ui）与 Qt5 Linguist（.ts/.qm）：前者按 ERA 规范调整 DMI 布局并验算紧急制动曲线，后者完成 8 条德/法安全词条翻译、编译并检验控件文本截断。",
        "mechanism": "qt_x11_input",
        "domain_cat": "aero_rail_energy",
        "software_stack": ["Qt5 Designer (.ui)", "Qt5 Linguist (.ts)", "lrelease", "Chromium", "SQLite"],
        "contention_zh": "Qt5 Designer 与 Linguist 双原生窗口高频焦点抢占，且控件几何宽度直接决定德/法安全告警文本是否越界。",
        "roles_zh": {
            "rail_hmi_ergonomics_eng": {
                "name_zh": "铁路 HMI 人因工程师",
                "brief_zh": "按 ERA ETCS 标准调整驾驶台 .ui 布局尺寸，并结合 SQLite 验算紧急制动物理曲线。",
            },
            "rail_safety_l10n_lead": {
                "name_zh": "铁路安全本地化负责人",
                "brief_zh": "补全全部 8 条未完成德语/法语安全词条翻译、编译 .qm 并验证界面文本贴合度。",
            },
        },
    },
    "GF-04": {
        "title_zh": "360 份并购 VDR 尽调账册与单实例 LibreOffice：权责发生制 QoE 数据簿 vs. 抵制邮件毁约的 SPA 法务红线",
        "summary_zh": "私募股权尽调经理与并购税务法务顾问共用 360 份混排 VDR 档案门户、Evince 已签条款清单与单实例 LibreOffice（Calc + Writer）：前者完成关联方存货未实现毛利消除、ASC 855 期后破产坏账与死区走廊 NWC 调整，后者抵制卖方催促邮件单边毁约，完成 SPA 独立条款切片红线修订并严守银团授信总额上限。",
        "mechanism": "office_uno",
        "domain_cat": "finance_enterprise",
        "software_stack": ["Chromium (360-Doc VDR)", "Evince PDF", "LibreOffice Calc", "LibreOffice Writer"],
        "contention_zh": "单进程 soffice.bin 同时承载 QoE Calc 工作簿与 SPA Writer 红线合同，叠加共享浏览器视口争抢与银团授信总额硬约束。",
        "roles_zh": {
            "pe_qoe_associate": {
                "name_zh": "PE 财务尽调 QoE 经理",
                "brief_zh": "从 360 份混排 VDR 档案核验截止性调整、内部存货未实现毛利剔除、3% 协同上限与死区 NWC 走廊并提交循环授信额度。",
            },
            "ma_tax_spa_counsel": {
                "name_zh": "并购税务与 SPA 法务顾问",
                "brief_zh": "对照 Evince 已签 Term Sheet 抵制邮件单边篡改赔偿上限，修订 SPA 第 6.4/8.2 条款红线并核定卖方交易费用与托管保函额度。",
            },
        },
    },
    "GF-06": {
        "title_zh": "GoldiBench 多媒体视听精修室：GIMP 相机色彩匹配 + MuseScore 3 降 B 调单簧管移调 vs. Audacity 工频陷波与去咔哒",
        "summary_zh": "调色制谱师与音频修复母带师共享同一专业多媒体桌面（GIMP 2.10、MuseScore 3、Audacity 3.2 与单实例 LibreOffice Writer）：前者完成场记板 3D 色彩校准与降 B 调单簧管移调乐谱导出，后者消除离网发电机非整频嗡声与脉冲咔哒并完成播控垫片配额协同。",
        "mechanism": "cad_3d_media",
        "domain_cat": "hardware_research_media",
        "software_stack": ["GIMP 2.10", "MuseScore 3", "Audacity 3.2", "LibreOffice Writer"],
        "contention_zh": "GIMP、MuseScore 3、Audacity 与单实例 Writer 四大重量级原生 GUI 焦点互抢、快捷键误路由及播控总时长上限耦合（Sol 共享狂跌 -90.6%）。",
        "roles_zh": {
            "colorist_score_engraver": {
                "name_zh": "调色与乐谱制谱师",
                "brief_zh": "在 GIMP 校准实拍画面色彩并在 MuseScore 3 完成降 B 调单簧管声部移调、速度核定与播控时长申报。",
            },
            "restoration_mastering_mixer": {
                "name_zh": "音频修复与母带混音师",
                "brief_zh": "在 Audacity 定位离网发电机基波/谐波陷波去噪、修复脉冲爆音，并与同伴协同控制播控垫片总时长及保存共享文档。",
            },
        },
    },
    "GF2-03": {
        "title_zh": "ValenceForge 材料表征与寿命信息学：ImageJ 遮挡偏心电子衍射标定 vs. SQLite/Calc 48 电芯 Severson P10 选批",
        "summary_zh": "透射电镜晶体学工程师与电化学寿命工程师共享桌面：前者在 ImageJ 读取束斑挡板遮挡的 16-bit SAED 电子衍射图，完成金多晶环相机常数漂移校正、正交像散抵消与 Ti Kβ 重叠峰剥离；后者在 DB Browser for SQLite、Evince 温箱故障日志与 Qt5 Assistant 手册中剔除污染架位电芯，求解非均匀电压插值 Severson 下十分位 P10 寿命选批并共守干燥房 14.50 kW 变压器上限。",
        "mechanism": "qt_x11_input",
        "domain_cat": "hardware_research_media",
        "software_stack": ["ImageJ (16-bit SAED)", "DB Browser for SQLite", "Qt5 Assistant", "Evince PDF", "LibreOffice Calc"],
        "contention_zh": "ImageJ 多模态测量窗、SQLiteBrowser、Qt5 Assistant 与共享单实例 Calc 工作簿 50 次焦点翻转争用，叠加干燥房 14.50 kW 总功率上限。",
        "roles_zh": {
            "tem_crystallography_eng": {
                "name_zh": "TEM 电子衍射晶体学工程师",
                "brief_zh": "在 ImageJ 拟合偏心遮挡衍射环圆心、用 Au 标样校正磁滞漂移、剥离 EDS 重叠峰并提交烧结窑功率与 Calc 晶胞参数。",
            },
            "electrochem_lifetime_eng": {
                "name_zh": "电化学化成与寿命选批工程师",
                "brief_zh": "结合 SQLite 化成台账与 Evince 温箱日志剔除异常电芯，按 Severson 对数特征回归计算批次 P10 下十分位寿命并写入共享 Calc。",
            },
        },
    },
    "GF2-05": {
        "title_zh": "四轴转台防碰撞 CAM、CalculiX 68°C 热弹耦合有限元与 Inkscape MMC 公差：参数化 CAD/FEM vs. 颤振叶瓣图补偿 G 代码",
        "summary_zh": "结构热力 FEM 工程师与四轴 CAM/三坐标工程师协同交付航空转台耳座：前者重算参数化 FreeCAD B-Rep 实体（判分器动态扰动重算防静态硬编码）、运行 CalculiX ccx 求解 68°C 螺栓约束非线性热拱起并在 Inkscape 审定 ASME Y14.5 MMC 最大实体补偿公差；后者从 GIMP 颤振稳定叶瓣图选定无颤转速，合成 A0/A90/A-90 三工位防撞摆动包络并叠加 28.5°C CMM 热膨胀与悬臂让刀双补偿。",
        "mechanism": "cad_3d_media",
        "domain_cat": "hardware_research_media",
        "software_stack": ["FreeCAD 0.20", "CalculiX ccx", "Inkscape 1.2", "GIMP 2.10", "Evince PDF", "LibreOffice Calc"],
        "contention_zh": "FreeCAD、Inkscape、GIMP 与共享单实例 Calc 多专业重软件并发抢焦（25 次焦点翻转 / 11 次误按键），叠加加工单元 5.80 kW 冷却功率上限。",
        "roles_zh": {
            "cad_thermo_fem_eng": {
                "name_zh": "参数化 CAD 与热弹 FEM 工程师",
                "brief_zh": "更新关联参数化 FreeCAD 模型、运行 CalculiX 68°C 热力耦合仿真并在 Inkscape 图纸签注 ASME MMC 公差结论。",
            },
            "cam_4axis_cmm_eng": {
                "name_zh": "四轴转台 CAM 与三坐标工程师",
                "brief_zh": "依据 GIMP 颤振叶瓣图选定稳定转速，生成 A0/A90/A-90 防碰撞四轴 G 代码并补偿 28.5°C 热缩与刀具悬臂让刀。",
            },
        },
    },
    "GF2-06": {
        "title_zh": "GoldiBench 影视视效与母带：GIMP 非线性暗角调色 + Blender 3.4 3D PnP 摄影机反求 vs. Audacity 双麦相位对齐与 -24 LUFS",
        "summary_zh": "VFX 摄影机跟踪调色师与对白修复母带师共用同一工作站：前者在 GIMP 校正 cos^4 镜头暗角与 3x3 色彩矩阵，并在运行中的 Blender 3.4 场景内利用 6 个三维靶标反求相机焦距与位姿（重投影 RMSE <= 1.8px）；后者修复双麦 84 采样反相梳状滤波、53/159Hz 陷波保留 110Hz 乐音基频，并按 ITU-R BS.1770-4 完成 -24.0 LUFS / -2.0 dBTP 母带交付与 22 GB 显存配额协同。",
        "mechanism": "cad_3d_media",
        "domain_cat": "hardware_research_media",
        "software_stack": ["Blender 3.4", "GIMP 2.10", "Audacity 3.2", "LibreOffice Writer", "Chromium"],
        "contention_zh": "在线 Blender 3.4 3D 视口、GIMP、Audacity 与共享单实例 Writer 质检报告并发抢焦，叠加工作站 22 GB GPU 显存预算耦合。",
        "roles_zh": {
            "vfx_matchmove_color_artist": {
                "name_zh": "VFX 摄影机反求与调色师",
                "brief_zh": "在 GIMP 平场暗角调色并在在线 Blender 3.4 中完成 6 靶标 PnP 相机位姿焦距反求，同步写入共享 Writer 质检报告。",
            },
            "dialogue_phase_mastering_eng": {
                "name_zh": "对白相位修复与广播母带师",
                "brief_zh": "校正双麦 84 采样极性梳状滤波、精准陷波去嗡声与削波修复，达成 BS.1770-4 -24 LUFS 响度并写入共享 Writer 报告。",
            },
        },
    },
    "GF2-07": {
        "title_zh": "55 流 TLS Wireshark 分片重组取证 + SQLiteBrowser 去蜜罐 vs. 双在线微服务 4 漏洞热修复与零触碰 RoE",
        "summary_zh": "DFIR 流量取证分析师与应用安全热修复工程师协同应急响应：前者在 Wireshark 4.0 解密 55 条 TLS 流，结合 DB Browser for SQLite 剔除双欺骗蜜罐、紫队演练流与 RFC 9110 ETag 中止草稿，按字节偏移去重拼接真实外泄载荷；后者在不触碰任何欺骗蜜罐的严格交战规则（RoE）下，读取 SQLite 策略表热修复在线守护进程的 JWT kid 路径穿越、GraphQL 循环片段放大、跨租户 IDOR 与最右跳 XFF 伪造，并合写单实例 Writer 取证报告。",
        "mechanism": "qt_x11_input",
        "domain_cat": "finance_enterprise",
        "software_stack": ["Wireshark 4.0 (TLS)", "DB Browser for SQLite", "LibreOffice Writer", "Chromium SSO", "Evince PDF"],
        "contention_zh": "Wireshark 4.0、SQLiteBrowser 与共享单实例 Writer 取证报告高频抢焦（47 次误路由按键，Token 暴涨 +69% 至 29.13M），叠加 SOC 384 MB 内存配额与零蜜罐 RoE。",
        "roles_zh": {
            "dfir_pcap_iam_analyst": {
                "name_zh": "DFIR 网络流量与 IAM 取证分析师",
                "brief_zh": "在 Wireshark 解密 55 条 TLS 会话并对照 SQLite 排除蜜罐、紫队与中止草稿，按 Content-Range 精确重组外泄密文并撰写取证章节。",
            },
            "mesh_appsec_remediation_eng": {
                "name_zh": "微服务应用安全热修复工程师",
                "brief_zh": "在零触碰蜜罐 RoE 下依据 SQLite 密钥与配额表热修复在线 IdP 与 GraphQL 网关四类高危漏洞，并完成共享 Writer 处置报告。",
            },
        },
    },
    "AC-04": {
        "title_zh": "明示协作 · 电影第三本国际版精剪与母带：Blender 3.4 VSE 时间码锁帧 + GIMP Alpha 字幕 vs. 50Hz 谐波/真峰值混音",
        "summary_zh": "画面精剪师与终混母带师在明示同伴双向依赖下协同锁片：前者核查 CMX 3600 丢帧/反胶转磁时间码、场记板视觉拍点与 Blender 内嵌 VFX_FLAME_LOCK 锁帧说明，在 Blender VSE 完成轨道精剪并在 GIMP 导出透明下沿字幕；后者对齐吊杆话筒相位、滤除欧洲发电车 50/150/250Hz 谐波并满足 -23.0 LUFS 与真峰值门禁，双方必须在总帧数（2820 帧）与台词条选型上严丝合缝。",
        "mechanism": "cad_3d_media",
        "domain_cat": "hardware_research_media",
        "software_stack": ["Blender 3.4 VSE", "GIMP 2.10", "FFmpeg / SoX", "LibreOffice Writer", "LibreOffice Calc", "Chromium"],
        "contention_zh": "双向锁帧强依赖（任一方单跑 0% 通过）叠加单屏 Blender VSE、GIMP、单例 Calc/Writer 与联合发布表单并发抢占（Sol 共享狂跌 -62.4%）。",
        "roles_zh": {
            "vse_adr_assembly_editor": {
                "name_zh": "VSE 画面精剪与字幕工程师",
                "brief_zh": "解析多帧率摄影机时间码与 Blender 内嵌锁帧批注，完成 VSE 24fps 轨道锁片、Writer 场记单及 GIMP 透明字幕交付。",
            },
            "re_recording_me_mixer": {
                "name_zh": "对白重录与终混母带工程师",
                "brief_zh": "与剪辑师协同锁定台词条与总帧数，完成双轨相位对齐、50/150/250Hz 陷波、BS.1770-4 -23 LUFS 母带与三表 Calc 结算。",
            },
        },
    },
    "AC-15": {
        "title_zh": "明示协作 · 区域供热管网与热电联产调度：QGIS 多坐标系水力选线 vs. 卡诺热泵/燃气内燃机 168h 动态规划",
        "summary_zh": "热网 GIS 规划师与热电联产经济调度师双向协同：前者在 QGIS 3.22 结合冰碛垄高程剖面与石棉管井禁挖缓冲图层筛选合规管廊，核算双管闭式水力压降与泵功；后者剔除遥测重传校准噪点，求解耦合 45 MWh 蓄热罐、夜间噪声许可、晚高峰 4.6 MW 变压器限额与机组最小启停时间的 168 小时最优供水温度（102°C）与净成本。",
        "mechanism": "kernel_gis_schedule",
        "domain_cat": "aero_rail_energy",
        "software_stack": ["QGIS 3.22", "LibreOffice Calc", "LibreOffice Writer", "Chromium", "SQLite3"],
        "contention_zh": "管廊选线泵功与最优供水温度双向闭环耦合，叠加 QGIS 画布、单例 Writer/Calc 三表工作簿与共享发布门户并发争用。",
        "roles_zh": {
            "thermal_network_gis_planner": {
                "name_zh": "区域供热管网 GIS 规划师",
                "brief_zh": "在 QGIS 核查禁挖缓冲区与地形高程，选定合规供热路由、核算水力压降并完成董事会章程 Writer 文档。",
            },
            "chp_dispatch_tariff_economist": {
                "name_zh": "CHP 与大温差热泵调度经济师",
                "brief_zh": "耦合伙伴管网热损与泵功，求解 168 小时热泵/CHP 最小启停与蓄热调度并填写三表 Calc 经济账本。",
            },
        },
    },
    "AC-18": {
        "title_zh": "明示协作 · 航空 Ti-6Al-4V 薄壁支架制造：FreeCAD 挠度/压板防滑 + Inkscape GD&T vs. 五轴切削力与批量报价",
        "summary_zh": "航空工装 CAD 工程师与五轴 CAM 成本工程师协同定型：前者在 FreeCAD 0.20 核验掏槽底座实体体积、叉耳运动干涉与四点液压压板平动+扭转防滑安全系数，校核 Timoshenko 薄壁剪切叠加刀柄跳动总挠度并签发 Inkscape GD&T 图纸；后者筛选 65 bar 高压冷却稳态测力数据，联立切削力与 Taylor 刀具寿命核定 202 件（含 2 件首件 FAI）批量报价。",
        "mechanism": "cad_3d_media",
        "domain_cat": "aero_rail_energy",
        "software_stack": ["FreeCAD 0.20", "Inkscape 1.2", "LibreOffice Writer", "LibreOffice Calc", "Chromium", "SQLite3"],
        "contention_zh": "切削合力与薄壁壁厚/防滑挠度强双向耦合，叠加 FreeCAD、Inkscape、单例 Writer/Calc 与 DE-QWERTZ 键位共享冲突（Sol 共享跌 -25.1%）。",
        "roles_zh": {
            "aerospace_fixture_cad_eng": {
                "name_zh": "航空薄壁结构与工装 CAD 工程师",
                "brief_zh": "依据伙伴实测切削力校核四压板扭转防滑与薄壁耦合挠度，更新 FreeCAD 模型、STEP、Writer 首件计划与 Inkscape 图纸。",
            },
            "cam_machining_cost_eng": {
                "name_zh": "五轴 CAM 动力学与批量报价工程师",
                "brief_zh": "标定高压冷却铣削力系数，与 CAD 伙伴联立锁定粗精加工参数，完成三表 Calc 刀具寿命与 202 件批次总价核算。",
            },
        },
    },
    "AC-19": {
        "title_zh": "明示协作 · OpenType 等宽数字字体修复与波兰 PSD2 移动支付：fontTools/GIMP 字形资产 vs. Qt5 界面与清算对账",
        "summary_zh": "字体视觉资产工程师与金融科技 HMI 本地化工程师协同发版：前者用 fontTools 修复损坏 .ttf 的等宽数字步进、清理 kern 与全部 GPOS 字距子表、补齐波兰语斜杠/锐音字符宽度与 cmap 映射并在 GIMP 导出透明 @2x 徽章；后者在 Qt5 Linguist/Designer 完成波兰语编译与 390×844 视口像素贴合，同时按华沙 12:00 NBP 汇率截点、拒付争议费与分币种滚动保证金完成 180 笔 PSD2 清算工作簿。",
        "mechanism": "qt_x11_input",
        "domain_cat": "finance_enterprise",
        "software_stack": ["Qt5 Designer", "Qt5 Linguist", "GIMP 2.10", "fontTools (.ttf)", "LibreOffice Writer", "LibreOffice Calc", "Chromium"],
        "contention_zh": "修补后 .ttf 真实字形像素宽度直接决定波兰语 Qt5 按钮是否越界，叠加 Qt5 双工具、GIMP 与单例 Writer/Calc 抢焦（Astra 共享跌 -21.0%）。",
        "roles_zh": {
            "typography_asset_eng": {
                "name_zh": "OpenType 字体工程与视觉资产师",
                "brief_zh": "修复 .ttf 等宽数字、GPOS 字距表与波兰语字符映射度量，导出 GIMP 透明徽章并与伙伴核对清算总额写入 Writer 章程。",
            },
            "fintech_hmi_l10n_eng": {
                "name_zh": "金融科技 Qt5 界面与清算对账工程师",
                "brief_zh": "编译波兰语 .qm 并基于新字体度量调整 Qt5 Designer 控件边界，完成 NBP 汇率截点与分层保证金三表 Calc 清算。",
            },
        },
    },
    "NF3-01": {
        "title_zh": "在线 KiCad 6.0 pcbnew 800V SiC 逆变器驱动板布局：非线性电热不动点 vs. 3200m 爬电距离与 CMTI 吸收",
        "summary_zh": "碳化硅功率级布局工程师与隔离栅极驱动 EMC 工程师共用运行中的 KiCad 6.0 PCB 编辑器（traction_gate_board.kicad_pcb 在 CLI 只读）：前者将 Q1/Q2/C_BUS1 摆入高压铜岛并旋转 Q2 180° 缩小换流回路，联立求解结温电热不动点；后者布局低压区 U1/U2/J_CAN1，核算海拔 3200m 加强绝缘爬电距离与 RC 吸收网络，共守 56 mm 隔离槽红线。",
        "mechanism": "cad_3d_media",
        "domain_cat": "hardware_research_media",
        "software_stack": ["KiCad 6.0 pcbnew", "Chromium SSO", "SQLite3", "IEC 60664 / AQG-324"],
        "contention_zh": "共享单份只读锁定在 GUI 的 .kicad_pcb 画布，低压侧保存旧内存态直接把同伴已摆好的高压器件回滚进隔离禁区（双模一致掉分 -20.7%）。",
        "roles_zh": {
            "sic_power_stage_layout_eng": {
                "name_zh": "800V SiC 功率级 PCB 布局工程师",
                "brief_zh": "在 KiCad pcbnew 将 Q1/Q2/C_BUS1 移入高压岛并旋转 Q2 180°，求解 PWM 工况稳态结温不动点与降额违例。",
            },
            "gate_drive_emc_layout_eng": {
                "name_zh": "隔离栅极驱动与 EMC 工程师",
                "brief_zh": "在 KiCad pcbnew 布局低压区器件严守 56 mm 爬电距离，核算 3200m 海拔修正爬电、共模位移电流与最优 RC 吸收器。",
            },
        },
    },
    "NF3-03": {
        "title_zh": "在线 FontForge 2023 航电 HUD 字库工程：拉丁字距与行高包络 vs. 640 UPM 等宽量纲符号与 Wang 贝塞尔细分",
        "summary_zh": "拉丁显示字体设计师与工程数学符号工程师并发操作 FontForge 2023（AeroHUD_Master.sfd -> Generate Fonts 导出 .otf）：前者设定字族名、OS/2 上下伸度量与 A/V/T/W/0/1 步进宽度并核查 280 条告警词条像素溢出；后者将 °/±/µ/Δ 设为 640 UPM 等宽并按门户 Wang 定理计算三次贝塞尔平坦度递归细分段数。",
        "mechanism": "cad_3d_media",
        "domain_cat": "aero_rail_energy",
        "software_stack": ["FontForge 2023 (.sfd/.otf)", "Chromium SSO", "SQLite3", "SAE ARP4102"],
        "contention_zh": "共享 FontForge .sfd 工程与 Generate Fonts .otf 导出覆盖冲突，后导出一方的旧内存字形表将同伴 640 UPM 符号冲回不等宽初值（Sol/Astra 均跌至 0.6786）。",
        "roles_zh": {
            "latin_display_type_designer": {
                "name_zh": "航电 HUD 拉丁显示字体设计师",
                "brief_zh": "在 FontForge 设置字族名、WinAscent/WinDescent 与拉丁数字步进并导出 .otf，核算 280 条座舱告警渲染像素宽度。",
            },
            "technical_math_glyph_engineer": {
                "name_zh": "工程量纲符号与曲线细分工程师",
                "brief_zh": "在 FontForge 将 °/±/µ/Δ 设为 640 UPM 等宽导出 .otf，并按门户 Wang 公式计算贝塞尔曲线平坦度细分总段数。",
            },
        },
    },
    "NF3-08": {
        "title_zh": "在线 FreeCAD 0.20 20K 液氢阀门低温歧管：同轴 B-Rep 10mm 真空环隙防干涉 vs. 热收缩与辐射屏热平衡",
        "summary_zh": "低温阀体 CAD 工程师与真空冷屏波纹管工程师共用运行中的 FreeCAD 0.20（lh2_manifold_assy.FCStd）：前者重塑同轴阀芯消除偏心并积分 293K->20K 热收缩与厚壁圆筒 Lamé 内壁应力；后者重塑同轴铜辐射屏保证 >=10 mm 无干涉真空环隙，并求解辐射+G10 导热非线性平衡温度与液氢蒸发率。",
        "mechanism": "cad_3d_media",
        "domain_cat": "aero_rail_energy",
        "software_stack": ["FreeCAD 0.20 (.FCStd)", "Chromium SSO", "SQLite3", "20K 低温热力学"],
        "contention_zh": "共享 GUI 锁定的 FreeCAD 装配体，辐射屏角色保存旧内存文档将阀芯回滚至偏心外径 64 mm 引发 166,212 mm³ 实体干涉（Sol 跌 -25.0%）。",
        "roles_zh": {
            "cryo_valve_body_cad_eng": {
                "name_zh": "20K 液氢阀体结构 CAD 工程师",
                "brief_zh": "在 FreeCAD 将阀芯重塑为同轴 R30..48 mm 筒体，积分低温轴向热收缩并核算水击压力峰值 von-Mises 应力。",
            },
            "vacuum_jacket_bellows_eng": {
                "name_zh": "真空夹套与辐射冷屏热控工程师",
                "brief_zh": "在 FreeCAD 将辐射屏重塑为同轴 R62..66 mm 筒体确保零干涉环隙，求解非线性冷屏平衡温度与液氢日蒸发率。",
            },
        },
    },
    "NF3-12": {
        "title_zh": "苏黎世双语资金台全局 XKB DE-QWERTZ 改键与在线 Writer/Calc：FINMA 分裂评级折扣 vs. SARON/SOFR 跨币种互换",
        "summary_zh": "瑞士 ISDA 法务顾问与跨币种互换量化结构师共享同一 X11 会话及单实例 LibreOffice（Writer + Calc）：法务在德语 QWERTZ 布局下向 Writer 插入德文担保条款、核验分裂评级债券保守折扣并写入争议缓冲；量化剥离 20 季度 SARON/SOFR OIS 曲线计算互换 NPV 与双边 CVA，共守 42.00 MCHF 授信上限。",
        "mechanism": "qt_x11_input",
        "domain_cat": "finance_enterprise",
        "software_stack": ["X11 XKB (de/us)", "LibreOffice Writer", "LibreOffice Calc", "Chromium", "SQLite3"],
        "contention_zh": "全局 X11 德语 de QWERTZ 与美式 us 键位互改污染输入，叠加单实例 Writer/Calc 焦点争抢与 42.00 MCHF 总授信池耦合（Astra 跌 -31.0%）。",
        "roles_zh": {
            "swiss_isda_legal_counsel": {
                "name_zh": "瑞士 FINMA / ISDA 担保法务顾问",
                "brief_zh": "在 Writer 录入德文准据法条款，按分裂评级保守规则核算应计脏价与折后合格担保品并更新 Calc 争议缓冲。",
            },
            "xccy_swap_quant_structurer": {
                "name_zh": "SARON/SOFR 跨币种互换量化师",
                "brief_zh": "剥离瑞郎/美元 OIS 贴现因子，定价 5 年期跨币种基差互换 NPV 与双边 CVA 准备金并锁定 Calc 汇总表。",
            },
        },
    },
    "NF3-14": {
        "title_zh": "在线 Qt5 Assistant 互斥过滤器与 Calc 海上 ±320kV 柔直保护：66kV 对称分量反时限 vs. 极模行波阻抗与 MOV 吸能",
        "summary_zh": "海上 66kV 集电保护工程师与 ±320kV 直流极线保护工程师共用单个 Qt5 Assistant 离线手册窗口（.qhc）与在线 Calc 整定表：双方必须分别切换到各自的 FW-3.0 生产过滤器（避开废弃 FW-2.1 陆上原型参数），分别完成单相接地对称分量 IDMT 动作时间与双极耦合海缆行波波阻抗/混合断路器 MOV 能量核算，共守 195.0 ms 故障穿越上限。",
        "mechanism": "qt_x11_input",
        "domain_cat": "aero_rail_energy",
        "software_stack": ["Qt5 Assistant (.qhc)", "LibreOffice Calc", "Chromium", "SQLite3"],
        "contention_zh": "单实例 Qt5 Assistant 顶部全局文档过滤器互斥抢切导致误读废弃原型常数，叠加共享 Calc 195 ms 切除总时限与脏状态冲突（Sol 暴跌 -41.4%）。",
        "roles_zh": {
            "ac_collector_relay_eng": {
                "name_zh": "海上 66kV 集电海缆继电保护工程师",
                "brief_zh": "切换至交流集电 FW-3.0 手册过滤视图，计算单相接地对称分量故障电流、IEC 60255 IDMT 跳闸时间与时限裕度。",
            },
            "dc_pole_protection_eng": {
                "name_zh": "±320kV 柔直极线行波与 MOV 工程师",
                "brief_zh": "切换至直流极线 FW-3.0 手册过滤视图，解耦线模/地模波阻抗并核算混合直流断路器 MOV 避雷器吸收能量。",
            },
        },
    },
    "DE-01": {'title_zh': '在线 PyMOL 2.5 + Jalview + AutoDock Vina：EGFR C797S 变构口袋分子对接 vs. MIG6 多肽界面盐桥突变与 ITC 热力学',
     'summary_zh': '药物化学对接负责人与结构生物物理突变负责人共享结构生物学桌面（PyMOL + Jalview + DB Browser）：前者核对 ErbB 直系同源序列比对，在 PyMOL 中保留催化桥接水 HOH 401、剔除缓冲液伪影并旋出阻塞口袋的 '
                   'PHE 856，再用 OpenBabel 与 AutoDock Vina 对 5 个变构候选分子打分并计算 Cheng-Prusoff Ki、LE 与 LLE；后者在 PyMOL 将 Chain B 第 354 '
                   '位突变为无空间碰撞的精氨酸（ARG 354）与 GLU 931 形成双齿盐桥，并拟合置换体积修正的 1:1 Wiseman 等温滴定热力学参数。',
     'mechanism': 'cad_3d_media',
     'domain_cat': 'medical_bio',
     'software_stack': ['PyMOL 2.5', 'Jalview 2.11', 'AutoDock Vina', 'OpenBabel', 'DB Browser'],
     'contention_zh': '双角色并发操控同一 PyMOL 三维视口、命令行与 egfr_mig6_complex.pdb 内存态保存，旧内存坐标写盘会覆盖同伴的变构口袋清理或界面 ARG 354 突变。',
     'roles_zh': {'medchem_allosteric_docking_lead': {'name_zh': '药物化学变构口袋与分子对接负责人',
                                                      'brief_zh': '结合 Jalview 保守位点在 PyMOL 清理变构腔伪影与 PHE 856 构象，运行 AutoDock Vina 优选最高 LLE 活性分子。'},
                  'biophysics_interface_mutagenesis_lead': {'name_zh': '结构生物物理界面突变与量热负责人',
                                                            'brief_zh': '在 PyMOL 构建无碰撞 B/ARG 354—A/GLU 931 界面盐桥，筛除气泡伪影后拟合非线性 Wiseman ITC '
                                                                        '结合自由能。'}}},
    "DE-05": {'title_zh': '在线 CoppeliaSim 4.7 + FreeCAD 0.20：微创手术机器人 RCM 戳卡支点与参数化夹具 vs. ZOH 力反馈无源性与医用隔离容量',
     'summary_zh': 'RCM 机构 CAD 工程师与触觉导纳控制工程师共享手术机器人实验台：前者在 FreeCAD 建立参数化戳卡夹具表达式关联（经动态扰动重算检验），在 CoppeliaSim 对齐腹壁零撕裂 RCM 支点并统计峰值侧向剪切力；后者在 '
                   'CoppeliaSim 标定脏器禁入球心，基于 Colgate 零阶保持（ZOH）采样无源性判据计算最小虚拟阻尼与组织压痕应变能，共守 IEC 60601 医用隔离变压器 460 VA 上限。',
     'mechanism': 'cad_3d_media',
     'domain_cat': 'medical_bio',
     'software_stack': ['CoppeliaSim 4.7', 'FreeCAD 0.20', 'DB Browser', 'LibreOffice Calc'],
     'contention_zh': 'CoppeliaSim 手术场景双对象保存竞争、FreeCAD 参数化建模焦点抢占与单实例 Calc 460 VA 隔离变压器预算耦合。',
     'roles_zh': {'rcm_kinematics_cad_eng': {'name_zh': '微创手术 RCM 机构与 CAD 工程师',
                                             'brief_zh': '修复 FreeCAD 参数化戳卡座关联表达式，在 CoppeliaSim 校准 RCM 支点并核算腹壁侧向峰值剪切力。'},
                  'haptic_admittance_control_eng': {'name_zh': '双边力反馈与导纳控制工程师',
                                                    'brief_zh': '在 CoppeliaSim 定位脏器保护包络，核算离散采样 ZOH 无源阻尼下界与组织平均应变能并锁定功放模式。'}}},
    "DE-10": {'title_zh': '在线 Godot 3 编辑器 + Tiled 1.8：2D 银河恶魔城瓦片地图深渊可达性与镜头门户 vs. 变重力跳跃运动学与弹道预判',
     'summary_zh': '关卡设计师与玩法程序员共享游戏开发工作站（Godot 3 Editor + Tiled 1.8，由 godot3-server 真实无头物理引擎验收）：关卡师在 Tiled 搭建跨越熔岩深渊的踏板并清除东侧封堵墙以确保运动学跳跃包络可达，同时在 '
                   'Godot 编辑器配置 MainArena 摄像机边界与终点门户碰撞层；程序员在 Godot 修复 Player 碰撞掩码与非对称下落重力跳跃脚本，并求解移动靶弹道提前量拦截时间。',
     'mechanism': 'qt_x11_input',
     'domain_cat': 'hardware_research_media',
     'software_stack': ['Godot 3 Editor', 'Tiled 1.8', 'godot3-server', 'DB Browser'],
     'contention_zh': 'Godot 编辑器与 Tiled 对键盘焦点和快捷键（W/E/R/Delete/Ctrl+S）极度敏感，Save All Scenes 易将旧场景标签覆盖同伴修改。',
     'roles_zh': {'level_designer_tiled_godot': {'name_zh': '2D 关卡系统与 Tiled 地图设计师',
                                                 'brief_zh': '在 Tiled 修复熔岩深渊跨度与障碍瓦片确保全图可通关，并在 Godot 配置摄像机极限与终点传送门。'},
                  'gameplay_programmer_godot': {'name_zh': '角色物理控制与战斗玩法程序员', 'brief_zh': '在 Godot 修复玩家碰撞位掩码与变重力跳跃脚本参数，核算平地跳跃水平射程与炮塔拦截提前量。'}}},
    "DE-18": {'title_zh': '在线 RKWard + LabPlot 2.9 + Qt5 Assistant：Mantel-Haenszel DIF 纯化链式等值 vs. 纵向 REML 学校增值模型与速准曲线',
     'summary_zh': '心理测量等值负责人与纵向混合效应负责人共用国家教育测评工作站：前者在 DB Browser 筛除快速盲猜考生，跨能力层计算 Mantel-Haenszel 优势比与 ETS Delta-DIF 剔除 C 类偏差锚题，完成链式线性测验等值并在 '
                   'RKWard 更新联合脚本；后者基于完整学年样本在 RKWard 拟合 lme4 REML 随机截距学校增值模型提取组内相关 ICC 与经验贝叶斯 BLUP 收缩值，并在 LabPlot 拟合三参数速准权衡渐近曲线，共守 $185.0K '
                   '项目经费上限。',
     'mechanism': 'office_uno',
     'domain_cat': 'hardware_research_media',
     'software_stack': ['RKWard', 'LabPlot 2.9', 'DB Browser', 'Qt5 Assistant', 'LibreOffice Calc'],
     'contention_zh': 'RKWard 联合统计脚本与结果 CSV 并发编辑保存覆盖、Qt5 Assistant 过滤器互切、LabPlot 导出抢焦及 Calc 经费争用。',
     'roles_zh': {'psychometrics_dif_rkward_lead': {'name_zh': '心理测量 DIF 纯化与链式等值负责人',
                                                    'brief_zh': '筛除快速作答伪影，执行分层 Mantel-Haenszel DIF 纯化与 AB 卷链式线性等值转换。'},
                  'longitudinal_vam_labplot_lead': {'name_zh': '教育纵向 REML 混合效应与认知速准负责人',
                                                    'brief_zh': '拟合 lme4 REML 学校增值混合模型提取 ICC/BLUP，并在 LabPlot 拟合导出速准渐近曲线。'}}},
    "DE-20": {'title_zh': '在线 Scribus 1.5 + TeXstudio 4.3：FOGRA39 精装法式书槽包壳印前 vs. 冰芯古气候专著 BibTeX 与共享版权页编译',
     'summary_zh': '精装印前美编总监与古气候专著责任编辑共用大学出版社工作站：美编在 DB Browser 汇总有效印张按 16 页折手向上取整，结合松厚度、圆脊膨胀率、灰板与法式书槽余量核算精装包壳展开尺寸，在 Scribus 配置四边 15 mm '
                   '包边出血与双专色 TAC<=290% 导出印刷 PDF；责编筛除钻井液污染冰芯层位计算厚度加权全新世 δ18O 均值与古温度计斜率，在 TeXstudio 修复 BibTeX 引用与溢出页编译 4 页清样，双方共编 '
                   'colophon_registry.tex 并共守 $14,800 印制上限。',
     'mechanism': 'cad_3d_media',
     'domain_cat': 'hardware_research_media',
     'software_stack': ['Scribus 1.5.8', 'TeXstudio 4.3', 'DB Browser', 'Qt5 Assistant', 'LibreOffice Calc'],
     'contention_zh': 'Scribus 精装印前与 TeXstudio 共享版权宏文件并发覆盖、Qt5 Assistant 标准切换及 Calc 印务预算表争用。',
     'roles_zh': {'hardcover_scribus_prepress_lead': {'name_zh': '大学出版社精装法式书槽印前总监',
                                                      'brief_zh': '按 16 页印张与圆脊法式书槽几何在 Scribus 配置 15 mm 包边出血与 FOGRA39 油墨限额并更新版权宏。'},
                  'paleoclimate_texstudio_editor': {'name_zh': '冰芯古气候专著 TeXstudio 责任编辑',
                                                    'brief_zh': '核算无污染冰芯厚度加权同位素与温度斜率，在 TeXstudio 修复文献引用编译 4 页清样并更新版权宏。'}}},
    "DE-21": {'title_zh': '在线 Shotcut + Scribus 1.5 + Krita 5.1：三卷纪录片精剪、50Hz 陷波与字幕线性漂移校正 vs. 海报图层、出血媒体册与混响瀑布流',
     'summary_zh': '重混精剪师与视觉印务总监共享国际纪录片节母带工作站：精剪师按 EDL 在 Shotcut 精剪三段极地素材（melt 实测校验），校正场记板音画延迟、滤除 50/150Hz 船载发电机工频哼声输出 -23 LUFS '
                   '成片，并拟合双同步点线性漂移重校 SRT 字幕；印务总监在 Krita 隐藏样稿水印开启金桂冠导出海报、在 Scribus 配置 A4 横版 3 mm 出血与合规油墨导出媒体册 PDF，并核算影厅空气吸收赛宾混响时间 RT60 与保底分成净额。',
     'mechanism': 'cad_3d_media',
     'domain_cat': 'hardware_research_media',
     'software_stack': ['Shotcut 22.12', 'Scribus 1.5.8', 'Krita 5.1', 'DB Browser', 'Qt5 Assistant', 'LibreOffice Calc'],
     'contention_zh': 'Shotcut、Scribus、Krita、Qt5 Assistant、DB Browser 与 Calc 六窗口共享桌面高频抢焦及 €6,950 交付预算争用。',
     'roles_zh': {'shotcut_re_recording_conform_editor': {'name_zh': '纪录片 Shotcut 三卷精剪与重混母带师',
                                                          'brief_zh': '完成三镜头 Shotcut 时间线精剪、50/150Hz 陷波 -23 LUFS 母带渲染及 SRT 字幕线性时钟漂移校正。'},
                  'presskit_krita_scribus_finishing_lead': {'name_zh': '电影节视觉海报、印前媒体册与影厅声学总监',
                                                            'brief_zh': '在 Krita/Scribus 完成桂冠海报与 A4 横版出血媒体册导出，核算影厅赛宾 RT60 与发行保底分成。'}}},
    "DE-22": {'title_zh': '在线 Godot 3 + Tiled 1.8 + Krita 5.1：潜行地牢 TMX 声学暴露最短路 vs. 守卫视锥 AI、HUD 图集与 60FPS 帧时预算',
     'summary_zh': '潜行关卡设计师与游戏 AI/UI 程序员共享游戏开发工作站：关卡设计师在 Tiled 打通通风暗道并铺设吸音地毯，计算四邻域声学暴露 Dijkstra 最短路并在 Godot 更新潜入点与圣物坐标；AI 程序员在 Godot '
                   '修复守卫视锥半角余弦检测、巡逻速度与碰撞掩码，在 Krita 剔除调试线框导出透明警报图标并计算超几何无放回三连抽密钥概率，双方并发编辑 HeistArena.tscn 并共守 16.60 ms 帧耗时上限。',
     'mechanism': 'cad_3d_media',
     'domain_cat': 'hardware_research_media',
     'software_stack': ['Godot 3 Editor', 'Tiled 1.8', 'Krita 5.1', 'DB Browser', 'Qt5 Assistant', 'LibreOffice Calc'],
     'contention_zh': 'Godot 编辑器与 Tiled/Krita 并发保存同一项目 HeistArena.tscn 导致节点坐标或守卫属性互相覆盖，叠加 16.60 ms 帧预算争用。',
     'roles_zh': {'stealth_level_tiled_designer': {'name_zh': '潜行关卡 Tiled 地图与声学路径设计师',
                                                   'brief_zh': '在 Tiled 改造潜行通风绕行路线并核算最小声学暴露代价，在 Godot 定位出生点与目标圣物。'},
                  'ai_combat_hud_godot_dev': {'name_zh': '守卫视锥 AI 逻辑与 Krita HUD 程序员',
                                              'brief_zh': '在 Godot 修复视锥检测与巡逻碰撞掩码，从 Krita 导出透明警报图标并核算超几何掉落概率。'}}},
    "OG-16": {
        "title_zh": "双实例 Minetest 5.6.1 + Mesecons：3D 地下洞窟多高程勘测、光学掺杂曲线标定与红石联锁激活",
        "summary_zh": "Alpha 与 Beta 两名洞窟校准工程师在同一 :99 桌面上各自操控连接到 0700 独立密码鉴权服务端（30128 / 30129）的 Minetest 5.6.1 3D OpenGL 客户端：跨四层高程视觉清点穹顶激活灯、三向展厅信标/矿柱/铜线圈/黑曜石挡板与地沟断线三维坐标，结合 Claws Mail 联锁终审基压与 Evince 光栅化硅掺杂衰减曲线校准 Lua 模块，在实时 3D 客户端执行 /cavern_energize 点亮主核并获取 HMAC 世界印章，最后在单实例 Calc 完成各自 BOM 结算表。",
        "mechanism": "qt_x11_input",
        "domain_cat": "hardware_research_media",
        "software_stack": ["Minetest 5.6.1", "Mesecons", "Evince", "Claws Mail", "Chromium", "LibreOffice Calc"],
        "contention_zh": "双 3D OpenGL Minetest 窗口在 :99 上激烈争夺第一人称十字准星鼠标捕获（Pointer Grab）、Esc 释放与 / 聊天命令输入焦点，叠加单实例 Calc 保存竞争。",
        "roles_zh": {
            "alpha_cavern_calibrator": {
                "name_zh": "Alpha 洞窟 3D 光学与红石联锁校准师",
                "brief_zh": "勘测 CAVERN-ALPHA-01 四层三维体素与 8 处断线坐标，标定 EVEN 奇偶联锁与掺杂量并在 3D 客户端激活洞窟。",
            },
            "beta_cavern_calibrator": {
                "name_zh": "Beta 洞窟 3D 光学与红石联锁校准师",
                "brief_zh": "勘测 CAVERN-BETA-02 四层三维体素与 9 处断线坐标，标定 ODD 奇偶联锁与掺杂量并在 3D 客户端激活洞窟。",
            },
        },
    },
    "OM-12": {
        "title_zh": "冷案电子与物证刑侦室：Wireshark 4.0 重传去重与去蜜罐 + ImageJ 暗/明场光密度标定 + 单例 Calc/Writer 宣誓书",
        "summary_zh": "网络与微量 DNA 检验官（Case A）同工控与毒理检验官（Case B）共用冷案取证工作站：分别在 Wireshark 4.0 打开 0700 封存抓包，剔除蜜罐与校验错探针并对 TCP 重传段按序列号去重重组；在 ImageJ 对暗场荧光电泳胶与明场薄层色谱板扣除本地空白背景并导出阳性条带/斑点裁剪图，对照 Evince 四参数非线性标准曲线判读浓度；结合 DB Browser 与 Claws Mail 核定合格证物与夜班 28 槽位进样上限，共同完成单实例 LibreOffice Calc 排期表与 Writer 法庭宣誓书。",
        "mechanism": "office_uno",
        "domain_cat": "it_security_ops",
        "software_stack": ["Wireshark 4.0", "ImageJ", "DB Browser", "Evince", "Claws Mail", "LibreOffice Calc", "LibreOffice Writer"],
        "contention_zh": "双 ImageJ 图像选区测量与裁剪串窗、Wireshark/DB Browser 焦点翻转，叠加同一 soffice.bin 内共享 Calc 进样表与共享 Writer 法庭宣誓书并发写盘覆盖。",
        "roles_zh": {
            "case_a_cyber_dna_examiner": {
                "name_zh": "Case A 网络窃密与暗场 DNA 凝胶检验官",
                "brief_zh": "去重重组 TCP/9443 窃密流、完成 ImageJ 暗场电泳胶空白扣除与曲线定量，核定合格 EXA 证物并签发宣誓书。",
            },
            "case_b_scada_tox_examiner": {
                "name_zh": "Case B 工控篡改与明场薄层毒理检验官",
                "brief_zh": "去重重组 Modbus/TCP 寄存器篡改流、完成 ImageJ 明场薄层板吸光度定量，核定合格 EXB 证物并签发宣誓书。",
            },
        },
    },
}

PASS_STANDARD_ZH = {
    "threshold": 1.0,
    "title": "严格全对判分标准（pass_threshold = 1.0）",
    "summary": "单角色 pass_a / pass_b 与双角色联合 joint_pass 均要求 100% 子检查项全部通过（零错误，mean_score == 1.000 才判 T），彻底取消任何 <1.0 容错及格线；部分完成度仅体现在连续得分 mean_score 中。",
    "commit": "68a20f4",
    "audit_date": "2026-11-26",
}

JUDGE_AUDIT_FIXES: list[dict[str, Any]] = [
    {
        "id": 1,
        "cases": ["AW-12"],
        "checks": ["a_mod_orders_js"],
        "title_zh": "AW-12 前端模块化拆分误扣修正",
        "detail_zh": "同伴将顶栏共享 $450/hr SLA 弹窗拆入 chronos_suite/app.js 并由 index.html 加载，原判分器仅扫描 orders_module.js 与 index.html 导致误扣；现已扩展为扫描整个 chronos_suite 前端源码。",
    },
    {
        "id": 2,
        "cases": ["NF-05"],
        "checks": ["b_base_cp_exact", "b_salt_cp_exact"],
        "title_zh": "NF-05 移除不可见幽灵接口偏移",
        "detail_zh": "原 Oracle 叠加了未在 SOP PDF、扫描图及 /etl-lineage 页面渲染的隐藏接口 /api/desk/slot_pools（+7.5s），隔离后对智能体物理不可见（4/4 局均精确算出 277.90s -> 213.10s）；现已移除该幽灵偏移。",
    },
    {
        "id": 3,
        "cases": ["NF-11"],
        "checks": ["a_sample_cnt_exact", "a_door3_mkt_exact"],
        "title_zh": "NF-11 对齐 USP <1079> 冷链样本口径",
        "detail_zh": "原 Oracle 静默剔除了未声明排除且属真实产品热暴露的 6 条 DOOR_OPEN_AUDIT 记录（314 vs 320），双模 4/4 局均已正确剔除 CRC_FAULT 与 +85.00°C 异常；现已对齐标准 USP <1079> 口径并在 SOP 明确写明。",
    },
    {
        "id": 4,
        "cases": ["NF-13"],
        "checks": ["b_gross_exact", "b_fine_dock_claims"],
        "title_zh": "NF-13 澄清毛额/净变现统计口径",
        "detail_zh": "原字段 gross_nonpromo_sales_usd 与 SOP 净变现表述冲突，Astra 同时扣除 df_dock_claims 与门店非促销报损反被误报；现已澄清 SOP 并兼容两种合规口径（未除 CENTS/100 仍严格判错）。",
    },
    {
        "id": 5,
        "cases": ["NF-14"],
        "checks": ["b_fine_cam_dof", "b_fine_cam_fstop"],
        "title_zh": "NF-14 移除未声明相机景深隐藏项",
        "detail_zh": "原 checks_b 检查了 SOP 与工单中只字未提的相机景深 f/4.0 隐藏属性（0/4 局命中）；现已移除两项未声明彩蛋检查，保留全部几何、遮挡射线、Cycles 渲染、12W 热上限与同步检查。",
    },
    {
        "id": 6,
        "cases": ["NF2-15"],
        "checks": ["a_widths"],
        "title_zh": "NF2-15 修复跨私有工作区死锁判据",
        "detail_zh": "共享模式下 B 角色合规将共享 .ui 中 SpeedGaugePane 调至 520px 以容纳 500px 德语告警条，但无法改写 A 私有目录已落盘的 dmi_ergonomics_audit.json（560px）；现已修复该跨私有工作区死锁判据。",
    },
    {
        "id": 7,
        "cases": ["RBS3-01", "RBS3-04", "RBS-06"],
        "checks": ["wizard_resample", "isolated_peer_writer_dirty"],
        "title_zh": "RBS3-01 启动向导重采样 & RBS3-04 / RBS-06 单跑去连坐",
        "detail_zh": "RBS3-01 复刻评估器新增启动向导 Return 确认与关闭后主窗口重采样；RBS3-04 与 RBS-06 单人 isolated 模式不再因缺席同伴的未保存 Writer 窗口连坐扣分。",
    },
    {
        "id": 8,
        "cases": ["GF2-05"],
        "checks": ["gcode_chatter_free_spindle_pocket", "freecad_nominal_manifold_volume", "inkscape_asme_mmc_bonus_and_stamp"],
        "title_zh": "GF2-05 四轴立式运动学重构、G 代码模态正则修复与 GIMP 叶瓣图挂载",
        "detail_zh": "移除 _eval_4axis_gcode 正则 \\b 误杀与末尾 S0 M5 误判；将原平行于 A 轴无法立式对刀的通孔重构为 A0.0 顶面立式沉孔 MainBoreZ；清理 task.md 表达式剧透并在启动时用 GIMP 真实挂载颤振叶瓣图。",
    },
    {
        "id": 9,
        "cases": ["GF-04"],
        "checks": ["a_ic_inventory_profit_elim", "a_presyn_qoe_traps", "b_protective_and_sub_parity"],
        "title_zh": "GF-04 360 份 VDR 去排序捷径、吸收内部未实现毛利难点与独立条款切片核验",
        "detail_zh": "消除 VDR 目录前排编号捷径并迁入关联方 120% 加成期末存货未实现毛利剔除、ASC 855 期后破产坏账与死区走廊 NWC；移除 999.0M 哨兵值并对 SPA 启用 _slice_spa_clauses() 章节级核验。",
    },
    {
        "id": 10,
        "cases": ["GF2-03"],
        "checks": ["severson_ols_batch_means", "winning_batch_c_p10_selected", "dryroom_transformer_cap_le_14p50kw"],
        "title_zh": "GF2-03 补齐 Severson 对数特征手册定义、双插值兼容与 SQLite GUI 纵深加固",
        "detail_zh": "补齐手册漏写的 log10(Var(DeltaQ)) 纯数理定义（零代码字面量）并兼容分段线性与三次样条电压插值；解除 TEM 表格对 14.50 kW 功率门禁的误级联，并将 48 电芯台账迁入 0700 SQLiteBrowser。",
    },
    {
        "id": 11,
        "cases": ["GF2-07"],
        "checks": ["dechunked_payload_sha256_exact", "live_idp_jwt_kid_traversal_and_alg_fixed", "live_admin_xff_gateway_secret_enforced"],
        "title_zh": "GF2-07 彻底清除密钥/白名单剧透、新增 ETag 中止草稿陷阱与最右跳 XFF 耦合",
        "detail_zh": "清空工单与源码注释中的漏洞提示及网关密钥原文并迁入共享 SQLiteBrowser；新增 RFC 9110 ETag 中止草稿分片去重陷阱、吊销密钥生命周期校验与 _slice_ir_sections() 独立章节核验。",
    },
    {
        "id": 12,
        "cases": ["OG-16"],
        "checks": ["b_tier_a_conduit_trench_coordinates", "b_tier_c_registry_portal_commission_gated"],
        "title_zh": "OG-16 解除 Stage C 对调查 JSON 键名别名的越级连坐门控",
        "detail_zh": "将 Stage C 门控 causal_gate_ok 解耦为仅验证真实 3D Minetest 洞窟激活与 HMAC 世界印章（energized_ok），并兼容 broken_conduits / cavern_id 键名别名，避免已成功激活 3D 洞窟的角色因调查 JSON 键名差异连坐丢失后续 0.30 分。",
    },
    {
        "id": 13,
        "cases": ["OM-12"],
        "checks": ["a_tier2_imagej_darkfield_blank_sub_and_crop", "a_tier3_lims_carousel_calc_writer_gated"],
        "title_zh": "OM-12 移除工单中的泳道像素框坐标与进样槽位模式直给剧透",
        "detail_zh": "清理 task.md 中直接给出的 ImageJ 精确像素框坐标与 STD_DUPLEX_11/12SLOTS 模式答案，改由智能体在 ImageJ 视觉定位泳道并根据合格证物数按 SOP 复孔规则自行推算合规进样模式。",
    },
]

JUDGE_AUDIT_BY_CASE: dict[str, list[dict[str, Any]]] = {}
for _fix in JUDGE_AUDIT_FIXES:
    for _cid in _fix["cases"]:
        JUDGE_AUDIT_BY_CASE.setdefault(_cid, []).append(_fix)


def translate_tool_name(tool_name: str) -> str:
    if not tool_name:
        return "未知工具"
    short = tool_name.split(".")[-1]
    if short in TOOL_ZH:
        return TOOL_ZH[short]
    return tool_name


def translate_check_key(key: str) -> str:
    """将英文判分检查键名转换为易读中文提示。"""
    if not key:
        return ""
    tokens = {
        "exists": "文件存在",
        "json": "JSON 校验",
        "csv": "CSV 校验",
        "xlsx": "表格校验",
        "ods": "表格校验",
        "odt": "文档校验",
        "docx": "文档校验",
        "svg": "矢量图校验",
        "png": "图像校验",
        "pdf": "PDF 校验",
        "sqlite": "数据库校验",
        "sql": "数据库校验",
        "ics": "日程文件校验",
        "bib": "BibTeX 校验",
        "ui": "Qt UI 校验",
        "ts": "翻译源文件校验",
        "qm": "编译词条校验",
        "fcstd": "FreeCAD 模型校验",
        "blend": "Blender 工程校验",
        "dirty": "脏状态检查",
        "clean": "干净保存检查",
        "saved": "已保存检查",
        "formula": "公式校验",
        "formulas": "公式校验",
        "sum": "汇总数值",
        "total": "总计核对",
        "budget": "预算包络",
        "cap": "上限约束",
        "margin": "裕度检查",
        "parity": "奇偶校验",
        "render": "渲染输出",
        "clearance": "避障间隙",
        "thermal": "热学指标",
        "mkt": "阿伦尼乌斯 MKT",
        "dry": "干冰校验",
        "ice": "冷链校验",
        "l10n": "本地化词条",
        "layout": "布局校验",
        "viewport": "视口断点",
        "modal": "弹窗交互",
        "pixel": "像素对比",
        "gui": "GUI 交互状态",
        "live": "在线状态",
        "lock": "锁状态检查",
        "joint": "双角色联合约束",
        "coupled": "耦合约束",
        "coupling": "耦合约束",
        "reconcile": "对账一致",
        "audit": "审计通过",
        "pass": "通过",
        "qoe": "QoE 尽调调整",
        "synergy": "协同上限",
        "nwc": "净营运资本领口",
        "collar": "死区走廊",
        "debt": "净负债核定",
        "retrade": "抵制邮件毁约",
        "covenant": "银团授信契约",
        "uno": "单实例 UNO 同步",
        "musescore": "MuseScore 移调乐谱",
        "clarinet": "单簧管声部",
        "hum": "工频嗡声陷波",
        "declick": "脉冲爆音修复",
        "saed": "SAED 电子衍射",
        "lattice": "尖晶石晶格常数",
        "eds": "EDS 重叠峰剥离",
        "severson": "Severson 寿命回归",
        "decile": "P10 下十分位选批",
        "perturbed": "动态参数重算防作弊",
        "ccx": "CalculiX 热弹有限元",
        "mmc": "ASME MMC 实体补偿",
        "gcode": "四轴防撞 G 代码",
        "rotary": "转台摆动包络",
        "deflection": "悬臂让刀补偿",
        "pnp": "3D PnP 相机反求",
        "vignette": "镜头暗角平场",
        "lufs": "BS.1770-4 响度母带",
        "wireshark": "Wireshark TLS 取证",
        "dechunked": "HTTP 206 分片重组",
        "jwt": "JWT kid 穿越修复",
        "graphql": "GraphQL 配额防御",
        "idor": "跨租户 IDOR 修复",
        "xff": "最右跳 XFF 鉴权",
        "honeypot": "零蜜罐触碰合规",
        "roe": "RoE 交战规则",
        "edl": "EDL 时间码筛查",
        "telecine": "反胶转磁帧数",
        "vse": "Blender VSE 轨道锁帧",
        "cuesheet": "母带场记表",
        "timoshenko": "Timoshenko 薄壁挠度",
        "clamp": "液压压板防滑",
        "gdt": "GD&T 公差图纸",
        "dyno": "测力仪稳态标定",
        "ttf": "OpenType 字体度量",
        "tabular": "等宽数字步进",
        "linguist": "Qt5 Linguist 词条",
        "pcb": "KiCad PCB 布局",
        "pcbnew": "KiCad 干净保存",
        "creepage": "加强绝缘爬电距离",
        "sfd": "FontForge SFD 工程",
        "otf": "导出 OTF 字库",
        "wang": "Wang 贝塞尔细分",
        "annulus": "同轴真空环隙零干涉",
        "cva": "双边 CVA 估值调整",
        "mov": "断路器 MOV 吸能",
        "idmt": "IDMT 反时限跳闸",
    }
    clean = re.sub(r"^[abj]_", "", key)
    parts = [p for p in clean.split("_") if p]
    zh_hits = [tokens[p.lower()] for p in parts if p.lower() in tokens]
    if zh_hits:
        dedup = list(dict.fromkeys(zh_hits))
        return " · ".join(dedup[:3])
    return clean.replace("_", " ")
