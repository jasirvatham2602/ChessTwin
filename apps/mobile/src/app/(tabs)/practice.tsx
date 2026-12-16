import { useQuery, useQueryClient } from '@tanstack/react-query';
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { Text, View } from 'react-native';

import { NeedsPlayer } from '@/components/NeedsPlayer';
import { Puzzle } from '@/components/Puzzle';
import { Button, Card, Empty, ErrorBox, Loading, Screen, Tag } from '@/components/ui';
import { api, type SessionDrill } from '@/lib/api';
import { usePlayer } from '@/lib/player';
import { colors, font, space } from '@/lib/theme';

const KIND: Record<SessionDrill['kind'], string> = { tactics: 'Tactics', positional: 'Positional play', opening: 'Openings', endgame: 'Endgames' };
const KINDS = Object.keys(KIND) as SessionDrill['kind'][];

export default function SessionScreen() {
  const { username } = usePlayer();
  const p = useLocalSearchParams<{ minutes?: string }>();
  const minutes = [5, 10, 20].includes(Number(p.minutes)) ? Number(p.minutes) : 10;
  if (!username) return <NeedsPlayer />;
  return <Run key={`${username}${minutes}`} username={username} minutes={minutes} />;
}

function Run({ username, minutes }: { username: string; minutes: number }) {
  const qc = useQueryClient();
  // Enough positions for a fast solver; the clock, not the count, ends the session.
  const q = useQuery({ queryKey: ['session', username, minutes], queryFn: () => api.practiceSession(username, minutes * 2), staleTime: Infinity, gcTime: 0 });
  const [index, setIndex] = useState(0);
  const [answers, setAnswers] = useState<{ kind: SessionDrill['kind']; correct: boolean }[]>([]);
  const [ended, setEnded] = useState(false);
  const [failed, setFailed] = useState(false);
  const [left, setLeft] = useState(minutes * 60);
  const list = q.data ?? [];
  const done = ended || (list.length > 0 && index >= list.length);
  const running = list.length > 0 && !done;

  useEffect(() => {
    if (!running) return;
    const end = Date.now() + left * 1000;
    const t = setInterval(() => setLeft(Math.max(0, Math.round((end - Date.now()) / 1000))), 500);
    return () => clearInterval(t);
    // The end is fixed when the session starts.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [running]);

  const title = `${minutes} minutes`;
  if (q.isLoading) return <Screen back title={title}><Loading label="Putting your session together…" /></Screen>;
  if (q.error) return <Screen back title={title}><ErrorBox error={q.error} onRetry={() => q.refetch()} /></Screen>;
  if (!list.length)
    return (
      <Screen back title={title}>
        <Empty title="Nothing to practice right now" body="Sessions are made from mistakes in your analyzed games, and the ones you solved recently are resting." />
      </Screen>
    );
  if (done) {
    const right = answers.filter((a) => a.correct).length;
    return (
      <Screen back title="Session" highlight="done.">
        <Card>
          <Text style={font.title}>
            {right} of {answers.length} solved
          </Text>
          <View style={{ gap: space(2), marginVertical: space(3) }}>
            {KINDS.filter((k) => answers.some((a) => a.kind === k)).map((k) => {
              const of = answers.filter((a) => a.kind === k);
              return (
                <View key={k} style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
                  <Text style={font.body}>{KIND[k]}</Text>
                  <Text style={[font.body, { fontWeight: '600', color: colors.ink }]}>
                    {of.filter((a) => a.correct).length} of {of.length}
                  </Text>
                </View>
              );
            })}
          </View>
          <Text style={font.small}>
            {failed ? 'Some answers could not be saved, so they won’t come back on schedule.' : 'The ones you missed come back soon. The ones you solved return after 1, 3, 7, 21 and then 60 days.'}
          </Text>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2), marginTop: space(3) }}>
            <Button title="Back to your plan" onPress={() => router.navigate('/study')} />
            <Button title="Play your twin" kind="secondary" onPress={() => router.navigate('/play')} />
          </View>
        </Card>
      </Screen>
    );
  }
  const d = list[index];
  const answered = answers.length > index;
  return (
    <Screen back title={title}>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: space(3) }} accessibilityLabel={`${Math.ceil(left / 60)} minutes left`}>
        <Text style={[font.title, { fontVariant: ['tabular-nums'], minWidth: 70 }]}>
          {Math.floor(left / 60)}:{String(left % 60).padStart(2, '0')}
        </Text>
        <Tag label={KIND[d.kind]} tone="info" />
        <View style={{ flex: 1 }} />
        {answers.length > 0 && <Button title="Finish now" kind="secondary" onPress={() => setEnded(true)} />}
      </View>
      {left === 0 && <Text style={font.body}>{answered ? 'Time’s up. That was the last one.' : 'Time’s up. Finish this position and you’re done.'}</Text>}
      <Puzzle
        key={`${d.game_id}-${d.ply}`}
        drill={d}
        number={index + 1}
        total={left === 0 ? index + 1 : list.length}
        onDone={(correct) => {
          setAnswers((a) => [...a, { kind: d.kind, correct }]);
          api
            .drillAttempt(username, { game_id: d.game_id, ply: d.ply, correct })
            .then(() => Promise.all(['study', 'today', 'week', 'drills'].map((k) => qc.invalidateQueries({ queryKey: [k, username] }))))
            .catch(() => setFailed(true));
        }}
        onNext={() => (left === 0 ? setEnded(true) : setIndex(index + 1))}
      />
    </Screen>
  );
}
