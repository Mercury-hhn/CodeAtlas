use std::fs;
use std::path::Path;

use serde::Serialize;
use tauri::{AppHandle, State, WebviewWindow};
use tauri_plugin_dialog::DialogExt;

use crate::security::{
    open_shell_target, sanitize_html_filename, validate_external_uri, MAX_EXPORT_BYTES,
};
use crate::sidecar::{EngineBootError, EngineState, RuntimeInfo, SidecarManager};

#[derive(Debug, Clone, Serialize)]
pub struct DroppedPathInfo {
    pub path: String,
    pub exists: bool,
    pub is_dir: bool,
    pub name: String,
}

#[tauri::command]
pub async fn get_runtime_info(
    manager: State<'_, SidecarManager>,
) -> Result<RuntimeInfo, EngineBootError> {
    let mut rx = manager.subscribe();
    loop {
        let current = rx.borrow().clone();
        match current {
            EngineState::Ready(info) => return Ok(info),
            EngineState::Failed(err) => return Err(err),
            EngineState::Starting => {
                if rx.changed().await.is_err() {
                    return Err(EngineBootError {
                        reason: "引擎状态通道已关闭".to_string(),
                        log_path: String::new(),
                        tail: String::new(),
                    });
                }
            }
        }
    }
}

#[tauri::command]
pub async fn restart_engine(
    app: AppHandle,
    manager: State<'_, SidecarManager>,
) -> Result<RuntimeInfo, EngineBootError> {
    manager.restart(&app).await
}

#[tauri::command]
pub async fn pick_directory(
    window: WebviewWindow,
    title: Option<String>,
) -> Result<Option<String>, String> {
    let dialog_title = title.unwrap_or_else(|| "选择本地代码仓库目录".to_string());
    let result = tauri::async_runtime::spawn_blocking(move || {
        window
            .dialog()
            .file()
            .set_parent(&window)
            .set_title(dialog_title)
            .blocking_pick_folder()
            .map(|fp| fp.to_string())
    })
    .await
    .map_err(|e| format!("打开文件夹选择框失败: {e}"))?;
    Ok(result)
}

#[tauri::command]
pub fn inspect_paths(paths: Vec<String>) -> Result<Vec<DroppedPathInfo>, String> {
    let mut results = Vec::with_capacity(paths.len());
    for raw in paths {
        let p = Path::new(&raw);
        let name = p
            .file_name()
            .map(|n| n.to_string_lossy().into_owned())
            .unwrap_or_else(|| raw.clone());
        match fs::metadata(p) {
            Ok(meta) => results.push(DroppedPathInfo {
                path: raw,
                exists: true,
                is_dir: meta.is_dir(),
                name,
            }),
            Err(_) => results.push(DroppedPathInfo {
                path: raw,
                exists: false,
                is_dir: false,
                name,
            }),
        }
    }
    Ok(results)
}

#[tauri::command]
pub async fn save_export_file(
    window: WebviewWindow,
    default_name: String,
    content: String,
) -> Result<Option<String>, String> {
    if content.len() > MAX_EXPORT_BYTES {
        return Err("导出内容超过 50 MB 安全限制".to_string());
    }
    let safe_name = sanitize_html_filename(&default_name);

    let selected = tauri::async_runtime::spawn_blocking(move || {
        window
            .dialog()
            .file()
            .set_parent(&window)
            .set_title("保存离线交互报告")
            .set_file_name(&safe_name)
            .add_filter("HTML 报告", &["html"])
            .blocking_save_file()
    })
    .await
    .map_err(|e| format!("打开保存文件框失败: {e}"))?;

    let Some(file_path) = selected else {
        return Ok(None);
    };
    let path_buf = file_path
        .into_path()
        .map_err(|e| format!("无效的保存路径: {e}"))?;

    fs::write(&path_buf, content.as_bytes()).map_err(|e| format!("写入文件失败: {e}"))?;
    Ok(Some(path_buf.to_string_lossy().into_owned()))
}

#[tauri::command]
pub fn open_external_uri(uri: String) -> Result<(), String> {
    let validated = validate_external_uri(&uri)?;
    open_shell_target(&validated)
}
