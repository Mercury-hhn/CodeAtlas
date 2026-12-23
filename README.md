<div align="center">

# CodeAtlas

**本地优先的全栈代码架构图谱、数据血缘、变更影响面与工程体检工作台（V1.0）**

*把任意多语言本地代码库，在秒级展开为可交互的架构图纸、数据血缘拓扑与风险雷达*

[![Version](https://img.shields.io/badge/Release-v1.0-1D4ED8?style=flat-square)](#)
[![Python](https://img.shields.io/badge/Python-3.12_+_FastAPI-18181B?style=flat-square&logo=python&logoColor=3776AB)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-19_+_TypeScript-18181B?style=flat-square&logo=react&logoColor=61DAFB)](https://react.dev/)
[![Tree-sitter](https://img.shields.io/badge/Parser-Tree--sitter_AST-18181B?style=flat-square)](#)
[![MCP](https://img.shields.io/badge/MCP-Stdio_Server_(9_Tools)-059669?style=flat-square)](#接入本地-mcp-servercursor--claude-code--codex)
[![License](https://img.shields.io/badge/License-MIT-18181B?style=flat-square)](./LICENSE)

<br/>

<img src="docs/assets/demo.gif" alt="CodeAtlas V1.0 真实交互演示" width="96%" />

<br/>
<sub>实机交互录屏：核心主链路步进导览 → 只读 <code>[AI]</code> 虚拟行内注释与滚轮浏览 → SQL 表级数据血缘 → Architecture X-Ray 健康体检 → 多跳影响面沙盘 → <code>⌘K</code> 实时检索 → Obsidian Carbon 碳黑暗色切换（基于 CodeAtlas 自身仓库实测：83 文件 / 629 节点 / 1,112 条依赖边，索引 &lt; 1 秒）。</sub>

</div>

---

> **隐私与零门槛原则**：全流程纯本地只读扫描，**绝不修改目标仓库源码文件**，无需上传云端或搭建 Neo4j 等重型图数据库；**零 LLM API Key 开箱可用**，接入任意 OpenAI 兼容模型（DeepSeek / 硅基流动 / 通义千问 / OpenRouter / OpenAI / 本地 Ollama）即可解锁增强语义解读与答辩教练能力。

---

## 界面全景预览

### 1. 主链路交互导览、源码双向穿梭与双主题美学

> 默认采用 **Studio Light** 极简建筑制图桌美学，右上角一键切换 **Obsidian Carbon** 碳黑暗色主题；支持跨 Service 层与 SQL 表层的泳道拓扑、精确行号高亮、**只读 `[AI]` 虚拟行内注释**以及 `Cursor` / `VS Code` 一键深链直跳。

| Studio Light（极简工程图纸浅色） | Obsidian Carbon（碳黑暗色极简） |
| :---: | :---: |
| ![Studio Light 架构图谱与虚拟注释](docs/assets/01-graph-workspace.png) | ![Obsidian Carbon 暗色模式](docs/assets/02-graph-dark.png) |

### 2. SQL 表级数据血缘 & 改动影响面沙盘（Blast Radius）

| 表级读写血缘（写入入口 → 写入方 → 表资产 → 读取方 → 消费出口） | 多跳改动影响面沙盘（Hop 0 → Hop 2 + 自动推荐必跑回归测试） |
| :---: | :---: |
| ![SQL 表级数据血缘拓扑](docs/assets/06-data-lineage.png) | ![改动影响面沙盘](docs/assets/04-impact-sandbox.png) |

### 3. 活体架构百科（Living Wiki）& Architecture X-Ray 架构体检

| Living Architecture Wiki（自动生成项目百科与主链路入口） | Architecture X-Ray（架构健康评分 + 脆弱热点拓扑 + 一键修复单） |
| :---: | :---: |
| ![活体架构百科](docs/assets/03-architecture-wiki.png) | ![Architecture X-Ray 架构健康体检](docs/assets/05-xray-audit.png) |

---

## 核心能力一览

### 1. 多语言解析引擎 3.0：打通单语言 IDE 盲区
- **多栈静态 AST 解析**：完整支持 **Java、Python、TypeScript / JavaScript、Vue 3 SFC**（含 `<script>` / `<script setup>` 行号偏移精准校准）、**MyBatis XML** 与 **Redis Lua**，自动遵守 `.gitignore` 并跳过构建/依赖目录。
- **跨栈五维缝合**：自动识别 Java 方法重载签名、Spring/Dubbo 接口到实现穿透（`CALLS_RPC` / `CALLS_IMPL`）、前后端 HTTP 契约（`CALLS_API`）、SQL 数据表读写血缘（`READS` / `WRITES`）与 Redis 缓存/锁原语。
- **隐式框架控制流**：自动追踪事件发布/监听（`PUBLISHES_EVENT`）、`@Async` 异步派发、`@Scheduled` 定时任务、`@Aspect` 切面拦截与本地消息发件箱（`OUTBOX_RELAYS`）。
- **多仓微服务联邦 + 热监听**：自由组合多个本地仓搭建联邦工作区，自动识别跨仓共享表与跨仓调用；基于 SHA-256 的毫秒级增量同步与只读 Watch Mode 自动刷新图谱。

### 2. 五大精简交互工作区

| 工作区 | 核心场景与亮点 |
| :--- | :--- |
| **工作区** | 本地仓库只读导入（4 步实时进度）、多仓微服务联邦搭建、**一键导出零依赖单文件离线 HTML 交互报告** |
| **架构百科** | **Living Architecture Wiki** 自动编纂、系统边界与技术栈雷达、Top 核心业务主链路步进导览（Auto Tour） |
| **架构图谱** | **L1 模块 → L2 文件 → L3 符号**三层下钻与分层泳道；**「问图谱」GraphRAG GPS** 自然语言点亮子图；**异常/回滚双轨时序图**；**SQL 表级读写血缘 & 状态机流转图** |
| **变更与演化** | 单符号与 Git 改动**影响面沙盘（Blast Radius）**；**Git Commit 架构级 Diff 对比**（5 项红线审计）；**改频 × 扇入腐化热点象限图** |
| **体检与自测** | **Architecture X-Ray 架构健康体检**（循环依赖红环、分层越权、高扇入脆弱热点、悬空 API + 一键生成 Cursor/Codex 修复 Prompt）；**4 层源码级面试/答辩自测教练** + STAR 讲稿生成 |

### 3. 工程工作流深度集成
- **只读 `[AI]` 虚拟行内注释 & 双向代码穿梭**：点击图谱节点定位精确源码行号，支持无注释老代码一键叠加只读中文虚拟注释（零磁盘改写、零 Git 污染），代码内点击调用标识符可直接下钻。
- **全局 `⌘K / Ctrl+K` 命令面板**：毫秒级全仓符号定位与工作区/主题/热同步快捷指令。
- **PR 架构门禁 CLI（`backend/arch_gate.py`）**：接入 pre-commit 或 GitHub Actions，新增循环依赖或严重分层越权时自动返回非零退出码阻断合入。
- **本地 MCP Server（`backend/mcp_server.py`）**：通过 stdio JSON-RPC 2.0 为 Cursor、Claude Code、Codex 等 AI Coding Agent 暴露 9 个架构与影响面工具。

---

## 快速开始

### 环境要求
- **Python 3.12+**
- **Node.js 20+** 与 npm

### 1. 安装后端依赖

```bash
cd backend
python -m venv .venv
```

**Windows (PowerShell):**
```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**macOS / Linux:**
```bash
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. 安装前端依赖

```bash
cd frontend
npm install
```

### 3. 启动服务

**Windows 一键启动：**
```powershell
.\scripts\dev.ps1
```

**跨平台手动启动（两个终端）：**
```bash
# 终端 1：启动后端 (http://127.0.0.1:8000)
cd backend
uvicorn app.main:app --host 127.0.0.1 --port 8000

# 终端 2：启动前端 (http://127.0.0.1:5173)
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173
```

打开浏览器访问 `http://127.0.0.1:5173/`。可以先输入内置多语言示例仓路径 `<repo_root>/backend/tests/fixtures/sample_polyglot` 或直接导入 `CodeAtlas` 仓库自身体验完整能力。

> **配置 LLM（可选）**：点击右上角「配置 AI」弹窗即可选择厂商预设并测试连通性（密钥仅存本地 `data/codeatlas.db`，不上传或回传明文）；也可复制 `.env.example` 为 `backend/.env`。

---

## PR 架构门禁 CLI 与本地 MCP Server

### PR 架构门禁 CLI（pre-commit / CI）
```bash
python backend/arch_gate.py --repo /path/to/your-repo --base HEAD~1 --head HEAD
python backend/arch_gate.py --repo /path/to/your-repo --base HEAD --head WORKING_TREE --strict
```
- 退出码 `0`：通过；`1`：存在警告（`--strict` 模式下）；`2`：检测到新增循环依赖或严重分层越权（阻断合入）。

### 接入本地 MCP Server（Cursor / Claude Code / Codex）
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
> Windows 下 `command` 请改为 `backend\.venv\Scripts\python.exe`。

---

## 技术栈与质量验证

| 层级 | 技术选型 |
| :--- | :--- |
| **后端引擎** | Python 3.12 · FastAPI · Uvicorn · Tree-sitter (`tree-sitter-language-pack`) · NetworkX · SQLite · Pydantic v2 · Pytest |
| **前端工作台** | React 19 · TypeScript · Vite 6（`React.lazy` 路由分包）· `@xyflow/react` · Dagre · Tailwind CSS v4 · Lucide Icons · Vitest |

```bash
# 后端单元测试与集成测试
cd backend && pytest -q

# 前端类型检查、单元测试与生产构建
cd frontend && npx tsc --noEmit && npx vitest run && npm run build
```

<details>
<summary><strong>展开查看仓库目录结构</strong></summary>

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
├── docs/
│   └── assets/             # 真实交互演示 GIF 与高清工作区截图
├── scripts/                # 启动脚本
├── data/                   # 本地运行时 SQLite 目录（.gitignore 忽略）
├── .env.example            # 可选环境变量模板
└── LICENSE                 # MIT License
```

</details>

---

<div align="center">
  <sub>Built with love by <a href="https://github.com/Mercury-hhn">Mercury</a> · Released under the <a href="./LICENSE">MIT License</a></sub>
</div>
