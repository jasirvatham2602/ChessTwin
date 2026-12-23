import { useQuery } from '@tanstack/react-query';
import { router } from 'expo-router';
import { Text, View } from 'react-native';

import { api } from '@/lib/api';
import { colors, font, space } from '@/lib/theme';

import { Button, Card } from './ui';

/** The last seven days: what was played, what was practiced, and the mistake that came up most. */
export function WeekCard({ username }: { username: string }) {
  const w = useQuery({ queryKey: ['week', username], queryFn: () => api.week(username) }).data;
  if (!w || (!w.now.games && !w.now.drills && !w.practice_days)) return null;
  const cells = [
    { n: String(w.now.games), label: w.now.games === 1 ? 'game' : 'games', was: w.before.games },
    { n: `${w.now.solved} of ${w.now.drills}`, label: 'positions solved', was: w.before.solved },
    { n: `${w.practice_days} of 7`, label: 'days practiced', was: null },
  ];
  return (
    <Card title="Your week">
      <View style={{ gap: space(3) }}>
        <Text style={font.body}>{w.text}</Text>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(4) }}>
          {cells.map((c) => (
            <View key={c.label} style={{ flexGrow: 1, minWidth: 100 }}>
              <Text style={font.title}>{c.n}</Text>
              <Text style={font.small}>{c.label}</Text>
              {c.was !== null && <Text style={font.tiny}>{c.was} the week before</Text>}
            </View>
          ))}
        </View>
        {w.top_mistake && (
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: space(3) }}>
            <Text style={[font.body, { flex: 1, minWidth: 200 }]}>
              Most common mistake: <Text style={{ fontWeight: '600', color: colors.ink }}>{w.top_mistake.title.toLowerCase()}</Text>, {w.top_mistake.count} times.
            </Text>
            <Button
              title="Practice it"
              kind="secondary"
              onPress={() => router.push({ pathname: '/drill', params: { dimension: 'concept', value: w.top_mistake!.key, title: w.top_mistake!.title } })}
            />
          </View>
        )}
      </View>
    </Card>
  );
}
