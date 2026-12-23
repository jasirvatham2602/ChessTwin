import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import { layerOf } from '@/components/ChessPrint';
import { Fingerprint, PRINT_RATIO } from '@/components/Fingerprint';
import { MatchCard } from '@/components/MatchCard';
import { NeedsPlayer } from '@/components/NeedsPlayer';
import { Button, Card, ErrorBox, Icon, Loading, Screen, Tag } from '@/components/ui';
import { api, type ReadyPrint } from '@/lib/api';
import { extras, type Compared, type PrintSide, type SimilarPlayer } from '@/lib/api-extras';
import { hovered } from '@/lib/format';
import { likeness } from '@/lib/match';
import { usePlayer } from '@/lib/player';
import { colors, font, radius, space } from '@/lib/theme';

/** Public accounts of well-known strong players. Their online games are a fair picture of how they play online. */
const STRONG = [
  { handle: 'chesscom:hikaru', name: 'Hikaru Nakamura' },
  { handle: 'chesscom:magnuscarlsen', name: 'Magnus Carlsen' },
  { handle: 'chesscom:fabianocaruana', name: 'Fabiano Caruana' },
  { handle: 'chesscom:gothamchess', name: 'Levy Rozman' },
  { handle: 'ericrosen', name: 'Eric Rosen' },
];

export default function CompareScreen() {
  const { username } = usePlayer();
  const { vs } = useLocalSearchParams<{ vs?: string }>();
  if (!username) return <NeedsPlayer />;
  return vs ? <Pair key={vs} username={username} vs={vs} /> : <Closest username={username} />;
}

function Closest({ username }: { username: string }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['similar', username], queryFn: () => extras.similar(username), refetchInterval: (x) => (x.state.data?.state === 'building' ? 2500 : false) });
  const [asked, setAsked] = useState<string[]>([]);
  const add = useMutation({
    mutationFn: (h: string) => api.startImport(h, { max_games: 200 }),
    onSuccess: (_, h) => {
      setAsked((x) => [...x, h]);
      void qc.invalidateQueries({ queryKey: ['players'] });
    },
  });
  const d = q.data;
  const ready = d?.state === 'ready' ? d : null;
  const known = new Set([...(ready?.players ?? []), ...(ready?.pending ?? [])].map((p) => p.handle.toLowerCase()));
  const missing = STRONG.filter((s) => !known.has(s.handle));
  return (
    <Screen back title="Who do you" highlight="play like?" subtitle="Your choices next to other players’, each measured against what their own rating usually plays. It’s about style, not strength.">
      {q.error && <ErrorBox error={q.error} onRetry={() => q.refetch()} />}
      {(q.isLoading || d?.state === 'building') && <Loading label={d?.state === 'building' ? `Making your ChessPrint: ${d.done} of ${d.total} games…` : 'Comparing…'} />}
      {d?.state === 'few' && <Card><Text style={font.body}>This needs {d.needed} of your games. You have {d.games}.</Text></Card>}
      {d?.state === 'unavailable' && <Card><Text style={font.body}>The twin network isn’t set up on this server, so there is nothing to compare with.</Text></Card>}
      {ready?.players.map((p) => <Row key={p.handle} p={p} />)}
      {ready?.pending.map((p) => (
        <View key={p.handle} style={styles.row}>
          <View style={{ flex: 1 }}>
            <Text style={[font.body, { fontWeight: '600' }]}>{p.name}</Text>
            <Text style={font.small}>{p.games} games. Their ChessPrint hasn’t been made yet.</Text>
          </View>
          <Button title="Make it and compare" kind="secondary" onPress={() => router.push({ pathname: '/compare', params: { vs: p.handle } })} />
        </View>
      ))}
      {ready && missing.length > 0 && (
        <Card title="Strong players to compare with" icon="award" subtitle="Imports 200 of their public online games. That takes a minute or two, and online blitz isn’t how they play in tournaments.">
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
            {missing.map((s) => (
              <Button key={s.handle} title={asked.includes(s.handle) ? `${s.name}: importing…` : s.name} kind="secondary" icon="plus" disabled={asked.includes(s.handle) || add.isPending} onPress={() => add.mutate(s.handle)} />
            ))}
          </View>
          {asked.length > 0 && (
            <View style={{ marginTop: space(3), flexDirection: 'row' }}>
              <Button title="Check again" kind="link" onPress={() => q.refetch()} />
            </View>
          )}
          {add.error && <ErrorBox error={add.error} />}
        </Card>
      )}
      <Text style={font.tiny}>“No clear match” means the likeness could be chance, given how many games there are.</Text>
    </Screen>
  );
}

function Row({ p }: { p: SimilarPlayer }) {
  return (
    <Pressable onPress={() => router.push({ pathname: '/compare', params: { vs: p.handle } })} accessibilityRole="link" style={(s) => [styles.row, hovered(s) && { borderColor: colors.lineStrong }]}>
      <View style={{ flex: 1, gap: 2 }}>
        <Text style={[font.body, { fontWeight: '600' }]}>
          {p.name} {p.rating && <Text style={font.tiny}>{p.rating}</Text>}
        </Text>
        <Text style={font.small}>{p.shared.length ? `${p.shared[0]}.` : 'No strong habit in common.'}</Text>
      </View>
      <Tag label={likeness(p.closeness, p.clear)} tone={p.clear && p.closeness > 0 ? 'good' : 'neutral'} />
      <Icon name="chevron-right" color={colors.faint} />
    </Pressable>
  );
}

const KIND = { shared: { label: 'In common', tone: 'good' }, opposite: { label: 'Opposites', tone: 'warn' }, different: { label: 'Differs', tone: 'info' }, typical: { label: 'Both typical', tone: 'neutral' } } as const;

function Pair({ username, vs }: { username: string; vs: string }) {
  const q = useQuery({ queryKey: ['compare', username, vs], queryFn: () => extras.compare(username, vs), refetchInterval: (x) => (x.state.data?.state === 'building' ? 2500 : false) });
  const d = q.data;
  return (
    <Screen back title={d?.state === 'ready' ? `You and ${d.name}` : 'Compare'}>
      {q.error && <ErrorBox error={q.error} onRetry={() => q.refetch()} />}
      {(q.isLoading || d?.state === 'building') && <Loading label={d?.state === 'building' ? `Reading ${d.who === 'you' ? 'your' : 'their'} decisions: ${d.done} of ${d.total} games…` : 'Comparing…'} />}
      {d?.state === 'few' && <Card><Text style={font.body}>{d.who === 'you' ? 'You need' : 'They need'} {d.needed} games for a ChessPrint. There are {d.games}.</Text></Card>}
      {d?.state === 'ready' && <Result d={d} mine={username.replace(/^(chesscom|pgn):/, '')} />}
    </Screen>
  );
}

function Result({ d, mine }: { d: Extract<Compared, { state: 'ready' }>; mine: string }) {
  const wide = useWindowDimensions().width >= 900;
  const clear = d.range[0] > 0 || d.range[1] < 0;
  return (
    <>
      <View style={styles.prints}>
        <Print side={d.you} name="You" id="you" />
        <Print side={d.them} name={d.name} id="them" />
      </View>
      {/* A well-known player's name doesn't go on a picture made for sharing. */}
      <MatchCard you={d.you} them={d.them} range={d.range} name={d.name} mine={mine} theirs={STRONG.some((x) => x.handle === d.handle.toLowerCase()) ? null : d.name} id="match-art" closeness={d.closeness} onPlay={() => router.push({ pathname: '/play', params: { vs: d.handle } })} />
      <Card>
        <View style={{ gap: space(2) }}>
          <Text style={font.title}>{likeness(d.closeness, clear)}</Text>
          {d.shared.map((s) => (
            <Text key={s} style={font.body}>
              {s}.
            </Text>
          ))}
          <Text style={font.small}>
            {clear
              ? `On a scale from −1 (opposite) to 1 (the same leanings) you are at ${d.closeness}, with a likely range of ${d.range[0]} to ${d.range[1]}.`
              : `The likely range goes from ${d.range[0]} to ${d.range[1]} on a scale from −1 (opposite) to 1 (the same), so these games don’t settle it.`}
          </Text>
        </View>
      </Card>
      <View style={styles.grid}>
        {d.rows.map((r) => (
          <View key={r.region} style={[styles.cell, { flexBasis: wide ? 340 : '100%' }]}>
            <View style={{ flexDirection: 'row', alignItems: 'center', gap: space(2) }}>
              <Text style={[font.h2, { flex: 1 }]}>{r.title}</Text>
              <Tag label={KIND[r.kind].label} tone={KIND[r.kind].tone} />
            </View>
            <Text style={font.body}>
              <Text style={{ fontWeight: '700' }}>You: </Text>
              {r.you.headline}.
            </Text>
            <Text style={font.body}>
              <Text style={{ fontWeight: '700' }}>{d.name}: </Text>
              {r.them.headline}.
            </Text>
            <Strength r={r} name={d.name} />
          </View>
        ))}
      </View>
      <Card title="Openings you could meet in" icon="book-open" subtitle={`What you play with one color and ${d.name} plays with the other.`}>
        {d.meet.map((m) => (
          <View key={m.opening + m.your_color} style={styles.meet}>
            <Text style={[font.body, { flex: 1 }]}>{m.opening}</Text>
            <Text style={font.small}>
              You’re {m.your_color === 'white' ? 'White' : 'Black'} · {m.you} of your games, {m.them} of theirs
            </Text>
          </View>
        ))}
        {!d.meet.length && <Text style={font.small}>Your stored games have no opening in common.</Text>}
      </Card>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
        <Button title={`Play ${d.name}’s twin`} icon="play" onPress={() => router.push({ pathname: '/play', params: { vs: d.handle } })} />
        <Button title="Twins against each other" kind="secondary" icon="award" onPress={() => router.push('/arena')} />
      </View>
    </>
  );
}

/** Who handles this side of chess better against their own opponents: only said when a check supports it. */
function Strength({ r, name }: { r: Extract<Compared, { state: 'ready' }>['rows'][number]; name: string }) {
  const good = (a: { points: number | null; evidence: string }) => a.evidence === 'supported' && (a.points ?? 0) > 0;
  const bad = (a: { points: number | null; evidence: string }) => a.evidence === 'supported' && (a.points ?? 0) < 0;
  const say = [good(r.you.ability) && 'a strength of yours', bad(r.you.ability) && 'a weak spot of yours', good(r.them.ability) && `a strength of ${name}’s`, bad(r.them.ability) && `a weak spot of ${name}’s`].filter(Boolean);
  return say.length ? <Text style={font.small}>In results: {say.join(', ')}.</Text> : null;
}

function Print({ side, name, id }: { side: PrintSide; name: string; id: string }) {
  return (
    <View style={styles.print}>
      <View style={{ width: '100%', maxWidth: 250, aspectRatio: PRINT_RATIO, alignSelf: 'center' }}>
        <Fingerprint id={id} layer={layerOf(side as unknown as ReadyPrint)} piece={side.archetype.piece} marks={false} />
      </View>
      <Text style={[font.tiny, { color: colors.gold, letterSpacing: 1.4 }]}>{name.toUpperCase()}</Text>
      <Text style={[font.title, { color: colors.sidebarText, textAlign: 'center' }]}>{side.archetype.name}</Text>
      <Text style={[font.small, { color: colors.sidebarMuted }]}>{side.games} games</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: space(3), padding: space(4), borderRadius: radius.lg, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.card },
  prints: { flexDirection: 'row', backgroundColor: '#06291B', borderRadius: 20, padding: space(4), gap: space(4) },
  print: { flex: 1, minWidth: 0, alignItems: 'center', gap: space(1) },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: space(3) },
  cell: { flexGrow: 1, gap: space(2), padding: space(4), borderRadius: radius.lg, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.card },
  meet: { flexDirection: 'row', flexWrap: 'wrap', gap: space(2), paddingVertical: space(2.5), borderTopWidth: 1, borderTopColor: colors.line },
});
