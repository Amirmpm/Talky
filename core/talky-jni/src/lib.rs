//! talky-jni: `libtalky_jni.so`, the talky-core for the Talky Android app (`android/`), behind a small JNI API.
//!
//! The Kotlin object `ir.kanar.talky.TalkyNative` declares one `external fun` per function of this file; the JVM
//! finds each by its name (`Java_ir_kanar_talky_TalkyNative_<name>`). Every function reads its arguments, calls
//! [`bridge`] and writes the result: nothing of the engine lives here. Each function's doc comment names its Kotlin
//! declaration; `android/app/src/main/java/ir/kanar/talky/TalkyNative.kt` declares the same list.
//!
//! Rules of the boundary:
//! - Audio is a `FloatArray` of f32 in [-1, 1] — 16 kHz mono unless the function says otherwise; text is UTF-8
//!   JSON (the core's event and word JSON, which Kotlin parses with `org.json`).
//! - Handles are opaque `Long`s ([`bridge::Handle`]); closing one twice is a no-op.
//! - A failed call throws and the function returns its "nothing" value: `IllegalArgumentException` for a bad
//!   argument or an unknown handle, `IllegalStateException` for the rest (a missing or bad model file, a language the
//!   pack lacks, i/o), `RuntimeException` for a Rust panic — no panic ever unwinds into the JVM.
//! - Java arrays are read through the JVM's array access (which may pin or copy them), never in a critical
//!   section, so a long engine call never keeps the garbage collector from running.

#![warn(missing_docs)]

pub mod bridge;
pub mod lid;

use std::panic::{catch_unwind, AssertUnwindSafe};
use std::ptr;

use jni::objects::{JFloatArray, JObject, JObjectArray, JString, ReleaseMode};
use jni::sys::{jfloat, jint, jlong, jstring};
use jni::JNIEnv;

use crate::bridge::{EngineHandle, ResamplerHandle, SessionHandle};
use talky_core::Error;

const EXC_ARGUMENT: &str = "java/lang/IllegalArgumentException";
const EXC_STATE: &str = "java/lang/IllegalStateException";
const EXC_RUNTIME: &str = "java/lang/RuntimeException";

/// Why a call did not go through: the core, the JVM, or a Rust panic caught at the boundary.
enum Failure {
    Core(Error),
    Jni(jni::errors::Error),
    Panic(String),
}

impl From<Error> for Failure {
    fn from(e: Error) -> Failure {
        Failure::Core(e)
    }
}

impl From<jni::errors::Error> for Failure {
    fn from(e: jni::errors::Error) -> Failure {
        Failure::Jni(e)
    }
}

type Outcome<T> = Result<T, Failure>;

/// Runs a function body; a panic becomes a `Failure::Panic` instead of unwinding into the JVM.
fn guarded<R>(body: impl FnOnce() -> Outcome<R>) -> Outcome<R> {
    match catch_unwind(AssertUnwindSafe(body)) {
        Ok(r) => r,
        Err(p) => Err(Failure::Panic(panic_message(p.as_ref()))),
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

/// Throws for a failed call. An exception the JVM already has pending (a JNI call failed because of it) stays.
fn throw(env: &mut JNIEnv, failure: Failure) {
    let (class, msg) = match failure {
        Failure::Core(e @ (Error::Arg(_) | Error::Lang(_))) => (EXC_ARGUMENT, e.to_string()),
        Failure::Core(e) => (EXC_STATE, e.to_string()),
        Failure::Jni(e) => match env.exception_check() {
            Ok(true) => return,
            _ => (EXC_RUNTIME, format!("JNI: {e}")),
        },
        Failure::Panic(m) => (EXC_RUNTIME, format!("internal error (Rust panic): {m}")),
    };
    let _ = env.throw_new(class, msg);
}

/// The shape of every function here: the body with panic protection; on failure, the exception and `nothing()`.
fn call<'local, R>(env: &mut JNIEnv<'local>, body: impl FnOnce(&mut JNIEnv<'local>) -> Outcome<R>, nothing: impl FnOnce() -> R) -> R {
    match guarded(|| body(env)) {
        Ok(r) => r,
        Err(f) => {
            throw(env, f);
            nothing()
        }
    }
}

fn bad_argument(what: &str) -> Failure {
    Error::Arg(what.to_string()).into()
}

/// A Java string as Rust text; null is not accepted.
fn text(env: &mut JNIEnv, s: &JString, what: &str) -> Outcome<String> {
    if s.as_raw().is_null() {
        return Err(bad_argument(&format!("{what} is null")));
    }
    Ok(String::from(env.get_string(s)?))
}

/// Rust text as a Java string.
fn string<'local>(env: &mut JNIEnv<'local>, s: &str) -> Outcome<JString<'local>> {
    Ok(env.new_string(s)?)
}

/// The elements of a Java float array, readable while the returned guard lives (the JVM pins or copies them).
fn floats<'local, 'other_local, 'array>(
    env: &mut JNIEnv<'local>,
    array: &'array JFloatArray<'other_local>,
    what: &str,
) -> Outcome<jni::objects::AutoElements<'local, 'other_local, 'array, f32>> {
    if array.as_raw().is_null() {
        return Err(bad_argument(&format!("{what} is null")));
    }
    // SAFETY: `array` is a float array (Kotlin's FloatArray), nothing else reads or writes it while the guard
    // lives, and this is the only guard of it; the elements are only read, so nothing is copied back.
    Ok(unsafe { env.get_array_elements(array, ReleaseMode::NoCopyBack)? })
}

fn float_array<'local>(env: &mut JNIEnv<'local>, v: &[f32]) -> Outcome<JFloatArray<'local>> {
    let array = env.new_float_array(v.len() as jint)?;
    if !v.is_empty() {
        env.set_float_array_region(&array, 0, v)?;
    }
    Ok(array)
}

fn string_array<'local>(env: &mut JNIEnv<'local>, v: &[String]) -> Outcome<JObjectArray<'local>> {
    let empty = env.new_string("")?;
    let array = env.new_object_array(v.len() as jint, "java/lang/String", &empty)?;
    for (i, s) in v.iter().enumerate() {
        let s = env.new_string(s)?;
        env.set_object_array_element(&array, i as jint, &s)?;
    }
    Ok(array)
}

/// The strings of a Java `String[]` (a null element reads as "").
fn texts(env: &mut JNIEnv, array: &JObjectArray, what: &str) -> Outcome<Vec<String>> {
    if array.as_raw().is_null() {
        return Err(bad_argument(&format!("{what} is null")));
    }
    let n = env.get_array_length(array)?;
    let mut v = Vec::with_capacity(n.max(0) as usize);
    for i in 0..n {
        let s: JObject = env.get_object_array_element(array, i)?;
        if s.as_raw().is_null() {
            v.push(String::new());
        } else {
            v.push(text(env, &JString::from(s), what)?);
        }
    }
    Ok(v)
}

// ---- functions of ir.kanar.talky.TalkyNative ----

/// `nativeVersion()`: what is loaded: this bridge, the core's ABI, the engine.
///
/// SAFETY: called by the JVM with a valid environment.
#[unsafe(no_mangle)]
pub extern "system" fn Java_ir_kanar_talky_TalkyNative_nativeVersion<'local>(mut env: JNIEnv<'local>, _this: JObject<'local>) -> jstring {
    call(&mut env, |env| Ok(string(env, &bridge::version())?.into_raw()), ptr::null_mut)
}

/// `nativeCreate(modelsDir)`: the engine of a models directory (`tinylid.bin`, `silero_vad.onnx`, `tinypar.tpar`, the
/// packs), as a handle.
///
/// SAFETY: called by the JVM with a valid environment and a string.
#[unsafe(no_mangle)]
pub extern "system" fn Java_ir_kanar_talky_TalkyNative_nativeCreate<'local>(
    mut env: JNIEnv<'local>,
    _this: JObject<'local>,
    models_dir: JString<'local>,
) -> jlong {
    call(
        &mut env,
        |env| {
            let dir = text(env, &models_dir, "modelsDir")?;
            Ok(bridge::engine_create(&dir)?.raw())
        },
        || 0,
    )
}

/// `nativeClose(engine)`: drops the engine (a no-op when closed before).
///
/// SAFETY: called by the JVM with a valid environment.
#[unsafe(no_mangle)]
pub extern "system" fn Java_ir_kanar_talky_TalkyNative_nativeClose(mut env: JNIEnv<'_>, _this: JObject<'_>, engine: jlong) {
    call(&mut env, |_env| { bridge::engine_close(EngineHandle::from_raw(engine)); Ok(()) }, || ())
}

/// `nativeSetThreads(engine, threads)`.
///
/// SAFETY: called by the JVM with a valid environment.
#[unsafe(no_mangle)]
pub extern "system" fn Java_ir_kanar_talky_TalkyNative_nativeSetThreads(mut env: JNIEnv<'_>, _this: JObject<'_>, engine: jlong, threads: jint) {
    call(&mut env, |_env| bridge::engine_set_threads(EngineHandle::from_raw(engine), threads.max(0) as u32).map_err(Failure::from), || ())
}

/// `nativeLidLanguages(engine)`: the language codes tinylid can tell apart.
///
/// SAFETY: called by the JVM with a valid environment.
#[unsafe(no_mangle)]
pub extern "system" fn Java_ir_kanar_talky_TalkyNative_nativeLidLanguages<'local>(mut env: JNIEnv<'local>, _this: JObject<'local>, engine: jlong) -> JObjectArray<'local> {
    call(
        &mut env,
        |env| {
            let langs = bridge::engine_lid_languages(EngineHandle::from_raw(engine))?;
            string_array(env, &langs)
        },
        JObjectArray::default,
    )
}

/// `nativeLoadModel(engine, path)`: loads the recognizer pack at `path` (unloading the others) and answers its model
/// id; the pack that is loaded already answers its id again.
///
/// SAFETY: called by the JVM with a valid environment and a string.
#[unsafe(no_mangle)]
pub extern "system" fn Java_ir_kanar_talky_TalkyNative_nativeLoadModel<'local>(
    mut env: JNIEnv<'local>,
    _this: JObject<'local>,
    engine: jlong,
    path: JString<'local>,
) -> jint {
    call(
        &mut env,
        |env| {
            let path = text(env, &path, "path")?;
            Ok(bridge::engine_load_model(EngineHandle::from_raw(engine), &path)?)
        },
        || -1,
    )
}

/// `nativeUnloadModel(engine, modelId)`.
///
/// SAFETY: called by the JVM with a valid environment.
#[unsafe(no_mangle)]
pub extern "system" fn Java_ir_kanar_talky_TalkyNative_nativeUnloadModel(mut env: JNIEnv<'_>, _this: JObject<'_>, engine: jlong, model_id: jint) {
    call(&mut env, |_env| bridge::engine_unload_model(EngineHandle::from_raw(engine), model_id).map_err(Failure::from), || ())
}

/// `nativeLidDetectSure(engine, pcm, candidates, minP)`: `"lang|p"` (the probability with three decimals) when tinylid
/// is sure which of `candidates` is spoken in `pcm` (16 kHz mono), else null.
///
/// SAFETY: called by the JVM with a valid environment, a float array and a `String[]`.
#[unsafe(no_mangle)]
pub extern "system" fn Java_ir_kanar_talky_TalkyNative_nativeLidDetectSure<'local>(
    mut env: JNIEnv<'local>,
    _this: JObject<'local>,
    engine: jlong,
    pcm: JFloatArray<'local>,
    candidates: JObjectArray<'local>,
    min_p: jfloat,
) -> jstring {
    call(
        &mut env,
        |env| {
            let names = texts(env, &candidates, "candidates")?;
            let pcm = floats(env, &pcm, "pcm")?;
            let found = bridge::lid_detect_sure(EngineHandle::from_raw(engine), &pcm, &names, min_p)?;
            drop(pcm);
            Ok(match found {
                Some((lang, p)) => string(env, &format!("{lang}|{p:.3}"))?.into_raw(),
                None => ptr::null_mut(),
            })
        },
        ptr::null_mut,
    )
}

/// `nativeLidDetect(engine, pcm, candidates)`: `"lang|p"` for the likeliest of `candidates` spoken in `pcm` (16 kHz
/// mono), whatever the probability, else null (no speech, or no candidate tinylid knows).
///
/// SAFETY: called by the JVM with a valid environment, a float array and a `String[]`.
#[unsafe(no_mangle)]
pub extern "system" fn Java_ir_kanar_talky_TalkyNative_nativeLidDetect<'local>(
    mut env: JNIEnv<'local>,
    _this: JObject<'local>,
    engine: jlong,
    pcm: JFloatArray<'local>,
    candidates: JObjectArray<'local>,
) -> jstring {
    call(
        &mut env,
        |env| {
            let names = texts(env, &candidates, "candidates")?;
            let pcm = floats(env, &pcm, "pcm")?;
            let found = bridge::lid_detect(EngineHandle::from_raw(engine), &pcm, &names)?;
            drop(pcm);
            Ok(match found {
                Some((lang, p)) => string(env, &format!("{lang}|{p:.3}"))?.into_raw(),
                None => ptr::null_mut(),
            })
        },
        ptr::null_mut,
    )
}

/// `nativeTranscribe(engine, modelId, lang, beam, pcm)`: the words of a whole recording (16 kHz mono) as the words'
/// JSON array — the optional final pass (beam 4).
///
/// SAFETY: called by the JVM with a valid environment, a string and a float array.
#[unsafe(no_mangle)]
pub extern "system" fn Java_ir_kanar_talky_TalkyNative_nativeTranscribe<'local>(
    mut env: JNIEnv<'local>,
    _this: JObject<'local>,
    engine: jlong,
    model_id: jint,
    lang: JString<'local>,
    beam: jint,
    pcm: JFloatArray<'local>,
) -> jstring {
    call(
        &mut env,
        |env| {
            let lang = text(env, &lang, "lang")?;
            let pcm = floats(env, &pcm, "pcm")?;
            let words = bridge::transcribe(EngineHandle::from_raw(engine), model_id, &lang, beam.max(0) as u32, &pcm)?;
            drop(pcm);
            Ok(string(env, &words)?.into_raw())
        },
        ptr::null_mut,
    )
}

/// `nativeSessionStart(engine, modelId, lang, beam)`: a live session on the pack in `lang` (one of the pack's codes)
/// with the beam width of its full-context re-decodes (1: greedy).
///
/// SAFETY: called by the JVM with a valid environment and a string.
#[unsafe(no_mangle)]
pub extern "system" fn Java_ir_kanar_talky_TalkyNative_nativeSessionStart<'local>(
    mut env: JNIEnv<'local>,
    _this: JObject<'local>,
    engine: jlong,
    model_id: jint,
    lang: JString<'local>,
    beam: jint,
) -> jlong {
    call(
        &mut env,
        |env| {
            let lang = text(env, &lang, "lang")?;
            Ok(bridge::session_start(EngineHandle::from_raw(engine), model_id, &lang, beam.max(0) as u32)?.raw())
        },
        || 0,
    )
}

/// `nativeSessionPush(session, pcm)`: feeds 16 kHz mono audio (any length; 5120 samples = 0.32 s is the apps' chunk)
/// and answers the events as the JSON array the web worker posts.
///
/// SAFETY: called by the JVM with a valid environment and a float array.
#[unsafe(no_mangle)]
pub extern "system" fn Java_ir_kanar_talky_TalkyNative_nativeSessionPush<'local>(
    mut env: JNIEnv<'local>,
    _this: JObject<'local>,
    session: jlong,
    pcm: JFloatArray<'local>,
) -> jstring {
    call(
        &mut env,
        |env| {
            let pcm = floats(env, &pcm, "pcm")?;
            let json = bridge::session_push(SessionHandle::from_raw(session), &pcm)?;
            drop(pcm);
            Ok(string(env, &json)?.into_raw())
        },
        ptr::null_mut,
    )
}

/// `nativeSessionFinish(session)`: end of audio, the last events as JSON (everything final).
///
/// SAFETY: called by the JVM with a valid environment.
#[unsafe(no_mangle)]
pub extern "system" fn Java_ir_kanar_talky_TalkyNative_nativeSessionFinish<'local>(mut env: JNIEnv<'local>, _this: JObject<'local>, session: jlong) -> jstring {
    call(
        &mut env,
        |env| {
            let json = bridge::session_finish(SessionHandle::from_raw(session))?;
            Ok(string(env, &json)?.into_raw())
        },
        ptr::null_mut,
    )
}

/// `nativeSessionLang(session)`: the pack's code of the session's language.
///
/// SAFETY: called by the JVM with a valid environment.
#[unsafe(no_mangle)]
pub extern "system" fn Java_ir_kanar_talky_TalkyNative_nativeSessionLang<'local>(mut env: JNIEnv<'local>, _this: JObject<'local>, session: jlong) -> jstring {
    call(
        &mut env,
        |env| {
            let lang = bridge::session_lang(SessionHandle::from_raw(session))?;
            Ok(string(env, &lang)?.into_raw())
        },
        ptr::null_mut,
    )
}

/// `nativeSessionClose(session)`: drops the session (a no-op when closed before).
///
/// SAFETY: called by the JVM with a valid environment.
#[unsafe(no_mangle)]
pub extern "system" fn Java_ir_kanar_talky_TalkyNative_nativeSessionClose(mut env: JNIEnv<'_>, _this: JObject<'_>, session: jlong) {
    call(&mut env, |_env| { bridge::session_close(SessionHandle::from_raw(session)); Ok(()) }, || ())
}

/// `nativeResampleCreate(srcRate, channels)`: a streaming resampler from interleaved `channels`-channel audio at
/// `srcRate` Hz to 16 kHz mono.
///
/// SAFETY: called by the JVM with a valid environment.
#[unsafe(no_mangle)]
pub extern "system" fn Java_ir_kanar_talky_TalkyNative_nativeResampleCreate(mut env: JNIEnv<'_>, _this: JObject<'_>, src_rate: jint, channels: jint) -> jlong {
    call(
        &mut env,
        |_env| {
            if src_rate <= 0 {
                return Err(bad_argument("srcRate must be above 0"));
            }
            Ok(bridge::resampler_create(src_rate as f64, channels.max(0) as u32)?.raw())
        },
        || 0,
    )
}

/// `nativeResampleProcess(resampler, pcm)`: whole frames at the resampler's rate; the 16 kHz mono samples that are
/// complete, in order.
///
/// SAFETY: called by the JVM with a valid environment and a float array.
#[unsafe(no_mangle)]
pub extern "system" fn Java_ir_kanar_talky_TalkyNative_nativeResampleProcess<'local>(mut env: JNIEnv<'local>, _this: JObject<'local>, resampler: jlong, pcm: JFloatArray<'local>) -> JFloatArray<'local> {
    call(
        &mut env,
        |env| {
            let pcm = floats(env, &pcm, "pcm")?;
            let out = bridge::resampler_process(ResamplerHandle::from_raw(resampler), &pcm)?;
            drop(pcm);
            float_array(env, &out)
        },
        JFloatArray::default,
    )
}

/// `nativeResampleFlush(resampler)`: the samples still inside the filter at the end of a recording.
///
/// SAFETY: called by the JVM with a valid environment.
#[unsafe(no_mangle)]
pub extern "system" fn Java_ir_kanar_talky_TalkyNative_nativeResampleFlush<'local>(mut env: JNIEnv<'local>, _this: JObject<'local>, resampler: jlong) -> JFloatArray<'local> {
    call(
        &mut env,
        |env| {
            let out = bridge::resampler_flush(ResamplerHandle::from_raw(resampler))?;
            float_array(env, &out)
        },
        JFloatArray::default,
    )
}

/// `nativeResampleFree(resampler)`: drops the resampler (a no-op when freed before).
///
/// SAFETY: called by the JVM with a valid environment.
#[unsafe(no_mangle)]
pub extern "system" fn Java_ir_kanar_talky_TalkyNative_nativeResampleFree(mut env: JNIEnv<'_>, _this: JObject<'_>, resampler: jlong) {
    call(&mut env, |_env| { bridge::resampler_close(ResamplerHandle::from_raw(resampler)); Ok(()) }, || ())
}

/// `nativeSpeechOnly(pcm)`: the speech frames of a 16 kHz recording, without the silence around them — what tinylid
/// is asked about in auto-detection (the web app's `speechOnly`).
///
/// SAFETY: called by the JVM with a valid environment and a float array.
#[unsafe(no_mangle)]
pub extern "system" fn Java_ir_kanar_talky_TalkyNative_nativeSpeechOnly<'local>(mut env: JNIEnv<'local>, _this: JObject<'local>, pcm: JFloatArray<'local>) -> JFloatArray<'local> {
    call(
        &mut env,
        |env| {
            let pcm = floats(env, &pcm, "pcm")?;
            let speech = crate::lid::speech_only(&pcm);
            drop(pcm);
            float_array(env, &speech)
        },
        JFloatArray::default,
    )
}

/// `nativeWavWrite(path, pcm)`: writes 16 kHz mono audio as a 16-bit PCM WAV file (what the app plays a recording
/// from).
///
/// SAFETY: called by the JVM with a valid environment, a string and a float array.
#[unsafe(no_mangle)]
pub extern "system" fn Java_ir_kanar_talky_TalkyNative_nativeWavWrite<'local>(mut env: JNIEnv<'local>, _this: JObject<'local>, path: JString<'local>, pcm: JFloatArray<'local>) {
    call(
        &mut env,
        |env| {
            let path = text(env, &path, "path")?;
            let pcm = floats(env, &pcm, "pcm")?;
            let r = bridge::wav_write(&path, &pcm);
            drop(pcm);
            r?;
            Ok(())
        },
        || (),
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn panics_are_caught_with_their_message() {
        let p = std::panic::catch_unwind(|| panic!("boom {}", 7)).unwrap_err();
        assert_eq!(panic_message(p.as_ref()), "boom 7");
        let p = std::panic::catch_unwind(|| panic!("static")).unwrap_err();
        assert_eq!(panic_message(p.as_ref()), "static");
        let p = std::panic::catch_unwind(|| std::panic::panic_any(42u8)).unwrap_err();
        assert_eq!(panic_message(p.as_ref()), "unknown panic");
        // the guard turns the panic into a failure instead of unwinding
        let r = guarded(|| -> Outcome<()> { panic!("inside the body") });
        assert!(matches!(r, Err(Failure::Panic(m)) if m == "inside the body"));
        let r: Outcome<u8> = guarded(|| Ok(3));
        assert_eq!(r.ok(), Some(3));
        assert!(matches!(bad_argument("x is null"), Failure::Core(Error::Arg(m)) if m == "x is null"));
    }
}
