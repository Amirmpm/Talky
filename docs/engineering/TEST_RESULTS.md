# Talky — Test Results

All numbers are from the machine/runtime stated in each section. "Verified" means the test ran and its output is recorded here.

| Date | Test | Runtime | Result | Evidence |
|---|---|---|---|---|
| 2026-12-31 | Production serves baseline commit | curl (sandbox) | PASS — live `index.html` sha256 == repo `3e8bc18` | EXECUTION_LOG §1 |
| 2026-12-31 | COOP/COEP/CORP headers on production | curl | PASS (both talky.kanar.ir and talky-ddm.pages.dev) | EXECUTION_LOG §1 |
| 2026-12-31 | Engine parity vs upstream | sha256 / diff | PASS — wasm ×4 identical; `threads-src`, `helper-src`, `lid-src` identical; `worker-src` +6 documented lines | EXECUTION_LOG §4 |
| 2026-12-31 | v3 mic lifecycle (`tests/web/t_mic.py`) | headless Chromium, fake audio device | PASS 16/16 | EXECUTION_LOG §8 |
| 2026-12-31 | v3 incremental rendering (`tests/web/t_render.py`) | headless Chromium | PASS 19/19 — per-event median 0.02 ms at 6000 words | EXECUTION_LOG §8 |
| 2026-12-31 | v3 model store (`tests/web/t_models.py`) | headless Chromium + local servers (Range, SPA trap) | PASS 11/11 | EXECUTION_LOG §8 |
| 2026-12-31 | idle CPU regression (`tests/web/t_idle_cpu.py`) | /proc per-thread, 3 s idle | PASS — 0 ms (v2 ≈2900 ms compositor) | EXECUTION_LOG §8 |
| 2026-12-31 | engine speed parity, demo vs v3 | same file/model/machine | RTF 16.1× vs 16.9× (v2 10×) | test-results/harness/v3-*.json |
| 2026-12-31 | Rust core (`cargo test --release`, real models, JFK clip) | sandbox, rustc 1.101 | PASS 17 unit + 4 integration + 1 doc; clippy clean; file/session/Rust APIs give the same text | EXECUTION_LOG §7, DESKTOP_ARCHITECTURE §6 |
| 2026-12-31 | Desktop release build (`desktop/build-linux.sh --release`) | sandbox, user-space WebKitGTK sysroot | PASS — 13.0 MB binary, no warnings | EXECUTION_LOG §10 |
| 2026-12-31 | Desktop end-to-end (Xvfb, `TALKY_FAKE_MIC=jfk16k.wav`, XTEST shortcuts) | sandbox | PASS — toggle: 11.0 s → 22 words, text identical to the web app; hold 3 s → 3.0 s, 5 words; rebind verified; model remove/download + sha256 pin verified | EXECUTION_LOG §10, `desktop/selftest.sh` |
| 2026-12-31 | Desktop on Windows / macOS, installers | GitHub Actions | NOT RUN — the Actions queue never dispatched a job | TASKS T43–T45 |
| 2026-12-31 | 20-sample benchmark (10 fa / 10 en; natural / hard / singing) | sandbox, talky-core `bench`, beam 1 & 4 | natural WER 0.033 (fa 0.037, en 0.031), hard WER 0.171, songs: no output for 3 of 4; LID correct on 16/18 clips with a verdict; 54× real time | `test-results/asr-benchmark-20.json`, BENCHMARK_RESULTS.md |
| 2026-12-31 | GitHub Actions after the queue fix | GitHub-hosted runners | Web CI green (syntax, shared copies, engine parity vs upstream c2e03f2); desktop: Linux self-test green, Linux/Windows/macOS installers built; Android: Rust tests + cross-checks green, APK build in progress | Actions runs 52834922349 (web), 52846779289 (desktop) |
| 2026-12-31 | Installers and APK on GitHub Actions | GitHub-hosted runners | PASS — Linux: release build + self-test under Xvfb, `.deb` + `.AppImage`; Windows: NSIS `.exe`; macOS: `.dmg`; Android: unsigned release APK (supersedes the "NOT RUN" row above) | `desktop` run 52846779289, `android` runs 52849849103 and 52862124581 |
| 2026-12-31 | Release v3.0.0 assets | GitHub release, downloaded | PASS — `sha256sum -c SHA256SUMS.txt`: 5/5 OK; APK holds `libtalky_jni.so` for arm64-v8a and x86_64; `.deb` holds `usr/bin/talky` and the `.desktop` entry; the Linux binary needs GLIBC_2.39 (built on Ubuntu 24.04; the first publication needed 2.43 and was replaced) | https://github.com/Amirmpm/Talky/releases/tag/v3.0.0 |
| 2026-12-31 | Released Linux binary end-to-end (taken from the published `.deb`) | sandbox, Xvfb, fake microphone, XTEST shortcut | PASS — ready in 2 s; a recording started and stopped with the global shortcut: 8.8 s audio, 16 words, "And so my fellow Americans. Ask not what your country can do for you. Ask what?" (the 11 s clip was stopped at 9 s) | `verify_release_binary.sh` (workspace script) |
| 2026-12-31 | Model store after the download fixes (#11) | sandbox: local server with the model files + SPA-fallback copy | PASS 15/15 — new: the source that delivered is remembered and tried first; a host answering HTML is not asked on the next visit; a source that never answers is given up after 10.0 s; interrupted download resumes with Range; cached model served with 0 requests | `tests/web/t_models.py` |
| 2026-12-31 | First visit, reload, browser restart, offline (#11) | production talky.kanar.ir, headless Chromium, persistent profile | PASS — first visit: TTFB 63 ms, first paint 168 ms, engine ready 0.7 s (3.1–3.7 s before the fix in the same sandbox), auxiliary files 3.9 MB + wasm, Persian pack 35.8 MB in 1.6–4.5 s; reload / restart / offline: ready 0.4–0.5 s, 0 model requests each; offline transcription of `fa-natural-1` equals its reference | `tests/web/t_offline_reload.py` |
| 2026-12-31 | Production smoke after the #11 change | talky.kanar.ir | PASS — engine ready 0.8 s, cross-origin isolated, 2 threads; the JFK clip gives the reference transcript, 22 clickable words | `tests/web/smoke_v3.py` |

