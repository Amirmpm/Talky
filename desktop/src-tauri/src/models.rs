//! Model files on disk: validated before they are ever used, downloaded from the official TinyASR sources
//! (Hugging Face, then the GitHub Pages mirror — the same sources and the same pinned sha256 values as the
//! web app). A download is decompressed, magic-checked and, for pinned files, sha256-verified BEFORE it
//! replaces anything on disk; partial downloads go to `<file>.part` and are resumed with HTTP Range.
use crate::manifest::manifest;
use sha2::{Digest, Sha256};
use std::fs::{self, File};
use std::io::{Read, Write};
use std::path::{Path, PathBuf};

pub const MIN_BYTES: u64 = 1 << 20;

pub fn dir() -> PathBuf {
    crate::state::data_dir().join("models")
}

pub fn path_of(name: &str) -> PathBuf {
    dir().join(name)
}

/// The same check as the web app's `magicOk`: an HTML/JSON page (a misconfigured host answering 200 for a
/// missing file) and truncated files are rejected before any hash is computed.
pub fn magic_ok(name: &str, bytes: &[u8]) -> bool {
    if bytes.len() < 8 {
        return false;
    }
    let head = String::from_utf8_lossy(&bytes[..8]).to_string();
    if head.starts_with('<') || head.starts_with('{') {
        return false;
    }
    if name.ends_with(".tzf") {
        return bytes[..3] == *b"TZF" && (b'1'..=b'7').contains(&bytes[3]);
    }
    if name.ends_with(".bin") {
        return head.starts_with("TLID");
    }
    if name.ends_with(".tpar") {
        return head.starts_with("TPAR");
    }
    if name.ends_with(".onnx") {
        return bytes[0] == 0x08;
    }
    true
}

pub fn min_bytes(name: &str) -> u64 {
    if name.ends_with(".tzf") { MIN_BYTES } else { 64 * 1024 }
}

pub fn sha256_hex(bytes: &[u8]) -> String {
    let mut h = Sha256::new();
    h.update(bytes);
    let d = h.finalize();
    d.iter().map(|b| format!("{b:02x}")).collect()
}

/// `Ok(sha256)` when the file is complete and valid; `Err(reason)` otherwise.
pub fn verify(path: &Path, name: &str) -> Result<String, String> {
    let bytes = fs::read(path).map_err(|e| format!("{name}: cannot read: {e}"))?;
    if (bytes.len() as u64) < min_bytes(name) {
        return Err(format!("{name}: too small ({} bytes)", bytes.len()));
    }
    if !magic_ok(name, &bytes) {
        return Err(format!("{name}: not a model file"));
    }
    let sha = sha256_hex(&bytes);
    match manifest().known_sha256.get(name) {
        Some(pin) if !pin.eq_ignore_ascii_case(&sha) => Err(format!("{name}: sha256 mismatch")),
        _ => Ok(sha),
    }
}

/// Is the stored file valid (a bad file is reported, never used)?
pub fn stored(name: &str) -> Result<Option<String>, String> {
    let p = path_of(name);
    if !p.is_file() {
        return Ok(None);
    }
    verify(&p, name).map(Some)
}

/// Downloads `name` from the official sources (in order), validates the decompressed content and stores it
/// atomically. `progress(decompressed_bytes)` is called on the calling thread. Resumes a `.part` file when the
/// server supports ranges.
pub fn download<F: FnMut(u64, u64)>(name: &str, mut progress: F) -> Result<(), String> {
    let m = manifest();
    fs::create_dir_all(dir()).map_err(|e| format!("cannot create the models directory: {e}"))?;
    let part = path_of(&format!("{name}.part"));
    let mut errors = Vec::new();
    for base in [&m.src.hf, &m.src.gh] {
        let url = format!("{base}{name}.gz");
        let mut got = fs::metadata(&part).map(|m| m.len()).unwrap_or(0);
        let mut req = ureq::get(&url).set("User-Agent", "talky-desktop/3.0");
        if got > 0 {
            req = req.set("Range", &format!("bytes={got}-"));
        }
        let resp = match req.call() {
            Ok(r) => r,
            Err(e) => {
                errors.push(format!("{}: {e}", host_of(base)));
                continue;
            }
        };
        let status = resp.status();
        if got > 0 && status != 206 {
            // the server ignored the range: start over
            got = 0;
        }
        let remaining = resp.header("Content-Length").and_then(|v| v.parse::<u64>().ok()).unwrap_or(0);
        let rem_total = if status == 206 { got + remaining } else { remaining };
        if status != 200 && status != 206 {
            errors.push(format!("{}: HTTP {status}", host_of(base)));
            continue;
        }
        let mut file = if status == 206 {
            File::options().append(true).open(&part).map_err(|e| e.to_string())?
        } else {
            File::create(&part).map_err(|e| e.to_string())?
        };
        let mut reader = resp.into_reader();
        let mut buf = vec![0u8; 256 * 1024];
        let mut total = got;
        progress(total, total.max(rem_total));
        loop {
            let n = match reader.read(&mut buf) {
                Ok(0) => break,
                Ok(n) => n,
                Err(e) => {
                    errors.push(format!("{}: {e}", host_of(base)));
                    break;
                }
            };
            if file.write_all(&buf[..n]).is_err() {
                return Err(format!("{name}: cannot write to the models directory"));
            }
            total += n as u64;
            progress(total, total.max(rem_total));
        }
        let raw = fs::read(&part).map_err(|e| e.to_string())?;
        match decode_and_store(name, &raw, &part) {
            Ok(()) => return Ok(()),
            Err(e) => {
                let _ = fs::remove_file(&part);
                errors.push(e);
            }
        }
    }
    Err(format!("{name}: {}", errors.join("; ")))
}

fn host_of(url: &str) -> &str {
    url.trim_start_matches("https://").split('/').next().unwrap_or(url)
}

/// Decompresses gzip when the bytes are gzip (the sources store `.gz` files; a host may also have decoded
/// them), validates and moves the result into place.
fn decode_and_store(name: &str, raw: &[u8], part: &Path) -> Result<(), String> {
    let data: Vec<u8> = if raw.len() > 2 && raw[0] == 0x1f && raw[1] == 0x8b {
        let mut out = Vec::with_capacity(raw.len() * 4);
        let mut gz = flate2::read::GzDecoder::new(raw);
        gz.read_to_end(&mut out).map_err(|e| format!("{name}: corrupt download ({e})"))?;
        out
    } else {
        raw.to_vec()
    };
    if (data.len() as u64) < min_bytes(name) {
        return Err(format!("{name}: download too small ({} bytes)", data.len()));
    }
    if !magic_ok(name, &data) {
        return Err(format!("{name}: the download is not a model file"));
    }
    let sha = sha256_hex(&data);
    if let Some(pin) = manifest().known_sha256.get(name) {
        if !pin.eq_ignore_ascii_case(&sha) {
            return Err(format!("{name}: sha256 mismatch (expected {pin}, got {sha})"));
        }
    }
    let dst = path_of(name);
    let tmp = path_of(&format!("{name}.tmp"));
    fs::write(&tmp, &data).map_err(|e| format!("{name}: cannot write: {e}"))?;
    fs::rename(&tmp, &dst).map_err(|e| format!("{name}: cannot store: {e}"))?;
    let _ = fs::remove_file(part);
    Ok(())
}

pub fn remove(name: &str) -> Result<(), String> {
    for p in [path_of(name), path_of(&format!("{name}.part")), path_of(&format!("{name}.tmp"))] {
        if p.exists() {
            fs::remove_file(&p).map_err(|e| format!("{name}: {e}"))?;
        }
    }
    Ok(())
}

pub fn remove_all() -> Result<(), String> {
    for name in manifest().aux_files().chain(manifest().models.iter().map(|p| p.file.as_str())) {
        remove(name)?;
    }
    Ok(())
}
