// Opening pages you have looked at stay readable when ChessTwin isn't running. Everything comes from the server
// whenever it answers; the saved copy is only a fallback. Where people sign in it is registered as /sw.js?push, only
// after turning alerts on, and then keeps nothing (lib/offline.ts, lib/push.ts).
const OFFLINE = !new URL(self.location.href).searchParams.has('push');
const NAME = 'chesstwin-offline-1';
const KEEP = [/^\/session$/, /^\/players$/, /^\/players\/[^/]+$/, /^\/players\/[^/]+\/(opening-page|opening-library)$/];
const FILE = /\.(js|css|ttf|png|json|wasm|ico)$/;

self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));

self.addEventListener('fetch', (e) => {
  const url = new URL(e.request.url);
  if (!OFFLINE || e.request.method !== 'GET' || url.origin !== location.origin) return;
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

self.addEventListener('push', (e) => {
  let m = {};
  try {
    m = e.data.json();
  } catch {}
  // Every push must show something, or Safari takes the permission away.
  e.waitUntil(self.registration.showNotification(m.title || 'ChessTwin', { body: m.body || '', icon: '/icon-192.png', data: { url: m.url || '/' } }));
});

self.addEventListener('notificationclick', (e) => {
  e.notification.close();
  const url = new URL(e.notification.data?.url || '/', self.location.origin);
  if (url.origin !== self.location.origin) return;
  e.waitUntil(
    (async () => {
      const open = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
      // Never take over a page with a game on it.
      const free = open.find((c) => !/^\/(live|t\/|g\/)/.test(new URL(c.url).pathname) && 'navigate' in c);
      try {
        if (free) return void (await (await free.navigate(url.href))?.focus());
      } catch {}
      await self.clients.openWindow(url.href);
    })(),
  );
});
