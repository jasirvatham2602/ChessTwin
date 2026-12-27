import { useQuery } from '@tanstack/react-query';
import { Stack } from 'expo-router';
import { useState } from 'react';
import { ScrollView, Text, useWindowDimensions, View } from 'react-native';

import { DayBars } from '@/components/DayBars';
import { PeopleList, PersonCard } from '@/components/People';
import { Card, Empty, ErrorBox, Loading, Screen, Segmented } from '@/components/ui';
import { useAccount } from '@/lib/account';
import { colors, font, radius, space, WIDE } from '@/lib/theme';
import { day, stats, type Returned } from '@/lib/usage';

const back = (r: Returned) => (r.pct === null ? 'Too early' : `${r.pct}% (${r.returned} of ${r.of})`);

function Tile({ label, value, note }: { label: string; value: string | number; note?: string }) {
  return (
    <View style={{ flexGrow: 1, flexBasis: 150, backgroundColor: colors.limeSoft, borderRadius: radius.md, padding: space(4), gap: 2 }}>
      <Text style={font.small}>{label}</Text>
      <Text style={font.title}>{value}</Text>
      {note && <Text style={font.tiny}>{note}</Text>}
    </View>
  );
}

function Table({ head, rows, first = 140 }: { head: string[]; rows: (string | number)[][]; first?: number }) {
  return (
    <ScrollView horizontal contentContainerStyle={{ flexGrow: 1 }}>
      <View style={{ flexGrow: 1 }}>
        {[head, ...rows].map((cells, r) => (
          <View key={r} style={{ flexDirection: 'row', borderTopWidth: r ? 1 : 0, borderColor: colors.line, paddingVertical: space(2) }}>
            {cells.map((c, i) => (
              <Text
                key={i}
                style={[r ? font.small : font.tiny, { color: r ? colors.ink : colors.muted, width: i ? (head.length > 3 ? 104 : 72) : first, flexGrow: 1, paddingRight: i < cells.length - 1 ? space(3) : 0, textAlign: i ? 'right' : 'left' }]}
              >
                {c}
              </Text>
            ))}
          </View>
        ))}
      </View>
    </ScrollView>
  );
}

type Which = 'overview' | 'people';
const VIEWS: { label: string; value: Which }[] = [
  { label: 'Overview', value: 'overview' },
  { label: 'People', value: 'people' },
];

/** How many people use the server and come back, and what each of them uses. Only for its owner; the server refuses everyone else. */
export default function Numbers() {
  const { session } = useAccount();
  const q = useQuery({ queryKey: ['stats', 'totals'], queryFn: stats, enabled: !!session.owner });
  const s = q.data;
  const [view, setView] = useState<Which>('overview');
  const [open, setOpen] = useState<number | null>(null);
  const narrow = useWindowDimensions().width < WIDE;
  if (!session.owner) {
    return (
      <Screen wide={false} topBar={false} back>
        <Stack.Screen options={{ title: 'Not found' }} />
        <Empty title="Page not found" body="There is nothing at this address." />
      </Screen>
    );
  }
  if (view === 'people' && open !== null && narrow) {
    return (
      <Screen key="person" topBar={false}>
        <Stack.Screen options={{ title: 'People' }} />
        <PersonCard id={open} onClose={() => setOpen(null)} />
      </Screen>
    );
  }
  if (view === 'people') {
    return (
      <Screen key="people" topBar={false} back title="People" subtitle="Private to you. Shows what people used, never what they wrote.">
        <Stack.Screen options={{ title: 'People' }} />
        <Segmented options={VIEWS} value={view} onChange={setView} />
        <PeopleList open={open} setOpen={setOpen} />
      </Screen>
    );
  }
  return (
    <Screen wide={false} topBar={false} back title="People" subtitle={s && `Totals only. Your own and test accounts are left out. Counting since ${day(s.since)}.`}>
      <Stack.Screen options={{ title: 'People' }} />
      <Segmented options={VIEWS} value={view} onChange={setView} />
      {q.isPending && <Loading />}
      {q.error && <ErrorBox error={q.error} onRetry={() => q.refetch()} />}
      {s && (
        <>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(3) }}>
            <Tile label="Accounts" value={s.accounts} note={`${s.new_7} new in the last 7 days`} />
            <Tile label="Active today" value={s.active.day} />
            <Tile label="Active in 7 days" value={s.active.week} />
            <Tile label="Active in 30 days" value={s.active.month} />
          </View>
          <Card title="Do they come back?" subtitle="Counts only accounts old enough to have had the full 7 or 30 days.">
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(3) }}>
              <Tile label="Back within 7 days" value={s.week1.pct === null ? '–' : `${s.week1.pct}%`} note={s.week1.of ? `${s.week1.returned} of ${s.week1.of} accounts` : 'Needs a week of counting'} />
              <Tile label="Back in days 8 to 30" value={s.month1.pct === null ? '–' : `${s.month1.pct}%`} note={s.month1.of ? `${s.month1.returned} of ${s.month1.of} accounts` : 'Needs a month of counting'} />
            </View>
            {s.week1.of > 0 && s.week1.of < 100 && <Text style={[font.small, { marginTop: space(3) }]}>With fewer than 100 accounts, these can change a lot from week to week.</Text>}
          </Card>
          <Card title="Active accounts per day">
            <DayBars days={s.daily.map((d) => ({ label: day(d.day), value: d.active }))} one="account" many="accounts" />
          </Card>
          <Card title="New accounts per day" subtitle="Accounts deleted since aren't included.">
            <DayBars days={s.daily.map((d) => ({ label: day(d.day), value: d.sign_ups }))} one="new account" many="new accounts" />
          </Card>
          <Card title="Days used in the last 7">
            <Table head={['', 'Accounts']} rows={[['1 day', s.days_per_week.one], ['2 or 3 days', s.days_per_week.few], ['4 to 7 days', s.days_per_week.most]]} />
          </Card>
          <Card title="By sign-up week" subtitle="Each step includes only accounts that did the ones before it. The demo player doesn't count.">
            {s.weeks.length ? (
              <Table
                first={110}
                head={['Week of', 'New', 'Imported', 'Got a twin', 'Played it', 'Back, days 1–7', 'Back, days 8–30']}
                rows={s.weeks.map((w) => [day(w.week), w.accounts, w.imported, w.twin, w.played, back(w.week1), back(w.month1)])}
              />
            ) : (
              <Text style={font.small}>No new accounts in the last 8 weeks.</Text>
            )}
          </Card>
          <Card title="What they use" subtitle="Accounts that used each part.">
            <Table head={['', 'Last 7 days', 'Last 30 days']} rows={s.features.map((f) => [f.name, f.week, f.month])} />
          </Card>
          <Card title="Visitors, last 30 days" subtitle="Front page opens while signed out, at most one a day per browser.">
            <Table
              head={['', 'Opens', 'Sign-ups']}
              rows={[['Everyone', s.visits.opens, s.visits.sign_ups], ...s.visits.sources.map((x) => [`From ${x.name === 'reddit' ? 'Reddit' : 'your portfolio'}`, x.opens, x.sign_ups])]}
            />
            <Text style={[font.small, { marginTop: space(3) }]}>
              {`Sign-ups turned away: ${s.visits.turned_away_day} by the daily limit, ${s.visits.turned_away_full} because the server was full. Someone who tries twice counts twice.`}
            </Text>
          </Card>
        </>
      )}
    </Screen>
  );
}
