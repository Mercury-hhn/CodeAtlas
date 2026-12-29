# CodeAtlas Desktop V1.1 架构与工程落地设计文档（定稿）

> **版本**：V1.1 Desktop Final（经多角色并行设计与反膨胀审核裁剪收敛定稿）  
> **架构形态**：`Tauri v2（Rust 主进程 + WebView2） + 单一 Python Sidecar 二进制（PyInstaller --onedir 双模式 serve / mcp）`  
> **交付目标**：Windows 11（兼容 Win10 WebView2 引导安装）单安装包 `CodeAtlas_<ver>_x64-setup.exe`（NSIS `currentUser` 免管理员提权），双击即用、零 Python/Node 环境依赖、零外部图数据库、零 LLM API Key 离线可用，并 100% 兼容现有 Web 开发模式与前后端测试套件。  
> **开发前置基线提醒**：当前本机 `D:\biyesheji\CodeAtlas` 的 `main` 分支落后 `origin/main` 7 个 commit（含新版 README），正式进入编码阶段前须先执行 `git pull --rebase origin main` 对齐远端基线。

---

## 一、V1.1 范围边界（已冻结）

### 1.1 纳入 V1.1 范围
- Windows NSIS 单安装包（`currentUser` 免 UAC 提权）+ GitHub Actions 自动编译发版与 `SHA256SUMS.txt` 校验和；
- Rust 托管动态空闲端口与 256-bit 随机本地鉴权 Token，零端口冲突且防御本机恶意网页 CSRF / DNS Rebinding；
- 三重防孤儿进程回收机制（Windows Job Object + `RunEvent::Exit` + Python `--parent-pid` 内核句柄等待）；
- 运行时数据与日志统一隔离落盘 `%APPDATA%\CodeAtlas\`（SQLite WAL 与 5MB 单级轮转日志），彻底适配只读安装目录；
- 原生文件夹选择弹窗 + 窗口拖拽目录导入与路径类型校验；
- 单实例防多开 + 系统托盘常驻与 Watch Mode 共存 + 托盘「重启后端引擎」与前端热重连；
- WebView2 下 `cursor://file/...` 与 `vscode://file/...` 协议深链安全拉起、离线单文件 HTML 报告原生另存为；
- 单一引擎二进制复用 `mcp` 模式（OS fd 级 stdout 纯净隔离 + UTF-8/LF），并在桌面端提供 Cursor / Claude Code / Codex（TOML）一键复制 MCP 配置入口。

### 1.2 明确不做（严禁范围蔓延）
- 不自建自动更新服务器；
- 不做云同步或用户账号体系；
- V1.1 不出 Windows MSI 双安装包，不做 macOS / Linux 签名与公证发版；
- 不新增或修改任何 SQLite 业务表结构；
- 不重构现有 5 大工作区 UI 布局与视觉体系，前端不引入新的状态管理库。

---

## 二、全局统一共享契约（收敛定稿）

所有跨模块边界统一以此节为准，禁止各模块自行扩展未登记契约。

### 2.1 目录与数据路径契约

```text
CodeAtlas/
├── src-tauri/                          # Tauri v2 Rust 桌面壳
│   ├── Cargo.toml
│   ├── build.rs
│   ├── tauri.conf.json
│   ├── capabilities/
│   │   └── default.json                # 极简最小权限（无 fs/shell/dialog/opener 前端能力）
│   ├── icons/                          # icon.ico、32x32.png、128x128.png
│   ├── resources/
│   │   └── engine/                     # (.gitignore) PyInstaller --onedir 产物：codeatlas-engine.exe + _internal/
│   └── src/
│       ├── main.rs                     # Windows GUI 子系统入口 -> lib::run()
│       ├── lib.rs                      # SingleInstance -> State -> Tray -> WindowEvent -> RunEvent::Exit
│       ├── sidecar.rs                  # 端口分配/重试、CREATE_NO_WINDOW 拉起、日志轮转、探活与重启
│       ├── job_object.rs               # #[cfg(windows)] Win32 Job Object 硬回收
│       ├── commands.rs                 # 6 个最小收口 IPC Commands
│       └── security.rs                 # 32-byte CSPRNG hex token、URI 白名单与文件名净化
├── backend/
│   ├── desktop_entry.py                # 单一二进制双模式入口（serve / mcp）
│   ├── codeatlas-engine.spec           # PyInstaller --onedir 打包配置
│   ├── requirements-desktop.txt        # 桌面打包专用固定依赖（pyinstaller）
│   └── scripts/
│       ├── prefetch_ts_grammars.py     # 预取 5 语言 tree-sitter-language-pack 离线语法缓存
│       └── smoke_test_engine.py        # 零 Python 干净目录端到端冒烟验收脚本
├── frontend/
│   └── src/
│       ├── desktop/
│       │   ├── bridge.ts               # 唯一触达 @tauri-apps/api 的双模桥接层
│       │   ├── DesktopBootstrap.tsx    # 启动等待态与失败自恢复外壳
│       │   └── __tests__/bridge.test.ts
│       └── components/
│           └── McpConfigModal.tsx      # 桌面版 MCP 一键复制配置轻弹窗
└── .github/
    └── workflows/
        └── release-desktop.yml         # Windows 自动测试、引擎冒烟、NSIS 打包与 Release 发布
```

**用户数据与日志统一根目录**：
- Rust 统一通过 `app.path().data_dir()?.join("CodeAtlas")` 解析为 `%APPDATA%\CodeAtlas\`（**不使用** `app_data_dir()`，避免产出 reverse-DNS 路径 `%APPDATA%\io.codeatlas.desktop` 造成目录分裂）：
  - SQLite 主库：`%APPDATA%\CodeAtlas\codeatlas.db`（WAL 模式同级生成 `-wal` / `-shm`）；
  - 引擎运行日志：`%APPDATA%\CodeAtlas\logs\engine.log`（启动前超过 `5 MB` 时原子重命名为 `engine.log.prev`）。

### 2.2 打包资源映射与引擎路径解析契约

- 统一采用 **PyInstaller `--onedir`**（`console=True`，`upx=False`），同步产物至 `src-tauri/resources/engine/`（内含 `codeatlas-engine.exe` 与 `_internal/`）。
- `src-tauri/tauri.conf.json` 必须采用显式对象映射：
  ```json
  "resources": {
    "resources/engine/": "engine/"
  }
  ```
- Rust 侧 `resolve_engine_exe()` 按以下确定性优先级定位引擎：
  1. 环境变量 `CODEATLAS_ENGINE_BIN`（供 CI / 本机定向联调覆盖）；
  2. 生产打包资源：`app.path().resolve("engine/codeatlas-engine.exe", BaseDirectory::Resource)`；
  3. 仅 `#[cfg(debug_assertions)]` 开发态回退：若打包产物不存在，则回退至 `../backend/.venv/Scripts/python.exe` 并附带 `../backend/desktop_entry.py` 启动参数（Release 编译彻底剔除该分支）。

### 2.3 单一二进制双模式 CLI 契约

```text
# 模式 1：HTTP/SSE 后端服务（由 Rust Sidecar 托管）
codeatlas-engine serve \
  --host 127.0.0.1 \
  --port <free_port> \
  --db-path <APPDATA>\CodeAtlas\codeatlas.db \
  --auth-token <64_char_hex> \
  --parent-pid <rust_pid>

# 模式 2：本地 MCP Server（由 Cursor / Claude Code / Codex 通过 stdio 拉起）
codeatlas-engine mcp \
  --db-path <APPDATA>\CodeAtlas\codeatlas.db
```

### 2.4 鉴权与 CORS 契约

- `GET /api/health`：免 Token 放行，仅返回不含敏感信息的最小状态 JSON（`{"status": "ok", ...}`）；
- 其余 `/api/*`：当且仅当传入 `--auth-token` 或设置了非空 `CODEATLAS_AUTH_TOKEN` 时强制校验请求头 `X-CodeAtlas-Token`（`hmac.compare_digest` 恒定时间比对），未通过返回 `401 {"detail": "Unauthorized"}`；未配置 Token 时（Web 开发模式与 `pytest`）不挂载鉴权中间件，行为 100% 不变；
- `OPTIONS` 预检请求一律放行；
- `backend/app/config.py` `cors_origins` 追加 `"http://tauri.localhost"` 与 `"tauri://localhost"`，保留原有 `http://localhost:5173`、`http://127.0.0.1:5173`、`http://localhost:4173`、`http://127.0.0.1:4173`；
- 中间件顺序强制约束：纯 ASGI `TokenAuthMiddleware` 必须位于 `CORSMiddleware` **内层**（Starlette 中先 `app.add_middleware(TokenAuthMiddleware, ...)`，再 `app.add_middleware(CORSMiddleware, ...)`），确保 `OPTIONS` 由外层直接放行、`401` 响应仍带 `Access-Control-Allow-Origin`，且对 SSE 流零缓冲。

### 2.5 最终收口的 Tauri IPC Commands 与事件契约（6 命令 + 1 事件）

前端**不安装** `@tauri-apps/plugin-dialog` 与 `@tauri-apps/plugin-fs`，全部系统交互由 Rust 侧 6 个原子 Command 与 1 个状态广播事件收口：

| 名称 | 类型 | 参数签名 | 返回值 / Payload | 职责说明 |
| :--- | :--- | :--- | :--- | :--- |
| `get_runtime_info` | Command | 无 | `Result<RuntimeInfo, EngineBootError>` | 内部 `await watch::Receiver<EngineState>` 直至离开 `Starting` 后返回；`RuntimeInfo = { api_base, auth_token, engine_exe_path, db_path }`，`EngineBootError = { reason, log_path, tail }` |
| `restart_engine` | Command | 无 | `Result<RuntimeInfo, EngineBootError>` | 停旧启新 Sidecar（新空闲端口 + 新 256-bit Token），供故障页「重新启动引擎」与托盘菜单共用，完成后广播 `engine-state-changed` |
| `pick_directory` | Command | `{ title?: string }` | `Result<Option<String>, String>` | Rust 在 `spawn_blocking` 中调用 `tauri-plugin-dialog` 模态目录选择框（`set_parent`），取消返回 `null` |
| `inspect_paths` | Command | `{ paths: string[] }` | `Result<DroppedPathInfo[], String>` | 批量执行只读 `std::fs::metadata`，返回 `{ path, exists, is_dir, name }[]`，不读任何文件内容 |
| `save_export_file` | Command | `{ default_name: string, content: string }` | `Result<Option<String>, String>` | 原子化另存为：净化文件名、锁定 `.html` 扩展名、限制 `content.len() <= 50 MB`、弹窗让用户亲选路径并由 Rust 直接写入，返回保存路径或 `null` |
| `open_external_uri` | Command | `{ uri: string }` | `Result<(), String>` | 严格白名单解析（`https://`、`cursor://file/...`、`vscode://file/...`）后经 Win32 `ShellExecuteW` 拉起 |
| `engine-state-changed` | Event | Rust → Frontend | `{ status: "ready", info: RuntimeInfo } \| { status: "failed", reason: string, log_path: string }` | 托盘重启引擎或运行期后台监控检测到 Sidecar 意外退出时推送，前端热更新内存 `runtimeInfo` 单例并提示用户 |

---

## 三、模块一：Rust 桌面壳与 Sidecar 生命周期设计（`src-tauri/`）

### 3.1 `src-tauri/Cargo.toml` 最小依赖

```toml
[package]
name = "codeatlas-desktop"
version = "1.1.0"
edition = "2021"

[dependencies]
tauri = { version = "2", features = ["tray-icon"] }
tauri-plugin-single-instance = "2"
tauri-plugin-dialog = "2"
serde = { version = "1", features = ["derive"] }
serde_json = "1"
tokio = { version = "1", features = ["sync", "time", "net", "io-util"] }
getrandom = "0.2"
url = "2"

[target.'cfg(windows)'.dependencies]
windows-sys = { version = "0.59", features = [
  "Win32_Foundation",
  "Win32_Security",
  "Win32_System_JobObjects",
  "Win32_System_Threading",
  "Win32_UI_Shell",
] }

[build-dependencies]
tauri-build = { version = "2", features = [] }
```

### 3.2 `src-tauri/tauri.conf.json` 与 `capabilities/default.json`

`src-tauri/tauri.conf.json`：

```json
{
  "$schema": "https://schema.tauri.app/config/2",
  "productName": "CodeAtlas",
  "version": "1.1.0",
  "identifier": "io.codeatlas.desktop",
  "build": {
    "beforeDevCommand": {
      "script": "npm run dev -- --host 127.0.0.1 --port 5173",
      "cwd": "../frontend"
    },
    "devUrl": "http://127.0.0.1:5173",
    "beforeBuildCommand": {
      "script": "npm run build",
      "cwd": "../frontend"
    },
    "frontendDist": "../frontend/dist"
  },
  "app": {
    "windows": [
      {
        "label": "main",
        "title": "CodeAtlas",
        "width": 1400,
        "height": 900,
        "minWidth": 1024,
        "minHeight": 680,
        "visible": true,
        "useHttpsScheme": false
      }
    ],
    "security": {
      "csp": "default-src 'self' ipc: http://ipc.localhost; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self' ipc: http://ipc.localhost http://127.0.0.1:* ws://127.0.0.1:*; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
    }
  },
  "bundle": {
    "active": true,
    "targets": ["nsis"],
    "icon": ["icons/32x32.png", "icons/128x128.png", "icons/icon.ico"],
    "resources": {
      "resources/engine/": "engine/"
    },
    "windows": {
      "webviewInstallMode": {
        "type": "embedBootstrapper",
        "silent": true
      },
      "nsis": {
        "installMode": "currentUser",
        "displayLanguageSelector": false,
        "languages": ["SimpChinese", "English"]
      }
    }
  }
}
```

`src-tauri/capabilities/default.json`（最小权限清单，WebView 零 `fs`/`shell`/`dialog`/`opener` 直接权限）：

```json
{
  "$schema": "../gen/schemas/desktop-schema.json",
  "identifier": "main-capability",
  "description": "CodeAtlas main window minimal capability",
  "windows": ["main"],
  "permissions": [
    "core:event:allow-listen",
    "core:event:allow-unlisten"
  ]
}
```

### 3.3 Sidecar 拉起、端口竞态处理、日志与轻量探活（`src/sidecar.rs`）

1. **空闲端口分配与 TOCTOU 重试**：
   - `TcpListener::bind(("127.0.0.1", 0))` 获取临时空闲端口后释放监听器，立即拉起 Sidecar；最多重试 `MAX_SPAWN_ATTEMPTS = 3` 次；
   - 每次 150ms 探活 tick **优先执行 `child.try_wait()`**：若子进程提前退出（如端口瞬时碰撞报 `WinError 10048`），立刻结束等待换新端口重试；
   - 仅当 `child.try_wait()?.is_none()` 与 `GET /api/health` 返回 HTTP 200 JSON `{"status":"ok"}` 同时成立时，才切换为 `EngineState::Ready(RuntimeInfo)`，杜绝误连他方占用端口。
2. **无黑框拉起与无死锁日志**：
   - Windows 下对 `std::process::Command` 设置 `.creation_flags(0x0800_0000)`（`CREATE_NO_WINDOW`），并注入 `PYTHONUNBUFFERED=1`、`PYTHONUTF8=1`；
   - 启动前检查 `%APPDATA%\CodeAtlas\logs\engine.log` 体积，超过 `5 MB` 原子重命名为 `engine.log.prev`；
   - 写入脱敏启动头 `=== Boot [UTC] port=<port> pid=<pid> token=[REDACTED] ===`（**严禁将明文 `auth_token` 写入日志**），通过 `log_file.try_clone()` 直接绑定 `.stdout(Stdio::from(f1))`、`.stderr(Stdio::from(f2))`、`.stdin(Stdio::null())`，彻底杜绝 Windows 管道缓冲区写满死锁。
3. **非阻塞异步探活与故障诊断**：
   - `setup()` 立即展示主窗口，同时 `tauri::async_runtime::spawn` 拉起并探活 Sidecar，状态通过 `tokio::sync::watch::Sender<EngineState>` 发布（`Starting` / `Ready(RuntimeInfo)` / `Failed { reason, log_path, tail }`）；
   - 不引入 `reqwest`，使用 35 行 `tokio::net::TcpStream` 发纯 `HTTP/1.1 GET /api/health`（单次超时 `1s`、间隔 `150ms`、总超时 `15s`）；
   - 失败时读取 `engine.log` 末尾 15 行（脱敏）写入 `tail` 返回前端故障页；若窗口可用前即发生极端目录权限错误，使用 `tauri-plugin-dialog` 弹原生错误弹窗。
4. **运行期保活观测与热重启闭环**：
   - Sidecar 就绪后由后台轻量任务监控 `child` 退出；若非主动重启/退出导致的意外崩溃，立即切换为 `EngineState::Failed`，更新托盘状态项为 `引擎已停止（点击重启）` 并向前端广播 `engine-state-changed`；
   - 无论是托盘菜单还是前端故障页触发重启，均统一走 `SidecarManager::restart(app)`：先安全清理旧进程（`child.kill()` + `child.wait()` + `drop(job_handle)`），重新分配端口与新 256-bit Token 拉起并探活，就绪后更新托盘状态并广播 `engine-state-changed`（payload 含最新 `RuntimeInfo`），前端无需刷新页面即可无感切到新端口与新 Token。

### 3.4 双重硬回收 + Python 自检防僵尸进程（`src/job_object.rs` & `lib.rs`）

1. **内核级硬保险（Win32 Job Object）**：创建匿名 Job Object 并配置 `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`；在 `Command::spawn()` 后微秒级立即调用 `AssignProcessToJobObject(job, child.as_raw_handle())`，将 `JobHandle` 随子进程一起保存在 `EngineProcess` 状态中。无论 Rust 主进程 panic、任务管理器强杀还是系统注销，内核在句柄关闭瞬间同步终结整个子进程树（含 Python 派生的 `git` 等子进程）。
2. **显式退出清理（`RunEvent::Exit`）**：点击托盘「退出 CodeAtlas」触发 `app.exit(0)` 后，在 `RunEvent::Exit` 中依次执行 `child.kill()` → `child.wait()` → `drop(job_handle)`（`CloseHandle`），干净释放所有句柄与端口。
3. **微秒窗口兜底（`--parent-pid`）**：将 `std::process::id()` 传给 Python 守护线程，覆盖 `spawn()` 到 `AssignProcessToJobObject()` 间约 `<50µs` 的极窄窗口。

### 3.5 安全校验（`src/security.rs`）、单实例与系统托盘

- **Token 生成**：`getrandom::getrandom(&mut [0u8; 32])` 编码为 64 位小写 hex；前端仅存 JS 内存变量，禁止落入 `localStorage`、URL Query 或日志。
- **`open_external_uri` 防注入**：拒绝空串、`> 2048` 字节及控制字符；经 `url::Url::parse` 仅放行 `https`（须含合法 `host` 且禁止 `userinfo`）与 `cursor`/`vscode`（强制 `host == Some("file")`、解码路径禁止 `//`/`\\` UNC 路径防 NTLM 泄漏、禁止 `..`、禁止 Shell 元字符 `"'`;|&$<>?*`、Windows 校验本地盘符 `^/?[A-Za-z]:/`）；通过 Win32 `ShellExecuteW` 直调（严禁 `cmd /C start`），返回值 `<= 32` 时返回可读中文错误。
- **`save_export_file` 防任意文件覆写**：剥离 `default_name` 中的 `/`、`\`、`..` 及控制字符，强制 `.html` 后缀且限制 `content.len() <= 50 MB`，仅向用户亲手在原生保存框中确认的路径写入 UTF-8。
- **单实例**：`tauri-plugin-single-instance` 作为 `tauri::Builder` 第一个注册的插件，重复双击时唤醒已有主窗口（`unminimize + show + set_focus`）并在 `<20ms` 内退出新实例，杜绝双 Sidecar 争抢 `codeatlas.db`。
- **系统托盘与关闭行为**：
  - 点击窗口关闭按钮 `[X]` 拦截 `WindowEvent::CloseRequested`，执行 `window.hide(); api.prevent_close();` 保持 Watch Mode 后台常驻；
  - 托盘左键单击直接唤起聚焦主窗口；
  - 托盘右键菜单：
    1. `打开 CodeAtlas`
    2. `引擎状态：运行中 (127.0.0.1:<port>)`（只读状态项，随 `EngineState` 动态刷新）
    3. *(分隔线)*
    4. `重启后端引擎`（调用 `SidecarManager::restart` 并广播 `engine-state-changed`）
    5. `打开日志目录`（Rust 直接调用 `ShellExecuteW` 打开 `%APPDATA%\CodeAtlas\logs`）
    6. *(分隔线)*
    7. `退出 CodeAtlas`（调用 `app.exit(0)` 触发 `RunEvent::Exit` 清理）

### 3.6 本机缺失 MSVC `link.exe` 的开发与验收衔接策略

1. **Level 1（立即可用，零 MSVC 依赖）**：继续用 `scripts/dev.ps1` 并行推进前后端改造与 `desktop_entry.py` + `smoke_test_engine.py` 本地验收；
2. **Level 2（GitHub Actions 云端打包真机验收）**：推送到分支后通过 `workflow_dispatch` 在 `windows-2022` 自动编译 `cargo test` + NSIS `.exe` Artifact，下载到本地 Windows 11 真机安装验收；
3. **Level 3（本机随时补齐最小 C++ 链接器）**：仅需安装 ~2 GB 的 Visual Studio 2022 Build Tools C++ 工作负载（无需完整 IDE）：
   ```powershell
   winget install Microsoft.VisualStudio.2022.BuildTools --override "--quiet --wait --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"
   ```

---

## 四、模块二：Python 双模式引擎、Tree-sitter 离线打包与 CI 发布（`backend/` & `.github/`）

### 4.1 `backend/desktop_entry.py` 双模式入口

**核心执行顺序（严防过早 Import 陷阱）**：
1. 首行调用 `multiprocessing.freeze_support()`；
2. **在 import 任何 `app.*` 或 `mcp_server` 之前**完成 `argparse` 解析与环境变量注入（`CODEATLAS_DB_PATH`、`CODEATLAS_AUTH_TOKEN`）；
3. **`serve` 模式**：
   - 若传入 `--parent-pid`，启动后台守护线程：Windows 下通过标准库 `ctypes` 调 Kernel32 `OpenProcess(SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION, False, parent_pid)`（显式声明 64 位 `wintypes.HANDLE` / `ctypes.c_void_p` `argtypes`/`restype` 防句柄截断）+ `WaitForSingleObject(handle, INFINITE)`（0% CPU 占用且彻底免疫 PID 复用）；父进程退出后置 `server.should_exit = True` 等待最多 `2.0s` 完成 SQLite WAL 收尾，随后 `CloseHandle` 并执行 `os._exit(0)`；非 Windows 平台每 `1.0s` 检查 `os.getppid()` / `os.kill(pid, 0)`；
   - 动态调用 `create_app(db_path=..., auth_token=...)` 获得 `app` 实例，传对象给 `uvicorn.Config(app, host=args.host, port=args.port, reload=False, workers=1, access_log=False, use_colors=False)` 启动 `uvicorn.Server(config).run()`。
4. **`mcp` 模式（绝对纯净 UTF-8/LF stdio 隔离）**：
   - 在 import `mcp_server` 之前执行 OS 文件描述符级劫持：`rpc_fd = os.dup(1)` → `os.dup2(2, 1)`（连 C/Rust 扩展的 `printf` 也一并导向 `stderr`）→ `sys.stdout = sys.stderr`；
   - 构造专用协议输出流 `rpc_out = os.fdopen(rpc_fd, "w", encoding="utf-8", newline="\n", buffering=1)`，并对 `sys.stdin.reconfigure(encoding="utf-8", errors="strict")`，彻底根治中文 Windows 管道默认 `cp936 (GBK)` 遇到中文注释/符号抛 `UnicodeEncodeError` 或输出乱码的问题；
   - 将 `logging` 与 `warnings` 全部导向 `sys.stderr`，调用 `run_stdio_server(db_path=..., out_stream=rpc_out)`。

### 4.2 现有后端最小侵入改造清单（精确到文件与符号）

| 文件 | 改造符号 | 精确改造内容 | 现有 Web / pytest 兼容性 |
| :--- | :--- | :--- | :--- |
| [config.py](file:///D:/biyesheji/CodeAtlas/backend/app/config.py) | `Settings.auth_token` / `cors_origins` / `_default_data_dir()` / `model_config` | 新增 `auth_token: str \| None = None`；`cors_origins` 追加 `"http://tauri.localhost"` 与 `"tauri://localhost"`；冻结态（`getattr(sys, "frozen", False)`）默认 `data_dir` 回退 `%APPDATA%\CodeAtlas` 且 `env_file=None`。 | 非冻结态所有默认值与 `.env` 读取完全不变。 |
| [main.py](file:///D:/biyesheji/CodeAtlas/backend/app/main.py) | `TokenAuthMiddleware` / `create_app()` / 模块级 `__getattr__` | 新增纯 ASGI `TokenAuthMiddleware`（放行非 HTTP、`OPTIONS`、`/api/health` 与非 `/api` 路径，对 `/api/*` 用 `hmac.compare_digest` 校验 `x-codeatlas-token`）；`create_app(db_path=None, auth_token=None)` 在 `CORSMiddleware` 之前注册该中间件；将 L105 顶层急切 `app = create_app()` 改为 PEP 562 延迟 `__getattr__(name)`，避免导入 `create_app` 时抢先在只读安装目录建库抛 `PermissionError`。 | `uvicorn app.main:app`、`from app.main import app` 及无 Token 的全部 pytest 100% 零变化。 |
| [repository.py](file:///D:/biyesheji/CodeAtlas/backend/app/db/repository.py) | `_resolve_schema_path()` / `_connect()` / `_init_schema()` / `AtlasRepository.__init__` | 冻结态通过 `Path(sys._MEIPASS) / "app" / "db" / "schema.sql"` 加载建表脚本（保留 `SCHEMA_PATH` 常量）；`_connect()` 首行设 `PRAGMA busy_timeout = 30000;` 并移出重复的 `PRAGMA journal_mode = WAL;`；`_init_schema()` 单次设置 WAL + DDL；`__init__` 增 `init_schema_if_missing_only: bool = False`（`mcp` 传 `True`，表已存在时跳过写锁 DDL，实现 `serve` 写 + `mcp` 零阻塞并发读）。 | 保留所有现有调用签名与默认行为；不改动任何表结构。 |
| [base.py](file:///D:/biyesheji/CodeAtlas/backend/app/parser/base.py) | `get_ts_parser(language)` | 冻结态检查 `Path(sys._MEIPASS) / "ts_cache"` 是否存在；若存在则通过 `tree_sitter_language_pack` 2.2.0 原生 `pack_with_config(PackConfig(cache_dir=str(bundled_cache)))` 初始化单例离线 `Pack` 并取语言，100% 断网可用；非冻结态保持原 `get_language(language)`。 | 非冻结态代码路径零变化。 |
| [mcp_server.py](file:///D:/biyesheji/CodeAtlas/backend/mcp_server.py) | `CodeAtlasMcpBackend.__init__` / `run_stdio_server()` / `__main__` | `CodeAtlasMcpBackend` 透传 `init_schema_if_missing_only=True`；`run_stdio_server(db_path=None, *, in_stream=None, out_stream=None)` 支持注入 `--db-path` 与隔离后的 `rpc_out`；`__main__` 支持可选 `--db-path`。 | 现有 `python backend/mcp_server.py` 无参调用 100% 兼容。 |

### 4.3 Tree-sitter 2.2.0 离线预取与 PyInstaller `--onedir` 打包方案

> **实证基线**：`D:\biyesheji\CodeAtlas\backend\.venv` 实际已安装 `tree-sitter 0.27.0` + `tree-sitter-language-pack 2.2.0`（Rust 核心按需下载架构，单 `_native.pyd` 7.57 MB）；经全仓检索 `get_ts_parser(`，CodeAtlas 实际仅调用精确 **5 个语言键**：`java`、`python`、`javascript`、`typescript`、`tsx`。

**零黑魔法离线打包流水线**：
1. **构建期预取脚本**（`backend/scripts/prefetch_ts_grammars.py`）：
   - 显式调用 `PackConfig(cache_dir=str(out_dir), languages=["java", "python", "javascript", "typescript", "tsx"])` + `pack_with_config(cfg)`（并逐一触发 5 个语言的加载验证），将 5 种语言的原生语法库完整预下载至 `backend/build/ts_cache/`；
   - 无需降级到旧版 `0.x` 破坏现有依赖，也无需手工删减几百个 `.pyd` 文件，体积自然收敛至最低（引擎核心 `_native.pyd` 7.57 MB + 5 种语言缓存）。
2. **桌面打包专用依赖**（`backend/requirements-desktop.txt`）：
   - 仅锁定构建工具 `pyinstaller==6.13.0`（可按 CI 实测微调最新稳定补丁版），不覆盖 `requirements.txt` 中的运行期库版本。
3. **`backend/codeatlas-engine.spec` 核心蓝图**：
   - 模式：`--onedir`（`exclude_binaries=True` + `COLLECT`），`console=True`（**禁止 `console=False`**，保障 `mcp` stdio 管道与 `uvicorn` 日志正常），`upx=False`（显著降低 Windows 杀毒误报）；
   - `datas`：显式包含 `("app/db/schema.sql", "app/db")`、`("build/ts_cache", "ts_cache")`、`*collect_data_files("certifi")`、`*collect_data_files("tree_sitter_language_pack")`；
   - `binaries`：`*collect_dynamic_libs("tree_sitter_language_pack")`、`*collect_dynamic_libs("tree_sitter")`；
   - `hiddenimports`：`anyio._backends._asyncio`、`*collect_submodules("uvicorn")`、`*collect_submodules("pydantic")`、`*collect_submodules("pydantic_settings")`、`*collect_submodules("pathspec")`、`sse_starlette`、`sse_starlette.sse`、`httpx`、`httpcore`、`h11`、`jiter`、`openai`、`mcp_server`；
   - `excludes`：`pytest`、`_pytest`、`pluggy`、`iniconfig`、`tkinter`、`_tkinter`、`matplotlib`、`scipy`、`numpy`、`pandas`、`PIL`、`IPython`、`jupyter`（注意：**不排除**任何后端实际用到的模块；已核查 `index_service.py` 仅使用标准库 `hashlib`/`threading`，无 `watchfiles` 依赖）。

### 4.4 GitHub Actions Windows 自动构建与 Release 流水线（`.github/workflows/release-desktop.yml`）

- **触发条件**：`push.tags: ["v*"]`（自动建草稿 Release 并上传产物）+ `workflow_dispatch`（手动演练，无 tag 时仅构建并上传 Actions Artifact，不误发 Release）。
- **固定工具链矩阵**：`runs-on: windows-2022` · **Python `3.12`**（与本机/README 要求完全一致）· Node `20` · Rust `stable`。
- **Fail-Fast 构建阶段**：
  1. **Stage 0（版本一致性门禁）**：Tag 触发时校验 `vX.Y.Z` 与 `src-tauri/tauri.conf.json`、`src-tauri/Cargo.toml`、`frontend/package.json` 版本一致；
  2. **Stage 1（后端单测门禁）**：创建隔离 `backend/.venv`，安装 `requirements.txt` + `requirements-desktop.txt`，运行 `pytest -q` 全绿；
  3. **Stage 2（引擎预取 + 打包 + 干净目录冒烟）**：运行 `prefetch_ts_grammars.py` → `pyinstaller --noconfirm --clean backend/codeatlas-engine.spec` → 打印体积报告 → 复制至 `%RUNNER_TEMP%\clean-engine-smoke\` 运行 `backend/scripts/smoke_test_engine.py`（全绿才进入下一步）→ 同步至 `src-tauri/resources/engine/`；
  4. **Stage 3（前端门禁）**：`npm ci` → `npx tsc --noEmit` → `npx vitest run` → `npm run build`；
  5. **Stage 4（Rust 测试与 NSIS 打包）**：运行 `cargo test --manifest-path src-tauri/Cargo.toml` → 使用 `tauri-apps/tauri-action@v0`（`args: "--bundles nsis"`）生成 `CodeAtlas_<ver>_x64-setup.exe`；
  6. **Stage 5（校验和与发版）**：PowerShell `Get-FileHash -Algorithm SHA256` 生成 `SHA256SUMS.txt`；Tag 触发时上传至 GitHub Release 并在说明中提示未签名包 SmartScreen 校验方式，手动演练触发时上传至 Actions Artifact。

---

## 五、模块三：前端双模运行桥接与桌面原生体验设计（`frontend/`）

### 5.1 依赖与构建配置最小改动

- **`frontend/package.json`**：仅新增 1 个轻量纯 ESM 依赖 `"@tauri-apps/api": "^2.4.0"`（**不安装** `@tauri-apps/plugin-dialog` / `@tauri-apps/plugin-fs`）。所有 `@tauri-apps/api/*` 仅允许在 `frontend/src/desktop/bridge.ts` 中做 `import type` 与条件动态 `import()`，Web 浏览器打开时零下载、零执行。
- **`frontend/vite.config.ts`**：100% 保留原有代理与 `manualChunks`，仅增量添加 `clearScreen: false` 与 `server.strictPort: true`（防止 `tauri dev` 端口静默漂移至 5174 或清屏抹掉 Cargo 报错）。

### 5.2 极简桌面桥接层（`frontend/src/desktop/bridge.ts`）与启动外壳（`DesktopBootstrap.tsx`）

1. **运行环境检测与内存单例**：
   - `isTauriDesktop()`：检查 `typeof window !== 'undefined' && typeof (window as any).__TAURI_INTERNALS__ === 'object' && (window as any).__TAURI_INTERNALS__ !== null`。
   - `getApiBase()`：优先返回内存 `runtimeInfo.api_base`，否则回退 `import.meta.env.VITE_API_BASE || ''`。
   - `getAuthToken()`：返回内存 `runtimeInfo.auth_token || ''`。
   - `resetDesktopRuntimeForTest()`：仅供 Vitest `afterEach` 清理模块单例防跨用例污染。
2. **单点启动与托盘重启热更新闭环**：
   - `initDesktopRuntime()`：
     - `!isTauriDesktop()` 时直接返回 `null`（Web 模式 0ms 零延迟）；
     - 桌面态执行**单次** `invoke<RuntimeInfo>('get_runtime_info')`（由 Rust 单点等待探活完成，彻底砍掉前端冗余的 `/api/health` 轮询）；
     - 同步注册 `@tauri-apps/api/event` 的 `listen('engine-state-changed', ...)`：
       - 收到 `status === 'ready'` 时立即原地更新内存 `runtimeInfo`（新端口 + 新 Token）并弹出 Toast「后端引擎已重新连接」；
       - 收到 `status === 'failed'` 时清空 `runtimeInfo` 并通过订阅回调通知 `DesktopBootstrap` 或全局提示条引导一键重启。
   - `restartDesktopEngine()`：封装 `invoke<RuntimeInfo>('restart_engine')`，供启动失败页「重新启动引擎」按钮直接调用。
3. **`main.tsx` 与 `DesktopBootstrap.tsx`**：
   - `main.tsx` 将 `<App />` 包裹为 `<DesktopBootstrap><App /></DesktopBootstrap>`；
   - Web 态初始即 `ready` 直接渲染 `children`（零额外包装 DOM）；
   - 桌面态 `booting` 展示极简启动卡片（超 3s 附「首次启动正在加载本地解析引擎」提示）；`error` 态展示 `reason`、日志路径、可展开日志末尾 `tail`、主按钮「重新启动引擎」与次按钮「复制诊断信息」。

### 5.3 `frontend/src/api/client.ts` 全量 `fetch` 统一改造

经全量扫描 [client.ts](file:///D:/biyesheji/CodeAtlas/frontend/src/api/client.ts)，精确修复全部 **3 处 `fetch` 调用点**（消除 2 处绕过 `requestJson` 的 SSE 漏网调用）：

| 位置 | 符号 | 精确改造 |
| :--- | :--- | :--- |
| L42 | 顶层 `const API_BASE = ...` | 删除静态顶层常量，改为导入 `getApiBase`、`getAuthToken` |
| 新增 | `buildHeaders(extra?)` + `apiFetch(path, init?)` | `buildHeaders` 返回普通 `Record<string, string>`（**禁止**返回 `Headers` 实例以保持 Vitest `objectContaining` 兼容），自动合并 `Content-Type: application/json` 与非空 `X-CodeAtlas-Token` |
| L45 | `requestJson<T>(path, init)` | 改为 `const res = await apiFetch(path, init);`（覆盖全部 43 个 REST 请求） |
| L260 | `atlasApi.streamExplain(...)`（SSE） | 改为 `await apiFetch(\`/api/repos/${encodeURIComponent(repoId)}/explain\`, ...)` |
| L306 | `atlasApi.streamAsk(...)`（SSE） | 改为 `await apiFetch(\`/api/repos/${encodeURIComponent(repoId)}/ask\`, ...)` |

### 5.4 原生目录选择与拖拽导入（`RepoImportView.tsx`）

- **「浏览文件夹」按钮**：仅 `isTauriDesktop()` 时在 `data-testid="repo-path-input"` 右侧渲染 `data-testid="browse-folder-btn"`（等高 `h-[42px]`），点击调 `pickRepositoryFolder()` → `invoke<string | null>('pick_directory', { title: '选择本地代码仓库目录' })`；取消则静默，选中则写入 `rootPath` 并聚焦提交按钮。Web 态完全隐藏，DOM 零变化。
- **拖拽目录监听**：仅在 `RepoImportView.tsx` 挂载且为桌面态时通过 `getCurrentWebview().onDragDropEvent(...)` 订阅，使用 `let cancelled = false` 守卫解决 React 19 `StrictMode` 双挂载异步 `unlisten` 泄漏。
- **7 种拖拽边界处理矩阵**（松手后调用 `invoke<DroppedPathInfo[]>('inspect_paths', { paths })`）：
  1. `enter` / `over`：导入表单卡片边框高亮 `2px dashed var(--accent)` + 半透明提示蒙层；
  2. `leave`：撤销蒙层；
  3. 空列表 `paths.length === 0`：撤销蒙层，静默忽略；
  4. 单目录 `is_dir === true`：填入 `rootPath` 并 Toast 提示「已填入目录：`<name>`」；
  5. 单普通文件 `exists && !is_dir`：拒绝填入，保留原值，表单错误区提示「不支持直接导入单个文件（`<name>`），请拖入代码仓库根目录文件夹」；
  6. 多项含目录 `validDirs.length >= 1`：取首个目录填入 `rootPath`，Toast 提示「一次仅支持导入 1 个仓库，已自动选取首个目录：`<name>`（其余 N 项已忽略）」；
  7. 多项全为文件或路径不可访问：拒绝填入并给出可读错误提示。

### 5.5 协议深链、离线 HTML 导出与 MCP 一键复制配置

1. **`CodeViewer.tsx` 协议深链拦截**：
   - 保留原 `buildIdeUri()` 与 `<a href={uri}>` 标签（保障 Web 态与 Vitest DOM 断言不变）；
   - 桌面态点击 `open-in-cursor-link` / `open-in-vscode-link` 时 `e.preventDefault()` 并调用 `openExternalUri(uri)` → `invoke('open_external_uri', { uri })`；失败时经 `emitDesktopToast(...)`（派发 `window` 原生 `CustomEvent('codeatlas:toast')`，在 `App.tsx` 增加 5 行 `useEffect` 转调 `showToast`，避免向 6 个中间工作区视图透传 prop）给出明确中文提示。
2. **`App.tsx` `handleDownloadHtmlReport` 原生另存为**：
   - 桌面态获取 `res.html` 后调用 `saveHtmlReportNative(res.filename, res.html)` → `invoke<string | null>('save_export_file', { default_name: res.filename, content: res.html })`；用户取消（`null`）静默返回，成功则 Toast 显示真实保存路径；Web 态 100% 保留原有 Blob + `<a download>` 下载。
3. **`TopBar.tsx` + `McpConfigModal.tsx` 桌面版 MCP 一键复制**：
   - 仅桌面态在 `TopBar.tsx` 右侧「配置 AI」左侧新增紧凑 `MCP` 按钮（`data-testid="open-mcp-config-btn"`）；
   - 弹窗从 `getDesktopRuntimeInfo()` 读取 `engine_exe_path` 与 `db_path`，提供 3 个极简客户端页签（均使用 `JSON.stringify` 自动安全转义 Windows 反斜杠 `\`，严禁手拼字符串）：
     - **Cursor**：标准 `mcpServers.codeatlas` JSON + 粘贴路径提示（`~/.cursor/mcp.json`）；
     - **Claude Code**：标准 JSON + 一行 CLI 命令 `claude mcp add codeatlas -- "<engine_exe_path>" mcp --db-path "<db_path>"`；
     - **Codex**：直接可粘贴到 `~/.codex/config.toml` 的 `[mcp_servers.codeatlas]` TOML 片段（避免粘贴 JSON 触发 TOML 解析错误）；
   - 复制动作优先 `navigator.clipboard.writeText`，失败自动降级 `<textarea>` + `execCommand('copy')`（零额外剪贴板插件）。

---

## 六、端到端验收门禁清单

所有验收门禁须按模块全绿方可视为 V1.1 达成：

1. **打包二进制零 Python 干净目录冒烟门禁（`backend/scripts/smoke_test_engine.py`）**
   - 隔离环境：将产物复制到临时只读目录，清空 `PYTHONHOME` / `PYTHONPATH` / `VIRTUAL_ENV`，`PATH` 仅保留 `C:\Windows\System32;C:\Windows`；
   - **测试 1（只读安装目录 + WAL）**：引擎目录设为只读、`--db-path` 指向临时可写目录，`serve` 正常启动建库且 `PRAGMA journal_mode == 'wal'`；
   - **测试 2（鉴权 + CORS + 预检）**：`/api/health` 无 Token 200；`/api/repos` 无/错 Token 返回 401 且含 `Access-Control-Allow-Origin: http://tauri.localhost`；`OPTIONS` 预检返回 200 并放行 `x-codeatlas-token`；带正确 Token 返回 200；
   - **测试 3（断网 5 语言 Tree-sitter + SSE）**：在阻断外网下载（如无效代理环境变量）下对含 Java / Python / JS / TS / Vue SFC 的样例仓发起索引与 SSE 请求，确认 5 种语言全部解析出 L2/L3 符号且零 `DownloadError` / `LookupError`；
   - **测试 4（MCP stdout 纯净 + 跨进程并发 WAL + 中文 UTF-8）**：保持 `serve` 运行同时拉起 `codeatlas-engine.exe mcp --db-path <同库>`，依次发送 `initialize`、`tools/list`、`tools/call (atlas_list_repos)`，断言 `stdout` 逐行合法 JSON-RPC 2.0 UTF-8、可读到刚索引的中文仓库且零 `database is locked`；
   - **测试 5（`--parent-pid` 孤儿自杀）**：强杀模拟父进程后，`codeatlas-engine.exe` 在 `≤ 5s` 内自退并释放监听端口；
   - **测试 6（无 Token 回归兼容）**：不传 `--auth-token` 启动 `serve`，`/api/repos` 免头直接返回 200。
2. **Rust 单元测试门禁（`cargo test`）**
   - `security.rs`：`open_external_uri` 放行合法 `https://` / `cursor://file/C:/...` / `vscode://file/C:/...`，拦截 `javascript:`、`file://`、`cursor://evil`、UNC `//server/share`、`..` 穿越、`&`/`|`/`"` 注入字符；`save_export_file` 文件名净化与 `50 MB` 超限拦截；Token 64 位 hex 格式与随机性校验；日志 `> 5 MB` 轮转校验。
3. **前端双模测试与构建门禁（`frontend/`）**
   - 现有 `npx tsc --noEmit`、`npx vitest run`、`npm run build` 零修改全部通过；
   - 新增 `bridge.test.ts` 覆盖：Web 态短路、桌面态 `get_runtime_info` 成功/失败/热更新 `engine-state-changed`、`requestJson`/`streamExplain`/`streamAsk` 三处均带动态 `api_base` 与 `X-CodeAtlas-Token`、7 种拖拽边界、`CodeViewer` 深链拦截与 Toast、`handleDownloadHtmlReport` 原生另存为与取消静默、`McpConfigModal` Windows 路径转义。
4. **Windows 11 真机安装验收（CI 生成 `CodeAtlas_1.1.0_x64-setup.exe`）**
   - 普通用户权限安装（无 UAC 弹窗）、双击启动无黑框、自动索引本地真实仓库；
   - 关闭 `[X]` 缩入右下角托盘且 Watch Mode 保持生效；重复双击桌面快捷方式唤起原窗口且进程数保持为 1；
   - 托盘点击「重启后端引擎」后前端无需刷新页面即可继续点击图谱、查源码与发 SSE；
   - 任务管理器强杀 `CodeAtlas.exe` 主进程后，确认 `codeatlas-engine.exe` 在 1 秒内随 Job Object 同步消失，零僵尸进程残留。
