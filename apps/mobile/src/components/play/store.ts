// The running game and the finished games still waiting to be saved, kept on this device per account and player.
// A finished game is put in the queue before the running game is cleared, so a closed tab, a reload or a lost
// connection never loses it; the server ignores a second copy (client_id).

import { useEffect, useSyncExternalStore } from 'react';
import { AppState, Platform } from 'react-native';

import { ApiError } from '@/lib/api';
import { isTransient, playApi, type NewTwinGame, type TwinGame } from '@/lib/api-play';
import { toSaved, type GameSetup, type LiveGame } from '@/lib/clock';
import { loadItem, saveItem } from '@/lib/storage';

const PREFIX = 'repertoire-coach:play';
export const scope = (account: string | null, username: string) => `${account ?? ''}:${username.trim().toLowerCase()}`;

/** This page, to notice when another tab takes the game over. */
export const PAGE_ID = newId();

export function newId(): string {
  const c = globalThis.crypto;
  if (c?.randomUUID) return c.randomUUID();
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}${Math.random().toString(36).slice(2, 10)}`;
}

// Read through memory, so the app also works (until a reload) where storage is turned off.
const memory = new Map<string, unknown>();
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((f) => f());

function read<T>(key: string): T | null {
  if (memory.has(key)) return memory.get(key) as T | null;
  let v: T | null = null;
  try {
    v = JSON.parse(loadItem(key) ?? 'null') as T | null;
  } catch {}
  memory.set(key, v);
  return v;
}

function write(key: string, v: unknown) {
  memory.set(key, v);
  saveItem(key, v == null ? null : JSON.stringify(v));
  emit();
}

if (Platform.OS === 'web' && typeof window !== 'undefined') {
  window.addEventListener('storage', (e) => {
    if (e.key && !e.key.startsWith(PREFIX)) return;
    if (e.key) memory.delete(e.key);
    else memory.clear();
    emit();
  });
}

function subscribe(f: () => void) {
  listeners.add(f);
  return () => {
    listeners.delete(f);
  };
}

/* ------------------------------------------------------------------ the running game */

const liveKey = (s: string) => `${PREFIX}:live:${s}`;

export function loadLive(s: string): LiveGame | null {
  const g = read<LiveGame>(liveKey(s));
  return g && g.v === 1 ? g : null;
}

export const saveLive = (s: string, g: LiveGame | null) => write(liveKey(s), g && { ...g, owner: PAGE_ID });
export const useLive = (s: string) => useSyncExternalStore(subscribe, () => loadLive(s), () => null);

/* ------------------------------------------------------------------ finished games to save */

export interface Queued {
  game: NewTwinGame;
  at: number;
  /** The server refused it (not a connection problem): not retried by itself, but never dropped either. */
  refused?: string;
}

const queueKey = (s: string) => `${PREFIX}:queue:${s}`;
const EMPTY: Queued[] = [];
export const loadQueue = (s: string): Queued[] => read<Queued[]>(queueKey(s)) ?? EMPTY;
export const useQueue = (s: string) => useSyncExternalStore(subscribe, () => loadQueue(s), () => EMPTY);

function setQueue(s: string, q: Queued[]) {
  write(queueKey(s), q.length ? q : null);
}

export function enqueue(s: string, g: LiveGame) {
  const game = toSaved(g);
  if (!loadQueue(s).some((q) => q.game.client_id === game.client_id)) setQueue(s, [...loadQueue(s), { game, at: Date.now() }]);
}

export function dropQueued(s: string, clientId: string) {
  setQueue(s, loadQueue(s).filter((q) => q.game.client_id !== clientId));
}

/** Try a refused game once more. */
export function retryQueued(s: string, clientId: string) {
  setQueue(s, loadQueue(s).map((q) => (q.game.client_id === clientId ? { ...q, refused: undefined } : q)));
}

/** Saved during this visit: client_id -> the server's game. */
const saved = new Map<string, TwinGame>();
export const useSaved = (clientId: string) => useSyncExternalStore(subscribe, () => saved.get(clientId) ?? null, () => null);

const busy = new Map<string, Promise<boolean>>();

/** Save everything waiting (one run at a time). True when nothing is left to retry. */
export function flush(s: string, username: string, onSaved?: (g: TwinGame) => void): Promise<boolean> {
  const running = busy.get(s);
  if (running) return running.then(() => flushOnce(s, username, onSaved));
  return flushOnce(s, username, onSaved);
}

function flushOnce(s: string, username: string, onSaved?: (g: TwinGame) => void): Promise<boolean> {
  const running = busy.get(s);
  if (running) return running;
  const run = (async () => {
    for (const q of loadQueue(s)) {
      if (q.refused) continue;
      const id = q.game.client_id;
      try {
        const g = await playApi.save(username, q.game).catch((e) => {
          // The real game a second chance came from was deleted meanwhile: save it without that link.
          if (e instanceof ApiError && e.status === 404 && q.game.source_game_id != null) return playApi.save(username, { ...q.game, source_game_id: null });
          throw e;
        });
        saved.set(id, g);
        dropQueued(s, id);
        onSaved?.(g);
      } catch (e) {
        // Signed out or the player is gone for now: keep it and try again later, like a lost connection.
        const later = isTransient(e) || (e instanceof ApiError && [401, 403, 404].includes(e.status));
        if (later) return false;
        const why = e instanceof Error ? e.message : String(e);
        setQueue(s, loadQueue(s).map((x) => (x.game.client_id === id ? { ...x, refused: why } : x)));
      }
    }
    return true;
  })().finally(() => busy.delete(s));
  busy.set(s, run);
  return run;
}

/** Keeps trying to save what is waiting: now, with growing pauses, when back online and when the app is reopened. */
export function useFlush(s: string, username: string, onSaved: (g: TwinGame) => void) {
  const queue = useQueue(s);
  const waiting = queue.filter((q) => !q.refused).length;
  useEffect(() => {
    if (!waiting) return;
    let off = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let wait = 2000;
    const go = async () => {
      clearTimeout(timer);
      const ok = await flush(s, username, onSaved);
      if (off || ok) return;
      clearTimeout(timer);
      timer = setTimeout(go, wait);
      wait = Math.min(60_000, wait * 2);
    };
    void go();
    const sub = AppState.addEventListener('change', (st) => {
      if (st === 'active') void go();
    });
    if (Platform.OS === 'web') window.addEventListener('online', go);
    return () => {
      off = true;
      clearTimeout(timer);
      sub.remove();
      if (Platform.OS === 'web') window.removeEventListener('online', go);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [s, username, waiting]);
}

/* ------------------------------------------------------------------ small settings */

const DOTS = `${PREFIX}:dots`;
export const loadDots = () => loadItem(DOTS) !== '0';
export const saveDots = (on: boolean) => saveItem(DOTS, on ? null : '0');

const SETUP = `${PREFIX}:setup`;
export type Prefs = Partial<Pick<GameSetup, 'mode' | 'tc'>> & {
  custom?: import('@/lib/api').CustomTwin; color?: 'white' | 'black' | 'random' };
export function loadPrefs(): Prefs {
  try {
    return (JSON.parse(loadItem(SETUP) ?? '{}') as Prefs) ?? {};
  } catch {
    return {};
  }
}
export const savePrefs = (p: Prefs) => saveItem(SETUP, JSON.stringify(p));
