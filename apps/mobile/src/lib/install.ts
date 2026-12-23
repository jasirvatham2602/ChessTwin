import { Platform } from 'react-native';
import { useSyncExternalStore } from 'react';

// Installing the site as an app: its own window and icon. Chrome and Edge offer a prompt that a button can open;
// Safari has no such thing, so people get told where the menu is. Imported by app/_layout.tsx, because the browser
// announces the prompt once, soon after the page loads.

interface Prompt extends Event {
  prompt: () => Promise<{ outcome: 'accepted' | 'dismissed' }>;
}

const WEB = Platform.OS === 'web' && typeof window !== 'undefined';
let offer: Prompt | null = null;
let done = false;
const listeners = new Set<() => void>();
const tell = () => listeners.forEach((f) => f());

if (WEB) {
  window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault(); // ours appears on the Settings page instead
    offer = e as Prompt;
    tell();
  });
  window.addEventListener('appinstalled', () => {
    offer = null;
    done = true;
    tell();
  });
}

const standalone = () => WEB && (!!window.matchMedia?.('(display-mode: standalone)').matches || (navigator as { standalone?: boolean }).standalone === true);

/** 'none': it is installed already, or this browser can't. */
export type InstallWay = 'prompt' | 'mac-safari' | 'iphone' | 'android' | 'none';

function way(): InstallWay {
  if (!WEB || done || standalone()) return 'none';
  if (offer) return 'prompt';
  const ua = navigator.userAgent;
  if (/iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1)) return 'iphone';
  if (/Android/.test(ua)) return 'android';
  if (/Macintosh/.test(ua) && /Version\/(1[7-9]|[2-9]\d)[.\d]* Safari/.test(ua)) return 'mac-safari'; // Add to Dock came with Safari 17
  return 'none';
}

const subscribe = (f: () => void) => {
  listeners.add(f);
  return () => void listeners.delete(f);
};
export const useInstall = (): InstallWay => useSyncExternalStore(subscribe, way, () => 'none');

export async function install() {
  const p = offer;
  if (!p) return;
  offer = null; // a prompt can be used once
  const { outcome } = await p.prompt();
  done = outcome === 'accepted';
  tell();
}
