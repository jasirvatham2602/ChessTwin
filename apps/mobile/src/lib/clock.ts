// Clock and game state for timed games, as pure functions: no timers, no storage, no network. Every time is a
// real timestamp (Date.now()), so a clock is right even when the page was hidden, throttled or reloaded.
// Checked by scripts/check-clock.mjs (node scripts/check-clock.mjs).

import { Chess } from 'chess.js';

import type { Color, CustomTwin } from './api';

export const START_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';
/** The least the twin is charged for a move, so it can't move for free forever. */
export const THINK_FLOOR_MS = 100;
/** The server stores at most this many moves; a game that gets here is a draw. */
export const MAX_PLIES = 600;

export const other = (c: Color): Color => (c === 'white' ? 'black' : 'white');

/* ------------------------------------------------------------------ time controls */

export type Speed = 'bullet' | 'blitz' | 'rapid';
export const TIME_CONTROLS: Record<Speed, string[]> = {
  bullet: ['1+0', '2+1'],
  blitz: ['3+0', '3+2', '5+0', '5+3'],
  rapid: ['10+0', '10+5', '15+10'],
};
export const DEFAULT_TIME_CONTROL = '3+2';

export function parseTimeControl(tc: string): { initialMs: number; incMs: number } {
  const m = /^(\d+)\+(\d+)$/.exec(tc);
  if (!m) throw new Error(`Unknown time control: ${tc}`);
  return { initialMs: Number(m[1]) * 60_000, incMs: Number(m[2]) * 1000 };
}

export function speedOf(tc: string): Speed {
  return (Object.keys(TIME_CONTROLS) as Speed[]).find((s) => TIME_CONTROLS[s].includes(tc)) ?? 'rapid';
}

/* ------------------------------------------------------------------ the clock */

export interface Clock {
  initialMs: number;
  incMs: number;
  white: number;
  black: number;
  /** Whose time is running, and since when. `since` is null before the first move: nobody's time runs yet. */
  running: Color | null;
  since: number | null;
}

export function newClock(tc: string, toMove: Color, startAt: number | null): Clock {
  const { initialMs, incMs } = parseTimeControl(tc);
  return { initialMs, incMs, white: initialMs, black: initialMs, running: toMove, since: startAt };
}

export function remaining(c: Clock, side: Color, now: number): number {
  const ms = c[side];
  if (c.running !== side || c.since == null) return ms;
  return Math.max(0, ms - Math.max(0, now - c.since));
}

export const flagged = (c: Clock, now: number): boolean => !!c.running && remaining(c, c.running, now) <= 0;

/** When the running side's time is up (null if nothing is running). */
export const flagAt = (c: Clock): number | null => (c.running && c.since != null ? c.since + c[c.running] : null);

/**
 * The running side moved, using `spentMs`; the other side's time starts at `at`. Before the first move no time
 * runs, so it costs nothing and earns no increment. Null when that much time wasn't left: the side flagged.
 */
export function press(c: Clock, spentMs: number, at: number): Clock | null {
  const side = c.running;
  if (!side) return c;
  const next = { ...c, running: other(side), since: at };
  if (c.since == null) return next;
  const left = c[side] - Math.max(0, spentMs);
  if (left <= 0) return null;
  return { ...next, [side]: Math.round(left + c.incMs) };
}

export function stop(c: Clock, now: number): Clock {
  if (!c.running) return c;
  return { ...c, [c.running]: Math.round(remaining(c, c.running, now)), running: null, since: null };
}

/** "2:05"; with tenths under 20 seconds: "0:09.4". Rounded down, so 0 is only shown when the time is gone. */
export function fmtMs(ms: number): string {
  if (ms > 0 && ms < 20_000) {
    const t = Math.max(1, Math.floor(ms / 100));
    return `0:${String(Math.floor(t / 10)).padStart(2, '0')}.${t % 10}`;
  }
  const s = Math.max(0, Math.floor(ms / 1000));
  const h = Math.floor(s / 3600);
  const mm = Math.floor((s % 3600) / 60);
  const ss = String(s % 60).padStart(2, '0');
  return h ? `${h}:${String(mm).padStart(2, '0')}:${ss}` : `${mm}:${ss}`;
}

/** Low on time: under a tenth of the starting time, but at most 20 s and at least 5 s. */
export const lowTime = (ms: number, initialMs: number) => ms < Math.min(20_000, Math.max(5000, initialMs / 10));

/**
 * The twin's move: how long it is charged, and when to show it. It "thinks" from the start of the request, and a
 * slow network is charged to nobody: the move is shown as soon as it arrives if that is later, and the player's
 * time starts then. If the charge is more than it has left, its flag falls instead.
 */
export function twinSchedule(thinkMs: number | undefined, requestStart: number, arrivedAt: number, leftMs: number | null) {
  const charge = Math.max(THINK_FLOOR_MS, Math.round(thinkMs && thinkMs > 0 ? thinkMs : 600));
  const flags = leftMs != null && charge >= leftMs;
  const think = flags ? leftMs : charge;
  return { charge, flags, showAt: Math.max(arrivedAt, requestStart + think) };
}

/** How much of its time the twin is seen to use before its answer has arrived. */
export const waitShown = (leftMs: number) => Math.min(leftMs / 2, Math.max(1500, leftMs * 0.04));

/* ------------------------------------------------------------------ results */

export type Termination = 'checkmate' | 'resign' | 'timeout' | 'stalemate' | 'repetition' | 'insufficient' | 'fifty_move' | 'agreement';
export interface Outcome {
  winner: Color | null;
  termination: Termination;
}

/** Could `side` still checkmate by any series of legal moves? (The usual rule when the other side's time is up.) */
export function canWin(fen: string, side: Color): boolean {
  const own: string[] = [];
  const opp: string[] = [];
  const bishops: number[] = []; // square colours of every bishop on the board
  const isOwn = (p: string) => (p === p.toUpperCase()) === (side === 'white');
  fen.split(' ')[0].split('/').forEach((row, r) => {
    let f = 0;
    for (const ch of row) {
      if (/\d/.test(ch)) {
        f += Number(ch);
        continue;
      }
      const t = ch.toLowerCase();
      (isOwn(ch) ? own : opp).push(t);
      if (t === 'b') bishops.push((r + f) % 2);
      f++;
    }
  });
  if (own.some((t) => t === 'p' || t === 'r' || t === 'q')) return true;
  // A lone knight can only mate if the other side has something other than queens to block its king.
  if (own.includes('n')) return own.length > 2 || opp.some((t) => t !== 'k' && t !== 'q');
  if (own.includes('b')) return new Set(bishops).size > 1 || [...own, ...opp].some((t) => t === 'p' || t === 'n');
  return false;
}

export function timeoutOutcome(fen: string, flaggedSide: Color): Outcome {
  const w = other(flaggedSide);
  return { winner: canWin(fen, w) ? w : null, termination: 'timeout' };
}

/** The result the position itself decides, if any (checkmate first: it counts even on move 50 without captures). */
export function positionOutcome(chess: Chess): Outcome | null {
  if (chess.isCheckmate()) return { winner: chess.turn() === 'w' ? 'black' : 'white', termination: 'checkmate' };
  if (chess.isStalemate()) return { winner: null, termination: 'stalemate' };
  if (chess.isInsufficientMaterial()) return { winner: null, termination: 'insufficient' };
  if (chess.isThreefoldRepetition()) return { winner: null, termination: 'repetition' };
  if (chess.isDrawByFiftyMoves()) return { winner: null, termination: 'fifty_move' };
  return null;
}

/* ------------------------------------------------------------------ the running game */

export interface Opponent {
  handle: string | null;
  name: string;
  kind: 'twin' | 'rating';
  rating: number | null;
}

export interface GameSetup {
  color: Color;
  opponent: Opponent;
  mode: 'like' | 'best' | 'anti' | 'past' | 'future' | 'custom';
  /** How a custom twin is set; only with mode 'custom'. */
  custom?: CustomTwin;
  tc: string | null;
  startFen: string | null;
  source: 'play' | 'second_chance';
  sourceGameId: number | null;
}

export interface LiveGame extends GameSetup {
  v: 1;
  /** Also the client_id the finished game is saved under, so saving twice is harmless. */
  id: string;
  startedAt: number;
  moves: { san: string; uci: string }[];
  /** The mover's time left after each move, increment included (empty without a clock). */
  clocks: number[];
  clock: Clock | null;
  outcome: Outcome | null;
  /** Which open page is playing it (two tabs must not both play on). */
  owner?: string;
}

/** A four-field position (as drills use) gets its move counters back. */
export function fullFen(fen: string, ply?: number): string {
  const f = fen.trim().split(/\s+/);
  return f.length >= 6 ? f.slice(0, 6).join(' ') : `${f.slice(0, 4).join(' ')} 0 ${ply ? Math.ceil(ply / 2) : 1}`;
}

export const turnOf = (fen: string): Color => (fen.split(' ')[1] === 'b' ? 'black' : 'white');

/** A new game. From the normal start the clocks wait for White's first move; from a given position they run at once. */
export function newGame(id: string, s: GameSetup, now: number): LiveGame {
  const startFen = s.startFen ? fullFen(s.startFen) : null;
  const chess = new Chess(startFen ?? START_FEN); // throws on a broken position
  const toMove: Color = chess.turn() === 'w' ? 'white' : 'black';
  return {
    ...s,
    startFen,
    v: 1,
    id,
    startedAt: now,
    moves: [],
    clocks: [],
    clock: s.tc ? newClock(s.tc, toMove, startFen ? now : null) : null,
    outcome: positionOutcome(chess),
  };
}

/** The position with its whole history (repetition needs it). Throws if a stored move isn't legal. */
export function replay(g: LiveGame): Chess {
  const chess = new Chess(g.startFen ?? START_FEN);
  for (const m of g.moves) moveUci(chess, m.uci);
  return chess;
}

export function moveUci(chess: Chess, uci: string) {
  return chess.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] });
}

export function finish(g: LiveGame, outcome: Outcome, now: number): LiveGame {
  if (g.outcome) return g;
  return { ...g, outcome, clock: g.clock && stop(g.clock, now) };
}

/** The side to move ran out of time. */
export function flag(g: LiveGame, chess: Chess, now: number): LiveGame {
  if (g.outcome || !g.clock?.running) return g;
  const side = g.clock.running;
  const done = finish(g, timeoutOutcome(chess.fen(), side), now);
  return { ...done, clock: done.clock && { ...done.clock, [side]: 0 } };
}

/**
 * One move (and `chess` moves along). `spentMs` is the time it cost; the other side's time starts at `at`.
 * Out of time: the game ends without the move. Throws on an illegal move, leaving everything as it was.
 */
export function play(g: LiveGame, chess: Chess, uci: string, spentMs: number, at: number): LiveGame {
  if (g.outcome) return g;
  const clock = g.clock && press(g.clock, spentMs, at);
  if (g.clock && !clock) return flag(g, chess, at);
  const m = moveUci(chess, uci);
  const mover: Color = m.color === 'w' ? 'white' : 'black';
  const next: LiveGame = {
    ...g,
    moves: [...g.moves, { san: m.san, uci: m.from + m.to + (m.promotion ?? '') }],
    clocks: clock ? [...g.clocks, clock[mover]] : g.clocks,
    clock,
  };
  const out = positionOutcome(chess) ?? (next.moves.length >= MAX_PLIES ? ({ winner: null, termination: 'agreement' } as Outcome) : null);
  return out ? finish(next, out, at) : next;
}

/**
 * A stored game, opened again at `now`. The player's time kept running while the page was closed. The twin can't
 * think while nothing is running, so it starts its move again: only its thinking time is charged, and closing the
 * app can't win a game on time.
 */
export function resume(g: LiveGame, chess: Chess, now: number): LiveGame {
  if (g.outcome) return g;
  const out = positionOutcome(chess);
  if (out) return finish(g, out, now);
  if (g.clock && g.clock.running === g.color && flagged(g.clock, now)) return flag(g, chess, now);
  if (g.clock && g.clock.since != null && g.clock.running === other(g.color)) return { ...g, clock: { ...g.clock, since: now } };
  return g;
}

export const resultFor = (o: Outcome, color: Color): 'win' | 'loss' | 'draw' => (o.winner == null ? 'draw' : o.winner === color ? 'win' : 'loss');

/** The finished game as the server stores it. */
export function toSaved(g: LiveGame) {
  if (!g.outcome) throw new Error('The game is still running');
  return {
    color: g.color,
    opponent: g.opponent,
    mode: g.mode,
    time_control: g.tc,
    start_fen: g.startFen,
    moves: g.moves.map((m) => m.san),
    clocks_ms: g.clocks.length === g.moves.length ? g.clocks : [],
    result: resultFor(g.outcome, g.color),
    termination: g.outcome.termination,
    source: g.source,
    source_game_id: g.sourceGameId,
    client_id: g.id,
  };
}

/* ------------------------------------------------------------------ small board helpers */

const VALUE: Record<string, number> = { p: 1, n: 3, b: 3, r: 5, q: 9 };
const FULL: Record<string, number> = { p: 8, n: 2, b: 2, r: 2, q: 1 };

/** What each side has captured (the pieces missing from a full set), and how far White is ahead in material. */
export function material(fen: string): { white: string[]; black: string[]; lead: number } {
  const count: Record<string, number> = {};
  for (const ch of fen.split(' ')[0]) if (/[a-z]/i.test(ch)) count[ch] = (count[ch] ?? 0) + 1;
  let lead = 0;
  const missing = (upper: boolean) => {
    const out: string[] = [];
    let promoted = 0; // extra pieces came from pawns, which weren't captured
    for (const t of ['q', 'r', 'b', 'n']) {
      const n = count[upper ? t.toUpperCase() : t] ?? 0;
      promoted += Math.max(0, n - FULL[t]);
      for (let i = n; i < FULL[t]; i++) out.push(t);
    }
    const pawns = (count[upper ? 'P' : 'p'] ?? 0) + promoted;
    for (let i = pawns; i < 8; i++) out.push('p');
    return out;
  };
  for (const [t, v] of Object.entries(VALUE)) lead += v * ((count[t.toUpperCase()] ?? 0) - (count[t] ?? 0));
  return { white: missing(false), black: missing(true), lead };
}

/** Time each move took, from the clocks (null where it isn't known). */
export function timeSpent(clocks: (number | null)[], tc: string | null, startFen: string | null): (number | null)[] {
  if (!tc) return clocks.map(() => null);
  const { initialMs, incMs } = parseTimeControl(tc);
  return clocks.map((c, i) => {
    if (c == null) return null;
    if (i === 0 && !startFen) return 0; // before the first move no time runs
    const prev = i >= 2 ? clocks[i - 2] : initialMs;
    return prev == null ? null : Math.max(0, prev + incMs - c);
  });
}

/** Half-moves played since the normal start, also from a given position (the server's `ply`). */
export function plyOf(fen: string): number {
  const f = fen.split(' ');
  return (Math.max(1, Number(f[5]) || 1) - 1) * 2 + (f[1] === 'b' ? 1 : 0);
}
