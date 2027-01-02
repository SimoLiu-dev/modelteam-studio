# ModelTeam Studio · 数模协作工坊

[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)](https://www.python.org/downloads/)
[![Latest release](https://img.shields.io/github/v/release/SimoLiu-dev/modelteam-studio?label=release)](https://github.com/SimoLiu-dev/modelteam-studio/releases/latest)
[![Windows](https://img.shields.io/badge/platform-Windows-blue)](#安装与启动)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Based on agentchattr](https://img.shields.io/badge/based%20on-agentchattr-2ea44f)](https://github.com/bcurts/agentchattr)

**让模型组队，把一道建模题推进到可复核、可复现、可提交的论文。**

ModelTeam Studio 是一个本地运行的 AI 数学建模协作工作台。它不把多个模型塞进同一个聊天框，而是把一道题拆成 **总控、建模手、编程手、复核手** 等角色，让 GPT（Codex）、Claude、DeepSeek 在同一个项目目录里接力。每一步都留下输入、脚本、结果、图和复核记录，最后由你确认交付。

底层沿用 Ben Curtis 的 [agentchattr](https://github.com/bcurts/agentchattr) 提供的本地多智能体聊天与 MCP 基础设施；上层是面向数学建模竞赛、数据分析任务和可复现交付的工作流。

[下载最新版](https://github.com/SimoLiu-dev/modelteam-studio/releases/latest) · [全部版本](https://github.com/SimoLiu-dev/modelteam-studio/releases) · [文档索引](docs/README.md) · [论文手指南](docs/guides/论文手使用指南.md)

![浅色建模工作台，左侧切换辅助工具与任务阶段，顶部切换分题频道](docs/assets/workbench.png)

**v0.20.0 · 自主科研引擎 3.0**　在编程手用数据实验室检查整张表，导入 Excel 工作表快照，按训练段特征安排多模型单步预测。可以只运行本地实验，或让规划席编写仅依赖历史值的预测公式并由另一席复核。论文手支持十章预览和手写数值核对。数据实验室识别稀疏标题行、空白列和倒序日期，预测诊断覆盖分段与异常影响，可登记独立预测结果、确认在临时目录复跑并自动联动论文。[多模型预测](docs/guides/编程手使用指南.md#多模型预测与数据实验室) · [论文证据审查](docs/guides/论文手使用指南.md#扩展成稿与证据审查) · [Windows 安装包和 Wordle 赛题复现示例](https://github.com/SimoLiu-dev/modelteam-studio/releases/tag/v0.20.0)

**v0.19.0 · 自主设计实验**　编程手可让规划席用受限 Python 编写连续指标、给出样例并设计扰动情景，由本地程序计算、独立席位复核。实验历史支持复算、同口径对比和锁定论文版本。项目驾驶舱可限制整个房间和各席位的模型回合。[使用方法与限制](docs/guides/编程手使用指南.md#自主设计实验) · [Windows 安装包和干旱植物群落赛题复现示例](https://github.com/SimoLiu-dev/modelteam-studio/releases/tag/v0.19.0)

**v0.18.1 · 多轮科研与不确定性分析**　编程手支持固定策略配对检验、连续指标敏感性分析与配对重采样。可在本地直接运行，也可由规划席预设验收标准、独立评委提出补充实验。默认逐轮确认，开启自动复评后最多 5 个模型回合。可复算并下载验收记录，论文手据此生成摘要、检验、讨论和结论。[数据格式与预算设置](docs/guides/编程手使用指南.md#本地科研实验) · [Windows 安装包和自行车赛题复现示例](https://github.com/SimoLiu-dev/modelteam-studio/releases/tag/v0.18.1)

**v0.18.0 · 智能科研实验**　在编程手「实验与绘图」预览滚动预测、扰动测试或配对敏感性分析。可选择零模型回合的本地实验，也可由两个独立席位规划、执行后复核。科研图与结论自动登记为论文证据，整题合稿可随包复现。[数据要求与操作](docs/guides/编程手使用指南.md#本地科研实验)

**v0.17.0 · 按变更范围重跑**　在驾驶舱点击「预览变更」，本地核对输入、配置和已有成果。确认前可查看哪些小问需要重算、哪些分题包可以复用，以及预计模型回合。新一轮沿用原分题和依赖关系，按原设置重新评审和打包。[操作与限制](docs/guides/整题自动交付.md#按变更范围重跑)

**v0.16.3 · 窄屏工作台与恢复预览**　优化开始页、频道编辑触区和论文写作区在窄屏与放大时的布局。驾驶舱显示续跑位置、已保留成果、剩余步骤和预计模型回合。

**v0.16.2 · 竞赛断点续跑**　服务重启后，在竞赛模式选择「继续推进」，系统从原回合恢复，只唤醒尚未回报的席位。已核验的小问直接复用，独立评审沿用原送审证据。通过评审后自动合稿打包，跨问引用重名会在合稿时重新编号。[恢复说明](docs/guides/整题自动交付.md#运行和恢复)

**v0.16.1 · 自主拆题与独立评委**　在竞赛模式提交题面，总控提出分题、依赖、输出与验收标准。可暂停修改或自动求解。预留评委席位后，系统收齐分题证据再独立评审，按需重做指定问题及下游，再次评审通过后合稿。[操作与限制](docs/guides/整题自动交付.md#自主拆题与任务规划)

**便携交付与 Word 验收**　正文可采用核验过的摘要图，详细图自动移入附录。Word 公式可编辑，文献键在组稿时核对。整题 ZIP 自带复现工具和依赖清单，接收方可以从空目录重跑求解和绘图。[复现说明](docs/guides/整题自动交付.md#交付与编辑)

**同题并行求解**　在建模手「04 多模型论证」勾选同题并行求解。两席独立实现入选方案，使用基线的统一评分器核对硬约束，再对三种方法执行多轮配对实验。支持单独重派受阻路线和核对首轮复现结果。[操作说明](docs/guides/建模手使用指南.md#同题并行求解)

**v0.16.0 · 整题自动交付**　在驾驶舱打开竞赛模式，粘贴题面、读取文件或选择知识库赛题。本地识别 2–20 问、附件和前置关系，核对后可直接建立缺少的编程手配置。可选全队深度审题，先核对隐含假设、附件和验收标准。总控可按依赖安排至多三问并行求解，用已核验结果表衔接下一问，再将各问的论证、实测指标、图和文献合入同一份 Word 草稿。[使用指南](docs/guides/整题自动交付.md)

**v0.15.0 · 分题自动交付**　在编程手「实验与绘图 → 单方案求解」确认启动，团队完成建模、编码、独立复跑、主图核对、复核和中文 Word 草稿。可下载交付包或载入论文手继续编辑。保留人工验收，原稿不会自动覆盖。[操作与限制](docs/guides/自动交付.md)

**本地知识库**　在建模房间选择「本地知识库」，导入 PDF、DOCX 或 UTF-8 文本，通过关键词或可选的本地多语言模型检索原文。粘贴赛题可按文档匹配相似资料，授权后团队席位可自主查阅并附上出处。智能体查阅默认关闭。建模手、编程手和论文手可按小问共享片段，交接选型出处、检索算法并生成可核对的文献标记。[使用指南](docs/guides/本地知识库.md)

**v0.14.2 · 工作台界面升级**　新增专注写作、分章节光标记忆、阶段验收进度和瓶颈定位。按 Ctrl+K 打开命令面板，在设置里切换深浅主题和缩放。新建方案时先给出操作提示，预检或保存时再标注缺项。

**v0.14.1 · 智能赛程规划**　在「竞赛模式」里设置每问难度，给论文和终检留足时间。驾驶舱会根据任务依赖和实际耗时估算剩余工期，推荐下一步先启动或验收哪一项。[查看排程说明与界面](docs/guides/建模室复核指南.md#智能赛程规划)

**v0.14.0 · 全流程竞赛模式**　在「项目驾驶舱 → 竞赛模式」设定截止时间、各问目标和前置关系。审题通过后，独立分题可并行推进，全部分题复核通过再合并论文、检查交付。进度按已验收阶段统计，支持导出复核意见与文件指纹。[查看竞赛流程](docs/guides/建模室复核指南.md#全流程竞赛模式)

**v0.13.2 · 返工与交付核验**　复核人可定向派回修正。系统在任务派发和返工时检查写入冲突，按回报时的文件指纹核对交付，列出同一时段内其他文件的变化。验收通过后可选择自动启动下一阶段。[查看设置与使用指南](docs/guides/建模室复核指南.md)

## 为什么不是普通 AI 聊天室

| 常见用法 | ModelTeam Studio |
|---|---|
| 把一个题目交给一个模型，再自己拼接答案 | 2–4 个席位分工协作；总控拆题派工，建模、编程、复核各有角色 |
| 模型绑定某一家服务 | GPT（Codex）、Claude、DeepSeek 可单选、混搭，或只用一个模型的多个独立会话 |
| “跑通了”“结果不错”只停留在聊天里 | 每个结论对应工作区文件、运行记录、文件指纹和复核状态 |
| 对话、脚本、图表和论文各自散落 | 标准交付目录 + 进度与复核面板，把协作过程收进一个本地项目 |
| 更换模型或角色要重新调整流程 | 队伍可随时重组；角色可自定义、可兼任，流程不变 |

## 先跑通：不登录模型也能看完整流程

不用先配置 Claude、Codex 或 DeepSeek，可以先让示例在本地跑一遍：

1. 从 [Releases](https://github.com/SimoLiu-dev/modelteam-studio/releases/latest) 下载最新版 ZIP，完整解压到可写目录。
2. 双击 **一键安装.bat**。首次安装需要联网，但不需要 API 密钥。
3. 双击 **启动团队菜单.bat**，点击 **新建对比示例**。
4. 打开新项目里的 `results/q1_comparison.md`，查看 4 种基线算法的配对实验、排名、图表和复核说明。

示例使用合成的日需求数据，在本地完成 5 组重复实验和出图，不会调用模型，也不会覆盖已有项目。它同时验证了本地求解、实验、绘图和复核面板是否正常。

![合成日需求示例，左侧为 MAE，右侧为求解耗时](docs/assets/comparison-demo.png)

## 一条完整工作流

```mermaid
flowchart LR
    A[赛题与附件] --> B[总控：拆题、派工、汇总]
    B --> C[建模手：假设、模型、公式]
    B --> D[编程手：求解、实验、出图]
    B --> E[复核手：独立审查、反例]
    C --> D
    D --> F[结果表、图表、复现记录]
    F --> E
    E --> B
    B --> G[论文手：章节、引用、Word]
    G --> H[人工确认与提交]
```

总控、建模手、编程手和复核手可以来自同一种或多种模型；论文手是独立工作台。每个题目有自己的项目目录和分题频道（`general`、`q1`、`q2`…），标准目录为 `inputs/`、`src/`、`results/`、`figures/`、`paper/`、`review/`。

## 队伍：模型是席位，角色可自定义

- **2–4 个席位**：GPT（Codex）、Claude、DeepSeek 可以单选或多选；每种被选模型至少占一个席位。
- **单模型也能组队**：同一模型的多个席位分别使用独立会话，共享该服务的账号和额度。
- **角色可自定义**：启动前可设置总控、建模手、编程手和复核手；同一席位可以兼任多个角色。
- **默认分工**：总控优先按 Claude → GPT → DeepSeek 的顺序选择，其余角色自动分配。
- **DeepSeek 席位**：可以参与讨论和复核；选择它作为编程手时，需要在本机手动运行实验并核验回执。

已有房间要换队伍时，先关闭服务和智能体终端，再从菜单按新分工启动；聊天记录和项目文件会保留在原目录。

## 工作台

### 建模手工作台

![建模手的审题与数据页面，左侧整理题面与输入，右侧记录目标、约束与交付要求](docs/assets/modeler.png)

桌面端采用双栏布局，工作区最大宽度为 1520 像素。阅读长题面时可以滚动中间内容，顶部切换小问与步骤，底部保存或继续。窄屏自动切换为单栏。

- 按小问提取任务、抽查数据、比较基线与候选模型；支持 LaTeX 公式预览和符号表。
- 导出分题分析报告与术语表。
- **启动深审**：总控和审查席位独立检查推导、可实现性与反例，总控归纳意见；返工清单按编号追踪问题、修改字段和验收标准。
- 支持暂停后续审、只重派一个席位、最多两轮自动修订；模型配置或输入文件变化后，原审查失效。
- 通过的修订稿经人工确认后，可把模型配置填入编程手。
- **多模型论证**：各席位独立提案、交叉评分、否决与排名，再把入选方案与基线交给配置的编程手，在隔离目录中做配对实验并核验回执。

### 编程手工作台

![编程手代码工作区，包含资源管理器、滚动预测脚本和 GPT 助手](docs/assets/programmer-ide.png)

把“求解”变成可复查的本地运行：

- **代码工作区**：VS Code 风格界面，左侧文件树、中间 Ace 编辑器；支持本地补全和 GPT 解释/补全，修改先预览，确认后再保存。
- **单方案求解**：配置模型、约束、随机种子与超时，预检后生成求解草稿；成功后继续生成绘图或复核草稿。
- **多方案对比**：支持 2–6 个方案、每方案 2–10 组重复，固定输入与种子序列；输出排名、逐次结果和帕累托前沿。
- **自动调参、灵敏度与消融实验**：内置岭回归研究（`study.py`），输出 `report.md`、`curve.csv`、`effects.csv`、`predictions.csv`、`summary.json`。
- **基线脚本模板**：回归（`mean` / `ols` / `ridge`）与时间预测（`last` / `moving` / `trend` / `seasonal`）。
- **自动调试与修复**：只处理 Python 解析器明确指出的全角标点问题；修改前备份到 `review/`，运行失败时回滚，不会自动改数据或安装依赖。

网页端只做预检、配置保存和草稿生成，**不会执行项目代码**。实际运行由你复制面板给出的本地命令，或让智能体按流程执行；两种方式选其一，避免重复运行。

### 论文手工作台

![论文手工作台预览](docs/assets/paper-preview.png)

- 支持美赛 **MCM/ICM 2027** 与国赛 **CUMCM 2026** 的写作格式。
- 分章节写作，引用已验证的实验结果与配图，生成协作审稿草稿并导出可编辑 Word。
- 美赛模式可上传排版后的本地 PDF，核对主报告与 AI 使用报告的页数。
- 工具中的检查和草稿不替代人工判断；提交前请按赛事规则如实披露 AI 使用并核对最终版本。

### 复核、绘图与交付

- **进度与复核面板**：汇总每个小问、每个阶段的最新记录；人工确认、记录返工意见、生成下一阶段草稿或交接草稿。
- **文件指纹**：确认时可绑定文件 SHA-256；文件变化、删除或不可读时，原通过记录会被标记为需重新核查。
- **Python 复现**：`solver.py` 在隔离环境执行「小样本 → 正式求解 → 核验」，记录命令、退出码、用时、输入/输出 SHA-256、随机种子和环境信息，并在独立复跑中核对结果。
- **科研绘图**：`model_plot.py` 负责样式、版式检查、矢量和灰度导出；绘图数据会与结果表按键和数值核对，彩色与灰度预览都需要目视确认。
- 清空频道前建议先导出复核记录。新引擎会在本机独立保留任务正文、回报和汇总。只依赖聊天记录的旧任务会随频道清空而消失。

## 安装与启动

### 环境要求

- **Windows 10/11**
- **64 位 Python 3.12+**；安装时勾选 PATH 和 Tcl/Tk
- 要使用智能体时，登录相应 CLI：Claude Code、Codex 或 DeepSeek API Key（可只选其一）
- Node.js 仅运行前端测试时需要，不是运行聊天室的必需依赖

### 发布版

从 [Releases](https://github.com/SimoLiu-dev/modelteam-studio/releases/latest) 下载最新 ZIP，完整解压后：

1. 双击 **一键安装.bat**，安装主程序和数值计算依赖。
2. 双击 **启动团队菜单.bat**，选择模型、岗位和项目目录。
3. 浏览器打开 <http://127.0.0.1:8300/>，在频道里直接和智能体协作。

也可以使用 `windows\` 下的单个启动器（`start.bat`、`start_codex.bat`、`start_claude.bat` 等）只启动基础聊天室或对应 CLI 智能体。

### 从源码运行

```powershell
python bootstrap.py install
.venv\Scripts\python.exe team_menu.py
```

也可以手动创建主环境：

```powershell
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe team_menu.py
```

### DeepSeek 密钥

在团队菜单的 DeepSeek 一栏点击 **设置密钥**。程序会先验证 key，再用 Windows 账户级加密（DPAPI）保存到 `data\deepseek.dpapi`。也可以设置环境变量 `DEEPSEEK_API_KEY` 作为后备；密钥只保存在本机。

## 本地优先与安全边界

- 服务默认只监听 `127.0.0.1`，每次启动生成随机 session token，并校验请求来源。
- `--allow-network` 会把服务暴露到局域网；如果智能体开启了自动批准，这相当于把本机工具执行权限交给局域网内的人。不要在公共或不可信网络上使用。
- Python 求解和绘图只在你明确执行的本地命令中运行项目脚本；网页端不会执行代码。运行前请审阅脚本。
- `data/`、`uploads/`、`config.local.toml` 属于本机私有数据，不应提交到 Git 或发送给别人。
- 发布包不包含 `.venv`、聊天记录或密钥；由 Windows 自动验证和发布检查生成。

## 文档与资源

- [文档索引](docs/README.md)
- [建模手使用指南](docs/guides/建模手使用指南.md)
- [编程手使用指南](docs/guides/编程手使用指南.md)
- [论文手使用指南](docs/guides/论文手使用指南.md)
- [绘图指南](docs/guides/绘图指南.md)
- [建模室复核指南](docs/guides/建模室复核指南.md)
- [上游完整英文文档](docs/README.upstream.md)

## 仓库地图

| 模块 | 职责 |
|---|---|
| `app.py` / `run.py` | 聊天室服务、WebSocket/REST、MCP 服务入口 |
| `team_menu.py` / `team_roles.py` | 智能体菜单、席位分配与自定义分工 |
| `model_room.py` / `model_board.py` | 建模室项目约定、进度、复核与文件指纹 |
| `modeler.py` / `deep_review.py` / `model_debate.py` | 建模手辅助、多席位深审、多模型论证 |
| `programmer.py` / `code_workspace.py` / `experiments.py` / `study.py` / `starter.py` / `repair.py` | 编程手工作台、代码编辑、实验、调参与修复 |
| `solver.py` / `model_plot.py` | 隔离求解、独立复跑、科研绘图与导出 |
| `paper_workspace.py` / `mcm_report.py` | 论文写作工作台与竞赛报告相关逻辑 |
| `static/` | 网页前端、代码编辑器、本地 vendor 与 mathlib 资源 |
| `docs/` | 中文指南、上游文档、截图资源 |
| `tests/` | 单元测试、UI 回归、烟测与数值验证 |
| `.github/workflows/` | Windows 自动验证与标签发布 |

## 开发、测试与发布

```powershell
# Python 单元测试
.venv\Scripts\python.exe -m unittest discover -s tests

# 打包与发布检查
python build_release.py
python tests\check_release.py
```

`tests/` 还包含 `model_ui.cjs`、`model_board_ui.cjs`、`modeler_ui.cjs`、`paper_ui.cjs`、`programmer_smoke.py`、`ide_browser.py` 等前端/浏览器与集成测试；部分需要 Node.js、jsdom 或本机已登录的 CLI，运行前请先阅读对应文件说明。

安装 Node.js 和 Chrome 后，可运行 Windows CI 使用的 390 像素、125% 缩放回归。测试使用临时房间，无需连接智能体。

```powershell
New-Item -ItemType Directory .venv/model-ui -Force | Out-Null
Copy-Item tests/package*.json .venv/model-ui/
npm ci --prefix .venv/model-ui --ignore-scripts
.venv\Scripts\python.exe tests\workbench_browser.py ../narrow-playwright-results --narrow
```

推送 `v*` 标签会触发 Windows 自动验证；版本标签与 `VERSION` 一致且验证通过后，自动发布 ZIP 与 SHA-256。

## 平台说明

- 团队菜单、DeepSeek 密钥、建模/编程手/论文手工作台主要按 **Windows** 环境开发和验证。
- 基础聊天室和上游 agentchattr 也支持 macOS/Linux；macOS/Linux 使用 `macos-linux/start_*.sh`，自动触发需要 `tmux`。
- 论文手提供的是写作和检查辅助；竞赛规则、AI 使用披露与最终提交内容由使用者负责。

## 许可证与致谢

本项目采用 **MIT License**，原始版权归 **Ben Curtis** 所有，见 [LICENSE](LICENSE)。上游项目：[bcurts/agentchattr](https://github.com/bcurts/agentchattr)。

本仓库是在上游基础上所做的本地增强版本，并非上游官方发行版。上游完整功能文档（英文）见 [docs/README.upstream.md](docs/README.upstream.md)。
