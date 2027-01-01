
# Talky desktop

A native desktop app (Linux, Windows, macOS) built with [Tauri 2](https://tauri.app) on top of the
Rust engine in [`core/talky-core`](../core/talky-core) — the same TinyASR models, the same 16 kHz
pipeline and the same language auto-detection as the web app, running as native code (no browser).

| | |
|---|---|
| Window | a frameless window with its own title bar (minimize, maximize/restore, close to the tray or quit — a setting), a sidebar rail with the five views **Studio, Open audio, Voices, Models, Settings** that folds down to their icons; theme (light / dark / system), interface language and interface font (Vazirmatn, Estedad, Shabnam or the system's) live in Settings; every list and dialog is drawn in the app's own look, never the system's |
| Recording | the orb (start/stop) and a shortcut strip that acts as the shortcuts — **Hold** records while pressed, **Toggle** toggles; a global **toggle** shortcut (default `Ctrl+Alt+R`) and a global **hold-to-record** shortcut (default `Ctrl+Alt+Space`); both can be changed in Settings |
| Live transcript | words appear as you speak, every sentence is re-decoded with full context; click a word to play the recording from that word on |
| Languages | auto-detect (tinylid) or a fixed language; 75 languages in 37 packs, downloaded **only when you ask for it** from the official TinyASR sources and sha256-verified; nothing is downloaded at startup, on a hotkey or when a language is detected — a recording that needs a missing model stops and offers the download |
| Model manager | sizes, stored/verified/damaged state, progress with speed and remaining time, pause/resume (resumed downloads continue from the partial file), cancel, retry; stored files are verified once per app start in the background, never hashed on every UI refresh |
| First run | the same three-step wizard as the website: "Welcome to Talky" with its calligraphy and the interface language → a quick microphone test with a live level → ready (it can be run again from Settings) |
| Updates | a quiet check a little after each start (a setting, on by default) and "Check for updates now" in Settings; a found release shows an **Update** button, the installer downloads with the same progress strip as a model and is then installed silently — Talky restarts on its own, no installer window. On Windows the installer package is signed and verified with the release key; other systems open the release page |
| Flow Bar | while recording, a small floating bar at the bottom of the screen shows the state (listening with a wave that follows the voice, the detected language, writing the text, done with the word count, errors) without taking the keyboard focus. It is a second window of the app itself (`ui/bar.html`, the design of the supplied `flow.py`) — no Python runtime, no extra download; can be switched off in Settings |
| Inserting text | a session started from a shortcut or the tray ends with the transcript typed into the app you were working in (Windows: typed directly; Linux: clipboard + Ctrl+V with the clipboard restored afterwards); "Insert into app" does the same on demand; both can be switched off in Settings |
| Tray | a menu: show, start/stop, the floating bar switch, language, transcribe a file, the recordings folder, check for updates, quit; closing the window keeps Talky in the tray; a second launch brings the running app to the front instead of starting a second copy |
| Files | the **Open audio** view: a WAV chosen in a dialog or dropped on the window is transcribed in the app (other formats: convert to WAV first) |
| Voices | the recordings Talky kept (the folder can be changed in Settings): play, turn into text again, select all, delete, open the folder |
| Settings | appearance (theme, interface language, font), spoken language and accuracy, microphone with a test and the input picker, keeping the recorded audio (off / every recording / only recordings longer than a minimum length, 1 minute by default), a short sound at the start and end of a recording, the shortcuts, start with Windows (optionally hidden in the tray), closing to the tray, the recordings folder, updates |
| Privacy | 100 % on-device. The page cannot use the network (CSP `connect-src 'self' ipc:`); the only network access is the Rust model downloader, and it runs only for a download the user started. No telemetry, no analytics, no other requests (see `docs/engineering/NETWORK_AUDIT.md`) |

## Layout

```
desktop/src-tauri/        the Rust app: recorder (cpal → resampler → session), models (verified store),
                          settings, text insertion (clipboard + key injection), tray, global shortcuts
desktop/ui/               the window: index.html + css/desktop.css + js/app.js (the supplied final design, bound to
                          the real features) on top of shared/* (byte-identical copies of
                          the web app's transcript.js, i18n.js and app.css — run `node desktop/sync.js`)
desktop/models.json       generated from web/js/models.js: packs, official sources, pinned sha256 values
desktop/ui/bar.html,      the Flow Bar: a transparent, always-on-top, never-focused second window of the app
  css/bar.css, js/bar.js  (the design of the supplied flow.py, rebuilt as a page; desktop/design/ keeps the
                          original flow.py and an eframe/egui port of it as references)
desktop/selftest.sh       headless end-to-end test (Xvfb + fake microphone + global shortcut)
tests/desktop/ui_check.py the window against a mocked backend (the title bar, the views, first run, model manager,
                                 downloads, languages, the recording deck, dropped files, updates)
tests/desktop/bar_check.py       the Flow Bar in the running app (appears, Persian texts, position, stays on top,
                                 never focused, hides afterwards; Xvfb + fake microphone)
tests/desktop/windows_check.ps1  on a Windows machine: the installed app starts, shows the bar, types the
                                 transcript into another window, opens no connection (screenshots as evidence)
desktop/build-linux.sh    local Linux build without root (user-space sysroot)
```

## Build

Standard Tauri prerequisites: Rust, the [Tauri 2 system dependencies](https://v2.tauri.app/start/prerequisites/)
(On Linux: `libwebkit2gtk-4.1-dev libgtk-3-dev libayatana-appindicator3-dev librsvg2-dev patchelf libasound2-dev libxdo-dev`).

```bash
# the installers: .deb/.AppImage, .exe (NSIS) — the Flow Bar is a window of the app, nothing else to build
npx -y @tauri-apps/cli@^2 build
# or just the binary:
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
variable is set. `TALKY_TEST_SESSION=1` starts one session six seconds after the app is ready, as a shortcut
would (used by the Windows build test; never active unless set).
`TALKY_TEST_PANIC=1` makes the recorder fail right after the microphone was opened, to check that the busy
state and the microphone are released even then (used by the microphone lifecycle test; never active unless set).

## Known limitations

- Text insertion uses synthetic key presses: X11 on Linux (Wayland is not supported by the input library — use
  the clipboard button instead), `Ctrl+V`/`⌘V` targets whichever window has focus after Talky hides. Copied
  *files* in the clipboard cannot be preserved (text and images are).
- Pause/resume of a recording is not available in the desktop app yet (stop and start a new recording).
- Pausing the music during a recording works on Windows only (Linux and macOS have no common media controls the app could use); the setting is not shown elsewhere.
- Audio input for file transcription is WAV (PCM 16-bit / float) only.
- The tray icon needs a StatusNotifier host (most desktop environments have one).
- Builds are not code-signed; Windows SmartScreen / macOS Gatekeeper will show a warning on first launch.

## 1.1: the library, the text tools and the long sessions

- **Texts** (sidebar): the Studio's Save writes the transcript into the texts folder without a dialog; the
  view lists the TXT files and the SRT subtitles with search, star, label, open, load into the Studio, delete.
  The folder is chosen in Settings → Texts folder.
- **Voices**: search over names, labels and the remembered transcripts; stars and labels.
- **Subtitles** (sidebar): choose or drop a video (MP4, MOV, MKV, WebM); its speech becomes cues shown on the
  video as it plays; Save SRT, or the "VTT subtitles" button, writes the file into the texts folder. The player is the app's own (the video
  has no native controls): play/pause, a seek bar with the buffered part, time, volume and mute, speed
  (0.5× to 2×), a mini player and fullscreen — asked on the wrapper that holds the video and the subtitles,
  so they show in fullscreen too, just above the controls. The controls hide while the video plays and come
  back with the pointer. Keys while the player has the focus: Space, ←/→ (5 s), ↑/↓ (volume), M, F.
  On the other views the same video keeps playing in a mini player pinned to the corner away from the
  sidebar (its button puts it back; closing it pauses the video). A right click on a cue, its "…" button,
  F2 or a double click opens what can be done to it: edit its text and times inline (Ctrl+Enter saves),
  delete (with Undo), merge with the next or previous cue, play from here; a single click still plays
  from the cue. The edits show in the list, on the video and in the saved SRT.
- **Files anywhere**: a file dropped on the window (or chosen in Open audio) is asked what should happen:
  transcribe to text, add to Voices, make subtitles (video). MP3, M4A/AAC, OGG/Opus, FLAC, WAV, MP4, MOV,
  MKV and WebM are decoded on the device (`tests/fixtures/` holds one of each for the Rust test).
- **Settings** in twelve cards: the minimum length of a kept recording (minutes or seconds, default one
  minute), automatic deletion of old recordings, the texts folder, the third insertion mode *live typing*
  (the words are typed into the active application while you speak), voice commands with custom phrases
  (`newline`, `comma`, `period`, `clear`, `next`; phrases separated by `|`), silence skipping, time marks,
  live captions (a small always-on-top window), high contrast, interface size, the PIN lock and the usage
  statistics of the last seven days.
- The engine leaves a core to the window (the beam-4 final pass no longer makes the page unusable).
- `TALKY_TEST_DROP=<file>;<file>` makes the app handle the named files as if they were dropped (tests).

## 1.1.2: how the text reaches your apps
- **Insertion methods**: *Copy to clipboard* (the text is put on the clipboard and pasted into the active app; the previous clipboard content is restored), *Type directly*, *Character by character* (for apps that drop fast input) and *Live typing* (the text is typed while you speak). The **smart switch** (on by default) tries the other methods when the chosen one fails and says so.
- *Live typing* keeps the text of your application equal to the transcript the window shows: when the transcript changes behind what was typed — a correction of the last words, a command, the beam-4 final pass — only the part that differs is erased with Backspace and typed again, so nothing wrong stays behind and line breaks are the Enter key. A recording started from the window (or the shortcut pressed while the window is active) hides the window first, so the keys reach your application instead of Talky itself; the Flow Bar shows the recording. Live typing is not available for the Hold button.
- **Pause music while recording** (Windows, off by default): every player that is playing — through Windows' media controls, the same information the volume flyout uses — is paused when a recording starts and plays again when the recording ends. Nothing is touched when nothing is playing, and a player that was already paused stays paused.
- **Save as…** for a transcript: TXT, Markdown, Word (DOCX), JSON with every word's time, SRT, VTT, or a copy with time stamps.
- Sentences of languages with letter case start with a capital while you speak; Voices and Texts can be filtered by language.
- On Windows the paste key is sent as the virtual-key code of V, so it works with any keyboard layout (with a Persian layout the old code was an error).
- **Voice commands** ("new line", "comma", "period", "question mark", "exclamation mark", "colon", "clear", "next"; Persian and Russian equivalents) count only where they can be commands: not at the start of the text, not after "the"/"say"/a number, not in "three dots" or "the period of". Every phrase can be changed, and you can add **your own spoken phrases** (spoken → written).
- **Numbers** as recognised, as digits or as words (Persian, English, Russian; `numbers.rs`).
- **Fonts by language**: the interface font follows the interface language (Persian: Vazirmatn, Estedad, Shabnam; English: Inter; Russian: the system font) and each transcript paragraph uses the font of its own language.
- In Settings, the updates button becomes *Update now* when a release is found, shows the download and (on Windows) installs and restarts.
- The release also carries a universal macOS disk image (`downloads.json` lists every installer for the download page).

