import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';

import type { ArenaEvent, ArenaMatch } from '@/lib/api-extras';
import { hovered } from '@/lib/format';
import { colors, font, radius, space } from '@/lib/theme';

const CARD = 92;
const GAP = 16;
const LINK = 28;

/** The rounds side by side: results of finished matches, the one on the board now, and who may meet later. */
export function Bracket({ e, onOpen }: { e: ArenaEvent; onOpen: (game: number | 'live') => void }) {
  const rounds = e.rounds ?? [];
  const players = e.players ?? [];
  const knockout = e.format === 'knockout';
  const tall = (rounds[0]?.matches.length ?? 1) * (CARD + GAP);
  return (
    <ScrollView horizontal showsHorizontalScrollIndicator contentContainerStyle={{ paddingBottom: space(3), gap: knockout ? 0 : space(4) }}>
      {rounds.map((r, i) => (
        <View key={r.name} style={{ flexDirection: 'row' }}>
          <View style={{ width: 226 }}>
            <Text style={[font.small, { fontWeight: '700', color: colors.ink, marginBottom: space(2) }]}>{r.name}</Text>
            <View style={knockout ? { height: tall, justifyContent: 'space-around' } : { gap: space(3) }}>
              {r.matches.map((m) => (
                <Match key={m.match} m={m} e={e} from={rounds[i - 1]?.matches} onOpen={onOpen} />
              ))}
              {!!r.sits_out?.length && <Text style={font.tiny}>Sits out: {r.sits_out.map((p) => players[p].name).join(', ')}</Text>}
            </View>
          </View>
          {knockout && i < rounds.length - 1 && <Links n={r.matches.length} height={tall} done={r.matches.map((m) => m.winner !== null)} />}
          {knockout && i === rounds.length - 1 && (
            <View style={{ justifyContent: 'center', paddingLeft: space(4), height: tall + 30 }}>
              <View style={[styles.champion, !e.champion && { backgroundColor: 'transparent', borderStyle: 'dashed', borderColor: colors.lineStrong }]}>
                <Text style={[font.tiny, e.champion ? { color: colors.gold } : null]}>CHAMPION</Text>
                <Text style={[font.title, { color: e.champion ? '#FFFFFF' : colors.faint }]}>{e.champion ?? '?'}</Text>
              </View>
            </View>
          )}
        </View>
      ))}
    </ScrollView>
  );
}

/** Lines from each pair of matches to the next round's. Gold once the winner is known. */
function Links({ n, height, done }: { n: number; height: number; done: boolean[] }) {
  const slot = height / n;
  return (
    <View style={{ width: LINK, height, marginTop: 30 }}>
      {Array.from({ length: n }, (_, i) => {
        const y = slot * (i + 0.5);
        const mid = slot * (Math.floor(i / 2) * 2 + 1);
        const c = done[i] ? colors.gold : colors.lineStrong;
        return (
          <View key={i}>
            <View style={{ position: 'absolute', left: 0, top: y - 1, width: LINK / 2, height: 2, backgroundColor: c }} />
            <View style={{ position: 'absolute', left: LINK / 2 - 1, top: Math.min(y, mid) - 1, width: 2, height: Math.abs(mid - y) + 2, backgroundColor: c }} />
            <View style={{ position: 'absolute', left: LINK / 2, top: mid - 1, width: LINK / 2, height: 2, backgroundColor: done[i - (i % 2)] && done[i - (i % 2) + 1] ? colors.gold : colors.lineStrong }} />
          </View>
        );
      })}
    </View>
  );
}

const points = (x: number) => `${Math.floor(x) || (x % 1 ? '' : '0')}${x % 1 ? '½' : ''}`;

function Match({ m, e, from, onOpen }: { m: ArenaMatch; e: ArenaEvent; from?: ArenaMatch[]; onOpen: (game: number | 'live') => void }) {
  const players = e.players!;
  const live = !!e.live && e.live.round === m.round && e.live.match === m.match;
  const can = live || m.games.length > 0;
  const feeder = (side: 0 | 1) => {
    const f = from?.[2 * m.match + side];
    return f && f.a !== null && f.b !== null ? `${players[f.a].name} or ${players[f.b].name}` : 'To be decided';
  };
  const row = (p: number | null, side: 0 | 1) => {
    const won = p !== null && m.winner === p;
    const lost = m.winner !== null && !won;
    return (
      <View style={[styles.side, won && { backgroundColor: colors.limeSoft }]}>
        <Text style={[font.small, { flex: 1, color: p === null || lost ? colors.muted : colors.ink, fontWeight: won ? '700' : '500', fontStyle: p === null ? 'italic' : 'normal' }]} numberOfLines={1}>
          {p === null ? feeder(side) : players[p].name}
        </Text>
        {m.games.length > 0 && <Text style={[font.small, { color: colors.ink, fontWeight: '700', fontVariant: ['tabular-nums'] }]}>{points(m.score[side])}</Text>}
      </View>
    );
  };
  const drawn = m.games.length > 0 && m.winner === null && !live && m.score[0] === m.score[1] && e.format !== 'knockout';
  const status = m.bye ? 'Goes through without playing' : live ? 'Playing now' : m.tiebreak ? 'Level: Black went through' : drawn ? 'Draw' : m.winner !== null ? 'Finished' : m.games.length ? 'Goes on' : m.a === null || m.b === null ? 'Waiting' : 'Up next';
  return (
    <Pressable
      disabled={!can}
      onPress={() => onOpen(live ? 'live' : m.games[m.games.length - 1])}
      accessibilityRole={can ? 'button' : undefined}
      accessibilityLabel={`${m.a === null ? 'to be decided' : players[m.a].name} against ${m.b === null ? 'to be decided' : players[m.b].name}. ${status}`}
      style={(s) => [styles.match, live && { borderColor: colors.good }, can && hovered(s) && { borderColor: colors.accent }, !can && !m.bye && { borderStyle: 'dashed' }]}
    >
      {row(m.a, 0)}
      {m.bye ? <View style={styles.side} /> : row(m.b, 1)}
      <Text style={[font.tiny, { paddingHorizontal: space(2) }, live && { color: colors.good, fontWeight: '700' }]}>{status}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  match: { height: CARD, padding: 4, gap: 2, borderRadius: radius.md, borderWidth: 1.5, borderColor: colors.line, backgroundColor: colors.card },
  side: { flexDirection: 'row', alignItems: 'center', gap: space(2), height: 29, paddingHorizontal: space(2), borderRadius: 8 },
  champion: { paddingHorizontal: space(5), paddingVertical: space(4), borderRadius: radius.lg, backgroundColor: '#06291B', borderWidth: 1.5, borderColor: '#06291B' },
});
