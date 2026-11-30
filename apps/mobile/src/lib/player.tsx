import { createContext, useContext, useMemo, useState, type ReactNode } from 'react';
import { Platform } from 'react-native';

import type { Color } from './api';

// The analyzed username and global filters. No accounts: the username is all we need.
interface PlayerState {
  username: string | null;
  setUsername: (u: string | null) => void;
  color: Color | undefined;
  setColor: (c: Color | undefined) => void;
  speeds: string[];
  setSpeeds: (s: string[]) => void;
  /** Time range for results and openings: only games from the last N days (undefined = all time). */
  days: number | undefined;
  setDays: (d: number | undefined) => void;
}

const Ctx = createContext<PlayerState | null>(null);
const KEY = 'repertoire-coach:username';

function loadSaved(): string | null {
  if (Platform.OS !== 'web') return null;
  try {
    return globalThis.localStorage?.getItem(KEY) ?? null;
  } catch {
    return null;
  }
}

function save(u: string | null) {
  if (Platform.OS !== 'web') return;
  try {
    if (u) globalThis.localStorage?.setItem(KEY, u);
    else globalThis.localStorage?.removeItem(KEY);
  } catch {}
}

export function PlayerProvider({ children }: { children: ReactNode }) {
  const [username, setUsernameState] = useState<string | null>(loadSaved);
  const [color, setColor] = useState<Color | undefined>(undefined);
  const [speeds, setSpeeds] = useState<string[]>([]);
  const [days, setDays] = useState<number | undefined>(undefined);
  const value = useMemo(
    () => ({
      username,
      setUsername: (u: string | null) => {
        save(u);
        setUsernameState(u);
      },
      color,
      setColor,
      speeds,
      setSpeeds,
      days,
      setDays,
    }),
    [username, color, speeds, days],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function usePlayer(): PlayerState {
  const v = useContext(Ctx);
  if (!v) throw new Error('usePlayer must be used inside PlayerProvider');
  return v;
}
