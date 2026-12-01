// Getting a PGN out of the app: copy, save as a file, or open a site's analysis board with it.

import { Linking, Platform, Share } from 'react-native';

/** True if the text is on the clipboard. Also works on plain http pages, where the clipboard API is missing. */
export async function copyText(text: string): Promise<boolean> {
  if (Platform.OS !== 'web') return false;
  try {
    if (globalThis.navigator?.clipboard) {
      await globalThis.navigator.clipboard.writeText(text);
      return true;
    }
  } catch {}
  const el = document.createElement('textarea');
  try {
    el.value = text;
    el.setAttribute('readonly', '');
    el.style.position = 'fixed';
    el.style.opacity = '0';
    document.body.appendChild(el);
    el.select();
    return document.execCommand('copy');
  } catch {
    return false;
  } finally {
    el.remove();
  }
}

/** A .pgn file on the web; the share sheet (which can save files and copy) on a phone. */
export async function savePgn(text: string, filename: string): Promise<void> {
  if (Platform.OS !== 'web') {
    await Share.share({ message: text, title: filename });
    return;
  }
  const url = URL.createObjectURL(new Blob([text], { type: 'application/x-chess-pgn' }));
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

export const SITES = {
  lichess: {
    name: 'Lichess',
    url: 'https://lichess.org/paste',
    steps: 'Paste into the PGN box and press “Import game”. Tick “Request a computer analysis” first if you want theirs.',
  },
  chesscom: {
    name: 'Chess.com',
    url: 'https://www.chess.com/analysis',
    steps: 'Paste into the “Load from FEN/PGN(s)” box and press “Add game(s)” (or “Load”).',
  },
} as const;
export type Site = keyof typeof SITES;

/** Copies the PGN, then opens the site in a new tab. */
export async function openIn(site: Site, text: string): Promise<{ copied: boolean; opened: boolean }> {
  const { url } = SITES[site];
  if (Platform.OS !== 'web') {
    const r = await Share.share({ message: text });
    if (r.action === Share.dismissedAction) return { copied: false, opened: false };
    await Linking.openURL(url);
    return { copied: true, opened: true };
  }
  const copied = await copyText(text);
  const w = window.open(url, '_blank');
  if (w) w.opener = null;
  return { copied, opened: !!w };
}
