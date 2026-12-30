//! The bridge without the JVM: handles to the core's objects and every operation the Kotlin app needs, as plain
//! Rust functions. `lib.rs` wraps them for JNI (reading arguments, returning Java strings and arrays, throwing
//! exceptions); this module is what the tests run on the host, with and without the model files.
//!
//! Handles are 64-bit values the app holds as `Long`s: a kind (engine, session, resampler), the generation of the
//! table slot and the slot's index, so a handle of a closed entry never points at a newer one, and a handle given to
//! the wrong function is "unknown" rather than an object of another kind. Three tables hold the objects; closing a
//! handle drops it and is a no-op when it was closed before. The tables are locked for the duration of a call, so a
//! session cannot be closed while it is being pushed to.

use std::path::Path;
use std::sync::{Arc, Mutex, MutexGuard};

use talky_core::audio::Resampler;
use talky_core::json;
use talky_core::{Engine, Error, Session};

/// A handle as the app holds it (JNI's `jlong`).
pub type Handle = i64;

const KIND_ENGINE: i64 = 1;
const KIND_SESSION: i64 = 2;
const KIND_RESAMPLER: i64 = 3;

/// The engine of one models directory.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct EngineHandle(Handle);
/// A live recognition session.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct SessionHandle(Handle);
/// A streaming resampler.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ResamplerHandle(Handle);

macro_rules! handle_type {
    ($name:ident) => {
        impl $name {
            /// The handle as it came from the app.
            pub fn from_raw(raw: Handle) -> $name {
                $name(raw)
            }
            /// The handle as the app holds it.
            pub fn raw(self) -> Handle {
                self.0
            }
        }
    };
}
handle_type!(EngineHandle);
handle_type!(SessionHandle);
handle_type!(ResamplerHandle);

/// Version of this JNI API (the functions of `lib.rs`): 1.
pub const API_VERSION: u32 = 1;

/// What `nativeVersion` reports: this bridge, the core's ABI and the engine.
pub fn version() -> String {
    format!(
        "talky-jni {} (API {API_VERSION}), talky-core ABI {}, tinyasr {}",
        env!("CARGO_PKG_VERSION"),
        talky_core::VERSION,
        talky_core::engine_version()
    )
}

/// One slot of a handle table: empty, or holding a value with the generation its handle was made for.
#[derive(Debug)]
struct Slot<T> {
    generation: u32,
    value: Option<T>,
}

/// A handle table of one kind of object.
#[derive(Debug)]
pub struct Handles<T> {
    kind: i64,
    slots: Vec<Slot<T>>,
    free: Vec<u32>,
    live: usize,
}

/// Bits 61-62 the kind, 32-60 the generation, 0-31 the index: always positive (bit 63 stays clear).
fn encode(kind: i64, index: u32, generation: u32) -> Handle {
    (kind << 61) | ((generation as i64 & 0x1fff_ffff) << 32) | index as i64
}

fn decode(kind: i64, handle: Handle) -> Option<(usize, u32)> {
    if handle <= 0 || handle >> 61 != kind {
        return None;
    }
    Some(((handle & 0xffff_ffff) as usize, ((handle >> 32) & 0x1fff_ffff) as u32))
}

impl<T> Handles<T> {
    /// An empty table for the given kind.
    pub const fn new(kind: i64) -> Handles<T> {
        Handles { kind, slots: Vec::new(), free: Vec::new(), live: 0 }
    }

    /// Puts `value` into the table and returns its handle.
    pub fn insert(&mut self, value: T) -> Handle {
        self.live += 1;
        match self.free.pop() {
            Some(index) => {
                let slot = &mut self.slots[index as usize];
                slot.generation = slot.generation % (u32::MAX - 1) + 1;
                slot.value = Some(value);
                encode(self.kind, index, slot.generation)
            }
            None => {
                let index = self.slots.len() as u32;
                self.slots.push(Slot { generation: 1, value: Some(value) });
                encode(self.kind, index, 1)
            }
        }
    }

    fn slot(&self, handle: Handle) -> Option<(usize, &Slot<T>)> {
        let (index, generation) = decode(self.kind, handle)?;
        let slot = self.slots.get(index)?;
        Some((index, slot)).filter(|(_, s)| s.generation == generation && s.value.is_some())
    }

    /// The value of a live handle.
    pub fn get(&self, handle: Handle) -> Option<&T> {
        self.slot(handle).and_then(|(_, s)| s.value.as_ref())
    }

    /// The value of a live handle, to change.
    pub fn get_mut(&mut self, handle: Handle) -> Option<&mut T> {
        self.slot(handle)?;
        let (index, _) = decode(self.kind, handle)?;
        self.slots[index].value.as_mut()
    }

    /// Takes the value out (closing the handle); `None` when the handle is unknown or was closed before.
    pub fn remove(&mut self, handle: Handle) -> Option<T> {
        self.slot(handle)?; // the generation matches and a value is there
        let index = decode(self.kind, handle)?.0;
        let value = self.slots[index].value.take();
        self.free.push(index as u32);
        self.live -= 1;
        value
    }

    /// How many live handles the table holds.
    pub fn len(&self) -> usize {
        self.live
    }

    /// Whether no live handle is held.
    pub fn is_empty(&self) -> bool {
        self.live == 0
    }
}

static ENGINES: Mutex<Handles<Arc<Engine>>> = Mutex::new(Handles::new(KIND_ENGINE));
static SESSIONS: Mutex<Handles<Session>> = Mutex::new(Handles::new(KIND_SESSION));
static RESAMPLERS: Mutex<Handles<Resampler>> = Mutex::new(Handles::new(KIND_RESAMPLER));

/// A table's lock, also when a panic in another thread left it poisoned: the table is consistent (a panic inside a
/// call leaves the entry it worked on as it was, and the entry is dropped when it is closed).
fn lock<T>(m: &Mutex<T>) -> MutexGuard<'_, T> {
    m.lock().unwrap_or_else(|e| e.into_inner())
}

fn unknown(what: &str) -> Error {
    Error::Arg(format!("unknown {what} handle: closed already, or never made"))
}

/// Runs `f` on the engine of a live handle; the table is locked only while the engine is looked up.
fn with_engine<T>(handle: EngineHandle, f: impl FnOnce(&Engine) -> Result<T, Error>) -> Result<T, Error> {
    let engine = lock(&ENGINES).get(handle.0).cloned().ok_or_else(|| unknown("engine"))?;
    f(&engine)
}

/// How many engines, sessions and resamplers the app holds (the tests check that nothing is left behind).
pub fn open_counts() -> (usize, usize, usize) {
    (lock(&ENGINES).len(), lock(&SESSIONS).len(), lock(&RESAMPLERS).len())
}

// ---- engines ----

/// [`Engine::new`] on a models directory: the handle of its engine.
pub fn engine_create(models_dir: &str) -> Result<EngineHandle, Error> {
    let engine = Arc::new(Engine::new(models_dir)?);
    Ok(EngineHandle(lock(&ENGINES).insert(engine)))
}

/// [`Engine::set_threads`]: 1 runs everything on the calling thread.
pub fn engine_set_threads(handle: EngineHandle, threads: u32) -> Result<(), Error> {
    with_engine(handle, |e| e.set_threads(threads.max(1) as usize))
}

/// The languages tinylid can tell apart ([`Engine::lid_languages`]).
pub fn engine_lid_languages(handle: EngineHandle) -> Result<Vec<String>, Error> {
    with_engine(handle, |e| Ok(e.lid_languages()))
}

/// [`Engine::load_model`] of a recognizer pack, and the other packs unloaded: the app keeps one loaded at a time
/// (as the desktop app does). Loading the pack that is loaded already returns its id again.
pub fn engine_load_model(handle: EngineHandle, path: &str) -> Result<i32, Error> {
    let path = Path::new(path);
    with_engine(handle, |e| {
        if let Some((id, _)) = e.loaded_models().into_iter().find(|(_, p)| p == path) {
            return Ok(id);
        }
        let id = e.load_model(path)?;
        for (other, _) in e.loaded_models() {
            if other != id {
                let _ = e.unload_model(other);
            }
        }
        Ok(id)
    })
}

/// The loaded packs: (id, path).
pub fn engine_loaded_models(handle: EngineHandle) -> Result<Vec<(i32, String)>, Error> {
    with_engine(handle, |e| {
        Ok(e.loaded_models().into_iter().map(|(id, p)| (id, p.display().to_string())).collect())
    })
}

/// [`Engine::unload_model`]; a session still running on the pack keeps it alive until it is closed.
pub fn engine_unload_model(handle: EngineHandle, model_id: i32) -> Result<(), Error> {
    with_engine(handle, |e| e.unload_model(model_id))
}

/// Drops the engine. `false` when the handle was closed already (or is unknown). Sessions keep the pack they run on
/// until they are closed themselves.
pub fn engine_close(handle: EngineHandle) -> bool {
    lock(&ENGINES).remove(handle.0).is_some()
}

// ---- language identification ----

/// [`Engine::lid_detect_sure`]: `Some((language, probability))` when tinylid is sure which of `candidates` is spoken
/// in `pcm` (16 kHz mono), `None` when it is not (no speech, or below `min_p`).
pub fn lid_detect_sure(handle: EngineHandle, pcm: &[f32], candidates: &[String], min_p: f32) -> Result<Option<(String, f32)>, Error> {
    let names: Vec<&str> = candidates.iter().map(String::as_str).collect();
    with_engine(handle, |e| e.lid_detect_sure(pcm, &names, min_p))
}

/// [`Engine::lid_detect`]: `Some((language, probability))` for the likeliest of `candidates` spoken in `pcm`, whatever
/// its probability (also `other`); `None` when there is no speech or tinylid knows none of the candidates. The app
/// applies the web app's rule itself (`p >= min_p && lang != "other"`), so it can still show an unsupported language.
pub fn lid_detect(handle: EngineHandle, pcm: &[f32], candidates: &[String]) -> Result<Option<(String, f32)>, Error> {
    let names: Vec<&str> = candidates.iter().map(String::as_str).collect();
    with_engine(handle, |e| e.lid_detect(pcm, &names))
}

// ---- sessions ----

/// [`Engine::session`]: a live session on pack `model_id` in `lang` with the given beam width (0: the default, 1:
/// greedy, the live text's decode).
pub fn session_start(engine: EngineHandle, model_id: i32, lang: &str, beam: u32) -> Result<SessionHandle, Error> {
    let session = with_engine(engine, |e| e.session(model_id, lang, beam))?;
    Ok(SessionHandle(lock(&SESSIONS).insert(session)))
}

/// [`Session::push_json`]: feeds 16 kHz mono audio and returns the events as the JSON array the web worker posts
/// (`[{"type":"commit",...},{"type":"partial",...},{"type":"eou",...}]`).
pub fn session_push(handle: SessionHandle, pcm: &[f32]) -> Result<String, Error> {
    let mut table = lock(&SESSIONS);
    let session = table.get_mut(handle.0).ok_or_else(|| unknown("session"))?;
    Ok(session.push_json(pcm).to_string())
}

/// [`Session::finish_json`]: end of audio, the last events, everything final.
pub fn session_finish(handle: SessionHandle) -> Result<String, Error> {
    let mut table = lock(&SESSIONS);
    let session = table.get_mut(handle.0).ok_or_else(|| unknown("session"))?;
    Ok(session.finish_json().to_string())
}

/// The pack's code of the session's language ([`Session::lang`]).
pub fn session_lang(handle: SessionHandle) -> Result<String, Error> {
    lock(&SESSIONS).get(handle.0).map(|s| s.lang().to_string()).ok_or_else(|| unknown("session"))
}

/// Drops the session. `false` when the handle was closed already (or is unknown).
pub fn session_close(handle: SessionHandle) -> bool {
    lock(&SESSIONS).remove(handle.0).is_some()
}

// ---- whole recordings ----

/// [`Engine::transcribe_file`] as the words' JSON array (`[{"text":"...","start":0.52,"end":0.90}, ...]`): the
/// full-context pass over a whole recording, for the optional final pass (beam 4).
pub fn transcribe(engine: EngineHandle, model_id: i32, lang: &str, beam: u32, pcm: &[f32]) -> Result<String, Error> {
    with_engine(engine, |e| Ok(json::words_json(&e.transcribe_file(model_id, lang, beam, pcm, |_| {})?)))
}

/// [`talky_core::audio::wav_write_16k_mono`]: the recording as a 16-bit PCM 16 kHz mono WAV file.
pub fn wav_write(path: &str, pcm: &[f32]) -> Result<(), Error> {
    talky_core::audio::wav_write_16k_mono(path, pcm)
}

// ---- resamplers ----

/// [`Resampler::new`]: interleaved `channels`-channel audio at `src_rate` Hz to 16 kHz mono.
pub fn resampler_create(src_rate: f64, channels: u32) -> Result<ResamplerHandle, Error> {
    let resampler = Resampler::new(src_rate, channels)?;
    Ok(ResamplerHandle(lock(&RESAMPLERS).insert(resampler)))
}

/// [`Resampler::process`] on whole frames: the outputs that are complete, in the order they come.
pub fn resampler_process(handle: ResamplerHandle, input: &[f32]) -> Result<Vec<f32>, Error> {
    let mut table = lock(&RESAMPLERS);
    let r = table.get_mut(handle.0).ok_or_else(|| unknown("resampler"))?;
    let channels = r.channels();
    if !input.len().is_multiple_of(channels) {
        return Err(Error::Arg(format!("input holds {} samples: not a whole number of {channels}-sample frames", input.len())));
    }
    let frames = input.len() / channels;
    let mut out = vec![0.0; r.expected(frames)];
    let n = r.process(input, frames, &mut out)?;
    out.truncate(n);
    Ok(out)
}

/// [`Resampler::flush`]: the outputs still inside the filter at the end of a recording.
pub fn resampler_flush(handle: ResamplerHandle) -> Result<Vec<f32>, Error> {
    let mut table = lock(&RESAMPLERS);
    let r = table.get_mut(handle.0).ok_or_else(|| unknown("resampler"))?;
    let mut out = vec![0.0; r.expected(r.half_length())];
    let n = r.flush(&mut out)?;
    out.truncate(n);
    Ok(out)
}

/// Drops the resampler. `false` when the handle was closed already (or is unknown).
pub fn resampler_close(handle: ResamplerHandle) -> bool {
    lock(&RESAMPLERS).remove(handle.0).is_some()
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The tests run in parallel on the same three tables: those that count the open handles take this lock.
    static COUNTS: Mutex<()> = Mutex::new(());

    #[test]
    fn version_text() {
        assert!(version().starts_with(&format!("talky-jni {} (API {API_VERSION})", env!("CARGO_PKG_VERSION"))), "{}", version());
        assert!(version().contains("talky-core ABI 1, tinyasr 10"), "{}", version());
    }

    #[test]
    fn handles_live_once_and_never_alias() {
        let mut t: Handles<&'static str> = Handles::new(KIND_SESSION);
        assert!(t.is_empty());
        let a = t.insert("a");
        let b = t.insert("b");
        let c = t.insert("c");
        assert_eq!(t.len(), 3);
        assert_eq!((t.get(a), t.get(b), t.get(c)), (Some(&"a"), Some(&"b"), Some(&"c")));
        *t.get_mut(b).unwrap() = "B";
        assert_eq!(t.get(b), Some(&"B"));
        assert_ne!(a, b);

        // closing returns the value once; the handle is unknown afterwards
        assert_eq!(t.remove(b), Some("B"));
        assert_eq!(t.remove(b), None);
        assert!(t.get(b).is_none());
        assert!(t.get_mut(b).is_none());
        assert_eq!(t.len(), 2);

        // the freed slot is used again, with a new generation: the old handle does not see the new value
        let d = t.insert("d");
        assert_eq!(t.get(d), Some(&"d"));
        assert_eq!(decode(KIND_SESSION, d).unwrap().0, decode(KIND_SESSION, b).unwrap().0, "the same slot again");
        assert_ne!(d, b);
        assert!(t.get(b).is_none(), "a closed handle stays closed");

        // handles of other kinds, or made up, are unknown
        let mut engines: Handles<u8> = Handles::new(KIND_ENGINE);
        let e = engines.insert(7);
        assert!(t.get(e).is_none(), "an engine handle is no session");
        assert!(engines.get(d).is_none(), "a session handle is no engine");
        for bad in [0, -1, 1, Handle::MAX, (KIND_SESSION << 61) | (9 << 32), (KIND_SESSION << 61) | 1_000_000] {
            assert!(t.get(bad).is_none() && t.get_mut(bad).is_none() && t.remove(bad).is_none(), "{bad}");
        }
        assert_eq!(t.remove(a), Some("a"));
        assert_eq!(t.remove(c), Some("c"));
        assert_eq!(t.remove(d), Some("d"));
        assert!(t.is_empty());
        // a recycled generation is never 0 (which a fresh slot never has either)
        let mut t2: Handles<u8> = Handles::new(KIND_RESAMPLER);
        let mut last = 0;
        for generation in 1..=5 {
            let h = t2.insert(1);
            let (_, g) = decode(KIND_RESAMPLER, h).unwrap();
            assert_eq!(g, generation as u32);
            assert!(t2.remove(h).is_some());
            last = h;
        }
        assert_ne!(last, 0);
    }

    #[test]
    fn a_poisoned_table_lock_is_usable() {
        let m: Mutex<Handles<u8>> = Mutex::new(Handles::new(KIND_ENGINE));
        let h = lock(&m).insert(3);
        let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            let _guard = lock(&m);
            panic!("a panic while the table is locked");
        }));
        assert!(result.is_err());
        assert!(m.is_poisoned());
        assert_eq!(lock(&m).get(h), Some(&3), "the lock is taken again, and the table is as it was");
        assert_eq!(lock(&m).remove(h), Some(3));
    }

    #[test]
    fn failed_creates_leave_nothing_behind() {
        let _counts = lock(&COUNTS);
        let before = open_counts();
        assert!(matches!(engine_create(""), Err(Error::Arg(_))));
        let missing = std::env::temp_dir().join(format!("talky-jni-missing-{}", std::process::id()));
        assert!(matches!(engine_create(missing.to_str().unwrap()), Err(Error::Io(_))));
        let empty = std::env::temp_dir().join(format!("talky-jni-empty-{}", std::process::id()));
        std::fs::create_dir_all(&empty).unwrap();
        assert!(matches!(engine_create(empty.to_str().unwrap()), Err(Error::Model(_))), "no tinylid.bin there");
        std::fs::remove_dir_all(&empty).unwrap();
        assert!(matches!(resampler_create(48000.0, 0), Err(Error::Arg(_))));
        assert!(matches!(resampler_create(0.0, 1), Err(Error::Arg(_))));
        assert_eq!(open_counts(), before);
    }

    #[test]
    fn unknown_handles_are_errors_and_closing_twice_is_a_no_op() {
        let _counts = lock(&COUNTS);
        let (engines, sessions, resamplers) = open_counts();
        let engine = EngineHandle::from_raw((KIND_ENGINE << 61) | 1);
        let session = SessionHandle::from_raw((KIND_SESSION << 61) | 1);
        let resampler = ResamplerHandle::from_raw((KIND_RESAMPLER << 61) | 1);
        assert!(!engine_close(engine), "nothing was made, so nothing is closed");
        assert!(!session_close(session));
        assert!(!resampler_close(resampler));
        let calls: [Result<(), Error>; 8] = [
            engine_set_threads(engine, 2),
            engine_lid_languages(engine).map(|_| ()),
            engine_load_model(engine, "/nowhere/en-ru-uk.tzf").map(|_| ()),
            engine_loaded_models(engine).map(|_| ()),
            engine_unload_model(engine, 0),
            lid_detect_sure(engine, &[], &[], 0.8).map(|_| ()),
            session_start(engine, 0, "en", 1).map(|_| ()),
            transcribe(engine, 0, "en", 1, &[]).map(|_| ()),
        ];
        for r in calls {
            let e = r.unwrap_err();
            assert!(matches!(e, Error::Arg(ref m) if m.contains("unknown engine handle")), "{e}");
        }
        assert_eq!(session_push(session, &[0.0; 5120]).unwrap_err().to_string(), "bad argument: unknown session handle: closed already, or never made");
        assert!(matches!(session_finish(session), Err(Error::Arg(_))));
        assert!(matches!(session_lang(session), Err(Error::Arg(_))));
        assert!(matches!(resampler_process(resampler, &[0.0; 480]), Err(Error::Arg(_))));
        assert!(matches!(resampler_flush(resampler), Err(Error::Arg(_))));
        // a resampler closed twice: one drop
        let rs = resampler_create(48000.0, 1).unwrap();
        assert_eq!(open_counts(), (engines, sessions, resamplers + 1));
        assert!(resampler_close(rs));
        assert!(!resampler_close(rs));
        assert_eq!(open_counts(), (engines, sessions, resamplers));
    }

    #[test]
    fn resampler_through_the_bridge() {
        let _counts = lock(&COUNTS);
        let before = open_counts();
        let rs = resampler_create(48000.0, 1).unwrap();
        // 1 second of a 48 kHz sine in odd-sized pieces, then the flush: 16000 samples, a 1 kHz tone
        let input: Vec<f32> = (0..48000).map(|i| ((i as f64 * 0.1309).sin() * 0.5) as f32).collect();
        let mut all = Vec::new();
        let mut at = 0;
        for n in [317usize, 1024, 4800, 1, 7777, 16000, 48000 - 317 - 1024 - 4800 - 1 - 7777 - 16000] {
            all.extend(resampler_process(rs, &input[at..at + n]).unwrap());
            at += n;
        }
        all.extend(resampler_flush(rs).unwrap());
        assert_eq!(at, input.len());
        assert_eq!(all.len(), 16000);
        let amp = all[1000..15000].iter().fold(0.0f32, |m, x| m.max(x.abs()));
        assert!((amp - 0.5).abs() < 0.01, "amplitude {amp}");
        // partial frames are refused, not dropped
        assert!(resampler_process(rs, &[0.0; 7]).is_ok());
        let stereo = resampler_create(44100.0, 2).unwrap();
        assert!(matches!(resampler_process(stereo, &[0.0; 5]), Err(Error::Arg(_))));
        // 1 s of stereo at 44.1 kHz: the outputs that are complete, then the rest from the flush — 16000 together
        let a = resampler_process(stereo, &vec![0.0; 44100 * 2]).unwrap().len();
        let b = resampler_flush(stereo).unwrap().len();
        assert_eq!((a, a + b), (15950, 16000));
        // 16 kHz input passes through (channel averaging only)
        let bypass = resampler_create(16000.0, 1).unwrap();
        assert_eq!(resampler_process(bypass, &[0.25, -0.5, 0.125]).unwrap(), vec![0.25, -0.5, 0.125]);
        assert!(resampler_flush(bypass).unwrap().is_empty());
        for h in [rs, stereo, bypass] {
            assert!(resampler_close(h));
        }
        assert_eq!(open_counts(), before);
    }
}
