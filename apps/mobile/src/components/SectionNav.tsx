import { router, type Href } from 'expo-router';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { colors, font, radius, space } from '@/lib/theme';

import { Icon, usePhone, type IconName } from './ui';

interface Item {
  key: string;
  label: string;
  icon: IconName;
  to: Href;
}

const LINES: Item[] = [
  { key: 'openings', label: 'Openings', icon: 'book-open', to: '/openings' },
  { key: 'tree', label: 'Opening tree', icon: 'git-branch', to: '/tree' },
];

const TRAIN: Item[] = [
  { key: 'study', label: 'Study plan', icon: 'target', to: '/study' },
  { key: 'drill', label: 'Drills', icon: 'zap', to: '/drill' },
  { key: 'repertoire', label: 'Repertoire', icon: 'check-square', to: '/repertoire' },
];

/** Tabs between the pages of a section: one full-width control on phones, separate pills on larger screens. */
function SectionNav({ items, current }: { items: Item[]; current: string }) {
  const phone = usePhone();
  return (
    <View style={phone ? styles.phoneRow : styles.row} accessibilityRole="tablist">
      {items.map((l) => {
        const active = l.key === current;
        return (
          <Pressable
            key={l.key}
            onPress={() => !active && router.navigate(l.to)}
            accessibilityRole="tab"
            accessibilityState={{ selected: active }}
            aria-selected={active}
            style={({ pressed }) => [phone ? styles.phoneTab : styles.tab, active && (phone ? styles.phoneActive : styles.active), pressed && { opacity: 0.7 }]}
          >
            {!phone && <Icon name={l.icon} size={16} color={active ? colors.limeInk : colors.muted} />}
            <Text
              numberOfLines={1}
              style={[phone ? styles.phoneText : font.body, { color: active ? colors.limeInk : colors.muted, fontWeight: active ? '700' : phone ? '600' : '500' }]}
            >
              {l.label}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}

/** The pages of "Openings & tree". */
export function LinesNav({ current }: { current: 'openings' | 'tree' | 'repertoire' }) {
  return <SectionNav items={LINES} current={current} />;
}

/** The pages of "Train". */
export function TrainNav({ current }: { current: 'study' | 'drill' | 'repertoire' }) {
  return <SectionNav items={TRAIN} current={current} />;
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: space(2) },
  tab: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space(2),
    paddingHorizontal: space(4),
    paddingVertical: space(2.5),
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.line,
    backgroundColor: colors.card,
  },
  active: { backgroundColor: colors.lime, borderColor: colors.lime },
  phoneRow: { flexDirection: 'row', padding: 3, borderRadius: radius.md, backgroundColor: colors.neutralSoft },
  phoneTab: { flex: 1, minHeight: 44, alignItems: 'center', justifyContent: 'center', borderRadius: 10, paddingHorizontal: space(1) },
  phoneActive: { backgroundColor: colors.lime },
  phoneText: { fontSize: 14, lineHeight: 20 },
});
