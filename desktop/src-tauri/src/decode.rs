//! Decoding of audio files and of the audio track of video files (MP3, M4A/AAC, OGG/Opus/Vorbis, FLAC, WAV,
//! MP4/MOV, MKV/WebM) to the 16 kHz mono samples the engine hears — pure Rust, offline. `import` turns any
//! of them into a WAV inside the recordings folder; `decode` streams the samples to a caller.
use std::fs::File;
use std::io::{Read, Seek, SeekFrom, Write};
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::sync::atomic::{AtomicU64, Ordering};
use symphonia::core::codecs::audio::AudioDecoderOptions;
use symphonia::core::codecs::registry::CodecRegistry;
use symphonia::core::common::Tier;
use symphonia::core::errors::Error as SymError;
use symphonia::core::formats::probe::Hint;
use symphonia::core::formats::{FormatOptions, TrackType};
use symphonia::core::io::{MediaSource, MediaSourceStream, MediaSourceStreamOptions};
use symphonia::core::meta::MetadataOptions;
use talky_core::audio::Resampler;

const RATE: usize = 16000;

/// The input file with its read position at hand (the progress of a long video).
struct Counting {
    file: File,
    total: u64,
    pos: Arc<AtomicU64>,
}

impl Read for Counting {
    fn read(&mut self, buf: &mut [u8]) -> std::io::Result<usize> {
        let n = self.file.read(buf)?;
        self.pos.fetch_add(n as u64, Ordering::Relaxed);
        Ok(n)
    }
}

impl Seek for Counting {
    fn seek(&mut self, to: SeekFrom) -> std::io::Result<u64> {
        let p = self.file.seek(to)?;
        self.pos.store(p, Ordering::Relaxed);
        Ok(p)
    }
}

impl MediaSource for Counting {
    fn is_seekable(&self) -> bool {
        true
    }
    fn byte_len(&self) -> Option<u64> {
        Some(self.total)
    }
}

/// File kinds by extension, for the interface (what a dropped file can become).
pub fn kind_of(path: &Path) -> &'static str {
    match path.extension().and_then(|x| x.to_str()).map(|x| x.to_ascii_lowercase()).as_deref() {
        Some("wav") => "wav",
        Some("mp3" | "m4a" | "aac" | "ogg" | "opus" | "oga" | "flac" | "wma" | "aiff" | "ape" | "ac3" | "amr") => "audio",
        Some("mp4" | "m4v" | "mov" | "mkv" | "webm" | "avi" | "flv" | "ts" | "wmv" | "mpg" | "mpeg" | "3gp") => "video",
        _ => "other",
    }
}

/// Decodes a file, handing the caller batches of 16 kHz mono samples as they are ready. `progress` gets
/// the position in the input (0..=100), best effort.
pub fn decode(
    path: &Path,
    sink: &mut dyn FnMut(&[f32]) -> Result<(), String>,
    progress: &mut dyn FnMut(u64),
) -> Result<(), String> {
    let file = File::open(path).map_err(|e| format!("{}: {e}", path.display()))?;
    let total = file.metadata().map(|m| m.len()).unwrap_or(0);
    let pos = Arc::new(AtomicU64::new(0));
    let mss = MediaSourceStream::new(Box::new(Counting { file, total, pos: pos.clone() }), MediaSourceStreamOptions::default());
    let mut format = symphonia::default::get_probe()
        .probe(&Hint::new(), mss, FormatOptions::default(), MetadataOptions::default())
        .map_err(|e| format!("{} cannot be read: {e}", path.display()))?;
    let track = format.default_track(TrackType::Audio).ok_or_else(|| format!("{} has no audio track", path.display()))?;
    let track_id = track.id;
    let params = track.codec_params.as_ref().and_then(|p| p.audio()).ok_or_else(|| format!("{} has no audio track", path.display()))?.clone();
    // every enabled codec, and Opus (OGG voice notes, WebM) on top
    let mut codecs = CodecRegistry::new();
    symphonia::default::register_enabled_codecs(&mut codecs);
    codecs.register_audio_decoder_at_tier::<symphonia_opus::OpusDecoder>(Tier::Fallback);
    let mut decoder = codecs.make_audio_decoder(&params, &AudioDecoderOptions::default()).map_err(|e| format!("unsupported audio encoding: {e}"))?;
    let mut resampler: Option<Resampler> = None;
    let mut spec = (0u32, 0u32); // (rate, channels)
    let mut out = vec![0f32; RATE * 4 + 4096];
    let mut last = std::time::Instant::now();
    let mut input: Vec<f32> = Vec::new();
    loop {
        let packet = match format.next_packet() {
            Ok(Some(p)) => p,
            Ok(None) => break,
            Err(SymError::IoError(e)) if e.kind() == std::io::ErrorKind::UnexpectedEof => break,
            Err(SymError::ResetRequired) => {
                decoder.reset();
                continue;
            }
            Err(e) => return Err(format!("{}: {e}", path.display())),
        };
        if last.elapsed().as_millis() >= 120 {
            last = std::time::Instant::now();
            let done = pos.load(Ordering::Relaxed);
            progress((done * 100 / total.max(1)).min(100));
        }
        if packet.track_id != track_id {
            continue;
        }
        let decoded = match decoder.decode(&packet) {
            Ok(d) => d,
            Err(SymError::DecodeError(_)) => continue,
            Err(e) => return Err(format!("{}: {e}", path.display())),
        };
        let (rate, channels) = (decoded.spec().rate(), decoded.spec().channels().count() as u32);
        if rate == 0 || channels == 0 {
            continue;
        }
        if spec != (rate, channels) {
            spec = (rate, channels);
            // the samples of the previous rate still in flight go out first
            if let Some(mut old) = resampler.take() {
                let n = old.flush(&mut out).map_err(|e| e.to_string())?;
                if n > 0 {
                    sink(&out[..n])?;
                }
            }
            resampler = Some(Resampler::new(rate as f64, channels).map_err(|e| format!("cannot resample {rate} Hz: {e}"))?);
        }
        let frames = decoded.frames();
        if frames == 0 {
            continue;
        }
        input.clear();
        input.reserve(frames * channels as usize);
        decoded.copy_to_vec_interleaved(&mut input);
        let rs = resampler.as_mut().ok_or("resampler missing")?;
        let need = rs.expected(frames);
        if out.len() < need {
            out.resize(need, 0.0);
        }
        let n = rs.process(&input, frames, &mut out).map_err(|e| e.to_string())?;
        if n > 0 {
            sink(&out[..n])?;
        }
    }
    if let Some(mut rs) = resampler {
        let n = rs.flush(&mut out).map_err(|e| e.to_string())?;
        if n > 0 {
            sink(&out[..n])?;
        }
    }
    progress(100);
    Ok(())
}

/// A 16 kHz mono 16-bit WAV written as it is produced (the header is completed when the file is closed).
pub struct WavOut {
    file: File,
    path: PathBuf,
    frames: u64,
}

impl WavOut {
    pub fn create(path: &Path) -> Result<WavOut, String> {
        let mut file = File::create(path).map_err(|e| format!("{}: {e}", path.display()))?;
        let head = talky_core::audio::wav_header(0);
        file.write_all(&head).map_err(|e| e.to_string())?;
        Ok(WavOut { file, path: path.to_path_buf(), frames: 0 })
    }

    pub fn write(&mut self, pcm: &[f32]) -> Result<(), String> {
        let mut bytes = Vec::with_capacity(pcm.len() * 2);
        for &x in pcm {
            bytes.extend_from_slice(&talky_core::audio::clamp_sample(x).to_le_bytes());
        }
        self.file.write_all(&bytes).map_err(|e| e.to_string())?;
        self.frames += pcm.len() as u64;
        Ok(())
    }

    pub fn finish(mut self) -> Result<PathBuf, String> {
        use std::io::{Seek, SeekFrom};
        let head = talky_core::audio::wav_header(self.frames.min(u32::MAX as u64) as u32);
        self.file.seek(SeekFrom::Start(0)).map_err(|e| e.to_string())?;
        self.file.write_all(&head).map_err(|e| e.to_string())?;
        self.file.sync_all().map_err(|e| e.to_string())?;
        Ok(self.path)
    }
}

fn unique(dir: &Path, stem: &str) -> PathBuf {
    let clean: String = stem.chars().filter(|c| !c.is_control()).take(80).collect();
    let clean = if clean.trim().is_empty() { "recording".to_string() } else { clean.trim().to_string() };
    let mut p = dir.join(format!("{clean}.wav"));
    let mut n = 2;
    while p.exists() {
        p = dir.join(format!("{clean}-{n}.wav"));
        n += 1;
    }
    p
}

/// Turns an audio or video file into a WAV inside `dir` (a WAV that already is 16 kHz mono PCM is copied
/// as it is). Returns the new path.
pub fn import(path: &Path, dir: &Path, progress: &mut dyn FnMut(u64)) -> Result<PathBuf, String> {
    if !path.is_file() {
        return Err(format!("{} is not a file", path.display()));
    }
    std::fs::create_dir_all(dir).map_err(|e| format!("cannot create the recordings folder: {e}"))?;
    let stem = path.file_stem().map(|s| s.to_string_lossy().to_string()).unwrap_or_default();
    let target = unique(dir, &stem);
    let is_wav = kind_of(path) == "wav";
    if is_wav {
        // PCM WAVs go through the fast reader; anything unusual (other encodings) falls back to the decoder
        if let Ok(bytes) = std::fs::read(path) {
            let head = &bytes[..bytes.len().min(44)];
            let plain_16k = bytes.len() > 44 && head[12..16] == *b"fmt " && u16::from_le_bytes([head[20], head[21]]) == 1 && u16::from_le_bytes([head[22], head[23]]) == 1 && u32::from_le_bytes([head[24], head[25], head[26], head[27]]) == 16000 && u16::from_le_bytes([head[34], head[35]]) == 16;
            if plain_16k {
                std::fs::write(&target, &bytes).map_err(|e| format!("{}: {e}", target.display()))?;
                progress(100);
                return Ok(target);
            }
            if let Ok(pcm) = crate::recorder::decode_wav(&bytes) {
                progress(100);
                return write_all(&target, &pcm);
            }
        }
    }
    let mut out = WavOut::create(&target)?;
    decode(path, &mut |pcm| out.write(pcm), progress)?;
    out.finish()
}

/// Decodes a whole file to memory (short files; the file view and the subtitles view).
pub fn decode_all(path: &Path, progress: &mut dyn FnMut(u64)) -> Result<Vec<f32>, String> {
    let mut pcm = Vec::new();
    decode(path, &mut |b| {
        pcm.extend_from_slice(b);
        Ok(())
    }, progress)?;
    Ok(pcm)
}

fn write_all(path: &Path, pcm: &[f32]) -> Result<PathBuf, String> {
    let mut out = WavOut::create(path)?;
    out.write(pcm)?;
    out.finish()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn kinds_follow_the_extension() {
        assert_eq!(kind_of(Path::new("a.WAV")), "wav");
        assert_eq!(kind_of(Path::new("a.mp3")), "audio");
        assert_eq!(kind_of(Path::new("a.MOV")), "video");
        assert_eq!(kind_of(Path::new("a.txt")), "other");
    }

    #[test]
    fn mp3_mp4_and_ogg_are_decoded_to_16k_mono_and_imported_as_wav() {
        let dir = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../tests/fixtures");
        for name in ["sample-2s.mp3", "sample-2s.mp4", "sample-2s.ogg"] {
            let pcm = decode_all(&dir.join(name), &mut |_| {}).unwrap_or_else(|e| panic!("{name}: {e}"));
            let secs = pcm.len() as f64 / RATE as f64;
            assert!((2.2..=2.8).contains(&secs), "{name}: {secs} s of audio");
            assert!(pcm.iter().any(|x| x.abs() > 0.01), "{name}: silence");
        }
        // the Opus decode must be the same speech as the MP3 one (the loudness curve of both, 100 ms steps)
        let curve = |name: &str| -> Vec<f32> {
            let pcm = decode_all(&dir.join(name), &mut |_| {}).unwrap();
            pcm.chunks(RATE / 10).map(|w| (w.iter().map(|x| x * x).sum::<f32>() / w.len() as f32).sqrt()).collect()
        };
        let (a, b) = (curve("sample-2s.mp3"), curve("sample-2s.ogg"));
        let n = a.len().min(b.len()).min(20);
        let mean = |v: &[f32]| v.iter().sum::<f32>() / v.len() as f32;
        let (ma, mb) = (mean(&a[..n]), mean(&b[..n]));
        let cov: f32 = (0..n).map(|i| (a[i] - ma) * (b[i] - mb)).sum();
        let corr = cov / ((0..n).map(|i| (a[i] - ma).powi(2)).sum::<f32>() * (0..n).map(|i| (b[i] - mb).powi(2)).sum::<f32>()).sqrt();
        assert!(corr > 0.9, "the Opus decode does not follow the MP3 one: correlation {corr}");
        let out = std::env::temp_dir().join(format!("talky-import-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&out);
        let wav = import(&dir.join("sample-2s.mp3"), &out, &mut |_| {}).unwrap();
        assert_eq!(wav.extension().unwrap().to_str().unwrap(), "wav");
        let bytes = std::fs::read(&wav).unwrap();
        assert!(bytes.len() > 44 && &bytes[12..16] == b"fmt " && &bytes[8..12] == b"WAVE");
        let again = crate::recorder::decode_wav(&bytes).unwrap();
        assert_eq!(again.len(), (bytes.len() - 44) / 2);
        assert!(decode_all(&Path::new(env!("CARGO_MANIFEST_DIR")).join("Cargo.toml"), &mut |_| {}).is_err(), "a file without audio is refused");
        let _ = std::fs::remove_dir_all(&out);
    }

    #[test]
    fn a_streamed_wav_has_the_size_of_its_samples() {
        let dir = std::env::temp_dir().join(format!("talky-dec-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let p = write_all(&dir.join("x.wav"), &[0.5, -0.5, 0.25]).unwrap();
        let b = std::fs::read(&p).unwrap();
        assert_eq!(b.len(), 44 + 6);
        assert_eq!(u32::from_le_bytes([b[40], b[41], b[42], b[43]]), 6);
        assert_eq!(i16::from_le_bytes([b[44], b[45]]), 16384);
        let decoded = crate::recorder::decode_wav(&b).unwrap();
        assert_eq!(decoded.len(), 3);
        assert!((decoded[0] - 0.5).abs() < 0.01);
        let _ = std::fs::remove_dir_all(&dir);
    }
}
