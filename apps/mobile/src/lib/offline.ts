import { Platform } from 'react-native';

/** Keeps opened lessons readable without the server. Never where people sign in: nothing of an account stays behind. */
export async function offlineLessons(on: boolean) {
  if (Platform.OS !== 'web' || process.env.NODE_ENV !== 'production' || !('serviceWorker' in navigator)) return;
  try {
    if (on) {
      await navigator.serviceWorker.register('/sw.js');
      return;
    }
    for (const r of await navigator.serviceWorker.getRegistrations()) {
      const url = (r.active ?? r.waiting ?? r.installing)?.scriptURL ?? '';
      if (!url.endsWith('?push')) await r.unregister(); // the one for alerts keeps no pages
    }
    await forgetOffline();
  } catch {}
}

/** Removes the saved copies, for example when a player's data is deleted. */
export async function forgetOffline() {
  if (Platform.OS !== 'web' || typeof caches === 'undefined') return;
  for (const k of await caches.keys()) if (k.startsWith('chesstwin-offline')) await caches.delete(k);
}
