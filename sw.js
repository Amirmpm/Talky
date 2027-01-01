// Talky — service-worker cleanup for the site root.
// The browser app that used to live at this address registered a worker with scope "/" that cached its
// files in caches named "talky-*" (the app shell, and the downloaded models). The address is now the
// download page and the app lives under /app/ with its own worker (app/sw.js, scope /app/).
// This worker is only installed once, when a browser that still has the old one asks for /sw.js:
//   1. it deletes every cache whose name starts with "talky-";
//   2. it unregisters itself;
//   3. it reloads the pages it controls once, so a cached copy of the old app is never shown again.
// It caches nothing and answers no request itself.
const CACHE_PREFIX = "talky-";

async function deleteTalkyCaches() {
  const keys = await caches.keys();
  return Promise.all(keys.filter(k => k.startsWith(CACHE_PREFIX)).map(k => caches.delete(k)));
}

self.addEventListener("install", () => self.skipWaiting());

self.addEventListener("activate", ev => ev.waitUntil((async () => {
  await deleteTalkyCaches();
  await self.clients.claim();
  await self.registration.unregister();
  // one reload of every page in scope (the page itself asked for this address; a reload shows the
  // new content instead of whatever the old worker served from its cache)
  const clients = await self.clients.matchAll({ type: "window" });
  await Promise.all(clients.map(c => typeof c.navigate === "function" ? c.navigate(c.url.split("#")[0]).catch(() => null) : Promise.resolve()));
  // the old worker may still have been writing into a cache while it was being replaced: sweep once more
  await new Promise(resolve => setTimeout(resolve, 3000));
  await deleteTalkyCaches();
})()));
