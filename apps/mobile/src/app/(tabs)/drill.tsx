import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Puzzle } from '@/components/Puzzle';
import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { Text, View } from 'react-native';


import { TrainNav } from '@/components/SectionNav';
import { Button, Card, Empty, ErrorBox, Loading, Screen } from '@/components/ui';
import { api } from '@/lib/api';
import { usePlayer } from '@/lib/player';
import { font, space } from '@/lib/theme';

export default function DrillScreen() {
  const { username } = usePlayer();
  const params = useLocalSearchParams<{ dimension?: string; value?: string; title?: string }>();
  const q = useQuery({
    queryKey: ['drills', username, params.dimension, params.value],
    queryFn: () => api.drills(username!, { dimension: params.dimension, value: params.value, limit: 30 }),
    enabled: !!username,
  });
  const qc = useQueryClient();
  const [index, setIndex] = useState(0);
  const [score, setScore] = useState({ right: 0, tried: 0 });
  const title = params.title ? `Practice: ${params.title}` : 'Practice your mistakes';

  // The section tabs show on the general session; one for a single topic is opened from a page and goes back to it.
  const nav = params.title ? null : <TrainNav current="drill" />;

  if (q.isLoading) return (
    <Screen back title={title}>
      {nav}
      <Loading label="Finding positions…" />
    </Screen>
  );
  if (q.error) return (
    <Screen back title={title}>
      {nav}
      <ErrorBox error={q.error} onRetry={() => q.refetch()} />
    </Screen>
  );
  const list = q.data ?? [];
  if (!list.length) {
    return (
      <Screen back title={title}>
        {nav}
        <Empty
          title="Nothing due here right now"
          body="Positions you've solved come back on a schedule. If you haven't practiced yet, drills need games with engine analysis that includes the better move: run “Analyze with Stockfish” on the Home tab."
        />
      </Screen>
    );
  }
  if (index >= list.length) {
    return (
      <Screen back title={title}>
        {nav}
        <Card>
          <Text style={font.title}>Done: {score.right} of {score.tried} found the engine's move</Text>
          <Text style={[font.small, { marginTop: space(1) }]}>
            Missed positions come back first next time; ones you solve return after 1, 3, 7, 21 and then 60 days.
          </Text>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2), marginTop: space(3) }}>
            <Button title="Start over" onPress={() => { setIndex(0); setScore({ right: 0, tried: 0 }); }} />
            <Button title="Back to the plan" kind="secondary" onPress={() => router.navigate('/study')} />
          </View>
        </Card>
      </Screen>
    );
  }
  return (
    <Screen back title={title}>
      {nav}
      <Puzzle
        key={`${list[index].game_id}-${list[index].ply}`}
        drill={list[index]}
        number={index + 1}
        total={list.length}
        onDone={(correct) => {
          setScore((s) => ({ right: s.right + (correct ? 1 : 0), tried: s.tried + 1 }));
          const d = list[index];
          // Remember the answer so the position comes back on schedule (errors here never block practice).
          api.drillAttempt(username!, { game_id: d.game_id, ply: d.ply, correct })
            .then(() => qc.invalidateQueries({ queryKey: ['study', username] }))
            .catch(() => {});
        }}
        onNext={() => setIndex(index + 1)}
      />
      <Text style={[font.tiny, { textAlign: 'center' }]}>
        {score.right} of {score.tried} correct so far
      </Text>
    </Screen>
  );
}

