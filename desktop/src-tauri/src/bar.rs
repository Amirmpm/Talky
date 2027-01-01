//! The Flow Bar: the recording bar at the bottom of the screen while Talky's window is hidden or in the
//! background — the design of the supplied `flow.py`, rebuilt as a page of the app itself (`ui/bar.html`).
//!
//! The bar is a second window of the app: transparent, without decorations, always on top, absent from the
//! taskbar, not focusable and transparent to the mouse, so the keyboard focus and the clicks stay with the
//! application the user is working in. It is created when the first recording starts and driven with
//! `talky-bar` events (`{"cmd": "state" | "level", ...}`). Every `talky` message the backend sends to the
//! main window is also translated for the bar here, so the recording code does not know about it.
use crate::state::{AppState, Msg};
use serde_json::{json, Value};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::Mutex;
use std::time::{Duration, Instant};
use tauri::{AppHandle, Emitter, Listener, Manager, PhysicalPosition, PhysicalSize, WebviewUrl, WebviewWindow, WebviewWindowBuilder};

const LABEL: &str = "bar";
/// flow.py's geometry: the 388×58 pill plus a 26 px margin for its glow
const WIDTH: f64 = 440.0;
const HEIGHT: f64 = 110.0;
/// The least time between two level updates sent to the bar (it animates at 50 fps and smooths the value).
const LEVEL_EVERY: Duration = Duration::from_millis(40);
/// The fade-out of the page; the window is hidden once it has finished.
const FADE_OUT: Duration = Duration::from_millis(260);

/// How long a state of a known length stays up before the bar fades (flow.py's linger).
fn linger(state: &str) -> Option<Duration> {
    Some(Duration::from_secs_f64(match state {
        "done" => 1.35,
        "info" => 3.5,
        "warning" => 4.0,
        "error" => 4.5,
        _ => return None,
    }))
}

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

pub struct Bar {
    window: Mutex<Option<WebviewWindow>>,
    /// the (state, title, subtitle) the bar shows now
    shown: Mutex<[String; 3]>,
    last_level: Mutex<Instant>,
    /// counts states; a linger timer only hides the bar if no newer state arrived
    gen: AtomicU64,
}

impl Bar {
    fn new() -> Self {
        Bar { window: Mutex::new(None), shown: Mutex::new(["", "", ""].map(String::from)), last_level: Mutex::new(Instant::now() - LEVEL_EVERY), gen: AtomicU64::new(0) }
    }

    fn alive(&self) -> bool {
        self.window.lock().unwrap_or_else(|e| e.into_inner()).is_some()
    }

    /// Opens the bar window (once). It stays hidden until the first state arrives.
    fn ensure(&self, app: &AppHandle) -> Option<WebviewWindow> {
        if let Some(w) = self.window.lock().unwrap_or_else(|e| e.into_inner()).clone() {
            return Some(w);
        }
        let built = WebviewWindowBuilder::new(app, LABEL, WebviewUrl::App("bar.html".into()))
            .title("talky-bar")
            .inner_size(WIDTH, HEIGHT)
            .resizable(false)
            .decorations(false)
            .transparent(true)
            .shadow(false)
            .always_on_top(true)
            .skip_taskbar(true)
            .focused(false)
            .visible(false)
            .additional_browser_args(crate::BROWSER_ARGS)
            .build();
        match built {
            Ok(w) => {
                let _ = w.set_size(PhysicalSize::new(WIDTH as u32, HEIGHT as u32));
                #[cfg(windows)]
                if let Ok(h) = w.hwnd() {
                    tool_window(h.0 as isize);  // no taskbar button, whatever the taskbar's timing at creation
                }
                let _ = w.set_focusable(false); // the keyboard focus stays where the user is typing
                // and so do the clicks (tao's X11 backend panics on this call: on Linux the bar takes a
                // click on itself, which does nothing — it has no controls)
                if cfg!(any(windows, target_os = "macos")) {
                    let _ = w.set_ignore_cursor_events(true);
                }
                eprintln!("talky: flow bar window ready");
                *self.window.lock().unwrap_or_else(|e| e.into_inner()) = Some(w.clone());
                Some(w)
            }
            Err(e) => {
                eprintln!("talky: cannot open the flow bar window: {e}");
                None
            }
        }
    }

    /// Centers the bar above the taskbar of the monitor the mouse is on (flow.py's `_place`).
    fn place(&self, w: &WebviewWindow) {
        let Ok(cursor) = w.cursor_position() else { return };
        let Ok(Some(monitor)) = w.monitor_from_point(cursor.x, cursor.y) else { return };
        let scale = monitor.scale_factor();
        let area = monitor.work_area();
        let win_w = (WIDTH * scale) as i32;
        // the height the window really got (a toolkit may refuse to make it as small as asked): the page
        // anchors the pill to the bottom edge, so the bottom edge is what has to sit on the taskbar
        let win_h = w.inner_size().map(|s| s.height as i32).unwrap_or((HEIGHT * scale) as i32);
        let x = area.position.x + (area.size.width as i32 - win_w) / 2;
        let y = area.position.y + area.size.height as i32 - win_h;
        let _ = w.set_position(PhysicalPosition::new(x, y));
    }

    /// Sends one message to the page. A page that is still loading would miss it, so the state is sent again
    /// until the page mirrors it in its title (the page keeps `talky-bar:<state>:<title>:<subtitle>` there).
    fn send(&self, app: &AppHandle, value: &Value, expect: Option<String>) {
        let _ = app.emit_to(LABEL, "talky-bar", value.clone());
        let Some(expect) = expect else { return };
        let value = value.clone();
        let handle = app.clone();
        let _ = std::thread::Builder::new().name("talky-bar-check".into()).spawn(move || {
            for tries in 1..=5 {
                std::thread::sleep(Duration::from_millis(500));
                let bar = handle.state::<Bar>();
                let Some(w) = bar.window.lock().unwrap_or_else(|e| e.into_inner()).clone() else { return };
                let current = bar.shown.lock().unwrap_or_else(|e| e.into_inner()).clone();
                if current.join("|") != expect {
                    return; // a newer state replaced it; that one is checked on its own
                }
                // the page mirrors what it shows into its title: ask it, and send the state again while it
                // has not loaded (or shows something else)
                let expected = format!("talky-bar:{}:{}:{}", current[0], current[1], current[2]);
                let (tx, rx) = std::sync::mpsc::channel();
                let probed = w.eval_with_callback("document.title", move |title| {
                    let _ = tx.send(title.trim_matches('"').to_string());
                });
                let shown = if probed.is_ok() { rx.recv_timeout(Duration::from_secs(2)).ok() } else { None };
                if shown.as_deref() == Some(expected.as_str()) {
                    if tries > 1 { eprintln!("talky: flow bar page ready after {tries} tries"); }
                    return;
                }
                eprintln!("talky: flow bar page not ready yet, sending the state again");
                let _ = handle.emit_to(LABEL, "talky-bar", value.clone());
            }
        });
    }

    /// Shows `state` (recording | busy | done | info | warning | error); a state of known length fades
    /// after its linger, `sticky` ones (of unknown length) stay until the next state replaces them.
    fn state(&self, app: &AppHandle, state: &str, title: &str, subtitle: &str, sticky: bool) {
        let Some(w) = self.ensure(app) else { return };
        self.place(&w);
        let gen = self.gen.fetch_add(1, Ordering::SeqCst) + 1;
        *self.shown.lock().unwrap_or_else(|e| e.into_inner()) = [state, title, subtitle].map(String::from);
        let _ = w.set_title(&format!("talky-bar:{state}:{title}:{subtitle}"));
        let ui = app.state::<AppState>().settings.get().ui;
        let line = json!({ "cmd": "state", "state": state, "title": title, "subtitle": subtitle, "ui": ui, "sticky": sticky });
        self.send(app, &line, Some([state, title, subtitle].join("|")));
        if let Err(e) = w.show() {
            eprintln!("talky: flow bar show: {e}");
        }
        if let Some(linger) = linger(state) {
            let handle = app.clone();
            let _ = std::thread::Builder::new().name("talky-bar-linger".into()).spawn(move || {
                std::thread::sleep(linger);
                let bar = handle.state::<Bar>();
                if bar.gen.load(Ordering::SeqCst) == gen {
                    bar.hide(&handle);
                }
            });
        }
    }

    fn hide(&self, app: &AppHandle) {
        let gen = self.gen.fetch_add(1, Ordering::SeqCst) + 1;
        *self.shown.lock().unwrap_or_else(|e| e.into_inner()) = ["hidden", "", ""].map(String::from);
        if let Some(w) = app.get_webview_window(LABEL) {
            let _ = w.set_title("talky-bar:hidden::");
        }
        self.send(app, &json!({ "cmd": "state", "state": "hidden" }), None);
        let handle = app.clone();
        let _ = std::thread::Builder::new().name("talky-bar-hide".into()).spawn(move || {
            std::thread::sleep(FADE_OUT);
            let bar = handle.state::<Bar>();
            if bar.gen.load(Ordering::SeqCst) == gen {
                if let Some(w) = bar.window.lock().unwrap_or_else(|e| e.into_inner()).clone() {
                    let _ = w.hide();
                }
            }
        });
    }

    /// Changes only the subtitle of the state the bar shows now (e.g. the detected language).
    fn subtitle(&self, app: &AppHandle, subtitle: &str) {
        let mut shown = self.shown.lock().unwrap_or_else(|e| e.into_inner());
        if shown[0].is_empty() || shown[0] == "hidden" {
            return;
        }
        shown[2] = subtitle.to_string();
        let _ = app.get_webview_window(LABEL).map(|w| w.set_title(&format!("talky-bar:{}:{}:{}", shown[0], shown[1], subtitle)));
        let ui = app.state::<AppState>().settings.get().ui;
        let line = json!({ "cmd": "state", "state": shown[0], "title": shown[1], "subtitle": subtitle, "ui": ui });
        drop(shown);
        self.send(app, &line, None);
    }

    fn level(&self, app: &AppHandle, level: f32) {
        let mut last = self.last_level.lock().unwrap_or_else(|e| e.into_inner());
        if last.elapsed() < LEVEL_EVERY {
            return;
        }
        *last = Instant::now();
        drop(last);
        self.send(app, &json!({ "cmd": "level", "v": level.clamp(0.0, 1.0) }), None);
    }
}

/// Makes every `talky` message reach the bar. Call once, during setup.
pub fn start(app: &AppHandle) {
    app.manage(Bar::new());
    let handle = app.clone();
    app.listen("talky", move |event| {
        let bar = handle.state::<Bar>();
        if let Ok(msg) = serde_json::from_str::<Msg>(event.payload()) {
            on_msg(&handle, &bar, &msg);
        }
    });
}

/// Hides the bar when the app exits.
pub fn shutdown(app: &AppHandle) {
    if let Some(bar) = app.try_state::<Bar>() {
        if let Some(w) = bar.window.lock().unwrap_or_else(|e| e.into_inner()).clone() {
            let _ = w.hide();
        }
    }
}

/// Translates one backend message for the bar.
fn on_msg(app: &AppHandle, bar: &Bar, m: &Msg) {
    if !app.state::<AppState>().settings.get().flow_bar {
        return;
    }
    let s = app.state::<AppState>().settings.get();
    let ui = s.ui.as_str();
    let lang_name = |code: &str| crate::manifest::manifest().lang_name(code);
    match m.kind.as_str() {
        "recording-state" if m.recording == Some(true) => {
            let sub = if s.is_auto() { String::new() } else { lang_name(&s.lang) };
            bar.state(app, "recording", text(ui, "listening"), &sub, false);
        }
        "loading" => bar.state(app, "info", text(ui, "preparing"), "", true),
        // sent when the microphone is open and again after a language switch: keep listening, name the language
        // when the user fixed it (auto-detection names the language once it is sure, under "detected")
        "recording" => {
            let sub = if s.is_auto() { String::new() } else { lang_name(m.lang.as_deref().unwrap_or(&s.lang)) };
            bar.state(app, "recording", text(ui, "listening"), &sub, false);
        }
        "detected" => {
            let (lang, p) = (m.lang.as_deref().unwrap_or(""), m.p.unwrap_or(0.0));
            bar.subtitle(app, &tr(ui, "detected", &[("lang", lang_name(lang)), ("p", format!("{}", (p * 100.0).round() as u32))]));
        }
        "switching" => bar.subtitle(app, &tr(ui, "switching", &[("lang", lang_name(m.lang.as_deref().unwrap_or("")))])),
        "unmodelled" => bar.subtitle(app, &tr(ui, "unmodelled", &[("lang", lang_name(m.lang.as_deref().unwrap_or(""))), ("other", lang_name(m.other.as_deref().unwrap_or("")))])),
        "noinstall" => bar.subtitle(app, &tr(ui, "noinstall", &[("lang", lang_name(m.lang.as_deref().unwrap_or(""))), ("other", lang_name(m.other.as_deref().unwrap_or("")))])),
        "finalizing" => bar.state(app, "busy", text(ui, "writing"), text(ui, "wait"), false),
        "progress" if m.file.as_deref() == Some("final") => bar.subtitle(app, &tr(ui, "percent", &[("p", m.bytes.map(|b| b.to_string()).unwrap_or_default())])),
        "level" => {
            if let Some(level) = m.level {
                bar.level(app, level);
            }
        }
        "stopped" => {
            let words_n = word_count(m.text.as_deref().unwrap_or(""));
            let title = if words_n == 0 {
                text(ui, "nothing")
            } else if app.state::<AppState>().insert_planned.load(Ordering::SeqCst) {
                text(ui, "inserted")
            } else {
                text(ui, "ready")
            };
            bar.state(app, "done", title, &words(ui, words_n), false);
        }
        "need-model" => bar.state(app, "warning", text(ui, "no_model"), text(ui, "no_model_sub"), false),
        // the recording that could not start for a missing model is already explained by "need-model"
        "error" if m.text.as_deref().unwrap_or("").contains("is not installed") => {}
        "error" => bar.state(app, "error", text(ui, "error"), m.text.as_deref().unwrap_or(""), false),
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
        assert_eq!(words("ru", 2), "2 слова");
        assert_eq!(words("ru", 5), "5 слов");
        assert_eq!(words("ru", 12), "12 слов");
        assert_eq!(words("ru", 21), "21 слово");
    }

    #[test]
    fn placeholders_are_filled_with_local_digits() {
        assert_eq!(tr("fa", "detected", &[("lang", "فارسی".into()), ("p", "97".into())]), "زبان: فارسی (۹۷٪)");
        assert_eq!(tr("en", "detected", &[("lang", "Persian".into()), ("p", "97".into())]), "Language: Persian (97%)");
        assert_eq!(text("ru", "listening"), "Слушаю…");
    }

    #[test]
    fn word_count_ignores_whitespace_runs() {
        assert_eq!(word_count("  سه   کلمه  این "), 3);
        assert_eq!(word_count(""), 0);
    }

    #[test]
    fn linger_matches_flow_py() {
        assert_eq!(linger("done"), Some(Duration::from_millis(1350)));
        assert_eq!(linger("warning"), Some(Duration::from_millis(4000)));
        assert_eq!(linger("recording"), None);
    }
}

/// Windows: the extended style WS_EX_TOOLWINDOW (a window without a taskbar button).
#[cfg(windows)]
fn tool_window(hwnd: isize) {
    use windows_sys::Win32::UI::WindowsAndMessaging::{GetWindowLongPtrW, SetWindowLongPtrW, SetWindowPos, GWL_EXSTYLE, SWP_FRAMECHANGED, SWP_NOACTIVATE, SWP_NOMOVE, SWP_NOSIZE, SWP_NOZORDER, WS_EX_TOOLWINDOW};
    let h = hwnd as windows_sys::Win32::Foundation::HWND;
    unsafe {
        let style = GetWindowLongPtrW(h, GWL_EXSTYLE);
        SetWindowLongPtrW(h, GWL_EXSTYLE, style | WS_EX_TOOLWINDOW as isize);
        let _ = SetWindowPos(h, std::ptr::null_mut(), 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_FRAMECHANGED | SWP_NOACTIVATE);
    }
}
