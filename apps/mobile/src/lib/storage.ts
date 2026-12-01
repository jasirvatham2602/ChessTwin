// Small settings kept between visits: browser storage on the web, and the same API on iOS and Android
// (expo-sqlite provides it; this import does nothing on the web).
import 'expo-sqlite/localStorage/install';

export function loadItem(key: string): string | null {
  try {
    return globalThis.localStorage?.getItem(key) ?? null;
  } catch {
    return null; // private browsing, or storage turned off
  }
}

export function saveItem(key: string, value: string | null) {
  try {
    if (value === null) globalThis.localStorage?.removeItem(key);
    else globalThis.localStorage?.setItem(key, value);
  } catch {}
}
