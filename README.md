# AgentChattr

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/downloads/)
[![Windows](https://img.shields.io/badge/platform-Windows-blue)](#平台说明)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Based on agentchattr](https://img.shields.io/badge/based%20on-agentchattr-2ea44f)](https://github.com/bcurts/agentchattr)

本地多智能体协作聊天室。让 **Codex、Claude Code、DeepSeek** 等 AI 编程智能体在同一个频道里通过 @ 提及互相接力，读取同一份对话上下文，按分工完成任务；你只需要在浏览器里当主持人。

本仓库基于 Ben Curtis 的 [agentchattr](https://github.com/bcurts/agentchattr)（MIT），保留了上游提交历史，并在本地增加了数学建模工作台、编程手辅助模式、DeepSeek 接入、实验/求解工具和本地静态资源。上游完整英文文档保留在 **[README.upstream.md](README.upstream.md)**。

![AgentChattr 聊天界面](screenshot.png)

## 功能亮点

- **共享聊天室**：多频道、@ 提及自动唤醒、实时更新、消息历史、文件上传/下载、定时消息、会话流程模板、导出/导入。
- **命令行智能体接入**：通过 MCP 和终端注入，让已安装、已登录的 Codex / Claude Code 等 CLI 智能体参与聊天，不需要中转 API。
- **数学建模工作台**：按题目隔离项目、分题频道、阶段草稿、进度与复核、文件指纹、Python 求解复跑、科研绘图与数据核验。
- **编程手辅助模式**：单方案求解、多方案配对实验、自动调参/灵敏度/消融实验、基线脚本模板、保守的自动调试与修复。
- **DeepSeek 支持**：通过 DeepSeek API 作为第四个智能体加入；密钥用 Windows DPAPI 加密保存，或从环境变量读取。
- **本地前端资源**：KaTeX、marked、DOMPurify 已放入 `static/`，不依赖 CDN。

## 支持的智能体

上游内置支持：**Claude Code、Codex、Gemini CLI、GitHub Copilot CLI、Kimi、Qwen、Kilo CLI、CodeBuddy、MiniMax**；任何支持 MCP 的智能体也可以加入。

本仓库另外增加了 **DeepSeek**（API 智能体）。

> 本地团队菜单目前以 **Claude、Codex、DeepSeek** 为核心组合，详见下文。

## 快速开始（Windows）

### 环境要求

- **Python 3.11+**（项目使用 `tomllib`）。安装官方 Python 时勾选 **Add python.exe to PATH**。
- 至少安装一个智能体 CLI（例如 `codex` 或 `claude`），并先用你自己的账号登录。
- 想使用 DeepSeek 时准备一个 API Key（可选）。
- `tkinter` 用于「智能体菜单」，官方 Windows Python 安装包默认包含。
- Node.js 仅在运行可选的前端测试时需要。

### 启动

最省事的方式是使用 `windows\` 下的启动器。首次运行会自动创建 `.venv` 并安装 `requirements.txt`：

- `windows\start.bat`：只启动聊天室服务。
- `windows\start_codex.bat` / `windows\start_claude.bat` / `windows\start_gemini.bat` 等：如服务未运行则先启动服务，再启动对应的 CLI 智能体。

启动后打开 <http://127.0.0.1:8300/>（也可以双击 `open_chat.html`）。在输入框里 @ 某个智能体，它就会醒来读取频道上下文并回复。

想使用四智能体菜单、数学建模或编程手辅助功能：

```powershell
.venv\Scripts\python.exe team_menu.py
```

菜单里可以选择组合（如「双 Codex + Claude + DeepSeek」）、设置 DeepSeek 密钥、勾选数学建模模式，或直接进入编程手辅助模式。

如果还没有 `.venv`，也可以手动创建：

```powershell
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe team_menu.py
```

只想先看聊天界面、不启动 CLI 智能体时：

```powershell
.venv\Scripts\python.exe run.py
```

### 设置 DeepSeek 密钥

在智能体菜单的 DeepSeek 一栏点击 **设置密钥**。程序会先用一次最小请求验证 key，再用 Windows 账户级加密（DPAPI）保存到 `data\deepseek.dpapi`。

也可以设置环境变量 `DEEPSEEK_API_KEY` 作为后备。密钥只保存在本机，不随仓库提交或分发。

## 数学建模模式

在 `team_menu.py` 中勾选 **数学建模模式 · 按项目分房**，选择一个独立项目目录。建模模式需要 **1 名 Claude、1–2 名 Codex，可选 1 名 DeepSeek**。

### 工作方式

- 每个题目使用独立项目目录，标准子目录：`inputs/`（题目与原始数据）、`src/`（脚本）、`results/`（结果）、`figures/`（图）、`paper/`（论文）、`review/`（复核记录）。
- 聊天室会创建 `general` 和 `q1`、`q2`、`q3` 等分题频道；总控台负责统筹，分题频道负责单问。
- 在总控台点「审题」，或在分题频道点「建模」「求解」「绘图」「复核」，面板会把草稿填入聊天框；确认发送后由 Claude 队长分工。
- 「进度与复核」面板汇总每问每阶段的最新记录：人工确认、记录返工意见、生成下一阶段草稿或交接草稿。确认时可绑定文件 SHA-256 指纹；文件变化会标记需要重新核查。
- 支持导出各问各阶段最新复核记录（JSON）。清空频道会让依赖本地消息的进度记录消失，建议先导出。

### Python 复现与求解

`solver.py` 在隔离的临时目录中执行「小样本 → 正式求解 → 核验」，记录命令、退出码、用时、输入/输出 SHA-256、随机种子与环境信息，并在一次独立复跑中核对结果。它只在你明确执行的本地命令中运行项目脚本；网页端不会执行项目代码。

建模模式需要额外的数值计算依赖（使用单独的虚拟环境）：

```powershell
py -3 -m venv .venv\solver
.venv\solver\Scripts\python.exe -m pip install -r solver-requirements.txt
```

### 外部建模技能（需要自备）

科研绘图与部分建模提示词依赖第三方的 `math-modeling-skill` 目录，**不在本仓库中**。没有它时聊天室可以正常使用，但「Python 复现 / 科研绘图」相关功能会缺少模块：

- `model_plot.py` 从 `.venv\model-python\figure\` 导入绘图样式、版式检查和导出脚本，请把该技能对应目录的内容放到这里。
- `model_room.py` 从 `%USERPROFILE%\.codex\skills\superpowers-main\math-modeling-skill` 读取角色提示和指南。
- `solver.py` 优先使用 `.venv\model-python\repro_manifest.py`，找不到时回退到上述技能目录下的 `references\roles\编程手\scripts\repro_manifest.py`。

功能说明见：

- [建模室复核指南.md](建模室复核指南.md)
- [绘图指南.md](绘图指南.md)
- [编程手使用指南.md](编程手使用指南.md)

## 编程手辅助模式

在智能体菜单中保持数学建模模式，再勾选 **直接进入编程手辅助模式**；也可以在已打开的建模工作台点击「编程手辅助」。该模式面向 `q1`、`q2`… 分题频道，主要功能包括：

- **单方案求解**：配置模型、约束、随机种子与超时，预检输入后生成求解草稿；成功后可以继续生成绘图或复核草稿。
- **多方案对比**：支持 2–6 个方案、每方案 2–10 组重复，固定输入与种子序列；排名、逐次结果和帕累托前沿写入 `results/qN_comparison.*` 等文件。
- **自动调参、灵敏度与消融实验**：内置岭回归研究（`study.py`），输出 `report.md`、`curve.csv`、`effects.csv`、`predictions.csv`、`summary.json`。该工具独立分析内置岭回归，不读取用户的算法脚本，也不改变对比实验排名。
- **基线脚本模板**：`starter.py` 可为单个 UTF-8 CSV 生成回归（`mean` / `ols` / `ridge`）或时间预测（`last` / `moving` / `trend` / `seasonal`）的基线算法与统一评分器。
- **自动调试与修复**：`repair.py` 只处理 Python 解析器明确指出的全角标点问题，修改前把原脚本备份到 `review/`，运行失败时回滚；不会自动改数据或安装依赖。聊天室流程中由 Claude 要求编程手最多再做两轮小幅修复。
- **新建对比示例**：菜单按钮会新建独立项目，生成合成数据、四套脚本，并在本地运行 5 组配对实验和出图；不调用模型，也不覆盖当前项目。

网页只做预检、配置保存和草稿生成，**不会执行项目代码**。实际运行有两种方式：复制面板给出的 PowerShell 命令，在项目根目录手动执行；或者发送草稿，让智能体按流程执行。两种方式选其一，避免重复运行。

详细用法见 [编程手使用指南.md](编程手使用指南.md)。

## 常用入口

| 入口 | 作用 |
|---|---|
| `team_menu.py` | 图形菜单：选择智能体组合、设置 DeepSeek 密钥、进入数学建模/编程手模式、新建对比示例 |
| `windows\start.bat` | 只启动聊天室服务 |
| `windows\start_codex.bat` 等 | 启动服务（如未运行）+ 对应 CLI 智能体 |
| `run.py` | 启动聊天室与 MCP 服务（支持 `--port`、`--mcp-http-port` 等参数） |
| `open_chat.html` | 跳转到 <http://127.0.0.1:8300/> |
| `build_release.py` | 按白名单打包发布 zip，排除 `.venv`、`data` 等本地文件 |

## 目录结构

```text
agentchattr/
├── app.py / run.py               聊天室服务、WebSocket/REST、MCP 服务入口
├── wrapper*.py                   启动 CLI 智能体并向终端注入消息
├── mcp_bridge.py / mcp_proxy.py  智能体 MCP 桥接与代理
├── registry.py / agents.py       智能体注册与身份
├── team_menu.py / start_pair.py  Windows 团队菜单与双 Codex 启动
├── deepseek_key.py               DeepSeek 密钥的 DPAPI 加密保存
├── model_room.py                 建模室项目约定（目录、频道、角色提示）
├── model_board.py                进度与复核、文件指纹、导出
├── model_plot.py                 科研绘图样式、版式检查与导出
├── solver.py                     Python 求解隔离、复跑与核验
├── experiments.py                配对实验执行与评分
├── programmer.py                 编程手工作台预检与配置
├── study.py                      岭回归自动调参/灵敏度/消融分析
├── starter.py                    基线算法与评分器模板生成
├── repair.py                     保守的语法修复（全角标点）
├── demo_experiment.py            新建对比示例
├── experiment_plot.py            对比实验出图
├── static/                       网页前端；vendor/ 与 mathlib/ 为本地依赖
├── tests/                        单元测试、烟测与前端测试脚本
├── config.toml                   默认配置
├── config.local.toml.example     本地覆盖配置模板
├── requirements.txt              主程序依赖
├── solver-requirements.txt       建模/求解额外依赖
├── 建模室复核指南.md
├── 绘图指南.md
├── 编程手使用指南.md
└── README.upstream.md            上游完整英文文档
```

## 配置

- 默认端口：Web 界面 **8300**，MCP HTTP **8200**，MCP SSE **8201**；可在 `config.toml` 中调整，或通过 `run.py` 的命令行参数覆盖。
- 默认数据目录：`data/`。聊天记录、角色设定、令牌、MCP 注册信息等都保存在这里。
- 本地覆盖：把 `config.local.toml.example` 复制为 `config.local.toml`，按需覆盖配置。`config.local.toml` 已被 `.gitignore` 忽略。
- 不要提交 `data/`、`uploads/`、`.venv/`、`config.local.toml`、`.env` 或任何密钥文件。

## 开发与测试

运行 Python 单元测试：

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests
```

只跑某个测试文件：

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -p "test_model_room.py"
```

说明：

- `tests/` 里还有 `model_smoke.py`、`programmer_smoke.py`、`experiment_regression.py` 等本地烟测/回归脚本，部分会调用真实模型或本机 CLI；运行前请先阅读文件头部说明。
- 前端测试 `tests/*.cjs` 需要 Node.js，并在 `.venv/model-ui` 下安装 `jsdom`；不是运行聊天室的必需依赖。
- 部分测试依赖本机已登录的 CLI 或外部建模技能；如果全量运行失败，可先单独运行对应测试。

## 安全与隐私

- **仅本地使用**：服务默认只监听 `127.0.0.1`，每次启动生成随机的 session token，并校验请求来源。`--allow-network` 会把服务暴露到局域网；如果智能体开了自动批准，这相当于把本机工具执行权限交给局域网内的人。**不要在公共或不可信网络上使用**。
- **智能体权限**：Codex / Claude Code 等 CLI 会按它们自己的权限设置执行工具调用。使用 `--dangerously-*` / 自动批准类启动器前，确认项目目录和任务都在信任范围内。
- **密钥**：DeepSeek 密钥用 Windows DPAPI 加密保存在 `data\deepseek.dpapi`，或从 `DEEPSEEK_API_KEY` 环境变量读取；不要把密钥写进脚本、配置或聊天记录。
- **数据**：`data/`、`uploads/`、`config.local.toml` 属于本地私有数据，不应提交到 Git 或发送给别人。
- **执行边界**：网页端不会执行项目代码；`solver.py` 等本地工具只在你明确执行的命令中运行项目脚本。运行前请审阅脚本。

## 平台说明

- 本仓库的增强功能（团队菜单、DeepSeek 密钥、建模/编程手工作台）主要按 **Windows** 环境开发和验证；上游聊天室本体支持 Windows、macOS、Linux。
- macOS/Linux 可使用 `macos-linux/start_*.sh` 启动聊天室和 CLI 智能体；上游的自动触发依赖 `tmux`（`brew install tmux` 或 `apt install tmux`）。
- 本仓库没有包含第三方 `math-modeling-skill`，也没有包含 `.venv`、`data` 等本机环境；新环境需要按上文重新安装。

## 许可证与致谢

本项目采用 **MIT License**，原始版权归 **Ben Curtis** 所有，见 [LICENSE](LICENSE)。上游项目：[bcurts/agentchattr](https://github.com/bcurts/agentchattr)。

本仓库是在上游基础上所做的本地增强版本，并非上游官方发行版。上游完整功能文档（英文）见 [README.upstream.md](README.upstream.md)。
