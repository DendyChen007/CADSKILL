---
name: cad-interior-drawing
description: 室内装修施工图（平面系统图、立面图、节点大样图）的 CAD 辅助绘制流程、制图标准，以及「设计规范知识库」（按国标/地方/分类索引对图纸做规范审查、答疑，引用必须给规范全称 + 编号 + 条文号 + 条文全文）。涉及 152 首层户型图集、浩森模板7-14 图层/HBA 尺寸样式、A2 参照图框、浩辰CAD 2020 出图。当用户要求画、改、检查室内装饰施工图，做规范审查 / 答规范疑问，给新规范入库，或说出「放立面图 / 放立面框 / 放立面框提示词」「放平面系统图 / 放平面框 / 放平面框提示词」时触发。
---

# 室内装修施工图 · CAD 辅助绘制 与 设计规范知识库

两个功能：**绘图**（05 平面系统图 8 张分图 / 06 立面图 / 07 节点大样图）；**规范知识库**（现行国标 / 消防 / 地方规范 + 图纸规范审查、答疑）。

## 技能工作流

> **首要规则（2026-12-29 用户定）**：本 skill 一旦介入，**不得手搓**——不用简化版、不临时自编做法，一律按 skill 的脚本、模板和清单执行；**缺少的东西（图框、图例、字体、底图、模板、样式、规范、参数等）让使用者投喂**，不自己造、不凑合、不硬画。

调用 `todo_write` 建待办；判任务类型后走对应流程：

| 用户给的 | 走哪条流程 | 先读 |
| --- | --- | --- |
| 画/改/检查室内装修施工图（识图、算尺寸、补标注） | 流程 A：绘图（0→5） | `references/01-制图标准.md`、`02-图纸关系与图层体系.md`、`12-平面系统图分图做法.md` |
| 画/改地面铺装图（地面铺设图） | 流程 A + 地面分图 SOP | `references/10-地面铺装图做法.md`（配合 `01` §九） |
| 放图例 / 图例表 / 图例块与文字 | 图例库（按用户指定项放图例块+文字） | `references/11-图例做法.md`、`scripts/legend_place.py` |
| 用户说「放立面图 / 放立面框 / 放立面框提示词」 | 流程 C：立面放框开工提问协议（0→4） | `references/08-开工提问协议.md`、`09-一页多题卡片.md` |
| 用户说「放平面系统图 / 放平面框 / 放平面框提示词」 | 流程 A + 放框协议（规则 27） | `references/12-平面系统图分图做法.md` §五、`scripts/plan_frames.py` |
| 用户要「一步到位」出整套平面系统图 + 尺寸定位 + 地面 + 立面框 | 流程 A + 一步到位（规则 31） | `references/12-平面系统图分图做法.md` §六、`scripts/plan_set.py`、`scripts/plan_dim.py`、`scripts/elev_frames.py` |
| 查规范、审图、答疑 | 流程 B：规范审查（0→6） | `references/05-规范审查流程.md`、`06-规范审查报告模板.md`、`references/standards/00-规范库总览.md` |
| 新规范入库、缺图表补录 | 规则 12 / 15 / 17 | `references/standards/分类索引/00-分类总览.md`、`references/standards/00-图表待补清单.md` |
| 图集做法 / 节点构造 | 规则 20 | `references/standards/分类索引/15_图集类/00-清单.md` |
| 问「在哪 / 怎么用」 | 直接答 | `README.md`、`使用教程.md` |

## 硬规则

1. **平台 / 副本**：浩辰CAD 2020 或 AutoCAD 2020；`scripts/dwg2dxf.ps1` 自动找本机 CAD（可用 `-CadExe` / `CAD_EXE` 指定）。不动原图与已打开的 CAD 窗口，只操作 `work/` 副本。
2. **最低出图标准**：05 平面系统图（8 张分图）+ 06 立面图（每房间 × A/B/C/D）+ 07 节点大样图。
3. **绘制顺序**：模型空间 1:1 按系统叠画（mm）→ 布局分图（A2 图框**以外部参照 XREF 附着，不复制** + 每分图一视口 + 视口冻结图层）→ 模型空间标注（对应尺寸层）。
4. **图层 / 尺寸样式**：按 `浩森模板7-14` 的图层命名（`专业-系统-说明`）与 `HBA_<比例>` 尺寸样式族（参数见 `01` §二；按需建层，不搬 184 个外来层）。
5. **比例 / 样式开工确认**：平面默认 1:50（`HBA_50`）、立面 1:30（`HBA_30`）、节点 1:3/4/5/10（`HBA_3`/`HBA_4` 按族参数补建）；后缀 = 比例，用户确认优先，**比例按底图视口实测**（175 测试 1:30）。
6. **图框 / 图名 / 图签**：A2 参照图框（**外部参照 XREF 附着到布局，不复制/不绑定/不炸开**）、一图框一分图；图名两行 MTEXT（图名 / `比例：1:xx`）放 `SH-Notes-图签&文字` 层，**下方配下划线 LINE（同层，55mm）**；图签平面 `TITLONE`、立面 `HBA-Drawing Title`（属性与做法见 `01` §四）。
7. **立面图名 = 平面布置图的房间名**（房间名在 `FF-TXT35-文字` 层）。
8. **文件命名**：`序号.户型/项目+图种.dwg`（如 `05.152首层户型平面系统图.dwg`）；共用图框/图例带 `——勿删`；交付不覆盖原图，新文件名顺延 `(1)(2)…`。
9. **尺寸口径**：单位 mm、底图量取、用户核对；标注尾数只取 0 或 5；净尺寸量 `FD-FINISHED-完成面`；门窗编号是土建洞口（dm），与完成面洞口不一致属正常（见 `01` §七）。
10. **不确定就说不确定；缺条件先问；不编。**
11. **接活先筛选、用选项问清**（`references/03-任务输入单.md`）：先判是否 CAD 图纸类，拆清图种 / 范围 / 动作；一次只问 1–2 个卡住动手的关键项，给 A/B/C 选项并标默认，不甩开放问题、不反复确认。开工四问：**建筑类型、项目所在地、图纸范围、输出方式**（地区不默认：先查图签，查不到就问）。流程 C 触发词命中时按规则 18 用**一张** `ask_user_question` 卡一页多题问齐，不受「一次只问 1–2 个」限制。
12. **规范引用铁律**：引用必须给「规范全称 + 编号 + 条文号 + 该条全文」，版本写清、强制级别分清（全文强制 / 强条 / 应 / 宜）；不凭记忆写条文。库里没有的先上建标库（http://www.jianbiaoku.com/ ，手机版 m.jianbiaoku.com）按名称/标准号检索、开条文页核全文，核到后按规则 15 入库（模板 `references/standards/_模板-规范文件.md`），下次先查库不再上网；查不到/看不全明说，不得编造。
13. **国标与地方分开**：`national/` 放国标/行标台账与速查，`local/<省>/` 放地方台账（索引 `local/00-地方标准总览.md`）；规范全文一律在 `分类索引/<类>/`。先国标底线，再按项目所在地叠加该省（只叠该省、更严从严、不得用地方否定国标强条、不套外省）。山东项目读 `local/山东/00-山东台账与要点.md`、江苏项目读 `local/江苏/00-江苏清单.md`。`○ 待学/待补` 的不得引用。
14. **分类索引（13 类）**：`references/standards/分类索引/` 是规范全文按类存放处：`01_防火类`、`02_民用通用类`、`03_住宅类`、`04_公建类`、`06_装修类`、`07_机电类`、`09_无障碍类`、`10_防水类`、`11_环境类`、`12_建筑其他行业标准及施工验收`、`13_制图类`、`14_地库类`、`15_图集类`（05/08 缺号）。每类 `<类>/00-清单.md` + 全文 md；总入口 `00-分类总览.md`。查规范顺序：`00-分类总览.md` → `00-清单.md` → 速查表筛候选 → 打开规范 md grep 条文号取全文 → 地方叠加 `local/<省>/`。
15. **新规范入库**：收到新规范先自己分析归类（名称、适用范围、条文，对照库内最接近规范），给出**建议分类 + 理由 + A/B/C 选项**（A=建议分类，可多选，分类名即规则 14 的 13 类；B=其他分类；C=先不入库），用户确认或已明说后按 `分类索引/00-分类总览.md` 入库（用户 md 包按类直接放入不用问；自录/未分类的确认后入对应类，旧格式摘录也可留 `national/`、`local/<省>/`；更新 `00-清单.md` + 台账 + 更新记录 + 跑 `scripts/standards_check.py`）。跨类规范只写一个正文 md，其他类列指针；不空着让用户自己分类。
16. **省 token、先查库**：工具调用批量；不重复读同一文件、不重复核已入库条文；回答先结论后细节，只引相关条文全文；取证不渲染无关图层/图纸。规范检索 `python scripts/search_std.py <条文号|--std 规范|--name 名称|--kw 词 [--syn]|--check [--region 省]>`；装了 `dsh-cad-kb` v0.6.1 插件可直接调 MCP `kb_std_search` / `kb_std_clause`（自动带图） / `kb_checklist`。版本/实施日期/现行状态类问题先读 `00-规范库总览.md` 台账，缺才联网并回填。解决完本轮问题后提醒用户「本轮新入库/新查的规范与条文清单」（全称+编号+条文号+来源+新建或补录+分类归属）。
17. **md 来源与缺图表**：库里的规范 md 来自用户 PDF 导出解析正文及消防规范网抓录（17 本含外链的规范表图已通过 `tools/fetch_web_figs.py` 离线转 webp 入库 `dsh-cad-kb` 插件，并建立 `URL/条文号/图号 → 页图` 映射）。桌面端查看条文详情或调 MCP `kb_std_clause` 时，已入库规范的示意图与 HTML 表格占位会自动内嵌/附带；仍遇到未收录图/表，联网搜原表或从原 PDF 截图识读，转成 md 文字表写回原占位处（表注写来源页），参考 `references/standards/00-图表待补清单.md`（`python scripts/table_gaps.py` 生成）。库里没有的规范仍要联网搜并按规则 12 引用，同时明确告诉用户「这本规范未下载转 md、未入库」。
18. **立面放框开工提问协议（只认触发词）**：用户明确说「放立面图」「放立面框」「放立面框提示词」（或明确要求按本协议做）时，先读 `references/08-开工提问协议.md` 走流程 C：**一次** DSH 原生 `ask_user_question` 把全部参数题放进同一张卡（一页多题、一次提交）问齐；**不要**拆多次调用、不要外部链接/网页表单/xlsx/Word/CSV 模板/Markdown 表 → 再要带空间名与方向名的平面布置图 → 读图后在模型空间只画立面框几何（本阶段不画标注、图名、图框）→ 另存单独文件，问存放位置（A 桌面 / B 用户给本地路径）。「一页多题」由本 skill 自带的 profile 本地插件 `dsh-ui-user-questions-onepage` 实现（**不是** DSH 默认行为；见 `references/09-一页多题卡片.md`）；流程 C 发起卡片前先跑 `scripts/install_onepage_plugin.ps1 -CheckOnly`，未装且用户同意后再装并提醒完全重启。用户没说触发词、也没要求画立面时，协议不生效，按用户具体要求办。参数题内容见 `08`。
19. **图例库**：用户说「放图例 / 把图例块和文字放到指定位置 / 按指定要求放图例项」时先读 `references/11-图例做法.md`，按 7 张图例表清单（墙体 / 地面铺装 / 灯具 / 综合天花 / 开关 / 强弱电 / 给排水）取项；放图例统一用 `python scripts/legend_place.py place <target.dxf> --legend <表名> --items <项名,...> --at X,Y --out <out.dxf>`（整表 `--whole`），块定义从源 DWG 复制、文字样式/字高/图层按源（DDC-标准、SH-Notes-图签&文字、正文 2.0/表头 2.5/CL 0.83），改完必须回读核对块 INSERT + 文字。源文件与 manifest、预览图在 `references/examples/`（原图不动）；项名与清单对不上就问，不自造图标。
20. **给图集做法（图片不存本地 skill）**：用户问做法/构造/节点时**必须先搜 `分类索引/15_图集类/00-清单.md`** → 打开对应图集 md，给**文字做法 + 图片做法**：文字取图集号/页码/编号/各层构造与说明；图片统一放独立插件 `dsh-cad-kb`（v0.6.1，7 个 MCP 工具 `kb_list / kb_search / kb_page / kb_status / kb_std_search / kb_std_clause / kb_checklist`；数据 `%LOCALAPPDATA%\dsh-cad-kb\data`；桌面应用「规范图集搜索」）。md 已给图集号+页号的先 `python scripts/atlas_kb.py <图集号> <图集页号>` 换算插件页码 → `kb_page <集合id> <页码>`；认不出页号再 `kb_search` 或 `atlas_kb.py <图集号> --kw 关键词` → `kb_page` 取图 → `read_image` 看过后在回复里**直接给该页图片** `![]()`；插件没收录的用 `scripts/atlas_pdf2md.py <pdf> --pages <页> --out <外部目录或默认临时目录>` 现转单页 jpg，或走建标库/联网找页图，找不到明说「图没取到」。作废图集（02J915、15J403-1 等）不得作现行做法依据，提示用替代版（如 22J403-1）。已入插件清单（72 集合、4052 页）见 `references/standards/00-图表待补清单.md` 第三节。
21. **地面铺装图一步到位（2026-12-25 用户要求）**：画地面铺装图**不允许**反复试错纠错。开工先通读 `references/10-地面铺装图做法.md` 和 `01` §九，把底图一次核对清（房间边界、绿色完成面、门洞、地漏、笔刷图案、起铺点条件），按规则一次配好填充（自定义 pattern 定义整份复制）、门槛石 8 矩形、起铺点与 QIPU 符号、尺寸链与文字避让、找坡块、标高、材质索引、视口冻结、图签比例；出图前一次性跑完回读自检，通过才交付。**不得把未自检的中间版交给用户反复提意见。**
22. **地面铺装图通用工具（2026-12-25 通用化）**：换新空间/新底图用三步脚本，不改 build_floor.py：①`python scripts/floor_extract.py --dxf work\xx\底图.dxf --out work\xx\extract.json`（自动识图：房间多边形/完成面 clip/起铺点/门洞/地漏）；②`python scripts/floor_config.py --extract work\xx\extract.json --dxf work\xx\底图.dxf --out work\xx\config.json`（生成 config 骨架）；③人工复核 config（**必须**：房间边界、起铺点与箭头、slopes 地漏清单、materials、elevations、thresholds.doors、shower_specs）→ `python scripts/floor_plan.py --config work\xx\config.json --out-dxf work\xx\ground.dxf` → 渲染/回读自检 → 交付。配置字段与 05.127 回归见 `references/10-地面铺装图做法.md` §10；笔刷定义 `references/examples/brush.dxf`。
23. **05 平面系统图八张分图已固化（2026-12-29）**：画/改 05 平面系统图时直接读 `references/12-平面系统图分图做法.md` 按图施工，**同时读 `references/10-地面铺装图做法.md`**，按其中已积累的绘图经验（完成面优先、起铺点与切砖 ≥1/3、笔刷自定义图案整份复制、门槛石 4 边、尺寸链与文字避让、找坡/标高/材质索引、视口冻结、回读自检）一起执行；**不每次调取 152 户型原始记录**；152 整套绘图逻辑已固化在 12、10、02、07、14 里，必须掌握并按它画。
24. **全局规则：图层颜色用 ByLayer（2026-12-29 用户定）**：图元颜色一律设为**随层（ByLayer）**，不要在实体上写死颜色；**不要把 ByLayer 等同于固定数值 256**，以「随层/ByLayer」为准，不写死数值。图层颜色按浩森模板 / 用户确认设置。仅当用户明确指定某图元或块固定颜色（如色块、图例块、块内属性）才可例外。
25. **152 整套图纸绘图大框架已全部转 md（2026-12-29）**：画 05 / 06 / 07 整套装饰施工图，**先读 `references/14-152整套图纸绘图框架.md` 定大框架**（一个模型 → 三组图 05 八分图 / 06 立面 11 空间四向 / 07 装饰节点 → 布局 A2 视口冻结 → 模型空间 HBA 标注），再按图种读 12 / 10 / 08 / 01 / 02 / 04 / 13。**152 整套绘图逻辑必须掌握、按它画，但不每次调取 152 原始记录。**
26. **布局图框一律外部参照（XREF）附着（2026-12-29 用户定）**：布局里的 A2 图框（`A2参照图框——勿删.dwg`）**必须用外部参照（XREF）附着到布局**，不是复制/插入/绑定/炸开进图纸；不得把图框实体或图框块复制到模型空间或布局。一图框一分图；XREF 用相对路径、源文件随套提供；交付/出图保留 XREF 关系，不绑定。CAD 用 `XATTACH`/`-XREF`；ezdxf 建带 XREF 标志（BLOCK flags 含 4）的空块定义、设 xref 路径，再在布局 INSERT 该块引用。
27. **「放平面系统图 / 放平面框」放框协议（2026-12-29 用户定）**：命中关键词时先读 `references/12-平面系统图分图做法.md` §五，用 `python scripts/plan_frames.py <in.dxf> --out <out.dxf>`：以平面布置图 XREF 图框为源，在布局里往后（+X）复制 **8 张分图框**，**间距 15mm**（A2 宽 594 → 步距 609）；连同图名图号属性块（`图号2` / `图名`）、图签 `TITLONE`、图名 MTEXT、**下划线 LINE** 一起复制；图号尾号 `-01` 起顺延（前缀沿用源图号；超过 8 张继续 `-09`…不设上限，图名/SREFF 按标准顺序循环）；图名按 1 平面布置图 → 2 平面尺寸定位图 → 3 地面铺设图 → 4 天花布置图 → 5 灯具定位图 → 6 开关连线图 → 7 强弱电点位图 → 8 给排水定位图（源图名带「奇数层」等前缀自动沿用）；`TITLONE.SREFF` 依次 FF/FD/FC/RC/CL/CG/EM/WA；**比例按底图视口**（`--scale 1:30` / 1:50，源图框那套不动）；**图框始终 XREF，不绑定/不炸开**；已有 8 张跳过（`--force` 重做），已有同号分图挪到对应槽位并更新图名。**新分图视口中心 = 底图 VP2 中心 + 609×i**（不用图框中心 `frame.x+297`，会偏 32mm）；**图名 MTEXT 宽度给够不折行**（平面尺寸定位图/地面铺设图 39.6、强弱电 51.59、其余 29.57），下划线 55mm 随图名；**布局外但内容在源图框内的附带块（`zhouxianchicun`、`zhouxian1`）随框复制**（`--frame-height 420`）；**所有分图视口锁定**（`flags |= 0x4000`）；**门扇图层 `DS-Doors-门板` / `DS-Doorswings-门轨迹线` 仅第一张平面布置图显示，VP3 起冻结**；灯具/开关/强弱电/给排水视口 `FF-Furn-活动家具` 用**视口颜色覆盖 251** 淡显。脚本只改 DXF 副本，DWG 用 CAD 另存回。
28. **skill 介入首要规则：不得手搓，缺东西让使用者投喂**——同本条开头的首要规则（2026-12-29 用户定）。
29. **图框字体缺失（2026-12-29 用户 m02892）**：A2 参照图框 `A2参照图框——勿删.dwg` 的 `HS_中` 样式与主图里 XREF 绑定遗留的嵌套样式 `<图框名>(1)$0$HS_中` 若引用 `0tssdeng.shx` / `0hztxt.shx`（Fonts 里只有不带 0 前缀的 `tssdeng.shx` / `hztxt.shx`），**把这两个样式的字体改成 `tssdeng.shx` + 大字体 `hztxt.shx`**（`HSTK_微黑` → `msyh.ttc`）；图框文件本身和主图两处都要改。**不改 acad.fmp / FONTALT / 注册表映射**，只改图纸文字样式；改前备份、改后回读验证样式字体、再交新版本 DWG。
30. **后台 CAD 用完必须关掉（2026-12-29 用户 m03152）**：每次后台自动化（`accoreconsole.exe`、COM `AutoCAD.Application`、`dwg2dxf.ps1` 起的 CAD）跑完，**立即结束自己起的 CAD 进程**（accoreconsole 的 QUIT 会挂起 → 跑完 `Stop-Process`；COM 改完 `acad.Quit()` 退出），只保留用户自己开的 CAD；关之前确认不是用户的文档/实例。
31. **一步到位（2026-12-29 用户 m03503/m03508）**：用户要「一步到位、高效、交付级」出整套图时，不许再一个个手写专用脚本，按下面的通用流水线一次跑完并回读自检：
   - 05 平面系统图全套（放 8 框 + 8 视口 + 图名/图签/下划线 + 尺寸标注）：`python scripts/plan_set.py <底图.dxf> --out <out.dxf>`；交付级尺寸给 `--dims-spec dims.json`（auto 模式按完成面段/断点/门洞缺口自动标，对齐式断点识别不到会漏，见 `12` §六）。比例自动按底图 VP2 视口实测（175=1:30 → `HBA_30`、图名 `1:30`）。
   - 尺寸标注口径（05.127 实测）：完成面段分链（`--offset 250`，在完成面外侧/房间内侧）、总尺寸 `--total-offset 550`（上/下内缩、左外置 340）、门洞缺口 20~3000 补标（800/900 等）、`--min-len 80` 纳 80.5 小段、非 0/5 尾数入 `skipped_non5` 不标；默认清掉该层旧标注。
   - 地面铺设图：仍走 `floor_extract.py` → `floor_config.py` → 人工复核 → `floor_plan.py`（规则 22、`10` §10）；`floor_plan.py` 依赖 `shapely`（缺则 `pip install shapely -i https://pypi.tuna.tsinghua.edu.cn/simple`，默认源会超时）。
   - 立面框：`python scripts/elev_frames.py --config elev_cfg.json`（按 `08` 协议字段：origin/spacing/items{name,dir,wl,wr,width,height,t_top,t_bottom,ff,turns,door{x1,x2,h}}，只画框几何，不画标注/图名/图框）。
   - 交付前仍走流程 A 第 5 步硬门槛：渲染目视 → 转 DWG → 回读 DXF 校验 → `dxf_audit.py` / `annot_blocks.py audit` → `04` 清单 → 关后台 CAD。
   - **149 户型补充（2026-12-30）**：旧层底图放 8 框要映射公共层（墙 WALL、家具 FF-Furn 等），AP-02..08 视口 `frozen=全部层−可见层`（不含 0/Defpoints）；**淡显三层**（`FF-Fixt-固定家具`、`FF-Fixt-固定洁具`、`FF-Furn-活动家具`）自第 5 张（灯具定位图，VP id=6）起 ACI 251、不冻结，第 4 张及之前冻结；地面：玄关并入客餐厅同一 800 网格（砖线跨区连续）、地板房间 clip 有洞时 `fill.style=0`（NESTED）、飘窗台石材按项目要求填并标索引（不写死）；`floor_extract --room-keys` 要显式列全房间名（默认缺「次卧一/次卧二/封闭阳台」）；FD-DIM 端点用 `FD-FINISHED-完成面` 顶点/转折点与窗洞牙口点（不是 WINDOW 块 bbox）、总宽/总深补标、端点 0/5 吸附（量测=显示 `text='<>'`）；材质标签列按就近侧；详 `07` 2026-12-30 条。

## 流程 A：绘图（0 → 5）

0. 开工先读 `references/14-152整套图纸绘图框架.md`（大框架）、`01-制图标准.md`、`02-图纸关系与图层体系.md`、`07-识图绘图复盘与经验.md`；**画 05 平面系统图时再加读 `references/12-平面系统图分图做法.md` 和 `references/10-地面铺装图做法.md`**；地面铺装图加读 `10`，放图例加读 `11`，放框加读 `12` §五。
1. 筛选问清、填单（`references/03-任务输入单.md`）：图种 / 范围 / 动作 / 比例与样式 / 交付。
2. 底图 DWG 复制到 `work/` → `scripts/dwg2dxf.ps1` 转 DXF；Python 3.10+、ezdxf（缺则按 `scripts/requirements.txt` 装）。
3. 识图：`python scripts/plan_digest.py work\xx.dxf -o work\xx.digest.md`（摘要 + 同名 .json）；细项 `dxf_probe.py` / `dim_probe.py`；模板 `template_probe.py`（`work/template.dxf`）。
4. 画 / 改：模型归层（可用 `scripts/cad_edit.py` 按浩森模板建层/样式/归层）→ 布局（A2 图框 XREF 附着；视口、冻结图层、图名+下划线、图签）→ 模型空间标注（`HBA_<比例>`，可先用 `scripts/plan_dim.py --dry-run` 预览合规 0/5 尾数标注）。
5. **自检与交付（硬门槛，缺一不可）**：渲染整框 PNG（视口范围）→ `read_image` 目视 → 转 DWG（accoreconsole / CAD 另存）→ **回读 DWG 成 DXF 再校验**（`dwg2dxf.ps1`）→ `python scripts/dxf_audit.py work\xx.dxf --scale <比例> --preview work\xx.audit.html` → `python scripts/annot_blocks.py audit work\xx.dxf` 重叠 0 → 逐条过 `references/04-自检清单.md` → 关掉自己起的后台 CAD → 交付汇报（文件与大小 / 改动与待确认 / 自检与风险）。**未过自检不得交付。**
6. 复盘：交付后 5 分钟内往 `07` 补一条（耗时 / 卡点 / 图纸特征 / 改了哪条规则或脚本），能固化的立刻改 SKILL / references / scripts。

## 流程 B：规范审查（0 → 6）

0. 读 `references/05-规范审查流程.md`、`06-规范审查报告模板.md`、`references/standards/00-规范库总览.md`。
1. 筛任务：建筑类型、地区、审查对象、**复核范围（必须请用户指定/确认：图种、专业、部位、条文范围、深度）**、输出——缺的才问；范围没指定先问，不自行假定；默认只审查（不直接改图）；地区不默认。
2. 读图取证：DWG→DXF→Python 读；记图面依据；净尺寸用 `FD-FINISHED`；门洞编号（如 FM乙1124）= 原土建洞口 dm，做「原土建洞口 ↔ 门洞编号 ↔ 完成面洞口」三方对应，差值正常不得当矛盾；空间名按规范术语核对；未标注写「无法判定」。
3. 选依据：`search_std.py --name/--kw` 定位规范 →（必要时 `分类索引/00-分类总览.md` → `<类>/00-清单.md`）→ 速查表 `national/06-国标检查项速查表.csv` + `local/00-地方检查项速查表.csv` → `search_std.py <条文号> --body` 取全文 → 地方叠加 `local/<省>/`；主动语义检索（同义扩展词只是示例：前室/疏散门/净宽/防滑…；按用户指定的复核范围和图面实际构件扩展，不当固定清单）。
4. 分级 🔴强条 / 🟠一般条文 / 🟡疑似 / 🔵建议 / 🟢已符合（抽查）；跨专业只提示需专业复核。
5. 报告按 `06` 模板，对话先结论；新核条文按规则 12/15 入库并汇报。
6. 图纸实战补充：图签常不写所在地 → 必须问；装修图与土建图空间名不一致要说明以谁为准；先给全文强制（GB 55xxx）结论再补地方口径。

## 流程 C：立面放框开工提问协议（0 → 4，仅触发词命中）

> 只有用户明确说「放立面图」「放立面框」「放立面框提示词」或要求按本协议做时才走这里；没命中就按用户具体要求，不启用本协议。全文模板见 `references/08-开工提问协议.md`。

0. 读 `references/08-开工提问协议.md`、`references/01-制图标准.md` §八；一页多题插件见 `references/09-一页多题卡片.md`。
1. **一张卡一页问齐**：先跑 `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install_onepage_plugin.ps1 -CheckOnly`——退出码 0 直接发起；退出码 2 先告诉用户「一页多题卡片需要装本 skill 自带的小插件并重启 DSH」，用户同意后再安装并提醒完全退出（含托盘）重启；用户不装也照常把 10 题放进一次调用。卡片只调一次 `ask_user_question`，把 08 步骤1 的 10 题放进同一个 `questions` 数组（多题同页、一次提交；只有左右墙厚 WL/WR 两题设「自动识别」选项）。**不要**拆多次调用、不发外部链接/网页表单、不生成 xlsx/Word/CSV 模板、不贴 Markdown 表。按 `answers` 的 `selected`/`custom` 取值；跳过不算缺项，未答（pending）不等于跳过。默认 `BS-Walls-墙体` 随层、板 SOLID 填充 `BS-Dorp Board-降板` 颜色 253、完成地面线 0 层颜色 5、转折线 0 层颜色 2；用户给的优先。缺项只补问缺的（仍放一次调用里）。
2. **要平面布置图**：参数与图层颜色确认后，向用户要带空间名称 + 方向名称的具体平面布置图（DWG/DXF）；没带就先让用户补，不猜。
3. **识图**：平面图副本 → `scripts/dwg2dxf.ps1 -CadExe 'C:\Program Files\浩辰软件\浩辰CAD2020\gcad.exe'` → `scripts/plan_digest.py` 等读出净宽、转折、门洞位置；只有左右墙厚有「自动识别」选项，选了「自动识别」的在这里按本立面左右量取；缺项问用户。
4. **模型空间只画立面框几何**：按 01 §八 口径与图层颜色落图；不画尺寸标注、图名、图框/图签、视口、家具、洁具、门扇、窗。回读自检 → 另存单独文件（原文件名加序号）→ 只问存放位置两个选项：A 桌面（默认）／B 用户给本地路径。

## 05 平面系统图 8 张分图（1:50）

平面布置图 · 平面尺寸定位图 · 地面铺设图 · 天花布置图 · 灯具定位图 · 开关连线图 · 强弱电点位图 · 给排水定位图（2026-12-29 用户定顺序，四处文档统一）

逐张做法（视口显示/冻结图层、画什么、标注层与尺寸、文字说明、自检）见 `references/12-平面系统图分图做法.md`；画平面系统图时**同时读 `references/10-地面铺装图做法.md`**；直接按 12 + 10 + 01/02/07/14 开工，**不每次调取 152 原始记录**。

## 目录（要点）

```
references/  01–14 十四份文档（07=复盘与经验、10=地面铺装图做法 SOP、11=图例库与放置、12=平面系统图分图做法、13=浩森模板总表、14=152 整套图纸绘图框架） · examples/（图例学习.dwg + manifest + 7 张预览、CAD材质填充笔刷版.dwg + brush.dxf + 映射表、floor_05.127_build_floor.py 地面铺装图参考实现） · 浩森模板_*.csv · standards/（00-规范库总览.md、分类索引/、national/、local/）
scripts/     dwg2dxf.ps1 plan_digest.py dxf_audit.py cad_edit.py plan_dim.py plan_set.py elev_frames.py dxf_probe.py dim_probe.py template_probe.py annot_blocks.py block_semantics.py floor_extract.py floor_config.py floor_plan.py legend_place.py plan_frames.py _paths.py search_std.py table_gaps.py standards_check.py skill_selftest.py atlas_pdf2md.py atlas_search.py atlas_kb.py install_onepage_plugin.ps1 README.md
assets/      dsh-ui-user-questions-onepage/（一页多题卡片插件，随 skill 附带，装法见 09）
templates/   图框/图例源文件说明（原件随项目提供）
```

## 使用说明

- **首次使用**：不等用户问，先主动把 `使用教程.md`（三节全文）发出来，再干活。
- **触发**：说「绘制平面系统图」「画/改这套图的平面系统图」「按规范审这张图」「12J304 地面怎么做 / 给我图集做法」「放立面框」「放平面系统图 / 放平面框」都会进本 skill；也可 `/cad-interior-drawing`。
- **工作目录**：`<skill>\work`（或 `-WorkDir` / 环境变量 `CAD_WORK`），绘图脚本统一走 `scripts/_paths.py`；副本、中间文件、输出都放这里，不写死机器路径。
- **常用命令**（细节见 `scripts/README.md`）：
  - 规范检索：`python scripts/search_std.py 5.5.2 --std GB50016 --body`
  - 出图自检：`python scripts/dxf_audit.py work\xx.dxf --scale 50 --preview work\xx.audit.html`
  - 标注预览：`python scripts/plan_dim.py work\xx.dxf --scale 50 --dry-run`
  - 图集页号换算：`python scripts/atlas_kb.py 12J502-2 A30`（`--kw` 兜底）
  - 动态块识别：`python scripts/block_semantics.py digest work\xx.dxf --layout 布局1 --limit 20`
  - 纸面重叠：`python scripts/annot_blocks.py audit work\xx.dxf`
  - 放平面系统图/放平面框：`python scripts/plan_frames.py work\05.dxf --out work\05_frames.dxf`（规则 27、`12` §五）
  - 一步到位（放框+8 视口+图名+尺寸）：`python scripts/plan_set.py work\05.dxf --out work\05_set.dxf`（规则 31、`12` §六；交付级尺寸加 `--dims-spec work\dims.json`）
  - 尺寸标注单独跑：`python scripts/plan_dim.py work\05.dxf --scale auto --out work\05_dim.dxf`
  - 立面框几何：`python scripts/elev_frames.py --config work\elev_cfg.json`（`08` 协议字段）
  - 地面铺装图三步：`floor_extract.py` → `floor_config.py` → 复核 config → `floor_plan.py`（`10` §10）
  - 图例：`python scripts/legend_place.py list [--legend 灯具图例]`；`place work\xx.dxf --legend 灯具图例 --items 嵌入式筒灯,嵌入式射灯 --at 4300,-600 --out work\xx_out.dxf`
  - 一页多题插件检查：`powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install_onepage_plugin.ps1 -CheckOnly`
  - 技能自检：`python scripts/skill_selftest.py`；规范库自检 `python scripts/standards_check.py`；缺图表清单 `python scripts/table_gaps.py`

## 异常处理与禁止事项

- **错误处理**：图 / DXF 读不出、CAD 转换失败、缺参数、平面图没带空间名或方向名 → 停下来说明缺什么、问使用者，不猜不编。
- **禁止事项**：不编造尺寸 / 条文 / 图面内容；不预设或沿用示例数值；不覆盖原图与示例；未命中触发词时不启用 08 开工提问协议；不擅自改使用者确认过的图层 / 颜色 / 参数；不手搓简化版。

## 待补

- 待补原文：JGJ/T 304-2013、JGJ 76-2019、JGJ 64-2017、JGJ 58-2008、GB/T 50103-2010、GB/T 50002-2013、JGJ/T 67-2019 正文、山东 DB37/T 5320-2025 / DB37/T 5157-2020 / DB37/5026-2022、江苏 DGJ32/J 99-2010 剩余章；图表见 `standards/00-图表待补清单.md`（○ 待补不得引用）。
- 新项目开工前问清：底图/户型/图号、图签 SHEETNO 填法、交付格式与存放位置。
