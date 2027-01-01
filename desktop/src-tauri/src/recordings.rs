//! The recordings the user keeps: WAV files in the recordings folder (the default one inside the app's
//! data directory, or a folder chosen in Settings). They are listed for the Voices view, played through
//! `read_wav`, transcribed again through `transcribe_file` and deleted here; nothing outside the folder
//! is reached through these commands.
use serde::Serialize;
use std::path::{Path, PathBuf};

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct RecordingInfo {
    pub name: String,
    pub path: String,
    pub bytes: u64,
    /// seconds of audio (0 when the file's header cannot be read)
    pub secs: f64,
    /// last modification (unix milliseconds)
    pub modified: u64,
    /// starred in the library
    pub star: bool,
    /// the label the user gave it
    pub label: String,
    /// the language of the recording ("" when not recorded)
    pub lang: String,
}

/// The length of a WAV file from its header: the data chunk's size over the bytes a second takes.
fn wav_secs(bytes: &[u8]) -> Option<f64> {
    if bytes.len() < 12 || &bytes[..4] != b"RIFF" || &bytes[8..12] != b"WAVE" {
        return None;
    }
    let u32at = |p: usize| -> Option<u32> { bytes.get(p..p + 4).and_then(|b| b.try_into().ok()).map(u32::from_le_bytes) };
    let u16at = |p: usize| -> Option<u16> { bytes.get(p..p + 2).and_then(|b| b.try_into().ok()).map(u16::from_le_bytes) };
    let mut pos = 12;
    let (mut rate, mut channels, mut bits) = (0u32, 0u16, 0u16);
    while pos + 8 <= bytes.len() {
        let id = &bytes[pos..pos + 4];
        let size = u32at(pos + 4)? as usize;
        let body = pos + 8;
        if id == b"fmt " {
            channels = u16at(body + 2)?;
            rate = u32at(body + 4)?;
            bits = u16at(body + 14).unwrap_or(16);
        } else if id == b"data" {
            let per_sec = rate as u64 * channels as u64 * (bits as u64 / 8).max(1);
            if per_sec == 0 {
                return None;
            }
            let data = if size == 0 || size == 0xFFFF_FFFF { bytes.len().saturating_sub(body) } else { size.min(bytes.len().saturating_sub(body)) };
            return Some(data as f64 / per_sec as f64);
        }
        pos = body + size + (size & 1);
    }
    None
}

/// The WAV files of the folder, newest first; with a query (already normalised) only the recordings whose
/// name, label or remembered transcript matches.
pub fn list(dir: &Path, lib: &crate::library::Library, q: Option<&str>) -> Vec<RecordingInfo> {
    let Ok(entries) = std::fs::read_dir(dir) else { return Vec::new() };
    let mut out: Vec<RecordingInfo> = entries
        .flatten()
        .filter(|e| e.path().extension().map(|x| x.eq_ignore_ascii_case("wav")).unwrap_or(false))
        .filter_map(|e| {
            let meta = e.metadata().ok()?;
            if !meta.is_file() {
                return None;
            }
            let key = e.path().display().to_string();
            let entry = lib.entry(&key);
            if let Some(q) = q {
                if !crate::library::matches(&entry, &e.file_name().to_string_lossy(), q) {
                    return None;
                }
            }
            let secs = std::fs::File::open(e.path()).ok().and_then(|mut f| {
                use std::io::Read;
                let mut head = [0u8; 128];
                let n = f.read(&mut head).unwrap_or(0);
                wav_secs(&head[..n])
            })
            .unwrap_or(0.0);
            let modified = meta.modified().ok().and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok()).map(|d| d.as_millis() as u64).unwrap_or(0);
            Some(RecordingInfo { name: e.file_name().to_string_lossy().to_string(), path: key, bytes: meta.len(), secs, modified, star: entry.star, label: entry.label, lang: entry.lang.clone() })
        })
        .collect();
    out.sort_by(|a, b| b.modified.cmp(&a.modified).then_with(|| b.name.cmp(&a.name)));
    out
}

/// A path inside `dir` and nowhere else (the file names come from the listing, this guards against
/// anything else reaching `delete` or `read_wav`).
pub fn inside(dir: &Path, path: &str) -> Option<PathBuf> {
    let p = Path::new(path);
    if !p.is_absolute() || p.components().any(|c| matches!(c, std::path::Component::ParentDir)) {
        return None;
    }
    if p.starts_with(dir) && p != dir {
        Some(p.to_path_buf())
    } else {
        None
    }
}
