//! Benchmark CLI on the real engine: transcribes a WAV and prints one JSON line.
//! `cargo run --release --example bench -- <models_dir> <file.wav> [lang|auto] [beam]`
//! The output feeds `tools/ci/benchmark.py` (WER/CER/RTF tables). The same models, resampler and
//! full-context decode as the web app and the desktop app, so the text is the same.
use std::time::Instant;
use talky_core::audio::resample_16k;
use talky_core::Engine;

fn wav(bytes: &[u8]) -> (usize, u32, Vec<f32>) {
    assert!(bytes.len() > 44 && &bytes[..4] == b"RIFF", "not a WAV file");
    let ch = u16::from_le_bytes([bytes[22], bytes[23]]) as usize;
    let rate = u32::from_le_bytes([bytes[24], bytes[25], bytes[26], bytes[27]]);
    let fmt = u16::from_le_bytes([bytes[20], bytes[21]]);
    let mut pos = 12;
    let mut data = None;
    while pos + 8 <= bytes.len() {
        let len = u32::from_le_bytes([bytes[pos + 4], bytes[pos + 5], bytes[pos + 6], bytes[pos + 7]]) as usize;
        if &bytes[pos..pos + 4] == b"data" {
            data = Some(&bytes[pos + 8..(pos + 8 + len).min(bytes.len())]);
        }
        pos += 8 + len + (len & 1);
    }
    let data = data.expect("WAV without data");
    let raw: Vec<f32> = match fmt {
        1 => data.chunks_exact(2).map(|b| i16::from_le_bytes([b[0], b[1]]) as f32 / 32768.0).collect(),
        3 => data.chunks_exact(4).map(|b| f32::from_le_bytes([b[0], b[1], b[2], b[3]])).collect(),
        _ => panic!("unsupported WAV encoding"),
    };
    (ch, rate, raw)
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    if args.len() < 3 {
        eprintln!("usage: bench <models_dir> <file.wav> [lang|auto] [beam]");
        std::process::exit(2);
    }
    let (dir, file) = (&args[1], &args[2]);
    let want = args.get(3).map(|s| s.as_str()).unwrap_or("auto");
    let beam: u32 = args.get(4).map(|s| s.parse().unwrap_or(1)).unwrap_or(1);
    let (ch, rate, raw) = wav(&std::fs::read(file).expect("cannot read the WAV"));
    let frames = raw.len() / ch.max(1);
    let mut out = vec![0f32; frames * 16000 / rate as usize + 32000];
    let n = resample_16k(&raw, frames, ch.max(1) as u32, rate as f64, &mut out).expect("resampler");
    let pcm = &out[..n];
    let audio_sec = pcm.len() as f64 / 16000.0;

    let engine = Engine::new(dir).expect("engine");
    let _ = engine.set_threads(std::thread::available_parallelism().map(|n| n.get()).unwrap_or(4).min(4));
    let lid_start = Instant::now();
    let langs = engine.lid_languages();
    let names: Vec<&str> = langs.iter().map(|s| s.as_str()).collect();
    let probe = &pcm[..pcm.len().min(30 * 16000)];
    let mut lid = serde_json::json!(null);
    let mut lang = want.to_string();
    if want == "auto" {
        let sure = engine.lid_detect_sure(probe, &names, 0.6).ok().flatten();
        let any = engine.lid_detect(probe, &names).ok().flatten();
        lid = serde_json::json!({ "sure": sure.clone().map(|(l, p)| serde_json::json!([l, p])), "likeliest": any.clone().map(|(l, p)| serde_json::json!([l, p])) });
        lang = match sure {
            Some((l, _)) => l,
            None => match any {
                Some((l, _)) => l,
                None => "en".to_string(),
            },
        };
    }
    let lid_sec = lid_start.elapsed().as_secs_f64();
    let manifest: serde_json::Value = serde_json::from_str(include_str!("../../../desktop/models.json")).expect("models.json");
    let pack = manifest["model_of"][lang.as_str()].as_u64().map(|i| i as usize).or_else(|| {
        // a pack language (not a tinylid code): find the pack that lists it
        manifest["models"].as_array().and_then(|ms| ms.iter().position(|m| m["langs"].as_array().map(|ls| ls.iter().any(|l| l == &lang)).unwrap_or(false)))
    });
    let pack = match pack {
        Some(p) => p,
        None => {
            eprintln!("no model pack for language {lang}");
            std::process::exit(3);
        }
    };
    let file_name = manifest["models"][pack]["file"].as_str().expect("pack file");
    let code = {
        let p = &manifest["models"][pack];
        let l = manifest["codes"][lang.as_str()].as_str().unwrap_or(&lang).to_string();
        if p["langs"].as_array().unwrap().iter().any(|t| t == &l) { l } else { lang.clone() }
    };
    let load_start = Instant::now();
    let model_id = engine.load_model(std::path::Path::new(dir).join(file_name)).expect("load model");
    let load_sec = load_start.elapsed().as_secs_f64();
    let t0 = Instant::now();
    let words = match engine.transcribe_file(model_id, &code, beam, pcm, |_| {}) {
        Ok(w) => w,
        Err(e) => {
            eprintln!("engine: {e}");
            std::process::exit(4);
        }
    };
    let decode_sec = t0.elapsed().as_secs_f64();
    let text = words.iter().enumerate().fold(String::new(), |mut s, (i, w)| {
        if w.text == "\n" || w.text == "\n\n" { s.push_str(&w.text); return s; }
        if i > 0 && !w.join { s.push(' '); }
        s.push_str(&w.text);
        s
    });
    // the streaming path (what a live recording shows before any final pass): 0.32 s pushes, then finish;
    // the words are tracked the way the app's transcript does (commit appends, replace rewrites)
    let t1 = Instant::now();
    let mut stream_words: Vec<serde_json::Value> = Vec::new();
    let session_ok = engine.session(model_id, &code, beam).map(|mut sess| {
        let mut apply = |json: &str, out: &mut Vec<serde_json::Value>| {
            if let Ok(serde_json::Value::Array(evs)) = serde_json::from_str::<serde_json::Value>(json) {
                for e in evs {
                    match e["type"].as_str() {
                        Some("commit") => out.extend(e["words"].as_array().cloned().unwrap_or_default()),
                        Some("replace") => *out = e["words"].as_array().cloned().unwrap_or_default(),
                        _ => {}
                    }
                }
            }
        };
        for seg in pcm.chunks(5120) {
            apply(&sess.push_json(seg).to_string(), &mut stream_words);
        }
        apply(&sess.finish_json().to_string(), &mut stream_words);
    }).is_ok();
    let session_text = stream_words.iter().enumerate().fold(String::new(), |mut s, (i, w)| {
        let text = w["text"].as_str().unwrap_or("");
        if text == "\n" || text == "\n\n" { s.push_str(text); return s; }
        if i > 0 && w["join"].as_bool() != Some(true) { s.push(' '); }
        s.push_str(text);
        s
    });
    let session_words = stream_words.len();
    let session_sec = t1.elapsed().as_secs_f64();
    let word_json: Vec<serde_json::Value> = words.iter().map(|w| serde_json::json!({ "text": w.text, "start": w.start, "end": w.end, "join": w.join })).collect();
    println!(
        "{}",
        serde_json::json!({
            "file": file, "lang": lang, "pack": file_name, "beam": beam, "lid": lid, "lid_sec": lid_sec,
            "load_sec": load_sec, "audio_sec": audio_sec, "decode_sec": decode_sec,
            "rtf": if audio_sec > 0.0 { decode_sec / audio_sec } else { 0.0 }, "speed": if decode_sec > 0.0 { audio_sec / decode_sec } else { 0.0 },
            "words": words.len(), "text": text, "timeline": word_json, "session_words": session_words, "session_text": session_text, "session_ok": session_ok, "session_sec": session_sec,
        })
    );
}
