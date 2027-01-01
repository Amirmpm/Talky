# Talky — Offline & Network Audit (desktop app, with the web app summary)

Scope: the desktop app (Tauri shell, Rust backend, the Flow Bar window) at commit `361c5ce` and later, plus the web app's request list. Question: does anything talk to the network other than a model download the user starts?

## 1. Method

1. **Code and dependency audit** — every network-capable dependency in `desktop/src-tauri/Cargo.lock` and every call site; the window's Content Security Policy and its code; the Python sidecar's imports and what the bundled build contains.
2. **Runtime audit on Linux** (`scripts/net_audit.py` in the engineering workspace) — the kernel's socket tables (`/proc/net/tcp*`, `/proc/net/udp*`) are sampled every 50 ms and matched to the app's whole process tree (`talky`, `talky-flowbar`, the WebKitGTK processes) through `/proc/*/fd`. Phases: startup, 30 s idle, a recording through the global shortcut with the fake microphone, its transcription, 10 s afterwards; then a model download started from the window. The sandbox has no `strace`, so a connection shorter than 50 ms could in principle escape the sampling; this is why the code audit is the primary evidence and the runtime audit the confirmation.
3. **Runtime audit on Windows** — a step in the Windows installer job (`.github/workflows/desktop.yml`, run by hand or for a release) starts the built `talky.exe` with the models installed and watches `Get-NetTCPConnection` / `Get-NetUDPEndpoint` of its process tree during startup and 10 s of idle use; the job fails if any socket appears. The result is written to the job summary.

## 2. Code audit

| Layer | Network-capable code | Finding |
|---|---|---|
| Rust backend | `ureq` 2 (TLS via `rustls`, `native-certs`) is the HTTP client of the model downloader. It is called in exactly one function, `models::download`, which is reached only from `downloader::ensure_pack` ← `downloader::start` ← the `download_model` command, i.e. a click on **Download** / **Resume** / **Retry** in the window. | `reqwest`/`hyper` are compiled for the desktop since the updater was added (`tauri-plugin-updater` → `reqwest`; see the Updater row). |
| Window | `connect-src 'self' ipc: http://ipc.localhost` (full CSP in `tauri.conf.json`): the page cannot fetch any external URL; its assets are bundled into the app (`frontendDist`), so no script, style or font is loaded from the network. No `fetch`, `XMLHttpRequest`, `WebSocket` or `sendBeacon` in `desktop/ui`. | No network path from the window. |
| Flow Bar | a second window of the app (`ui/bar.html`, `css/bar.css`, `js/bar.js`; no separate process since the Python/Qt bundle was replaced): the page only listens to the app's own `talky-bar` events, has no `fetch`/`XMLHttpRequest` and runs under the same CSP (`connect-src 'self' ipc:`); its capability grants nothing but listening. | No network path from the bar. |
| Updater | `tauri-plugin-updater` 2 (its HTTP client is `reqwest` with `rustls`), called only from `update.rs` (section 5): the check of the latest release's manifest and, on Windows, the download of the signed installer package. | The second network path, to GitHub only; section 5. |
| Everything else | No analytics or telemetry SDK, no crash reporter, no advertising or attribution identifiers. The complete dependency list is Tauri 2, `tauri-plugin-global-shortcut`, `tauri-plugin-dialog`, `tauri-plugin-updater`, `tauri-plugin-single-instance`, `serde`, `serde_json`, `talky-core`, `tinyasr`, `cpal`, `enigo`, `arboard`, `dirs`, `sha2`, `flate2`, `ureq`, `reqwest`. | Only the model downloader and the updater can open a connection. |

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

**Windows (the installer job of the desktop workflow, GitHub's `windows-latest` runner).** The installed app is started and its whole process tree (`talky.exe` and the WebView2 runtime's processes) is watched the same way; listening sockets, loopback connections (the WebView's own `http://tauri.localhost` transport) and the WebView's bound UDP endpoint are local and listed only. Findings:

- `talky.exe` opens no internet socket during startup and idle; while recording with the fake microphone and typing the transcript into another window; and during the update check (apart from GitHub, section 5).
- The WebView2 runtime (a Microsoft component, `msedgewebview2.exe`) used to open one connection to a Microsoft address of its own at startup (150.171.22.17:443, observed in run 53068553958). Every window is now created with browser arguments that turn the WebView's own background services off (`--disable-background-networking --disable-component-update --disable-sync --no-first-run --no-default-browser-check`, besides Tauri's defaults); since then no connection of the runtime was observed (runs 53071283972, 53073716431, 53076205551, 53078553004).

**Conclusion.** With the models installed, the desktop app opens no network connection while it starts, while idle, while recording or while transcribing, except for the update check of section 5 (about 15 s after the start, once a day, to GitHub only, off with a setting); the other network activity is the download the user starts, to the two official model sources. The Windows confirmation comes from the CI step described above and is reported in the engineering report with its actual result.

## 5. The update check (added with the updater)

- **When:** by hand (Settings → "Check now", or the tray menu's "Check for updates…"), and automatically once a day — 15 s after the start, when the last check is more than 20 h old — while the setting "Check for updates automatically" is on (the default; the automatic check is silent when it fails).
- **What is sent:** one `GET https://github.com/Amirmpm/Talky/releases/latest/download/latest.json` (GitHub answers with a redirect to `objects.githubusercontent.com`), the headers of the HTTP client only (no identifier, no audio, no transcript, no settings).
- **Windows:** when the manifest names a newer version, the signed installer package (`Talky_<version>_x64-setup.nsis.zip`, in the same release) is downloaded; its signature is verified against the public key in `tauri.conf.json` before anything is installed — a package that does not match is discarded. The installation starts only when the user chooses "Restart to update" in the window (a passive NSIS install that then starts the new version). The private key exists only as a secret of the release workflow.
- **Linux:** packages belong to the system's package manager; the app compares the manifest's version with its own and the window offers to open the release page in the browser. Nothing is downloaded by the app.
- **Checked by the Windows installer job:** after the startup audit above, the job waits for the automatic check and requires that every connection the app opened on its own went to an address of `github.com`, `api.github.com` or `objects.githubusercontent.com`.

## 4. Web app (summary)

The web app makes exactly three kinds of requests — its own files from the host it is served from, the model files from the same origin or the two official TinyASR sources, and (only if the user enters a URL in Models → Settings) that custom model source. Models are downloaded on request (first-run wizard, model manager) — never at page load, on record or on language detection; `navigator.storage.persist()` keeps them. The full list is in `SECURITY_AUDIT.md` §1; the live host sends a strict `Permissions-Policy` and a CSP.

## 5. Limits of this audit

- The Linux runtime audit runs on the sandbox's Xvfb session with the fake microphone; a real desktop session adds the audio server and possibly a network time sync, neither of which is owned by the app's processes.
- Sampling cannot prove the absence of a connection shorter than 50 ms; the code audit covers that case (there is no second HTTP client to make one).
- The Windows runtime audit checks startup and idle use; the recording path was exercised on Linux only (it contains no network code).
