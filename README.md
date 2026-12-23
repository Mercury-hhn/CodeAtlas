# CodeAtlas

**本地优先的全栈代码架构图谱、变更演化与源码认知工作台（V1.0）**

CodeAtlas 通过 **Tree-sitter AST 静态解析**、**NetworkX 依赖图算法** 与 **SQLite 本地持久化**，将任意多语言本地代码仓库展开为可交互的架构图纸、业务时序双轨图、数据表与状态机血缘图，并提供 Git 提交级架构演化对比、PR 架构门禁 CLI、源码自测教练以及本地 MCP Server。

> **隐私与安全原则**：全流程纯本地只读扫描，绝不修改目标仓库源码文件，无需云端上传或外部图数据库；**零 LLM API Key 开箱可用**，接入任意 OpenAI 兼容模型（DeepSeek / 硅基流动 / 通义千问 / OpenRouter / OpenAI / 本地 Ollama）后自动解锁增强语义解读与答辩教练能力。

---

## 核心能力一览

### 1. 解析引擎 3.0：突破单语言 IDE 盲区
- **多语言深度解析**：完整支持 Java、Python、TypeScript / JavaScript、Vue 3 SFC（含 `<script>` / `<script setup>` 行号偏移精准校准）、MyBatis XML 与 Redis Lua，自动遵守 `.gitignore` 并跳过构建/依赖目录。
- **跨栈五维缝合**：自动识别 Java 方法重载参数签名、Spring/Dubbo 接口到实现穿透（`CALLS_RPC` / `CALLS_IMPL`）、前后端 HTTP 契约（`CALLS_API`）、SQL 数据表读写血缘（`READS` / `WRITES`）与 Redis 缓存/锁节点。
- **隐式框架控制流**：自动追踪 `PUBLISHES_EVENT`（事件发布/监听）、`ASYNC_DISPATCH`（`@Async` 异步）、`SCHEDULES_RECONCILE`（`@Scheduled` 定时）、`AOP_INTERCEPTS`（`@Aspect` 切面）与 `OUTBOX_RELAYS`（发件箱投递）。
- **多仓微服务联邦**：自由组合多个本地已索引仓库创建联邦 Workspace，自动识别跨仓共享表（`SHARED_TABLE`）与跨仓接口调用（`CROSS_REPO_HTTP` / `CROSS_REPO_RPC`）。
- **SHA-256 增量同步与只读热监听（Watch Mode）**：毫秒级文件哈希比对，开启热监听后自动感知代码变更并静默刷新图谱。

### 2. 五大精简交互工作区
| 工作区 | 核心功能 |
| --- | --- |
| **工作区** | 本地仓库只读导入（4 步实时进度）、多仓微服务联邦搭建、一键导出单文件离线 HTML 报告 |
| **架构百科** | Living Architecture Wiki 自动生成、系统边界总览、Top 3–5 核心业务主链路步进导览（Auto Tour） |
| **架构图谱** | **L1 模块 → L2 文件 → L3 符号**三层交互下钻与泳道视图；**「问图谱」GraphRAG GPS** 自然语言点亮子图；**异常/回滚双轨交互时序图**；**表级读写血缘 & 字段状态机流转图** |
| **变更与演化** | 单符号假设影响面（Blast Radius）；**Git Commit 架构级 Diff 对比**（5 项架构红线审计）；**Churn × Fan-in 演化热点象限图** |
| **体检与自测** | **Architecture X-Ray 架构健康体检**（循环依赖全屏红环、分层越权、零测试高危写库接口、悬空 API + 一键生成 Cursor/Codex 修复 Prompt）；**4 层源码级面试/答辩自测教练**（薄弱项持久化 + **STAR 答辩讲稿 & 简历亮点生成**） |

### 3. 开发者工作流集成
- **源码行号溯源 + 只读 `[AI]` 虚拟行内注释**：点击任意图谱节点或时序步骤定位精确行号，支持代码内点击调用词双向穿梭、只读 AI 虚拟中文注释开关，以及 `Cursor` / `VS Code` 一键深链直跳。
- **全局 `⌘K / Ctrl+K` 命令面板**：全仓符号毫秒级检索与快捷工作区/主题/同步指令。
- **零依赖单文件离线 HTML 交互报告**：一键导出包含交互拓扑、核心链路与健康体检摘要的单 `.html` 文件，脱离后端双击本地直接演示。
- **PR 架构门禁 CLI（`backend/arch_gate.py`）**：可嵌入本地 pre-commit 或 GitHub Actions，出现新增循环依赖或分层越权时自动返回非零退出码拦截合入。
- **本地 MCP Server（`backend/mcp_server.py`）**：通过 stdio JSON-RPC 2.0 为 Cursor、Claude Code、Codex 等 AI Coding Agent 暴露 9 个架构与影响面工具。

---

## 技术栈

- **后端**：Python 3.12 · FastAPI · Uvicorn · Tree-sitter (`tree-sitter-language-pack`) · NetworkX · SQLite · Pydantic v2 · Pytest
- **前端**：React 19 · TypeScript · Vite 6（路由级 `React.lazy` 分包）· `@xyflow/react` · Dagre · Tailwind CSS v4 · Lucide Icons · Vitest
- **视觉设计**：Studio Light（极简建筑制图桌浅色主题）与 Obsidian Carbon（碳黑暗色主题）双主题一键切换。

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

打开浏览器访问 http://127.0.0.1:5173/ 。可以先输入本项目内置的多语言示例仓绝对路径 `<repo_root>/backend/tests/fixtures/sample_polyglot` 体验完整功能，再导入你自己的本地代码仓。

> **配置 LLM（可选）**：点击右上角「AI 模型配置」弹窗即可可视化选择厂商预设、测试连通性并热生效（密钥仅保存在本地 `data/codeatlas.db` 中，不会上传或回传明文）。也可以复制 `.env.example` 为 `backend/.env` 配置。

---

## PR 架构门禁 CLI 与本地 MCP Server

### PR 架构门禁 CLI（用于 pre-commit / CI）
```bash
python backend/arch_gate.py --repo /path/to/your-repo --base HEAD~1 --head HEAD
python backend/arch_gate.py --repo /path/to/your-repo --base HEAD --head WORKING_TREE --strict
```
- 退出码 `0`：通过；`1`：存在警告（启用 `--strict` 时）；`2`：检测到新增循环依赖或严重分层越权（阻断合入）。

### 接入本地 MCP Server（Cursor / Claude Code / Codex）
在你的 MCP 客户端配置中添加 stdio 服务：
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

## 运行测试

```bash
# 后端单元测试与集成测试
cd backend
pytest -q

# 前端类型检查、单元测试与生产构建
cd frontend
npx tsc --noEmit
npx vitest run
npm run build
```

---

## 目录结构

```text
CodeAtlas/
├── backend/
│   ├── app/
│   │   ├── api/            # FastAPI REST & SSE 路由
│   │   ├── db/             # SQLite Schema 与数据访问层
│   │   ├── parser/         # Tree-sitter 多语言解析器与依赖图构建引擎
│   │   └── services/       # 图谱/影响面/血缘/状态机/Git演化/X-Ray/自测/联邦/离线报告服务
│   ├── tests/              # 后端全量测试套件 + 内置 sample_polyglot 多语言测试仓
│   ├── arch_gate.py        # PR 架构门禁 CLI
│   └── mcp_server.py       # 本地 stdio MCP Server
├── frontend/
│   └── src/
│       ├── api/            # 后端 REST & SSE 客户端
│       ├── components/     # 5 大工作区组件、React Flow 画布、时序图、血缘图、命令面板等
│       └── __tests__/      # Vitest 前端测试
├── docs/                   # 架构与迭代设计文档
├── scripts/                # 启动脚本
├── data/                   # 本地运行时 SQLite 目录（已由 .gitignore 忽略）
├── .env.example            # 可选环境变量模板
└── LICENSE                 # MIT License
```

---

## License

本项目基于 [MIT License](./LICENSE) 开源。
