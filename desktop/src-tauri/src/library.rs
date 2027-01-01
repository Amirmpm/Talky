//! Stars, labels and the search index of the library (the recordings and the saved texts): one JSON file
//! inside the app's data directory. The transcript of a recording is kept here as well, so the search
//! finds it without running the model again. Nothing leaves the device.
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::sync::Mutex;

#[derive(Clone, Default, Serialize, Deserialize)]
pub struct Entry {
    #[serde(default)]
    pub star: bool,
    #[serde(default)]
    pub label: String,
    /// the transcript (up to a limit, enough for the search)
    #[serde(default)]
    pub text: String,
    /// the language of the recording or text ("" = not recorded)
    #[serde(default)]
    pub lang: String,
}

#[derive(Default, Serialize, Deserialize)]
struct Index {
    #[serde(default)]
    items: BTreeMap<String, Entry>,
}

pub struct Library {
    path: PathBuf,
    items: Mutex<BTreeMap<String, Entry>>,
}

/// The transcript kept for the search is cut at this many characters.
const TEXT_LIMIT: usize = 20_000;

impl Library {
    pub fn load(dir: &Path) -> Library {
        let path = dir.join("library.json");
        let items = std::fs::read(&path)
            .ok()
            .and_then(|b| serde_json::from_slice::<Index>(&b).ok())
            .map(|i| i.items)
            .unwrap_or_default();
        Library { path, items: Mutex::new(items) }
    }

    pub fn entry(&self, path: &str) -> Entry {
        self.items.lock().unwrap_or_else(|e| e.into_inner()).get(path).cloned().unwrap_or_default()
    }

    /// Sets the star and/or the label of an item (a label longer than 60 characters is cut).
    pub fn set(&self, path: &str, star: Option<bool>, label: Option<&str>) {
        let mut items = self.items.lock().unwrap_or_else(|e| e.into_inner());
        let entry = items.entry(normalise_path(path)).or_default();
        if let Some(star) = star {
            entry.star = star;
        }
        if let Some(label) = label {
            let label: String = label.chars().take(60).collect();
            entry.label = label.trim().to_string();
        }
        self.save(&items);
    }

    /// Remembers the transcript of a recording for the search.
    /// Remembers the language of a recording or a saved text.
    pub fn set_lang(&self, path: &str, lang: &str) {
        let mut items = self.items.lock().unwrap_or_else(|e| e.into_inner());
        items.entry(normalise_path(path)).or_default().lang = lang.to_string();
        let _ = self.save(&items);
    }

    pub fn set_text(&self, path: &str, text: &str) {
        let text: String = text.chars().take(TEXT_LIMIT).collect();
        let mut items = self.items.lock().unwrap_or_else(|e| e.into_inner());
        let entry = items.entry(normalise_path(path)).or_default();
        if entry.text == text {
            return;
        }
        entry.text = text;
        self.save(&items);
    }

    /// Drops the entries of files that no longer exist.
    pub fn forget(&self, paths: &[String]) {
        let mut items = self.items.lock().unwrap_or_else(|e| e.into_inner());
        let before = items.len();
        for p in paths {
            items.remove(&normalise_path(p));
        }
        if items.len() != before {
            self.save(&items);
        }
    }

    fn save(&self, items: &BTreeMap<String, Entry>) {
        let text = serde_json::to_string_pretty(&Index { items: items.clone() }).unwrap_or_default();
        let tmp = self.path.with_extension("json.tmp");
        if std::fs::write(&tmp, text).is_ok() {
            let _ = std::fs::rename(&tmp, &self.path);
        }
    }
}

/// Keys of the index: the path with one separator style, so Windows listings match what was stored.
pub fn normalise_path(path: &str) -> String {
    path.replace('\\', "/")
}

/// Persian and Arabic letters that are commonly confused, unified (ي → ی, ك → ک), plus one code path for
/// searching: lower case, punctuation turned into spaces.
pub fn norm(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for c in s.chars() {
        match c {
            'ي' | 'ى' => out.push('ی'),
            'ك' => out.push('ک'),
            'ة' => out.push('ه'),
            'أ' | 'إ' | 'آ' => out.push('ا'),
            '‌' => out.push(' '),
            c if c.is_alphanumeric() => out.extend(c.to_lowercase()),
            _ => out.push(' '),
        }
    }
    out.split_whitespace().collect::<Vec<_>>().join(" ")
}

/// Does the query (already normalised) occur in the item's name, label or transcript?
pub fn matches(entry: &Entry, name: &str, q: &str) -> bool {
    let hay = format!("{} {} {}", norm(name), norm(&entry.label), norm(&entry.text));
    hay.contains(q)
}

/// Parses a `lib_set` patch: `{"star": bool}` and/or `{"label": "..."}`.
pub fn parse_patch(patch: &Value) -> Result<(Option<bool>, Option<String>), String> {
    let obj = patch.as_object().ok_or("the library patch must be an object")?;
    let star = match obj.get("star") {
        Some(v) => Some(v.as_bool().ok_or("star must be true or false")?),
        None => None,
    };
    let label = match obj.get("label") {
        Some(v) => Some(v.as_str().ok_or("label must be text")?.to_string()),
        None => None,
    };
    if star.is_none() && label.is_none() {
        return Err("nothing to change".into());
    }
    Ok((star, label))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn norm_unifies_persian_letters_and_ignores_punctuation() {
        assert_eq!(norm("سلام، دنیا!"), "سلام دنیا");
        assert_eq!(norm("كتاب يك"), "کتاب یک");
        assert_eq!(norm("Hello, World"), "hello world");
    }

    #[test]
    fn search_covers_name_label_and_transcript() {
        let e = Entry { star: false, label: "جلسه".into(), text: "قرار گذاشتیم فردا ساعت ده دیدار کنیم".into(), lang: String::new() };
        assert!(matches(&e, "1700000000000.wav", &norm("دیدار")));
        assert!(matches(&e, "x.wav", &norm("جلسه")));
        assert!(!matches(&e, "x.wav", &norm("دیروز")));
    }

    #[test]
    fn a_patch_needs_a_value() {
        assert!(parse_patch(&serde_json::json!({})).is_err());
        assert_eq!(parse_patch(&serde_json::json!({ "star": true })).unwrap(), (Some(true), None));
    }

    #[test]
    fn the_index_survives_a_reload_and_forgets_deleted_files() {
        let dir = std::env::temp_dir().join(format!("talky-lib-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let lib = Library::load(&dir);
        lib.set("/r/1.wav", Some(true), Some("یادداشت"));
        lib.set_text("/r/1.wav", "متن");
        let again = Library::load(&dir);
        let e = again.entry("/r/1.wav");
        assert!(e.star && e.label == "یادداشت" && e.text == "متن");
        again.forget(&["/r/1.wav".to_string()]);
        assert!(!Library::load(&dir).entry("/r/1.wav").star);
        let _ = std::fs::remove_dir_all(&dir);
    }
}
