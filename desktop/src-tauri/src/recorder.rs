//! Microphone capture → streaming recognition, the same pipeline as the web app (cpal captures at the device's
//! rate, the core resamples to 16 kHz mono, the session receives 0.32 s chunks) with the same language
//! auto-detection schedule and the same optional beam-4 final pass. The microphone is released the moment
//! recording stops: the cpal stream is dropped before anything else happens.
use crate::manifest::Manifest;
use crate::models;
use crate::settings::Settings;
use crate::state::{engine_of, AppState};
use crate::Msg;
use serde::Serialize;
use std::fs;
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::mpsc;
use std::sync::Arc;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};
use tauri::{AppHandle, Emitter, Manager};
use cpal::traits::{DeviceTrait, HostTrait, StreamTrait};
use talky_core::audio::Resampler;
use talky_core::Engine;

const RATE: usize = 16000;
/// samples per session push (0.32 s, the web app's chunk)
const PUSH: usize = 5120;
/// (seconds of speech, minimum probability) — the web app's LID_AT
const LID_AT: [(usize, f32); 5] = [(1, 0.85), (2, 0.75), (5, 0.6), (10, 0.6), (20, 0.6)];
const LID_MOVE: f32 = 0.4;

pub struct Control {
    pub id: u64,
    pub stop: Arc<AtomicBool>,
    /// set by the recorder thread right before its final message
    pub done: Arc<AtomicBool>,
}

#[derive(Serialize, Clone)]
#[serde(rename_all = "camelCase")]
pub struct Started {
    pub id: u64,
    pub lang: String,
}

fn word_values(ws: &[tinyasr::Word]) -> Vec<serde_json::Value> {
    serde_json::from_str(&talky_core::json::words_json(ws)).unwrap_or_default()
}

/// Words as text (the web app's `plain`): a space before each word unless it is joined or follows a break.
pub fn words_text(words: &[serde_json::Value]) -> String {
    let mut out = String::new();
    let mut first = true;
    for w in words {
        let text = w["text"].as_str().unwrap_or("");
        if text == "\n" || text == "\n\n" {
            out.push_str(text);
            first = true;
            continue;
        }
        if !first && w["join"].as_bool() != Some(true) {
            out.push(' ');
        }
        out.push_str(text);
        first = false;
    }
    out
}

/// The automatic thread count: every core but one, at most four. The window (its WebView) needs a core of
/// its own, or the beam-4 final pass starves it and the page cannot be used while it runs.
fn auto_threads() -> usize {
    std::thread::available_parallelism().map(|n| n.get()).unwrap_or(2).min(4).saturating_sub(1).max(1)
}

/// Mirrors the web app's `Transcript.apply` for the live paragraph (commit appends, replace rewrites).
fn mirror(words: &mut Vec<serde_json::Value>, events: &serde_json::Value, reset: bool) {
    if reset {
        words.clear();
    }
    for e in events.as_array().map(|a| a.as_slice()).unwrap_or(&[]) {
        match e["type"].as_str() {
            Some("commit") => words.extend(e["words"].as_array().cloned().unwrap_or_default()),
            Some("replace") => *words = e["words"].as_array().cloned().unwrap_or_default(),
            _ => {}
        }
    }
}

/// Applies the voice commands to the live words and shows the result in the window as a `replace` event;
/// the "live" typing mode then brings the text of the user's application in line with it (a command's
/// line break, a correction of the last words: only what differs is typed or erased, see `Live::type_new`).
fn run_commands(app: &AppHandle, id: u64, words: &mut Vec<serde_json::Value>, commands: &Option<crate::live::Commands>, applied: &mut Vec<(f64, crate::live::Cmd)>, typer: &mut Option<crate::live::Live>, lang: &str) {
    if let Some(c) = commands {
        let found = c.apply(words);
        if !found.is_empty() {
            for act in &found {
                if let crate::live::Act::Key(cmd, at) = act {
                    applied.push((*at, *cmd));
                }
            }
            eprintln!("talky: voice commands: {:?}", found.iter().filter_map(|a| a.cmd()).collect::<Vec<_>>());
        }
        // the sentence starts the final text will have, shown and typed as they are spoken
        let capitals = crate::live::capitalize(lang, words);
        if !found.is_empty() || capitals > 0 {
            let _ = app.emit("talky", Msg::events(id, serde_json::json!([{ "type": "replace", "words": words }]), false, Some(lang.to_string())));
        }
    }
    if let Some(t) = typer.as_mut() {
        t.type_new(&words_text(words));
    }
}

/// The web app's `speechOnly`: drops silence around the 10th-percentile energy floor so tinylid hears speech.
pub fn speech_only(a: &[f32]) -> Vec<f32> {
    const HOP: usize = 480;
    let nfr = a.len() / HOP;
    if nfr == 0 {
        return Vec::new();
    }
    let mut db = vec![0f32; nfr];
    for (f, d) in db.iter_mut().enumerate() {
        let mut e = 0f32;
        for &x in &a[f * HOP..(f + 1) * HOP] {
            e += x * x;
        }
        *d = 10.0 * (e / HOP as f32 + 1e-12).log10();
    }
    let mut sorted = db.clone();
    sorted.sort_by(|x, y| x.partial_cmp(y).unwrap_or(std::cmp::Ordering::Equal));
    let fl = sorted[(nfr as f32 * 0.1) as usize];
    let thr = (fl + 12.0).max(-55.0);
    let pad = (0.2f32 / 0.03).round() as usize;
    let mut keep = vec![false; nfr];
    for (f, &d) in db.iter().enumerate() {
        if d > thr {
            let lo = f.saturating_sub(pad);
            let hi = (f + pad).min(nfr - 1);
            keep[lo..=hi].iter_mut().for_each(|k| *k = true);
        }
    }
    let mut out = Vec::with_capacity(keep.iter().filter(|k| **k).count() * HOP);
    for (f, k) in keep.iter().enumerate() {
        if *k {
            out.extend_from_slice(&a[f * HOP..(f + 1) * HOP]);
        }
    }
    out
}

fn to_f32(data: &[u8], fmt: cpal::SampleFormat) -> Vec<f32> {
    use cpal::SampleFormat::*;
    match fmt {
        I16 => data.chunks_exact(2).map(|b| i16::from_le_bytes([b[0], b[1]]) as f32 / 32768.0).collect(),
        F32 => data.chunks_exact(4).map(|b| f32::from_le_bytes([b[0], b[1], b[2], b[3]])).collect(),
        U16 => data.chunks_exact(2).map(|b| (u16::from_le_bytes([b[0], b[1]]) as f32 - 32768.0) / 32768.0).collect(),
        I32 => data.chunks_exact(4).map(|b| i32::from_le_bytes([b[0], b[1], b[2], b[3]]) as f32 / 2147483648.0).collect(),
        I8 => data.iter().map(|&b| b as i8 as f32 / 128.0).collect(),
        U8 => data.iter().map(|&b| (b as f32 - 128.0) / 128.0).collect(),
        _ => vec![0.0; data.len() / 2],
    }
}

fn rms(x: &[f32]) -> f32 {
    if x.is_empty() {
        return 0.0;
    }
    (x.iter().map(|v| v * v).sum::<f32>() / x.len() as f32).sqrt()
}

/// Every file of `pack` is stored and valid. A missing file is never downloaded here: the window gets a
/// `need-model` message and the recording (or transcription) does not start.
pub fn require_pack(app: &AppHandle, m: &Manifest, pack: usize) -> Result<(), String> {
    for name in m.files_for(pack) {
        match models::stored(&name)? {
            Some(_) => {}
            None => {
                let _ = app.emit("talky", Msg::need_model(&name));
                return Err(format!("{name} is not installed (download it from the Models window)"));
            }
        }
    }
    Ok(())
}

/// Why a language switch during a recording did not happen.
enum NoSwitch {
    /// the other language's model is not installed (the recording simply stays on its language)
    NotInstalled(String),
    Failed(String),
}

/// Loads the pack into the engine (its files must be stored) and unloads the other packs.
fn load_pack(engine: &Engine, m: &Manifest, pack: usize) -> Result<i32, String> {
    let file = &m.models[pack].file;
    if let Some((id, _)) = engine.loaded_models().into_iter().find(|(_, p)| p.ends_with(file)) {
        return Ok(id);
    }
    let id = engine.load_model(models::path_of(file)).map_err(|e| format!("{file}: {e}"))?;
    for (other, _) in engine.loaded_models() {
        if other != id {
            let _ = engine.unload_model(other);
        }
    }
    Ok(id)
}

enum Verdict {
    Insufficient,
    Sure(String, f32),
    Unsure,
}

struct Lid {
    cands: Vec<String>,
}

impl Lid {
    fn new(engine: &Engine) -> Lid {
        Lid { cands: engine.lid_languages() }
    }
    fn names(&self) -> Vec<&str> {
        self.cands.iter().map(|s| s.as_str()).collect()
    }
    /// The verdict for `sec` seconds of speech at `min_p`: not enough speech yet, sure, or unsure.
    fn verdict(&self, engine: &Engine, pcm: &[f32], sec: usize, min_p: f32) -> Verdict {
        let sp = speech_only(pcm);
        if sp.len() < sec * RATE {
            return Verdict::Insufficient;
        }
        match engine.lid_detect_sure(&sp[..sec * RATE], &self.names(), min_p) {
            Ok(Some((lang, p))) => Verdict::Sure(lang, p),
            _ => Verdict::Unsure,
        }
    }
    /// The likeliest language that has a model, whatever its probability (the web app's `likeliest`).
    fn likeliest(&self, engine: &Engine, pcm: &[f32]) -> Option<(String, f32)> {
        match engine.lid_detect(pcm, &self.names()) {
            Ok(Some((lang, p))) => manifest().pack_of_lang(&lang).map(|_| (lang, p)),
            _ => None,
        }
    }
}

pub fn manifest() -> &'static Manifest {
    crate::manifest::manifest()
}

/// Starts capture and recognition on a dedicated thread. `requested` overrides the settings' language for this
/// recording (`Some("auto")` keeps auto-detection).
pub fn start(app: &AppHandle, control: Control, requested: Option<String>) -> Result<Started, String> {
    let Control { id, stop, done } = control;
    let state = app.state::<AppState>();
    let settings = state.settings.get();
    let m = manifest();
    let auto = requested.as_deref().map(|l| l == "auto").unwrap_or_else(|| settings.is_auto());
    let start_lang = match requested.as_deref().filter(|l| *l != "auto") {
        Some(l) => l.to_string(),
        None if auto => settings.start_lang(m),
        None => settings.lang.clone(),
    };
    // before the first detection the starting pack is only a guess (last or interface language); when that
    // pack is not installed but another one is, start with an installed one instead of refusing the recording
    let start_lang = if auto {
        match m.pack_of_lang(&start_lang).filter(|p| models::stored(&m.models[*p].file).map(|s| s.is_some()).unwrap_or(false)) {
            Some(_) => start_lang,
            None => m.models.iter().position(|p| models::stored(&p.file).map(|s| s.is_some()).unwrap_or(false))
                .and_then(|p| m.models[p].langs.first().cloned())
                .unwrap_or(start_lang),
        }
    } else {
        start_lang
    };
    let pack = m.pack_of_lang(&start_lang).ok_or_else(|| format!("no model pack for language {start_lang}"))?;
    let _ = app.emit("talky", Msg::status("loading", Some(start_lang.clone()), None, None));
    require_pack(app, m, pack)?;
    let engine = engine_of(app)?;
    let threads = if settings.threads > 0 { settings.threads } else { auto_threads() };  // automatic leaves a core to the window
    let _ = engine.set_threads(threads);
    let model_id = load_pack(&engine, m, pack)?;

    let app2 = app.clone();
    let thread_lang = start_lang.clone();
    let done_after = done.clone();
    std::thread::Builder::new()
        .name("talky-recorder".into())
        .spawn(move || {
            // whatever goes wrong inside, the microphone (dropped while unwinding) and the busy state are released
            let outcome = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
                run(&app2, id, engine, model_id, pack, thread_lang, auto, settings, stop, done)
            }));
            if outcome.is_err() {
                eprintln!("talky: recording {id} failed unexpectedly");
                let _ = app2.emit("talky", Msg::error("the recording stopped unexpectedly".into()));
                done_after.store(true, Ordering::SeqCst);
                crate::finish(&app2, Msg::stopped(id, "", "", None, 0.0, false));
            }
        })
        .map_err(|e| format!("cannot start the recorder thread: {e}"))?;
    Ok(Started { id, lang: start_lang })
}

struct Capture {
    channels: usize,
    rate: u32,
    rx: mpsc::Receiver<Vec<f32>>,
    dropped: Arc<AtomicU64>,
    /// set by the audio driver's error callback when the device is gone
    lost: Arc<AtomicBool>,
    /// dropped by the caller when recording ends (closes the device)
    stream: Option<cpal::Stream>,
}

/// The names of the audio input devices (microphones, Stereo Mix, ...) in the system's order.
pub fn input_devices() -> Vec<String> {
    let host = cpal::default_host();
    host.input_devices().map(|devices| devices.filter_map(|d| d.name().ok()).collect()).unwrap_or_default()
}

/// The first-run microphone test: the loudness of the chosen input as `mic-level` messages, until `stop`
/// is set or ten seconds have passed. No recognition, no recording is kept.
pub fn mic_test(app: tauri::AppHandle, stop: Arc<AtomicBool>) {
    let mic = app.state::<AppState>().settings.get().mic;
    let capture = match open_capture(&mic) {
        Ok(c) => c,
        Err(e) => {
            let _ = app.emit("talky", Msg::error(e));
            return;
        }
    };
    let started = Instant::now();
    let mut next = Instant::now();
    let mut peak = 0.0f32;
    while !stop.load(Ordering::SeqCst) && started.elapsed() < Duration::from_secs(10) {
        let Ok(chunk) = capture.rx.recv_timeout(Duration::from_millis(200)) else { continue };
        let rms = (chunk.iter().map(|s| s * s).sum::<f32>() / chunk.len().max(1) as f32).sqrt();
        peak = peak.max(rms);
        if next.elapsed() >= Duration::from_millis(40) {
            next = Instant::now();
            let _ = app.emit("talky", Msg::mic_level((rms * 6.0).clamp(0.0, 1.0)));
        }
    }
    let _ = app.emit("talky", Msg::mic_level(-1.0)); // the test ended; the loudest moment follows in the text
    let _ = app.emit("talky", Msg::status("mic-tested", None, Some(peak), None));
    drop(capture);
}

/// The chosen input device, or the system default when none is chosen (or the chosen one is gone).
fn input_device(mic: &str) -> Option<cpal::Device> {
    let host = cpal::default_host();
    if mic.is_empty() {
        return host.default_input_device();
    }
    let chosen = host.input_devices().ok().and_then(|mut devices| devices.find(|d| d.name().map(|n| n == mic).unwrap_or(false)));
    if chosen.is_none() {
        eprintln!("talky: input device {mic:?} is not available; using the default");
    }
    chosen.or_else(|| host.default_input_device())
}

fn open_capture(mic: &str) -> Result<Capture, String> {
    if let Some(path) = std::env::var_os("TALKY_FAKE_MIC") {
        let bytes = fs::read(&path).map_err(|e| format!("TALKY_FAKE_MIC: {e}"))?;
        let (ch, rate, data) = wav_raw(&bytes)?;
        eprintln!("[fake mic] {} Hz, {} channel(s), {:.1} s", rate, ch, data.len() as f64 / (rate as f64 * ch as f64));
        let (tx, rx) = mpsc::sync_channel::<Vec<f32>>(4096);
        std::thread::Builder::new().name("talky-fake-mic".into()).spawn(move || {
            let chunk = (rate as usize * ch / 100).max(1);
            for c in data.chunks(chunk) {
                if tx.send(c.to_vec()).is_err() {
                    break;
                }
                std::thread::sleep(Duration::from_millis(10));
            }
        }).map_err(|e| e.to_string())?;
        return Ok(Capture { channels: ch, rate, rx, dropped: Arc::new(AtomicU64::new(0)), lost: Arc::new(AtomicBool::new(false)), stream: None });
    }
    let device = input_device(mic).ok_or("No microphone is available")?;
    let cfg = device.default_input_config().map_err(|e| format!("Cannot open the microphone: {e}"))?;
    let fmt = cfg.sample_format();
    let scfg: cpal::StreamConfig = cfg.into();
    let channels = scfg.channels as usize;
    let src_rate = scfg.sample_rate.0;
    let (tx, rx) = mpsc::sync_channel::<Vec<f32>>(4096);
    let dropped = Arc::new(AtomicU64::new(0));
    let dropped_cb = dropped.clone();
    let lost = Arc::new(AtomicBool::new(false));
    let lost_cb = lost.clone();
    let stream = device
        .build_input_stream_raw(
            &scfg,
            fmt,
            move |data: &cpal::Data, _| {
                if tx.try_send(to_f32(data.bytes(), fmt)).is_err() {
                    dropped_cb.fetch_add(1, Ordering::Relaxed);
                }
            },
            move |err| {
                eprintln!("microphone: {err}");
                // a device that disappeared (unplugged, disabled) ends the recording instead of leaving it silent
                if matches!(err, cpal::StreamError::DeviceNotAvailable) {
                    lost_cb.store(true, Ordering::SeqCst);
                }
            },
            None,
        )
        .map_err(|e| format!("Cannot open the microphone: {e}"))?;
    stream.play().map_err(|e| format!("Cannot start the microphone: {e}"))?;
    eprintln!("microphone: {} Hz, {} channel(s), {:?}", src_rate, channels, fmt);
    Ok(Capture { channels, rate: src_rate, rx, dropped, lost, stream: Some(stream) })
}

/// A WAV file as (channels, rate, interleaved f32), PCM 16-bit or 32-bit float.
fn wav_raw(bytes: &[u8]) -> Result<(usize, u32, Vec<f32>), String> {
    if bytes.len() < 12 || &bytes[..4] != b"RIFF" || &bytes[8..12] != b"WAVE" {
        return Err("unsupported file: a WAV file is required".into());
    }
    let (mut fmt, mut ch, mut rate) = (0u16, 0u16, 0u32);
    let mut data: Option<&[u8]> = None;
    let mut pos = 12usize;
    while pos + 8 <= bytes.len() {
        let len = u32::from_le_bytes([bytes[pos + 4], bytes[pos + 5], bytes[pos + 6], bytes[pos + 7]]) as usize;
        let body = bytes.get(pos + 8..pos + 8 + len).ok_or("truncated WAV file")?;
        match &bytes[pos..pos + 4] {
            b"fmt " if len >= 16 => {
                fmt = u16::from_le_bytes([body[0], body[1]]);
                ch = u16::from_le_bytes([body[2], body[3]]);
                rate = u32::from_le_bytes([body[4], body[5], body[6], body[7]]);
            }
            b"data" => data = Some(body),
            _ => {}
        }
        pos += 8 + len + (len & 1);
    }
    let data = data.ok_or("WAV file without audio data")?;
    let pcm: Vec<f32> = match fmt {
        1 => data.chunks_exact(2).map(|b| i16::from_le_bytes([b[0], b[1]]) as f32 / 32768.0).collect(),
        3 => data.chunks_exact(4).map(|b| f32::from_le_bytes([b[0], b[1], b[2], b[3]])).collect(),
        _ => return Err("unsupported WAV encoding (PCM 16-bit or 32-bit float only)".into()),
    };
    Ok((ch.max(1) as usize, rate.max(1), pcm))
}

/// Reports a startup failure and returns the state to idle.
fn fail(app: &AppHandle, id: u64, lang: &str, error: &str, done: &Arc<AtomicBool>) {
    eprintln!("talky: recording {id} failed: {error}");
    let _ = app.emit("talky", Msg::error(error.to_string()));
    done.store(true, Ordering::SeqCst);
    crate::finish(app, Msg::stopped(id, "", lang, None, 0.0, false));
}

struct Live {
    session: talky_core::Session,
    model_id: i32,
    pack: usize,
    lang: String,
    code: String,
}

/// Language switch (web app's `switchTo`): load the other pack, start a new session and replay everything
/// captured so far; the returned events rewrite the live paragraph (`reset`).
fn switch(app: &AppHandle, engine: &Engine, m: &Manifest, live: &mut Live, lang: &str, pcm: &[f32]) -> Result<serde_json::Value, NoSwitch> {
    let failed = |e: String| NoSwitch::Failed(e);
    let pack = m.pack_of_lang(lang).ok_or_else(|| failed(format!("no model pack for language {lang}")))?;
    match require_pack(app, m, pack) {
        Ok(()) => {}
        Err(e) if e.contains("is not installed") => return Err(NoSwitch::NotInstalled(e)),
        Err(e) => return Err(failed(e)),
    }
    let model_id = load_pack(engine, m, pack).map_err(failed)?;
    let code = m.code(pack, lang);
    let mut session = engine.session(model_id, &code, 1).map_err(|e| failed(format!("engine: {e}")))?;
    let mut events: Vec<serde_json::Value> = Vec::new();
    for seg in pcm.chunks(PUSH) {
        let json = session.push_json(seg).to_string();
        if let Ok(v) = serde_json::from_str::<serde_json::Value>(&json) {
            events.extend(v.as_array().cloned().unwrap_or_default());
        }
    }
    live.session = session;
    live.model_id = model_id;
    live.pack = pack;
    live.lang = lang.to_string();
    live.code = code;
    Ok(serde_json::Value::Array(events))
}

#[allow(clippy::too_many_arguments)]
fn run(
    app: &AppHandle,
    id: u64,
    engine: Arc<Engine>,
    model_id: i32,
    pack: usize,
    lang: String,
    auto: bool,
    settings: Settings,
    stop: Arc<AtomicBool>,
    done: Arc<AtomicBool>,
) {
    let m = manifest();
    // ---- open the microphone on this thread (a cpal stream is not Send). TALKY_FAKE_MIC=<wav> is a test
    // hook: it feeds a WAV file at the microphone's pace so the whole pipeline can run headlessly. ----
    let Capture { channels, rate: src_rate, rx, dropped, lost, stream } = match open_capture(&settings.mic) {
        Ok(c) => c,
        Err(e) => {
            fail(app, id, &lang, &e, &done);
            return;
        }
    };
    // TALKY_TEST_PANIC=1 is a test hook: it fails the recorder right after the microphone was opened, to
    // check that the busy state and the microphone are released even then (never active unless set)
    if std::env::var_os("TALKY_TEST_PANIC").is_some() {
        panic!("test panic after the microphone was opened");
    }
    // the music gives way to the recording (Windows, a setting); it plays again once the microphone is
    // released — and whatever ends the recording earlier, the guard's end does the same
    let music = if settings.pause_music { crate::pause_music::pause_playing() } else { None };
    let code = m.code(pack, &lang);
    let mut live = match engine.session(model_id, &code, 1) {
        Ok(s) => Live { session: s, model_id, pack, lang: lang.clone(), code },
        Err(e) => {
            drop(stream);
            let _ = app.emit("talky", Msg::error(format!("engine: {e}")));
            done.store(true, Ordering::SeqCst);
            crate::finish(app, Msg::stopped(id, "", &lang, None, 0.0, false));
            return;
        }
    };
    let mut resampler = match Resampler::new(src_rate as f64, channels as u32) {
        Ok(r) => r,
        Err(e) => {
            drop(stream);
            let _ = app.emit("talky", Msg::error(format!("resampler: {e}")));
            done.store(true, Ordering::SeqCst);
            crate::finish(app, Msg::stopped(id, "", &lang, None, 0.0, false));
            return;
        }
    };
    let mut obuf = vec![0f32; RATE * 2 + 1024];
    let mut gbuf: Vec<f32> = Vec::new();
    let mut pcm: Vec<f32> = Vec::new();
    let mut pushed = 0usize;
    let mut words: Vec<serde_json::Value> = Vec::new();
    // voice commands ("new line", "comma", …) and the live typing of the "live" insertion mode
    // (the user's own phrases and the number style apply even with the commands off)
    let commands = Some(crate::live::Commands::for_lang(&lang, &settings));
    // the commands acted on while speaking (when, which): the final pass hears them again
    let mut applied: Vec<(f64, crate::live::Cmd)> = Vec::new();
    // silence skipping and the time marks of a long session
    let mut gate = if settings.skip_silence { Some(crate::gate::Gate::default()) } else { None };
    let mut marks: Vec<(usize, Vec<serde_json::Value>)> = Vec::new();
    let tz = *app.state::<AppState>().tz_offset.lock().unwrap_or_else(|e| e.into_inner());
    let mut typer = if settings.insert_mode == "live" { Some(crate::live::Live::start()) } else { None };
    let lid = Lid::new(&engine);
    let mut step = 0usize;
    let mut confirmed = !auto;
    let mut last_level = Instant::now();
    let start = Instant::now();
    let mut switched = false;
    let mut device_lost = false;
    let mut missing_pack: Option<String> = None;
    let _ = app.emit("talky", Msg::status("recording", Some(lang), None, None));
    if settings.captions {
        crate::captions::show(&app);
    }

    // ---- capture loop: resample → accumulate → push 0.32 s chunks → emit the engine's events ----
    loop {
        let chunk = if stop.load(Ordering::Relaxed) {
            match rx.try_recv() {
                Ok(c) => Some(c),
                Err(_) => break,
            }
        } else {
            match rx.recv_timeout(Duration::from_millis(40)) {
                Ok(c) => Some(c),
                Err(mpsc::RecvTimeoutError::Timeout) => None,
                Err(mpsc::RecvTimeoutError::Disconnected) => break,
            }
        };
        if let Some(chunk) = chunk {
            let frames = chunk.len() / channels.max(1);
            if frames > 0 {
                let need = resampler.expected(frames);
                if obuf.len() < need {
                    obuf.resize(need, 0.0);
                }
                match resampler.process(&chunk, frames, &mut obuf) {
                    Ok(n) => {
                        if let Some(g) = gate.as_mut() {
                            // 20 ms blocks through the gate: speech and a little around it stay, long pauses go
                            gbuf.extend_from_slice(&obuf[..n]);
                            let whole = gbuf.len() / 320 * 320;
                            for block in gbuf[..whole].chunks_exact(320) {
                                let Some(out) = g.push(block) else { continue };
                                if g.mark_due && settings.time_marks {
                                    g.mark_due = false;
                                    let now = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0) as i64 + tz as i64 * 60;
                                    let mark = mark_words(now, pcm.len());
                                    marks.push((pcm.len(), mark.clone()));
                                    words.extend(mark.iter().cloned());
                                    let _ = app.emit("talky", Msg::events(id, serde_json::json!([{ "type": "commit", "words": mark }]), false, Some(live.lang.clone())));
                                    if let Some(t) = typer.as_mut() {
                                        t.type_new(&words_text(&words)); // the break and the clock are typed at once
                                    }
                                }
                                pcm.extend_from_slice(&out);
                            }
                            gbuf.drain(..whole);
                        } else {
                            pcm.extend_from_slice(&obuf[..n]);
                        }
                    }
                    Err(e) => eprintln!("resampler: {e}"),
                }
            }
            while pcm.len() - pushed >= PUSH {
                let json = live.session.push_json(&pcm[pushed..pushed + PUSH]).to_string();
                pushed += PUSH;
                if let Ok(v) = serde_json::from_str::<serde_json::Value>(&json) {
                    mirror(&mut words, &v, false);
                    let _ = app.emit("talky", Msg::events(id, v, false, Some(live.lang.clone())));
                    run_commands(app, id, &mut words, &commands, &mut applied, &mut typer, &live.lang);
                }
            }
        }
        if last_level.elapsed() >= Duration::from_millis(40) {  // smooth enough for the Flow Bar (25 values per second)
            last_level = Instant::now();
            let lvl = if pcm.len() > 1600 { rms(&pcm[pcm.len() - 1600..]) } else { 0.0 };
            let _ = app.emit("talky", Msg::level(id, lvl));
        }
        if lost.load(Ordering::SeqCst) {
            device_lost = true;
            break;
        }
        if auto && step < LID_AT.len() {
            let (sec, min_p) = LID_AT[step];
            if pcm.len() >= sec * RATE {
                if let Verdict::Sure(l, p) = lid.verdict(&engine, &pcm[..sec * RATE], sec, min_p) {
                    step += 1;
                    if m.pack_of_lang(&l).is_none() {
                        let _ = app.emit("talky", Msg::status("unmodelled", Some(l), Some(p), Some(live.lang.clone())));
                    } else if l == live.lang {
                        confirmed = true;
                        let _ = app.emit("talky", Msg::status("detected", Some(l), Some(p), None));
                    } else if !confirmed || p >= 0.8 {
                        confirmed = true;
                        let _ = app.emit("talky", Msg::status("switching", Some(l.clone()), Some(p), None));
                        match switch(app, &engine, m, &mut live, &l, &pcm) {
                            Ok(events) => {
                                mirror(&mut words, &events, true);
                                pushed = pcm.len();
                                switched = true;
                                let _ = app.emit("talky", Msg::events(id, events, true, Some(live.lang.clone())));
                            }
                            Err(NoSwitch::NotInstalled(_)) => {
                                // no download behind the user's back: keep the language, offer the model afterwards
                                pushed = pcm.len();
                                missing_pack = m.pack_of_lang(&l).map(|p| m.models[p].file.clone());
                                let _ = app.emit("talky", Msg::status("noinstall", Some(l.clone()), Some(p), Some(live.lang.clone())));
                            }
                            Err(NoSwitch::Failed(e)) => {
                                pushed = pcm.len();
                                let _ = app.emit("talky", Msg::error(e));
                            }
                        }
                        let _ = app.emit("talky", Msg::status("recording", Some(live.lang.clone()), None, None));
                    }
                } else {
                    // enough speech but no sure verdict (or an engine error): move to the next threshold
                    step += 1;
                }
            }
        }
    }
    // ---- stop: release the microphone first, then finish ----
    drop(stream);
    drop(music); // the recording is over: the music may play again
    if device_lost {
        let _ = app.emit("talky", Msg::error("the microphone was disconnected; the recording was stopped".into()));
    }
    if let Some(file) = missing_pack {
        let _ = app.emit("talky", Msg::need_model(&file));
    }
    let elapsed = start.elapsed().as_secs_f64();
    let drops = dropped.load(Ordering::Relaxed);
    if drops > 0 {
        eprintln!("{drops} capture chunks were dropped");
    }
    if let Ok(n) = resampler.flush(&mut obuf) {
        if gate.is_some() {
            gbuf.extend_from_slice(&obuf[..n]);
            pcm.extend_from_slice(&gbuf);
            gbuf.clear();
        } else {
            pcm.extend_from_slice(&obuf[..n]);
        }
    }
    let mut fin: Vec<serde_json::Value> = Vec::new();
    let mut tail = pushed;
    while pcm.len() - tail >= PUSH {
        let json = live.session.push_json(&pcm[tail..tail + PUSH]).to_string();
        tail += PUSH;
        if let Ok(v) = serde_json::from_str::<serde_json::Value>(&json) {
            fin.extend(v.as_array().cloned().unwrap_or_default());
        }
    }
    if pcm.len() > tail {
        let json = live.session.push_json(&pcm[tail..]).to_string();
        if let Ok(v) = serde_json::from_str::<serde_json::Value>(&json) {
            fin.extend(v.as_array().cloned().unwrap_or_default());
        }
    }
    let f = live.session.finish_json().to_string();
    if let Ok(v) = serde_json::from_str::<serde_json::Value>(&f) {
        fin.extend(v.as_array().cloned().unwrap_or_default());
    }
    // ---- final language check (auto): a sure verdict switches, otherwise the likeliest language moves ----
    if auto && !confirmed && !pcm.is_empty() {
        let sp = speech_only(&pcm);
        let sec = sp.len() / RATE;
        if (1..=30).contains(&sec) {
            let target = match lid.verdict(&engine, &pcm, sec, 0.6) {
                Verdict::Sure(l, _) => Some(l),
                _ => lid.likeliest(&engine, &sp).filter(|(l, p)| *p >= LID_MOVE && *l != live.lang).map(|(l, _)| l),
            };
            if let Some(l) = target.filter(|l| *l != live.lang) {
                match switch(app, &engine, m, &mut live, &l, &pcm) {
                    Ok(events) => fin = events.as_array().cloned().unwrap_or_default(),
                    Err(NoSwitch::NotInstalled(_)) => {
                        if let Some(file) = m.pack_of_lang(&l).map(|p| m.models[p].file.clone()) {
                            let _ = app.emit("talky", Msg::need_model(&file));
                        }
                    }
                    Err(NoSwitch::Failed(e)) => {
                        let _ = app.emit("talky", Msg::error(e));
                    }
                }
            }
        }
    }
    // ---- optional final pass (beam 4): the full-context decode replaces the live text ----
    if settings.final_pass && !pcm.is_empty() {
        let _ = app.emit("talky", Msg::status("finalizing", Some(live.lang.clone()), None, None));
        let app_p = app.clone();
        match engine.transcribe_file(live.model_id, &live.code, 4, &pcm, move |p| {
            let _ = app_p.emit("talky", Msg::progress("final", (p * 100.0) as u64, 100));
        }) {
            Ok(ws) => fin = vec![serde_json::json!({ "type": "replace", "words": word_values(&ws) })],
            Err(e) => {
                let _ = app.emit("talky", Msg::error(format!("final pass: {e}")));
            }
        }
    }
    // the paragraph as the UI will have it after the final events
    let mut final_words = words.clone();
    mirror(&mut final_words, &serde_json::Value::Array(fin.clone()), false);
    if !marks.is_empty() && fin.iter().any(|e| e["type"] == "replace") {
        // the final pass rewrote the paragraph: the time marks go back in front of the words spoken then
        let mut with_marks = Vec::with_capacity(final_words.len() + marks.len() * 3);
        let mut mi = 0;
        for w in final_words.iter() {
            while mi < marks.len() && (w["start"].as_f64().unwrap_or(0.0) * RATE as f64) as usize >= marks[mi].0 {
                with_marks.extend(marks[mi].1.iter().cloned());
                mi += 1;
            }
            with_marks.push(w.clone());
        }
        while mi < marks.len() {
            with_marks.extend(marks[mi].1.iter().cloned());
            mi += 1;
        }
        final_words = with_marks;
    }
    // the final pass hears the spoken commands and phrases again: their phrases go, their marks stay (no
    // second action), numbers are written the chosen way
    let cmds_after = commands.as_ref().map(|c| c.apply_all(&settings.numbers, &applied, &mut final_words)).unwrap_or_default();
    crate::live::capitalize(&live.lang, &mut final_words);
    if !cmds_after.is_empty() || fin.iter().any(|e| e["type"] == "replace") {
        fin = vec![serde_json::json!({ "type": "replace", "words": final_words })];
    }
    // the "live" typing follows the corrected text into the user's app; if it could not type, the text is
    // inserted another way once
    if let Some(t) = typer.as_mut() {
        if t.failed() {
            let text = words_text(&final_words);
            let (result, used) = crate::text::insert(&text, settings.smart_insert, "live");
            if used != "none" && used != "type" {
                let _ = app.emit("talky", Msg::insert_fallback(used, "live"));
            }
            if let Err(e) = result {
                let _ = app.emit("talky", Msg::error(e));
            }
        } else {
            t.type_new(&words_text(&final_words));
            t.wait(); // every key is typed before the recording is over and the window may return
        }
    }
    let _ = app.emit("talky", Msg::events(id, serde_json::Value::Array(fin), false, Some(live.lang.clone())));
    let text = words_text(&final_words);
    let wav: Option<PathBuf> = if settings.keeps_audio(pcm.len() as f64 / RATE as f64) && !pcm.is_empty() {
        match write_wav(&crate::state::recordings_dir_of(&settings), &pcm) {
            Ok(p) => Some(p),
            Err(e) => {
                let _ = app.emit("talky", Msg::error(e));
                None
            }
        }
    } else {
        None
    };
    let lang = live.lang.clone();
    done.store(true, Ordering::SeqCst);
    crate::finish(app, Msg::stopped(id, &text, &lang, wav.as_ref(), elapsed, drops > 0 || switched));
    eprintln!("recording {id}: {:.1}s audio, {} words, lang {lang}: {}", pcm.len() as f64 / RATE as f64, final_words.len(), text.chars().take(100).collect::<String>());
}

/// The words of a time mark: a paragraph break, the clock, a line break.
fn mark_words(unix: i64, pos: usize) -> Vec<serde_json::Value> {
    let secs = unix.rem_euclid(86_400);
    let (h, m) = (secs / 3600, (secs % 3600) / 60);
    let t = pos as f64 / RATE as f64;
    let w = |text: &str| serde_json::json!({ "text": text, "start": t, "end": t, "join": true });
    vec![w("\n\n"), w(&format!("[{h:02}:{m:02}]")), w("\n"), serde_json::json!({ "text": "", "start": t, "end": t })]
}

/// Writes the recording as a 16 kHz mono WAV in the recordings directory.
pub fn write_wav(dir: &std::path::Path, pcm: &[f32]) -> Result<PathBuf, String> {
    fs::create_dir_all(&dir).map_err(|e| format!("cannot create the recordings directory: {e}"))?;
    let ts = SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_millis()).unwrap_or(0);
    let path = dir.join(format!("{ts}.wav"));
    talky_core::audio::wav_write_16k_mono(&path, pcm).map_err(|e| format!("cannot save the recording: {e}"))?;
    Ok(path)
}

/// Decodes a WAV file (PCM 16-bit / 32-bit float, any rate and channel count) to 16 kHz mono f32.
pub fn decode_wav(bytes: &[u8]) -> Result<Vec<f32>, String> {
    if bytes.len() < 12 || &bytes[..4] != b"RIFF" || &bytes[8..12] != b"WAVE" {
        return Err("unsupported file: Talky reads WAV files (convert other formats to WAV first)".into());
    }
    let mut pos = 12usize;
    let (mut fmt, mut ch, mut rate) = (0u16, 0u16, 0u32);
    let mut data: Option<&[u8]> = None;
    while pos + 8 <= bytes.len() {
        let id = &bytes[pos..pos + 4];
        let len = u32::from_le_bytes([bytes[pos + 4], bytes[pos + 5], bytes[pos + 6], bytes[pos + 7]]) as usize;
        let body = bytes.get(pos + 8..pos + 8 + len).ok_or("truncated WAV file")?;
        match id {
            b"fmt " if len >= 16 => {
                fmt = u16::from_le_bytes([body[0], body[1]]);
                ch = u16::from_le_bytes([body[2], body[3]]);
                rate = u32::from_le_bytes([body[4], body[5], body[6], body[7]]);
            }
            b"data" => data = Some(body),
            _ => {}
        }
        pos += 8 + len + (len & 1);
    }
    let data = data.ok_or("WAV file without audio data")?;
    let frames = match fmt {
        1 => data.len() / 2 / ch.max(1) as usize,
        3 => data.len() / 4 / ch.max(1) as usize,
        _ => return Err("unsupported WAV encoding (PCM 16-bit or 32-bit float only)".into()),
    };
    let input: Vec<f32> = match fmt {
        1 => data.chunks_exact(2).map(|b| i16::from_le_bytes([b[0], b[1]]) as f32 / 32768.0).collect(),
        _ => data.chunks_exact(4).map(|b| f32::from_le_bytes([b[0], b[1], b[2], b[3]])).collect(),
    };
    let mut out = vec![0f32; frames * RATE / rate.max(1) as usize + RATE * 2 + 1024];
    let n = talky_core::audio::resample_16k(&input, frames, ch.max(1) as u32, rate as f64, &mut out).map_err(|e| e.to_string())?;
    out.truncate(n);
    Ok(out)
}

/// Transcribes a whole WAV file on a background thread; results arrive as `file-done` / `error` messages.
pub fn transcribe_path(app: AppHandle, path: PathBuf, keep: bool) -> Result<(), String> {
    let bytes = fs::read(&path).map_err(|e| format!("{}: {e}", path.display()))?;
    // WAV files take the fast reader; MP3, M4A, OGG, MP4 and the rest are decoded
    let pcm = match decode_wav(&bytes) {
        Ok(p) => p,
        Err(e) if crate::decode::kind_of(&path) == "wav" => return Err(e),
        Err(_) => crate::decode::decode_all(&path, &mut |_| {})?,
    };
    std::thread::Builder::new()
        .name("talky-file".into())
        .spawn(move || {
            let state = app.state::<AppState>();
            let settings = state.settings.get();
            let m = manifest();
            let engine = match engine_of(&app) {
                Ok(e) => e,
                Err(e) => {
                    let _ = app.emit("talky", Msg::error(e));
                    return;
                }
            };
            let _ = engine.set_threads(if settings.threads > 0 { settings.threads } else { auto_threads() });
            let sp = speech_only(&pcm);
            let probe = &sp[..sp.len().min(30 * RATE)];
            let langs = engine.lid_languages();
            let names: Vec<&str> = langs.iter().map(|s| s.as_str()).collect();
            let mut lang = settings.lang.clone();
            if settings.is_auto() {
                lang = match engine.lid_detect_sure(probe, &names, 0.6) {
                    Ok(Some((l, _))) => l,
                    _ => match engine.lid_detect(probe, &names) {
                        Ok(Some((l, _))) if m.pack_of_lang(&l).is_some() => l,
                        _ => settings.start_lang(m),
                    },
                };
            }
            let pack = match m.pack_of_lang(&lang) {
                Some(p) => p,
                None => {
                    let _ = app.emit("talky", Msg::error(format!("no model pack for language {lang}")));
                    return;
                }
            };
            if let Err(e) = require_pack(&app, m, pack) {
                let _ = app.emit("talky", Msg::error(e));
                return;
            }
            let model_id = match load_pack(&engine, m, pack) {
                Ok(id) => id,
                Err(e) => {
                    let _ = app.emit("talky", Msg::error(e));
                    return;
                }
            };
            let code = m.code(pack, &lang);
            let dur = pcm.len() as f64 / RATE as f64;
            let app_p = app.clone();
            // a recording of the Voices view is not copied again: it is already in the folder
            let inside = crate::recordings::inside(&crate::state::recordings_dir_of(&settings), &path.display().to_string()).is_some();
            let wav = if !inside && keep && settings.keeps_audio(pcm.len() as f64 / RATE as f64) { write_wav(&crate::state::recordings_dir_of(&settings), &pcm).ok() } else { None };
            match engine.transcribe_file(model_id, &code, if settings.final_pass { 4 } else { 1 }, &pcm, move |p| {
                let _ = app_p.emit("talky", Msg::progress("file", (p * 100.0) as u64, 100));
            }) {
                Ok(ws) => {
                    let words = word_values(&ws);
                    let text = words_text(&words);
                    let key = crate::library::normalise_path(&path.display().to_string());
                    if wav.is_some() || crate::recordings::inside(&crate::state::recordings_dir_of(&state.settings.get()), &key).is_some() {
                        state.library.set_text(&key, &text);
                    }
                    let _ = app.emit("talky", Msg::file_done(words, text, lang, wav, dur, path.display().to_string()));
                }
                Err(e) => {
                    let _ = app.emit("talky", Msg::error(format!("engine: {e}")));
                }
            }
        })
        .map_err(|e| format!("cannot start the file thread: {e}"))?;
    Ok(())
}
