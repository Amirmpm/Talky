# Talky desktop

A native desktop app (Linux, Windows, macOS) built with [Tauri 2](https://tauri.app) on top of the
Rust engine in [`core/talky-core`](../core/talky-core) — the same TinyASR models, the same 16 kHz
pipeline and the same language auto-detection as the web app, running as native code (no browser).

| | |
|---|---|
| Recording | start/stop button, a global **toggle** shortcut (default `Ctrl+Alt+R`) and a global **hold-to-record** shortcut (default `Ctrl+Alt+Space`); both can be changed in Settings |
| Live transcript | words appear as you speak, every sentence is re-decoded with full context; click a word to hear that moment |
| Languages | auto-detect (tinylid) or a fixed language; 75 languages in 37 packs, downloaded **only when you ask for it** from the official TinyASR sources and sha256-verified; nothing is downloaded at startup, on a hotkey or when a language is detected — a recording that needs a missing model stops and offers the download |
| Model manager | sizes, stored/verified/damaged state, progress with speed and remaining time, pause/resume (resumed downloads continue from the partial file), cancel, retry; stored files are verified once per app start in the background, never hashed on every UI refresh |
| First run | "Hello" → interface language (Persian, English, Russian — the whole window changes at once) → the essentials and the model download → a clear "Ready" state |
| Flow Bar | while recording, a small floating bar at the bottom of the screen shows the state (listening with a wave that follows the voice, the detected language, writing the text, done with the word count, errors) without taking the keyboard focus; a separate Python/Qt process (`desktop/flowbar`) bundled with the app — users do not need Python; can be switched off in Settings |
| Inserting text | "Insert into app" hides the window, puts the transcript on the clipboard, sends Ctrl+V (⌘V) to the previously focused app and restores the clipboard; or types the text directly |
| Tray | start/stop, show, insert, quit; closing the window keeps Talky in the tray |
| Files | WAV files transcribed in the app (other formats: convert to WAV first) |
| Privacy | 100 % on-device. The page cannot use the network (CSP `connect-src 'self' ipc:`); the only network access is the Rust model downloader, and it runs only for a download the user started. No telemetry, no analytics, no other requests (see `docs/engineering/NETWORK_AUDIT.md`) |

## Layout

```
desktop/src-tauri/        the Rust app: recorder (cpal → resampler → session), models (verified store),
                          settings, text insertion (clipboard + key injection), tray, global shortcuts
desktop/ui/               the window: index.html + js/app.js on top of shared/* (byte-identical copies of
                          the web app's transcript.js, i18n.js and app.css — run `node desktop/sync.js`)
desktop/models.json       generated from js/models.js: packs, official sources, pinned sha256 values
desktop/flowbar/          the Flow Bar: the Python/Qt recording bar (flowbar/flow.py, used unchanged), its
                          stdin/stdout bridge (flowbar/__main__.py) and the PyInstaller build scripts
desktop/selftest.sh       headless end-to-end test (Xvfb + fake microphone + global shortcut)
tests/desktop/ui_check.py the window against a mocked backend (first run, model manager, downloads, languages)
tests/desktop/flowbar_check.py  the Flow Bar driven over stdin (states, level, hide, quit, no orphan)
desktop/build-linux.sh    local Linux build without root (user-space sysroot)
```

## Build

Standard Tauri prerequisites: Rust, the [Tauri 2 system dependencies](https://v2.tauri.app/start/prerequisites/)
(On Linux: `libwebkit2gtk-4.1-dev libgtk-3-dev libayatana-appindicator3-dev librsvg2-dev patchelf libasound2-dev libxdo-dev`).

```bash
# the Flow Bar first (Python 3.11+ with venv): bundles the Python runtime and PySide6
bash desktop/flowbar/build_linux.sh          # Windows: powershell -ExecutionPolicy Bypass -File desktop/flowbar/build_windows.ps1
# then the installers with the bar bundled: .deb/.AppImage, .exe (NSIS);
# desktop/src-tauri/tauri.flowbar.conf.json is merged over tauri.conf.json and only adds the bundle resources
npx -y @tauri-apps/cli@^2 build --config desktop/src-tauri/tauri.flowbar.conf.json
# or just the binary (runs without the bar; set TALKY_FLOWBAR=<program> to use one):
cargo build --release --manifest-path desktop/src-tauri/Cargo.toml
```

Without root on Debian/Ubuntu, `bash desktop/tauri_sysroot.sh` builds a user-space sysroot of
the Linux libraries and `bash desktop/build-linux.sh --release` builds against it.

The engine dependency is pinned to the same upstream revision as the WebAssembly build:
`tinyasr = { git = "https://github.com/dkaraush/tinyasr", rev = "c2e03f2" }` (see `Cargo.lock`).

## Test hook

`TALKY_FAKE_MIC=<file.wav>` replaces the microphone with a WAV file fed at the microphone's pace, so the complete
pipeline (capture → resampling → recognition → events → window) can be exercised on machines without audio
hardware. `desktop/selftest.sh` uses it together with Xvfb and xdotool to start and stop a recording through the
global toggle shortcut and checks the transcript. The hook reads a file only; it is never active unless the
variable is set. `TALKY_FLOWBAR=<program>` points the app at a Flow Bar program of your choice (a development
checkout, for example); without it the bundled one next to the app is used.
`TALKY_TEST_PANIC=1` makes the recorder fail right after the microphone was opened, to check that the busy
state and the microphone are released even then (used by the microphone lifecycle test; never active unless set).

## Known limitations

- Text insertion uses synthetic key presses: X11 on Linux (Wayland is not supported by the input library — use
  the clipboard button instead), `Ctrl+V`/`⌘V` targets whichever window has focus after Talky hides. Copied
  *files* in the clipboard cannot be preserved (text and images are).
- Pause/resume of a recording is not available in the desktop app yet (stop and start a new recording).
- Audio input for file transcription is WAV (PCM 16-bit / float) only.
- The tray icon needs a StatusNotifier host (most desktop environments have one).
- Builds are not code-signed; Windows SmartScreen / macOS Gatekeeper will show a warning on first launch.
