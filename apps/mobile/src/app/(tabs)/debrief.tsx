import { useQuery, useQueryClient } from '@tanstack/react-query';
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import { gameLine, openDebrief, useDebriefs, WatchSwitch } from '@/components/DebriefCard';
import { AlertsCard } from '@/components/AlertsCard';
import { NeedsPlayer } from '@/components/NeedsPlayer';
import { PhoneHeader } from '@/components/social-ui';
import { Puzzle } from '@/components/Puzzle';
import { Button, Card, Empty, ErrorBox, Icon, Loading, Screen } from '@/components/ui';
import { api } from '@/lib/api';
import { extras } from '@/lib/api-extras';
import { hovered } from '@/lib/format';
import { goBack } from '@/lib/nav';
import { usePlayer } from '@/lib/player';
import { colors, font, radius, space, WIDE } from '@/lib/theme';

export default function DebriefScreen() {
  const { username } = usePlayer();
  const { id, fix } = useLocalSearchParams<{ id?: string; fix?: string }>();
  if (!username) return <NeedsPlayer />;
  return id ? <One key={id} username={username} id={Number(id)} fix={fix === '1'} /> : <All username={username} />;
}

function All({ username }: { username: string }) {
  const q = useDebriefs(username);
  const d = q.data;
  return (
    <Screen back title="After-game" highlight="debriefs." subtitle="One message per game: where it turned, whether it keeps happening, and a minute of practice on it.">
      {q.error && <ErrorBox error={q.error} onRetry={() => q.refetch()} />}
      {q.isLoading && <Loading label="Reading your latest games…" />}
      {d && (d.can_watch || d.watching) && <WatchSwitch username={username} watching={d.watching} desktop={d.desktop} />}
      {d && (d.can_watch || d.watching) && <AlertsCard username={username} />}
      {d && !d.items.length && <Empty title="No analyzed games yet" body="A debrief needs engine analysis. Sync your games, and the newest ones are analyzed first." />}
      <View style={{ gap: space(2) }}>
        {d?.items.map((x) => (
          <Pressable key={x.game_id} onPress={() => openDebrief(x)} accessibilityRole="link" style={(s) => [styles.row, hovered(s) && { borderColor: colors.lineStrong }]}>
            <View style={[styles.dot, { backgroundColor: x.seen ? 'transparent' : colors.good }]} />
            <View style={{ flex: 1, gap: 2 }}>
              <Text style={[font.body, { fontWeight: '600' }]}>{x.title}</Text>
              <Text style={font.small} numberOfLines={2}>
                {x.text}
              </Text>
              <Text style={font.tiny}>{gameLine(x)}</Text>
            </View>
            <Icon name="chevron-right" color={colors.faint} />
          </Pressable>
        ))}
      </View>
    </Screen>
  );
}

function One({ username, id, fix }: { username: string; id: number; fix: boolean }) {
  const qc = useQueryClient();
  const { width } = useWindowDimensions();
  const q = useQuery({ queryKey: ['debrief', username, id], queryFn: () => extras.debrief(username, id), staleTime: Infinity });
  const [step, setStep] = useState<number | undefined>(fix ? 0 : undefined); // an alert opens the exercise itself
  const [right, setRight] = useState(0);
  const d = q.data;
  const unseen = d && !d.seen;
  useEffect(() => {
    if (unseen) extras.seen(username, id).then(() => qc.invalidateQueries({ queryKey: ['debriefs', username] })).catch(() => {});
  }, [unseen, username, id, qc]);
  if (!d)
    return (
      <Screen back title="Debrief">
        {q.error ? <ErrorBox error={q.error} onRetry={() => q.refetch()} /> : <Loading />}
      </Screen>
    );
  const drill = step !== undefined ? d.fix[step] : undefined;
  const done = step !== undefined && !drill && d.fix.length > 0;
  const seeGame = () => router.push({ pathname: '/game', params: { id: String(id), ...(d.ply ? { ply: String(d.ply) } : {}) } });
  return (
    <Screen back wide={!!drill || width < 900} topBar={!(drill && width < WIDE)} sections={!(drill && width < WIDE)}>
      {drill && width < WIDE && <PhoneHeader title={step === 0 ? 'What did you miss here?' : 'The same idea, another game'} onBack={() => (fix ? goBack('/debrief') : setStep(undefined))} close />}
      {!drill && (
        <Card>
          <View style={{ gap: space(3) }}>
            <Text style={font.small}>{gameLine(d)}</Text>
            <Text style={font.display}>{done ? (right === d.fix.length ? 'Fixed.' : 'Worth another look tomorrow.') : d.title}</Text>
            <Text style={font.body}>
              {done
                ? `${right} of ${d.fix.length} solved. ${right === d.fix.length ? 'These come back in your practice later, so it sticks.' : 'The ones you missed come back soon in your daily practice.'}`
                : d.text}
            </Text>
            {d.advice && (
              <View style={styles.advice}>
                <Text style={[font.small, { fontWeight: '600', color: colors.ink }]}>Next time</Text>
                <Text style={font.body}>{d.advice}</Text>
              </View>
            )}
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
              {!done && d.fix.length > 0 && <Button title="Fix it in 60 seconds" icon="target" onPress={() => setStep(0)} />}
              {done && <Button title="Go again" icon="rotate-ccw" kind="secondary" onPress={() => { setRight(0); setStep(0); }} />}
              <Button title={d.move ? `Open move ${d.move}` : 'Open the game'} kind="secondary" icon="book-open" onPress={seeGame} />
              <Button title="All debriefs" kind="link" onPress={() => router.navigate('/debrief')} />
            </View>
            {!done && d.fix.length > 1 && <Text style={font.tiny}>The position from this game, then one like it from another of your games.</Text>}
          </View>
        </Card>
      )}
      {drill && (
        <>
          {width >= WIDE && <Text style={font.title}>{step === 0 ? 'What did you miss here?' : 'The same idea, another game'}</Text>}
          <Puzzle
            key={`${drill.game_id}-${drill.ply}`}
            drill={drill}
            number={step! + 1}
            total={d.fix.length}
            onDone={(correct) => {
              if (correct) setRight((n) => n + 1);
              api
                .drillAttempt(username, { game_id: drill.game_id, ply: drill.ply, correct })
                .then(() => Promise.all(['study', 'today'].map((k) => qc.invalidateQueries({ queryKey: [k, username] }))))
                .catch(() => {});
            }}
            onNext={() => setStep(step! + 1)}
          />
        </>
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', gap: space(3), padding: space(4), borderRadius: radius.lg, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.card },
  dot: { width: 8, height: 8, borderRadius: 4 },
  advice: { padding: space(4), borderRadius: radius.md, backgroundColor: colors.limeSoft, gap: 2 },
});
