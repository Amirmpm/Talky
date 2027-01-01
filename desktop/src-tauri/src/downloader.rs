//! Model downloads the user asked for, one at a time on a background thread. A download can be paused (its
//! partial file is kept and resumed later with HTTP Range), cancelled (the partial file is removed) and
//! retried; its progress and state reach the window as `progress` and `download-state` messages. Nothing in
//! the app downloads a model on its own: a recording that needs a file which is not installed stops with a
//! `need-model` message instead (see `recorder::require_pack`).
use crate::manifest::Manifest;
use crate::models::{self, DownloadErr};
use crate::state::{AppState, Msg};
use std::collections::HashMap;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Arc, Mutex};
use tauri::{AppHandle, Emitter, Manager};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Status {
    /// waiting for the running download to finish
    Queued,
    Downloading,
    /// decompressing and checking the downloaded bytes before they replace anything
    Verifying,
    /// stopped by the user; the partial file is kept for a later resume
    Paused,
    Failed,
    Done,
    Cancelled,
}

impl Status {
    pub fn as_str(self) -> &'static str {
        match self {
            Status::Queued => "queued",
            Status::Downloading => "downloading",
            Status::Verifying => "verifying",
            Status::Paused => "paused",
            Status::Failed => "failed",
            Status::Done => "done",
            Status::Cancelled => "cancelled",
        }
    }
    fn active(self) -> bool {
        matches!(self, Status::Queued | Status::Downloading | Status::Verifying)
    }
}

/// One language pack download (its auxiliary files included), keyed by the pack file.
pub struct Transfer {
    /// set to stop the download: paused keeps the partial file, cancelled removes it
    stop: Arc<AtomicBool>,
    discard: AtomicBool,
    status: Mutex<Status>,
    error: Mutex<String>,
    /// the file being downloaded right now
    file: Mutex<String>,
    pub bytes: AtomicU64,
    pub total: AtomicU64,
}

impl Transfer {
    fn new() -> Arc<Transfer> {
        Arc::new(Transfer {
            stop: Arc::new(AtomicBool::new(false)),
            discard: AtomicBool::new(false),
            status: Mutex::new(Status::Queued),
            error: Mutex::new(String::new()),
            file: Mutex::new(String::new()),
            bytes: AtomicU64::new(0),
            total: AtomicU64::new(0),
        })
    }
    pub fn status(&self) -> Status {
        *self.status.lock().unwrap_or_else(|e| e.into_inner())
    }
    pub fn error(&self) -> String {
        self.error.lock().unwrap_or_else(|e| e.into_inner()).clone()
    }
    pub fn file(&self) -> String {
        self.file.lock().unwrap_or_else(|e| e.into_inner()).clone()
    }
    fn set(&self, app: &AppHandle, pack: &str, status: Status) {
        *self.status.lock().unwrap_or_else(|e| e.into_inner()) = status;
        let error = if status == Status::Failed { self.error() } else { String::new() };
        let _ = app.emit("talky", Msg::download_state(pack, status.as_str(), &error));
    }
}

/// The downloads and the single thread that runs them.
#[derive(Default)]
pub struct Queue {
    transfers: Mutex<HashMap<String, Arc<Transfer>>>,
    queue: Mutex<Vec<String>>,
    worker: Mutex<Option<std::thread::JoinHandle<()>>>,
}

/// Starts the download of a language pack (with its auxiliary files), or resumes or retries one that was
/// paused or failed; a download already on its way is left alone.
pub fn start(app: &AppHandle, file: &str) -> Result<(), String> {
    let m = crate::manifest::manifest();
    m.pack_of_file(file).ok_or_else(|| format!("unknown model {file}"))?;
    let state = app.state::<AppState>();
    let queue = state.downloads.lock().unwrap_or_else(|e| e.into_inner());
    let transfer = {
        let mut transfers = queue.transfers.lock().unwrap_or_else(|e| e.into_inner());
        match transfers.get(file) {
            Some(t) if t.status().active() => return Ok(()),
            Some(t) => {
                t.stop.store(false, Ordering::SeqCst);
                t.discard.store(false, Ordering::SeqCst);
                t.bytes.store(0, Ordering::SeqCst);
                t.total.store(0, Ordering::SeqCst);
                t.clone()
            }
            None => {
                let t = Transfer::new();
                transfers.insert(file.to_string(), t.clone());
                t
            }
        }
    };
    transfer.set(app, file, Status::Queued);
    queue.queue.lock().unwrap_or_else(|e| e.into_inner()).push(file.to_string());
    let mut worker = queue.worker.lock().unwrap_or_else(|e| e.into_inner());
    if worker.as_ref().map(|w| w.is_finished()).unwrap_or(true) {
        let handle = app.clone();
        *worker = Some(std::thread::Builder::new().name("talky-downloads".into()).spawn(move || work(&handle)).map_err(|e| format!("cannot start the download thread: {e}"))?);
    }
    Ok(())
}

fn work(app: &AppHandle) {
    loop {
        // The queue's lock is held only while the next download is taken, never while one runs. Held through
        // `run`, it froze the window for a whole download (every state query waits for that lock) and, once
        // the download finished, `run`'s own access to the queue deadlocked with it for good.
        let next = {
            let state = app.state::<AppState>();
            let queue = state.downloads.lock().unwrap_or_else(|e| e.into_inner());
            let next = queue.queue.lock().unwrap_or_else(|e| e.into_inner()).pop();
            let transfer = next.as_ref().and_then(|f| queue.transfers.lock().unwrap_or_else(|e| e.into_inner()).get(f).cloned());
            match (next, transfer) {
                (Some(file), Some(transfer)) => Some((file, transfer)),
                _ => {
                    *queue.worker.lock().unwrap_or_else(|e| e.into_inner()) = None; // idle: the next start() spawns a new thread
                    None
                }
            }
        };
        let Some((file, transfer)) = next else { return };
        run(app, &file, &transfer);
    }
}

/// Downloads every file of the pack that is not stored yet, one after the other, following the transfer's
/// stop flag between the files and inside the download loop.
fn run(app: &AppHandle, pack_file: &str, transfer: &Transfer) {
    let m = crate::manifest::manifest();
    let Some(pack) = m.pack_of_file(pack_file) else { return };
    transfer.set(app, pack_file, Status::Downloading);
    let outcome = ensure_pack(m, pack, &transfer.stop, &|phase, name, bytes, total| {
        *transfer.file.lock().unwrap_or_else(|e| e.into_inner()) = name.to_string();
        transfer.bytes.store(bytes, Ordering::Relaxed);
        transfer.total.store(total, Ordering::Relaxed);
        if phase == "verify" {
            transfer.set(app, pack_file, Status::Verifying);
        }
        let _ = app.emit("talky", Msg::progress(name, bytes, total));
    });
    let status = match outcome {
        Ok(()) => Status::Done,
        Err(DownloadErr::Cancelled) => {
            // a partial file of the interrupted download is only kept for a pause
            if !transfer.discard.load(Ordering::SeqCst) {
                Status::Paused
            } else {
                for name in m.files_for(pack) {
                    models::remove_part(&name);
                }
                Status::Cancelled
            }
        }
        Err(DownloadErr::Failed(e)) => {
            *transfer.error.lock().unwrap_or_else(|e| e.into_inner()) = e;
            Status::Failed
        }
    };
    transfer.set(app, pack_file, status);
    if matches!(status, Status::Done | Status::Cancelled) {
        let state = app.state::<AppState>();
        state.downloads.lock().unwrap_or_else(|e| e.into_inner()).transfers.lock().unwrap_or_else(|e| e.into_inner()).remove(pack_file);
    }
    let _ = app.emit("talky", Msg::models_changed());
}

/// Pauses the download: the partial file stays and the download continues from it when resumed.
pub fn pause(app: &AppHandle, file: &str) {
    stop(app, file, false);
}

/// Cancels the download and removes its partial files.
pub fn cancel(app: &AppHandle, file: &str) {
    stop(app, file, true);
}

fn stop(app: &AppHandle, file: &str, discard: bool) {
    let state = app.state::<AppState>();
    let transfer = state.downloads.lock().unwrap_or_else(|e| e.into_inner()).transfers.lock().unwrap_or_else(|e| e.into_inner()).get(file).cloned();
    if let Some(t) = transfer {
        t.discard.store(discard, Ordering::SeqCst);
        t.stop.store(true, Ordering::SeqCst);
    }
}

/// Stops any download of the pack and forgets it (before its files are removed).
pub fn forget(app: &AppHandle, file: &str) {
    let state = app.state::<AppState>();
    let transfer = state.downloads.lock().unwrap_or_else(|e| e.into_inner()).transfers.lock().unwrap_or_else(|e| e.into_inner()).remove(file);
    if let Some(t) = transfer {
        t.discard.store(true, Ordering::SeqCst);
        t.stop.store(true, Ordering::SeqCst);
    }
}

/// The transfers and their states, for the window: (pack file, status, file, bytes, total, error).
pub fn snapshot(app: &AppHandle) -> Vec<(String, Status, String, u64, u64, String)> {
    app.state::<AppState>()
        .downloads
        .lock()
        .unwrap_or_else(|e| e.into_inner())
        .transfers
        .lock()
        .unwrap_or_else(|e| e.into_inner())
        .iter()
        .map(|(f, t)| (f.clone(), t.status(), t.file(), t.bytes.load(Ordering::Relaxed), t.total.load(Ordering::Relaxed), t.error()))
        .collect()
}

/// Downloads every file of `pack` that is not stored yet.
pub fn ensure_pack<F: Fn(&str, &str, u64, u64)>(m: &Manifest, pack: usize, stop: &AtomicBool, report: &F) -> Result<(), DownloadErr> {
    for name in m.files_for(pack) {
        if stop.load(Ordering::SeqCst) {
            return Err(DownloadErr::Cancelled);
        }
        match models::stored(name.as_str()) {
            Ok(Some(_)) => continue,
            Ok(None) => {}
            Err(e) => return Err(DownloadErr::Failed(e)), // a damaged file is reported, never replaced silently
        }
        report("download", name.as_str(), 0, 0);
        models::download(&name, stop, |phase, bytes, total| report(phase, name.as_str(), bytes, total))?;
    }
    Ok(())
}
