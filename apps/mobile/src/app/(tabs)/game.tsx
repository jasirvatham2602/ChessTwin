import { useQuery } from '@tanstack/react-query';
import { Chess } from 'chess.js';
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Linking, Platform, Pressable, ScrollView, StyleSheet, Text, useWindowDimensions, View, type ScrollViewInstance } from 'react-native';

import { Board } from '@/components/Board';
import { EvalGraph } from '@/components/EvalGraph';
import { Button, Card, ErrorBox, Icon, Loading, Screen, Tag, usePhone } from '@/components/ui';
import { api, type Color, type GameDetail, type MoveRow } from '@/lib/api';
import { fmtClock, fmtEval, hovered } from '@/lib/format';
import { usePlayer } from '@/lib/player';
import { colors, font, moveLabel, radius, space } from '@/lib/theme';

const START = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq -';
const STRUCTURE: Record<string, string> = {
  closed: 'a closed center',
  semi_open: 'a semi-open center',
  open: 'an open center',
  opposite_castling: 'opposite-side castling',
};

/** The player's chance of winning (0-100) after a move, from a White-POV eval (Lichess's curve). */
function winFor(m: MoveRow | undefined, color: Color): number | null {
  if (!m) return 50;
  const cp = m.mate_after != null ? Math.sign(m.mate_after) * 1000 : m.eval_after_cp;
  if (cp == null) return null;
  const c = Math.max(-1000, Math.min(1000, cp)) * (color === 'white' ? 1 : -1);
  return 50 + 50 * (2 / (1 + Math.exp(-0.00368208 * c)) - 1);
}

function moveNo(ply: number) {
  return `${Math.ceil(ply / 2)}${ply % 2 ? '.' : '...'}`;
}

function sanOf(fenBefore: string, uci: string | null): string | null {
  if (!uci) return null;
  try {
    const c = new Chess(fenBefore.split(' ').length === 4 ? `${fenBefore} 0 1` : fenBefore);
    return c.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] as 'q' | undefined }).san;
  } catch {
    return null;
  }
}

const QUALITY_INK = { good: colors.good, neutral: colors.muted, warn: colors.warn, bad: colors.bad };
type Quality = { label: string; tone: 'good' | 'neutral' | 'warn' | 'bad' };
function quality(m: MoveRow): Quality | null {
  if (!m.by_player || m.win_pct_loss == null) return null;
  const l = moveLabel(m.win_pct_loss);
  if (l === 'blunder') return { label: 'Blunder', tone: 'bad' };
  if (l === 'mistake') return { label: 'Mistake', tone: 'bad' };
  if (l === 'inaccuracy') return { label: 'Inaccuracy', tone: 'warn' };
  return m.win_pct_loss < 2 ? { label: 'Good', tone: 'good' } : { label: 'OK', tone: 'neutral' };
}

export default function GameReview() {
  const { id, ply } = useLocalSearchParams<{ id: string; ply?: string }>();
  const { username } = usePlayer();
  const q = useQuery({ queryKey: ['game', username, id], queryFn: () => api.game(username!, Number(id)), enabled: !!username && !!id });
  if (q.isLoading)
    return (
      <Screen back title="Game review">
        <Loading label="Loading game…" />
      </Screen>
    );
  if (q.error)
    return (
      <Screen back>
        <ErrorBox error={q.error} onRetry={() => q.refetch()} />
      </Screen>
    );
  if (!q.data) return null;
  return <Review key={`${id}-${ply}`} game={q.data} startPly={ply ? Number(ply) : 0} />;
}

function Review({ game, startPly }: { game: GameDetail; startPly: number }) {
  const n = game.moves.length;
  const costliest = useMemo(
    () =>
      game.moves
        .filter((m) => m.by_player && (m.win_pct_loss ?? 0) >= 10)
        .sort((a, b) => (b.win_pct_loss ?? 0) - (a.win_pct_loss ?? 0))
        .slice(0, 3),
    [game.moves],
  );
  const [ply, setPly] = useState(Math.max(0, Math.min(startPly || costliest[0]?.ply || 0, n)));
  const [playing, setPlaying] = useState(false);
  const { width } = useWindowDimensions();
  const three = width >= 1640;
  const two = width >= 1000;
  const boardSize = Math.min(two ? 420 : width - 32, 480);
  const current: MoveRow | undefined = game.moves[ply - 1];

  useEffect(() => {
    if (Platform.OS !== 'web') return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'ArrowLeft') setPly((p) => Math.max(0, p - 1));
      if (e.key === 'ArrowRight') setPly((p) => Math.min(n, p + 1));
      if (e.key === 'Home') setPly(0);
      if (e.key === 'End') setPly(n);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [n]);
  useEffect(() => {
    if (!playing) return;
    if (ply >= n) return setPlaying(false);
    const t = setTimeout(() => setPly((p) => p + 1), 800);
    return () => clearTimeout(t);
  }, [playing, ply, n]);

  const platform = (game.url ?? '').includes('chess.com') ? 'Chess.com' : 'Lichess';
  const result = game.result === 'win' ? 'Won' : game.result === 'loss' ? 'Lost' : 'Drew';
  const subtitle = [
    platform,
    game.speed[0].toUpperCase() + game.speed.slice(1),
    new Date(game.played_at).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' }),
    game.player_rating && game.opp_rating ? `${game.player_rating} vs ${game.opp_rating}` : null,
    `${result} as ${game.color} vs ${game.opp_name}`,
    game.opening_name,
  ]
    .filter(Boolean)
    .join(' · ');

  const boardCol = (
    <View style={{ gap: space(3), width: boardSize }}>
      <Board fen={current?.fen_after ?? START} size={boardSize} orientation={game.color} lastMove={current?.uci} />
      <View style={styles.nav}>
        <Text style={[font.body, { fontWeight: '700', flex: 1, minWidth: 0 }]} numberOfLines={1}>{current ? `${moveNo(current.ply)}${current.san}` : 'Start'}</Text>
        <NavButton icon="chevrons-left" onPress={() => setPly(0)} label="First move" />
        <NavButton icon="chevron-left" onPress={() => setPly(Math.max(0, ply - 1))} label="Previous move" />
        <NavButton icon={playing ? 'pause' : 'play'} onPress={() => setPlaying(!playing)} label={playing ? 'Pause' : 'Play'} />
        <NavButton icon="chevron-right" onPress={() => setPly(Math.min(n, ply + 1))} label="Next move" />
        <NavButton icon="chevrons-right" onPress={() => setPly(n)} label="Last move" />
      </View>
      {game.has_evals && (
        <Card style={{ padding: space(4) }}>
          <Text style={[font.h2, { fontSize: 16, marginBottom: space(1) }]}>Your win chance</Text>
          <Text style={[font.tiny, { marginBottom: space(2) }]}>Above the middle line you're better. Tap the graph to jump to a move.</Text>
          <EvalGraph moves={game.moves} width={boardSize - space(8) - 2} height={120} playerColor={game.color} ply={ply} onSelect={setPly} />
        </Card>
      )}
    </View>
  );

  const middle = (
    <View style={two ? { flex: 1, gap: space(3), minWidth: 320 } : { gap: space(3) }}>
      <MoveTable game={game} ply={ply} onSelect={setPly} />
      <WhyCostly game={game} m={current} costliest={costliest} onSelect={setPly} />
    </View>
  );

  const side = (
    <View style={two ? { gap: space(3), width: three ? 340 : undefined, flex: three ? undefined : 1, minWidth: 300 } : { gap: space(3) }}>
      <CoachBox game={game} m={current} />
      <NextInPlan />
      {(game.url ?? game.lichess_url) ? (
        <Button title={`Open on ${platform}`} kind="secondary" icon="external-link" onPress={() => Linking.openURL(game.url ?? game.lichess_url)} />
      ) : null}
    </View>
  );

  return (
    <Screen back title="Game review" subtitle={subtitle}>
      {!game.has_evals && (
        <Card>
          <Text style={font.small}>This game has no engine analysis yet, so moves aren't graded. Use the player menu (top left) to analyze your games with Stockfish.</Text>
        </Card>
      )}
      {three ? (
        <View style={styles.row}>
          {boardCol}
          {middle}
          {side}
        </View>
      ) : two ? (
        <>
          <View style={styles.row}>
            {boardCol}
            {middle}
          </View>
          <View style={[styles.row, { flexWrap: 'wrap' }]}>{side}</View>
        </>
      ) : (
        <View style={{ gap: space(4) }}>
          {boardCol}
          {middle}
          {side}
        </View>
      )}
    </Screen>
  );
}

function NavButton({ icon, onPress, label }: { icon: React.ComponentProps<typeof Icon>['name']; onPress: () => void; label: string }) {
  return (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={label} style={(st) => [styles.navBtn, st.pressed && { backgroundColor: colors.limeSoft }, hovered(st) && { backgroundColor: colors.bg }]}>
      <Icon name={icon} size={17} />
    </Pressable>
  );
}

function MoveTable({ game, ply, onSelect }: { game: GameDetail; ply: number; onSelect: (p: number) => void }) {
  const scroller = useRef<ScrollViewInstance>(null);
  const phone = usePhone();
  const rowH = phone ? 46 : 40;
  useEffect(() => {
    scroller.current?.scrollTo({ y: Math.max(0, (Math.ceil(ply / 2) - 3) * rowH), animated: true });
  }, [ply]);
  const rows = [];
  for (let i = 0; i < game.moves.length; i += 2) {
    const w = game.moves[i];
    const b = game.moves[i + 1];
    const mine = game.color === 'white' ? w : b;
    const last = b ?? w;
    const q = mine ? quality(mine) : null;
    const active = ply === i + 1 || ply === i + 2;
    const prevWin = winFor(game.moves[(mine?.ply ?? 1) - 2], game.color);
    const curWin = mine ? winFor(mine, game.color) : null;
    const bad = q?.tone === 'bad';
    const evalText =
      bad && prevWin != null && curWin != null
        ? `${Math.round(prevWin)}% → ${Math.round(curWin)}%`
        : last.mate_after != null
          ? `mate ${Math.abs(last.mate_after)}`
          : last.eval_after_cp != null
            ? fmtEval(last.eval_after_cp)
            : '';
    rows.push(
      <View key={i} style={[styles.tRow, phone && styles.tRowPhone, { height: rowH }, active && { backgroundColor: colors.limeSoft }, bad && !active && { backgroundColor: '#FFF6F4' }]}>
        <Text style={[font.small, { width: phone ? 24 : 34 }]}>{i / 2 + 1}</Text>
        <MoveCell m={w} active={ply === i + 1} onPress={() => onSelect(i + 1)} />
        {b ? <MoveCell m={b} active={ply === i + 2} onPress={() => onSelect(i + 2)} /> : <View style={{ flex: 1 }} />}
        {phone ? (
          <View style={{ width: 82 }}>
            <Text style={[font.tiny, { color: colors.ink, fontVariant: ['tabular-nums'] }]}>{evalText}</Text>
            {q && <Text style={[font.tiny, { color: QUALITY_INK[q.tone], fontWeight: '700', lineHeight: 15 }]}>{q.label}</Text>}
          </View>
        ) : (
          <>
            <Text style={[font.small, { width: 96, color: colors.ink, fontVariant: ['tabular-nums'] }]}>{evalText}</Text>
            <View style={{ width: 92, alignItems: 'flex-start' }}>{q && <Tag label={q.label} tone={q.tone} />}</View>
          </>
        )}
      </View>,
    );
  }
  return (
    <Card style={{ padding: 0, overflow: 'hidden' }}>
      <View style={[styles.tRow, styles.tHead, phone && styles.tRowPhone]}>
        <Text style={[font.tiny, { width: phone ? 24 : 34 }]}>#</Text>
        <Text style={[font.tiny, { flex: 1 }]}>White</Text>
        <Text style={[font.tiny, { flex: 1 }]}>Black</Text>
        {phone ? (
          <Text style={[font.tiny, { width: 82 }]}>Eval, grade</Text>
        ) : (
          <>
            <Text style={[font.tiny, { width: 96 }]}>Eval (White) / your win chance</Text>
            <Text style={[font.tiny, { width: 92 }]}>Your move</Text>
          </>
        )}
      </View>
      <ScrollView ref={scroller} style={{ maxHeight: rowH * 7 }} nestedScrollEnabled>
        {rows}
      </ScrollView>
    </Card>
  );
}

function MoveCell({ m, active, onPress }: { m: MoveRow; active: boolean; onPress: () => void }) {
  const l = m.by_player ? moveLabel(m.win_pct_loss) : null;
  const mark = l === 'blunder' ? '??' : l === 'mistake' ? '?' : l === 'inaccuracy' ? '?!' : '';
  return (
    <Pressable onPress={onPress} style={{ flex: 1, minWidth: 0, alignSelf: 'stretch', justifyContent: 'center' }} accessibilityRole="button">
      <Text
        style={[
          font.body,
          { fontWeight: m.by_player ? '700' : '400', color: l === 'blunder' || l === 'mistake' ? colors.bad : colors.ink },
          active && { textDecorationLine: 'underline' },
        ]}
      >
        {m.san}
        {mark}
      </Text>
    </Pressable>
  );
}

function WhyCostly({ game, m, costliest, onSelect }: { game: GameDetail; m: MoveRow | undefined; costliest: MoveRow[]; onSelect: (p: number) => void }) {
  const phone = usePhone();
  const graded = m && m.by_player && (m.win_pct_loss ?? 0) >= 5;
  if (!graded) {
    return (
      <Card title="Moments that cost you" icon="alert-circle" subtitle={costliest.length ? 'Pick one to see what went wrong.' : undefined}>
        {costliest.length === 0 ? (
          <Text style={font.small}>
            {game.has_evals ? 'No mistakes of 10+ win-chance points in this game. Nicely played.' : 'Moves are graded once the game has engine analysis.'}
          </Text>
        ) : (
          <View style={{ gap: space(2) }}>
            {costliest.map((c) => (
              <Pressable key={c.ply} onPress={() => onSelect(c.ply)} style={(st) => [styles.moment, hovered(st) && { borderColor: colors.lineStrong }]} accessibilityRole="button">
                <Text style={[font.body, { fontWeight: '700', color: colors.bad, width: 92 }]}>
                  {moveNo(c.ply)}
                  {c.san}
                </Text>
                <Text style={[font.small, { flex: 1 }]}>−{Math.round(c.win_pct_loss ?? 0)} win-chance points</Text>
                <Icon name="chevron-right" color={colors.faint} />
              </Pressable>
            ))}
          </View>
        )}
      </Card>
    );
  }
  const before = game.moves[m.ply - 2]?.fen_after ?? START;
  const best = sanOf(before, m.best_uci);
  const wBefore = winFor(game.moves[m.ply - 2], game.color);
  const wAfter = winFor(m, game.color);
  const expected = m.expected_mistake != null ? Math.round(m.expected_mistake * 100) : null;
  return (
    <Card style={{ padding: 0, overflow: 'hidden' }}>
      <View style={styles.whyHead}>
        <Icon name="alert-circle" color={colors.bad} />
        <Text style={[font.h2, { flexShrink: 1 }]}>
          Why {moveNo(m.ply)}
          {m.san} was costly
        </Text>
      </View>
      <View style={{ padding: space(phone ? 4 : 5), gap: space(4) }}>
        {best && best !== m.san && (
          <Reason icon="award" title={`Better was ${moveNo(m.ply)}${best}`}>
            The engine's choice in this position. You can replay it in a drill from the Train tab.
          </Reason>
        )}
        <Reason icon="trending-down" title={`Winning chance dropped ${Math.round(m.win_pct_loss ?? 0)} points`}>
          {wBefore != null && wAfter != null ? `From ${Math.round(wBefore)}% to ${Math.round(wAfter)}% for you.` : 'Measured from the engine evaluation before and after the move.'}
          {m.clock_cs != null ? ` You had ${fmtClock(m.clock_cs)} on the clock${m.time_pressure ? ', which counts as time trouble' : ''}.` : ''}
        </Reason>
        {(m.position_type || m.structure) && (
          <Reason icon="crosshair" title={m.position_type ? `Position type: ${m.position_type}` : `A position with ${STRUCTURE[m.structure!] ?? m.structure}`}>
            {expected != null
              ? `Players at your rating go wrong in positions like this about ${expected}% of the time${expected >= 20 ? ', so it was a hard one' : expected <= 8 ? ', so most would have found a safe move' : ''}.`
              : m.structure
                ? `It had ${STRUCTURE[m.structure] ?? m.structure}. Check your profile to see how you do in these positions overall.`
                : ''}
          </Reason>
        )}
        <HabitOrSlip fen={before} m={m} best={best} />
        {m.structure && (
          <Button
            title="Practice related positions"
            icon="play"
            full
            onPress={() => router.push({ pathname: '/drill', params: { dimension: 'structure', value: m.structure!, title: STRUCTURE[m.structure!] ?? m.structure! } })}
          />
        )}
      </View>
    </Card>
  );
}

/** Would the player's Chess twin have made this move too? A habit is worth studying; a slip is about focus or the clock. */
function HabitOrSlip({ fen, m, best }: { fen: string; m: MoveRow; best: string | null }) {
  const { username } = usePlayer();
  const full = fen.split(' ').length === 4 ? `${fen} 0 1` : fen;
  const q = useQuery({ queryKey: ['twin-predict', username, full], queryFn: () => api.twinPredict(username!, full), enabled: !!username, retry: false });
  if (!q.data || q.data.game_over) return null;
  const mine = q.data.moves.find((x) => x.san === m.san);
  const pct = mine?.pct ?? 0;
  const top = q.data.moves[0];
  const who = q.data.trained ? 'Your twin' : 'A typical player at your rating';
  const habit = pct >= 25;
  const slip = pct < 10;
  return (
    <Reason icon={habit ? 'repeat' : slip ? 'zap-off' : 'shuffle'} title={habit ? 'Habit, not a slip' : slip ? 'A slip, not a habit' : 'Partly a habit'}>
      {who} plays {m.san} here {pct}% of the time
      {habit
        ? `. This is how you tend to see these positions, so it's worth learning the idea behind ${best ?? 'the better move'}.`
        : slip
          ? `; it would rather play ${top?.san ?? '—'} (${top?.pct ?? 0}%). Probably a lapse in focus or time, not a gap in understanding.`
          : '. Sometimes you play it, sometimes not.'}
      {!q.data.trained ? ' Train your Chess twin for a personal answer.' : ''}
    </Reason>
  );
}

function Reason({ icon, title, children }: { icon: React.ComponentProps<typeof Icon>['name']; title: string; children: React.ReactNode }) {
  return (
    <View style={{ flexDirection: 'row', gap: space(3) }}>
      <Icon name={icon} size={20} color={colors.ink} />
      <View style={{ flex: 1, gap: 2 }}>
        <Text style={[font.body, { fontWeight: '700' }]}>{title}</Text>
        <Text style={font.small}>{children}</Text>
      </View>
    </View>
  );
}

function CoachBox({ game, m }: { game: GameDetail; m: MoveRow | undefined }) {
  const opening = game.opening_name?.split(':')[0];
  const qs = [
    game.result === 'loss' ? 'What should I work on?' : 'What are my strengths?',
    opening ? `Do I play the ${opening} well?` : 'How are my openings?',
    m?.time_pressure ? 'How do I handle time pressure?' : 'How are my endgames?',
  ];
  return (
    <Card title="Coach" icon="message-circle" subtitle="Answers come from your own games, with links to the evidence.">
      <View style={{ gap: space(2) }}>
        {qs.map((q) => (
          <Pressable key={q} onPress={() => router.push({ pathname: '/coach', params: { q } })} accessibilityRole="button" style={(st) => [styles.ask, hovered(st) && { backgroundColor: colors.lime }]}>
            <Text style={[font.body, { flex: 1, color: colors.limeInk }]}>{q}</Text>
            <Icon name="arrow-up-right" size={16} color={colors.limeInk} />
          </Pressable>
        ))}
      </View>
    </Card>
  );
}

function NextInPlan() {
  const { username } = usePlayer();
  const study = useQuery({ queryKey: ['study', username], queryFn: () => api.study(username!), enabled: !!username });
  const s = study.data;
  if (!s) return null;
  const review = s.review[0];
  const dp = s.drill_progress;
  return (
    <Card title="Next in your study plan" icon="book-open">
      <View style={{ gap: space(3) }}>
        {review && (
          <Pressable onPress={() => router.navigate('/study')} style={(st) => [styles.planItem, hovered(st) && { borderColor: colors.lineStrong }]} accessibilityRole="link">
            <Text style={font.tiny}>Opening review</Text>
            <Text style={[font.body, { fontWeight: '700' }]}>{review.title}</Text>
            <Text style={font.small} numberOfLines={2}>
              {review.action}
            </Text>
          </Pressable>
        )}
        <Pressable onPress={() => router.push('/drill')} style={(st) => [styles.planItem, hovered(st) && { borderColor: colors.lineStrong }]} accessibilityRole="link">
          <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
            <Text style={font.tiny}>Spaced repetition</Text>
            {dp.due > 0 && <Tag label="Due today" tone="bad" />}
          </View>
          <Text style={[font.body, { fontWeight: '700' }]}>{dp.due > 0 ? `${dp.due} positions to review` : `${s.drills_available} positions from your games`}</Text>
          <Text style={font.small}>
            {dp.practiced} practiced · {dp.mastered} mastered
          </Text>
        </Pressable>
        <Button title={dp.due > 0 ? 'Start review session' : 'Start a practice session'} icon="play" full onPress={() => router.push('/drill')} />
      </View>
    </Card>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', gap: space(4), alignItems: 'flex-start' },
  nav: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 0,
    paddingLeft: space(4),
    paddingRight: space(1),
    paddingVertical: 2,
    borderRadius: radius.md,
    backgroundColor: colors.card,
    borderWidth: 1,
    borderColor: colors.line,
  },
  navBtn: { width: 44, height: 44, borderRadius: radius.sm, alignItems: 'center', justifyContent: 'center' },
  tHead: { backgroundColor: colors.bg, borderBottomWidth: 1, borderBottomColor: colors.line, height: 36 },
  tRow: { flexDirection: 'row', alignItems: 'center', paddingHorizontal: space(4), gap: space(2) },
  tRowPhone: { paddingHorizontal: space(3) },
  whyHead: { flexDirection: 'row', alignItems: 'center', gap: space(2.5), paddingHorizontal: space(5), paddingVertical: space(3.5), backgroundColor: colors.bg, borderBottomWidth: 1, borderBottomColor: colors.line },
  moment: { flexDirection: 'row', alignItems: 'center', gap: space(3), padding: space(3), borderRadius: radius.md, borderWidth: 1, borderColor: colors.line },
  ask: { flexDirection: 'row', alignItems: 'center', gap: space(2), paddingHorizontal: space(3.5), paddingVertical: space(3), borderRadius: radius.md, backgroundColor: colors.limeSoft },
  planItem: { gap: 3, padding: space(3.5), borderRadius: radius.md, borderWidth: 1, borderColor: colors.line },
});
