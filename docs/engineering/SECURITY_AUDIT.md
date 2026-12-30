# Talky — Privacy & Security Audit (v3)

Scope: the web app at commit `12c1275` + the hardening commit that adds this document. Method: code review of every outbound request, storage write, permission use and clipboard access in `js/*.js`, `sw.js`, `index.html`; header verification on production; test evidence from `tests/web/`.

## 1. Network activity — everything the app can send

| Request | When | Destination | Data sent |
|---|---|---|---|
| App shell (`index.html`, `js/*`, `css/*`, `wasm/*`, `fonts/*`, `assets/*`) | page load | same origin (Cloudflare Pages) | none (plain GETs) |
| Model / auxiliary files (`*.tzf.gz`, `tinylid.bin.gz`, `silero_vad.onnx.gz`, `tinypar.tpar.gz`) | first use of a language | same origin `models/` (empty on this host → detected and skipped), then `https://huggingface.co/TelegramMessenger/TinyASR/resolve/main/models/`, then `https://dkaraush.github.io/tinyasr/models/` | none (plain GETs, optional `Range` header for resume) |
| Custom model source | only if the user enters a URL in Models → Settings | that URL | none |
| Service worker | all fetches of the page | wraps the above requests only; adds COOP/COEP headers to responses; caches same-origin shell files | — |

There is **no telemetry, no analytics, no error reporting, no remote configuration**. Audio, transcripts, notes and recordings are never uploaded: the only code paths that read audio run in the WebAssembly workers in the browser. The app has **zero third-party JavaScript dependencies** (no npm packages, no CDN scripts, no fonts from Google Fonts — fonts are self-hosted). The only third-party binaries are the TinyASR WebAssembly files, which are byte-identical to the upstream repository (sha256-verified, see EXECUTION_LOG §4).

## 2. Permissions

| Permission | Used for | Requested when |
|---|---|---|
| Microphone | live transcription | only when the user presses Start Recording, **after** the language model is loaded (a failed model download never opens the microphone) |
| Persistent storage (`navigator.storage.persist()`) | keep downloaded models | after a model download; the result is shown honestly in Models → storage |
| Clipboard write | Copy button | only on click |

`Permissions-Policy: microphone=(self), camera=(), geolocation=(), payment=(), usb=()` is sent by the host so no embedded context can request them. The microphone is released on every exit path (`recorder.js` `release()`): stop button, pause-toggle stop, unexpected track end, device change, stall watchdog, page hide. Test: `tests/web/t_mic.py` asserts 0 live tracks and all AudioContexts closed after stop, after three quick cycles and after an unexpected end.

## 3. Local storage

| Store | Content | Lifetime |
|---|---|---|
| Cache Storage `talky-models-v3` | decompressed, verified model files (sha256 recorded in `talky.models.meta.v3`) and `.part` files of interrupted downloads | until the user removes a model or clears downloads; the browser may evict under storage pressure (the UI shows whether storage is persistent) |
| Cache Storage `talky-v3` (service worker) | the app shell for offline use | replaced on each deploy |
| localStorage | settings (`talky.set.*`), UI language, last detected language, notes (text + word timelines), model metadata | until cleared by the user / browser |
| IndexedDB `talky-audio` | WAV blobs of recordings, one per recording (max 24, oldest removed first), only while "Keep recorded audio" is on (default on; can be turned off in Settings) | until the note is deleted or the limit is reached |

Everything stays on the device. "Clear downloads" removes all cached models; deleting a note removes its audio.

## 4. Clipboard

Write-only (`navigator.clipboard.writeText`) on Copy/Share-click; a `document.execCommand("copy")` fallback for older browsers. The clipboard is never read.

## 5. Content handling

Transcript words, note titles, language names and error messages are inserted with `textContent` or escaped (`esc()`) before any `innerHTML`; the only templates that use `innerHTML` (`renderLibrary`, `renderComboList`, `renderManager`, shortcuts) interpolate escaped strings or static manifest data. Model downloads are validated before being cached (content-type, minimum size, magic bytes `TZF1–7`/`TLID`/`TPAR`/ONNX) and sha256-pinned for the files whose hashes were verified; a Cloudflare Pages quirk (missing files answered with `index.html` + 200) is detected and rejected (`tests/web/t_models.py`). Imported model files (user-chosen `.tzf`) go through the same validation.

## 6. Transport and headers (production, verified 2026-12-31)

`https://` only; HSTS is handled by Cloudflare Pages. Headers sent by `_headers`:

- `Cross-Origin-Opener-Policy: same-origin`, `Cross-Origin-Embedder-Policy: require-corp`, `Cross-Origin-Resource-Policy: cross-origin` — required for multi-threaded WebAssembly; also isolates the page from other origins.
- `Content-Security-Policy: default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; media-src 'self' blob:; connect-src 'self' https:; worker-src 'self' blob:; child-src 'self' blob:; frame-ancestors 'none'; base-uri 'self'; form-action 'none'; object-src 'none'` — scripts only from the app's own origin, no framing, no inline script execution (`'wasm-unsafe-eval'` is required to compile the WebAssembly engine; `'unsafe-inline'` is only needed for style attributes such as progress-bar widths). `connect-src https:` is intentionally permissive because the model source is user-configurable.
- `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy` (above).

Known limitation: when the host cannot send these headers, `sw.js` adds COOP/COEP to responses (upstream's approach); the CSP is then not applied.

## 7. Build and deployment pipeline

- No build step: the repository content is served by Cloudflare Pages' GitHub integration; every deployment is a Git commit on `main`, and the deployed build is identified by `<meta name="talky-build">` in `index.html` (verified after each deployment by fetching the live page).
- GitHub Actions: only CI workflows defined in `.github/workflows/` (model-hash parity, dataset relay, native core builds). Secrets: none stored in the repository; the deployment token used during this mission was a personal token stored only outside the repository and should be revoked by the owner after the mission.
- Dependencies: none for the web app. The desktop/Android core depends on the `tinyasr` crate pinned to the same git revision as the WebAssembly build (`rev = c2e03f2`).

## 8. Residual risks / notes

- Model downloads fall back to HuggingFace/GitHub Pages over HTTPS; integrity relies on HTTPS plus the magic/size checks and, for pinned files, sha256. Unpinned packs (not yet hashed) are magic+size checked only.
- A compromised model host could serve a different valid model; for pinned files this is detected (sha256 mismatch → explicit user confirmation required).
- Recordings kept in IndexedDB are plain WAV on the device; users can disable keeping audio or delete notes.
- The app cannot control the browser's own telemetry or the operating system's microphone indicator.

## 9. Desktop app (Tauri 2)

- The window loads local files only; its CSP is `default-src 'self'; script-src 'self'; connect-src 'self' ipc: http://ipc.localhost; object-src 'none'; frame-ancestors 'none'` — the page cannot make network requests. The only network code is the Rust model downloader (HTTPS, official sources, magic + sha256 validation before a file is stored; see `desktop/src-tauri/src/models.rs`).
- Capabilities (`desktop/src-tauri/capabilities/default.json`) grant the window the Tauri core (events, window state) and the open/save dialogs only — no filesystem, HTTP or shell plugin is installed.
- Files the page can read through commands: recordings under the app data directory (`read_wav` refuses any other path); `save_text` writes only to a path returned by the native save dialog. Settings are stored in the OS config directory as plain JSON.
- Microphone: opened by the Rust process for the duration of a recording only (cpal stream dropped on stop before anything else). Recordings (16 kHz WAV) stay on the device; disable "Keep the recording" to not write them.
- Text insertion uses the clipboard (saved and restored: text and images) and synthetic key events; nothing is sent anywhere.
- `TALKY_FAKE_MIC` is an opt-in test hook that reads a local WAV file instead of the microphone.

