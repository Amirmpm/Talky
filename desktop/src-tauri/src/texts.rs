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
    /// the language of the text ("" when not recorded)
    pub lang: String,
}

/// The kinds a text of the folder can have: the extension, lower-case ("" = not a text).
pub fn kind_of(path: &Path) -> &'static str {
    match path.extension().and_then(|x| x.to_str()).map(|x| x.to_ascii_lowercase()).as_deref() {
        Some("txt") => "txt",
        Some("md") => "md",
        Some("json") => "json",
        Some("srt") => "srt",
        Some("vtt") => "vtt",
        Some("docx") => "docx",
        _ => "",
    }
}

fn is_text(path: &Path) -> bool {
    !kind_of(path).is_empty()
}

fn xml_escape(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for c in s.chars() {
        match c {
            '&' => out.push_str("&amp;"),
            '<' => out.push_str("&lt;"),
            '>' => out.push_str("&gt;"),
            '"' => out.push_str("&quot;"),
            '\'' => out.push_str("&apos;"),
            c if (c as u32) < 0x20 && c != '\t' && c != '\n' => {}
            c => out.push(c),
        }
    }
    out
}

/// A ZIP archive of stored (uncompressed) entries: what a Word file is.
fn zip_stored(entries: &[(&str, &[u8])]) -> Vec<u8> {
    let mut out = Vec::new();
    let mut central = Vec::new();
    for (name, data) in entries {
        let mut crc = flate2::Crc::new();
        crc.update(data);
        let (n, len) = (name.len() as u16, data.len() as u32);
        let offset = out.len() as u32;
        // signature, version needed, flags, method, time, date
        out.extend_from_slice(&[0x50, 0x4b, 0x03, 0x04, 20, 0, 0, 0, 0, 0, 0, 0, 0, 0]);
        out.extend_from_slice(&crc.sum().to_le_bytes());
        out.extend_from_slice(&len.to_le_bytes());
        out.extend_from_slice(&len.to_le_bytes());
        out.extend_from_slice(&n.to_le_bytes());
        out.extend_from_slice(&0u16.to_le_bytes());
        out.extend_from_slice(name.as_bytes());
        out.extend_from_slice(data);
        // signature, version made by, version needed, flags, method, time, date
        central.extend_from_slice(&[0x50, 0x4b, 0x01, 0x02, 20, 0, 20, 0, 0, 0, 0, 0, 0, 0, 0, 0]);
        central.extend_from_slice(&crc.sum().to_le_bytes());
        central.extend_from_slice(&len.to_le_bytes());
        central.extend_from_slice(&len.to_le_bytes());
        central.extend_from_slice(&n.to_le_bytes());
        central.extend_from_slice(&[0; 12]); // no extra field, comment, disk number or attributes
        central.extend_from_slice(&offset.to_le_bytes());
        central.extend_from_slice(name.as_bytes());
    }
    let cd_offset = out.len() as u32;
    out.extend_from_slice(&central);
    out.extend_from_slice(&[0x50, 0x4b, 0x05, 0x06, 0, 0, 0, 0]);
    out.extend_from_slice(&(entries.len() as u16).to_le_bytes());
    out.extend_from_slice(&(entries.len() as u16).to_le_bytes());
    out.extend_from_slice(&(central.len() as u32).to_le_bytes());
    out.extend_from_slice(&cd_offset.to_le_bytes());
    out.extend_from_slice(&0u16.to_le_bytes());
    out
}

/// A Word document (.docx) of the paragraphs; right-to-left paragraphs are marked so Word lays them out
/// correctly. No library is needed: a .docx is a ZIP of four small XML files.
pub fn docx(paras: &[(String, bool)]) -> Vec<u8> {
    let mut body = String::new();
    for (text, rtl) in paras {
        let esc = xml_escape(text);
        if esc.is_empty() {
            body.push_str("<w:p/>");
            continue;
        }
        let (dir, run_dir, align) = if *rtl { ("<w:bidi/>", "<w:rtl/>", "<w:jc w:val=\"both\"/>") } else { ("", "", "") };
        body.push_str(&format!(
            "<w:p><w:pPr>{dir}{align}</w:pPr><w:r><w:rPr><w:rFonts w:ascii=\"Vazirmatn\" w:hAnsi=\"Vazirmatn\" w:cs=\"Vazirmatn\"/>{run_dir}</w:rPr><w:t xml:space=\"preserve\">{esc}</w:t></w:r></w:p>"
        ));
    }
    let document = format!(
        "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?><w:document xmlns:w=\"http://schemas.openxmlformats.org/wordprocessingml/2006/main\"><w:body>{body}<w:sectPr><w:pgSz w:w=\"11906\" w:h=\"16838\"/><w:pgMar w:top=\"1134\" w:right=\"1134\" w:bottom=\"1134\" w:left=\"1134\" w:header=\"708\" w:footer=\"708\" w:gutter=\"0\"/></w:sectPr></w:body></w:document>"
    );
    let types = "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?><Types xmlns=\"http://schemas.openxmlformats.org/package/2006/content-types\"><Default Extension=\"rels\" ContentType=\"application/vnd.openxmlformats-package.relationships+xml\"/><Default Extension=\"xml\" ContentType=\"application/xml\"/><Override PartName=\"/word/document.xml\" ContentType=\"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml\"/></Types>";
    let rels = "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?><Relationships xmlns=\"http://schemas.openxmlformats.org/package/2006/relationships\"><Relationship Id=\"rId1\" Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument\" Target=\"word/document.xml\"/></Relationships>";
    zip_stored(&[("[Content_Types].xml", types.as_bytes()), ("_rels/.rels", rels.as_bytes()), ("word/document.xml", document.as_bytes())])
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
            if !path.is_file() || e.file_name().to_string_lossy() == "library.json" {
                return None; // the library of stars and labels is not a text
            }
            let key = path.display().to_string();
            let entry = lib.entry(&key);
            let bytes = std::fs::read(&path).ok()?;
            let kind = kind_of(&path);
            if kind == "docx" {
                // a Word file is listed, not previewed: its text is inside the document's XML
                let modified = meta.modified().ok().and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok()).map(|d| d.as_millis() as u64).unwrap_or(0);
                let key0 = path.display().to_string();
                let entry0 = lib.entry(&key0);
                let info = TextInfo {
                    name: e.file_name().to_string_lossy().to_string(),
                    path: key0,
                    bytes: meta.len(),
                    modified,
                    star: entry0.star,
                    label: entry0.label,
                    lang: entry0.lang.clone(),
                    kind: "docx".into(),
                    preview: "(DOCX)".into(),
                };
                return Some(info);
            }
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
                lang: entry.lang.clone(),
                kind: kind.into(),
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

/// Writes `bytes` into the folder as `<stem>.<ext>` (one of the text kinds; anything else is a TXT); a
/// second file of the same second gets "-2" and so on.
pub fn save_into(dir: &Path, bytes: &[u8], ext: &str, stem: &str) -> Result<PathBuf, String> {
    std::fs::create_dir_all(dir).map_err(|e| format!("cannot create the texts folder: {e}"))?;
    let base = safe_stem(stem);
    let ext = {
        let e = ext.to_ascii_lowercase();
        let ok = matches!(e.as_str(), "txt" | "md" | "json" | "srt" | "vtt" | "docx");
        if ok { e } else { "txt".to_string() }
    };
    let mut path = dir.join(format!("{base}.{ext}"));
    let mut n = 2;
    while path.exists() {
        path = dir.join(format!("{base}-{n}.{ext}"));
        n += 1;
    }
    std::fs::write(&path, bytes).map_err(|e| format!("{}: {e}", path.display()))?;
    Ok(path)
}

/// Reads a text of the folder (and nothing elsewhere).
pub fn read(dir: &Path, path: &str) -> Result<String, String> {
    let p = crate::recordings::inside(dir, path).ok_or("only the texts of the texts folder can be read")?;
    if kind_of(&p) == "docx" {
        return Err("a Word file cannot be opened as text here".into());
    }
    if !is_text(&p) {
        return Err("only TXT, Markdown, JSON, SRT and VTT files are texts".into());
    }
    let bytes = std::fs::read(&p).map_err(|e| format!("{}: {e}", p.display()))?;
    Ok(String::from_utf8_lossy(&bytes).to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_word_file_is_a_zip_with_the_paragraphs_and_their_direction() {
        let bytes = docx(&[("Hello & <world>".into(), false), ("سلام دنیا".into(), true), ("".into(), false)]);
        assert!(bytes.starts_with(&[0x50, 0x4b, 0x03, 0x04]));
        let text = String::from_utf8_lossy(&bytes);
        for needle in ["[Content_Types].xml", "_rels/.rels", "word/document.xml", "Hello &amp; &lt;world&gt;", "سلام دنیا", "<w:bidi/>", "<w:rtl/>"] {
            assert!(text.contains(needle), "{needle} missing");
        }
        // the end of the central directory says three entries
        assert_eq!(&bytes[bytes.len() - 12..bytes.len() - 10], &3u16.to_le_bytes(), "the end record counts the entries");
        assert_eq!(&bytes[bytes.len() - 22..bytes.len() - 18], &[0x50, 0x4b, 0x05, 0x06]);
        let dir = std::env::temp_dir().join(format!("talky-docx-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let p = save_into(&dir, &bytes, "docx", "doc").unwrap();
        assert!(p.file_name().unwrap().to_str().unwrap().ends_with(".docx"));
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn saving_names_by_the_stamp_and_never_overwrites() {
        let dir = std::env::temp_dir().join(format!("talky-texts-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let a = save_into(&dir, b"first", "txt", "2027-01-01_10-00-00").unwrap();
        let b = save_into(&dir, b"second", "txt", "2027-01-01_10-00-00").unwrap();
        let c = save_into(&dir, "1\n00:00:01,000 --> 00:00:02,000\nhello\n".as_bytes(), "srt", "../../etc/passwd:").unwrap();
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
