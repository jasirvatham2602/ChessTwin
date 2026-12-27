// Tells the server that the account was used today: once a day, when someone taps, clicks or types. Loading data doesn't
// count, because an open tab keeps doing that by itself. See services/api/app/services/usage.py.
import { useEffect } from 'react';
import { AppState, Platform } from 'react-native';

import { request } from './api';
import { loadItem, saveItem } from './storage';

const RETRY_MS = 60_000;

/** Where a visitor came from: chesstwin.app/?from=reddit. Read once, before the address changes. */
export const cameFrom: string | undefined =
  (Platform.OS === 'web' && typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('from')?.toLowerCase().slice(0, 40)) || undefined;

export function useActiveToday(account: string | null) {
  useEffect(() => {
    if (!account) return;
    const key = `repertoire-coach:active:${account}`; // forgotten together with the account (lib/storage)
    let until = Number(loadItem(key)) || 0;
    let tried = 0;
    const used = () => {
      const now = Date.now();
      // More than a day ahead means this device's clock was changed.
      if ((now < until && until - now < 26 * 3600_000) || now - tried < RETRY_MS) return;
      tried = now;
      request<{ until: number }>('/me/active', { method: 'POST' })
        .then((r) => {
          until = r.until;
          saveItem(key, String(until));
        })
        .catch(() => {}); // never in the way; the next tap tries again
    };
    if (Platform.OS === 'web') {
      window.addEventListener('pointerdown', used, { passive: true });
      window.addEventListener('keydown', used);
      return () => {
        window.removeEventListener('pointerdown', used);
        window.removeEventListener('keydown', used);
      };
    }
    // On a phone, opening the app is something a person does.
    if (AppState.currentState === 'active') used();
    const sub = AppState.addEventListener('change', (s) => s === 'active' && used());
    return () => sub.remove();
  }, [account]);
}

/** The sign-in page was shown to someone. At most once a day per browser, and nothing about them is sent. */
export function useOpened(on: boolean) {
  useEffect(() => {
    if (!on || Platform.OS !== 'web') return;
    const key = 'repertoire-coach:opened';
    const day = new Date().toDateString();
    if (loadItem(key) === day) return;
    saveItem(key, day);
    request('/public/opened', { method: 'POST', body: JSON.stringify({ source: cameFrom }) }).catch(() => {});
  }, [on]);
}

export interface Returned {
  returned: number;
  of: number;
  pct: number | null;
}
export interface Stats {
  since: string;
  today: string;
  accounts: number;
  new_7: number;
  active: { day: number; week: number; month: number };
  week1: Returned;
  month1: Returned;
  days_per_week: { one: number; few: number; most: number };
  daily: { day: string; active: number | null; sign_ups: number }[];
  weeks: { week: string; accounts: number; imported: number; twin: number; played: number; week1: Returned; month1: Returned }[];
  features: { name: string; week: number; month: number }[];
  visits: { opens: number; sign_ups: number; turned_away_day: number; turned_away_full: number; sources: { name: string; opens: number; sign_ups: number }[] };
}

export const stats = () => request<Stats>('/me/stats');
