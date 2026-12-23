import { router } from 'expo-router';
import { useState } from 'react';
import { Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import type { Insight, Profile } from '@/lib/api';
import { hovered } from '@/lib/format';
import { baseLabel, type Signal } from '@/lib/insights';
import { colors, font, radius, space, sans } from '@/lib/theme';

import { Icon, Tag, fmtDelta } from './ui';

/** One finding: icon, category, plain title and sentence, the two numbers being compared, and whether it held up. */
export function SignalRow({ s, compact }: { s: Signal; compact?: boolean }) {
  const tint = s.good ? colors.good : colors.bad;
  const soft = s.good ? colors.goodSoft : colors.badSoft;
  const open = () => {
    const ev = s.insight.data.evidence?.[0];
    if (s.insight.dimension === 'opening')
      router.push({ pathname: '/games', params: { opening: String(s.insight.data.name), color: String(s.insight.data.color) } });
    else if (ev) router.push({ pathname: '/game', params: { id: String(ev.game_id), ply: String(ev.ply) } });
    else router.push('/profile');
  };
  return (
    <Pressable onPress={open} accessibilityRole="button" style={(st) => [styles.signal, hovered(st) && { borderColor: colors.faint }]}>
      <View style={[styles.signalIcon, { backgroundColor: soft }]}>
        <Icon name={s.icon} size={18} color={tint} />
      </View>
      <View style={{ flex: 1, minWidth: 180, gap: 3 }}>
        <Tag label={s.category} />
        <Text style={[font.body, { fontWeight: '700' }]}>{s.title}</Text>
        {!compact && <Text style={font.small}>{s.sentence}</Text>}
      </View>
      <View style={styles.signalNumbers}>
        <View style={[styles.versus, { backgroundColor: soft }]}>
          <Text style={{ color: tint, fontWeight: '800', fontFamily: sans, fontSize: 15, fontVariant: ['tabular-nums'] }}>{s.yours}</Text>
          <Text style={[font.tiny, { color: tint }]}>vs {s.theirs}</Text>
        </View>
        <Text style={[font.tiny, { textAlign: 'center' }]}>{s.compare}</Text>
      </View>
      <View style={{ width: 70, alignItems: 'center' }}>
        <Text style={[font.body, { fontWeight: '700' }]}>{s.games}</Text>
        <Text style={font.tiny}>games</Text>
      </View>
      <View style={{ width: 118 }}>
        {s.heldUp === true ? (
          <View style={styles.status}>
            <Icon name="check" size={16} color={colors.good} />
            <Text style={[font.tiny, { color: colors.ink }]}>Held up in your recent games</Text>
          </View>
        ) : s.heldUp === false ? (
          <View style={styles.status}>
            <Icon name="alert-triangle" size={15} color={colors.warn} />
            <Text style={[font.tiny, { color: colors.ink }]}>Not seen in recent games</Text>
          </View>
        ) : s.games < 40 ? (
          <Tag label="Small sample" tone="warn" />
        ) : (
          <Text style={font.tiny}>Not re-tested yet</Text>
        )}
      </View>
    </Pressable>
  );
}

interface ProfileRow {
  label: string;
  value: number; // positive = better than the comparison
  ci: [number, number] | null;
  kind: string;
}

/** Rows for the position profile: vs. rating peers when the model is on, else vs. the player's own average. */
export function profileRows(p: Profile): { rows: ProfileRow[]; peers: boolean } {
  const peerCards = p.insights.filter((i: Insight) => i.dimension === ('peer_cluster' as Insight['dimension']) && i.kind !== 'insufficient');
  if (peerCards.length) {
    return {
      peers: true,
      rows: peerCards.map((i) => {
        const ci = i.data.ci95 as [number, number] | null;
        return { label: baseLabel(i.label), value: -(i.data.diff ?? 0), ci: ci ? [-ci[1], -ci[0]] : null, kind: i.kind };
      }),
    };
  }
  const rows = (p.breakdowns.cluster ?? p.breakdowns.structure ?? []).filter((r) => r.kind !== 'insufficient');
  return {
    peers: false,
    rows: rows.map((r) => ({ label: r.label, value: -r.diff, ci: r.ci95 ? [-r.ci95[1], -r.ci95[0]] : null, kind: r.kind })),
  };
}

/** Horizontal bars around zero with 95% whiskers. Right of zero = better. */
export function PositionProfile({ rows, max = 9 }: { rows: ProfileRow[]; max?: number }) {
  const { width: screen } = useWindowDimensions();
  const [all, setAll] = useState(false);
  const sorted = [...rows].sort((a, b) => b.value - a.value);
  const shown = all ? sorted : sorted.slice(0, max);
  const rest = sorted.length - shown.length;
  const lim = Math.max(4, ...shown.map((r) => Math.max(Math.abs(r.value), ...(r.ci ? r.ci.map(Math.abs) : [0])))) * 1.05;
  const W = Math.min(220, Math.max(110, (screen - 340) / 4));
  const x = (v: number) => ((Math.max(-lim, Math.min(lim, v)) + lim) / (2 * lim)) * W;
  return (
    <View style={{ gap: space(1) }}>
      {shown.map((r) => {
        const tint = r.kind === 'strength' ? colors.good : r.kind === 'weakness' ? colors.bad : colors.neutral;
        const x0 = x(0);
        const xv = x(r.value);
        return (
          <View key={r.label} style={styles.pRow}>
            <Text style={[font.small, { flex: 1, minWidth: 120, color: colors.ink, lineHeight: 17 }]} numberOfLines={2}>
              {r.label}
            </Text>
            <View style={{ width: W, height: 26, justifyContent: 'center' }}>
              <View style={{ position: 'absolute', left: x0, width: 1, top: 0, bottom: 0, backgroundColor: colors.faint }} />
              <View
                style={{
                  position: 'absolute',
                  left: Math.min(x0, xv),
                  width: Math.max(2, Math.abs(xv - x0)),
                  height: 14,
                  borderRadius: 3,
                  backgroundColor: tint,
                  opacity: r.kind === 'neutral' ? 0.45 : 0.85,
                }}
              />
              {r.ci && (
                <View style={{ position: 'absolute', left: x(r.ci[0]), width: Math.max(1, x(r.ci[1]) - x(r.ci[0])), height: 1.5, backgroundColor: colors.ink, opacity: 0.6 }} />
              )}
            </View>
            <Text style={[font.small, { width: 64, textAlign: 'right', color: colors.ink, fontVariant: ['tabular-nums'] }]}>{fmtDelta(r.value)} pts</Text>
          </View>
        );
      })}
      <View style={[styles.pRow, { marginTop: space(1) }]}>
        <View style={{ flex: 1 }}>
          {rest > 0 && (
            <Pressable onPress={() => setAll(true)} accessibilityRole="button">
              <Text style={[font.small, { color: colors.accent, fontWeight: '600' }]}>+ {rest} more types</Text>
            </Pressable>
          )}
        </View>
        <View style={{ width: W, flexDirection: 'row', justifyContent: 'space-between' }}>
          <Text style={font.tiny}>← more mistakes</Text>
          <Text style={font.tiny}>fewer mistakes →</Text>
        </View>
        <View style={{ width: 64 }} />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  signal: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    gap: space(3),
    padding: space(3.5),
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.line,
    backgroundColor: colors.card,
  },
  signalIcon: { width: 40, height: 40, borderRadius: 10, alignItems: 'center', justifyContent: 'center', alignSelf: 'flex-start' },
  signalNumbers: { alignItems: 'center', gap: 3, width: 112 },
  versus: { paddingHorizontal: space(2.5), paddingVertical: space(1), borderRadius: radius.sm, alignItems: 'center' },
  status: { flexDirection: 'row', gap: space(1.5), alignItems: 'flex-start' },
  pRow: { flexDirection: 'row', alignItems: 'center', gap: space(3) },
});
