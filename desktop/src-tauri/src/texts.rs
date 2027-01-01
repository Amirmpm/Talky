//! The texts the user keeps: TXT files (and the SRT subtitles Talky made) in the texts folder — the default
//! one inside the app's data directory, or a folder chosen in Settings. The Save button of the Studio
//! writes here without asking for a name; the Texts view lists, opens, loads and deletes them. Nothing
//! outside the folder is reached through these commands.
use crate::library::{self, Library};
use serde::Serialize;
use std::path::{Path, PathBuf};

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct TextInfo {
    pub name: String,
    pub path: String,
    pub bytes: u64,
    /// last modification (unix milliseconds)
    pub modified: u64,
    pub star: bool,
    pub label: String,
    /// "txt" | "srt"
    pub kind: String,
    /// the first characters, one line
    pub preview: String,
}

fn is_text(path: &Path) -> bool {
    matches!(path.extension().and_then(|x| x.to_str()).map(|x| x.to_ascii_lowercase()).as_deref(), Some("txt") | Some("srt"))
}

/// The texts of the folder, newest first; with a query (already normalised) only the matching ones.
pub fn list(dir: &Path, lib: &Library, q: Option<&str>) -> Vec<TextInfo> {
    let Ok(entries) = std::fs::read_dir(dir) else { return Vec::new() };
    let mut out: Vec<TextInfo> = entries
        .flatten()
        .filter(|e| is_text(&e.path()))
        .filter_map(|e| {
            let meta = e.metadata().ok()?;
            if !meta.is_file() {
                return None;
            }
            let path = e.path();
            let key = path.display().to_string();
            let entry = lib.entry(&key);
            let bytes = std::fs::read(&path).ok()?;
            let text = String::from_utf8_lossy(&bytes);
            if let Some(q) = q {
                if !library::matches(&entry, &e.file_name().to_string_lossy(), q) && !library::norm(&text).contains(q) {
                    return None;
                }
            }
            let preview: String = text.lines().map(str::trim).find(|l| !l.is_empty()).unwrap_or("").chars().take(140).collect();
            let modified = meta.modified().ok().and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok()).map(|d| d.as_millis() as u64).unwrap_or(0);
            Some(TextInfo {
                name: e.file_name().to_string_lossy().to_string(),
                path: key,
                bytes: meta.len(),
                modified,
                star: entry.star,
                label: entry.label,
                kind: if path.extension().map(|x| x.eq_ignore_ascii_case("srt")).unwrap_or(false) { "srt".into() } else { "txt".into() },
                preview,
            })
        })
        .collect();
    out.sort_by(|a, b| b.modified.cmp(&a.modified).then_with(|| b.name.cmp(&a.name)));
    out
}

/// A safe file name from the interface's local time stamp ("2027-01-01_16-20-05"); anything else is replaced.
pub fn safe_stem(stem: &str) -> String {
    let cleaned: String = stem.chars().filter(|c| c.is_ascii_alphanumeric() || *c == '-' || *c == '_').take(64).collect();
    if cleaned.is_empty() {
        let ms = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_millis()).unwrap_or(0);
        return format!("text-{ms}");
    }
    cleaned
}

/// Writes `text` into the folder as `<stem>.<ext>`; a second file of the same second gets "-2" and so on.
pub fn save_into(dir: &Path, text: &str, ext: &str, stem: &str) -> Result<PathBuf, String> {
    std::fs::create_dir_all(dir).map_err(|e| format!("cannot create the texts folder: {e}"))?;
    let base = safe_stem(stem);
    let ext = if ext == "srt" { "srt" } else { "txt" };
    let mut path = dir.join(format!("{base}.{ext}"));
    let mut n = 2;
    while path.exists() {
        path = dir.join(format!("{base}-{n}.{ext}"));
        n += 1;
    }
    std::fs::write(&path, text).map_err(|e| format!("{}: {e}", path.display()))?;
    Ok(path)
}

/// Reads a text of the folder (and nothing elsewhere).
pub fn read(dir: &Path, path: &str) -> Result<String, String> {
    let p = crate::recordings::inside(dir, path).ok_or("only the texts of the texts folder can be read")?;
    if !is_text(&p) {
        return Err("only TXT and SRT files are texts".into());
    }
    let bytes = std::fs::read(&p).map_err(|e| format!("{}: {e}", p.display()))?;
    Ok(String::from_utf8_lossy(&bytes).to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn saving_names_by_the_stamp_and_never_overwrites() {
        let dir = std::env::temp_dir().join(format!("talky-texts-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let a = save_into(&dir, "first", "txt", "2027-01-01_10-00-00").unwrap();
        let b = save_into(&dir, "second", "txt", "2027-01-01_10-00-00").unwrap();
        let c = save_into(&dir, "1\n00:00:01,000 --> 00:00:02,000\nhello\n", "srt", "../../etc/passwd:").unwrap();
        assert_eq!(a.file_name().unwrap().to_str().unwrap(), "2027-01-01_10-00-00.txt");
        assert_eq!(b.file_name().unwrap().to_str().unwrap(), "2027-01-01_10-00-00-2.txt");
        assert!(c.file_name().unwrap().to_str().unwrap().ends_with(".srt") && !c.to_string_lossy().contains(".."));
        let lib = Library::load(&dir);
        lib.set(&b.display().to_string(), Some(true), Some("جلسه"));
        let all = list(&dir, &lib, None);
        assert_eq!(all.len(), 3);
        assert!(all.iter().any(|t| t.star && t.label == "جلسه" && t.preview == "second"));
        assert_eq!(list(&dir, &lib, Some(&library::norm("FIRST"))).len(), 1);
        assert_eq!(list(&dir, &lib, Some(&library::norm("جلسه"))).len(), 1);
        assert!(read(&dir, &a.display().to_string()).unwrap() == "first");
        assert!(read(&dir, dir.join("nope.txt").display().to_string().as_str()).is_err());
        let _ = std::fs::remove_dir_all(&dir);
    }
}
