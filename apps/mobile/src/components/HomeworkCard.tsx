import { useQuery } from '@tanstack/react-query';
import { router } from 'expo-router';
import { Text, View } from 'react-native';

import { extras } from '@/lib/api-extras';
import { font, space } from '@/lib/theme';

import { Button, Card, Tag } from './ui';

/** Homework a coach has set for this player. Nothing is drawn when there is none. */
export function HomeworkCard({ username }: { username: string }) {
  const q = useQuery({ queryKey: ['homework', username], queryFn: () => extras.homework(username), retry: false });
  if (!q.data?.length) return null;
  return (
    <Card title="Homework" icon="check-square" subtitle={`From ${q.data[0].coach}`}>
      <View style={{ gap: space(3) }}>
        {q.data.map((h) => (
          <View key={h.id} style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: space(3) }}>
            <View style={{ flex: 1, minWidth: 180 }}>
              <Text style={[font.body, { fontWeight: '600' }]}>{h.title}</Text>
              <Text style={font.small}>
                {h.done} of {h.count} done{h.due ? ` · due ${h.due}` : ''}
              </Text>
            </View>
            {h.late && <Tag label="Late" tone="warn" />}
            <Button title={h.done ? 'Continue' : 'Start'} onPress={() => router.push({ pathname: '/drill', params: { dimension: 'concept', value: h.concept, title: h.title } })} />
          </View>
        ))}
      </View>
    </Card>
  );
}
