//! Text insertion into other applications. The methods: "paste" (shown as "copy to clipboard") keeps the
//! user's clipboard: the current text and image are saved, the transcript is put on the clipboard, the paste
//! key (Ctrl+V, ⌘V on macOS) is sent to the previously focused window and the saved content is restored;
//! "type" types the whole text as Unicode input in one go; "chars" types it character by character with a
//! short pause, for applications that drop input that arrives too fast. With the smart switch on, a method
//! that fails is replaced by the next one (the chosen method first). Copied files (file-manager selections)
//! cannot be preserved by any clipboard library and are documented.
use enigo::{Direction, Enigo, Key, Keyboard, Settings as EnigoSettings};
use std::thread::sleep;
use std::time::Duration;

const METHODS: [&str; 3] = ["paste", "type", "chars"];

fn enigo() -> Result<Enigo, String> {
    Enigo::new(&EnigoSettings::default()).map_err(|e| format!("text input is not available: {e}"))
}

/// The methods to try, the chosen one first (`smart` adds the others), the "live" mode's text is typed.
pub fn order(mode: &str, smart: bool) -> Vec<&'static str> {
    let chosen = METHODS.iter().copied().find(|m| *m == mode).unwrap_or("type");
    let mut order = vec![chosen];
    if smart {
        order.extend(METHODS.iter().copied().filter(|m| *m != chosen));
    }
    order
}

/// Inserts `text` into the focused application. With `smart`, a failing method gives way to the next one.
pub fn insert(text: &str, smart: bool, mode: &str) -> (Result<(), String>, &'static str) {
    if text.is_empty() {
        return (Ok(()), "none");
    }
    let mut last = String::new();
    for method in order(mode, smart) {
        match once(text, method) {
            Ok(()) => return (Ok(()), method),
            Err(e) => {
                eprintln!("talky: insertion with \"{method}\" failed: {e}");
                last = e;
            }
        }
    }
    let tried = order(mode, smart);
    let err = if tried.len() > 1 { format!("{last} (the other insertion methods were tried as well)") } else { last };
    (Err(err), tried[tried.len() - 1])
}

fn once(text: &str, method: &str) -> Result<(), String> {
    let mut input = enigo()?;
    match method {
        "type" => input.text(text).map_err(|e| format!("cannot type text: {e}")),
        "chars" => {
            let mut result = Ok(());
            for c in text.chars() {
                result = match c {
                    '\r' => Ok(()),
                    '\n' => input.key(Key::Return, Direction::Click).map_err(|e| e.to_string()),
                    '\t' => input.key(Key::Tab, Direction::Click).map_err(|e| e.to_string()),
                    _ => input.text(&c.to_string()).map_err(|e| e.to_string()),
                };
                if result.is_err() {
                    break;
                }
                sleep(Duration::from_millis(4));
            }
            result.map_err(|e| format!("cannot type character by character: {e}"))
        }
        _ => paste(&mut input, text),
    }
}

fn paste(input: &mut Enigo, text: &str) -> Result<(), String> {
    let mut clip = arboard::Clipboard::new().map_err(|e| format!("clipboard: {e}"))?;
    let saved_text = clip.get_text().ok();
    let saved_image = clip.get_image().ok();
    clip.set_text(text.to_string()).map_err(|e| format!("clipboard: {e}"))?;
    sleep(Duration::from_millis(80));
    // Windows: the virtual-key code of V, whatever keyboard layout is active (a Persian layout has no key
    // for the Latin letter, and asking for it is an error: "you tried to simulate invalid input")
    #[cfg(target_os = "windows")]
    let (modifier, key) = (Key::Control, Key::Other(0x56));
    #[cfg(not(target_os = "windows"))]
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_chosen_method_comes_first_and_the_smart_switch_adds_the_others() {
        assert_eq!(order("paste", false), vec!["paste"]);
        assert_eq!(order("chars", true), vec!["chars", "paste", "type"]);
        assert_eq!(order("live", true), vec!["type", "paste", "chars"], "live text is inserted by typing");
        assert_eq!(order("nonsense", false), vec!["type"]);
    }
}
