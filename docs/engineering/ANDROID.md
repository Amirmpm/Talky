# Talky — Android App Architecture

> How the Android app (Kotlin, plain Views) consumes `talky-core` through the JNI bridge `core/talky-jni`, and how its
> pipeline mirrors the web worker's protocol — the companion of `DESKTOP_ARCHITECTURE.md`. Build instructions and
> the app's features: `android/README.md`.

## 1. One core, three shells — the Android one

```
   Kotlin app (ir.kanar.talky)                      Rust (core/)
   ┌──────────────────────────────────────┐         ┌──────────────────────────────────────────┐
   │ MainActivity      record, status,    │         │ talky-jni (cdylib: libtalky_jni.so)      │
   │ TranscriptView     transcript words  │  JNI    │   lib.rs     the extern "system" fns,    │
   │ Recorder           the pipeline ─────┼────────▶│              panic guard, exceptions     │
   │ AudioCapture       AudioRecord       │ (Long   │   bridge.rs  handles + operations,       │
   │ ModelStore         downloads         │ handles,│              no JVM: the unit tests      │
   │ TalkyNative        external funs     │ FloatAr-│   lid.rs      speechOnly, LID_AT          │
   └──────────────────────────────────────┘ rays,   └──────────────────┬───────────────────────┘
                                                          JSON)         │ talky-core (Engine, Session,
                                                                         │                audio, json)
                                                                         │ tinyasr @ c2e03f2 (engine 10)
```

The Kotlin object `TalkyNative` declares one `external fun` per function of `core/talky-jni/src/lib.rs`; the JVM binds
them by name (`Java_ir_kanar_talky_TalkyNative_<name>`). Everything Android-specific is in these two files: JNI
signatures, Java strings and arrays, exceptions. Everything else — model loading, sessions, language identification,
audio conversion, the event text — is the core the desktop app uses too.

| Kotlin declaration | Rust function | what |
|---|---|---|
| `nativeVersion()` | | the bridge, the core's ABI, the engine version |
| `nativeCreate(modelsDir)` | `bridge::engine_create` | the engine of a models directory (a `Long` handle) |
| `nativeClose(engine)`, `nativeSetThreads(engine, n)` | | drop it (a no-op twice); threads of the engine's big steps |
| `nativeLidLanguages(engine)` | | tinylid's languages: the candidates of auto-detection |
| `nativeLoadModel(engine, path)`, `nativeUnloadModel` | | a pack loaded, the others unloaded; answers the model id |
| `nativeLidDetect(engine, pcm, candidates)`, `nativeLidDetectSure(…, minP)` | `lid_detect`, `lid_detect_sure` | `"lang\|p"`: the likeliest of the candidates (sure = `p ≥ minP` and not `other`), or null |
| `nativeTranscribe(engine, modelId, lang, beam, pcm)` | `transcribe` | the words of a whole recording (the final pass, beam 4) |
| `nativeSessionStart(engine, modelId, lang, beam)` | `session_start` | a live session (a handle) |
| `nativeSessionPush(session, pcm)` | `session_push` | audio in, the events' JSON array out |
| `nativeSessionFinish(session)`, `nativeSessionLang`, `nativeSessionClose` | | end of audio; the language; drop |
| `nativeResampleCreate(srcRate, channels)`, `nativeResampleProcess`, `nativeResampleFlush`, `nativeResampleFree` | | any device rate to 16 kHz mono, chunk by chunk |
| `nativeSpeechOnly(pcm)` | `lid::speech_only` | the speech frames of a recording (what tinylid hears) |
| `nativeWavWrite(path, pcm)` | `wav_write` | the recording as a 16-bit PCM 16 kHz WAV |

Rules of the boundary (`core/talky-jni/src/lib.rs`):

- **Handles** are opaque `Long`s made of a kind (engine, session, resampler), a generation and a slot
  (`bridge::Handles`): a closed handle never points at a newer object, a handle given to the wrong function is
  "unknown", and closing twice is a no-op. Three tables hold the objects for the app's lifetime; a table is locked
  for the duration of a call, so a session cannot be closed while it is being pushed to.
- **No panic crosses into the JVM.** Every function body runs under `catch_unwind`; a panic throws
  `RuntimeException`, a core error `IllegalArgumentException` (a bad argument, an unknown handle, a language the pack
  lacks) or `IllegalStateException` (a missing or bad model file, i/o), and the function returns its "nothing" value.
- **Arrays** are read through the JVM's array access (which may pin or copy them), never in a critical section, so a
  long engine call never blocks the garbage collector.
- Everything runs on the calling thread: the app calls the bridge from its recorder thread only.

## 2. The pipeline (the desktop's `recorder.rs` in Kotlin)

```
 AudioRecord ──thread──▶ queue ──▶ Recorder thread ──────────────────────────────────────────▶ UI thread (main)
 16 kHz mono PCM16                │ floats → nativeResampleProcess (48/44.1 kHz → 16 kHz)        MainActivity
 (else 48 / 44.1 kHz)             │ pcm (growable)                                                ├─ Transcript.fold(events)
                                  │ every 5120 samples (0.32 s): nativeSessionPush → events     ├─ TranscriptView.setWords
                                  │ tinylid on the schedule: nativeSpeechOnly, nativeLidDetect   └─ status line
                                  └─ stop: flush, the rest, nativeSessionFinish; final language
                                     check; final pass (nativeTranscribe, beam 4); nativeWavWrite
```

- **Capture** (`AudioCapture`): `AudioRecord` at 16 kHz mono PCM16 when the device supports it, else 48 or 44.1 kHz
  mono (the resampler converts). Its own thread reads 20 ms chunks into a bounded queue (64 chunks); when the
  recorder cannot keep up the oldest chunk is dropped and counted. The microphone is released the moment recording
  stops, before anything else.
- **Recognition** (`Recorder`): the engine's streaming resampler makes 16 kHz mono; the recording accumulates in one
  float array; every 5120 samples are pushed to the session and the events go to the UI. At stop the resampler is
  flushed, the rest pushed, the session finished; the optional final pass decodes the whole recording again (beam 4)
  and replaces the text; the WAV is written to `filesDir/recordings/`.
- **Language auto-detection**, the web app's rule (`js/app.js`'s `autoStep` / `finalCheck`): once `sec` seconds of
  speech are captured (`LID_AT` = 1, 2, 5, 10, 20 s with bars 0.85, 0.75, 0.6, 0.6, 0.6), tinylid is asked about the
  first `sec` seconds of `speechOnly(pcm)`; the step moves on as soon as the ask could be made, sure or not. A sure
  answer (`p ≥ bar` and not `other`) in a language with a pack, different from the session's, starts a session in that
  language and replays the whole recording (`switch`): its events rewrite the transcript. A language without a pack is
  shown ("sounds like …, which has no model"). At stop, a recording that never settled gets a final check (0.6 on all
  its speech, else the likeliest language at 0.4).
  *Note:* the desktop's `recorder.rs` advances its step only on a sure answer, so an unsure first ask repeats on the
  same second until the end; the Android app follows the web app.
- **Rendering** (`Transcript`, `TranscriptView`): the model is folded from the events exactly as everywhere
  (`commit` appends, `partial` replaces the partial words, `replace` rewrites). The view keeps one `Spannable` text:
  committed words are appended with their span (the text is not rebuilt per event), the partial text at the end is
  replaced with each `partial` event, and only a rewrite rebuilds. A tap on a word — resolved from the touch offset,
  not with a movement method, so a drag still scrolls — plays the WAV from `start − 0.12 s` to `end + 0.08 s`
  (`WordPlayer`, `MediaPlayer`) and highlights the word meanwhile.
- **Threads**: the UI never calls the engine; the recorder thread does, and reports to the UI through a `Handler`.
  The engine's own threads (`nativeSetThreads`, min(4, cores)) do the heavy steps.

## 3. Models

`ModelStore` is the desktop's `models.rs`: files live in `filesDir/models`; a pack is downloaded on demand (the
shared `tinylid.bin`, `silero_vad.onnx`, `tinypar.tpar` first) from `https://huggingface.co/TelegramMessenger/TinyASR/resolve/main/models/<name>.gz`
and then `https://dkaraush.github.io/tinyasr/models/<name>.gz` with `HttpsURLConnection`; the bytes are gunzipped,
magic-checked and sha256-verified against the pins of `assets/models.json` (the copy of `desktop/models.json`)
**before** they replace anything on disk; a partial download (`<name>.part`) is resumed with `Range`. The Internet
permission serves these downloads only — the app makes no other request, and no audio or text leaves the device
(`allowBackup="false"` keeps them out of backups too).

## 4. Build and CI

- Gradle (`android/app/build.gradle.kts`) builds the engine: `cargoBuild<target>` runs
  `cargo build --release --locked --target <target> --manifest-path talky-jni/Cargo.toml` for
  `aarch64-linux-android` and `x86_64-linux-android` with the NDK's clang as the linker (`ANDROID_NDK_HOME`);
  `copyRustLibs` puts `libtalky_jni.so` into the app's `jniLibs` before `preBuild`. Details: `android/README.md`.
- `.github/workflows/android.yml` (runner `ubuntu-24.04` through `vars.CI_RUNNER_LINUX`, like the other workflows):
  job `rust` — the model files from GitHub Pages verified against `desktop/models.json`, clippy on the whole core
  workspace, `cargo test --release` of `talky-jni` on the real models, check and clippy for both Android targets;
  job `apk` — Rust with the Android targets, JDK 17, NDK r27c, `./gradlew assembleDebug assembleRelease`, the APKs
  (the release one unsigned) as artifacts. The repository's Actions queue does not dispatch jobs at the moment, so
  the workflow has not run yet.

## 5. What was verified, and what was not

The work was done in a sandbox without an Android SDK, an NDK, Gradle or a device. The verification:

| | status |
|---|---|
| `cargo check --target aarch64-linux-android` and `x86_64-linux-android` (`core/talky-jni`) | passes (the std of both targets; no NDK needed for a check) |
| `cargo clippy --all-targets -- -D warnings` on the whole core workspace (`core/Cargo.toml`), host and both Android targets | clean |
| `cargo test --release` of `talky-jni` with the real models (`en-ru-uk.tzf`, `fa.tzf`, tinylid, the VAD, tinypar) | 11 unit tests + 6 integration tests pass: the JFK clip (`tests/desktop/jfk16k.wav`) through a session fed in 0.32 s pushes gives the engine's reference transcript ("And so my fellow Americans. Ask not what your country can do for you. Ask what you can do for your country.", 22 words); the same from a 48 kHz stream through the streaming resampler (within two words); the beam-4 final pass gives the same text; tinylid answers English at the second ask of the schedule (0.92 on the first two seconds; the first second alone is 0.63, below the 0.85 bar) |
| `talky-core`'s own tests after the lint fixes | 17 unit + 4 integration + 1 doc test pass on the real models |
| the Kotlin sources | compile with `kotlinc` 1.9.24 (the Kotlin plugin's version) against `android.jar` of platform 34 and the AndroidX 1.7.0 / 1.13.1 classes: 0 errors, 0 warnings, 37 classes; the resources compile and link with `aapt2` of build-tools 34 (R.java generated, the manifest accepted); the 21 native methods of the compiled `TalkyNative` class have the names of the 21 JNI functions of `lib.rs` |
| **not** verified | the Gradle build itself (AGP, the cargo tasks, packaging) and so the APK; `libtalky_jni.so` linked for Android (needs the NDK); anything on a device or an emulator: the microphone path, the live transcript, word playback, a real download, the RTL layout. No `kotlinc` run replaces the Gradle build: the first thing to do on a machine with the SDK and NDK is `./gradlew assembleDebug` |

The Rust transcript note: the task's expected text for the clip ends with "What you can do for your country."; the
engine (tinyasr `c2e03f2`, `en-ru-uk.tzf`) ends it with "Ask what you can do for your country." — the transcript the
core's own test asserts on the native build, recorded from the WebAssembly build by the web harness. The 48 kHz path
through the resampler does produce "What you can do for your country." on this clip (one word of edit distance).
