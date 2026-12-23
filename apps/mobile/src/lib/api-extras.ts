// After-game debriefs, opening pages, style comparisons, the arena, tournament folders and the coach's workspace.

import { qs, request, u, type Color, type Drill, type EvidenceLevel, type PrintRegion, type PrintRegionReport, type PrintVersus, type PrintVisual } from './api';

export interface DebriefItem {
  game_id: number;
  seen: boolean;
  title: string;
  text: string;
  ply: number | null;
  move: number | null;
  decisive: boolean;
  concept: string | null;
  result: 'win' | 'draw' | 'loss';
  opponent: string;
  opp_rating: number | null;
  color: Color;
  speed: string;
  played_at: string;
  url: string | null;
  opening: string | null;
}
export interface DebriefDetail extends DebriefItem {
  fix: Drill[];
  advice: string | null;
  kind: string | null;
}
export interface Debriefs {
  watching: boolean;
  can_watch: boolean;
  desktop: boolean;
  items: DebriefItem[];
}

export interface OpeningCard {
  name: string;
  side: Color;
  moves: string;
  structure: string;
  tension: string;
  why: string;
  reasons?: string[];
}
export interface OpeningLibrary {
  openings: (OpeningCard & { games: number; chosen: boolean })[];
  strengths: OpeningCard[];
  stretch: OpeningCard[];
  discover: OpeningCard[];
  tested: boolean;
}
export interface OpeningPage extends OpeningCard {
  /** In the player's own repertoire. */
  chosen: boolean;
  center: string;
  opening: string[];
  fen: string;
  plans: string[];
  theirs: string[];
  breaks: string;
  end: string;
  kind: { structure: string; tension: string };
  fit: { kind: 'strength' | 'weakness'; text: string }[];
  record: { games: number; score_pct: number | null; expected_pct: number | null };
  quiz: { fen: string; line: string[]; options: { plan: string; san: string; why: string; best: boolean }[] };
  similar: string[];
  examples: { id: number; opponent: string; result: string; date: string; name: string }[];
  models: { id: number; handle: string; player: string; rating: number; opponent: string; date: string; url: string | null }[];
}

type NotReady = { state: 'building'; done: number; total: number } | { state: 'few'; games: number; needed: number } | { state: 'error'; error: string } | { state: 'unavailable' };
export interface SimilarPlayer {
  handle: string;
  name: string;
  games: number;
  rating: number | null;
  reference: boolean;
  closeness: number;
  range: [number, number];
  clear: boolean;
  shared: string[];
}
export type Similar = NotReady | { state: 'ready'; players: SimilarPlayer[]; pending: Omit<SimilarPlayer, 'closeness' | 'range' | 'clear' | 'shared'>[] };
interface Side {
  headline: string;
  preference: number | null;
  evidence: EvidenceLevel;
  ability: PrintRegionReport['ability'];
}
export interface PrintSide {
  archetype: { name: string; piece: string; about: string; secondary: string | null; evidence: EvidenceLevel };
  visual: PrintVisual;
  regions: Record<PrintRegion, PrintRegionReport>;
  games: number;
}
export type Compared =
  | (NotReady & { who: 'you' | 'them' })
  | {
      state: 'ready';
      name: string;
      handle: string;
      closeness: number;
      range: [number, number];
      you: PrintSide;
      them: PrintSide;
      rows: { region: PrintRegion; title: string; kind: 'shared' | 'opposite' | 'different' | 'typical'; you: Side; them: Side }[];
      shared: string[];
      meet: { opening: string; your_color: Color; you: number; them: number }[];
    };
type Example = NonNullable<PrintRegionReport['example']>;
export interface PrintPair {
  region: PrintRegion;
  title: string;
  up: boolean;
  then: Example | null;
  now: Example | null;
}

/** [centipawns, moves to mate] for White after each move. */
export type Evals = [number, number | null][];
/** A finished game against a twin, for the wall of small boards. */
export interface TwinBoard {
  id: number;
  white: string;
  black: string;
  result: string;
  note: string;
  moves: string[];
  evals: Evals | null;
  startFen: string | null;
  orientation: Color;
}
export interface ArenaGame {
  white: string;
  black: string;
  result: string;
  why: string;
  moves: string[];
  evals: Evals | null;
  pgn: string;
}
export interface ArenaMatch {
  round: number;
  match: number;
  /** Places in `players`; null while it isn't decided who plays. */
  a: number | null;
  b: number | null;
  score: [number, number];
  winner: number | null;
  tiebreak: boolean;
  games: number[];
  bye: boolean;
}
export interface ArenaEvent {
  id: number;
  name: string;
  status: 'running' | 'done' | 'error';
  format: 'round_robin' | 'knockout';
  created_at: string;
  played: number;
  /** null for a knockout: tied matches go on, so nobody knows yet. */
  total: number | null;
  opening: string[];
  error: string | null;
  champion: string | null;
  standings: { name: string; handle: string; rating: number; points: number; wins: number; draws: number; losses: number }[];
  players?: { name: string; handle: string; rating: number }[];
  rounds?: { name: string; matches: ArenaMatch[]; sits_out?: number[] }[];
  games?: ArenaGame[];
  live?: { white: string; black: string; round: number; match: number; moves: string[]; evals: Evals } | null;
}

export interface FolderOpponent {
  handle: string;
  name?: string;
  imported?: boolean;
  note: string;
  surprise: string;
  lines: string[];
}
export interface FolderBody {
  name: string;
  date: string | null;
  notes: string;
  opponents: FolderOpponent[];
}
export interface Folder extends FolderBody {
  id: number;
}

export interface Homework {
  id: number;
  concept: string;
  title: string;
  count: number;
  due: string | null;
  done: number;
  solved: number;
  complete: boolean;
  late: boolean;
  coach?: string;
}
export interface Student {
  id: number;
  handle: string;
  name: string;
  platform: string;
  last_game: string | null;
  rating: number | null;
  mistakes: { key: string; title: string; count: number }[];
  open_homework: number;
  homework: Homework[];
}
export interface StudentDetail extends Student {
  lesson: { title: string; text: string; concept: string | null; count: number | null }[];
  notes: { id: number; text: string; game_id: number | null; ply: number | null; created_at: string; game: string | null }[];
  progress: { month: string; games: number; loss_per_move: number }[];
  drills: { total: number; practiced: number; due: number; mastered: number };
  all_mistakes: { key: string; title: string; count: number }[];
}

/** How far practice on one kind of mistake has carried over. */
export interface Learned {
  key: string;
  title: string;
  tries: number;
  stage: 'recognized' | 'applied' | 'demonstrated' | null;
  text: string;
}

const json = (method: string, body: unknown) => ({ method, body: JSON.stringify(body) });

export const extras = {
  debriefs: (h: string) => request<Debriefs>(`${u(h)}/debriefs`),
  debrief: (h: string, game: number) => request<DebriefDetail>(`${u(h)}/debriefs/${game}`),
  seen: (h: string, game: number) => request<void>(`${u(h)}/debriefs/${game}/seen`, { method: 'POST' }),
  watch: (h: string, watch: boolean) => request<{ watching: boolean }>(`${u(h)}/watch`, json('PUT', { watch })),
  openings: (h: string) => request<OpeningLibrary>(`${u(h)}/opening-library`),
  opening: (h: string, name: string) => request<OpeningPage>(`${u(h)}/opening-page${qs({ name })}`),
  choose: (h: string, name: string, chosen: boolean) => request<{ openings: string[] }>(`${u(h)}/my-repertoire`, json('PUT', { name, chosen })),
  learning: (h: string) => request<Learned[]>(`${u(h)}/learning`),
  deleteTwin: (h: string) => request<void>(`${u(h)}/twin`, { method: 'DELETE' }),
  similar: (h: string) => request<Similar>(`${u(h)}/similar`),
  compare: (h: string, opponent: string) => request<Compared>(`${u(h)}/compare${qs({ opponent })}`),
  pair: (h: string, region: PrintRegion, versus: PrintVersus) => request<PrintPair>(`${u(h)}/chessprint/pair${qs({ region, versus })}`),
  twinBoards: (h: string) => request<TwinBoard[]>(`${u(h)}/twin-boards`),
  arena: (h: string) => request<ArenaEvent[]>(`${u(h)}/arena`),
  event: (h: string, id: number) => request<ArenaEvent>(`${u(h)}/arena/${id}`),
  startEvent: (h: string, body: { name: string; format: ArenaEvent['format']; handles: string[]; rounds: number; opening: string[] }) => request<ArenaEvent>(`${u(h)}/arena`, json('POST', body)),
  eventEvals: (h: string, id: number, game: number) => request<Evals>(`${u(h)}/arena/${id}/evals${qs({ game })}`),
  deleteEvent: (h: string, id: number) => request<void>(`${u(h)}/arena/${id}`, { method: 'DELETE' }),
  folders: (h: string) => request<Folder[]>(`${u(h)}/folders`),
  saveFolder: (h: string, body: FolderBody, id?: number) => request<Folder>(`${u(h)}/folders${id ? `/${id}` : ''}`, json(id ? 'PUT' : 'POST', body)),
  deleteFolder: (h: string, id: number) => request<void>(`${u(h)}/folders/${id}`, { method: 'DELETE' }),
  folderSummary: (h: string, id: number) => request<{ markdown: string }>(`${u(h)}/folders/${id}/summary`),
  homework: (h: string) => request<Homework[]>(`${u(h)}/homework`),
  students: (h: string) => request<Student[]>(`${u(h)}/students`),
  addStudent: (h: string, student: string) => request<StudentDetail>(`${u(h)}/students`, json('POST', { student })),
  student: (h: string, id: number) => request<StudentDetail>(`${u(h)}/students/${id}`),
  removeStudent: (h: string, id: number) => request<void>(`${u(h)}/students/${id}`, { method: 'DELETE' }),
  assign: (h: string, id: number, body: { concept: string; count: number; due: string | null }) => request<StudentDetail>(`${u(h)}/students/${id}/homework`, json('POST', body)),
  unassign: (h: string, id: number, item: number) => request<void>(`${u(h)}/students/${id}/homework/${item}`, { method: 'DELETE' }),
  note: (h: string, id: number, body: { text: string; game_id?: number | null; ply?: number | null }) => request<StudentDetail>(`${u(h)}/students/${id}/notes`, json('POST', body)),
  removeNote: (h: string, id: number, item: number) => request<void>(`${u(h)}/students/${id}/notes/${item}`, { method: 'DELETE' }),
};
