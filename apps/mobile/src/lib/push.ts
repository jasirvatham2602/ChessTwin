import { Platform } from 'react-native';

import { social } from './api-social';
import { loadItem, saveItem } from './storage';

// Alerts that arrive with the site closed. The browser hands out an address and keys; the server sends to it.

const ON = 'repertoire-coach:push'; // whose alerts this browser gets
const WEB = Platform.OS === 'web' && typeof window !== 'undefined';

/** 'install': an iPhone allows alerts only for a site on its home screen. */
export function pushSupport(): 'yes' | 'install' | 'no' {
  if (!WEB) return 'no';
  if ('serviceWorker' in navigator && 'PushManager' in window && typeof Notification !== 'undefined') return 'yes';
  return /iPhone|iPad|iPod/.test(navigator.userAgent) || (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1) ? 'install' : 'no';
}

export const pushOnFor = () => (WEB ? loadItem(ON) : null);

const bytes = (b64: string) => Uint8Array.from(atob(b64.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0));

export async function turnOnPush(username: string, key: string, accounts: boolean) {
  if ((await Notification.requestPermission()) !== 'granted') throw new Error('Your browser is blocking notifications for this site. Allow them in its settings, then try again.');
  // With accounts, this worker only shows alerts and keeps no pages (see public/sw.js).
  await navigator.serviceWorker.register(accounts ? '/sw.js?push' : '/sw.js');
  const worker = await navigator.serviceWorker.ready;
  const old = await worker.pushManager.getSubscription();
  let sub = old;
  try {
    sub = await worker.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes(key) });
  } catch (e) {
    if (!old) throw e;
    await old.unsubscribe(); // made for another server key
    sub = await worker.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes(key) });
  }
  const j = sub!.toJSON();
  const out = await social.addDevice(username, { endpoint: j.endpoint!, p256dh: j.keys!.p256dh, auth: j.keys!.auth, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone });
  saveItem(ON, username);
  return out;
}

/** Stops alerts on this browser. Also when signing out: the next person here must not get them. */
export async function turnOffPush() {
  const whose = pushOnFor();
  if (!WEB || !whose) return;
  saveItem(ON, null);
  const sub = await (await navigator.serviceWorker?.getRegistration())?.pushManager?.getSubscription();
  if (!sub) return;
  await social.dropDevice(whose, sub.endpoint).catch(() => {});
  await sub.unsubscribe();
}
