import { useQuery } from '@tanstack/react-query';
import { router } from 'expo-router';
import { Text, View } from 'react-native';

import { social } from '@/lib/api-social';
import { loadItem } from '@/lib/storage';
import { font, space } from '@/lib/theme';

import { Button, Card } from './ui';

export const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
export const SEEN = 'repertoire-coach:report-seen:';

/** On Home: last month's report, until it has been opened. */
export function ReportTeaser({ username }: { username: string }) {
  const q = useQuery({ queryKey: ['report-months', username], queryFn: () => social.months(username), staleTime: 600_000, retry: false });
  const now = new Date();
  const last = new Date(now.getFullYear(), now.getMonth() - 1, 1);
  const month = `${last.getFullYear()}-${String(last.getMonth() + 1).padStart(2, '0')}`;
  if (!q.data?.some((m) => m.month === month) || loadItem(SEEN + username) === month) return null;
  return (
    <Card>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: space(3) }}>
        <View style={{ flex: 1, minWidth: 180, gap: 2 }}>
          <Text style={font.h2}>Your {MONTHS[last.getMonth()]}, in 45 seconds</Text>
          <Text style={font.small}>Your Twin Report: the month as a short story.</Text>
        </View>
        <Button title="Open it" icon="calendar" kind="secondary" onPress={() => router.push({ pathname: '/report', params: { month } })} />
      </View>
    </Card>
  );
}
