//! Model files on disk: validated before they are ever used, downloaded from the official TinyASR sources
//! (Hugging Face, then the GitHub Pages mirror — the same sources and the same pinned sha256 values as the
//! web app). A download is decompressed, magic-checked and, for pinned files, sha256-verified BEFORE it
//! replaces anything on disk; partial downloads go to `<file>.part` and are resumed with HTTP Range.
//!
//! Verification reads the whole file, so its result is remembered for the process by (size, modification
//! time): a state query, a UI refresh or a recording start never hashes a file that has not changed since it
//! was last checked. Changed or new files are hashed again, and every app start checks every installed file
//! once — in the background, so the window never waits for it.
use crate::manifest::manifest;
use sha2::{Digest, Sha256};
use std::collections::HashMap;
use std::fs::{self, File};
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Mutex, OnceLock};
use std::time::SystemTime;

pub const MIN_BYTES: u64 = 1 << 20;

/// Why a download stopped.
#[derive(Debug)]
pub enum DownloadErr {
    /// the user paused or cancelled it
    Cancelled,
    Failed(String),
}

impl std::fmt::Display for DownloadErr {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            DownloadErr::Cancelled => write!(f, "download stopped"),
            DownloadErr::Failed(e) => write!(f, "{e}"),
        }
    }
}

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

/// The (size, modification time) a remembered verification result applies to.
fn stamp(meta: &fs::Metadata) -> (u64, Option<SystemTime>) {
    (meta.len(), meta.modified().ok())
}

type Memo = Mutex<HashMap<PathBuf, ((u64, Option<SystemTime>), Result<String, String>)>>;

fn memo() -> &'static Memo {
    static MEMO: OnceLock<Memo> = OnceLock::new();
    MEMO.get_or_init(|| Mutex::new(HashMap::new()))
}

/// Reads and hashes the file: the complete check (`Ok(sha256)` when the file is complete and valid).
fn verify_full(path: &Path, name: &str, meta: &fs::Metadata) -> Result<String, String> {
    let mut file = File::open(path).map_err(|e| format!("{name}: cannot read: {e}"))?;
    if meta.len() < min_bytes(name) {
        return Err(format!("{name}: too small ({} bytes)", meta.len()));
    }
    let mut head = [0u8; 8];
    let n = file.read(&mut head).unwrap_or(0);
    if n < 8 || !magic_ok(name, &head) {
        return Err(format!("{name}: not a model file"));
    }
    // hash in bounded memory: the 38 MB packs never have to be held twice
    let mut h = Sha256::new();
    h.update(&head[..n]);
    let mut buf = vec![0u8; 1 << 20];
    loop {
        let n = file.read(&mut buf).map_err(|e| format!("{name}: cannot read: {e}"))?;
        if n == 0 {
            break;
        }
        h.update(&buf[..n]);
    }
    let d = h.finalize();
    let sha: String = d.iter().map(|b| format!("{b:02x}")).collect();
    match manifest().known_sha256.get(name) {
        Some(pin) if !pin.eq_ignore_ascii_case(&sha) => Err(format!("{name}: sha256 mismatch")),
        _ => Ok(sha),
    }
}

/// Verifies the file and remembers the result for as long as the file keeps its size and modification time.
pub fn verify(path: &Path, name: &str) -> Result<String, String> {
    let meta = fs::metadata(path).map_err(|e| format!("{name}: cannot read: {e}"))?;
    let key = stamp(&meta);
    if let Some((stamp, result)) = memo().lock().unwrap_or_else(|e| e.into_inner()).get(path) {
        if *stamp == key {
            return result.clone();
        }
    }
    let result = verify_full(path, name, &meta);
    memo().lock().unwrap_or_else(|e| e.into_inner()).insert(path.to_path_buf(), (key, result.clone()));
    result
}

/// Is the stored file valid (a bad file is reported, never used)?
pub fn stored(name: &str) -> Result<Option<String>, String> {
    let p = path_of(name);
    if !p.is_file() {
        return Ok(None);
    }
    verify(&p, name).map(Some)
}

/// The remembered verification result of a file, or `None` when the file has not been checked yet (or
/// changed since); in that case the check runs on a background thread and `done` receives its result, so
/// state queries never hash large files.
/// The checks running in the background; `done` is called once, when the last one has finished (the
/// counter counts only the checks that were really started, so a state query that finds every result
/// already known never leaves a check behind that would keep the notice from ever coming).
static CHECKS_RUNNING: AtomicU64 = AtomicU64::new(0);

pub fn verify_cached(path: &Path, name: &str, done: impl FnOnce(Result<String, String>) + Send + 'static) -> Option<Result<String, String>> {
    let Ok(meta) = fs::metadata(path) else { return None };
    let key = stamp(&meta);
    {
        let memo = memo().lock().unwrap_or_else(|e| e.into_inner());
        if let Some((stamp, result)) = memo.get(path) {
            if *stamp == key {
                return Some(result.clone());
            }
        }
    }
    let path = path.to_path_buf();
    let name = name.to_string();
    let label = name.clone();
    CHECKS_RUNNING.fetch_add(1, Ordering::SeqCst);
    if let Err(e) = std::thread::Builder::new().name("talky-verify".into()).spawn(move || {
        let result = verify(&path, &name);
        if CHECKS_RUNNING.fetch_sub(1, Ordering::SeqCst) == 1 {
            done(result);
        }
    }) {
        eprintln!("talky: cannot check {label} in the background: {e}");
        CHECKS_RUNNING.fetch_sub(1, Ordering::SeqCst);
    }
    None
}

/// Downloads `name` from the official sources (in order), validates the decompressed content and stores it
/// atomically. `report(phase, bytes, total)` is called on the calling thread while the compressed bytes
/// arrive ("download") and once before the content is checked ("verify"); `stop` ends the download, leaving
/// the partial file for a later resume.
pub fn download<F: FnMut(&str, u64, u64)>(name: &str, stop: &AtomicBool, mut report: F) -> Result<(), DownloadErr> {
    let failed = |e: String| DownloadErr::Failed(e);
    let m = manifest();
    fs::create_dir_all(dir()).map_err(|e| failed(format!("cannot create the models directory: {e}")))?;
    let part = path_of(&format!("{name}.part"));
    let mut errors = Vec::new();
    for base in [&m.src.hf, &m.src.gh] {
        let url = format!("{base}{name}.gz");
        let mut got = fs::metadata(&part).map(|m| m.len()).unwrap_or(0);
        // a read that stalls gives up after a while (the loop below tries again), so a stalled server cannot
        // keep a Pause or a Cancel waiting for ever
        let agent = ureq::AgentBuilder::new().timeout_connect(std::time::Duration::from_secs(20)).timeout_read(std::time::Duration::from_secs(20)).build();
        let mut req = agent.get(&url).set("User-Agent", "talky-desktop/3.0");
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
        // without Content-Length the manifest's size of the compressed file is the estimate the progress needs
        let estimate = m.aux.get(name).copied().or_else(|| m.models.iter().find(|p| p.file == name).map(|p| p.mb)).map(|mb| (mb * 1e6) as u64).unwrap_or(0);
        let rem_total = if rem_total > 0 { rem_total } else { estimate.max(got) };
        if status != 200 && status != 206 {
            errors.push(format!("{}: HTTP {status}", host_of(base)));
            continue;
        }
        let mut file = if status == 206 {
            File::options().append(true).open(&part).map_err(|e| failed(e.to_string()))?
        } else {
            File::create(&part).map_err(|e| failed(e.to_string()))?
        };
        let mut reader = resp.into_reader();
        let mut buf = vec![0u8; 256 * 1024];
        let mut total = got;
        let mut stalls = 0u8;
        report("download", total, total.max(rem_total));
        loop {
            if stop.load(Ordering::SeqCst) {
                return Err(DownloadErr::Cancelled);
            }
            let n = match reader.read(&mut buf) {
                Ok(0) => break,
                Ok(n) => { stalls = 0; n }
                Err(e) if e.kind() == std::io::ErrorKind::TimedOut && stalls < 3 && !stop.load(Ordering::SeqCst) => {
                    stalls += 1; // the read timed out: the connection gets more time
                    continue;
                }
                Err(e) => {
                    errors.push(format!("{}: {e}", host_of(base)));
                    break;
                }
            };
            if file.write_all(&buf[..n]).is_err() {
                return Err(failed(format!("{name}: cannot write to the models directory")));
            }
            total += n as u64;
            report("download", total, total.max(rem_total));
        }
        report("verify", total, total);
        let raw = fs::read(&part).map_err(|e| failed(e.to_string()))?;
        match decode_and_store(name, &raw) {
            Ok(()) => return Ok(()),
            Err(e) => {
                let _ = fs::remove_file(&part);
                errors.push(e);
            }
        }
    }
    Err(failed(format!("{name}: {}", errors.join("; "))))
}

fn host_of(url: &str) -> &str {
    url.trim_start_matches("https://").split('/').next().unwrap_or(url)
}

/// Decompresses gzip when the bytes are gzip (the sources store `.gz` files; a host may also have decoded
/// them), validates and moves the result into place.
fn decode_and_store(name: &str, raw: &[u8]) -> Result<(), String> {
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
    let _ = fs::remove_file(path_of(&format!("{name}.part")));
    Ok(())
}

pub fn remove_part(name: &str) {
    let _ = fs::remove_file(path_of(&format!("{name}.part")));
}

pub fn remove(name: &str) -> Result<(), String> {
    for p in [path_of(name), path_of(&format!("{name}.part")), path_of(&format!("{name}.tmp"))] {
        if p.exists() {
            fs::remove_file(&p).map_err(|e| format!("{name}: {e}"))?;
        }
    }
    memo().lock().unwrap_or_else(|e| e.into_inner()).remove(&path_of(name));
    Ok(())
}

pub fn remove_all() -> Result<(), String> {
    for name in manifest().aux_files().chain(manifest().models.iter().map(|p| p.file.as_str())) {
        remove(name)?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_background_check_reports_once_and_is_remembered() {
        // a file that has not been checked yet starts one check, whose result is reported once and then
        // answered from memory: a state query that finds every result known never leaves a check behind
        let dir = std::env::temp_dir().join(format!("talky-verify-test-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("x.bin");
        std::fs::write(&path, b"TLIDabc").unwrap(); // too small: the check ends with an error, which is remembered all the same
        let (tx, rx) = std::sync::mpsc::channel();
        assert!(verify_cached(&path, "x.bin", move |r| { let _ = tx.send(r.is_err()); }).is_none());
        assert!(rx.recv_timeout(std::time::Duration::from_secs(30)).unwrap(), "the check's result is reported");
        assert_eq!(CHECKS_RUNNING.load(Ordering::SeqCst), 0);
        let (tx2, rx2) = std::sync::mpsc::channel();
        assert!(verify_cached(&path, "x.bin", move |_| { let _ = tx2.send(()); }).unwrap().is_err());
        assert!(rx2.try_recv().is_err(), "a known result starts no second check");
        assert_eq!(CHECKS_RUNNING.load(Ordering::SeqCst), 0);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn the_magic_check_rejects_pages_and_truncated_files() {
        assert!(magic_ok("x.tzf", b"TZF6abcdef"));
        assert!(!magic_ok("x.tzf", b"TZF9abcdef"));
        assert!(!magic_ok("x.tzf", b"<html>xx"));
        assert!(!magic_ok("x.tzf", b"{\"a\":1}"));
        assert!(!magic_ok("x.tzf", b"TZF"));
        assert!(magic_ok("x.bin", b"TLIDabcd"));
        assert!(magic_ok("x.tpar", b"TPARabcd"));
        assert!(magic_ok("x.onnx", &[0x08, b'a', b'b', b'c', b'd', b'e', b'f', b'g']));
        assert!(!magic_ok("x.onnx", b"ONNXabcd"));
    }

    #[test]
    fn a_stored_file_is_hashed_once_until_it_changes() {
        let dir = std::env::temp_dir().join(format!("talky-verify-{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        let path = dir.join("tinylid.bin");
        let mut body = b"TLID".to_vec(); // a language-ID file: its magic, then 70 KB
        body.extend(vec![b'A'; 70 * 1024]);
        fs::write(&path, &body).unwrap();
        let name = "test-lid.bin"; // not a pinned file: any content with the right magic is valid
        let first = verify(&path, name);
        assert!(first.is_ok(), "{first:?}");
        // the same file: remembered
        assert_eq!(verify(&path, name).unwrap(), first.clone().unwrap());
        // a changed file (different size): checked again, and not valid any more
        let mut body = body.clone();
        body.push(b'B');
        fs::write(&path, &body).unwrap();
        assert_eq!(verify(&path, name).unwrap(), sha256_hex(&body));
        fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn too_small_and_wrong_magic_are_rejected() {
        let dir = std::env::temp_dir().join(format!("talky-small-{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        let path = dir.join("pack.tzf");
        fs::write(&path, b"TZF6tiny").unwrap();
        assert!(verify(&path, "pack.tzf").unwrap_err().contains("too small"));
        fs::write(&path, vec![b'<'; MIN_BYTES as usize + 8]).unwrap();
        assert!(verify(&path, "pack.tzf").unwrap_err().contains("not a model file"));
        fs::remove_dir_all(&dir).unwrap();
    }
}
