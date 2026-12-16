import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import { Bracket } from '@/components/Bracket';
import { GameViewer, GameWall, type WallGame } from '@/components/GameWall';
import { NeedsPlayer } from '@/components/NeedsPlayer';
import { Button, Card, Chip, Empty, ErrorBox, Loading, Screen, Segmented, Tag } from '@/components/ui';
import { api, PLATFORM_LABEL, platformOf } from '@/lib/api';
import { extras, type ArenaEvent } from '@/lib/api-extras';
import { hovered } from '@/lib/format';
import { usePlayer } from '@/lib/player';
import { colors, font, radius, space } from '@/lib/theme';

const OPENINGS: { label: string; moves: string }[] = [
  { label: 'Their own openings', moves: '' },
  { label: 'Sicilian', moves: 'e4 c5' },
  { label: 'French', moves: 'e4 e6 d4 d5' },
  { label: 'Queen’s Gambit', moves: 'd4 d5 c4' },
  { label: 'King’s Indian', moves: 'd4 Nf6 c4 g6 Nc3 Bg7 e4 d6' },
];

export default function ArenaScreen() {
  const { username } = usePlayer();
  const { id } = useLocalSearchParams<{ id?: string }>();
  if (!username) return <NeedsPlayer />;
  return id ? <Event key={id} username={username} id={Number(id)} /> : <Lobby username={username} />;
}

const openEvent = (id: number) => router.push({ pathname: '/arena', params: { id: String(id) } });

function Lobby({ username }: { username: string }) {
  const qc = useQueryClient();
  const twins = useQuery({ queryKey: ['twins'], queryFn: api.twins });
  const events = useQuery({
    queryKey: ['arena', username],
    queryFn: () => extras.arena(username),
    refetchInterval: (q) => (q.state.data?.some((e) => e.status === 'running') ? 4000 : false),
  });
  const [chosen, setChosen] = useState<string[]>([username.toLowerCase()]);
  const [rounds, setRounds] = useState('1');
  const [format, setFormat] = useState<ArenaEvent['format']>('round_robin');
  const [opening, setOpening] = useState(OPENINGS[0]);
  const [name, setName] = useState('');
  const start = useMutation({
    mutationFn: () => extras.startEvent(username, { name, format, handles: chosen, rounds: Number(rounds), opening: opening.moves ? opening.moves.split(' ') : [] }),
    onSuccess: (e) => {
      void qc.invalidateQueries({ queryKey: ['arena', username] });
      openEvent(e.id);
    },
  });
  const matches = format === 'knockout' ? chosen.length - 1 : (chosen.length * (chosen.length - 1)) / 2;
  const games = matches * Number(rounds);
  const toggle = (h: string) => setChosen(chosen.includes(h) ? chosen.filter((x) => x !== h) : chosen.length < 8 ? [...chosen, h] : chosen);
  return (
    <Screen title="Twin" highlight="arena." subtitle="Put twins on the same board: challenge a friend’s twin, or run a small tournament for your club.">
      <Card title="New event" icon="award">
        <View style={{ gap: space(4) }}>
          <View style={{ gap: space(2) }}>
            <Text style={[font.small, { fontWeight: '600', color: colors.ink }]}>Who plays? Two for a match, up to eight for a tournament.</Text>
            {twins.isLoading && <Loading />}
            <View style={styles.wrap}>
              {twins.data?.map((t) => <Chip key={t.handle} label={`${t.name}${twins.data!.filter((x) => x.name === t.name).length > 1 ? ` on ${PLATFORM_LABEL[platformOf(t.handle)]}` : ''} (${t.rating})`} active={chosen.includes(t.handle.toLowerCase())} onPress={() => toggle(t.handle.toLowerCase())} />)}
            </View>
            {twins.data && twins.data.length < 2 && <Text style={font.small}>You need at least two trained twins. Import a friend by username, then train their twin on My Twin.</Text>}
            <View style={{ flexDirection: 'row' }}>
              <Button title="Import another player" kind="link" onPress={() => router.push('/prep')} />
            </View>
          </View>
          {chosen.length > 2 && (
            <View style={{ gap: space(2) }}>
              <Text style={[font.small, { fontWeight: '600', color: colors.ink }]}>Format</Text>
              <Segmented
                options={[
                  { value: 'round_robin' as const, label: 'Everyone plays everyone' },
                  { value: 'knockout' as const, label: 'Knockout bracket' },
                ]}
                value={format}
                onChange={setFormat}
              />
              {format === 'knockout' && <Text style={font.small}>The highest rated start at opposite ends of the bracket. A level match goes on for up to two games. If it is still level, Black goes through.</Text>}
            </View>
          )}
          <View style={{ gap: space(2) }}>
            <Text style={[font.small, { fontWeight: '600', color: colors.ink }]}>Opening for every game</Text>
            <View style={styles.wrap}>
              {OPENINGS.map((o) => (
                <Chip key={o.label} label={o.label} active={o.label === opening.label} onPress={() => setOpening(o)} />
              ))}
            </View>
          </View>
          <View style={{ gap: space(2) }}>
            <Text style={[font.small, { fontWeight: '600', color: colors.ink }]}>Games per match</Text>
            <Segmented options={['1', '2', '3'].map((v) => ({ value: v, label: v }))} value={rounds} onChange={setRounds} />
          </View>
          <TextInput value={name} onChangeText={setName} maxLength={80} placeholder="Name (optional), like “Michigan Chess Club”" placeholderTextColor={colors.faint} style={styles.input} accessibilityLabel="Event name" />
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: space(3) }}>
            <Button title={start.isPending ? 'Starting…' : 'Start'} icon="play" onPress={() => start.mutate()} disabled={chosen.length < 2 || start.isPending} />
            {chosen.length >= 2 && (
              <Text style={font.small}>
                {format === 'knockout' && chosen.length > 2 ? 'About ' : ''}{games} {games === 1 ? 'game' : 'games'}, played one after another. A game usually takes under a minute.
              </Text>
            )}
          </View>
          {start.error && <ErrorBox error={start.error} />}
        </View>
      </Card>
      {events.error && <ErrorBox error={events.error} onRetry={() => events.refetch()} />}
      {events.data?.length === 0 && <Empty title="No events yet" body="Results and games stay here once you start one." icon="award" />}
      {events.data?.map((e) => (
        <Pressable key={e.id} onPress={() => openEvent(e.id)} accessibilityRole="link" style={(s) => [styles.row, hovered(s) && { borderColor: colors.lineStrong }]}>
          <View style={{ flex: 1, gap: 2 }}>
            <Text style={[font.body, { fontWeight: '600' }]}>{e.name}</Text>
            <Text style={font.small}>
              {e.standings.length} players · {progress(e)}
              {e.status === 'done' ? ` · ${winner(e)}` : ''}
            </Text>
          </View>
          <Status e={e} />
        </Pressable>
      ))}
    </Screen>
  );
}

const progress = (e: ArenaEvent) => (e.total === null ? `${e.played} ${e.played === 1 ? 'game' : 'games'} played` : `${e.played} of ${e.total} games`);

function winner(e: ArenaEvent) {
  if (e.champion) return `${e.champion} won`;
  const [a, b] = e.standings;
  return a.points === b.points ? `${a.name} and ${b.name} tied` : `${a.name} won`;
}

function Status({ e }: { e: ArenaEvent }) {
  return <Tag label={e.status === 'running' ? 'Playing' : e.status === 'done' ? 'Finished' : 'Stopped'} tone={e.status === 'running' ? 'info' : e.status === 'done' ? 'good' : 'warn'} />;
}

function Event({ username, id }: { username: string; id: number }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['arena', username, id], queryFn: () => extras.event(username, id), refetchInterval: (x) => (x.state.data?.status === 'running' ? 1500 : false) });
  const [open, setOpen] = useState<string | null>(null);
  const [armed, arm] = useState(false);
  const del = useMutation({
    mutationFn: () => extras.deleteEvent(username, id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['arena', username], exact: true });
      router.navigate('/arena');
    },
  });
  const e = q.data;
  const label = (k: number) => {
    const r = e!.rounds!.find((x) => x.matches.some((m) => m.games.includes(k)));
    return r ? `${r.name} · ` : '';
  };
  const games: WallGame[] = !e ? [] : [
    ...(e.live ? [{ key: 'live', white: e.live.white, black: e.live.black, result: null, note: `${e.rounds![e.live.round].name} · move ${Math.ceil(e.live.moves.length / 2)}`, moves: e.live.moves, evals: e.live.evals }] : []),
    ...e.games!.map((g, i) => ({ key: String(i), white: g.white, black: g.black, result: g.result, note: `${label(i)}${g.why}`, moves: g.moves, evals: g.evals, pgn: g.pgn })).reverse(),
  ];
  // The live game turns into a finished one: keep following whatever is on the board now.
  const shown = games.find((g) => g.key === open) ?? (open === 'live' ? games[0] : undefined);
  const leaders = e ? [...e.standings] : [];
  return (
    <Screen back title={e?.name ?? 'Event'} subtitle="Simulated games: they show how these players choose moves, not who would win.">
      {q.error && <ErrorBox error={q.error} />}
      {q.isLoading && <Loading />}
      {e && (
        <Card title={e.format === 'knockout' ? 'Bracket' : 'Pairings'} right={<Status e={e} />} subtitle={`${progress(e)}. Tap a match to see it on the board.`}>
          <Bracket e={e} onOpen={(k) => setOpen(String(k))} />
          {e.error && <Text style={[font.small, { color: colors.bad }]}>{e.error}</Text>}
        </Card>
      )}
      {shown && <GameViewer key={shown.key} g={shown} loadEvals={shown.key === 'live' ? undefined : () => extras.eventEvals(username, id, Number(shown.key))} />}
      {e && games.length === 0 && e.status === 'running' && <Loading label="Setting up the first game…" />}
      {games.length > 0 && (
        <Card title="All games" icon="grid" subtitle="Step through any board with its arrows or graph. Tap a board to open it large, with the best moves.">
          <GameWall games={games} open={shown?.key} onOpen={setOpen} loadEvals={(k) => extras.eventEvals(username, id, Number(k))} />
        </Card>
      )}
      {e && e.format !== 'knockout' && (
        <Card title="Standings">
          {leaders.map((s, i) => (
            <View key={s.handle} style={styles.standing}>
              <Text style={[font.body, { width: 22, color: colors.muted }]}>{i + 1}</Text>
              <Text style={[font.body, { flex: 1, fontWeight: i === 0 && e.status === 'done' ? '700' : '400' }]}>
                {s.name} <Text style={font.tiny}>{s.rating}</Text>
              </Text>
              <Text style={font.small}>
                {s.wins}W {s.draws}D {s.losses}L
              </Text>
              <Text style={[font.body, { width: 44, textAlign: 'right', fontWeight: '700', fontVariant: ['tabular-nums'] }]}>{s.points}</Text>
            </View>
          ))}
        </Card>
      )}
      {e && (
        <View style={{ flexDirection: 'row' }}>
          <Button title={armed ? 'Yes, delete it' : e.status === 'running' ? 'Stop and delete' : 'Delete event'} kind="secondary" icon="trash-2" onPress={() => (armed ? del.mutate() : arm(true))} disabled={del.isPending} />
        </View>
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space(2) },
  input: { ...font.body, borderWidth: 1, borderColor: colors.line, borderRadius: radius.md, padding: space(3), backgroundColor: colors.bg },
  row: { flexDirection: 'row', alignItems: 'center', gap: space(3), padding: space(4), borderRadius: radius.lg, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.card },
  standing: { flexDirection: 'row', alignItems: 'center', gap: space(3), paddingVertical: space(2.5), paddingHorizontal: space(2), borderTopWidth: 1, borderTopColor: colors.line },
});
