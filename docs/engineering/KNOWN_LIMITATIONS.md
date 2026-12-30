# Talky — Known Limitations

Honest list of limitations of the current product. Updated as limitations are fixed or discovered.

## Engine (upstream TinyASR)
- Streaming text is greedy; accuracy of live partials is lower than the final committed text (engine design).
- `worker-src` uses `BEAM = 1` (greedy) for re-decodes and file transcription — the official demo default (beam 4 is ~20% slower in wasm).
- One language per recognition; code-switched speech is handled inside a pack only where the model supports it (e.g. fa v2 keeps English words).

## Browser / deployment
- Cloudflare Pages returns `index.html` with HTTP 200 for missing files (SPA fallback); the model downloader must validate content (magic bytes), never trust status 200.
- Cache Storage (models) and IndexedDB (recordings) can be evicted by the browser under storage pressure; Talky requests persistent storage but cannot guarantee it.
- Cross-origin isolation (multi-threaded wasm) depends on COOP/COEP headers; on hosts that cannot send them the service-worker fallback is used, and on browsers without SharedArrayBuffer the engine runs single-threaded.

## Talky v2 baseline defects (found in audit, being fixed)
- Microphone tracks / AudioContext are not released on stop (F-1).
- Full transcript DOM rebuild on every engine event (F-2).
- No word-level playback (F-3).
