import { Platform, Share } from 'react-native';

import { API_URL } from './api';

const WEB = Platform.OS === 'web' && typeof window !== 'undefined';

/** The address of a shared page. In the phone app that is the server's own address. */
export const linkTo = (path: string) => `${WEB ? window.location.origin : API_URL}${path}`;

/** Links from a copy running on someone's own computer open only there. */
export const onlyHere = () => /^https?:\/\/(localhost|127\.|0\.0\.0\.0|\[::1\])/.test(linkTo('/'));

/** In the phone app, a copy on a computer nearby: its links work for phones on the same network. */
export const onlyNearby = () => /^https?:\/\/(192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.)/.test(linkTo('/'));

/** The phone's share sheet where there is one, otherwise the clipboard. Returns what happened. */
export async function shareLink(url: string, text: string): Promise<'shared' | 'copied' | 'cancelled'> {
  if (!WEB) return (await Share.share({ message: `${text} ${url}` })).action === Share.sharedAction ? 'shared' : 'cancelled';
  if (navigator.share && navigator.maxTouchPoints > 0) {
    try {
      await navigator.share({ title: 'ChessTwin', text, url });
      return 'shared';
    } catch (e) {
      if ((e as Error).name === 'AbortError') return 'cancelled';
    }
  }
  await navigator.clipboard.writeText(url);
  return 'copied';
}

const CODE = /^([2-9A-HJ-NP-TV-Z]{8}|[2-9A-HJ-NP-TV-Z]{12})$/;

/** The twin's code in a link or in something typed ("K7M2 X9QP"), or null. */
export function codeIn(text: string): string | null {
  const link = /\/t\/([A-Za-z0-9]+)(?:[/?#]|$)/.exec(text);
  const code = (link ? link[1] : text).replace(/[\s–-]/g, '').toUpperCase();
  return CODE.test(code) ? code : null;
}
