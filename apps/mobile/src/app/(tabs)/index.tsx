import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { router, type Href } from 'expo-router';
import { useEffect, useState } from 'react';
import { Platform as RNPlatform, Pressable, StyleSheet, Text, TextInput, useWindowDimensions, View } from 'react-native';

import { LineChart } from '@/components/LineChart';
import { PositionProfile, profileRows, SignalRow } from '@/components/Signals';
import { rangeLabel } from '@/components/TopBar';
import { Button, Card, Chip, ErrorBox, Icon, Note, Screen, Segmented, Tag, fmtDelta, type IconName } from '@/components/ui';
import { api, handleFor, platformOf, PLATFORM_LABEL, type OpeningRow, type Platform, type Player, type ResultStats, type TimelinePoint } from '@/lib/api';
import { explainResult, hovered } from '@/lib/format';
import { topSignals } from '@/lib/insights';
import { usePlayer } from '@/lib/player';
import { colors, font, radius, space, WIDE } from '@/lib/theme';

const SPEEDS = ['bullet', 'blitz', 'rapid', 'classical'];
const MAX_OPTIONS = [
  { label: '200', value: '200' },
  { label: '500', value: '500' },
  { label: '1,000', value: '1000' },
];
const PLATFORM_OPTIONS = [
  { label: 'Lichess', value: 'lichess' as Platform },
  { label: 'Chess.com', value: 'chesscom' as Platform },
  { label: 'Paste PGN', value: 'pgn' as Platform },
];
const cap = (s: string) => s[0].toUpperCase() + s.slice(1);

export default function Home() {
  const { username: handle } = usePlayer();
  const qc = useQueryClient();
  const player = useQuery({
    queryKey: ['player', handle],
    queryFn: () => api.player(handle!),
    enabled: !!handle,
    retry: false,
    refetchInterval: (q) => (q.state.data?.import_status === 'running' || q.state.data?.analysis_status === 'running' ? 1500 : false),
  });
  // When an import or engine analysis finishes, refresh everything derived from the games.
  const status = `${player.data?.import_status}/${player.data?.analysis_status}`;
  useEffect(() => {
    if (status.includes('done')) qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== 'player' });
  }, [status, qc]);

  const p = player.data;
  if (!handle || !p || p.games_stored === 0) {
    return <Onboarding player={p} missing={!!handle && !!player.error} />;
  }
  return <Dashboard player={p} />;
}

/* ------------------------------------------------------------------ onboarding */

function Onboarding({ player, missing }: { player: Player | undefined; missing: boolean }) {
  const { username: handle, setUsername: setHandle } = usePlayer();
  const qc = useQueryClient();
  const [platform, setPlatform] = useState<Platform>(handle ? platformOf(handle) : 'lichess');
  const [draft, setDraft] = useState(handle ? handle.replace(/^(chesscom|pgn):/, '') : '');
  const [pgn, setPgn] = useState('');
  const [speeds, setSpeeds] = useState<string[]>(['blitz', 'rapid']);
  const [max, setMax] = useState('500');
  const { width } = useWindowDimensions();

  const onPlayer = (pl: Player) => {
    setHandle(pl.handle);
    qc.setQueryData(['player', pl.handle], pl);
  };
  const start = useMutation({ mutationFn: (h: string) => api.startImport(h, { max_games: Number(max), perf_types: speeds }), onSuccess: onPlayer });
  const upload = useMutation({
    mutationFn: () => api.uploadPgn(handleFor('pgn', draft), pgn),
    onSuccess: (r) => {
      onPlayer(r.player);
      qc.invalidateQueries();
    },
  });
  const demo = useMutation({
    mutationFn: api.loadDemo,
    onSuccess: (pl) => {
      setHandle(pl.handle);
      qc.invalidateQueries();
    },
  });
  const submit = () => {
    if (!draft.trim()) return;
    if (platform === 'pgn') upload.mutate();
    else start.mutate(handleFor(platform, draft.trim()));
  };
  const running = player?.import_status === 'running';
  const label = platform === 'chesscom' ? 'Chess.com username' : platform === 'pgn' ? 'Your name as written in the PGN' : 'Lichess username';

  return (
    <Screen title="Your decisions," highlight="in context." subtitle="See how you really play, compared with players at your rating, with an AI coach that cites your own games.">
      <View style={[styles.row, width < WIDE && { flexDirection: 'column' }]}>
        <Card style={{ flex: 1.3 }} title="Analyze a player" subtitle="Any public Lichess or Chess.com username, yours or an opponent's. No account needed.">
          <Segmented options={PLATFORM_OPTIONS} value={platform} onChange={setPlatform} />
          <View style={styles.inputRow}>
            <TextInput
              value={draft}
              onChangeText={setDraft}
              placeholder={label}
              placeholderTextColor={colors.faint}
              autoCapitalize="none"
              autoCorrect={false}
              onSubmitEditing={submit}
              style={styles.input}
              accessibilityLabel={label}
            />
            <Button
              title={running ? 'Importing…' : platform === 'pgn' ? 'Upload' : 'Analyze'}
              icon="arrow-right"
              onPress={submit}
              disabled={!draft.trim() || start.isPending || upload.isPending || running || (platform === 'pgn' && !pgn.trim())}
            />
          </View>
          {platform === 'pgn' ? (
            <TextInput
              value={pgn}
              onChangeText={setPgn}
              placeholder="Paste one or more games in PGN format"
              placeholderTextColor={colors.faint}
              multiline
              autoCapitalize="none"
              autoCorrect={false}
              style={[styles.input, styles.pgn]}
              accessibilityLabel="PGN text"
            />
          ) : (
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(6), marginTop: space(4) }}>
              <View style={{ gap: space(2) }}>
                <Text style={font.tiny}>Time controls</Text>
                <View style={styles.chips}>
                  {SPEEDS.map((s) => (
                    <Chip key={s} label={cap(s)} active={speeds.includes(s)} onPress={() => setSpeeds(speeds.includes(s) ? speeds.filter((x) => x !== s) : [...speeds, s])} />
                  ))}
                </View>
              </View>
              <View style={{ gap: space(2) }}>
                <Text style={font.tiny}>Most recent games</Text>
                <Segmented options={MAX_OPTIONS} value={max} onChange={setMax} />
              </View>
            </View>
          )}
          {running && player && (
            <View style={{ marginTop: space(4), gap: space(2) }}>
              <Text style={[font.body, { fontWeight: '600' }]}>Importing {player.display_name}'s games… {player.import_done} so far</Text>
              <Progress pct={Math.min(100, 8 + player.import_done / 10)} />
            </View>
          )}
          {missing && !running && <Text style={[font.small, { marginTop: space(3) }]}>No data for “{handle}” yet. Enter the username to import their games.</Text>}
          {player?.import_status === 'error' && <ErrorBox error={`Import failed: ${player.import_error ?? 'unknown error'}`} />}
          {(start.error || upload.error || demo.error) && <ErrorBox error={start.error || upload.error || demo.error} />}
          <View style={styles.demoRow}>
            <Text style={font.small}>No account handy?</Text>
            <Button title={demo.isPending ? 'Loading demo…' : 'Try demo data'} kind="secondary" onPress={() => demo.mutate()} disabled={demo.isPending} />
          </View>
        </Card>
        <View style={{ flex: 1, gap: space(3) }}>
          <Feature icon="trending-up" title="Results in context" body="Your score against what your ratings predict, by color, time control and opening." />
          <Feature icon="cpu" title="Compared with players like you" body="A model trained on 1.5 million Lichess positions shows where you slip up more, or less, than players at your rating." />
          <Feature icon="check-circle" title="Only findings that hold up" body="Each strength or weakness needs enough games, and is re-checked on your newest games." />
          <Feature icon="message-circle" title="A coach that cites your games" body="Ask “Do I play the Queen's Gambit well?” and get an answer from your own numbers." />
        </View>
      </View>
    </Screen>
  );
}

function Feature({ icon, title, body }: { icon: IconName; title: string; body: string }) {
  return (
    <View style={styles.feature}>
      <View style={styles.featureIcon}>
        <Icon name={icon} size={18} color={colors.accent} />
      </View>
      <View style={{ flex: 1, gap: 2 }}>
        <Text style={[font.body, { fontWeight: '700' }]}>{title}</Text>
        <Text style={font.small}>{body}</Text>
      </View>
    </View>
  );
}

function Progress({ pct }: { pct: number }) {
  return (
    <View style={styles.track}>
      <View style={[styles.fill, { width: `${Math.max(4, pct)}%` }]} />
    </View>
  );
}

/* ------------------------------------------------------------------ dashboard */

function Dashboard({ player }: { player: Player }) {
  const { days } = usePlayer();
  const { width } = useWindowDimensions();
  const narrow = width < WIDE + 200;
  const updated = player.last_synced_at ? `Updated ${new Date(player.last_synced_at).toLocaleDateString()}` : '';
  return (
    <Screen
      range
      title="Your decisions,"
      highlight="in context."
      subtitle={`${player.games_stored.toLocaleString()} games from ${PLATFORM_LABEL[platformOf(player.handle)]} · ${rangeLabel(days)}${updated ? ` · ${updated}` : ''}`}
    >
      <StatusBanner player={player} />
      <ResultsCard username={player.handle} />
      <View style={[styles.row, narrow && { flexDirection: 'column' }]}>
        <SignalsCard username={player.handle} />
        <ProfileCard username={player.handle} />
      </View>
      <View style={[styles.row, narrow && { flexDirection: 'column' }]}>
        <OpeningsCard username={player.handle} />
        <NextSteps username={player.handle} />
      </View>
      <Note>
        <Text style={{ fontWeight: '700', color: colors.ink }}>What this means: </Text>
        every result is compared with what your rating and your opponent's predict, separately for each color and time control.
        "Clear signal" means the difference is too large to be luck; "could be luck" means more games are needed.
      </Note>
    </Screen>
  );
}

function StatusBanner({ player }: { player: Player }) {
  const qc = useQueryClient();
  const run = useMutation({ mutationFn: () => api.analyze(player.handle), onSuccess: (p) => qc.setQueryData(['player', p.handle], p) });
  if (player.import_status === 'running') {
    return (
      <Card>
        <Text style={[font.body, { fontWeight: '600' }]}>Fetching new games… {player.import_done} so far</Text>
        <Progress pct={Math.min(100, 8 + player.import_done / 10)} />
      </Card>
    );
  }
  if (player.analysis_status === 'running') {
    const pct = player.analysis_total ? (100 * player.analysis_done) / player.analysis_total : 0;
    return (
      <Card>
        <Text style={[font.body, { fontWeight: '600' }]}>
          Stockfish is analyzing your games: {player.analysis_done} of {player.analysis_total}
        </Text>
        <Progress pct={pct} />
      </Card>
    );
  }
  if (!player.games_without_evals) return null;
  return (
    <View style={styles.banner}>
      <Icon name="cpu" color={colors.accent} />
      <Text style={[font.small, { flex: 1, color: colors.ink, minWidth: 200 }]}>
        {player.games_without_evals} of your games have no engine analysis yet, so they count for results but not for move quality.
        {player.engine_available ? '' : ' Install Stockfish on the server to analyze them (see the README).'}
      </Text>
      {player.engine_available && <Button title={run.isPending ? 'Starting…' : 'Analyze them'} kind="dark" icon="play" onPress={() => run.mutate()} disabled={run.isPending} />}
    </View>
  );
}

function verdict(s: ResultStats): string {
  const d = s.delta_pct ?? 0;
  if (s.confidence === 'insufficient') return 'Too few games to tell yet';
  if (s.confidence === 'significant') return d > 0 ? "You're beating your rating" : "You're scoring below your rating";
  if (Math.abs(d) < 2) return 'Right at your rating level';
  return d > 0 ? 'A small edge, but it could be luck' : 'Slightly below, but it could be luck';
}

function bucketLabel(p: TimelinePoint, i: number) {
  const d = new Date(`${p.start}T12:00:00`);
  const mon = d.toLocaleString('en-US', { month: 'short' });
  if (p.unit === 'week' || p.unit === 'day') return `${mon} ${d.getDate()}`;
  return i === 0 || d.getMonth() === 0 ? `${mon} '${p.start.slice(2, 4)}` : mon;
}

function ResultsCard({ username }: { username: string }) {
  const { days } = usePlayer();
  const { width } = useWindowDimensions();
  const [speed, setSpeed] = useState('all');
  const [how, setHow] = useState(false);
  const f = { days, speed: speed === 'all' ? undefined : [speed] };
  const base = useQuery({ queryKey: ['summary', username, days], queryFn: () => api.summary(username, { days }) });
  const sum = useQuery({ queryKey: ['summary', username, days, speed], queryFn: () => api.summary(username, f), enabled: speed !== 'all' });
  const tl = useQuery({ queryKey: ['timeline', username, days, speed], queryFn: () => api.timeline(username, f) });
  const s = speed === 'all' ? base.data : sum.data;
  if (base.error) return <ErrorBox error={base.error} onRetry={() => base.refetch()} />;
  if (!s) return <Card title="Results vs. rating baseline" subtitle="Loading…" />;
  const o = s.overall;
  const speeds = Object.keys(base.data?.by_speed ?? {});
  const points = tl.data ?? [];
  const sideBySide = width >= 1180;
  const d = o.delta_pct;
  return (
    <Card style={{ padding: 0 }}>
      <View style={[{ flexDirection: sideBySide ? 'row' : 'column' }]}>
        <View style={{ flex: 1.7, padding: space(5), gap: space(3) }}>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between', gap: space(3) }}>
            <View style={{ gap: 2, flex: 1, minWidth: 240 }}>
              <Text style={font.title}>Results vs. rating baseline</Text>
              <Text style={[font.body, { color: colors.muted }]}>
                You scored <Text style={{ fontWeight: '800', color: colors.ink }}>{o.score_pct ?? '—'}%</Text>. Players around your rating would score{' '}
                <Text style={{ fontWeight: '800', color: colors.ink }}>{o.expected_pct ?? '—'}%</Text>.
              </Text>
            </View>
            {speeds.length > 1 && (
              <Segmented options={[{ label: 'All', value: 'all' }, ...speeds.map((x) => ({ label: cap(x), value: x }))]} value={speed} onChange={setSpeed} />
            )}
          </View>
          <LineChart
            labels={points.map(bucketLabel)}
            series={[
              { name: `Your score (${o.score_pct ?? '—'}%)`, values: points.map((p) => p.rolling_score_pct), color: colors.accent, fill: true },
              { name: `Rating baseline (${o.expected_pct ?? '—'}%)`, values: points.map((p) => p.rolling_expected_pct), color: colors.neutral, dashed: true },
            ]}
          />
          <Text style={font.tiny}>Each point averages the three {points[0]?.unit ?? 'month'}s up to it, so stretches with few games don't swing the line.</Text>
        </View>
        <View style={[styles.verdict, sideBySide ? { borderLeftWidth: 1 } : { borderTopWidth: 1 }]}>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
            {(['white', 'black'] as const).map((c) => {
              const st = s.by_color[c];
              if (!st) return null;
              return (
                <View key={c} style={[styles.colorChip, c === 'black' && { backgroundColor: colors.infoSoft }]}>
                  <View style={[styles.dot, { backgroundColor: c === 'white' ? colors.warn : colors.info }]} />
                  <Text style={[font.small, { color: colors.ink, fontWeight: '600' }]}>
                    {cap(c)} {fmtDelta(st.delta_pct)} pts
                  </Text>
                  <Text style={font.tiny}>({st.games})</Text>
                </View>
              );
            })}
          </View>
          <Text style={[font.h2, { fontSize: 21, marginTop: space(2) }]}>{verdict(o)}</Text>
          <Text style={[font.body, { color: colors.ink }]}>
            {fmtDelta(d)} points{o.delta_ci95 ? `, 95% range ${fmtDelta(o.delta_ci95[0])} to ${fmtDelta(o.delta_ci95[1])}` : ''}
          </Text>
          <Text style={font.small}>{explainResult(o)}</Text>
          <Button title={how ? 'Hide the method' : 'How we measure this'} kind="link" onPress={() => setHow(!how)} />
          {how && (
            <Text style={font.small}>
              For every game, the Elo formula turns your rating and your opponent's into an expected score (a 100-point favourite is expected to
              score about 64%). We add those up and compare them with your actual results. The 95% range shows how much the difference could move
              by chance; when it doesn't include zero, it's a clear signal.
            </Text>
          )}
        </View>
      </View>
    </Card>
  );
}

function SignalsCard({ username }: { username: string }) {
  const profile = useQuery({ queryKey: ['profile', username], queryFn: () => api.profile(username) });
  const validation = useQuery({ queryKey: ['validation', username], queryFn: () => api.validation(username) });
  const signals = profile.data ? topSignals(profile.data.insights, validation.data, 4) : [];
  return (
    <Card
      style={{ flex: 1.25 }}
      title="Signals that held up"
      subtitle="Your clearest strengths and weaknesses, after accounting for opponent rating, color, phase and time control."
      right={<Button title="All findings" kind="link" onPress={() => router.navigate('/profile')} />}
    >
      {profile.isLoading && <Text style={font.small}>Analyzing positions…</Text>}
      {profile.data && !profile.data.analyzed_moves && (
        <Text style={font.small}>Findings about your moves need games with engine analysis. Analyze your games with Stockfish to see them.</Text>
      )}
      {profile.data && profile.data.analyzed_moves > 0 && signals.length === 0 && (
        <Text style={font.small}>No clear strengths or weaknesses yet. With more analyzed games, differences become easier to detect.</Text>
      )}
      <View style={{ gap: space(2.5) }}>
        {signals.map((s) => (
          <SignalRow key={s.key} s={s} />
        ))}
      </View>
    </Card>
  );
}

function ProfileCard({ username }: { username: string }) {
  const profile = useQuery({ queryKey: ['profile', username], queryFn: () => api.profile(username) });
  if (!profile.data || !profile.data.analyzed_moves) return null;
  const { rows, peers } = profileRows(profile.data);
  if (!rows.length) return null;
  return (
    <Card
      style={{ flex: 1 }}
      title={`Position profile (${rows.length} types)`}
      subtitle={
        peers
          ? 'How often you slip up compared with players at your rating, by type of position. Bars right of the line: fewer mistakes than them.'
          : 'Win chance you give away compared with your own average, by type of position. Right of the line: better than usual.'
      }
    >
      <PositionProfile rows={rows} />
    </Card>
  );
}

function OpeningsCard({ username }: { username: string }) {
  const { days } = usePlayer();
  const q = useQuery({
    queryKey: ['openings', username, 'family', days],
    queryFn: () => api.openings(username, { group_by: 'family', min_games: 5, days }),
  });
  const rows = q.data ?? [];
  const best = [...rows].filter((o) => (o.stats.delta_pct ?? 0) > 0).sort((a, b) => (b.stats.delta_pct ?? 0) - (a.stats.delta_pct ?? 0)).slice(0, 3);
  const worst = [...rows].filter((o) => (o.stats.delta_pct ?? 0) < 0).sort((a, b) => (a.stats.delta_pct ?? 0) - (b.stats.delta_pct ?? 0)).slice(0, 3);
  return (
    <Card style={{ flex: 1.25 }} title="Openings that stand out" right={<Button title="All openings" kind="link" onPress={() => router.navigate('/openings')} />}>
      {rows.length === 0 && <Text style={font.small}>Openings show up here once you have 5 or more games in them.</Text>}
      {best.length > 0 && <OpeningList title="Scoring above expectation" rows={best} />}
      {worst.length > 0 && <OpeningList title="Scoring below expectation" rows={worst} />}
    </Card>
  );
}

function OpeningList({ title, rows }: { title: string; rows: OpeningRow[] }) {
  return (
    <View style={{ marginBottom: space(3) }}>
      <Text style={[font.tiny, { marginBottom: space(1.5), textTransform: 'uppercase', letterSpacing: 0.6 }]}>{title}</Text>
      {rows.map((r) => {
        const d = r.stats.delta_pct ?? 0;
        return (
          <Pressable
            key={`${r.color}-${r.name}`}
            onPress={() => router.push({ pathname: '/games', params: { opening: r.name, color: r.color } })}
            style={(st) => [styles.openingRow, hovered(st) && { backgroundColor: colors.bg }]}
            accessibilityRole="button"
          >
            <View style={{ flex: 1, minWidth: 0 }}>
              <Text style={[font.body, { fontWeight: '600' }]} numberOfLines={1}>
                {r.name} <Text style={font.small}>as {r.color}</Text>
              </Text>
              <Text style={font.tiny}>
                {r.stats.score_pct}% vs {r.stats.expected_pct}% expected · {r.stats.games} games
              </Text>
            </View>
            {r.stats.confidence !== 'significant' && <Tag label="could be luck" />}
            <Text style={{ width: 64, textAlign: 'right', fontWeight: '800', color: d > 0 ? colors.good : colors.bad, fontVariant: ['tabular-nums'] }}>
              {fmtDelta(d)}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}

function NextSteps({ username }: { username: string }) {
  const study = useQuery({ queryKey: ['study', username], queryFn: () => api.study(username) });
  const dp = study.data?.drill_progress;
  const tiles: { icon: IconName; title: string; body: string; to: Href }[] = [
    {
      icon: 'target',
      title: dp?.due ? `${dp.due} drills due today` : 'Practice your costliest moves',
      body: dp?.practiced ? `${dp.practiced} practiced · ${dp.mastered} mastered` : 'Positions from your own games, with the better move to find.',
      to: '/study',
    },
    { icon: 'cpu', title: 'Meet your Chess twin', body: 'A neural network trained on your moves: play it, and see your style in words.', to: '/twin' },
    { icon: 'git-branch', title: 'Repertoire check', body: 'Did your recent games stick to your usual lines?', to: '/repertoire' },
    { icon: 'crosshair', title: 'Prepare for an opponent', body: "Their openings against you and their weak spots.", to: '/prep' },
    { icon: 'message-circle', title: 'Ask the coach', body: '“What should I work on?” answered from your own games.', to: '/coach' },
  ];
  return (
    <Card style={{ flex: 1 }} title="Keep improving">
      <View style={{ gap: space(2) }}>
        {tiles.map((t) => (
          <Pressable key={t.title} onPress={() => router.navigate(t.to)} accessibilityRole="link" style={(st) => [styles.tile, hovered(st) && { borderColor: colors.faint }]}>
            <View style={styles.featureIcon}>
              <Icon name={t.icon} size={18} color={colors.accent} />
            </View>
            <View style={{ flex: 1, gap: 2 }}>
              <Text style={[font.body, { fontWeight: '700' }]}>{t.title}</Text>
              <Text style={font.small}>{t.body}</Text>
            </View>
            <Icon name="chevron-right" color={colors.faint} />
          </Pressable>
        ))}
      </View>
    </Card>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', gap: space(4), alignItems: 'flex-start' },
  inputRow: { flexDirection: 'row', gap: space(2), marginTop: space(4), alignItems: 'center' },
  input: {
    flex: 1,
    minWidth: 0,
    borderWidth: 1,
    borderColor: colors.line,
    borderRadius: radius.md,
    paddingHorizontal: space(3.5),
    paddingVertical: space(3),
    fontSize: 16,
    color: colors.ink,
    backgroundColor: colors.bg,
  },
  pgn: { flex: 0, minHeight: 140, marginTop: space(3), textAlignVertical: 'top', fontFamily: RNPlatform.select({ ios: 'Menlo', default: 'monospace' }), fontSize: 13 },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: space(2) },
  demoRow: { flexDirection: 'row', alignItems: 'center', gap: space(3), marginTop: space(5), flexWrap: 'wrap' },
  feature: { flexDirection: 'row', gap: space(3), padding: space(4), borderRadius: radius.lg, backgroundColor: colors.card, borderWidth: 1, borderColor: colors.line },
  featureIcon: { width: 38, height: 38, borderRadius: 10, backgroundColor: colors.accentSoft, alignItems: 'center', justifyContent: 'center' },
  track: { height: 8, backgroundColor: colors.neutralSoft, borderRadius: 4, marginTop: space(2), overflow: 'hidden' },
  fill: { height: 8, backgroundColor: colors.accent, borderRadius: 4 },
  banner: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    gap: space(3),
    padding: space(4),
    borderRadius: radius.lg,
    backgroundColor: colors.limeSoft,
    borderWidth: 1,
    borderColor: '#E3F0B4',
  },
  verdict: { flex: 1, padding: space(5), gap: space(2), borderColor: colors.line, minWidth: 280 },
  colorChip: { flexDirection: 'row', alignItems: 'center', gap: space(1.5), paddingHorizontal: space(3), paddingVertical: space(1.5), borderRadius: radius.sm, backgroundColor: colors.warnSoft },
  dot: { width: 8, height: 8, borderRadius: 4 },
  openingRow: { flexDirection: 'row', alignItems: 'center', gap: space(2), paddingVertical: space(2), paddingHorizontal: space(1), borderTopWidth: 1, borderTopColor: colors.line, borderRadius: 6 },
  tile: { flexDirection: 'row', alignItems: 'center', gap: space(3), padding: space(3), borderRadius: radius.md, borderWidth: 1, borderColor: colors.line },
});
