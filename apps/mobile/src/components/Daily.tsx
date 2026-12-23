import { useQuery, useQueryClient } from '@tanstack/react-query';
import { router, type Href } from 'expo-router';
import { useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { api, type Drill, type Today } from '@/lib/api';
import { colors, font, radius, sans, space } from '@/lib/theme';

import { Board } from './Board';
import { Puzzle } from './Puzzle';
import { Button, Card, Tag } from './ui';

const SESSION = 3;
export const useToday = (username: string) => useQuery({ queryKey: ['today', username], queryFn: () => api.today(username) });

/** Today's practice: three positions from the player's own games, with the first one already on the board. */
export function Daily({ username }: { username: string }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['drills', username, 'today'], queryFn: () => api.practiceSession(username, SESSION) });
  const today = useToday(username);
  const [session, start] = useState<Drill[]>();
  const [index, next] = useState(0);
  const [right, setRight] = useState(0);
  const [failed, warn] = useState(false);
  const drill = session?.[index];
  if (drill)
    return (
      <View style={{ gap: space(3) }}>
        <Text style={font.title}>{drill.opening?.split(':')[0] || 'From your games'}</Text>
        {failed && <Text style={[font.small, { color: colors.bad }]}>The last answer could not be saved, so it won’t count toward your streak.</Text>}
        <Puzzle
          key={`${drill.game_id}-${drill.ply}`}
          drill={drill}
          number={index + 1}
          total={session!.length}
          onDone={(correct) => {
            if (correct) setRight((n) => n + 1);
            api
              .drillAttempt(username, { game_id: drill.game_id, ply: drill.ply, correct })
              .then(() => Promise.all(['study', 'today'].map((k) => qc.invalidateQueries({ queryKey: [k, username] }))))
              .catch(() => warn(true));
          }}
          onNext={() => {
            if (index + 1 >= session!.length) void qc.invalidateQueries({ queryKey: ['drills', username] });
            next(index + 1);
          }}
        />
      </View>
    );
  const first = q.data?.[0];
  const t = today.data;
  return (
    <Card>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(5), alignItems: 'center' }}>
        {first && !session && (
          <Pressable onPress={() => start(q.data)} accessibilityRole="button" accessibilityLabel="Start today's practice" style={{ marginHorizontal: 'auto' }}>
            <Board fen={first.fen} size={236} orientation={first.color} />
          </Pressable>
        )}
        <View style={{ flex: 1, minWidth: 230, gap: space(2.5) }}>
          <Text style={[font.small, { fontWeight: '600', color: colors.accent }]}>Today’s practice</Text>
          <Text style={font.title}>
            {session
              ? right === session.length
                ? 'All solved. See you tomorrow.'
                : `Done: ${right} of ${session.length} solved`
              : first
                ? 'Would you play it differently today?'
                : q.isLoading
                  ? 'Choosing your positions…'
                  : 'Nothing to practice yet'}
          </Text>
          <Text style={font.body}>
            {session
              ? 'The ones you missed come back soon; the others return when you are about to forget them.'
              : first
                ? `${first.color === 'white' ? 'White' : 'Black'} to move, from your game against ${first.opponent}. You played ${first.played_san} and it cost you.`
                : q.isLoading
                  ? ' '
                  : q.error
                    ? 'Your positions could not be loaded. Try again in a moment.'
                    : 'Practice comes from mistakes in your own games, so it needs a few with engine analysis.'}
          </Text>
          {t && <Streak t={t} />}
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
            {!session && first && <Button title={`Solve ${q.data!.length === 1 ? 'it' : `${q.data!.length} positions`}`} icon="target" onPress={() => start(q.data)} />}
            {!session && first && <Button title="Predict yourself" kind="secondary" icon="shuffle" onPress={() => router.navigate('/predict')} />}
            {session && (
              <Button
                title="Keep going for 10 minutes"
                kind="secondary"
                onPress={() => router.push({ pathname: '/practice', params: { minutes: '10' } })}
              />
            )}
          </View>
        </View>
      </View>
    </Card>
  );
}

const DAY = ['S', 'M', 'T', 'W', 'T', 'F', 'S'];

function Streak({ t }: { t: Today }) {
  const now = new Date().getDay();
  return (
    <View style={{ gap: space(2) }}>
      <View style={{ flexDirection: 'row', gap: space(1.5) }} accessibilityLabel={`Practiced on ${t.week.filter(Boolean).length} of the last 7 days`}>
        {t.week.map((on, i) => (
          <View key={i} style={[styles.day, on && styles.dayOn, i === 6 && !on && { borderColor: colors.accent }]}>
            <Text style={[styles.dayText, on && { color: colors.onAccent }]}>{DAY[(now - 6 + i + 7) % 7]}</Text>
          </View>
        ))}
      </View>
      <Text style={font.small}>
        {t.streak === 0
          ? 'Solve one position, predict yourself once, or finish a game with a twin to start a streak.'
          : `${t.streak} ${t.streak === 1 ? 'day' : 'days'} in a row${t.done_today ? '.' : '. Practice today to keep it going.'}`}
      </Text>
    </View>
  );
}

const KIND = { change: { label: 'What changed', tone: 'info' }, weakness: { label: 'Work on this', tone: 'warn' }, strength: { label: 'Working well', tone: 'good' } } as const;

/** At most three findings, each leading to the games or the practice behind it. */
export function Insights({ username, stacked }: { username: string; stacked: boolean }) {
  const t = useToday(username).data;
  if (!t?.insights.length) return null;
  return (
    <View style={{ flexDirection: stacked ? 'column' : 'row', gap: space(4), alignItems: 'stretch' }}>
      {t.insights.map((x) => (
        <Pressable
          key={x.title}
          onPress={() => router.push({ pathname: x.to, params: x.params } as unknown as Href)}
          accessibilityRole="link"
          style={({ pressed }) => [styles.insight, !stacked && { flex: 1 }, pressed && { opacity: 0.75 }]}
        >
          <Tag label={KIND[x.kind].label} tone={KIND[x.kind].tone} />
          <Text style={font.h2}>{x.title}</Text>
          <Text style={font.small} numberOfLines={4}>
            {x.text}
          </Text>
          <Text style={[font.small, { color: colors.accent, fontWeight: '600' }]}>
            {x.to === '/drill' ? 'Practice these positions' : x.to === '/games' ? 'See the games' : 'See the evidence'}
          </Text>
        </Pressable>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  day: { width: 28, height: 28, borderRadius: 14, borderWidth: 1, borderColor: colors.line, alignItems: 'center', justifyContent: 'center' },
  dayOn: { backgroundColor: colors.accent, borderColor: colors.accent },
  dayText: { fontFamily: sans, fontSize: 12, lineHeight: 16, fontWeight: '600', color: colors.muted },
  insight: { gap: space(2), padding: space(4), borderRadius: radius.lg, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.card },
});
