import { Chess, type Color, type Square } from 'chess.js';

const NAME = { p: 'pawn', n: 'knight', b: 'bishop', r: 'rook', q: 'queen', k: 'king' } as const;
const WORTH = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 0 } as const;
const FILES = 'abcdefgh';

/** Is a pawn of `color` on this square free of enemy pawns in front of it? */
function passed(g: Chess, sq: string, color: Color) {
  const f = FILES.indexOf(sq[0]);
  const r = Number(sq[1]);
  return !g.findPiece({ type: 'p', color: color === 'w' ? 'b' : 'w' }).some((p) => Math.abs(FILES.indexOf(p[0]) - f) <= 1 && (color === 'w' ? Number(p[1]) > r : Number(p[1]) < r));
}

const list = (g: Chess, squares: Square[]) =>
  squares
    .sort((a, b) => WORTH[g.get(a)!.type] - WORTH[g.get(b)!.type])
    .map((s) => `the ${NAME[g.get(s)!.type]} on ${s}`)
    .join(', ')
    .replace(/, ([^,]*)$/, ' and $1');

/** What a piece is doing: who attacks it, who guards it and what it attacks. Only what can be seen on the board. */
export function pieceInfo(fen: string, square: string): { title: string; text: string } | null {
  let g: Chess;
  try {
    g = new Chess(fen.split(' ').length === 4 ? `${fen} 0 1` : fen);
  } catch {
    return null;
  }
  const sq = square as Square;
  const p = g.get(sq);
  if (!p) return null;
  const them: Color = p.color === 'w' ? 'b' : 'w';
  const attackers = g.attackers(sq, them);
  const guards = g.attackers(sq, p.color);
  const targets = g.board().flat().flatMap((x) => (x && x.color === them && g.attackers(x.square, p.color).includes(sq) ? [x.square] : []));
  const text: string[] = [];
  if (p.type === 'k') text.push(attackers.length ? `In check from ${list(g, attackers)}.` : 'Not in check.');
  else {
    if (attackers.length) text.push(`Attacked by ${list(g, attackers)}.`);
    if (guards.length) text.push(`Guarded by ${list(g, guards)}.`);
    if (!guards.length) text.push(attackers.length ? 'Nothing guards it.' : 'Nothing attacks it, but nothing guards it either.');
    else if (!attackers.length) text.push('Nothing attacks it.');
  }
  if (targets.length) text.push(`It attacks ${list(g, targets)}.`);
  if (p.type === 'p' && passed(g, sq, p.color)) text.push('It’s a passed pawn: no enemy pawn can stop it.');
  return { title: `${p.color === 'w' ? 'White' : 'Black'} ${NAME[p.type]} on ${sq}`, text: text.join(' ') };
}
