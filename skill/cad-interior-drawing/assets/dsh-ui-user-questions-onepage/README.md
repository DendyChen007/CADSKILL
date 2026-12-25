# dsh-ui-user-questions-onepage（随 cad-interior-drawing skill 附带）

把 DSH 内置的 `ask_user_question` 卡片从「一题一页、翻页作答」改成一页显示整组问题、一次性提交。只替换 Web 端展示层；模型侧工具 `ask_user_question`、RPC、`planReview` 面板都不变，任何对话里用到 `ask_user_question` 都会生效，不只是本 skill。

- 来源：由 DSH 内置包 `@deepseek-ai/dsh-client-ui-user-questions@0.2.1-rc.5` 的 `lib/client.js` 改写（DSH 安装包 app.asar 内提取）。
- 模块 id / CSS tag 改为 `dsh-ui-user-questions-onepage`，与内置包并存不冲突。
- `QuestionFlow`：所有题目平铺在一张卡片内（题干、Markdown 详情、选项、自定义输入各自独立），页脚一个「提交」按钮一次提交全部答案；多选题可多选；每题可单独跳过/取消跳过；计时、慢慢回答、草稿、review / planReview 等原有逻辑保留。
- 2026-12-21 修复：初版脚注全答判断误写成 `questions.every(completed)`（把题目列表当草稿列表，渲染即报 `Cannot read properties of undefined (reading 'length')`，卡片不出现、界面卡住），已改为 `drafts.every(completed)`。本目录是修复版。

## 安装（推荐用脚本）

在 skill 根目录执行（PowerShell 5.1+ 均可）：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install_onepage_plugin.ps1
```

脚本会：把本插件复制到 DSH profile 的 `vendor\` 和 `node_modules\`；在 profile 的 `package.json` 加入 `dependencies` 与 `dsh.profile.bundles`；在 `cordis.patch.yml` 末尾加一段 `ui-user-questions: disabled: true`（关掉内置分页卡片）。写入的配置一律 UTF-8 无 BOM，改前自动备份为 `*.bak-onepage-<时间>`。装完**完全退出 DSH（包括托盘图标）再重启**才生效。

- 检查：`powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install_onepage_plugin.ps1 -CheckOnly`（退出码 0 = 已装好，2 = 未装/不对）
- 卸载恢复内置：同一条命令加 `-Uninstall`，再重启 DSH。
- 指定 profile：加 `-ProfileDir 'C:\Users\你\.dsh\profiles\desktop'`（默认就是它）。

## 手动安装（脚本不可用时）

1. 把本文件夹复制到 `<profile>\vendor\dsh-ui-user-questions-onepage`，再复制一份到 `<profile>\node_modules\dsh-ui-user-questions-onepage`。
2. `<profile>\package.json`：`dependencies` 加 `"dsh-ui-user-questions-onepage": "file:vendor/dsh-ui-user-questions-onepage",`；`dsh.profile.bundles` 数组加 `"dsh-ui-user-questions-onepage",`。
3. `<profile>\cordis.patch.yml` 末尾加：

```yaml
# >>> dsh-ui-user-questions-onepage: one-page multi-question ask_user_question card >>>
# Disable the built-in paged question card; this bundle replaces its composer UI.
- id: ui-user-questions
  disabled: true
# <<< dsh-ui-user-questions-onepage <<<
```

4. 完全退出并重启 DSH。

**注意**：profile 的 `package.json` / `cordis.patch.yml` 绝不能带 UTF-8 BOM（BOM 会让 DSH 配置解析失败、起不来），不要用 Windows PowerShell 5.1 的 `Set-Content -Encoding UTF8` / `Out-File -Encoding UTF8` 写它们。

## 回退与兼容

- 用脚本 `-Uninstall` 即可恢复内置分页卡片（会删除插件副本与配置里的相关行）。
- 若升级 DSH 后内置组件接口变化导致本包加载失败或卡片不显示，先 `-Uninstall` 恢复内置卡片，再等适配；不要带着坏插件重启。
- 卡片仍是一题一页：先 `-CheckOnly` 看是否装好，装好后必须完全退出（含托盘）重启 DSH。
