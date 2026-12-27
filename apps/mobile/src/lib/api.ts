// Typed client for the ChessTwin API. Types mirror services/api/app/schemas.py.

import { Platform as RNPlatform } from 'react-native';

export const API_URL = (process.env.EXPO_PUBLIC_API_URL ?? 'http://localhost:8000').replace(/\/$/, '');

export type Color = 'white' | 'black';
export type Confidence = 'insufficient' | 'inconclusive' | 'significant';

export interface ResultStats {
  games: number;
  wins: number;
  draws: number;
  losses: number;
  score_pct: number | null;
  expected_pct: number | null;
  delta_pct: number | null;
  delta_ci95: [number, number] | null;
  confidence: Confidence;
  /** Mean of (your rating - opponent's rating): where the expected score comes from. */
  avg_rating_gap: number | null;
}

/** How games stood after move 12, from your side (better/worse = half a pawn or more). */
export interface ExitEval {
  median_cp: number;
  better: number;
  equal: number;
  worse: number;
  games: number;
}

export type Platform = 'lichess' | 'chesscom' | 'pgn';

export interface Player {
  handle: string; // use this in URLs: "name", "chesscom:name" or "pgn:name"
  username: string;
  display_name: string;
  platform: string;
  import_status: 'idle' | 'running' | 'done' | 'error';
  import_done: number;
  import_skipped: number;
  import_error: string | null;
  last_synced_at: string | null;
  games_stored: number;
  games_without_evals: number;
  /** The speeds chosen for imports (null: all), and how many games are stored at each. */
  speeds?: string[] | null;
  games_by_speed?: Record<string, number>;
  analysis_status: 'idle' | 'running' | 'done' | 'error';
  analysis_done: number;
  analysis_total: number;
  analysis_error: string | null;
  engine_available: boolean;
}

export interface Summary {
  overall: ResultStats;
  by_color: Record<Color, ResultStats>;
  by_speed: Record<string, ResultStats>;
  games_with_evals: number;
  avg_win_pct_loss: number | null;
  current_rating: number | null;
  first_game: string | null;
  last_game: string | null;
}

export interface OpeningRow {
  color: Color;
  name: string;
  eco: string | null;
  stats: ResultStats;
  exit_eval: ExitEval | null;
}

export interface TreeChild {
  san: string;
  uci: string;
  fen_after: string;
  share_pct: number;
  stats: ResultStats;
  exit_eval: ExitEval | null;
  opening_name: string | null;
}

export interface Tree {
  fen: string;
  games: number;
  player_to_move: boolean | null;
  children: TreeChild[];
}

export interface GameSummary {
  id: number;
  source_id: string;
  color: Color;
  result: 'win' | 'draw' | 'loss';
  speed: string;
  rated: boolean;
  status: string;
  played_at: string;
  player_rating: number | null;
  opp_rating: number | null;
  opp_name: string;
  eco: string | null;
  opening_name: string | null;
  num_plies: number;
  has_evals: boolean;
  exit_eval_cp: number | null;
  avg_win_pct_loss: number | null;
  url: string | null;
  lichess_url: string;
}

export interface MoveRow {
  ply: number;
  by_player: boolean;
  san: string;
  uci: string;
  fen_after: string;
  phase: 'opening' | 'middlegame' | 'endgame';
  eval_after_cp: number | null;
  mate_after: number | null;
  win_pct_loss: number | null;
  clock_cs: number | null;
  best_uci: string | null;
  structure: string | null;
  time_pressure: boolean | null;
  /** The rating-peer model's chance (0-1) that a player of this rating makes a mistake here. */
  expected_mistake: number | null;
  position_type: string | null;
}

export interface GameDetail extends GameSummary {
  moves: MoveRow[];
}

export interface GamesPage {
  total: number;
  items: GameSummary[];
  /** What a plain-words search was read as, and the words it didn't use. */
  understood: string[];
  ignored: string[];
}

export type InsightKind = 'strength' | 'weakness' | 'neutral' | 'insufficient';

export interface Evidence {
  game_id: number;
  ply: number;
  san: string;
  fen: string;
  win_pct_loss: number;
}

export interface Insight {
  key: string;
  kind: InsightKind;
  dimension: 'opening' | 'phase' | 'structure' | 'tension' | 'time_pressure';
  label: string;
  claim: string;
  summary: string;
  data: {
    games: number;
    moves?: number;
    diff?: number;
    ci95?: [number, number] | null;
    q?: number | null;
    evidence?: Evidence[];
    delta_pct?: number;
    [k: string]: unknown;
  };
  computed_at: string;
}

export interface BreakdownRow {
  value: string;
  label: string;
  games: number;
  moves: number;
  mean_loss: number;
  rest_mean_loss: number;
  diff: number;
  ci95: [number, number] | null;
  q: number | null;
  kind: InsightKind;
}

export interface Profile {
  baseline_mean_loss: number | null;
  analyzed_moves: number;
  insights: Insight[];
  breakdowns: Record<string, BreakdownRow[]>;
  peer_baseline: { mean: number; rest_mean: number; diff: number; ci95: [number, number] | null; moves: number } | null;
  method: string;
}

export interface ChatMessage {
  role: 'user' | 'assistant';
  content: string;
}

export interface AccountUser {
  username: string;
  has_password: boolean;
  has_google: boolean;
}

export interface Session {
  /** A server with one shared password (no accounts). */
  sign_in: boolean;
  accounts: boolean;
  google: boolean;
  invite_required: boolean;
  user: AccountUser | null;
  /** Players from before accounts existed are waiting for their owner. */
  claimable?: boolean;
  /** This account runs the server and may open /stats. */
  owner?: boolean;
}

export interface SignedIn {
  user: AccountUser;
  recovery_code?: string;
}

export interface Conversation {
  id: number;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface SavedMessage {
  role: 'user' | 'assistant';
  content: string;
  reply: Omit<ChatReply, 'answer' | 'conversation_id'> | null;
}

export interface ChatBoard {
  fen: string;
  color: Color;
  caption: string;
  arrows: string[];
  squares: string[];
  line: { san: string; uci: string; fen: string }[];
  ask: boolean;
  game_id: number | null;
  ply: number | null;
}

export interface MoveCheck {
  verdict: 'best' | 'good' | 'fine' | 'mistake' | 'blunder';
  san: string;
  loss: number;
  best_uci: string;
  best_san: string;
  line: string;
  best_line: string;
  why: string | null;
}

export interface EngineMove {
  uci: string;
  san: string;
  /** From White's side: "+1.3", "M3", "-M3". */
  eval: string;
  white_win: number;
  loss: number;
  line: string;
}

export interface Exploration {
  eval: string;
  white_win: number;
  game_over: string | null;
  lines: EngineMove[];
  played: EngineMove | null;
}

export interface CustomTwin {
  attack: number;
  trades: number;
  pawns: number;
  caution: number;
  rating: number;
}

export interface SparOptions {
  custom?: CustomTwin;
  version?: number;
  focus?: string;
  level?: 'easy' | 'normal' | 'hard';
}

export interface SparReport {
  decisions: number;
  loss_per_move: number;
  good: number;
  mistakes: number;
  costly: { ply: number; fen: string; san: string; uci: string; best_uci: string; best_san: string; loss: number; title: string; text: string }[];
  aim: { key: string; label: string; moves: number; of: number; usual: number | null; loss: number | null }[];
  past: {
    same: number;
    different: number;
    better: number;
    worse: number;
    examples: { ply: number; fen: string; you: string; you_uci: string; past: string; past_uci: string; past_pct: number; gain: number }[];
  } | null;
}

export interface TwinVersion {
  id: number;
  kind: 'snapshot' | 'period';
  name: string;
  start: string;
  end: string;
  games: number;
  positions: number;
  rating: number;
  made: string;
  same_as_now_pct: number | null;
}

export interface Versions {
  versions: TwinVersion[];
  max: number;
  min_games: number;
  games: number;
  first: string | null;
  last: string | null;
  months: { month: string; games: number; rating: number | null }[];
}

export type SessionDrill = Drill & { kind: 'tactics' | 'positional' | 'opening' | 'endgame' };

interface WeekPart {
  games: number;
  wins: number;
  draws: number;
  losses: number;
  loss_per_move: number | null;
  drills: number;
  solved: number;
}

export interface Week {
  now: WeekPart;
  before: WeekPart;
  practice_days: number;
  top_mistake: { key: string; title: string; count: number } | null;
  text: string;
}

export interface Endgame {
  key: string;
  group: string;
  title: string;
  goal: 'win' | 'draw';
  fen: string;
  color: Color;
  teach: string;
  game_id: number | null;
  ply: number | null;
  tries: number;
  solved: boolean;
}

export interface EndgameAnswer {
  san: string;
  fen: string;
  reply: { uci: string; san: string } | null;
  status: 'playing' | 'solved' | 'slipped';
  text: string;
  best: { uci: string; san: string; line: string } | null;
  /** What kind of mistake a slip was, when it has a name. */
  kind: string | null;
  /** Judged by a tablebase (true) or the engine (false); null when the rules ended the game. */
  exact: boolean | null;
}

export interface Goal {
  id: number;
  text: string;
  since: string;
}

export interface MistakeConcept {
  key: string;
  group: 'Tactical' | 'Positional' | 'Strategic' | 'Endgame';
  title: string;
  what: string;
  advice: string;
  count: number;
  games: number;
  avg_loss: number;
  rate: number;
  opponents: number;
  older: number;
  newer: number;
  verdict: 'more' | 'less' | 'unclear';
  practiced: number;
  solved: number;
  examples: { game_id: number; ply: number; san: string; text: string; loss: number; opponent: string; date: string }[];
}

export interface MistakeLibrary {
  games: number;
  moves: number;
  mistakes: number;
  concepts: MistakeConcept[];
  winning: { reached: number; slipped: number; rate: number; opponents: number; verdict: 'more' | 'less' | 'unclear' } | null;
}

export interface PredictPosition {
  game_id: number;
  ply: number;
  fen: string;
  color: Color;
  last: string | null;
}

export interface PredictRecord {
  answered: number;
  recalled: number;
  twin_asked: number;
  twin_right: number;
  judged: number;
  better: number;
  worse: number;
}

export interface PredictReveal {
  game: { opponent: string; date: string; opening: string | null; result: string };
  original: { uci: string; san: string; loss: number };
  today: { uci: string; san: string; loss: number | null };
  best: { uci: string; san: string };
  guess: { original: string; twin: string | null };
  twin: { uci: string; san: string; pct: number } | null;
  recalled: boolean;
  twin_right: boolean | null;
  concept: { key: string; title: string } | null;
  explanation: string[];
  record: PredictRecord;
}

export interface ChatReply {
  answer: string;
  mode: 'llm' | 'offline';
  citations: { game_id: number; ply: number; label: string }[];
  insights_used: string[];
  unverified_numbers: string[];
  /** Missing on answers saved before the coach could show boards. */
  boards?: ChatBoard[];
  /** A practice session the coach suggests. */
  practice?: { concept: string; title: string; positions: number } | null;
  conversation_id: number | null;
}

export interface ChatStatus {
  llm_enabled: boolean;
  provider: string | null;
  model: string | null;
  daily_limit: number;
}

export interface Validation {
  status: 'ok' | 'no_findings' | 'insufficient';
  message: string;
  train_games: number;
  test_games: number;
  findings: {
    key: string;
    label: string;
    kind: string;
    train_diff: number;
    test_diff: number | null;
    test_moves: number;
    holds_up: boolean | null;
  }[];
  held_up: number;
  checked: number;
  /** The same check on raw differences with no statistical filters. */
  baseline?: { checked: number; held_up: number; chance_pct: number } | null;
}

export interface StudyItem {
  key: string;
  title: string;
  why: string;
  action: string;
  opening?: { name: string; color: Color };
  line?: { fen: string; moves: string; games: number; delta_pct: number; exit_eval: ExitEval | null } | null;
  drills?: { dimension: string; value: string };
}

export interface StudyPlan {
  keep: StudyItem[];
  review: StudyItem[];
  train: StudyItem[];
  drills_available: number;
  drill_progress: { total: number; practiced: number; due: number; mastered: number };
}

export interface Drill {
  game_id: number;
  ply: number;
  fen: string;
  color: Color;
  played_san: string;
  played_uci: string;
  best_uci: string;
  best_san: string;
  win_pct_loss: number;
  opponent: string;
  date: string;
  opening: string | null;
  status: 'new' | 'review';
  box: number;
}

export type LeftBy = 'you' | 'opponent' | 'book_end' | null;

export interface RepertoireGame {
  game_id: number;
  played_at: string;
  color: Color;
  result: 'win' | 'draw' | 'loss';
  opponent: string;
  opening_name: string | null;
  speed: string;
  left_by: LeftBy;
  ply: number | null;
  san?: string;
  move_label?: string;
  book_san?: string;
  followed_plies: number;
}

export interface RepertoireDeviation {
  color: Color;
  fen: string;
  ply: number;
  move_label: string;
  usual_san: string;
  usual_uci: string;
  usual_share_pct: number;
  position_games: number;
  usual_games: number;
  played: { san: string; uci: string; times: number }[];
  times: number;
  recent_results: Partial<Record<'win' | 'draw' | 'loss', number>>;
  avg_win_pct_loss: number | null;
  usual_stats: ResultStats;
  other_stats: ResultStats | null;
  game_ids: number[];
}

export interface RepertoireSurprise {
  color: Color;
  fen: string;
  ply: number;
  move_label: string;
  san: string;
  times: number;
  stats: ResultStats;
  game_ids: number[];
}

export interface Repertoire {
  enough_games: boolean;
  reference_games: number;
  recent_games: number;
  needed?: number;
  settings?: { max_ply: number; min_games: number; min_share_pct: number };
  summary?: {
    you_left: number;
    opponent_left: number;
    book_ended: number;
    stayed: number;
    avg_moves_in_book: number;
    results: Partial<Record<'you' | 'opponent' | 'book_end' | 'stayed', ResultStats>>;
  };
  lines?: Record<Color, { positions: number; text: string; line: { ply: number; san: string; by_player: boolean; games: number; share_pct: number }[] }>;
  deviations?: RepertoireDeviation[];
  surprises?: RepertoireSurprise[];
  games?: RepertoireGame[];
}

export interface PrepStats {
  games: number;
  score_pct: number | null;
  expected_pct: number | null;
  delta_pct: number | null;
  confidence: Confidence;
  /** Mean of (your rating - opponent's rating): where the expected score comes from. */
  avg_rating_gap: number | null;
}

/** How games stood after move 12, from your side (better/worse = half a pawn or more). */
export interface PrepColor {
  my_color: Color;
  their_games: number;
  their_openings: { name: string; eco: string | null; their_share_pct: number; their_stats: PrepStats; your_stats: PrepStats | null }[];
  expected_line: {
    steps: { ply: number; who: 'you' | 'them'; san: string; uci: string; share_pct: number; games: number; note: string | null; alternatives: { san: string; share_pct: number; games: number }[] }[];
    moves: string;
    final_fen: string;
    stop_reason: string;
  };
}

export interface Prep {
  you: string;
  opponent: string;
  as_white: PrepColor;
  as_black: PrepColor;
  their_weaknesses: { key: string; label: string; claim: string }[];
  their_strengths: { key: string; label: string; claim: string }[];
}

export interface TwinSignature {
  game_id: number;
  ply: number;
  fen: string;
  san: string;
  twin_pct: number;
  generic_pct: number;
  generic_choice: string;
  times: number;
}

export interface TwinTrait {
  trait: string;
  label: string;
  weight: number;
  /** How much more (or less) often than a typical player of the same rating, in the same positions. */
  factor: number;
}

/** A trained twin on this server: anyone's twin can be played. */
export interface TwinListItem {
  handle: string;
  name: string;
  platform: string;
  rating: number;
  ratings?: Record<string, number>;
  games: number;
  twin_top1_pct: number | null;
  trained_at: string;
}

export interface TwinInfo {
  trained_at: string;
  base_model: string;
  games: number;
  positions: number;
  rating: number;
  /** The speed this twin stands for, and the same results for each speed with enough games (older twins lack them). */
  speed?: string;
  speed_games?: number;
  speeds?: Record<string, { rating: number; speed_games: number; speed_positions: number; holdout_games: number; holdout_positions: number }>;
  holdout_games: number;
  holdout_positions: number;
  generic_top1_pct: number;
  layer_top1_pct: number;
  twin_top1_pct: number;
  memory_coverage_pct: number;
  memory_positions: number;
  traits: TwinTrait[];
  evolution: {
    older: { from: string; to: string };
    newer: { from: string; to: string };
    changes: { trait: string; label: string; then: number; now: number }[];
  } | null;
  generic_avg_prob_pct: number;
  /** Held-out results by kind of position; percentages only where there are enough moves (older twins lack this). */
  by_kind?: { key: string; label: string; moves: number; twin_pct?: number; typical_pct?: number }[];
  twin_avg_prob_pct: number;
  train_loss: number[];
  signature: TwinSignature[];
  /** How often the player gives material away vs. what the raw network predicted (older twins lack this). */
  safety?: { f1: number; f3: number; played_pct: number; network_pct: number };
}

export interface TwinState {
  available: boolean;
  status: { state: 'idle' | 'running' | 'done' | 'error'; step?: string; error?: string };
  model: TwinInfo | null;
}

export interface TwinMoveOption {
  uci: string;
  san: string;
  pct: number;
  generic_pct: number;
}

export interface TwinPrediction {
  trained: boolean;
  memory_visits?: number;
  game_over: boolean;
  result?: string;
  moves: TwinMoveOption[];
}

export interface TwinMove {
  trained: boolean;
  game_over: boolean;
  move: TwinMoveOption;
  top: TwinMoveOption[];
  fen_after: string;
  game_over_after: boolean;
  result: string | null;
}

export interface ForecastLine {
  opening: string;
  family: string;
  pct: number;
  line: string;
  your_games: number;
  your_score_pct: number | null;
  your_delta_pct: number | null;
}

export type Forecast =
  | { ready: false; missing: ('you' | 'opponent')[] }
  | { ready: true; you: string; opponent: string; as_white: ForecastLine[]; as_black: ForecastLine[] };

export interface StyleFacts {
  player: string;
  games: number;
  score_pct: number | null;
  openings: Record<Color, { name: string; games: number; share_pct: number; score_pct: number | null; expected_pct: number | null }[]>;
  first_move_as_white: { move: string; games: number; pct: number }[];
  reply_to_e4: { move: string; games: number; pct: number }[];
  reply_to_d4: { move: string; games: number; pct: number }[];
  structures: { structure: string; label: string; share_pct: number; loss_per_move: number | null }[];
  tension: { tension: string; label: string; share_pct: number }[];
  checks_pct: number;
  captures_pct: number;
  castling: Record<string, number>;
  early_queen_trade_pct: number;
  endgame_reached_pct: number;
  endgames: { type: string; games: number; score_pct: number | null; loss_per_move: number | null }[];
  time_trouble_pct: number;
  time_trouble_score_pct: number | null;
  avg_game_moves: number | null;
  draw_pct: number;
}

export interface OpeningSuggestion {
  name: string;
  side: Color;
  moves: string;
  structure: string;
  tension: string;
  why: string;
  reasons: string[];
}

export interface StylePlan {
  lean_into_strengths: OpeningSuggestion[];
  train_weaknesses: OpeningSuggestion[];
  focus: { kind: string; title: string; detail: string; drills: { dimension: string; value: string } | null }[];
  strengths: string[];
  weaknesses: string[];
}

export interface StyleReport {
  facts: StyleFacts;
  plan: StylePlan;
  report: { text: string; mode: 'llm' | 'offline'; note?: string };
}

export interface Filters {
  color?: Color;
  speed?: string[];
  rated_only?: boolean;
  /** Only games from the last N days. */
  days?: number;
}

export interface TimelinePoint {
  /** First day of the bucket (YYYY-MM-DD). */
  start: string;
  unit: 'day' | 'week' | 'month';
  games: number;
  score_pct: number | null;
  rolling_games: number;
  rolling_score_pct: number | null;
  rolling_expected_pct: number | null;
  rating: number | null;
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

type Query = Record<string, string | number | boolean | string[] | undefined | null>;

export function qs(params: Query): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === '') continue;
    if (Array.isArray(v)) v.forEach((x) => sp.append(k, x));
    else sp.append(k, String(v));
  }
  const s = sp.toString();
  return s ? `?${s}` : '';
}

let accountsOn = false;
let unauthorized: (() => void) | null = null;

/** Called when the server says nobody is signed in (servers with accounts). Returns how to stop. */
export function onUnauthorized(f: () => void) {
  unauthorized = f;
  return () => {
    unauthorized = null;
  };
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  return requestRaw<T>(path, init);
}

async function requestRaw<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      ...init,
      headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
    });
  } catch {
    throw new ApiError(0, `Can't reach the API${API_URL ? ` at ${API_URL}` : ''}. Is the server running?`);
  }
  if (res.status === 401 && !path.startsWith('/auth/')) {
    if (accountsOn) {
      unauthorized?.(); // the session ended: the account gate shows the sign-in screen
    } else if (RNPlatform.OS === 'web') {
      // The shared sign-in ran out (or the password changed): back to the sign-in page, then here again.
      const here = window.location.pathname + window.location.search;
      window.location.assign(`/login?next=${encodeURIComponent(here)}`);
    }
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail);
    } catch {}
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export const u = (handle: string) => `/players/${encodeURIComponent(handle.trim().toLowerCase())}`;

export function handleFor(platform: Platform, name: string): string {
  const n = name.trim();
  return platform === 'lichess' ? n : `${platform}:${n}`;
}

export function platformOf(handle: string): Platform {
  const p = handle.split(':')[0];
  return p === 'chesscom' || p === 'pgn' ? p : 'lichess';
}

export const PLATFORM_LABEL: Record<Platform, string> = { lichess: 'Lichess', chesscom: 'Chess.com', pgn: 'PGN upload' };

export const api = {
  session: async () => {
    const s = await request<Session>('/session');
    accountsOn = s.accounts;
    return s;
  },
  signIn: (username: string, password: string) => request<SignedIn>('/auth/login', { method: 'POST', body: JSON.stringify({ username, password }) }),
  signUp: (username: string, password: string, invite?: string, source?: string) =>
    request<SignedIn>('/auth/signup', { method: 'POST', body: JSON.stringify({ username, password, invite, source }) }),
  recover: (username: string, code: string, password: string) =>
    request<SignedIn>('/auth/recover', { method: 'POST', body: JSON.stringify({ username, code, password }) }),
  signOut: () => request<void>('/auth/logout', { method: 'POST' }),
  googleStart: (body: { invite?: string; source?: string; link?: boolean; password?: string }) => request<{ url: string }>('/auth/google/start', { method: 'POST', body: JSON.stringify(body) }),
  setPassword: (password: string, current?: string) =>
    request<void>('/me/password', { method: 'POST', body: JSON.stringify({ password, current }) }),
  unlinkGoogle: (password: string) => request<void>('/me/google', { method: 'DELETE', body: JSON.stringify({ password }) }),
  newRecoveryCode: (password?: string) =>
    request<{ recovery_code: string }>('/me/recovery-code', { method: 'POST', body: JSON.stringify({ password }) }),
  claim: (code: string) => request<{ claimed: number }>('/me/claim', { method: 'POST', body: JSON.stringify({ code }) }),
  signOutEverywhere: () => request<void>('/me/sign-out-everywhere', { method: 'POST' }),
  deleteAccount: (username: string, password?: string) =>
    request<void>('/me', { method: 'DELETE', body: JSON.stringify({ username, password }) }),
  players: () => request<Player[]>('/players'),
  startImport: (username: string, body: { max_games?: number; perf_types?: string[]; older?: boolean }, force = false) =>
    request<Player>(`${u(username)}/import${qs({ force: force || undefined })}`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  player: (username: string) => request<Player>(u(username)),
  deletePlayer: (handle: string) => request<void>(u(handle), { method: 'DELETE' }),
  loadDemo: () => request<Player>('/demo', { method: 'POST' }),
  uploadPgn: (handle: string, pgn: string) =>
    request<{ player: Player; stored: number; skipped: number }>(`${u(handle)}/pgn`, { method: 'POST', body: JSON.stringify({ pgn }) }),
  analyze: (handle: string, max_games = 200) =>
    request<Player>(`${u(handle)}/analyze`, { method: 'POST', body: JSON.stringify({ max_games }) }),
  summary: (username: string, f: Filters = {}) => request<Summary>(`${u(username)}/summary${qs({ ...f })}`),
  openings: (username: string, f: Filters & { group_by?: 'family' | 'variation'; min_games?: number } = {}) =>
    request<OpeningRow[]>(`${u(username)}/openings${qs({ ...f })}`),
  tree: (username: string, f: Filters & { fen?: string } = {}) => request<Tree>(`${u(username)}/tree${qs({ ...f })}`),
  games: (
    username: string,
    f: Filters & { opening?: string; eco?: string; result?: string; q?: string; mistake?: string; structure?: string; castling?: string; ended?: string; material?: string; opp_min?: number; opp_max?: number; since?: string; until?: string; limit?: number; offset?: number } = {},
  ) => request<GamesPage>(`${u(username)}/games${qs({ ...f })}`),
  timeline: (username: string, f: Filters = {}) => request<TimelinePoint[]>(`${u(username)}/timeline${qs({ ...f })}`),
  game: (username: string, id: number) => request<GameDetail>(`${u(username)}/games/${id}`),
  profile: (username: string) => request<Profile>(`${u(username)}/profile`),
  validation: (username: string) => request<Validation>(`${u(username)}/validation`),
  study: (username: string) => request<StudyPlan>(`${u(username)}/study`),
  drillAttempt: (username: string, a: { game_id: number; ply: number; correct: boolean }) =>
    request<{ box: number; next_review: string; mastered: boolean }>(`${u(username)}/drills/attempt`, {
      method: 'POST',
      body: JSON.stringify(a),
    }),
  repertoire: (username: string, recent = 30) => request<Repertoire>(`${u(username)}/repertoire${qs({ recent })}`),
  prep: (username: string, opponent: string) => request<Prep>(`${u(username)}/prep${qs({ opponent: opponent.trim().toLowerCase() })}`),
  drills: (username: string, f: { dimension?: string; value?: string; limit?: number } = {}) =>
    request<Drill[]>(`${u(username)}/drills${qs({ ...f })}`),
  twin: (username: string) => request<TwinState>(`${u(username)}/twin`),
  trainTwin: (username: string) => request<{ status: TwinState['status'] }>(`${u(username)}/twin/train`, { method: 'POST' }),
  /** Keep only games at these speeds; the others are removed and later syncs skip them. */
  setSpeeds: (username: string, speeds: string[]) =>
    request<Player>(`${u(username)}/speeds`, { method: 'PUT', body: JSON.stringify({ speeds }) }),
  setTwinSpeed: (username: string, speed: string) =>
    request<{ model: TwinInfo }>(`${u(username)}/twin/speed`, { method: 'PUT', body: JSON.stringify({ speed }) }),
  twins: () => request<TwinListItem[]>(`/players/-/twins`),
  twinPredict: (username: string, fen: string, speed?: string) =>
    request<TwinPrediction>(`${u(username)}/twin/predict`, { method: 'POST', body: JSON.stringify({ fen, speed }) }),
  practiceReview: (username:string, moves:string[], offset:number, black:boolean) =>
    request<{fen:string;ply:number;played:string;predicted:string;alternative:string|null;risk:number;visits:number;flagged:number;decisions:number}>(`${u(username)}/practice-review`,{method:'POST',body:JSON.stringify({moves,offset,black})}),
  spar: (username: string, variant: string, fen: string, options: SparOptions = {}) =>
    request<{ game_over: boolean; move?: TwinMoveOption; target?: number; aim?: string[]; aim_keys?: string[]; history?: { games: number; start: string; end: string; rating: number } }>(
      `${u(username)}/spar/${variant}`,
      { method: 'POST', body: JSON.stringify({ fen, ...options }) },
    ),
  sparReport: (username: string, a: { moves: string[]; offset: number; black: boolean; version?: number; aim?: string[] }) =>
    request<SparReport>(`${u(username)}/spar-report`, { method: 'POST', body: JSON.stringify(a) }),
  versions: (username: string) => request<Versions>(`${u(username)}/twin/versions`),
  makeVersion: (username: string, a: { kind: 'snapshot' | 'period'; name?: string; start?: string; end?: string }) =>
    request<TwinVersion>(`${u(username)}/twin/versions`, { method: 'POST', body: JSON.stringify(a) }),
  deleteVersion: (username: string, id: number) => request<void>(`${u(username)}/twin/versions/${id}`, { method: 'DELETE' }),
  practiceSession: (username: string, limit: number) => request<SessionDrill[]>(`${u(username)}/session${qs({ limit })}`),
  week: (username: string) => request<Week>(`${u(username)}/week${qs({ tz: -new Date().getTimezoneOffset() })}`),
  endgames: (username: string) => request<{ items: Endgame[]; solved: number }>(`${u(username)}/endgames`),
  endgameMove: (username: string, key: string, moves: string[]) =>
    request<EndgameAnswer>(`${u(username)}/endgames/move`, { method: 'POST', body: JSON.stringify({ key, moves }) }),
  goals: (username: string) => request<Goal[]>(`${u(username)}/goals`),
  addGoal: (username: string, text: string) => request<Goal>(`${u(username)}/goals`, { method: 'POST', body: JSON.stringify({ text }) }),
  deleteGoal: (username: string, id: number) => request<void>(`${u(username)}/goals/${id}`, { method: 'DELETE' }),
  twinMove: (username: string, fen: string, temperature = 1) =>
    request<TwinMove>(`${u(username)}/twin/move`, { method: 'POST', body: JSON.stringify({ fen, temperature }) }),
  forecast: (username: string, opponent: string) =>
    request<Forecast>(`${u(username)}/twin/forecast${qs({ opponent: opponent.trim().toLowerCase() })}`),
  chessprint: (username: string, versus: PrintVersus = 'half') => request<ChessPrintReport>(`${u(username)}/chessprint${qs({ versus })}`),
  today: (username: string) => request<Today>(`${u(username)}/today${qs({ tz: -new Date().getTimezoneOffset() })}`),
  style: (username: string) => request<StyleReport>(`${u(username)}/style`),
  mistakes: (username: string) => request<MistakeLibrary>(`${u(username)}/mistakes`),
  checkMove: (username: string, fen: string, move: string) =>
    request<MoveCheck>(`${u(username)}/check-move`, { method: 'POST', body: JSON.stringify({ fen, move }) }),
  explore: (username: string, fen: string, played: string | null) =>
    request<Exploration>(`${u(username)}/explore`, { method: 'POST', body: JSON.stringify({ fen, played }) }),
  predict: (username: string, limit: number) =>
    request<{ twin: boolean; positions: PredictPosition[]; record: PredictRecord }>(`${u(username)}/predict${qs({ limit })}`),
  predictAnswer: (username: string, a: { game_id: number; ply: number; today: string; original: string; twin: string | null }) =>
    request<PredictReveal>(`${u(username)}/predict`, { method: 'POST', body: JSON.stringify(a) }),
  chatStatus: () => request<ChatStatus>('/chat/status'),
  /** Ask the coach and save the exchange (in a new conversation if there is no id yet). */
  chat: (username: string, question: string, conversation_id: number | null) =>
    request<ChatReply>(`${u(username)}/chat`, {
      method: 'POST',
      body: JSON.stringify({ messages: [{ role: 'user', content: question }], save: true, conversation_id }),
    }),
  conversations: (username: string) => request<Conversation[]>(`${u(username)}/conversations`),
  conversation: (username: string, id: number) => request<Conversation & { messages: SavedMessage[] }>(`${u(username)}/conversations/${id}`),
  deleteConversation: (username: string, id: number) => request<void>(`${u(username)}/conversations/${id}`, { method: 'DELETE' }),
};

export type PrintRegion = 'queen' | 'knight' | 'bishop' | 'pawn' | 'king' | 'rook';
/** A fixed period, the best rating stretch, or a date ("2026-01-01") to compare before and after. */
export type PrintVersus = 'half' | '1m' | '3m' | '6m' | '12m' | 'peak' | `20${string}`;
export type EvidenceLevel = 'confirmed' | 'supported' | 'emerging' | 'inconclusive';

export interface PrintVisual {
  seed: number;
  density: number;
  curvature: number;
  branching: number;
  regularity: number;
  openings: number;
  same_move_pct: number;
}

export interface PrintRegionReport {
  piece: string;
  title: string;
  headline: string;
  text: string;
  preference: number | null; // 0.5 = typical for the rating
  effect: number | null;
  range: [number, number] | null;
  evidence: EvidenceLevel;
  ability: { score: number | null; points: number | null; evidence: EvidenceLevel; moves: number; games: number; context: string };
  example: null | { id: number; ply: number; san: string; uci: string; fen: string; color: Color; opponent: string; opening: string | null; date: string; caption: string };
  details: { name: string; played_pct: number | null; expected_pct: number | null; opponents_pct: number | null; opponents_expected_pct: number | null; decisions: number }[];
}

interface PrintSpan {
  games: number;
  start: string;
  end: string;
}

export type PrintEvolution =
  | { ready: false; versus: PrintVersus; reason: string }
  | {
      ready: true;
      versus: PrintVersus;
      then: PrintSpan;
      now: PrintSpan;
      changes: { region: PrintRegion; title: string; up: boolean; size: number; text: string }[];
      then_visual: PrintVisual;
      now_visual: PrintVisual;
      then_preference: Record<PrintRegion, number | null>;
      now_preference: Record<PrintRegion, number | null>;
    };

export interface ReadyPrint extends PrintSpan {
  state: 'ready';
  version: number;
  speeds: Record<string, number>;
  archetype: { name: string; piece: string; about: string; secondary: string | null; evidence: EvidenceLevel };
  regions: Record<PrintRegion, PrintRegionReport>;
  visual: PrintVisual;
  evolution: PrintEvolution;
  signature_opening: { name: string; color: Color; games: number } | null;
  surprise: string | null;
}

export type ChessPrintReport =
  | ReadyPrint
  | { state: 'building'; done: number; total: number }
  | { state: 'few'; games: number; needed: number }
  | { state: 'error'; error: string }
  | { state: 'unavailable' };

export interface Today {
  streak: number;
  done_today: boolean;
  week: boolean[]; // the last seven days, today last
  insights: { kind: 'change' | 'weakness' | 'strength'; title: string; text: string; to: string; params: Record<string, string> }[];
}
