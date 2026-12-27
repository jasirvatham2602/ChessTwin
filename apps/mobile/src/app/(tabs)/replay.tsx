import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { router, useFocusEffect, useLocalSearchParams } from 'expo-router';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Linking, Platform, Pressable, ScrollView, StyleSheet, Text, useWindowDimensions, View, type ScrollViewInstance } from 'react-native';

import { Board } from '@/components/Board';
import { PenBar, useMarks } from '@/components/BoardMarks';
import { NeedsPlayer } from '@/components/NeedsPlayer';
import { ClockBars, Fit, winChance, WinGraph } from '@/components/play/charts';
import { day, ENDED, RESULT, secs } from '@/components/play/format';
import { copyText, openIn, savePgn, SITES, type Site } from '@/components/play/pgn';
import { Button, Card, Empty, ErrorBox, Icon, Loading, Screen, Tag, type IconName } from '@/components/ui';
import { playApi, type MistakeCounts, type MoveLabel, type TwinGame, type TwinGameMove } from '@/lib/api-play';
import { fmtMs, plyOf, START_FEN, timeSpent } from '@/lib/clock';
import { fmtEval, hovered } from '@/lib/format';
import { usePlayer } from '@/lib/player';
import { colors, font, radius, space, WIDE } from '@/lib/theme';

const LABEL: Record<MoveLabel, { text: string; mark: string; tone: 'good' | 'neutral' | 'warn' | 'bad'; color: string }> = {
  best: { text: 'Best move', mark: '', tone: 'good', color: colors.good },
  good: { text: 'Good', mark: '', tone: 'neutral', color: colors.ink },
  inaccuracy: { text: 'Inaccuracy', mark: '?!', tone: 'warn', color: colors.warn },
  mistake: { text: 'Mistake', mark: '?', tone: 'bad', color: colors.mistake },
  blunder: { text: 'Blunder', mark: '??', tone: 'bad', color: colors.blunder },
};

export default function ReplayScreen() {
  const { id, analyze } = useLocalSearchParams<{ id?: string; analyze?: string }>();
  const { username } = usePlayer();
  const qc = useQueryClient();
  const gid = Number(id);
  const key = ['twin-game', username, gid];
  const q = useQuery({
    queryKey: key,
    queryFn: () => playApi.game(username!, gid),
    enabled: !!username && gid > 0,
    refetchInterval: (x) => (x.state.data?.analysis.status === 'running' ? 1500 : false),
  });
  const start = useMutation({
    mutationFn: () => playApi.analyze(username!, gid),
    onSuccess: (g) => qc.setQueryData(key, g),
  });
  const status = q.data?.analysis.status;
  // Asked for on the result sheet; or left running (asking again only makes sure the server still has it in line).
  const asked = useRef<number | null>(null);
  const mutate = start.mutate;
  useEffect(() => {
    if (!status || asked.current === gid) return;
    if (status === 'running' || (status === 'none' && analyze === '1')) {
      asked.current = gid;
      mutate();
    }
  }, [status, analyze, gid, mutate]);
  const was = useRef(status);
  useEffect(() => {
    if (was.current === 'running' && status === 'done') void qc.invalidateQueries({ queryKey: ['twin-games', username] });
    was.current = status;
  }, [status, qc, username]);

  if (!username) return <NeedsPlayer />;
  if (!(gid > 0))
    return (
      <Screen back>
        <Empty icon="film" title="No game chosen" body="Pick a finished game on the Play page." />
        <View style={{ alignItems: 'center' }}>
          <Button title="Go to Play" onPress={() => router.navigate('/play')} />
        </View>
      </Screen>
    );
  if (q.isLoading) return <Loading label="Loading game…" />;
  if (!q.data)
    return (
      <Screen back>
        <ErrorBox error={q.error ?? 'This game could not be loaded.'} onRetry={() => q.refetch()} />
      </Screen>
    );
  return <Replay key={gid} game={q.data} username={username} onAnalyze={() => start.mutate()} starting={start.isPending} startError={start.error} />;
}

function Replay({ game, username, onAnalyze, starting, startError }: { game: TwinGame; username: string; onAnalyze: () => void; starting: boolean; startError: unknown }) {
  const { width } = useWindowDimensions();
  const wide = width >= WIDE + 160;
  const { moves } = game;
  const n = moves.length;
  const done = game.analysis.status === 'done';
  const [ply, setPly] = useState(0);
  const [showBest, setShowBest] = useState(true);
  const go = useCallback((p: number) => setPly(Math.max(0, Math.min(n, p))), [n]);
  const startPly = plyOf(game.start_fen ?? START_FEN);
  const name = useCallback((m: TwinGameMove) => `${Math.floor((startPly + m.ply - 1) / 2) + 1}${(startPly + m.ply) % 2 ? '.' : '...'}`, [startPly]);

  // Arrow keys, while this page is the one shown (tabs stay mounted).
  useFocusEffect(
    useCallback(() => {
      if (Platform.OS !== 'web') return;
      const onKey = (e: KeyboardEvent) => {
        const t = e.target as HTMLElement | null;
        if (e.metaKey || e.ctrlKey || e.altKey || t?.closest?.('input, textarea, select')) return;
        if (e.key === 'ArrowLeft') setPly((p) => Math.max(0, p - 1));
        else if (e.key === 'ArrowRight') setPly((p) => Math.min(n, p + 1));
        else if (e.key === 'Home') setPly(0);
        else if (e.key === 'End') setPly(n);
        else return;
        e.preventDefault();
      };
      window.addEventListener('keydown', onKey);
      return () => window.removeEventListener('keydown', onKey);
    }, [n]),
  );

  const current: TwinGameMove | undefined = moves[ply - 1];
  const next: TwinGameMove | undefined = moves[ply];
  const fen = current?.fen_after ?? game.start_fen ?? START_FEN;
  const marks = useMarks(fen, `${username}:twin-${game.id}`);
  const best = done && showBest ? next?.best_uci : null;
  const arrows = useMemo(() => (best ? [{ from: best.slice(0, 2), to: best.slice(2, 4), color: colors.info }] : []), [best]);
  const turning = game.analysis.turning_point_ply;
  const spent = useMemo(() => timeSpent(moves.map((m) => m.clock_ms), game.time_control, game.start_fen), [moves, game.time_control, game.start_fen]);
  const r = RESULT[game.result];

  const board = (
    <Fit>
      {(w) => {
        const size = Math.floor(Math.min(w, 520) / 8) * 8;
        return (
          <View style={{ width: size, alignSelf: 'center', gap: space(2) }}>
            <Board sound fen={fen} size={size} orientation={game.color} lastMove={current?.uci ?? null} arrows={arrows} explain marks={marks} />
            <View style={styles.nav}>
              <Nav icon="chevrons-left" label="First position" onPress={() => go(0)} disabled={ply === 0} />
              <Nav icon="chevron-left" label="Previous move" onPress={() => go(ply - 1)} disabled={ply === 0} />
              <Text style={[font.body, { flex: 1, textAlign: 'center', fontWeight: '700' }]} numberOfLines={1} aria-live="polite">
                {current ? `${name(current)} ${current.san}` : 'Start'}
              </Text>
              <Nav icon="chevron-right" label="Next move" onPress={() => go(ply + 1)} disabled={ply === n} />
              <Nav icon="chevrons-right" label="Last position" onPress={() => go(n)} disabled={ply === n} />
            </View>
            <PenBar marks={marks} />
          </View>
        );
      }}
    </Fit>
  );

  const detail = (
    <MoveDetail m={current} name={name} color={game.color} spent={current ? spent[current.ply - 1] : null} done={done} onBefore={(p) => { setShowBest(true); go(p); }} />
  );

  const summary = done ? (
    <Card title="How it went" icon="bar-chart-2">
      <View style={{ gap: space(4) }}>
        <View style={{ flexDirection: 'row', gap: space(3) }}>
          <Side title="You" accuracy={game.analysis.accuracy.player} counts={game.analysis.counts.player} />
          <Side title={game.opponent.name} accuracy={game.analysis.accuracy.opponent} counts={game.analysis.counts.opponent} />
        </View>
        <View style={{ gap: space(1.5) }}>
          <Text style={font.tiny}>Your win chance. Above the middle you stood better; tap to jump to a move.</Text>
          <Fit>{(w) => <WinGraph moves={moves} width={w} color={game.color} ply={ply} turning={turning} onSelect={go} />}</Fit>
        </View>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
          {turning != null && moves[turning - 1] && (
            <Button title={`Turning point: ${name(moves[turning - 1])} ${moves[turning - 1].san}`} icon="flag" kind="dark" onPress={() => go(turning)} />
          )}
          <Button title={showBest ? 'Hide best-move arrow' : 'Show best-move arrow'} icon={showBest ? 'eye-off' : 'eye'} kind="secondary" onPress={() => setShowBest(!showBest)} />
        </View>
      </View>
    </Card>
  ) : (
    <AnalyzeCard game={game} onAnalyze={onAnalyze} starting={starting} error={startError} />
  );

  const list = <MoveList moves={moves} ply={ply} startPly={startPly} spent={spent} onSelect={go} />;
  const clocks = game.time_control && spent.some((x) => x != null) ? <ClockUse game={game} spent={spent} ply={ply} name={name} onSelect={go} /> : null;
  const exportCard = <Export game={game} username={username} />;

  return (
    <Screen
      back
      title={`${r.label} vs ${game.opponent.name}`}
      subtitle={[
        `by ${ENDED[game.termination] ?? game.termination}`,
        `as ${game.color}`,
        game.time_control ?? 'no clock',
        game.source === 'second_chance' ? 'second chance' : game.opponent.kind === 'twin' && game.mode === 'best' ? 'best version' : null,
        day(game.created_at),
      ]
        .filter(Boolean)
        .join(' · ')}
    >
      {wide ? (
        <View style={styles.cols}>
          <View style={{ width: 480, gap: space(4) }}>
            {board}
            {detail}
            {clocks}
          </View>
          <View style={{ flex: 1, minWidth: 0, gap: space(4) }}>
            {summary}
            {list}
            {exportCard}
          </View>
        </View>
      ) : (
        <View style={{ gap: space(4) }}>
          {board}
          {detail}
          {summary}
          {list}
          {clocks}
          {exportCard}
        </View>
      )}
    </Screen>
  );
}

function Nav({ icon, label, onPress, disabled }: { icon: IconName; label: string; onPress: () => void; disabled?: boolean }) {
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled }}
      style={(st) => [styles.navBtn, (st.pressed || hovered(st)) && { backgroundColor: colors.neutralSoft }, disabled && { opacity: 0.3 }]}
    >
      <Icon name={icon} size={20} />
    </Pressable>
  );
}

function MoveDetail({ m, name, color, spent, done, onBefore }: {
  m: TwinGameMove | undefined;
  name: (m: TwinGameMove) => string;
  color: 'white' | 'black';
  spent: number | null;
  done: boolean;
  onBefore: (ply: number) => void;
}) {
  if (!m) return <Text style={font.small}>Use the arrows below the board{Platform.OS === 'web' ? ' or the arrow keys' : ''} to go through the game.</Text>;
  const l = m.label ? LABEL[m.label] : null;
  const better = m.best_san && m.label !== 'best' && m.best_uci !== m.uci;
  return (
    <View style={{ gap: space(2) }}>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2), alignItems: 'center' }}>
        {l && <Tag label={l.text} tone={l.tone} />}
        {done && m.eval_cp != null && (
          <Text style={[font.small, { color: colors.ink }]}>
            {m.mate != null ? (m.mate === 0 ? 'Checkmate' : `Mate in ${Math.abs(m.mate)} for ${m.mate > 0 ? 'White' : 'Black'}`) : `${fmtEval(m.eval_cp)} · your win chance ${Math.round(winChance(m.eval_cp, color))}%`}
          </Text>
        )}
        {m.win_pct_loss != null && m.win_pct_loss >= 5 && <Text style={[font.small, { color: colors.bad }]}>−{Math.round(m.win_pct_loss)} points</Text>}
        {spent != null && <Text style={font.small}>{secs(spent)} thought</Text>}
        {m.clock_ms != null && <Text style={font.small}>{fmtMs(m.clock_ms)} left</Text>}
      </View>
      {better && (
        <Pressable onPress={() => onBefore(m.ply - 1)} accessibilityRole="button" accessibilityLabel={`Show the better move ${m.best_san}`} style={{ flexDirection: 'row', gap: space(2), alignItems: 'center', minHeight: 32 }}>
          <Icon name="corner-up-left" size={15} color={colors.info} />
          <Text style={[font.small, { color: colors.info, fontWeight: '700' }]}>
            Better was {name(m)} {m.best_san}: see it on the board
          </Text>
        </Pressable>
      )}
    </View>
  );
}

function AnalyzeCard({ game, onAnalyze, starting, error }: { game: TwinGame; onAnalyze: () => void; starting: boolean; error: unknown }) {
  const a = game.analysis;
  if (a.status === 'running') {
    const pct = a.total ? Math.min(100, (100 * a.done) / a.total) : 0;
    return (
      <Card title="Stockfish is analyzing" icon="cpu">
        <View style={{ gap: space(2) }}>
          <View style={styles.track} accessibilityRole="progressbar" accessibilityValue={{ min: 0, max: 100, now: Math.round(pct) }}>
            <View style={[styles.bar, { width: `${Math.max(3, pct)}%` }]} />
          </View>
          <Text style={font.small} aria-live="polite">
            {a.done ? `${a.done} of ${a.total} moves.` : 'Waiting for its turn.'} You can go through the game meanwhile, or leave and come back.
          </Text>
        </View>
      </Card>
    );
  }
  return (
    <Card title="Analyze this game" icon="cpu" subtitle="Stockfish goes through every move: accuracy, mistakes, better moves and the turning point.">
      <View style={{ gap: space(3) }}>
        {a.status === 'error' && <Text style={[font.small, { color: colors.bad }]}>The analysis failed: {a.error ?? 'unknown error'}</Text>}
        {!!error && <Text style={[font.small, { color: colors.bad }]}>{error instanceof Error ? error.message : String(error)}</Text>}
        <Button title={starting ? 'Starting…' : a.status === 'error' || error ? 'Try again' : 'Analyze'} icon="play" full onPress={onAnalyze} disabled={starting || game.plies === 0} />
        <Text style={font.tiny}>Without it you can still go through the moves, see the clock use and export the game below.</Text>
      </View>
    </Card>
  );
}

function Side({ title, accuracy, counts }: { title: string; accuracy: number | null; counts: MistakeCounts }) {
  const row = (label: string, n: number, color: string) => (
    <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
      <Text style={font.small}>{label}</Text>
      <Text style={[font.small, { fontWeight: '800', color: n ? color : colors.muted, fontVariant: ['tabular-nums'] }]}>{n}</Text>
    </View>
  );
  return (
    <View style={styles.side}>
      <Text style={font.tiny} numberOfLines={1}>
        {title}
      </Text>
      <Text style={[font.title, { fontVariant: ['tabular-nums'] }]} accessibilityLabel={`${title}: accuracy ${accuracy == null ? 'unknown' : `${accuracy.toFixed(1)}%`}`}>
        {accuracy == null ? '—' : `${accuracy.toFixed(1)}%`}
      </Text>
      <Text style={[font.tiny, { marginBottom: space(1) }]}>accuracy</Text>
      {row('Inaccuracies', counts.inaccuracy, colors.warn)}
      {row('Mistakes', counts.mistake, colors.mistake)}
      {row('Blunders', counts.blunder, colors.blunder)}
    </View>
  );
}

function MoveList({ moves, ply, startPly, spent, onSelect }: { moves: TwinGameMove[]; ply: number; startPly: number; spent: (number | null)[]; onSelect: (ply: number) => void }) {
  const scroller = useRef<ScrollViewInstance>(null);
  const rowH = 44;
  const shift = startPly % 2; // a game that starts with Black to move has an empty first cell
  const cells: (TwinGameMove | null)[] = shift ? [null, ...moves] : moves;
  const row = Math.floor((ply - 1 + shift) / 2);
  useEffect(() => {
    scroller.current?.scrollTo({ y: Math.max(0, (row - 2) * rowH), animated: true });
  }, [row]);
  if (!moves.length) return null;
  const rows = [];
  for (let i = 0; i < cells.length; i += 2) {
    rows.push(
      <View key={i} style={[styles.mRow, { height: rowH }]}>
        <Text style={[font.small, { width: 32 }]}>{Math.floor(startPly / 2) + i / 2 + 1}.</Text>
        {[cells[i], cells[i + 1]].map((m, k) =>
          m ? (
            <Pressable
              key={k}
              onPress={() => onSelect(m.ply)}
              accessibilityRole="button"
              accessibilityLabel={`${m.san}${m.label ? `, ${LABEL[m.label].text}` : ''}${m.by_player ? ', your move' : ''}`}
              accessibilityState={{ selected: ply === m.ply }}
              style={(st) => [styles.mCell, hovered(st) && { backgroundColor: colors.neutralSoft }, ply === m.ply && { backgroundColor: colors.limeSoft }]}
            >
              <Text style={[font.body, { fontWeight: m.by_player ? '700' : '500', color: m.label ? LABEL[m.label].color : colors.ink }]} numberOfLines={1}>
                {m.san}
                {m.label ? LABEL[m.label].mark : ''}
              </Text>
              {spent[m.ply - 1] != null && <Text style={[font.tiny, { fontVariant: ['tabular-nums'] }]}>{secs(spent[m.ply - 1]!)}</Text>}
            </Pressable>
          ) : (
            <View key={k} style={{ flex: 1 }}>
              {i === 0 && k === 0 && shift ? <Text style={[font.body, { paddingHorizontal: space(2) }]}>…</Text> : null}
            </View>
          ),
        )}
      </View>,
    );
  }
  return (
    <Card title="Moves" icon="list">
      <ScrollView ref={scroller} style={{ maxHeight: rowH * 8 }} nestedScrollEnabled>
        {rows}
      </ScrollView>
    </Card>
  );
}

function ClockUse({ game, spent, ply, name, onSelect }: { game: TwinGame; spent: (number | null)[]; ply: number; name: (m: TwinGameMove) => string; onSelect: (ply: number) => void }) {
  const mine = game.moves.map((m) => m.by_player);
  const sum = (who: boolean) => {
    const xs = spent.filter((s, i): s is number => s != null && mine[i] === who);
    const total = xs.reduce((a, b) => a + b, 0);
    return xs.length ? `${secs(total)} in all, ${secs(total / xs.length)} a move` : '—';
  };
  let slow = -1;
  spent.forEach((s, i) => {
    if (mine[i] && s != null && (slow < 0 || s > (spent[slow] ?? 0))) slow = i;
  });
  return (
    <Card title="Clock use" icon="clock" subtitle="Time per move: you above the line, your opponent below. Tap to jump.">
      <View style={{ gap: space(2) }}>
        <Fit>{(w) => <ClockBars spent={spent} mine={mine} width={w} ply={ply} onSelect={onSelect} />}</Fit>
        <Text style={font.small}>You: {sum(true)}</Text>
        <Text style={font.small}>
          {game.opponent.name}: {sum(false)}
        </Text>
        {slow >= 0 && (
          <Pressable onPress={() => onSelect(slow + 1)} accessibilityRole="button" style={{ minHeight: 32, justifyContent: 'center' }}>
            <Text style={[font.small, { color: colors.accent, fontWeight: '700' }]}>
              Your longest think: {name(game.moves[slow])} {game.moves[slow].san} ({secs(spent[slow] ?? 0)})
            </Text>
          </Pressable>
        )}
      </View>
    </Card>
  );
}

function Export({ game, username }: { game: TwinGame; username: string }) {
  // Loaded ahead, so copying happens right on the tap (browsers refuse it later).
  const pgn = useQuery({ queryKey: ['twin-game-pgn', username, game.id], queryFn: () => playApi.pgn(username, game.id), staleTime: Infinity, retry: 2 });
  const [note, setNote] = useState<{ text: string; bad?: boolean; link?: string } | null>(null);
  const text = pgn.data;
  const web = Platform.OS === 'web';
  const file = `game-${game.id}-vs-${game.opponent.name.replace(/[^\w-]+/g, '-').slice(0, 40)}.pgn`;
  const act = async (f: () => Promise<void>) => {
    try {
      await f();
    } catch (e) {
      setNote({ text: e instanceof Error ? e.message : String(e), bad: true });
    }
  };
  const open = (site: Site) =>
    act(async () => {
      const s = SITES[site];
      const r = await openIn(site, text!);
      if (!web && !r.opened) return;
      setNote({
        text: `${r.copied ? (web ? 'PGN copied.' : 'Copy the PGN in the share sheet.') : 'Copying was blocked: use Copy or Download here first.'} ${r.opened ? '' : `The browser blocked the new tab; open ${s.name} with the link below. `}${s.steps}`,
        bad: !r.copied || !r.opened,
        link: r.opened ? undefined : s.url,
      });
    });
  return (
    <Card title="Export" icon="share" subtitle="Analyze it anywhere: the PGN includes the clock times.">
      <View style={{ gap: space(3) }}>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
          <Button
            title={web ? 'Copy PGN' : 'Share PGN'}
            icon="copy"
            kind="secondary"
            disabled={!text}
            onPress={() =>
              act(async () => {
                if (!web) return savePgn(text!, file);
                const ok = await copyText(text!);
                setNote(ok ? { text: 'PGN copied.' } : { text: 'Copying was blocked by the browser. Use Download instead.', bad: true });
              })
            }
          />
          {web && <Button title="Download .pgn" icon="download" kind="secondary" disabled={!text} onPress={() => act(() => savePgn(text!, file))} />}
          <Button title="Open in Lichess" icon="external-link" kind="secondary" disabled={!text} onPress={() => open('lichess')} />
          <Button title="Open in Chess.com" icon="external-link" kind="secondary" disabled={!text} onPress={() => open('chesscom')} />
        </View>
        {note ? (
          <View style={{ gap: space(1) }}>
            <Text style={[font.small, { color: note.bad ? colors.bad : colors.good }]} aria-live="polite">
              {note.text}
            </Text>
            {note.link && <Button title="Open the site" kind="link" onPress={() => Linking.openURL(note.link!)} />}
          </View>
        ) : (
          <Text style={font.tiny}>“Open in” copies the PGN and opens the site in a new tab: paste it there.</Text>
        )}
        {pgn.error && !text && <ErrorBox error={pgn.error} onRetry={() => pgn.refetch()} />}
      </View>
    </Card>
  );
}

const styles = StyleSheet.create({
  cols: { flexDirection: 'row', gap: space(5), alignItems: 'flex-start' },
  nav: { flexDirection: 'row', alignItems: 'center', padding: space(1), borderRadius: radius.md, backgroundColor: colors.card, borderWidth: 1, borderColor: colors.line },
  navBtn: { width: 48, height: 44, borderRadius: radius.sm, alignItems: 'center', justifyContent: 'center' },
  track: { height: 10, borderRadius: 5, backgroundColor: colors.neutralSoft, overflow: 'hidden' },
  bar: { height: 10, borderRadius: 5, backgroundColor: colors.accent },
  side: { flex: 1, minWidth: 0, padding: space(3), borderRadius: radius.md, backgroundColor: colors.bg },
  mRow: { flexDirection: 'row', alignItems: 'center', gap: space(1) },
  mCell: { flex: 1, height: 40, paddingHorizontal: space(2), borderRadius: radius.sm, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: space(1) },
});
