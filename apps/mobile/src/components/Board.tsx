import { memo } from 'react';
import Svg, { G, Line, Path, Rect, Text as SvgText } from 'react-native-svg';

import { colors } from '@/lib/theme';
import type { Color } from '@/lib/api';

// Filled glyphs for both colors (outlined white glyphs render inconsistently across platforms);
// white pieces get a white fill with a dark outline. U+FE0E forces text, not emoji, presentation.
const GLYPH: Record<string, string> = {
  k: '♚︎',
  q: '♛︎',
  r: '♜︎',
  b: '♝︎',
  n: '♞︎',
  p: '♟︎',
};

const FILES = 'abcdefgh';

export interface Arrow {
  from: string; // e.g. "e2"
  to: string;
  color?: string;
}

interface Props {
  fen: string; // full FEN or EPD; only the placement field is used
  size: number;
  orientation?: Color;
  lastMove?: string | null; // UCI, e.g. "e2e4"
  arrows?: Arrow[];
  selected?: string | null; // a square to outline, e.g. "e2"
  onSquarePress?: (square: string) => void; // makes the board interactive
}

function parsePlacement(fen: string): (string | null)[][] {
  const rows = fen.split(' ')[0].split('/');
  return rows.map((row) => {
    const out: (string | null)[] = [];
    for (const ch of row) {
      if (/\d/.test(ch)) for (let i = 0; i < Number(ch); i++) out.push(null);
      else out.push(ch);
    }
    return out;
  });
}

function BoardImpl({ fen, size, orientation = 'white', lastMove, arrows = [], selected, onSquarePress }: Props) {
  const sq = size / 8;
  const grid = parsePlacement(fen);
  const flip = orientation === 'black';

  // Board coordinates -> pixel centre.
  const centre = (square: string) => {
    const f = FILES.indexOf(square[0]);
    const r = Number(square[1]) - 1;
    const col = flip ? 7 - f : f;
    const row = flip ? r : 7 - r;
    return { x: col * sq + sq / 2, y: row * sq + sq / 2 };
  };
  const hl = lastMove ? [lastMove.slice(0, 2), lastMove.slice(2, 4)] : [];

  const squares = [];
  const pieces = [];
  for (let row = 0; row < 8; row++) {
    for (let col = 0; col < 8; col++) {
      const rank = flip ? row : 7 - row; // 0-based rank index from White's side
      const file = flip ? 7 - col : col;
      const name = `${FILES[file]}${rank + 1}`;
      const light = (file + rank) % 2 === 1;
      squares.push(
        <Rect key={`s${name}`} x={col * sq} y={row * sq} width={sq} height={sq} fill={light ? colors.boardLight : colors.boardDark} />,
      );
      if (hl.includes(name)) {
        squares.push(<Rect key={`h${name}`} x={col * sq} y={row * sq} width={sq} height={sq} fill={colors.highlight} />);
      }
      if (selected === name) {
        squares.push(
          <Rect key={`sel${name}`} x={col * sq + 2} y={row * sq + 2} width={sq - 4} height={sq - 4} fill="none" stroke={colors.accent} strokeWidth={4} />,
        );
      }
      const piece = grid[7 - rank]?.[file];
      if (piece) {
        const white = piece === piece.toUpperCase();
        pieces.push(
          <SvgText
            key={`p${name}`}
            x={col * sq + sq / 2}
            y={row * sq + sq * 0.8}
            fontSize={sq * 0.82}
            textAnchor="middle"
            fill={white ? '#FFFFFF' : colors.ink}
            stroke={colors.ink}
            strokeWidth={white ? sq * 0.03 : 0}
          >
            {GLYPH[piece.toLowerCase()]}
          </SvgText>,
        );
      }
    }
  }

  const labels = [];
  for (let i = 0; i < 8; i++) {
    const file = flip ? 7 - i : i;
    const rank = flip ? i + 1 : 8 - i;
    const fileLight = (file + (flip ? 7 : 0)) % 2 === 1;
    labels.push(
      <SvgText key={`f${i}`} x={i * sq + sq - 3} y={size - 3} fontSize={sq * 0.2} textAnchor="end" fill={fileLight ? colors.boardDark : colors.boardLight}>
        {FILES[file]}
      </SvgText>,
      <SvgText key={`r${i}`} x={3} y={i * sq + sq * 0.24} fontSize={sq * 0.2} fill={(i % 2 === 0) ? colors.boardDark : colors.boardLight}>
        {String(rank)}
      </SvgText>,
    );
  }

  return (
    <Svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} accessibilityLabel="Chess board">
      <G>{squares}</G>
      <G>{labels}</G>
      <G>{pieces}</G>
      {onSquarePress && (
        <G>
          {Array.from({ length: 64 }, (_, i) => {
            const row = Math.floor(i / 8);
            const col = i % 8;
            const name = `${FILES[flip ? 7 - col : col]}${flip ? row + 1 : 8 - row}`;
            return (
              <Rect
                key={`t${name}`}
                x={col * sq}
                y={row * sq}
                width={sq}
                height={sq}
                fill="transparent"
                onPress={() => onSquarePress(name)}
                accessibilityLabel={`Square ${name}`}
              />
            );
          })}
        </G>
      )}
      <G opacity={0.8} pointerEvents="none">
        {arrows.map((a, i) => {
          const p1 = centre(a.from);
          const p2 = centre(a.to);
          const dx = p2.x - p1.x;
          const dy = p2.y - p1.y;
          const len = Math.hypot(dx, dy) || 1;
          const head = sq * 0.38;
          const ex = p2.x - (dx / len) * head;
          const ey = p2.y - (dy / len) * head;
          const c = a.color ?? colors.accent;
          const nx = -dy / len;
          const ny = dx / len;
          const w = sq * 0.22;
          return (
            <G key={`a${i}`}>
              <Line x1={p1.x} y1={p1.y} x2={ex} y2={ey} stroke={c} strokeWidth={sq * 0.16} strokeLinecap="round" />
              <Path d={`M${p2.x} ${p2.y} L${ex + nx * w} ${ey + ny * w} L${ex - nx * w} ${ey - ny * w} Z`} fill={c} />
            </G>
          );
        })}
      </G>
    </Svg>
  );
}

export const Board = memo(BoardImpl);
