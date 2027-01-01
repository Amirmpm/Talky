//! Shared application state (managed by Tauri) and the messages sent to the window.
use crate::models;
use crate::settings::SettingsStore;
use serde::{Deserialize, Serialize};
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, AtomicU64};
use std::sync::{Arc, Mutex};
use talky_core::Engine;
use tauri::{Emitter, Manager};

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

/// The folder the recordings are kept in: the one the user chose in Settings, or the default.
pub fn recordings_dir_of(settings: &crate::settings::Settings) -> PathBuf {
    if settings.recordings_dir.trim().is_empty() {
        recordings_dir()
    } else {
        PathBuf::from(settings.recordings_dir.trim())
    }
}

/// The folder the saved texts are kept in: the one the user chose in Settings, or the default.
pub fn texts_dir_of(settings: &crate::settings::Settings) -> PathBuf {
    if settings.texts_dir.trim().is_empty() {
        data_dir().join("texts")
    } else {
        PathBuf::from(settings.texts_dir.trim())
    }
}

pub enum RecState {
    Idle,
    /// starting: loading the model / opening the microphone (a stop request is honoured once it runs)
    Starting { stop: Arc<AtomicBool> },
    Recording { stop: Arc<AtomicBool> },
}

pub struct AppState {
    pub settings: SettingsStore,
    /// stars, labels and the transcripts kept for the search
    pub library: crate::library::Library,
    /// seconds of speech and words per day, on this device
    pub stats: crate::stats::Stats,
    /// the window is locked (a PIN is set and not entered yet)
    pub locked: AtomicBool,
    /// minutes east of UTC of the user's clock (for the time marks of a long session)
    pub tz_offset: Mutex<i32>,
    /// the model downloads the user asked for (one background thread runs them)
    pub downloads: Mutex<crate::downloader::Queue>,
    engine: Mutex<Option<Arc<Engine>>>,
    pub rec: Mutex<RecState>,
    pub last: Mutex<Last>,
    pub next_id: AtomicU64,
    /// the running session was started from outside the window (a global shortcut or the tray), so the
    /// user is working in another app and the transcript belongs there
    /// the main window hid itself for a live-typing recording that began inside it: it comes back when
    /// the recording ends
    pub stepped_aside: AtomicBool,
    pub hotkey_session: AtomicBool,
    /// the transcript of the session that just ended is being typed into the user's app
    pub insert_planned: AtomicBool,
    /// the running first-run microphone test (its stop flag)
    pub mic_test: Mutex<Option<Arc<AtomicBool>>>,
    /// the newer release found by the last update check (and its downloaded installer on Windows)
    pub update: crate::update::UpdateState,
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
            // nothing is downloaded on its own: the window offers it
            let _ = app.emit("talky", Msg::need_model(name));
            return Err(format!("{name} is not installed (download it from the Models window)"));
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
    let settings = SettingsStore::load(&config_dir());
    let has_pin = settings.get().has_pin();
    AppState {
        settings,
        library: crate::library::Library::load(&data_dir()),
        stats: crate::stats::Stats::load(&data_dir()),
        locked: AtomicBool::new(has_pin),
        tz_offset: Mutex::new(0),
        downloads: Mutex::new(crate::downloader::Queue::default()),
        engine: Mutex::new(None),
        rec: Mutex::new(RecState::Idle),
        last: Mutex::new(Last { lang: "en".into(), ..Default::default() }),
        next_id: AtomicU64::new(1),
        hotkey_session: AtomicBool::new(false),
        stepped_aside: AtomicBool::new(false),
        insert_planned: AtomicBool::new(false),
        mic_test: Mutex::new(None),
        update: crate::update::UpdateState::default(),
    }
}

/// Every message the backend sends to the window (`listen("talky")`); the Flow Bar listens to the same
/// messages, so they are deserialised as well as serialised.
#[derive(Serialize, Deserialize, Clone, Default)]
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
    #[serde(skip_serializing_if = "Option::is_none")]
    pub state: Option<String>,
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
    /// the loudness of the microphone during the first-run test (no recognition)
    pub fn mic_level(level: f32) -> Msg {
        Msg { level: Some(level), ..Msg::base("mic-level") }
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
    /// The text was inserted with another method than the chosen one (the smart switch): `text` is the
    /// method that worked, `other` the chosen one.
    pub fn insert_fallback(used: &str, chosen: &str) -> Msg {
        Msg { text: Some(used.to_string()), other: Some(chosen.to_string()), ..Msg::base("insert-fallback") }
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
    pub fn locked(on: bool) -> Msg {
        Msg { kind: "locked".into(), recording: Some(on), ..Msg::base("locked") }
    }
    pub fn recording(on: bool) -> Msg {
        Msg { recording: Some(on), ..Msg::base("recording-state") }
    }
    /// A recording (or the engine) needs a model file that is not installed: nothing is downloaded without
    /// the user asking for it; the window offers the download.
    pub fn need_model(file: &str) -> Msg {
        Msg { file: Some(file.to_string()), ..Msg::base("need-model") }
    }
    /// A download's state changed: `state` is queued | downloading | verifying | paused | failed | done |
    /// cancelled, `text` the error of a failed one.
    pub fn download_state(file: &str, state: &str, error: &str) -> Msg {
        Msg { file: Some(file.to_string()), state: Some(state.to_string()), text: (!error.is_empty()).then(|| error.to_string()), ..Msg::base("download-state") }
    }
    /// The update of the app: `state` is checking | none | found | downloading | ready | error, `text` the
    /// version found (or the error), `bytes` and `total` the download's progress.
    pub fn update(state: &str, text: &str, bytes: Option<u64>, total: Option<u64>) -> Msg {
        Msg { state: Some(state.to_string()), text: (!text.is_empty()).then(|| text.to_string()), bytes, total, ..Msg::base("update") }
    }
    /// The stored models changed (a download finished, a file was removed): refresh the state.
    pub fn models_changed() -> Msg {
        Msg::base("models")
    }
}
