//! Talky desktop — a Tauri 2 shell around the native `talky-core` engine (the same TinyASR models and the
//! same pipeline as the web app): system tray, global hold-to-record and toggle shortcuts, live transcript,
//! word-level playback, verified model downloads and text insertion into other apps. Everything runs on the
//! device; the only network requests are model downloads from the official TinyASR sources.
mod autostart;
mod bar;
mod captions;
mod decode;
mod gate;
mod downloader;
mod library;
mod live;
mod numbers;
mod pause_music;
mod manifest;
mod models;
mod recorder;
mod recordings;
mod settings;
mod stats;
mod texts;

use settings::{pin_hash, Settings};
mod state;

use state::{AppState, Last, Msg, RecState};

use state::new_state;
mod text;
mod tray_menu;
mod update;

use serde::Serialize;
use std::str::FromStr;
use std::sync::atomic::Ordering;
use std::sync::Arc;
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Emitter, Manager};
use tauri_plugin_global_shortcut::{GlobalShortcutExt, Shortcut, ShortcutState};

pub const VERSION: &str = env!("CARGO_PKG_VERSION");

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct FileInfo {
    name: String,
    mb: f64,
    stored: bool,
    bytes: u64,
    sha256: Option<String>,
    pinned: bool,
    /// `None` while the file is still being checked (in the background; the window refreshes when done)
    ok: Option<bool>,
    problem: Option<String>,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct DownloadInfo {
    /// the pack file the download was started for
    file: String,
    state: String,
    /// the file being downloaded right now
    current: String,
    bytes: u64,
    total: u64,
    error: String,
}

/// Background checks still running; the window is told once the last one has finished.

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct PackInfo {
    file: String,
    fa: String,
    en: String,
    langs: Vec<String>,
    mb: f64,
    stored: bool,
    bytes: u64,
    pinned: bool,
    /// `None` while still being checked
    ok: Option<bool>,
    problem: Option<String>,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct LangInfo {
    code: String,
    name: String,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct StateInfo {
    settings: Settings,
    packs: Vec<PackInfo>,
    aux: Vec<FileInfo>,
    recording: bool,
    starting: bool,
    last: Last,
    version: String,
    platform: String,
    engine_version: u32,
    data_dir: String,
    models_dir: String,
    recordings_dir: String,
    texts_dir: String,
    has_pin: bool,
    /// Windows (the system) starts Talky at sign-in
    autostart_on: bool,
    model_src: Vec<String>,
    /// every language tinylid can detect and a pack recognises
    langs: Vec<LangInfo>,
    /// the downloads the user started (queued, running, paused, failed)
    downloads: Vec<DownloadInfo>,
}

/// The file's state without hashing it: the result of an earlier check is reused while the file keeps its
/// size and modification time; a file not checked yet is checked on a background thread, and the window is
/// told when the checks have finished.
fn file_info(app: &AppHandle, name: &str) -> FileInfo {
    let m = manifest::manifest();
    let pinned = m.known_sha256.contains_key(name);
    let mb = m.aux.get(name).copied().or_else(|| m.models.iter().find(|p| p.file == name).map(|p| p.mb)).unwrap_or(0.0);
    let path = models::path_of(name);
    let bytes = std::fs::metadata(&path).map(|m| m.len()).unwrap_or(0);
    let (ok, sha256, problem) = if bytes == 0 {
        (Some(false), None, None)
    } else {
        let handle = app.clone();
        // a file not checked yet is checked in the background; the state is asked again once that is done
        match models::verify_cached(&path, name, move |_result| {
            let _ = handle.emit("talky", Msg::models_changed());
        }) {
            Some(Ok(sha)) => (Some(true), Some(sha), None),
            Some(Err(e)) => (Some(false), None, Some(e)),
            None => (None, None, None),
        }
    };
    FileInfo { name: name.to_string(), mb, stored: bytes > 0, bytes, sha256, pinned, ok, problem }
}

fn state_info(app: &AppHandle) -> StateInfo {
    let state = app.state::<AppState>();
    let m = manifest::manifest();
    let s = state.settings.get();
    let (recording, starting) = match &*state.rec.lock().unwrap_or_else(|e| e.into_inner()) {
        RecState::Recording { .. } => (true, false),
        RecState::Starting { .. } => (false, true),
        RecState::Idle => (false, false),
    };
    let last = state.last.lock().unwrap_or_else(|e| e.into_inner()).clone();
    StateInfo {
        downloads: downloader::snapshot(app)
            .into_iter()
            .map(|(file, state, current, bytes, total, error)| DownloadInfo { file, state: state.as_str().to_string(), current, bytes, total, error })
            .collect(),
        packs: m.models.iter().map(|p| {
            let f = file_info(app, &p.file);
            PackInfo { file: p.file.clone(), fa: p.fa.clone(), en: p.en.clone(), langs: p.langs.clone(), mb: p.mb, stored: f.stored, bytes: f.bytes, pinned: f.pinned, ok: f.ok, problem: f.problem }
        }).collect(),
        aux: m.aux_files().map(|f| file_info(app, f)).collect(),
        recording,
        starting,
        last,
        version: VERSION.to_string(),
        platform: std::env::consts::OS.to_string(),
        engine_version: talky_core::engine_version(),
        data_dir: state::data_dir().display().to_string(),
        models_dir: models::dir().display().to_string(),
        recordings_dir: state::recordings_dir_of(&s).display().to_string(),
        texts_dir: state::texts_dir_of(&s).display().to_string(),
        has_pin: s.has_pin(),
        autostart_on: autostart::is_enabled().unwrap_or(false),
        model_src: vec![m.src.hf.clone(), m.src.gh.clone()],
        langs: {
            let mut v: Vec<LangInfo> = m.model_of.keys().map(|c| LangInfo { code: c.clone(), name: m.lang_name(c) }).collect();
            v.sort_by_key(|l| l.name.to_lowercase());
            v
        },
        settings: s,
    }
}

// ---------------------------------------------------------------------------------------------
// recording
// ---------------------------------------------------------------------------------------------

/// Starts a recording in the background (the model may have to be downloaded first); the UI follows the
/// `status` / `recording-state` / `error` messages. Returns the recording id.
pub(crate) fn start_recording_sync(app: &AppHandle, lang: Option<String>) -> Result<u64, String> {
    if app.state::<AppState>().locked.load(Ordering::SeqCst) {
        return Err("Talky is locked".into());
    }
    let state = app.state::<AppState>();
    let id = state.next_id.fetch_add(1, Ordering::SeqCst);
    let stop = Arc::new(std::sync::atomic::AtomicBool::new(false));
    let done = Arc::new(std::sync::atomic::AtomicBool::new(false));
    {
        let mut rec = state.rec.lock().unwrap_or_else(|e| e.into_inner());
        match *rec {
            RecState::Recording { .. } | RecState::Starting { .. } => return Err("already recording".into()),
            RecState::Idle => *rec = RecState::Starting { stop: stop.clone() },
        }
    }
    let app2 = app.clone();
    let control = recorder::Control { id, stop: stop.clone(), done: done.clone() };
    tauri::async_runtime::spawn_blocking(move || {
        let state = app2.state::<AppState>();
        let result = recorder::start(&app2, control, lang);
        let mut rec = state.rec.lock().unwrap_or_else(|e| e.into_inner());
        match result {
            Ok(started) => {
                // the thread may already have finished (a very short hold): then it has set the state itself
                *rec = if done.load(Ordering::SeqCst) { RecState::Idle } else { RecState::Recording { stop } };
                drop(rec);
                let _ = app2.emit("talky", Msg::recording(true));
                let _ = app2.emit("talky", Msg::status("recording", Some(started.lang), None, None));
            }
            Err(e) => {
                eprintln!("talky: recording {id} could not start: {e}");
                *rec = RecState::Idle;
                drop(rec);
                let _ = app2.emit("talky", Msg::error(e));
                let _ = app2.emit("talky", Msg::recording(false));
            }
        }
        update_tray(&app2);
    });
    Ok(id)
}

#[tauri::command]
async fn start_recording(app: AppHandle, lang: Option<String>, tz: Option<i32>, hold: Option<bool>) -> Result<u64, String> {
    if let Some(tz) = tz {
        *app.state::<AppState>().tz_offset.lock().unwrap_or_else(|e| e.into_inner()) = tz;
    }
    // started from the window: the transcript is shown here, not typed into whatever is behind it
    app.state::<AppState>().hotkey_session.store(false, Ordering::SeqCst);
    // (not for the Hold button: it records while it is pressed, and the window has to stay to see the release)
    step_aside_for_live_typing(&app, !hold.unwrap_or(false));
    start_recording_sync(&app, lang)
}


/// Live typing sends its keys to the application that has the keyboard. A window of Talky's that has it
/// (a recording started from the window, or the shortcut pressed while this window is active) would take
/// the text itself — into its search field, onto its buttons — so it steps aside first, as it does before
/// it inserts a finished transcript; the Flow Bar shows the recording, and the window comes back when the
/// recording ends (`stepped_aside`).
fn step_aside_for_live_typing(app: &AppHandle, from_window: bool) {
    let state = app.state::<AppState>();
    if state.settings.get().insert_mode != "live" {
        return;
    }
    let Some(w) = app.get_webview_window("main") else { return };
    let focused = match w.is_focused() {
        Ok(f) => f,
        // not known (the window system did not say): only a start from the window is sure to have it
        Err(_) => from_window,
    };
    if (from_window || focused) && w.is_visible().unwrap_or(false) {
        let _ = w.hide();
        state.stepped_aside.store(true, Ordering::SeqCst);
    }
}

pub(crate) fn finish(app: &AppHandle, msg: Msg) {
    {
        // decided before the messages go out, so the Flow Bar can say whether the text will be inserted
        let state = app.state::<AppState>();
        let s = state.settings.get();
        let from_outside = state.hotkey_session.swap(false, Ordering::SeqCst);
        // (the "live" mode has typed the text while it was spoken)
        let planned = s.auto_insert && from_outside && s.insert_mode != "live" && msg.text.as_deref().map(|t| !t.trim().is_empty()).unwrap_or(false);
        state.insert_planned.store(planned, Ordering::SeqCst);
    }
    let _ = app.emit("talky", msg.clone());
    on_stopped(app, &msg);
}

#[tauri::command]
async fn insert_text(app: AppHandle, text: String) -> Result<(), String> {
    let state = app.state::<AppState>();
    if text.trim().is_empty() {
        return Ok(());
    }
    if state.locked.load(Ordering::SeqCst) {
        return Err("Talky is locked".into());
    }
    let s = state.settings.get();
    let (mode, smart) = (s.insert_mode, s.smart_insert);
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.hide();
    }
    tauri::async_runtime::spawn_blocking(move || inserted(&app, text::insert(&text, smart, &mode), &mode)).await.map_err(|e| e.to_string())?
}

/// The result of an insertion: a failed one is an error; one that needed another method than the chosen
/// (the smart switch) says so.
fn inserted(app: &AppHandle, (result, used): (Result<(), String>, &str), chosen: &str) -> Result<(), String> {
    if used != "none" && used != chosen && chosen != "live" {
        let _ = app.emit("talky", Msg::insert_fallback(used, chosen));
    }
    result
}

/// The first-run microphone test: loudness messages (`mic-level`) until `mic_test_stop` or ten seconds.
#[tauri::command]
fn mic_test_start(app: AppHandle) -> Result<(), String> {
    let state = app.state::<AppState>();
    let mut current = state.mic_test.lock().unwrap_or_else(|e| e.into_inner());
    if let Some(old) = current.as_ref() {
        old.store(true, Ordering::SeqCst);
    }
    let stop = Arc::new(std::sync::atomic::AtomicBool::new(false));
    *current = Some(stop.clone());
    drop(current);
    let app2 = app.clone();
    tauri::async_runtime::spawn_blocking(move || recorder::mic_test(app2, stop));
    Ok(())
}

#[tauri::command]
fn mic_test_stop(app: AppHandle) {
    let state = app.state::<AppState>();
    let current = state.mic_test.lock().unwrap_or_else(|e| e.into_inner());
    if let Some(stop) = current.as_ref() {
        stop.store(true, Ordering::SeqCst);
    }
}

/// The audio input devices the user can choose between (Settings → Microphone).
#[tauri::command]
fn mic_devices() -> Vec<String> {
    recorder::input_devices()
}

#[tauri::command]
fn stop_recording(app: AppHandle) -> Result<(), String> {
    let state = app.state::<AppState>();
    let rec = state.rec.lock().unwrap_or_else(|e| e.into_inner());
    match &*rec {
        RecState::Recording { stop, .. } | RecState::Starting { stop } => stop.store(true, Ordering::SeqCst),
        RecState::Idle => return Err("not recording".into()),
    }
    Ok(())
}

pub(crate) fn toggle(app: &AppHandle) {
    let state = app.state::<AppState>();
    let starting = matches!(&*state.rec.lock().unwrap_or_else(|e| e.into_inner()), RecState::Starting { .. });
    if starting {
        let _ = stop_recording(app.clone()); // honoured as soon as the microphone is open
    } else if matches!(&*state.rec.lock().unwrap_or_else(|e| e.into_inner()), RecState::Recording { .. }) {
        let _ = stop_recording(app.clone());
    } else {
        state.hotkey_session.store(true, Ordering::SeqCst); // the shortcut and the tray start from outside the window
        step_aside_for_live_typing(app, false);
        let lang = state.settings.get().lang;
        let app2 = app.clone();
        // the plain start, not the window's command (which marks a session as started from the window)
        tauri::async_runtime::spawn_blocking(move || {
            if let Err(e) = start_recording_sync(&app2, Some(lang)) {
                let _ = app2.emit("talky", Msg::error(e));
            }
        });
    }
}

pub(crate) fn insert_last(app: &AppHandle) {
    let state = app.state::<AppState>();
    let text = state.last.lock().unwrap_or_else(|e| e.into_inner()).text.clone();
    if text.is_empty() {
        return;
    }
    let app2 = app.clone();
    tauri::async_runtime::spawn_blocking(move || {
        if let Some(w) = app2.get_webview_window("main") {
            let _ = w.hide();
        }
        let s = app2.state::<AppState>().settings.get();
        eprintln!("talky: typing {} characters into the focused app ({})", text.chars().count(), s.insert_mode);
        let (result, used) = text::insert(&text, s.smart_insert, &s.insert_mode);
        if used != "none" && used != s.insert_mode && s.insert_mode != "live" {
            let _ = app2.emit("talky", Msg::insert_fallback(used, &s.insert_mode));
        }
        if let Err(e) = result {
            eprintln!("talky: typing failed: {e}");
            let _ = app2.emit("talky", Msg::error(e));
        }
    });
}

/// After `stopped`: remember the transcript, optionally insert it, remember the language.
fn on_stopped(app: &AppHandle, msg: &Msg) {
    let state = app.state::<AppState>();
    *state.rec.lock().unwrap_or_else(|e| e.into_inner()) = RecState::Idle;
    let text = msg.text.clone().unwrap_or_default();
    let lang = msg.lang.clone().unwrap_or_default();
    let path = msg.path.clone();
    let dur = msg.dur.unwrap_or_default();
    if !text.trim().is_empty() {
        let mut last = state.last.lock().unwrap_or_else(|e| e.into_inner());
        *last = Last { text: text.clone(), lang: lang.clone(), wav: path.clone(), dur };
        // the kept recording remembers its transcript, so the search finds it
        if let Some(wav) = &path {
            state.library.set_text(&library::normalise_path(wav), &text);
            state.library.set_lang(&library::normalise_path(wav), &lang);
        }
    }
    if dur > 0.0 {
        let now = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
        state.stats.record(&stats::today(now), dur, text.split_whitespace().count() as u64);
        let app2 = app.clone();
        let _ = std::thread::Builder::new().name("talky-captions-hide".into()).spawn(move || {
            std::thread::sleep(std::time::Duration::from_millis(2500));
            if matches!(&*app2.state::<AppState>().rec.lock().unwrap_or_else(|e| e.into_inner()), RecState::Idle) {
                captions::hide(&app2);
            }
        });
    }
    if !lang.is_empty() {
        let _ = state.settings.update(serde_json::json!({ "lastLang": lang }));
    }
    let planned = state.insert_planned.swap(false, Ordering::SeqCst);
    let _ = app.emit("talky", Msg::recording(false));
    update_tray(app);
    if planned {
        insert_last(app);
    }
    // the window that stepped aside for a live-typing recording comes back with the transcript
    if state.stepped_aside.swap(false, Ordering::SeqCst) {
        show_window(app.clone());
    }
}

// ---------------------------------------------------------------------------------------------
// files, models, settings
// ---------------------------------------------------------------------------------------------

/// Transcribes an audio or video file; `keep` (optional) decides whether its sound is kept as a recording.
#[tauri::command]
fn transcribe_file(app: AppHandle, path: String, keep: Option<bool>) -> Result<(), String> {
    let keep = keep.unwrap_or_else(|| app.state::<AppState>().settings.get().keep_audio);
    recorder::transcribe_path(app, std::path::PathBuf::from(path), keep)
}

/// Copies an audio or video file into the recordings folder as a WAV (other formats are decoded); the
/// progress arrives as `decode` messages. Returns the new path.
#[tauri::command]
async fn import_file(app: AppHandle, path: String) -> Result<String, String> {
    let src = std::path::PathBuf::from(&path);
    let dir = state::recordings_dir_of(&app.state::<AppState>().settings.get());
    let app2 = app.clone();
    let p = tauri::async_runtime::spawn_blocking(move || {
        let mut last = 0;
        let result = decode::import(&src, &dir, &mut |p| {
            if p != last {
                last = p;
                let _ = app2.emit("talky", Msg::progress("decode", p, 100));
            }
        });
        let _ = app2.emit("talky", Msg::progress("decode", 100, 100));
        result
    })
    .await
    .map_err(|e| e.to_string())??;
    Ok(p.display().to_string())
}

/// Decodes an audio or video file to the samples the engine hears (the subtitles view transcribes them).
#[tauri::command]
async fn decode_file(path: String) -> Result<Vec<f32>, String> {
    tauri::async_runtime::spawn_blocking(move || decode::decode_all(std::path::Path::new(&path), &mut |_| {})).await.map_err(|e| e.to_string())?
}

/// Starts (or resumes) the download of a language pack in the background; progress arrives as messages.
#[tauri::command]
fn download_model(app: AppHandle, file: String) -> Result<(), String> {
    downloader::start(&app, &file)
}

#[tauri::command]
fn pause_download(app: AppHandle, file: String) -> Result<(), String> {
    downloader::pause(&app, &file);
    Ok(())
}

#[tauri::command]
fn cancel_download(app: AppHandle, file: String) -> Result<(), String> {
    downloader::cancel(&app, &file);
    Ok(())
}

#[tauri::command]
fn delete_model(app: AppHandle, file: String) -> Result<(), String> {
    let state = app.state::<AppState>();
    if matches!(&*state.rec.lock().unwrap_or_else(|e| e.into_inner()), RecState::Recording { .. } | RecState::Starting { .. }) {
        return Err("cannot remove models while recording".into());
    }
    downloader::forget(&app, &file);
    models::remove(&file)?;
    let _ = app.emit("talky", Msg::models_changed());
    Ok(())
}

#[tauri::command]
fn delete_all_models(app: AppHandle) -> Result<(), String> {
    let state = app.state::<AppState>();
    if matches!(&*state.rec.lock().unwrap_or_else(|e| e.into_inner()), RecState::Recording { .. } | RecState::Starting { .. }) {
        return Err("cannot remove models while recording".into());
    }
    for p in manifest::manifest().models.iter() {
        downloader::forget(&app, &p.file);
    }
    models::remove_all()?;
    let _ = app.emit("talky", Msg::models_changed());
    Ok(())
}

#[tauri::command]
fn set_settings(app: AppHandle, patch: serde_json::Value) -> Result<Settings, String> {
    let state = app.state::<AppState>();
    let before = state.settings.get();
    let next = state.settings.update(patch)?;
    if before.hold_key != next.hold_key || before.toggle_key != next.toggle_key {
        if let Err(e) = register_shortcuts(&app, &next) {
            let _ = state.settings.update(serde_json::json!({ "holdKey": before.hold_key, "toggleKey": before.toggle_key }));
            register_shortcuts(&app, &before)?;
            return Err(e);
        }
    }
    if before.auto_delete_days != next.auto_delete_days && next.auto_delete_days > 0 {
        auto_delete_days(&app, next.auto_delete_days);
    }
    if before.autostart != next.autostart {
        // the system's start entry follows the switch; a system that refuses leaves the switch off
        match autostart::set(next.autostart) {
            Ok(on) if on == next.autostart => {}
            Ok(_) => {
                let _ = state.settings.update(serde_json::json!({ "autostart": !next.autostart }));
                return Err(if next.autostart { "Windows did not accept the start entry (it may be switched off for Talky in Task Manager's startup apps)".to_string() } else { "the start entry could not be removed".to_string() });
            }
            Err(e) => {
                let _ = state.settings.update(serde_json::json!({ "autostart": before.autostart }));
                return Err(e);
            }
        }
    }
    Ok(next)
}

#[tauri::command]
fn get_state(app: AppHandle) -> StateInfo {
    state_info(&app)
}

#[tauri::command]
fn read_wav(app: AppHandle, path: String) -> Result<Vec<u8>, String> {
    let dir = state::recordings_dir_of(&app.state::<AppState>().settings.get());
    let p = recordings::inside(&dir, &path).ok_or("only Talky's own recordings can be read".to_string())?;
    std::fs::read(p).map_err(|e| e.to_string())
}

/// The WAV files in the recordings folder, newest first (the Voices view); `q` filters by name, label or transcript.
#[tauri::command]
fn list_recordings(app: AppHandle, q: Option<String>) -> Vec<recordings::RecordingInfo> {
    let state = app.state::<AppState>();
    let dir = state::recordings_dir_of(&state.settings.get());
    recordings::list(&dir, &state.library, q.as_deref().map(|q| library::norm(q)).filter(|q| !q.is_empty()).as_deref())
}

/// Stars or labels a recording or a text (the library index).
#[tauri::command]
fn lib_set(app: AppHandle, path: String, patch: serde_json::Value) -> Result<(), String> {
    let (star, label) = library::parse_patch(&patch)?;
    app.state::<AppState>().library.set(&path, star, label.as_deref());
    Ok(())
}

/// The texts of the texts folder, newest first; `q` filters by name, label or content.
#[tauri::command]
fn list_texts(app: AppHandle, q: Option<String>) -> Vec<texts::TextInfo> {
    let state = app.state::<AppState>();
    let dir = state::texts_dir_of(&state.settings.get());
    texts::list(&dir, &state.library, q.as_deref().map(|q| library::norm(q)).filter(|q| !q.is_empty()).as_deref())
}

/// Saves the transcript in the texts folder without asking for a name; returns the new path.
#[tauri::command]
fn save_text_into(app: AppHandle, text: String, stem: String, ext: Option<String>, lang: Option<String>) -> Result<String, String> {
    if text.trim().is_empty() {
        return Err("there is no text to save".into());
    }
    let state = app.state::<AppState>();
    let dir = state::texts_dir_of(&state.settings.get());
    let path = texts::save_into(&dir, text.as_bytes(), ext.as_deref().unwrap_or("txt"), &stem)?;
    if let Some(lang) = lang.filter(|l| !l.is_empty()) {
        state.library.set_lang(&path.display().to_string(), &lang);
    }
    Ok(path.display().to_string())
}

/// Saves the transcript as a Word document: the paragraphs with their direction.
#[tauri::command]
fn save_docx(app: AppHandle, paras: Vec<(String, bool)>, stem: String, lang: Option<String>) -> Result<String, String> {
    if paras.iter().all(|(t, _)| t.trim().is_empty()) {
        return Err("there is no text to save".into());
    }
    let state = app.state::<AppState>();
    let dir = state::texts_dir_of(&state.settings.get());
    let path = texts::save_into(&dir, &texts::docx(&paras), "docx", &stem)?;
    if let Some(lang) = lang.filter(|l| !l.is_empty()) {
        state.library.set_lang(&path.display().to_string(), &lang);
    }
    Ok(path.display().to_string())
}

#[tauri::command]
fn read_text(app: AppHandle, path: String) -> Result<String, String> {
    let dir = state::texts_dir_of(&app.state::<AppState>().settings.get());
    texts::read(&dir, &path)
}

/// Deletes texts inside the texts folder (and nothing else).
#[tauri::command]
fn delete_texts(app: AppHandle, paths: Vec<String>) -> Result<(), String> {
    let state = app.state::<AppState>();
    let dir = state::texts_dir_of(&state.settings.get());
    let mut failed = Vec::new();
    for path in &paths {
        match recordings::inside(&dir, path).filter(|p| p.is_file()) {
            Some(p) => {
                if let Err(e) = std::fs::remove_file(&p) {
                    failed.push(format!("{}: {e}", p.file_name().map(|n| n.to_string_lossy().to_string()).unwrap_or_default()));
                }
            }
            None => failed.push(format!("{path}: not a text of Talky")),
        }
    }
    state.library.forget(&paths);
    if failed.is_empty() {
        Ok(())
    } else {
        Err(failed.join("; "))
    }
}

#[tauri::command]
fn open_texts(app: AppHandle) -> Result<(), String> {
    open_folder(state::texts_dir_of(&app.state::<AppState>().settings.get()))
}

/// Opens a text with the system's default program.
#[tauri::command]
fn open_text(app: AppHandle, path: String) -> Result<(), String> {
    let dir = state::texts_dir_of(&app.state::<AppState>().settings.get());
    let p = recordings::inside(&dir, &path).ok_or("only the texts of the texts folder can be opened")?;
    open_folder(p)
}

/// A hook for end-to-end tests: files named by the `TALKY_TEST_DROP` environment variable (separated by
/// `;`) are handled as if they were dropped on the window. Without the variable it answers with nothing.
#[tauri::command]
fn test_drop_paths() -> Vec<String> {
    std::env::var("TALKY_TEST_DROP").map(|v| v.split(';').filter(|p| !p.trim().is_empty()).map(|p| p.trim().to_string()).collect()).unwrap_or_default()
}

// ---- the live captions window ----
#[tauri::command]
fn captions_geometry(app: AppHandle) -> serde_json::Value {
    captions::geometry(&app)
}

#[tauri::command]
fn captions_lang(app: AppHandle) -> String {
    app.state::<AppState>().settings.get().ui
}

#[tauri::command]
fn captions_remember(window: tauri::WebviewWindow) {
    captions::remember(&window);
}

#[tauri::command]
fn captions_close(app: AppHandle) {
    captions::hide(&app);
}

/// Shows the captions window by hand (the Studio's captions button) and remembers that choice.
#[tauri::command]
fn captions_toggle(app: AppHandle) -> bool {
    if captions::visible(&app) {
        captions::hide(&app);
        false
    } else {
        captions::show(&app);
        true
    }
}

// ---- the PIN lock ----
#[tauri::command]
fn lock_state(app: AppHandle) -> bool {
    app.state::<AppState>().locked.load(Ordering::SeqCst)
}

#[tauri::command]
async fn unlock(app: AppHandle, pin: String) -> Result<bool, String> {
    // a wrong PIN waits: guessing is made slow, not just wrong (the wait is off the window's own thread,
    // which kept drawing nothing for its whole length)
    let app2 = app.clone();
    let matches = tauri::async_runtime::spawn_blocking(move || {
        std::thread::sleep(std::time::Duration::from_millis(400));
        app2.state::<AppState>().settings.get().pin_matches(&pin)
    })
    .await
    .map_err(|e| e.to_string())?;
    if !matches {
        return Ok(false);
    }
    let state = app.state::<AppState>();
    state.locked.store(false, Ordering::SeqCst);
    let _ = app.emit("talky", Msg::locked(false));
    Ok(true)
}

#[tauri::command]
fn lock_now(app: AppHandle) {
    let state = app.state::<AppState>();
    if state.settings.get().has_pin() {
        state.locked.store(true, Ordering::SeqCst);
        let _ = app.emit("talky", Msg::locked(true));
    }
}

/// Sets or changes the PIN (`current` must be the old one, if any); an empty new PIN removes the lock.
#[tauri::command]
fn set_pin(app: AppHandle, current: String, new_pin: String) -> Result<(), String> {
    let state = app.state::<AppState>();
    let s = state.settings.get();
    if !s.pin_matches(&current) {
        return Err("the current PIN is not right".into());
    }
    let new_pin: String = new_pin.chars().filter(|c| c.is_ascii_digit()).collect();
    if new_pin.len() < 4 {
        return Err("a PIN has at least four digits".into());
    }
    let salt: String = {
        use std::hash::{BuildHasher, Hasher};
        let mut h = std::collections::hash_map::RandomState::new().build_hasher();
        h.write_usize(std::process::id() as usize);
        h.write_u64(std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_nanos() as u64).unwrap_or(0));
        format!("{:016x}{:08x}", h.finish(), std::process::id())
    };
    state.settings.update(serde_json::json!({ "lockSalt": salt, "lockHash": pin_hash(&salt, &new_pin) })).map_err(|e| e.to_string())?;
    state.locked.store(false, Ordering::SeqCst);
    let _ = app.emit("talky", Msg::locked(false));
    Ok(())
}

#[tauri::command]
fn remove_pin(app: AppHandle, current: String) -> Result<(), String> {
    let state = app.state::<AppState>();
    if !state.settings.get().pin_matches(&current) {
        return Err("the current PIN is not right".into());
    }
    state.settings.update(serde_json::json!({ "lockSalt": "", "lockHash": "" })).map_err(|e| e.to_string())?;
    state.locked.store(false, Ordering::SeqCst);
    let _ = app.emit("talky", Msg::locked(false));
    Ok(())
}

/// Usage statistics of the last days (seconds of speech and words), on this device only.
#[tauri::command]
fn usage_stats(app: AppHandle, days: Option<usize>) -> serde_json::Value {
    let state = app.state::<AppState>();
    let now = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
    let n = days.unwrap_or(7).clamp(1, 30);
    let list = state.stats.last_days(n, now);
    let (used_days, sec, words) = state.stats.totals();
    serde_json::json!({ "days": list.iter().map(|(d, s)| serde_json::json!({ "day": d, "sec": s.sec, "words": s.words })).collect::<Vec<_>>(), "daysUsed": used_days, "totalSec": sec, "totalWords": words })
}

/// Opens a folder (or a file, with its default program) in the system's file manager.
fn open_folder(target: std::path::PathBuf) -> Result<(), String> {
    #[cfg(target_os = "linux")]
    let cmd = ("xdg-open", target.display().to_string());
    #[cfg(target_os = "macos")]
    let cmd = ("open", target.display().to_string());
    #[cfg(target_os = "windows")]
    let cmd = ("explorer", target.display().to_string());
    std::process::Command::new(cmd.0).arg(cmd.1).spawn().map(|_| ()).map_err(|e| e.to_string())
}

/// Deletes the recordings older than the setting's days (0 = never). Runs at start and when the setting changes.
fn auto_delete_days(app: &AppHandle, days: u64) {
    if days == 0 {
        return;
    }
    let dir = state::recordings_dir_of(&app.state::<AppState>().settings.get());
    let app2 = app.clone();
    let _ = std::thread::Builder::new().name("talky-auto-delete".into()).spawn(move || {
        let cutoff = std::time::SystemTime::now() - std::time::Duration::from_secs(days.saturating_mul(86_400));
        let mut removed = Vec::new();
        if let Ok(entries) = std::fs::read_dir(&dir) {
            for e in entries.flatten() {
                let p = e.path();
                let is_wav = p.extension().map(|x| x.eq_ignore_ascii_case("wav")).unwrap_or(false);
                let old = e.metadata().and_then(|m| m.modified()).map(|t| t < cutoff).unwrap_or(false);
                if is_wav && old && std::fs::remove_file(&p).is_ok() {
                    removed.push(p.display().to_string());
                }
            }
        }
        if !removed.is_empty() {
            eprintln!("auto-delete: {} recordings older than {days} days removed", removed.len());
            app2.state::<AppState>().library.forget(&removed);
        }
    });
}

/// Deletes recordings inside the recordings folder (and nothing else).
#[tauri::command]
fn delete_recordings(app: AppHandle, paths: Vec<String>) -> Result<(), String> {
    let dir = state::recordings_dir_of(&app.state::<AppState>().settings.get());
    let mut failed = Vec::new();
    for path in paths {
        match recordings::inside(&dir, &path).filter(|p| p.is_file()) {
            Some(p) => {
                if let Err(e) = std::fs::remove_file(&p) {
                    failed.push(format!("{}: {e}", p.file_name().map(|n| n.to_string_lossy().to_string()).unwrap_or_default()));
                }
            }
            None => failed.push(format!("{path}: not a recording of Talky")),
        }
    }
    if failed.is_empty() {
        Ok(())
    } else {
        Err(failed.join("; "))
    }
}

/// Writes a transcript to a path the user chose in a save dialog.
#[tauri::command]
fn save_text(path: String, text: String) -> Result<(), String> {
    std::fs::write(&path, text).map_err(|e| format!("{}: {e}", path))
}

#[tauri::command]
fn show_window(app: AppHandle) {
    app.state::<AppState>().stepped_aside.store(false, Ordering::SeqCst); // shown by hand: nothing left to bring back
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.unminimize();
        let _ = w.show();
        // Windows does not let a background process take the foreground: a moment on top of everything
        // lifts the window, then the normal stacking order is restored
        let _ = w.set_always_on_top(true);
        let _ = w.set_focus();
        std::thread::spawn(move || {
            std::thread::sleep(std::time::Duration::from_millis(200));
            let _ = w.set_always_on_top(false);
        });
    }
}

#[tauri::command]
fn quit(app: AppHandle) {
    app.exit(0)
}

fn open_recordings_cmd(app: &AppHandle) -> Result<(), String> {
    open_recordings(app.clone())
}

#[tauri::command]
fn open_recordings(app: AppHandle) -> Result<(), String> {
    let dir = state::recordings_dir_of(&app.state::<AppState>().settings.get());
    std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    #[cfg(target_os = "linux")]
    let cmd = ("xdg-open", dir.display().to_string());
    #[cfg(target_os = "macos")]
    let cmd = ("open", dir.display().to_string());
    #[cfg(target_os = "windows")]
    let cmd = ("explorer", dir.display().to_string());
    std::process::Command::new(cmd.0).arg(cmd.1).spawn().map(|_| ()).map_err(|e| e.to_string())
}

// ---------------------------------------------------------------------------------------------
// tray and global shortcuts
// ---------------------------------------------------------------------------------------------

fn parse_shortcut(s: &str) -> Result<Option<Shortcut>, String> {
    let s = s.trim();
    if s.is_empty() {
        return Ok(None);
    }
    Shortcut::from_str(s).map(Some).map_err(|_| format!("invalid shortcut: {s}"))
}

fn register_shortcuts(app: &AppHandle, s: &Settings) -> Result<(), String> {
    let gs = app.global_shortcut();
    gs.unregister_all().map_err(|e| e.to_string())?;
    eprintln!("talky: shortcuts hold={:?} toggle={:?}", s.hold_key, s.toggle_key);
    if let Some(sc) = parse_shortcut(&s.hold_key)? {
        gs.on_shortcut(sc, |app, _sc, event| match event.state() {
            ShortcutState::Pressed => {
                // a second press while a recording is on its way changes nothing (no error for the user)
                app.state::<AppState>().hotkey_session.store(true, Ordering::SeqCst);
                if let Err(e) = start_recording_sync(app, None) {
                    if e != "already recording" {
                        eprintln!("talky: hold shortcut: {e}");
                        let _ = app.emit("talky", Msg::error(e));
                    }
                }
            }
            ShortcutState::Released => {
                let _ = stop_recording(app.clone());
            }
        })
        .map_err(|e| format!("cannot register {}: {e}", s.hold_key))?;
    }
    if let Some(sc) = parse_shortcut(&s.toggle_key)? {
        gs.on_shortcut(sc, |app, _sc, event| {
            if event.state() == ShortcutState::Pressed {
                eprintln!("talky: toggle shortcut pressed");
                toggle(app)
            }
        })
        .map_err(|e| format!("cannot register {}: {e}", s.toggle_key))?;
    }
    Ok(())
}

fn update_tray(app: &AppHandle) {
    tray_menu::refresh(app); // an open menu shows the current recording state
    if let Some(tray) = app.tray_by_id("main") {
        let state = app.state::<AppState>();
        let recording = matches!(&*state.rec.lock().unwrap_or_else(|e| e.into_inner()), RecState::Recording { .. });
        let _ = tray.set_tooltip(Some(if recording { "Talky — recording" } else { "Talky" }));
    }
}

fn build_tray(app: &AppHandle) -> tauri::Result<()> {
    eprintln!("talky: building tray");
    // one icon: a left-click shows the window, a right-click opens the menu (a window of the app, see tray_menu.rs)
    TrayIconBuilder::with_id("main")
        .icon(app.default_window_icon().unwrap().clone())
        .tooltip("Talky")
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click { button, button_state: MouseButtonState::Up, .. } = event {
                let app = tray.app_handle().clone();
                match button {
                    MouseButton::Left => show_window(app),
                    MouseButton::Right => tray_menu::open(&app),
                    _ => {}
                }
            }
        })
        .build(app)?;
    update_tray(app);
    Ok(())
}

/// The WebView2 browser arguments of every window: Tauri's defaults (no SmartScreen prompt UI, no the PDF and
/// OOUI edges) and switches that stop the WebView's own background requests (component updates, sync, first-run
/// services), so the only network activity is the app's own.
pub(crate) const BROWSER_ARGS: &str = "--disable-features=msWebOOUI,msPdfOOUI,msSmartScreenProtection --disable-background-networking --disable-component-update --disable-sync --no-first-run --no-default-browser-check";

// ---------------------------------------------------------------------------------------------

#[cfg_attr(mobile, tauri::mobile_entry_point)]
/// Every command the window can call is registered: a command that is defined but left out of
/// `generate_handler!` answers "Command … not found" only in the real app (the UI test mocks them all).
#[cfg(test)]
mod registration {
    #[test]
    fn every_command_of_lib_rs_is_registered() {
        let src = include_str!("lib.rs");
        // the needles are joined here so that this test's own source is not mistaken for the code it reads
        let (attribute, handler) = (format!("#[tauri::{}]", "command"), ["tauri::generate_", "handler!["].concat());
        let mut defined = Vec::new();
        let mut rest = src;
        while let Some(i) = rest.find(&attribute) {
            let after = &rest[i + attribute.len()..];
            let j = after.find("fn ").expect("a command attribute is followed by a function");
            let name: String = after[j + 3..].chars().take_while(|c| c.is_alphanumeric() || *c == '_').collect();
            defined.push(name);
            rest = after;
        }
        let list = src.split(&handler).nth(1).expect("the handler list").split(']').next().unwrap();
        let registered: Vec<&str> = list.split(',').map(|t| t.trim().rsplit("::").next().unwrap().trim()).filter(|t| !t.is_empty()).collect();
        for name in &defined {
            assert!(registered.contains(&name.as_str()), "command {name} is defined but not registered");
        }
        assert!(defined.len() >= 30, "{} commands found", defined.len());
    }
}

pub fn run() {
    let shortcut_plugin = tauri_plugin_global_shortcut::Builder::new().build();
    let builder = tauri::Builder::default()
        // a second launch does not start a second copy: it brings the running one to the front
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            show_window(app.clone());
        }))
        .plugin(shortcut_plugin)
        .plugin(tauri_plugin_dialog::init())
        .manage(new_state());
    // the in-app installation of an update (Windows: the NSIS installer package); Linux only reports
    #[cfg(windows)]
    let builder = builder.plugin(tauri_plugin_updater::Builder::new().build());
    let app = builder
        .invoke_handler(tauri::generate_handler![
            get_state, set_settings, start_recording, stop_recording, transcribe_file, download_model,
            pause_download, cancel_download, insert_text, delete_model, delete_all_models, read_wav, save_text, mic_devices, mic_test_start, mic_test_stop, tray_menu::tray_action,
            list_recordings, delete_recordings, import_file, decode_file,
            lib_set, list_texts, save_text_into, save_docx, read_text, delete_texts, open_texts, open_text, test_drop_paths,
            captions_geometry, captions_lang, captions_remember, captions_close, captions_toggle,
            lock_state, unlock, lock_now, set_pin, remove_pin, usage_stats,
            show_window, quit, open_recordings, update::update_check, update::update_download, update::update_install, update::update_open
        ])
        .setup(move |app| {
            eprintln!("talky: setup");
            let handle = app.handle().clone();
            if let Err(e) = build_tray(&handle) {
                eprintln!("talky: tray unavailable: {e}");
            }
            register_shortcuts(&handle, &handle.state::<AppState>().settings.get())?;
            auto_delete_days(&handle, handle.state::<AppState>().settings.get().auto_delete_days);
            // The window is created hidden: it is shown once everything is ready, unless Windows started
            // Talky at sign-in and the user asked for the tray only (the start entry passes `--autostart`).
            let started_by_system = std::env::args().any(|a| a == "--autostart");
            let settings = handle.state::<AppState>().settings.get();
            if !(started_by_system && settings.autostart_hidden) {
                if let Some(w) = handle.get_webview_window("main") {
                    let _ = w.show();
                }
            }
            // the start entry follows the saved switch (a moved or reinstalled program re-registers it)
            if settings.autostart {
                let h = handle.clone();
                let _ = std::thread::Builder::new().name("talky-autostart".into()).spawn(move || {
                    if !autostart::is_enabled().unwrap_or(false) && autostart::set(true) == Ok(true) {
                        let _ = h.emit("talky", Msg::models_changed());
                    }
                });
            }
            bar::start(&handle);
            update::start(&handle);  // the automatic update check, once a day
            eprintln!("talky: ready");
            // TALKY_TEST_TRAY=1 (build tests): open the tray menu once, as a right-click on the tray icon would
            if std::env::var("TALKY_TEST_TRAY").as_deref() == Ok("1") {
                let app = handle.clone();
                let _ = std::thread::Builder::new().name("talky-test-tray".into()).spawn(move || {
                    std::thread::sleep(std::time::Duration::from_secs(3));
                    tray_menu::open(&app);
                    eprintln!("talky: test tray menu opening");
                });
            }
            // TALKY_TEST_SESSION=1 (build tests): one session started from outside the window, as a shortcut
            // would start it, a few seconds after the app is ready — the transcript is typed into the
            // foreground window (the test puts a text box there)
            if std::env::var("TALKY_TEST_SESSION").as_deref() == Ok("1") {
                let app = handle.clone();
                let _ = std::thread::Builder::new().name("talky-test-session".into()).spawn(move || {
                    std::thread::sleep(std::time::Duration::from_secs(6));
                    app.state::<AppState>().hotkey_session.store(true, Ordering::SeqCst);
                    eprintln!("talky: test session starting");
                    if let Err(e) = start_recording_sync(&app, None) {
                        eprintln!("talky: test session: {e}");
                        return;
                    }
                    std::thread::sleep(std::time::Duration::from_secs(4));
                    let _ = stop_recording(app.clone());
                    eprintln!("talky: test session stopped");
                });
            }
            Ok(())
        })
        .on_window_event(|window, event| {
            if window.label() == "tray" {
                if let tauri::WindowEvent::Focused(false) = event {
                    tray_menu::lost_focus(window.app_handle()); // the menu closes when it loses the focus
                }
                return;
            }
            if let tauri::WindowEvent::CloseRequested { api, .. } = event {
                let app = window.app_handle();
                let keep = app.state::<AppState>().settings.get().close_to_tray;
                if keep {
                    api.prevent_close();
                    let _ = window.hide();
                }
            }
        })
        .build(tauri::generate_context!())
        .expect("error while building Talky");
    app.run(|handle, event| {
        if let tauri::RunEvent::Exit = event {
            bar::shutdown(handle); // the bar leaves with the app
        }
    });
}
