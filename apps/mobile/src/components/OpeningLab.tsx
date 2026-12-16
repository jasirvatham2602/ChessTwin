import { useQuery } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { extras, type OpeningCard } from '@/lib/api-extras';
import { hovered } from '@/lib/format';
import { colors, font, radius, space } from '@/lib/theme';

import { Button, Card, ErrorBox, Loading, Segmented } from './ui';

type Mode = 'strengths' | 'stretch' | 'discover' | 'mine' | 'all';
const MODES: { value: Mode; label: string }[] = [
  { value: 'strengths', label: 'Play to strengths' },
  { value: 'stretch', label: 'Train weak spots' },
  { value: 'discover', label: 'Something new' },
  { value: 'mine', label: 'My repertoire' },
  { value: 'all', label: 'All openings' },
];
const ABOUT: Record<Mode, string> = {
  strengths: 'These lead to the kind of positions you already handle well.',
  stretch: 'These lead to the positions you lose the most in. Good for practice games, less so for a must-win.',
  discover: 'You haven’t played these, but they feel like openings you already like.',
  mine: 'The openings you have chosen to play.',
  all: 'Every opening has a page with plans, pawn breaks and a question to test yourself.',
};

/** Which opening next, and the way to each opening's page. */
export function OpeningLab({ username }: { username: string }) {
  const [mode, setMode] = useState<Mode>('strengths');
  const q = useQuery({ queryKey: ['opening-library', username], queryFn: () => extras.openings(username) });
  const d = q.data;
  const list: (OpeningCard & { games?: number })[] = !d ? [] : mode === 'all' ? d.openings : mode === 'mine' ? d.openings.filter((o) => o.chosen) : d[mode];
  return (
    <Card title="Opening laboratory" icon="book-open" subtitle={ABOUT[mode]}>
      <View style={{ gap: space(4) }}>
        <Segmented options={MODES} value={mode} onChange={setMode} />
        {q.error && <ErrorBox error={q.error} onRetry={() => q.refetch()} />}
        {q.isLoading && <Loading label="Matching openings to your games…" />}
        {d && !list.length && (
          <View style={{ gap: space(2), alignItems: 'flex-start' }}>
            <Text style={font.body}>
              {mode === 'mine' ? 'Nothing chosen yet. Open an opening’s page and add it to your repertoire.' : mode === 'discover' ? 'You already play everything close to your usual openings.' : 'Your games don’t point clearly to one kind of position yet. More analyzed games will help.'}
            </Text>
            <Button title="See all openings" kind="secondary" onPress={() => setMode('all')} />
          </View>
        )}
        <View style={styles.grid}>
          {list.map((o) => (
            <Pressable
              key={o.name}
              onPress={() => router.push({ pathname: '/opening', params: { name: o.name } })}
              accessibilityRole="link"
              style={(s) => [styles.card, hovered(s) && { borderColor: colors.accent }]}
            >
              <Text style={font.tiny}>
                {o.side === 'white' ? 'White' : 'Black'}
                {o.games ? ` · ${o.games} of your games` : ''}
              </Text>
              <Text style={[font.body, { fontWeight: '700' }]}>{o.name}</Text>
              <Text style={font.small}>{o.reasons?.length ? `Because ${o.reasons[0]}.` : `${o.why[0].toUpperCase()}${o.why.slice(1)}.`}</Text>
              <Text style={[font.mono, { color: colors.muted, fontSize: 12 }]} numberOfLines={1}>
                {o.moves}
              </Text>
            </Pressable>
          ))}
        </View>
      </View>
    </Card>
  );
}

const styles = StyleSheet.create({
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: space(3) },
  card: { flexGrow: 1, flexBasis: 250, maxWidth: 400, gap: 4, padding: space(4), borderRadius: radius.md, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.bg },
});
