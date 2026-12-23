import { useQuery } from '@tanstack/react-query';
import { Text, View } from 'react-native';

import { extras, type Learned as Row } from '@/lib/api-extras';
import { colors, font, space } from '@/lib/theme';

import { Card } from './ui';

const STEPS = ['recognized', 'applied', 'demonstrated'] as const;
const LABEL = { recognized: 'Solved', applied: 'Solved a new one', demonstrated: 'Fewer in real games' };

/** Whether practice carried over: from solving a position to making the mistake less often. Nothing until something was practiced. */
export function Learned({ username }: { username: string }) {
  const rows = useQuery({ queryKey: ['learning', username], queryFn: () => extras.learning(username), retry: false }).data;
  if (!rows?.length) return null;
  return (
    <Card title="Did it stick?" icon="trending-up" subtitle="For each mistake you have practiced: from solving one position to making it less often in real games.">
      <View style={{ gap: space(4) }}>
        {rows.slice(0, 6).map((r) => (
          <Progress key={r.key} r={r} />
        ))}
      </View>
    </Card>
  );
}

function Progress({ r }: { r: Row }) {
  const at = r.stage ? STEPS.indexOf(r.stage) : -1;
  return (
    <View style={{ gap: space(1.5) }}>
      <Text style={[font.body, { fontWeight: '600', color: colors.ink }]}>{r.title}</Text>
      <View style={{ flexDirection: 'row', gap: space(1.5) }} accessibilityLabel={at < 0 ? 'Not solved yet' : LABEL[STEPS[at]]}>
        {STEPS.map((s, i) => (
          <View key={s} style={{ flex: 1, gap: 4 }}>
            <View style={{ height: 6, borderRadius: 3, backgroundColor: i <= at ? colors.accent : colors.line }} />
            <Text style={[font.tiny, i <= at && { color: colors.ink, fontWeight: '600' }]}>{LABEL[s]}</Text>
          </View>
        ))}
      </View>
      <Text style={font.small}>{r.text}</Text>
    </View>
  );
}
