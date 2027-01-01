# Talky — Known Limitations

Honest list of limitations of the current product. Updated as limitations are fixed or discovered.

## Engine (upstream TinyASR)
- Streaming text is greedy; accuracy of live partials is lower than the final committed text (engine design).
- `worker-src` uses `BEAM = 1` (greedy) for re-decodes and file transcription — the official demo default (beam 4 is ~20% slower in wasm).
- One language per recognition; code-switched speech is handled inside a pack only where the model supports it (e.g. fa v2 keeps English words).

## Browser / deployment
- Cloudflare Pages returns `index.html` with HTTP 200 for missing files (SPA fallback); the model downloader must validate content (magic bytes), never trust status 200.
- Cache Storage (models) and IndexedDB (recordings) can be evicted by the browser under storage pressure; Talky requests persistent storage but cannot guarantee it.
- Model storage belongs to one origin: talky.kanar.ir, talky-ddm.pages.dev and a self-hosted copy each keep their own models. Private windows do not keep them, a browser set to clear site data on exit downloads again, and Safari may evict site data after seven days without use. The Models panel shows whether the browser granted persistent storage.
- The model files are not hosted on the app's own origin (Cloudflare Pages serves files up to 25 MiB; the packs are 30–38 MB gzip). They come from huggingface.co or the GitHub Pages mirror: the source that last delivered is tried first, a host that gives no answer within 10 s or no HTTP response is skipped while another source is waiting. Where both are blocked, packs can be imported from a file in the Models panel.
- First visit: about 4 MB of auxiliary files plus the WebAssembly engine are fetched before the engine is ready, and one language pack (30–38 MB gzip) before the first recording; later visits load all of it from the device.
- Cross-origin isolation (multi-threaded wasm) depends on COOP/COEP headers; on hosts that cannot send them the service-worker fallback is used, and on browsers without SharedArrayBuffer the engine runs single-threaded.

## Talky v2 baseline defects (found in audit, being fixed)
- Microphone tracks / AudioContext are not released on stop (F-1).
- Full transcript DOM rebuild on every engine event (F-2).
- No word-level playback (F-3).

## Engine accuracy (measured 2027-01-01, `BENCHMARK_RESULTS.md` §5)
- Persian speech (clean and difficult, 8 clips): WER 15.0 % live, 13.5 % with the beam-4 final pass (enabled by default on desktop); clean read speech 3.7 %. Difficult conditions (noise, reverb, very fast speech) reach 22 %.
- Singing is not recognised (the engine returns no text for most songs); language detection takes songs for English.
- The live (streaming) transcript costs about 15× more CPU per second of audio than the whole-file decode (sentence re-decoding), still 2× faster than real time.
- Language detection gives no verdict on strongly reverberant speech; the app then keeps the last detected language, or the interface language for the first recording.

## Desktop app
- The Flow Bar needs a display session (X11 or Wayland on Linux; always available on Windows). On Linux the bar's window is not click-through (a click on it does nothing) and a toolkit may make it taller than the pill, which is why the pill is anchored to its bottom edge.
- Device loss during a recording (unplugged microphone) is handled in code (`DeviceNotAvailable` ends the recording with a message and releases the stream) but could only be reviewed, not exercised, in the test environment, which has no audio hardware.
- Builds are not code-signed: Windows SmartScreen and macOS Gatekeeper warn on first launch. The updater package for Windows is signed (a key of the release workflow, verified by the app before installing), which protects the in-app update, not the first download of the installer.
- In-app updates install on Windows only (NSIS). On Linux and macOS the app reports a newer version and opens its release page; the package is then installed by hand.
- The macOS build (a universal `.dmg`) is made and started on a GitHub macOS runner; nobody has used it by hand on a Mac yet. It is not notarised: the first launch needs *right-click → Open*.
- Voice commands are found by their words and their place, not by pauses: a command word said as a word in an unusual place ("the period of…", "three dots") is kept as a word, but a command the recogniser mishears is missed. Numbers written as digits or words cover whole numbers up to 999,999,999 in Persian, English and Russian; fractions ("three and a half"), years said as "nineteen ninety-nine" and numbers with separators are left as recognised.
- The update check needs the release to be published (not a draft): GitHub serves `releases/latest/download/latest.json` for the latest published release only.
- The Linux packages (`.deb`, `.AppImage`) are built on Ubuntu 24.04 and need glibc 2.39 or newer (Ubuntu 24.04, Debian 13, Fedora 40, …); they do not run on Ubuntu 22.04 or Debian 12. The first publication of v3.0.0 came from a 26.04 runner (glibc 2.43) and was replaced by the packages built on 24.04.
- Text insertion sends synthetic key presses: X11 only on Linux (Wayland is unsupported by the input library — use Copy instead), and the paste goes to whichever window has focus after Talky hides. Copied *files* in the clipboard cannot be preserved (text and images are).
- *Live typing* keeps the text of the target application equal to the transcript by erasing what changed with Backspace and typing it again. An application that changes what was typed on its own (autocorrect, auto-complete, auto-indent, smart quotes) can end with a text different from the transcript. Verified end to end on Linux (a text box, real clips, a 189-character correction); not by hand on Windows or macOS. When a recording starts from the window, or the shortcut is pressed while the window is active, the window hides so the keys reach the other application.
- *Pause music while recording* works on Windows only, through Windows' media controls (the information the volume flyout shows): a player that does not register with them is not paused. The code was checked against the Windows target but could not be run on Windows here.
- No pause/resume inside a recording on desktop (stop and start a new one); file transcription reads WAV, MP3, M4A/AAC, OGG/Opus, FLAC, MP4/MOV and MKV/WebM (its audio track); other formats are refused with a notice.
- The microphone path was verified with the `TALKY_FAKE_MIC` test hook (the sandbox has no audio device); cpal device opening on real hardware is not exercised here.

## Engine accuracy (measured on the 20-sample set, BENCHMARK_RESULTS.md)
- Singing: the engine returns no text for 3 of the 4 public-domain songs in the benchmark (both Persian songs and an 1894 English recording) and tinylid mis-assigns the Persian songs to English; a 1906 English recording gives WER 0.19. Talky is a speech recognizer, not a lyrics transcriber.
- Fast Persian speech (10.5 chars/s) loses whole words (WER 0.37); noise at 8 dB SNR and reverberation are handled far better (WER 0.05–0.28 depending on the clip).
- Language auto-detection gives no verdict on some clips (`fa-hard-2`, `en-song-2`); Talky then keeps the previous language, and a fixed language can be chosen.

