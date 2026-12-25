# dsh-cad-kb

CAD / 建筑规范与图集的**图片知识库**插件（DSH / DeepSeek Harness），v0.6.1。

配合 `cad-interior-drawing` skill 使用：skill 里只放文字 md（轻量、可分享）；放不进 skill 的
**图集页图、规范表格截图、规范外链表图/示意图、讲义图片**等放在本插件里。别人安装本插件后，Agent 可直接检索、查条文并自动带图。

当前数据：**72 个集合 / 4052 页（仅 8 页为空白页，已通过 Windows 离线 OCR 补全 969 页扫描件）/ 约 246MB**（全部 webp），另自带分类索引文字规范副本（133 个 md / 13MB）与 **138 条国标+地方审查速查表 CSV**，没装 skill 也能搜条文与速查表。

## 安装（v0.6.1 分发）

解压发布包后，先按发布包根目录的 `README-FOR-DSH.md` 操作：安装前会询问用户是否一并安装桌面应用；选是运行 `install.ps1 -InstallApp yes`，选否运行 `install.ps1 -InstallApp no`。

- **选是**：安装 DSH 插件 + 桌面「规范图集搜索」应用，并在桌面生成快捷方式。
- **选否**：只安装 DSH 插件（MCP 工具 + 启动器 + 数据），不安装桌面应用。
- 如果直接装了本插件但没运行过安装脚本，DSH 对话输入框上方会出现一张中文小卡片询问；点「是」同样会真正安装应用并生成快捷方式。

安装后**完全退出 DSH 再重新打开**，即出现 `kb_list / kb_search / kb_page / kb_status / kb_std_search / kb_std_clause / kb_checklist` 工具。


## 工具

| 工具 | 作用 |
| --- | --- |
| `kb_list` | 列出图片知识库里的集合（id、标题、类型、页数）；只读 collections.json，不读 pages.json |
| `kb_search(query, collection?, limit?)` | 按文字检索页面（图集文字层/表格说明；集合 id 不区分大小写；无文字层扫描件标题命中会返回第 1 页并提示）；整句与标题命中加权；limit 默认 8 最多 30 |
| `kb_page(collection, page, chars?)` | 取某一页：返回文字（默认 1200 字，最多 4000）+ 图片绝对路径（`read_image` 查看，或回复里 `![](...)` 直接发图）；collection 不区分大小写 |
| `kb_status` | 数据目录、规范文字库目录、集合数、页数、版本 |
| `kb_std_search(query, category?, limit?)` | 检索本地规范文字库（`分类索引` md）：支持条文号精确匹配、规范名/标准号与关键词检索（自动兼容加粗摘录、纯编号与中文条文格式），命中含图条文时标注 `[含图]` |
| `kb_std_clause(standard, clause)` | 按规范名/标准号 + 条文号提取规范完整条文正文（最多 6000 字），并**自动附带匹配到的本地示意图/表图路径**（三级匹配：原条文 URL → 条文号/图表号 → 边界号），方便 AI 直接 `read_image` 读图或回复发图 |
| `kb_checklist(query?, region?, building_type?, drawing_type?, scope?, limit?)` | 检索国标与地方审查检查项速查表（共 138 条：国标 103 + 地方 35），支持多维筛选与 20 组建筑/室内专业同义词扩展 |

## 桌面搜索应用（v0.6.1）

用户选择安装桌面应用后，`%LOCALAPPDATA%\dsh-cad-kb\app` 会放置本地网页应用，并在桌面创建快捷方式
**「规范图集搜索」**。不用打开 DSH，直接双击快捷方式即可使用：

- **搜索范围**：`cad-interior-drawing` skill 的 `references/standards/分类索引`（文字条文 md，实时读取），没装 skill 时自动用插件自带的 `data/standards/分类索引` 副本兜底；再加本插件运行时数据（`collections/<id>/pages.json` 文字层与 `pNNN.webp` 页图）。同一个规范的 md 正文与插件页图会自动合并成一张卡片。
- **流程**：搜索（条文号 / 中文关键词）→ 双击一本规范（只命中一本也要双击）→ 文字条文列表或页图标签 → 双击具体条文看全文。命中页图时可翻页、输页码、点命中页号；条文号能反查到页图时给出「可能第 N 页」。
- **非搜索浏览**：直接点击左侧规范（不带关键词）时，右侧不再列单条摘要卡片，而是从第一条开始显示条文全文，按每页约 600 字分页；顶部和底部都有「上一页 / 下一页」和页码下拉，可直接选第几页。
- **后台服务**：快捷方式会隐藏启动 Node 本地服务（默认 `127.0.0.1:51234`，被占用时顺延端口），用 Edge `--app` 打开独立窗口，没有地址栏。**关闭窗口不会停止服务**；页面右上角「退出服务」才会停。未做开机自启。
- **数据刷新**：数据文件变更后，下一次搜索会按文件时间轻量检查并重建索引。
- **体验增强与单实例窗口（v0.6.1）**：
  - 顶栏新增「收藏夹」（`localStorage` 持久化常用条文，显示数量徽标，支持一键跳转/移除/清空）；条文详情页支持 `☆ 收藏 / ★ 已收藏`。
  - 首页新增「最近搜索」历史条（最多 12 条，`localStorage` 持久化，支持一键重搜/清空）。
  - 条文全文视图自动对「必须 / 严禁 / 不应 / 不得」等强条/禁止性用语红色高亮；页图「本页文字层」同步标黄当前搜索词。
  - 地方审查指引（山东/江苏/浙江消防指引等）补齐别名关联，可直接跳转对应条文原文与内嵌图。
  - 双击桌面快捷方式复用已运行服务时，优先前置激活已有「规范图集搜索」窗口，不再重复弹出多窗口。
- **审查速查表与同义词扩展（v0.6.0）**：顶栏新增「审查速查表」视图，内置 138 条国标+地方检查项，支持按范围/地区/建筑类型/图种与关键词筛选，强条红色高亮并可一键跳转对应条文原文与内嵌示意图；全局搜索与 MCP 均内置 20 组专业同义词扩展（精确命中严格排在同义词前）。
- **条文内嵌示意图与表格还原（v0.5.2）**：查看条文详情时，自动按「原条文 URL → 条文号 / 图表号 → 页内文字/图注」三级匹配并**直接在条文正文下方内嵌渲染本地 `.webp` 示意图**（点击放大/适应宽度，或点「在页图中查看」）；同时安全还原嵌入在 `![<table>...</table>]()` 中的 HTML 表格（纯 DOM 渲染，不使用 `innerHTML`）。条文列表中含图条文自动显示 `图` 徽标。
- **界面与快捷操作**：左侧按 skill 的 13 个分类浏览/按规范名过滤；右侧支持条文全文复制与「复制规范引用」、页图点击放大/适应宽度查看、返回上一级；顶栏支持「刷新索引」。快捷键：`/` 或 `Ctrl+K` 聚焦搜索、`Alt+←` 返回上一级、页图页 `←`/`→` 翻页。首屏命中的搜索词会标黄（整串与分词分别标）。
- **文字显示清理**：索引时把正文里的 LaTeX 记号转成可读字符（`$\ldots$` → `…`、`m^2` → `m²`、`B_1` → `B₁` 等），并丢弃 OCR 乱码行、把残留缺字标为 `□`；只影响页面显示，源 md 文件不改动。
- **依赖**：Node.js 18+（优先使用 DSH 运行时自带的 node，兜底找系统 Node）和 Microsoft Edge（没有 Edge 时用默认浏览器打开标签页）。全部零 npm 依赖。
- 启动/排错日志：`%LOCALAPPDATA%\dsh-cad-kb\app.log`、`launcher.log`。手动启动服务：`node %LOCALAPPDATA%\dsh-cad-kb\app\server.mjs --port 51234`。

## 性能（v0.6.1）

- 页面文字层第一次搜索时整批读入内存并缓存；`collections.json` 或任一 `pages.json` 的 mtime 变了才重读。
- 插件 `apply`：种子与运行目录的数据一致时跳过整棵 data 树，启动只做一次大小比较；`standards-version.txt` 没变也不重复复制自带规范副本。
- 实测：进程启动到 `initialize` 约 50ms，冷启动首次 `kb_search` 约 70ms，之后内存内搜索。
- 零依赖 Node（只用 `node:fs` / `node:path` / `node:url`），不需要 npm install。

## 往库里加图

```powershell
# PDF → 逐页图片 + 文字层索引（图集页、规范原件都行；默认 webp q72 宽 1200）
python tools\kb_pack.py <pdf> --id 12J304 --title "12J304 图集名" --type atlas --pages 1-20 --width 1200 --quality 72

# 单张图片（表格截图等）
python tools\kb_pack.py --image <jpg/png> --id 表格-xxx --title "标题" --page 1 --text "该页文字说明"

# 打包完把运行目录同步回源包种子（分享/重装时带上）
powershell -NoProfile -ExecutionPolicy Bypass -File tools\sync_seed.ps1
```

数据目录：`%LOCALAPPDATA%\dsh-cad-kb\data`
- `collections.json`：集合清单（含 `count` 字段）
- `collections/<id>/pNNN.webp`：页图
- `collections/<id>/pages.json`：每页文字层（供检索，紧凑 JSON）

插件包内 `data/` 是分发种子，插件启动（`apply`）时把缺的/大小或内容不同的文件补到运行目录；
把图片放进运行目录后用 `tools/sync_seed.ps1` 写回源包 `data/` 种子；下次安装或重新运行插件 `apply` 时会同步到运行时目录。

## 结构

- `lib/index.js`：cordis 插件，按用户选择把启动器/服务/数据（选是再加桌面应用）铺到 `%LOCALAPPDATA%\dsh-cad-kb`，同步种子数据；提供安装状态/选择路由
- `lib/client.js`：DSH 客户端插件，在对话输入框上方显示「是否安装桌面应用」中文小卡片与一次性完成提示
- `lib/mcp-server.js`：MCP stdio 服务（零依赖 Node），实现 7 个工具
- `app/`：本地网页搜索应用（`index.html` / `style.css` / `app.js` / `server.mjs`），零依赖 Node，FTS 式本地关键词索引 + 页图服务
- `bin/run.ps1`：找 node 并启动 MCP 服务
- `bin/open-search.ps1`：桌面快捷方式入口——复用或隐藏启动搜索服务，再打开 Edge 独立窗口
- `bin/open-search.vbs`：无窗口拉起 `open-search.ps1`（快捷方式实际指向它，避免闪黑框）
- `bin/create-shortcut.ps1`：在桌面创建/更新「规范图集搜索」快捷方式
- `bin/print-mcp-config.ps1`：一键输出可复制的跨 Agent MCP 配置（Antigravity / Claude Code / Cursor JSON 与 Codex TOML）
- 根目录 `repair.ps1`：环境与文件自检（`-Fix` 可一键重铺运行文件并修复快捷方式）
- 根目录 `uninstall.ps1`：优雅停服、清理快捷方式与 profile 配置（支持 `-KeepData` 保留 `data/` 知识库数据）
- `tools/kb_pack.py`：PDF / 图片打包进知识库（webp）
- `tools/fetch_web_figs.py`：批量抓取规范 md 中的公开外链表图/示意图并离线转为 webp（记录 URL/条文号/图号/上下文映射）
- `tools/ocr_scan_pages.py` + `tools/win_ocr_batch.ps1`：调用 Windows 自带离线中文 OCR（`zh-Hans-CN`）批量回填空白扫描页文字层
- `tools/sync_seed.ps1`：运行目录数据 → 源包 `data/` 种子同步
- `data/`：分发种子数据（72 集合 4052 页）+ `standards/分类索引`（133 个文字规范 md）；运行时同步到 `%LOCALAPPDATA%\dsh-cad-kb\data`
- `data/standards-version.txt`：自带文字规范副本的版本标记，用来判断是否需要重新同步
