//! Audio helpers for feeding the engine: it takes mono f32 at 16 kHz in [-1, 1].
//!
//! - [`Resampler`]: a stream of interleaved frames at any rate (1 Hz to 768 kHz, any channel count) to 16 kHz mono,
//!   chunk by chunk with no edge transients between chunks (what a microphone delivers).
//! - [`resample_16k`]: the same conversion for a whole buffer in one call.
//! - [`pcm16_to_float`], [`wav_write_16k_mono`]: 16-bit PCM in, a WAV file out.
//!
//! # The resampler's method
//!
//! Windowed-sinc polyphase filtering, in one rational step: the channels are averaged to mono, then every output
//! sample is a weighted sum of input samples around its (fractional) position. The weights are a low-pass kernel
//! `sinc(2·fc·d) · kaiser_β(d)` evaluated at the `up` fractional phases of the rate ratio (`up / down` after
//! reducing `src_rate / 16000` by its gcd), tabulated once per resampler:
//!
//! - Cut-off `fc = 0.9 × min(src_rate, 16000) / 2` — 90% of the lower Nyquist frequency, so the transition band ends
//!   exactly at it (8 kHz when downsampling: everything that could alias is in the stopband; the input Nyquist when
//!   upsampling: the images are). Transition width 10% of that Nyquist frequency (800 Hz for 48 kHz → 16 kHz).
//! - Kaiser window, β = 7.86 (80 dB stopband, ±0.01% passband ripple). The kernel is long enough for that transition
//!   width (`N ≈ (A − 7.95) / (2.285 · Δω)`: 302 taps at 48 kHz, 280 at 44.1 kHz, 102 at 8 kHz), at most 2048.
//! - Each phase row is normalised to sum 1, so DC gain is exactly 1.
//! - At most 4096 phase rows; a ratio with more phases (a non-integer rate such as 44100.5 Hz) uses the nearest row,
//!   a time error below 1/4096 of an input sample.
//! - Streaming keeps the last `half` input samples between calls (zero history at the start: a fade-in of `half`
//!   input samples, 3 ms at 48 kHz). The one-shot form instead drops the taps that fall outside the buffer at both
//!   ends and renormalises the rest, so short clips keep their amplitude.

use std::f64::consts::PI;
use std::io::Write;
use std::path::Path;

use crate::{Error, SAMPLE_RATE};

/// Samples of audio per chunk given to a file transcription (1 s).
pub const FILE_CHUNK: usize = SAMPLE_RATE as usize;

/// The longest low-pass kernel (taps per side, in input samples).
const MAX_HALF: usize = 1024;
/// Phase rows at most (see the module docs).
const MAX_PHASES: u64 = 4096;
/// Stopband attenuation of the low-pass (dB): 80 → ripple 1e-4.
const ATTENUATION_DB: f64 = 80.0;

/// 16-bit PCM samples to f32 in [-1, 1): `dst[i] = src[i] / 32768`. `dst` must hold `src.len()` values.
pub fn pcm16_to_float(src: &[i16], dst: &mut [f32]) -> Result<usize, Error> {
    if dst.len() < src.len() {
        return Err(Error::TooSmall(src.len()));
    }
    for (d, s) in dst.iter_mut().zip(src) {
        *d = *s as f32 / 32768.0;
    }
    Ok(src.len())
}

/// One sample of a 16-bit WAV: clamped to [-1, 1], full scale 32767; NaN as silence.
pub fn clamp_sample(x: f32) -> i16 {
    let v = if x.is_nan() { 0.0 } else { x.clamp(-1.0, 1.0) };
    (v * 32767.0).round() as i16
}

/// The 44-byte header of a 16-bit mono 16 kHz PCM WAV file holding `samples` samples.
pub fn wav_header(samples: u32) -> [u8; 44] {
    let data = samples * 2;
    let mut h = [0u8; 44];
    h[0..4].copy_from_slice(b"RIFF");
    h[4..8].copy_from_slice(&(36 + data).to_le_bytes());
    h[8..12].copy_from_slice(b"WAVE");
    h[12..16].copy_from_slice(b"fmt ");
    h[16..20].copy_from_slice(&16u32.to_le_bytes());
    h[20..22].copy_from_slice(&1u16.to_le_bytes()); // PCM
    h[22..24].copy_from_slice(&1u16.to_le_bytes()); // mono
    h[24..28].copy_from_slice(&SAMPLE_RATE.to_le_bytes());
    h[28..32].copy_from_slice(&(SAMPLE_RATE * 2).to_le_bytes()); // bytes per second
    h[32..34].copy_from_slice(&2u16.to_le_bytes()); // block align
    h[34..36].copy_from_slice(&16u16.to_le_bytes()); // bits
    h[36..40].copy_from_slice(b"data");
    h[40..44].copy_from_slice(&data.to_le_bytes());
    h
}

/// Writes `pcm` (16 kHz mono f32) to `path` as a 16-bit PCM WAV file (what the apps play a recording from).
pub fn wav_write_16k_mono(path: impl AsRef<Path>, pcm: &[f32]) -> Result<(), Error> {
    let path = path.as_ref();
    if path.as_os_str().is_empty() {
        return Err(Error::Arg("the output path is empty".into()));
    }
    let too_long = || Error::Arg(format!("{}: too many samples for a WAV file", path.display()));
    let n = u32::try_from(pcm.len()).map_err(|_| too_long())?;
    let header = wav_header(n);
    let file = std::fs::File::create(path).map_err(|e| Error::Io(format!("{}: {e}", path.display())))?;
    let mut w = std::io::BufWriter::new(file);
    w.write_all(&header).map_err(|e| Error::Io(format!("{}: {e}", path.display())))?;
    let mut buf: Vec<u8> = Vec::with_capacity(64 * 1024);
    for x in pcm {
        buf.extend_from_slice(&clamp_sample(*x).to_le_bytes());
        if buf.len() >= 64 * 1024 {
            w.write_all(&buf).map_err(|e| Error::Io(format!("{}: {e}", path.display())))?;
            buf.clear();
        }
    }
    w.write_all(&buf).map_err(|e| Error::Io(format!("{}: {e}", path.display())))?;
    w.flush().map_err(|e| Error::Io(format!("{}: {e}", path.display())))?;
    Ok(())
}

/// Interleaved audio to mono: the mean of each frame's channels.
fn mono(input: &[f32], channels: usize) -> Vec<f32> {
    input
        .chunks_exact(channels)
        .map(|frame| frame.iter().sum::<f32>() / channels as f32)
        .collect()
}

/// A whole buffer of `frames` interleaved frames at `src_rate` (any channel count) to 16 kHz mono, in one call
/// (see the module docs for the method). Writes at most `out.len()` samples: returns how many, or
/// [`Error::TooSmall`] with the number needed (`frames × up / down`).
pub fn resample_16k(input: &[f32], frames: usize, channels: u32, src_rate: f64, out: &mut [f32]) -> Result<usize, Error> {
    let rs = Resampler::new(src_rate, channels)?;
    rs.check_input(input, frames)?;
    let mono = mono(&input[..frames * rs.channels], rs.channels);
    if rs.bypass {
        let need = frames;
        if out.len() < need {
            return Err(Error::TooSmall(need));
        }
        out[..need].copy_from_slice(&mono);
        return Ok(need);
    }
    let (up, down, half, taps, phases) = (rs.up, rs.down, rs.half as i64, rs.taps, rs.phases as u64);
    let n = (frames as u128 * up as u128 / down as u128) as usize;
    if out.len() < n {
        return Err(Error::TooSmall(n));
    }
    for o in 0..n as u64 {
        let pos = o as u128 * down as u128;
        let c = (pos / up as u128) as u64;
        let r = (pos % up as u128) as u64;
        let row = &rs.table[((r * phases / up) as usize) * taps..][..taps];
        let start = c as i64 + 1 - half;
        let (mut acc, mut norm) = (0.0f32, 0.0f32);
        for (j, &w) in row.iter().enumerate() {
            let idx = start + j as i64;
            if idx >= 0 && (idx as usize) < frames {
                acc += w * mono[idx as usize];
                norm += w;
            }
        }
        out[o as usize] = if norm > 1e-9 { acc / norm } else { 0.0 };
    }
    Ok(n)
}

/// Streaming conversion of interleaved frames at a fixed rate to 16 kHz mono (see the module docs for the method).
///
/// Feed input with [`Resampler::process`] in chunks of any size; the resampler keeps the input the next outputs still
/// need, so the result is the same as converting the whole recording at once. At the end of a recording
/// [`Resampler::flush`] returns what is still inside the filter.
pub struct Resampler {
    channels: usize,
    up: u64,
    down: u64,
    phases: usize,
    taps: usize,
    half: usize,
    table: Vec<f32>, // phases rows of taps weights, each summing to 1
    hist: Vec<f32>,  // mono input from sample `base` on that later outputs still read
    base: u64,
    total_in: u64, // mono input samples taken so far
    next_o: u64,   // output samples given so far
    bypass: bool,  // 16 kHz input: channel averaging only
}

impl Resampler {
    /// A resampler from `src_rate` Hz, `channels` channels, to 16 kHz mono.
    pub fn new(src_rate: f64, channels: u32) -> Result<Resampler, Error> {
        if channels == 0 {
            return Err(Error::Arg("channels must be at least 1".into()));
        }
        if !(1.0..=768_000.0).contains(&src_rate) {
            return Err(Error::Arg(format!("unsupported sample rate {src_rate} (1 to 768000 Hz)")));
        }
        let channels = channels as usize;
        let empty = |up: u64, down: u64, bypass: bool| Resampler {
            channels, up, down, phases: 1, taps: 0, half: 0, table: Vec::new(), hist: Vec::new(), base: 0, total_in: 0, next_o: 0, bypass,
        };
        if (src_rate - SAMPLE_RATE as f64).abs() < 1e-6 {
            return Ok(empty(1, 1, true));
        }
        // The ratio src_rate / 16000 as a fraction of millihertz, reduced.
        let milli = (src_rate * 1000.0).round() as u64;
        let g = gcd(16_000_000, milli);
        let (up, down) = (16_000_000 / g, milli / g);

        let a = ATTENUATION_DB;
        let beta = 0.1102 * (a - 8.7);
        let nyq_low = 0.5 * src_rate.min(SAMPLE_RATE as f64);
        let fc = 0.9 * nyq_low / src_rate; // cut-off, cycles per input sample
        let domega = 2.0 * PI * (0.1 * nyq_low) / src_rate; // transition width, radians per input sample
        let n = ((a - 7.95) / (2.285 * domega)).ceil() as usize;
        let half = (n / 2 + n % 2).min(MAX_HALF);
        let taps = 2 * half;
        let phases = up.min(MAX_PHASES) as usize;

        let i0_beta = bessel_i0(beta);
        let mut table = Vec::with_capacity(phases * taps);
        let mut row = vec![0.0f64; taps];
        for ph in 0..phases {
            let frac = ph as f64 / phases as f64;
            let mut norm = 0.0;
            for (j, w) in row.iter_mut().enumerate() {
                let dist = (j as f64 - half as f64 + 1.0) - frac; // input j's distance from the output's position
                // sinc(2·fc·d): fc is the cut-off in cycles per input sample (the kernel's first zero is at the cut-off)
                let x = dist * 2.0 * fc;
                let sinc = if x.abs() < 1e-9 { 1.0 } else { (PI * x).sin() / (PI * x) };
                let t = (dist / half as f64).clamp(-1.0, 1.0);
                *w = sinc * bessel_i0(beta * (1.0 - t * t).sqrt()) / i0_beta;
                norm += *w;
            }
            table.extend(row.iter().map(|w| (w / norm) as f32));
        }
        Ok(Resampler { channels, up, down, phases, taps, half, table, hist: Vec::new(), base: 0, total_in: 0, next_o: 0, bypass: false })
    }

    /// The channel count the resampler averages: `input` holds `frames × channels` samples.
    pub fn channels(&self) -> usize {
        self.channels
    }

    /// The input samples the filter reaches on either side of an output's position (the latency of the stream).
    pub fn half_length(&self) -> usize {
        self.half
    }

    /// How many output samples the next [`Resampler::process`] with `frames` input frames will write (0 at 16 kHz
    /// input: there, `frames`).
    pub fn expected(&self, frames: usize) -> usize {
        if self.bypass {
            return frames;
        }
        let avail = (self.total_in + frames as u64).saturating_sub(self.half as u64);
        if avail == 0 {
            return 0;
        }
        let covered = (avail as u128 * self.up as u128).div_ceil(self.down as u128);
        (covered.saturating_sub(self.next_o as u128)) as usize
    }

    fn check_input(&self, input: &[f32], frames: usize) -> Result<(), Error> {
        if input.len() < frames.saturating_mul(self.channels) {
            return Err(Error::Arg("input holds fewer than frames × channels samples".into()));
        }
        Ok(())
    }

    /// Takes `frames` frames of `input` (interleaved, `channels` samples each) and writes the outputs that are
    /// complete to `out` (at most `out.len()`: with fewer it writes nothing and returns [`Error::TooSmall`] with the
    /// number [`Resampler::expected`] gives). Returns how many were written.
    pub fn process(&mut self, input: &[f32], frames: usize, out: &mut [f32]) -> Result<usize, Error> {
        self.check_input(input, frames)?;
        if self.bypass {
            if out.len() < frames {
                return Err(Error::TooSmall(frames));
            }
            for (o, frame) in out[..frames].iter_mut().zip(input.chunks_exact(self.channels)) {
                *o = frame.iter().sum::<f32>() / self.channels as f32;
            }
            return Ok(frames);
        }
        let need = self.expected(frames);
        if out.len() < need {
            return Err(Error::TooSmall(need));
        }
        let mut buf = std::mem::take(&mut self.hist);
        buf.extend(mono(&input[..frames * self.channels], self.channels));
        let t_in = self.total_in + frames as u64;
        let (up, down, half, taps, phases) = (self.up as u128, self.down as u128, self.half as u64, self.taps, self.phases as u128);
        let mut o = self.next_o;
        let mut written = 0usize;
        while written < need {
            let pos = o as u128 * down;
            let c = (pos / up) as u64;
            if c + half >= t_in {
                break;
            }
            let r = (pos % up) as u64;
            let row = &self.table[(r as u128 * phases / up) as usize * taps..][..taps];
            let start = c as i64 + 1 - half as i64 - self.base as i64; // buf index of the first tap (negative: before the start)
            let mut acc = 0.0f32;
            for (j, &w) in row.iter().enumerate() {
                let idx = start + j as i64;
                if idx >= 0 {
                    acc += w * buf[idx as usize];
                }
            }
            out[written] = acc;
            written += 1;
            o += 1;
        }
        // what the next output still reads stays
        let c_next = ((o as u128 * down) / up) as u64;
        let keep_from = (c_next as i64 + 1 - half as i64 - self.base as i64).max(0) as usize;
        buf.drain(..keep_from.min(buf.len()));
        self.hist = buf;
        self.base += keep_from as u64;
        self.total_in = t_in;
        self.next_o = o;
        Ok(written)
    }

    /// End of a recording: the outputs still inside the filter, as if `half` input samples of silence followed.
    /// Only for the end: audio fed after it has that silence before it.
    pub fn flush(&mut self, out: &mut [f32]) -> Result<usize, Error> {
        if self.bypass {
            return Ok(0);
        }
        let zeros = vec![0.0f32; self.half * self.channels];
        self.process(&zeros, self.half, out)
    }
}

fn gcd(a: u64, b: u64) -> u64 {
    if b == 0 { a } else { gcd(b, a % b) }
}

/// The modified Bessel function of the first kind, order 0 (the Kaiser window).
fn bessel_i0(x: f64) -> f64 {
    let (mut term, mut sum, mut k) = (1.0f64, 1.0f64, 0u32);
    loop {
        k += 1;
        term *= (x / 2.0) / k as f64;
        let t = term * term;
        sum += t;
        if t < sum * 1e-18 {
            return sum;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A sine of `f` Hz and amplitude 0.5 at `fs`, one second.
    fn sine(f: f64, fs: f64) -> Vec<f32> {
        (0..fs as usize).map(|i| ((2.0 * PI * f * i as f64 / fs).sin() as f32) * 0.5).collect()
    }

    /// Frequency by a least-squares line through the positive-going zero crossings (linearly interpolated).
    fn frequency(x: &[f32]) -> f64 {
        let ts: Vec<f64> = x
            .windows(2)
            .enumerate()
            .filter(|(_, w)| w[0] < 0.0 && w[1] >= 0.0)
            .map(|(i, w)| i as f64 + (w[0].abs() / (w[0].abs() + w[1])) as f64)
            .collect();
        assert!(ts.len() > 2, "too few zero crossings");
        let n = ts.len() as f64;
        let mt = ts.iter().sum::<f64>() / n;
        let mi = (n - 1.0) / 2.0;
        let cov: f64 = ts.iter().enumerate().map(|(i, t)| (i as f64 - mi) * (t - mt)).sum();
        let var: f64 = (0..ts.len()).map(|i| (i as f64 - mi).powi(2)).sum();
        let period = cov / var; // samples per cycle
        SAMPLE_RATE as f64 / period
    }

    /// The middle of x: the edges are filtered with a shorter kernel (one-shot) or fade in (streaming).
    fn middle(x: &[f32]) -> &[f32] {
        &x[x.len() / 10..x.len() - x.len() / 10]
    }

    fn resample(input: &[f32], channels: u32, rate: f64) -> Vec<f32> {
        let frames = input.len() / channels as usize;
        // room for upsampling to 16 kHz (at most 16x the frames for a 1 kHz input) plus the edge outputs
        let mut out = vec![0.0; frames * 16 + 1024];
        let n = resample_16k(input, frames, channels, rate, &mut out).unwrap();
        out.truncate(n);
        out
    }

    fn check_sine(input: &[f32], channels: u32, rate: f64, hz: f64) {
        let out = resample(input, channels, rate);
        let f = frequency(middle(&out));
        let amp = middle(&out).iter().fold(0.0f32, |m, x| m.max(x.abs())) as f64;
        println!("{rate} Hz, {channels} ch -> {} samples: {f:.2} Hz, amplitude {amp:.4}", out.len());
        assert!((f - hz).abs() / hz < 0.02, "frequency {f} Hz, wanted {hz}");
        assert!((amp - 0.5).abs() / 0.5 < 0.05, "amplitude {amp}");
    }

    #[test]
    fn sine_1khz_from_48khz_stays_1khz() {
        let input = sine(1000.0, 48000.0);
        let out = resample(&input, 1, 48000.0);
        assert_eq!(out.len(), 16000);
        check_sine(&input, 1, 48000.0, 1000.0);
    }

    #[test]
    fn other_common_rates() {
        check_sine(&sine(1000.0, 44100.0), 1, 44100.0, 1000.0);
        check_sine(&sine(1000.0, 22050.0), 1, 22050.0, 1000.0);
        check_sine(&sine(1000.0, 96000.0), 1, 96000.0, 1000.0);
        check_sine(&sine(1000.0, 8000.0), 1, 8000.0, 1000.0);
        check_sine(&sine(440.0, 16000.0), 1, 16000.0, 440.0); // no filtering: a copy
        assert_eq!(resample(&sine(440.0, 16000.0), 1, 16000.0).len(), 16000);
        check_sine(&sine(1000.0, 44100.5), 1, 44100.5, 1000.0); // a non-integer rate: quantised phases
    }

    #[test]
    fn channels_are_averaged() {
        let l = sine(1000.0, 48000.0);
        let stereo = |r: &[f32]| -> Vec<f32> { l.iter().zip(r).flat_map(|(a, b)| [*a, *b]).collect() };
        let both = resample(&stereo(&l), 2, 48000.0);
        let mono = resample(&l, 1, 48000.0);
        assert_eq!(both, mono);
        let cancelled = resample(&stereo(&l.iter().map(|x| -x).collect::<Vec<_>>()), 2, 48000.0);
        assert!(cancelled.iter().all(|x| x.abs() < 1e-6));
    }

    #[test]
    fn everything_above_8khz_is_rejected_before_decimation() {
        for hz in [10000.0, 12000.0, 20000.0] {
            let out = resample(&sine(hz, 48000.0), 1, 48000.0);
            let amp = middle(&out).iter().fold(0.0f32, |m, x| m.max(x.abs())) as f64;
            println!("{hz} Hz at 48 kHz -> residual amplitude {amp:.2e}");
            assert!(amp < 0.5e-3, "{hz} Hz: amplitude {amp} (would alias to {} Hz)", (16000.0 - hz).abs());
        }
    }

    #[test]
    fn the_passband_reaches_7_khz() {
        // the cut-off is 7.2 kHz: everything of the voice band below it arrives at its own level
        for (rate, hz) in [(48000.0, 5000.0), (48000.0, 6800.0), (44100.0, 6000.0), (22050.0, 5000.0), (8000.0, 3000.0)] {
            let out = resample(&sine(hz, rate), 1, rate);
            let f = frequency(middle(&out));
            let amp = middle(&out).iter().fold(0.0f32, |m, x| m.max(x.abs())) as f64;
            println!("{hz} Hz at {rate} Hz -> {f:.1} Hz, amplitude {amp:.4}");
            assert!((f - hz).abs() / hz < 0.02, "{hz} Hz became {f} Hz");
            assert!((amp - 0.5).abs() / 0.5 < 0.05, "{hz} Hz at {rate} Hz: amplitude {amp}, the voice band is being cut");
        }
    }

    #[test]
    fn dc_gain_is_one() {
        let input = vec![0.25f32; 48000];
        let out = resample(&input, 1, 48000.0);
        assert!(out.iter().all(|x| (x - 0.25).abs() < 1e-5));
    }

    #[test]
    fn streaming_equals_one_shot() {
        let input = sine(1000.0, 48000.0);
        let one_shot = resample(&input, 1, 48000.0);
        let mut rs = Resampler::new(48000.0, 1).unwrap();
        let mut out = Vec::new();
        let mut at = 0;
        for frames in [317usize, 1024, 4800, 1, 7777, 16_000, 48000 - 317 - 1024 - 4800 - 1 - 7777 - 16_000] {
            let expected = rs.expected(frames);
            let mut chunk = vec![0.0; expected];
            let n = rs.process(&input[at..at + frames], frames, &mut chunk).unwrap();
            assert_eq!(n, expected, "{frames} frames");
            out.extend_from_slice(&chunk[..n]);
            at += frames;
        }
        assert_eq!(at, input.len());
        let tail = rs.expected(rs.half_length());
        let mut chunk = vec![0.0; tail];
        let n = rs.flush(&mut chunk).unwrap();
        assert_eq!(n, tail);
        out.extend_from_slice(&chunk[..n]);
        // the same taps on the same input: identical in the middle (the one-shot renormalises its edges, the stream
        // fades in over the kernel's half-length and ends with `half` samples of silence, which push out the last outputs)
        let skip = rs.half_length() + 16;
        assert_eq!(out.len(), 16000);
        assert_eq!(one_shot.len(), 16000);
        for (i, (a, b)) in out[skip..one_shot.len() - skip].iter().zip(&one_shot[skip..one_shot.len() - skip]).enumerate() {
            assert!((a - b).abs() < 1e-6, "sample {}: {a} vs {b}", i + skip);
        }
        // a chunk that does not fit the output changes nothing
        let before = rs.expected(4800);
        assert!(matches!(rs.process(&input[..4800], 4800, &mut []), Err(Error::TooSmall(n)) if n == before));
        assert_eq!(rs.expected(4800), before);
    }

    #[test]
    fn resampler_arguments() {
        assert!(matches!(Resampler::new(48000.0, 0), Err(Error::Arg(_))));
        assert!(matches!(Resampler::new(0.0, 1), Err(Error::Arg(_))));
        assert!(matches!(Resampler::new(f64::NAN, 1), Err(Error::Arg(_))));
        assert!(matches!(Resampler::new(1_000_000.0, 1), Err(Error::Arg(_))));
        let mut rs = Resampler::new(48000.0, 2).unwrap();
        assert!(matches!(rs.process(&[0.0; 3], 2, &mut [0.0; 64]), Err(Error::Arg(_)))); // 4 samples needed
        let mut out = resample(&sine(1000.0, 48000.0), 1, 48000.0);
        assert!(matches!(resample_16k(&sine(1000.0, 48000.0), 48000, 1, 48000.0, &mut out[..15999]), Err(Error::TooSmall(16000))));
    }

    #[test]
    fn pcm16_and_wav() {
        let src = [i16::MIN, -32768, 0, 16384, 32767, 32767];
        let mut dst = [9.0f32; 6];
        assert_eq!(pcm16_to_float(&src, &mut dst).unwrap(), 6);
        assert_eq!(dst, [-1.0, -1.0, 0.0, 0.5, 32767.0 / 32768.0, 32767.0 / 32768.0]);
        assert!(matches!(pcm16_to_float(&src, &mut [0.0; 5]), Err(Error::TooSmall(6))));
        assert_eq!(pcm16_to_float(&[], &mut []).unwrap(), 0);

        assert_eq!(clamp_sample(2.0), i16::MAX);
        assert_eq!(clamp_sample(-2.0), -32767); // symmetric full scale: -1.0 is -32767, never i16::MIN
        assert_eq!(clamp_sample(f32::NAN), 0);
        assert_eq!(clamp_sample(1.0), 32767);
        assert_eq!(clamp_sample(-1.0), -32767);

        let h = wav_header(16000);
        assert_eq!(&h[0..4], b"RIFF");
        assert_eq!(&h[4..8], &32036u32.to_le_bytes());
        assert_eq!(&h[8..12], b"WAVE");
        assert_eq!(&h[24..28], &16000u32.to_le_bytes());
        assert_eq!(&h[22..24], &1u16.to_le_bytes());
        assert_eq!(&h[34..36], &16u16.to_le_bytes());
        assert_eq!(&h[40..44], &32000u32.to_le_bytes());

        let dir = std::env::temp_dir().join(format!("talky-core-test-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("t.wav");
        let pcm: Vec<f32> = vec![-1.0, 0.0, 1.0, 0.5, f32::NAN];
        wav_write_16k_mono(&path, &pcm).unwrap();
        let bytes = std::fs::read(&path).unwrap();
        assert_eq!(bytes.len(), 44 + 10);
        assert_eq!(&bytes[..44], &wav_header(5));
        // (`as_chunks` would need Rust 1.88; the crate's minimum is 1.85)
        #[allow(clippy::chunks_exact_to_as_chunks)]
        let samples: Vec<i16> = bytes[44..].chunks_exact(2).map(|c| i16::from_le_bytes([c[0], c[1]])).collect();
        assert_eq!(samples, [-32767, 0, 32767, 16384, 0]);
        // an empty file is a valid WAV with no samples
        wav_write_16k_mono(&path, &[]).unwrap();
        assert_eq!(std::fs::read(&path).unwrap().len(), 44);
        assert!(matches!(wav_write_16k_mono(&path, &pcm), Ok(())));
        assert!(matches!(wav_write_16k_mono("", &pcm), Err(Error::Arg(_))));
        let missing = dir.join("no-such-dir").join("x.wav");
        assert!(matches!(wav_write_16k_mono(&missing, &pcm), Err(Error::Io(_))));
        std::fs::remove_dir_all(&dir).unwrap();
    }
}
