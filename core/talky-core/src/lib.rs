//! talky-core: the native speech-to-text core that Talky's desktop (Tauri) and Android (JNI) apps share.
//!
//! It wraps the [tinyasr](https://github.com/dkaraush/tinyasr) engine — the library the web app's WebAssembly
//! binaries were built from — with what the apps need around it:
//!
//! - [`Engine`]: the models of one directory (`tinylid.bin`, `silero_vad.onnx`, `tinypar.tpar` and the `.tzf`
//!   recognizer packs), loaded once and shared: spoken language identification ([`Engine::lid_detect`]), whole-file
//!   transcription with progress ([`Engine::transcribe_file`]) and live sessions ([`Engine::session`]).
//! - [`Session`]: live audio in, events out, exactly the web worker's events: final `commit` words, a `partial` text
//!   that replaces the previous one, end-of-turn probabilities ([`json::events_json`] writes them as the JSON the
//!   worker posts).
//! - [`audio`]: microphones and files to the engine's format (16 kHz mono f32): a resampler from any rate and
//!   channel count, 16-bit PCM input, WAV output.
//! - [`ffi`]: the same as a C ABI (`include/talky_core.h`) for hosts that link a library.
//!
//! Audio is mono f32 at 16 kHz in [-1, 1], one language per recognition (tinylid picks it: the engine never guesses).
//!
//! ```no_run
//! use talky_core::{Engine, Error, audio::Resampler};
//! # fn run(speech: &[f32], mic_48k: Vec<Vec<f32>>) -> Result<(), Error> {
//! let engine = Engine::new("models")?;                    // tinylid.bin, silero_vad.onnx, tinypar.tpar
//! engine.set_threads(4)?;
//! let id = engine.load_model("models/en-ru-uk.tzf")?;    // again: the same id
//! let lang = engine.lid_detect(speech, &["en", "ru", "uk"])?.map_or_else(|| "en".to_string(), |(l, _)| l);
//! let mut session = engine.session(id, &lang, 1)?;        // beam 1: greedy, as the web app
//! let mut rs = Resampler::new(48000.0, 1)?;
//! for chunk in mic_48k {                                  // interleaved frames from the microphone
//!     let mut out = vec![0.0; rs.expected(chunk.len())];
//!     let n = rs.process(&chunk, chunk.len(), &mut out)?;
//!     for _event in session.push(&out[..n]) { /* commit, partial, eou */ }
//! }
//! # let _ = (session.lang(), session.chunk_ms());
//! # let _ = session.finish();
//! # Ok(()) }
//! ```

#![warn(missing_docs)]

use std::ffi::CString;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex, MutexGuard};

use tinyasr::lid;
use tinyasr::{Event, Models, Options, Session as AsrSession, Transcription, Word, DEFAULT_BEAM};

pub mod audio;
pub mod ffi;
pub mod json;

/// Version of this crate's ABI (the C API of `include/talky_core.h`): 1.
pub const VERSION: u32 = 1;

/// Sample rate of all audio the engine takes (Hz).
pub const SAMPLE_RATE: u32 = tinyasr::SAMPLE_RATE;

/// Beam width of the full-context passes unless a host sets one; 1 is greedy (the web app's choice).
pub const DEFAULT_BEAM_WIDTH: usize = DEFAULT_BEAM;

/// How sure tinylid must be for [`Engine::lid_detect_sure`] to say "sure": the probability of the best language
/// among the candidates (the bar the web app switches languages on). Below it the likeliest answer is still given.
pub const LID_SURE_P: f32 = 0.8;

/// Error codes of the C ABI ([`Error::code`]).
pub const TC_OK: i32 = 0;
/// A NULL or otherwise invalid argument ([`Error::Arg`]).
pub const TC_ERR_ARG: i32 = -1;
/// A file could not be read or written ([`Error::Io`]).
pub const TC_ERR_IO: i32 = -2;
/// A model file could not be loaded ([`Error::Model`]).
pub const TC_ERR_MODEL: i32 = -3;
/// The language is missing, a list, or one the model lacks ([`Error::Lang`]).
pub const TC_ERR_LANG: i32 = -4;
/// The call conflicts with what is running ([`Error::State`]).
pub const TC_ERR_STATE: i32 = -5;
/// A buffer is too small ([`Error::TooSmall`]).
pub const TC_ERR_TOOSMALL: i32 = -6;
/// A Rust panic inside the library ([`Error::Panic`]); the process is fine.
pub const TC_ERR_PANIC: i32 = -99;

/// What went wrong; the C ABI reports `code` and the text.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Error {
    /// An invalid argument (NULL, empty, out of range).
    Arg(String),
    /// Reading or writing a file.
    Io(String),
    /// Loading a model file.
    Model(String),
    /// The language of a recognition.
    Lang(String),
    /// The engine's state does not allow the call (a model in use).
    State(String),
    /// A buffer is too small; the value is the size needed (samples, or bytes for text).
    TooSmall(usize),
    /// A panic inside the library, caught at the C ABI.
    Panic(String),
}

impl Error {
    /// The C ABI's code for this error.
    pub fn code(&self) -> i32 {
        match self {
            Error::Arg(_) => TC_ERR_ARG,
            Error::Io(_) => TC_ERR_IO,
            Error::Model(_) => TC_ERR_MODEL,
            Error::Lang(_) => TC_ERR_LANG,
            Error::State(_) => TC_ERR_STATE,
            Error::TooSmall(_) => TC_ERR_TOOSMALL,
            Error::Panic(_) => TC_ERR_PANIC,
        }
    }
}

impl std::fmt::Display for Error {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Error::Arg(m) => write!(f, "bad argument: {m}"),
            Error::Io(m) => write!(f, "i/o: {m}"),
            Error::Model(m) => write!(f, "model: {m}"),
            Error::Lang(m) => write!(f, "language: {m}"),
            Error::State(m) => write!(f, "state: {m}"),
            Error::TooSmall(n) => write!(f, "buffer too small: {n} needed"),
            Error::Panic(m) => write!(f, "internal error: {m}"),
        }
    }
}

impl std::error::Error for Error {}

/// Settings of a live session.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct SessionOptions {
    /// Beam width of the full-context passes: 0 the default (4), 1 greedy (fastest; streaming text is always greedy).
    pub beam: u32,
    /// Save CPU on low / mid-range devices: a shorter window for the end-of-turn head, fewer re-decodes.
    pub low_cpu: bool,
}

impl Default for SessionOptions {
    fn default() -> SessionOptions {
        SessionOptions { beam: 0, low_cpu: false }
    }
}

/// The last error of an engine and its sessions, shared between them.
type SharedError = Arc<Mutex<CString>>;

/// A loaded recognizer pack.
struct Loaded {
    path: PathBuf,
    models: Arc<Models>,
    langs: Vec<String>,
}

/// The models of one directory, ready for recognition in any language they cover.
///
/// One engine serves any number of sessions and transcriptions, also from several threads at once: loading and
/// unloading models is serialized inside, a session keeps the model it runs on alive for as long as it lives, and
/// the engine's other calls take the models as shared, read-only data (as tinyasr allows). The exceptions are
/// [`Engine::set_threads`], which refuses a model a session still uses, and the per-thread buffer a
/// [`Engine::transcribe_file`] result lives in.
pub struct Engine {
    models_dir: PathBuf,
    vad_path: PathBuf,
    para_path: Option<PathBuf>,
    lid: Mutex<lid::Model>,
    threads: AtomicUsize,
    models: Mutex<Vec<Option<Loaded>>>,
    last_error: SharedError,
}

#[allow(dead_code)]
fn assert_send_sync<T: Send + Sync>(_: T) {}

/// tinyasr's models are shared between threads (sessions on several threads, `&'static` in the C ABI): checked here.
#[allow(dead_code)]
fn assert_models_shareable(models: Models, lid: lid::Model) {
    assert_send_sync(models);
    assert_send_sync(lid);
}

fn lock<T>(m: &Mutex<T>) -> MutexGuard<'_, T> {
    m.lock().unwrap_or_else(|e| e.into_inner())
}

fn beam_width(beam: u32) -> usize {
    if beam == 0 { DEFAULT_BEAM } else { beam as usize }
}

/// Calls `progress` with the share of `total` samples decoded when it moved by at least 1% (or reached 1).
fn report(t: &Transcription<'_>, total: usize, last_done: &mut f32, progress: &mut dyn FnMut(f32)) {
    let done = if total == 0 { 1.0 } else { (t.position() * SAMPLE_RATE as f32 / total as f32).min(1.0) };
    if done - *last_done >= 0.01 || done >= 1.0 {
        *last_done = done;
        progress(done);
    }
}

impl Engine {
    /// Loads `tinylid.bin` from `models_dir` (required: language identification) and remembers where
    /// `silero_vad.onnx` (given to tinylid now, and to every recognizer pack when it is loaded) and `tinypar.tpar`
    /// (optional: paragraph formatting) live.
    pub fn new(models_dir: impl AsRef<Path>) -> Result<Engine, Error> {
        let dir = models_dir.as_ref().to_path_buf();
        if dir.as_os_str().is_empty() {
            return Err(Error::Arg("the models directory is empty".into()));
        }
        if !dir.is_dir() {
            return Err(Error::Io(format!("{}: not a directory", dir.display())));
        }
        let lid_path = dir.join("tinylid.bin");
        let mut lid = lid::Model::from_file(&lid_path).map_err(|e| Error::Model(format!("{}: {e}", lid_path.display())))?;
        let vad_path = dir.join("silero_vad.onnx");
        // tinylid hears only the speech Silero finds when it has the VAD; without it (no file yet), it hears
        // everything, and loading a recognizer pack reports a missing or bad file.
        if let Ok(bytes) = std::fs::read(&vad_path) {
            let _ = lid.set_vad(&bytes);
        }
        let para = dir.join("tinypar.tpar");
        let para_path = para.is_file().then_some(para);
        Ok(Engine {
            models_dir: dir,
            vad_path,
            para_path,
            lid: Mutex::new(lid),
            threads: AtomicUsize::new(1),
            models: Mutex::new(Vec::new()),
            last_error: Arc::new(Mutex::new(CString::default())),
        })
    }

    /// The directory the models are loaded from.
    pub fn models_dir(&self) -> &Path {
        &self.models_dir
    }

    /// Threads the engine's bigger steps (matrix products, attention heads) are split over; 1 (the default) runs
    /// everything on the calling thread. The count of the fastest cores is the right number (see the README). Applied
    /// to tinylid and to the packs loaded later; to a loaded pack only while no session uses it, else
    /// [`Error::State`] and nothing changes.
    pub fn set_threads(&self, threads: usize) -> Result<(), Error> {
        let n = threads.max(1);
        let mut reg = lock(&self.models);
        let busy: Vec<String> = reg
            .iter()
            .flatten()
            .filter(|l| Arc::strong_count(&l.models) != 1)
            .map(|l| l.path.display().to_string())
            .collect();
        if !busy.is_empty() {
            return Err(Error::State(format!("threads: a session still uses {}; stop it first", busy.join(", "))));
        }
        for m in reg.iter_mut().flatten() {
            if let Some(m) = Arc::get_mut(&mut m.models) {
                m.set_threads(n);
            }
        }
        drop(reg);
        lock(&self.lid).set_threads(n);
        self.threads.store(n, Ordering::Relaxed);
        Ok(())
    }

    /// The thread count set with [`Engine::set_threads`].
    pub fn threads(&self) -> usize {
        self.threads.load(Ordering::Relaxed)
    }

    /// Loads a recognizer pack (`.tzf`, with the VAD and, when the directory has one, tinypar) and returns its id
    /// (`>= 0`). Loading the same path again returns the same id. The id stays valid until the pack is unloaded.
    pub fn load_model(&self, tzf_path: impl AsRef<Path>) -> Result<i32, Error> {
        let path = tzf_path.as_ref();
        if path.as_os_str().is_empty() {
            return Err(Error::Arg("the model path is empty".into()));
        }
        let mut reg = lock(&self.models);
        if let Some(id) = reg.iter().position(|l| l.as_ref().is_some_and(|l| l.path.as_path() == path)) {
            return Ok(id as i32);
        }
        let mut models = Models::load_file(path, &self.vad_path).map_err(|e| Error::Model(format!("{}: {e}", path.display())))?;
        if let Some(para) = &self.para_path {
            // paragraph formatting is optional: without a readable tinypar, plain words
            let _ = models.set_para_file(Some(para.as_path()));
        }
        models.set_threads(self.threads());
        let langs = models.langs().into_iter().map(String::from).collect();
        let loaded = Loaded { path: path.to_path_buf(), models: Arc::new(models), langs };
        let id = match reg.iter().position(|l| l.is_none()) {
            Some(i) => {
                reg[i] = Some(loaded);
                i
            }
            None => {
                reg.push(Some(loaded));
                reg.len() - 1
            }
        };
        Ok(id as i32)
    }

    /// Unloads a pack. Sessions still running on it keep it alive until they are dropped; a later load of the same
    /// path is a new load with a new id.
    pub fn unload_model(&self, model_id: i32) -> Result<(), Error> {
        let mut reg = lock(&self.models);
        match usize::try_from(model_id).ok().and_then(|i| reg.get_mut(i)).and_then(|l| l.take()) {
            Some(_) => Ok(()),
            None => Err(Error::Arg(format!("unknown model id {model_id}"))),
        }
    }

    /// The path a loaded pack was loaded from.
    pub fn model_path(&self, model_id: i32) -> Option<PathBuf> {
        lock(&self.models).get(usize::try_from(model_id).ok()?).and_then(|l| l.as_ref()).map(|l| l.path.clone())
    }

    /// The loaded packs: (id, path).
    pub fn loaded_models(&self) -> Vec<(i32, PathBuf)> {
        lock(&self.models).iter().enumerate().filter_map(|(i, l)| l.as_ref().map(|l| (i as i32, l.path.clone()))).collect()
    }

    /// The language codes of a pack, in its order (`["en", "ru", "uk"]`): the ones a recognition in it can take.
    pub fn model_langs(&self, model_id: i32) -> Result<Vec<String>, Error> {
        self.with_loaded(model_id, |l| l.langs.clone())
    }

    fn with_loaded<T>(&self, model_id: i32, f: impl FnOnce(&Loaded) -> T) -> Result<T, Error> {
        let reg = lock(&self.models);
        match usize::try_from(model_id).ok().and_then(|i| reg.get(i)).and_then(|l| l.as_ref()) {
            Some(l) => Ok(f(l)),
            None => Err(Error::Arg(format!("unknown model id {model_id}"))),
        }
    }

    fn models_arc(&self, model_id: i32) -> Result<Arc<Models>, Error> {
        self.with_loaded(model_id, |l| l.models.clone())
    }

    /// The languages tinylid can tell apart (its model's codes, e.g. `en`, `ru`, `uz-Cyrl`, `other`).
    pub fn lid_languages(&self) -> Vec<String> {
        lock(&self.lid).languages().to_vec()
    }

    /// Whether tinylid has the Silero VAD (hears only speech). False when `silero_vad.onnx` was missing at
    /// [`Engine::new`]: language identification then hears everything, music and noise included.
    pub fn lid_has_vad(&self) -> bool {
        lock(&self.lid).has_vad()
    }

    /// Which of `candidates` is spoken in `pcm` (16 kHz mono; only the speech of its first 30 s is heard), and how
    /// sure tinylid is (the probability of that language among the candidates, 0..1). The likeliest candidate is
    /// always the answer when there is speech, even a unlikely one; `None` when there is no speech or tinylid knows
    /// none of the candidates. An empty `candidates` means every language tinylid knows.
    pub fn lid_detect(&self, pcm: &[f32], candidates: &[&str]) -> Result<Option<(String, f32)>, Error> {
        Ok(lock(&self.lid).detect(pcm, candidates))
    }

    /// [`Engine::lid_detect`] as a decision: `Some((language, p))` when tinylid is sure (probability at least
    /// `min_p` and not `other`), else `None`. `p` is still tinylid's when it heard speech.
    pub fn lid_detect_sure(&self, pcm: &[f32], candidates: &[&str], min_p: f32) -> Result<Option<(String, f32)>, Error> {
        Ok(self.lid_detect(pcm, candidates)?.filter(|(lang, p)| *p >= min_p && lang.as_str() != "other"))
    }

    /// A live session on pack `model_id` in `lang` (one of the pack's codes; the engine never guesses), with the
    /// given beam width (0: the default).
    pub fn session(&self, model_id: i32, lang: &str, beam: u32) -> Result<Session, Error> {
        self.session_with(model_id, lang, SessionOptions { beam, ..SessionOptions::default() })
    }

    /// A live session with all its settings (see [`SessionOptions`]).
    pub fn session_with(&self, model_id: i32, lang: &str, options: SessionOptions) -> Result<Session, Error> {
        Session::new(self.models_arc(model_id)?, lang, options, self.last_error.clone())
    }

    /// Transcribes a whole recording (16 kHz mono) with the full-context pass, piece by piece, and returns its
    /// words in order (tinypar's `"\n"` / `"\n\n"` words included when the directory has it). `progress` is called
    /// on the calling thread as pieces finish, with the share of audio decoded (0..1).
    pub fn transcribe_file(
        &self,
        model_id: i32,
        lang: &str,
        beam: u32,
        pcm: &[f32],
        mut progress: impl FnMut(f32),
    ) -> Result<Vec<Word>, Error> {
        let models = self.models_arc(model_id)?;
        // SAFETY: `models` (the Arc) outlives `t`, so the reference it gives `t` is valid for `t`'s whole life.
        let m: &'static Models = unsafe { &*Arc::as_ptr(&models) };
        let mut t = Transcription::new(m, lang, beam_width(beam)).map_err(Error::Lang)?;
        let total = pcm.len();
        let mut words = Vec::new();
        let mut last_done = 0.0f32;
        for chunk in pcm.chunks(audio::FILE_CHUNK) {
            t.push(chunk);
            while let Some(ws) = t.next() {
                words.extend(ws);
            }
            report(&t, total, &mut last_done, &mut progress);
        }
        t.finish();
        while let Some(ws) = t.next() {
            words.extend(ws);
        }
        report(&t, total, &mut last_done, &mut progress);
        if last_done < 1.0 {
            progress(1.0);
        }
        Ok(words)
    }

    /// The text of the last call that failed through the C ABI on this engine or one of its sessions ("" until
    /// one does); the Rust API returns its errors instead.
    pub fn last_error(&self) -> String {
        lock(&self.last_error).to_string_lossy().into_owned()
    }
}

/// A live recognition: 16 kHz mono audio in, events out, in one language fixed at its start.
///
/// Like the web worker: feed audio with [`Session::push`] (any chunk size) and read the events; [`Session::finish`]
/// ends the audio and makes everything final. Final text is the `commit` words in order (a `replace` event at the
/// end replaces all of them with the formatted paragraphs); `partial` is what is not final yet and replaces the
/// previous `partial`; `eou` is the end-of-turn probability at a pause. A session may be moved to another thread,
/// but used by one thread at a time.
pub struct Session {
    // before `models`: dropped first, while the models it points into are alive
    inner: AsrSession<'static>,
    models: Arc<Models>,
    lang: CString,
    out: Vec<u8>, // NUL-terminated JSON of the last push / finish
    last_error: SharedError,
}

// SAFETY: `inner` holds `&'static Models` (Models is Sync, checked above) and an optional clock closure that is
// always `None` here; everything else is plain data. tinyasr runs each call on the calling thread, so a session
// may be moved between threads as long as one uses it at a time (which `&mut` demands).
unsafe impl Send for Session {}

impl Session {
    fn new(models: Arc<Models>, lang: &str, options: SessionOptions, last_error: SharedError) -> Result<Session, Error> {
        // SAFETY: `models` is kept alive in the returned Session for `inner`'s whole life; on error nothing refers
        // to it after this function.
        let m: &'static Models = unsafe { &*Arc::as_ptr(&models) };
        let mut opt = Options::default();
        opt.beam = beam_width(options.beam);
        opt.low_cpu = options.low_cpu;
        let inner = AsrSession::new(m, lang, opt).map_err(Error::Lang)?;
        let lang = CString::new(inner.lang()).map_err(|_| Error::Lang("language code with a NUL".into()))?;
        Ok(Session { inner, models, lang, out: Vec::new(), last_error })
    }

    /// Feeds audio and returns what changed (see the type's docs).
    pub fn push(&mut self, pcm: &[f32]) -> Vec<Event> {
        self.inner.push(pcm)
    }

    /// [`Session::push`] with the events as the JSON text the web worker posts (`json::events_json`); the text is
    /// valid until the session's next call.
    pub fn push_json(&mut self, pcm: &[f32]) -> &str {
        let events = self.inner.push(pcm);
        self.put(&json::events_json(&events))
    }

    /// End of audio: the last events, everything final. Nothing changes after it.
    pub fn finish(&mut self) -> Vec<Event> {
        self.inner.finish()
    }

    /// [`Session::finish`] as JSON (see [`Session::push_json`]).
    pub fn finish_json(&mut self) -> &str {
        let events = self.inner.finish();
        self.put(&json::events_json(&events))
    }

    /// The pack's code of the session's language (what was given, or the pack's spelling of it).
    pub fn lang(&self) -> &str {
        self.lang.to_str().unwrap_or("")
    }

    /// The streaming chunk of the recognizer (ms): a natural size for audio pushes.
    pub fn chunk_ms(&self) -> u32 {
        self.models.chunk_ms()
    }

    /// Bias the full-context re-decodes towards names and rare words of the context the recording is made in: the
    /// chat or contact `title` (highest priority), its `description`, a media `caption`; any may be empty. Common
    /// one-piece words are filtered out with the model's vocabulary. A `score` that is not positive uses the
    /// engine's default; all empty clears the bias.
    pub fn set_context(&mut self, title: &str, description: &str, caption: &str, score: f32) {
        let sources = [(title, 2.0f32), (caption, 1.3f32), (description, 1.0f32)];
        self.inner.set_context(&sources, score);
    }

    fn put(&mut self, text: &str) -> &str {
        self.out.clear();
        self.out.extend_from_slice(text.as_bytes());
        self.out.push(0);
        std::str::from_utf8(&self.out[..self.out.len() - 1]).unwrap_or("")
    }
}

/// The version of the tinyasr engine (its API and the model files it reads): 10 for the pinned revision.
pub fn engine_version() -> u32 {
    tinyasr::version()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn versions() {
        assert_eq!(VERSION, 1);
        assert_eq!(engine_version(), 10);
        assert_eq!(DEFAULT_BEAM_WIDTH, 4);
        assert_eq!(SAMPLE_RATE, 16000);
    }

    #[test]
    fn error_codes_and_text() {
        let e = Error::Arg("x".into());
        assert_eq!(e.code(), TC_ERR_ARG);
        assert_eq!(e.to_string(), "bad argument: x");
        assert_eq!(Error::TooSmall(12).to_string(), "buffer too small: 12 needed");
        assert_eq!(Error::TooSmall(12).code(), TC_ERR_TOOSMALL);
        assert_eq!(Error::Panic("boom".into()).code(), TC_ERR_PANIC);
    }

    #[test]
    fn engine_needs_its_models() {
        assert!(matches!(Engine::new(""), Err(Error::Arg(_))));
        let missing = std::env::temp_dir().join(format!("talky-core-missing-{}", std::process::id()));
        assert!(matches!(Engine::new(&missing), Err(Error::Io(_))));
        let empty = std::env::temp_dir().join(format!("talky-core-empty-{}", std::process::id()));
        std::fs::create_dir_all(&empty).unwrap();
        assert!(matches!(Engine::new(&empty), Err(Error::Model(_))), "no tinylid.bin");
        std::fs::write(empty.join("tinylid.bin"), b"not a model").unwrap();
        assert!(matches!(Engine::new(&empty), Err(Error::Model(_))), "a bad tinylid.bin");
        std::fs::remove_dir_all(&empty).unwrap();
        assert_eq!(beam_width(0), 4);
        assert_eq!(beam_width(1), 1);
    }
}
