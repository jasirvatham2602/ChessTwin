// Games against a twin: the typed client for /twin-games and /second-chances (see lib/api for the rest).

import { API_URL, ApiError, qs, request, u, type Color, type TwinMove } from './api';
import type { Opponent, Speed, Termination } from './clock';

export type Result = 'win' | 'loss' | 'draw';
export type MoveLabel = 'best' | 'good' | 'inaccuracy' | 'mistake' | 'blunder';

export interface NewTwinGame {
  color: Color;
  opponent: Opponent;
  mode: 'like' | 'best' | 'anti' | 'past' | 'future' | 'custom';
  time_control: string | null;
  start_fen: string | null;
  moves: string[];
  clocks_ms: (number | null)[];
  result: Result;
  termination: Termination;
  source: 'play' | 'second_chance';
  source_game_id: number | null;
  client_id: string;
}

export interface TwinGameMove {
  ply: number;
  san: string;
  uci: string;
  fen_before: string;
  fen_after: string;
  clock_ms: number | null;
  by_player: boolean;
  /** After the move, from White's side (like the rest of the app). */
  eval_cp: number | null;
  mate: number | null;
  /** The engine's choice instead of this move. */
  best_uci: string | null;
  best_san: string | null;
  win_pct_loss: number | null;
  label: MoveLabel | null;
}

export interface MistakeCounts {
  inaccuracy: number;
  mistake: number;
  blunder: number;
}

export interface TwinGameAnalysis {
  status: 'none' | 'running' | 'done' | 'error';
  error: string | null;
  done: number;
  total: number;
  accuracy: { player: number | null; opponent: number | null };
  counts: { player: MistakeCounts; opponent: MistakeCounts };
  turning_point_ply: number | null;
}

export interface TwinGameSummary {
  id: number;
  color: Color;
  opponent: Opponent;
  mode: 'like' | 'best' | 'anti' | 'past' | 'future' | 'custom';
  time_control: string | null;
  speed: string | null;
  start_fen: string | null;
  result: Result;
  termination: Termination;
  source: 'play' | 'second_chance';
  source_game_id: number | null;
  created_at: string;
  plies: number;
  analysis: TwinGameAnalysis;
}

export interface TwinGame extends TwinGameSummary {
  moves: TwinGameMove[];
}

export interface Tally {
  total: number;
  win: number;
  draw: number;
  loss: number;
}

export interface TwinGameStats extends Tally {
  by_speed: Partial<Record<Speed, Tally>>;
  streak: number;
}

export interface SecondChance {
  game_id: number;
  ply: number;
  fen: string;
  color: Color;
  opponent: string;
  opponent_rating: number | null;
  played_at: string;
  result: Result;
  win_pct_before: number;
  played_san: string;
  loss: number;
  opening: string | null;
}

export interface TwinMoveRequest {
  fen: string;
  seed?: string;
  temperature: number;
  mode?: 'like' | 'best' | 'anti' | 'past' | 'future' | 'custom';
  custom?: import('./api').CustomTwin;
  ply: number;
  clock_ms?: number;
  initial_s?: number;
  increment_s?: number;
  /** Play a typical player of `rating` instead of the twin. */
  generic?: true;
  rating?: number;
}

const base = (username: string) => `${u(username)}/twin-games`;

export const playApi = {
  move: (handle: string, body: TwinMoveRequest, signal?: AbortSignal) =>
    request<TwinMove & { think_ms?: number }>(`${u(handle)}/twin/move`, { method: 'POST', body: JSON.stringify(body), signal }),
  /** Loads the twin, so that its first move comes quickly. */
  ready: (handle: string, mode: string) => request<void>(`${u(handle)}/twin/ready?mode=${mode}`, { method: 'POST' }),
  save: (username: string, game: NewTwinGame) => request<TwinGame>(base(username), { method: 'POST', body: JSON.stringify(game) }),
  games: (username: string) => request<TwinGameSummary[]>(base(username)),
  game: (username: string, id: number) => request<TwinGame>(`${base(username)}/${id}`),
  remove: (username: string, id: number) => request<void>(`${base(username)}/${id}`, { method: 'DELETE' }),
  stats: (username: string) => request<TwinGameStats>(`${base(username)}/stats`),
  analyze: (username: string, id: number) => request<TwinGame>(`${base(username)}/${id}/analyze`, { method: 'POST' }),
  secondChances: (username: string, limit = 12) => request<SecondChance[]>(`${u(username)}/second-chances${qs({ limit })}`),
  /** Plain text, so not through `request`. */
  pgn: async (username: string, id: number) => {
    let res: Response;
    try {
      res = await fetch(`${API_URL}${base(username)}/${id}/pgn`);
    } catch {
      throw new ApiError(0, "Can't reach the server.");
    }
    if (!res.ok) throw new ApiError(res.status, res.statusText || 'The PGN could not be loaded.');
    return res.text();
  },
};

/** Worth trying again by itself: no connection, a busy server, or a server error. */
export const isTransient = (e: unknown) => !(e instanceof ApiError) || e.status === 0 || e.status === 408 || e.status === 429 || e.status >= 500;
