import type { IconName } from '@/components/ui';

import type { Insight, Validation } from './api';

/** One finding, phrased for someone who doesn't want statistics. */
export interface Signal {
  key: string;
  category: string;
  icon: IconName;
  title: string;
  sentence: string;
  /** e.g. "26% vs 4%" with what each number is. */
  yours: string;
  theirs: string;
  compare: string;
  value: number;
  ci: [number, number] | null;
  good: boolean;
  games: number;
  heldUp: boolean | null;
  insight: Insight;
}

const CATEGORY: Record<string, { label: string; icon: IconName }> = {
  opening: { label: 'Opening', icon: 'book-open' },
  phase: { label: 'Game phase', icon: 'layers' },
  structure: { label: 'Pawn structure', icon: 'grid' },
  tension: { label: 'Game situation', icon: 'activity' },
  time_pressure: { label: 'Game situation', icon: 'zap' },
  cluster: { label: 'Position type', icon: 'hexagon' },
  peer: { label: 'Overall', icon: 'users' },
};

export function baseDimension(dim: string) {
  return dim.replace(/^peer_/, '') || 'peer';
}

export function baseLabel(label: string) {
  return label.replace(/ vs\. rating peers$/, '');
}

const n1 = (x: unknown) => (typeof x === 'number' ? Math.round(x * 10) / 10 : '—');

export function toSignal(i: Insight, validation?: Validation): Signal {
  const d = i.data as Record<string, unknown>;
  const dim = baseDimension(i.dimension);
  const cat = CATEGORY[dim] ?? CATEGORY.peer;
  const good = i.kind === 'strength';
  const base = baseLabel(i.label);
  const validKey = i.key.replace(/^peer_/, '');
  const v = validation?.findings.find((f) => f.key === validKey);
  const common = {
    key: i.key,
    category: cat.label,
    icon: cat.icon,
    good,
    games: Number(d.games ?? 0),
    heldUp: v ? v.holds_up : null,
    insight: i,
  };
  if (i.dimension === 'opening') {
    return {
      ...common,
      title: good ? `${d.name} works for you as ${d.color}` : `${d.name} costs you points as ${d.color}`,
      sentence: `You score ${n1(d.score_pct)}% here; your ratings predict ${n1(d.expected_pct)}%.`,
      yours: `${n1(d.score_pct)}%`,
      theirs: `${n1(d.expected_pct)}%`,
      compare: 'your score vs. expected',
      value: Number(d.delta_pct ?? 0),
      ci: (d.ci95 as [number, number]) ?? null,
    };
  }
  if (d.metric === 'mistake_rate_vs_expected') {
    return {
      ...common,
      title: good ? `Strong: ${base}` : `Weak spot: ${base}`,
      sentence: `You slip up on ${n1(d.mean)}% of moves here. Players at your rating would on ${n1(d.rest_mean)}%.`,
      yours: `${n1(d.mean)}%`,
      theirs: `${n1(d.rest_mean)}%`,
      compare: 'your mistakes vs. peers',
      value: Number(d.diff ?? 0),
      ci: (d.ci95 as [number, number]) ?? null,
    };
  }
  return {
    ...common,
    title: good ? `Strong: ${base}` : `Weak spot: ${base}`,
    sentence: `You give away ${n1(d.mean)} win-chance points per move here, against ${n1(d.rest_mean)} in your other positions.`,
    yours: `${n1(d.mean)}`,
    theirs: `${n1(d.rest_mean)}`,
    compare: 'points lost per move: here vs. elsewhere',
    value: Number(d.diff ?? 0),
    ci: (d.ci95 as [number, number]) ?? null,
  };
}

/**
 * The clearest findings first: weaknesses and strengths that held up in newer games, preferring the
 * comparison with rating peers over the self-comparison for the same kind of position.
 */
export function topSignals(insights: Insight[], validation?: Validation, limit = 4, perCategory = 2): Signal[] {
  const clear = insights.filter((i) => i.kind === 'strength' || i.kind === 'weakness');
  const peerKeys = new Set(clear.filter((i) => i.dimension.startsWith('peer_')).map((i) => i.key.replace(/^peer_/, '')));
  const chosen = clear.filter((i) => i.dimension.startsWith('peer') || !peerKeys.has(i.key)).map((i) => toSignal(i, validation));
  const score = (s: Signal) =>
    (s.heldUp ? 4 : 0) + (s.good ? 0 : 2) + (s.insight.dimension === 'opening' ? 1 : 0) + Math.min(2, Math.abs(s.value) / 10);
  const sorted = chosen.sort((a, b) => score(b) - score(a));
  // Variety: at most `perCategory` per category.
  const out: Signal[] = [];
  const perCat: Record<string, number> = {};
  for (const s of sorted) {
    if ((perCat[s.category] ?? 0) >= perCategory) continue;
    perCat[s.category] = (perCat[s.category] ?? 0) + 1;
    out.push(s);
    if (out.length >= limit) break;
  }
  return out;
}
