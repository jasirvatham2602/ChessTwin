import { useMutation } from '@tanstack/react-query';
import { Chess, type Square } from 'chess.js';
import { StyleSheet, Text, View } from 'react-native';

import { api } from '@/lib/api';
import { buzz } from '@/lib/haptics';
import type { Mark } from '@/lib/marks';
import { colors, font, space } from '@/lib/theme';

import type { Marks } from './BoardMarks';
import { Big } from './social-ui';
import { Icon, Tag } from './ui';

const PIECE: Record<string, string> = { p: 'pawn', n: 'knight', b: 'bishop', r: 'rook', q: 'queen', k: 'king' };

/** The move an arrow stands for, if it is one. Tried from the newest arrow back. */
function moveOf(fen: string, list: Mark[]) {
  for (const m of [...list].reverse()) {
    if (m.kind !== 'arrow' || m.tone === 'danger') continue;
    try {
      const x = new Chess(fen).move({ from: m.from, to: m.to, promotion: 'q' });
      return { uci: x.from + x.to + (x.promotion ?? ''), san: x.san, from: x.from, to: x.to };
    } catch {}
  }
  return null;
}

/** Whether a square marked as a danger really is one: only what can be seen on the board, who attacks it. */
function danger(fen: string, square: string): { real: boolean; text: string } {
  const g = new Chess(fen);
  const them = g.turn() === 'w' ? 'b' : 'w';
  const by = g.attackers(square as Square, them);
  if (!by.length) return { real: false, text: `${square}: nothing of theirs attacks it right now` };
  const p = g.get(by[0]);
  return { real: true, text: `${square} is attacked by the ${PIECE[p!.type]} on ${by[0]}${by.length > 1 ? `, and ${by.length - 1} more` : ''}` };
}

export interface Judged {
  right: boolean;
  title: string;
  text: string;
  arrow: string;
  notes: { real: boolean; text: string }[];
}

/**
 * Draw your idea first, then see whether it was right. The page hides every hint until then. `best`: the engine's move,
 * already known from the game's analysis.
 */
export function MarkCheck({
  handle,
  fen,
  best,
  marks,
  done,
  onDone,
  onStart,
  onStop,
  on,
  move,
}: {
  handle: string;
  fen: string;
  best: { uci: string; san: string };
  marks: Marks;
  on: boolean;
  done: Judged | null;
  onDone: (j: Judged) => void;
  onStart: () => void;
  onStop: () => void;
  move: { label: string; grade: string | null; bad: boolean; from: number | null; to: number | null };
}) {
  const idea = moveOf(fen, marks.list);
  const check = useMutation({
    mutationFn: async (): Promise<Judged> => {
      const m = idea!;
      const same = m.uci === best.uci;
      // Another move can be just as good; the engine decides. Without one, only the stored choice counts.
      const v = same ? null : await api.checkMove(handle, fen, m.uci).catch(() => null);
      const good = v?.verdict === 'best' || v?.verdict === 'good';
      return {
        right: same || good,
        title: same || good ? 'Your arrow is right' : 'Not this time',
        text: same ? `${best.san} was the move.` : good ? `${m.san} is as good as the engine’s ${best.san}.` : `${v?.why ? `${v.why} ` : ''}The move was ${best.san}.`,
        arrow: `${m.from} to ${m.to}`,
        notes: marks.list.filter((x) => x.tone === 'danger' && x.kind !== 'arrow').slice(0, 3).map((x) => danger(fen, x.from)),
      };
    },
    onSuccess: (j) => {
      buzz(j.right ? 'good' : 'bad');
      onDone(j);
    },
  });
  if (!on) return <Big title="Mark, then check" icon="edit-2" kind="soft" onPress={onStart} />;
  return (
    <View style={{ gap: space(3) }}>
      <View style={styles.card}>
        <Text style={[font.small, { color: '#E5C78E', letterSpacing: 1.8, fontWeight: '600' }]}>MARK, THEN CHECK</Text>
        <Text style={[font.title, { color: '#F5F2E9' }]} accessibilityLiveRegion="polite">
          {done ? done.title : 'What should you play?'}
        </Text>
        <Text style={[font.body, { color: colors.sidebarMuted }]}>{done ? done.text : 'Draw an arrow for your move. Ring anything that looks dangerous in red. The engine stays hidden until you check.'}</Text>
        {done && (
          <View style={{ gap: space(1.5) }}>
            {[{ real: done.right, text: `Arrow: ${done.arrow}` }, ...done.notes].map((n) => (
              <View key={n.text} style={{ flexDirection: 'row', alignItems: 'center', gap: space(2) }}>
                <Icon name={n.real ? 'check-circle' : 'alert-circle'} size={17} color={n.real ? '#8AC79D' : '#E8B765'} />
                <Text style={[font.small, { color: '#F5F2E9', flex: 1 }]}>{n.text}</Text>
              </View>
            ))}
          </View>
        )}
      </View>
      {done && (
        <View style={styles.move}>
          <View style={{ flexDirection: 'row', alignItems: 'center' }}>
            <Text style={[font.body, { fontWeight: '700', flex: 1 }]}>{move.label}</Text>
            {move.grade && <Tag label={move.grade} tone={move.bad ? 'bad' : 'neutral'} />}
          </View>
          {move.from != null && move.to != null && (
            <Text style={font.small}>
              Win chance {Math.round(move.from)}% → {Math.round(move.to)}%
            </Text>
          )}
        </View>
      )}
      <View style={{ flexDirection: 'row', gap: space(2.5) }}>
        {done ? (
          <Big
            row
            title="Try it again"
            icon="rotate-ccw"
            onPress={() => {
              marks.clear();
              check.reset();
              onStart();
            }}
          />
        ) : (
          <Big row title={check.isPending ? 'Checking…' : 'Check'} icon="check" disabled={!idea || check.isPending} onPress={() => check.mutate()} />
        )}
        <Big row title={done ? 'Done' : 'Stop'} kind="line" onPress={onStop} />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  card: { gap: space(2), padding: space(4), borderRadius: 20, borderWidth: 1, borderColor: '#1F4A37', backgroundColor: '#0B3022' },
  move: { gap: 2, padding: space(4), borderRadius: 18, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.card },
});
