import { useState } from 'react';
import { Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import type { Color, SparReport } from '@/lib/api';
import { colors, font, radius, space } from '@/lib/theme';

import { Board } from './Board';
import { Card, Icon } from './ui';

const arrow = (uci: string, color: string) => ({ from: uci.slice(0, 2), to: uci.slice(2, 4), color });
const num = (ply: number) => `${Math.ceil(ply / 2)}${ply % 2 ? '.' : '...'}`;

/** After a practice game: accuracy, the aimed-at positions, the past self's choices, and the costliest moves. */
export function PracticeReport({ r, color, label }: { r: SparReport; color: Color; label: string }) {
  const { width } = useWindowDimensions();
  const [open, setOpen] = useState(r.costly[0] ? `m${r.costly[0].ply}` : r.past?.examples[0] ? `p${r.past.examples[0].ply}` : '');
  const size = Math.min(width - 96, 320);
  const toggle = (k: string) => setOpen(open === k ? '' : k);
  return (
    <View style={{ gap: space(4), width: '100%', maxWidth: 760 }}>
      <Card>
        <Text style={font.title}>
          {r.good} good {r.good === 1 ? 'move' : 'moves'} out of {r.decisions}
        </Text>
        <Text style={[font.body, { marginTop: space(1) }]}>
          You gave away {r.loss_per_move} points of win chance per move, with {r.mistakes} {r.mistakes === 1 ? 'mistake' : 'mistakes'}. One practice game is a small sample.
        </Text>
      </Card>
      {r.aim.map((a) => (
        <Card key={a.key} title={`You in ${a.label}`} icon="crosshair">
          <Text style={font.body}>
            {a.moves === 0
              ? 'The game never got there. Try again, or start from a position that leads to it.'
              : a.loss === null
                ? `Only ${a.moves} of your ${a.of} moves were in ${a.label}, too few to say how they went.`
                : `${a.moves} of your ${a.of} moves were there. You gave away ${a.loss} points per move${a.usual === null ? '.' : `, against ${a.usual} in your real games.`}`}
          </Text>
        </Card>
      ))}
      {r.past && (
        <Card title={label === 'Past self' ? 'You and your past self' : `You and your past self, ${label}`} icon="clock">
          <Text style={font.body}>
            {r.past.different === 0
              ? 'Your past self would have made the same choices wherever it had a clear favorite.'
              : `You went a different way ${r.past.different} ${r.past.different === 1 ? 'time' : 'times'}: ${r.past.better} clearly better, ${r.past.worse} clearly worse.`}
          </Text>
          <View style={{ marginTop: space(2) }}>
            {r.past.examples.map((x) => (
              <Row key={x.ply} open={open === `p${x.ply}`} onPress={() => toggle(`p${x.ply}`)} title={`${num(x.ply)} ${x.you}`} text={`Your past self: ${x.past} (${x.past_pct}% likely). Yours was ${Math.abs(Math.round(x.gain))} points ${x.gain > 0 ? 'better' : 'worse'}.`}>
                <Board fen={x.fen} size={size} orientation={color} arrows={[arrow(x.past_uci, colors.mistake), arrow(x.you_uci, '#2F6FB5')]} />
                <Text style={font.tiny}>Blue: you. Orange: your past self.</Text>
              </Row>
            ))}
          </View>
        </Card>
      )}
      {r.costly.length > 0 && (
        <Card title="What cost you" icon="alert-circle">
          {r.costly.map((x) => (
            <Row key={x.ply} open={open === `m${x.ply}`} onPress={() => toggle(`m${x.ply}`)} title={`${num(x.ply)} ${x.san}, ${Math.round(x.loss)} points`} text={x.text}>
              <Board fen={x.fen} size={size} orientation={color} arrows={[arrow(x.uci, colors.mistake), arrow(x.best_uci, colors.boardGood)]} />
            </Row>
          ))}
        </Card>
      )}
    </View>
  );
}

function Row({ open, onPress, title, text, children }: { open: boolean; onPress: () => void; title: string; text: string; children: React.ReactNode }) {
  return (
    <View style={styles.row}>
      <Pressable onPress={onPress} accessibilityRole="button" accessibilityState={{ expanded: open }} aria-expanded={open} style={{ flexDirection: 'row', alignItems: 'center', gap: space(2), minHeight: 44 }}>
        <View style={{ flex: 1, minWidth: 0 }}>
          <Text style={[font.body, { fontWeight: '600', color: colors.ink }]}>{title}</Text>
          <Text style={font.small}>{text}</Text>
        </View>
        <Icon name={open ? 'chevron-up' : 'chevron-down'} color={colors.muted} />
      </Pressable>
      {open && <View style={{ gap: space(2), marginTop: space(2), borderRadius: radius.md }}>{children}</View>}
    </View>
  );
}

const styles = StyleSheet.create({ row: { paddingVertical: space(2.5), borderTopWidth: 1, borderTopColor: colors.line } });
