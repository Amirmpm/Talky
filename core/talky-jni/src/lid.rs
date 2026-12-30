//! What the Kotlin recorder needs for language auto-detection, kept on the Rust side so it is the desktop's code
//! and can be tested here: the audio filter that gives tinylid only the speech of a recording, and the web app's
//! schedule (after how many seconds of audio to ask, with which minimum probability).

/// Samples of 16 kHz audio per second.
pub const RATE: usize = 16000;

/// Samples per session push (0.32 s): the web app's and the desktop app's chunk.
pub const PUSH: usize = 5120;

/// (seconds of audio captured, minimum probability) — the web app's `LID_AT`: after each of these durations the
/// host asks tinylid about the speech in the first `sec` seconds and accepts an answer of at least `min_p`.
pub const LID_AT: [(usize, f32); 5] = [(1, 0.85), (2, 0.75), (5, 0.6), (10, 0.6), (20, 0.6)];

/// At the end of a recording that auto-detection never settled, the likeliest language moves the transcript to its
/// pack when its probability is at least this (the web app's `LID_MOVE`).
pub const LID_MOVE: f32 = 0.4;

/// The frames of `a` (16 kHz mono) that hold speech, without the silence around them: the web app's `speechOnly`,
/// the desktop app's `speech_only`. Every 30 ms frame is kept when its energy is 12 dB or more above the recording's
/// 10th-percentile frame (the noise floor; the threshold never drops below -55 dB), with 200 ms of margin on either
/// side of a kept frame. Only whole frames are returned; the partial frame at the end is dropped.
pub fn speech_only(a: &[f32]) -> Vec<f32> {
    const HOP: usize = 480;
    let nfr = a.len() / HOP;
    if nfr == 0 {
        return Vec::new();
    }
    let mut db = vec![0f32; nfr];
    for (f, d) in db.iter_mut().enumerate() {
        let mut e = 0f32;
        for &x in &a[f * HOP..(f + 1) * HOP] {
            e += x * x;
        }
        *d = 10.0 * (e / HOP as f32 + 1e-12).log10();
    }
    let mut sorted = db.clone();
    sorted.sort_by(|x, y| x.partial_cmp(y).unwrap_or(std::cmp::Ordering::Equal));
    let fl = sorted[(nfr as f32 * 0.1) as usize];
    let thr = (fl + 12.0).max(-55.0);
    let pad = (0.2f32 / 0.03).round() as usize;
    let mut keep = vec![false; nfr];
    for (f, &d) in db.iter().enumerate() {
        if d > thr {
            let lo = f.saturating_sub(pad);
            let hi = (f + pad).min(nfr - 1);
            keep[lo..=hi].iter_mut().for_each(|k| *k = true);
        }
    }
    let mut out = Vec::with_capacity(keep.iter().filter(|k| **k).count() * HOP);
    for (f, k) in keep.iter().enumerate() {
        if *k {
            out.extend_from_slice(&a[f * HOP..(f + 1) * HOP]);
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A 1 kHz tone of amplitude `amp` for `sec` seconds, after `lead` seconds of silence.
    fn tone(amp: f32, lead: f64, sec: f64) -> Vec<f32> {
        let n = ((lead + sec) * RATE as f64) as usize;
        (0..n)
            .map(|i| {
                let t = i as f64 / RATE as f64;
                if t < lead { 0.0 } else { ((2.0 * std::f64::consts::PI * 1000.0 * t).sin() * amp as f64) as f32 }
            })
            .collect()
    }

    #[test]
    fn silence_gives_nothing() {
        assert!(speech_only(&[]).is_empty());
        assert!(speech_only(&[0.25; 479]).is_empty(), "less than one frame");
        assert!(speech_only(&vec![0.0; 16000 * 3]).is_empty());
        // digital silence everywhere: the floor is the (log of 1e-12 =) -120 dB and the threshold stays at -55 dB
        assert!(speech_only(&vec![0.0; 16000]).is_empty());
    }

    #[test]
    fn speech_is_kept_with_a_margin() {
        // 2 s of silence, 1 s of tone, 2 s of silence: the 1 s of speech plus up to 0.2 s of margin on each side (the
        // frame the tone starts in counts as speech too, so the margin is 7 frames on each side of 34)
        let a = tone(0.5, 2.0, 1.0);
        let sp = speech_only(&a);
        assert!(sp.len() >= RATE, "{} samples kept", sp.len());
        assert!(sp.len() <= (1.5 * RATE as f64) as usize, "{} samples kept (more than the speech and its margins)", sp.len());
        // every kept sample comes from the tone: nothing of the silence around it is loud enough
        assert!(sp.iter().any(|x| x.abs() > 0.4), "the tone is in the kept audio");
        assert!(sp.len() % 480 == 0, "whole frames only");
    }

    #[test]
    fn a_quiet_recording_still_keeps_its_speech() {
        // a very quiet tone (-40 dBFS) on digital silence: above the -55 dB floor
        let a = tone(0.01, 0.5, 1.0);
        assert!(!speech_only(&a).is_empty());
        // below the floor nothing is kept
        let a = tone(1e-5, 0.5, 1.0);
        assert!(speech_only(&a).is_empty());
    }

    #[test]
    fn schedule_is_the_web_apps() {
        assert_eq!(LID_AT.len(), 5);
        assert_eq!(LID_AT[0], (1, 0.85));
        assert_eq!(LID_AT[4], (20, 0.6));
        assert!(LID_AT.windows(2).all(|w| w[0].0 < w[1].0 && w[0].1 >= w[1].1), "later asks wait longer and accept less");
        assert_eq!(PUSH * 25, RATE * 8, "5120 samples are 0.32 s");
    }
}
