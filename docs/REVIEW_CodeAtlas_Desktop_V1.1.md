# CodeAtlas Desktop V1.1 架构审核与未经规划概念裁剪纪要

> **审核角色**：总架构师 & 审核官（Orchestrator）  
> **协同模式**：Hub-and-Spoke 架构主审制（冻结共享契约 v0 → 3 名只读专职同事并行设计 → 实证复核代码库 → 跨模块冲突裁决与反膨胀裁剪 Deepen-or-Kill）  
> **对应定稿文档**：[PRD_CodeAtlas_Desktop_V1.1.md](file:///D:/biyesheji/CodeAtlas/docs/PRD_CodeAtlas_Desktop_V1.1.md)

---

## 一、协同概况与上下文隔离复盘

本次设计严格按三条正交技术边界切分职责，在派单时为每位同事限定最小只读文件集，未发生越界污染：

| 专职同事 | 负责模块 | 划定只读上下文 | 登记未经规划项数 |
| :--- | :--- | :--- | :---: |
| **同事 A（Rust Desktop Architect）** | `src-tauri/` 壳、Sidecar 生命周期、安全边界、单实例与托盘 | `backend/app/main.py`、`config.py`、`scripts/dev.ps1` | 15 项 |
| **同事 B（Python Packaging Engineer）** | `desktop_entry.py`、PyInstaller 打包、后端最小改造与 Release CI | `config.py`、`main.py`、`repository.py`(前60行)、`base.py`(前40行)、`mcp_server.py`(前60行)、`requirements.txt` | 10 项 |
| **同事 C（Frontend Native Bridge Designer）** | `bridge.ts`、`client.ts` 双模适配、拖拽/深链/导出与 MCP 弹窗 | `client.ts`、`RepoImportView.tsx`、`CodeViewer.tsx`、`TopBar.tsx`、`package.json`、`vite.config.ts`、`main.tsx`、`App.tsx`(导出与初始化段) | 10 项 |

三份初稿共暴露 **5 处跨模块契约冲突**，并诚实登记了 **35 条未经规划概念/机制/依赖**。总架构师进一步对本地仓库 `.venv` 与 `backend/app/parser/` 做了实证抽检，逐条执行 **「保留（真刚需）/ 深挖补全（真盲区）/ 干掉（过度设计或误判）」** 审核裁决。

---

## 二、跨模块冲突统一裁决表（5 项）

| # | 冲突焦点 | 分歧双方 | 最终裁决 | 裁决依据 |
| :---: | :--- | :--- | :--- | :--- |
| **1** | 原生目录选择实现方式 | 同事 A：收口为 Rust `pick_directory`（零前端插件）；<br>同事 C：前端装 `@tauri-apps/plugin-dialog` | **采纳同事 A，砍掉前端 `@tauri-apps/plugin-dialog`** | 前端与 `capabilities/default.json` 权限面归零，全部系统弹窗统一收口到 Rust 侧，与 `save_export_file` 风格与安全边界完全一致。 |
| **2** | 启动健康探活归属 | 同事 A：Rust `get_runtime_info()` 内部 `await` 至探活就绪；<br>同事 C：前端 `initDesktopRuntime()` 两阶段轮询 `get_runtime_info` + `GET /api/health` | **收口至 Rust 单点等待，砍掉前端双重轮询** | 避免 Rust（150ms 轮询）与前端（250ms+300ms 轮询）重复建设两套超时状态机，消除超时值与错误口径不一致风险。 |
| **3** | `--onedir` 资源打包配置 | 同事 A：对象映射 `"resources": { "resources/engine/": "engine/" }`；<br>同事 B：通配符数组 `"resources": ["resources/engine/**/*"]` | **统一采用显式对象映射 `"resources/engine/": "engine/"`** | 路径目标明确可控，避免 Tauri v2 不同平台下通配符多拼一层 `resources/` 前缀引发路径错位。 |
| **4** | Windows 安装包目标格式 | 同事 A：仅打 `nsis`（`currentUser` 免提权）；<br>同事 B：`--bundles nsis,msi` 双包 | **统一 V1.1 仅打 `nsis` 单包** | 免管理员提权最贴合个人开发者工具定位，且减少 CI 中 WiX 工具链环境脆弱点与双倍安装包体积。 |
| **5** | CI Python 版本 | 同事 B：`setup-python` 写 `3.11`；<br>实证：本机与项目 README 要求均为 `3.12` | **统一锁定 Python `3.12`** | 消除构建环境与本地开发环境 Python 小版本差异带来的二进制兼容性隐患。 |

---

## 三、直接干掉的未经规划概念与过度设计（Kill 清单，共 6 项）

经反思背后逻辑，以下 6 项属于过度设计、重复造轮子或与当前代码实证不符，**全部从 V1.1 设计中直接删除**：

| # | 被砍掉的项目 | 来源 | 反思背后逻辑与删除理由 |
| :---: | :--- | :---: | :--- |
| **1** | `POST /api/internal/shutdown` 内部关机接口 | 同事 A | 已明确选用 PyInstaller `--onedir`（无 `%TEMP%\_MEI` 解压目录泄漏），且 SQLite 已开启 WAL（异常强杀不会损坏数据库），加上 Win32 Job Object + `RunEvent::Exit` `child.kill()` 已足够彻底。专门在后端多维护一个内部关机接口和 2 秒超时分支收益极低，属于多余结构，直接干掉。 |
| **2** | 强行降级 `tree-sitter-language-pack<1.0.0` 及 `.pyd` 白名单删减黑魔法 | 同事 B | **经实证证伪**：排查 `D:\biyesheji\CodeAtlas\backend\.venv` 发现当前实际运行环境已是 **`tree-sitter 0.27.0` + `tree-sitter-language-pack 2.2.0`**（Rust 单 `_native.pyd` 仅 7.57 MB）。若强行降级到 `<1.0.0`，不仅与 `tree-sitter 0.27` 存在 ABI 冲突，还会破坏现有通过全部测试的依赖基线。干掉降级方案，改为使用 2.2.0 官方原生 `PackConfig(cache_dir=...)` 离线预取（见第四节盲区 #2）。 |
| **3** | `@tauri-apps/plugin-dialog` 前端依赖及前端 `dialog:*` 权限 | 同事 C | Rust 侧已收口 `pick_directory` 与 `save_export_file`，前端无需多装插件包也无需扩大 ACL 权限面，直接干掉。 |
| **4** | 前端 `initDesktopRuntime()` 两阶段重试状态机（含前端 `/api/health` 轮询） | 同事 C | Rust `get_runtime_info()` 已经负责等待 `watch::Receiver<EngineState>` 离开 `Starting` 并返回完整 `RuntimeInfo` 或带日志尾部的 `EngineBootError`。前端重复做 15s 重试循环徒增复杂度，直接干掉，简化为单次 `invoke` + 监听事件。 |
| **5** | Windows MSI 安装包与 WiX 校验分支 | 同事 B | V1.1 面向个人开发者免提权安装，NSIS `currentUser` 单包完全满足，砍掉 MSI 降低 CI 维护成本。 |
| **6** | `save_export_file` 泛化 6 种扩展名白名单（`html/md/json/svg/txt/csv`） | 同事 A | 经核查前端导出路径，V1.1 实际走文件保存的仅有单文件离线 HTML 报告（其余 MCP/Prompt 均走剪贴板）。预先支持 5 个不存在的扩展名属于典型 YAGNI 膨胀，直接收敛为仅锁定 `.html`。 |

---

## 四、深入回头重审并补全的真实设计盲区（Deepen 清单，共 6 项）

以下 6 项在初稿审查中被识别为**如果不深入补齐必然导致线上崩溃或安全漏洞的真实盲区**，已深入回头补全并写入定稿 PRD：

| # | 发现的真实盲区 | 引发的线上故障 | 定稿深化方案 |
| :---: | :--- | :--- | :--- |
| **1** | **托盘重启引擎更换端口/Token 后前端永久 401/失联** | 同事 A 设计了托盘「重启后端引擎」（会换新随机端口与新 256-bit Token），同事 C 仅在应用启动时读一次 `runtimeInfo` 单例。重启引擎后前端继续往旧端口发请求，整个工作台彻底死掉只能重启软件。 | 新增 Rust → Frontend 广播事件 **`engine-state-changed`** 与统一 Command **`restart_engine`**；Rust 重启引擎或检测到引擎崩溃时推送最新状态，前端 `bridge.ts` 原地热更新 `runtimeInfo` 单例并提示用户，实现免刷新无感恢复。 |
| **2** | **`tree-sitter-language-pack 2.2.0` 离线断网崩溃（实证核心发现）** | 实证确认本机 `.venv` 已是 `2.2.0` Rust 按需下载版；打包后用户在断网或受限网络首次索引代码，会因试图联 GitHub 下载 grammar 而直接报错崩溃。 | 全仓核查确认 CodeAtlas 仅使用精确 **5 个语言键**（`java` / `python` / `javascript` / `typescript` / `tsx`）；新增 `prefetch_ts_grammars.py` 在构建期通过官方 `PackConfig(cache_dir="build/ts_cache", languages=[...])` 预下载 5 语言离线缓存打入 `_internal/ts_cache`，`base.py` 冻结态自动指向该本地缓存，零降级、100% 断网可用。 |
| **3** | **中文 Windows MCP 管道 `cp936 (GBK)` 崩溃 + C 扩展污染 `stdout`** | `mcp_server.py` 输出 `ensure_ascii=False` 的中文源码切片时，Cursor/Codex 默认管道编码为 `cp936` 会直接抛 `UnicodeEncodeError`；任意库向 `stdout` 输出日志都会打断 JSON-RPC 2.0 帧。 | `desktop_entry.py` 在 `mcp` 模式下 import 业务模块前执行 OS fd 级劫持（`os.dup(1)` + `os.dup2(2, 1)` + `sys.stdout = sys.stderr`），使用独立 UTF-8/LF `rpc_out` 流输出协议帧，并重配 `stdin` 为 UTF-8。 |
| **4** | **`main.py` 顶层急切执行 `app = create_app()` 致只读安装目录崩溃** | 打包安装在只读目录时，`desktop_entry.py` 刚导入 `from app.main import create_app`，顶层 `app = create_app()` 就会抢先尝试在安装目录建 `data/codeatlas.db`，直接抛 `PermissionError`。 | 将 `main.py` L105 改造为 PEP 562 模块级延迟 `__getattr__("app")`，兼顾 `uvicorn app.main:app` 100% 向后兼容与 `desktop_entry.py` 零副作用导入。 |
| **5** | **`BaseHTTPMiddleware` 破坏 SSE + `401` 缺 CORS 头 + 2 处漏网 `fetch`** | ① Starlette `BaseHTTPMiddleware` 会缓冲/挂起 `sse-starlette` 流；② 鉴权中间件若在 CORS 外层，前端收不到 `401` 而只见不透明 CORS 错；③ 前端 `client.ts` 中 `streamExplain`(L260) 与 `streamAsk`(L306) 绕过 `requestJson` 直接 `fetch`。 | 后端改用纯 ASGI `TokenAuthMiddleware` 并强制注册在 `CORSMiddleware` **内层**；前端 `client.ts` 抽象 `apiFetch` + `buildHeaders` 一次性收口全部 3 处 `fetch`。 |
| **6** | **拖拽路径无法靠文件名正则区分文件与目录** | Tauri `onDragDropEvent` 仅返回裸路径字符串；无后缀文件（`Dockerfile`）和含点目录（`order.service`）靠正则必误判。 | 收敛为单一批量只读 Command `inspect_paths(paths)`（仅调 `std::fs::metadata`），既彻底避免误判又无需开放 `@tauri-apps/plugin-fs`。 |

---

## 五、经审查确认为真刚需并保留的新引入项摘要

以下新机制经「若删掉会产生什么具体真实故障」压力测试通过，确认保留在 V1.1 定稿中：

- **Rust 侧**：`windows-sys`（Win32 Job Object 防僵尸 + `ShellExecuteW` 防命令注入）、`getrandom`（真随机 Token）、`url`（防协议白名单绕过）、`tauri-plugin-single-instance`（防双开锁库）、`tauri-plugin-dialog`（仅 Rust 侧调用原生模态框）、`EngineState` + `watch` 通道（防启动假死）、5MB 日志单级轮转、`data_dir().join("CodeAtlas")` 路径对齐、`#[cfg(debug_assertions)]` `.venv` 开发态回退、托盘「重启后端引擎」与「打开日志目录」。
- **Python 侧**：`--onedir` + `console=True` + `upx=False`（快冷启、低误报、保障 MCP stdio）、Kernel32 `OpenProcess` + `WaitForSingleObject` 零 CPU 防孤儿守护、`repository.py` 移出重复 WAL PRAGMA + `busy_timeout=30000` + `init_schema_if_missing_only=True`（防 `serve`/`mcp` 并发写锁冲突）、`backend/scripts/smoke_test_engine.py`（零 Python 隔离目录冒烟门禁）、`requirements-desktop.txt` 与 `SHA256SUMS.txt` 发版校验。
- **前端侧**：`DesktopBootstrap.tsx`（防首屏竞态与启动失败白屏）、`McpConfigModal.tsx`（含 Cursor JSON / Claude Code CLI / **Codex TOML** 避免格式粘贴报错）、`codeatlas:toast` 轻量事件通道（避免跨 6 个视图 prop-drilling）、`resetDesktopRuntimeForTest()`（防 Vitest 跨用例状态污染）、`vite.config.ts` 的 `strictPort: true` 与 `clearScreen: false`。
