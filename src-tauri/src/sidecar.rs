use std::fs::{self, OpenOptions};
use std::io::Write;
use std::net::TcpListener;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use serde::Serialize;
use tauri::menu::MenuItem;
use tauri::path::BaseDirectory;
use tauri::{AppHandle, Emitter, Manager};
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::TcpStream;
use tokio::sync::watch;

use crate::job_object::JobObject;
use crate::security::generate_auth_token;

const MAX_SPAWN_ATTEMPTS: usize = 3;
const PROBE_INTERVAL: Duration = Duration::from_millis(150);
const PROBE_SINGLE_TIMEOUT: Duration = Duration::from_secs(1);
const PROBE_TOTAL_TIMEOUT: Duration = Duration::from_secs(15);
pub const MAX_LOG_BYTES: u64 = 5 * 1024 * 1024;
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

#[derive(Debug, Clone, Serialize)]
pub struct RuntimeInfo {
    pub api_base: String,
    pub auth_token: String,
    pub engine_exe_path: String,
    pub db_path: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct EngineBootError {
    pub reason: String,
    pub log_path: String,
    pub tail: String,
}

#[derive(Debug, Clone)]
pub enum EngineState {
    Starting,
    Ready(RuntimeInfo),
    Failed(EngineBootError),
}

#[derive(Debug, Clone, Serialize)]
#[serde(tag = "status", rename_all = "lowercase")]
pub enum EngineStateEvent {
    Ready { info: RuntimeInfo },
    Failed { reason: String, log_path: String, tail: String },
}

struct EngineProcess {
    child: Child,
    #[allow(dead_code)]
    job: Option<JobObject>,
    generation: u64,
}

struct InnerState {
    lifecycle_lock: tokio::sync::Mutex<()>,
}

#[derive(Clone)]
pub struct SidecarManager {
    state_tx: watch::Sender<EngineState>,
    state_rx: watch::Receiver<EngineState>,
    inner: Arc<InnerState>,
    process_mutex: Arc<Mutex<Option<EngineProcess>>>,
}

impl SidecarManager {
    pub fn new() -> Self {
        let (state_tx, state_rx) = watch::channel(EngineState::Starting);
        Self {
            state_tx,
            state_rx,
            inner: Arc::new(InnerState {
                lifecycle_lock: tokio::sync::Mutex::new(()),
            }),
            process_mutex: Arc::new(Mutex::new(None)),
        }
    }

    pub fn subscribe(&self) -> watch::Receiver<EngineState> {
        self.state_rx.clone()
    }

    pub fn set_status_menu_item(&self, item: MenuItem<tauri::Wry>) {
        // Store via a lightweight Mutex in a dedicated holder to keep InnerState simple.
        if let Ok(mut guard) = self.status_item_slot().lock() {
            *guard = Some(item);
        }
    }

    fn status_item_slot(&self) -> &Mutex<Option<MenuItem<tauri::Wry>>> {
        static SLOT: std::sync::OnceLock<Mutex<Option<MenuItem<tauri::Wry>>>> =
            std::sync::OnceLock::new();
        SLOT.get_or_init(|| Mutex::new(None))
    }

    fn generation_slot(&self) -> &Mutex<(u64, bool)> {
        static GEN: std::sync::OnceLock<Mutex<(u64, bool)>> = std::sync::OnceLock::new();
        GEN.get_or_init(|| Mutex::new((0, false)))
    }

    fn update_tray_status(&self, text: &str) {
        if let Ok(guard) = self.status_item_slot().lock() {
            if let Some(item) = guard.as_ref() {
                let _ = item.set_text(text);
            }
        }
    }

    pub fn resolve_data_dir(app: &AppHandle) -> Result<PathBuf, String> {
        let base = app
            .path()
            .data_dir()
            .map_err(|e| format!("无法解析用户数据目录: {e}"))?;
        let dir = base.join("CodeAtlas");
        fs::create_dir_all(&dir).map_err(|e| format!("无法创建数据目录 {}: {e}", dir.display()))?;
        Ok(dir)
    }

    pub fn resolve_logs_dir(app: &AppHandle) -> Result<PathBuf, String> {
        let dir = Self::resolve_data_dir(app)?.join("logs");
        fs::create_dir_all(&dir).map_err(|e| format!("无法创建日志目录 {}: {e}", dir.display()))?;
        Ok(dir)
    }

    pub fn start_initial(&self, app: AppHandle) {
        let manager = self.clone();
        tauri::async_runtime::spawn(async move {
            let _ = manager.start_or_restart_inner(&app, false).await;
        });
    }

    pub async fn restart(&self, app: &AppHandle) -> Result<RuntimeInfo, EngineBootError> {
        self.start_or_restart_inner(app, true).await
    }

    async fn start_or_restart_inner(
        &self,
        app: &AppHandle,
        emit_ready_event: bool,
    ) -> Result<RuntimeInfo, EngineBootError> {
        let _guard = self.inner.lifecycle_lock.lock().await;
        self.terminate_current_process();

        let next_gen = {
            let mut gen_guard = self.generation_slot().lock().unwrap();
            gen_guard.0 += 1;
            gen_guard.1 = false;
            gen_guard.0
        };

        let _ = self.state_tx.send(EngineState::Starting);
        self.update_tray_status("引擎状态：启动中…");

        match spawn_and_probe(app, next_gen, self.process_mutex.clone()).await {
            Ok(info) => {
                let port = info.api_base.rsplit(':').next().unwrap_or("?");
                self.update_tray_status(&format!("引擎状态：运行中 (127.0.0.1:{port})"));
                let _ = self.state_tx.send(EngineState::Ready(info.clone()));
                if emit_ready_event {
                    let _ = app.emit("engine-state-changed", EngineStateEvent::Ready { info: info.clone() });
                }
                self.spawn_monitor(app.clone(), next_gen);
                Ok(info)
            }
            Err(err) => {
                self.update_tray_status("引擎已停止（点击重启）");
                let _ = self.state_tx.send(EngineState::Failed(err.clone()));
                let _ = app.emit(
                    "engine-state-changed",
                    EngineStateEvent::Failed {
                        reason: err.reason.clone(),
                        log_path: err.log_path.clone(),
                        tail: err.tail.clone(),
                    },
                );
                Err(err)
            }
        }
    }

    fn spawn_monitor(&self, app: AppHandle, expected_gen: u64) {
        let manager = self.clone();
        tauri::async_runtime::spawn(async move {
            loop {
                tokio::time::sleep(Duration::from_millis(800)).await;
                let (current_gen, shutting_down) = {
                    let g = manager.generation_slot().lock().unwrap();
                    *g
                };
                if shutting_down || current_gen != expected_gen {
                    return;
                }

                let exited_status = {
                    let mut proc_guard = manager.process_mutex.lock().unwrap();
                    match proc_guard.as_mut() {
                        Some(p) if p.generation == expected_gen => match p.child.try_wait() {
                            Ok(Some(status)) => {
                                *proc_guard = None;
                                Some(format!("{status}"))
                            }
                            Ok(None) => None,
                            Err(e) => Some(format!("检测异常: {e}")),
                        },
                        _ => return,
                    }
                };

                if let Some(status_desc) = exited_status {
                    let log_path = Self::resolve_logs_dir(&app)
                        .map(|d| d.join("engine.log"))
                        .unwrap_or_else(|_| PathBuf::from("engine.log"));
                    let tail = read_log_tail(&log_path, 15);
                    let err = EngineBootError {
                        reason: format!("本地引擎意外退出（{status_desc}）"),
                        log_path: log_path.to_string_lossy().into_owned(),
                        tail,
                    };
                    manager.update_tray_status("引擎已停止（点击重启）");
                    let _ = manager.state_tx.send(EngineState::Failed(err.clone()));
                    let _ = app.emit(
                        "engine-state-changed",
                        EngineStateEvent::Failed {
                            reason: err.reason,
                            log_path: err.log_path,
                            tail: err.tail,
                        },
                    );
                    return;
                }
            }
        });
    }

    fn terminate_current_process(&self) {
        let existing = {
            let mut guard = self.process_mutex.lock().unwrap();
            guard.take()
        };
        if let Some(mut proc_wrap) = existing {
            let _ = proc_wrap.child.kill();
            let _ = proc_wrap.child.wait();
            drop(proc_wrap.job);
        }
    }

    pub fn shutdown(&self) {
        {
            let mut gen_guard = self.generation_slot().lock().unwrap();
            gen_guard.1 = true;
            gen_guard.0 += 1;
        }
        self.terminate_current_process();
    }
}

pub fn rotate_log_if_needed(log_path: &Path, max_bytes: u64) -> std::io::Result<()> {
    if let Ok(meta) = fs::metadata(log_path) {
        if meta.len() > max_bytes {
            let prev_path = log_path.with_extension("log.prev");
            let _ = fs::remove_file(&prev_path);
            fs::rename(log_path, prev_path)?;
        }
    }
    Ok(())
}

fn read_log_tail(log_path: &Path, max_lines: usize) -> String {
    let Ok(content) = fs::read_to_string(log_path) else {
        return String::new();
    };
    let lines: Vec<&str> = content.lines().collect();
    let start = lines.len().saturating_sub(max_lines);
    lines[start..]
        .iter()
        .map(|l| {
            if l.to_ascii_lowercase().contains("token=") && !l.contains("[REDACTED]") {
                "***REDACTED***"
            } else {
                *l
            }
        })
        .collect::<Vec<_>>()
        .join("\n")
}

struct EngineLaunchTarget {
    program: PathBuf,
    prefix_args: Vec<String>,
    display_exe_path: String,
}

fn resolve_engine_command(app: &AppHandle) -> Result<EngineLaunchTarget, String> {
    if let Ok(override_bin) = std::env::var("CODEATLAS_ENGINE_BIN") {
        let p = PathBuf::from(override_bin.trim());
        if p.is_file() {
            let disp = p.to_string_lossy().into_owned();
            return Ok(EngineLaunchTarget {
                program: p,
                prefix_args: Vec::new(),
                display_exe_path: disp,
            });
        }
    }

    if let Ok(resource_exe) = app
        .path()
        .resolve("engine/codeatlas-engine.exe", BaseDirectory::Resource)
    {
        if resource_exe.is_file() {
            let disp = resource_exe.to_string_lossy().into_owned();
            return Ok(EngineLaunchTarget {
                program: resource_exe,
                prefix_args: Vec::new(),
                display_exe_path: disp,
            });
        }
    }

    #[cfg(debug_assertions)]
    {
        let manifest_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
        let venv_python = manifest_dir.join("..").join("backend").join(".venv").join("Scripts").join("python.exe");
        let entry_py = manifest_dir.join("..").join("backend").join("desktop_entry.py");
        if venv_python.is_file() && entry_py.is_file() {
            let disp = format!("{} {}", venv_python.display(), entry_py.display());
            return Ok(EngineLaunchTarget {
                program: venv_python,
                prefix_args: vec![entry_py.to_string_lossy().into_owned()],
                display_exe_path: disp,
            });
        }
    }

    Err("未找到内置解析引擎 engine/codeatlas-engine.exe，请重新安装 CodeAtlas".to_string())
}

fn pick_free_port() -> Result<u16, String> {
    let listener = TcpListener::bind(("127.0.0.1", 0))
        .map_err(|e| format!("无法分配本地空闲端口: {e}"))?;
    let port = listener
        .local_addr()
        .map_err(|e| format!("读取端口失败: {e}"))?
        .port();
    drop(listener);
    Ok(port)
}

fn utc_stamp() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0)
}

async fn probe_health(port: u16) -> bool {
    let addr = format!("127.0.0.1:{port}");
    let connect_res = tokio::time::timeout(PROBE_SINGLE_TIMEOUT, TcpStream::connect(&addr)).await;
    let Ok(Ok(mut stream)) = connect_res else {
        return false;
    };

    let req = format!(
        "GET /api/health HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n"
    );
    if tokio::time::timeout(PROBE_SINGLE_TIMEOUT, stream.write_all(req.as_bytes()))
        .await
        .is_err()
    {
        return false;
    }

    let mut buf = Vec::with_capacity(512);
    let read_res = tokio::time::timeout(PROBE_SINGLE_TIMEOUT, stream.read_to_end(&mut buf)).await;
    if read_res.is_err() {
        return false;
    }

    let text = String::from_utf8_lossy(&buf);
    let first_line = text.lines().next().unwrap_or("");
    if !first_line.contains(" 200 ") {
        return false;
    }
    let body = text.split("\r\n\r\n").nth(1).unwrap_or("");
    serde_json::from_str::<serde_json::Value>(body)
        .ok()
        .and_then(|v| v.get("status").and_then(|s| s.as_str()).map(|s| s == "ok"))
        .unwrap_or(false)
}

async fn spawn_and_probe(
    app: &AppHandle,
    generation: u64,
    process_mutex: Arc<Mutex<Option<EngineProcess>>>,
) -> Result<RuntimeInfo, EngineBootError> {
    let data_dir = SidecarManager::resolve_data_dir(app).map_err(|reason| EngineBootError {
        reason,
        log_path: String::new(),
        tail: String::new(),
    })?;
    let logs_dir = SidecarManager::resolve_logs_dir(app).map_err(|reason| EngineBootError {
        reason,
        log_path: String::new(),
        tail: String::new(),
    })?;
    let db_path = data_dir.join("codeatlas.db");
    let log_path = logs_dir.join("engine.log");
    let log_path_str = log_path.to_string_lossy().into_owned();

    let target = resolve_engine_command(app).map_err(|reason| EngineBootError {
        reason,
        log_path: log_path_str.clone(),
        tail: read_log_tail(&log_path, 15),
    })?;

    let mut last_reason = String::from("引擎启动超时");

    for attempt in 1..=MAX_SPAWN_ATTEMPTS {
        let port = match pick_free_port() {
            Ok(p) => p,
            Err(e) => {
                last_reason = e;
                continue;
            }
        };
        let auth_token = generate_auth_token().map_err(|reason| EngineBootError {
            reason,
            log_path: log_path_str.clone(),
            tail: String::new(),
        })?;

        let _ = rotate_log_if_needed(&log_path, MAX_LOG_BYTES);
        let mut log_file = OpenOptions::new()
            .create(true)
            .append(true)
            .open(&log_path)
            .map_err(|e| EngineBootError {
                reason: format!("无法打开日志文件: {e}"),
                log_path: log_path_str.clone(),
                tail: String::new(),
            })?;

        let _ = writeln!(
            log_file,
            "=== Boot [ts={}] attempt={attempt} port={port} token=[REDACTED] ===",
            utc_stamp()
        );
        let stdout_file = log_file.try_clone().map_err(|e| EngineBootError {
            reason: format!("无法复制日志句柄: {e}"),
            log_path: log_path_str.clone(),
            tail: String::new(),
        })?;
        let stderr_file = log_file.try_clone().map_err(|e| EngineBootError {
            reason: format!("无法复制日志句柄: {e}"),
            log_path: log_path_str.clone(),
            tail: String::new(),
        })?;

        let mut cmd = Command::new(&target.program);
        for arg in &target.prefix_args {
            cmd.arg(arg);
        }
        cmd.arg("serve")
            .arg("--host")
            .arg("127.0.0.1")
            .arg("--port")
            .arg(port.to_string())
            .arg("--db-path")
            .arg(&db_path)
            .arg("--auth-token")
            .arg(&auth_token)
            .arg("--parent-pid")
            .arg(std::process::id().to_string())
            .env("PYTHONUNBUFFERED", "1")
            .env("PYTHONUTF8", "1")
            .stdin(Stdio::null())
            .stdout(Stdio::from(stdout_file))
            .stderr(Stdio::from(stderr_file));

        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(CREATE_NO_WINDOW);
        }
        let _ = CREATE_NO_WINDOW;

        let mut child = match cmd.spawn() {
            Ok(c) => c,
            Err(e) => {
                last_reason = format!("无法启动本地引擎进程: {e}");
                continue;
            }
        };

        let _ = writeln!(log_file, "=== Spawned pid={} ===", child.id());

        let job = JobObject::new_kill_on_close().ok();
        #[cfg(windows)]
        if let Some(ref j) = job {
            use std::os::windows::io::AsRawHandle;
            let _ = j.assign_process(child.as_raw_handle() as windows_sys::Win32::Foundation::HANDLE);
        }

        let deadline = Instant::now() + PROBE_TOTAL_TIMEOUT;
        let mut exited_early = false;
        while Instant::now() < deadline {
            match child.try_wait() {
                Ok(Some(status)) => {
                    last_reason = format!("引擎在探活完成前退出（{status}）");
                    exited_early = true;
                    break;
                }
                Ok(None) => {}
                Err(e) => {
                    last_reason = format!("检查引擎状态失败: {e}");
                    exited_early = true;
                    break;
                }
            }

            if probe_health(port).await {
                let mut guard = process_mutex.lock().unwrap();
                *guard = Some(EngineProcess {
                    child,
                    job,
                    generation,
                });
                return Ok(RuntimeInfo {
                    api_base: format!("http://127.0.0.1:{port}"),
                    auth_token,
                    engine_exe_path: target.display_exe_path,
                    db_path: db_path.to_string_lossy().into_owned(),
                });
            }

            tokio::time::sleep(PROBE_INTERVAL).await;
        }

        if !exited_early {
            let _ = child.kill();
            let _ = child.wait();
            last_reason = "等待本地引擎 /api/health 就绪超时（15 秒）".to_string();
        }
        drop(job);
    }

    Err(EngineBootError {
        reason: last_reason,
        log_path: log_path_str,
        tail: read_log_tail(&log_path, 15),
    })
}
