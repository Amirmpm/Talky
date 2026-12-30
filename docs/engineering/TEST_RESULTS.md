# Talky — Test Results

All numbers are from the machine/runtime stated in each section. "Verified" means the test ran and its output is recorded here.

| Date | Test | Runtime | Result | Evidence |
|---|---|---|---|---|
| 2026-12-31 | Production serves baseline commit | curl (sandbox) | PASS — live `index.html` sha256 == repo `3e8bc18` | EXECUTION_LOG §1 |
| 2026-12-31 | COOP/COEP/CORP headers on production | curl | PASS (both talky.kanar.ir and talky-ddm.pages.dev) | EXECUTION_LOG §1 |
| 2026-12-31 | Engine parity vs upstream | sha256 / diff | PASS — wasm ×4 identical; `threads-src`, `helper-src`, `lid-src` identical; `worker-src` +6 documented lines | EXECUTION_LOG §4 |
