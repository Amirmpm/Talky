# Talky — Task List (durable state)

> خلاصهٔ فارسی: این فایل «منبع حقیقت» پیشرفت مأموریت است. هر وظیفه شناسه، اولویت، معیار پذیرش، وضعیت و شاهد آزمون دارد.
> وضعیت‌ها: `TODO` | `IN_PROGRESS` | `BLOCKED` | `DONE` (پیاده‌سازی تمام) | `VERIFIED` (آزمون‌ها گذرانده و شاهد ثبت شده).
> اگر اجرا قطع شد، اجرای بعدی از همین فایل و `EXECUTION_LOG.md` ادامه می‌دهد.

**Baseline (recorded 2026-12-31):**
- Repository: https://github.com/Amirmpm/Talky — branch `main`
- Baseline commit (production at mission start): `3e8bc18` ("Talky v2 — Studio redesign, verified model pipeline, floating recorder widget"); previous: `b30693f` (Initial commit)
- Working tree at start: clean (no uncommitted previous-agent changes)
- Production: https://talky.kanar.ir/ and https://talky-ddm.pages.dev/ served `index.html` sha256 `d4a44af1…a325` = baseline commit (verified)
- Upstream reference: dkaraush/tinyasr @ `c2e03f2` (2026-12-29); Talky's wasm binaries and engine scripts are byte-identical to it (verified by sha256 / diff)

**Status legend:** TODO · IN_PROGRESS · BLOCKED · DONE · VERIFIED

---

## Phase 0 — Audit, setup, canary

| ID | Pri | Task | Acceptance criteria | Status | Evidence / commit |
|---|---|---|---|---|---|
| T00 | P0 | Fresh audit of repository, production and previous-agent changes | Baseline commit + served build recorded; engine parity vs upstream computed | DONE | this file (Baseline), EXECUTION_LOG 2026-12-31 §1 |
| T01 | P0 | Durable tracking files (TASKS.md, EXECUTION_LOG.md, docs/engineering/*) | Files exist in repo, committed | DONE | commit "engineering: durable task list, execution log, architecture docs" |
| T02 | P0 | Verify GitHub token (identity, repo access, write, scopes) | API `/user` + `/repos/Amirmpm/Talky` permissions confirmed | VERIFIED | EXECUTION_LOG §2 |
| T03 | P1 | Telegram status notifications (Persian, one line) | Bot + chat verified; first milestone message delivered | VERIFIED | EXECUTION_LOG §3; 3 messages delivered 2026-12-31 |
| T04 | P0 | Canary deployment: tiny marker → push → Cloudflare → live verify | Exact marker present in live response on talky.kanar.ir | VERIFIED | commit `8b76bd6`; live sha256 `322d799c…` == local; EXECUTION_LOG §6 |
| T05 | P2 | Mirror tasks to GitHub Issues | Issues created for phases; labels | DONE | Issues #1–#8 |
| T06 | P0 | Study official TinyASR demo + source (engine, two-pass, timestamps) | Architecture documented in docs/engineering/ARCHITECTURE.md | DONE | ARCHITECTURE.md §2 |

## Phase 1 — Differential harness and root-cause investigation

| ID | Pri | Task | Acceptance criteria | Status | Evidence / commit |
|---|---|---|---|---|---|
| T10 | P0 | Differential benchmark harness (same audio → upstream pipeline vs Talky pipeline; raw engine events recorded separately from rendered text; timing) | Harness script reproducible; results JSON per run | DONE | tests/harness/asr_harness.py, trace_main_thread.py; EXECUTION_LOG §7 |
| T11 | P0 | Speed root cause (model load, threads/SIMD, main thread, rendering, download path) | Measured breakdown; cause(s) identified with numbers | DONE | EXECUTION_LOG §7: compositor at ~100% of a core from infinite CSS animations; engine CPU identical |
| T12 | P0 | Accuracy root cause (model identity HF vs GH, audio path, beam, event handling, text assembly) | Raw transcripts compared; cause identified or parity proven | DONE | EXECUTION_LOG §7: identical raw output (file path); mic path + Persian pending in benchmark |
| T13 | P1 | HF ↔ GitHub Pages model hash parity (via CI relay if sandbox blocked) | sha256 table for fa/en/aux files from both sources | VERIFIED | CI relay run 52832143552: all six decompressed models identical on both hosts (fa.tzf a80a02ad…, tinylid fd453584…, tinypar 0a1d94dd…, en-ru-uk, silero, en-fa); three `.gz` files differ only in the gzip header (original name + mtime) — `MODEL_PARITY.md`, `test-results/model-parity.json` |
| T14 | P0 | Runtime threads / relaxed-SIMD / crossOriginIsolated verification in production | Measured thread count + features in live browser | DONE | local: coi=true, threads=2 (=min(4,hardwareConcurrency)); production verification in live smoke test |
| T15 | P1 | Beam / final-pass study (streaming greedy vs file pass beam 1 vs 4) | WER/CER + latency table; justified default chosen | DONE | 20-sample benchmark, beam 1 vs 4 (`test-results/asr-benchmark-20.json`): hard clips WER 0.171 → 0.154, natural 0.033 → 0.033 (two clean English clips slightly worse), songs unchanged, ~20 % slower → greedy stays the default, beam 4 the optional final pass |

## Phase 2 — Web reliability and core features (P0)

| ID | Pri | Task | Acceptance criteria | Status | Evidence / commit |
|---|---|---|---|---|---|
| T20 | P0 | Microphone lifecycle fix (stop tracks + close ctx on stop; track ended/mute; device change; tab visibility; sleep/wake; no duplicate streams; state sync) | Regression tests pass; mic inactive after stop (track.readyState ended) | DONE | tests/web/t_mic.py 16/16 (local); commit "v3: recording controller" |
| T21 | P0 | Incremental transcript rendering (no full rebuild per partial; preserved nodes; no duplicate/lost words) | Perf test at 200/1000/3000/6000 words; numbers recorded | DONE | tests/web/t_render.py 19/19; per-event median 0.02 ms at 6000 words |
| T22 | P0 | Word-level audio playback (exact engine timestamps, margins, highlight, no overlap, mixed RTL/LTR) | Automated tests + manual listening; works on long recordings | DONE | tests/web/t_mic.py word-click seek test; manual listening pending |
| T23 | P0 | Model store hardening (validation, sha256, resumable, persistence honesty, versioning, corruption recovery, removal) | Unit tests in browser harness; documented eviction behaviour | DONE | tests/web/t_models.py 11/11 (Range resume, sha256 pin, trap rejection) |
| T24 | P1 | Recording state machine + unexpected failure handling (worker crash, model load failure before mic, errors keep transcript) | Regression tests | TODO | — |
| T25 | P1 | Language selection UX (fa/en priority, manual override, LID transparency, no wrong-model switch) | Tests + UI check | DONE | auto-detect verified on the 20-sample set (right language on 16/18 clips with a verdict; no verdict → previous language kept, shown in the pill); manual override + last-language memory in web and desktop; songs mis-assigned (documented) |
| T26 | P2 | Final high-accuracy pass option (user-controlled, transparent) | Measured; default justified by T15 | DONE | settings toggle (web + desktop + Android), off by default; measured in T15 |

## Phase 3 — UI/UX

| ID | Pri | Task | Acceptance criteria | Status | Evidence / commit |
|---|---|---|---|---|---|
| T30 | P1 | UI/UX completion (light/dark, real-amplitude waveform, model progress, status, onboarding, errors, offline, a11y, responsive, fa/en) | Screenshots; checklist in TEST_RESULTS.md | IN_PROGRESS | v3 UI built; polish + screenshot checklist pending |

## Phase 4 — Desktop (Windows / Linux / macOS)

| ID | Pri | Task | Acceptance criteria | Status | Evidence / commit |
|---|---|---|---|---|---|
| T40 | P1 | Desktop architecture: Tauri v2 + shared Rust core (tinyasr), tray, background, local inference | App builds; core features tested on CI runner | DONE | `desktop/` Tauri 2 app on `talky-core`. Sandbox: release build, window, tray, verified model store, settings, live transcript, file transcription under Xvfb (EXECUTION_LOG §10). GitHub Actions (`desktop.yml`, green on `94e4625`): Linux self-test (recording through the global shortcut with the fake microphone → expected transcript) and installer builds for Linux, Windows and macOS |
| T41 | P1 | Global shortcuts: hold-to-record + toggle, configurable, conflict detection | Tested on each OS runner where possible | DONE (Linux) / Windows, macOS: built, not launched | Toggle `Ctrl+Alt+R` and hold `Ctrl+Alt+Space` verified end-to-end under Xvfb (start, stop, hold 3 s → 3.0 s recording); rebinding through the Settings capture verified (old binding stops working, new one records); registration errors are reported. The toggle shortcut is exercised in CI on the Linux runner (self-test); the Windows and macOS installers are built in CI but the app was not launched there |
| T42 | P1 | External text insertion (Unicode/RTL/mixed/long; clipboard preservation) | Insertion tests on CI runners | IN_PROGRESS | "paste" mode: clipboard text+image saved, transcript pasted with Ctrl+V/⌘V, clipboard restored; "type" mode types directly; exercised (window hides, command returns) but not verified against a second application in the sandbox; Wayland insertion unsupported (documented) |
| T43 | P1 | Windows EXE/portable build + validation | Artifact built, launched, tested on windows runner | DONE (built) / launch test pending | `desktop.yml` builds the NSIS installer on `windows-latest` (green, 3.8 MB artifact); the app was not launched on the Windows runner (no GUI test there yet); unsigned |
| T44 | P1 | Linux AppImage + DEB build + validation | Artifact built, launched, tested on linux runner (Xvfb) | VERIFIED | CI: release build on `ubuntu-latest`, self-test under Xvfb (global shortcut + fake microphone → expected transcript) green, `.deb` + `.AppImage` built (93 MB artifact) |
| T45 | P1 | macOS DMG/APP build + validation | Artifact built, launched, tested on macos runner | DONE (built) / launch test pending | `desktop.yml` builds `Talky_3.0.0_aarch64.dmg` on `macos-latest` (green); not launched on the runner; unsigned |

## Phase 5 — Android (removed from the project on 2027-01-01)

| ID | Pri | Task | Acceptance criteria | Status | Evidence / commit |
|---|---|---|---|---|---|
| T50 | P1 | Android app (Kotlin + Rust core via JNI) | — | REMOVED | The Android app, its JNI bridge (`core/talky-jni`), workflow and documentation were removed from the project on 2027-01-01 at the owner's request; the v3.0.0 release keeps its APK as a historical artifact |
| T51 | P2 | Android extras: Quick Settings tile, notification action, shortcut | — | REMOVED | Removed with the Android app (2027-01-01) |

## Phase 6 — 20-audio / 20-agent benchmark

| ID | Pri | Task | Acceptance criteria | Status | Evidence / commit |
|---|---|---|---|---|---|
| T60 | P0 | 20-sample set (10 fa / 10 en; 4 natural, 4 challenging, 2 singing each) with verified reference transcripts | Metadata + refs stored; never invented | VERIFIED | `test-results/samples/` (10.98 MB): FLEURS fa_ir/en_us test, LibriSpeech dev-clean, MUSAN noise, public-domain Commons songs with published lyrics/timed captions; `metadata.json` per clip (source, licence, authors, sha256); references never produced by an ASR model; 20/20 agents confirmed provenance |
| T61 | P0 | 20 independent agent evaluations (batches if platform limits concurrency), each producing structured result | 20 result files; consolidated report | DONE | 20 agents, one per clip, batches of 3–4 (session limit 4); each ran the engine, computed WER/CER with its own implementation and checked the reference; 18/20 identical to the driver, 2 tokenisation-only differences — `BENCHMARK_RESULTS.md` §4 |
| T62 | P0 | Act on benchmark findings (fix + rerun) | Retest evidence | DONE | Findings are engine limits (singing: no output for 3/4 songs; very fast Persian speech), not app defects → documented in KNOWN_LIMITATIONS and README; app-side fix from the evaluations: desktop LID schedule no longer re-asks on unsure verdicts |

## Phase 7 — Docs, media, security, release

| ID | Pri | Task | Acceptance criteria | Status | Evidence / commit |
|---|---|---|---|---|---|
| T70 | P1 | README in 10 languages (fa, en, ru + 7 supported: ar, es, fr, de, hi, tr, zh) | All files exist, links resolve, content faithful | DONE | 10 READMEs, cross-linked; desktop sections and screenshots included |
| T71 | P1 | Real screenshots + GIF from working app | Files in docs/assets; referenced in READMEs | DONE | docs/assets/01–11 + talky-usage.gif (captured with tests/web/make_gif.py from the running app; synthetic English TTS clip) |
| T72 | P0 | Privacy & security audit (network, storage, permissions, clipboard, deps, pipeline) | Audit report in docs/engineering/SECURITY_AUDIT.md | DONE | docs/engineering/SECURITY_AUDIT.md; CSP + Permissions-Policy headers, all web tests pass under CSP |
| T73 | P0 | Release pipeline: GitHub Actions build + SHA-256 checksums + Release | Workflow defined; runs on tag | DONE | `release.yml` run 52862124581 (dispatched for the tag `v3.0.0` after four fixes to the workflow: raw f32 test clip, Android job as in `android.yml`, both Android toolchain targets, installers collected from the per-platform artifact directories) — all jobs green; published https://github.com/Amirmpm/Talky/releases/tag/v3.0.0 with `.deb`, `.AppImage`, `.exe`, `.dmg`, unsigned `.apk` and `SHA256SUMS.txt` (5/5 checksums verified after download). The Linux packages are built on Ubuntu 24.04 (glibc ≥ 2.39): the first publication came from a 26.04 runner (glibc 2.43) and was replaced. The tag was not moved (no force-push); the corrected workflow ran against it |

## Phase 8 — Final verification

| ID | Pri | Task | Acceptance criteria | Status | Evidence / commit |
|---|---|---|---|---|---|
| T80 | P0 | Final production verification + Persian final report | Live build verified; report delivered | TODO | — |
| T74 | P1 | Issue #11: slow startup, models downloaded again (offline-first) | Startup measured and improved; a model is downloaded only when no valid copy exists; persists across reload and restart; works offline; states distinguish download from local load | DONE | Measured on production with a persistent browser profile (`tests/web/t_offline_reload.py`): first visit 0.7 s to engine-ready (3.1–3.7 s before), Persian pack 35.8 MB once; reload, browser restart and offline start: 0.4–0.5 s with 0 model requests; offline transcription exact. The store already reused cached models (no defect found in Chromium); the download path was slow: a rate-limited host without CORS headers was retried three times with backoff, an unreachable host could hold a download for 45 s, and the same-origin host (which answers HTML) was asked on every visit. Fixed (`js/models.js`), 15/15 store tests. Possible causes on the reporter's side are listed in the issue (separate storage per origin, private window, browser clearing site data, Safari eviction) |

## Phase 9 — Engineering mission of 2027-01-01 (speed, accuracy, privacy, UX, reliability)

| # | P | Task | Exit criteria | Status | Evidence |
|---|---|---|---|---|---|
| T90 | P0 | Android removed completely (app, JNI, workflow, docs) | Web and Windows unaffected | DONE | `836f6cc`; web suites 15/15 + 16/16 + 19/19 + 11 + 5 + 9 green after the removal; CI consolidated for the Free plan |
| T91 | P0 | Web startup: shell first, engine work deferred, one wasm variant | Measured on a slow network | DONE (local) | `t_startup.py`: wasm 4 requests / 3.63 MB → 1 request / 0.94 MB; slow-4G engine-ready 11.3 s → 7.0 s; idle CPU 0 (`8c97f96`) |
| T92 | P0 | Nine audit findings reproduced, then fixed | Reproduction + fix test for each | DONE (local) | `t_audit.py` 11/11 (`7cedc2c`) |
| T93 | P0 | Storage reliability (damaged notes, backup/restore, live saves, failed writes) | Never silently lose data | DONE (local) | `t_storage.py` 5/5 (`7580af7`) |
| T94 | P1 | Russian interface (web + desktop), new first run, model manager with pause/resume/speed/ETA | No untranslated string | DONE (local) | 202 + 116 keys per language; `t_onboarding.py` 9/9, `t_models.py` 15/15; desktop `ui_check.py` 32/32 (`5fcccd9`, `361c5ce`) |
| T95 | P0 | Desktop: models downloaded only on request; downloads with pause/resume/cancel/retry; no hashing on state queries | No automatic download anywhere | DONE (local) | Hotkey with no model: "could not start … is not installed", directory stays empty; `downloader.rs`; verification memo `models.rs` (unit test) |
| T96 | P0 | Flow Bar: the supplied Python bar, bundled, driven by the app | Bar shows the states, never takes focus, leaves no orphan | DONE (local Linux) | `flow.py` unchanged (byte-identical to the supplied file); `flowbar_check.py` 18/18; end-to-end with the app 14/14. Windows: installer built in CI, the bar itself not exercised on Windows |
| T97 | P0 | Microphone lifecycle on desktop | Never open in standby; closed on stop; failures handled | DONE (local Linux) | `desktop_mic_check` 24/24 (three sessions, stop during start, panic, missing microphone). Device loss: code-reviewed only |
| T98 | P1 | Accuracy evaluation (Persian first) with evidence | Numbers per condition, no invented transcripts | DONE (local) | `BENCHMARK_RESULTS.md` §5: Persian speech WER 15.0 % live / 13.5 % final pass, clean 3.7 %; final pass enabled by default |
| T99 | P0 | Network audit (code + runtime) | Documented method and findings | DONE (Linux runtime; Windows: CI step) | `NETWORK_AUDIT.md`: 0 sockets outside a user-started download |
| T100 | P0 | Windows installer + Windows checks in CI | Installer artifact; network-silence step | DONE (CI) | Desktop workflow run 53033084540 (dispatch): sync-check, Linux self-test, Linux installers (`.deb` 75.7 MB, `.AppImage` 154 MB) and the Windows installer (NSIS, 38.4 MB) with the Flow Bar bundled as one archive; on Windows the process tree (`talky`, `msedgewebview2`, `talky-flowbar`) opened 0 internet sockets during startup and 10 s idle. The CI AppImage binary was run end to end in the sandbox (14/14). Running the installer and recording on a Windows desktop: not performed (guide in the report) |

## Phase 10 — Mission 3 (2027-01-01): the user's design, audio quality, updates, 1.0.0

| # | P | Task | Exit criteria | Status | Evidence |
|---|---|---|---|---|---|
| T110 | P0 | Telegram agent: every content type received, a reaction as receipt, a waiter that wakes the engineer on each message | A message is answered within minutes | DONE | `scripts/tg_agent.py` (daemon / wait / inbox / done) in the engineering workspace |
| T111 | P0 | Desktop: the transcript goes into the focused text field of another app; the Flow Bar as a window of the app (no Python bundle); single instance; the tray menu | Verified in the Windows installer job | DONE (CI) | `bar_check.py` 16/16, `windows_check.ps1` in the Windows job (install + type into a text box) |
| T112 | P0 | Audio: no fold-over in the web recorder; the desktop's voice band restored | Measured | DONE | `t_resample.mjs` (a 10 kHz tone lands 6 dB under the voice before, 75 dB under now); `the_passband_reaches_7_khz` in talky-core |
| T113 | P1 | The supplied designs: pastel switches, desktop and web redesigns, the four-step wizard (web and desktop), the tray menu, the loading animation, the new logo and icons, function keys as shortcuts | Screenshots checked; suites green | DONE | `ui_check.py` 47/47, `t_onboarding.py` 13/13, `tools/make_icons.py` |
| T114 | P1 | Microphone source selection (microphone, Stereo Mix, any input) in the web app and the desktop app; a quick microphone test in the wizard | The chosen input is used | DONE | `micPick` / `refreshMics`; `recorder::open_capture(&settings.mic)`; `desktop_mic_check` 24/24 |
| T115 | P1 | Playback from a clicked word goes on to the end of the recording | Behaviour + test | DONE | `WordPlayer.play` in `js/transcript.js` |
| T116 | P0 | Updates: check by hand and once a day, signed package, install on Windows, release page on Linux; release workflow writes `latest.json` | Build verified in CI; audit updated | DONE (CI build) | `update.rs`, `NETWORK_AUDIT.md` §5, `release.yml`; the first update itself can only be exercised after a second release exists |
| T117 | P0 | Version 1.0.0; docs; release | Release published on the user's go-ahead | READY | `a52892a` |
| T118 | P0 | Web: a visitor on an old copy is told that a new version is ready and updates in one click, keeping the downloaded models | Test with a deploy under a running page | DONE | `beac2ed`; `tests/web/t_update.py` 10/10; `tools/new_build.py` |
| T119 | P0 | Desktop: the final studio design (Talky-desktop-ui-final) applied exactly — frameless window with its own title bar, sidebar rail with four views, bento settings, word chips — and bound to every real feature and to the backend's state | Screenshots compared with the design; `ui_check.py` | DONE | `desktop/ui/index.html`, `css/desktop.css`, `js/app.js`; window permissions for the title bar |
| T120 | P0 | Version 1.0.1 of the desktop app (the installer stays under 10 MB) | Build + installer size | READY | `Cargo.toml`, `tauri.conf.json` |
| T121 | P0 | Web: the user's new site UI (`Talky-ui-reference-for-agent_2.zip`) applied exactly — flex shell with the phone's four-tab navigation, compact document toolbar, the CSS equalizer, the 3-step "Welcome to Talky" wizard with the calligraphy, lite mode; focus mode removed; every feature still bound | Web test suite (onboarding 17, a11y 21, mic 16, render 19, audit 11, storage 5, update 10, idle CPU) | DEPLOYED (commit `bb34ea7`) | `index.html`, `css/app.css`, `js/app.js`, `js/i18n.js`, `sw.js` (talky-v6), `tests/web/t_onboarding.py` |
| T122 | P0 | Desktop: the same 3-step wizard in the Windows app (inline SVG, the mascot, a real microphone test with the app's own microphone list, "Run the wizard again" in Settings) — CSP-safe, no inline scripts | `ui_check.py` (108 checks) | DONE in code; the built Linux app shows it | `desktop/ui/index.html`, `css/desktop.css`, `js/app.js` |
| T123 | P1 | Windows: a build script and a short Persian guide so the owner can build the installer on their own PC | Written; not yet run on a Windows PC (none here) | DONE (unverified on Windows) | `desktop/build-windows.ps1`, `desktop/BUILD-WINDOWS.fa.md` |
| T124 | P0 | Desktop feedback of 1 January (#77–#93): the freeze while a model downloads (the queue lock is held only while the next download is taken; progress inside the language card), no frame around the window, "the latest version is installed", a collapsible sidebar with the theme and language moved to Settings, the interface font (Vazirmatn, Estedad, Shabnam, system), the microphone test in Settings, the Voices view (recordings folder, changeable), the language list limited to downloaded packs + "Download language", every menu in the app's theme, Undo after Clear, the auto-scroll switch | `ui_check.py` (108 checks) | DONE in code (1.0.2); Windows installer next | `desktop/ui/*`, `desktop/src-tauri/*` |
| T125 | P1 | Desktop: the settings approved in #94 — start with Windows (optionally hidden in the tray), automatic update check with an Update button, a download like a model download and a silent install with restart, keep-audio with a minimum length, recordings folder, interface font, sound at the start and end of a recording, close to the tray | `ui_check.py` (a Windows session with the mock) | DONE in code; a real Windows run is pending the installer | `desktop/src-tauri/*` |
| T126 | P0 | Web (#96): the site looks exactly like the desktop app — the sidebar (the phone's tab bar), the Studio / Open audio / Voices / Models / Settings pages, the same cards and controls; only what a browser can do is offered | Web test suite (onboarding 18, a11y 22, mic 16, render 19, audit 11, storage 5, update 10, idle CPU) | DONE (1.0.2, shell.css from the desktop sheet) | `index.html`, `css/shell.css`, `js/app.js`, `js/shell-i18n.js` |
| T127 | P0 | Web (#96): the kept recording plays with a crackle again; find the cause (encoding, resampling, playback) and fix it | A measured playback test | TODO | `js/app.js`, `tests/web/t_mic.py` |
| T128 | P0 | Desktop (#97, approved list): the minimum length of a kept recording (default 1 minute, minutes or seconds); then the starred items — live typing into the active app, voice commands, auto-deleting old recordings, dropping audio/video anywhere (convert, add to Voices, subtitles), search over voices and texts with stars and labels, a Texts section with a texts folder and Word/Markdown/TXT export, video subtitles, live captions; the order is being confirmed with the owner | `ui_check.py`, the built app | DONE in 1.1.0 (text clean-up with a local model and translation are T133) | `desktop/*` |
| T129 | P1 | Desktop (#98): Clear offers Undo (the text and its recordings come back) | `ui_check.py` | DONE in code | `desktop/ui/js/app.js` |
| T130 | P1 | Desktop and web (#99): the transcript follows its newest line; a minimal switch turns it off; scrolling up pauses it until the bottom is reached again | `ui_check.py` | DONE in code | `desktop/ui/js/app.js`, `js/app.js` |
| T131 | P1 | Desktop (#97): the settings regrouped into clear categories as the sections grow, with the new pages placed in the sidebar | Review with the owner | DONE in 1.1.0 (twelve cards) | `desktop/ui/*` |
| T132 | P1 | Desktop (#97, 1.1.0): live captions in a small always-on-top window (draggable, resizable, place and size remembered); skipping silence (the recording starts at the first word, long pauses are left out of the text and the kept file); time marks where the speech pauses; usage statistics of the last days on the device; high contrast and interface size; a PIN lock (the window starts locked, nothing is recorded or typed until the PIN is entered) | `ui_check.py` (157 checks), Rust tests (23) | DONE | `desktop/src-tauri/src/{captions,gate,stats}.rs` |
| T133 | P2 | Desktop (#97): cleaning the text with a local language model (an optional 100–300 MB download) and translation to another language (an optional model); unlocking with Windows Hello | Needs a model runner in the desktop app (a C++ build on every platform) and a pinned model source; not started | TODO | — |
| T134 | P1 | Desktop (#97): noise removal of the microphone (optional) | A pure-Rust noise suppressor in the capture path; not started | TODO | — |
| T135 | P0 | Desktop (#115, 1.1.2): the paste key on Windows with a non-Latin keyboard layout (the error "you tried to simulate invalid input"); "character by character" insertion; the smart switch that tries the other methods when the chosen one fails | Unit test of the method order; the Windows install is tested by the owner (no Windows machine here) | DONE in code, owner test pending | `4b054f0` |
| T136 | P1 | Desktop (#117, 1.1.2): live typing corrects what it already typed (a correction or the beam-4 final pass erases the differing part and types again) and does not insert the text a second time at the end | Unit test of the typing bookkeeping; X11 insertion by the Linux self-test | DONE | `4b054f0` |
| T137 | P1 | Desktop (#116, #118, 1.1.2): a command word is a command only where it can be one (not at the start of the text, not after "the"/"say"/a number, not "three dots"); the final pass repeats the commands acted on while speaking; question mark, exclamation mark, colon; the user's own spoken phrases; numbers as digits or words (fa/en/ru) | Unit tests; a synthesised English clip through the real app ("Hello world comma … new line …" → the expected text and line break) | DONE | `4b054f0`, `40f97cd` |
| T138 | P1 | Desktop (#111, 1.1.2): Pause and Cancel of a model download react at once (the grid was rebuilt for every progress message and swallowed the click); download timeouts | `ui_check.py`; a download on the owner's machine | DONE in code, owner test pending | `4b054f0` |
| T139 | P1 | Desktop (#110, 1.1.2): fonts by language — the interface font follows the interface language (Persian: Vazirmatn, English: Inter, Russian: the system font) and each transcript paragraph uses the font of its own language | `ui_check.py` (options per language, the paragraph's font) | DONE | `4b054f0` |
| T140 | P0 | Desktop (#124, #125, 1.1.2): in Settings the button becomes "Update now" when a release is found, shows the download, installs and restarts (Windows); Linux and macOS open the release page | `ui_check.py`; the real install on Windows is tested by the owner | DONE in code, owner test pending | `4b054f0` |
| T141 | P1 | Release (1.1.2): Linux, Windows and macOS (a universal `.dmg`); `downloads.json` for the download page | The release workflow's macOS job (unit tests on macOS, the app starts); no manual check on a Mac | IN_PROGRESS (branch merged, the release is cut after the test loop) | `4b054f0` |
| T142 | P1 | Desktop (#109, #112, #113, #114, #119, 1.1.2): popups never clipped or covered; "you have the latest version" in green; the wizard title's animation shows nothing ahead of the reveal; the microphone row redesigned; the collapsed rail redesigned | `ui_check.py` | DONE | `c3064d7` (merge of `ui-polish`) |
| T143 | P1 | Desktop (#128, #129, #131, 1.1.2): subtitles visible in fullscreen; a cue's context menu (edit, delete, merge, play from here); a player with custom controls and a mini player | `ui_check.py` | DONE | `2e1dbb1` (merge of `subs-player`); real-video playback not exercised here (the sandbox Chromium has no H.264) |
| T144 | P0 | Site (#120, #121): the owner's landing page replaces the browser app at the root (OS detection, per-OS download links, unreleased platforms "coming soon", stale service workers cleaned); the browser app stays under `/web/` unlisted | `tests/web/t_landing.py`, live check after the deploy | DONE | `bab896b`, `b60d3f7`, live 2027-01-01 17:35 UTC; `t_landing.py` 105/105 against the live site |
| T145 | P1 | Telegram (#126): new messages are noticed within minutes (the waiter re-arms itself every nine minutes) | Observed response time | DONE | — |
| T146 | P0 | Desktop (#117, #133, #137-2, 1.1.2): live typing keeps the text of the user's application equal to the transcript the window shows — a correction, a command, a time mark or the final pass erases only what differs and types it again; the window steps aside when a live session starts from it or while it is active | `live.rs` unit tests (the key stream of a correction, line breaks, Persian letters); the real app on Linux with a text box as the target: the typed text equals the final transcript for 7 clips, including a 189-character correction and a session started from the window | DONE in code, owner test on Windows pending | `1696b7c` |
| T147 | P1 | Desktop (#136, 1.1.2): *Pause music while recording* (Windows): every player that is playing is paused when a recording starts and plays again when it ends; nothing is touched when nothing is playing | `cargo check` of the module against the Windows target; the toggle in `ui_check.py`; could not be run on Windows here | DONE in code, owner test pending | `1696b7c` |
| T148 | P0 | Site (#136): the release workflow stores `downloads.json` in the repository root so the download page reads it from the site itself (no API quota); a commit message with "[skip ci]" made Cloudflare Pages skip the deploy, so the marker is gone | The workflow file; the first release that uses it is 1.1.2 | DONE in code (checked with the 1.1.2 release) | `1696b7c` |
| T149 | P0 | Desktop (1.1.2): an independent tester's pass over every section (real app on Linux and the headless mock) and the fixes of its findings: Word export registered in the app, recordings' length, 'To Studio' after a question, live typing's window returns after the recording and waits for its last key, captions overlay may listen (capability), edited text in SRT/VTT/JSON, Russian layout and plurals, Cyrillic Inter, PIN messages, cues by sentences, models by language, update errors | `ui_check.py` 329/329; Rust 48/48; the real app: Word file written and valid, voice lengths, captions overlay text, the window back after a live session, live typing equal on 3 clips | DONE in code, owner test on Windows pending | `99c2896`, `ba21248`, `171fe5b |
| T150 | P0 | Site (#139): the page does not scroll sideways on a phone (checked at 320–768 px in three languages); the browser app is the web version at `/web/` (old `/app/` links redirect), linked from the menu and named in llms.txt | `t_landing.py` 105/105 locally and on the live site; a Playwright audit of the widths | DONE | `3d9502e`, `5a3acac` |
