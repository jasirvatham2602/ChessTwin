import { memo, useEffect, useMemo, useRef, useState } from 'react';
import { PanResponder, Platform, View, type HostInstance } from 'react-native';
import Svg, { Circle, G, Line, Path, Rect, Text as SvgText } from 'react-native-svg';

import { buzz } from '@/lib/haptics';
import { hear } from '@/lib/sound';
import { describe } from '@/lib/marks';
import { pieceInfo } from '@/lib/piece-info';
import { colors } from '@/lib/theme';
import type { Color } from '@/lib/api';

import { MarksAbove, MarksBelow, type Marks } from './BoardMarks';
import { noSelect, Sheet } from './Hold';

// Filled glyphs for both colors (outlined white glyphs render inconsistently across platforms);
// white pieces get a white fill with a dark outline. U+FE0E forces text, not emoji, presentation.
export const GLYPH: Record<string, string> = {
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
  dots?: string[]; // squares marked with a dot (a ring if a piece stands there), e.g. where the selected piece can go
  check?: string | null; // the square of a king in check
  explain?: boolean; // holding a piece tells what attacks and guards it. Never in a game being played: that would be help.
  sound?: boolean; // each move that arrives on this board is heard; not for thumbnails and clips
  marks?: Marks; // lets the player draw: right mouse button, a held key, or the pen
  onSquarePress?: (square: string) => void; // makes the board interactive: tap a piece then a square, or drag it
}

/**
 * A piece as SVG text. White pieces are drawn as an outline with the white shape on top, so the outline can't
 * darken the fine parts of the glyph (a white king must not look black).
 */
function Glyph({ piece, x, y, fontSize }: { piece: string; x: number; y: number; fontSize: number }) {
  const g = GLYPH[piece.toLowerCase()];
  const white = piece === piece.toUpperCase();
  const at = { x, y, fontSize, textAnchor: 'middle' as const, pointerEvents: 'none' as const };
  if (!white) {
    return (
      <SvgText {...at} fill={colors.piece}>
        {g}
      </SvgText>
    );
  }
  return (
    <G pointerEvents="none">
      <SvgText {...at} fill={colors.piece} stroke={colors.piece} strokeWidth={fontSize * 0.06}>
        {g}
      </SvgText>
      <SvgText {...at} fill="#FFFFFF">
        {g}
      </SvgText>
    </G>
  );
}

/** One piece, drawn like on the board: 'Q' is a white queen, 'q' a black one. */
export function PieceIcon({ piece, size }: { piece: string; size: number }) {
  return (
    <Svg width={size} height={size}>
      {piece !== piece.toUpperCase() && (
        // A light edge, so a black piece also shows on dark pages.
        <SvgText x={size / 2} y={size * 0.8} fontSize={size * 0.82} textAnchor="middle" fill={colors.faint} stroke={colors.faint} strokeWidth={size * 0.07}>
          {GLYPH[piece]}
        </SvgText>
      )}
      <Glyph piece={piece} x={size / 2} y={size * 0.8} fontSize={size * 0.82} />
    </Svg>
  );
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

function BoardImpl({ fen, size, orientation = 'white', lastMove, arrows = [], selected, dots, check, explain, sound, marks, onSquarePress }: Props) {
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
  // Drag-to-move. A press on a square is reported like a tap (it selects the piece); releasing on a
  // different square is reported as a second tap, so callers only need tap-tap handling.
  const press = useRef(onSquarePress);
  press.current = onSquarePress;
  const geo = useRef({ sq, flip });
  geo.current = { sq, flip };
  useEffect(() => {
    if (sound) hear(fen);
  }, [sound, fen]);
  const view = useRef<HostInstance>(null);
  const origin = useRef<{ x: number; y: number } | null>(null);
  const dragFrom = useRef<string | null>(null);
  const holding = useRef({ explain, fen });
  holding.current = { explain, fen };
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const held = useRef(false); // this press was a long one: letting go doesn't move anything
  const [info, setInfo] = useState<{ title: string; text: string } | null>(null);
  useEffect(() => () => clearTimeout(timer.current), []);
  const hold = (square: string) => {
    clearTimeout(timer.current);
    if (!holding.current.explain) return;
    timer.current = setTimeout(() => {
      const found = pieceInfo(holding.current.fen, square);
      if (!found) return;
      held.current = true;
      setDrag(null);
      setInfo(found);
      buzz('move');
    }, 450);
  };
  const [drag, setDrag] = useState<{ square: string; x: number; y: number } | null>(null);
  const drawing = useRef(marks);
  drawing.current = marks;
  const stroke = useRef<string | null>(null); // the square a drawing started on
  const lifted = useRef(false); // a tap can end before the board has been measured
  const [draft, setDraft] = useState<{ from: string; to: string } | null>(null);
  const squareAt = (x: number, y: number) => {
    const { sq: s, flip: fl } = geo.current;
    const col = Math.floor(x / s);
    const row = Math.floor(y / s);
    if (col < 0 || col > 7 || row < 0 || row > 7) return null;
    return `${FILES[fl ? 7 - col : col]}${fl ? row + 1 : 8 - row}`;
  };
  // The right button and the A and H keys draw. These presses are stopped here, so they never reach the code that moves
  // pieces, and the browser's own menu stays closed over the board.
  const drawable = !!marks;
  useEffect(() => {
    const el = view.current as unknown as HTMLElement | null;
    if (Platform.OS !== 'web' || !drawable || !el) return;
    const at = (e: MouseEvent) => {
      const box = el.getBoundingClientRect();
      return squareAt(e.clientX - box.left, e.clientY - box.top);
    };
    let shape: 'ring' | 'square' = 'ring';
    const move = (e: MouseEvent) => {
      const to = at(e);
      const from = stroke.current;
      setDraft(from && to && to !== from && shape === 'ring' ? { from, to } : null);
    };
    const stop = () => {
      stroke.current = null;
      setDraft(null);
      window.removeEventListener('mousemove', move);
      window.removeEventListener('mouseup', up);
    };
    const up = (e: MouseEvent) => {
      const from = stroke.current;
      const to = at(e);
      stop();
      if (from && to) drawing.current?.draw(from, shape === 'square' ? from : to, shape);
    };
    const down = (e: MouseEvent) => {
      const key = drawing.current?.held();
      const right = e.button === 2 || (e.button === 0 && e.ctrlKey);
      if (!right && !(e.button === 0 && key)) return;
      e.preventDefault();
      e.stopPropagation();
      stop();
      stroke.current = at(e);
      shape = key === 'h' ? 'square' : 'ring';
      window.addEventListener('mousemove', move);
      window.addEventListener('mouseup', up);
    };
    const menu = (e: Event) => e.preventDefault();
    el.addEventListener('mousedown', down, true);
    el.addEventListener('contextmenu', menu);
    return () => {
      stop();
      el.removeEventListener('mousedown', down, true);
      el.removeEventListener('contextmenu', menu);
    };
  }, [drawable]);
  const responder = useMemo(
    () =>
      PanResponder.create({
        onStartShouldSetPanResponder: () => !!press.current || !!holding.current.explain || !!drawing.current?.pen,
        onMoveShouldSetPanResponder: () => !!press.current || !!drawing.current?.pen,
        onPanResponderTerminationRequest: () => !press.current && !drawing.current?.pen, // a board to look at lets the page scroll
        onPanResponderGrant: (e) => {
          const { pageX, pageY } = e.nativeEvent;
          origin.current = null;
          dragFrom.current = null;
          held.current = false;
          stroke.current = null;
          lifted.current = false;
          view.current?.measure((_x, _y, _w, _h, px, py) => {
            origin.current = { x: px, y: py };
            const from = squareAt(pageX - px, pageY - py);
            if (!from) return;
            const pen = drawing.current;
            if (pen?.pen) {
              if (lifted.current) pen.draw(from, from, pen.shape);
              else stroke.current = from;
              return;
            }
            hold(from);
            if (!press.current) return;
            dragFrom.current = from;
            press.current?.(from);
          });
        },
        onPanResponderMove: (_e, g) => {
          if (Math.hypot(g.dx, g.dy) >= 6) clearTimeout(timer.current);
          if (held.current) return;
          const o = origin.current;
          if (stroke.current) {
            const to = o && Math.hypot(g.dx, g.dy) >= 6 ? squareAt(g.moveX - o.x, g.moveY - o.y) : null;
            setDraft(to && to !== stroke.current ? { from: stroke.current, to } : null);
            return;
          }
          if (!o || !dragFrom.current || Math.hypot(g.dx, g.dy) < 6) return;
          setDrag({ square: dragFrom.current, x: g.moveX - o.x, y: g.moveY - o.y });
        },
        onPanResponderRelease: (_e, g) => {
          lifted.current = true;
          clearTimeout(timer.current);
          const o = origin.current;
          const from = dragFrom.current;
          const drawn = stroke.current;
          if (drawn) {
            stroke.current = null;
            setDraft(null);
            const pen = drawing.current;
            const end = o && Math.hypot(g.dx, g.dy) >= 6 ? squareAt(g.moveX - o.x, g.moveY - o.y) : drawn;
            if (pen && end) pen.draw(drawn, end, pen.shape);
            return;
          }
          setDrag(null);
          dragFrom.current = null;
          if (held.current || !o || !from || Math.hypot(g.dx, g.dy) < 6) return;
          const to = squareAt(g.moveX - o.x, g.moveY - o.y);
          if (to && to !== from) press.current?.(to);
        },
        onPanResponderTerminate: () => {
          clearTimeout(timer.current);
          stroke.current = null;
          setDraft(null);
          setDrag(null);
          dragFrom.current = null;
        },
      }),
    [],
  );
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
      if (check === name) {
        squares.push(<Rect key={`c${name}`} x={col * sq} y={row * sq} width={sq} height={sq} fill={colors.bad} opacity={0.7} />);
      }
      if (selected === name) {
        squares.push(
          <Rect key={`sel${name}`} x={col * sq + 2} y={row * sq + 2} width={sq - 4} height={sq - 4} fill="none" stroke={colors.boardAccent} strokeWidth={4} />,
        );
      }
      const piece = grid[7 - rank]?.[file];
      if (piece && drag?.square !== name) {
        pieces.push(<Glyph key={`p${name}`} piece={piece} x={col * sq + sq / 2} y={row * sq + sq * 0.8} fontSize={sq * 0.82} />);
      }
    }
  }

  const labels = [];
  for (let i = 0; i < 8 && size >= 220; i++) {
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

  const taken = (square: string) => !!grid[8 - Number(square[1])]?.[FILES.indexOf(square[0])];
  const dragged = drag ? grid[8 - Number(drag.square[1])]?.[FILES.indexOf(drag.square[0])] : null;
  const svg = (
    <Svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} accessibilityLabel={marks?.list.length ? `Chess board. You drew: ${describe(marks.list)}` : 'Chess board'}>
      <G>{squares}</G>
      <G>{labels}</G>
      {marks && <MarksBelow list={marks.list} sq={sq} centre={centre} />}
      <G>{pieces}</G>
      {dots && dots.length > 0 && (
        <G pointerEvents="none">
          {dots.map((d) => {
            const p = centre(d);
            return taken(d) ? (
              <Circle key={`d${d}`} cx={p.x} cy={p.y} r={sq * 0.44} fill="none" stroke={colors.boardAccent} strokeWidth={sq * 0.08} opacity={0.75} />
            ) : (
              <Circle key={`d${d}`} cx={p.x} cy={p.y} r={sq * 0.15} fill={colors.boardAccent} opacity={0.6} />
            );
          })}
        </G>
      )}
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
          const c = a.color ?? colors.boardAccent;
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
      {marks && <MarksAbove list={marks.list} sq={sq} centre={centre} taken={taken} />}
      {marks && draft && <MarksAbove list={[{ kind: 'arrow', ...draft, tone: marks.tone }]} sq={sq} centre={centre} taken={taken} faint />}
      {dragged && drag && <Glyph piece={dragged} x={drag.x} y={drag.y + sq * 0.3} fontSize={sq * 0.95} />}
    </Svg>
  );
  if (!onSquarePress && !explain && !marks) return svg;
  return (
    <View
      ref={view}
      {...responder.panHandlers}
      style={[{ width: size, height: size }, noSelect, Platform.OS === 'web' && ({ cursor: marks?.pen ? 'crosshair' : onSquarePress ? 'pointer' : undefined, touchAction: onSquarePress || marks?.pen ? 'none' : 'pan-y' } as object)]}
    >
      {svg}
      {info && <Sheet title={info.title} text={info.text} onClose={() => setInfo(null)} />}
    </View>
  );
}

export const Board = memo(BoardImpl);
