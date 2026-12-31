# Talky — Desktop Architecture (the native core)

> How the desktop app (Tauri, Windows and Linux) consumes `core/talky-core`, and how the native event flow mirrors the
> web app's worker protocol. Companion to `ARCHITECTURE.md` (web app, engine).

## 1. One core, three shells

The web app runs the tinyasr engine as WebAssembly inside a worker and talks to it with messages. The native apps run
the same engine (the same upstream revision the WebAssembly binaries were built from, `c2e03f2`) as a Rust crate,
`talky-core`, which gives the same inputs and the same outputs — the same event JSON — so the apps can share the
transcript model the web app has.

```
                    ┌────────────────────────── talky-core ──────────────────────────┐
 Rust API           │  Engine      models of a directory: tinylid, packs, threads    │
 (Tauri)           │  Session     live audio in → events (commit / partial / eou /   │
 ──────────────────▶│              replace), one language, beam width                 │
                    │  audio       any rate / channels → 16 kHz mono; WAV out         │
 C ABI              │  json        the events as the web worker's JSON                 │
 (include/talky_core.h, for anything that links a library)                            │
 ──────────────────▶│  tinyasr @ c2e03f2 (engine version 10)                          │
                    └────────────────────────────────────────────────────────────────┘
```

| shell | language | how it uses the core |
|---|---|---|
| Desktop (Windows, Linux) | Rust + web UI | a Tauri v2 app whose Rust backend depends on `talky-core` by path; Tauri **commands** start/stop things and Tauri **events** carry the engine's event JSON to the UI |

(The static library CI builds, `libtalky_core.a`, is the same core for a host that prefers to link the C ABI.)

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

- **One engine thread.** All engine calls run on one thread (a Tauri async runtime task); the UI never calls the engine. The engine's own worker threads (`set_threads`) do the heavy
  steps. The push of a 40 ms chunk takes a fraction of real time on a desktop; on a phone the engine drops its
  streaming pass by itself when it cannot keep up (the full-context pass still gives the text).
- **Capture → 16 kHz.** The microphone delivers the device's rate; one `Resampler` per recording converts each chunk
  (`expected`, then `process`; `flush` at the end). The 16 kHz chunks are what the session hears and what the app
  keeps for the replay and for playback (`wav_write_16k_mono` writes the recording as a WAV for the player).
- **Hybrid cores (from the engine's notes):** pin the engine thread to the big cores (`sched_setaffinity` on the
  cores with the highest `cpu_capacity`) before the first session, then `set_threads(big-core count)`.

## 5. Models — installed only on request

The model directory holds `tinylid.bin`, `silero_vad.onnx`, `tinypar.tpar` and the language packs (`.tzf`), in the
application data directory. **Nothing is downloaded on its own.** The only network client in the binary is `ureq`,
used in one function (`models::download`), reached only from `download_model` — the Download / Resume / Retry
buttons of the window (`downloader.rs`: one background thread, transfers queued per pack; pause keeps the partial
file and resumes with HTTP Range, cancel removes it; progress, speed and remaining time are reported to the
window). A recording, a transcription or the engine that needs a file which is not installed stops with a
`need-model` message (`recorder::require_pack`, `state::engine_of`) and the window offers the download; a language
switch during a recording whose model is missing reports `noinstall` and stays on the current language.

Every file is verified before it is used or replaced (magic, size, SHA-256 against the pinned value, as the web
app's model store does): a download is decompressed, checked and moved into place atomically. Because a check
reads the whole file, its result is remembered for the process by (size, modification time) — a state query, a UI
refresh or a recording start never hashes a file that has not changed; new or changed files are checked on a
background thread and the window refreshes when the checks are done. Every app start checks every installed file
once this way. Packs are loaded by path when first needed and unloaded when memory is wanted.

## 5a. The Flow Bar

The bar is a second window of the app (`bar.rs` creates it on the first recording; the page is
`desktop/ui/bar.html` + `css/bar.css` + `js/bar.js`, the design of the supplied `flow.py` rebuilt as a page —
`desktop/design/` keeps the original and an eframe/egui port of it as references). It is transparent, without
decorations, always on top, absent from the taskbar, not focusable and (on Windows) transparent to the mouse, so
the keyboard focus and the clicks stay with the application the user is working in; the page anchors the pill to
the bottom edge and the app places that edge on the taskbar of the monitor the mouse is on. Nothing else is
shipped: no Python runtime, no separate program.

The app translates its own `talky` messages for the bar: recording (with the fixed or detected language as the
subtitle), level (at most every 40 ms), the final pass (`busy`), the end (`done` with the word count, or
"nothing was heard"), a missing model (`warning`) and errors. A state of a known length fades after the same
linger as the original (`done` 1.35 s, `info` 3.5 s, `warning` 4 s, `error` 4.5 s); a page that is still
loading gets the state again (the app asks the page what it shows). The page mirrors what it shows into the
window title (`talky-bar:<state>:<title>:<subtitle>`), which is how the tests read it from outside.

## 6. Status

- `core/talky-core`: the engine wrapper (Rust API and C ABI), audio conversion, the event JSON, tests on the real
  model; `core-ci.yml` builds and tests it on Linux and Windows.
- `desktop/`: the Tauri 2 app (tray, global hold/toggle shortcuts, model manager with downloads on request, first run, Persian/English/Russian interface, live transcript, word playback, the Flow Bar, text insertion, WAV file transcription) — built and self-tested on Linux, including the microphone lifecycle (24 checks), the window against a mocked backend (32 checks) and the bar (18 checks); the Windows installer and a Windows network check run in `.github/workflows/desktop.yml`. See `desktop/README.md`, `NETWORK_AUDIT.md` and `BENCHMARK_RESULTS.md` §5.
- Installers for Linux, Windows and macOS and an Android APK were published in the v3.0.0 release (the Android app and the macOS build were removed from the project afterwards) (unsigned; the Linux packages need glibc 2.39 or newer). The Linux binary of the published `.deb` was run and self-tested after download.
