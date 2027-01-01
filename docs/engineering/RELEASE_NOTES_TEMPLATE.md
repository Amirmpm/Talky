## Talky {TAG}

Private, on-device speech to text built on the open-source [TinyASR](https://github.com/dkaraush/tinyasr) engine. No account; no audio or text ever leaves the device. The only network use is what you start — the model downloads — plus, in the desktop app, an optional once-a-day check for a newer version on GitHub (Settings → "Check for updates automatically").

Download page: <https://talky.kanar.ir/> — it detects your system and offers the right installer; every installer is also in this release below.

### Installers
| Platform | File |
|---|---|
| Windows | `.exe` (NSIS installer, current user) |
| Linux | `.deb`, `.AppImage` |
| macOS | `.dmg` (one disk image for Apple Silicon and Intel Macs) |

The Linux packages need glibc 2.39 or newer (Ubuntu 24.04, Debian 13, Fedora 40 or a younger distribution).

**Not code-signed.** Windows SmartScreen warns on first launch (choose *More info* → *Run anyway*). On macOS the app is not notarised: the first launch needs *right-click → Open* (or *System Settings → Privacy & Security → Open anyway*). No Apple Developer certificate is stored in the repository.

`downloads.json` in the release lists every installer with its link and size; it is what the download page reads.

Verify downloads with `SHA256SUMS.txt` (`sha256sum -c SHA256SUMS.txt`).

**In-app updates (Windows).** With "Check for updates automatically" on, the app looks once a day for a newer release on GitHub, downloads its signed installer package, verifies the signature with the key built into the app, and installs it when you choose *Restart to update*. On Linux and macOS the app reports the newer version and opens the release page. `latest.json` and `Talky_<version>_x64-setup.exe.sig` in the release are the updater's files (the signature belongs to the installer next to it; neither is for use by hand). On Linux the app reports the newer version and opens the release page.

### What is verified before publishing
Every job of the release workflow must pass: the Rust core tests on the real models, the web app checks and a headless smoke test, the Linux desktop self-test (a recording started and stopped through the global shortcut with a simulated microphone produces the expected transcript), the crate's unit tests on macOS and a start of the macOS app, and the installer builds for all platforms. The Windows installer is built and tested separately by the desktop workflow (installed silently on a Windows runner, started, a recording made with a simulated microphone, its transcript typed into another window's text box, and the only connection on its own being the update check to GitHub).

### Known limitations
See [KNOWN_LIMITATIONS.md](https://github.com/Amirmpm/Talky/blob/main/docs/engineering/KNOWN_LIMITATIONS.md): one language per recording, greedy decoding for live text (optional beam-4 final pass), singing is hard for a model of this size, unsigned builds, X11-only text insertion on Linux.
