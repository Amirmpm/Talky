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
