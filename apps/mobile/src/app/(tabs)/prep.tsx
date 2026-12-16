import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { router, useLocalSearchParams } from 'expo-router';
import { StyleSheet, Text, TextInput, useWindowDimensions, View } from 'react-native';

import { Board } from '@/components/Board';
import { NeedsPlayer } from '@/components/NeedsPlayer';
import { Button, Card, ConfidenceBadge, ErrorBox, Loading, Screen, Segmented, fmtDelta, usePhone } from '@/components/ui';
import { api, ApiError, handleFor, type Color, type Platform, type PrepColor } from '@/lib/api';
import { usePlayer } from '@/lib/player';
import { colors, font, radius, space, sans } from '@/lib/theme';

const PLATFORMS = [
  { label: 'Lichess', value: 'lichess' as Platform },
  { label: 'Chess.com', value: 'chesscom' as Platform },
];

export default function Prepare() {
  const { username } = usePlayer();
  const qc = useQueryClient();
  const [platform, setPlatform] = useState<Platform>('lichess');
  const { vs } = useLocalSearchParams<{ vs?: string }>();
  const [name, setName] = useState('');
  const [opponent, setOpponent] = useState<string | null>(null);
  const [color, setColor] = useState<Color>('white');

  // Import the opponent if needed, then poll until their games are in.
  const opp = useQuery({
    queryKey: ['player', opponent],
    queryFn: () => api.player(opponent!),
    enabled: !!opponent,
    retry: false,
    refetchInterval: (q) => (q.state.data?.import_status === 'running' ? 1500 : false),
  });
  const start = useMutation({
    mutationFn: (h: string) => api.startImport(h, { max_games: 500 }),
    onSuccess: (p) => qc.setQueryData(['player', p.handle], p),
  });
  const ready = !!opp.data && opp.data.import_status !== 'running' && opp.data.games_stored > 0;
  const prep = useQuery({
    queryKey: ['prep', username, opponent, opp.data?.games_stored],
    queryFn: () => api.prep(username!, opponent!),
    enabled: !!username && !!opponent && ready,
  });

  const load = async (h: string) => {
    setOpponent(h.toLowerCase());
    try {
      await api.player(h);
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) start.mutate(h);
    }
  };
  // Opened from a tournament folder: that opponent right away.
  useEffect(() => {
    if (vs) void load(vs);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [vs]);

  if (!username) return <NeedsPlayer />;

  const go = () => {
    if (name.trim()) void load(handleFor(platform, name));
  };

  const view: PrepColor | undefined = prep.data ? (color === 'white' ? prep.data.as_white : prep.data.as_black) : undefined;

  return (
    <Screen title="Opponent" highlight="prep." subtitle="What they play against you, where your lines meet theirs, and the positions they handle worst.">
      <Card>
        <Text style={font.h2}>Who are you playing?</Text>
        <Text style={[font.small, { marginTop: space(1), marginBottom: space(3) }]}>
          Their public games are imported (the latest 500) and compared with yours.
        </Text>
        <Segmented options={PLATFORMS} value={platform} onChange={setPlatform} />
        <View style={styles.row}>
          <TextInput
            value={name}
            onChangeText={setName}
            onSubmitEditing={go}
            placeholder="Opponent's username"
            placeholderTextColor={colors.faint}
            autoCapitalize="none"
            autoCorrect={false}
            style={styles.input}
            accessibilityLabel="Opponent's username"
          />
          <Button title="Prepare" onPress={go} disabled={!name.trim() || start.isPending} />
        </View>
      </Card>

      {start.error && <ErrorBox error={start.error} />}
      {opp.data?.import_status === 'running' && <Loading label={`Importing ${opp.data.display_name}'s games… ${opp.data.import_done} so far`} />}
      {opp.data?.import_status === 'error' && <ErrorBox error={`Import failed: ${opp.data.import_error}`} />}
      {prep.isLoading && ready && <Loading label="Comparing repertoires…" />}
      {prep.error && <ErrorBox error={prep.error} />}

      {prep.data && view && (
        <>
          <Segmented
            options={[
              { label: `You have White`, value: 'white' },
              { label: `You have Black`, value: 'black' },
            ]}
            value={color}
            onChange={setColor}
          />
          <ForecastCard username={username} opponent={opponent!} name={prep.data.opponent} color={color} />
          <LineCard view={view} opponent={prep.data.opponent} />
          <OpeningsCard view={view} opponent={prep.data.opponent} />
          {(prep.data.their_weaknesses.length > 0 || prep.data.their_strengths.length > 0) && (
            <Card>
              <Text style={font.h2}>{prep.data.opponent}'s play by kind of position</Text>
              {prep.data.their_weaknesses.map((w) => (
                <Text key={w.key} style={[font.small, { marginTop: space(2) }]}>
                  <Text style={{ color: colors.bad, fontWeight: '700' }}>Steer toward: {w.label}. </Text>
                  {w.claim}
                </Text>
              ))}
              {prep.data.their_strengths.map((w) => (
                <Text key={w.key} style={[font.small, { marginTop: space(2) }]}>
                  <Text style={{ color: colors.good, fontWeight: '700' }}>Avoid if you can: {w.label}. </Text>
                  {w.claim}
                </Text>
              ))}
            </Card>
          )}
        </>
      )}
    </Screen>
  );
}

function LineCard({ view, opponent }: { view: PrepColor; opponent: string }) {
  const { width } = useWindowDimensions();
  const line = view.expected_line;
  return (
    <Card>
      <Text style={font.h2}>Expected line</Text>
      <Text style={[font.small, { marginTop: space(1) }]}>
        Your most common moves, and {opponent}'s most common replies, until one of you runs out of games.
      </Text>
      <View style={[styles.lineWrap, width >= 900 && { flexDirection: 'row' }]}>
        <Board fen={line.final_fen} size={Math.min(320, width - 66)} orientation={view.my_color} lastMove={line.steps.at(-1)?.uci} />
        <View style={[{ gap: space(1.5) }, width >= 900 && { flex: 1, minWidth: 260 }]}>
          <Text style={font.mono}>{line.moves || '(no shared moves yet)'}</Text>
          {line.steps.map((s) => (
            <View key={s.ply} style={styles.step}>
              <Text style={[font.small, { width: 64, fontWeight: '700', color: s.who === 'you' ? colors.accent : colors.ink }]}>
                {Math.ceil(s.ply / 2)}
                {s.ply % 2 ? '.' : '...'} {s.san}
              </Text>
              <Text style={[font.small, { flex: 1 }]}>
                {s.who === 'you' ? 'you' : opponent}: {s.share_pct}% of {s.games} games
                {s.alternatives.length ? ` · else ${s.alternatives.map((a) => `${a.san} ${a.share_pct}%`).join(', ')}` : ''}
                {s.note ? `\n${s.note}` : ''}
              </Text>
            </View>
          ))}
          <Text style={[font.small, { color: colors.muted, marginTop: space(1) }]}>{line.stop_reason}</Text>
        </View>
      </View>
    </Card>
  );
}

function OpeningsCard({ view, opponent }: { view: PrepColor; opponent: string }) {
  const phone = usePhone();
  if (!view.their_openings.length) {
    return (
      <Card>
        <Text style={font.small}>
          {opponent} has no games as {view.my_color === 'white' ? 'Black' : 'White'} in the imported set.
        </Text>
      </Card>
    );
  }
  return (
    <Card>
      <Text style={font.h2}>
        What {opponent} plays as {view.my_color === 'white' ? 'Black' : 'White'} ({view.their_games} games)
      </Text>
      {view.their_openings.map((o) => (
        <View key={o.name} style={styles.openRow}>
          <View style={phone ? { width: '100%' } : { flex: 1, minWidth: 180 }}>
            <Text style={[font.body, { fontWeight: '600' }]}>{o.name}</Text>
            <Text style={font.tiny}>
              {o.their_share_pct}% of their games · they score {fmtDelta(o.their_stats.delta_pct)} vs expectation
            </Text>
          </View>
          <View style={phone ? styles.youPhone : { width: 200, alignItems: 'flex-end', gap: 2 }}>
            {o.your_stats ? (
              <>
                <Text style={font.small}>
                  You: {o.your_stats.games} games, {fmtDelta(o.your_stats.delta_pct)}
                </Text>
                <ConfidenceBadge confidence={o.your_stats.confidence} />
              </>
            ) : (
              <Text style={[font.small, { color: colors.warn, fontWeight: '600' }]}>You haven't faced this yet</Text>
            )}
          </View>
        </View>
      ))}
    </Card>
  );
}

const styles = StyleSheet.create({
  forecastRow: { flexDirection: 'row', flexWrap: 'wrap', gap: space(3), alignItems: 'center', padding: space(3), borderRadius: 12, borderWidth: 1, borderColor: colors.line },
  row: { flexDirection: 'row', gap: space(2), marginTop: space(3), alignItems: 'center' },
  input: {
    flex: 1,
    minWidth: 0,
    borderWidth: 1,
    borderColor: colors.line,
    borderRadius: radius.md,
    paddingHorizontal: space(3),
    paddingVertical: space(3),
    fontFamily: sans, fontSize: 16,
    color: colors.ink,
    backgroundColor: colors.bg,
  },
  youPhone: { width: '100%', flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: space(2) },
  lineWrap: { gap: space(4), marginTop: space(3) },
  step: { flexDirection: 'row', gap: space(2) },
  openRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    gap: space(2),
    paddingVertical: space(2),
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: colors.line,
    marginTop: space(1),
  },
});

/** Your Chess twin against theirs, simulated through the opening hundreds of times. */
function ForecastCard({ username, opponent, name, color }: { username: string; opponent: string; name: string; color: Color }) {
  const qc = useQueryClient();
  const twinState = useQuery({ queryKey: ['twin', username], queryFn: () => api.twin(username) });
  const oppState = useQuery({
    queryKey: ['twin', opponent],
    queryFn: () => api.twin(opponent),
    refetchInterval: (q) => (q.state.data?.status.state === 'running' ? 1500 : false),
  });
  const mineReady = !!twinState.data?.model;
  const theirsReady = !!oppState.data?.model;
  const f = useQuery({
    queryKey: ['forecast', username, opponent, twinState.data?.model?.trained_at, oppState.data?.model?.trained_at],
    queryFn: () => api.forecast(username, opponent),
    enabled: mineReady && theirsReady,
  });
  const trainThem = useMutation({
    mutationFn: () => api.trainTwin(opponent),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['twin', opponent] }),
  });
  if (twinState.data && !twinState.data.available) return null;
  const lines = f.data && f.data.ready ? (color === 'white' ? f.data.as_white : f.data.as_black) : [];
  return (
    <Card title="Opening battle forecast" icon="cpu" subtitle={`Your Chess twin played ${name}'s twin through the first 8 moves 240 times. These are the openings you're most likely to actually reach.`}>
      {!mineReady && (
        <View style={{ gap: space(2) }}>
          <Text style={font.small}>Train your own Chess twin first (on the Chess twin page).</Text>
          <Button title="Go to Chess twin" kind="secondary" icon="cpu" onPress={() => router.navigate('/twin')} />
        </View>
      )}
      {mineReady && !theirsReady && (
        <View style={{ gap: space(2) }}>
          <Text style={font.small}>
            {oppState.data?.status.state === 'running' ? `Training ${name}'s twin: ${oppState.data.status.step ?? '…'}` : `${name} needs a twin too: it learns from their games (about half a minute).`}
          </Text>
          {oppState.data?.status.state !== 'running' && (
            <Button title={`Train ${name}'s twin`} icon="cpu" onPress={() => trainThem.mutate()} disabled={trainThem.isPending} />
          )}
          {oppState.data?.status.state === 'error' && <ErrorBox error={oppState.data.status.error ?? 'Training failed'} />}
        </View>
      )}
      {f.isLoading && mineReady && theirsReady && <Loading label="Playing the twins against each other…" />}
      {theirsReady && (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2), alignItems: 'center', marginBottom: space(2) }}>
          <Button title={`Spar against ${name}'s twin`} icon="play-circle" onPress={() => router.navigate({ pathname: '/twin', params: { vs: opponent } })} />
          <Text style={[font.tiny, { flex: 1, minWidth: 200 }]}>A neural network trained on {name}'s games: it plays their openings and makes their kind of decisions.</Text>
        </View>
      )}
      {f.error && <ErrorBox error={f.error} />}
      {lines.length > 0 && (
        <View style={{ gap: space(2.5) }}>
          {lines.map((l) => (
            <View key={l.opening} style={styles.forecastRow}>
              <View style={{ width: 64, alignItems: 'center' }}>
                <Text style={{ fontFamily: sans, fontSize: 22, fontWeight: '800', color: colors.accent }}>{Math.round(l.pct)}%</Text>
                <Text style={font.tiny}>of games</Text>
              </View>
              <View style={{ flex: 1, gap: 3, minWidth: 160 }}>
                <Text style={[font.body, { fontWeight: '700' }]}>{l.opening}</Text>
                <Text style={font.mono}>{l.line}</Text>
                <Text style={font.tiny}>
                  {l.your_games
                    ? `Your record in the ${l.family} as ${color}: ${l.your_score_pct}% over ${l.your_games} games (${(l.your_delta_pct ?? 0) > 0 ? '+' : ''}${l.your_delta_pct} vs expected).`
                    : `You have no games in the ${l.family} as ${color} yet: worth preparing.`}
                </Text>
              </View>
            </View>
          ))}
        </View>
      )}
    </Card>
  );
}
