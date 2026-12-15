use std::path::PathBuf;
use tauri::{AppHandle, Emitter, Manager};

#[cfg(target_os = "windows")]
const ORION_APP_ID: &str = "com.orion.security.desktop";
#[cfg(target_os = "windows")]
const ORION_ICON_PNG: &[u8] = include_bytes!("../icons/128x128@2x.png");

#[cfg(target_os = "windows")]
fn ensure_windows_toast_identity(app: &AppHandle) -> Option<PathBuf> {
    let base_dir = app
        .path()
        .app_local_data_dir()
        .ok()
        .or_else(|| std::env::var_os("LOCALAPPDATA").map(|p| PathBuf::from(p).join(ORION_APP_ID)))?;
    let _ = std::fs::create_dir_all(&base_dir);
    let icon_path = base_dir.join("orion-toast-icon.png");
    let _ = std::fs::write(&icon_path, ORION_ICON_PNG);

    // WinRT XML rejects the Windows verbatim UNC prefix (\\?\).
    let clean_str = icon_path
        .to_string_lossy()
        .trim_start_matches(r"\\?\")
        .to_string();
    let clean_path = PathBuf::from(&clean_str);

    let key = format!(r"HKCU\SOFTWARE\Classes\AppUserModelId\{ORION_APP_ID}");
    for (name, val) in [
        ("DisplayName", "ORION"),
        ("IconBackgroundColor", "0"),
        ("IconUri", clean_str.as_str()),
    ] {
        let mut cmd = std::process::Command::new("reg.exe");
        cmd.args(["add", &key, "/v", name, "/t", "REG_SZ", "/d", val, "/f"]);
        crate::hide_windows_console(&mut cmd);
        let _ = cmd.output();
    }

    Some(clean_path)
}

#[cfg(target_os = "windows")]
pub fn register_windows_toast_identity(app: &AppHandle) {
    let _ = ensure_windows_toast_identity(app);
}

#[cfg(not(target_os = "windows"))]
pub fn register_windows_toast_identity(_app: &AppHandle) {}

#[tauri::command]
pub fn send_orion_toast(
    app: AppHandle,
    title: String,
    body: String,
    session_id: Option<String>,
) -> Result<(), String> {
    #[cfg(target_os = "windows")]
    {
        use tauri_winrt_notification::{IconCrop, Toast};

        let icon_path = ensure_windows_toast_identity(&app);
        let mut toast = Toast::new(ORION_APP_ID).title(&title).text1(&body);
        if let Some(ref icon) = icon_path {
            toast = toast.icon(icon, IconCrop::Square, "ORION");
        }
        let app_handle = app.clone();
        toast = toast.on_activated(move |_action| {
            crate::tray::restore_and_focus_main_window(&app_handle);
            let _ = app_handle.emit("orion-toast-clicked", session_id.clone());
            Ok(())
        });
        toast.show().map_err(|e| format!("Failed to show Windows toast: {e}"))?;
        return Ok(());
    }

    #[cfg(not(target_os = "windows"))]
    {
        use tauri_plugin_notification::NotificationExt;
        app.notification()
            .builder()
            .title(title)
            .body(body)
            .show()
            .map_err(|e| e.to_string())?;
        Ok(())
    }
}
