import { Studio } from '@/components/Studio';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Chess } from 'chess.js';
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useState, type ReactNode } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import { Board, PieceIcon } from '@/components/Board';
import { Dials, NEUTRAL } from '@/components/Dials';
import { GameWall } from '@/components/GameWall';
import { NeedsPlayer } from '@/components/NeedsPlayer';
import { day, ENDED, RESULT } from '@/components/play/format';
import { dropQueued, loadLive, loadPrefs, newId, retryQueued, saveLive, savePrefs, scope, useFlush, useLive, useQueue } from '@/components/play/store';
import { Button, Card, Chip, ErrorBox, Icon, Loading, Screen, Segmented, Tag } from '@/components/ui';
import { useAccount } from '@/lib/account';
import { api, type Color, type CustomTwin } from '@/lib/api';
import { extras, type OpeningCard } from '@/lib/api-extras';
import { playApi, type SecondChance, type TwinGameSummary } from '@/lib/api-play';
import { DEFAULT_TIME_CONTROL, newGame, speedOf, TIME_CONTROLS, type GameSetup, type Opponent, type Speed } from '@/lib/clock';
import { hovered } from '@/lib/format';
import { usePlayer } from '@/lib/player';
import { colors, font, radius, space, WIDE, sans } from '@/lib/theme';

const SPEEDS: { key: Speed; label: string }[] = [
  { key: 'bullet', label: 'Bullet' },
  { key: 'blitz', label: 'Blitz' },
  { key: 'rapid', label: 'Rapid' },
];
const ALL = Object.values(TIME_CONTROLS).flat();

export default function PlayScreen() {
  const { username } = usePlayer();
  const { user } = useAccount();
  if (!username) return <NeedsPlayer />;
  return <Play key={username} username={username} s={scope(user?.username ?? null, username)} />;
}

function Play({ username, s }: { username: string; s: string }) {
  const { width } = useWindowDimensions();
  const wide = width >= WIDE + 160;
  const qc = useQueryClient();
  const live = useLive(s);
  const [error, setError] = useState<string | null>(null);
  useFlush(s, username, () => {
    void qc.invalidateQueries({ queryKey: ['twin-games', username] });
    void qc.invalidateQueries({ queryKey: ['twin-games-stats', username] });
    void qc.invalidateQueries({ queryKey: ['second-chances', username] });
  });

  /** Starts a game, unless one is running already (then that one is shown). */
  const start = (setup: GameSetup) => {
    setError(null);
    const running = loadLive(s);
    try {
      saveLive(s, running ?? newGame(newId(), setup, Date.now()));
      router.navigate('/live');
    } catch {
      setError('This position could not be set up.');
    }
  };
  const [studio,setStudio]=useState(false);
  const switcher=<Segmented value={studio?'practice':'clock'} onChange={v=>setStudio(v==='practice')} options={[{label:'Twin studio',value:'practice'},{label:'Timed match',value:'clock'}]}/>;
  if(studio)return <Screen title="Twin studio">{switcher}<Studio username={username}/></Screen>;
  const resume = () => {
    const running = loadLive(s);
    if (running) saveLive(s, running); // this page plays it from now on
    router.navigate('/live');
  };

  return (
    <Screen title="Play">{switcher}
      {live && (
        <Card style={{ backgroundColor: colors.sidebar, borderColor: colors.sidebar }}>
          <View style={{ gap: space(3) }}>
            <View style={{ gap: 2 }}>
              <Text style={[font.h2, { color: colors.sidebarText }]}>You have a game running</Text>
              <Text style={[font.small, { color: colors.sidebarMuted }]}>
                vs {live.opponent.name} · {live.tc ?? 'no clock'} · {live.moves.length ? `move ${Math.floor(live.moves.length / 2) + 1}` : 'not started'}
                {live.clock?.since != null && live.clock.running === live.color ? '. Your clock is running.' : ''}
              </Text>
            </View>
            <Button title="Back to the game" icon="play" full onPress={resume} />
          </View>
        </Card>
      )}
      <Unsaved s={s} />
      {error && <ErrorBox error={error} />}
      {wide ? (
        <View style={styles.cols}>
          <View style={{ flex: 1.1, minWidth: 0, gap: space(4) }}>
            <Setup username={username} running={!!live} onStart={start} onResume={resume} />
          </View>
          <View style={{ flex: 1, minWidth: 0, gap: space(4) }}>
            <Past username={username} />
          </View>
        </View>
      ) : (
        <Setup username={username} running={!!live} onStart={start} onResume={resume} />
      )}
      <SecondChances username={username} running={!!live} onStart={start} />
      {!wide && <Past username={username} />}
      <Boards username={username} />
    </Screen>
  );
}

/* ------------------------------------------------------------------ a new game */

function Setup({ username, running, onStart, onResume }: { username: string; running: boolean; onStart: (g: GameSetup) => void; onResume: () => void }) {
  const { vs, fen, variant } = useLocalSearchParams<{ vs?: string; fen?: string; variant?: string }>();
  const [prefs] = useState(loadPrefs);
  const [opp, setOpp] = useState(vs ?? username);
  useEffect(() => {
    if (vs) setOpp(vs);
  }, [vs]);
  const [mode, setMode] = useState<GameSetup['mode']>(variant === 'anti' || variant === 'like' || variant === 'past' || variant === 'future' || variant === 'custom' || variant === 'best' ? variant : prefs.mode ?? 'like');
  const [color, setColor] = useState<Color | 'random'>(prefs.color ?? 'random');
  const [tc, setTc] = useState(prefs.tc && ALL.includes(prefs.tc) ? prefs.tc : DEFAULT_TIME_CONTROL);
  const [custom, setCustom] = useState<CustomTwin>(prefs.custom ?? NEUTRAL);
  const [more, setMore] = useState(false);
  const twin = useQuery({ queryKey: ['twin', username], queryFn: () => api.twin(username) });
  const twins = useQuery({ queryKey: ['twins'], queryFn: api.twins });
  const player = useQuery({ queryKey: ['player', username], queryFn: () => api.player(username), retry: false });
  const same = (a: string, b: string) => a.toLowerCase() === b.toLowerCase();
  const others = (twins.data ?? []).filter((t) => !same(t.handle, username));
  const other = others.find((t) => same(t.handle, opp));
  const mine = !other;
  const myName = player.data?.display_name ?? username.replace(/^[a-z]+:/, '');
  const model = twin.data?.model ?? null;
  const unavailable = twin.data && !twin.data.available;
  // A twin plays at the rating its player has with this much time on the clock.
  const bySpeed = Object.fromEntries(Object.entries(model?.speeds ?? {}).map(([k, v]) => [k, v.rating]));
  const ratingAt = (ratings: Record<string, number> | undefined, usual: number) => Math.round((tc !== 'none' && ratings?.[speedOf(tc)]) || usual);

  const library = useQuery({ queryKey: ['opening-library', username], queryFn: () => extras.openings(username), retry: false });
  const [opening, setOpening] = useState<string | null>(null);
  const play = () => {
    const chosen = library.data?.openings.find((o) => o.name === opening);
    const from = chosen ? afterMoves(chosen.moves) : fen;
    savePrefs({ mode, color, tc, custom });
    const opponent: Opponent = other
      ? { handle: other.handle, name: `${other.name}'s twin`.slice(0, 80), kind: 'twin', rating: ratingAt(other.ratings, other.rating) }
      : { handle: username, name: (model ? `${myName}'s twin` : 'Untrained twin').slice(0, 80), kind: 'twin', rating: model ? ratingAt(bySpeed, model.rating) : null };
    const variantName = { anti: 'Anti-Twin', past: 'Past Twin', future: 'Future Twin', custom: 'Custom Twin', like: '', best: '' }[mode];
    if (mode === 'custom' && opponent.rating !== null) opponent.rating = Math.max(600, Math.min(2800, opponent.rating + custom.rating));
    if (variantName) opponent.name = (variantName + ' · ' + (other?.name ?? myName)).slice(0, 80);
    onStart({
      color: color === 'random' ? (Math.random() < 0.5 ? 'white' : 'black') : color,
      opponent,
      mode,
      ...(mode === 'custom' ? { custom } : {}),
      tc,
      startFen: from ? (from.split(' ').length === 4 ? from + ' 0 1' : from) : null,
      source: 'play',
      sourceGameId: null,
    });
  };

  const variantOptions = [
    ['like', 'Mirror', 'Plays in the player’s style'],
    ['best', 'Best version', 'Favors the most likely moves'],
    ['anti', 'Anti-Twin', 'Targets your weakest positions'],
    ['past', 'Past Twin', 'Learns from earlier games'],
    ['future', 'Future Twin', 'Stronger, with fewer mistakes'],
    ['custom', 'Custom Twin', 'Set its level and habits yourself'],
  ] as const;
  const shown = more ? others : others.slice(0, 3);
  if (other && !shown.includes(other)) shown.push(other);
  return (
    <Card>
      <View style={{ gap: space(5) }}>
        <Group label="Opponent">
          <View style={{ gap: space(2) }} accessibilityRole="radiogroup">
            <OpponentRow
              icon="cpu"
              title="Your twin"
              detail={model ? `Plays like you · rated ${ratingAt(bySpeed, model.rating)}${tc !== 'none' && bySpeed[speedOf(tc)] ? ` in ${speedOf(tc)}` : ''}` : twin.data ? 'Not trained yet: plays like a typical player of your rating' : 'Plays like you'}
              on={mine}
              onPress={() => setOpp(username)}
            />
            {shown.map((t) => (
              <OpponentRow key={t.handle} icon="user" title={`${t.name}'s twin`} detail={`Rated ${ratingAt(t.ratings, t.rating)} · from ${t.games} games`} on={same(t.handle, opp)} onPress={() => setOpp(t.handle)} />
            ))}
            {others.length > shown.length && <Button title={`${others.length - shown.length} more twins`} kind="link" onPress={() => setMore(true)} />}
          </View>
        </Group>

        <Group label="Playing style">
          <View accessibilityRole="radiogroup" style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
            {variantOptions.map(([value, label, description]) => {
              const selected = mode === value;
              return (
                <Pressable key={value} accessibilityRole="radio" accessibilityState={{ checked: selected }}
                  onPress={() => setMode(value)}
                  style={({ pressed }) => ({
                    flexBasis: '46%', flexGrow: 1, padding: 12, borderRadius: 14,
                    borderWidth: 1, borderColor: selected ? colors.accent : colors.line,
                    backgroundColor: selected ? colors.accent : colors.bg, opacity: pressed ? 0.85 : 1,
                  })}>
                  <Text style={[font.h2, selected && { color: colors.onAccent }]}>{label}</Text>
                  <Text style={[font.tiny, { marginTop: 3 }, selected && { color: colors.onAccentSoft }]}>{description}</Text>
                </Pressable>
              );
            })}
          </View>
          {mode === 'custom' && (
            <View style={{ gap: space(2) }}>
              <Dials value={custom} onChange={setCustom} />
              <Text style={font.small}>
                {model || other
                  ? `Plays at about ${Math.max(600, Math.min(2800, (other ? ratingAt(other.ratings, other.rating) : ratingAt(bySpeed, model!.rating)) + custom.rating))}${tc !== 'none' ? ` in ${speedOf(tc)}` : ''}. That is an estimate: expect it to be off by up to a couple of hundred points.`
                  : 'Train your twin on My Twin first.'}
              </Text>
            </View>
          )}
        </Group>

        <Group label="Opening">
          {fen ? (
            <Text style={font.small}>The game starts from the position you picked.</Text>
          ) : (
            <OpeningPicker list={library.data?.openings ?? []} value={opening} onChange={setOpening} />
          )}
        </Group>
        <Group label="Time control">
          <View style={{ gap: space(2.5) }}>
            {SPEEDS.map((sp) => (
              <View key={sp.key} style={{ flexDirection: 'row', alignItems: 'center', gap: space(2) }}>
                <Text style={[font.small, { width: 46, fontWeight: '600' }]}>{sp.label}</Text>
                <View style={{ flex: 1, flexDirection: 'row', gap: space(1.5) }}>
                  {TIME_CONTROLS[sp.key].map((t) => (
                    <Tile key={t} on={tc === t} onPress={() => setTc(t)} label={`${sp.label}: ${t.replace('+', ' minutes plus ')} seconds a move`} compact>
                      <Text style={[styles.tileText, { fontVariant: ['tabular-nums'] }]}>{t}</Text>
                    </Tile>
                  ))}
                </View>
              </View>
            ))}
          </View>
        </Group>

        <Group label="You play">
          <View style={{ flexDirection: 'row', gap: space(2) }}>
            {(['white', 'random', 'black'] as const).map((c) => (
              <Tile key={c} on={color === c} onPress={() => setColor(c)} label={c === 'random' ? 'Random color' : `Play ${c}`}>
                <View style={{ height: 34, justifyContent: 'center' }}>{c === 'random' ? <Icon name="shuffle" size={22} /> : <PieceIcon piece={c === 'white' ? 'K' : 'k'} size={34} />}</View>
                <Text style={font.tiny}>{c === 'white' ? 'White' : c === 'black' ? 'Black' : 'Random'}</Text>
              </Tile>
            ))}
          </View>
        </Group>

        <Pressable
          onPress={running ? onResume : play}
          disabled={(!!unavailable || (mode === 'custom' && !model && !other)) && !running}
          accessibilityRole="button"
          accessibilityLabel={running ? 'Back to the running game' : `Play ${tc} against ${other ? `${other.name}'s twin` : 'your twin'}`}
          style={(st) => [styles.play, hovered(st) && { opacity: 0.92 }, (st.pressed || (unavailable && !running)) && { opacity: 0.6 }]}
        >
          <Icon name="play" size={22} color={colors.limeInk} />
          <Text style={styles.playText}>{running ? 'Back to your game' : `Play ${tc}`}</Text>
        </Pressable>
        {unavailable && <Text style={[font.small, { color: colors.bad }]}>The Chess twin isn't set up on this server, so there is nobody to play.</Text>}
        {!unavailable && <Text style={[font.tiny, { textAlign: 'center' }]}>No hints, no takebacks, no evaluation. The clock is real: it keeps running if you leave.</Text>}
      </View>
    </Card>
  );
}

/** The position after a line like "1. e4 e5 2. Nf3". */
function afterMoves(line: string) {
  const g = new Chess();
  line.split(/\s+/).filter((m) => !/^\d+\.+$/.test(m)).forEach((m) => g.move(m));
  return g.fen();
}

function OpeningPicker({ list, value, onChange }: { list: (OpeningCard & { chosen: boolean })[]; value: string | null; onChange: (v: string | null) => void }) {
  const [all, setAll] = useState(false);
  const mine = list.filter((o) => o.chosen);
  const shown = all ? list : [...mine, ...list.filter((o) => o.name === value && !o.chosen)];
  return (
    <View style={{ gap: space(2) }}>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: space(1.5) }}>
        <Chip label="From the first move" active={!value} onPress={() => onChange(null)} />
        {shown.map((o) => (
          <Chip key={o.name} label={o.name} active={o.name === value} onPress={() => onChange(o.name)} />
        ))}
        {!all && list.length > shown.length && <Chip label={mine.length ? 'More openings…' : 'Choose an opening…'} active={false} onPress={() => setAll(true)} />}
      </View>
      {!!value && <Text style={font.small}>Starts after {list.find((o) => o.name === value)?.moves}</Text>}
    </View>
  );
}

function Group({ label, children }: { label: string; children: ReactNode }) {
  return (
    <View style={{ gap: space(2) }}>
      <Text style={[font.small, { fontWeight: '700', color: colors.ink }]}>{label}</Text>
      {children}
    </View>
  );
}

function Tile({ on, onPress, label, compact, children }: { on: boolean; onPress: () => void; label: string; compact?: boolean; children: ReactNode }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="radio"
      accessibilityLabel={label}
      accessibilityState={{ checked: on }}
      aria-checked={on}
      style={(st) => [styles.tile, { paddingVertical: compact ? space(1) : space(2.5) }, on && styles.on, hovered(st) && !on && { borderColor: colors.faint }]}
    >
      {children}
    </Pressable>
  );
}

function OpponentRow({ icon, title, detail, on, onPress }: { icon: 'cpu' | 'user'; title: string; detail: string; on: boolean; onPress: () => void }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="radio"
      accessibilityLabel={`${title}. ${detail}`}
      accessibilityState={{ checked: on }}
      aria-checked={on}
      style={(st) => [styles.opp, on && styles.on, hovered(st) && !on && { borderColor: colors.faint }]}
    >
      <View style={styles.avatar}>
        <Icon name={icon} size={19} color={colors.accent} />
      </View>
      <View style={{ flex: 1, minWidth: 0 }}>
        <Text style={[font.body, { fontWeight: '700' }]} numberOfLines={1}>
          {title}
        </Text>
        <Text style={font.tiny} numberOfLines={2}>
          {detail}
        </Text>
      </View>
      <Icon name={on ? 'check-circle' : 'circle'} size={20} color={on ? colors.accent : colors.line} />
    </Pressable>
  );
}

/* ------------------------------------------------------------------ second chances */

function SecondChances({ username, running, onStart }: { username: string; running: boolean; onStart: (g: GameSetup) => void }) {
  const q = useQuery({ queryKey: ['second-chances', username], queryFn: () => playApi.secondChances(username, 12), staleTime: 300_000 });
  const [tc, setTc] = useState<string>('10+5');
  const twin = useQuery({ queryKey: ['twin', username], queryFn: () => api.twin(username) });
  if (!q.data && !q.error) return null;
  const go = (c: SecondChance) => {
    const rating = Math.max(400, Math.min(3200, Math.round(c.opponent_rating ?? twin.data?.model?.rating ?? 1500)));
    onStart({
      color: c.color,
      opponent: { handle: null, name: `Typical ${rating} player`, kind: 'rating', rating },
      mode: 'like',
      tc: tc === 'none' ? null : tc,
      startFen: c.fen,
      source: 'second_chance',
      sourceGameId: c.game_id,
    });
  };
  return (
    <Card title="Second chance" icon="rotate-ccw" subtitle="Your own games, right before the move that cost you. Play on against a typical player of that opponent's rating.">
      {q.error ? (
        <ErrorBox error={q.error} onRetry={() => q.refetch()} />
      ) : q.data!.length === 0 ? (
        <Text style={font.small}>Nothing here yet. Positions appear once your games have engine analysis.</Text>
      ) : (
        <View style={{ gap: space(3) }}>
          <Segmented
            options={[
              { label: '5+3', value: '5+3' },
              { label: '10+5', value: '10+5' },
              { label: 'No clock', value: 'none' },
            ]}
            value={tc}
            onChange={setTc}
          />
          <ScrollView horizontal showsHorizontalScrollIndicator contentContainerStyle={{ gap: space(3), paddingBottom: space(2) }}>
            {q.data!.map((c) => (
              <Chance key={`${c.game_id}-${c.ply}`} c={c} disabled={running} onPlay={() => go(c)} />
            ))}
          </ScrollView>
          {running && <Text style={font.tiny}>Finish your running game first.</Text>}
        </View>
      )}
    </Card>
  );
}

function Chance({ c, disabled, onPlay }: { c: SecondChance; disabled: boolean; onPlay: () => void }) {
  const pct = Math.round(c.win_pct_before);
  const stood = pct >= 65 ? `You were winning ${pct}%` : pct >= 55 ? `You were better (${pct}%)` : `You were level (${pct}%)`;
  const move = `${Math.ceil(c.ply / 2)}${c.ply % 2 ? '.' : '...'}${c.played_san}${c.loss >= 15 ? '??' : '?'}`;
  return (
    <View style={styles.chance}>
      <View style={{ alignSelf: 'center' }}>
        <Board fen={c.fen} size={200} orientation={c.color} />
      </View>
      <Text style={[font.small, { color: colors.ink }]}>
        {stood} vs {c.opponent}
        {c.opponent_rating ? ` (${c.opponent_rating})` : ''}, then <Text style={{ color: colors.bad, fontWeight: '700' }}>{move}</Text>
      </Text>
      <Text style={font.tiny} numberOfLines={2}>
        {[c.opening, day(c.played_at), c.result === 'loss' ? 'you lost' : c.result === 'draw' ? 'it was a draw' : null].filter(Boolean).join(' · ')}
      </Text>
      <View style={{ flex: 1 }} />
      <Button title="Play on" icon="play" full disabled={disabled} onPress={onPlay} />
    </View>
  );
}

/* ------------------------------------------------------------------ past games */

/** Finished games the server hasn't got yet. */
function Unsaved({ s }: { s: string }) {
  const queue = useQueue(s);
  const [armed, setArmed] = useState<string | null>(null);
  if (!queue.length) return null;
  const waiting = queue.filter((q) => !q.refused).length;
  return (
    <Card title={waiting ? 'Waiting to be saved' : 'Not saved'} icon="upload-cloud">
      <View style={{ gap: space(3) }}>
        {waiting > 0 && (
          <Text style={font.small}>
            {waiting} finished {waiting === 1 ? 'game is' : 'games are'} kept on this device and saved as soon as the server can be reached.
          </Text>
        )}
        {queue
          .filter((q) => q.refused)
          .map((q) => (
            <View key={q.game.client_id} style={{ gap: space(2) }}>
              <Text style={[font.small, { color: colors.bad }]}>
                {RESULT[q.game.result].label} vs {q.game.opponent.name}: {q.refused}
              </Text>
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
                <Button title="Try again" kind="secondary" icon="refresh-cw" onPress={() => retryQueued(s, q.game.client_id)} />
                <Button
                  title={armed === q.game.client_id ? 'Tap again to discard' : 'Discard'}
                  kind="secondary"
                  icon="trash-2"
                  onPress={() => (armed === q.game.client_id ? dropQueued(s, q.game.client_id) : setArmed(q.game.client_id))}
                />
              </View>
            </View>
          ))}
      </View>
    </Card>
  );
}

/** The same games as small boards: step through any of them here, or open one for the full review. */
function Boards({ username }: { username: string }) {
  const q = useQuery({ queryKey: ['twin-games', username, 'boards'], queryFn: () => extras.twinBoards(username) });
  if (!q.data?.length) return null;
  return (
    <Card title="Your games on the board" icon="grid" subtitle="Step through any game with its arrows or graph. Tap a board for the full review.">
      <GameWall games={q.data.map((g) => ({ ...g, key: String(g.id) }))} limit={8} missing="Open it to analyze" onOpen={(id) => router.navigate({ pathname: '/replay', params: { id, analyze: '1' } })} />
    </Card>
  );
}

function Past({ username }: { username: string }) {
  const games = useQuery({ queryKey: ['twin-games', username], queryFn: () => playApi.games(username) });
  const stats = useQuery({ queryKey: ['twin-games-stats', username], queryFn: () => playApi.stats(username) });
  const [all, setAll] = useState(false);
  const st = stats.data;
  const list = games.data ?? [];
  const shown = all ? list : list.slice(0, 8);
  return (
    <Card title="Your games here" icon="film" subtitle="Kept apart from your real games and statistics.">
      <View style={{ gap: space(3) }}>
        {st && st.total > 0 && (
          <View style={{ gap: space(2) }}>
            <View style={{ flexDirection: 'row', gap: space(2) }}>
              <Stat n={st.win} label="Won" color={colors.good} />
              <Stat n={st.draw} label="Drawn" color={colors.muted} />
              <Stat n={st.loss} label="Lost" color={colors.bad} />
              <Stat n={st.streak} label="Win streak" color={colors.accent} />
            </View>
            <Text style={font.tiny}>
              {SPEEDS.filter((x) => st.by_speed[x.key]?.total)
                .map((x) => `${x.label} ${st.by_speed[x.key]!.win}–${st.by_speed[x.key]!.draw}–${st.by_speed[x.key]!.loss}`)
                .join(' · ')}
            </Text>
          </View>
        )}
        {games.isLoading ? (
          <Loading label="Loading games…" />
        ) : games.error ? (
          <ErrorBox error={games.error} onRetry={() => games.refetch()} />
        ) : list.length === 0 ? (
          <Text style={font.small}>No games yet. Your finished games appear here, ready to analyze.</Text>
        ) : (
          <View>
            {shown.map((g) => (
              <PastRow key={g.id} g={g} username={username} />
            ))}
            {list.length > shown.length && <Button title={`Show all ${list.length}`} kind="link" onPress={() => setAll(true)} />}
          </View>
        )}
      </View>
    </Card>
  );
}

function Stat({ n, label, color }: { n: number; label: string; color: string }) {
  return (
    <View style={styles.stat} accessible accessibilityLabel={`${label}: ${n}`}>
      <Text style={[font.title, { color, fontVariant: ['tabular-nums'] }]}>{n}</Text>
      <Text style={font.tiny} numberOfLines={1}>
        {label}
      </Text>
    </View>
  );
}

function PastRow({ g, username }: { g: TwinGameSummary; username: string }) {
  const qc = useQueryClient();
  const [armed, setArmed] = useState(false);
  useEffect(() => {
    if (!armed) return;
    const t = setTimeout(() => setArmed(false), 4000);
    return () => clearTimeout(t);
  }, [armed]);
  const del = useMutation({
    mutationFn: () => playApi.remove(username, g.id),
    onSuccess: () => {
      qc.setQueryData<TwinGameSummary[]>(['twin-games', username], (l) => l?.filter((x) => x.id !== g.id));
      qc.removeQueries({ queryKey: ['twin-game', username, g.id] });
      for (const k of ['twin-games', 'twin-games-stats', 'second-chances']) void qc.invalidateQueries({ queryKey: [k, username] });
    },
    onSettled: () => setArmed(false),
  });
  const r = RESULT[g.result];
  const acc = g.analysis.accuracy.player;
  return (
    <View style={styles.past}>
      <Pressable
        onPress={() => router.navigate({ pathname: '/replay', params: { id: String(g.id) } })}
        accessibilityRole="link"
        accessibilityLabel={`${r.label} against ${g.opponent.name}, ${g.time_control ?? 'no clock'}. Open the analysis`}
        style={(st) => [styles.pastMain, hovered(st) && { backgroundColor: colors.neutralSoft }]}
      >
        <View style={{ width: 52 }}>
          <Tag label={r.label} tone={r.tone} />
        </View>
        <View style={{ flex: 1, minWidth: 0 }}>
          <Text style={[font.body, { fontWeight: '600' }]} numberOfLines={1}>
            {g.opponent.name}
          </Text>
          <Text style={[font.tiny, del.error ? { color: colors.bad } : null]} numberOfLines={1}>
            {del.error
              ? del.error.message
              : [g.time_control ?? 'no clock', g.source === 'second_chance' ? 'second chance' : null, ENDED[g.termination], acc != null ? `${Math.round(acc)}% accuracy` : g.analysis.status === 'running' ? 'analyzing…' : null, day(g.created_at)]
                  .filter(Boolean)
                  .join(' · ')}
          </Text>
        </View>
        <Icon name="chevron-right" size={18} color={colors.faint} />
      </Pressable>
      <Pressable
        onPress={() => (armed ? del.mutate() : setArmed(true))}
        disabled={del.isPending}
        accessibilityRole="button"
        accessibilityLabel={armed ? 'Tap again to delete this game' : 'Delete this game'}
        style={[styles.trash, armed && { backgroundColor: colors.badSoft }]}
      >
        {armed ? <Text style={[font.tiny, { color: colors.bad, fontWeight: '700' }]}>Delete?</Text> : <Icon name="trash-2" size={16} color={colors.faint} />}
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  cols: { flexDirection: 'row', gap: space(4), alignItems: 'flex-start' },
  opp: { flexDirection: 'row', alignItems: 'center', gap: space(3), padding: space(3), borderRadius: radius.md, borderWidth: 1.5, borderColor: colors.line, backgroundColor: colors.card },
  on: { borderColor: colors.accent, backgroundColor: colors.limeSoft },
  avatar: { width: 40, height: 40, borderRadius: 20, backgroundColor: colors.accentSoft, alignItems: 'center', justifyContent: 'center' },
  tile: { flex: 1, minWidth: 0, minHeight: 44, alignItems: 'center', justifyContent: 'center', borderRadius: radius.md, borderWidth: 1.5, borderColor: colors.line, backgroundColor: colors.card },
  tileText: { fontFamily: sans, fontSize: 15, lineHeight: 20, fontWeight: '700', color: colors.ink },
  play: { minHeight: 60, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: space(3), borderRadius: radius.lg, backgroundColor: colors.lime },
  playText: { fontFamily: sans, fontSize: 20, lineHeight: 26, fontWeight: '800', color: colors.limeInk },
  chance: { width: 228, gap: space(2), padding: space(3), borderRadius: radius.md, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.card },
  stat: { flex: 1, minWidth: 0, alignItems: 'center', paddingVertical: space(2), borderRadius: radius.md, backgroundColor: colors.bg },
  past: { flexDirection: 'row', alignItems: 'center', borderTopWidth: 1, borderTopColor: colors.line },
  pastMain: { flex: 1, minWidth: 0, flexDirection: 'row', alignItems: 'center', gap: space(2), paddingVertical: space(2.5), borderRadius: radius.sm },
  trash: { minWidth: 48, height: 44, borderRadius: radius.sm, alignItems: 'center', justifyContent: 'center' },
});
