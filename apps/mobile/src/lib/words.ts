// Small phrases that more than one page uses.

import type { SharedPrint } from './api-social';
import { leanOf } from './match';

export const learned = (n: number | null | undefined) => (n ? `learned from ${n} games` : null);

const DOES: Record<ReturnType<typeof leanOf>, [string, string]> = {
  queen: ['attack', 'attack'],
  knight: ['improvise', 'improvise'],
  bishop: ['squeeze', 'squeeze'],
  pawn: ['push pawns', 'push pawns'],
  king: ['defend', 'defend'],
  rook: ['simplify', 'simplify'],
  none: ['do a bit of everything', 'mix it up'],
};

/** "You attack, they squeeze", from both prints; their type alone when yours isn't shared. */
export function styleLine(mine: SharedPrint | null, theirs: SharedPrint | null): string | null {
  if (!theirs) return null;
  if (!mine) return theirs.archetype.name;
  const a = leanOf(mine.regions);
  const b = leanOf(theirs.regions);
  return a === b ? (a === 'none' ? 'Two all-rounders' : `You both ${DOES[a][0]}`) : `You ${DOES[a][0]}, they ${DOES[b][1]}`;
}
