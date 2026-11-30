import { Pressable } from 'react-native';
import Svg, { Circle, Line, Path, Rect } from 'react-native-svg';

import type { Color, MoveRow } from '@/lib/api';
import { colors, moveLabel } from '@/lib/theme';

interface Props {
  moves: MoveRow[];
  width: number;
  height?: number;
  playerColor: Color;
  ply: number; // currently shown ply (0 = start)
  onSelect?: (ply: number) => void;
}

// Win probability for White from a White-POV centipawn eval (Lichess's curve).
const winWhite = (cp: number) => {
  const c = Math.max(-1000, Math.min(1000, cp));
  return 50 + 50 * (2 / (1 + Math.exp(-0.00368208 * c)) - 1);
};

/** Win-probability graph from the player's point of view: above the middle = the player is better. */
export function EvalGraph({ moves, width, height = 90, playerColor, ply, onSelect }: Props) {
  const n = moves.length;
  if (!n || !moves.some((m) => m.eval_after_cp != null)) return null;
  const x = (i: number) => (n <= 1 ? 0 : (i / n) * width);
  const y = (pct: number) => height - (pct / 100) * height;
  const sign = playerColor === 'white' ? 1 : -1;

  let d = `M0 ${y(winWhite(sign * 20))}`;
  let last = winWhite(sign * 20);
  moves.forEach((m, i) => {
    if (m.eval_after_cp != null) last = winWhite(sign * m.eval_after_cp);
    d += ` L${x(i + 1)} ${y(last)}`;
  });
  const area = `${d} L${width} ${height} L0 ${height} Z`;

  return (
    <Pressable
      onPress={(e) => {
        if (!onSelect) return;
        const px = e.nativeEvent.locationX;
        onSelect(Math.max(0, Math.min(n, Math.round((px / width) * n))));
      }}
      accessibilityLabel="Win probability graph"
    >
      <Svg width={width} height={height}>
        <Rect x={0} y={0} width={width} height={height} fill={colors.neutralSoft} />
        <Path d={area} fill={colors.accentSoft} />
        <Path d={d} stroke={colors.accent} strokeWidth={1.5} fill="none" />
        <Line x1={0} x2={width} y1={height / 2} y2={height / 2} stroke={colors.line} strokeDasharray="3 3" />
        {moves.map((m, i) => {
          const lab = m.by_player ? moveLabel(m.win_pct_loss) : null;
          if (!lab || lab === 'inaccuracy') return null;
          const yy = m.eval_after_cp != null ? y(winWhite(sign * m.eval_after_cp)) : height / 2;
          return <Circle key={i} cx={x(i + 1)} cy={yy} r={3} fill={colors[lab]} />;
        })}
        <Line x1={x(ply)} x2={x(ply)} y1={0} y2={height} stroke={colors.ink} strokeWidth={1} />
      </Svg>
    </Pressable>
  );
}
