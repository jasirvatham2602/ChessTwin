import type { ExitEval, ResultStats } from './api';

/** Centipawns -> "+0.4" style pawn units. */
export function fmtEval(cp: number): string {
  const p = cp / 100;
  return `${p > 0 ? '+' : ''}${p.toFixed(1)}`;
}

/** Centiseconds -> "2:05". */
export function fmtClock(cs: number): string {
  const s = Math.max(0, Math.round(cs / 100));
  const m = Math.floor(s / 60);
  return `${m}:${String(s % 60).padStart(2, '0')}`;
}

/** "after move 12: better in 18 of 40, worse in 9 (median +0.3)". */
export function fmtExit(e: ExitEval | null | undefined, prefix = 'after move 12'): string {
  if (!e) return '';
  return `${prefix}: better in ${e.better} of ${e.games}, worse in ${e.worse} (median ${fmtEval(e.median_cp)})`;
}

/**
 * One plain sentence explaining a result against the rating expectation, e.g.
 * "Opponents averaged 45 points lower, so the ratings predict 56.2%. You scored 53.8%: about as expected."
 */
export function explainResult(s: ResultStats): string | null {
  if (s.expected_pct == null || s.score_pct == null) return null;
  const gap = s.avg_rating_gap;
  const who =
    gap == null
      ? 'From the ratings'
      : Math.abs(gap) < 10
        ? 'Opponents were rated about the same as you'
        : `Opponents averaged ${Math.abs(gap)} points ${gap > 0 ? 'lower' : 'higher'} than you`;
  const d = s.delta_pct ?? 0;
  const verdict =
    s.confidence === 'insufficient'
      ? 'too few games to tell'
      : s.confidence === 'significant'
        ? d > 0
          ? 'clearly better than expected'
          : 'clearly worse than expected'
        : Math.abs(d) < 5
          ? 'about as expected'
          : `${d > 0 ? 'above' : 'below'} expected, but with ${s.games} games that could still be luck`;
  return `${who}, so the ratings predict ${s.expected_pct}%. You scored ${s.score_pct}%: ${verdict}.`;
}

/** React Native Web passes `hovered` to Pressable style callbacks; native platforms don't. */
export function hovered(state: object): boolean {
  return !!(state as { hovered?: boolean }).hovered;
}

/** "2025-10" -> "Oct 2025" */
export function monthName(m: string): string {
  return new Date(Number(m.slice(0, 4)), Number(m.slice(5, 7)) - 1, 1).toLocaleDateString(undefined, { month: 'short', year: 'numeric' });
}
