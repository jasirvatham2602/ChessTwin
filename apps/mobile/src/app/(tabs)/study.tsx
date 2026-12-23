import { useQuery } from '@tanstack/react-query';
import { router } from 'expo-router';
import { StyleSheet, Text, View } from 'react-native';

import { Board } from '@/components/Board';
import { WeekCard } from '@/components/Week';
import { NeedsPlayer } from '@/components/NeedsPlayer';
import { TrainNav } from '@/components/SectionNav';
import { Button, Card, Empty, ErrorBox, Loading, Screen } from '@/components/ui';
import { api, type StudyItem } from '@/lib/api';
import { fmtExit } from '@/lib/format';
import { usePlayer } from '@/lib/player';
import { colors, font, space } from '@/lib/theme';

export default function Study() {
  const { username } = usePlayer();
  const q = useQuery({ queryKey: ['study', username], queryFn: () => api.study(username!), enabled: !!username });
  if (!username) return <NeedsPlayer />;
  if (q.isLoading) return (
    <Screen title="Your study" highlight="plan.">
      <TrainNav current="study" />
      <Loading label="Building your study plan…" />
    </Screen>
  );
  if (q.error) return (
    <Screen title="Your study" highlight="plan.">
      <TrainNav current="study" />
      <ErrorBox error={q.error} onRetry={() => q.refetch()} />
    </Screen>
  );
  const plan = q.data!;
  const empty = !plan.keep.length && !plan.review.length && !plan.train.length;

  return (
    <Screen title="Your study" highlight="plan." subtitle="What to keep, what to review and what to practice, built only from findings that passed the checks.">
      <TrainNav current="study" />
      {plan.drills_available > 0 && (
        <Card>
          <Text style={font.title}>How much time do you have?</Text>
          <Text style={[font.body, { marginTop: space(1), marginBottom: space(3) }]}>A mix of tactics, positional play, openings and endgames from your own games, with what’s due for review first.</Text>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
            {[5, 10, 20].map((m) => (
              <Button key={m} title={`${m} minutes`} icon="clock" kind={m === 10 ? undefined : 'secondary'} onPress={() => router.push({ pathname: '/practice', params: { minutes: String(m) } })} />
            ))}
          </View>
        </Card>
      )}
      <WeekCard username={username} />
      <Card>
        <Text style={font.h2}>One kind at a time</Text>
        <Text style={[font.small, { marginTop: space(1) }]}>
          Positions from your own games where you went wrong, with the better move to find. Missed ones come back sooner; solved ones
          come back after 1, 3, 7, 21 and 60 days. Everything below comes from findings that passed the statistical checks, so treat
          each item as something worth testing in your next games, not a verdict.
        </Text>
        {plan.drills_available > 0 && (
          <View style={{ marginTop: space(3), gap: space(2) }}>
            <View style={{ alignSelf: 'flex-start' }}>
              <Button
                icon="target"
                title={
                  plan.drill_progress.due > 0
                    ? `Review ${plan.drill_progress.due} due, then new positions`
                    : `Practice your costliest mistakes (${plan.drills_available})`
                }
                onPress={() => router.push('/drill')}
              />
            </View>
            {plan.drill_progress.practiced > 0 && (
              <Text style={font.small}>
                {plan.drill_progress.practiced} of {plan.drills_available} positions practiced · {plan.drill_progress.mastered} solved 3+ times in a row ·{' '}
                {plan.drill_progress.due} due now
              </Text>
            )}
          </View>
        )}
      </Card>
      <Card>
        <Text style={font.h2}>Are you sticking to your lines?</Text>
        <Text style={[font.small, { marginTop: space(1), marginBottom: space(3) }]}>
          Check your recent games against the opening moves you usually play: where you left them, and where opponents surprised you.
        </Text>
        <View style={{ alignSelf: 'flex-start' }}>
          <Button title="Check your repertoire" kind="secondary" onPress={() => router.push('/repertoire')} />
        </View>
      </Card>
      {empty && <Empty title="Nothing clear to work on yet" body="With more analyzed games, the plan fills in." />}

      <Section title="Train" subtitle="Kinds of positions where you clearly lose more than you should" items={plan.train} tint={colors.bad} />
      <Section title="Review" subtitle="Openings where your results are clearly below expectation" items={plan.review} tint={colors.mistake} />
      <Section title="Keep" subtitle="What's clearly working" items={plan.keep} tint={colors.good} />
    </Screen>
  );
}

function Section({ title, subtitle, items, tint }: { title: string; subtitle: string; items: StudyItem[]; tint: string }) {
  if (!items.length) return null;
  return (
    <View style={{ gap: space(2) }}>
      <View style={{ gap: 2, marginTop: space(3) }}>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: space(2) }}>
          <View style={[styles.dot, { backgroundColor: tint }]} />
          <Text style={[font.title, { fontSize: 22 }]} accessibilityRole="header">
            {title}
          </Text>
        </View>
        <Text style={font.small}>{subtitle}</Text>
      </View>
      <View style={styles.grid}>
        {items.map((it) => (
          <ItemCard key={it.key} item={it} />
        ))}
      </View>
    </View>
  );
}

function ItemCard({ item }: { item: StudyItem }) {
  return (
    <Card style={styles.item}>
      <Text style={font.h2}>{item.title}</Text>
      <Text style={[font.body, { marginTop: space(1.5) }]}>{item.action}</Text>
      <Text style={[font.small, { marginTop: space(2) }]}>{item.why}</Text>
      {item.line && (
        <View style={styles.line}>
          <Board fen={item.line.fen} size={132} orientation={item.opening?.color ?? 'white'} />
          <View style={{ flex: 1, gap: 4, minWidth: 160 }}>
            <Text style={[font.tiny, { fontWeight: '600' }]}>Where results drop most</Text>
            <Text style={font.mono}>{item.line.moves}</Text>
            <Text style={font.small}>
              {item.line.games} games · {item.line.delta_pct > 0 ? '+' : ''}
              {item.line.delta_pct} points vs. expectation
              {item.line.exit_eval ? ` · ${fmtExit(item.line.exit_eval)}` : ''}
            </Text>
          </View>
        </View>
      )}
      <View style={styles.actions}>
        {item.drills && (
          <Button
            title="Practice these positions"
            onPress={() => router.push({ pathname: '/drill', params: { dimension: item.drills!.dimension, value: String(item.drills!.value), title: item.title } })}
          />
        )}
        {item.opening && (
          <Button
            title="See these games"
            kind="secondary"
            onPress={() => router.push({ pathname: '/games', params: { opening: item.opening!.name, color: item.opening!.color } })}
          />
        )}
      </View>
    </Card>
  );
}

const styles = StyleSheet.create({
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: space(3) },
  item: { flexGrow: 1, flexBasis: 320, minWidth: 280 },
  dot: { width: 10, height: 10, borderRadius: 5 },
  line: { flexDirection: 'row', flexWrap: 'wrap', gap: space(3), marginTop: space(3), alignItems: 'center' },
  actions: { flexDirection: 'row', flexWrap: 'wrap', gap: space(2), marginTop: space(3) },
});
