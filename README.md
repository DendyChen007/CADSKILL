# CADSKILL

室内装饰施工图 CAD 助手（DSH skill `cad-interior-drawing`）+ 配套图片知识库插件 `dsh-cad-kb`。

打包日期：2026-12-25

## 目录结构

```
CADSKILL/
├── skill/
│   └── cad-interior-drawing/     # DSH skill（绘图 + 设计规范知识库），work/ 为中间副本目录未上传
└── plugin/
    └── dsh-cad-kb/               # DSH 插件（v0.6.1）：图集/规范页图本地检索 MCP + 桌面搜索应用
        ├── lib/ bin/ app/ tools/ # 插件代码与工具
        ├── data/                 # 种子数据：72 个图集集合 / 4052 页 webp + 规范文字库副本
        ├── cordis.patch.yml      # DSH 插件补丁（启动器 + MCP 客户端）
        ├── package.json
        └── README.md             # 插件详细说明（工具、桌面应用、安装）
```

## 安装

### 1. Skill

把整个 `skill/cad-interior-drawing/` 放进 DSH 的 skill 目录（用户级 `~/.dsh/skills/` 或项目级 `.dsh/skills/`），或在 DSH skill 设置里添加该文件夹，刷新/重启 DSH 后识别。

环境：Windows + PowerShell 5.1+、Python 3.10+ 与 `ezdxf`（`pip install -r scripts/requirements.txt`）、浩辰CAD 2020 或 AutoCAD 2020（`scripts/dwg2dxf.ps1` 自动查找，可用 `-CadExe` / 环境变量 `CAD_EXE` 指定）。

用法与说明见 `skill/cad-interior-drawing/README.md`、`使用教程.md`、`SKILL.md`；`work/` 目录会在首次运行时自动创建，只操作副本、不动原图。

### 2. 插件 dsh-cad-kb

插件文件夹即 npm 包形态（`package.json` 中 `files` 含 `data`），可用 DSH 插件安装脚本安装，例如：

```powershell
D:\DSH安装\install-dsh-plugin.ps1 -Package "file:<本仓库路径>\plugin\dsh-cad-kb"
```

或把 `plugin/dsh-cad-kb` 放到 DSH profile 的 `node_modules/` 下（`~/.dsh/profiles/desktop/node_modules/dsh-cad-kb`）后重启 DSH。首次启动时 `cordis.patch.yml` 会把启动器与 MCP 服务铺到 `%LOCALAPPDATA%\dsh-cad-kb` 并复制种子数据；装完**完全退出 DSH（含托盘）再重开**，出现 `kb_list / kb_search / kb_page / kb_status / kb_std_search / kb_std_clause / kb_checklist` 工具。

详见 `plugin/dsh-cad-kb/README.md`。不装插件时 skill 仍可用，只是没有图集页图，只能查文字规范。

## 说明

- `skill/cad-interior-drawing/work/` 未包含在仓库中：它是每次绘图的中间副本目录（DWG/DXF 副本、渲染预览、临时脚本），体积大且可由脚本重新生成。
- 本机路径未写死：脚本默认读写 `<skill>\work` 或环境变量 `CAD_WORK` 指定的工作目录。
