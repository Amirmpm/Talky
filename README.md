<p align="center">
  <img src="assets/icon-192.png" alt="Talky app icon" width="96" height="96">
</p>
<h1 align="center">Talky</h1>
<p align="center"><b>Private speech-to-text that runs entirely on your device.</b><br>In your browser, or as a desktop app for Windows, Linux and macOS.</p>
<p align="center">
  <a href="https://github.com/Amirmpm/Talky/releases"><img src="https://img.shields.io/github/v/release/Amirmpm/Talky?include_prereleases&label=release" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/Amirmpm/Talky" alt="License: Apache-2.0"></a>
  <a href="https://github.com/Amirmpm/Talky/actions/workflows/ci-web.yml"><img src="https://github.com/Amirmpm/Talky/actions/workflows/ci-web.yml/badge.svg" alt="Web CI status"></a>
  <a href="https://talky.kanar.ir/"><img src="https://img.shields.io/badge/live-talky.kanar.ir-2ea44f" alt="Live web app"></a>
</p>
<p align="center">
  <a href="https://talky.kanar.ir/"><b>Try the web app</b></a> — no install, no account
  &nbsp;·&nbsp;
  <a href="https://github.com/Amirmpm/Talky/releases"><b>Download the desktop app</b></a>
</p>

**Talky** turns speech into text on your own device. It is built on the open-source [TinyASR](https://github.com/dkaraush/tinyasr) engine and runs it in two ways: as WebAssembly inside your browser, or as native code inside a desktop app. Your voice and your transcript never leave your computer: there is no account, no upload, no analytics, and after a one-time model download Talky works without internet.

Talky is made with Persian speakers in mind first — a dedicated Persian model and an interface in Persian, English or Russian — and it recognises speech in more than 70 languages and scripts.

![Talky demo: press Record, words appear live while you speak, press Stop, then click a word to hear that moment](docs/assets/talky-demo.gif)

## Contents

- [Why Talky](#why-talky)
- [What you can do](#what-you-can-do)
- [Web app or desktop app](#web-app-or-desktop-app)
- [Screenshots](#screenshots)
- [Quick start](#quick-start)
- [Supported languages](#supported-languages)
- [How it works](#how-it-works)
- [Privacy and security](#privacy-and-security)
- [How Talky compares](#how-talky-compares)
- [Measured accuracy](#measured-accuracy)
- [FAQ](#faq)
- [Known limitations](#known-limitations)
- [Roadmap](#roadmap)
- [Contributing](#contributing)
- [Development](#development)
- [Credits and license](#credits-and-license)

## Why Talky

Most dictation tools record your voice on someone else's server. That is fine for a shopping list, less so for a medical note, a legal memo, a private message or anything said in a place with no network.

Talky takes the other route: a compact, open-source speech model runs on your hardware, and nothing is sent anywhere.

| | |
|---|---|
| **Private by design** | Audio is recognised on your device and is never uploaded. No account, no cookies, no telemetry, no third-party scripts. |
| **Works offline** | Each language model is downloaded once and kept on your device. After that, Talky runs with the network turned off. |
| **Open-source engine** | Talky uses the TinyASR models and WebAssembly engine from [dkaraush/tinyasr](https://github.com/dkaraush/tinyasr), unmodified and verified by hash. Talky itself is Apache-2.0. |
| **Small downloads** | A language pack is about 30–38 MB. You download only the languages you use. |
| **Persian first** | A dedicated Persian model that keeps Persian text conventions, in an interface that speaks Persian, English or Russian. |
| **Live and final text** | Words appear as you speak; every sentence is re-decoded with its full context, so the committed text is more accurate than the live one. |

## What you can do

- **Live transcription** — start recording and read the text as it appears; pause and resume whenever you want.
- **Automatic language detection or a fixed language** — let Talky detect the language from the first seconds of speech, or pick a language yourself.
- **Word-level playback** — click any word in the transcript to hear the recording from that word on, with the playing word highlighted.
- **Files** — drop an audio or video file on the page (web) or open one in the desktop app and get its transcript.
- **A library that stays with you** — recordings and texts are kept on your device: edit them, search them, copy, share and export them as TXT, SRT, VTT or JSON, and back them up to a file (web).
- **A model manager** — see what is stored, download a language when you need it, remove it later, import a `.tzf` model file, and (on the web) choose where models come from.
- **Themes and languages** — light, dark or system theme; Persian, English or Russian interface; a phone layout and an installable web app (PWA).
- **On the desktop** — a system tray, global push-to-talk and start/stop shortcuts, a floating bar while you record, text inserted straight into the app you are working in, and in-app updates.

## Web app or desktop app

Both run the same TinyASR engine and give the same kind of transcript. Choose the one that fits the way you work.

| | **Web app** — [talky.kanar.ir](https://talky.kanar.ir/) | **Desktop app** — [Releases](https://github.com/Amirmpm/Talky/releases) |
|---|---|---|
| Runs on | Any modern browser (desktop and phone) | Windows, Linux and macOS |
| Install | Nothing to install; optionally install it as an app (PWA) | Installer from the Releases page |
| Engine | TinyASR WebAssembly, in a worker of the page | TinyASR as native code, through a Rust core shared with the web app |
| Start recording | The record button or a keyboard shortcut | Global shortcuts from any app: hold **Ctrl+Alt+Space** to record, **Ctrl+Alt+R** to start/stop (both can be changed) |
| While you record | Live transcript in the page | Live transcript in the window and a small floating bar at the bottom of the screen that never takes the keyboard focus |
| Getting the text out | Copy, share, export TXT / SRT / VTT / JSON | Copy, or insert the text into the app you were working in; save texts to a folder |
| Files | Audio or video files dropped on the page, decoded in the browser | Audio files and the sound track of video files, decoded offline |
| Library | Notes with text and (optionally) audio, backup and restore | Voices (kept recordings) and Texts (saved transcripts), in folders you choose |
| Models | Kept by the browser for the site | Kept in the app's data folder, verified with SHA-256 |
| Works offline | Yes, after the one-time model download | Yes, after the one-time model download |
| Updates | You always open the current version; a page that is already open offers a one-click refresh that keeps your models | Checks for a new release once a day (can be turned off); installs it on Windows, opens the release page on Linux and macOS |
| Network use | The app's own files and the one-time model downloads | Only the model downloads you start and the update check |

The desktop column describes the current `main` branch. The newest desktop items (Texts, Subtitles, more file formats, voice commands, live captions, the PIN lock) are part of desktop 1.1 and listed in the [Roadmap](#roadmap).

## Screenshots

### On the web

| First run: choose your language | Ready to record |
|---|---|
| ![Talky's welcome wizard: pick Persian, English or Russian, then test the microphone](docs/assets/web/wizard-en.png) | ![The Studio view of the Talky web app, empty, with the record button and a transcript area](docs/assets/web/studio-empty-fa.png) |

| Live transcription while you speak | Finished transcript with word-level playback |
|---|---|
| ![Recording in progress in Persian: the stop button, the level indicator and words appearing live](docs/assets/web/studio-live-fa.png) | ![A finished transcript; a word is highlighted while the recording plays from it](docs/assets/web/studio-word-playback-fa.png) |

| The library | Speech models |
|---|---|
| ![The Archive view with a saved note and its transcript](docs/assets/web/archive-fa.png) | ![The Models view: storage used, installed packs and the packs available to download](docs/assets/web/models-en.png) |

| Settings | Dark theme |
|---|---|
| ![Settings: theme, interface language and font, microphone, the final pass, keyboard shortcuts and backup](docs/assets/web/settings-en.png) | ![The Studio view in the dark theme with a finished transcript](docs/assets/web/studio-dark-en.png) |

| On a phone | |
|---|---|
| <img src="docs/assets/web/mobile-transcript-fa.png" alt="Talky on a phone-sized screen: the record button, the transcript and the tab bar at the bottom" width="320"> | <img src="docs/assets/web/mobile-live-fa.png" alt="Talky on a phone-sized screen while recording, with the live transcript growing" width="320"> |

### On the desktop

| Welcome | The main window |
|---|---|
| ![Desktop app: the welcome and first-run guide](docs/assets/desktop-01-welcome.png) | ![Desktop app: the main window with the record button and the transcript](docs/assets/desktop-02-main.png) |

| Live transcription | Finished transcript |
|---|---|
| ![Desktop app: a recording in progress with the live transcript](docs/assets/desktop-03-live.png) | ![Desktop app: a finished transcript with word-level playback](docs/assets/desktop-04-transcript.png) |

| Models | Settings |
|---|---|
| ![Desktop app: the model manager with installed and available language packs](docs/assets/desktop-05-models.png) | ![Desktop app: settings such as shortcuts, insertion, theme and updates](docs/assets/desktop-06-settings.png) |

The web screenshots were captured from the running app in a headless browser with a test microphone playing real speech (the public-domain recording of John F. Kennedy's inaugural address, and a Persian sample from the FLEURS data set).

## Quick start

### In the browser

1. Open **[talky.kanar.ir](https://talky.kanar.ir/)**.
2. On the first visit a short wizard asks for your interface language (Persian, English or Russian) and lets you test your microphone.
3. Choose the spoken language, or keep **Auto-detect**.
4. Press **Start recording** and allow the microphone when the browser asks.
5. The first time you record in a language, its model (about 30–38 MB) is downloaded once from the official TinyASR sources, verified and stored by your browser. From then on it loads from your device and Talky works offline.

Tip: the web app can be installed as an app on your phone or desktop (Settings → Install) and then starts like any other app.

### On the desktop

1. Download the installer for your system from the **[Releases](https://github.com/Amirmpm/Talky/releases)** page: Windows (`.exe`), Linux (`.deb` or `.AppImage`) or macOS (`.dmg`).
2. Install it and follow the first-run wizard; download the language you want from the Models view. Nothing is downloaded on your behalf.
3. Press the record button in the window, or use the global shortcuts from any application: hold **Ctrl+Alt+Space** while you speak, or press **Ctrl+Alt+R** to start and stop. Change them in Settings.
4. When a recording started from a shortcut ends, the text is typed into the app you were working in (you can turn this off).

Notes for Windows: the installer is per-user and needs no administrator rights. Builds are not code-signed, so SmartScreen shows a warning the first time — choose **More info → Run anyway**. The in-app update installs a signed package that the app verifies before installing it. Start with Windows, closing to the tray and the update check are optional and can be changed in Settings.

Notes for Linux: the packages need glibc 2.39 or newer (Ubuntu 24.04, Debian 13, Fedora 40 or later). Inserting text into other apps works on X11; on Wayland use the Copy button instead.

Notes for macOS: builds are not code-signed, so Gatekeeper asks you to confirm the first launch.

## Supported languages

Talky recognises speech with the **37 official TinyASR language packs**, which together cover **more than 70 languages and scripts** (94 language and script tags). You download only the packs you use, and you can switch language at any time.

- **Persian** has a dedicated model (Persian v2) that keeps Persian spelling conventions (including the zero-width non-joiner), handles everyday colloquial speech and keeps English words used inside Persian sentences.
- **Automatic detection** (TinyASR's `tinylid`) picks the language from the first seconds of speech among the languages it knows; for the others, choose the language yourself.
- **One language per recording.** Talky switches to the language it detects at the start, and words from a second language inside the first are recognised only where the model supports it.
- **The interface** (menus, settings, messages) is available in Persian, English and Russian.

<details>
<summary>The 37 language packs (download size per pack)</summary>

| Languages | Pack | Download |
|---|---|---|
| English, Russian, Ukrainian | `en-ru-uk.tzf` | 33.4 MB |
| Spanish, Italian, Portuguese | `en-es-it-pt.tzf` | 32.2 MB |
| Uzbek | `uz.tzf` | 34.2 MB |
| Persian | `fa.tzf` | 35.8 MB |
| Khmer | `en-km.tzf` | 30.1 MB |
| Arabic (standard + 11 dialects) | `ar.tzf` | 31.3 MB |
| Indonesian, Malay | `id-ms.tzf` | 31.3 MB |
| French, German | `fr-de.tzf` | 32.3 MB |
| Chinese (Simplified, Traditional) | `zh.tzf` | 37.2 MB |
| Turkish, Azerbaijani | `tr-az.tzf` | 31.3 MB |
| Hindi, Marathi, Urdu | `hi-mr-ur.tzf` | 31.8 MB |
| Polish, Czech, Slovak | `pl-cs-sk.tzf` | 31.8 MB |
| Bulgarian, Serbian, Croatian, Bosnian, Slovenian, Macedonian | `bg-sr-hr-bs-sl-mk.tzf` | 35.8 MB |
| Korean | `ko.tzf` | 36.0 MB |
| Vietnamese | `vi.tzf` | 35.1 MB |
| Dutch, Swedish, Norwegian, Danish, Icelandic, Afrikaans | `nl-sv-no-da-is-af.tzf` | 36.5 MB |
| Japanese (Standard, Hiragana, Katakana) | `ja.tzf` | 37.0 MB |
| Hebrew | `he.tzf` | 36.1 MB |
| Kazakh, Kyrgyz | `kk-ky.tzf` | 36.0 MB |
| Thai, Lao | `th-lo.tzf` | 35.1 MB |
| Burmese | `my.tzf` | 34.2 MB |
| Gujarati, Bengali, Punjabi, Sinhala, Odia, Assamese | `gu-bn-pa-si-or-as.tzf` | 36.5 MB |
| Tamil, Telugu, Kannada, Malayalam | `ta-te-kn-ml.tzf` | 37.0 MB |
| Hungarian, Finnish, Estonian | `hu-fi-et.tzf` | 36.2 MB |
| Romanian, Albanian | `ro-sq.tzf` | 35.1 MB |
| Greek | `el.tzf` | 34.2 MB |
| Georgian, Armenian | `ka-hy.tzf` | 35.1 MB |
| Cantonese | `yue.tzf` | 37.9 MB |
| Lithuanian, Latvian | `lt-lv.tzf` | 35.1 MB |
| Kurdish (Kurmanji, Sorani) | `ku.tzf` | 35.1 MB |
| Tatar, Bashkir | `tt-ba.tzf` | 36.0 MB |
| Mongolian | `mn.tzf` | 35.0 MB |
| Tajik | `tg.tzf` | 35.0 MB |
| Turkmen | `tk.tzf` | 35.0 MB |
| Amharic | `am.tzf` | 35.0 MB |
| Belarusian | `be.tzf` | 35.1 MB |
| Bengali (dedicated) | `bn.tzf` | 34.2 MB |

</details>

A few small shared components come with the first pack: language identification (`tinylid`), voice-activity detection (Silero VAD) and punctuation (`tinypar`), plus the WebAssembly engine itself on the web (about 1 MB).

## How it works

Talky is a thin, careful application around one engine. The speech models and the WebAssembly binaries are the ones published by the TinyASR project; Talky adds the recorder, the transcript, the library, the model store, the interface and the desktop app.

```
 microphone ─▶ resample to 16 kHz mono ─▶ TinyASR session ─▶ events ─▶ transcript
               (AudioWorklet on the web,      │                 commit      one span per word,
                Rust on the desktop)          │                 partial     timestamps kept,
                                               │                 replace     click = play
                                               ├─ streaming pass: live text every 320 ms
                                               ├─ sentence re-decode with full context at every pause
                                               ├─ tinylid: which language is being spoken?
                                               └─ final pass: punctuation and paragraphs (tinypar)
```

- **Models.** Each language pack is a TinyASR model of about 30–38 MB (compressed) built for streaming speech recognition on ordinary hardware. The engine runs multi-threaded when the browser supports shared memory (the site sends the headers that enable it) and single-threaded otherwise.
- **Two passes.** While you speak, a greedy streaming pass produces the live text. At every short pause the open sentence is decoded again with its full context, which is the text that gets committed. The committed text is therefore more reliable than the live words, which can still change.
- **Timestamps.** Every word the engine returns carries a start and an end time. Talky keeps them with the word, which is what makes click-to-play possible.
- **Verified downloads.** Every model file is checked (file signature, size and, where a hash is pinned, SHA-256) before it is stored. A damaged or unexpected file is never used.
- **One core, two shells.** The desktop app runs the same engine, at the same source revision as the WebAssembly build, through a Rust library (`core/talky-core`) that emits the same events as the web worker. The transcript logic is shared between the two.

The engineering details — the architecture, the audits and the benchmarks — are in [`docs/engineering/`](docs/engineering/).

## Privacy and security

**Your audio and your text stay on your device.** This is the whole point of Talky, and it is checked rather than promised: every outbound request, every storage write and every permission use was reviewed, and the desktop app was watched at the network level while starting, idling, recording and transcribing.

- **Audio.** On the web, the microphone is opened only when you press Record and only after the model is ready; it is released on every exit path (stop button, pause, a disconnected microphone, hiding the page). Audio is recognised inside WebAssembly workers of your own page and is never uploaded. On the desktop, the microphone is opened by the app for the duration of a recording only.
- **Text.** Transcripts, notes and settings are stored by your browser (localStorage, IndexedDB and Cache Storage) or, on the desktop, in the app's data and settings folders. Nothing is synchronised anywhere.
- **Recordings.** Talky can keep the audio of a recording so that you can play it back word by word. You can turn this off (web: *Keep recorded audio in the library*; desktop: *keeping the recording*) and deleting a note deletes its audio.
- **Network.** The web app makes exactly three kinds of requests: its own files from the site, the model files from the official TinyASR sources (Hugging Face, then the GitHub Pages mirror) when you ask for a language, and — only if you enter one — a custom model address. The desktop app opens a connection only for a model download you start and for the update check (one request to GitHub, once a day, which you can turn off). Neither app contains analytics, telemetry, error reporting or third-party scripts.
- **Permissions.** The web app asks for the microphone, persistent storage (so that the browser keeps the downloaded models) and clipboard *writes*. It never reads the clipboard. The site sends a strict Content-Security-Policy and a Permissions-Policy that disables the camera, geolocation, payment and USB for the page.
- **Updates.** On Windows the update package is signed; the app verifies the signature before installing it.

The full reports are [`SECURITY_AUDIT.md`](docs/engineering/SECURITY_AUDIT.md) and [`NETWORK_AUDIT.md`](docs/engineering/NETWORK_AUDIT.md).

## How Talky compares

A factual comparison on the criteria that matter for private dictation. Sizes and language lists are the ones published by each project (January 2027).

| | Runs on your device | Works offline | Open source | What you download | Persian | Account |
|---|---|---|---|---|---|---|
| **Talky** | Yes — browser or desktop app | Yes, after a one-time model download | Yes, Apache-2.0 | 30–38 MB per language pack, only the ones you use | Yes, a dedicated model | No |
| [whisper.cpp](https://github.com/ggml-org/whisper.cpp) and apps built on Whisper | Yes | Yes, after the model download | Yes, MIT | 75 MB (tiny) to 2.9 GB (large) | Yes | No |
| [Windows Voice Access](https://support.microsoft.com/en-us/accessibility/windows/voice-access/voice-access-frequently-asked-questions-faqs) | Yes (part of Windows 11) | Yes; the internet is needed for the first download of a language | No | Language files from Microsoft | No — English, French, German and Spanish | No |
| Web Speech API (`SpeechRecognition` in Chrome) | No — Chrome's implementation sends the audio to Google's servers | No | No | Nothing (it runs in the cloud) | Not officially documented | No |
| [Otter.ai](https://help.otter.ai/hc/en-us/articles/26660468516631-Transcribe-conversations-in-different-languages-with-Otter) | No — audio is uploaded for transcription | No | No | Nothing (it runs in the cloud) | No — 17 languages, Persian not among them | Yes |

Talky's models are small on purpose: they run quickly on modest hardware and download in seconds, and they are built for dictation. They are not the most accurate models available for every language — see the numbers below and [KNOWN_LIMITATIONS.md](docs/engineering/KNOWN_LIMITATIONS.md) before you decide.

## Measured accuracy

Accuracy depends on the language, the microphone and the conditions. These figures come from the project's own test set — 20 open-data and public-domain clips (10 Persian, 10 English; 8 clean, 8 with noise, reverberation or very fast speech, 4 songs) — so treat them as an indication, not a promise. Word error rate (WER) is lower-is-better.

| Test set | Standard decode | With the final pass |
|---|---|---|
| Clean read speech, Persian and English (8 clips) | 3.3 % | 3.3 % |
| Persian, speech only (8 clips) | 15.0 % | 13.5 % |
| English, speech only (8 clips) | 7.6 % | 7.0 % |
| Songs (4 clips) | not recognised | not recognised |

The live transcript you read while speaking is close to the standard decode (Persian speech 14.5 %, English speech 8.6 % on the same set). The final pass (a second, more careful decode of the whole recording) is optional on the web and on by default on the desktop. The method, every clip and the raw numbers are in [`BENCHMARK_RESULTS.md`](docs/engineering/BENCHMARK_RESULTS.md).

## FAQ

**Does Talky work offline?**
Yes. Once a language pack is stored, the web app runs without a connection (install it as a PWA and it starts like an app) and the desktop app never needs the network to record or transcribe. Only the one-time model download and, on the desktop, the optional update check use the network.

**Is my audio uploaded anywhere?**
No. The audio is processed on your device, by code running inside the page or inside the app, and is never sent to a server. There is no account, no cookie, no analytics and no third-party script. The audits in `docs/engineering/` list every request the apps can make.

**Which browsers are supported?**
Current versions of Chrome, Edge, Firefox and Safari with WebAssembly and AudioWorklet. The engine uses several threads when the browser supports shared memory (the site is served with the headers that enable it) and falls back to one thread otherwise. Safari may remove stored site data after seven days without use, in which case the model is downloaded again.

**How good is the Persian support?**
Persian has a dedicated model made for it, and Talky's interface was designed Persian-first: right-to-left layout, Persian calendar dates and Persian numerals. The model keeps the zero-width non-joiner, understands everyday spoken Persian and keeps English words used inside a Persian sentence. On the project's test set, clean read Persian reaches a word error rate of about 4 %, and Persian speech in difficult conditions (noise, reverberation, very fast speech) about 22 %.

**How large are the models?**
A language pack is about 30–38 MB to download. The shared components (language identification, voice-activity detection and punctuation) are small, and on the web the engine itself is about 1 MB. You only download the packs you use.

**Which languages can Talky recognise?**
37 packs covering more than 70 languages and scripts — see [Supported languages](#supported-languages). The interface itself comes in Persian, English and Russian.

**How do I add a language?**
Languages come from the TinyASR project. If a new pack is published there, you can import the `.tzf` file directly in the Models view, or add it to Talky's manifest ([`js/models.js`](js/models.js); `node desktop/sync.js` then regenerates the desktop copy) and open a pull request. Training a model for a new language happens in [dkaraush/tinyasr](https://github.com/dkaraush/tinyasr).

**What are the keyboard shortcuts?**
On the web: `R` start/stop, `P` pause/resume, `/` search (these three can be changed in Settings), `T` theme, `L` interface language, `Esc` close. On the desktop: hold `Ctrl+Alt+Space` to record while pressed, `Ctrl+Alt+R` to start and stop — both global, both changeable in Settings.

**How do updates work?**
The web app is always the current version when you open it; if a newer build is published while a page is open, the page tells you and refreshes in one click, keeping your downloaded models. The desktop app checks for a new release once a day and whenever you ask it to; on Windows it downloads the signed installer and installs it when you choose to restart, on Linux and macOS it opens the release page. The automatic check can be turned off.

**Is Talky free?**
Yes. Talky is free software under the Apache License 2.0.

## Known limitations

Talky is honest about what it cannot do; the complete list is in [`KNOWN_LIMITATIONS.md`](docs/engineering/KNOWN_LIMITATIONS.md).

- The live (streaming) text is a first draft and can change until its sentence is committed; the committed text is the result to rely on.
- One language is recognised per recording. English words inside Persian speech are recognised by the Persian model; switching between two unrelated languages mid-recording starts a new paragraph.
- Singing and song lyrics are not recognised — Talky is built for speech. Noisy, reverberent or very fast speech is harder than clear speech.
- Stored models and recordings can be removed by the browser or the system under storage pressure; the Models view shows whether the storage is persistent.
- On the web, models are tied to the site address, so a different address or a private window downloads them again.
- The desktop builds are not code-signed. Inserting text into other apps works on Windows and on X11 Linux, not on Wayland. There is no pause inside a desktop recording yet.

## Roadmap

What is being worked on, in the order the project is pursuing it:

- **Desktop** — typing the live transcript straight into the active application, voice commands, automatic clean-up of old recordings, drag-and-drop of audio and video files (convert, add to Voices, create subtitles), search over voices and texts with stars and labels, a Texts section with a folder and Word / Markdown / TXT export, and regrouped settings. Part of this is on `main` now and arrives with the next release.
- **Web** — a fix for a crackle heard when a kept recording is played back, and more robust handling of a recording that stops unexpectedly.
- **Platforms** — launch tests of the Windows and macOS builds on their own systems, and text insertion on more desktops.
- **Models** — language packs follow the TinyASR project; new packs are added as they are published.

The task list with the status of every item is [`TASKS.md`](TASKS.md).

## Contributing

Issues and pull requests are welcome.

- **A bug** — open an [issue](https://github.com/Amirmpm/Talky/issues) with your system and browser or desktop version, the language pack, the steps to reproduce it and what you expected.
- **A change** — open a pull request against `main` with a short description of what and why. Run the tests that cover the part you touched (`tests/web/` for the web app, `tests/desktop/` for the desktop app, `cargo test` in `core/talky-core`) and say what you ran.
- **A language** — see "How do I add a language?" above.
- **Anything you cannot do yourself** — a clear issue is the best contribution.

## Development

The web app has no build step and no dependencies: the repository is the site.

```
index.html            the page (the TinyASR engine scripts are embedded in it, unmodified)
js/                   ES modules: engine, recorder, transcript, model store, library, UI strings, app
css/                  styles: the app and the shell (light, dark and system themes)
wasm/                 the TinyASR WebAssembly engine (single-thread and multi-thread builds)
core/talky-core/      the Rust core the desktop app uses (engine, audio conversion, events)
desktop/              the desktop app: a Tauri 2 shell (src-tauri) and its window (ui)
tests/                web (Playwright), desktop and benchmark tests
docs/engineering/     architecture, audits, benchmarks and known limitations
```

Run it locally with the cross-origin-isolation headers the multi-threaded engine needs:

```bash
python3 serve.py 8766          # then open http://localhost:8766/
```

Building the desktop app needs Rust and the Tauri 2 prerequisites; see [`desktop/README.md`](desktop/README.md).

## Credits and license

Talky is a personalised edition of the web demo of [dkaraush/tinyasr](https://github.com/dkaraush/tinyasr) (Apache License 2.0). The WebAssembly engine, the engine worker scripts embedded in `index.html` and the model list are copied from upstream; the interface, the recorder, the transcript model, the model store, the tests and the desktop app are Talky's. The speech models (`tinyasr`, `tinylid`, `tinypar`, Silero VAD) belong to the TinyASR project and are downloaded from its official sources; their training data is mostly [YODAS](https://huggingface.co/datasets/espnet/yodas3) (CC BY 3.0).

Talky is released under the [Apache License 2.0](LICENSE). See [NOTICE.md](NOTICE.md) for the attribution of the parts that come from upstream.

**README in other languages:** [فارسی](README.fa.md) · [Русский](README.ru.md) · [العربية](README.ar.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · [हिन्दी](README.hi.md) · [Türkçe](README.tr.md) · [中文](README.zh.md)
