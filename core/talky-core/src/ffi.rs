//! The C ABI of the core, declared in `include/talky_core.h`. A thin layer over the Rust API: every function
//! tolerates NULL (it returns an error code, NULL or 0), catches Rust panics at the boundary (an error code, the
//! process goes on), and never unwinds into the host.
//!
//! Codes: 0 is success, below 0 an error (the `TC_ERR_*` constants, the text in the `err` buffer or
//! [`tc_last_error`]); the functions that fill a caller's buffer return the size needed (above 0) when it is NULL or
//! too small, and write nothing then.

use std::cell::RefCell;
use std::ffi::{c_char, c_void, CStr, CString};
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::ptr;

use crate::audio::{self, Resampler};
use crate::json;
use crate::{Engine, Error, Session, SharedError, LID_SURE_P, TC_ERR_ARG, TC_ERR_TOOSMALL, TC_OK, VERSION};

/// `void (*tc_progress)(void *user, float done)`: called on the transcribing thread with the share decoded (0..1).
pub type TcProgress = unsafe extern "C" fn(user: *mut c_void, done: f32);

thread_local! {
    /// The text of the last `tc_transcribe_file` on this thread (NUL-terminated): valid until its next call.
    static FILE_OUT: RefCell<Vec<u8>> = const { RefCell::new(Vec::new()) };
}

/// # Safety
///
/// `p` is NULL or a NUL-terminated string.
unsafe fn text<'a>(p: *const c_char) -> &'a str {
    if p.is_null() {
        ""
    } else {
        unsafe { CStr::from_ptr(p) }.to_str().unwrap_or("")
    }
}

/// # Safety
///
/// `p` is NULL or points to `n` floats.
unsafe fn samples<'a>(p: *const f32, n: usize) -> &'a [f32] {
    if p.is_null() || n == 0 {
        &[]
    } else {
        unsafe { std::slice::from_raw_parts(p, n) }
    }
}

/// `msg` NUL-terminated into `err` (`err_len` bytes), cut at a character's start.
///
/// # Safety
///
/// `err` is NULL or has `err_len` bytes.
unsafe fn put_err(msg: &str, err: *mut c_char, err_len: usize) {
    if err.is_null() || err_len == 0 {
        return;
    }
    let mut n = msg.len().min(err_len - 1);
    while !msg.is_char_boundary(n) {
        n -= 1;
    }
    unsafe {
        ptr::copy_nonoverlapping(msg.as_ptr(), err.cast::<u8>(), n);
        *err.add(n) = 0;
    }
}

/// `text` NUL-terminated into `out` (`out_len` bytes): 0, or the bytes needed when `out` is NULL or too small.
///
/// # Safety
///
/// `out` is NULL or has `out_len` bytes.
unsafe fn put_text(text: &str, out: *mut c_char, out_len: usize) -> i32 {
    let bytes = text.as_bytes();
    let need = bytes.len() + 1;
    if out.is_null() || out_len < need {
        return need as i32;
    }
    unsafe {
        ptr::copy_nonoverlapping(bytes.as_ptr(), out.cast::<u8>(), bytes.len());
        *out.add(bytes.len()) = 0;
    }
    TC_OK
}

/// # Safety
///
/// `out` is NULL or has `cap` floats.
unsafe fn out_slice<'a>(out: *mut f32, cap: usize) -> &'a mut [f32] {
    if out.is_null() || cap == 0 {
        &mut []
    } else {
        unsafe { std::slice::from_raw_parts_mut(out, cap) }
    }
}

fn cstring(s: &str) -> CString {
    CString::new(s.replace('\0', " ")).unwrap_or_default()
}

fn record(shared: &SharedError, e: &Error) {
    *crate::lock(shared) = cstring(&e.to_string());
}

/// Runs `f`, turning a panic into [`Error::Panic`]; every error is remembered as the last error.
fn guard<T>(shared: &SharedError, f: impl FnOnce() -> Result<T, Error>) -> Result<T, Error> {
    match catch_unwind(AssertUnwindSafe(f)) {
        Ok(r) => {
            if let Err(e) = &r {
                record(shared, e);
            }
            r
        }
        Err(p) => {
            let e = Error::Panic(panic_message(p.as_ref()));
            record(shared, &e);
            Err(e)
        }
    }
}

fn panic_message(p: &(dyn std::any::Any + Send)) -> String {
    if let Some(s) = p.downcast_ref::<&str>() {
        (*s).to_string()
    } else if let Some(s) = p.downcast_ref::<String>() {
        s.clone()
    } else {
        "unknown panic".to_string()
    }
}

/// `TC_OK`, or the error's code.
fn ok_code(r: Result<(), Error>) -> i32 {
    match r {
        Ok(()) => TC_OK,
        Err(e) => e.code(),
    }
}

/// Version of this ABI.
#[unsafe(no_mangle)]
pub extern "C" fn tc_version() -> u32 {
    VERSION
}

/// Version of the tinyasr engine (its API and the model files it reads).
#[unsafe(no_mangle)]
pub extern "C" fn tc_engine_version() -> u32 {
    crate::engine_version()
}

/// # Safety
///
/// `models_dir` is NULL or NUL-terminated UTF-8; `err` is NULL or has `err_len` bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn tc_engine_new(models_dir: *const c_char, err: *mut c_char, err_len: usize) -> *mut Engine {
    let dir = unsafe { text(models_dir) };
    match Engine::new(dir) {
        Ok(engine) => Box::into_raw(Box::new(engine)),
        Err(e) => {
            unsafe { put_err(&e.to_string(), err, err_len) };
            ptr::null_mut()
        }
    }
}

/// # Safety
///
/// `engine` is NULL or came from `tc_engine_new` and is not used afterwards.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn tc_engine_free(engine: *mut Engine) {
    if !engine.is_null() {
        unsafe { drop(Box::from_raw(engine)) }
    }
}

/// # Safety
///
/// `engine` is NULL or live; `tzf_path` is NULL or NUL-terminated; `err` is NULL or has `err_len` bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn tc_engine_load_model(
    engine: *const Engine,
    tzf_path: *const c_char,
    err: *mut c_char,
    err_len: usize,
) -> i32 {
    let Some(engine) = (unsafe { engine.as_ref() }) else {
        unsafe { put_err("bad argument: no engine", err, err_len) };
        return TC_ERR_ARG;
    };
    let path = unsafe { text(tzf_path) };
    match guard(&engine.last_error, || engine.load_model(path)) {
        Ok(id) => id,
        Err(e) => {
            unsafe { put_err(&e.to_string(), err, err_len) };
            e.code()
        }
    }
}

/// # Safety
///
/// `engine` is NULL or live; no session or transcription runs on the pack (the host's contract).
#[unsafe(no_mangle)]
pub unsafe extern "C" fn tc_engine_unload_model(engine: *const Engine, model_id: i32) -> i32 {
    let Some(engine) = (unsafe { engine.as_ref() }) else {
        return TC_ERR_ARG;
    };
    ok_code(guard(&engine.last_error, || engine.unload_model(model_id)))
}

/// # Safety
///
/// `engine` is NULL or live; `out_json` is NULL or has `out_len` bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn tc_engine_model_langs(
    engine: *const Engine,
    model_id: i32,
    out_json: *mut c_char,
    out_len: usize,
) -> i32 {
    let Some(engine) = (unsafe { engine.as_ref() }) else {
        return TC_ERR_ARG;
    };
    let langs = match guard(&engine.last_error, || engine.model_langs(model_id)) {
        Ok(l) => l,
        Err(e) => return e.code(),
    };
    unsafe { put_text(&json::strings_json(&langs), out_json, out_len) }
}

/// # Safety
///
/// `engine` is NULL or live; no session or transcription runs (the host's contract).
#[unsafe(no_mangle)]
pub unsafe extern "C" fn tc_engine_set_threads(engine: *const Engine, threads: u32) -> i32 {
    let Some(engine) = (unsafe { engine.as_ref() }) else {
        return TC_ERR_ARG;
    };
    ok_code(guard(&engine.last_error, || engine.set_threads(threads as usize)))
}

/// The text of the last failed call on the engine or one of its sessions (valid until its next failed call).
///
/// # Safety
///
/// `engine` is NULL or live.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn tc_last_error(engine: *const Engine) -> *const c_char {
    match unsafe { engine.as_ref() } {
        Some(e) => crate::lock(&e.last_error).as_ptr(),
        None => ptr::null(),
    }
}

/// # Safety
///
/// `engine` is NULL or live and outlives the session; `lang` is NULL or NUL-terminated; `err` is NULL or
/// has `err_len` bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn tc_session_start(
    engine: *const Engine,
    model_id: i32,
    lang: *const c_char,
    beam: u32,
    err: *mut c_char,
    err_len: usize,
) -> *mut Session {
    let Some(engine) = (unsafe { engine.as_ref() }) else {
        unsafe { put_err("bad argument: no engine", err, err_len) };
        return ptr::null_mut();
    };
    let lang = unsafe { text(lang) };
    match guard(&engine.last_error, || engine.session(model_id, lang, beam)) {
        Ok(s) => Box::into_raw(Box::new(s)),
        Err(e) => {
            unsafe { put_err(&e.to_string(), err, err_len) };
            ptr::null_mut()
        }
    }
}

/// # Safety
///
/// `session` is NULL or live; `pcm` is NULL or points to `n` floats.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn tc_session_push(session: *mut Session, pcm: *const f32, n: usize) -> *const c_char {
    let Some(s) = (unsafe { session.as_mut() }) else {
        return ptr::null();
    };
    let pcm = unsafe { samples(pcm, n) };
    let shared = s.last_error.clone();
    match guard(&shared, || Ok(s.push_json(pcm).as_ptr() as *const c_char)) {
        Ok(p) => p,
        Err(_) => ptr::null(),
    }
}

/// # Safety
///
/// `session` is NULL or live.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn tc_session_finish(session: *mut Session) -> *const c_char {
    let Some(s) = (unsafe { session.as_mut() }) else {
        return ptr::null();
    };
    let shared = s.last_error.clone();
    match guard(&shared, || Ok(s.finish_json().as_ptr() as *const c_char)) {
        Ok(p) => p,
        Err(_) => ptr::null(),
    }
}

/// # Safety
///
/// `session` is NULL or live.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn tc_session_lang(session: *const Session) -> *const c_char {
    match unsafe { session.as_ref() } {
        Some(s) => s.lang.as_ptr(),
        None => ptr::null(),
    }
}

/// # Safety
///
/// `session` is NULL or live; the strings are NULL or NUL-terminated.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn tc_session_set_context(
    session: *mut Session,
    title: *const c_char,
    description: *const c_char,
    caption: *const c_char,
    score: f32,
) {
    let Some(s) = (unsafe { session.as_mut() }) else {
        return;
    };
    let (t, d, c) = unsafe { (text(title), text(description), text(caption)) };
    let shared = s.last_error.clone();
    let _ = guard(&shared, || -> Result<(), Error> {
        s.set_context(t, d, c, score);
        Ok(())
    });
}

/// # Safety
///
/// `session` is NULL or came from `tc_session_start` and is not used afterwards.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn tc_session_free(session: *mut Session) {
    if !session.is_null() {
        unsafe { drop(Box::from_raw(session)) }
    }
}

/// # Safety
///
/// `engine` is NULL or live; `lang` is NULL or NUL-terminated; `pcm` is NULL or points to `n` floats;
/// `progress` is NULL or a function that does not call the engine; the result is read before the thread's next
/// `tc_transcribe_file`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn tc_transcribe_file(
    engine: *const Engine,
    model_id: i32,
    lang: *const c_char,
    beam: u32,
    pcm: *const f32,
    n: usize,
    user: *mut c_void,
    progress: Option<TcProgress>,
) -> *const c_char {
    let Some(engine) = (unsafe { engine.as_ref() }) else {
        return ptr::null();
    };
    if n > 0 && pcm.is_null() {
        record(&engine.last_error, &Error::Arg("pcm is NULL".into()));
        return ptr::null();
    }
    let pcm = unsafe { samples(pcm, n) };
    let lang = unsafe { text(lang) };
    let mut report = |done: f32| {
        if let Some(f) = progress {
            unsafe { f(user, done) }
        }
    };
    let r = guard(&engine.last_error, || -> Result<*const c_char, Error> {
        let words = engine.transcribe_file(model_id, lang, beam, pcm, &mut report)?;
        let text = json::words_json(&words);
        Ok(FILE_OUT.with(|o| {
            let mut o = o.borrow_mut();
            o.clear();
            o.extend_from_slice(text.as_bytes());
            o.push(0);
            o.as_ptr() as *const c_char
        }))
    });
    match r {
        Ok(p) => p,
        Err(_) => ptr::null(),
    }
}

/// # Safety
///
/// `engine` is NULL or live; `pcm` is NULL or points to `n` floats; `langs_csv` is NULL or NUL-terminated;
/// `lang_out` is NULL or has `lang_len` bytes; `p_out` is NULL or points to a float.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn tc_lid_detect(
    engine: *const Engine,
    pcm: *const f32,
    n: usize,
    langs_csv: *const c_char,
    lang_out: *mut c_char,
    lang_len: usize,
    p_out: *mut f32,
) -> i32 {
    unsafe { tc_lid_detect_ex(engine, pcm, n, langs_csv, LID_SURE_P, lang_out, lang_len, p_out) }
}

/// [`tc_lid_detect`] with the caller's bar: sure when the probability is at least `min_p`.
///
/// # Safety
///
/// as `tc_lid_detect`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn tc_lid_detect_ex(
    engine: *const Engine,
    pcm: *const f32,
    n: usize,
    langs_csv: *const c_char,
    min_p: f32,
    lang_out: *mut c_char,
    lang_len: usize,
    p_out: *mut f32,
) -> i32 {
    if lang_out.is_null() || lang_len == 0 {
        return TC_ERR_ARG;
    }
    unsafe {
        *lang_out = 0;
        if let Some(p) = p_out.as_mut() {
            *p = 0.0;
        }
    }
    let Some(engine) = (unsafe { engine.as_ref() }) else {
        return TC_ERR_ARG;
    };
    if n > 0 && pcm.is_null() {
        record(&engine.last_error, &Error::Arg("pcm is NULL".into()));
        return TC_ERR_ARG;
    }
    let pcm = unsafe { samples(pcm, n) };
    let csv = unsafe { text(langs_csv) };
    let candidates: Vec<&str> = csv.split(',').map(str::trim).filter(|c| !c.is_empty()).collect();
    let found = match guard(&engine.last_error, || engine.lid_detect(pcm, &candidates)) {
        Ok(f) => f,
        Err(e) => return e.code(),
    };
    let Some((lang, p)) = found else {
        return TC_OK; // no speech heard, or no candidate tinylid knows: lang_out stays ""
    };
    if unsafe { put_text(&lang, lang_out, lang_len) } != TC_OK {
        record(&engine.last_error, &Error::TooSmall(lang.len() + 1));
        return TC_ERR_TOOSMALL;
    }
    unsafe {
        if let Some(q) = p_out.as_mut() {
            *q = p;
        }
    }
    i32::from(p >= min_p && lang != "other")
}

/// # Safety
///
/// `interleaved` is NULL or points to `frames × channels` floats; `out16k` is NULL or has `out_cap` floats.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn tc_resample_16k(
    interleaved: *const f32,
    frames: usize,
    channels: u32,
    src_rate: f64,
    out16k: *mut f32,
    out_cap: usize,
) -> isize {
    if frames > 0 && interleaved.is_null() {
        return TC_ERR_ARG as isize;
    }
    let input = unsafe { samples(interleaved, frames.saturating_mul(channels as usize)) };
    let out = unsafe { out_slice(out16k, out_cap) };
    match audio::resample_16k(input, frames, channels, src_rate, out) {
        Ok(n) => n as isize,
        Err(Error::TooSmall(need)) => need as isize,
        Err(e) => e.code() as isize,
    }
}

/// # Safety
///
/// `src` and `dst` are NULL or point to `n` values.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn tc_pcm16_to_float(src: *const i16, n: usize, dst: *mut f32) -> i32 {
    if n == 0 {
        return TC_OK;
    }
    if src.is_null() || dst.is_null() {
        return TC_ERR_ARG;
    }
    let (src, dst) = unsafe { (std::slice::from_raw_parts(src, n), std::slice::from_raw_parts_mut(dst, n)) };
    match audio::pcm16_to_float(src, dst) {
        Ok(_) => TC_OK,
        Err(e) => e.code(),
    }
}

/// # Safety
///
/// `path` is NULL or NUL-terminated; `pcm` is NULL or points to `n` floats; `err` is NULL or has `err_len` bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn tc_wav_write_16k_mono(
    path: *const c_char,
    pcm: *const f32,
    n: usize,
    err: *mut c_char,
    err_len: usize,
) -> i32 {
    let path = unsafe { text(path) };
    if n > 0 && pcm.is_null() {
        unsafe { put_err("bad argument: pcm is NULL", err, err_len) };
        return TC_ERR_ARG;
    }
    let pcm = unsafe { samples(pcm, n) };
    match audio::wav_write_16k_mono(path, pcm) {
        Ok(()) => TC_OK,
        Err(e) => {
            unsafe { put_err(&e.to_string(), err, err_len) };
            e.code()
        }
    }
}

/// # Safety
///
/// the result is passed only to the `tc_resampler_*` functions.
#[unsafe(no_mangle)]
pub extern "C" fn tc_resampler_new(src_rate: f64, channels: u32) -> *mut Resampler {
    match Resampler::new(src_rate, channels) {
        Ok(r) => Box::into_raw(Box::new(r)),
        Err(_) => ptr::null_mut(),
    }
}

/// # Safety
///
/// `rs` is NULL or live.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn tc_resampler_expected(rs: *const Resampler, frames: usize) -> usize {
    match unsafe { rs.as_ref() } {
        Some(r) => r.expected(frames),
        None => 0,
    }
}

/// # Safety
///
/// `rs` is NULL or live; `input` is NULL or points to `frames × channels` floats; `out16k` is NULL or has
/// `out_cap` floats.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn tc_resampler_process(
    rs: *mut Resampler,
    input: *const f32,
    frames: usize,
    out16k: *mut f32,
    out_cap: usize,
) -> isize {
    let Some(r) = (unsafe { rs.as_mut() }) else {
        return TC_ERR_ARG as isize;
    };
    if frames > 0 && input.is_null() {
        return TC_ERR_ARG as isize;
    }
    let input = unsafe { samples(input, frames.saturating_mul(r.channels())) };
    let out = unsafe { out_slice(out16k, out_cap) };
    match r.process(input, frames, out) {
        Ok(n) => n as isize,
        Err(Error::TooSmall(need)) => need as isize,
        Err(e) => e.code() as isize,
    }
}

/// # Safety
///
/// `rs` is NULL or live; `out16k` is NULL or has `out_cap` floats.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn tc_resampler_flush(rs: *mut Resampler, out16k: *mut f32, out_cap: usize) -> isize {
    let Some(r) = (unsafe { rs.as_mut() }) else {
        return TC_ERR_ARG as isize;
    };
    let out = unsafe { out_slice(out16k, out_cap) };
    match r.flush(out) {
        Ok(n) => n as isize,
        Err(Error::TooSmall(need)) => need as isize,
        Err(e) => e.code() as isize,
    }
}

/// # Safety
///
/// `rs` is NULL or came from `tc_resampler_new` and is not used afterwards.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn tc_resampler_free(rs: *mut Resampler) {
    if !rs.is_null() {
        unsafe { drop(Box::from_raw(rs)) }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn null_is_tolerated_everywhere() {
        let mut err = [0 as c_char; 256];
        let mut lang = [0 as c_char; 32];
        let mut p = 0.0f32;
        unsafe {
            assert_eq!(tc_version(), 1);
            assert_eq!(tc_engine_version(), 10);
            assert!(tc_engine_new(ptr::null(), err.as_mut_ptr(), err.len()).is_null());
            assert!(CStr::from_ptr(err.as_ptr()).to_str().unwrap().contains("models directory"));
            tc_engine_free(ptr::null_mut());
            assert_eq!(tc_engine_load_model(ptr::null(), ptr::null(), err.as_mut_ptr(), err.len()), TC_ERR_ARG);
            assert_eq!(tc_engine_unload_model(ptr::null(), 0), TC_ERR_ARG);
            assert_eq!(tc_engine_model_langs(ptr::null(), 0, ptr::null_mut(), 0), TC_ERR_ARG);
            assert_eq!(tc_engine_set_threads(ptr::null(), 4), TC_ERR_ARG);
            assert!(tc_last_error(ptr::null()).is_null());
            assert!(tc_session_start(ptr::null(), 0, ptr::null(), 1, err.as_mut_ptr(), err.len()).is_null());
            assert!(tc_session_push(ptr::null_mut(), ptr::null(), 0).is_null());
            assert!(tc_session_finish(ptr::null_mut()).is_null());
            assert!(tc_session_lang(ptr::null()).is_null());
            tc_session_set_context(ptr::null_mut(), ptr::null(), ptr::null(), ptr::null(), 0.0);
            tc_session_free(ptr::null_mut());
            assert!(tc_transcribe_file(ptr::null(), 0, ptr::null(), 1, ptr::null(), 0, ptr::null_mut(), None).is_null());
            assert_eq!(tc_lid_detect(ptr::null(), ptr::null(), 0, ptr::null(), lang.as_mut_ptr(), lang.len(), &mut p), TC_ERR_ARG);
            assert_eq!(tc_lid_detect_ex(ptr::null(), ptr::null(), 0, ptr::null(), 0.5, lang.as_mut_ptr(), lang.len(), &mut p), TC_ERR_ARG);
            assert_eq!(tc_resample_16k(ptr::null(), 0, 1, 48000.0, ptr::null_mut(), 0), 0);
            assert!(tc_resample_16k(ptr::null(), 10, 1, 48000.0, ptr::null_mut(), 0) < 0);
            assert_eq!(tc_pcm16_to_float(ptr::null(), 0, ptr::null_mut()), TC_OK);
            assert_eq!(tc_pcm16_to_float(ptr::null(), 4, ptr::null_mut()), TC_ERR_ARG);
            assert_eq!(tc_wav_write_16k_mono(ptr::null(), ptr::null(), 0, err.as_mut_ptr(), err.len()), TC_ERR_ARG);
            assert_eq!(tc_wav_write_16k_mono(ptr::null(), ptr::null(), 4, err.as_mut_ptr(), err.len()), TC_ERR_ARG);
            assert!(tc_resampler_new(48000.0, 0).is_null());
            assert!(tc_resampler_new(0.0, 1).is_null());
            assert_eq!(tc_resampler_expected(ptr::null(), 4800), 0);
            assert!(tc_resampler_process(ptr::null_mut(), ptr::null(), 0, ptr::null_mut(), 0) < 0);
            assert!(tc_resampler_flush(ptr::null_mut(), ptr::null_mut(), 0) < 0);
            tc_resampler_free(ptr::null_mut());
        }
    }

    #[test]
    fn audio_through_the_c_abi() {
        let input: Vec<f32> = (0..48000).map(|i| ((i as f64 * 0.1309).sin() * 0.5) as f32).collect();
        unsafe {
            // the size query, then the conversion
            let need = tc_resample_16k(input.as_ptr(), 48000, 1, 48000.0, ptr::null_mut(), 0);
            assert_eq!(need, 16000);
            let mut out = vec![0.0f32; need as usize];
            assert_eq!(tc_resample_16k(input.as_ptr(), 48000, 1, 48000.0, out.as_mut_ptr(), out.len()), 16000);
            assert_eq!(tc_resample_16k(input.as_ptr(), 48000, 1, 48000.0, out.as_mut_ptr(), 15999), 16000);
            assert!(tc_resample_16k(input.as_ptr(), 48000, 0, 48000.0, out.as_mut_ptr(), out.len()) < 0);

            let src: Vec<i16> = (0..100).map(|i| i as i16 * 300 - 15000).collect();
            let mut dst = vec![9.0f32; 100];
            assert_eq!(tc_pcm16_to_float(src.as_ptr(), 100, dst.as_mut_ptr()), TC_OK);
            assert!((dst[0] - -15000.0 / 32768.0).abs() < 1e-9);

            let dir = std::env::temp_dir().join(format!("talky-core-ffi-{}", std::process::id()));
            std::fs::create_dir_all(&dir).unwrap();
            let path = CString::new(dir.join("w.wav").to_str().unwrap()).unwrap();
            assert_eq!(tc_wav_write_16k_mono(path.as_ptr(), out.as_ptr(), 1600, ptr::null_mut(), 0), TC_OK);
            assert_eq!(std::fs::metadata(dir.join("w.wav")).unwrap().len(), 44 + 3200);
            std::fs::remove_dir_all(&dir).unwrap();

            // the streaming resampler gives the one-shot text in the middle
            let rs = tc_resampler_new(48000.0, 1);
            assert!(!rs.is_null());
            let mut all = Vec::new();
            for chunk in input.chunks(7000) {
                let n = tc_resampler_expected(rs, chunk.len());
                if n > 0 {
                    // too small an output: the number needed, and nothing consumed
                    let mut tiny = vec![0.0f32; n - 1];
                    assert_eq!(tc_resampler_process(rs, chunk.as_ptr(), chunk.len(), tiny.as_mut_ptr(), tiny.len()), n as isize);
                    assert_eq!(tc_resampler_expected(rs, chunk.len()), n);
                }
                let mut buf = vec![0.0f32; n];
                assert_eq!(tc_resampler_process(rs, chunk.as_ptr(), chunk.len(), buf.as_mut_ptr(), buf.len()), n as isize);
                all.extend_from_slice(&buf);
            }
            // the flush holds fewer outputs than any chunk: a chunk's worth of room is enough
            let n = tc_resampler_expected(rs, 7000);
            let mut buf = vec![0.0f32; n];
            let flushed = tc_resampler_flush(rs, buf.as_mut_ptr(), buf.len());
            assert!(flushed > 0 && flushed as usize <= n);
            all.extend_from_slice(&buf[..flushed as usize]);
            tc_resampler_free(rs);
            assert_eq!(all.len(), 16000);
            for (a, b) in all[200..15800].iter().zip(&out[200..15800]) {
                assert!((a - b).abs() < 1e-6);
            }
        }
    }

    #[test]
    fn text_buffers_report_their_size() {
        let mut small = [0 as c_char; 3];
        unsafe {
            assert_eq!(put_text("hello", ptr::null_mut(), 0), 6);
            assert_eq!(put_text("hello", small.as_mut_ptr(), small.len()), 6);
            assert_eq!(small[0], 0);
            let mut big = [7 as c_char; 6];
            assert_eq!(put_text("hello", big.as_mut_ptr(), big.len()), 0);
            assert_eq!(CStr::from_ptr(big.as_ptr()).to_str().unwrap(), "hello");
            put_err("mémo", small.as_mut_ptr(), small.len());
            assert_eq!(CStr::from_ptr(small.as_ptr()).to_str().unwrap(), "m");
        }
        assert_eq!(cstring("a\0b"), CString::new("a b").unwrap());
    }
}
