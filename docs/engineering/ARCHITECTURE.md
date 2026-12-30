# Talky — Architecture

## 1. Talky v2 (baseline `3e8bc18`)

Static site on Cloudflare Pages (no build step, output = repository root).

```
index.html            single-file app: CSS + markup + engine scripts (text/plain) + app script
wasm/                 tinyasr WebAssembly builds (4: single-thread / threads × plain SIMD / relaxed SIMD)
_headers              Cloudflare Pages headers: COOP/COEP/CORP (cross-origin isolation → SharedArrayBuffer → wasm threads)
sw.js                 app-shell cache + COOP/COEP fallback for hosts without headers
manifest.webmanifest  PWA manifest
serve.py              local test server with COI headers (+ --spa to emulate the CF Pages SPA-fallback trap)
models/               empty; models are fetched at runtime and cached in Cache Storage ("talky-models-v2")
fonts/, assets/       UI fonts and images
```

Runtime pieces (inside `index.html`):
- `threads-src` — wasm instantiation; multi-threaded build when `crossOriginIsolated` + SharedArrayBuffer (helpers = Worker per thread, `parallel_for` over shared memory), else single-thread fallback.
- `worker-src` — recognition worker: one `tinyasr_models` per loaded pack, one `tinyasr_session` per recording; `file` mode uses `tinyasr_file_*`. `BEAM = 1`.
- `helper-src` — helper thread loop.
- `lid-src` — tinylid language-ID worker.
- app script — i18n (fa/en), model manifest + verified model store (Cache Storage), notes library (localStorage) + audio (IndexedDB), Studio UI, floating recorder widget (Web Audio analyser), recording/LID/file-transcription logic, exports.

## 2. Upstream TinyASR engine (reference: dkaraush/tinyasr @ c2e03f2)

### 2.1 Library API (`include/tinyasr.h`, library version 10)
- Audio: mono float32, 16 kHz, [-1, 1].
- **One language per recognition.** `tinyasr_session_new(m, lang, clock, beam, low_cpu, err)` / `tinyasr_file_new(m, lang, beam, err)`. Language chosen by the caller (tinylid).
- `beam` = beam width of the **full-context passes** (0 = default 4; 1 = greedy, fastest). **Streaming text is always greedy.**
- Session events (JSON): `commit` (final words, appended), `replace` (at finish with tinypar: replaces all committed words with full-context paragraphs), `partial` (`open` + `tail`, replace the previous partial), `eou` (end-of-turn probability at a pause).
- Word object: `{"text","start","end"}` — seconds from session start; `"join": true` means joined to the previous word (Khmer) and `"\n"`/`"\n\n"` words are paragraph breaks from tinypar.
- File API: only the full-context pass, piece by piece with a bounded sliding window (~2–3 MiB RAM for hour-long files); `tinyasr_file_next` returns piece words.

### 2.2 Session logic (`src/session.rs`)
- One streaming pass over all audio (320 ms chunks) gives live text.
- The **open region** (after the last frozen sentence) is **re-decoded with full context** at every short pause and at least every 0.32 s of new audio (slower on slow devices: gap = 2× decode time, ≤ ~1/3 of real time), with 4 s left context. These re-decodes use `beam`.
- A sentence ends when the end-of-turn head says so (read at 0.24 s of silence, confirmed at 0.48 s), after 3 s of silence anyway, or when the re-decode writes `.?!` and the next sentence has started.
- `finish` freezes everything; the last sentence's end is decided by the end-of-turn head (`.` if finished, `...` if cut off).
- Re-decodes longer than 20 s are cut at the longest pause. Leading silence compressed to 1 s, pauses > 1.6 s to 1.6 s, 0.8 s trailing silence.
- Threads: `tinyasr_set_parallel_for` — bigger steps (matmul, attention heads, row blocks) split over threads with bit-identical results; beam search of re-decodes runs on the calling thread.

### 2.3 What the official demo does (web/index.html)
- Loads wasm (`-relaxed` first when `WebAssembly.validate` passes), `silero_vad.onnx`, `tinypar.tpar` (optional), `tinyasr-mt` when `threads = min(4, hardwareConcurrency)` and the page is cross-origin isolated.
- Models from `../models/` (GitHub Pages), gzip, unpacked in the browser, no persistent model cache (HTTP cache only).
- Mic: `getUserMedia` raw (no echoCancellation/noiseSuppression/autoGain) at the device rate; AudioWorklet resamples to 16 kHz (3-tap average + linear interpolation) in 40 ms pieces; fallback to browser-processed mic after 2 s of digital silence.
- LID: tinylid at 1/2/5/10/20 s of speech (`LID_AT`), switch + replay on a sure answer; final check at stop; `LID_MOVE = 0.4`.
- Words rendered as clickable spans with `data-t = w.start`; click → `<audio>.currentTime = start`; `.now` highlight on `timeupdate`. Plays to the end of the paragraph's audio (no word-boundary stop).
- Cross-origin isolation via `sw.js` header injection on GitHub Pages.

### 2.4 Talky target architecture (v3)
Keep the engine scripts byte-identical with upstream; all Talky changes live in the app layer:
- **Recording controller** (state machine: idle → requesting → recording ⇄ paused → finalizing → idle) owning the MediaStream, AudioContext, worklet and analyser; all teardown paths funnel through one `release()`.
- **Transcript model**: array of paragraphs × words (engine objects kept intact: text/start/end/join) as the single source of truth; the DOM is an incremental projection (one `<span>` per word, created once, updated in place).
- **Word playback**: per-recording audio (WAV of the exact 16 kHz audio the model heard) + word `start`/`end` → seek, margin, stop at boundary, highlight.
- **Model store**: verified download (magic + size + sha256), Cache Storage with honest eviction reporting, versioned by content hash.
- Optional **final high-accuracy pass** (file API, beam 4) as a transparent user setting, measured against the demo default.

## 3. Desktop / mobile (planned)
- Desktop: Tauri v2 shell + Rust core linking `tinyasr` (same library the wasm is built from) → tray, global shortcuts, local inference, text insertion into the focused app.
- Android: Kotlin app + the same Rust core via JNI; model download/management, local inference, word playback.
