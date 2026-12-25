---
name: cad-interior-drawing
description: 室内装修施工图（平面系统图、立面图、节点大样图）的 CAD 辅助绘制流程、制图标准，以及「设计规范知识库」（按国标/地方/分类索引对图纸做规范审查、答疑，引用必须给规范全称 + 编号 + 条文号 + 条文全文）。涉及 152 首层户型图集、浩森模板7-14 图层/HBA 尺寸样式、A2 参照图框、浩辰CAD 2020 出图。当用户要求画、改、检查室内装饰施工图，做规范审查 / 答规范疑问，给新规范入库，或说出「放立面图 / 放立面框 / 放立面框提示词」时触发。
---

# 室内装修施工图 · CAD 辅助绘制 与 设计规范知识库

两个功能：**绘图**（05 平面系统图 8 张分图 / 06 立面图 / 07 节点大样图）；**规范知识库**（现行国标 / 消防 / 地方规范 + 图纸规范审查、答疑）。

## 技能工作流

调用 `todo_write` 建待办；判任务类型后走对应流程：

| 用户给的 | 走哪条流程 | 先读 |
| --- | --- | --- |
| 画/改/检查室内装修施工图（识图、算尺寸、补标注） | 流程 A：绘图（0→5） | `references/01-制图标准.md`、`02-图纸关系与图层体系.md` |
| 画/改地面铺装图（地面铺设图） | 流程 A + 地面分图 SOP | `references/10-地面铺装图做法.md`（配合 `01` §九） |
| 放图例 / 图例表 / 图例块与文字 | 图例库（按用户指定项放图例块+文字） | `references/11-图例做法.md`（源 `references/examples/图例学习.dwg`、`图例学习_manifest.json`、`scripts/legend_place.py`） |
| 用户说「放立面图 / 放立面框 / 放立面框提示词」 | 流程 C：立面放框开工提问协议（0→4） | `references/08-开工提问协议.md` |
| 查规范、审图、答疑 | 流程 B：规范审查（0→6） | `references/05-规范审查流程.md`、`06-规范审查报告模板.md`、`references/standards/00-规范库总览.md` |
| 新规范入库、缺图表补录 | 规则 12 / 15 / 17 | `references/standards/分类索引/00-分类总览.md`、`references/standards/00-图表待补清单.md` |
| 图集做法 / 节点构造 | 规则 20 | `references/standards/分类索引/15_图集类/00-清单.md` |
| 问「在哪 / 怎么用」 | 直接答 | `README.md`、`使用教程.md` |

## 硬规则

1. **平台 / 副本**：浩辰CAD 2020 或 AutoCAD 2020；`scripts/dwg2dxf.ps1` 自动找本机 CAD（可用 `-CadExe` / `CAD_EXE` 指定）。不动原图与已打开的 CAD 窗口，只操作 `work/` 副本。
2. **最低出图标准**：05 平面系统图（8 张分图）+ 06 立面图（每房间 × A/B/C/D）+ 07 节点大样图。
3. **绘制顺序**：模型空间 1:1 按系统叠画（mm）→ 布局分图（A2 图框 + 每分图一视口 + 视口冻结图层）→ 模型空间标注（对应尺寸层）。
4. **图层 / 尺寸样式**：按 `浩森模板7-14` 的图层命名（`专业-系统-说明`）与 `HBA_<比例>` 尺寸样式族（参数见 `01` §二；按需建层，不搬 184 个外来层）。
5. **比例 / 样式开工确认**：平面默认 1:50（`HBA_50`）、立面 1:30（`HBA_30`）、节点 1:3/4/5/10（`HBA_3`/`HBA_4` 按族参数补建）；后缀 = 比例，用户确认优先。
6. **图框 / 图名 / 图签**：A2 参照图框、一图框一分图；图名两行 MTEXT（图名 / `比例：1:xx`）放 `SH-Notes-图签&文字` 层；图签平面 `TITLONE`、立面 `HBA-Drawing Title`（属性与做法见 `01` §四）。
7. **立面图名 = 平面布置图的房间名**（房间名在 `FF-TXT35-文字` 层）。
8. **文件命名**：`序号.户型/项目+图种.dwg`（如 `05.152首层户型平面系统图.dwg`）；共用图框/图例带 `——勿删`。
9. **尺寸口径**：单位 mm、底图量取、用户核对；标注尾数只取 0 或 5；净尺寸量 `FD-FINISHED-完成面`；门窗编号是土建洞口（dm），与完成面洞口不一致属正常（见 `01` §七）。
10. **不确定就说不确定；缺条件先问；不编。**
11. **接活先筛选、用选项问清**（`references/03-任务输入单.md`）：先判是否 CAD 图纸类，拆清图种 / 范围 / 动作；一次只问 1–2 个卡住动手的关键项，给 A/B/C 选项并标默认，不甩一堆开放问题、不反复确认。开工四问：**建筑类型、项目所在地、图纸范围、输出方式**（地区不默认：先查图签，查不到就问；未确认写「按国标；地方口径待确认」）。流程 C 触发词命中时按规则 18 用**一张** `ask_user_question` 卡一页多题问齐，不受本条「一次只问 1–2 个」限制。
12. **规范引用铁律**：引用必须给「规范全称 + 编号 + 条文号 + 该条全文」，版本写清、强制级别分清（全文强制 / 强条 / 应 / 宜）；不凭记忆写条文。库里没有的先上建标库（http://www.jianbiaoku.com/ ，手机版 m.jianbiaoku.com）按名称/标准号检索、开条文页核全文，核到后按规则 15 入库（模板 `references/standards/_模板-规范文件.md`），下次先查库不再上网；查不到/看不全再与用户沟通，不得编造。
13. **国标与地方分开**：`national/` 放国标/行标台账与速查，`local/<省>/` 放地方台账（索引 `local/00-地方标准总览.md`）；规范全文一律在 `分类索引/<类>/`。先国标底线，再按项目所在地叠加该省（只叠该省、更严从严、不得用地方否定国标强条、不套外省）。山东项目读 `local/山东/00-山东台账与要点.md`、江苏项目读 `local/江苏/00-江苏清单.md`。`○ 待学/待补` 的不得引用。
14. **分类索引（2026-12-20 用户定，替代原业态分类）**：`references/standards/分类索引/` 是规范全文按类存放处，共 13 类：`01_防火类`、`02_民用通用类`、`03_住宅类`、`04_公建类`、`06_装修类`、`07_机电类`、`09_无障碍类`、`10_防水类`、`11_环境类`、`12_建筑其他行业标准及施工验收`、`13_制图类`、`14_地库类`、`15_图集类`（编号沿用用户给定，05/08 缺号）。每类一个文件夹：`<类>/00-清单.md` + 该类规范全文 md；总入口 `00-分类总览.md`；旧格式摘录 md 头部有 `| 分类 |`。查规范顺序：读 `00-分类总览.md` → 选 `00-清单.md`（可多选）→ 速查表筛候选 → 打开规范 md grep 条文号取全文 → 地方叠加 `local/<省>/`。
15. **新规范入库（2026-12-20 用户要求）**：收到新规范先自己分析归类（看名称、适用范围、条文，对照库内最接近的规范），给出**建议分类 + 理由 + A/B/C 选项**（A=建议分类，可多选；分类名即规则 14 的 13 类；B=其他分类；C=先不入库），用户确认或已明说后按 `分类索引/00-分类总览.md` 入库（规范全文 md 放 `分类索引/<类>/`——用户 md 包按类直接放入不用问；自录/未分类的按建议+选项确认后入对应类，旧格式摘录也可留 `national/`、`local/<省>/`；更新 `00-清单.md` + 台账 + 更新记录 + 跑 `scripts/standards_check.py`）。跨类规范只写一个正文 md，其他类列指针不重复抄；不空着让用户自己分类。
16. **省 token、先查库**：工具调用批量；不重复读同一文件、不重复核已入库条文；回答先结论后细节，只引相关条文全文；取证不渲染无关图层/图纸，同项目证据存 `review*/` 复用。规范检索用 `python scripts/search_std.py <条文号|--std 规范|--name 名称|--kw 词 [--syn]|--check [--region 省]>`（已支持加粗/纯编号/中文条文 3 种格式与 138 条速查表）；若已安装 `dsh-cad-kb` v0.6.1 插件，也可直接调 MCP `kb_std_search` / `kb_std_clause`（自动带图） / `kb_checklist`（速查表）；版本/实施日期/现行状态类问题先读 `00-规范库总览.md` 台账，缺才联网并回填。解决完本轮问题后提醒用户「本轮新入库/新查的规范与条文清单」（全称+编号+条文号+来源+新建或补录+分类归属）。
17. **md 来源与缺图表**：库里的规范 md 来自用户 PDF 导出的解析正文（带图片占位链接）及消防规范网抓录（17 本含外链的规范表图已通过 `tools/fetch_web_figs.py` 离线转 webp 入库 `dsh-cad-kb` 插件，并建立 `URL/条文号/图号 → 页图` 映射）。在桌面端查看条文详情或调 MCP `kb_std_clause` 时，已入库规范的示意图与 HTML 表格占位会自动内嵌/附带；若仍遇到未收录图/表，联网搜原表或从原 PDF 截图识读，转成 md 文字表写回原占位处（表注写来源页），并参考 `references/standards/00-图表待补清单.md`（`python scripts/table_gaps.py` 生成）。库里没有的规范仍要联网搜并按规则 12 引用，同时明确告诉用户「这本规范未下载转 md、未入库」。
18. **立面放框开工提问协议（只认触发词）**：用户明确说「放立面图」「放立面框」「放立面框提示词」（或明确要求按本协议做）时，先读 `references/08-开工提问协议.md` 走流程 C：先用**一次** DSH 原生 `ask_user_question` 调用，把全部参数题放进同一张卡（一页多题、一次提交）问齐板厚（上/下）、层高（底板上侧边线至顶板上侧）、两侧墙宽、地面完成厚度、门洞尺寸 + 图层颜色（默认同 01 §八，用户指令优先）；**不要**拆成多次调用逐题问、不要发外部链接或本地网页表单，也不要 xlsx/Word/CSV 模板或 Markdown 表 → 再要带空间名与方向名的具体平面布置图 → 读图后在模型空间只画立面框几何（本阶段不画标注、图名、图框）→ 另存单独文件，问存放位置（A 桌面 / B 使用者给本地路径）。「一页多题」由本 skill 自带的 profile 本地插件 `dsh-ui-user-questions-onepage` 实现（**不是** DSH 默认行为；见 `references/09-一页多题卡片.md`）；流程 C 发起卡片前先跑 `scripts/install_onepage_plugin.ps1 -CheckOnly`，未装且用户同意后再装并提醒完全重启。用户没说这些触发词、也没要求画立面时，协议不生效，按用户具体要求办。
19. **图例库（2026-12-25 吸收 `图例学习.dwg`）**：用户说「放图例 / 把图例块和文字放到指定位置 / 按指定要求放图例项」时，先读 `references/11-图例做法.md`，按其中的 7 张图例表清单（墙体 / 地面铺装 / 灯具 / 综合天花 / 开关 / 强弱电 / 给排水）取项；放图例统一用 `python scripts/legend_place.py place <target.dxf> --legend <表名> --items <项名,...> --at X,Y --out <out.dxf>`（整表 `--whole`），块定义从源 DWG 复制、文字样式/字高/图层按源（DDC-标准、SH-Notes-图签&文字、正文 2.0/表头 2.5/CL 0.83），改完必须回读核对块 INSERT + 文字。源文件与 manifest、预览图在 `references/examples/`（原图不动）；用户后续指定「哪张表的哪些项放到哪」时，项名与清单对不上就问，不自造图标。
20. **给图集做法（图片不存本地 skill）**：用户问做法/构造/节点时**必须先搜 `分类索引/15_图集类/00-清单.md`** → 打开对应图集 md，给**文字做法 + 图片做法**：文字取图集号/页码/编号（如 12J304 地面 DA1…）/各层构造与说明。图片统一放独立插件 `dsh-cad-kb`（v0.6.1，提供 `kb_list / kb_search / kb_page / kb_status / kb_std_search / kb_std_clause / kb_checklist`；数据在 `%LOCALAPPDATA%\dsh-cad-kb\data`；图集 PDF 用插件内 `tools\kb_pack.py` 打包入库，外链规范表图用 `tools\fetch_web_figs.py` 离线入库；桌面应用「规范图集搜索」）：md 已给图集号+图集页号的，先 `python scripts/atlas_kb.py <图集号> <图集页号>` 定到插件页码（如 `atlas_kb.py 12J502-2 A30` → `collection=12J502-2 page=45`）→ 直接 `kb_page <集合id> <页码>`；认不出页号（扫描件/OCR 缺页脚）再 `kb_search` 找页，或 `atlas_kb.py <图集号> --kw 关键词` 找候选页 → `kb_page` 取图 → `read_image` 看过后在回复里**直接给该页图片** `![]()`；插件没装/没收录的，用 `scripts/atlas_pdf2md.py <pdf> --pages <页> --out <外部目录或默认系统临时目录>` 现转单页 jpg，或走建标库/国标电子书库/联网找页图，找不到明说「图没取到」。作废图集（02J915、15J403-1 等）不得作现行做法依据，提示用替代版（如 22J403-1）。已入插件的集合清单（72 个集合、4052 页）见 `references/standards/00-图表待补清单.md` 第三节，查图先 `kb_list`/`kb_search`，查条文带图直接用 `kb_std_clause`。

21. **地面铺装图一步到位（2026-12-25 用户要求，m07479）**：以后画地面铺装图**不允许**像 05.127 那样花几百分钟反复试错、纠错。开工先通读 `references/10-地面铺装图做法.md` 和 `01` §九，把底图一次核对清（房间边界、绿色 FD-FINISHED 完成面、门洞、地漏、笔刷图案、起铺点条件），按规则一次把填充（笔刷自定义 pattern 定义要整份复制）、门槛石 8 矩形、起铺点与 QIPU 符号、尺寸链与文字避让、找坡块、标高、材质索引、视口冻结、图签 1:50 全部配好；出图前一次性跑完回读自检（尺寸数、文字不重叠、填充 pattern 定义与笔刷一致、符号数量、比例、视口冻结），自检通过才交付。允许自己先查错，但**不得把未自检的中间版交给用户反复提意见**。
22. **地面铺装图通用工具（2026-12-25 通用化，m07568）**：换新空间/新底图时用三步脚本，不改 build_floor.py：①`python scripts/floor_extract.py --dxf work\xx\底图.dxf --out work\xx\extract.json`（自动识图：房间多边形/绿色完成面 clip/起铺点/门洞/地漏）；②`python scripts/floor_config.py --extract work\xx\extract.json --dxf work\xx\底图.dxf --out work\xx\config.json`（生成 config 骨架）；③人工复核 config（**必须**：房间边界，公卫/走廊/淋浴常需手改 poly 或补 floors；起铺点与箭头；slopes 地漏清单；materials 默认空需填；elevations 数值；thresholds.doors；shower_specs）→ `python scripts/floor_plan.py --config work\xx\config.json --out-dxf work\xx\ground.dxf` → 渲染/回读自检 → 交付。配置字段与 05.127 回归（与参考图完全一致）见 `references/10-地面铺装图做法.md` §10；笔刷定义在 `references/examples/brush.dxf`。

## 流程 A：绘图（0 → 5）

0. 开工先读 `references/01-制图标准.md`、`02-图纸关系与图层体系.md`、`07-识图绘图复盘与经验.md`；地面铺装图加读 `references/10-地面铺装图做法.md`，放图例加读 `references/11-图例做法.md`。
1. 筛选问清、填单（`references/03-任务输入单.md`）：图种 / 范围 / 动作 / 比例与样式 / 交付。
2. 底图 DWG 复制到 `work/` → `scripts/dwg2dxf.ps1` 转 DXF；Python 3.10+、ezdxf（缺则按 `scripts/requirements.txt` 装）。
3. 识图：`python scripts/plan_digest.py work\xx.dxf -o work\xx.digest.md`（摘要 + 同名 .json）；细项 `dxf_probe.py` / `dim_probe.py`；模板 `template_probe.py`（`work/template.dxf`）。
4. 画 / 改：模型归层（可用 `scripts/cad_edit.py` 按浩森模板建层/样式/归层）→ 布局（A2 图框、视口、冻结图层、图名、图签）→ 模型空间标注（`HBA_<比例>`，可先用 `scripts/plan_dim.py --dry-run` 预览合规 0/5 尾数标注）→ 跑 `python scripts/dxf_audit.py work\xx.dxf --scale 50 --preview work\xx.audit.html` 自动查尾数/样式/图层/图框并出交互 SVG 报告 → 逐条过 `references/04-自检清单.md` → 交付汇报（文件与大小 / 改动与待确认 / 自检与风险）。
5. 复盘：交付后 5 分钟内往 `07` 补一条（耗时 / 卡点 / 图纸特征 / 改了哪条规则或脚本），能固化的立刻改 SKILL / references / scripts。

## 流程 B：规范审查（0 → 6）

0. 读 `references/05-规范审查流程.md`、`06-规范审查报告模板.md`、`references/standards/00-规范库总览.md`。
1. 筛任务：建筑类型、地区、审查对象、**复核范围（必须请用户指定/确认：图种、专业、部位、条文范围、深度）**、输出——缺的才问；范围没指定先问，不自行假定；默认只审查（不直接改图）；地区不默认。
2. 读图取证：DWG→DXF→Python 读；记图面依据；净尺寸用 `FD-FINISHED`；门洞编号（如 FM乙1124）= 原土建洞口 dm，做「原土建洞口 ↔ 门洞编号 ↔ 完成面洞口」三方对应，差值正常不得当矛盾；空间名按规范术语核对（大堂/电梯厅 ↔ 扩大/合用/三合一前室）；未标注写「无法判定」。
3. 选依据：`search_std.py --name/--kw` 定位规范 →（必要时 `分类索引/00-分类总览.md` → `<类>/00-清单.md`）→ 速查表 `national/06-国标检查项速查表.csv` + `local/00-地方检查项速查表.csv` → `search_std.py <条文号> --body` 取全文 → 地方叠加 `local/<省>/`；主动语义检索（同义扩展词只是示例：前室/疏散门/净宽/防滑…；按用户指定的复核范围和图面实际构件扩展，不当固定清单）。
4. 分级 🔴强条 / 🟠一般条文 / 🟡疑似 / 🔵建议 / 🟢已符合（抽查）；跨专业只提示需专业复核。
5. 报告按 `06` 模板，对话先结论；新核条文按规则 12/15 入库并汇报。
6. 图纸实战补充：图签常不写所在地 → 必须问；装修图与土建图空间名不一致要说明以谁为准；先给全文强制（GB 55xxx）结论再补地方口径。

## 流程 C：立面放框开工提问协议（0 → 4，仅触发词命中）

> 只有用户明确说「放立面图」「放立面框」「放立面框提示词」或要求按本协议做时才走这里；没命中就按用户具体要求，不启用本协议。全文模板见 `references/08-开工提问协议.md`。

0. 读 `references/08-开工提问协议.md`、`references/01-制图标准.md` §八；一页多题插件见 `references/09-一页多题卡片.md`。
1. **一张卡一页问齐**：先跑 `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install_onepage_plugin.ps1 -CheckOnly`——退出码 0 直接发起；退出码 2 先告诉用户「一页多题卡片需要装本 skill 自带的小插件并重启 DSH」，用户同意后再安装，并提醒完全退出（含托盘）重启；用户不装也照常把 10 题放进一次调用（会退化为逐题翻页卡，其余流程不变）。卡片只调一次 `ask_user_question`，把 08 步骤1 的 10 题放进同一个 `questions` 数组（多题同页、一次提交；DSH 原生卡片；只有左右墙厚 WL/WR 两题设「自动识别」选项）。**不要**拆多次调用、不逐题问，不发外部链接/本地网页表单，不生成 xlsx/Word/CSV 模板、不贴 Markdown 表。按 `answers` 的 `selected`/`custom` 取值；跳过不算缺项，未答（pending）不等于跳过。默认 `BS-Walls-墙体` 随层、板 SOLID 填充 `BS-Dorp Board-降板` 颜色 253、完成地面线 0 层颜色 5、转折线 0 层颜色 2；用户给的优先。缺项只补问缺的（仍放一次调用里）。
2. **要平面布置图**：参数与图层颜色确认后，向用户要带空间名称 + 方向名称的具体平面布置图（DWG/DXF）；没带就先让用户补，不猜。
3. **识图**：平面图副本 → `scripts/dwg2dxf.ps1 -CadExe 'C:\Program Files\浩辰软件\浩辰CAD2020\gcad.exe'` → `scripts/plan_digest.py` 等读出净宽、转折、门洞位置；只有左右墙厚有「自动识别」选项，选了「自动识别」的在这里按本立面左右量取；缺项问用户。
4. **模型空间只画立面框几何**：按 01 §八 口径与图层颜色落图；不画尺寸标注、图名、图框/图签、视口、家具、洁具、门扇、窗。回读自检 → 另存单独文件（原文件名加序号）→ 只问存放位置两个选项：A 桌面（默认）／B 用户给本地路径。

## 05 平面系统图 8 张分图（1:50）

平面布置图 · 天花布置图 · 灯具定位图 · 开关连线图 · 强弱电点位图 · 给排水定位图 · 平面尺寸定位图 · 地面铺设图

## 目录（要点）

```
references/  01–11 十一份文档（10=地面铺装图做法 SOP、11=图例库与放置） · examples/（图例学习.dwg + manifest + 7 张预览、CAD材质填充笔刷版.dwg + brush.dxf + 映射表、floor_05.127_build_floor.py 地面铺装图参考实现） · 浩森模板_*.csv · standards/（00-规范库总览.md 总入口、分类索引/、national/、local/）
scripts/     dwg2dxf.ps1 plan_digest.py dxf_audit.py cad_edit.py plan_dim.py dxf_probe.py dim_probe.py template_probe.py annot_blocks.py block_semantics.py floor_extract.py floor_config.py floor_plan.py legend_place.py _paths.py search_std.py table_gaps.py standards_check.py skill_selftest.py atlas_pdf2md.py atlas_search.py atlas_kb.py install_onepage_plugin.ps1 README.md
assets/      dsh-ui-user-questions-onepage/（一页多题卡片插件，随 skill 附带，装法见 09）
templates/   图框/图例源文件说明（原件随项目提供）
```

## 使用说明

- **首次使用**：不等用户问，先主动把 `使用教程.md`（三节全文）发出来，再干活。
- **触发**：说「画/改这套图的平面系统图」「按规范审这张图」「12J304 地面怎么做 / 给我图集做法」「放立面框」都会进本 skill；也可 `/cad-interior-drawing`。
- **工作目录**：`<skill>\work`（或 `-WorkDir` / 环境变量 `CAD_WORK`），绘图脚本统一走 `scripts/_paths.py`；副本、中间文件、输出都放这里，不写死机器路径。
- **常用命令**：`python scripts/search_std.py 5.5.2 --std GB50016 --body`（规范检索）；`python scripts/dxf_audit.py work\xx.dxf --scale 50 --preview work\xx.audit.html`（出图自动自检）；`python scripts/plan_dim.py work\xx.dxf --scale 50 --dry-run`（标注预览）；`python scripts/atlas_kb.py 12J502-2 A30`（图集页号 → kb_page 页码，`--kw` 兜底）；`python scripts/block_semantics.py digest work\xx.dxf --layout 布局1 --limit 20`（动态块/属性块识别）；`python scripts/annot_blocks.py audit work\xx.dxf`（纸面标注重叠自检）；`standards_check.py`、`skill_selftest.py`（自检）；`table_gaps.py`（重生成缺图表清单）；`powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install_onepage_plugin.ps1 -CheckOnly`（查一页多题卡片插件，`-Uninstall` 回退）；材质索引标注规范见 `references/01-制图标准.md` §九，地面铺装图整套做法（边界提取→填充→门槛石→尺寸避让→纸面标注→视口冻结→转换自检）见 `references/10-地面铺装图做法.md`，地面铺装图通用工具：`python scripts/floor_extract.py --dxf work\xx\底图.dxf --out work\xx\extract.json` → `python scripts/floor_config.py --extract work\xx\extract.json --dxf work\xx\底图.dxf --out work\xx\config.json` → 复核 config → `python scripts/floor_plan.py --config work\xx\config.json --out-dxf work\xx\ground.dxf`，图例库与放置见 `references/11-图例做法.md`（`python scripts/legend_place.py list [--legend 灯具图例]`；`python scripts/legend_place.py place work\xx.dxf --legend 灯具图例 --items 嵌入式筒灯,嵌入式射灯 --at 4300,-600 --out work\xx_out.dxf`；`--whole` 放整张表）；详见 `scripts/README.md`。

## 异常处理与禁止事项

- **错误处理**：图 / DXF 读不出、CAD 转换失败、缺参数、平面图没带空间名或方向名 → 停下来说明缺什么、问使用者，不猜不编。
- **禁止事项**：不编造尺寸 / 条文 / 图面内容；不预设或沿用示例数值；不覆盖原图与示例；未命中触发词时不启用 08 开工提问协议；不擅自改使用者确认过的图层 / 颜色 / 参数。

## 待补

- 待补原文：JGJ/T 304-2013、JGJ 76-2019、JGJ 64-2017、JGJ 58-2008、GB/T 50103-2010、GB/T 50002-2013、JGJ/T 67-2019 正文、山东 DB37/T 5320-2025 / DB37/T 5157-2020 / DB37/5026-2022、江苏 DGJ32/J 99-2010 剩余章；图表见 `standards/00-图表待补清单.md`（○ 待补不得引用）。
- 新项目开工前问清：底图/户型/图号、图签 SHEETNO 填法、交付格式与存放位置。
