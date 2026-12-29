<p align="center"><img src="docs/assets/codeatlas-mark.svg" width="68" height="68" alt="CodeAtlas logo" /></p>

<h1 align="center">CodeAtlas</h1>

<p align="center"><strong>看清代码结构，再决定改哪里。</strong><br />本地架构图谱、SQL 数据血缘、改动影响分析与 AI 编程 MCP。</p>

<p align="center">
  <a href="https://github.com/Mercury-hhn/CodeAtlas/releases/latest"><img src="https://img.shields.io/github/v/release/Mercury-hhn/CodeAtlas?style=flat-square&amp;label=Release&amp;color=2563EB" alt="Latest Release" /></a>
  <img src="https://img.shields.io/badge/Tauri_v2-Windows-24C8D8?style=flat-square" alt="Tauri v2 Windows" />
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square" alt="Python" />
  <img src="https://img.shields.io/badge/React-19-149ECA?style=flat-square" alt="React" />
  <img src="https://img.shields.io/badge/MCP-9_tools-059669?style=flat-square" alt="MCP" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-18181B?style=flat-square" alt="License" /></a>
</p>

<p align="center">
  <a href="https://github.com/Mercury-hhn/CodeAtlas/releases/latest">下载桌面版</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#核心场景">功能</a> ·
  <a href="#cli-与-mcp">CLI &amp; MCP</a> ·
  <a href="#工程设计">技术栈</a>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/02-graph-dark.png" />
    <img src="docs/assets/01-graph-workspace.png" width="96%" alt="CodeAtlas architecture graph workspace" />
  </picture>
</p>
<p align="center"><sub>本地代码依赖图 · 浅色 / 深色模式</sub></p>

---

## 演示

<p align="center"><a href="docs/assets/codeatlas-demo.webp"><img src="docs/assets/codeatlas-demo.webp" width="100%" alt="CodeAtlas 实际操作演示：架构图谱、源码定位、影响分析" /></a></p>
<p align="center"><sub>实际操作演示 · 点击查看完整动图</sub></p>

基于 Tree-sitter AST、NetworkX 与 SQLite 的静态分析，不修改目标仓库。无模型 API Key 时仍可使用核心离线功能；配置兼容 LLM 后可使用增强语义能力。静态分析结果仍受解析器支持范围、动态分派和反射等因素限制。

## 快速开始

### 方式一：Windows 桌面版（推荐，零环境依赖）

前往 [GitHub Releases](https://github.com/Mercury-hhn/CodeAtlas/releases/latest) 下载 `CodeAtlas_1.1.0_x64-setup.exe`（约 27 MB，NSIS 当前用户免管理员提权安装）。

- 内置独立解析引擎与 5 种语言（Java / Python / JavaScript / TypeScript / TSX & Vue SFC）离线 Tree-sitter 语法库，**无需安装 Python / Node.js，无需配置 LLM Key**。
- 原生支持文件夹选择与拖拽导入、单实例防多开、关闭最小化至托盘保持增量热监听、托盘一键重启引擎、离线 HTML 报告原生另存为、以及 Cursor / VS Code 精确行号跳转。
- 首次运行如遇未签名安装包 SmartScreen 提示，可先对照同页发布的 `SHA256SUMS.txt` 校验哈希一致，再点击「更多信息 → 仍要运行」。

### 方式二：源码启动（Web 开发模式 / macOS & Linux）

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

启动后在浏览器打开 `http://127.0.0.1:5173/`，导入本地项目路径；也可先探索 `backend/tests/fixtures/sample_polyglot`。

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

<table>
<tr><td width="50%"><b>读懂陌生仓库</b><br/>结构化调用链、源码定位及业务架构 Wiki。</td><td width="50%"><b>改动前看风险</b><br/>SQL 表读写血缘、多跳影响面与建议测试。</td></tr>
<tr><td><b>架构质量门禁</b><br/>检测分层违规、循环依赖和依赖热点。</td><td><b>连接 AI 编程工具</b><br/>本地 stdio MCP，结构查询不依赖模型 Key。</td></tr>
</table>

### 读懂陌生代码

<p align="center">
  <a href="docs/assets/03-architecture-wiki.png"><img src="docs/assets/03-architecture-wiki.png" alt="架构 Wiki 与源码定位" width="100%" /></a>
</p>

### SQL 数据血缘与变更影响面

<p align="center">
  <a href="docs/assets/06-data-lineage.png"><img src="docs/assets/06-data-lineage.png" alt="SQL 数据读写血缘" width="100%" /></a>
</p>

<p align="center">
  <a href="docs/assets/04-impact-sandbox.png"><img src="docs/assets/04-impact-sandbox.png" alt="多跳改动影响范围" width="100%" /></a>
</p>

### Architecture X-Ray

<p align="center">
  <a href="docs/assets/05-xray-audit.png"><img src="docs/assets/05-xray-audit.png" alt="架构体检报告" width="100%" /></a>
</p>

> 分析结果是代码结构证据和候选风险，需要结合实际代码复核，而非保证无误报。

## CLI 与 MCP

**PR 架构门禁**：将新增依赖问题用于本地检查或 CI。

```bash
python backend/arch_gate.py --repo /path/to/repo --base HEAD~1 --head HEAD
python backend/arch_gate.py --repo /path/to/repo --base HEAD --head WORKING_TREE --strict
```

退出码：0 通过；1 严格模式下存在警告；2 新增循环依赖或严重分层违规。

**本地 MCP 服务**：通过 stdio 提供 9 个结构化查询工具。

- **桌面版用户（推荐）**：直接点击顶栏 `MCP` 按钮，即可一键复制 **Cursor JSON**、**Claude Code JSON / CLI 命令** 或 **Codex TOML** 配置（零 Python 依赖，直接复用内置 `codeatlas-engine.exe mcp` 与桌面版同一份 SQLite 索引库）。
- **源码模式**：以下为使用 `mcpServers` 结构的客户端配置示例，需按客户端实际格式和本机路径调整。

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

- 后端：Python 3.12、FastAPI、Tree-sitter、NetworkX、SQLite。
- 前端：React 19、TypeScript、Vite、React Flow、Dagre、Tailwind CSS。
- 桌面端：`Tauri v2（Rust + WebView2）` + `PyInstaller --onedir` 双模式引擎（`serve` / `mcp`）+ Win32 Job Object 与父进程句柄双重防孤儿回收 + 256-bit 随机本地 Token 鉴权（运行数据与日志隔离至 `%APPDATA%\CodeAtlas\`）。

[桌面版 V1.1 设计文档](docs/PRD_CodeAtlas_Desktop_V1.1.md) · [原版完整 README：详细目录、对比和功能实现说明](https://github.com/Mercury-hhn/CodeAtlas/blob/16e5b2042b78d0bd07ed1effcc8ab7222f465280/README.md) · [MIT License](LICENSE)

由 [Mercury](https://github.com/Mercury-hhn) 维护。
