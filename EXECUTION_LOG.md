# Talky — Execution Log

Chronological, append-only. Each entry: date (UTC), task IDs, what was done, evidence, result.
If a run is interrupted, the next run starts from the last entry + `TASKS.md`.

---

## 2026-12-31 — Session 1 (fresh audit)

### §1 Environment & baseline (T00)
- Sandbox: Linux x86_64, 2 vCPU, 7.9 GiB RAM, Node 24.24, Python 3.12, ffmpeg, Playwright CLI (python venv). No `gh`, no `wrangler`, no Chrome binary found initially.
- Cloned `Amirmpm/Talky` (main): 2 commits — `b30693f` Initial commit, `3e8bc18` Talky v2 Studio redesign. Working tree clean → **no uncommitted previous-agent changes**.
- Repo content: single-file app `index.html` (2745 lines, 177,882 B), `wasm/*.wasm` (4 builds), `_headers`, `sw.js`, `manifest.webmanifest`, `serve.py`, `models/README.md`, fonts, assets (2.2 MB images: `empty-state.png` 708 KB, `og-banner.png` 984 KB).
- Production: `https://talky.kanar.ir/` and `https://talky-ddm.pages.dev/` both serve `index.html` sha256 `d4a44af13b709078686d4c24ef62dfe362cf559740285e9e75325021d532a325` == repo HEAD → production == baseline commit `3e8bc18`.
- Production headers verified: `Cross-Origin-Opener-Policy: same-origin`, `Cross-Origin-Embedder-Policy: require-corp`, `Cross-Origin-Resource-Policy: cross-origin`, `X-Content-Type-Options: nosniff`; wasm served as `application/wasm` with `max-age=604800`.
- SPA-fallback trap reproduced live: `GET /models/fa.tzf.gz` → **200 text/html (index.html)**; same for `/wasm/x.wasm`.

### §2 GitHub token verification (T02)
- `GET /user` → login `Amirmpm`. `GET /repos/Amirmpm/Talky` → permissions admin/push true. Scope header: `repo, workflow`. Rate limit 5000/h.
- Token stored only in `~/.config/talky-mission/` (mode 600) outside the repo; git uses a file credential helper, never a token in a remote URL.
- Note: token and Telegram bot token were supplied in a plain chat message → flagged to the user for rotation.

### §3 Telegram (T03)
- `getMe` → bot `@pennttestbot`. `getChat(860835914)` → private chat. Credentials stored outside repo (mode 600). Notifications are one-line Persian.

### §4 Upstream parity audit (T06, part of T12)
- Upstream reference: `dkaraush/tinyasr` @ `c2e03f2` (README: license changed to Apache-2.0 on 2026-12-29; wasm demo rebuilt 2026-12-19).
- **WASM binaries: byte-identical** (sha256) between `Talky/wasm/` and upstream `web/` for all 4 builds.
- **Engine scripts embedded in index.html: byte-identical** to upstream (`threads-src`, `helper-src`, `lid-src`); `worker-src` differs only by the documented `[talky addition]` `unload` handler (6 lines).
- `BEAM = 1` in `worker-src` is **upstream's own demo default** (comment: "greedy, beam 4 is ~20% slower in wasm"), not a Talky change.
- Model manifest: Talky's 37 packs == upstream demo's 37 packs (same order/`mb`). Upstream repo also hosts `en-fa.tzf.gz` (30.1 MB) which the demo does not list.
- Model source: upstream demo loads `../models/` (= GitHub Pages). Talky's order: same-origin `models/` → HuggingFace → GitHub Pages. GitHub Pages files downloaded and hashed: `fa.tzf.gz` 35,815,700 B sha256 `aaec798b…`; `en-ru-uk.tzf.gz` 33,400,935 B `5215d4e6…`; `tinylid.bin.gz` 3,878,012 B; `silero_vad.onnx.gz` 1,936,861 B; `tinypar.tpar.gz` 714,848 B. **HuggingFace returns HTTP 429 to this sandbox** → HF↔GH parity deferred to a CI relay (T13).

### §5 Code findings in Talky v2 (index.html)
- **F-1 (P0) Microphone never released on stop.** `stopMic()` calls `widget.stop()` (disconnects analyser only) but never `closeMic(r)`; MediaStream tracks stay live and the AudioContext stays open. Upstream calls `closeMic(r)`.
- **F-2 (P0) Full DOM rebuild on every engine event.** `streamToProse()` does `p.innerHTML = ""` and rebuilds the whole document for each `partial`/`commit` event, then `syncEditorStats()`; cost grows with transcript length (upstream updates only the open/tail spans and rebuilds frozen text only on commit).
- **F-3 (P0) Word-level playback not implemented.** Engine words carry `start`/`end`; Talky renders plain text (no per-word nodes) and stores `note.words` only for export.
- **F-4 (P1) No `ended`/`mute`/devicechange/visibility handling** on the mic track; UI state can diverge from the real mic state.
- **F-5 (P1) Pause via `track.enabled=false`** keeps the AudioContext/worklet running (fine for ASR silence, but widget/analyser state and `paused` flag are ad hoc).
- **F-6 (P2) Heavy first paint:** 708 KB `empty-state.png` + 432 KB fonts + 177 KB HTML before the app is interactive.
- Recognition pipeline (resampler worklet, LID steps, event handling, file path) is otherwise a faithful copy of upstream.

### §6 Canary deployment (T04)
- Commit `8b76bd6` "canary: add build marker meta tag" → `git push origin main` accepted.
- Polled production every 15 s: marker `talky-build=canary-20261231-a` visible on `talky-ddm.pages.dev` after ~20 s and on `talky.kanar.ir` after ~50 s; confirmed 3× consecutively on both hosts. Live `index.html` sha256 `322d799cbcd63d373eaa83d6c08c5ea28ec9f2a34e9a9acb8303bcd0be68d7bb` == local file at `8b76bd6`.
- Result: **GitHub push → Cloudflare Pages build → production → live verification works.** Rollback path: `git revert 8b76bd6` + push.
- Telegram: 3 milestone messages delivered (tasks created, GitHub auth, canary deployed).

### §7 Differential harness + speed/accuracy root cause (T10, T11, T12) — 2026-12-31
Harness: `tests/harness/asr_harness.py` (Playwright headless Chromium 1200; both apps served locally with COI headers from `scripts/coi_server.py`; the SAME local model files, no network). It records raw worker events, the page's raw word array, the rendered text and timings separately. Machine: sandbox 2 vCPU / 7.9 GiB (worst case for a 2-thread engine; relative numbers matter).

**Accuracy parity (file path):** `jfk16k.wav` (11 s English), pack `en-ru-uk`, lang `en`, 3 runs: demo and Talky produce the **identical** final transcript and identical raw words. (Expected: the engine, wasm and model bytes are identical.) HF-vs-GitHub-Pages model byte parity is still open (T13: HF returns 429 to the sandbox → CI relay).

**Speed root cause (measured):**
| run (model pre-loaded, transcription window) | demo | talky v2 |
|---|---|---|
| engine worker CPU | 560 ms | 480 ms |
| helper thread CPU | 440 ms | 460 ms |
| GPU-process compositor (VizCompositorThread) CPU | **10 ms** | **900 ms** |
| wall time file→done | 0.64 s | 1.03 s |
| engine RTF reported by the library | 17× | 10× |

The engine does the same work in both apps; in Talky it is starved by the **compositor thread, which runs at ~100 % of one core even while the page is idle** (2900 ms per 3 s idle; demo: 0; Talky with `body{display:none}`: 0). Cause: always-on infinite CSS animations in v2 — `recordAura` / `recordAuraLive` (animated `box-shadow` on the record button: repaints every frame), `logoBreath`, `logoWave`, `dotPulse` (live pill / lang dot), skeleton shimmer. Synthetic test: a 50 % busy-loop on the demo's main thread drops its RTF 17× → 12.5×, confirming that any main-thread/compositor load slows the 2-thread engine on this machine.
Secondary causes: full `innerHTML` rebuild per engine event (F-2), 2.2 MB images + 432 KB fonts + 178 KB HTML on first load (F-6), popover overlaid by the document card (F-7, found when the harness click was intercepted).

### §8 Talky v3 web app (T20–T23, T30, T11 fix) — 2026-12-31
Branch `v3`. The single 178 KB `index.html` became a 31 KB page + ES modules (`js/app.js`, `engine.js`, `recorder.js`, `transcript.js`, `models.js`, `store.js`, `i18n.js`) + `css/app.css`; the four upstream engine script blocks are embedded byte-identically (verified by diff after the rewrite: `threads-src`, `helper-src`, `lid-src` identical; `worker-src` + the documented `unload` handler).
- **Recorder controller** (`recorder.js`): state machine idle→requesting→recording⇄paused→stopping; one owner for MediaStream/AudioContext/worklet/analyser; every exit path (stop, error, track `ended`, watchdog stall) goes through `release()` which stops tracks and closes the context; `mute`/`unmute`, `statechange`, `visibilitychange`, `pageshow`, `devicechange` handled; a watchdog resumes a suspended context and stops with an error after 6 s without audio. The model is loaded **before** `getUserMedia` (a failed model download never opens the microphone). Pause keeps the timeline aligned (silence is pushed, as v2).
- **Incremental renderer** (`transcript.js`): one `<span>` per word created once; commits append only new words; `replace`/`reset` rebuild only the live paragraph (per-paragraph revision counter); partials touch only the small open/tail spans; scroll follows only when the user is at the bottom.
- **Word playback**: click a word → the paragraph's own audio (the exact 16 kHz WAV the model heard) seeks to `start − 0.12 s`, plays, highlights the current word via rAF and stops at `end + 0.08 s`; another click replaces playback.
- **Model store**: decompressed files cached in Cache Storage `talky-models-v3` with a sha256 record; known hashes pinned for fa/en-ru-uk/tinylid/silero/tinypar (verified against GitHub Pages today); magic+size checks before caching; HTTP-Range resume with `.part` entries; corrupted/wrong cache entries self-heal; a source serving a different file under a known name is rejected (`sha256-mismatch`) and only used after explicit user confirmation; persistence status reported as a boolean.
- **UI**: light theme default (dark toggle), no always-on animations (the recording pulse uses transform/opacity only and runs only while recording), real-amplitude waveform canvas (rAF only while recording), onboarding, settings (final pass, keep audio, configurable shortcuts), models manager, library, edit mode that keeps timestamps of untouched paragraphs, drop overlay, offline dot.
**Tests (local, headless Chromium 1200, 2 vCPU):**
| test | result |
|---|---|
| `tests/web/t_mic.py` mic lifecycle (fake device): transcript, tracks ended + contexts closed after stop, 3 quick cycles = 4 getUserMedia/0 live tracks, unexpected `ended` finalizes + informs, pause/resume, model-before-mic | 16/16 |
| `tests/web/t_render.py`: text == raw words at 200/1000/3000/6000 words, one span per word, per-event median 0.02 ms (p95 0.04 ms) independent of length, mutation records ≈0.6/word (linear), replace rebuilds only live paragraph | 19/19 |
| `tests/web/t_models.py`: SPA trap detected + fallback source verified, all-bogus fails without caching, interrupted download keeps `.part` and resumes with `Range: bytes=N-`, resumed sha256 == pinned, cache hit = 0 fetches, corrupted entry replaced, wrong source file rejected, remove, persistence boolean | 11/11 |
| `tests/web/t_idle_cpu.py`: per-thread CPU over 3 s idle | 0 ms all threads (v2: compositor ≈2900 ms) |
| differential harness (demo vs v3, same file/model): RTF | demo 16.1× vs Talky v3 **16.9×** (v2: 10×); identical transcript |

### §9 v3 production deployment (first v3 checkpoint) — 2026-12-31
- Commit `a6dbaed` on `main` → Cloudflare Pages deployed `talky-build=v3.0.0-rc1`; live on `talky.kanar.ir` and `talky-ddm.pages.dev` within ~60 s; live `index.html` sha256 `c672d9f6…` == local (checked 4× on both hosts); `js/*.js` and `css/app.css` served with correct MIME types.
- Live smoke test (headless Chromium against https://talky.kanar.ir/): crossOriginIsolated=true, 2 threads, file transcription of `jfk16k.wav` → identical transcript, RTF **17.5×**, 22 clickable words, word click seeks to the word start and highlights it. HuggingFace answered 429 to this sandbox; the store moved on to the GitHub Pages source (now immediately, without retry backoff) — the fallback path is verified in production.
- Not yet verified in production: microphone path on real hardware (only the fake device in headless Chromium), Persian sample (waiting for the benchmark sample set), final-pass option (T15/T26 pending measurement).

### §10 Desktop app (Tauri 2 + talky-core) — 2026-12-31
- Merged `core/rust` into `main` (`7068e21`): `core/talky-core` (Rust API + C ABI on tinyasr `c2e03f2`, 17 unit + 4 integration tests, clippy-clean, verified locally by the core agent — no CI run exists, see §7).
- Built `desktop/`: Tauri 2 app (`tauri`, `tauri-plugin-global-shortcut`, `tauri-plugin-dialog`, `cpal`, `enigo`, `arboard`, `ureq`+`flate2`+`sha2`) on `talky-core`. Shared UI modules (`js/transcript.js`, `js/i18n.js`, `css/app.css`) are byte-identical copies kept in sync by `desktop/sync.js` (`--check` in CI); the model manifest `desktop/models.json` is generated from `js/models.js` (same packs, same sources, same pinned hashes).
- Build environment: no root, so Tauri's Linux dependencies (WebKitGTK 4.1, GTK 3, libsoup, ALSA, appindicator — 306 debs) were extracted into a user-space sysroot (`desktop/tauri_sysroot.sh`); `desktop/build-linux.sh` compiles against it with `PKG_CONFIG_SYSROOT_DIR`. Two fixes were needed: broken `.so` dev symlinks that point at libraries already installed on the host (relinked to the host copies) and WebKitGTK's compiled-in helper path (a private copy of `libwebkit2gtk-4.1.so.0` with the 40-byte path patched to a user-space directory; test environment only, not shipped).
- Result: `cargo build --release` succeeds, 13.0 MB binary, `cargo clippy --all-targets` clean.
- Headless verification under Xvfb (Pillow screenshots, XTEST key injection through python-xlib), microphone replaced by the documented test hook `TALKY_FAKE_MIC` (a WAV fed at the microphone's pace; the ALSA `file` plugin could not be driven by cpal here):
  - window, onboarding, English/Persian UI switching, Models panel (stored packs shown "Verified", storage, remove → download with progress bar; the re-downloaded `fa.tzf` has sha256 `a80a02ad…`, equal to the pin), Settings panel;
  - global toggle `Ctrl+Alt+R`: start → live transcript while speaking → stop → `recording 1: 11.0s audio, 22 words, lang en: And so my fellow Americans. Ask not what your country can do for you. What you can do for your country.` (identical to the core's file-API output and the web app); a 4.0 s stop gives `And so my fellow American. Ask notes` (the clip is cut mid-word);
  - hold `Ctrl+Alt+Space` for 3 s → `recording 5: 3.0s audio, 5 words … And so my fellow American.`;
  - rebinding through the Settings capture (`Shift+Ctrl+F9`): the new binding records, the old one no longer does; settings persist in `<config>/Talky/settings.json`;
  - each recording writes a 16 kHz mono WAV (352,044 bytes for 11.0 s) under `<data>/Talky/recordings/`; the native save dialog opens; "Insert into app" hides the window and runs the paste sequence (not verified against a second application — none is available here).
- Incidents: the sandbox ran out of disk during the first (debug) build — resolved by deleting unused model files inside cargo's git checkout, the debug target dir and non-code parts of the sysroot (dictionaries, docs, tools); a later `/tmp` cleanup removed the self-hosted runner (`/tmp/runner`), the test home and the WebKit patch directory — the run script now recreates the latter two, the runner was not restarted (it never received a job).
- CI: `.github/workflows/desktop.yml` (sync check → Linux self-test with the fake microphone and xdotool → Linux/Windows/macOS installer builds). Like every other workflow of this repository it has not been dispatched by GitHub Actions yet.

### §11 READMEs, release pipeline, production rc2 — 2026-12-31
- Merged the benchmark tooling branch (`bench/samples`, PR #9: FLEURS/MUSAN sample tooling, `MODEL_PARITY.md`) into `main` and pushed the desktop work (`b532758`, merge `45c9655`).
- Eight new READMEs (ru, ar, es, fr, de, hi, tr, zh) translating the English README; all ten cross-link and every link resolves (checked by script). English and Persian READMEs gained the desktop section with Linux screenshots.
- `.github/workflows/release.yml`: tag-triggered, gated on core tests (real models, sha256-verified), web checks + headless smoke test, the Linux desktop self-test and installer builds for Linux/Windows/macOS + the Android APK; publishes `SHA256SUMS.txt` and a release-notes template that states the builds are unsigned. Defined, not run (Actions queue).
- `448c838` → Cloudflare Pages deployed `talky-build=v3.0.0-rc2` (verified on talky.kanar.ir); `README.ru.md` and `README.zh.md` return HTTP 200 on production; production smoke test (`tests/web/smoke_v3.py`, headless Chromium): 22 words, 22 clickable spans, word playback seeks and stops as expected (the model came from the GitHub Pages mirror because HuggingFace still answers 429 to this sandbox).

### §12 Benchmark on the 20-sample set — 2026-12-31
- Merged `bench/samples` (`6d972fe`): 20 clips with references that were never produced by an ASR model — 10 Persian (FLEURS fa_ir test: 4 natural, 4 hard = MUSAN noise 8 dB / synthetic reverb / fastest row 10.5 chars/s / pauses; 2 public-domain Persian songs from Wikimedia Commons with the published lyrics), 10 English (7 LibriSpeech dev-clean, 1 FLEURS en_us, 2 public-domain songs with timed captions). Provenance and licences: `test-results/samples/README.md`, `metadata.json`.
- Driver run (`tools/ci/benchmark.py` on the `bench` example; beam 1 and 4; raw data `test-results/asr-benchmark-20.json`): natural WER 0.033 (fa 0.037 / en 0.031), hard WER 0.171 (fa 0.232 / en 0.123), songs 0.637 (no output at all for 3 of 4 — confirmed on both the file path and the streaming path: 0 words; the engine's VAD finds no speech in the sustained singing); 54× real time natively; language auto-detection right on 16 of the 18 clips that received a verdict, both Persian songs mis-assigned to English. Beam 4: hard 0.171 → 0.154, clean English slightly worse, ~20 % slower.
- Persian verified in production: `tests/web/smoke_v3.py` against https://talky.kanar.ir with `fa-natural-1.wav` → text identical to the FLEURS reference (14 words, 21.3× real time, 14 clickable spans).
- Independent evaluations: one agent per clip, batches of 3–4 (the session limit of 4 concurrent agents was shared with the Android and sample-set agents), each with its own normalisation and Levenshtein implementation and a provenance check of the reference; results appended to `BENCHMARK_RESULTS.md` §4.

### §13 The Actions queue, the 20-agent evaluation, Android — 2026-12-31
- **Root cause of the "queued forever" jobs:** two independent problems. (1) The repository variable `CI_RUNNER_LINUX` pointed every job at the self-hosted runner (`["self-hosted","linux"]`), which no longer existed after the sandbox cleaned `/tmp`; the variable was deleted and the jobs fall back to `ubuntu-latest`. (2) This repository uses the SHA-256 object format, which `actions/checkout` cannot fetch ("couldn't find remote ref"); every workflow now checks out manually (`git init --object-format=sha256` + fetch). Also: `libxdo-dev` for enigo's X11 backend and `shell: bash` on the Windows runners.
- **Green in GitHub Actions after the fix:** `Web CI` (syntax, shared copies in sync, engine parity against upstream `c2e03f2`); `desktop / Linux self-test` — the release build on a clean runner, launched under Xvfb, a recording started and stopped through the global shortcut with the fake microphone produced the expected transcript. Installer builds for the three desktop platforms and the Android workflow run on every push of their paths; the final state is recorded in `FINAL_REPORT.fa.md` §14 and the Actions page.
- **20 independent evaluations:** one agent per clip, batches of 3–4 (session limit 4), each with its own normalisation/Levenshtein and a provenance check; all 20 agree with the driver's numbers up to tokenisation (`BENCHMARK_RESULTS.md` §4). Two app-side findings were fixed: the desktop LID schedule advanced only on a sure verdict (re-asking every loop iteration), and `bench`'s streaming word counter did not accumulate commits.
- **Android:** `core/talky-jni` (21 JNI functions; 11 unit + 6 integration tests green on the real models) and the Kotlin app (`android/`) merged from PR #10; Kotlin compiled with `kotlinc` 1.9.24 against `android.jar` 34 with 0 errors; no Gradle/NDK build or device run was possible here.
- Sandbox notes: `/tmp` was cleaned twice (models, toolchain caches, the runner, test homes); disk filled during debug builds (debug target dir, model files inside cargo's git checkout); each was resolved and noted where it happened.

## 14. Android in CI, release tag (2026-12-31)
- `android.yml` is green on `c1093b4` after fixing the NDK linker wrapper name (`<triple><api>-clang`): Rust tests on the host and Android cross-checks, then `gradlew assembleRelease` → unsigned release APK (plus the debug APK). The APK has not been run on a device or emulator.
- All CI workflows of the repository are now green on GitHub-hosted runners (`ci-web`, `core-ci`, `desktop`, `android`). Per the owner's decision ("full release after the CI tests"), the tag `v3.0.0` triggers `release.yml`: core tests on the real models → web checks + smoke → Linux self-test and the three installers, Android APK → publication with `SHA256SUMS.txt`. The result is recorded in `FINAL_REPORT.fa.md` §14.
- Build marker of the web app raised to `v3.0.0` (`index.html`), verified on the live site after the Cloudflare Pages deploy.

## 15. Release v3.0.0, issue #11 (2026-12-31)
- **Release.** The tag run failed in the core-tests job: the workflow passed the WAV clip where the engine tests read raw f32 samples. The tag was not moved (no force-push); `release.yml` gained `workflow_dispatch` with the tag name, and three more defects of that workflow were fixed on `main` before the run went green (Android job: `setup-android` installs a package Google removed → the job now mirrors `android.yml`; the Linux self-test expected a `models/` directory the job never had → it downloads and verifies the files itself; the flow-style `targets:` input had been split into two keys so x86_64 was never installed; the per-platform artifact directories were not flattened before checksumming). Run 52862124581 published https://github.com/Amirmpm/Talky/releases/tag/v3.0.0: `.deb`, `.AppImage`, `.exe`, `.dmg`, unsigned `.apk`, `SHA256SUMS.txt` — all five checksums verified after download, APK and `.deb` contents inspected.
- **Finding after the first publication:** `ubuntu-latest` is Ubuntu 26.04 (glibc 2.43); the Linux packages built there need `GLIBC_2.43` and do not start on Ubuntu 24.04 or Debian 13 (seen with `objdump -T` on the binary from the `.deb`). Every Linux runner is now pinned to `ubuntu-24.04` (glibc 2.39) and the release was run again; the assets were replaced in place (the release action overwrites files of the same name). The binary from the published `.deb` was then run in this sandbox (glibc 2.41): ready in 2 s, a recording made through the global shortcut with the fake microphone produced the transcript.
- **Issue #11 (slow startup, models downloaded again).** Measured on production with a persistent browser profile (`tests/web/t_offline_reload.py`): the store already reused the cached models — reload, browser restart and a start with the network cut all became ready in 0.4–0.5 s with no model request, and an offline transcription matched its reference. The slow part was the download path: on a fresh visit `huggingface.co` answers the browser without CORS headers (rate limit), which `fetch()` reports as a network error, and the downloader retried it three times with backoff (≈2.4 s) before the GitHub Pages source; an unreachable host could hold a file for 45 s; the app's own origin, which answers `/models/*` with its HTML page, was asked on every visit. Changes in `js/models.js`: a host that produced no HTTP response is left at once while another source is waiting; no response headers within 10 s → next source; the source that last delivered is tried first; an HTML-answering origin is skipped for a day; aborts before the response headers (which reject with the abort reason, not an `AbortError`) are handled; non-retryable errors were retried on the same source instead of moving on. Result on production: engine ready after 0.7 s on a first visit (3.1–3.7 s before), same persistence results. Store tests 15/15 (three new checks), microphone lifecycle 16/16, smoke test on production unchanged.

