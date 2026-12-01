import { useQuery } from '@tanstack/react-query';
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';

import { api, type Color, type Player } from './api';
import { loadItem, saveItem } from './storage';

// The analyzed player and global filters.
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

/** The player to open on a new device: the account's latest import, or the demo if there is nothing else. */
export function startingPlayer(players: Player[]): string | null {
  const real = players.filter((p) => p.handle !== 'testplayer');
  const latest = [...(real.length ? real : players)].sort(
    (a, b) => (b.last_synced_at ?? '').localeCompare(a.last_synced_at ?? '') || b.games_stored - a.games_stored,
  );
  return latest[0]?.handle ?? null;
}

export function PlayerProvider({ children, account }: { children: ReactNode; account: string | null }) {
  const key = account ? `${KEY}:${account}` : KEY; // each account remembers its own player on this device
  const [username, setUsernameState] = useState<string | null>(() => loadItem(key));
  // The choice is kept on the device. On one that has none yet (a new browser or phone), start with a player the
  // account already has, or it would look as if nothing had been saved.
  const [looking, setLooking] = useState(() => !!account && loadItem(key) === null);
  const mine = useQuery({ queryKey: ['players'], queryFn: api.players, enabled: looking });
  useEffect(() => {
    if (!looking || mine.isPending) return;
    const found = startingPlayer(mine.data ?? []);
    if (found) {
      saveItem(key, found);
      setUsernameState(found);
    }
    setLooking(false);
  }, [looking, mine.isPending, mine.data, key]);
  const [color, setColor] = useState<Color | undefined>(undefined);
  const [speeds, setSpeeds] = useState<string[]>([]);
  const [days, setDays] = useState<number | undefined>(undefined);
  const value = useMemo(
    () => ({
      username,
      setUsername: (u: string | null) => {
        saveItem(key, u);
        setUsernameState(u);
      },
      color,
      setColor,
      speeds,
      setSpeeds,
      days,
      setDays,
    }),
    [username, color, speeds, days, key],
  );
  return <Ctx.Provider value={value}>{looking ? null : children}</Ctx.Provider>;
}

export function usePlayer(): PlayerState {
  const v = useContext(Ctx);
  if (!v) throw new Error('usePlayer must be used inside PlayerProvider');
  return v;
}
