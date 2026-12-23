import { useQuery } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { api, type Color, type EngineMove, type Exploration } from '@/lib/api';
import { hovered } from '@/lib/format';
import { usePlayer } from '@/lib/player';
import { colors, font, radius, space } from '@/lib/theme';

import type { Picked } from './MoveBoard';
import { Button, Card, Icon } from './ui';

/** The engine's view of a position. Waits a moment, so stepping quickly through a game doesn't queue up work. */
export function useExploration(fen: string | null, played: string | null) {
  const { username } = usePlayer();
  const key = `${fen}|${played}`;
  const [settled, setSettled] = useState('');
  useEffect(() => {
    const t = setTimeout(() => setSettled(key), 350);
    return () => clearTimeout(t);
  }, [key]);
  return useQuery({
    queryKey: ['explore', username, fen, played],
    queryFn: () => api.explore(username!, fen!, played),
    enabled: !!username && !!fen && settled === key,
    staleTime: Infinity,
    retry: false,
  });
}

/** How much of the bar is White's is White's chance of winning. */
export function EvalBar({ data, width, orientation }: { data: Exploration | undefined; width: number; orientation: Color }) {
  const white = data?.white_win ?? 50;
  const left = orientation === 'white' ? white : 100 - white;
  return (
    <View style={{ width, flexDirection: 'row', alignItems: 'center', gap: space(3) }} accessibilityLabel={data ? `Evaluation ${data.eval}` : 'Evaluation loading'}>
      <View style={[styles.bar, { flexDirection: 'row' }]}>
        <View style={{ width: `${left}%`, backgroundColor: orientation === 'white' ? '#FFFFFF' : '#23272A' }} />
        <View style={{ flex: 1, backgroundColor: orientation === 'white' ? '#23272A' : '#FFFFFF' }} />
      </View>
      <Text style={[font.h2, { minWidth: 52, textAlign: 'right', fontVariant: ['tabular-nums'] }]}>{data?.eval ?? '…'}</Text>
    </View>
  );
}

function inWords(d: Exploration): string {
  if (d.game_over) return d.game_over;
  if (d.eval.includes('M')) return `${d.eval.startsWith('-') ? 'Black' : 'White'} has a forced mate in ${d.eval.replace(/\D/g, '')}`;
  const n = Math.abs(Number(d.eval));
  if (n < 0.5) return 'About equal';
  return `${Number(d.eval) > 0 ? 'White' : 'Black'} is ${n < 1.5 ? 'a little better' : n < 3 ? 'clearly better' : 'winning'}`;
}

const cost = (loss: number) => (loss < 1 ? 'as good as the best' : `gives away ${Math.round(loss)} points of win chance`);

/** The evaluation, the top moves with theirs, and the player's own tries. Tapping a move plays it on the board. */
export function ExplorePanel({
  q,
  tries,
  before,
  mover,
  playedLabel,
  onPlay,
  onJump,
  onReset,
}: {
  q: ReturnType<typeof useExploration>;
  tries: Picked[];
  /** The position the last try was made in, to say how good that try was. */
  before: Exploration | undefined;
  mover: Color;
  playedLabel: string | null;
  onPlay: (uci: string) => void;
  onJump: (count: number) => void;
  onReset: () => void;
}) {
  const d = q.data;
  const last = tries[tries.length - 1];
  // Win chances are White's; the last try was made by the side that isn't to move now.
  const side = (w: number) => (mover === 'white' ? w : 100 - w);
  const lost = last && d && before && !before.game_over ? Math.max(0, side(before.white_win) - side(d.white_win)) : null;
  const top = d?.lines ?? [];
  const rows = d?.played && !top.some((x) => x.uci === d.played!.uci) ? [...top, d.played] : top;
  return (
    <Card title={tries.length ? 'Your line' : 'Best moves here'} icon="cpu">
      <View style={{ gap: space(3) }}>
        {tries.length > 0 && (
          <View style={{ gap: space(2) }}>
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(1) }}>
              {tries.map((t, i) => (
                <Pressable key={i} onPress={() => onJump(i + 1)} accessibilityRole="button" accessibilityLabel={`Go to ${t.san}`} style={[styles.chip, i === tries.length - 1 && { backgroundColor: colors.limeSoft }]}>
                  <Text style={[font.body, { fontWeight: '600', color: colors.ink }]}>{t.san}</Text>
                </Pressable>
              ))}
            </View>
            {lost !== null && (
              <Text style={[font.body, { fontWeight: '600', color: lost <= 3 ? colors.good : lost < 10 ? colors.ink : colors.bad }]}>
                {last.san} {lost <= 3 ? 'is a good move.' : `${cost(lost)}.`}
              </Text>
            )}
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
              <Button title="Take back" kind="secondary" icon="corner-up-left" onPress={() => onJump(tries.length - 1)} />
              <Button title="Back to the game" kind="secondary" onPress={onReset} />
            </View>
          </View>
        )}
        {q.error ? (
          <Text style={font.small}>The engine isn’t available right now. You can still play moves on the board.</Text>
        ) : !d ? (
          <Text style={font.small}>Looking at the position…</Text>
        ) : (
          <>
            <Text style={font.body}>
              {inWords(d)}
              {d.game_over ? '.' : `. ${tries.length ? 'Best replies:' : 'Tap a move, or play your own on the board.'}`}
            </Text>
            {rows.length > 0 && (
              <View>
                {rows.map((m) => (
                  <MoveLine key={m.uci} m={m} played={m.uci === d.played?.uci ? playedLabel : null} onPress={() => onPlay(m.uci)} />
                ))}
              </View>
            )}
            {rows.length > 0 && <Text style={font.tiny}>Plus is good for White, minus for Black. M3 means mate in 3. Points are win chance, out of 100.</Text>}
          </>
        )}
      </View>
    </Card>
  );
}

function MoveLine({ m, played, onPress }: { m: EngineMove; played: string | null; onPress: () => void }) {
  const bad = m.loss >= 10;
  return (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={`Play ${m.san}, evaluation ${m.eval}`} style={(st) => [styles.row, hovered(st) && { backgroundColor: colors.limeSoft }]}>
      <View style={[styles.eval, bad && { backgroundColor: colors.badSoft }]}>
        <Text style={[font.small, { fontWeight: '700', color: bad ? colors.bad : colors.ink, fontVariant: ['tabular-nums'] }]}>{m.eval}</Text>
      </View>
      <View style={{ flex: 1, minWidth: 0 }}>
        <Text style={[font.body, { color: colors.ink }]}>
          <Text style={{ fontWeight: '700' }}>{m.san}</Text>
          {played ? `  ${played}` : ''}
          {m.loss >= 1 ? `  ${Math.round(m.loss)} points worse` : ''}
        </Text>
        <Text style={font.tiny} numberOfLines={1}>
          {m.line}
        </Text>
      </View>
      <Icon name="play" size={14} color={colors.faint} />
    </Pressable>
  );
}

const styles = StyleSheet.create({
  bar: { flex: 1, height: 12, borderRadius: 6, overflow: 'hidden', borderWidth: 1, borderColor: colors.lineStrong },
  chip: { minHeight: 36, justifyContent: 'center', paddingHorizontal: space(3), borderRadius: radius.sm, borderWidth: 1, borderColor: colors.line },
  row: { flexDirection: 'row', alignItems: 'center', gap: space(3), minHeight: 52, paddingVertical: space(1.5), borderTopWidth: 1, borderTopColor: colors.line },
  eval: { width: 54, alignItems: 'center', paddingVertical: 4, borderRadius: radius.sm, backgroundColor: colors.bg },
});
