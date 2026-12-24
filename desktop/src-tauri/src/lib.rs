use std::fs;
use std::path::PathBuf;

use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Manager};

const CONFIG_FILE: &str = "settings.json";
const DEFAULT_API_BASE: &str = "http://127.0.0.1:8000";

#[derive(Debug, Default, Serialize, Deserialize)]
struct DesktopSettings {
    #[serde(default)]
    api_base: String,
}

fn settings_path(app: &AppHandle) -> Result<PathBuf, String> {
    let dir = app
        .path()
        .app_config_dir()
        .map_err(|err| format!("Не удалось определить каталог настроек: {err}"))?;
    fs::create_dir_all(&dir).map_err(|err| format!("Не удалось создать каталог настроек: {err}"))?;
    Ok(dir.join(CONFIG_FILE))
}

fn read_settings(app: &AppHandle) -> DesktopSettings {
    settings_path(app)
        .ok()
        .and_then(|path| fs::read_to_string(path).ok())
        .and_then(|raw| serde_json::from_str::<DesktopSettings>(&raw).ok())
        .unwrap_or_default()
}

fn is_valid_api_base(value: &str) -> bool {
    let parsed = match tauri::Url::parse(value) {
        Ok(url) => url,
        Err(_) => return false,
    };
    matches!(parsed.scheme(), "http" | "https")
        && parsed.host_str().is_some()
        && parsed.query().is_none()
        && parsed.fragment().is_none()
}

/// Returns the saved backend API base URL (empty = same-origin web mode).
#[tauri::command]
fn get_api_base(app: AppHandle) -> String {
    read_settings(&app).api_base
}

/// Validates and persists the backend API base URL; an empty value resets to default web mode.
#[tauri::command]
fn set_api_base(app: AppHandle, api_base: String) -> Result<String, String> {
    let cleaned = api_base.trim().trim_end_matches('/').to_string();
    if !cleaned.is_empty() && !is_valid_api_base(&cleaned) {
        return Err("Укажите корректный URL вида http://127.0.0.1:8000 или https://host".to_string());
    }
    let path = settings_path(&app)?;
    let mut settings = read_settings(&app);
    settings.api_base = cleaned.clone();
    let encoded = serde_json::to_string_pretty(&settings).map_err(|err| err.to_string())?;
    fs::write(&path, encoded).map_err(|err| format!("Не удалось сохранить настройки: {err}"))?;
    Ok(cleaned)
}

/// Returns the default local backend address shown in the settings form.
#[tauri::command]
fn default_api_base() -> &'static str {
    DEFAULT_API_BASE
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![
            get_api_base,
            set_api_base,
            default_api_base
        ])
        .run(tauri::generate_context!())
        .expect("error while running JobFlow desktop application");
}

#[cfg(test)]
mod tests {
    use super::is_valid_api_base;

    #[test]
    fn validates_http_and_https_urls() {
        assert!(is_valid_api_base("http://127.0.0.1:8000"));
        assert!(is_valid_api_base("https://jobagg.tailnet.ts.net"));
        assert!(!is_valid_api_base("ftp://example.com"));
        assert!(!is_valid_api_base("javascript:alert(1)"));
        assert!(!is_valid_api_base("http://"));
        assert!(!is_valid_api_base("http://host/path?x=1"));
    }
}

