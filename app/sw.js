// Talky v3 service worker (Performance-optimized) — of the browser app under /app/ only (its scope is /app/).
// The root /sw.js is a one-time cleanup of the worker that used to live there.
// 1) COOP/COEP/CORP fallback for hosts that cannot send those headers.
// 2) Instant load caching:
//    - Navigation (HTML): network-first (picks up deploys immediately, offline fallback).
//    - Immutable fonts/wasm: cache-first (0ms load).
//    - JS/CSS/images: stale-while-revalidate (instant 0ms paint + quiet background refresh).
const VER = "talky-v9";
const SHELL = ["./", "./index.html", "./manifest.webmanifest", "./css/app.css", "./css/shell.css", "./assets/ghost_main.webp", "./assets/ghost_mini.webp", "./assets/loading.webp",
  "./js/theme.js", "./js/app.js", "./js/engine.js", "./js/recorder.js", "./js/resampler-worklet.js", "./js/transcript.js", "./js/models.js", "./js/store.js", "./js/i18n.js", "./js/shell-i18n.js",
  "./fonts/Vazirmatn-var.woff2", "./fonts/Inter-var.woff2", "../assets/logo.png", "../assets/icon-192.png"];

// every file of the shell fetched afresh (past the browser's HTTP cache) into the shell's cache; a file
// that cannot be fetched keeps its cached copy. The models' cache (talky-models-v3) is never touched here.
async function refreshShell() {
  const c = await caches.open(VER);
  await Promise.all(SHELL.map(u => fetch(u, { cache: "reload" }).then(res => res && res.ok && res.type === "basic" ? c.put(u, res) : null).catch(() => null)));
}
self.addEventListener("install", ev => {
  ev.waitUntil(refreshShell().then(() => self.skipWaiting()).catch(() => self.skipWaiting()));
});
// the page asks for a refresh when version.json names a newer build than the one it is showing
self.addEventListener("message", ev => {
  if (ev.data && ev.data.type === "refresh") ev.waitUntil(refreshShell().then(() => ev.source && ev.source.postMessage({ type: "refreshed" })));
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
  if (same && url.pathname.endsWith("/version.json")) { ev.respondWith(fetch(r)); return; }  // always asked of the server
  if (same && r.method === "GET" && !isModel) {
    // 1. HTML navigations: network-first so updates land immediately
    if (r.mode === "navigate") {
      ev.respondWith((async () => {
        const c = await caches.open(VER);
        try {
          const res = await fetch(r);
          if (res && res.ok && res.type === "basic") c.put(r, res.clone());
          return res;
        } catch {
          return (await c.match(r, { ignoreSearch: true })) || (await c.match("./index.html")) || new Response("offline", { status: 503 });
        }
      })());
      return;
    }
    // 2. Immutable fonts & WASM: cache-first for instant 0ms loads
    const isImmutable = /\/(fonts|wasm)\//.test(url.pathname);
    if (isImmutable) {
      ev.respondWith((async () => {
        const c = await caches.open(VER);
        const hit = await c.match(r, { ignoreSearch: true });
        if (hit) return hit;
        const res = await fetch(r);
        if (res && res.ok && res.type === "basic") c.put(r, res.clone());
        return res;
      })());
      return;
    }
    // 3. CSS, JS, assets: stale-while-revalidate (instant paint + background update)
    ev.respondWith((async () => {
      const c = await caches.open(VER);
      const hit = await c.match(r, { ignoreSearch: true });
      const netPromise = fetch(r).then(res => {
        if (res && res.ok && res.type === "basic") c.put(r, res.clone());
        return res;
      }).catch(() => hit);
      return hit || netPromise;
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
