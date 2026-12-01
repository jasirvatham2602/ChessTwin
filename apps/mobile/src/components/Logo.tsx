import { Text } from 'react-native';
import Svg, { Circle, Path, Rect } from 'react-native-svg';

import { BACK, BASE, EYE, FRONT } from '@/components/logo-paths';
import { colors } from '@/lib/theme';

/** The mark: a knight and, behind it, its twin. Drawn from the same curves as the app icon. */
export function Logo({ size = 40 }: { size?: number }) {
  return (
    <Svg width={size} height={size} viewBox="0 0 100 100" accessibilityLabel="Repertoire Coach">
      <Rect width={100} height={100} rx={24} fill={colors.sidebar} />
      <Path d={BACK} fill="#3F7A52" />
      <Path d={FRONT} fill={colors.lime} stroke={colors.sidebar} strokeWidth={3.4} strokeLinejoin="round" />
      <Path d={FRONT} fill={colors.lime} />
      <Circle {...EYE} fill={colors.sidebar} />
      <Rect {...BASE} fill={colors.lime} />
    </Svg>
  );
}

export function Wordmark({ size = 18, color = colors.ink }: { size?: number; color?: string }) {
  return <Text style={{ fontSize: size, fontWeight: '800', letterSpacing: -size * 0.018, color }}>Repertoire Coach</Text>;
}
