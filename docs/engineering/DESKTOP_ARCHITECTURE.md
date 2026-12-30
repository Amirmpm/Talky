# Talky — Desktop and Android Architecture (the native core)

> How the desktop (Tauri) and Android (JNI) apps consume `core/talky-core`, and how the native event flow mirrors the
> web app's worker protocol. Companion to `ARCHITECTURE.md` (web app, engine).

## 1. One core, three shells

The web app runs the tinyasr engine as WebAssembly inside a worker and talks to it with messages. The native apps run
the same engine (the same upstream revision the WebAssembly binaries were built from, `c2e03f2`) as a Rust crate,
`talky-core`, which gives the same inputs and the same outputs — the same event JSON — so the apps can share the
transcript model the web app has.

```
                    ┌────────────────────────── talky-core ──────────────────────────┐
 Rust API           │  Engine      models of a directory: tinylid, packs, threads    │
 (Tauri, JNI bridge)│  Session     live audio in → events (commit / partial / eou /   │
 ──────────────────▶│              replace), one language, beam width                 │
                    │  audio       any rate / channels → 16 kHz mono; WAV out         │
 C ABI              │  json        the events as the web worker's JSON                 │
 (include/talky_core.h, for anything that links a library)                            │
 ──────────────────▶│  tinyasr @ c2e03f2 (engine version 10)                          │
                    └────────────────────────────────────────────────────────────────┘
```

| shell | language | how it uses the core |
|---|---|---|
| Desktop (Windows, Linux, macOS) | Rust + web UI | a Tauri v2 app whose Rust backend depends on `talky-core` by path; Tauri **commands** start/stop things and Tauri **events** carry the engine's event JSON to the UI |
| Android | Kotlin + Rust | a Kotlin app; a small Rust JNI bridge crate (`talky-jni`) depends on `talky-core` by path and is built into `libtalky_jni.so` for each ABI; Kotlin calls the bridge's `native` methods on a dedicated thread and gets the event JSON back |

The JNI bridge is the only Android-specific code: JNI signatures, turning the event JSON into Java strings, and
calling Kotlin callbacks for progress. Everything else — model loading, sessions, language identification, audio
conversion, the event text — is the core, shared with the desktop app. (The static library CI builds for Android,
`libtalky_core.a`, is the same thing for an app that prefers to link the C ABI from its own CMake build.)

## 2. Event flow: engine events → transcript model

The UI keeps a **transcript model** built only from engine events, exactly as the web app does:

- **committed**: the final words, in order — every `commit` event's words are appended, and never change;
- **partial**: the words not final yet — the latest `partial` event's `open` followed by its `tail`, shown after the
  committed words, replacing the previous partial;
- at the end, a `replace` event (when tinypar is set and the text is long enough) replaces every committed word with
  the formatted text.

A word is kept as the engine gave it — `text`, `start`, `end`, `join` — so word-level playback uses the engine's own
timestamps and the line-break words of tinypar (`"\n"`, `"\n\n"`) render as paragraphs.

```
 microphone / file ──▶ Resampler (any rate → 16 kHz mono) ──▶ session.push(pcm)
                                                                  │ events
                                                                  ▼
                                     json: [{"type":"commit","words":[...]}, {"type":"partial",...}, {"type":"eou",...}]
                                                                  │
                       desktop: Tauri event "engine://events" ◀──┤
                       android: JNI callback / coroutine       │
                                                                  ▼
                                              transcript model (committed + partial)
                                                                  │ incremental render
                                                                  ▼
                                                    word spans (click → play from start)
```

The shells transport the JSON text; the UI parses it and folds it into the model. The fold is the same on both
platforms and on the web:

| event | fold |
|---|---|
| `commit` | append its words to **committed** |
| `partial` | **partial** := its `open` + `tail` (replacing what was there) |
| `eou` | a hint that the sentence ends here (`p` above 0.5); nothing to store |
| `replace` | **committed** := its words; **partial** := empty |

File import uses the same model with a simpler flow: `Engine::transcribe_file` returns the whole clip's words as one
JSON array (and reports progress through a callback), which becomes **committed** in one step.

## 3. The web worker protocol, mirrored

The web app's worker (`worker-src` in `index.html`) receives messages and posts events. The native shells make the
same moves directly on the core, from a dedicated engine thread:

| web worker message | what the worker does | native equivalent |
|---|---|---|
| `init` | instantiate the engine | `Engine::new(models_dir)` — tinylid, the VAD, tinypar; then `Engine::set_threads(performance cores)` |
| `model {file}` | load a pack, answer `loaded` | `Engine::load_model(path)` → id |
| `start {file, lang}` | new session in one language | `Engine::session(id, lang, beam = 1)` |
| `audio {x}` | `session_push` → `events {ev}` | `session.push_json(&pcm)` → the same JSON array (or `push` for typed events) |
| `stop` | `session_finish` → `events`, then `stopped` | `session.finish_json()`, then drop the session |
| `replay {file, lang, chunks, finish}` | language switch detected: drop the session, start one in the new language, re-push the audio kept so far, post `events {reset: true, ev}` | the same: a new `Session`, the kept chunks pushed again, the UI resets its transcript model and folds the events |
| `unload {keep}` | free the other packs | `Engine::unload_model(id)` for the others (a session keeps its pack alive) |
| `file {file, x, lang}` | file API in 5 s chunks → `events` (`commit` words) + `progress {done}`, then `filedone` | `Engine::transcribe_file(id, lang, beam, &pcm, progress)` → the words, `progress` as it goes |
| LID worker `init` / `predict {x}` → `probs` | tinylid on the speech so far | `Engine::lid_detect(&speech, &candidates)` → the language and its probability (`lid_languages` for what tinylid knows) |

Language detection follows the web app's rule: ask tinylid after 1, 2, 5, 10 and 20 seconds of speech on the speech
collected so far (the host keeps the 16 kHz chunks it pushed); a sure answer (`lid_detect` says sure, or
`lid_detect_sure` with the same 0.8 bar) in a language the packs cover, different from the session's, triggers the
replay; at stop, a final check. The host chooses the fallback language when tinylid is not sure.

## 4. Threads and audio, per shell

- **One engine thread per shell.** All engine calls run on one thread (a Tauri async runtime task, an Android
  `HandlerThread`); the UI never calls the engine. The engine's own worker threads (`set_threads`) do the heavy
  steps. The push of a 40 ms chunk takes a fraction of real time on a desktop; on a phone the engine drops its
  streaming pass by itself when it cannot keep up (the full-context pass still gives the text).
- **Capture → 16 kHz.** The microphone delivers the device's rate; one `Resampler` per recording converts each chunk
  (`expected`, then `process`; `flush` at the end). The 16 kHz chunks are what the session hears and what the app
  keeps for the replay and for playback (`wav_write_16k_mono` writes the recording as a WAV for the player).
- **Android specifics** (from the engine's notes): pin the engine thread to the big cores (`sched_setaffinity` on the
  cores with the highest `cpu_capacity`) before the first session, then `set_threads(big-core count)`.
- **Apple specifics:** run the engine thread at user-initiated quality of service; `set_threads` with
  `hw.perflevel0.physicalcpu`.

## 5. Models

The model directory holds `tinylid.bin`, `silero_vad.onnx`, `tinypar.tpar` and the language packs (`.tzf`). The app
downloads and verifies them (magic, size, SHA-256, as the web app's model store does) into its application data
directory and points `Engine::new` at it; packs are loaded by path when first needed and unloaded when memory is
wanted. Nothing leaves the device: the core makes no network calls.

## 6. Verification of the core (local run)

**Status of CI.** `core-ci.yml` is in place (Linux, macOS, Windows: test, build, C smoke test, artifacts; Android:
static libraries for `aarch64-linux-android` and `x86_64-linux-android`), but during this work GitHub Actions did
not dispatch any job for this repository: the runs stayed in `queued` with no runner assigned for over 50 minutes,
through a cancel/re-run and a fresh push, while GitHub's status was operational and the account's other repositories
run Actions; a self-hosted runner registered meanwhile received no job either. So the three-platform and Android CI
evidence is **pending** (the jobs will run when the queue clears), and the evidence below is a local run of the same
commands on Linux. Nothing in this section comes from CI.

**Environment.** Linux x86_64 (2 cores), rustc 1.101.0 stable, cc 14.2.0. The models are the ones CI downloads
(`en-ru-uk.tzf`, `silero_vad.onnx`, `tinylid.bin`, `tinypar.tpar` from the engine's site, the copies shipped in
`models/*.gz`), and the clip is Whisper's `tests/jfk.flac` converted with
`ffmpeg -ac 1 -ar 16000 -f f32le -acodec pcm_f32le` (176,000 samples, 11 s).

**`cargo test --release`** with `TALKY_TEST_MODEL_DIR` and `TALKY_TEST_PCM` set: 17 unit tests, 4 integration tests
and the doc test pass, no warnings; `cargo clippy --release --all-targets` is clean.

What the core produced for the clip, beam 1 (the exact test output):

| call | result |
|---|---|
| `tc_transcribe_file` (C ABI) | 22 words in 0.34 s (32x real time): **"And so my fellow Americans. Ask not what your country can do for you. Ask what you can do for your country."** |
| `tc_session_push` in 0.4 s chunks + `tc_session_finish` (C ABI) | 3 `commit`, 28 `partial`, 6 `eou` events; the committed words: the same 22 words, the same text |
| Rust API `Session::push` / `finish` | the same text |
| `tc_lid_detect` with candidates `en,ru,uk` | `1`, language `en`, p = 0.875 (sure: at least 0.8) |
| `tc_lid_detect` with only `ru,uk` listed | `0` (not sure): the likeliest listed is `ru`, p = 0.001 |
| `tc_lid_detect` on 3 s of silence | `0`, no language (no speech heard) |

The transcript is the reference the task named (Whisper's own transcript of the clip, "And so my fellow Americans ask
not what your country can do for you ask what you can do for your country") word for word, and what the Talky web
harness recorded on the WebAssembly build of the same engine (11 of 11 runs). The words with their times (seconds):

```
And 0.48–0.52  so 0.80–0.84  my 1.12–1.28  fellow 1.28–1.48  Americans. 1.68–2.20  Ask 3.48–3.80  not 4.28–4.32
what 5.40–5.44  your 5.72–5.76  country 6.04–6.24  can 6.68–6.84  do 6.84–6.88  for 7.32–7.48  you. 7.48–7.52
Ask 8.28–8.60  what 8.76–8.80  you 9.08–9.24  can 9.24–9.40  do 9.40–9.44  for 9.72–9.88  your 9.88–10.04
country. 10.04–10.52
```

The resampler (unit tests): a 1 kHz sine of amplitude 0.5 comes out of 48, 44.1, 22.05 and 96 kHz input at
1000.00 Hz and amplitude 0.5000 (16 kHz input: a copy); tones of 10, 12 and 20 kHz at 48 kHz input leave a residual
of 1.3e-6 to 2.7e-6 (about -106 dB) instead of aliasing; the streaming resampler gives the one-shot result on the same
input.

The C header against the built library, from C (`examples/c_api_smoke.c`, run by CI too): every check passes on the
same models and clip (load, language identification, file transcription with progress, a live session, the
resampler, NULL handling).

**Built libraries** (`cargo build --release` for the host; `cargo rustc --release --target <t> --lib --crate-type
staticlib` for Android; the Android archives were checked to be ARM aarch64 and x86-64 ELF with all 26 `tc_`
functions):

| target | file | size | sha256 (first 16) |
|---|---|---|---|
| x86_64-unknown-linux-gnu | `libtalky_core.so` | 1,880,984 B | `dafa90f2cf357cdd` |
| x86_64-unknown-linux-gnu | `libtalky_core.a` | 30,312,150 B | `e492c3635b750692` |
| aarch64-linux-android | `libtalky_core.a` | 12,758,074 B | `4acf2bf044f96ba0` |
| x86_64-linux-android | `libtalky_core.a` | 12,242,392 B | `e8885dddab25594c` |

Not verified here: the macOS and Windows builds, and linking the Android archive into an app (that needs the NDK,
which this sandbox does not have; the JNI bridge crate is not written yet).

## 7. Status

- `core/talky-core`: the engine wrapper (Rust API and C ABI), audio conversion, the event JSON, tests on the real
  model (verified locally, section 6); `core-ci.yml` for the three desktop platforms and Android (waiting for
  GitHub's runner queue).
- Not yet built: the Tauri app (`apps/desktop`), the JNI bridge crate (`core/talky-jni`), and the Kotlin app.
