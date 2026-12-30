//! Text insertion into other applications. "paste" mode (default) keeps the user's clipboard: the current
//! text and image are saved, the transcript is put on the clipboard, Ctrl+V (⌘V on macOS) is sent to the
//! previously focused window and the saved content is restored. "type" mode types the text directly.
//! Copied files (file-manager selections) cannot be preserved by any clipboard library and are documented.
use enigo::{Direction, Enigo, Key, Keyboard, Settings as EnigoSettings};
use std::thread::sleep;
use std::time::Duration;

fn enigo() -> Result<Enigo, String> {
    Enigo::new(&EnigoSettings::default()).map_err(|e| format!("text input is not available: {e}"))
}

pub fn insert(text: &str, mode: &str) -> Result<(), String> {
    if text.is_empty() {
        return Ok(());
    }
    let mut input = enigo()?;
    if mode == "type" {
        return input.text(text).map_err(|e| format!("cannot type text: {e}"));
    }
    let mut clip = arboard::Clipboard::new().map_err(|e| format!("clipboard: {e}"))?;
    let saved_text = clip.get_text().ok();
    let saved_image = clip.get_image().ok();
    clip.set_text(text.to_string()).map_err(|e| format!("clipboard: {e}"))?;
    sleep(Duration::from_millis(80));
    let (modifier, key) = if cfg!(target_os = "macos") { (Key::Meta, Key::Unicode('v')) } else { (Key::Control, Key::Unicode('v')) };
    let pasted = input.key(modifier, Direction::Press).and_then(|_| input.key(key, Direction::Click)).and_then(|_| input.key(modifier, Direction::Release));
    // give the target application time to read the clipboard before restoring it
    sleep(Duration::from_millis(300));
    let restored = if let Some(img) = saved_image {
        clip.set_image(img).map_err(|e| e.to_string()).is_ok()
    } else if let Some(t) = saved_text {
        clip.set_text(t).map_err(|e| e.to_string()).is_ok()
    } else {
        clip.clear().map_err(|e| e.to_string()).is_ok()
    };
    pasted.map_err(|e| format!("cannot send the paste key: {e}"))?;
    if !restored {
        return Err("the text was pasted but the previous clipboard content could not be restored".into());
    }
    Ok(())
}
