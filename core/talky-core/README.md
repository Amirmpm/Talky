# talky-core

The native speech-to-text core that Talky's desktop (Tauri) and Android (JNI) apps share. It wraps the
[tinyasr](https://github.com/dkaraush/tinyasr) engine — the library the web app's WebAssembly binaries were built
from (upstream revision `c2e03f2`, engine version 10), pinned by git revision in `Cargo.toml` — with what the apps
need around it:

- **Engine** — the models of one directory, loaded once and shared: language identification (tinylid), whole-file
  transcription with progress, live sessions.
- **Session** — live audio in, the web worker's events out: final `commit` words, a `partial` text that replaces the
  previous one, end-of-turn probabilities.
- **Audio** — a resampler from any sample rate and channel count to the engine's 16 kHz mono (one-shot or streaming,
  for a microphone), 16-bit PCM input, WAV output.
- **Two APIs** — the Rust API (`src/lib.rs`) for hosts written in Rust (Tauri, the Android JNI bridge), and a C ABI
  (`include/talky_core.h`, `src/ffi.rs`) for everything else. Same engine, same results.

Audio into the engine is mono float32, 16 kHz, in [-1, 1]. One language per recognition: the engine never guesses
it; tinylid picks it once, before a session or a file transcription starts.

## Build

A stable Rust toolchain (1.85 or newer: the engine crate uses edition 2024). Nothing else: no C code, no build
scripts, no dependencies besides the engine.

```sh
cargo build --release --manifest-path core/talky-core/Cargo.toml   # from the repository root
cargo test  --release --manifest-path core/talky-core/Cargo.toml
```

The build writes `core/target/release/` (the workspace's `target` directory):

| file | for |
|---|---|
| `libtalky_core.so` / `libtalky_core.dylib` / `talky_core.dll` | the C ABI as a dynamic library |
| `libtalky_core.a` / `talky_core.lib` | the C ABI as a static library (what an Android app links into its JNI library) |
| the crate as an `rlib` | the Rust API, from a path dependency |

A Rust host depends on it directly:

```toml
[dependencies]
talky-core = { path = "core/talky-core" }
```

### Tests on the real engine

The unit tests (resampler, WAV, JSON, NULL tolerance, error paths) need nothing. The integration test
(`tests/engine.rs`) loads `en-ru-uk.tzf` and transcribes the public-domain JFK clip; it runs when these are set and
prints that it is skipped otherwise:

```sh
export TALKY_TEST_MODEL_DIR=/path/to/models      # en-ru-uk.tzf, silero_vad.onnx, tinylid.bin, tinypar.tpar
export TALKY_TEST_PCM=/path/to/jfk.f32           # the clip: raw f32 little-endian, 16 kHz, mono
cargo test --release --manifest-path core/talky-core/Cargo.toml --test engine -- --nocapture
```

The models come from the engine's site (`https://dkaraush.github.io/tinyasr/models/<file>.gz`, gunzip them). The clip:

```sh
curl -L -o jfk.flac https://github.com/openai/whisper/raw/main/tests/jfk.flac
ffmpeg -i jfk.flac -ac 1 -ar 16000 -f f32le -acodec pcm_f32le jfk.f32
```

[`.github/workflows/core-ci.yml`](../../.github/workflows/core-ci.yml) does all of this on every push to `core/rust`
and `main`: it tests and builds on ubuntu, macOS and Windows, builds the static library for Android
(`aarch64-linux-android`, `x86_64-linux-android`), runs the C example against the built library, and uploads the
libraries as artifacts (`talky-core-<os>`, `talky-core-android-<target>`). When the core was written, GitHub Actions
had not yet dispatched these jobs for this repository, so the evidence of the first run is a local one:
`docs/engineering/DESKTOP_ARCHITECTURE.md`, section 6, records it (the exact transcript, the measurements, the library
sizes).

## The models directory

`tc_engine_new` (Rust: `Engine::new`) takes one directory with:

| file | required | used by |
|---|---|---|
| `tinylid.bin` | yes | language identification (~4 MB) |
| `silero_vad.onnx` | yes (loaded with each pack) | speech / silence decisions in recognition, and in language identification |
| `tinypar.tpar` | optional | paragraph and line-break formatting of long text (> 300 characters) |
| `*.tzf` | one or more, loaded by path | the recognizers, one per language pack (`en-ru-uk.tzf`, `fa.tzf`, ...) |

Each `.tzf` is loaded with `tc_engine_load_model` (Rust: `Engine::load_model`), which returns an id; loading the same
path again returns the same id. A pack stays loaded until `tc_engine_unload_model`; sessions still running on it keep
it alive until they are freed.

## The C API

Declared in [`include/talky_core.h`](include/talky_core.h); every function returns `0` on success and an error code
below `0` otherwise, writes the reason into the `err` buffer it is given, and tolerates NULL everywhere (it then
returns the error code, NULL or 0).

| function | |
|---|---|
| `tc_version`, `tc_engine_version` | the ABI version (1), the engine version (10) |
| `tc_engine_new(models_dir, err)`, `tc_engine_free` | the engine: tinylid, the VAD path, tinypar |
| `tc_engine_load_model(e, tzf_path, err)` → id, `tc_engine_unload_model(e, id)` | recognizer packs |
| `tc_engine_model_langs(e, id, out, n)` | the pack's language codes, `["en","ru","uk"]` |
| `tc_engine_set_threads(e, n)` | threads for the engine's bigger steps |
| `tc_last_error(e)` | the reason of the last failed call |
| `tc_session_start(e, id, lang, beam, err)`, `tc_session_push(s, pcm, n)`, `tc_session_finish(s)`, `tc_session_lang(s)`, `tc_session_set_context(...)`, `tc_session_free(s)` | a live session |
| `tc_transcribe_file(e, id, lang, beam, pcm, n, user, progress)` | a whole recording, its words |
| `tc_lid_detect(e, pcm, n, langs_csv, lang_out, n, p_out)`, `tc_lid_detect_ex(..., min_p, ...)` | which language is spoken |
| `tc_resample_16k(...)`, `tc_resampler_new / expected / process / flush / free` | any rate and channel count to 16 kHz mono |
| `tc_pcm16_to_float(src, n, dst)` | 16-bit PCM in |
| `tc_wav_write_16k_mono(path, pcm, n, err)` | a WAV file out |

### Events

`tc_session_push` and `tc_session_finish` return a JSON array, exactly the array the web worker posts for the same
calls (the shape of tinyasr's own C API). A word is `{"text":"Hello,","start":0.52,"end":0.90}` — times in seconds
since the session's start — plus `"join":true` when it is written without a space before it (Khmer syllables, Chinese
characters, and tinypar's `"\n"` / `"\n\n"` line breaks).

`examples/c_api_smoke.c` is a complete C program against the header — load, language identification, file
transcription with progress, a live session, the resampler, NULL handling — that CI builds against the library and
runs on the clip.

```json
[{"type":"commit","words":[{"text":"Hello,","start":0.52,"end":0.90},{"text":"world.","start":0.90,"end":1.25}]}]
[{"type":"partial","open":[{"text":"How are","start":2.00,"end":2.40}],"tail":[{"text":"you","start":2.40,"end":2.56}]}]
[{"type":"eou","at":3.10,"p":0.930}]
[{"type":"replace","words":[...]}]
```

| event | meaning | what the UI does |
|---|---|---|
| `commit` | final words, after all earlier ones; they never change | append |
| `partial` | the words not final yet; replaces the previous partial (`open`: the full-context re-decode, `tail`: the streaming pass, newest and least sure) | show after the committed words, in place of the previous partial |
| `eou` | the end-of-turn head at a pause: `p` above 0.5 means the sentence ends there | optional: a "sentence done" hint |
| `replace` | at `finish`, when tinypar is set and the text is long enough: the whole session's words, formatted with full context into paragraphs | replace every committed word |

`tc_transcribe_file` returns the words of the whole clip as a JSON array of the same word objects.

### Language identification

`tc_lid_detect` asks tinylid which of the listed languages (comma-separated, as the packs name them: `"en,ru,uk"`;
NULL for every language tinylid knows) is spoken in the audio. Only the speech Silero VAD finds is heard, and only the
first 30 seconds. It answers `1` when it is sure — the best language's probability among the candidates is at least
`TC_LID_SURE_P` (0.8, the bar the web app switches languages on) and it is not `other` — and `0` otherwise: no speech
heard (`lang_out` is then empty), or speech it cannot place that surely (`lang_out` and `p_out` still hold its
likeliest answer, to show or to accept with a lower bar through `tc_lid_detect_ex`).

### Threads

By default every call runs on the thread that makes it. `tc_engine_set_threads` (`Engine::set_threads`) lets the
engine's bigger steps — matrix products, attention heads, row blocks — run on more threads, with the same results for
any count. **How many threads: the number of performance cores** — the cores of the machine's fastest cluster. Steps
wait for their slowest task, so mixing fast and slow cores (or two clusters) is often slower than the fast ones alone.

| device | threads |
|---|---|
| desktop CPU (one cluster, or Intel P/E cores) | the performance cores: `hw.perflevel0.physicalcpu` on Apple Silicon (4 on an M-series Pro), the P-core count elsewhere |
| phones with big / little cores | the big (prime) cores; on Android pin the calling thread to them first (`sched_setaffinity` on the cores with the highest `cpu_capacity`) and give that many threads |
| a low-end device, or a laptop on battery | 1 (the default): the fastest per watt |

Set it right after creating the engine, before loading packs: it applies to tinylid and to every pack loaded later.
A pack that a session still uses cannot change its threads (the call answers `TC_ERR_STATE` and changes nothing).

## Audio input

The engine takes 16 kHz mono float32. What the apps capture is not that, so `src/audio.rs` converts it:

- **A microphone** delivers chunks at the device's rate (44.1 or 48 kHz, sometimes more). Make a
  `tc_resampler_new(rate, channels)` per stream, size each output with `tc_resampler_expected`, and feed the chunks to
  `tc_resampler_process`; at the end `tc_resampler_flush` returns what is still inside the filter. The stream is
  converted exactly as if it were one recording: the resampler keeps the input the next outputs still need, so there
  are no transients between chunks.
- **A file** can be converted in one call with `tc_resample_16k` (which tells the output size needed when asked with a
  NULL buffer), or decoded to 16 kHz mono float32 directly (ffmpeg: `-ac 1 -ar 16000 -f f32le -acodec pcm_f32le`).
- **16-bit PCM** (WAV, Android's `AudioRecord`): `tc_pcm16_to_float`.

The method: the channels are averaged, then a windowed-sinc polyphase filter band-limits the signal before it is
resampled in one rational step (Kaiser window, 80 dB stopband, cut-off at 90% of the lower Nyquist frequency, the
kernel long enough for a transition band that ends at it). Details and numbers: the module's documentation
(`src/audio.rs`).

## Errors

| code | when |
|---|---|
| `TC_ERR_ARG` (-1) | a NULL or invalid argument (an unknown model id, a bad sample rate) |
| `TC_ERR_IO` (-2) | a file could not be read or written |
| `TC_ERR_MODEL` (-3) | a model file could not be loaded (missing, corrupted, another version) |
| `TC_ERR_LANG` (-4) | no language given, several, or one the pack does not have |
| `TC_ERR_STATE` (-5) | the call conflicts with what is running (threads of a pack in use) |
| `TC_ERR_TOOSMALL` (-6) | an output buffer is too small |
| `TC_ERR_PANIC` (-99) | an internal error: a Rust panic caught at the boundary; the process is fine |

Model files are checked when loaded; a corrupted file makes the load fail with the reason and never crashes. A Rust
panic inside the library never reaches the host: the C ABI catches it and reports `TC_ERR_PANIC` with the message.

## Threads and lifetimes

An engine may be used from several threads at once; loading and unloading packs is serialized inside. A session is
used by one thread at a time (it may be moved between threads). Text returned by a session is valid until that
session's next call; `tc_transcribe_file`'s text, until the thread's next `tc_transcribe_file`.

## Layout

```
core/Cargo.toml           the workspace (members: talky-core); target/ is its build directory
core/talky-core/
  Cargo.toml              crate: cdylib + staticlib + rlib; the engine pinned by git revision
  include/talky_core.h    the C ABI
  src/lib.rs              the Rust API: Engine, Session, Error
  src/ffi.rs              the C ABI
  src/json.rs             the events as JSON (the web worker's shape)
  src/audio.rs            resampler, PCM, WAV
  examples/c_api_smoke.c  the C API from C (run by CI against the built library)
  tests/engine.rs         the test on the real model (TALKY_TEST_MODEL_DIR, TALKY_TEST_PCM)
```
