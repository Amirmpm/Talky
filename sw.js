// Talky v3 service worker.
// 1) COOP/COEP/CORP fallback for hosts that cannot send those headers (Cloudflare Pages sends them via
//    _headers; this keeps SharedArrayBuffer / multi-threaded wasm working anywhere else).
// 2) App shell cache for offline use: network-first for same-origin files (a deploy is picked up at once),
//    cache when offline. Model files are handled by the page itself (verified, persisted in Cache Storage
//    "talky-models-v3") and never touched here.
const VER = "talky-v3";
const SHELL = ["./", "./index.html", "./manifest.webmanifest", "./favicon.svg", "./css/app.css",
  "./js/theme.js", "./js/app.js", "./js/engine.js", "./js/recorder.js", "./js/resampler-worklet.js", "./js/transcript.js", "./js/models.js", "./js/store.js", "./js/i18n.js",
  "./wasm/tinyasr.wasm", "./wasm/tinyasr-relaxed.wasm", "./wasm/tinyasr-mt.wasm", "./wasm/tinyasr-mt-relaxed.wasm",
  "./fonts/Vazirmatn-var.woff2", "./fonts/Inter-var.woff2", "./assets/logo.png", "./assets/icon-192.png"];

self.addEventListener("install", ev => {
  ev.waitUntil(caches.open(VER).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()).catch(() => self.skipWaiting()));
});
self.addEventListener("activate", ev => {
  ev.waitUntil(caches.keys()
    .then(ks => Promise.all(ks.filter(k => /^talky-v\d+$/.test(k) && k !== VER).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", ev => {
  const r = ev.request;
  if (r.cache === "only-if-cached" && r.mode !== "same-origin") return;
  const url = new URL(r.url), same = url.origin === self.location.origin;
  const isModel = url.pathname.includes("/models/");
  if (same && r.method === "GET" && !isModel) {
    ev.respondWith((async () => {
      const c = await caches.open(VER);
      try {
        const res = await fetch(r);
        if (res && res.ok && res.type === "basic") c.put(r, res.clone());
        return res;
      } catch {
        const hit = await c.match(r, { ignoreSearch: true });
        if (hit) return hit;
        if (r.mode === "navigate") { const idx = await c.match("./index.html"); if (idx) return idx; }
        return new Response("offline", { status: 503, headers: { "Content-Type": "text/plain" } });
      }
    })());
    return;
  }
  ev.respondWith(fetch(r).then(res => {
    if (res.status === 0) return res;
    const h = new Headers(res.headers);
    h.set("Cross-Origin-Opener-Policy", "same-origin");
    h.set("Cross-Origin-Embedder-Policy", "require-corp");
    h.set("Cross-Origin-Resource-Policy", "cross-origin");
    return new Response(res.body, { status: res.status, statusText: res.statusText, headers: h });
  }));
});
