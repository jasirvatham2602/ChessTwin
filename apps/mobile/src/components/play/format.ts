import type { Result } from '@/lib/api-play';

type Tone = 'good' | 'bad' | 'neutral';

export const RESULT: Record<Result, { label: string; tone: Tone }> = {
  win: { label: 'Won', tone: 'good' },
  loss: { label: 'Lost', tone: 'bad' },
  draw: { label: 'Draw', tone: 'neutral' },
};

export const ENDED: Record<string, string> = {
  checkmate: 'checkmate',
  resign: 'resignation',
  timeout: 'time',
  stalemate: 'stalemate',
  repetition: 'repetition',
  insufficient: 'insufficient material',
  fifty_move: 'fifty-move rule',
  agreement: 'agreement',
};

/** The server's times are UTC without saying so. */
export function day(iso: string): string {
  const d = new Date(/([zZ]|[+-]\d\d:?\d\d)$/.test(iso) ? iso : `${iso}Z`);
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
}

/** "4.2 s", "1:05". */
export function secs(ms: number): string {
  if (ms < 60_000) return `${(ms / 1000).toFixed(ms < 10_000 ? 1 : 0)} s`;
  const s = Math.round(ms / 1000);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}
