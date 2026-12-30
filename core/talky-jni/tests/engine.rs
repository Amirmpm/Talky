//! The bridge on the real engine: `en-ru-uk.tzf` transcribes the public-domain JFK clip through the bridge, as a
//! live session fed in the app's 0.32 s pushes (directly, and from a 48 kHz "microphone" through the bridge's
//! resampler), as the final pass, and tinylid hears English in it on the auto-detection schedule.
//!
//! The tests run only with `TALKY_TEST_MODEL_DIR` (a directory holding en-ru-uk.tzf, silero_vad.onnx, tinylid.bin and
//! tinypar.tpar) and `TALKY_TEST_WAV` (the clip as a 16 kHz mono 16-bit PCM WAV, `tests/desktop/jfk16k.wav`), as CI
//! sets them; without them they print that they are skipped. The 48 kHz test also takes `TALKY_TEST_WAV48` (the
//! same clip resampled to 48 kHz mono 16-bit PCM, `ffmpeg -i jfk16k.wav -ar 48000 -c:a pcm_s16le jfk48k.wav`) and
//! is skipped without it.

use std::path::{Path, PathBuf};

use talky_jni::bridge::{self, open_counts};
use talky_jni::lid::{speech_only, LID_AT, LID_MOVE, PUSH, RATE};

mod support;
use support::{parse, J};

/// The tests share the bridge's three handle tables and count their open handles, so they run one at a time.
static ONE_AT_A_TIME: std::sync::Mutex<()> = std::sync::Mutex::new(());
fn alone() -> std::sync::MutexGuard<'static, ()> {
    ONE_AT_A_TIME.lock().unwrap_or_else(|e| e.into_inner())
}

/// What the engine (tinyasr c2e03f2, en-ru-uk.tzf) writes for this clip: recorded by the Talky web harness on the
/// WebAssembly build of the same engine, asserted on the native build by `talky-core`'s own test.
const ENGINE_REFERENCE: &str =
    "And so my fellow Americans. Ask not what your country can do for you. Ask what you can do for your country.";
/// Whisper's own transcript of the clip, the reference of the task: the same words, without punctuation.
const WHISPER_REFERENCE: &str =
    "And so my fellow Americans ask not what your country can do for you ask what you can do for your country.";

struct TestAudio {
    dir: PathBuf,
    pcm: Vec<f32>,
}

/// A WAV file (PCM 16-bit or 32-bit float, any rate and channels): (channels, rate, interleaved samples).
fn wav_read(path: &Path) -> (u32, u32, Vec<f32>) {
    let bytes = std::fs::read(path).unwrap_or_else(|e| panic!("{}: {e}", path.display()));
    assert!(bytes.len() >= 12 && &bytes[..4] == b"RIFF" && &bytes[8..12] == b"WAVE", "{}: not a WAV file", path.display());
    let mut pos = 12;
    let (mut fmt, mut ch, mut rate) = (0u16, 0u16, 0u32);
    let mut data: Option<&[u8]> = None;
    while pos + 8 <= bytes.len() {
        let len = u32::from_le_bytes(bytes[pos + 4..pos + 8].try_into().unwrap()) as usize;
        let body = bytes.get(pos + 8..pos + 8 + len).unwrap_or_else(|| panic!("{}: truncated WAV", path.display()));
        match &bytes[pos..pos + 4] {
            b"fmt " if len >= 16 => {
                fmt = u16::from_le_bytes(body[0..2].try_into().unwrap());
                ch = u16::from_le_bytes(body[2..4].try_into().unwrap());
                rate = u32::from_le_bytes(body[4..8].try_into().unwrap());
            }
            b"data" => data = Some(body),
            _ => {}
        }
        pos += 8 + len + (len & 1);
    }
    let data = data.unwrap_or_else(|| panic!("{}: no audio data", path.display()));
    // (`as_chunks` would need Rust 1.88; the crates' minimum is 1.85)
    #[allow(clippy::chunks_exact_to_as_chunks)]
    let samples: Vec<f32> = match fmt {
        1 => data.chunks_exact(2).map(|b| i16::from_le_bytes([b[0], b[1]]) as f32 / 32768.0).collect(),
        3 => data.chunks_exact(4).map(|b| f32::from_le_bytes([b[0], b[1], b[2], b[3]])).collect(),
        other => panic!("{}: WAV format {other}", path.display()),
    };
    (ch.max(1) as u32, rate.max(1), samples)
}

/// A WAV file as 16 kHz mono f32, through the bridge's resampler when the file is not that already.
fn wav_16k(path: &Path) -> Vec<f32> {
    let (ch, rate, input) = wav_read(path);
    if ch == 1 && rate == 16000 {
        return input;
    }
    let rs = bridge::resampler_create(rate as f64, ch).unwrap();
    let mut out = Vec::new();
    for chunk in input.chunks(4800 * ch as usize) {
        out.extend(bridge::resampler_process(rs, chunk).unwrap());
    }
    out.extend(bridge::resampler_flush(rs).unwrap());
    assert!(bridge::resampler_close(rs));
    out
}

fn test_audio() -> Option<TestAudio> {
    let dir = std::env::var_os("TALKY_TEST_MODEL_DIR")?;
    let wav = std::env::var_os("TALKY_TEST_WAV")?;
    let pcm = wav_16k(Path::new(&wav));
    println!("{}: {:.2} s", PathBuf::from(&wav).display(), pcm.len() as f64 / RATE as f64);
    Some(TestAudio { dir: PathBuf::from(dir), pcm })
}

/// Lower-case, punctuation and line breaks dropped, single spaces: how two transcripts are compared.
fn normalize(s: &str) -> String {
    s.to_lowercase().split(|ch: char| !ch.is_alphanumeric()).filter(|w| !w.is_empty()).collect::<Vec<_>>().join(" ")
}

fn words_of(s: &str) -> Vec<String> {
    normalize(s).split_whitespace().map(str::to_string).collect()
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

/// What a session reported, folded as the apps fold it: commits append, a replace event rewrites.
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

    fn take(&mut self, events_json: &str) {
        let J::Arr(items) = parse(events_json) else { panic!("events are not an array: {events_json}") };
        for e in items {
            match e.get("type").unwrap().as_str() {
                "commit" => {
                    self.commits += 1;
                    self.committed.extend(word_times(e.get("words").unwrap().as_array()));
                }
                "replace" => self.replaced = Some(word_times(e.get("words").unwrap().as_array())),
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
        for pair in self.final_words().windows(2) {
            assert!(pair[1].1 >= pair[0].2 - 0.05, "{} ({}) before {} ({}) ended", pair[1].0, pair[1].1, pair[0].0, pair[0].2);
        }
    }
}

impl J {
    fn as_array(&self) -> &[J] {
        match self {
            J::Arr(a) => a,
            other => panic!("not an array: {other:?}"),
        }
    }
}

fn check_transcript(what: &str, got: &str) {
    println!("{what}: {got}");
    assert_eq!(normalize(got), normalize(ENGINE_REFERENCE), "{what}: not the engine's reference transcript");
    assert_eq!(words_of(got), words_of(WHISPER_REFERENCE), "{what}: not Whisper's reference transcript");
}

/// An engine on the test models with en-ru-uk.tzf loaded (two threads), as the app has it after a start.
fn started_engine(dir: &Path) -> (bridge::EngineHandle, i32) {
    let engine = bridge::engine_create(&dir.to_string_lossy()).unwrap();
    bridge::engine_set_threads(engine, 2).unwrap();
    let id = bridge::engine_load_model(engine, &dir.join("en-ru-uk.tzf").to_string_lossy()).unwrap();
    (engine, id)
}

/// Feeds `pcm` to a new session in `lang` with pushes of `PUSH` samples and a final partial push, as the app does;
/// answers what it reported.
fn run_session(engine: bridge::EngineHandle, model: i32, lang: &str, pcm: &[f32]) -> Seen {
    let session = bridge::session_start(engine, model, lang, 1).unwrap();
    assert_eq!(bridge::session_lang(session).unwrap(), lang);
    let mut seen = Seen::default();
    let mut pushed = 0;
    while pcm.len() - pushed >= PUSH {
        seen.take(&bridge::session_push(session, &pcm[pushed..pushed + PUSH]).unwrap());
        pushed += PUSH;
    }
    seen.take(&bridge::session_push(session, &pcm[pushed..]).unwrap());
    seen.take(&bridge::session_finish(session).unwrap());
    assert!(bridge::session_close(session));
    assert!(!bridge::session_close(session), "closed twice: the second is a no-op");
    seen
}

#[test]
fn engine_models_and_languages() {
    let _alone = alone();
    let Some(t) = test_audio() else {
        eprintln!("skipped: TALKY_TEST_MODEL_DIR / TALKY_TEST_WAV not set");
        return;
    };
    let before = open_counts();
    let (engine, id) = started_engine(&t.dir);
    assert_eq!(open_counts(), (before.0 + 1, before.1, before.2));
    let path = |f: &str| t.dir.join(f).to_string_lossy().into_owned();

    // the version text has the three parts
    let v = bridge::version();
    println!("{v}");
    assert!(v.contains("tinyasr 10") && v.contains("talky-core ABI 1"));

    // tinylid's languages, as the app lists them as candidates
    let langs = bridge::engine_lid_languages(engine).unwrap();
    assert!(langs.iter().any(|l| l == "en") && langs.iter().any(|l| l == "other"), "{langs:?}");

    // loading the pack that is loaded gives its id; loading another pack unloads the first (one pack at a time)
    assert_eq!(bridge::engine_load_model(engine, &path("en-ru-uk.tzf")).unwrap(), id);
    assert_eq!(bridge::engine_loaded_models(engine).unwrap(), vec![(id, path("en-ru-uk.tzf"))]);
    let fa = bridge::engine_load_model(engine, &path("fa.tzf")).unwrap();
    let loaded = bridge::engine_loaded_models(engine).unwrap();
    assert_eq!(loaded.len(), 1);
    assert_eq!(loaded[0], (fa, path("fa.tzf")));
    assert_eq!(bridge::engine_load_model(engine, &path("en-ru-uk.tzf")).unwrap(), id, "the free slot is used again");
    assert_eq!(bridge::engine_loaded_models(engine).unwrap(), vec![(id, path("en-ru-uk.tzf"))]);

    // a bad path fails with its reason and leaves the loaded pack alone
    let e = bridge::engine_load_model(engine, &path("no-such.tzf")).unwrap_err();
    assert!(matches!(e, talky_core::Error::Model(ref m) if m.contains("no-such.tzf")), "{e}");
    assert_eq!(bridge::engine_loaded_models(engine).unwrap().len(), 1);
    let e = bridge::engine_unload_model(engine, 99).unwrap_err();
    assert!(matches!(e, talky_core::Error::Arg(_)));

    // a language the pack lacks, a model that is not loaded, a bad handle
    assert!(matches!(bridge::session_start(engine, id, "fr", 1), Err(talky_core::Error::Lang(_))));
    assert!(matches!(bridge::session_start(engine, 99, "en", 1), Err(talky_core::Error::Arg(_))));
    assert!(matches!(bridge::engine_lid_languages(bridge::EngineHandle::from_raw(5)), Err(talky_core::Error::Arg(_))));

    // closing: once
    assert!(bridge::engine_close(engine));
    assert!(!bridge::engine_close(engine));
    assert_eq!(open_counts(), before);
}

#[test]
fn session_from_pushes() {
    let _alone = alone();
    let Some(t) = test_audio() else {
        eprintln!("skipped: TALKY_TEST_MODEL_DIR / TALKY_TEST_WAV not set");
        return;
    };
    let before = open_counts();
    let (engine, id) = started_engine(&t.dir);
    let started = std::time::Instant::now();
    let seen = run_session(engine, id, "en", &t.pcm);
    println!("  {} commits, {} partials, {} eou; {} final words in {:.2} s", seen.commits, seen.partials, seen.eous, seen.final_words().len(), started.elapsed().as_secs_f64());
    check_transcript("session (0.32 s pushes, beam 1)", &seen.text());
    assert!(seen.commits >= 1 && seen.partials >= 1, "{} commits, {} partials", seen.commits, seen.partials);
    assert_eq!(seen.final_words().len(), 22);
    // the words carry the engine's timestamps: 0 to the clip's length
    let last = seen.final_words().last().unwrap();
    assert!(last.2 > 10.0 && last.2 <= 11.05, "the last word ends at {}", last.2);
    assert_eq!(open_counts(), (before.0 + 1, before.1, before.2), "the session is closed, the engine is open");
    assert!(bridge::engine_close(engine));
    assert_eq!(open_counts(), before);
}

/// The words of two transcripts side by side are compared by their edit distance (insertions, deletions,
/// substitutions of a word).
fn edit_distance(a: &[String], b: &[String]) -> usize {
    let mut d: Vec<usize> = (0..=b.len()).collect();
    for (i, x) in a.iter().enumerate() {
        let mut prev = d[0];
        d[0] = i + 1;
        for (j, y) in b.iter().enumerate() {
            let cur = d[j + 1];
            d[j + 1] = (d[j] + 1).min(d[j + 1] + 1).min(prev + usize::from(x != y));
            prev = cur;
        }
    }
    d[b.len()]
}

/// The app's microphone path: a 48 kHz mono stream (the clip resampled to 48 kHz) in the sizes a device's buffer
/// delivers, through the bridge's streaming resampler, then the session with 0.32 s pushes. Two resamplings change
/// the samples slightly, and the streaming decoder may hear a word differently then: the transcript must be the
/// reference's within two words.
#[test]
fn session_from_a_48khz_microphone() {
    let _alone = alone();
    let Some(t) = test_audio() else {
        eprintln!("skipped: TALKY_TEST_MODEL_DIR / TALKY_TEST_WAV not set");
        return;
    };
    let Some(wav48) = std::env::var_os("TALKY_TEST_WAV48") else {
        eprintln!("skipped: TALKY_TEST_WAV48 not set");
        return;
    };
    let before = open_counts();
    let (engine, id) = started_engine(&t.dir);
    let (ch, rate, mic) = wav_read(Path::new(&wav48));
    assert_eq!((ch, rate), (1, 48000), "{}: the 48 kHz mono clip is expected", PathBuf::from(&wav48).display());
    assert_eq!(mic.len(), t.pcm.len() * 3, "48 kHz: three samples per 16 kHz sample");
    let rs = bridge::resampler_create(48000.0, 1).unwrap();
    let session = bridge::session_start(engine, id, "en", 1).unwrap();
    let mut seen = Seen::default();
    let mut pending: Vec<f32> = Vec::new();
    let mut pushed = 0usize;
    let mut at = 0usize;
    // the device's buffer: 960 frames (20 ms) at 48 kHz, with a few larger reads
    let sizes = [960usize, 960, 1920, 960, 1440, 960];
    let mut k = 0;
    while at < mic.len() {
        let n = sizes[k % sizes.len()].min(mic.len() - at);
        k += 1;
        pending.extend(bridge::resampler_process(rs, &mic[at..at + n]).unwrap());
        at += n;
        while pending.len() - pushed >= PUSH {
            seen.take(&bridge::session_push(session, &pending[pushed..pushed + PUSH]).unwrap());
            pushed += PUSH;
        }
    }
    pending.extend(bridge::resampler_flush(rs).unwrap());
    let resampled = pending.len();
    while pending.len() - pushed >= PUSH {
        seen.take(&bridge::session_push(session, &pending[pushed..pushed + PUSH]).unwrap());
        pushed += PUSH;
    }
    seen.take(&bridge::session_push(session, &pending[pushed..]).unwrap());
    seen.take(&bridge::session_finish(session).unwrap());
    println!("  {} 48 kHz samples -> {resampled} 16 kHz samples ({} in the clip)", mic.len(), t.pcm.len());
    assert!(resampled >= t.pcm.len() && resampled <= t.pcm.len() + 8, "{resampled}");
    println!("session (48 kHz microphone through the resampler): {}", seen.text());
    let distance = edit_distance(&words_of(&seen.text()), &words_of(WHISPER_REFERENCE));
    assert!(distance <= 2, "{} words differ from the reference: {}", distance, seen.text());
    assert!(seen.commits >= 1);
    assert!(bridge::session_close(session));
    assert!(bridge::resampler_close(rs));
    assert!(bridge::engine_close(engine));
    assert_eq!(open_counts(), before);
}

#[test]
fn language_identification_on_the_schedule() {
    let _alone = alone();
    let Some(t) = test_audio() else {
        eprintln!("skipped: TALKY_TEST_MODEL_DIR / TALKY_TEST_WAV not set");
        return;
    };
    let before = open_counts();
    let (engine, _id) = started_engine(&t.dir);
    let candidates: Vec<String> = bridge::engine_lid_languages(engine).unwrap();

    // the speech of the clip, without the silence around it
    let sp = speech_only(&t.pcm);
    println!("  speech_only: {} of {} samples kept", sp.len(), t.pcm.len());
    assert!(sp.len() >= 2 * RATE && sp.len() <= t.pcm.len());
    assert!(sp.len() % 480 == 0);

    // the web app's autoStep: ask about the first `sec` seconds of speech once that much is captured, with the
    // step's bar; the step moves on whether or not tinylid was sure, and a sure answer acts. On this clip the first
    // second is not sure enough for the 0.85 bar, the first two are for 0.75: English is confirmed at the second ask.
    let mut sure_at = Vec::new();
    for (step, (sec, min_p)) in LID_AT.iter().enumerate() {
        let n = (sec * RATE).min(sp.len());
        let answer = bridge::lid_detect_sure(engine, &sp[..n], &candidates, 0.0).unwrap();
        let verdict = bridge::lid_detect_sure(engine, &sp[..n], &candidates, *min_p).unwrap();
        println!("  step {step}: the first {sec} s, bar {min_p}: {answer:?} -> sure: {verdict:?}");
        if let Some((lang, p)) = verdict {
            sure_at.push((step, lang, p));
        }
    }
    let (step, lang, p) = sure_at.first().cloned().expect("English is sure on this clip");
    assert_eq!((step, lang.as_str()), (1, "en"), "sure first at the second ask (the first second is below its 0.85 bar)");
    assert!(p >= LID_AT[1].1 && p < 1.0, "{p}");
    assert_eq!(bridge::lid_detect_sure(engine, &sp[..RATE], &candidates, LID_AT[0].1).unwrap(), None, "one second is below the 0.85 bar");

    // the likeliest answer whatever its probability: English here, as the "lang|p" text
    let (lang, p) = bridge::lid_detect(engine, &sp[..2 * RATE], &candidates).unwrap().expect("speech, and tinylid knows English");
    assert_eq!((lang.as_str(), p >= 0.9), ("en", true));
    assert!(bridge::lid_detect(engine, &vec![0.0; 16000 * 3], &candidates).unwrap().is_none());
    assert!(bridge::lid_detect(engine, &t.pcm, &["xx".to_string()]).unwrap().is_none(), "no candidate tinylid knows");
    // no bar above 1 is ever met; silence gives nothing; candidates that are not spoken give nothing sure
    assert!(bridge::lid_detect_sure(engine, &t.pcm, &candidates, 1.5).unwrap().is_none());
    assert!(bridge::lid_detect_sure(engine, &vec![0.0; 16000 * 3], &candidates, 0.5).unwrap().is_none());
    let others: Vec<String> = ["ru", "uk"].iter().map(|s| s.to_string()).collect();
    assert!(bridge::lid_detect_sure(engine, &t.pcm, &others, 0.6).unwrap().is_none(), "English with only ru, uk listed");
    // with every language tinylid knows as candidates, English is still the answer
    let (lang, p) = bridge::lid_detect_sure(engine, &t.pcm, &[], 0.5).unwrap().unwrap();
    assert_eq!(lang, "en");
    assert_eq!(format!("{lang}|{p:.3}"), format!("en|{p:.3}"));
    assert!(LID_MOVE < LID_AT[4].1);
    assert!(bridge::engine_close(engine));
    assert_eq!(open_counts(), before);
}

#[test]
fn final_pass_transcription_and_wav() {
    let _alone = alone();
    let Some(t) = test_audio() else {
        eprintln!("skipped: TALKY_TEST_MODEL_DIR / TALKY_TEST_WAV not set");
        return;
    };
    let before = open_counts();
    let (engine, id) = started_engine(&t.dir);
    // beam 4 over the whole recording: the final pass of the app
    let started = std::time::Instant::now();
    let words_json = bridge::transcribe(engine, id, "en", 4, &t.pcm).unwrap();
    println!("  transcribe (beam 4): {:.2} s", started.elapsed().as_secs_f64());
    let words = match parse(&words_json) {
        J::Arr(ws) => ws,
        other => panic!("not a word array: {other:?}"),
    };
    check_transcript("transcribe (beam 4)", &text(&words));
    assert_eq!(word_times(&words).len(), 22);
    // the same words with beam 1 and with the engine's own text
    let beam1 = match parse(&bridge::transcribe(engine, id, "en", 1, &t.pcm).unwrap()) {
        J::Arr(ws) => ws,
        other => panic!("not a word array: {other:?}"),
    };
    assert_eq!(text(&beam1), text(&words));
    assert!(matches!(bridge::transcribe(engine, id, "fr", 1, &t.pcm), Err(talky_core::Error::Lang(_))));
    assert_eq!(bridge::transcribe(engine, id, "en", 1, &[]).unwrap(), "[]");

    // the recording as a WAV: what the app plays words from
    let dir = std::env::temp_dir().join(format!("talky-jni-test-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let path = dir.join("recording.wav");
    bridge::wav_write(path.to_str().unwrap(), &t.pcm).unwrap();
    let bytes = std::fs::read(&path).unwrap();
    assert_eq!(bytes.len(), 44 + 2 * t.pcm.len());
    assert_eq!(&bytes[..4], b"RIFF");
    assert_eq!(&bytes[24..28], &16000u32.to_le_bytes());
    assert_eq!(&bytes[34..36], &16u16.to_le_bytes());
    assert_eq!(wav_16k(&path).len(), t.pcm.len());
    assert!(matches!(bridge::wav_write("", &t.pcm), Err(talky_core::Error::Arg(_))));
    assert!(matches!(bridge::wav_write(dir.join("no-such-dir").join("x.wav").to_str().unwrap(), &t.pcm), Err(talky_core::Error::Io(_))));
    std::fs::remove_dir_all(&dir).unwrap();
    assert!(bridge::engine_close(engine));
    assert_eq!(open_counts(), before);
}
