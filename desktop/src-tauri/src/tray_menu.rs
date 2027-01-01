//! The tray menu: the supplied design (a small rounded card with the brand, a status badge and pastel
//! items) as a page of the app (`ui/tray.html`), shown in a frameless window next to the tray icon on a
//! right-click. The page reports `ready` once it listens; the app then sends its state and shows the
//! window. Choices come back through the `tray_action` command; the menu closes when it loses the focus.
use crate::{AppState, VERSION};
use serde_json::json;
use tauri::{AppHandle, Emitter, Manager, PhysicalPosition, WebviewUrl, WebviewWindow, WebviewWindowBuilder};

const LABEL: &str = "tray";
const WIDTH: f64 = 308.0;
const HEIGHT: f64 = 470.0; // replaced by the page's own height once it is ready

fn window(app: &AppHandle) -> Option<WebviewWindow> {
    app.get_webview_window(LABEL)
}

/// Everything the menu shows.
fn payload(app: &AppHandle) -> serde_json::Value {
    let state = app.state::<AppState>();
    let s = state.settings.get();
    let (recording, starting) = match &*state.rec.lock().unwrap_or_else(|e| e.into_inner()) {
        crate::RecState::Recording { .. } => (true, false),
        crate::RecState::Starting { .. } => (false, true),
        crate::RecState::Idle => (false, false),
    };
    json!({ "recording": recording, "starting": starting, "flowBar": s.flow_bar, "ui": s.ui, "version": VERSION, "toggleKey": s.toggle_key, "theme": s.theme, "hasPin": s.has_pin() })
}

fn push(app: &AppHandle) {
    if window(app).is_some() {
        let _ = app.emit_to(LABEL, "talky-tray", payload(app));
    }
}

/// Opens (or refreshes) the menu next to the mouse pointer, above the taskbar.
pub fn open(app: &AppHandle) {
    if window(app).is_none() {
        let built = WebviewWindowBuilder::new(app, LABEL, WebviewUrl::App("tray.html".into()))
            .title("talky-tray")
            .inner_size(WIDTH, HEIGHT)
            .resizable(false)
            .decorations(false)
            .transparent(true)
            .shadow(false)
            .always_on_top(true)
            .skip_taskbar(true)
            .visible(false)
            .additional_browser_args(crate::BROWSER_ARGS)
            .build();
        if let Err(e) = built {
            eprintln!("talky: cannot open the tray menu: {e}");
            return;
        }
        // the page reports that it is ready (the `ready` action); then the state goes out and it is shown
        return;
    }
    show(app);
}

/// Sends the state and shows the window where the pointer is.
fn show(app: &AppHandle) {
    let Some(w) = window(app) else { return };
    place(&w);
    let _ = app.emit_to(LABEL, "talky-tray", payload(app));
    let _ = w.show();
    let _ = w.set_focus();
}

fn place(w: &WebviewWindow) {
    let Ok(cursor) = w.cursor_position() else { return };
    let scale = w.scale_factor().unwrap_or(1.0);
    let (win_w, win_h) = ((WIDTH * scale) as i32, (HEIGHT * scale) as i32);
    let (win_w, win_h) = (w.outer_size().map(|s| s.width as i32).unwrap_or(win_w), w.outer_size().map(|s| s.height as i32).unwrap_or(win_h));
    // bottom-right corner of the menu a little inside the pointer, the menu above it
    let (mut x, mut y) = (cursor.x as i32 - win_w + 24, cursor.y as i32 - win_h + 8);
    if let Ok(Some(monitor)) = w.monitor_from_point(cursor.x, cursor.y) {
        let area = monitor.work_area();
        x = x.max(area.position.x).min(area.position.x + area.size.width as i32 - win_w);
        y = y.max(area.position.y).min(area.position.y + area.size.height as i32 - win_h);
    }
    let _ = w.set_position(PhysicalPosition::new(x, y));
}

pub fn hide(app: &AppHandle) {
    if let Some(w) = window(app) {
        let _ = w.hide();
    }
}

/// The menu's choices. Navigation choices close the menu; the switches keep it open.
#[tauri::command]
pub fn tray_action(app: AppHandle, action: String, value: Option<serde_json::Value>) {
    match action.as_str() {
        "ready" => {
            // the page's own height (the card's), so the window is exactly as tall as the menu
            if let (Some(h), Some(w)) = (value.as_ref().and_then(|v| v.as_f64()), window(&app)) {
                let scale = w.scale_factor().unwrap_or(1.0);
                let _ = w.set_size(tauri::PhysicalSize::new((WIDTH * scale) as u32, (h * scale) as u32));
            }
            show(&app);
        }
        "close" => hide(&app),
        "show" => {
            hide(&app);
            crate::show_window(app.clone());
        }
        "record" => {
            hide(&app);
            crate::toggle(&app);
        }
        "flow_bar" => {
            let on = value.as_ref().and_then(|v| v.as_bool()).unwrap_or(false);
            let _ = app.state::<AppState>().settings.update(json!({ "flowBar": on }));
            push(&app);
        }
        "ui" => {
            if let Some(ui) = value.as_ref().and_then(|v| v.as_str()) {
                let _ = app.state::<AppState>().settings.update(json!({ "ui": ui }));
                let _ = app.emit("talky", crate::Msg::models_changed()); // the main window re-reads its settings
                push(&app);
            }
        }
        "transcribe" => {
            hide(&app);
            let app2 = app.clone();
            std::thread::spawn(move || {
                use tauri_plugin_dialog::DialogExt;
                let file = app2.dialog().file().add_filter("Audio", &["wav", "mp3", "ogg", "opus", "flac", "m4a", "aac", "webm", "wma", "amr"]).blocking_pick_file();
                if let Some(path) = file.and_then(|f| f.into_path().ok()) {
                    if let Err(e) = crate::recorder::transcribe_path(app2.clone(), path, true) {
                        let _ = app2.emit("talky", crate::Msg::error(e));
                    }
                    crate::show_window(app2);
                }
            });
        }
        "open_recordings" => {
            hide(&app);
            let _ = crate::open_recordings_cmd(&app);
        }
        "lock" => {
            hide(&app);
            crate::lock_now(app.clone());
        }
        "update_check" => {
            hide(&app);
            crate::show_window(app.clone());  // the window reports the result
            crate::update::check_from_tray(&app);
        }
        "quit" => app.exit(0),
        _ => {}
    }
}

/// Keeps an open menu current (recording state, settings).
pub fn refresh(app: &AppHandle) {
    push(app);
}

/// The menu closes when it loses the focus (a click elsewhere, a switch to another app).
pub fn lost_focus(app: &AppHandle) {
    hide(app);
}
