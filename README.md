# Talky — private speech to text

**Talky** turns speech into text entirely on your device. It is built on the open-source [TinyASR](https://github.com/dkaraush/tinyasr) engine (Apache-2.0) and runs its WebAssembly build inside your browser: no audio, no transcript and no personal data ever leaves your computer.

**Live:** **https://talky.kanar.ir/** · Cloudflare Pages mirror: https://talky-ddm.pages.dev/

| | |
|---|---|
| Languages | 75 languages and script variants in 37 official TinyASR packs (Persian, English and Russian first; see the full list in the app) |
| Processing | 100 % local — WebAssembly in your browser, nothing is uploaded |
| Models | ~30–38 MB per pack, downloaded once, verified and cached for offline use |
| Word playback | Click any word to hear that exact moment of the recording |
| Privacy | No account, no telemetry, no third-party scripts |

![Talky usage: record, read the live transcript, click a word to play it](docs/assets/talky-usage.gif)

## Languages of this README

**English** · [فارسی](README.fa.md) · [Русский](README.ru.md) · [العربية](README.ar.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · [हिन्दी](README.hi.md) · [Türkçe](README.tr.md) · [中文](README.zh.md)

## Features

- **Live transcription** with the official TinyASR streaming engine: words appear as you speak, every sentence is re-decoded with full context, and the final text carries punctuation, capitalisation and word timestamps.
- **Automatic language detection** (tinylid) or a fixed language of your choice; Persian, English and Russian are one tap away.
- **Word-level audio playback** — click any word to play the recording from that word's exact timestamp, with the current word highlighted.
- **Audio and video files** — drop a file on the page to transcribe it (bounded memory, hour-long files are fine).
- **Optional higher-accuracy final pass** (beam 4) after you stop recording.
- **Library** — recordings and transcripts stay on your device; edit, search, copy, share, export TXT / SRT / VTT / JSON.
- **Model manager** — see what is stored, remove packs, import a `.tzf` model file, choose the model source.
- **Offline** — once the model is cached, Talky works without internet; installable as a PWA.
- **Themes** (light/dark), Persian and English interface, keyboard shortcuts you can change.
- **Desktop and Android apps** — see [Desktop and mobile](#desktop-and-mobile).

## Why Talky is as fast as the official demo

Talky uses the exact same WebAssembly binaries and worker scripts as the official TinyASR web demo (byte-identical, verified by sha256), the same model files and the same audio pipeline, so transcripts are identical and inference speed is the same. In a controlled comparison on the same machine (same file, same model, same browser) the engine reached a real-time factor of 16.9× in Talky versus 16.1× in the demo. Earlier versions of Talky felt slower because decorative CSS animations kept the browser's compositor busy and starved the engine's threads; Talky now does no work at all while idle (measured: 0 ms of CPU over 3 idle seconds). Details: [docs/engineering/EXECUTION_LOG.md](docs/engineering/EXECUTION_LOG.md), [docs/engineering/TEST_RESULTS.md](docs/engineering/TEST_RESULTS.md).

## Using Talky

1. Open https://talky.kanar.ir/ and choose the spoken language (or keep *Auto-detect*). The language pack (~35 MB) downloads once and is verified before it is stored.
2. Press **Start recording** (or `R`) and speak. Press again to stop. `P` pauses.
3. Click any word in the transcript to hear that part of the recording.
4. Edit, copy, share or export the text from the toolbar.

**Browser requirements:** a current Chrome, Edge, Firefox or Safari with WebAssembly and AudioWorklet. Multi-threaded inference needs `SharedArrayBuffer`, which the site enables through cross-origin isolation headers; on a browser without it Talky runs single-threaded (still several times faster than real time on a modern computer).

**Keyboard shortcuts:** `R` start/stop · `P` pause/resume · `/` search · `T` theme · `L` interface language · `Esc` close dialogs. Change them in Settings.

## Privacy

- Audio is captured with the Web Audio API and recognised inside WebAssembly workers in your page; it is never uploaded.
- Transcripts and (optionally) recordings are stored only in your browser (localStorage / IndexedDB). Turn off *Keep recorded audio* in Settings if you do not want recordings stored; delete notes to remove them.
- The only network requests are the app's own files and the language models from the official TinyASR sources (Hugging Face, then the GitHub Pages mirror). There are no analytics, no cookies and no third-party scripts.
- Full audit: [docs/engineering/SECURITY_AUDIT.md](docs/engineering/SECURITY_AUDIT.md).

## Desktop and mobile

- **Desktop (Linux, Windows, macOS):** a native Tauri app on the same engine — system tray, global **hold-to-record** and **start/stop** shortcuts you can change, live transcript with word playback, verified model downloads and **insert into any app** (clipboard is restored). The Linux build is built and self-tested headlessly; Windows and macOS installers are produced by CI ([desktop/README.md](desktop/README.md), [architecture](docs/engineering/DESKTOP_ARCHITECTURE.md)); the v3.0.0 installers (`.deb`, `.AppImage`, `.exe`, `.dmg`; not code-signed) are on the [Releases](https://github.com/Amirmpm/Talky/releases/tag/v3.0.0) page with `SHA256SUMS.txt`. The Linux build is self-tested in CI; the Windows and macOS installers are built there, but the app was not launched on those runners.
- **Android (v3.0.0):** a native app with local recording and inference, model management, editing and word playback — the unsigned APK is on the [Releases](https://github.com/Amirmpm/Talky/releases/tag/v3.0.0) page (built in CI; not yet tested on a device).

### Desktop app

| Welcome | Live transcription through the global shortcut |
|---|---|
| ![Desktop welcome](docs/assets/desktop-01-welcome.png) | ![Desktop live](docs/assets/desktop-03-live.png) |

| Models (verified, removable) | Settings (shortcuts, insertion, theme) |
|---|---|
| ![Desktop models](docs/assets/desktop-05-models.png) | ![Desktop settings](docs/assets/desktop-06-settings.png) |

Screenshots were taken from the Linux build running under Xvfb with the test microphone hook (`TALKY_FAKE_MIC`) and the public-domain JFK clip; the window shows the English interface.

## Known limitations

- One language is recognised per recording; the model is chosen automatically or by you. English words inside Persian speech are recognised by the Persian pack (and vice versa where the pack supports it), but switching between two unrelated languages mid-recording starts a new paragraph.
- Live partial words are greedy decodes and can change until a sentence is final; the committed text is the full-context result.
- Streaming text and file transcription use greedy decoding (the demo default). The optional final pass (beam 4) can improve difficult recordings at the cost of speed.
- The browser may evict cached models under storage pressure; the Models dialog shows whether storage is persistent.
- Song lyrics and singing are much harder than speech for a model of this size.
- Desktop: builds are not code-signed; text insertion uses synthetic keys (X11 on Linux, not Wayland) and cannot preserve copied *files* in the clipboard; file transcription reads WAV files.

## Development

```
index.html            the page + the upstream TinyASR engine scripts (byte-identical) as text blocks
css/app.css           styles (light/dark), no idle animations
js/                   ES modules: engine, recorder, transcript (model + renderer + playback), models (store), store, i18n, app
wasm/                 TinyASR WebAssembly builds (single-thread / threads × SIMD / relaxed SIMD)
tests/harness/        differential harness against the official demo
tests/web/            Playwright tests: mic lifecycle, rendering performance, model store, idle CPU; media capture
docs/engineering/     architecture, test results, benchmarks, security audit, known limitations, task list and execution log
```

Local run: `python3 serve.py 8766` (serves the folder with the cross-origin-isolation headers the multi-threaded engine needs). Tests: see `tests/web/*.py` (Python 3 + Playwright).

## Credits and licence

Talky is a personalised edition of the web demo of [dkaraush/tinyasr](https://github.com/dkaraush/tinyasr) (Apache License 2.0). The WebAssembly engine, the engine worker scripts embedded in `index.html` and the model manifest are copied from upstream; the interface, recorder, transcript model, model store and tests are Talky's. The speech models (`tinyasr`, `tinylid`, `tinypar`, Silero VAD) belong to the TinyASR project and are downloaded from its official sources; the training data is mostly [YODAS](https://huggingface.co/datasets/espnet/yodas3) (CC BY 3.0). Talky itself is released under the Apache License 2.0 (see [LICENSE](LICENSE)).

## Screenshots

| Main interface | Recording with live transcription |
|---|---|
| ![Main interface](docs/assets/02-main-interface.png) | ![Recording](docs/assets/03-recording-live-transcription.png) |

| Completed transcript and word playback | Persian interface |
|---|---|
| ![Word playback](docs/assets/05-word-playback.png) | ![Persian interface](docs/assets/11-persian-interface.png) |

| Models | Settings |
|---|---|
| ![Models](docs/assets/06-model-management.png) | ![Settings](docs/assets/07-settings.png) |

| Dark theme | Mobile |
|---|---|
| ![Dark](docs/assets/08-dark-theme.png) | ![Mobile](docs/assets/09-mobile-layout.png) |
