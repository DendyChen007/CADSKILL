# scripts（通用版：不写死任何机器路径）

> 所有脚本在家用机 / 公司机 / 别人的机器上都能直接用：
> **不写死盘符、用户名、CAD 安装路径、Python 路径。**
> 路径一律走「参数 → 环境变量 → 当前目录默认值」三级回退。

## 依赖

- Windows + PowerShell（5.1 或 7 都行）
- Python 3.10+ 且装了 `ezdxf`：

```powershell
python -m pip install -r requirements.txt
```

（可选国内源：`-i https://pypi.tuna.tsinghua.edu.cn/simple`；默认源常 ReadTimeout。`floor_plan.py` 另需 `shapely`，同样走国内源装：`pip install shapely -i https://pypi.tuna.tsinghua.edu.cn/simple`）

## 工作目录（work folder）怎么定

所有读写默认放在 **工作目录** 下，顺序：

1. 命令行 `--workdir DIR`（ps1 是 `-WorkDir DIR`）
2. 环境变量 `CAD_WORK`（建议每人设一次：`setx CAD_WORK D:\cad_work`，改成自己习惯的目录）
3. 都没设 → `<skill>\work`（SKILL.md 旁边那个 work 文件夹）

底图只放 `work/` 里的**副本**，不碰原图。

## dwg2dxf.ps1（DWG → DXF，浩辰CAD / AutoCAD 通用）

```powershell
powershell -ExecutionPolicy Bypass -File .\dwg2dxf.ps1 -InDwg 'X:\path\in.dwg' -OutDxf 'X:\path\out.dxf'
```

| 参数 | 说明 |
|---|---|
| `-CadExe <path>` | 指定 gcad.exe / acad.exe；不传时自动找（`CAD_EXE` 环境变量 → PATH → AutoCAD 注册表 → 常见安装目录） |
| `-WorkDir <dir>` | 工作目录（默认为 `CAD_WORK`，再默认 `<skill>\work`，自动创建） |
| `-TimeoutSec 300` | 等 DXF 的最长秒数 |

行为：

- 输入 DWG 先复制成 `<WorkDir>\in.dwg`，只对副本操作；导出到 `<WorkDir>\out.dxf` 再复制到 `-OutDxf`。
- 浩辰：`gcad.exe /b <WorkDir>\.tmp_xxx\conv.scr`（每次转换使用独立临时子目录，scr/lsp 按实际路径现生成，结束自动清理）；LISP 里 `vla-open` → `vla-Activate` → `_.DXFOUT … 16` → `_.QUIT`；若打开失败立即写 `open.err` 中止报错。
- AutoCAD：走 COM `AutoCAD.Application` 打开副本 → `DXFOUT` → 关副本；如果 CAD 原本没开着，转换完顺手退出（不清用户已开的窗口）。
- 可选兜底：若通过 `-CadExe` 或环境变量 `ODA_EXE` 指定了 `ODAFileConverter.exe`，可在无 CAD 环境下无界面转 DXF。
- 大图（约 45MB DXF）可能要 30–60 秒，脚本按 out.dxf 大小稳定 + 超时轮询。
- 超时只会结束本脚本自己启动的那个进程；不会关用户已开的 CAD。
- **系统变量必须还原**：转换用的 LISP 会临时 `FILEDIA=0 / CMDECHO=0`，这两项会随用户配置写入注册表，退出前已保存旧值并 `(c:DSHRESTORE)` 还原（gcad 的 scr 里 `_.QUIT` 前调用）。缺这一步会让用户下次会话「另存为」不弹文件对话框（FILEDIA=0）。若发现 FILEDIA 被写成 0，恢复：`HKCU\Software\Gstarsoft\GstarCAD\R20\zh-CN\Profiles\<配置>\Config\FILEDIA` 改回 1，或在 CAD 命令行敲 `FILEDIA` 回车 `1`。

## 分析脚本（用装了 ezdxf 的任意 Python）

- `dxf_probe.py`：读若干 DXF，输出模型空间图层使用、可选房间名文字、布局/视口信息、图层重叠。不给参数时读 workdir 里的 05_plan/06_elev/07_node.dxf（存在几个读几个），输出默认 `<workdir>\relation_probe.txt`（`--out` 可改）。

  ```powershell
  python dxf_probe.py --workdir .\work --rooms "玄关,客厅" 05=work\05_plan.dxf 06=work\06_elev.dxf 07=work\07_node.dxf
  ```

- `dim_probe.py`：统计模型空间 DIMENSION 的图层 × 样式，以及 TEXT 图层；输出默认 `<workdir>\dimlayers.txt`。

  ```powershell
  python dim_probe.py --workdir .\work
  python dim_probe.py path\a.dxf path\b.dxf --out out\dimlayers.txt
  ```

- `template_probe.py`：读模板 DXF（默认 `<workdir>\template.dxf`），输出头变量、图层、标注样式、文字样式、布局、文字样例；输出默认 `<workdir>\template_analysis.txt`。

  ```powershell
  python template_probe.py path\template.dxf --out out\template_analysis.txt
  ```

- `plan_digest.py`：一条命令出整张 DXF 的识图摘要（实体类型/图层与 XREF 归一化统计/闭合轮廓面积/**开放墙/完成面围合房间净尺寸**（Shapely 多边形优先 → 四向射线投射兜底）/空间与公区标签/门窗编号解码/**门洞三方自动配对**/**疏散门两两间距**/非数字文字与坐标/墙体主轴坐标/布局与图签块 `ATTRIB`/标注样式与量测范围），同时写 JSON 供后续脚本复用。

  ```powershell
  python plan_digest.py work\05_152.dxf -o work\05_152.digest.md
  ```

- `dxf_audit.py`：出图自动自检与**离线交互 SVG 审图报告**——检查 `$INSUNITS`（应为 4=mm）、标注尾数（必须 0 或 5）、手工强改文本、样式 `HBA_<比例>` 与 DIM 图层、布局图框；加 `--preview work\xx.audit.html` 生成可缩放平移、按等级过滤、点图钉双向定位的矢量 HTML。

  ```powershell
  python dxf_audit.py work\05_152.dxf --scale 50 -o work\05_152.audit.md --preview work\05_152.audit.html
  ```

- `cad_edit.py`：安全改图原语（读取 `浩森模板_图层表.csv` 与 `浩森模板_标注样式.csv`，原地修改自动备份、保存后回读核验）：`stats` / `init-template --scale 50` / `move-layer --from ... --to ...`。
- `plan_dim.py`：批量合规尺寸标注（05.127 口径，`12` §六）：`--scale auto` 按布局 VP2 视口实测比例（175=1:30 → `HBA_30`）；从 `FD-FINISHED-完成面` 提水平/竖直线段，`--offset 250` 分链（在完成面外侧/房间内侧），`--min-len 80`，完成面转折点 + 墙线（`BS-Walls-墙体`/`BS-WALL-新建墙体`）门洞边线作断点，同线相邻完成面段缺口 20~3000 补标门洞宽；总尺寸 `--total-offset 550`（闭合多段线优先，开口时用完成面段外接框，左外置 340）；尾数非 0/5 入 `skipped_non5` 不标；默认清掉 `--dim-layer`（默认 `FD-DIM-平面尺寸定位`）旧标注；`--spec dims.json` 显式给表（`[[p1],[p2],[base],angle]`，175 20 条全对，auto 16 条）；标注限定 VP2 模型范围（外扩 200）；`--dry-run` 预览。
- `plan_set.py`：05 平面系统图**一步到位**（`12` §六）：放 8 框（调 plan_frames）→ 新建/复用 VP3–VP9（中心=底图 VP2 中心+609×i、同 view_center/view_height、`flags |= 0x4000` 锁定）→ 按分图冻结（门扇第 2 张起冻结；地面图显示 `FF-Floor-平面地面线`、冻结 `FC-Ltg-地面灯具`；`FF-Furn-活动家具` 视口 id≥3 覆盖 251）→ 图名宽度（39.6/51.59/29.57）+ 比例文字（按底图实测，175=1:30）+ 下划线 55mm → 调 plan_dim 标尺寸。`python scripts/plan_set.py work\05.dxf --out work\05_set.dxf [--dims-spec dims.json] [--no-dims] [--copies 8]`。
- `elev_frames.py`：立面框几何（`08` 协议字段，只画框）：`python scripts/elev_frames.py --config work\elev_cfg.json`；config：`source_dxf/out_dxf/origin/spacing/items[{name,dir,wl,wr,width,height,t_top,t_bottom,ff,turns,door{x1,x2,h}}]`；顶底板（BS-Walls-墙体 随层 + SOLID `BS-Dorp Board-降板` 253）、左右墙矩形、完成地面线（0 层色 5）、转折线（0 层色 2）、门洞两竖线+顶横线（不画门扇）；不画标注/图名/图框。
- `annot_blocks.py`：纸面标注块工厂 + 文字重叠审计。`add_material_tag(layout, doc, x, y, code, number, material, leader_from=None, arrow_size=0.1, arrow_scale=None)` 插入 `DH-材料索引` 标签（属性只填 `WD` 左格 / `01` 右格 / `R` 框下一行材料名，与 152 模板 `GA-材料索引` 同几何；方框/分隔线色 5 蓝）；`leader_from` 给出时画 `LEADER`（LE/QLEADER 效果）：标签中线 y = 材质点 y → 一段水平直线；否则 → 折线（材质点 → 斜段 → **15mm** 水平落线 → 标签侧边），**不得一段斜直线**；箭头 = **`CCD_Leader_Arrow` 块**（白色 ">"，2026-12-29 用户 m02986 定；`dimscale = 100/视口比例分母`、`dimasz = 6.667/(1.704×dimscale)`，纸面高 6.667mm 同底图 175 `HBA_100` tick；`ensure_tick_block` + `ensure_leader_style` 自动建）、属性字颜色 **ACI 2 黄**；`material_tag_columns(vp)` 按视口纸面矩形算标签列锚点（距布局框左右各 50mm）；`check_paper_overlaps(layout, layers)` 检查纸面文字/属性重叠；CLI `python annot_blocks.py audit <dxf> [--layout 布局1]`。地面铺装图整套做法（房间提取→填充→门槛石线→尺寸避让→纸面标注→视口冻结→转换自检）见 `references/10-地面铺装图做法.md`。
- `floor_extract.py`：地面铺装图自动识图（底图 DXF → `extract.json`：`vp` 视口/比例 p2m/冻结层、`groups` 房间多边形+绿色完成面 clip+自动起铺点 start、`doors` 门洞、`drains` 地漏/给排水点、`fd_polys` 完成面闭合轮廓）。**`--room-keys` 必须显式列全房间名**（默认 `ROOM_NAME_KEYS` 不含「次卧一/次卧二/封闭阳台」，149 实测会漏房间）：`--room-keys "客厅,餐厅,厨房,主卧,次卧一,次卧二,主卫,公卫,玄关,封闭阳台,阳台,飘窗"`。`python scripts/floor_extract.py --dxf work\xx\底图.dxf --out work\xx\extract.json`。自动识图 best-effort：公卫/走廊/淋浴常需人工复核。
- `floor_config.py`：从 `extract.json` 生成 `floor_plan.py` 的 config 骨架（rooms/start/start_arrows、thresholds.doors 过滤去重、slopes kind=auto、elevations ±0.000、dims.offs、title 按 p2m、freeze_vp_ids、brush_dxf 指向 `references/examples/brush.dxf`）；木地板房间默认 DOLMIT 15/90 style1 且 dims=False。`python scripts/floor_config.py --extract work\xx\extract.json --dxf work\xx\底图.dxf --out work\xx\config.json`。生成后必须人工复核 rooms 边界、slopes、materials（空）、elevations 数值。
- `floor_plan.py`：通用地面铺装图绘制（配置驱动）：房间填充/floors 填充/地砖网格/门槛线 4 边×门+门槛填充/视口换算/尺寸链（文字盒避让 + offs）/淋浴尺寸/纸面材质标签/找坡块（up/down/left/right/auto）/QIPU 起铺点符号/标高放置/VP 冻结（**config 提醒：房间 clip 有洞（飘窗/淋浴房/挡水条）时 `fill.style` 必须 0（NESTED），style=1 会忽略内环；玄关与客餐厅连通并入同一个 room 排网格，砖线才连续；飘窗另建 room 单独 fill**；含全部视口锁定、门扇图层只在第一张平面布置图显示）/图签比例/保存/重叠审计。`python scripts/floor_plan.py --config work\xx\config.json [--out-dxf out.dxf] [--debug-pick]`。05.127 回归与参考图完全一致（见 `references/10-地面铺装图做法.md` §10）。
- `block_semantics.py`：块语义识别（动态块 `*U`/属性块/嵌套块/MINSERT）：`expand_geometry(insert)` 取当前显示几何、`attrib_values(insert)` 配属性值并报告缺/多 tag、`classify(doc, insert)` 按几何+属性推断 标高/找坡/材料索引/节点索引/门窗/文字；CLI：

  ```powershell
  python block_semantics.py digest work\xx.dxf --layout 布局1 --limit 20
  python block_semantics.py insert work\xx.dxf <handle>
  ```

- `plan_frames.py`：「放平面系统图 / 放平面框」放框协议（`references/12-平面系统图分图做法.md` §五）。以平面布置图的 XREF 图框为源，在布局里往后复制 8 张分图框（间距 15mm，A2 宽 594 → 步距 609），同时复制图名/图号属性块、图签 TITLONE、图名 MTEXT、图名下划线 LINE，以及**布局外但内容落在源图框内的附带块**（如 `zhouxianchicun` 轴线尺寸、`zhouxian1`，插入点在框外、内容包围盒在框内；随图框复制到后面每张，`--frame-height 420`）；图号 `-01` 起顺延（不设上限，前缀沿用源图号；超过 8 张继续 `-09`、`-10`…，图名/SREFF 循环），图名按 平面布置图→平面尺寸定位图→地面铺设图→天花布置图→灯具定位图→开关连线图→强弱电点位图→给排水定位图 顺序自动填，SREFF=FF/FD/FC/RC/CL/CG/EM/WA，图名 MTEXT 比例默认 1:50（`--scale 1:30` 等按底图视口比例）；已有 8 张自动跳过，已有同号分图挪槽不新建。

  ```powershell
  python scripts/plan_frames.py work\05.dxf --out work\05_frames.dxf
  # 可选：--layout 布局1 --gap 15 --frame-width 594 --prefix AP1 --scale 1:50 --copies 8 --force
  ```

## 规范检索 search_std.py（只读、零依赖、省 token）

```powershell
python search_std.py 5.5.2                         # 按条文号（兼容加粗摘录、纯编号全文、中文章节条文），不误命中 3.11
python search_std.py 5.5.2 --std GB50016 --body    # 限定规范 + 输出完整条文正文
python search_std.py 第一条 --cat 04_公建类         # 检索中文章节条文
python search_std.py --name 栏杆 照明               # 按规范名 / 标准号 / 清单条目 → 文件路径
python search_std.py --kw 护栏 --syn --max 10      # 关键词检索（--syn 启用 20 组专业同义词扩展）
python search_std.py --check 前室 --region 山东     # 检索 138 条国标+地方审查速查表 CSV（默认含同义词）
python search_std.py --list                        # 分类与文件数
```
输出 `相对路径:行号 条文号 条文`；无命中退出码 1。支持 3 种条文格式，覆盖全部 87+ 本纯编号全文规范（`GB50016`、`GB55037`、`GB50222`、`GB55038` 等）。

## 图表待补清单 table_gaps.py（只读扫描）

```bash
python table_gaps.py                                  # 打印统计
python table_gaps.py -o ../references/standards/00-图表待补清单.md
python table_gaps.py --cat 11_环境类                  # 只看某类
```
`-o` 指向已有 `00-图表待补清单.md` 时，只重写一、二节；手写的第三节（已入插件集合清单）原样保留。stdout 仍只含生成内容。

## 图集页图（dsh-cad-kb 插件 + atlas_pdf2md.py / atlas_search.py）

**首选：独立图片知识库插件 `dsh-cad-kb`**（v0.6.1，图片不进 skill，skill 保持轻量可分享）。装入 DSH profile 后提供 7 个 MCP 工具：`kb_list`、`kb_search`（找页）、`kb_page`（取图）、`kb_status`、`kb_std_search`、`kb_std_clause`（规范条文全文 + 自动带图）、`kb_checklist`（138 条审查速查表）；数据在 `%LOCALAPPDATA%\dsh-cad-kb\data`；桌面应用「规范图集搜索」。图集 PDF 打包进插件：
`python <插件目录>\tools\kb_pack.py "<图集 PDF>" --id 12J304 --title "图集名" --type atlas --width 1200 --quality 72`（默认输出 webp，`--format jpg` 可切回）

已入插件：72 个集合、4052 页（含 969 页离线 OCR；133 本规范 md、138 条速查表）（清单见 `../references/standards/00-图表待补清单.md` 第三节；来源：消防规范网 gf.cabr-fire.com 抓图 + 官方 PDF + 本地微信图集 PDF，用 `kb_pack.py` 打包）。

**图集页号 → kb_page 页码（atlas_kb.py，零依赖、随包分享）**：图集 md 里的页号（`A30`、`4-19` 这种图集页脚）不是 PDF 页码，用它换算成插件页码再 `kb_page`：

```bash
python atlas_kb.py 12J502-2 A30      # → collection=12J502-2 page=45（输出里带 image 路径）
python atlas_kb.py 20J813 4-19       # → page=41
python atlas_kb.py 12J502-2 45       # 纯数字 = 直接指定 PDF 页
python atlas_kb.py 12J502-2 --kw 吊顶检修口   # 没页号：关键词找候选页（带 snippet/分数）
python atlas_kb.py --list            # 看插件里 type=atlas 的集合
```

- 数据目录按插件同款规则找：`--data-dir` → 环境变量 `DSH_CAD_KB_DATA` → 插件状态目录（`%LOCALAPPDATA%`/`$HOME` 下 `dsh-cad-kb`）`config.json` 的 `dataDir` → 同目录 `data/`；**换机器不改脚本、不写死路径**。
- 页号从插件 `pages.json` 文字层现认（12J502-2/13J502-3/13J502-1/20J813 等认得出）；**扫描件认不出会明说并给回退命令**（`--kw` 或 `kb_search`），不猜页码。
- 插件没装时脚本会提示；只有文字层数据时也能离线跑（看图仍需插件 `kb_page`）。

插件没装/没收录时的临时办法：

```bash
python atlas_pdf2md.py "<图集 PDF>" --pages 12   # 现转单页 jpg → 系统临时目录 cad_atlas_pages（不写入 skill）
python atlas_search.py --code 12J304 --kw 楼1     # 找命中页（可加 --img 给图片链接）
```

依赖 pypdfium2、Pillow。**skill 不存图片**（可分享）；PDF 原件放 skill 外任意目录，问哪页现转哪页、用完可删。

## 一页多题卡片插件 install_onepage_plugin.ps1

DSH 原生 `ask_user_question` 默认一题一页；本 skill 的 `assets/dsh-ui-user-questions-onepage/` 是 profile 本地插件，装上后整组问题平铺一页、一次提交（只改 Web 端展示层，不动 DSH 安装目录；装完要完全退出 DSH 重启）。详见 `../references/09-一页多题卡片.md`。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install_onepage_plugin.ps1            # 安装/覆盖为修复版
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install_onepage_plugin.ps1 -CheckOnly # 检查（0 已装好 / 2 未装或不对）
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install_onepage_plugin.ps1 -Uninstall # 卸载、恢复内置分页卡片
# 可加 -ProfileDir 'C:\Users\你的用户名\.dsh\profiles\desktop' 指定别处 profile
```

脚本会先备份 `package.json` / `cordis.patch.yml`（`*.bak-onepage-<时间>`）；配置文件绝不能带 UTF-8 BOM。

## 自检 skill_selftest.py（改动/发布后跑一遍）

```bash
python skill_selftest.py
```

检查：所有 .py 语法编译、`standards_check.py`、`search_std.py` 冒烟（条文号 / --name / --kw / --list）、各分类 `00-清单.md` 与实际文件一致、规范库 md 计数。退出码 0 = 通过。

## 文件清单

| 文件 | 作用 |
|---|---|
| `_paths.py` | 公共路径回退（`CAD_WORK` / `<skill>\work`） |
| `search_std.py` | 规范库检索（兼容 3 种条文格式、`--std`/`--all`、保留小数点防误命中） |
| `table_gaps.py` | 扫描规范库「缺的图表」占位，生成 `references/standards/00-图表待补清单.md` |
| `skill_selftest.py` | 自检：编译、standards_check、全格式检索冒烟、门窗解码与合成 DXF 端到端测试 |
| `atlas_pdf2md.py` | 图集 PDF → 单页/逐页 jpg（默认系统临时目录，不写 skill） |
| `atlas_search.py` | 图集页图检索（按关键词找页，`--img` 输出图片路径） |
| `atlas_kb.py` | 图集页号 → dsh-cad-kb 页码（`kb_page` 前置换算，零依赖；支持 `--list --all`） |
| `plan_digest.py` | 一条命令识图摘要（含门窗编号解码/公区标签/图签与布局/XREF 归一化 + JSON） |
| `dxf_audit.py` | 出图自动自检 + 离线交互 SVG 高亮报告（`--preview`） |
| `cad_edit.py` | 安全改图原语（浩森模板建层/HBA 样式/批量归层/自动备份） |
| `plan_dim.py` | 批量合规尺寸标注（05.127 口径：完成面分链 250 / 总尺寸 550 / 门洞缺口补标 / 非 0/5 入 skipped_non5 / `--scale auto` / `--spec` 显式表） |
| `plan_set.py` | 05 平面系统图一步到位（8 框+8 视口+图名/图签/下划线+尺寸） |
| `elev_frames.py` | 立面框几何（按 08 协议字段，只画框不标注） |
| `annot_blocks.py` | 纸面标注块工厂（材料索引/标高/找坡）+ 文字重叠审计 |
| `block_semantics.py` | 动态块/属性块/嵌套块/MINSERT 语义识别与摘要 |
| `floor_extract.py` | 地面铺装图自动识图：房间多边形/完成面 clip/门洞/地漏/起铺点 → extract.json |
| `floor_config.py` | extract.json → floor_plan config 骨架（需人工复核房间边界/slopes/materials/elevations） |
| `floor_plan.py` | 通用地面铺装图绘制（配置驱动，05.127 回归一致） |
| `plan_frames.py` | 放平面系统图/放平面框：复制平面布置图 XREF 图框往后排 8 张（间距 15、图号 -01 起顺延不设上限、图名按固定顺序、TITLONE SREFF 对应、图名下划线、布局外附带块 zhouxianchicun 等随框复制、图名 MTEXT 比例按底图/--scale） |
| `legend_place.py` | 图例库放置：`list [--legend 表名]` 列图例项；`place <target.dxf> --legend 表名 [--items a,b] [--whole] --at X,Y [--scale] [--no-text] [--out out.dxf]` 从 `references/examples/图例学习.dwg` 复制图标块+文字到目标图（源 DWG 缺则自动转 `work/legend_src/图例学习.dxf`）；图标按 manifest 单元格：同格→左格→行首格，实体中心归属（合并格按文字 y±2.6），给排水取文字正下方 ±4/9mm，兜底文字左侧 30mm；Importer.import_entity 无返回值需取 `tgt_msp[-1]` 再平移；详见 `references/11-图例做法.md` |
| `dxf_probe.py` / `dim_probe.py` / `template_probe.py` | 分析底图/模板 |
| `dwg2dxf.ps1` | DWG → DXF（浩辰 / AutoCAD 自动识别） |
| `install_onepage_plugin.ps1` | 安装/检查/卸载 profile 插件 `dsh-ui-user-questions-onepage`（`ask_user_question` 一页多题卡片；`-CheckOnly` / `-Uninstall` / `-ProfileDir`） |
| `requirements.txt` | Python 依赖（ezdxf） |

执行提示：如果 PowerShell 禁止运行脚本，用 `powershell -NoProfile -ExecutionPolicy Bypass -File .\dwg2dxf.ps1 ...` 启动（只对本次进程生效，不改系统策略）。

说明：早期随 skill 打包的 `gstar_convert.lsp` / `gstar_convert.scr` 写死了固定路径，已删除——`dwg2dxf.ps1` 会在工作目录里按实际路径现生成 `conv.lsp` / `conv.scr`。
