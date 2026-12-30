//! Diagnostic: what tinylid says about a WAV file. `cargo run --example lid_probe -- <models_dir> <file.wav>`
use talky_core::Engine;
fn main() {
    let args: Vec<String> = std::env::args().collect();
    let (dir, file) = (&args[1], &args[2]);
    let bytes = std::fs::read(file).unwrap();
    let (ch, rate, mut pos) = (u16::from_le_bytes([bytes[22], bytes[23]]) as usize, u32::from_le_bytes([bytes[24], bytes[25], bytes[26], bytes[27]]) as f64, 44usize);
    let raw: Vec<f32> = bytes[pos..].chunks_exact(2).map(|b| i16::from_le_bytes([b[0], b[1]]) as f32 / 32768.0).collect();
    let frames = raw.len() / ch;
    let mut out = vec![0f32; frames * 16000 / (rate as usize) + 32000];
    let n = talky_core::audio::resample_16k(&raw, frames, ch as u32, rate, &mut out).unwrap();
    let pcm = &out[..n];
    pos = 0; let _ = pos;
    let engine = Engine::new(dir).unwrap();
    let langs = engine.lid_languages();
    let names: Vec<&str> = langs.iter().map(|s| s.as_str()).collect();
    println!("{}: {:.1}s, {} lid languages", file, pcm.len() as f64 / 16000.0, names.len());
    for (sec, min_p) in [(1usize, 0.85f32), (2, 0.75), (5, 0.6), (10, 0.6)] {
        let end = (sec * 16000).min(pcm.len());
        let sure = engine.lid_detect_sure(&pcm[..end], &names, min_p);
        let any = engine.lid_detect(&pcm[..end], &names);
        println!("{sec:>2}s sure(>={min_p}): {:?} | likeliest: {:?}", sure.map(|r| r.map(|(l, p)| (l, (p * 1000.0) as u32))), any.map(|r| r.map(|(l, p)| (l, (p * 1000.0) as u32))));
    }
}
