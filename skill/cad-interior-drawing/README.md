# cad-interior-drawing

室内装饰施工图 CAD 辅助绘制 + 设计规范知识库（规范按 13 类分类索引）。最后更新：2026-12-21

> 分享给别人的使用说明见 `使用教程.md`（三节：它是什么 / 拿到后要做什么 / 典型用法）。

## 安装

1. 保持 `SKILL.md` 在文件夹根目录，把整个 `cad-interior-drawing/` 放进 DSH 的 skill 目录（用户级 `~/.dsh/skills/` 或项目级 `.dsh/skills/`），或在 DSH 的 skill 设置里添加该文件夹；刷新/重启后按 `SKILL.md` 开头的 `name` / `description` 识别。这是 **skill 文件夹，不是插件**。
2. 本机需要：
   - 浩辰CAD 2020 或 AutoCAD 2020（`dwg2dxf.ps1` 自动查找，也可 `-CadExe` 或环境变量 `CAD_EXE` 指定）
   - Windows + PowerShell 5.1+，Python 3.10+ 与 `ezdxf`（`pip install -r scripts/requirements.txt`）
   - 可选：DSH 插件 `dsh-cad-kb`（v0.6.1，72 集合 / 4052 页含 969 页离线 OCR，提供 `kb_list/kb_search/kb_page/kb_status/kb_std_search/kb_std_clause/kb_checklist`；不装只有文字）
   - 可选：「一页多题」小卡片插件 `dsh-ui-user-questions-onepage`（随本 skill 的 `assets/dsh-ui-user-questions-onepage/` 附带，不是 DSH 默认功能；装法见 `references/09-一页多题卡片.md`，装完要完全退出 DSH 重启；不装时 `ask_user_question` 多题会退化为逐题翻页卡）
3. 不写死机器路径：脚本默认读写 `<skill>\work` 或环境变量 `CAD_WORK` 指定的工作目录，DWG→DXF 副本和临时脚本也在该目录（详见 `scripts/README.md`）。
4. 第一次使用先读 `SKILL.md`；DWG→DXF 用法见 `scripts/README.md`。

## 内容

- `SKILL.md`：两种功能的总入口——绘图流程 / 设计规范知识库，含硬规则、流程 A/B/C 与工作流程。
- `references/01-制图标准.md`：图层、HBA 尺寸样式、标注口径、图框/图名/文件命名、绘制流程、门窗洞口口径、§八 立面放框。
- `references/02-图纸关系与图层体系.md`：平面/立面/节点与图层的对应关系、源图实测、分图显示图层表。
- `references/03-任务输入单.md`、`04-自检清单.md`：接活筛选与交付自检。
- `references/05-规范审查流程.md`、`06-规范审查报告模板.md`：规范审查流程与报告格式。
- `references/07-识图绘图复盘与经验.md`：识图绘图复盘与经验。
- `references/08-开工提问协议.md`：「放立面图 / 放立面框 / 放立面框提示词」触发时的开工提问协议（一次一张 `ask_user_question` 卡一页多题问齐参数 → 要平面布置图 → 模型空间只画立面框几何 → 另存并问存放位置）。
- `references/09-一页多题卡片.md`：一页多题插件 `dsh-ui-user-questions-onepage` 的检查/安装/卸载/排查说明（`scripts/install_onepage_plugin.ps1`）。
- `references/standards/`：国标/行标与地方标准库（已核原文 + 待补框架），引用必须给「规范全称 + 编号 + 条文号 + 条文全文」；总入口 `00-规范库总览.md`。
- `references/examples/`：消防规范审查报告样例（山东济南口径）。
- `scripts/`：DWG→DXF、识图摘要（含开放墙房间净尺寸/门洞三方自动配对/疏散门间距）、出图自动自检与交互 SVG 报告（`dxf_audit.py`）、安全改图（`cad_edit.py`）、批量合规标注（`plan_dim.py`）、全格式规范与速查表检索（`search_std.py`）、自检、一页多题插件检查/安装（`install_onepage_plugin.ps1`）等脚本。
- `assets/dsh-ui-user-questions-onepage/`：一页多题卡片插件（DSH profile 本地插件，安装副本；含 `package.json`、`cordis.patch.yml`、`lib/index.js`、`lib/client.js`、`README.md`）。只改 DSH 自己的用户问答卡片（多题同页、一次提交），不影响其他对话。
- `templates/README.md`：图框/图例源文件说明（`A2参照图框——勿删.dwg`、`图例——勿删.dwg` 随项目提供，skill 不存原件）；`work/` 为中间副本目录，脚本自动创建。

## 注意

- 规范库里标着「待学 / 待补 / ○」的条目不得直接当依据；先查原文补录。
- 浩辰CAD 2020 与 AutoCAD 2020 都允许使用；只操作 `work/` 副本，不动用户原图、不动已打开的 CAD 窗口。
- 方法和资料在本地文件里；真正调用模型读、想、写才计费。
- 一页多题插件装完必须**完全退出 DSH（含托盘）再重开**才生效；卸载用 `install_onepage_plugin.ps1 -Uninstall` 后重启。

打包日期：2026-12-21（v4 + 本机 08/09/一页多题合并版）
