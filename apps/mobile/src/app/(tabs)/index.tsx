import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { router, type Href } from 'expo-router';
import { useEffect, useState } from 'react';
import { Platform as RNPlatform, Pressable, StyleSheet, Text, TextInput, useWindowDimensions, View } from 'react-native';
import Svg, { Circle, Path } from 'react-native-svg';

import { Board } from '@/components/Board';
import { LineChart } from '@/components/LineChart';
import { ListGroup, SignalLine } from '@/components/phone';
import { PositionProfile, profileRows, SignalRow } from '@/components/Signals';
import { rangeLabel } from '@/components/TopBar';
import { Button, Card, Chip, ErrorBox, Icon, Loading, Note, Screen, Segmented, Tag, fmtDelta, usePhone, type IconName } from '@/components/ui';
import { api, handleFor, platformOf, PLATFORM_LABEL, type OpeningRow, type Platform, type Player, type ResultStats, type TimelinePoint } from '@/lib/api';
import { explainResult, hovered } from '@/lib/format';
import { topSignals } from '@/lib/insights';
import { usePlayer } from '@/lib/player';
import { colors, font, PHONE, radius, shadow, space, WIDE } from '@/lib/theme';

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
  const phone = usePhone();
  // Don't flash the sign-up form at someone whose player is still loading.
  if (handle && player.isLoading) {
    return (
      <Screen range>
        <Loading />
      </Screen>
    );
  }
  if (!handle || !p || p.games_stored === 0) {
    return <Onboarding player={p} missing={!!handle && !!player.error} />;
  }
  return phone ? <PhoneHome player={p} /> : <Dashboard player={p} />;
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
  const [options, setOptions] = useState(false);
  const { width } = useWindowDimensions();
  const phone = usePhone();
  const known = useQuery({ queryKey: ['players'], queryFn: api.players, staleTime: 10_000 });
  const picks = (known.data ?? []).filter((pl) => pl.games_stored > 0 && pl.handle !== handle).slice(0, 3);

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
    <Screen
      title={phone ? undefined : 'Your decisions,'}
      highlight="in context."
      subtitle="See how you really play, compared with players at your rating, with an AI coach that cites your own games."
    >
      {phone && (
        <View style={styles.welcome}>
          <View style={styles.welcomeBody}>
            <Text style={styles.welcomeTitle} accessibilityRole="header">
              Your decisions, <Text style={{ color: colors.lime }}>in context.</Text>
            </Text>
            <Text style={[font.body, { color: colors.sidebarText }]}>See how you really play, compared with players at your rating.</Text>
          </View>
          <Rank />
        </View>
      )}
      <View style={[styles.row, width < WIDE && styles.stack]}>
        <Card
          style={width < WIDE ? undefined : { flex: 1.3 }}
          title={phone ? 'Whose games?' : 'Analyze a player'}
          subtitle="Any public Lichess or Chess.com username, yours or an opponent's."
        >
          <Segmented options={PLATFORM_OPTIONS} value={platform} onChange={setPlatform} />
          <View style={[styles.inputRow, phone && { flexDirection: 'column', alignItems: 'stretch' }]}>
            <TextInput
              value={draft}
              onChangeText={setDraft}
              placeholder={label}
              placeholderTextColor={colors.faint}
              autoCapitalize="none"
              autoCorrect={false}
              onSubmitEditing={submit}
              style={[styles.input, phone && styles.inputPhone]}
              accessibilityLabel={label}
            />
            <Button
              title={running ? 'Importing…' : platform === 'pgn' ? 'Upload' : 'Analyze'}
              icon="arrow-right"
              full={phone}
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
          ) : phone && !options ? (
            <Pressable onPress={() => setOptions(true)} accessibilityRole="button" accessibilityLabel="Change which games to import" style={styles.optionsRow}>
              <Text style={[font.small, { flex: 1 }]}>
                {speeds.length ? speeds.map(cap).join(', ') : 'All time controls'}, the latest {MAX_OPTIONS.find((m) => m.value === max)?.label} games
              </Text>
              <Text style={[font.small, { color: colors.accent, fontWeight: '700' }]}>Change</Text>
            </Pressable>
          ) : (
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(phone ? 4 : 6), marginTop: space(4) }}>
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
          {!phone && (
            <View style={styles.demoRow}>
              <Text style={font.small}>Just looking?</Text>
              <Button title={demo.isPending ? 'Loading demo…' : 'Try demo data'} kind="secondary" onPress={() => demo.mutate()} disabled={demo.isPending} />
            </View>
          )}
        </Card>
        {picks.length > 0 && width < WIDE && (
          <View style={{ gap: space(2) }}>
            <Text style={font.small}>Or pick up where you left off</Text>
            <View style={styles.chips}>
              {picks.map((pl) => (
                <Pressable
                  key={pl.handle}
                  onPress={() => setHandle(pl.handle)}
                  accessibilityRole="button"
                  accessibilityLabel={`Open ${pl.display_name}, ${PLATFORM_LABEL[platformOf(pl.handle)]}`}
                  style={({ pressed }) => [styles.pick, pressed && { opacity: 0.7 }]}
                >
                  <Icon name="user" size={15} color={colors.accent} />
                  <Text style={[font.small, { color: colors.ink, fontWeight: '600', flexShrink: 1 }]} numberOfLines={1}>
                    {pl.display_name}
                  </Text>
                </Pressable>
              ))}
            </View>
          </View>
        )}
        {phone && (
          <View style={styles.demoPhone}>
            <View style={{ flex: 1, minWidth: 0 }}>
              <Text style={[font.body, { fontWeight: '700' }]}>Just looking?</Text>
              <Text style={font.small}>Explore everything with sample games.</Text>
            </View>
            <Button title={demo.isPending ? 'Loading demo…' : 'Try demo data'} kind="secondary" onPress={() => demo.mutate()} disabled={demo.isPending} />
          </View>
        )}
        <View style={[{ gap: space(3) }, width >= WIDE && { flex: 1 }, phone && styles.featuresPhone]}>
          <Feature icon="trending-up" title="Results in context" body="Your score against what your ratings predict, by color, time control and opening." />
          <Feature icon="cpu" title="Compared with players like you" body="A model trained on 1.5 million Lichess positions shows where you slip up more, or less, than players at your rating." />
          <Feature icon="check-circle" title="Only findings that hold up" body="Each strength or weakness needs enough games, and is re-checked on your newest games." />
          <Feature icon="message-circle" title="A coach that cites your games" body="Ask “Do I play the Queen's Gambit well?” and get an answer from your own numbers." />
        </View>
      </View>
    </Screen>
  );
}

/** One rank of a chessboard. */
function Rank() {
  return (
    <View style={{ flexDirection: 'row' }} aria-hidden>
      {Array.from({ length: 8 }, (_, i) => (
        <View key={i} style={{ flex: 1, height: 14, backgroundColor: i % 2 ? colors.boardDark : colors.boardLight }} />
      ))}
    </View>
  );
}

function Feature({ icon, title, body }: { icon: IconName; title: string; body: string }) {
  const phone = usePhone();
  return (
    <View style={[styles.feature, phone && styles.featurePhone]}>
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
      <View style={[styles.row, narrow && styles.stack]}>
        <SignalsCard username={player.handle} />
        <ProfileCard username={player.handle} />
      </View>
      <View style={[styles.row, narrow && styles.stack]}>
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

/* ------------------------------------------------------------------ phone home */

/** Phones get one result, what to do next and what stands out; the rest is a tap away. */
function PhoneHome({ player }: { player: Player }) {
  const updated = player.last_synced_at ? `updated ${new Date(player.last_synced_at).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}` : null;
  const hour = new Date().getHours();
  const greeting = hour < 5 || hour >= 18 ? 'Good evening' : hour < 12 ? 'Good morning' : 'Good afternoon';
  const [chart, setChart] = useState(false);
  return (
    <Screen
      range
      title={`${greeting}.`}
      subtitle={[`${player.games_stored.toLocaleString()} games from ${PLATFORM_LABEL[platformOf(player.handle)]}`, updated].filter(Boolean).join(' · ')}
    >
      <StatusBanner player={player} />
      <KeyResult username={player.handle} chart={chart} onChart={() => setChart(!chart)} />
      {chart && <ResultsCard username={player.handle} />}
      <PhoneNext username={player.handle} />
      <PhoneSignals username={player.handle} />
      <OpeningsCard username={player.handle} />
      <Text style={[font.tiny, { paddingHorizontal: space(1) }]}>
        Every result is compared with what your rating and your opponent's predict, separately for each color and time control. "Clear signal"
        means the difference is too large to be luck; "could be luck" means more games are needed.
      </Text>
    </Screen>
  );
}

/** The score against the rating expectation: one number, its meaning and the trend. */
function KeyResult({ username, chart, onChart }: { username: string; chart: boolean; onChart: () => void }) {
  const { days } = usePlayer();
  const sum = useQuery({ queryKey: ['summary', username, days], queryFn: () => api.summary(username, { days }) });
  const tl = useQuery({ queryKey: ['timeline', username, days, 'all'], queryFn: () => api.timeline(username, { days, speed: undefined }) });
  if (sum.error) return <ErrorBox error={sum.error} onRetry={() => sum.refetch()} />;
  const o = sum.data?.overall;
  // The card keeps its height while the numbers load, so nothing below it jumps.
  if (!o) {
    return (
      <View style={[styles.result, { minHeight: 318, justifyContent: 'center' }]}>
        <Text style={[font.body, { color: colors.sidebarMuted, textAlign: 'center' }]}>Adding up your games…</Text>
      </View>
    );
  }
  const colorsLine = (['white', 'black'] as const)
    .map((c) => (sum.data?.by_color[c] ? `${cap(c)} ${fmtDelta(sum.data.by_color[c].delta_pct)}` : null))
    .filter(Boolean)
    .join(' · ');
  return (
    <View style={styles.result}>
      <Text style={styles.resultLabel}>Your score vs. your rating</Text>
      <View style={{ gap: 2 }}>
        <Text style={styles.resultNumber} accessibilityLabel={`${fmtDelta(o.delta_pct)} points versus expected`}>
          {fmtDelta(o.delta_pct)}
          <Text style={styles.resultUnit}> pts</Text>
        </Text>
        <Text style={styles.resultVerdict}>{verdict(o)}</Text>
      </View>
      <Text style={[font.small, { color: colors.sidebarText }]}>
        You scored {o.score_pct ?? '—'}% over {o.games.toLocaleString()} games; the ratings predict {o.expected_pct ?? '—'}%.
        {colorsLine ? ` By color: ${colorsLine}.` : ''}
      </Text>
      <Trend points={tl.data} />
      <Pressable
        onPress={onChart}
        accessibilityRole="button"
        accessibilityState={{ expanded: chart }}
        aria-expanded={chart}
        style={({ pressed }) => [styles.resultMore, pressed && { opacity: 0.7 }]}
      >
        <Text style={{ flex: 1, color: colors.lime, fontSize: 15, fontWeight: '700' }}>{chart ? 'Hide the details' : 'Chart, time controls and method'}</Text>
        <Icon name={chart ? 'chevron-up' : 'chevron-down'} color={colors.lime} />
      </Pressable>
    </View>
  );
}

/** Rolling score (solid) against the rating expectation (dashed). */
function Trend({ points }: { points: TimelinePoint[] | undefined }) {
  const [width, setWidth] = useState(0);
  const H = 64;
  const all = points ?? [];
  const vals = all.flatMap((p) => [p.rolling_score_pct, p.rolling_expected_pct]).filter((v): v is number => v != null);
  const lo = Math.min(...vals);
  const hi = Math.max(...vals);
  const x = (i: number) => 6 + (i / Math.max(1, all.length - 1)) * (width - 12);
  const y = (v: number) => 6 + (1 - (v - lo) / (hi - lo || 1)) * (H - 12);
  // Stretches without games break the line.
  const path = (key: 'rolling_score_pct' | 'rolling_expected_pct') =>
    all.map((p, i) => (p[key] == null ? '' : `${i && all[i - 1][key] != null ? 'L' : 'M'}${x(i).toFixed(1)},${y(p[key]).toFixed(1)}`)).join(' ');
  const gap = (p: TimelinePoint | undefined) =>
    p && p.rolling_score_pct != null && p.rolling_expected_pct != null ? p.rolling_score_pct - p.rolling_expected_pct : null;
  const last = all.length - 1;
  const draw = all.filter((p) => p.rolling_score_pct != null).length >= 2;
  // Each point covers three periods, so the point three back shares no games with the last one.
  const now = last >= 2 ? gap(all[last]) : null;
  const before = last >= 5 ? gap(all[last - 3]) : null;
  return (
    <View style={{ gap: space(1) }}>
      <View
        onLayout={(e) => setWidth(e.nativeEvent.layout.width)}
        style={{ height: H, justifyContent: 'center' }}
        accessibilityLabel={now == null ? undefined : `Trend: latest three ${all[0].unit}s ${fmtDelta(now)} points versus expected`}
      >
        {draw && width > 0 && (
          <Svg width={width} height={H}>
            <Path d={path('rolling_expected_pct')} stroke={colors.sidebarMuted} strokeWidth={1.5} strokeDasharray="4 4" fill="none" />
            <Path d={path('rolling_score_pct')} stroke={colors.lime} strokeWidth={2.5} strokeLinejoin="round" strokeLinecap="round" fill="none" />
            {all[last].rolling_score_pct != null && <Circle cx={x(last)} cy={y(all[last].rolling_score_pct)} r={4.5} fill={colors.lime} />}
          </Svg>
        )}
        {points && !draw && <Text style={{ color: colors.sidebarMuted, fontSize: 13.5 }}>Not enough games to draw a trend yet.</Text>}
      </View>
      <Text style={{ color: colors.sidebarMuted, fontSize: 12.5, lineHeight: 18, minHeight: 18 }}>
        {!draw
          ? ' '
          : now != null
            ? `Latest 3 ${all[0].unit}s: ${fmtDelta(now)}${before != null ? `, after ${fmtDelta(before)} in the 3 before` : ''}. Dashed: expected.`
            : 'Dashed: expected from the ratings.'}
      </Text>
    </View>
  );
}

function PhoneNext({ username }: { username: string }) {
  const study = useQuery({ queryKey: ['study', username], queryFn: () => api.study(username) });
  const sample = useQuery({ queryKey: ['drills', username, 'preview'], queryFn: () => api.drills(username, { limit: 1 }) });
  const dp = study.data?.drill_progress;
  const d = sample.data?.[0];
  return (
    <View style={{ gap: space(3) }}>
      <Text style={[font.h2, { paddingHorizontal: space(1) }]} accessibilityRole="header">
        What to do next
      </Text>
      <View style={{ flexDirection: 'row', gap: space(3) }}>
        <ActionTile icon="play" title="Play your twin" body="A timed game against a network that plays like you" fill={colors.lime} ink={colors.limeInk} onPress={() => router.navigate('/play')} />
        <ActionTile icon="message-circle" title="Ask the coach" body="Answers from your own games, with links" fill={colors.accentSoft} ink={colors.accent} onPress={() => router.navigate('/coach')} />
      </View>
      <Pressable
        onPress={() => router.navigate(d ? '/drill' : '/study')}
        accessibilityRole="link"
        accessibilityLabel={`Practice your mistakes${dp?.due ? `, ${dp.due} due today` : ''}`}
        style={({ pressed }) => [styles.practice, pressed && { opacity: 0.8 }]}
      >
        <View style={{ flex: 1, minWidth: 0, gap: space(1) }}>
          {!!dp?.due && <Tag label={`${dp.due} due today`} tone="lime" />}
          <Text style={[font.body, { fontWeight: '700' }]}>Practice your mistakes</Text>
          <Text style={font.small}>
            {d
              ? `${d.color === 'white' ? 'White' : 'Black'} to move, from your game against ${d.opponent}. Find something better than ${d.played_san}.`
              : 'Positions from your own games, with the better move to find.'}
          </Text>
          {!!dp?.practiced && (
            <Text style={font.tiny}>
              {dp.practiced} practiced · {dp.mastered} mastered
            </Text>
          )}
        </View>
        <View style={styles.thumb}>{d && <Board fen={d.fen} size={112} orientation={d.color} />}</View>
      </Pressable>
    </View>
  );
}

function ActionTile({ icon, title, body, fill, ink, onPress }: { icon: IconName; title: string; body: string; fill: string; ink: string; onPress: () => void }) {
  return (
    <Pressable onPress={onPress} accessibilityRole="link" style={({ pressed }) => [styles.action, { backgroundColor: fill }, pressed && { opacity: 0.8 }]}>
      <Icon name={icon} size={22} color={ink} />
      <View style={{ gap: 2 }}>
        <Text style={[font.body, { fontWeight: '800', color: colors.limeInk }]}>{title}</Text>
        <Text style={[font.small, { color: colors.limeInk, lineHeight: 18 }]}>{body}</Text>
      </View>
    </Pressable>
  );
}

function PhoneSignals({ username }: { username: string }) {
  const profile = useQuery({ queryKey: ['profile', username], queryFn: () => api.profile(username) });
  const validation = useQuery({ queryKey: ['validation', username], queryFn: () => api.validation(username) });
  const all = profile.data ? topSignals(profile.data.insights, validation.data, 60, 60) : [];
  const shown = [...all.filter((s) => !s.good).slice(0, 2), ...all.filter((s) => s.good).slice(0, 2)];
  const text = profile.isLoading
    ? 'Analyzing positions…'
    : profile.data && !profile.data.analyzed_moves
      ? 'Findings about your moves need games with engine analysis. Analyze your games with Stockfish to see them.'
      : profile.data && !shown.length
        ? 'No clear strengths or weaknesses yet. With more analyzed games, differences become easier to detect.'
        : null;
  return (
    <ListGroup title="Strengths and weak spots" action={{ label: 'See all', onPress: () => router.navigate('/profile') }}>
      {text && <Text style={[font.small, { padding: space(4) }]}>{text}</Text>}
      {profile.error && <Text style={[font.small, { padding: space(4) }]}>These couldn't be loaded. Open the profile to try again.</Text>}
      {shown.map((s, i) => (
        <SignalLine key={s.key} s={s} first={i === 0} />
      ))}
    </ListGroup>
  );
}

/* ------------------------------------------------------------------ shared pieces */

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
  const pad = space(width < PHONE ? 4 : 5);
  const d = o.delta_pct;
  return (
    <Card style={{ padding: 0 }}>
      <View style={[{ flexDirection: sideBySide ? 'row' : 'column' }]}>
        <View style={[{ padding: pad, gap: space(3) }, sideBySide && { flex: 1.7 }]}>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between', gap: space(3) }}>
            <View style={{ gap: 2, flex: 1, minWidth: 240 }}>
              <Text style={[font.title, width < PHONE && { fontSize: 20, lineHeight: 26 }]}>Results vs. rating baseline</Text>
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
        <View style={[styles.verdict, { padding: pad }, sideBySide ? { borderLeftWidth: 1, flex: 1 } : { borderTopWidth: 1 }]}>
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
          <Text style={[font.h2, { fontSize: 21, lineHeight: 27, marginTop: space(2) }]}>{verdict(o)}</Text>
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
  const phone = usePhone();
  const n = phone ? 2 : 3;
  const rows = q.data ?? [];
  const best = [...rows].filter((o) => (o.stats.delta_pct ?? 0) > 0).sort((a, b) => (b.stats.delta_pct ?? 0) - (a.stats.delta_pct ?? 0)).slice(0, n);
  const worst = [...rows].filter((o) => (o.stats.delta_pct ?? 0) < 0).sort((a, b) => (a.stats.delta_pct ?? 0) - (b.stats.delta_pct ?? 0)).slice(0, n);
  return (
    <Card style={phone ? undefined : { flex: 1.25 }} title="Openings that stand out" right={<Button title="All openings" kind="link" onPress={() => router.navigate('/openings')} />}>
      {rows.length === 0 && <Text style={font.small}>Openings show up here once you have 5 or more games in them.</Text>}
      {best.length > 0 && <OpeningList title="Scoring above expectation" rows={best} />}
      {worst.length > 0 && <OpeningList title="Scoring below expectation" rows={worst} />}
    </Card>
  );
}

function OpeningList({ title, rows }: { title: string; rows: OpeningRow[] }) {
  const phone = usePhone();
  return (
    <View style={{ marginBottom: space(3) }}>
      <Text style={[font.tiny, { marginBottom: space(1.5), fontWeight: '600' }]}>{title}</Text>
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
                {phone && r.stats.confidence !== 'significant' ? ' · could be luck' : ''}
              </Text>
            </View>
            {!phone && r.stats.confidence !== 'significant' && <Tag label="could be luck" />}
            <Text style={{ width: phone ? 52 : 64, textAlign: 'right', fontWeight: '800', color: d > 0 ? colors.good : colors.bad, fontVariant: ['tabular-nums'] }}>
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
          <Pressable key={t.title} onPress={() => router.navigate(t.to)} accessibilityRole="link" style={(st) => [styles.tile, hovered(st) && { borderColor: colors.lineStrong }]}>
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
  stack: { flexDirection: 'column', alignItems: 'stretch' },
  welcome: { borderRadius: 22, backgroundColor: colors.sidebar, overflow: 'hidden' },
  welcomeBody: { padding: space(6), paddingVertical: space(7), gap: space(2.5) },
  welcomeTitle: { color: '#fff', fontSize: 32, lineHeight: 37, fontWeight: '800', letterSpacing: -0.9 },
  inputPhone: { flex: 0, minHeight: 50 },
  optionsRow: { flexDirection: 'row', alignItems: 'center', gap: space(3), minHeight: 44, marginTop: space(2) },
  pick: { flexDirection: 'row', alignItems: 'center', gap: space(2), maxWidth: '100%', minHeight: 44, paddingHorizontal: space(3.5), borderRadius: radius.pill, borderWidth: 1, borderColor: colors.lineStrong, backgroundColor: colors.card },
  demoPhone: { flexDirection: 'row', alignItems: 'center', gap: space(3), padding: space(4), borderRadius: radius.lg, backgroundColor: colors.limeSoft },
  featuresPhone: { gap: space(4), paddingHorizontal: space(1), paddingTop: space(2) },
  featurePhone: { padding: 0, borderWidth: 0, backgroundColor: 'transparent', borderRadius: 0 },
  result: { borderRadius: 22, backgroundColor: colors.sidebar, padding: space(5), paddingBottom: 0, gap: space(3), ...shadow },
  resultLabel: { color: colors.sidebarMuted, fontSize: 13.5, lineHeight: 18, fontWeight: '600' },
  resultNumber: { color: '#fff', fontSize: 52, lineHeight: 58, fontWeight: '800', letterSpacing: -1.5, fontVariant: ['tabular-nums'] },
  resultUnit: { fontSize: 20, fontWeight: '700', letterSpacing: 0, color: colors.sidebarMuted },
  resultVerdict: { color: '#fff', fontSize: 18, lineHeight: 24, fontWeight: '700' },
  resultMore: { flexDirection: 'row', alignItems: 'center', minHeight: 52, borderTopWidth: 1, borderTopColor: 'rgba(255,255,255,0.1)' },
  action: { flex: 1, minWidth: 0, borderRadius: radius.lg, padding: space(4), gap: space(5), justifyContent: 'space-between' },
  practice: { flexDirection: 'row', gap: space(4), alignItems: 'center', backgroundColor: colors.card, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.line, padding: space(4) },
  thumb: { width: 112, height: 112, borderRadius: radius.sm, overflow: 'hidden', backgroundColor: colors.neutralSoft },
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
  verdict: { gap: space(2), borderColor: colors.line, minWidth: 280 },
  colorChip: { flexDirection: 'row', alignItems: 'center', gap: space(1.5), paddingHorizontal: space(3), paddingVertical: space(1.5), borderRadius: radius.sm, backgroundColor: colors.warnSoft },
  dot: { width: 8, height: 8, borderRadius: 4 },
  openingRow: { flexDirection: 'row', alignItems: 'center', gap: space(2), paddingVertical: space(2), paddingHorizontal: space(1), borderTopWidth: 1, borderTopColor: colors.line, borderRadius: 6 },
  tile: { flexDirection: 'row', alignItems: 'center', gap: space(3), padding: space(3), borderRadius: radius.md, borderWidth: 1, borderColor: colors.line },
});
