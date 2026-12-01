import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Chess, type Square } from 'chess.js';
import { router, useLocalSearchParams } from 'expo-router';
import { useMemo, useState } from 'react';
import { Text, useWindowDimensions, View } from 'react-native';

import { Board } from '@/components/Board';
import { TrainNav } from '@/components/SectionNav';
import { Button, Card, Empty, ErrorBox, Loading, Screen } from '@/components/ui';
import { api, type Drill } from '@/lib/api';
import { usePlayer } from '@/lib/player';
import { colors, font, space } from '@/lib/theme';

type Outcome = { kind: 'correct' } | { kind: 'wrong'; san: string } | { kind: 'revealed' } | null;

export default function DrillScreen() {
  const { username } = usePlayer();
  const params = useLocalSearchParams<{ dimension?: string; value?: string; title?: string }>();
  const q = useQuery({
    queryKey: ['drills', username, params.dimension, params.value],
    queryFn: () => api.drills(username!, { dimension: params.dimension, value: params.value, limit: 30 }),
    enabled: !!username,
  });
  const qc = useQueryClient();
  const [index, setIndex] = useState(0);
  const [score, setScore] = useState({ right: 0, tried: 0 });
  const title = params.title ? `Practice: ${params.title}` : 'Practice your mistakes';

  // The section tabs show on the general session; one for a single topic is opened from a page and goes back to it.
  const nav = params.title ? null : <TrainNav current="drill" />;

  if (q.isLoading) return (
    <Screen back title={title}>
      {nav}
      <Loading label="Finding positions…" />
    </Screen>
  );
  if (q.error) return (
    <Screen back title={title}>
      {nav}
      <ErrorBox error={q.error} onRetry={() => q.refetch()} />
    </Screen>
  );
  const list = q.data ?? [];
  if (!list.length) {
    return (
      <Screen back title={title}>
        {nav}
        <Empty
          title="Nothing due here right now"
          body="Positions you've solved come back on a schedule. If you haven't practiced yet, drills need games with engine analysis that includes the better move: run “Analyze with Stockfish” on the Home tab."
        />
      </Screen>
    );
  }
  if (index >= list.length) {
    return (
      <Screen back title={title}>
        {nav}
        <Card>
          <Text style={font.title}>Done: {score.right} of {score.tried} found the engine's move</Text>
          <Text style={[font.small, { marginTop: space(1) }]}>
            Missed positions come back first next time; ones you solve return after 1, 3, 7, 21 and then 60 days.
          </Text>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2), marginTop: space(3) }}>
            <Button title="Start over" onPress={() => { setIndex(0); setScore({ right: 0, tried: 0 }); }} />
            <Button title="Back to the plan" kind="secondary" onPress={() => router.navigate('/study')} />
          </View>
        </Card>
      </Screen>
    );
  }
  return (
    <Screen back title={title}>
      {nav}
      <Puzzle
        key={`${list[index].game_id}-${list[index].ply}`}
        drill={list[index]}
        number={index + 1}
        total={list.length}
        onDone={(correct) => {
          setScore((s) => ({ right: s.right + (correct ? 1 : 0), tried: s.tried + 1 }));
          const d = list[index];
          // Remember the answer so the position comes back on schedule (errors here never block practice).
          api.drillAttempt(username!, { game_id: d.game_id, ply: d.ply, correct })
            .then(() => qc.invalidateQueries({ queryKey: ['study', username] }))
            .catch(() => {});
        }}
        onNext={() => setIndex(index + 1)}
      />
      <Text style={[font.tiny, { textAlign: 'center' }]}>
        {score.right} of {score.tried} correct so far
      </Text>
    </Screen>
  );
}

function Puzzle({ drill, number, total, onDone, onNext }: { drill: Drill; number: number; total: number; onDone: (c: boolean) => void; onNext: () => void }) {
  const { width } = useWindowDimensions();
  const size = Math.min(width - 32, 480);
  const game = useMemo(() => new Chess(drill.fen), [drill.fen]);
  const [fen, setFen] = useState(drill.fen);
  const [selected, setSelected] = useState<string | null>(null);
  const [outcome, setOutcome] = useState<Outcome>(null);
  const [last, setLast] = useState<string | null>(null);

  const finish = (o: Outcome, correct: boolean) => {
    setOutcome(o);
    onDone(correct);
  };

  const onSquare = (sq: string) => {
    if (outcome) return;
    const piece = game.get(sq as Square);
    if (!selected) {
      if (piece && piece.color === game.turn()) setSelected(sq);
      return;
    }
    if (piece && piece.color === game.turn()) {
      setSelected(sq); // switch to another of your pieces
      return;
    }
    let move;
    try {
      move = game.move({ from: selected, to: sq, promotion: 'q' });
    } catch {
      setSelected(null); // illegal: start again
      return;
    }
    const uci = move.from + move.to + (move.promotion ?? '');
    setFen(game.fen());
    setLast(uci);
    setSelected(null);
    if (uci === drill.best_uci || uci.slice(0, 4) === drill.best_uci.slice(0, 4)) finish({ kind: 'correct' }, true);
    else finish({ kind: 'wrong', san: move.san }, false);
  };

  const showBest = outcome?.kind === 'wrong' || outcome?.kind === 'revealed';
  const arrows = showBest ? [{ from: drill.best_uci.slice(0, 2), to: drill.best_uci.slice(2, 4), color: colors.good }] : [];
  const moveNo = Math.ceil(drill.ply / 2);

  return (
    <View style={{ gap: space(3), flexDirection: width >= 900 ? 'row' : 'column', alignItems: width >= 900 ? 'flex-start' : 'stretch' }}>
      <Board
        fen={showBest ? drill.fen : fen}
        size={size}
        orientation={drill.color}
        lastMove={showBest ? null : last}
        arrows={arrows}
        selected={selected}
        onSquarePress={onSquare}
      />
      <Card style={width >= 900 ? { flex: 1, minWidth: 280 } : undefined}>
        <Text style={font.tiny}>
          Position {number} of {total}
          {drill.status === 'review' ? ` · review (${drill.box} right in a row so far)` : ' · new'}
        </Text>
        <Text style={[font.h2, { marginTop: space(1) }]}>{drill.color === 'white' ? 'White' : 'Black'} to move: find a better move</Text>
        <Text style={[font.small, { marginTop: space(1) }]}>
          From your game against {drill.opponent} on {drill.date}
          {drill.opening ? ` (${drill.opening})` : ''}, move {moveNo}. Tap a piece, then its destination.
        </Text>
        {outcome?.kind === 'correct' && (
          <Text style={[font.body, { color: colors.good, marginTop: space(3), fontWeight: '600' }]}>
            Yes: {drill.best_san} is the engine's choice. In the game you played {drill.played_san} and gave away {drill.win_pct_loss}% win chance.
          </Text>
        )}
        {outcome?.kind === 'wrong' && (
          <Text style={[font.body, { color: colors.bad, marginTop: space(3) }]}>
            {outcome.san} isn't the engine's choice; it preferred <Text style={{ fontWeight: '700' }}>{drill.best_san}</Text> (green arrow). In the game you played {drill.played_san} (−{drill.win_pct_loss}%).
          </Text>
        )}
        {outcome?.kind === 'revealed' && (
          <Text style={[font.body, { marginTop: space(3) }]}>
            The engine preferred <Text style={{ fontWeight: '700' }}>{drill.best_san}</Text>. In the game you played {drill.played_san} (−{drill.win_pct_loss}%).
          </Text>
        )}
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2), marginTop: space(3) }}>
          {!outcome && <Button title="Show the answer" kind="secondary" onPress={() => finish({ kind: 'revealed' }, false)} />}
          {outcome && <Button title={number < total ? 'Next position' : 'Finish'} onPress={onNext} />}
          <Button
            title="Open the game"
            kind="secondary"
            onPress={() => router.push({ pathname: '/game', params: { id: String(drill.game_id), ply: String(drill.ply) } })}
          />
        </View>
        <Text style={[font.tiny, { marginTop: space(3) }]}>
          Only the engine's top move counts as correct here; other good moves may exist.
        </Text>
      </Card>
    </View>
  );
}
