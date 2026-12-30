## Talky {TAG}

Private, on-device speech to text built on the open-source [TinyASR](https://github.com/dkaraush/tinyasr) engine. No account, no network after the models are downloaded, no audio or text ever leaves the device.

The web app needs no installation: <https://talky.kanar.ir/> (runs in the browser).

### Installers
| Platform | File |
|---|---|
| Linux | `.deb`, `.AppImage` |
| Windows | `.exe` (NSIS installer, current user) |
| macOS | `.dmg` |
| Android | `.apk` (unsigned release build) |

The Linux packages need glibc 2.39 or newer (Ubuntu 24.04, Debian 13, Fedora 40 or a younger distribution).

Verify downloads with `SHA256SUMS.txt` (`sha256sum -c SHA256SUMS.txt`).

**Not code-signed.** Windows SmartScreen and macOS Gatekeeper will warn on first launch; Android requires allowing installation from unknown sources for the APK.

### What is verified before publishing
Every job of the release workflow must pass: the Rust core tests on the real models, the web app checks and a headless smoke test, the Linux desktop self-test (a recording started and stopped through the global shortcut with a simulated microphone produces the expected transcript), and the installer builds for all platforms.

### Known limitations
See [KNOWN_LIMITATIONS.md](https://github.com/Amirmpm/Talky/blob/main/docs/engineering/KNOWN_LIMITATIONS.md): one language per recording, greedy decoding for live text (optional beam-4 final pass), singing is hard for a model of this size, unsigned builds, X11-only text insertion on Linux, WAV-only file transcription in the desktop app.
