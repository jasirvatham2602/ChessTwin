import makeQr from 'qrcode-generator';
import { useMemo } from 'react';
import { View } from 'react-native';
import Svg, { Circle, G, Path, Rect } from 'react-native-svg';

import { BACK, BASE, EYE, FRONT } from './logo-paths';

const INK = '#06291B';
const PAPER = '#FAF8F2';

/** A QR code with the knight in the middle. The strongest error correction keeps it readable with the middle covered. */
export function Qr({ value, size }: { value: string; size: number }) {
  const { n, d } = useMemo(() => {
    const q = makeQr(0, 'H');
    q.addData(value);
    q.make();
    const n = q.getModuleCount();
    let d = '';
    for (let y = 0; y < n; y++)
      for (let x = 0; x < n; x++) {
        let run = 0;
        while (x + run < n && q.isDark(y, x + run)) run++;
        if (run) d += `M${x} ${y}h${run}v1.03h-${run}z`; // a hair of overlap, so no pale lines show between rows
        x += run;
      }
    return { n, d };
  }, [value]);
  const quiet = 4; // the empty border scanners need
  const full = n + quiet * 2;
  const mark = n * 0.22;
  const at = (full - mark) / 2;
  return (
    <View style={{ width: size, height: size }} accessible accessibilityRole="image" accessibilityLabel="QR code that opens your twin">
      <Svg width={size} height={size} viewBox={`0 0 ${full} ${full}`}>
        <Rect width={full} height={full} rx={2.5} fill={PAPER} />
        <G transform={`translate(${quiet} ${quiet})`}>
          <Path d={d} fill={INK} />
        </G>
        <Rect x={at - 0.8} y={at - 0.8} width={mark + 1.6} height={mark + 1.6} rx={mark * 0.28} fill={PAPER} />
        <G transform={`translate(${at} ${at}) scale(${mark / 100})`}>
          <Rect width={100} height={100} rx={24} fill={INK} />
          <Path d={BACK} fill="#3F7A52" />
          <Path d={FRONT} fill="#DCE6CF" />
          <Circle {...EYE} fill={INK} />
          <Rect {...BASE} fill="#DCE6CF" />
        </G>
      </Svg>
    </View>
  );
}
