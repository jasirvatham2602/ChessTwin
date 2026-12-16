import { Pressable, Text, View } from 'react-native';

import type { CustomTwin } from '@/lib/api';
import { colors, font } from '@/lib/theme';

import { Button } from './ui';

const dials = [
  ['attack', 'Attack', 'Calmer', 'More checks and threats'],
  ['trades', 'Trades', 'Keeps pieces', 'Trades more'],
  ['pawns', 'Pawn moves', 'Fewer', 'More'],
  ['caution', 'Caution', 'Takes risks', 'Plays safe'],
] as const;
export const NEUTRAL: CustomTwin = { attack: 0, trades: 0, pawns: 0, caution: 0, rating: 0 };

/** Each habit from -2 to +2, and the level. */
export function Dials({ value, onChange }: { value: CustomTwin; onChange: (v: CustomTwin) => void }) {
  const step = (label: string, low: string, high: string, x: number, set: (n: number) => void, show: string) => (
    <View key={label} style={{ flexDirection: 'row', alignItems: 'center', gap: 10 }}>
      <View style={{ flex: 1 }}>
        <Text style={[font.body, { fontWeight: '600' }]}>{label}</Text>
        <Text style={font.tiny}>{x === 0 ? 'As you play' : x < 0 ? low : high}</Text>
      </View>
      <Stepper name={`${label} down`} sign="−" off={x <= -2} onPress={() => set(x - 1)} />
      <Text style={[font.body, { width: 48, textAlign: 'center', fontVariant: ['tabular-nums'] }]}>{show}</Text>
      <Stepper name={`${label} up`} sign="+" off={x >= 2} onPress={() => set(x + 1)} />
    </View>
  );
  const signed = (n: number) => (n > 0 ? `+${n}` : String(n).replace('-', '−'));
  return (
    <View style={{ gap: 12, padding: 16, borderRadius: 18, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.card }}>
      {dials.map(([key, label, low, high]) => step(label, low, high, value[key], (n) => onChange({ ...value, [key]: n }), signed(value[key])))}
      {step('Level', 'Weaker than you', 'Stronger than you', value.rating / 200, (n) => onChange({ ...value, rating: n * 200 }), signed(value.rating))}
      <Button title="Reset" kind="link" onPress={() => onChange(NEUTRAL)} />
    </View>
  );
}


function Stepper({ name, sign, off, onPress }: { name: string; sign: string; off: boolean; onPress: () => void }) {
  return (
    <Pressable
      onPress={onPress}
      disabled={off}
      accessibilityRole="button"
      accessibilityLabel={name}
      style={{ width: 40, height: 40, borderRadius: 20, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.limeSoft, opacity: off ? 0.4 : 1 }}
    >
      <Text style={[font.h2, { color: colors.limeInk }]}>{sign}</Text>
    </Pressable>
  );
}
