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

## Phase 5 — Android

| ID | Pri | Task | Acceptance criteria | Status | Evidence / commit |
|---|---|---|---|---|---|
| T50 | P1 | Android app (Kotlin + Rust core via JNI): record, local inference, model mgmt, edit, copy/share, word playback, permissions | APK builds; features tested (emulator if feasible, else documented) | DONE (APK built in CI) / device test pending | `core/talky-jni` (21 JNI functions; 11 unit + 6 integration tests green on the real models) and `android/` (Kotlin, Views: record, live transcript, word playback, language auto-detection, models, settings fa/en, copy/share). GitHub Actions (`android.yml`, green on `c1093b4`): Rust tests + Android cross-checks, then `gradlew assembleRelease` with the NDK → unsigned release APK. Not run on a device or emulator (`docs/engineering/ANDROID.md` §5) |
| T51 | P2 | Android extras: Quick Settings tile, notification action, shortcut | Implemented or limitation documented | DONE (limitation documented) | Not implemented: the app records only while its screen is in the foreground (no foreground service, so no tile, notification action or shortcut); the limitation is documented in `docs/engineering/ANDROID.md` and `android/README.md` |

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
