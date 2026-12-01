import { useState, type ReactNode } from 'react';
import { Pressable, View } from 'react-native';
import Svg, { Circle, Line, Path, Rect } from 'react-native-svg';

import type { Color } from '@/lib/api';
import type { TwinGameMove } from '@/lib/api-play';
import { colors } from '@/lib/theme';

/** Win chance (0-100) for `color` from an evaluation on White's side (Lichess's curve, like the server's). */
export function winChance(cp: number, color: Color): number {
  const c = Math.max(-1000, Math.min(1000, cp)) * (color === 'white' ? 1 : -1);
  return 50 + 50 * (2 / (1 + Math.exp(-0.00368208 * c)) - 1);
}

/** Gives its child the width it has. */
export function Fit({ children }: { children: (width: number) => ReactNode }) {
  const [w, setW] = useState(0);
  return (
    <View style={{ alignSelf: 'stretch' }} onLayout={(e) => setW(Math.floor(e.nativeEvent.layout.width))}>
      {w > 0 && children(w)}
    </View>
  );
}

const isBad = (l: TwinGameMove['label']): l is 'mistake' | 'blunder' => l === 'mistake' || l === 'blunder';

/** Your win chance through the game: above the middle you stand better. Tap to go to a move. */
export function WinGraph({ moves, width, height = 110, color, ply, turning, onSelect }: {
  moves: TwinGameMove[];
  width: number;
  height?: number;
  color: Color;
  ply: number;
  turning: number | null;
  onSelect: (ply: number) => void;
}) {
  const n = moves.length;
  const x = (i: number) => (i / Math.max(1, n)) * width;
  const y = (pct: number) => height - (pct / 100) * height;
  const at: number[] = [];
  moves.forEach((m, i) => at.push(m.eval_cp != null ? winChance(m.eval_cp, color) : (at[i - 1] ?? 50)));
  const first = moves[0]?.fen_before.startsWith('rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP') ? 50 : (at[0] ?? 50);
  const line = `M0 ${y(first)}${at.map((p, i) => ` L${x(i + 1)} ${y(p)}`).join('')}`;
  const win = ply ? at[ply - 1] : first;
  return (
    <Pressable
      onPress={(e) => onSelect(Math.max(0, Math.min(n, Math.round((e.nativeEvent.locationX / width) * n))))}
      accessibilityRole="adjustable"
      accessibilityLabel="Your win chance through the game"
      accessibilityValue={{ text: `Move ${ply} of ${n}: ${Math.round(win)}%` }}
      accessibilityActions={[{ name: 'increment' }, { name: 'decrement' }]}
      onAccessibilityAction={(e) => onSelect(Math.max(0, Math.min(n, ply + (e.nativeEvent.actionName === 'increment' ? 1 : -1))))}
    >
      <Svg width={width} height={height} pointerEvents="none">
        <Rect x={0} y={0} width={width} height={height} rx={8} fill={colors.neutralSoft} />
        <Path d={`${line} L${width} ${height} L0 ${height} Z`} fill={colors.accentSoft} />
        <Line x1={0} x2={width} y1={height / 2} y2={height / 2} stroke={colors.faint} strokeDasharray="3 4" strokeWidth={0.7} />
        {turning != null && <Line x1={x(turning)} x2={x(turning)} y1={0} y2={height} stroke={colors.warn} strokeDasharray="2 3" />}
        <Path d={line} stroke={colors.accent} strokeWidth={2} strokeLinejoin="round" fill="none" />
        {moves.map((m, i) =>
          isBad(m.label) ? (
            <Circle key={i} cx={x(i + 1)} cy={y(at[i])} r={m.by_player ? 4 : 3} fill={m.by_player ? colors[m.label] : colors.card} stroke={colors[m.label]} strokeWidth={1.5} />
          ) : null,
        )}
        <Line x1={x(ply)} x2={x(ply)} y1={0} y2={height} stroke={colors.ink} strokeWidth={1} />
        <Circle cx={x(ply)} cy={y(win)} r={4} fill={colors.ink} />
      </Svg>
    </Pressable>
  );
}

/** Time per move: yours upwards, the opponent's downwards. Tap to go to a move. */
export function ClockBars({ spent, mine, width, height = 90, ply, onSelect }: {
  spent: (number | null)[];
  mine: boolean[];
  width: number;
  height?: number;
  ply: number;
  onSelect: (ply: number) => void;
}) {
  const n = spent.length;
  const max = Math.max(1000, ...spent.map((s) => s ?? 0));
  const w = width / Math.max(1, n);
  const mid = height / 2;
  return (
    <Pressable
      onPress={(e) => onSelect(Math.max(1, Math.min(n, Math.ceil(e.nativeEvent.locationX / w))))}
      accessibilityLabel="Time spent on each move, yours above and your opponent's below"
      accessibilityRole="image"
    >
      <Svg width={width} height={height} pointerEvents="none">
        <Rect x={0} y={0} width={width} height={height} rx={8} fill={colors.neutralSoft} />
        {ply > 0 && <Rect x={(ply - 1) * w} y={0} width={w} height={height} fill={colors.limeSoft} />}
        {spent.map((s, i) => {
          if (s == null) return null;
          const h = Math.max(1, (s / max) * (mid - 4));
          return <Rect key={i} x={i * w + w * 0.1} y={mine[i] ? mid - h : mid} width={Math.max(1, w * 0.8)} height={h} fill={mine[i] ? colors.accent : colors.neutral} />;
        })}
        <Line x1={0} x2={width} y1={mid} y2={mid} stroke={colors.faint} strokeWidth={0.7} />
      </Svg>
    </Pressable>
  );
}
