import { router } from 'expo-router';
import { useState, type ReactNode } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { hovered } from '@/lib/format';
import type { Signal } from '@/lib/insights';
import { colors, font, radius, space, sans } from '@/lib/theme';

import type { profileRows } from './Signals';
import { Icon, fmtDelta, type IconName } from './ui';

/** A titled group of rows on one card, with a quiet heading above it. */
export function ListGroup({ title, action, children }: { title?: string; action?: { label: string; onPress: () => void }; children: ReactNode }) {
  return (
    <View style={{ gap: space(2) }}>
      {title && (
        <View style={styles.groupHead}>
          <Text style={[font.h2, { flex: 1 }]} accessibilityRole="header">
            {title}
          </Text>
          {action && (
            <Pressable onPress={action.onPress} accessibilityRole="link" hitSlop={12}>
              <Text style={[font.small, { color: colors.accent, fontWeight: '700' }]}>{action.label}</Text>
            </Pressable>
          )}
        </View>
      )}
      <View style={styles.group}>{children}</View>
    </View>
  );
}

export function ListRow({
  icon,
  title,
  body,
  onPress,
  first,
  right,
  tint = colors.accent,
  soft = colors.accentSoft,
}: {
  icon: IconName;
  title: string;
  body?: string;
  onPress: () => void;
  /** The first row of a group has no line above it. */
  first?: boolean;
  right?: ReactNode;
  tint?: string;
  soft?: string;
}) {
  return (
    <Pressable onPress={onPress} accessibilityRole="link" style={(st) => [styles.row, (st.pressed || hovered(st)) && { backgroundColor: colors.bg }]}>
      <View style={[styles.rowIcon, { backgroundColor: soft }]}>
        <Icon name={icon} size={18} color={tint} />
      </View>
      <View style={[styles.rowBody, !first && styles.rowLine]}>
        <View style={{ flex: 1, minWidth: 0, gap: 1 }}>
          <Text style={[font.body, { fontWeight: '700' }]}>{title}</Text>
          {body && <Text style={font.small}>{body}</Text>}
        </View>
        {right}
        <Icon name="chevron-right" size={18} color={colors.faint} />
      </View>
    </Pressable>
  );
}

export function openSignal(s: Signal) {
  const ev = s.insight.data.evidence?.[0];
  if (s.insight.dimension === 'opening')
    router.push({ pathname: '/games', params: { opening: String(s.insight.data.name), color: String(s.insight.data.color) } });
  else if (ev) router.push({ pathname: '/game', params: { id: String(ev.game_id), ply: String(ev.ply) } });
  else router.push('/profile');
}

/** A finding on a phone. `full` adds the sentence, how many games it rests on and whether it held up. */
export function SignalLine({ s, first, full }: { s: Signal; first?: boolean; full?: boolean }) {
  const tint = s.good ? colors.good : colors.bad;
  const soft = s.good ? colors.goodSoft : colors.badSoft;
  const checked =
    s.heldUp === true ? 'Held up in your recent games' : s.heldUp === false ? 'Not seen in recent games' : s.games < 40 ? 'Small sample' : 'Not re-tested yet';
  return (
    <Pressable
      onPress={() => openSignal(s)}
      accessibilityRole="button"
      style={({ pressed }) => [styles.signal, !first && styles.rowLine, pressed && { backgroundColor: colors.bg }]}
    >
      <View style={[styles.rowIcon, { backgroundColor: soft }]}>
        <Icon name={s.good ? 'trending-up' : 'trending-down'} size={18} color={tint} />
      </View>
      <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
        <View style={styles.signalHead}>
          <Text style={[font.body, { flex: 1, minWidth: 0, fontWeight: '700' }]}>{s.title}</Text>
          <View style={{ alignItems: 'flex-end' }}>
            <Text style={[styles.yours, { color: tint }]}>{s.yours}</Text>
            <Text style={styles.theirs}>vs {s.theirs}</Text>
          </View>
        </View>
        {full ? (
          <>
            <Text style={font.small}>{s.sentence}</Text>
            <View style={styles.signalFoot}>
              {s.heldUp != null && <Icon name={s.heldUp ? 'check' : 'alert-triangle'} size={13} color={s.heldUp ? colors.good : colors.warn} />}
              <Text style={[font.tiny, { flexShrink: 1 }]}>
                {s.category} · {s.games} games · {checked}
              </Text>
            </View>
          </>
        ) : (
          <Text style={font.tiny}>
            {s.compare} · {s.games} games
          </Text>
        )}
      </View>
    </Pressable>
  );
}

/** The position profile on a phone: the bar gets the full width under its name. Right of the line = better. */
export function PositionBars({ rows, max = 6 }: { rows: ReturnType<typeof profileRows>['rows']; max?: number }) {
  const [all, setAll] = useState(false);
  const [W, setW] = useState(0);
  const sorted = [...rows].sort((a, b) => b.value - a.value);
  const shown = all ? sorted : sorted.slice(0, max);
  const rest = sorted.length - shown.length;
  const lim = Math.max(4, ...shown.map((r) => Math.max(Math.abs(r.value), ...(r.ci ? r.ci.map(Math.abs) : [0])))) * 1.05;
  const x = (v: number) => ((Math.max(-lim, Math.min(lim, v)) + lim) / (2 * lim)) * W;
  return (
    <View style={{ gap: space(3) }}>
      <View style={styles.axis}>
        <Text style={font.tiny}>← more mistakes</Text>
        <Text style={font.tiny}>fewer mistakes →</Text>
      </View>
      {shown.map((r, i) => {
        const tint = r.kind === 'strength' ? colors.good : r.kind === 'weakness' ? colors.bad : colors.neutral;
        return (
          <View key={r.label} style={{ gap: space(1) }}>
            <View style={styles.signalHead}>
              <Text style={[font.small, { flex: 1, color: colors.ink }]}>{r.label}</Text>
              <Text style={[font.small, { color: colors.ink, fontWeight: '700', fontVariant: ['tabular-nums'] }]}>{fmtDelta(r.value)} pts</Text>
            </View>
            <View onLayout={i === 0 ? (e) => setW(e.nativeEvent.layout.width) : undefined} style={styles.barTrack}>
              {W > 0 && (
                <>
                  <View
                    style={{
                      position: 'absolute',
                      left: Math.min(x(0), x(r.value)),
                      width: Math.max(2, Math.abs(x(r.value) - x(0))),
                      height: 10,
                      borderRadius: 3,
                      backgroundColor: tint,
                      opacity: r.kind === 'neutral' ? 0.45 : 0.85,
                    }}
                  />
                  {r.ci && (
                    <View style={{ position: 'absolute', left: x(r.ci[0]), width: Math.max(1, x(r.ci[1]) - x(r.ci[0])), height: 1.5, backgroundColor: colors.ink, opacity: 0.6 }} />
                  )}
                  <View style={{ position: 'absolute', left: x(0), width: 1, top: 0, bottom: 0, backgroundColor: colors.faint }} />
                </>
              )}
            </View>
          </View>
        );
      })}
      {rest > 0 && (
        <Pressable onPress={() => setAll(true)} accessibilityRole="button" hitSlop={10} style={{ alignSelf: 'flex-start' }}>
          <Text style={[font.small, { color: colors.accent, fontWeight: '700' }]}>Show {rest} more types</Text>
        </Pressable>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  groupHead: { flexDirection: 'row', alignItems: 'center', gap: space(3), paddingHorizontal: space(1) },
  group: { backgroundColor: colors.card, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.line, overflow: 'hidden' },
  row: { flexDirection: 'row', alignItems: 'center', gap: space(3), paddingLeft: space(4) },
  rowIcon: { width: 38, height: 38, borderRadius: 11, alignItems: 'center', justifyContent: 'center' },
  rowBody: { flex: 1, minWidth: 0, flexDirection: 'row', alignItems: 'center', gap: space(2), minHeight: 64, paddingVertical: space(3), paddingRight: space(3) },
  rowLine: { borderTopWidth: 1, borderTopColor: colors.line },
  signal: { flexDirection: 'row', gap: space(3), paddingHorizontal: space(4), paddingVertical: space(3.5) },
  signalHead: { flexDirection: 'row', alignItems: 'flex-start', gap: space(3) },
  signalFoot: { flexDirection: 'row', alignItems: 'center', gap: space(1.5), marginTop: 2 },
  yours: { fontFamily: sans, fontSize: 15, lineHeight: 22, fontWeight: '800', fontVariant: ['tabular-nums'] },
  theirs: { fontFamily: sans, fontSize: 12, lineHeight: 15, color: colors.muted, fontVariant: ['tabular-nums'] },
  axis: { flexDirection: 'row', justifyContent: 'space-between' },
  barTrack: { height: 16, justifyContent: 'center', borderRadius: 4, backgroundColor: colors.bg },
});
