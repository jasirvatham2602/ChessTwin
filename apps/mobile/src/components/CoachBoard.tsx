import { useMutation } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useState } from 'react';
import { StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import { api, type ChatBoard } from '@/lib/api';
import { colors, font, radius, space } from '@/lib/theme';

import { Board } from './Board';
import { MoveBoard, type Picked } from './MoveBoard';
import { Button } from './ui';

export const VERDICT = { best: 'The best move', good: 'Just as good as the best', fine: 'Playable, but there was better', mistake: 'A mistake', blunder: 'A blunder' } as const;

/** A position the coach shows: arrows, a line to step through, or a question answered by moving a piece. */
export function CoachBoard({ board, username, onAsk }: { board: ChatBoard; username: string; onAsk: (q: string) => void }) {
  const { width } = useWindowDimensions();
  const size = Math.min(width - 64, 340);
  const [step, setStep] = useState(0);
  const [picked, setPicked] = useState<Picked>();
  const [answer, showAnswer] = useState(false);
  const check = useMutation({ mutationFn: (m: Picked) => api.checkMove(username, board.fen, m.uci) });
  const at = step ? board.line[step - 1] : null;
  const r = check.data;
  const solved = r && (r.verdict === 'best' || r.verdict === 'good');
  const arrows = at
    ? []
    : r && !solved && answer
      ? [{ from: r.best_uci.slice(0, 2), to: r.best_uci.slice(2, 4), color: colors.boardGood }]
      : board.arrows.map((a, i) => ({ from: a.slice(0, 2), to: a.slice(2, 4), color: i === 0 && board.arrows.length === 2 ? colors.mistake : colors.boardGood }));
  const retry = () => {
    setPicked(undefined);
    check.reset();
  };
  return (
    <View style={styles.wrap}>
      {board.ask && !picked ? (
        <MoveBoard
          fen={board.fen}
          size={size}
          orientation={board.color}
          onMove={(m) => {
            setPicked(m);
            check.mutate(m);
          }}
        />
      ) : (
        <Board fen={at?.fen ?? (picked && !answer ? picked.fen : board.fen)} size={size} orientation={board.color} lastMove={at?.uci ?? (picked && !answer ? picked.uci : null)} arrows={arrows} dots={at ? undefined : board.squares} />
      )}
      <View style={{ width: size, gap: space(2) }}>
        {!!board.caption && <Text style={font.small}>{board.caption}</Text>}
        {board.line.length > 0 && (
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: space(2) }}>
            <Button title="Back" kind="secondary" disabled={step === 0} onPress={() => setStep(step - 1)} />
            <Button title="Next move" kind="secondary" disabled={step === board.line.length} onPress={() => setStep(step + 1)} />
            <Text style={[font.small, { flex: 1, fontWeight: '600', color: colors.ink }]} numberOfLines={1}>
              {at?.san ?? ''}
            </Text>
          </View>
        )}
        {board.ask && !picked && <Text style={[font.small, { fontWeight: '600', color: colors.accent }]}>Your move: tap or drag a piece.</Text>}
        {check.isPending && <Text style={font.small}>Checking {picked?.san}…</Text>}
        {check.error && <Text style={[font.small, { color: colors.bad }]}>{picked?.san} could not be checked. The engine may not be available.</Text>}
        {r && (
          <>
            <Text style={[font.body, { fontWeight: '600', color: solved ? colors.good : colors.ink }]}>
              {r.san}: {VERDICT[r.verdict].toLowerCase()}.
            </Text>
            {!solved && (answer ? <Text style={font.small}>{r.why ?? `${r.best_san} was stronger.`}</Text> : <Text style={font.small}>It gives away {Math.round(r.loss)} points of win chance. There is something better.</Text>)}
          </>
        )}
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
          {picked && !solved && !answer && !check.isPending && <Button title="Try again" kind="secondary" onPress={retry} />}
          {r && !solved && !answer && <Button title="Show the answer" kind="secondary" onPress={() => showAnswer(true)} />}
          {r && (solved || answer) && <Button title="Ask about my move" kind="secondary" onPress={() => onAsk(`In the position ${board.fen} I would play ${r.san}. What do you think of it?`)} />}
          {board.game_id !== null && (!board.ask || r) && (
            <Button title="Open the game" kind="secondary" onPress={() => router.push({ pathname: '/game', params: { id: String(board.game_id), ply: String(board.ply ?? 0) } })} />
          )}
        </View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { gap: space(3), padding: space(3), borderRadius: radius.lg, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.card, alignSelf: 'flex-start', maxWidth: '100%' },
});
