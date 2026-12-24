# CodeAtlas

**本地优先的代码架构分析工具。** 将陌生仓库转换为可交互的依赖图、SQL 数据血缘、变更影响范围和架构检查结果，让开发者与 AI 编程助手共享结构化代码上下文。

![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square)
![React](https://img.shields.io/badge/React-19-149ECA?style=flat-square)
![SQLite](https://img.shields.io/badge/SQLite-local-18181B?style=flat-square)
![MCP](https://img.shields.io/badge/MCP-9_tools-059669?style=flat-square)
[![License](https://img.shields.io/badge/License-MIT-18181B?style=flat-square)](LICENSE)

[演示](#演示) · [快速开始](#快速开始) · [核心场景](#核心场景) · [CLI 与 MCP](#cli-与-mcp) · [工程设计](#工程设计)

## 演示

https://github.com/user-attachments/assets/c85f54cd-fd0f-45e5-8720-122253947c12

基于 Tree-sitter AST、NetworkX 与 SQLite 的静态分析，不修改目标仓库。无模型 API Key 时仍可使用核心离线功能；配置兼容 LLM 后可使用增强语义能力。静态分析结果仍受解析器支持范围、动态分派和反射等因素限制。

## 快速开始

准备 Python 3.12+ 和 Node.js 20+。

```powershell
# Windows PowerShell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
cd ../frontend
npm install
cd ..
.\scripts\dev.ps1
```

打开 http://127.0.0.1:5173/，导入本地项目路径；也可先探索 `backend/tests/fixtures/sample_polyglot`。

<details>
<summary>macOS / Linux 手动启动</summary>

```bash
# 终端 1
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

```bash
# 终端 2
cd frontend
npm install
npm run dev -- --host 127.0.0.1 --port 5173
```

</details>

## 核心场景

### 读懂陌生代码

依赖图与架构 Wiki 帮助定位业务入口和源码行号；支持只读虚拟注释与 IDE 跳转。

[![代码架构 Wiki](docs/assets/03-architecture-wiki.png)](docs/assets/03-architecture-wiki.png)

<details>
<summary>改代码之前：SQL 表级血缘与多跳影响分析</summary>

通过读写关系图和调用链分析，定位可能受变更影响的模块并推荐回归测试。

[![SQL 数据血缘](docs/assets/06-data-lineage.png)](docs/assets/06-data-lineage.png)

[![多跳影响范围](docs/assets/04-impact-sandbox.png)](docs/assets/04-impact-sandbox.png)

</details>

<details>
<summary>架构体检与暗色工作台</summary>

检测循环依赖、分层违规、高扇入热点、缺少测试的写库路径等候选风险，生成修复建议和可导出的离线报告。结果需要结合实际代码复核。

[![架构体检](docs/assets/05-xray-audit.png)](docs/assets/05-xray-audit.png)

[![暗色工作台](docs/assets/02-graph-dark.png)](docs/assets/02-graph-dark.png)

</details>

## CLI 与 MCP

**PR 架构门禁**：将新增依赖问题用于本地检查或 CI。

```bash
python backend/arch_gate.py --repo /path/to/repo --base HEAD~1 --head HEAD
python backend/arch_gate.py --repo /path/to/repo --base HEAD --head WORKING_TREE --strict
```

退出码：0 通过；1 严格模式下存在警告；2 新增循环依赖或严重分层违规。

**本地 MCP 服务**：通过 stdio 提供 9 个结构化查询工具。以下为使用 `mcpServers` 结构的客户端配置示例，需按客户端实际格式和本机路径调整。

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

Windows 解释器路径为 `backend\.venv\Scripts\python.exe`。Codex 可按其当前 MCP 配置格式使用相同的命令和参数，不直接套用上面的 JSON。

## 工程设计

```mermaid
flowchart LR
    A["本地源码"] --> B["Tree-sitter AST"]
    B --> C["NetworkX 图分析"]
    C --> D["SQLite 本地索引"]
    D --> E["FastAPI"]
    E --> F["React 可视化"]
    D --> G["CLI / MCP"]
```

- 后端：Python 3.12、FastAPI、Tree-sitter、NetworkX、SQLite、Pytest。
- 前端：React 19、TypeScript、Vite、React Flow、Dagre、Tailwind CSS、Vitest。
- 验证入口（分别在两个终端执行）：

```bash
cd backend && pytest -q
```

```bash
cd frontend && npx tsc --noEmit && npx vitest run && npm run build
```

[原版完整 README：详细目录、对比和功能实现说明](https://github.com/Mercury-hhn/CodeAtlas/blob/16e5b2042b78d0bd07ed1effcc8ab7222f465280/README.md) · [MIT License](LICENSE)

由 [Mercury](https://github.com/Mercury-hhn) 维护。
