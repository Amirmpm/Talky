//! The live captions window: a small page, always on top, that shows the words as they are recognised —
//! the way Windows' Live Captions do, but offline. It can be dragged anywhere and resized; its place and
//! size are remembered in the settings. The page listens to the same engine messages as the main window.
use serde_json::Value;
use tauri::{AppHandle, LogicalPosition, LogicalSize, Manager, WebviewUrl, WebviewWindow, WebviewWindowBuilder};

pub const LABEL: &str = "captions";
const W: f64 = 560.0;
const H: f64 = 120.0;

/// Opens (or shows) the captions window for a recording.
pub fn show(app: &AppHandle) {
    if let Some(w) = app.get_webview_window(LABEL) {
        let _ = w.show();
        return;
    }
    let built = WebviewWindowBuilder::new(app, LABEL, WebviewUrl::App("captions.html".into()))
        .title("Talky")
        .inner_size(W, H)
        .min_inner_size(280.0, 60.0)
        .resizable(true)
        .decorations(false)
        .shadow(true)
        .always_on_top(true)
        .skip_taskbar(true)
        .focused(false)
        .visible(false)
        .additional_browser_args(crate::BROWSER_ARGS)
        .build();
    match built {
        Ok(w) => {
            let _ = w.set_size(LogicalSize::new(W, H));
            // where the user left it, else the lower middle of the monitor the mouse is on
            let s = app.state::<crate::state::AppState>().settings.get();
            if let Some([x, y]) = s.caption_pos {
                let _ = w.set_position(LogicalPosition::new(x, y));
            } else if let Ok(cursor) = w.cursor_position() {
                if let Ok(Some(monitor)) = w.monitor_from_point(cursor.x, cursor.y) {
                    let area = monitor.work_area();
                    let scale = monitor.scale_factor();
                    let x = area.position.x as f64 / scale + (area.size.width as f64 / scale - W) / 2.0;
                    let y = area.position.y as f64 / scale + area.size.height as f64 / scale - H - 90.0;
                    let _ = w.set_position(LogicalPosition::new(x, y));
                }
            }
            let _ = w.show();
            eprintln!("talky: captions window ready");
        }
        Err(e) => eprintln!("talky: cannot open the captions window: {e}"),
    }
}

pub fn hide(app: &AppHandle) {
    if let Some(w) = app.get_webview_window(LABEL) {
        let _ = w.hide();
    }
}

pub fn visible(app: &AppHandle) -> bool {
    app.get_webview_window(LABEL).and_then(|w| w.is_visible().ok()).unwrap_or(false)
}

/// Remembers where and how big the window is (logical units, so a scaled display keeps its meaning).
pub fn remember(w: &WebviewWindow) {
    let app = w.app_handle();
    let (Ok(pos), Ok(size)) = (w.outer_position(), w.outer_size()) else { return };
    let Ok(scale) = w.scale_factor() else { return };
    let state = app.state::<crate::state::AppState>();
    let _ = state.settings.update(serde_json::json!({
        "captionPos": [pos.x as f64 / scale, pos.y as f64 / scale],
        "captionSizeWin": [size.width as f64 / scale, size.height as f64 / scale],
    }));
}

/// The page asks for the remembered size (it cannot read the settings itself before it is up).
pub fn geometry(app: &AppHandle) -> Value {
    let s = app.state::<crate::state::AppState>().settings.get();
    serde_json::json!({ "size": s.caption_size_win, "font": s.caption_size })
}
