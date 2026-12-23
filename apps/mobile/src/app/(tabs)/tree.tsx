import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import { Board } from '@/components/Board';
import { PenBar, useMarks } from '@/components/BoardMarks';
import { NeedsPlayer } from '@/components/NeedsPlayer';
import { Button, ConfidenceBadge, DeltaBar, Empty, ErrorBox, Loading, Screen, Segmented, fmtDelta, usePhone } from '@/components/ui';
import { api, type Color, type TreeChild } from '@/lib/api';
import { usePlayer } from '@/lib/player';
import { LinesNav } from '@/components/SectionNav';
import { colors, font, space } from '@/lib/theme';
import { fmtExit } from '@/lib/format';

const START = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq -';
const ARROW_COLORS = [colors.boardAccent, '#5B8DB8', '#9A7BB5'];

interface Step {
  san: string;
  uci: string;
  fen: string;
}

export default function TreeScreen() {
  const { username, days } = usePlayer();
  const [color, setColor] = useState<Color>('white');
  const [path, setPath] = useState<Step[]>([]);
  const { width } = useWindowDimensions();
  const wide = width >= 900;
  const boardSize = Math.min(wide ? 440 : width - 32, 520);

  const fen = path.length ? path[path.length - 1].fen : START;
  const q = useQuery({
    queryKey: ['tree', username, color, fen, days],
    queryFn: () => api.tree(username!, { color, fen, days }),
    enabled: !!username,
  });

  const marks = useMarks(fen);
  if (!username) return <NeedsPlayer />;

  const children = q.data?.children ?? [];
  const arrows = children.slice(0, 3).map((c, i) => ({ from: c.uci.slice(0, 2), to: c.uci.slice(2, 4), color: ARROW_COLORS[i] }));

  const board = (
    <View style={{ gap: space(2) }}>
      <Board sound fen={fen} size={boardSize} orientation={color} lastMove={path.at(-1)?.uci} arrows={arrows} marks={marks} />
      <PenBar marks={marks} width={boardSize} />
      <Text style={[font.mono, { maxWidth: boardSize }]}>{movetext(path) || 'Starting position'}</Text>
      <View style={{ flexDirection: 'row', gap: space(2) }}>
        <Button title="Back" kind="secondary" onPress={() => setPath(path.slice(0, -1))} disabled={!path.length} />
        <Button title="Start" kind="secondary" onPress={() => setPath([])} disabled={!path.length} />
      </View>
    </View>
  );

  const list = (
    <View style={wide ? { flex: 1, gap: space(2), minWidth: 300 } : { gap: space(2) }}>
      <Text style={font.h2}>
        {q.data ? `${q.data.games} games reached this position` : ' '}
      </Text>
      {q.data?.player_to_move != null && (
        <Text style={font.small}>{q.data.player_to_move ? 'Your moves here' : "Opponents' replies here"}</Text>
      )}
      {q.isLoading && <Loading />}
      {q.error && <ErrorBox error={q.error} onRetry={() => q.refetch()} />}
      {q.data && children.length === 0 && (
        <Empty title="End of your games' tree" body="No games continued from here with these filters." />
      )}
      {children.map((c, i) => (
        <MoveRow key={c.uci} child={c} rank={i} onPress={() => setPath([...path, { san: c.san, uci: c.uci, fen: c.fen_after }])} />
      ))}
    </View>
  );

  return (
    <Screen range title="Opening" highlight="tree." subtitle="Walk through your games move by move: what you play, how often, and how it scores.">
      <LinesNav current="tree" />
      <Segmented
        options={[
          { label: 'As White', value: 'white' },
          { label: 'As Black', value: 'black' },
        ]}
        value={color}
        onChange={(c) => {
          setColor(c);
          setPath([]);
        }}
      />
      <View style={[styles.layout, wide && { flexDirection: 'row', alignItems: 'flex-start' }]}>
        {board}
        {list}
      </View>
    </Screen>
  );
}

function MoveRow({ child: c, rank, onPress }: { child: TreeChild; rank: number; onPress: () => void }) {
  const phone = usePhone();
  return (
    <Pressable
      onPress={onPress}
      style={({ pressed }) => [styles.move, phone && { gap: space(2) }, pressed && { opacity: 0.7 }]}
      accessibilityRole="button"
      accessibilityLabel={`Play ${c.san}`}
    >
      <View style={[styles.dot, { backgroundColor: rank < 3 ? ARROW_COLORS[rank] : colors.line }]} />
      <View style={{ width: phone ? 54 : 64 }}>
        <Text style={[font.body, { fontWeight: '700' }]}>{c.san}</Text>
        <Text style={font.tiny}>{c.share_pct}%</Text>
      </View>
      <View style={{ flex: 1, gap: 2, minWidth: phone ? 0 : 120 }}>
        <Text style={font.small}>
          {c.stats.games} {c.stats.games === 1 ? 'game' : 'games'} · {c.stats.wins}W {c.stats.draws}D {c.stats.losses}L
        </Text>
        <Text style={font.tiny} numberOfLines={1}>
          {c.opening_name ?? ''}
          {c.exit_eval ? ` · ${fmtExit(c.exit_eval, 'move 12')}` : ''}
        </Text>
      </View>
      <View style={{ alignItems: 'flex-end', gap: 4 }}>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: space(1.5) }}>
          {!phone && <DeltaBar stats={c.stats} width={80} />}
          <Text style={[font.small, { width: 44, textAlign: 'right', color: colors.ink, fontWeight: phone ? '700' : undefined, fontVariant: ['tabular-nums'] }]}>{fmtDelta(c.stats.delta_pct)}</Text>
        </View>
        {phone && <DeltaBar stats={c.stats} width={72} />}
        <ConfidenceBadge confidence={c.stats.confidence} />
      </View>
    </Pressable>
  );
}

function movetext(path: Step[]): string {
  return path.map((s, i) => (i % 2 === 0 ? `${i / 2 + 1}. ${s.san}` : s.san)).join(' ');
}

const styles = StyleSheet.create({
  layout: { gap: space(4) },
  move: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space(2.5),
    backgroundColor: colors.card,
    padding: space(3),
    borderRadius: 14,
    borderWidth: 1,
    borderColor: colors.line,
  },
  dot: { width: 8, height: 8, borderRadius: 4 },
});
