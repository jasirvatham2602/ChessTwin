// Shared twins, guests, friends, Guess the human, alerts and the monthly report.

import { request, u, type Color, type EvidenceLevel, type PrintRegion, type PrintVisual } from './api';

export interface SharedPrint {
  archetype: { name: string; piece: string; about: string; secondary: string | null; evidence: EvidenceLevel };
  visual: PrintVisual;
  regions: Record<PrintRegion, { preference: number | null; evidence: EvidenceLevel }>;
}
export type Proof = { ok: true } | { ok: false; why?: string | null; code?: string; field?: string; where?: string; slow?: boolean };
export type Reaction = 'gg' | 'king' | 'clock' | 'again';
export interface GuestResult {
  id: number;
  name: string;
  friend: boolean;
  color: Color;
  result: 'win' | 'draw' | 'loss';
  text: string;
  moves: string[];
  at: string;
  seen: boolean;
  reaction: Reaction | null;
}
export interface ShareState {
  available: boolean;
  trained: boolean;
  accounts: boolean;
  proof: Proof;
  share: { code: string; active: boolean; nickname: string; made: string | null; print: SharedPrint | null; rating: number | null; learned?: number | null; newer: boolean } | null;
  games: GuestResult[];
  score: { twin: number; drawn: number; guests: number } | null;
}
export interface OpenTwin {
  name: string;
  print: SharedPrint | null;
  rating: number | null;
  learned: number | null;
  score: { twin: number; drawn: number; guests: number } | null;
  friend: 'you' | 'friends' | 'can' | null;
  adds_at_once: boolean;
}
export interface GuestGame {
  color: Color;
  moves: string[];
  fen: string;
  result: 'win' | 'draw' | 'loss' | null;
  ending: string | null;
  move_number: number;
  reaction: Reaction | null;
  /** The guest's clock; null without one. It runs while it is the guest's move, after the first move. */
  left_ms: number | null;
  running: boolean;
}

interface Tally {
  won: number;
  drawn: number;
  lost: number;
}
export interface Friend {
  id: number;
  username: string;
  twin: { code: string; name: string; print: SharedPrint | null } | null;
  you: Tally;
  them: Tally;
  reaction: Reaction | null;
  rematch: boolean;
  /** Their last game against your twin. */
  news: { result: 'win' | 'draw' | 'loss'; text: string; fen: string; last: string | null; color: Color; reaction: Reaction | null; at: string } | null;
}
type Person = { id: number; username: string };
export interface Friends {
  print: SharedPrint | null;
  username: string;
  findable: boolean;
  friends: Friend[];
  requests: Person[];
  sent: Person[];
  blocked: Person[];
}
export type FriendMatch =
  | { state: 'missing'; who: 'you' | 'them' }
  | { state: 'ready'; name: string; closeness: number; range: [number, number]; shared: string[]; you: SharedPrint; them: SharedPrint };

export interface GuessRound {
  fen: string;
  color: Color;
  clips: [string[], string[]];
}
export interface GuessResult {
  right: boolean[];
  human: number[];
  fooled: number;
  games?: { game_id: number; ply: number }[];
  everyone?: { guesses: number; fooled: number };
}
export interface RoundAnswer {
  right: boolean;
  human: number;
}
export type Work = { state: 'none' | 'running' | 'done' } | { state: 'error'; error: string };
export interface GuessState {
  set: { id: number; code: string; active: boolean; nickname: string; rounds: GuessRound[] } | null;
  others: { guesses: number; fooled: number };
  you: { guesses: number; fooled: number };
  proof: Proof;
  work: Work | null;
}

export interface Alerts {
  push: boolean;
  key: string | null;
  devices: number;
  mail: boolean;
  email: string | null;
  email_confirmed: boolean;
  email_every: 'day' | 'week';
  quiet_from: number;
  quiet_to: number;
  per_day: number;
}

interface Position {
  fen: string;
  uci: string;
  color: Color;
  game_id: number;
  ply: number;
}
export interface ReportData {
  summary: { games: number; wins: number; draws: number; losses: number; line: string; verdict: 'steady' | 'above' | 'below'; rating: { speed: string; from: number; to: number; games: number } | null };
  best: (Position & { kind: 'comeback' | 'win'; title: string; text: string }) | null;
  habit: { key: string; title: string; count: number; games: number; before: number; games_before: number; verdict: 'more' | 'less' | 'steady'; text: string; advice: string; example: { game_id: number; ply: number; text: string } } | null;
  style: { then_visual: PrintVisual; now_visual: PrintVisual; then_preference: Record<PrintRegion, number | null>; now_preference: Record<PrintRegion, number | null>; changes: { region: PrintRegion; title: string; up: boolean; text: string }[]; text: string } | null;
  twin: { moves: number; same_pct: number; typical_pct: number; games_before: number; text: string; example: (Position & { text: string; old_uci: string }) | null } | null;
  goal: { text: string; concept: string; title: string } | null;
}
export type Report = { state: 'none' | 'running' } | { state: 'error'; error: string } | { state: 'done'; month: string; name: string; data: ReportData };

const send = (method: string, body: unknown = {}) => ({ method, body: JSON.stringify(body) });
const of = (code: string) => encodeURIComponent(code);

export interface Moved {
  added: Record<'twin_games' | 'drills' | 'predictions' | 'endgames' | 'goals' | 'chats' | 'folders' | 'drawings', number>;
  missing: number;
}

export const social = {
  export: (h: string) => request<Record<string, unknown>>(`${u(h)}/export`),
  restore: (h: string, file: unknown) => request<Moved>(`${u(h)}/restore`, send('POST', file)),
  marks: (h: string, key: string) => request<{ data: string | null; at: string | null }>(`${u(h)}/marks/${encodeURIComponent(key)}`),
  saveMarks: (h: string, key: string, data: string) => request<{ at: string }>(`${u(h)}/marks/${encodeURIComponent(key)}`, send('PUT', { data })),

  share: (h: string) => request<ShareState>(`${u(h)}/share`),
  publish: (h: string, body: { nickname?: string; refresh?: boolean } = {}) => request<ShareState>(`${u(h)}/share`, send('PUT', body)),
  turnOff: (h: string) => request<ShareState>(`${u(h)}/share`, { method: 'DELETE' }),
  prove: (h: string) => request<{ found: boolean; proof: Proof }>(`${u(h)}/share/proof`, send('POST')),
  quick: (h: string, adds_friend: boolean) => request<{ code: string; seconds: number; adds_friend: boolean }>(`${u(h)}/share/quick`, send('POST', { adds_friend })),
  seen: (h: string) => request<void>(`${u(h)}/share/seen`, { method: 'POST' }),
  react: (h: string, id: number, reaction: Reaction) => request<void>(`${u(h)}/share/games/${id}/react`, send('POST', { reaction })),
  forget: (h: string, id: number) => request<void>(`${u(h)}/share/games/${id}`, { method: 'DELETE' }),

  guess: (h: string) => request<GuessState>(`${u(h)}/guess`),
  makeGuess: (h: string) => request<Work>(`${u(h)}/guess`, { method: 'POST' }),
  answerOwn: (h: string, id: number, picks: number[]) => request<GuessResult>(`${u(h)}/guess/${id}/answer`, send('POST', { picks })),
  checkOwn: (h: string, id: number, round: number, pick: number) => request<RoundAnswer>(`${u(h)}/guess/${id}/check`, send('POST', { round, pick })),
  shareGuess: (h: string, id: number, on: boolean, nickname?: string) => request<GuessState>(`${u(h)}/guess/${id}/share`, on ? send('PUT', { nickname }) : { method: 'DELETE' }),

  months: (h: string) => request<{ month: string; games: number; ready: boolean }[]>(`${u(h)}/reports`),
  report: (h: string, month: string) => request<Report>(`${u(h)}/reports/${month}`),
  makeReport: (h: string, month: string) => request<Report>(`${u(h)}/reports/${month}`, { method: 'POST' }),

  alerts: (h: string) => request<Alerts>(`${u(h)}/alerts`),
  setAlerts: (h: string, body: Partial<Pick<Alerts, 'quiet_from' | 'quiet_to' | 'per_day' | 'email_every'>> & { timezone?: string }) => request<Alerts>(`${u(h)}/alerts`, send('PUT', body)),
  addDevice: (h: string, body: { endpoint: string; p256dh: string; auth: string; timezone: string }) => request<Alerts>(`${u(h)}/alerts/device`, send('POST', body)),
  dropDevice: (h: string, endpoint: string) => request<Alerts>(`${u(h)}/alerts/device/off`, send('POST', { endpoint })),
  testAlert: (h: string) => request<{ sent: number }>(`${u(h)}/alerts/test`, { method: 'POST' }),
  setEmail: (h: string, email: string, every: 'day' | 'week') => request<Alerts>(`${u(h)}/alerts/email`, send('PUT', { email, every })),
  dropEmail: (h: string) => request<Alerts>(`${u(h)}/alerts/email`, { method: 'DELETE' }),

  friends: () => request<Friends>('/me/friends'),
  addByCode: (code: string) => request<{ state: 'friends' | 'sent'; name: string }>('/me/friends/code', send('POST', { code })),
  addByName: (username: string) => request<{ state: 'sent' }>('/me/friends/name', send('POST', { username })),
  setFindable: (findable: boolean) => request<Friends>('/me/friends/findable', send('PUT', { findable })),
  answer: (id: number, what: 'accept' | 'ignore' | 'remove' | 'block' | 'unblock') => request<Friends>(`/me/friends/${id}`, send('POST', { what })),
  reactTo: (id: number, reaction: Reaction) => request<Friends>(`/me/friends/${id}/react`, send('POST', { reaction })),
  match: (id: number) => request<FriendMatch>(`/me/friends/${id}/match`),
};

/** For people without an account. */
export const guest = {
  twin: (code: string) => request<OpenTwin>(`/public/twins/${of(code)}`),
  start: (code: string, name: string, color: Color, clock: boolean) => request<GuestGame & { token: string }>(`/public/twins/${of(code)}/games`, send('POST', { name, color, clock })),
  state: (token: string) => request<GuestGame & { twin: Omit<OpenTwin, 'friend' | 'adds_at_once'> }>('/public/games/state', send('POST', { token })),
  move: (token: string, ply: number, uci: string) => request<GuestGame>('/public/games/move', send('POST', { token, ply, uci })),
  resign: (token: string) => request<GuestGame>('/public/games/resign', send('POST', { token })),
  guess: (code: string) => request<{ name: string; rounds: GuessRound[]; everyone: { guesses: number; fooled: number } }>(`/public/guess/${of(code)}`),
  check: (code: string, round: number, pick: number) => request<RoundAnswer>(`/public/guess/${of(code)}/check`, send('POST', { round, pick })),
  answer: (code: string, picks: number[]) => request<GuessResult>(`/public/guess/${of(code)}`, send('POST', { picks })),
};

export const REACTIONS: Record<Reaction, { label: string; said: string }> = {
  gg: { label: 'Good game', said: 'Good game' },
  king: { label: 'Tip my king', said: 'tipped their king to you' },
  clock: { label: 'Nice speed', said: 'liked your speed' },
  again: { label: 'Again!', said: 'wants another game' },
};
