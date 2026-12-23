import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Chess, type Square } from 'chess.js';
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import { Platform, Pressable, Share, StyleSheet, Text, TextInput, useWindowDimensions, View } from 'react-native';

import { ChessPrint } from '@/components/ChessPrint';
import { Board } from '@/components/Board';
import { PenBar, useMarks } from '@/components/BoardMarks';
import { Markdown } from '@/components/Markdown';
import { NeedsPlayer } from '@/components/NeedsPlayer';
import { Button, Card, ErrorBox, Icon, Screen, Segmented, Tag } from '@/components/ui';
import { api, type Color, type OpeningSuggestion, type StyleFacts, type TwinInfo, type TwinMoveOption } from '@/lib/api';
import { extras } from '@/lib/api-extras';
import { hovered } from '@/lib/format';
import { usePlayer } from '@/lib/player';
import { colors, font, radius, space, WIDE, sans } from '@/lib/theme';

export default function TwinScreen() {
  const { username } = usePlayer();
  const { vs } = useLocalSearchParams<{ vs?: string }>();
  const qc = useQueryClient();
  const twin = useQuery({
    queryKey: ['twin', username],
    queryFn: () => api.twin(username!),
    enabled: !!username,
    refetchInterval: (q) => (q.state.data?.status.state === 'running' ? 1500 : false),
  });
  const wasRunning = useRef(false);
  useEffect(() => {
    const running = twin.data?.status.state === 'running';
    if (wasRunning.current && !running) qc.invalidateQueries({ queryKey: ['style', username] });
    wasRunning.current = running;
  }, [twin.data?.status.state, qc, username]);
  const train = useMutation({
    mutationFn: () => api.trainTwin(username!),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['twin', username] }),
  });
  if (!username) return <NeedsPlayer />;
  const t = twin.data;
  const running = t?.status.state === 'running' || train.isPending;

  return (
    <Screen
      title="My Twin"
      subtitle="A neural network fine-tuned on your own moves. It plays the way you do, and shows you how you play."
    >
      {!vs && <ChessPrint username={username} key={username} />}
      {twin.error && <ErrorBox error={twin.error} onRetry={() => twin.refetch()} />}
      {t && !t.available && (
        <Card title="The Chess twin isn't set up on this server" icon="cpu">
          <Text style={font.small}>
            It needs the base move-prediction network (CHESSAPP_POLICY_PATH, bundled in models/policy-v2) and onnxruntime. See the README.
          </Text>
        </Card>
      )}
      {t?.available && (
        <TwinHero
          username={username}
          model={t.model}
          running={running}
          step={t.status.step}
          error={t.status.state === 'error' ? t.status.error : undefined}
          onTrain={() => train.mutate()}
        />
      )}
      {train.error && <ErrorBox error={train.error} />}
      {t?.model?.by_kind && <ByKind rows={t.model.by_kind} />}
      <GamesUsed username={username} busy={running} />
      {t?.available && (
        <Card
          title="Play a real game"
          icon="clock"
          subtitle="Bullet, blitz or rapid with a real clock and no help: no hints, no engine arrows, no takebacks. Analyze it afterwards."
        >
          <Button title="Play a real game" icon="play" onPress={() => router.navigate(vs ? { pathname: '/play', params: { vs } } : '/play')} />
        </Card>
      )}
      {t?.available && <PlayTwin username={username} model={t.model} vs={vs} />}
      {t?.model?.evolution && t.model.evolution.changes.length > 0 && <Evolution ev={t.model.evolution} rating={t.model.rating} />}
      <StyleSection username={username} />
    </Screen>
  );
}

/* ------------------------------------------------------------------ hero: training and proof */

function TwinHero({ username, model, running, step, error, onTrain }: { username: string; model: TwinInfo | null; running: boolean; step?: string; error?: string; onTrain: () => void }) {
  const { width } = useWindowDimensions();
  if (!model) {
    return (
      <Card style={{ backgroundColor: colors.sidebar, borderColor: colors.sidebar }}>
        <View style={{ flexDirection: width < WIDE ? 'column' : 'row', gap: space(6), alignItems: width < WIDE ? 'flex-start' : 'center' }}>
          <View style={{ flex: 1, gap: space(2) }}>
            <Text style={[font.title, { color: '#fff' }]}>Train your Chess twin</Text>
            <Text style={[font.body, { color: colors.sidebarText, lineHeight: 22 }]}>
              The base network learned how people at every rating choose moves from 1.5 million Lichess positions. Training your twin fine-tunes a
              personal layer on every move you've played and gives it a memory of your openings. Your newest games are kept aside to check how well
              it learned you.
            </Text>
            {running && <Text style={{ color: colors.glow, fontWeight: '600' }}>{step ?? 'Training…'}</Text>}
            {error && <Text style={{ color: '#FFB4A6' }}>{error}</Text>}
          </View>
          <Button title={running ? 'Training…' : 'Train my twin'} icon="cpu" onPress={onTrain} disabled={running} />
        </View>
      </Card>
    );
  }
  const speed = model.speed && model.speed !== 'all' ? model.speed : '';
  const typical = `typical ${model.rating}${speed ? ` ${speed}` : ''} player`;
  const gain = model.twin_top1_pct - model.generic_top1_pct;
  return (
    <Card style={{ padding: 0, overflow: 'hidden' }}>
      <View style={{ flexDirection: width < WIDE ? 'column' : 'row' }}>
        <View style={[styles.heroLeft, width < WIDE && { width: '100%' }]}>
          <Tag label="Neural network · fine-tuned on you" tone="lime" />
          {!!model.speed && <TwinSpeed username={username} model={model} running={running} />}
          <Text style={[font.title, { color: '#fff', marginTop: space(2) }]}>Your twin guesses your move {model.twin_top1_pct}% of the time</Text>
          <Text style={[font.body, { color: colors.sidebarText, lineHeight: 22 }]}>
            Tested on your {model.holdout_games} newest {speed ? `${speed} ` : ''}games ({model.holdout_positions.toLocaleString()} moves), which it never trained on. A generic model of a{' '}
            {model.rating} player guesses {model.generic_top1_pct}%.
            {model.holdout_positions < 1000 ? ' That is a small test, so treat these numbers as rough.' : ''}
          </Text>
          <View style={{ gap: space(2), marginTop: space(2) }}>
            <Meter label="Your twin" value={model.twin_top1_pct} color={colors.glow} />
            <Meter label={typical[0].toUpperCase() + typical.slice(1)} value={model.generic_top1_pct} color={colors.sidebarMuted} />
          </View>
          <Text style={[font.tiny, { color: colors.sidebarMuted, marginTop: space(2) }]}>
            {gain > 0 ? `+${gain.toFixed(1)} points from learning you: ` : ''}the personal layer alone gets {model.layer_top1_pct}%, and your opening memory
            ({model.memory_positions.toLocaleString()} positions) adds the rest. Trained on {model.positions.toLocaleString()} of your moves from {model.games} games,{' '}
            {new Date(model.trained_at).toLocaleDateString()}.
          </Text>
          {model.safety && (
            <Text style={[font.tiny, { color: colors.sidebarMuted, marginTop: space(1) }]}>
              Blunder check: you give away a piece or more in {model.safety.played_pct}% of your moves. The network on its own would in{' '}
              {model.safety.network_pct}%, so your twin was tuned to match you.
            </Text>
          )}
          <Text style={[font.tiny, { color: colors.sidebarMuted, marginTop: space(1) }]}>
            Strength: before each move Stockfish prices the likely moves, and the twin&apos;s rating decides how often it plays a costly one.
          </Text>
          <Pressable onPress={onTrain} disabled={running} accessibilityRole="button">
            <Text style={{ color: colors.glow, fontWeight: '700', marginTop: space(1) }}>{running ? step ?? 'Retraining…' : 'Retrain with my latest games →'}</Text>
          </Pressable>
          {!running && <ForgetTwin username={username} />}
        </View>
        <View style={{ flex: 1, padding: space(5), gap: space(3) }}>
          {model.traits.length > 0 && (
            <View style={{ gap: space(2), marginBottom: space(2) }}>
              <Text style={font.h2}>What the network learned about you</Text>
              <Text style={font.small}>Compared with a {typical} in the same positions, you choose:</Text>
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
                {model.traits.slice(0, 6).map((t) => (
                  <View key={t.trait} style={[styles.trait, { backgroundColor: t.factor >= 1 ? colors.limeSoft : colors.infoSoft }]}>
                    <Text style={[font.body, { fontWeight: '800', color: t.factor >= 1 ? colors.limeInk : colors.info }]}>
                      {t.factor >= 1 ? `${t.factor.toFixed(1)}×` : `${t.factor.toFixed(2)}×`}
                    </Text>
                    <Text style={[font.small, { color: colors.ink }]}>
                      {t.label.toLowerCase()} {t.factor >= 1 ? '(more often)' : '(less often)'}
                    </Text>
                  </View>
                ))}
              </View>
            </View>
          )}
          <Text style={font.h2}>Your signature moves</Text>
          <Text style={font.small}>Positions where your twin learned you'd play differently from a {typical}.</Text>
          {model.signature.length === 0 ? (
            <Text style={font.small}>No strongly personal moves found yet; your choices look like a typical player's at your rating.</Text>
          ) : (
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(4) }}>
              {model.signature.slice(0, 4).map((s) => (
                <Pressable
                  key={`${s.game_id}-${s.ply}`}
                  onPress={() => router.push({ pathname: '/game', params: { id: String(s.game_id), ply: String(s.ply) } })}
                  style={(st) => [{ gap: space(1.5), width: 140 }, hovered(st) && { opacity: 0.85 }]}
                  accessibilityRole="button"
                  accessibilityLabel={`Signature move ${s.san}`}
                >
                  <Board fen={s.fen} size={140} orientation={s.fen.split(' ')[1] === 'w' ? 'white' : 'black'} />
                  <Text style={[font.body, { fontWeight: '800' }]}>
                    {Math.ceil(s.ply / 2)}
                    {s.ply % 2 ? '.' : '...'} {s.san}
                  </Text>
                  <Text style={font.tiny}>
                    You played it {s.times}× here · a typical player: {s.generic_pct}% (prefers {s.generic_choice})
                  </Text>
                </Pressable>
              ))}
            </View>
          )}
        </View>
      </View>
    </Card>
  );
}

/** Which speed the twin stands for. A 2000 in rapid can be 1450 in bullet, so each has its own rating and results. */
function TwinSpeed({ username, model, running }: { username: string; model: TwinInfo; running: boolean }) {
  const qc = useQueryClient();
  const speeds = Object.entries(model.speeds ?? {}).sort((a, b) => Number(b[0] === 'all') - Number(a[0] === 'all') || b[1].rating - a[1].rating);
  const speed = model.speed!;
  const games = model.speed_games ?? 0;
  const online = !username.startsWith('pgn:');
  const pick = useMutation({
    mutationFn: (s: string) => api.setTwinSpeed(username, s),
    onSuccess: () => {
      for (const key of ['twin', 'twins', 'style', 'twin-predict', 'versions', 'today']) qc.invalidateQueries({ queryKey: [key] });
    },
  });
  const more = useMutation({
    mutationFn: () => api.startImport(username, { max_games: 500, perf_types: [speed], older: true }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['player', username] }),
  });
  return (
    <View style={{ gap: space(2), marginTop: space(2) }}>
      {speeds.length > 1 && (
        <View accessibilityRole="radiogroup" accessibilityLabel="Speed" style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
          {speeds.map(([s, v]) => {
            const on = s === speed;
            return (
              <Pressable
                key={s}
                onPress={() => !on && pick.mutate(s)}
                disabled={running || pick.isPending}
                accessibilityRole="radio"
                accessibilityState={{ checked: on }}
                aria-checked={on}
                style={[styles.speed, on && { backgroundColor: colors.glow, borderColor: colors.glow }]}
              >
                <Text style={{ fontFamily: sans, fontSize: 14, fontWeight: '700', color: on ? colors.sidebar : '#fff' }}>
                  {s === 'all' ? 'All speeds' : s[0].toUpperCase() + s.slice(1)} {v.rating}
                </Text>
              </Pressable>
            );
          })}
        </View>
      )}
      {speed === 'all' && <Text style={[font.tiny, { color: colors.sidebarMuted }]}>{model.rating} is the average of your ratings, weighted by how many moves you have at each speed.</Text>}
      {online && speed !== 'all' && games < 200 && (
        <Pressable onPress={() => more.mutate()} disabled={more.isPending || more.isSuccess} accessibilityRole="button">
          <Text style={[font.small, { color: colors.sidebarText }]}>
            {more.isSuccess ? (
              `Fetching your older ${speed} games. Your twin retrains by itself when they arrive.`
            ) : (
              <>
                Learned from only {games} {speed} games. <Text style={{ color: colors.glow, fontWeight: '700' }}>Get up to 500 from your account →</Text>
              </>
            )}
          </Text>
        </Pressable>
      )}
      {(pick.error || more.error) && <Text style={{ color: '#FFB4A6' }}>{(pick.error ?? more.error)!.message}</Text>}
    </View>
  );
}

function ForgetTwin({ username }: { username: string }) {
  const qc = useQueryClient();
  const [armed, setArmed] = useState(false);
  const del = useMutation({
    mutationFn: () => extras.deleteTwin(username),
    onSuccess: () => Promise.all([qc.invalidateQueries({ queryKey: ['twin', username] }), qc.invalidateQueries({ queryKey: ['twins'] })]),
  });
  return (
    <Pressable onPress={() => (armed ? del.mutate() : setArmed(true))} disabled={del.isPending} accessibilityRole="button">
      <Text style={[font.tiny, { color: colors.sidebarMuted }]}>{del.error ? del.error.message : armed ? 'Delete the trained twin? Your games stay. Press again to delete.' : 'Delete this twin'}</Text>
    </Pressable>
  );
}

/** Where the twin knows the player well and where it is still guessing, from the games it never trained on. */
function ByKind({ rows }: { rows: NonNullable<TwinInfo['by_kind']> }) {
  const [more, setMore] = useState(false);
  const known = rows.filter((r) => r.twin_pct !== undefined);
  const gain = (r: (typeof rows)[number]) => r.twin_pct! - r.typical_pct!;
  const best = [...known].sort((a, b) => gain(b) - gain(a))[0];
  const worst = [...known].sort((a, b) => gain(a) - gain(b))[0];
  if (!best) return null;
  const low = (s: string) => s[0].toLowerCase() + s.slice(1);
  const top = Math.max(...known.map((r) => Math.max(r.twin_pct!, r.typical_pct!)));
  return (
    <Card title="How well your twin knows you" icon="activity">
      <View style={{ gap: space(3) }}>
        <Text style={font.body}>
          Knows you best: {low(best.label)}.
          {worst !== best && (gain(worst) <= 0.5 ? ` Still guessing like anyone at your rating: ${low(worst.label)}.` : ` Knows you least: ${low(worst.label)}.`)}
        </Text>
        <Button title={more ? 'Hide the details' : 'Model details'} kind="link" onPress={() => setMore(!more)} />
        {more && (
          <View style={{ gap: space(3) }}>
            {rows.map((r) => (
              <View key={r.key} style={{ gap: 4 }}>
                <View style={{ flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between', gap: space(2) }}>
                  <Text style={[font.body, { fontWeight: '600' }]}>{r.label}</Text>
                  <Text style={font.small}>{r.twin_pct !== undefined ? `twin ${r.twin_pct}% · typical ${r.typical_pct}% · ${r.moves} moves` : `${r.moves} test moves: too few to say`}</Text>
                </View>
                {r.twin_pct !== undefined && (
                  <>
                    <View style={{ height: 6, borderRadius: 3, width: `${(100 * r.twin_pct) / top}%`, backgroundColor: colors.accent }} />
                    <View style={{ height: 4, borderRadius: 2, width: `${(100 * r.typical_pct!) / top}%`, backgroundColor: colors.faint }} />
                  </>
                )}
              </View>
            ))}
            <Text style={font.tiny}>How often each guessed your exact move in games it never trained on. Small groups vary a lot from one test to the next.</Text>
          </View>
        )}
      </View>
    </Card>
  );
}

/** Which speeds ChessTwin imports and uses, everywhere in the app. */
function GamesUsed({ username, busy }: { username: string; busy: boolean }) {
  const qc = useQueryClient();
  const player = useQuery({ queryKey: ['player', username], queryFn: () => api.player(username), retry: false });
  const [draft, setDraft] = useState<string[] | null>(null);
  const [armed, setArmed] = useState(false);
  const p = player.data;
  const have = p?.games_by_speed ?? {};
  const current = p?.speeds?.length ? p.speeds : Object.keys(have);
  const picked = draft ?? current;
  const dropped = Object.keys(have).filter((s) => !picked.includes(s));
  const lost = dropped.reduce((n, s) => n + have[s], 0);
  const changed = lost > 0 || picked.length !== current.length || picked.some((s) => !current.includes(s));
  const working = busy || p?.import_status === 'running' || p?.analysis_status === 'running';
  const save = useMutation({
    mutationFn: async () => {
      if (lost) await api.setSpeeds(username, picked);
      return api.startImport(username, { max_games: 500, perf_types: picked });
    },
    onSettled: () => {
      setDraft(null);
      setArmed(false);
      qc.invalidateQueries();
    },
  });
  if (!p || !p.games_by_speed || username.startsWith('pgn:') || username === 'testplayer') return null;
  const list = (xs: string[]) => xs.join(', ').replace(/, ([^,]*)$/, ' and $1');
  return (
    <Card title="Games ChessTwin uses" icon="filter" subtitle="Choose the speeds you care about. Later syncs fetch only these, and every page uses only these.">
      <View style={{ gap: space(3) }}>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
          {['bullet', 'blitz', 'rapid', 'classical', 'correspondence'].map((s) => {
            const on = picked.includes(s);
            return (
              <Pressable
                key={s}
                onPress={() => {
                  setArmed(false);
                  setDraft(on ? picked.filter((x) => x !== s) : [...picked, s]);
                }}
                accessibilityRole="checkbox"
                accessibilityState={{ checked: on }}
                aria-checked={on}
                style={[styles.chip, on && styles.chipOn, { minHeight: 40, justifyContent: 'center' }]}
              >
                <Text style={[font.small, { fontWeight: '700', color: on ? colors.limeInk : colors.ink }]}>
                  {s[0].toUpperCase() + s.slice(1)} · {have[s] ?? 0}
                </Text>
              </Pressable>
            );
          })}
        </View>
        {changed && picked.length > 0 && (
          <View style={{ gap: space(2), alignItems: 'flex-start' }}>
            {lost > 0 && (
              <Text style={font.small}>
                This removes your {lost} {list(dropped)} games from ChessTwin, with their analysis and saved puzzles. They stay on your chess account, and you can import them again.
              </Text>
            )}
            <Button
              title={working ? 'Busy with your games…' : save.isPending ? 'Saving…' : !lost ? `Use ${list(picked)}` : armed ? `Yes, remove ${lost} games` : `Use only ${list(picked)}`}
              onPress={() => (lost && !armed ? setArmed(true) : save.mutate())}
              disabled={working || save.isPending}
            />
          </View>
        )}
        {save.error && <ErrorBox error={save.error} />}
      </View>
    </Card>
  );
}

/** How the learned style differs between the older and newer half of the player's games. */
function Evolution({ ev, rating }: { ev: NonNullable<TwinInfo['evolution']>; rating: number }) {
  const d = (x: string) => new Date(`${x}T12:00:00`).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
  return (
    <Card
      title="How your style has changed"
      icon="clock"
      subtitle={`The personal layer trained separately on your older games (${d(ev.older.from)} – ${d(ev.older.to)}) and newer games (${d(ev.newer.from)} – ${d(ev.newer.to)}). Numbers are how often you choose each kind of move compared with a typical ${rating} player in the same positions.`}
    >
      <View style={{ gap: space(3) }}>
        {ev.changes.map((c) => {
          const up = c.now > c.then;
          return (
            <View key={c.trait} style={{ flexDirection: 'row', alignItems: 'center', gap: space(3), flexWrap: 'wrap' }}>
              <Text style={[font.body, { flex: 1, minWidth: 200, fontWeight: '600' }]}>{c.label}</Text>
              <Text style={[font.body, { color: colors.muted, fontVariant: ['tabular-nums'] }]}>{c.then.toFixed(2)}×</Text>
              <Icon name={up ? 'arrow-up-right' : 'arrow-down-right'} color={up ? colors.good : colors.info} />
              <Text style={[font.body, { fontWeight: '800', fontVariant: ['tabular-nums'] }]}>{c.now.toFixed(2)}×</Text>
              <Text style={[font.small, { width: 120 }]}>{up ? 'more than before' : 'less than before'}</Text>
            </View>
          );
        })}
      </View>
    </Card>
  );
}

function Meter({ label, value, color }: { label: string; value: number; color: string }) {
  return (
    <View style={{ gap: 4 }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
        <Text style={{ color: colors.sidebarText, fontFamily: sans, fontSize: 13 }}>{label}</Text>
        <Text style={{ color: '#fff', fontWeight: '700', fontVariant: ['tabular-nums'] }}>{value}%</Text>
      </View>
      <View style={{ height: 8, borderRadius: 4, backgroundColor: 'rgba(255,255,255,0.1)' }}>
        <View style={{ height: 8, borderRadius: 4, width: `${Math.min(100, value * 1.6)}%`, backgroundColor: color }} />
      </View>
    </View>
  );
}

/* ------------------------------------------------------------------ play against the twin */

function PlayTwin({ username, model, vs }: { username: string; model: TwinInfo | null; vs?: string }) {
  const { width } = useWindowDimensions();
  const wide = width >= 1100;
  const size = Math.min(wide ? 440 : width - 66, 480);
  const game = useRef(new Chess());
  const [fen, setFen] = useState(game.current.fen());
  const [me, setMe] = useState<Color>('white');
  const [mode, setMode] = useState<'like' | 'best'>('like');
  const [selected, setSelected] = useState<string | null>(null);
  const [last, setLast] = useState<string | null>(null);
  const [sans, setSans] = useState<string[]>([]);
  const [thinking, setThinking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showThoughts, setShowThoughts] = useState(true);
  const [spar, setSpar] = useState<string | null>(null);
  const [fenDraft, setFenDraft] = useState('');
  const [copied, setCopied] = useState(false);
  const [watching, setWatching] = useState(false);
  // Whose twin you're playing: your own by default, or anyone else's trained twin (great for opponent prep).
  const [opp, setOpp] = useState<string>(vs ?? username);
  useEffect(() => {
    if (vs) setOpp(vs);
  }, [vs]);
  const twins = useQuery({ queryKey: ['twins'], queryFn: api.twins });
  const others = (twins.data ?? []).filter((x) => x.handle.toLowerCase() !== username.toLowerCase());
  const oppInfo = (twins.data ?? []).find((x) => x.handle.toLowerCase() === opp.toLowerCase());
  const mine = opp.toLowerCase() === username.toLowerCase();
  const oppName = mine ? 'Your twin' : `${oppInfo?.name ?? opp}'s twin`;
  const style = useQuery({ queryKey: ['style', username], queryFn: () => api.style(username) });
  const weakSpots = (style.data?.plan.focus ?? []).filter((f) => f.drills);
  const turn: Color = game.current.turn() === 'w' ? 'white' : 'black';
  const over = game.current.isGameOver();
  const thinker = turn === me ? username : opp;
  const pred = useQuery({
    queryKey: ['twin-predict', thinker, fen, thinker === username ? `${model?.trained_at}${model?.speed}` : oppInfo?.trained_at],
    queryFn: () => api.twinPredict(thinker, fen),
    enabled: showThoughts && !over,
  });

  const sync = () => {
    setFen(game.current.fen());
    setSans(game.current.history());
  };

  const twinPlays = async () => {
    setThinking(true);
    setError(null);
    try {
      const r = await api.twinMove(opp, game.current.fen(), mode === 'like' ? 1 : 0.3);
      if (!r.game_over) {
        const u = r.move.uci;
        game.current.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: (u[4] as 'q') ?? undefined });
        setLast(u);
        sync();
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setThinking(false);
    }
  };

  const reset = (color: Color, startFen?: string, label?: string) => {
    setWatching(false);
    game.current = startFen ? new Chess(startFen.split(' ').length === 4 ? `${startFen} 0 1` : startFen) : new Chess();
    setSpar(label ?? null);
    setMe(color);
    setLast(null);
    setSelected(null);
    sync();
    const toMove: Color = game.current.turn() === 'w' ? 'white' : 'black';
    if (toMove !== color) setTimeout(twinPlays, 50);
  };

  /** Start from a real position from your games where you went wrong, against your twin's best version. */
  const sparFrom = async (dimension: string, value: string, title: string) => {
    setError(null);
    try {
      const drills = await api.drills(username, { dimension, value, limit: 30 });
      if (!drills.length) return setError(`No positions from your games for “${title}” yet.`);
      const d = drills[Math.floor(Math.random() * drills.length)];
      setMode('best');
      reset(d.color, d.fen, `${title}: from your game vs ${d.opponent} (${d.date}). You played ${d.played_san} here; the engine preferred ${d.best_san}.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const undo = () => {
    game.current.undo();
    if (game.current.turn() !== (me === 'white' ? 'w' : 'b')) game.current.undo();
    setLast(null);
    sync();
  };

  const onSquare = (sq: string) => {
    if (thinking || watching || over || turn !== me) return;
    const piece = game.current.get(sq as Square);
    if (!selected || (piece && piece.color === game.current.turn())) {
      if (piece && piece.color === game.current.turn()) setSelected(sq);
      return;
    }
    try {
      const m = game.current.move({ from: selected, to: sq, promotion: 'q' });
      setLast(m.from + m.to);
      setSelected(null);
      sync();
      if (!game.current.isGameOver()) setTimeout(twinPlays, 250);
    } catch {
      setSelected(null);
    }
  };

  const result = over
    ? game.current.isCheckmate()
      ? turn === me
        ? `${oppName} wins by checkmate.`
        : `You checkmated ${mine ? 'your twin' : oppName}!`
      : 'Draw.'
    : null;

  const you = username.replace(/^[a-z]+:/, '');
  const pgn = () => {
    const white = me === 'white' ? you : oppName;
    const black = me === 'white' ? oppName : you;
    const date = new Date().toISOString().slice(0, 10).replace(/-/g, '.');
    const raw = game.current.pgn();
    // chess.js adds placeholder headers; keep only the starting position (for sparring from a FEN).
    const lines = raw.split('\n');
    const keep = lines.filter((l) => /^\[(SetUp|FEN) /.test(l));
    const moves = lines.filter((l) => !l.startsWith('[')).join('\n').trim();
    const res = over ? (game.current.isCheckmate() ? (game.current.turn() === 'w' ? '0-1' : '1-0') : '1/2-1/2') : '*';
    const head = [`[Event "ChessTwin: vs ${oppName}"]`, `[Date "${date}"]`, `[White "${white}"]`, `[Black "${black}"]`, `[Result "${res}"]`, ...keep];
    return `${head.join('\n')}\n\n${moves.replace(/\s*\*$/, '')} ${res}`.trim();
  };
  const exportPgn = async () => {
    const text = pgn();
    if (Platform.OS === 'web' && globalThis.navigator?.clipboard) {
      await globalThis.navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } else {
      await Share.share({ message: text });
    }
  };
  // Twin vs. twin: your twin plays the side you picked, theirs plays the other, one move every ~0.6 s.
  useEffect(() => {
    if (!watching || mine || thinking) return;
    if (game.current.isGameOver() || game.current.history().length >= 200) {
      setWatching(false);
      return;
    }
    let cancelled = false;
    const timer = setTimeout(async () => {
      const side: Color = game.current.turn() === 'w' ? 'white' : 'black';
      try {
        const r = await api.twinMove(side === me ? username : opp, game.current.fen(), mode === 'like' ? 1 : 0.3);
        if (cancelled || r.game_over) return;
        const u = r.move.uci;
        game.current.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: (u[4] as 'q') ?? undefined });
        setLast(u);
        sync();
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e));
        setWatching(false);
      }
    }, 600);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [watching, fen, mine, thinking]);

  const pickOpponent = (handle: string) => {
    setWatching(false);
    setOpp(handle);
    game.current = new Chess();
    setSpar(null);
    setLast(null);
    setSelected(null);
    sync();
  };
  const moves: TwinMoveOption[] = pred.data?.moves.slice(0, 5) ?? [];
  const marks = useMarks(fen);
  const arrows = showThoughts && moves[0] && !over ? [{ from: moves[0].uci.slice(0, 2), to: moves[0].uci.slice(2, 4), color: colors.boardAccent }] : [];

  return (
    <Card
      title={mine ? 'Practice with hints' : `Practice with hints vs ${oppName}`}
      icon="play-circle"
      right={<Tag label="Practice · hints and undo · not saved" tone="info" />}
      subtitle={
        mine
          ? model
            ? 'It plays your openings and makes your kind of decisions, mistakes included.'
            : 'Train your twin first: until then you play a generic model of a player at your rating.'
          : `It plays ${oppInfo?.name ?? opp}'s openings and makes their kind of decisions: sparring practice before you face them.`
      }
    >
      {others.length > 0 && (
        <View style={{ gap: space(2), marginBottom: space(4) }}>
          <Text style={font.tiny}>Play against</Text>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
            {[{ handle: username, label: 'Your own twin' }, ...others.map((x) => ({ handle: x.handle, label: `${x.name} (${x.rating})` }))].map((o) => {
              const on = o.handle.toLowerCase() === opp.toLowerCase();
              return (
                <Pressable
                  key={o.handle}
                  onPress={() => pickOpponent(o.handle)}
                  accessibilityRole="button"
                  accessibilityState={{ selected: on }}
                  style={(st) => [styles.chip, on && styles.chipOn, hovered(st) && !on && { borderColor: colors.accent }]}
                >
                  <Text style={[font.small, { fontWeight: '700', color: on ? colors.limeInk : colors.ink }]}>{o.label}</Text>
                </Pressable>
              );
            })}
          </View>
        </View>
      )}
      <View style={{ flexDirection: wide ? 'row' : 'column', gap: space(5), alignItems: 'flex-start' }}>
        <View style={{ gap: space(3) }}>
          <Board sound fen={fen} size={size} orientation={me} lastMove={last} selected={selected} onSquarePress={onSquare} arrows={arrows} marks={marks} />
          <PenBar marks={marks} width={size} />
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2), alignItems: 'center' }}>
            <Button title="New game as White" kind="secondary" onPress={() => reset('white')} />
            <Button title="New game as Black" kind="secondary" onPress={() => reset('black')} />
            <Button title="Undo" kind="secondary" icon="corner-up-left" onPress={undo} disabled={!sans.length || thinking || watching} />
            {!mine && (
              <Button
                title={watching ? 'Stop watching' : 'Watch your twin play theirs'}
                kind={watching ? 'dark' : 'primary'}
                icon={watching ? 'pause' : 'eye'}
                onPress={() => {
                  if (!watching && game.current.isGameOver()) reset(me);
                  setWatching(!watching);
                }}
              />
            )}
          </View>
          <View style={{ flexDirection: 'row', gap: space(2), maxWidth: size }}>
            <TextInput
              value={fenDraft}
              onChangeText={setFenDraft}
              placeholder="Paste a position (FEN) to see what you'd play"
              placeholderTextColor={colors.faint}
              autoCapitalize="none"
              autoCorrect={false}
              style={styles.fenInput}
              accessibilityLabel="Position in FEN"
            />
            <Button
              title="Load"
              kind="secondary"
              disabled={!fenDraft.trim()}
              onPress={() => {
                try {
                  const c = new Chess(fenDraft.trim());
                  const side: Color = c.turn() === 'w' ? 'white' : 'black';
                  game.current = c;
                  setMe(side);
                  setSpar('Your position: you to move. The panel shows what you would likely play.');
                  setLast(null);
                  setSelected(null);
                  setShowThoughts(true);
                  sync();
                  setError(null);
                } catch {
                  setError('That is not a valid FEN position.');
                }
              }}
            />
          </View>
          {weakSpots.length > 0 && (
            <View style={{ gap: space(2), maxWidth: size }}>
              <Text style={font.tiny}>Spar from one of your weak spots (a real position from your games, against {mine ? "your twin's" : `${oppName}'s`} best version)</Text>
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
                {weakSpots.map((w) => (
                  <Button key={w.title} title={w.title} kind="secondary" icon="target" onPress={() => sparFrom(w.drills!.dimension, w.drills!.value, w.title)} />
                ))}
              </View>
            </View>
          )}
        </View>
        <View style={{ flex: 1, gap: space(4), minWidth: 280, alignSelf: 'stretch' }}>
          <View style={styles.statusBox}>
            <Icon name={over ? 'flag' : thinking ? 'loader' : turn === me ? 'user' : 'cpu'} color={colors.accent} />
            <Text style={[font.body, { fontWeight: '700', flex: 1 }]}>
              {result ?? (watching ? `Twin vs. twin: yours plays ${me}.` : thinking ? `${oppName} is thinking…` : turn === me ? 'Your move: drag a piece, or tap it and then a square.' : `${oppName} to move.`)}
            </Text>
          </View>
          {error && <ErrorBox error={error} />}
          {spar && <Text style={[font.small, { color: colors.ink }]}>{spar}</Text>}
          <View style={{ gap: space(2) }}>
            <Text style={font.tiny}>{mine ? 'Twin plays' : `${oppName} plays`}</Text>
            <Segmented
              options={[
                { label: 'Like you (mistakes included)', value: 'like' },
                { label: mine ? 'Your best version' : 'Their best version', value: 'best' },
              ]}
              value={mode}
              onChange={setMode}
            />
          </View>
          <View style={{ gap: space(2) }}>
            <Pressable onPress={() => setShowThoughts(!showThoughts)} accessibilityRole="switch" accessibilityState={{ checked: showThoughts }} style={{ flexDirection: 'row', gap: space(2), alignItems: 'center' }}>
              <Icon name={showThoughts ? 'check-square' : 'square'} color={colors.accent} />
              <Text style={[font.body, { fontWeight: '600' }]}>
                Show what {turn === me ? 'you would' : mine ? 'your twin would' : `${oppInfo?.name ?? 'they'} would`} likely play here
              </Text>
            </Pressable>
            {showThoughts && !over && (
              <View style={{ gap: space(2) }}>
                {moves.map((m) => (
                  <View key={m.uci} style={{ gap: 3 }}>
                    <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
                      <Text style={[font.body, { fontWeight: '700' }]}>{m.san}</Text>
                      <Text style={font.tiny}>
                        twin {m.pct}% · typical {m.generic_pct}%
                      </Text>
                    </View>
                    <View style={styles.barTrack}>
                      <View style={[styles.bar, { width: `${Math.max(1, m.pct)}%`, backgroundColor: colors.accent }]} />
                    </View>
                    <View style={[styles.barTrack, { height: 4 }]}>
                      <View style={[styles.bar, { height: 4, width: `${Math.max(1, m.generic_pct)}%`, backgroundColor: colors.faint }]} />
                    </View>
                  </View>
                ))}
                <Text style={font.tiny}>
                  Dark bar: your twin. Grey bar: a typical player at your rating.
                  {pred.data?.memory_visits ? ` You've reached this exact position ${pred.data.memory_visits}× before, so your twin also remembers what you played.` : ''}
                </Text>
              </View>
            )}
          </View>
          {sans.length > 0 && (
            <View style={{ gap: space(2) }}>
              <Text style={[font.mono, { lineHeight: 20 }]}>
                {sans.map((s, i) => (i % 2 === 0 ? `${i / 2 + 1}. ${s}` : s)).join(' ')}
              </Text>
              <View style={{ flexDirection: 'row' }}>
                <Button title={copied ? 'Copied' : Platform.OS === 'web' ? 'Copy PGN' : 'Share PGN'} kind="secondary" icon={copied ? 'check' : 'copy'} onPress={exportPgn} />
              </View>
            </View>
          )}
        </View>
      </View>
    </Card>
  );
}

/* ------------------------------------------------------------------ style report and plan */

function StyleSection({ username }: { username: string }) {
  const { width } = useWindowDimensions();
  const narrow = width < WIDE + 200;
  const q = useQuery({ queryKey: ['style', username], queryFn: () => api.style(username) });
  if (q.isLoading) return <Card title="Your style, in words" subtitle="Reading your games…" />;
  if (q.error) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;
  const s = q.data!;
  return (
    <>
      <View style={[styles.row, narrow && { flexDirection: 'column' }]}>
        <Card style={{ flex: 1.3 }} title="Your style, in words" icon="feather" right={<Tag label={s.report.mode === 'llm' ? 'AI-written · numbers checked' : 'Written from your statistics'} tone="lime" />}>
          <Markdown text={s.report.text} />
          {s.report.note && <Text style={[font.tiny, { marginTop: space(3) }]}>{s.report.note}</Text>}
        </Card>
        <Glance f={s.facts} />
      </View>
      <Text style={[font.title, { marginTop: space(2) }]}>How to improve</Text>
      <View style={[styles.row, narrow && { flexDirection: 'column' }]}>
        <Card style={{ flex: 1 }} title="Lean into your strengths" icon="trending-up" subtitle={s.plan.strengths.length ? `You do well in ${s.plan.strengths.join(', ')}. These openings lead there.` : 'New openings that fit how you already play.'}>
          {s.plan.lean_into_strengths.length === 0 ? (
            <Text style={font.small}>No new openings to suggest yet: your current repertoire already covers your strengths.</Text>
          ) : (
            <View style={{ gap: space(3) }}>{s.plan.lean_into_strengths.map((o) => <OpeningCard key={o.name} o={o} />)}</View>
          )}
        </Card>
        <Card style={{ flex: 1 }} title="Work on your weak spots" icon="target" subtitle={s.plan.weaknesses.length ? `Suggested areas to explore: ${s.plan.weaknesses.join(', ')}.` : 'What to practice next.'}>
          <View style={{ gap: space(3) }}>
            {s.plan.focus.map((x) => (
              <View key={x.title} style={styles.focus}>
                <Text style={[font.body, { fontWeight: '700' }]}>{x.title}</Text>
                <Text style={font.small}>{x.detail}</Text>
                {x.drills && (
                  <Button
                    title="Practice positions from your games"
                    kind="link"
                    onPress={() => router.push({ pathname: '/drill', params: { dimension: x.drills!.dimension, value: x.drills!.value, title: x.title } })}
                  />
                )}
              </View>
            ))}
            {s.plan.train_weaknesses.map((o) => (
              <OpeningCard key={o.name} o={o} training />
            ))}
            {s.plan.focus.length === 0 && s.plan.train_weaknesses.length === 0 && <Text style={font.small}>No tested weak spots yet.</Text>}
          </View>
        </Card>
      </View>
    </>
  );
}

function OpeningCard({ o, training }: { o: OpeningSuggestion; training?: boolean }) {
  return (
    <View style={styles.opening}>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2), alignItems: 'center' }}>
        <Text style={[font.body, { fontWeight: '800' }]}>{o.name}</Text>
        <Tag label={`as ${o.side}`} />
        {training && <Tag label="for practice" tone="warn" />}
      </View>
      <Text style={font.mono}>{o.moves}</Text>
      <Text style={font.small}>
        {o.why[0].toUpperCase() + o.why.slice(1)}. Picked because {o.reasons.join(', and ')}.
      </Text>
    </View>
  );
}

function Glance({ f }: { f: StyleFacts }) {
  const sharp = f.tension.find((t) => t.tension === 'sharp')?.share_pct ?? 0;
  const calm = f.tension.find((t) => t.tension === 'calm')?.share_pct ?? 0;
  return (
    <Card style={{ flex: 1 }} title="At a glance" icon="bar-chart-2">
      <View style={{ gap: space(4) }}>
        <Row label="First move as White" value={f.first_move_as_white.map((m) => `1.${m.move} ${m.pct}%`).join(' · ') || '—'} />
        <Row label="Against 1.e4" value={f.reply_to_e4.map((m) => `${m.move} ${m.pct}%`).join(' · ') || '—'} />
        <Row label="Against 1.d4" value={f.reply_to_d4.map((m) => `${m.move} ${m.pct}%`).join(' · ') || '—'} />
        <View style={{ gap: space(1.5) }}>
          <Text style={font.tiny}>Pawn structures you play in</Text>
          {f.structures.slice(0, 4).map((s) => (
            <View key={s.structure} style={{ flexDirection: 'row', alignItems: 'center', gap: space(2) }}>
              <Text style={[font.small, { width: 150, color: colors.ink }]}>{s.label}</Text>
              <View style={[styles.barTrack, { flex: 1 }]}>
                <View style={[styles.bar, { width: `${s.share_pct}%`, backgroundColor: colors.accent }]} />
              </View>
              <Text style={[font.tiny, { width: 42, textAlign: 'right' }]}>{s.share_pct}%</Text>
            </View>
          ))}
        </View>
        <Row label="Character" value={`${sharp}% sharp · ${calm}% calm · ${f.captures_pct}% captures · ${f.checks_pct}% checks`} />
        <Row label="Castling" value={`kingside ${f.castling.kingside ?? 0}% · queenside ${f.castling.queenside ?? 0}% · none ${f.castling.none ?? 0}%`} />
        <View style={{ gap: space(1.5) }}>
          <Text style={font.tiny}>Endgames ({f.endgame_reached_pct}% of games reach one)</Text>
          {f.endgames.slice(0, 4).map((e) => (
            <View key={e.type} style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
              <Text style={[font.small, { color: colors.ink }]}>{e.type}</Text>
              <Text style={font.small}>
                {e.games} games · {e.score_pct ?? '—'}% score
              </Text>
            </View>
          ))}
        </View>
        <Row label="Time trouble" value={`${f.time_trouble_pct}% of games${f.time_trouble_score_pct != null ? ` (you score ${f.time_trouble_score_pct}% in them)` : ''}`} />
      </View>
    </Card>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <View style={{ gap: 2 }}>
      <Text style={font.tiny}>{label}</Text>
      <Text style={[font.body, { fontWeight: '600' }]}>{value}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  speed: { borderWidth: 1, borderColor: 'rgba(255,255,255,0.3)', borderRadius: 999, paddingHorizontal: 14, minHeight: 36, justifyContent: 'center' },
  row: { flexDirection: 'row', gap: space(4), alignItems: 'flex-start' },
  chip: { paddingHorizontal: space(3), paddingVertical: space(1.5), borderRadius: 999, borderWidth: 1, borderColor: colors.line },
  chipOn: { backgroundColor: colors.lime, borderColor: colors.lime },
  heroLeft: { width: 420, backgroundColor: colors.sidebar, padding: space(6), gap: space(2) },
  trait: { flexDirection: 'row', alignItems: 'center', gap: space(2), paddingHorizontal: space(3), paddingVertical: space(2), borderRadius: radius.md },
  fenInput: {
    flex: 1,
    minWidth: 0,
    borderWidth: 1,
    borderColor: colors.line,
    borderRadius: radius.md,
    paddingHorizontal: space(3),
    paddingVertical: space(2.5),
    fontFamily: sans, fontSize: 13,
    color: colors.ink,
    backgroundColor: colors.bg,
  },
  statusBox: { flexDirection: 'row', alignItems: 'center', gap: space(3), padding: space(3.5), borderRadius: radius.md, backgroundColor: colors.limeSoft },
  barTrack: { height: 8, borderRadius: 4, backgroundColor: colors.neutralSoft, overflow: 'hidden' },
  bar: { height: 8, borderRadius: 4 },
  focus: { gap: 3, padding: space(3.5), borderRadius: radius.md, borderWidth: 1, borderColor: colors.line },
  opening: { gap: space(1.5), padding: space(3.5), borderRadius: radius.md, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.card },
});
