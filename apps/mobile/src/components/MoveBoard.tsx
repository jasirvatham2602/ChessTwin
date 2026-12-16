import { Chess, type Square } from 'chess.js';
import { useMemo, useState } from 'react';

import type { Color } from '@/lib/api';
import { buzzMove } from '@/lib/haptics';

import { Board, type Arrow } from './Board';

export interface Picked {
  uci: string;
  san: string;
  fen: string;
}

/** A board that waits for one legal move: tap a piece then a square, or drag it. Pawns promote to a queen. */
export function MoveBoard({
  fen,
  size,
  orientation,
  lastMove,
  arrows,
  onMove,
  explain,
}: {
  fen: string;
  size: number;
  orientation: Color;
  lastMove?: string | null;
  arrows?: Arrow[];
  onMove?: (m: Picked) => void;
  /** Hold a piece to see what attacks and guards it. */
  explain?: boolean;
}) {
  const game = useMemo(() => new Chess(fen), [fen]);
  const [selected, setSelected] = useState<string | null>(null);
  const targets = useMemo(() => (selected ? game.moves({ square: selected as Square, verbose: true }).map((m) => m.to) : []), [game, selected]);
  const onSquare = (sq: string) => {
    if (selected && targets.includes(sq as Square)) {
      const m = new Chess(fen).move({ from: selected, to: sq, promotion: 'q' });
      setSelected(null);
      buzzMove(m.san);
      onMove!({ uci: m.from + m.to + (m.promotion ?? ''), san: m.san, fen: m.after });
      return;
    }
    const piece = game.get(sq as Square);
    setSelected(piece && piece.color === game.turn() ? sq : null);
  };
  return (
    <Board
      fen={fen}
      size={size}
      orientation={orientation}
      lastMove={lastMove}
      arrows={arrows}
      selected={selected}
      dots={targets}
      explain={explain}
      onSquarePress={onMove ? onSquare : undefined}
    />
  );
}
