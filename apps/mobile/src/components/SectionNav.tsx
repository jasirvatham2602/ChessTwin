import { router, type Href } from 'expo-router';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { colors, font, radius, space } from '@/lib/theme';

import { Icon, type IconName } from './ui';

const LINES: { key: string; label: string; icon: IconName; to: Href }[] = [
  { key: 'openings', label: 'Openings', icon: 'book-open', to: '/openings' },
  { key: 'tree', label: 'Opening tree', icon: 'git-branch', to: '/tree' },
  { key: 'repertoire', label: 'Repertoire check', icon: 'check-square', to: '/repertoire' },
];

/** Tabs between the pages of the "Lines & Tree" section. */
export function LinesNav({ current }: { current: 'openings' | 'tree' | 'repertoire' }) {
  return (
    <View style={styles.row} accessibilityRole="tablist">
      {LINES.map((l) => {
        const active = l.key === current;
        return (
          <Pressable
            key={l.key}
            onPress={() => !active && router.navigate(l.to)}
            accessibilityRole="tab"
            accessibilityState={{ selected: active }}
            style={[styles.tab, active && styles.active]}
          >
            <Icon name={l.icon} size={16} color={active ? colors.limeInk : colors.muted} />
            <Text style={[font.body, { color: active ? colors.limeInk : colors.muted, fontWeight: active ? '700' : '500' }]}>{l.label}</Text>
          </Pressable>
        );
      })}
    </View>
  );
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
});
