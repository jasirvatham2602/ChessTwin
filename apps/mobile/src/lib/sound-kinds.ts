import { Chess } from 'chess.js';

export type Sound = 'move' | 'capture' | 'castle' | 'check' | 'end' | 'low';

const whole = (fen: string) => (fen.split(' ').length >= 6 ? fen : `${fen.split(' ').slice(0, 4).join(' ')} 0 1`);
const where = (fen: string) => fen.split(' ').slice(0, 2).join(' ');

/** What the step from one position to the next sounds like. Null: not one move apart (another game, or a jump). */
export function soundBetween(before: string, after: string): Sound | null {
  if (where(before) === where(after)) return null;
  const step = (a: string, b: string) => {
    try {
      return new Chess(whole(a)).moves({ verbose: true }).find((m) => where(m.after) === where(b));
    } catch {
      return undefined; // not a position a game could have
    }
  };
  const m = step(before, after);
  if (!m) return step(after, before) ? 'move' : null; // stepping back through a game
  const g = new Chess(m.after);
  if (g.isCheckmate() || g.isStalemate() || g.isInsufficientMaterial()) return 'end';
  if (g.isCheck()) return 'check';
  if (m.isCapture() || m.isEnPassant()) return 'capture';
  return m.isKingsideCastle() || m.isQueensideCastle() ? 'castle' : 'move';
}
