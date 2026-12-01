import { useState } from 'react';
import { Platform, Text, View } from 'react-native';
import Svg, { Circle, Defs, Line, LinearGradient, Path, Stop, Text as SvgText } from 'react-native-svg';

import { colors, font, space } from '@/lib/theme';

const FONT = Platform.select({ web: 'system-ui, -apple-system, Segoe UI, Roboto, sans-serif', default: undefined });

export interface Series {
  name: string;
  values: (number | null)[];
  color: string;
  dashed?: boolean;
  fill?: boolean;
}

/** A small responsive line chart (percentages over time). Null values break the line. */
export function LineChart({ series, labels, height = 200, unit = '%' }: { series: Series[]; labels: string[]; height?: number; unit?: string }) {
  const [width, setWidth] = useState(0);
  const all = series.flatMap((s) => s.values).filter((v): v is number => v != null);
  if (!all.length) return <Text style={font.small}>Not enough games to draw a trend yet.</Text>;
  let lo = Math.min(...all);
  let hi = Math.max(...all);
  const pad = Math.max(2, (hi - lo) * 0.2);
  lo = Math.floor((lo - pad) / 2) * 2;
  hi = Math.ceil((hi + pad) / 2) * 2;
  const left = 40;
  const right = 12;
  const top = 8;
  const bottom = 26;
  const n = labels.length;
  const x = (i: number) => left + (n <= 1 ? 0 : (i / (n - 1)) * (width - left - right));
  const y = (v: number) => top + (1 - (v - lo) / (hi - lo || 1)) * (height - top - bottom);
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((t) => lo + t * (hi - lo));
  const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(width / 64))));

  const pathFor = (vals: (number | null)[]) => {
    let d = '';
    let pen = false;
    vals.forEach((v, i) => {
      if (v == null) {
        pen = false;
        return;
      }
      d += `${pen ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)} `;
      pen = true;
    });
    return d.trim();
  };

  return (
    <View onLayout={(e) => setWidth(e.nativeEvent.layout.width)} style={{ width: '100%' }}>
      {width > 0 && (
        <Svg width={width} height={height} accessibilityLabel={series.map((s) => s.name).join(' vs ')}>
          <Defs>
            <LinearGradient id="fill" x1="0" y1="0" x2="0" y2="1">
              <Stop offset="0" stopColor={colors.good} stopOpacity={0.16} />
              <Stop offset="1" stopColor={colors.good} stopOpacity={0.01} />
            </LinearGradient>
          </Defs>
          {ticks.map((t) => (
            <Line key={t} x1={left} x2={width - right} y1={y(t)} y2={y(t)} stroke={colors.line} strokeWidth={1} />
          ))}
          {ticks.map((t) => (
            <SvgText key={`l${t}`} x={left - 8} y={y(t) + 4} fontSize={11} fontFamily={FONT} fill={colors.muted} textAnchor="end">
              {`${Math.round(t)}${unit}`}
            </SvgText>
          ))}
          {labels.map((l, i) =>
            // The last date always shows; skip an earlier one that would run into it.
            (i % every === 0 && x(n - 1) - x(i) > 64) || i === n - 1 ? (
              <SvgText key={`x${i}`} x={x(i)} y={height - 6} fontSize={11} fontFamily={FONT} fill={colors.muted} textAnchor={i === n - 1 && n > 1 ? 'end' : i === 0 ? 'start' : 'middle'}>
                {l}
              </SvgText>
            ) : null,
          )}
          {series.map((s) => {
            const d = pathFor(s.values);
            if (!d) return null;
            const idx = s.values.map((v, i) => (v == null ? -1 : i)).filter((i) => i >= 0);
            const area = s.fill && idx.length > 1 ? `${d} L${x(idx[idx.length - 1])},${height - bottom} L${x(idx[0])},${height - bottom} Z` : null;
            const last = idx[idx.length - 1];
            return (
              <Svg key={s.name}>
                {area && <Path d={area} fill="url(#fill)" />}
                <Path d={d} stroke={s.color} strokeWidth={s.dashed ? 2 : 2.5} strokeDasharray={s.dashed ? '6 5' : undefined} fill="none" strokeLinejoin="round" />
                {last != null && <Circle cx={x(last)} cy={y(s.values[last]!)} r={4.5} fill={s.color} />}
              </Svg>
            );
          })}
        </Svg>
      )}
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(5), marginTop: space(2), paddingLeft: left }}>
        {series.map((s) => (
          <View key={s.name} style={{ flexDirection: 'row', alignItems: 'center', gap: space(2) }}>
            <View style={{ width: 22, height: 0, borderTopWidth: 2.5, borderColor: s.color, borderStyle: s.dashed ? 'dashed' : 'solid' }} />
            <Text style={font.small}>{s.name}</Text>
          </View>
        ))}
      </View>
    </View>
  );
}
