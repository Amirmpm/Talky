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
