//! Shared application state (managed by Tauri) and the messages sent to the window.
use crate::models;
use crate::settings::SettingsStore;
use serde::Serialize;
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, AtomicU64};
use std::sync::{Arc, Mutex};
use talky_core::Engine;
use tauri::Manager;

pub fn config_dir() -> PathBuf {
    let base = dirs::config_dir().unwrap_or_else(std::env::temp_dir);
    base.join("Talky")
}

pub fn data_dir() -> PathBuf {
    let base = dirs::data_dir().unwrap_or_else(config_dir);
    base.join("Talky")
}

pub fn recordings_dir() -> PathBuf {
    data_dir().join("recordings")
}

pub enum RecState {
    Idle,
    /// starting: loading the model / opening the microphone (a stop request is honoured once it runs)
    Starting { stop: Arc<AtomicBool> },
    Recording { stop: Arc<AtomicBool> },
}

pub struct AppState {
    pub settings: SettingsStore,
    engine: Mutex<Option<Arc<Engine>>>,
    pub rec: Mutex<RecState>,
    pub last: Mutex<Last>,
    pub next_id: AtomicU64,
}

#[derive(Serialize, Clone, Default)]
#[serde(rename_all = "camelCase")]
pub struct Last {
    pub text: String,
    pub lang: String,
    pub wav: Option<String>,
    pub dur: f64,
}

/// The engine, created once its auxiliary model files (tinylid, VAD, tinypar) are stored.
pub fn engine_of(app: &tauri::AppHandle) -> Result<Arc<Engine>, String> {
    let state = app.state::<AppState>();
    let mut guard = state.engine.lock().unwrap_or_else(|e| e.into_inner());
    if let Some(e) = guard.as_ref() {
        return Ok(e.clone());
    }
    let m = crate::manifest::manifest();
    for name in m.aux_files() {
        if models::stored(name)?.is_none() {
            crate::recorder::ensure_pack(app, m, 0)?;
            break;
        }
    }
    let engine = Engine::new(models::dir()).map_err(|e| format!("engine: {e}"))?;
    *guard = Some(Arc::new(engine));
    Ok(guard.as_ref().unwrap().clone())
}

pub fn new_state() -> AppState {
    std::fs::create_dir_all(config_dir()).ok();
    std::fs::create_dir_all(data_dir()).ok();
    std::fs::create_dir_all(models::dir()).ok();
    AppState {
        settings: SettingsStore::load(&config_dir()),
        engine: Mutex::new(None),
        rec: Mutex::new(RecState::Idle),
        last: Mutex::new(Last { lang: "en".into(), ..Default::default() }),
        next_id: AtomicU64::new(1),
    }
}

/// Every message the backend sends to the window (`listen("talky")`).
#[derive(Serialize, Clone, Default)]
#[serde(rename_all = "camelCase")]
pub struct Msg {
    pub kind: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub id: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub events: Option<serde_json::Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub reset: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub lang: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub p: Option<f32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub other: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub level: Option<f32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub file: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub bytes: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub total: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub text: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub path: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub dur: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub words: Option<serde_json::Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub recording: Option<bool>,
}

impl Msg {
    fn base(kind: &str) -> Msg {
        Msg { kind: kind.to_string(), ..Default::default() }
    }
    pub fn events(id: u64, events: serde_json::Value, reset: bool, lang: Option<String>) -> Msg {
        Msg { id: Some(id), events: Some(events), reset: Some(reset), lang, ..Msg::base("events") }
    }
    pub fn level(id: u64, level: f32) -> Msg {
        Msg { id: Some(id), level: Some(level), ..Msg::base("level") }
    }
    /// `status`: loading | recording | detected | switching | unmodelled | finalizing
    pub fn status(kind: &str, lang: Option<String>, p: Option<f32>, other: Option<String>) -> Msg {
        Msg { lang, p, other, ..Msg::base(kind) }
    }
    pub fn progress(file: &str, bytes: u64, total: u64) -> Msg {
        Msg { file: Some(file.to_string()), bytes: Some(bytes), total: Some(total), ..Msg::base("progress") }
    }
    pub fn error(text: String) -> Msg {
        Msg { text: Some(text), ..Msg::base("error") }
    }
    pub fn stopped(id: u64, text: &str, lang: &str, wav: Option<&PathBuf>, dur: f64, _flag: bool) -> Msg {
        Msg {
            id: Some(id),
            text: Some(text.to_string()),
            lang: Some(lang.to_string()),
            path: wav.map(|p| p.display().to_string()),
            dur: Some(dur),
            ..Msg::base("stopped")
        }
    }
    pub fn file_done(words: Vec<serde_json::Value>, text: String, lang: String, wav: Option<PathBuf>, dur: f64, path: String) -> Msg {
        Msg {
            words: Some(serde_json::Value::Array(words)),
            text: Some(text),
            lang: Some(lang),
            path: Some(wav.map(|p| p.display().to_string()).unwrap_or_else(|| path.clone())),
            dur: Some(dur),
            ..Msg::base("file-done")
        }
    }
    pub fn recording(on: bool) -> Msg {
        Msg { recording: Some(on), ..Msg::base("recording-state") }
    }
}
