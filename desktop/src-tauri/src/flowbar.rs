//! The Flow Bar: the supplied Python/Qt recording bar (`desktop/flowbar`, a separate process) that shows the
//! recording state at the bottom of the screen while Talky's window is hidden or in the background.
//!
//! The bar is started once, when the app starts, and is driven over its standard input with one JSON object
//! per line (`{"cmd": "state" | "level" | "quit", ...}`). It never takes the keyboard focus (the transcript
//! goes to whatever window the user is typing in) and makes no network request of its own. Every `talky`
//! message the backend sends to the window is also translated for the bar here, so the recording code does
//! not know about it. Without the bar (not built, or it failed) the app simply runs without it.
use crate::state::{AppState, Msg};
use serde_json::{json, Value};
use std::fs;
use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::atomic::{AtomicU32, Ordering};
use std::sync::Mutex;
use std::time::{Duration, Instant};
use tauri::{AppHandle, Listener, Manager};

/// The least time between two level updates sent to the bar (it animates at 50 fps and smooths the value).
const LEVEL_EVERY: Duration = Duration::from_millis(40);
/// Restarts of a bar that died on its own; after that the app stops trying.
const MAX_STARTS: u32 = 3;
const EXE: &str = if cfg!(windows) { "talky-flowbar.exe" } else { "talky-flowbar" };

/// (key, Persian, English, Russian)
const TEXT: &[(&str, &str, &str, &str)] = &[
    ("listening", "در حال شنیدن…", "Listening…", "Слушаю…"),
    ("writing", "در حال نوشتن متن…", "Writing the text…", "Записываю текст…"),
    ("wait", "چند لحظه صبر کنید", "One moment…", "Один момент…"),
    ("inserted", "متن درج شد", "Text inserted", "Текст вставлен"),
    ("ready", "متن آماده شد", "Text ready", "Текст готов"),
    ("nothing", "چیزی شنیده نشد", "Nothing was heard", "Ничего не услышано"),
    ("preparing", "در حال آماده‌سازی…", "Getting ready…", "Подготовка…"),
    ("detected", "زبان: {lang} ({p}٪)", "Language: {lang} ({p}%)", "Язык: {lang} ({p}%)"),
    ("switching", "تعویض به {lang}…", "Switching to {lang}…", "Переключение на {lang}…"),
    ("unmodelled", "زبان {lang} مدل ندارد؛ ادامه با {other}", "{lang} has no model; staying on {other}", "Нет модели для {lang}; продолжаю на {other}"),
    ("no_model", "مدل این زبان نصب نیست", "This language model is not installed", "Модель этого языка не установлена"),
    ("noinstall", "مدل زبان {lang} نصب نیست؛ ادامه با {other}", "The {lang} model is not installed; staying on {other}", "Модель {lang} не установлена; продолжаю на {other}"),
    ("no_model_sub", "از پنجرهٔ «مدل‌ها» دانلود کنید", "Download it from the Models window", "Скачайте её в окне «Модели»"),
    ("error", "خطا", "Error", "Ошибка"),
    ("percent", "{p}٪", "{p}%", "{p}%"),
];

pub struct FlowBar {
    child: Mutex<Option<Child>>,
    stdin: Mutex<Option<ChildStdin>>,
    /// the (state, title, subtitle) the bar shows now
    shown: Mutex<[String; 3]>,
    last_level: Mutex<Instant>,
    starts: AtomicU32,
}

fn text(ui: &str, key: &str) -> &'static str {
    let col = match ui {
        "en" => 2,
        "ru" => 3,
        _ => 1,
    };
    TEXT.iter().find(|r| r.0 == key).map(|r| match col {
        2 => r.2,
        3 => r.3,
        _ => r.1,
    }).unwrap_or("")
}

/// `key` with `{name}` placeholders replaced; numbers use Persian digits in the Persian interface.
fn tr(ui: &str, key: &str, args: &[(&str, String)]) -> String {
    let mut s = text(ui, key).to_string();
    for (name, value) in args {
        let value = if ui == "fa" { fa_digits(value) } else { value.clone() };
        s = s.replace(&format!("{{{name}}}"), &value);
    }
    s
}

fn fa_digits(s: &str) -> String {
    s.chars().map(|c| if c.is_ascii_digit() { char::from_u32(0x06F0 + c as u32 - '0' as u32).unwrap_or(c) } else { c }).collect()
}

fn word_count(text: &str) -> usize {
    text.split_whitespace().count()
}

/// "12 words" in the interface language (Russian needs the right plural form).
fn words(ui: &str, n: usize) -> String {
    match ui {
        "en" => format!("{n} words"),
        "ru" => {
            let form = if n % 10 == 1 && n % 100 != 11 {
                "слово"
            } else if (2..=4).contains(&(n % 10)) && !(12..=14).contains(&(n % 100)) {
                "слова"
            } else {
                "слов"
            };
            format!("{n} {form}")
        }
        _ => format!("{} کلمه", fa_digits(&n.to_string())),
    }
}

/// Where the bar comes from.
enum Source {
    /// a ready program: `TALKY_FLOWBAR`, a development build, or the result of an earlier unpacking
    Program(PathBuf),
    /// the archive bundled with the installer, unpacked once into the app's data directory
    Archive(PathBuf),
}

const ARCHIVE: &str = "talky-flowbar.tar.gz";

fn exe_in(dir: &Path) -> Option<PathBuf> {
    let p = dir.join(EXE);
    p.is_file().then_some(p)
}

/// Where the bar is: the unpacked copy in the data directory, the `TALKY_FLOWBAR` variable (a launcher
/// script or the program itself), the archive or program next to the app's own program, the packaged
/// resources, or — in a development checkout — the PyInstaller output.
fn locate(app: &AppHandle) -> Option<Source> {
    if let Some(p) = std::env::var_os("TALKY_FLOWBAR").map(PathBuf::from).filter(|p| p.is_file()) {
        return Some(Source::Program(p));
    }
    if let Some(p) = unpacked_program(&crate::state::data_dir()) {
        return Some(Source::Program(p));
    }
    let candidates = |dir: &Path| {
        exe_in(&dir.join("flowbar"))
            .or_else(|| exe_in(dir))
            .map(Source::Program)
            .or_else(|| dir.join("flowbar").join(ARCHIVE).is_file().then(|| Source::Archive(dir.join("flowbar").join(ARCHIVE))))
    };
    if let Ok(dir) = app.path().resource_dir() {
        if let Some(src) = candidates(&dir) {
            return Some(src);
        }
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            if let Some(src) = candidates(dir) {
                return Some(src);
            }
        }
    }
    #[cfg(debug_assertions)]
    if let Some(p) = exe_in(Path::new(env!("CARGO_MANIFEST_DIR")).join("../flowbar/dist/talky-flowbar").as_path()) {
        return Some(Source::Program(p));
    }
    None
}

/// The program of the unpacking that belongs to the bundled archive, if it was unpacked already.
fn unpacked_program(root: &Path) -> Option<PathBuf> {
    let dir = root.join("flowbar");
    let stamp = fs::read_to_string(dir.join("current")).ok()?;
    exe_in(&dir.join(stamp.trim()))
}

/// Unpacks the bundled archive into the app's data directory: `<data>/flowbar/<archive stamp>/`. The stamp
/// (size and modification time of the archive) changes with every new app version, so a new version is
/// unpacked once and the previous one is removed. Returns the program.
fn unpack(archive: &Path) -> Option<PathBuf> {
    use flate2::read::GzDecoder;
    let root = crate::state::data_dir().join("flowbar");
    if let Some(p) = unpacked_program(&crate::state::data_dir()) {
        return Some(p);
    }
    let meta = fs::metadata(archive).ok()?;
    let stamp = format!("{}-{}", meta.len(), meta.modified().ok().and_then(|m| m.duration_since(std::time::UNIX_EPOCH).ok()).map(|d| d.as_secs()).unwrap_or(0));
    let dest = root.join(&stamp);
    let tmp = root.join(format!("{stamp}.tmp-{}", std::process::id()));
    let _ = fs::remove_dir_all(&tmp);
    fs::create_dir_all(&tmp).ok()?;
    let file = fs::File::open(archive).ok()?;
    if let Err(e) = tar::Archive::new(GzDecoder::new(file)).unpack(&tmp) {
        eprintln!("talky: cannot unpack the flow bar: {e}");
        let _ = fs::remove_dir_all(&tmp);
        return None;
    }
    let unpacked = tmp.join("talky-flowbar");
    let Some(program) = exe_in(&unpacked) else {
        eprintln!("talky: the flow bar archive has no program");
        let _ = fs::remove_dir_all(&tmp);
        return None;
    };
    let _ = fs::remove_dir_all(&dest);
    if fs::rename(&unpacked, &dest).is_err() {
        let _ = fs::remove_dir_all(&tmp);
        return None;
    }
    let _ = fs::remove_dir_all(&tmp);
    let program = dest.join(EXE);
    if fs::write(root.join("current"), &stamp).is_err() {
        eprintln!("talky: cannot remember the unpacked flow bar");
    }
    // previous versions
    if let Ok(entries) = fs::read_dir(&root) {
        for entry in entries.flatten() {
            let name = entry.file_name().to_string_lossy().to_string();
            if name != stamp && name != "current" && entry.path().is_dir() {
                let _ = fs::remove_dir_all(entry.path());
            }
        }
    }
    eprintln!("talky: flow bar unpacked ({})", dest.display());
    Some(program)
}

impl FlowBar {
    fn new() -> FlowBar {
        FlowBar {
            child: Mutex::new(None),
            stdin: Mutex::new(None),
            shown: Mutex::new((["", "", ""]).map(String::from)),
            last_level: Mutex::new(Instant::now()),
            starts: AtomicU32::new(0),
        }
    }

    pub fn alive(&self) -> bool {
        let mut guard = self.child.lock().unwrap_or_else(|e| e.into_inner());
        match guard.as_mut() {
            Some(child) => match child.try_wait() {
                Ok(Some(status)) => {
                    eprintln!("talky: flow bar ended with {status}");
                    *guard = None;
                    *self.stdin.lock().unwrap_or_else(|e| e.into_inner()) = None;
                    false
                }
                _ => true,
            },
            None => false,
        }
    }

    /// Starts the bar process when it is not running. Failures are reported on stderr and are never fatal.
    fn launch(&self, app: &AppHandle) -> bool {
        if self.alive() {
            return true;
        }
        if self.starts.fetch_add(1, Ordering::Relaxed) >= MAX_STARTS {
            return false;
        }
        let Some(bin) = locate(app).and_then(|src| match src {
            Source::Program(p) => Some(p),
            Source::Archive(a) => unpack(&a),
        }) else {
            eprintln!("talky: flow bar not found; running without it");
            return false;
        };
        let mut command = Command::new(&bin);
        command
            .current_dir(bin.parent().unwrap_or(Path::new(".")))
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            const CREATE_NO_WINDOW: u32 = 0x0800_0000;
            command.creation_flags(CREATE_NO_WINDOW);
        }
        let mut child = match command.spawn() {
            Ok(c) => c,
            Err(e) => {
                eprintln!("talky: cannot start the flow bar ({}): {e}", bin.display());
                return false;
            }
        };
        eprintln!("talky: flow bar started ({})", bin.display());
        // the bar's own messages (ready, exit, Qt warnings) go to the app's stderr log
        if let Some(stdout) = child.stdout.take() {
            let _ = std::thread::Builder::new().name("talky-flowbar-out".into()).spawn(move || {
                for line in BufReader::new(stdout).lines().map_while(Result::ok) {
                    eprintln!("talky: flow bar: {line}");
                }
            });
        }
        if let Some(stderr) = child.stderr.take() {
            let _ = std::thread::Builder::new().name("talky-flowbar-err".into()).spawn(move || {
                for line in BufReader::new(stderr).lines().map_while(Result::ok) {
                    eprintln!("talky: flow bar: {line}");
                }
            });
        }
        *self.stdin.lock().unwrap_or_else(|e| e.into_inner()) = child.stdin.take();
        *self.child.lock().unwrap_or_else(|e| e.into_inner()) = Some(child);
        *self.shown.lock().unwrap_or_else(|e| e.into_inner()) = ["", "", ""].map(String::from);
        true
    }

    fn send(&self, value: &Value) -> bool {
        let mut guard = self.stdin.lock().unwrap_or_else(|e| e.into_inner());
        let Some(writer) = guard.as_mut() else { return false };
        let line = format!("{value}\n");
        let ok = writer.write_all(line.as_bytes()).and_then(|_| writer.flush()).is_ok();
        if !ok {
            eprintln!("talky: flow bar stopped listening");
            *guard = None; // the process is gone or stuck: the next recording start tries a fresh one
        }
        ok
    }

    /// Shows `state` (recording | busy | done | info | warning | error); `sticky` keeps a state of unknown
    /// length up until the next state replaces it.
    fn state(&self, state: &str, title: &str, subtitle: &str, sticky: bool) {
        let mut line = json!({ "cmd": "state", "state": state, "title": title, "subtitle": subtitle });
        if sticky {
            line["sticky"] = Value::Bool(true);
        }
        *self.shown.lock().unwrap_or_else(|e| e.into_inner()) = [state, title, subtitle].map(String::from);
        self.send(&line);
    }

    /// Changes only the subtitle of the state the bar shows now (e.g. the detected language).
    fn subtitle(&self, subtitle: &str) {
        let shown = self.shown.lock().unwrap_or_else(|e| e.into_inner());
        if shown[0].is_empty() || shown[0] == "hidden" {
            return;
        }
        let line = json!({ "cmd": "state", "state": shown[0], "title": shown[1], "subtitle": subtitle });
        drop(shown);
        self.send(&line);
    }

    fn level(&self, level: f32) {
        let mut last = self.last_level.lock().unwrap_or_else(|e| e.into_inner());
        if last.elapsed() < LEVEL_EVERY {
            return;
        }
        *last = Instant::now();
        drop(last);
        self.send(&json!({ "cmd": "level", "v": level.clamp(0.0, 1.0) }));
    }
}

/// Starts the bar and makes every `talky` message reach it. Call once, during setup.
pub fn start(app: &AppHandle) {
    let bar = FlowBar::new();
    app.manage(bar);
    {
        // unpacking the bundled archive takes a moment on the first start: never delay the app for it
        let handle = app.clone();
        let _ = std::thread::Builder::new().name("talky-flowbar-start".into()).spawn(move || handle.state::<FlowBar>().launch(&handle));
    }
    let handle = app.clone();
    app.listen("talky", move |event| {
        let bar = handle.state::<FlowBar>();
        if let Ok(msg) = serde_json::from_str::<Msg>(event.payload()) {
            on_msg(&handle, &bar, &msg);
        }
    });
}

/// Lets the bar leave when the app exits (closing its input is the fallback for an app that dies abruptly).
pub fn shutdown(app: &AppHandle) {
    let Some(bar) = app.try_state::<FlowBar>() else { return };
    bar.send(&json!({ "cmd": "quit" }));
    *bar.stdin.lock().unwrap_or_else(|e| e.into_inner()) = None; // closes the pipe: EOF for the bar
    let mut child = bar.child.lock().unwrap_or_else(|e| e.into_inner());
    if let Some(child) = child.as_mut() {
        let until = Instant::now() + Duration::from_millis(1500);
        while Instant::now() < until {
            match child.try_wait() {
                Ok(Some(_)) => break,
                _ => std::thread::sleep(Duration::from_millis(20)),
            }
        }
        if !matches!(child.try_wait(), Ok(Some(_))) {
            let _ = child.kill();
            let _ = child.wait();
        }
    }
}

/// Translates one backend message for the bar.
fn on_msg(app: &AppHandle, bar: &FlowBar, m: &Msg) {
    if !app.state::<AppState>().settings.get().flow_bar {
        return;
    }
    if m.kind == "recording-state" && m.recording == Some(true) && !bar.alive() {
        bar.launch(app);
    }
    let s = app.state::<AppState>().settings.get();
    let ui = s.ui.as_str();
    let lang_name = |code: &str| crate::manifest::manifest().lang_name(code);
    match m.kind.as_str() {
        "recording-state" if m.recording == Some(true) => {
            let sub = if s.is_auto() { String::new() } else { lang_name(&s.lang) };
            bar.state("recording", text(ui, "listening"), &sub, false);
        }
        "loading" => bar.state("info", text(ui, "preparing"), "", true),
        // sent when the microphone is open and again after a language switch: keep listening, name the language
        // when the user fixed it (auto-detection names the language once it is sure, under "detected")
        "recording" => {
            let sub = if s.is_auto() { String::new() } else { lang_name(m.lang.as_deref().unwrap_or(&s.lang)) };
            bar.state("recording", text(ui, "listening"), &sub, false);
        }
        "detected" => {
            let (lang, p) = (m.lang.as_deref().unwrap_or(""), m.p.unwrap_or(0.0));
            bar.subtitle(&tr(ui, "detected", &[("lang", lang_name(lang)), ("p", format!("{}", (p * 100.0).round() as u32))]));
        }
        "switching" => bar.subtitle(&tr(ui, "switching", &[("lang", lang_name(m.lang.as_deref().unwrap_or("")))])),
        "unmodelled" => bar.subtitle(&tr(ui, "unmodelled", &[("lang", lang_name(m.lang.as_deref().unwrap_or(""))), ("other", lang_name(m.other.as_deref().unwrap_or("")))])),
        "noinstall" => bar.subtitle(&tr(ui, "noinstall", &[("lang", lang_name(m.lang.as_deref().unwrap_or(""))), ("other", lang_name(m.other.as_deref().unwrap_or("")))])),
        "finalizing" => bar.state("busy", text(ui, "writing"), text(ui, "wait"), false),
        "progress" if m.file.as_deref() == Some("final") => bar.subtitle(&tr(ui, "percent", &[("p", m.bytes.map(|b| b.to_string()).unwrap_or_default())])),
        "level" => {
            if let Some(level) = m.level {
                bar.level(level);
            }
        }
        "stopped" => {
            let words_n = word_count(m.text.as_deref().unwrap_or(""));
            let line = json!({ "cmd": "state", "state": "done", "title": if words_n == 0 { text(ui, "nothing").to_string() } else if s.auto_insert { text(ui, "inserted").to_string() } else { text(ui, "ready").to_string() }, "subtitle": words(ui, words_n) });
            *bar.shown.lock().unwrap_or_else(|e| e.into_inner()) = ["done", "", ""].map(String::from);
            bar.send(&line);
        }
        "need-model" => bar.state("warning", text(ui, "no_model"), text(ui, "no_model_sub"), false),
        // the recording that could not start for a missing model is already explained by "need-model"
        "error" if m.text.as_deref().unwrap_or("").contains("is not installed") => {}
        "error" => bar.state("error", text(ui, "error"), m.text.as_deref().unwrap_or(""), false),
        _ => {}
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn words_follow_the_language() {
        assert_eq!(words("en", 12), "12 words");
        assert_eq!(words("fa", 12), "۱۲ کلمه");
        assert_eq!(words("ru", 1), "1 слово");
        assert_eq!(words("ru", 3), "3 слова");
        assert_eq!(words("ru", 11), "11 слов");
        assert_eq!(words("ru", 21), "21 слово");
    }

    #[test]
    fn placeholders_are_filled_and_localised() {
        assert_eq!(tr("fa", "detected", &[("lang", "فارسی".into()), ("p", "97".into())]), "زبان: فارسی (۹۷٪)");
        assert_eq!(tr("en", "switching", &[("lang", "Français".into())]), "Switching to Français…");
        assert!(tr("ru", "unmodelled", &[("lang", "x".into()), ("other", "y".into())]).contains("x"));
    }

    #[test]
    fn word_count_ignores_layout_characters() {
        assert_eq!(word_count("one two\nthree"), 3);
        assert_eq!(word_count(""), 0);
    }
}
