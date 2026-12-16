import { useQuery } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useState } from 'react';
import { Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import { Board } from '@/components/Board';
import { NeedsPlayer } from '@/components/NeedsPlayer';
import { Card, Empty, ErrorBox, Loading, Screen, Segmented } from '@/components/ui';
import { api, type Color, type RepertoireDeviation, type RepertoireGame, type RepertoireSurprise } from '@/lib/api';
import { usePlayer } from '@/lib/player';
import { TrainNav } from '@/components/SectionNav';
import { colors, font, radius, space, sans } from '@/lib/theme';

const RECENT = [
  { label: 'Last 20', value: '20' },
  { label: 'Last 30', value: '30' },
  { label: 'Last 50', value: '50' },
];

const openGame = (id: number, ply?: number | null) =>
  router.push({ pathname: '/game', params: { id: String(id), ...(ply ? { ply: String(ply) } : {}) } });

export default function RepertoireCheck() {
  const { username } = usePlayer();
  const [recent, setRecent] = useState('30');
  const q = useQuery({
    queryKey: ['repertoire', username, recent],
    queryFn: () => api.repertoire(username!, Number(recent)),
    enabled: !!username,
  });
  if (!username) return <NeedsPlayer />;

  const r = q.data;
  return (
    <Screen title="Repertoire" highlight="check." subtitle="Did your recent games stick to the opening moves you usually play?">
      <TrainNav current="repertoire" />
      <Card>
        <Text style={font.h2}>Did you stick to your lines?</Text>
        <Text style={[font.small, { marginTop: space(1), marginBottom: space(3) }]}>
          Your usual moves are learned from your older games: a move counts as usual when you played it in at least half of
          4 or more games from that position. Your most recent games are then checked against them, for the first 12 moves.
        </Text>
        <Segmented options={RECENT} value={recent} onChange={setRecent} />
      </Card>

      {q.isLoading && <Loading label="Checking your recent games…" />}
      {q.error && <ErrorBox error={q.error} />}
      {r && !r.enough_games && (
        <Empty
          title="Not enough games yet"
          body={`The check needs at least ${r.needed} games (${r.reference_games} imported) so the older ones can show your usual moves.`}
        />
      )}

      {r?.enough_games && r.summary && r.lines && (
        <>
          <Card>
            <Text style={font.h2}>Your last {r.recent_games} games</Text>
            <Text style={[font.small, { marginTop: space(1) }]}>
              Compared with your usual moves from {r.reference_games} earlier games. On average you stayed in your lines for{' '}
              {r.summary.avg_moves_in_book} moves.
            </Text>
            <View style={styles.tiles}>
              <Tile n={r.summary.you_left} label="You left your line first" tint={colors.warn} />
              <Tile n={r.summary.opponent_left} label="Opponent surprised you" tint={colors.accent} />
              <Tile n={r.summary.book_ended} label="Your usual line ran out" tint={colors.muted} />
              <Tile n={r.summary.stayed} label="Stayed in line all 12 moves" tint={colors.good} />
            </View>
          </Card>

          <Card>
            <Text style={font.h2}>Your usual lines</Text>
            {(['white', 'black'] as Color[]).map((c) => (
              <View key={c} style={{ marginTop: space(2) }}>
                <Text style={[font.small, { fontWeight: '700' }]}>
                  As {c} · {r.lines![c].positions} positions with a usual move
                </Text>
                <Text style={font.mono}>{r.lines![c].text || '(no move played often enough yet)'}</Text>
              </View>
            ))}
          </Card>

          <Text style={[font.h2, { marginTop: space(2) }]}>Where you left your lines</Text>
          {r.deviations!.length === 0 ? (
            <Empty title="You stuck to your usual moves" body="None of the recent games left your lines by your own choice." />
          ) : (
            r.deviations!.map((d) => <DeviationCard key={`${d.color}-${d.fen}`} d={d} />)
          )}

          {r.surprises!.length > 0 && (
            <>
              <Text style={[font.h2, { marginTop: space(2) }]}>Moves you hadn't met before</Text>
              <Card>
                {r.surprises!.map((s) => (
                  <SurpriseRow key={`${s.color}-${s.fen}-${s.san}`} s={s} />
                ))}
              </Card>
            </>
          )}

          <Text style={[font.h2, { marginTop: space(2) }]}>Game by game</Text>
          <Card>
            {r.games!.map((g) => (
              <GameRow key={g.game_id} g={g} />
            ))}
          </Card>
        </>
      )}
    </Screen>
  );
}

function Tile({ n, label, tint }: { n: number; label: string; tint: string }) {
  return (
    <View style={styles.tile}>
      <Text style={[styles.tileN, { color: tint }]}>{n}</Text>
      <Text style={font.tiny}>{label}</Text>
    </View>
  );
}

function pct(x: number | null | undefined) {
  return x === null || x === undefined ? '–' : `${x}%`;
}

function DeviationCard({ d }: { d: RepertoireDeviation }) {
  const { width } = useWindowDimensions();
  const top = d.played[0];
  const arrows = [
    { from: d.usual_uci.slice(0, 2), to: d.usual_uci.slice(2, 4), color: colors.boardGood },
    ...(top ? [{ from: top.uci.slice(0, 2), to: top.uci.slice(2, 4), color: colors.mistake }] : []),
  ];
  const res = d.recent_results;
  return (
    <Card>
      <View style={[styles.devWrap, width >= 760 && { flexDirection: 'row' }]}>
        <Board fen={d.fen} size={Math.min(240, width - 66)} orientation={d.color} arrows={arrows} />
        <View style={[{ gap: space(1.5) }, width >= 760 && { flex: 1, minWidth: 240 }]}>
          <Text style={[font.body, { fontWeight: '700' }]}>
            As {d.color}: {d.played.map((p) => p.san).join(' / ')} instead of {d.move_label}
          </Text>
          <Text style={font.small}>
            You played {d.usual_san} here in {d.usual_share_pct}% of {d.position_games} earlier games. Recently you chose{' '}
            {d.played.map((p) => `${p.san} (${p.times}×)`).join(', ')}, scoring {res.win ?? 0}W {res.draw ?? 0}D {res.loss ?? 0}L.
          </Text>
          <Text style={font.small}>
            Earlier score with {d.usual_san}: {pct(d.usual_stats.score_pct)} over {d.usual_stats.games} games
            {d.other_stats ? ` · with other moves: ${pct(d.other_stats.score_pct)} over ${d.other_stats.games}` : ''}.
          </Text>
          {d.avg_win_pct_loss !== null && (
            <Text style={font.small}>
              The engine rates the new move{d.played.length > 1 ? 's' : ''} as costing {d.avg_win_pct_loss} points of win chance on
              average.
            </Text>
          )}
          <Text style={[font.tiny, { color: colors.muted }]}>Green arrow: your usual move. Orange: what you played.</Text>
          <View style={styles.links}>
            {d.game_ids.slice(0, 4).map((id, i) => (
              <Pressable key={id} onPress={() => openGame(id, d.ply)} accessibilityRole="link" style={styles.link}>
                <Text style={styles.linkText}>Game {i + 1}</Text>
              </Pressable>
            ))}
          </View>
        </View>
      </View>
    </Card>
  );
}

function SurpriseRow({ s }: { s: RepertoireSurprise }) {
  return (
    <Pressable onPress={() => openGame(s.game_ids[0], s.ply)} accessibilityRole="link" style={styles.row}>
      <Text style={[font.body, { fontWeight: '600', width: 96 }]}>{s.move_label}</Text>
      <Text style={[font.small, { flex: 1 }]}>
        As {s.color} · {s.times} game{s.times > 1 ? 's' : ''} · you scored {pct(s.stats.score_pct)}
      </Text>
      <Text style={styles.linkText}>Open</Text>
    </Pressable>
  );
}

const LEFT: Record<string, { text: (g: RepertoireGame) => string; color: string }> = {
  you: { text: (g) => `You left at ${g.move_label} (usual ${g.book_san})`, color: colors.mistake },
  opponent: { text: (g) => `They surprised you with ${g.move_label}`, color: colors.accent },
  book_end: { text: (g) => `Your usual line ran out at ${g.move_label}`, color: colors.muted },
  stayed: { text: () => 'Stayed in your line for 12 moves', color: colors.good },
};

function GameRow({ g }: { g: RepertoireGame }) {
  const l = LEFT[g.left_by ?? 'stayed'];
  const resColor = g.result === 'win' ? colors.good : g.result === 'loss' ? colors.bad : colors.muted;
  return (
    <Pressable onPress={() => openGame(g.game_id, g.ply)} accessibilityRole="link" style={styles.row}>
      <View style={[styles.dot, { backgroundColor: l.color }]} />
      <View style={{ flex: 1, minWidth: 0 }}>
        <Text style={[font.small, { color: colors.ink }]} numberOfLines={2}>
          {l.text(g)}
        </Text>
        <Text style={font.tiny} numberOfLines={1}>
          {g.played_at.slice(0, 10)} · as {g.color} vs {g.opponent} · {g.opening_name ?? 'Unknown opening'}
        </Text>
      </View>
      <Text style={[font.small, { fontWeight: '700', color: resColor, width: 44, textAlign: 'right' }]}>{g.result}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  tiles: { flexDirection: 'row', flexWrap: 'wrap', gap: space(2), marginTop: space(3) },
  tile: {
    flexGrow: 1,
    flexBasis: 130,
    padding: space(3),
    borderRadius: radius.md,
    backgroundColor: colors.bg,
    gap: space(1),
  },
  tileN: { fontFamily: sans, fontSize: 28, fontWeight: '700' },
  devWrap: { gap: space(4) },
  links: { flexDirection: 'row', flexWrap: 'wrap', gap: space(2), marginTop: space(1) },
  link: { minHeight: 40, justifyContent: 'center', paddingHorizontal: space(3.5), borderRadius: radius.sm, borderWidth: 1, borderColor: colors.line },
  linkText: { color: colors.accent, fontWeight: '600', fontFamily: sans, fontSize: 13 },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space(2),
    minHeight: 52,
    paddingVertical: space(2),
    borderBottomWidth: 1,
    borderBottomColor: colors.line,
  },
  dot: { width: 10, height: 10, borderRadius: 5 },
});
