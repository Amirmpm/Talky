# Talky — Offline & Network Audit (desktop app, with the web app summary)

Scope: the desktop app (Tauri shell, Rust backend, the Flow Bar window) at commit `361c5ce` and later, plus the web app's request list. Question: does anything talk to the network other than a model download the user starts?

## 1. Method

1. **Code and dependency audit** — every network-capable dependency in `desktop/src-tauri/Cargo.lock` and every call site; the window's Content Security Policy and its code; the Python sidecar's imports and what the bundled build contains.
2. **Runtime audit on Linux** (`scripts/net_audit.py` in the engineering workspace) — the kernel's socket tables (`/proc/net/tcp*`, `/proc/net/udp*`) are sampled every 50 ms and matched to the app's whole process tree (`talky`, `talky-flowbar`, the WebKitGTK processes) through `/proc/*/fd`. Phases: startup, 30 s idle, a recording through the global shortcut with the fake microphone, its transcription, 10 s afterwards; then a model download started from the window. The sandbox has no `strace`, so a connection shorter than 50 ms could in principle escape the sampling; this is why the code audit is the primary evidence and the runtime audit the confirmation.
3. **Runtime audit on Windows** — a step in the Windows installer job (`.github/workflows/desktop.yml`, run by hand or for a release) starts the built `talky.exe` with the models installed and watches `Get-NetTCPConnection` / `Get-NetUDPEndpoint` of its process tree during startup and 10 s of idle use; the job fails if any socket appears. The result is written to the job summary.

## 2. Code audit

| Layer | Network-capable code | Finding |
|---|---|---|
| Rust backend | `ureq` 2 (TLS via `rustls`, `native-certs`) is the only HTTP client compiled on Linux and Windows. It is called in exactly one function, `models::download`, which is reached only from `downloader::ensure_pack` ← `downloader::start` ← the `download_model` command, i.e. a click on **Download** / **Resume** / **Retry** in the window. | The `reqwest`/`hyper` entries in `Cargo.lock` belong to Tauri's Android/iOS targets (`cfg(any(target_os = "android", all(target_vendor = "apple", not(target_os = "macos"))))`) and are not compiled for desktop; `cargo tree -i reqwest` prints nothing for the Linux target. |
| Window | `connect-src 'self' ipc: http://ipc.localhost` (full CSP in `tauri.conf.json`): the page cannot fetch any external URL; its assets are bundled into the app (`frontendDist`), so no script, style or font is loaded from the network. No `fetch`, `XMLHttpRequest`, `WebSocket` or `sendBeacon` in `desktop/ui`. | No network path from the window. |
| Flow Bar | a second window of the app (`ui/bar.html`, `css/bar.css`, `js/bar.js`; no separate process since the Python/Qt bundle was replaced): the page only listens to the app's own `talky-bar` events, has no `fetch`/`XMLHttpRequest` and runs under the same CSP (`connect-src 'self' ipc:`); its capability grants nothing but listening. | No network path from the bar. |
| Everything else | No updater, no analytics or telemetry SDK, no crash reporter, no advertising or attribution identifiers. The complete dependency list is Tauri 2, `tauri-plugin-global-shortcut`, `tauri-plugin-dialog`, `serde`, `serde_json`, `talky-core`, `tinyasr`, `cpal`, `enigo`, `arboard`, `dirs`, `sha2`, `flate2`, `ureq`. | Only the model downloader can open a connection. |

**Model downloads are never automatic.** A recording, a transcription or the engine that needs a file which is not installed stops with a `need-model` message and the window offers the download (`recorder::require_pack`, `state::engine_of`); during a recording, a language whose model is missing is reported (`noinstall`) and the recording stays on its language instead of downloading. Test: with an empty models directory, pressing the global shortcut logs `recording 1 could not start: … is not installed` and the directory stays empty (Linux, headless).

**What a download sends:** a plain `GET` of `https://huggingface.co/TelegramMessenger/TinyASR/resolve/main/models/<file>.gz`, falling back to `https://dkaraush.github.io/tinyasr/models/<file>.gz`; headers are `User-Agent: talky-desktop/3.0` and, when a partial file exists, `Range: bytes=N-`. No identifier, no audio, no transcript, no settings.

## 3. Runtime findings (Linux, this sandbox)

| Phase | Internet sockets owned by the process tree |
|---|---|
| startup (tray, shortcuts, window, Flow Bar start) | 0 |
| 30 s idle | 0 |
| recording through the global shortcut (fake microphone) + live recognition | 0 |
| transcription after the stop, 10 s afterwards | 0 |
| model download started from the window (Persian pack, 35.8 MB) | 2 TCP connections to port 443, owned by `talky`: `18.65.14.100` = `huggingface.co` and `47.130.32.119` = `us.aws.cdn.hf.co` (the file CDN Hugging Face redirects to; both addresses verified against the hosts' DNS records). GitHub Pages was not needed in this run (the first source succeeded); none of the window's or the bar's processes opened a socket |
| after the download | 0 |

Unix-domain sockets (X11, D-Bus, the audio server) are local inter-process communication and are not counted as network use.

**Conclusion.** With the models installed, the desktop app opens no network connection at startup, while idle, while recording or while transcribing; the only network activity is the download the user starts, to the two official model sources. The Windows confirmation comes from the CI step described above and is reported in the engineering report with its actual result.

## 4. Web app (summary)

The web app makes exactly three kinds of requests — its own files from the host it is served from, the model files from the same origin or the two official TinyASR sources, and (only if the user enters a URL in Models → Settings) that custom model source. Models are downloaded on request (first-run wizard, model manager) — never at page load, on record or on language detection; `navigator.storage.persist()` keeps them. The full list is in `SECURITY_AUDIT.md` §1; the live host sends a strict `Permissions-Policy` and a CSP.

## 5. Limits of this audit

- The Linux runtime audit runs on the sandbox's Xvfb session with the fake microphone; a real desktop session adds the audio server and possibly a network time sync, neither of which is owned by the app's processes.
- Sampling cannot prove the absence of a connection shorter than 50 ms; the code audit covers that case (there is no second HTTP client to make one).
- The Windows runtime audit checks startup and idle use; the recording path was exercised on Linux only (it contains no network code).
