//! The engine on real models: en-ru-uk.tzf transcribes the JFK clip through the C ABI and the Rust API, as a file
//! and as a live session, and tinylid hears English in it.
//!
//! The tests run only with `TALKY_TEST_MODEL_DIR` (a directory holding en-ru-uk.tzf, silero_vad.onnx, tinylid.bin
//! and tinypar.tpar) and `TALKY_TEST_PCM` (the clip as raw 32-bit float little-endian, 16 kHz, mono), as CI sets
//! them; without them they print that they are skipped.

use std::ffi::{c_char, c_void, CStr, CString};
use std::path::{Path, PathBuf};
use std::ptr;
use std::sync::Mutex;
use std::time::Instant;

use talky_core::ffi::*;
use talky_core::json;
use talky_core::{Engine, LID_SURE_P, TC_ERR_ARG, TC_ERR_LANG, TC_ERR_MODEL, TC_ERR_STATE, TC_ERR_TOOSMALL, TC_OK};

mod support;
use support::{parse, J};

/// What the engine (tinyasr c2e03f2, en-ru-uk.tzf, beam 1) writes for this clip: recorded by the Talky web harness on
/// the WebAssembly build of the same engine (test-results/harness/*.json, 11 of 11 runs), asserted on the native
/// build here.
const ENGINE_REFERENCE: &str =
    "And so my fellow Americans. Ask not what your country can do for you. Ask what you can do for your country.";
/// Whisper's own transcript of tests/jfk.flac, the reference the task named. The engine puts "can" before "do" in the
/// last clause (it has the quote right where Whisper does not), so the transcript is held to a word distance of at
/// most 1 from it.
const WHISPER_REFERENCE: &str =
    "And so my fellow Americans ask not what your country can do for you ask what you can do for your country.";

struct TestAudio {
    dir: PathBuf,
    pcm: Vec<f32>,
}

fn test_audio() -> Option<TestAudio> {
    let dir = std::env::var_os("TALKY_TEST_MODEL_DIR")?;
    let path = std::env::var_os("TALKY_TEST_PCM")?;
    let bytes = std::fs::read(&path).unwrap_or_else(|e| panic!("{}: {e}", PathBuf::from(&path).display()));
    assert_eq!(bytes.len() % 4, 0, "TALKY_TEST_PCM must hold raw f32 samples");
    let pcm: Vec<f32> = bytes.chunks_exact(4).map(|c| f32::from_le_bytes([c[0], c[1], c[2], c[3]])).collect();
    Some(TestAudio { dir: PathBuf::from(dir), pcm })
}

fn c(s: &str) -> CString {
    CString::new(s).unwrap()
}

unsafe fn rs(p: *const c_char) -> String {
    unsafe { CStr::from_ptr(p) }.to_string_lossy().into_owned()
}

/// Lower-case, punctuation and line breaks dropped, single spaces: how two transcripts are compared.
fn normalize(s: &str) -> String {
    s.to_lowercase().split(|ch: char| !ch.is_alphanumeric()).filter(|w| !w.is_empty()).collect::<Vec<_>>().join(" ")
}

fn words_of(s: &str) -> Vec<String> {
    normalize(s).split_whitespace().map(str::to_string).collect()
}

fn edit_distance(a: &[String], b: &[String]) -> usize {
    let mut d: Vec<usize> = (0..=b.len()).collect();
    for (i, x) in a.iter().enumerate() {
        let mut prev = d[0];
        d[0] = i + 1;
        for (j, y) in b.iter().enumerate() {
            let cur = d[j + 1];
            d[j + 1] = (d[j] + 1).min(cur + 1).min(if x == y { prev } else { prev + 1 });
            prev = cur;
        }
    }
    d[b.len()]
}

/// The text of a word array (a `join` word is written without a space before it).
fn text(words: &[J]) -> String {
    let mut out = String::new();
    for w in words {
        let joined = matches!(w.get("join"), Some(J::Bool(true)));
        if !out.is_empty() && !joined {
            out.push(' ');
        }
        out.push_str(w.get("text").unwrap().as_str());
    }
    out
}

fn word_times(words: &[J]) -> Vec<(String, f64, f64)> {
    words
        .iter()
        .map(|w| {
            let (start, end) = (w.get("start").unwrap().as_num(), w.get("end").unwrap().as_num());
            assert!(start >= 0.0 && start <= end + 0.011, "{}: {start} .. {end}", w.get("text").unwrap().as_str());
            (w.get("text").unwrap().as_str().to_string(), start, end)
        })
        .collect()
}

fn words_of_event(e: &J, kind: &str) -> &[J] {
    match e.get("words") {
        Some(J::Arr(ws)) => ws,
        other => panic!("{kind} without a word array: {other:?}"),
    }
}

/// What a session reported: its final words (all commits, or the replace event's), and how many of each event.
#[derive(Default)]
struct Seen {
    committed: Vec<(String, f64, f64)>,
    replaced: Option<Vec<(String, f64, f64)>>,
    commits: usize,
    partials: usize,
    eous: usize,
}

impl Seen {
    fn final_words(&self) -> &[(String, f64, f64)] {
        self.replaced.as_deref().unwrap_or(&self.committed)
    }

    fn text(&self) -> String {
        self.final_words().iter().map(|w| w.0.as_str()).collect::<Vec<_>>().join(" ")
    }

    fn take(&mut self, events: &J) {
        let J::Arr(items) = events else { panic!("events are not an array: {events:?}") };
        for e in items {
            match e.get("type").unwrap().as_str() {
                "commit" => {
                    self.commits += 1;
                    self.committed.extend(word_times(words_of_event(e, "commit")));
                }
                "replace" => self.replaced = Some(word_times(words_of_event(e, "replace"))),
                "partial" => {
                    self.partials += 1;
                    for key in ["open", "tail"] {
                        assert!(matches!(e.get(key), Some(J::Arr(_))), "partial.{key} is not an array");
                    }
                }
                "eou" => {
                    self.eous += 1;
                    let (at, p) = (e.get("at").unwrap().as_num(), e.get("p").unwrap().as_num());
                    assert!(at >= 0.0 && (0.0..=1.0).contains(&p), "eou {at} {p}");
                }
                other => panic!("unknown event type {other}"),
            }
        }
        // words come out in order, each after the one before it
        for pair in self.final_words().windows(2) {
            assert!(pair[1].1 >= pair[0].2 - 0.05, "{} ({}) before {} ({}) ended", pair[1].0, pair[1].1, pair[0].0, pair[0].2);
        }
    }
}

unsafe extern "C" fn log_progress(user: *mut c_void, done: f32) {
    let log = unsafe { &*(user as *const Mutex<Vec<f32>>) };
    log.lock().unwrap().push(done);
}

/// An engine made through the C ABI, used through both APIs.
struct FfiEngine(*mut Engine);

impl FfiEngine {
    /// An engine on the test models with two threads and en-ru-uk.tzf loaded: (engine, model id).
    fn new(dir: &Path) -> (FfiEngine, i32) {
        let mut err = [0 as c_char; 512];
        let engine = unsafe { tc_engine_new(c(&dir.to_string_lossy()).as_ptr(), err.as_mut_ptr(), err.len()) };
        assert!(!engine.is_null(), "tc_engine_new: {}", unsafe { rs(err.as_ptr()) });
        let ffi = FfiEngine(engine);
        assert_eq!(unsafe { tc_version() }, 1);
        assert_eq!(unsafe { tc_engine_version() }, 10);
        assert_eq!(unsafe { tc_engine_set_threads(engine, 2) }, TC_OK);
        let id = ffi.load_model(&dir.join("en-ru-uk.tzf"));
        (ffi, id)
    }

    fn load_model(&self, path: &Path) -> i32 {
        let mut err = [0 as c_char; 512];
        let id = unsafe { tc_engine_load_model(self.0, c(&path.to_string_lossy()).as_ptr(), err.as_mut_ptr(), err.len()) };
        assert!(id >= 0, "tc_engine_load_model: {}", unsafe { rs(err.as_ptr()) });
        id
    }

    fn rust(&self) -> &Engine {
        unsafe { &*self.0 }
    }
}

impl Drop for FfiEngine {
    fn drop(&mut self) {
        unsafe { tc_engine_free(self.0) }
    }
}

fn check_transcript(what: &str, got: &str) {
    println!("{what}: {got}");
    assert_eq!(normalize(got), normalize(ENGINE_REFERENCE), "{what}: not the engine's reference transcript");
    let distance = edit_distance(&words_of(got), &words_of(WHISPER_REFERENCE));
    println!("{what}: word distance {distance} to Whisper's reference (the engine's known \"can\")");
    assert!(distance <= 1, "{what}: {distance} words from Whisper's reference");
}

#[test]
fn file_transcription() {
    let Some(t) = test_audio() else {
        eprintln!("skipped: TALKY_TEST_MODEL_DIR / TALKY_TEST_PCM not set");
        return;
    };
    let (ffi, id) = FfiEngine::new(&t.dir);
    let engine = ffi.rust();
    let dir = t.dir.to_string_lossy().into_owned();

    // the same path is one model; a bad one is an error with a reason; the languages come as JSON
    assert_eq!(ffi.load_model(&t.dir.join("en-ru-uk.tzf")), id);
    let mut err = [0 as c_char; 512];
    let bad_path = c(&format!("{dir}/no-such.tzf"));
    let bad = unsafe { tc_engine_load_model(ffi.0, bad_path.as_ptr(), err.as_mut_ptr(), err.len()) };
    assert_eq!(bad, TC_ERR_MODEL);
    let reason = unsafe { rs(err.as_ptr()) };
    assert!(reason.contains("no-such.tzf"), "{reason}");
    let mut small = [0 as c_char; 8];
    let need = unsafe { tc_engine_model_langs(ffi.0, id, small.as_mut_ptr(), small.len()) };
    assert!(need > 0);
    let mut langs = vec![0 as c_char; need as usize];
    assert_eq!(unsafe { tc_engine_model_langs(ffi.0, id, langs.as_mut_ptr(), langs.len()) }, 0);
    assert_eq!(
        parse(&unsafe { rs(langs.as_ptr()) }),
        J::Arr(vec![J::Str("en".into()), J::Str("ru".into()), J::Str("uk".into())])
    );
    assert_eq!(unsafe { tc_engine_unload_model(ffi.0, 99) }, TC_ERR_ARG);
    assert!(unsafe { rs(tc_last_error(ffi.0)) }.contains("unknown model id 99"));
    assert_eq!(engine.loaded_models(), vec![(id, t.dir.join("en-ru-uk.tzf"))]);
    assert_eq!(engine.threads(), 2);
    assert_eq!(engine.model_langs(id).unwrap(), ["en", "ru", "uk"]);

    // the C ABI, with a progress callback
    let log: Mutex<Vec<f32>> = Mutex::new(Vec::new());
    let started = Instant::now();
    let words = unsafe {
        tc_transcribe_file(ffi.0, id, c("en").as_ptr(), 1, t.pcm.as_ptr(), t.pcm.len(), &log as *const _ as *mut c_void, Some(log_progress))
    };
    let elapsed = started.elapsed().as_secs_f64();
    assert!(!words.is_null(), "tc_transcribe_file: {}", unsafe { rs(tc_last_error(ffi.0)) });
    let words_json = unsafe { rs(words) };
    let words = match parse(&words_json) {
        J::Arr(ws) => ws,
        other => panic!("not a word array: {other:?}"),
    };
    let seconds = t.pcm.len() as f64 / 16000.0;
    println!("tc_transcribe_file (beam 1): {} words of {seconds:.1} s in {elapsed:.2} s ({:.1}x real time)", words.len(), seconds / elapsed);
    println!("  words: {words_json}");
    check_transcript("tc_transcribe_file", &text(&words));
    let progress = log.lock().unwrap();
    assert!(progress.last() == Some(&1.0) && progress.iter().all(|d| (0.0..=1.0).contains(d)), "progress {progress:?}");
    assert!(progress.windows(2).all(|w| w[1] >= w[0]));
    println!("  progress: {} calls, the last {:?}", progress.len(), progress.last());
    drop(progress);

    // the Rust API gives the same words
    let mut calls = 0usize;
    let rust_words = engine
        .transcribe_file(id, "en", 1, &t.pcm, |done| {
            calls += 1;
            assert!((0.0..=1.0).contains(&done));
        })
        .unwrap();
    assert_eq!(json::words_json(&rust_words), words_json);
    assert!(calls >= 1);
    let bad = engine.transcribe_file(id, "fr", 1, &t.pcm, |_| {}).unwrap_err();
    assert_eq!(bad.code(), TC_ERR_LANG);
    assert!(engine.transcribe_file(99, "en", 1, &[], |_| {}).is_err());
    assert!(engine.transcribe_file(id, "en", 1, &[], |_| {}).unwrap().is_empty());

    // unloading frees the id; a later load takes the slot again
    engine.unload_model(id).unwrap();
    assert!(engine.model_langs(id).is_err());
    assert_eq!(engine.load_model(t.dir.join("en-ru-uk.tzf")).unwrap(), id);
}

#[test]
fn session_transcription() {
    let Some(t) = test_audio() else {
        eprintln!("skipped: TALKY_TEST_MODEL_DIR / TALKY_TEST_PCM not set");
        return;
    };
    let (ffi, id) = FfiEngine::new(&t.dir);
    let engine = ffi.rust();
    let mut err = [0 as c_char; 512];

    // exactly one language, one the pack has
    let session = unsafe { tc_session_start(ffi.0, id, c("en").as_ptr(), 1, err.as_mut_ptr(), err.len()) };
    assert!(!session.is_null(), "tc_session_start: {}", unsafe { rs(err.as_ptr()) });
    assert_eq!(unsafe { rs(tc_session_lang(session)) }, "en");
    let (list, none, missing) = (c("en,ru"), c(""), c("fr"));
    for (lang, why) in [(list.as_ptr(), "several"), (none.as_ptr(), "no language"), (missing.as_ptr(), "does not have"), (ptr::null(), "no language")] {
        let s = unsafe { tc_session_start(ffi.0, id, lang, 1, err.as_mut_ptr(), err.len()) };
        assert!(s.is_null(), "a session started for {why}");
        let reason = unsafe { rs(err.as_ptr()) };
        assert!(reason.contains(why), "{reason}");
    }

    let mut seen = Seen::default();
    let started = Instant::now();
    for chunk in t.pcm.chunks(6400) {
        let events = unsafe { tc_session_push(session, chunk.as_ptr(), chunk.len()) };
        assert!(!events.is_null());
        seen.take(&parse(&unsafe { rs(events) }));
    }
    let events = unsafe { tc_session_finish(session) };
    assert!(!events.is_null());
    seen.take(&parse(&unsafe { rs(events) }));
    let elapsed = started.elapsed().as_secs_f64();
    check_transcript("tc_session (0.4 s pushes, beam 1)", &seen.text());
    println!("  events: {} commits, {} partials, {} eou; {} final words in {elapsed:.2} s", seen.commits, seen.partials, seen.eous, seen.final_words().len());
    assert!(seen.commits >= 1 && seen.partials >= 1, "{} commits, {} partials", seen.commits, seen.partials);
    // after finish nothing changes
    assert_eq!(unsafe { rs(tc_session_push(session, t.pcm.as_ptr(), 1600)) }, "[]");
    assert_eq!(unsafe { rs(tc_session_finish(session)) }, "[]");
    unsafe { tc_session_set_context(session, c("Amir").as_ptr(), ptr::null(), ptr::null(), 0.0) };
    // the threads of a pack in use cannot change
    assert_eq!(unsafe { tc_engine_set_threads(ffi.0, 3) }, TC_ERR_STATE);
    unsafe { tc_session_free(session) };
    assert_eq!(unsafe { tc_engine_set_threads(ffi.0, 3) }, TC_OK);
    assert_eq!(engine.threads(), 3);

    // the Rust API, as the Tauri and JNI hosts use it
    let mut session = engine.session(id, "en", 1).unwrap();
    assert_eq!(session.lang(), "en");
    assert!(session.chunk_ms() > 0);
    let mut seen = Seen::default();
    for chunk in t.pcm.chunks(6400) {
        let events = session.push(chunk);
        seen.take(&parse(&json::events_json(&events)));
    }
    let last = session.finish_json().to_string();
    seen.take(&parse(&last));
    assert_eq!(session.finish_json(), "[]");
    check_transcript("Rust session", &seen.text());
    assert!(matches!(engine.session(id, "fr", 1), Err(e) if e.code() == TC_ERR_LANG));
    drop(session);

    // a session keeps its pack alive: unloading under it is safe, the pack goes when the session goes
    let mut session = engine.session(id, "en", 1).unwrap();
    engine.unload_model(id).unwrap();
    assert!(engine.model_langs(id).is_err());
    assert_eq!(session.lang(), "en");
    assert!(!session.push(&t.pcm[..16000]).is_empty() || !session.finish().is_empty());
    drop(session);
    assert_eq!(engine.load_model(t.dir.join("en-ru-uk.tzf")).unwrap(), id, "the free slot is used again");
}

#[test]
fn lid_hears_english() {
    let Some(t) = test_audio() else {
        eprintln!("skipped: TALKY_TEST_MODEL_DIR / TALKY_TEST_PCM not set");
        return;
    };
    let (ffi, _id) = FfiEngine::new(&t.dir);
    let engine = ffi.rust();
    assert!(engine.lid_has_vad(), "silero_vad.onnx: tinylid hears only speech with it");
    let langs = engine.lid_languages();
    assert!(langs.iter().any(|l| l == "en") && langs.iter().any(|l| l == "other"), "{langs:?}");

    let (lang, p) = engine.lid_detect(&t.pcm, &["en", "ru", "uk"]).unwrap().expect("the clip has speech");
    println!("tinylid, candidates en,ru,uk: {lang} {:.3}", p);
    assert_eq!(lang, "en");
    assert!(engine.lid_detect_sure(&t.pcm, &["en", "ru", "uk"], LID_SURE_P).unwrap().is_some());
    assert!(engine.lid_detect_sure(&t.pcm, &["en", "ru", "uk"], 1.5).unwrap().is_none(), "no bar above 1 is ever met");
    // every language tinylid knows: English wins, not "other"
    let (lang, _) = engine.lid_detect(&t.pcm, &[]).unwrap().unwrap();
    assert_eq!(lang, "en");
    // only candidates that are not spoken: the likeliest of them is still the answer
    let (lang, p) = engine.lid_detect(&t.pcm, &["ru", "uk"]).unwrap().unwrap();
    assert!(lang == "ru" || lang == "uk", "{lang}");
    println!("tinylid, only ru,uk listed: {lang} {:.3}", p);
    // silence: no speech, no answer
    let silence = vec![0.0f32; 16000 * 3];
    assert!(engine.lid_detect(&silence, &["en", "ru", "uk"]).unwrap().is_none());
    assert!(engine.lid_detect(&[], &["en"]).unwrap().is_none());

    // the C ABI
    let (cands, others) = (c("en,ru,uk"), c("ru,uk"));
    let mut out = [0 as c_char; 32];
    let mut prob = 0.0f32;
    let rc = unsafe { tc_lid_detect(ffi.0, t.pcm.as_ptr(), t.pcm.len(), cands.as_ptr(), out.as_mut_ptr(), out.len(), &mut prob) };
    assert_eq!(rc, 1);
    assert_eq!(unsafe { rs(out.as_ptr()) }, "en");
    assert!(prob >= LID_SURE_P, "{prob}");
    println!("tc_lid_detect: {rc}, {}, p {:.3}", unsafe { rs(out.as_ptr()) }, prob);
    let rc = unsafe { tc_lid_detect(ffi.0, silence.as_ptr(), silence.len(), cands.as_ptr(), out.as_mut_ptr(), out.len(), &mut prob) };
    assert_eq!((rc, unsafe { rs(out.as_ptr()) }), (0, String::new()));
    let rc = unsafe { tc_lid_detect(ffi.0, t.pcm.as_ptr(), t.pcm.len(), others.as_ptr(), out.as_mut_ptr(), out.len(), &mut prob) };
    assert_eq!(rc, 0, "English with only ru,uk listed is not a sure answer");
    assert_ne!(unsafe { rs(out.as_ptr()) }, "", "but the likeliest is given");
    println!("tc_lid_detect, only ru,uk listed: {rc}, {}, p {:.3}", unsafe { rs(out.as_ptr()) }, prob);
    let rc = unsafe { tc_lid_detect_ex(ffi.0, t.pcm.as_ptr(), t.pcm.len(), others.as_ptr(), 0.0, out.as_mut_ptr(), out.len(), &mut prob) };
    assert_eq!(rc, 1, "with no bar, the likeliest listed is the answer");
    let mut tiny = [0 as c_char; 2];
    let rc = unsafe { tc_lid_detect(ffi.0, t.pcm.as_ptr(), t.pcm.len(), ptr::null(), tiny.as_mut_ptr(), tiny.len(), &mut prob) };
    assert_eq!(rc, TC_ERR_TOOSMALL);
    let rc = unsafe { tc_lid_detect(ffi.0, ptr::null(), 10, ptr::null(), out.as_mut_ptr(), out.len(), &mut prob) };
    assert_eq!(rc, TC_ERR_ARG);
}
