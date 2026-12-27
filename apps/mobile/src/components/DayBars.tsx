import { useState } from 'react';
import { Pressable, Text, View } from 'react-native';

import { colors, font, space } from '@/lib/theme';

export interface DayValue {
  label: string;
  /** null: not known (before counting began). */
  value: number | null;
}

/** One bar a day. Point at or tap a day to read it; the latest day is shown otherwise. */
export function DayBars({ days, one, many, height = 120 }: { days: DayValue[]; one: string; many: string; height?: number }) {
  const [at, setAt] = useState<number | null>(null);
  const max = Math.max(1, ...days.map((d) => d.value ?? 0));
  const shown = days[at ?? days.length - 1];
  const words = (d: DayValue) => `${d.label}: ${d.value === null ? 'not counted yet' : `${d.value} ${d.value === 1 ? one : many}`}`;
  return (
    <View style={{ gap: space(2) }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: space(3) }}>
        <Text style={[font.small, { color: colors.ink, fontWeight: '600' }]}>{shown ? words(shown) : ''}</Text>
        <Text style={font.small}>{`Highest: ${max === 1 && !days.some((d) => d.value) ? 0 : max}`}</Text>
      </View>
      <View style={{ flexDirection: 'row', height, borderBottomWidth: 1, borderColor: colors.lineStrong }}>
        {days.map((d, i) => (
          <Pressable
            key={d.label}
            onPress={() => setAt(i)}
            onHoverIn={() => setAt(i)}
            onHoverOut={() => setAt(null)}
            accessibilityLabel={words(d)}
            style={{ flex: 1, height: '100%', justifyContent: 'flex-end', paddingHorizontal: 1 }}
          >
            <View
              style={{
                height: d.value ? Math.max(3, (d.value / max) * (height - 4)) : 0,
                backgroundColor: colors.accent,
                opacity: at === null || at === i ? 1 : 0.45,
                borderTopLeftRadius: 3,
                borderTopRightRadius: 3,
              }}
            />
          </Pressable>
        ))}
      </View>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
        <Text style={font.tiny}>{days[0]?.label}</Text>
        <Text style={font.tiny}>{days[days.length - 1]?.label}</Text>
      </View>
    </View>
  );
}
