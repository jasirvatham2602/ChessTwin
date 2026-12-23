import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Chess } from 'chess.js';
import { router } from 'expo-router';
import { useState } from 'react';
import { Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import { Board } from '@/components/Board';
import { PenBar, useMarks } from '@/components/BoardMarks';
import { Hold } from '@/components/Hold';
import { MoveBoard, type Picked } from '@/components/MoveBoard';
import { NeedsPlayer } from '@/components/NeedsPlayer';
import { TrainNav } from '@/components/SectionNav';
import { Button, Card, Empty, ErrorBox, Loading, Note, Screen, Tag } from '@/components/ui';
import { api, type Endgame, type EndgameAnswer } from '@/lib/api';
import { hovered } from '@/lib/format';
import { buzz } from '@/lib/haptics';
import { usePlayer } from '@/lib/player';
import { colors, font, radius, space } from '@/lib/theme';

const GOAL = { win: 'Win it', draw: 'Hold the draw' } as const;

export default function Endgames() {
  const { username } = usePlayer();
  const q = useQuery({ queryKey: ['endgames', username], queryFn: () => api.endgames(username!), enabled: !!username });
  const [open, setOpen] = useState<string>();
  if (!username) return <NeedsPlayer />;
  const items = q.data?.items ?? [];
  const at = items.findIndex((i) => i.key === open);
  if (at >= 0)
    return (
      <Screen title={items[at].title}>
        <Trainer key={open} username={username} e={items[at]} onBack={() => setOpen(undefined)} onNext={at + 1 < items.length ? () => setOpen(items[at + 1].key) : undefined} />
      </Screen>
    );
  const groups = [...new Set(items.map((i) => i.group))];
  const own = groups.filter((g) => g === 'Your games');
  return (
    <Screen title="Endgame" highlight="trainer." subtitle="Play each position to the end against the engine. It tells you the moment a win or a draw slips away.">
      <TrainNav current="endgames" />
      {q.isLoading && <Loading label="Setting up the positions…" />}
      {q.error && <ErrorBox error={q.error} onRetry={() => q.refetch()} />}
      {[...own, ...groups.filter((g) => g !== 'Your games')].map((g) => (
        <View key={g} style={{ gap: space(2), marginTop: space(2) }}>
          <Text style={[font.title, { fontSize: 22 }]} accessibilityRole="header">
            {g === 'Your games' ? 'Endgames that got away' : g}
          </Text>
          <View style={styles.grid}>
            {items
              .filter((i) => i.group === g)
              .map((i) => (
                <Pressable key={i.key} onPress={() => setOpen(i.key)} accessibilityRole="button" accessibilityLabel={`${i.title}, ${GOAL[i.goal]}${i.solved ? ', solved' : ''}`} style={(st) => [styles.item, hovered(st) && { borderColor: colors.lineStrong }]}>
                  <Board fen={i.fen} size={104} orientation={i.color} />
                  <View style={{ flex: 1, minWidth: 0, gap: 4 }}>
                    <Text style={font.h2} numberOfLines={2}>
                      {i.title}
                    </Text>
                    <Text style={font.small} numberOfLines={3}>
                      {i.group === 'Your games' ? i.teach : `${i.color === 'white' ? 'White' : 'Black'} to move`}
                    </Text>
                    <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(1.5) }}>
                      <Tag label={GOAL[i.goal]} tone="neutral" />
                      {i.solved && <Tag label="Solved" tone="good" />}
                    </View>
                  </View>
                </Pressable>
              ))}
          </View>
        </View>
      ))}
      {q.data && !own.length && <Empty title="None of your own yet" body="Endgames you let slip appear here once your games are analyzed." />}
      {q.data && <Note>With up to 7 pieces on the board, every move is checked against an endgame tablebase, which knows the exact result. Positions with 5 to 7 pieces are looked up at Lichess. With more pieces, or without a connection, Stockfish judges.</Note>}
    </Screen>
  );
}

function Trainer({ username, e, onBack, onNext }: { username: string; e: Endgame; onBack: () => void; onNext?: () => void }) {
  const { width } = useWindowDimensions();
  const wide = width >= 900;
  const size = wide ? Math.min(width - 640, 480) : Math.min(width - 32, 480);
  const qc = useQueryClient();
  const [moves, setMoves] = useState<string[]>([]);
  const [fen, setFen] = useState(e.fen);
  const [last, setLast] = useState<string | null>(null);
  const [line, setLine] = useState<string[]>([]);
  const [hint, setHint] = useState(e.group !== 'Your games');
  const send = useMutation({
    mutationFn: ({ list }: { list: string[]; from: string }) => api.endgameMove(username, e.key, list),
    onSuccess: (r, { list }) => {
      if (r.status !== 'playing') void Promise.all(['endgames', 'today', 'week'].map((k) => qc.invalidateQueries({ queryKey: [k, username] })));
      if (r.status !== 'playing') buzz(r.status === 'solved' ? 'good' : 'bad');
      if (r.status === 'slipped') return;
      setMoves(r.reply ? [...list, r.reply.uci] : list);
      setLine((l) => [...l, r.san, ...(r.reply ? [r.reply.san] : [])]);
      setFen(r.fen);
      setLast(r.reply?.uci ?? list[list.length - 1]);
    },
    onError: (_, { from }) => setFen(from), // not judged: the move is taken back
  });
  const r: EndgameAnswer | undefined = send.data;
  const slipped = r?.status === 'slipped';
  const solved = r?.status === 'solved';
  const [shown, setShown] = useState(false);
  const play = (m: Picked) => {
    const from = fen;
    setFen(m.fen);
    setLast(m.uci);
    setShown(false);
    send.mutate({ list: [...moves, m.uci], from });
  };
  // The position before the slip: the moves so far without it.
  const back = () => {
    const c = new Chess(e.fen);
    for (const u of moves) c.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u[4] });
    setFen(c.fen());
    setLast(moves[moves.length - 1] ?? null);
  };
  const retry = () => {
    back();
    send.reset();
    setShown(false);
  };
  const restart = () => {
    setMoves([]);
    setLine([]);
    setFen(e.fen);
    setLast(null);
    send.reset();
    setShown(false);
  };
  const reveal = () => {
    back();
    setShown(true);
  };
  const marks = useMarks(fen);
  const waiting = send.isPending;
  return (
    <View style={{ gap: space(4), flexDirection: wide ? 'row' : 'column', alignItems: wide ? 'flex-start' : 'stretch' }}>
      <View style={{ gap: space(3), width: size }}>
        {waiting || slipped || solved ? (
          <Board fen={fen} size={size} orientation={e.color} lastMove={shown ? null : last} arrows={shown && r?.best ? [{ from: r.best.uci.slice(0, 2), to: r.best.uci.slice(2, 4), color: colors.boardGood }] : []} marks={marks} />
        ) : (
          <MoveBoard key={fen} fen={fen} size={size} orientation={e.color} lastMove={last} onMove={play} marks={marks} />
        )}
        <PenBar marks={marks} />
      </View>
      <Card style={wide ? { flex: 1, minWidth: 280 } : undefined}>
        <View style={{ gap: space(3) }}>
          <View style={{ flexDirection: 'row', gap: space(2), flexWrap: 'wrap' }}>
            <Tag label={GOAL[e.goal]} tone="info" />
            <Tag label={`You have ${e.color === 'white' ? 'White' : 'Black'}`} tone="neutral" />
          </View>
          <Text style={font.title} accessibilityLiveRegion="polite">
            {solved ? 'Solved.' : slipped ? 'That let it slip' : waiting ? 'The engine is answering…' : moves.length ? (r?.text ?? 'Your move') : 'Your move'}
          </Text>
          {(solved || slipped) && <Text style={font.body}>{r!.text}</Text>}
          {slipped && r?.kind && <Tag label={r.kind} tone="warn" />}
          {r && r.exact !== null && !waiting && (
            <Hold title={r.exact ? 'Exact result' : 'Engine’s judgment'} text={r.exact ? 'A tablebase holds every position with this few pieces, worked out to the end. This isn’t an estimate.' : 'Stockfish judged this move. It’s very reliable in small endings, but it isn’t proof.'}>
              <Tag label={r.exact ? 'Exact result' : 'Judged by Stockfish'} tone="neutral" />
            </Hold>
          )}
          {shown && r?.best && (
            <Text style={font.body}>
              <Text style={{ fontWeight: '700', color: colors.ink }}>{r.best.san}</Text> keeps it: {r.best.line}
            </Text>
          )}
          {send.error && <ErrorBox error={send.error} />}
          {hint ? <Text style={font.body}>{e.teach}</Text> : <Button title="What happened in the game?" kind="link" onPress={() => setHint(true)} />}
          {line.length > 0 && (
            <Text style={font.mono} selectable>
              {line.join(' ')}
            </Text>
          )}
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
            {slipped && <Button title="Try that move again" onPress={retry} />}
            {slipped && r?.best && !shown && <Button title="Show the move" kind="secondary" onPress={reveal} />}
            {solved && onNext && <Button title="Next endgame" onPress={onNext} />}
            {(moves.length > 0 || slipped) && <Button title="Start over" kind="secondary" onPress={restart} disabled={waiting} />}
            <Button title="All endgames" kind="secondary" onPress={onBack} />
            {e.game_id !== null && <Button title="Open the game" kind="secondary" onPress={() => router.push({ pathname: '/game', params: { id: String(e.game_id), ply: String(e.ply) } })} />}
          </View>
        </View>
      </Card>
    </View>
  );
}

const styles = StyleSheet.create({
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: space(3) },
  item: { flexDirection: 'row', gap: space(3), flexGrow: 1, flexBasis: 320, maxWidth: 480, padding: space(3), borderRadius: radius.lg, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.card },
});
