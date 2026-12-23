import { useQuery } from '@tanstack/react-query';
import { Chess, type Square } from 'chess.js';
import { router } from 'expo-router';
import { useMemo, useState } from 'react';
import { Text, useWindowDimensions, View } from 'react-native';
import { Board } from './Board';
import { PenBar, useMarks } from './BoardMarks';
import { Button, Card } from './ui';
import { api, type Drill } from '@/lib/api';
import { usePlayer } from '@/lib/player';
import { buzz } from '@/lib/haptics';
import { colors, font, space } from '@/lib/theme';

type Outcome = { kind: 'correct' } | { kind: 'also'; san: string } | { kind: 'checking'; san: string } | { kind: 'wrong'; san: string; why: string | null } | { kind: 'revealed' } | null;

export function Puzzle({
  drill,
  number,
  total,
  onDone,
  onNext,
}: {
  drill: Drill;
  number: number;
  total: number;
  onDone: (c: boolean) => void;
  onNext: () => void;
}) {
  const { width } = useWindowDimensions();
  const size = width >= 900 ? Math.min(width - 640, 480) : Math.min(width - 48, 480);
  const { username } = usePlayer();
  const [hint, setHint] = useState(false);
  const game = useMemo(() => new Chess(drill.fen), [drill.fen]);
  const [fen, setFen] = useState(drill.fen);
  const [selected, setSelected] = useState<string | null>(null);
  const [outcome, setOutcome] = useState<Outcome>(null);
  const [last, setLast] = useState<string | null>(null);

  const prediction = useQuery({
    queryKey: ['practicePrediction', username, drill.fen],
    queryFn: () => api.twinPredict(username!, drill.fen),
    enabled: !!username && !!outcome && outcome.kind !== 'checking',
    retry: false,
  });
  const finish = (o: Outcome, correct: boolean) => {
    if (o?.kind !== 'revealed') buzz(correct ? 'good' : 'bad');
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
    if (uci === drill.best_uci || uci.slice(0, 4) === drill.best_uci.slice(0, 4))
      finish({ kind: 'correct' }, true);
    else {
      // Another move can be just as good: let the engine decide. Without one, only its stored choice counts.
      const san = move.san;
      setOutcome({ kind: 'checking', san });
      api
        .checkMove(username!, drill.fen, uci)
        .then((r) => (r.verdict === 'best' || r.verdict === 'good' ? finish({ kind: 'also', san }, true) : finish({ kind: 'wrong', san, why: r.why }, false)))
        .catch(() => finish({ kind: 'wrong', san, why: null }, false));
    }
  };

  const marks = useMarks(outcome?.kind === 'wrong' || outcome?.kind === 'revealed' ? drill.fen : fen);
  const showBest = outcome?.kind === 'wrong' || outcome?.kind === 'revealed';
  const arrows = showBest
    ? [{ from: drill.best_uci.slice(0, 2), to: drill.best_uci.slice(2, 4), color: colors.boardGood }]
    : [];
  const moveNo = Math.ceil(drill.ply / 2);

  return (
    <View
      style={{
        gap: space(3),
        flexDirection: width >= 900 ? 'row' : 'column',
        alignItems: width >= 900 ? 'flex-start' : 'stretch',
      }}
    >
      <View style={{ gap: space(3), width: size, alignSelf: width >= 900 ? undefined : 'center' }}>
        <Board
          fen={showBest ? drill.fen : fen}
          size={size}
          orientation={drill.color}
          lastMove={showBest ? null : last}
          arrows={arrows}
          selected={selected}
          marks={marks}
          sound
          onSquarePress={onSquare}
        />
        <PenBar marks={marks} />
      </View>
      <Card style={width >= 900 ? { flex: 1, minWidth: 280 } : undefined}>
        <Text style={font.tiny}>
          Position {number} of {total}
          {drill.status === 'review' ? ` · review (${drill.box} right in a row so far)` : ' · new'}
        </Text>
        <Text style={[font.h2, { marginTop: space(1) }]}>
          {drill.color === 'white' ? 'White' : 'Black'} to move: find a better move
        </Text>
        <Text style={[font.small, { marginTop: space(1) }]}>
          From your game against {drill.opponent} on {drill.date}
          {drill.opening ? ` (${drill.opening})` : ''}, move {moveNo}. Tap a piece, then its destination.
        </Text>
        {!outcome &&
          (hint ? (
            <Text style={font.body}>
              Look at the piece on {drill.best_uci.slice(0, 2)}. What forcing moves or threats can you find?
            </Text>
          ) : (
            <Button title="Show hint" kind="link" onPress={() => setHint(true)} />
          ))}
        {outcome && prediction.data?.trained && prediction.data.moves[0] && (
          <Text style={[font.h2, { marginVertical: 10 }]}>Your twin favors {prediction.data.moves[0].san}</Text>
        )}
        {outcome?.kind === 'correct' && (
          <Text style={[font.body, { color: colors.good, marginTop: space(3), fontWeight: '600' }]}>
            Yes: {drill.best_san} is the engine’s choice. In the game you played {drill.played_san} and gave away{' '}
            {drill.win_pct_loss}% win chance.
          </Text>
        )}
        {outcome?.kind === 'checking' && <Text style={[font.body, { marginTop: space(3) }]}>Checking {outcome.san}…</Text>}
        {outcome?.kind === 'also' && (
          <Text style={[font.body, { color: colors.good, marginTop: space(3), fontWeight: '600' }]}>
            Yes: {outcome.san} is just as good as the engine’s {drill.best_san}. In the game you played {drill.played_san} and gave away{' '}
            {drill.win_pct_loss}% win chance.
          </Text>
        )}
        {outcome?.kind === 'wrong' && (
          <Text style={[font.body, { color: colors.bad, marginTop: space(3) }]}>
            {outcome.why ?? `${outcome.san} isn’t good enough: the engine prefers ${drill.best_san}.`} In the game you played{' '}
            {drill.played_san} (−{drill.win_pct_loss}%).
          </Text>
        )}
        {outcome?.kind === 'revealed' && (
          <Text style={[font.body, { marginTop: space(3) }]}>
            The engine preferred <Text style={{ fontWeight: '700' }}>{drill.best_san}</Text>. In the game you
            played {drill.played_san} (−{drill.win_pct_loss}%).
          </Text>
        )}
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2), marginTop: space(3) }}>
          {!outcome && (
            <Button title="Show the answer" kind="secondary" onPress={() => finish({ kind: 'revealed' }, false)} />
          )}
          {outcome && outcome.kind !== 'checking' && <Button title={number < total ? 'Next position' : 'Finish'} onPress={onNext} />}
          <Button
            title="Open the game"
            kind="secondary"
            onPress={() =>
              router.push({ pathname: '/game', params: { id: String(drill.game_id), ply: String(drill.ply) } })
            }
          />
        </View>
        <Text style={[font.tiny, { marginTop: space(3) }]}>
          Any move within 3 points of win chance of the best one counts as correct.
        </Text>
      </Card>
    </View>
  );
}
