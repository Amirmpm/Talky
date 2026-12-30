# Talky for Android

Private, on-device speech-to-text for Android: the microphone becomes text on the phone, with nothing sent anywhere.
The app is plain Kotlin (Views, no Compose) around the same engine the web and desktop apps use — the tinyasr
recognizer behind `talky-core`, reached through the JNI bridge `core/talky-jni` (`libtalky_jni.so`).

| | |
|---|---|
| application id / label | `ir.kanar.talky` / "Talky" |
| minSdk / targetSdk / compileSdk | 24 / 34 / 34 |
| languages | 75, in 37 model packs (`app/src/main/assets/models.json`, a copy of `desktop/models.json`); auto-detection of the spoken language (tinylid) |
| permissions | `RECORD_AUDIO`, `INTERNET` (model downloads only) |
| what leaves the device | nothing: no audio, no text, no telemetry; the only network requests download the model files |
| architecture | `arm64-v8a` (phones) and `x86_64` (emulators) |

## Build

You need:

- **JDK 17**, **Android SDK** with platform 34 (`ANDROID_HOME` set; Gradle writes `local.properties` from it),
- **Rust** (stable) with the Android targets:
  `rustup target add aarch64-linux-android x86_64-linux-android`,
- **an Android NDK** r19 or newer, its directory in `ANDROID_NDK_HOME` (or `ANDROID_NDK_ROOT`): cargo links
  `libtalky_jni.so` with the NDK's clang (`aarch64-linux-android24-clang`).

Then, from this directory:

```sh
./gradlew assembleDebug          # app/build/outputs/apk/debug/app-debug.apk
./gradlew assembleRelease        # app-release-unsigned.apk (no signing config: sign it yourself for distribution)
./gradlew installDebug           # with a device or emulator connected
```

Gradle runs the Rust build itself: the `cargoBuild<aarch64_linux_android>` and `cargoBuild<x86_64_linux_android>`
tasks run `cargo build --release --locked --target …` for `core/talky-jni`, and `copyRustLibs` copies the library
into the app's `jniLibs` (`app/build/talkyJniLibs/<abi>/libtalky_jni.so`), before `preBuild`. Cargo builds into
`app/build/rustTarget` (or `$TALKY_RUST_TARGET_DIR` when set). Options:

| option | |
|---|---|
| `-Ptalky.rust.targets=aarch64-linux-android` | which Rust targets (and so ABIs) to build; default both |
| `-Ptalky.rust.cargo=$HOME/.cargo/bin/cargo` | the cargo executable, when it is not on `PATH` |
| `ANDROID_NDK_HOME` | the NDK (Linux, macOS and Windows hosts: the NDK's `linux-x86_64`, `darwin-*` or `windows-x86_64` toolchain is picked) |

The Gradle wrapper (`gradlew`, Gradle 8.7) downloads Gradle itself; the build uses AGP 8.5.2 and Kotlin 1.9.24.

To run the Rust side alone, from the repository root:

```sh
cargo check --manifest-path core/talky-jni/Cargo.toml --target aarch64-linux-android   # no NDK needed
cargo test  --manifest-path core/talky-jni/Cargo.toml                                 # see "Tests" below for the model files
```

## What the app does

- **Record.** One button: tap to start, tap to stop. The microphone is opened at 16 kHz mono when the device offers
  it, otherwise at 48 or 44.1 kHz mono and the engine's resampler converts (the desktop app's pipeline). Capture runs
  on its own thread; the recognition runs on another.
- **Live transcript.** Audio is pushed to the engine in chunks of 0.32 s (5120 samples); the engine's events
  (`commit`, `partial`, `replace`, `eou`) are folded into the transcript model exactly as the web and desktop apps do,
  and the text is updated incrementally (committed words are appended, the partial text at the end is replaced).
- **Tap a word to hear it.** The recording is written as a 16 kHz WAV (`filesDir/recordings/`) and a tap on a word
  plays it from `start − 0.12 s` to `end + 0.08 s` (the engine's own timestamps) with `MediaPlayer`.
- **Language.** Auto (the default) asks tinylid — the engine's language identification — after 1, 2, 5, 10 and 20 s
  of speech (sure at 0.85, 0.75, 0.6, 0.6, 0.6); when it is sure of a language with a model, different from the current
  one, the whole recording is replayed in that language's pack and the transcript is rewritten. Or pick a language
  (every language of the packs, by its own name).
- **Models.** A pack (about 30–38 MB) and the shared files (`tinylid.bin`, `silero_vad.onnx`, `tinypar.tpar`) are
  downloaded on demand from the official TinyASR sources — Hugging Face, then its GitHub Pages mirror — over HTTPS,
  gzip-decompressed, magic-checked and **sha256-verified before being stored** (`filesDir/models`); a partial download
  is resumed with HTTP Range. The Models screen lists every pack with its size, download progress, cancel and delete.
- **Settings.** Final pass (the whole recording decoded again with beam 4 at stop — slower, slightly more exact);
  keep recordings; interface language English or فارسی (right-to-left); delete the recordings.
- **Copy / share** the transcript from the menu.

Leaving the screen stops the recording (there is no background recording: no foreground service, no notification).

## Layout

```
android/
  build.gradle.kts, settings.gradle.kts, gradle.properties, gradlew, gradle/      the Gradle build (wrapper 8.7)
  app/build.gradle.kts          AGP 8.5.2, Kotlin 1.9.24, the cargoBuild* / copyRustLibs tasks
  app/src/main/AndroidManifest.xml
  app/src/main/assets/models.json        the manifest (packs, languages, sources, sha256 pins)
  app/src/main/java/ir/kanar/talky/
    TalkyNative.kt       the JNI declarations (one external fun per function of core/talky-jni)
    Recorder.kt          capture -> resampler -> 0.32 s pushes -> events; language auto-detection; final pass; WAV
    AudioCapture.kt      AudioRecord on its own thread (16 kHz, else 48 / 44.1 kHz mono PCM16)
    Transcript.kt        the transcript model and the fold of the events
    TranscriptView.kt    one TextView of word spans: incremental rendering, tap = play
    WordPlayer.kt        MediaPlayer segment playback
    ModelManifest.kt     models.json reader (org.json)
    ModelStore.kt        downloads, validation (magic, size, sha256), storage, resume, removal
    Settings.kt          SharedPreferences
    MainActivity.kt, ModelsActivity.kt, SettingsActivity.kt
  app/src/main/res/       layouts, strings (en, fa), drawables, launcher icons
```

The engine side is in `core/talky-jni` (`src/lib.rs` the JNI functions, `src/bridge.rs` the same without a JVM and its
unit tests, `src/lid.rs` the speech filter and the detection schedule, `tests/engine.rs` the test on the real models).
The architecture is described in [`docs/engineering/ANDROID.md`](../docs/engineering/ANDROID.md).

## Tests

The Rust side is tested on the host (`.github/workflows/android.yml` runs the same steps):

```sh
export TALKY_TEST_MODEL_DIR=/path/to/models      # en-ru-uk.tzf, fa.tzf, tinylid.bin, silero_vad.onnx, tinypar.tpar
export TALKY_TEST_WAV=tests/desktop/jfk16k.wav   # the public-domain JFK clip, 16 kHz mono PCM16
export TALKY_TEST_WAV48=/path/to/jfk48k.wav      # optional: the same at 48 kHz (ffmpeg -i jfk16k.wav -ar 48000 -c:a pcm_s16le)
cargo test --release --manifest-path core/talky-jni/Cargo.toml -- --nocapture
cargo clippy --manifest-path core/Cargo.toml --all-targets -- -D warnings
cargo check --manifest-path core/talky-jni/Cargo.toml --target aarch64-linux-android
```

Without the variables the engine tests print that they are skipped; the unit tests (handle tables, error paths, the
resampler, the speech filter) always run. The model files come from `https://dkaraush.github.io/tinyasr/models/<file>.gz`
(gunzip them) and can be checked against the `known_sha256` values of `desktop/models.json`.

## What was verified, and what was not

The Android app was written in a sandbox with **no Android SDK, no NDK, no Gradle and no device or emulator**: no
APK was built, installed or run anywhere. What was verified:

- the Rust engine side — `cargo check` for both Android targets, clippy on the whole core workspace, the tests on the
  real models (the JFK clip gives the engine's reference transcript through a session, from a 48 kHz stream and
  through the final pass);
- the Kotlin sources compile with `kotlinc` 1.9.24 against `android.jar` of platform 34 and the AndroidX classes,
  the resources compile and link with `aapt2` of build-tools 34, and the 21 native methods of `TalkyNative` carry the
  names of the 21 JNI functions of `lib.rs`.

That is a compile check, not a Gradle build: the Gradle configuration (AGP, the cargo tasks, packaging) and the
app's behaviour on a device have not been exercised. The details are in
[`docs/engineering/ANDROID.md`](../docs/engineering/ANDROID.md); the Gradle build and a run on a device are the
first things to check on a machine with the SDK and NDK.
