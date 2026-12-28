// One immutable public shell per release. Close old windows before switching versions.
const PREFIX = "eco-mobile-shell-";
const CACHE = PREFIX + "f82f761cddb7b29a";
const FILES = [
  "/mobile/", "/mobile/mobile.css", "/mobile/mobile.js", "/mobile/manifest.webmanifest",
  "/mobile/icon-192.png", "/mobile/icon-512.png",
];

self.addEventListener("install", event => {
  const requests = FILES.map(path => new Request(path, {
    credentials: "omit", redirect: "error", cache: "no-store", mode: "same-origin",
  }));
  event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(requests)));
});

self.addEventListener("activate", event => event.waitUntil((async () => {
  for (const key of await caches.keys()) {
    if (key.startsWith(PREFIX) && key !== CACHE) await caches.delete(key);
  }
  await self.clients.claim();
})()));

self.addEventListener("fetch", event => {
  const req = event.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== self.location.origin || url.search ||
      req.headers.has("Authorization") || req.headers.has("Range") || !FILES.includes(url.pathname)) return;
  event.respondWith((async () => {
    const cached = await caches.match(req, {cacheName: CACHE}).catch(() => null);
    return cached || fetch(req);
  })());
});
