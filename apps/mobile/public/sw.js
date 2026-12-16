// Opening pages you have looked at stay readable when ChessTwin isn't running. Everything comes from the server
// whenever it answers; the saved copy is only a fallback. Registered only where there are no accounts (lib/offline.ts).
const NAME = 'chesstwin-offline-1';
const KEEP = [/^\/session$/, /^\/players$/, /^\/players\/[^/]+$/, /^\/players\/[^/]+\/(opening-page|opening-library)$/];
const FILE = /\.(js|css|ttf|png|json|wasm|ico)$/;

self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));

self.addEventListener('fetch', (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== location.origin) return;
  const page = e.request.mode === 'navigate';
  if (!page && !FILE.test(url.pathname) && !KEEP.some((r) => r.test(url.pathname))) return;
  const key = page ? '/' : e.request;
  e.respondWith(
    (async () => {
      const cache = await caches.open(NAME);
      try {
        const r = await fetch(e.request);
        if (r.ok && (!page || (r.headers.get('content-type') || '').startsWith('text/html'))) e.waitUntil(cache.put(key, r.clone()));
        return r;
      } catch (err) {
        const saved = await cache.match(key);
        if (saved) return saved;
        throw err;
      }
    })(),
  );
});
