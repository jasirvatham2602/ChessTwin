import Constants, { ExecutionEnvironment } from 'expo-constants';
import * as Crypto from 'expo-crypto';
import * as WebBrowser from 'expo-web-browser';

import { API_URL, request, type SignedIn } from './api';

// Google in the phone app: the phone's own secure window signs in and comes back with a code that works once, for a
// minute, and only together with a secret that never left this app. The Google password never passes through here.

const BACK = 'repertoirecoach://signed-in';

export const GOOGLE_IN_APP = true;
/** Expo Go can't receive the way back, because that address belongs to the installed app. */
export const NEEDS_BUILD = Constants.executionEnvironment === ExecutionEnvironment.StoreClient;

const WHY: Record<string, string> = {
  invite: 'This server needs an invite for new accounts. Create yours on the website first.',
  full: 'This server isn’t taking new accounts right now. Try again tomorrow.',
  off: 'Google sign-in isn’t set up on this server.',
};

export async function googleInApp(): Promise<'done' | 'cancelled'> {
  const verifier = Array.from(await Crypto.getRandomBytesAsync(32), (b) => b.toString(16).padStart(2, '0')).join('');
  const challenge = (await Crypto.digestStringAsync(Crypto.CryptoDigestAlgorithm.SHA256, verifier, { encoding: Crypto.CryptoEncoding.BASE64 })).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const r = await WebBrowser.openAuthSessionAsync(`${API_URL}/auth/google/app?challenge=${challenge}`, BACK);
  if (r.type !== 'success') return 'cancelled';
  const back = Object.fromEntries((r.url.split('?')[1] ?? '').split('#')[0].split('&').map((x) => x.split('=').map(decodeURIComponent)));
  if (back.error === 'cancelled') return 'cancelled';
  if (!back.code) throw new Error(WHY[back.error] ?? 'Google sign-in didn’t work. Please try again.');
  await request<SignedIn>('/auth/google/redeem', { method: 'POST', body: JSON.stringify({ code: back.code, verifier }) });
  return 'done';
}
