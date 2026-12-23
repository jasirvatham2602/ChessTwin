// The words on a style match: a name for the pair and one sentence, from each player's clearest leaning.
// Words, never a percentage: the comparison measures direction, not sameness.

import type { EvidenceLevel, PrintRegion } from './api';

type Regions = Record<PrintRegion, { preference: number | null; evidence: EvidenceLevel }>;
type Lean = PrintRegion | 'none';

/** What someone does more than is typical for their rating, if anything stands out. */
export function leanOf(regions: Regions): Lean {
  let best: Lean = 'none';
  let most = 0.55; // a preference of 0.5 is typical
  for (const [r, x] of Object.entries(regions) as [PrintRegion, Regions[PrintRegion]][]) {
    if (x.evidence !== 'inconclusive' && (x.preference ?? 0) > most) {
      most = x.preference!;
      best = r;
    }
  }
  return best;
}

const DO: Record<Lean, [you: string, they: string]> = {
  queen: ['attack', 'attacks'],
  knight: ['improvise', 'improvises'],
  bishop: ['squeeze', 'squeezes'],
  pawn: ['push pawns', 'pushes pawns'],
  king: ['defend', 'defends'],
  rook: ['simplify', 'simplifies'],
  none: ['do a bit of everything', 'does a bit of everything'],
};

const SAME: Record<Lean, string> = {
  queen: 'Double Trouble',
  knight: 'Two Jazz Players',
  bishop: 'The Slow Squeeze',
  pawn: 'The Pawn Storm',
  king: 'The Double Fortress',
  rook: 'The Endgame Club',
  none: 'The All-Rounders',
};
const PAIR: Record<string, string> = {
  'king+queen': 'The Hammer and the Anvil',
  'knight+queen': 'Fire and Fireworks',
  'bishop+queen': 'The Spark and the Vise',
  'pawn+queen': 'The Charge and the Wall',
  'queen+rook': 'The Storm and the Calm',
  'none+queen': 'The Spear and the Toolbox',
  'bishop+knight': 'The Jazz Player and the Clockmaker',
  'knight+pawn': 'The Spark and the Builder',
  'king+knight': 'The Trickster and the Guard',
  'knight+rook': 'Chaos and Order',
  'knight+none': 'The Wild Card and the Full Deck',
  'bishop+pawn': 'The Architect and the Mason',
  'bishop+king': 'The Vise and the Vault',
  'bishop+rook': 'The Squeeze and the Harvest',
  'bishop+none': 'The Specialist and the Generalist',
  'king+pawn': 'The Moat and the March',
  'pawn+rook': 'The Long Road Home',
  'none+pawn': 'The Plow and the Toolbox',
  'king+rook': 'The Shield and the Scales',
  'king+none': 'The Guard and the Traveler',
  'none+rook': 'The Closer and the All-Rounder',
};

export interface MatchWords {
  title: string;
  /** On the page: "You attack. Maya squeezes." */
  line: string;
  /** On the picture, which other people read: "Josh attacks. Maya squeezes." */
  card: string;
}

export function matchWords(you: Regions, them: Regions, range: [number, number], theirName: string, names?: { you: string | null; them: string | null }): MatchWords {
  const a = leanOf(you);
  const b = leanOf(them);
  if (range[0] <= 0 && range[1] >= 0) return { title: 'Too close to call', line: 'These games don’t settle it yet. More games will.', card: 'Not enough games to settle it yet.' };
  const title = a === b ? SAME[a] : PAIR[[a, b].sort().join('+')];
  const first = names?.you ?? 'One';
  const second = names?.them ?? (names?.you ? 'The other' : 'the other');
  return {
    title,
    line: a === b ? `You both ${DO[a][0]}.` : `You ${DO[a][0]}. ${theirName} ${DO[b][1]}.`,
    card: a === b ? `Both ${DO[a][0]}.` : `${first} ${DO[a][1]}. ${second[0].toUpperCase()}${second.slice(1)} ${DO[b][1]}.`,
  };
}

/** How alike, in words. */
export const likeness = (x: number, clear: boolean) =>
  !clear ? 'No clear match' : x >= 0.75 ? 'Very similar' : x >= 0.4 ? 'Similar' : x > 0 ? 'Slightly similar' : x > -0.4 ? 'Slightly opposite' : 'Opposite';
