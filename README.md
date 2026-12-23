<div align="center">

# CodeAtlas

**本地优先的全栈代码架构图谱、数据血缘与变更影响面引擎**

[![Release](https://img.shields.io/badge/Release-v1.0-1D4ED8?style=flat-square)](#)
[![Stack](https://img.shields.io/badge/Python_3.12_+_React_19-18181B?style=flat-square)](#技术栈与测试)
[![MCP](https://img.shields.io/badge/MCP_Server-9_Tools-059669?style=flat-square)](#接入本地-mcp-servercursor--claude-code--codex)
[![License](https://img.shields.io/badge/License-MIT-18181B?style=flat-square)](./LICENSE)

[快速开始](#快速开始) · [与同类工具对比](#为什么做-codeatlas) · [核心场景](#核心工程场景) · [MCP 与 PR 门禁](#pr-架构门禁-cli-与本地-mcp-server) · [目录结构](#目录结构)

</div>

<br/>

CodeAtlas 通过 **Tree-sitter AST 静态解析**、**NetworkX 依赖图算法** 与 **SQLite 本地持久化**，在秒级把多语言本地仓库展开为可交互的架构图纸、SQL 表级数据血缘、多跳改动影响面沙盘与架构健康体检报告；同时内置 **PR 架构门禁 CLI** 与 **本地 stdio MCP Server**，让人类工程师与 AI Coding Agent 共享同一套零幻觉的工程结构事实。

> **本地优先 · 零外部依赖 · 零 API Key 可用**：全流程只读扫描，绝不修改目标仓库文件；无需部署 Neo4j 等图数据库，**不配任何 LLM API Key 也能完整使用静态建图、影响面、血缘、X-Ray 体检与离线虚拟注释**，配置 OpenAI 兼容模型后自动解锁增强语义能力。

<!-- 提示：将本地生成的 CodeAtlas_Demo_1080p.mp4 直接拖入 GitHub 网页编辑框替换下方图片，即可自动转为 GitHub 原生 30fps 高清视频播放器 -->
<p align="center">
  <img src="docs/assets/01-graph-workspace.png" alt="CodeAtlas 架构主链路泳道与只读虚拟注释" width="96%" />
</p>

---

## 快速开始

需要 **Python 3.12+** 与 **Node.js 20+**，本地 30 秒启动：

```bash
# 1. 安装后端依赖
cd backend && python -m venv .venv
.\.venv\Scripts\Activate.ps1        # macOS / Linux: source .venv/bin/activate
pip install -r requirements.txt

# 2. 安装前端依赖
cd ../frontend && npm install

# 3. 启动前后端（Windows 一键脚本）
cd .. && .\scripts\dev.ps1
```

<details>
<summary>macOS / Linux 手动启动命令</summary>

```bash
# 终端 1：后端 API (http://127.0.0.1:8000)
cd backend && uvicorn app.main:app --host 127.0.0.1 --port 8000

# 终端 2：前端工作台 (http://127.0.0.1:5173)
cd frontend && npm run dev -- --host 127.0.0.1 --port 5173
```

</details>

打开 `http://127.0.0.1:5173/`，直接导入本地项目路径（或先导入内置多语言示例仓 `backend/tests/fixtures/sample_polyglot` / 本仓库自身）即可体验。

---

## 为什么做 CodeAtlas？

社区已有不少优秀的代码理解与图谱工具（如 `GitNexus`、`DeepWiki-Open`、`CodeGraphContext`），CodeAtlas 的定位并非替代它们，而是针对 **全栈业务开发与工程治理的真实痛点** 做一体化垂直深耕：

| 对比维度 | CodeAtlas | DeepWiki-Open | GitNexus | CodeGraphContext |
| :--- | :--- | :--- | :--- | :--- |
| **开源协议** | **MIT（完全可商用）** | MIT | PolyForm Noncommercial | MIT |
| **零 LLM Key 离线运行** | **支持（AST + 图算法引擎）** | 否（强依赖 LLM 生成） | 支持 | 支持 |
| **存储与部署门槛** | **单机 SQLite，零外部数据库** | 需配置 LLM / Docker | 零服务端 / 本地索引 | 需 Neo4j / FalkorDB 等图库 |
| **中国企业全栈跨栈缝合** | **Java / Spring / Dubbo / MyBatis XML / Redis Lua / Vue 3 SFC** | 通用文本总结 | 通用多语言符号 | 通用多语言符号 |
| **SQL 表级血缘 & 状态机** | **内置 5 泳道表读写血缘 + 字段状态机** | 无 | 无 | 基础图查询 |
| **架构体检 & PR 门禁 CLI** | **X-Ray 违规拓扑 + 修复单 + CI 门禁** | 无 | 侧重 Agent 检索 | 无 |
| **AI Coding Agent 集成** | **内置 stdio MCP Server（9 个工具）** | 无 | 内置 MCP | 内置 MCP |

---

## 核心工程场景

### 1. 接手陌生仓库：活体架构百科 + 主链路泳道导览
自动识别项目业务域与核心入口，生成 **Living Architecture Wiki** 与步进式主链路导览；点击任意节点即可定位精确源码行号，支持无注释老代码一键叠加 **只读 `[AI]` 虚拟行内注释**（零磁盘改写、零 Git 污染），并支持 `Cursor` / `VS Code` 一键深链直跳。

<p align="center">
  <img src="docs/assets/03-architecture-wiki.png" alt="Living Architecture Wiki 活体架构百科" width="94%" />
</p>

### 2. 改代码前先评估风险：SQL 数据血缘 & 多跳影响面沙盘
针对改库表字段或核心 Service 方法最容易“改一处崩一片”的痛点，CodeAtlas 将静态调用链延伸到 **SQL 表级读写血缘（写入入口 → 写入方 → 表资产 → 读取方 → 消费出口）** 与 **多跳改动影响面沙盘（Blast Radius）**，并自动匹配应回归的测试文件与命令。

| SQL 表级读写血缘拓扑 | 多跳改动影响面沙盘（Hop 0 → Hop 2 + 必跑测试） |
| :---: | :---: |
| ![SQL 表级数据血缘](docs/assets/06-data-lineage.png) | ![多跳改动影响面沙盘](docs/assets/04-impact-sandbox.png) |

### 3. 架构腐化治理：Architecture X-Ray 体检与答辩教练
内置零误报静态体检引擎，自动定位 **循环依赖、分层越权、高扇入脆弱热点、零测试高危写库接口与悬空前端 API**，一键生成可直接丢给 Cursor / Codex 的结构化修复 Prompt；同时内置 **4 层源码级面试/答辩自测教练** 与 **单文件离线 HTML 报告导出**。

<p align="center">
  <img src="docs/assets/05-xray-audit.png" alt="Architecture X-Ray 架构健康体检" width="94%" />
</p>

### 4. 为长时间阅读代码打磨的双主题工作台
默认采用 **Studio Light** 极简工程图纸美学，右上角一键切换 **Obsidian Carbon** 碳黑暗色主题，配合 `⌘K / Ctrl+K` 全局命令面板与 SHA-256 增量热监听（Watch Mode），日常开发无感同步。

<details>
<summary>展开查看 Obsidian Carbon 暗色模式实机效果</summary>
<br/>
<p align="center">
  <img src="docs/assets/02-graph-dark.png" alt="Obsidian Carbon 碳黑暗色工作台" width="94%" />
</p>
</details>

---

## PR 架构门禁 CLI 与本地 MCP Server

### PR 架构门禁 CLI（pre-commit / GitHub Actions）

```bash
python backend/arch_gate.py --repo /path/to/your-repo --base HEAD~1 --head HEAD
python backend/arch_gate.py --repo /path/to/your-repo --base HEAD --head WORKING_TREE --strict
```

- 退出码 `0`：通过；`1`：存在警告（`--strict` 模式）；`2`：检测到新增循环依赖或严重分层越权（阻断合入）。

### 接入本地 MCP Server（Cursor / Claude Code / Codex）

为你的 AI Coding Agent 暴露 9 个确定性架构查询、影响面分析与数据血缘工具，替代高 Token 消耗的盲目全仓 grep：

```json
{
  "mcpServers": {
    "codeatlas": {
      "command": "/path/to/CodeAtlas/backend/.venv/bin/python",
      "args": ["/path/to/CodeAtlas/backend/mcp_server.py"]
    }
  }
}
```

> Windows 下请将 `command` 设为 `backend\.venv\Scripts\python.exe`。

---

## 技术栈与测试

- **后端**：Python 3.12 · FastAPI · Uvicorn · Tree-sitter (`tree-sitter-language-pack`) · NetworkX · SQLite · Pydantic v2 · Pytest
- **前端**：React 19 · TypeScript · Vite 6（`React.lazy` 路由分包）· `@xyflow/react` · Dagre · Tailwind CSS v4 · Lucide Icons · Vitest

```bash
cd backend && pytest -q
cd frontend && npx tsc --noEmit && npx vitest run && npm run build
```

## 目录结构

<details>
<summary>展开查看完整目录树</summary>

```text
CodeAtlas/
├── backend/
│   ├── app/
│   │   ├── api/            # FastAPI REST & SSE 路由
│   │   ├── db/             # SQLite Schema 与数据访问层
│   │   ├── parser/         # Tree-sitter 多语言解析器与依赖图构建引擎
│   │   └── services/       # 图谱 / 影响面 / 血缘 / 状态机 / Git演化 / X-Ray / 自测 / 联邦 / 离线报告
│   ├── tests/              # 后端全量测试套件 + 内置 sample_polyglot 多语言测试仓
│   ├── arch_gate.py        # PR 架构门禁 CLI
│   └── mcp_server.py       # 本地 stdio MCP Server
├── frontend/
│   └── src/
│       ├── api/            # 后端 REST & SSE 客户端
│       ├── components/     # 5 大工作区组件、React Flow 画布、时序图、血缘图、命令面板
│       └── __tests__/      # Vitest 前端测试
├── docs/assets/            # 高清实机截图
├── scripts/                # 启动脚本
├── .env.example            # 可选 LLM 环境变量模板
└── LICENSE                 # MIT License
```

</details>

---

<div align="center">
  <sub>Built by <a href="https://github.com/Mercury-hhn">Mercury</a> · Released under the <a href="./LICENSE">MIT License</a></sub>
</div>
