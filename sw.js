// تاکی Talky v2 service worker.
// 1) COOP/COEP/CORP fallback for hosts that cannot send those headers (Cloudflare Pages sends
//    them via _headers; this keeps SharedArrayBuffer/multi-threaded wasm working anywhere else).
// 2) Precaches the app shell for offline use / instant repeat loads. Model files are handled by
//    the page itself (verified downloads persisted in the "talky-models-v2" cache) — never here.
const VER = "talky-v2";
const SHELL = [
  "./", "./index.html", "./manifest.webmanifest", "./favicon.svg",
  "./wasm/tinyasr.wasm", "./wasm/tinyasr-relaxed.wasm", "./wasm/tinyasr-mt.wasm", "./wasm/tinyasr-mt-relaxed.wasm",
  "./fonts/Vazirmatn-var.woff2", "./fonts/Estedad-var.woff2", "./fonts/Inter-var.woff2",
  "./fonts/Shabnam-Regular.woff2", "./fonts/Shabnam-Bold.woff2",
  "./fonts/NotoSansKhmer.woff2", "./fonts/NotoSansDevanagari.woff2",
  "./assets/logo.png", "./assets/icon-192.png", "./assets/icon-512.png",
  "./assets/empty-state.png", "./assets/og-banner.png",
];

self.addEventListener("install", ev => {
  ev.waitUntil(caches.open(VER).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", ev => {
  ev.waitUntil(caches.keys()
    // only this worker's own old shell caches ("talky-v<version>"); the page's model cache
    // ("talky-models-v2", managed and validated by index.html) must never be touched
    .then(ks => Promise.all(ks.filter(k => /^talky-v\d+$/.test(k) && k !== VER).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", ev => {
  const r = ev.request;
  if (r.cache === "only-if-cached" && r.mode !== "same-origin") return;
  const url = new URL(r.url);
  const same = url.origin === self.location.origin;
  const isModel = url.pathname.includes("/models/");
  // same-origin app files: fresh from the network, cached copy when offline
  if (same && r.method === "GET" && !isModel) {
    ev.respondWith((async () => {
      const c = await caches.open(VER);
      try {
        const res = await fetch(r);
        if (res && res.ok) c.put(r, res.clone());
        return res;
      } catch {
        const hit = await c.match(r, { ignoreSearch: true });
        if (hit) return hit;
        if (r.mode === "navigate") {
          const idx = await c.match("./index.html");
          if (idx) return idx;
        }
        return new Response("offline", { status: 503, headers: { "Content-Type": "text/plain" } });
      }
    })());
    return;
  }
  // everything else (model files incl. cross-origin): pass through with the isolation headers
  ev.respondWith(fetch(r).then(res => {
    if (res.status === 0) return res;  // opaque: as it is
    const h = new Headers(res.headers);
    h.set("Cross-Origin-Opener-Policy", "same-origin");
    h.set("Cross-Origin-Embedder-Policy", "require-corp");
    h.set("Cross-Origin-Resource-Policy", "cross-origin");
    return new Response(res.body, { status: res.status, statusText: res.statusText, headers: h });
  }));
});
