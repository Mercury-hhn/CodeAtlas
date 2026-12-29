mod commands;
mod job_object;
mod security;
mod sidecar;

use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Manager, RunEvent, WindowEvent};

use crate::security::open_shell_target;
use crate::sidecar::SidecarManager;

fn show_main_window(app: &AppHandle) {
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.unminimize();
        let _ = win.show();
        let _ = win.set_focus();
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let manager = SidecarManager::new();
    let manager_for_exit = manager.clone();

    let app = tauri::Builder::default()
        // Single-instance MUST be registered first to prevent dual sidecars locking codeatlas.db.
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            show_main_window(app);
        }))
        .plugin(tauri_plugin_dialog::init())
        .manage(manager.clone())
        .invoke_handler(tauri::generate_handler![
            commands::get_runtime_info,
            commands::restart_engine,
            commands::pick_directory,
            commands::inspect_paths,
            commands::save_export_file,
            commands::open_external_uri,
        ])
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                let _ = window.hide();
                api.prevent_close();
            }
        })
        .setup(move |app| {
            let app_handle = app.handle().clone();

            let open_item = MenuItem::with_id(&app_handle, "open", "打开 CodeAtlas", true, None::<&str>)?;
            let status_item = MenuItem::with_id(
                &app_handle,
                "status",
                "引擎状态：启动中…",
                false,
                None::<&str>,
            )?;
            let sep1 = PredefinedMenuItem::separator(&app_handle)?;
            let restart_item =
                MenuItem::with_id(&app_handle, "restart", "重启后端引擎", true, None::<&str>)?;
            let logs_item =
                MenuItem::with_id(&app_handle, "logs", "打开日志目录", true, None::<&str>)?;
            let sep2 = PredefinedMenuItem::separator(&app_handle)?;
            let quit_item =
                MenuItem::with_id(&app_handle, "quit", "退出 CodeAtlas", true, None::<&str>)?;

            manager.set_status_menu_item(status_item.clone());

            let tray_menu = Menu::with_items(
                &app_handle,
                &[
                    &open_item,
                    &status_item,
                    &sep1,
                    &restart_item,
                    &logs_item,
                    &sep2,
                    &quit_item,
                ],
            )?;

            let tray_manager = manager.clone();
            let mut tray_builder = TrayIconBuilder::new()
                .menu(&tray_menu)
                .tooltip("CodeAtlas")
                .show_menu_on_left_click(false)
                .on_tray_icon_event(|tray, event| {
                    if let TrayIconEvent::Click {
                        button: MouseButton::Left,
                        button_state: MouseButtonState::Up,
                        ..
                    } = event
                    {
                        show_main_window(tray.app_handle());
                    }
                })
                .on_menu_event(move |app, event| match event.id.as_ref() {
                    "open" => show_main_window(app),
                    "restart" => {
                        let app_clone = app.clone();
                        let mgr = tray_manager.clone();
                        tauri::async_runtime::spawn(async move {
                            let _ = mgr.restart(&app_clone).await;
                        });
                    }
                    "logs" => {
                        if let Ok(logs_dir) = SidecarManager::resolve_logs_dir(app) {
                            let _ = open_shell_target(&logs_dir.to_string_lossy());
                        }
                    }
                    "quit" => {
                        app.exit(0);
                    }
                    _ => {}
                });

            if let Some(icon) = app.default_window_icon() {
                tray_builder = tray_builder.icon(icon.clone());
            }
            tray_builder.build(app)?;

            manager.start_initial(app_handle);
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building CodeAtlas desktop application");

    app.run(move |_app_handle, event| {
        if let RunEvent::Exit = event {
            manager_for_exit.shutdown();
        }
    });
}
