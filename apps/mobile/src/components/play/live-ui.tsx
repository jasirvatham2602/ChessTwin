import { useEffect, useState, type ReactNode } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { PieceIcon } from '@/components/Board';
import { Icon, type IconName } from '@/components/ui';
import type { Color } from '@/lib/api';
import { fmtMs, lowTime } from '@/lib/clock';
import { hovered } from '@/lib/format';
import { colors, font, radius, shadow, space, sans } from '@/lib/theme';

/** One clock. It redraws itself while running; the time always comes from timestamps, never from counting ticks. */
export function ClockFace({ timeLeft, running, initialMs, label }: { timeLeft: () => number; running: boolean; initialMs: number; label: string }) {
  const [, tick] = useState(0);
  useEffect(() => {
    if (!running) return;
    const t = setInterval(() => tick((n) => n + 1), 100);
    return () => clearInterval(t);
  }, [running]);
  const ms = timeLeft();
  const low = lowTime(ms, initialMs);
  const bg = running ? (low ? colors.bad : colors.sidebar) : low ? colors.badSoft : colors.neutralSoft;
  const fg = running ? (low ? colors.card : colors.sidebarText) : low ? colors.bad : colors.ink;
  return (
    <View
      style={[styles.clock, { backgroundColor: bg }]}
      accessible
      accessibilityRole="timer"
      accessibilityLabel={`${label}: ${fmtMs(ms)}${running ? ', running' : ''}`}
    >
      <Text style={[styles.clockText, { color: fg }]}>{fmtMs(ms)}</Text>
    </View>
  );
}

/** A player's line above or below the board: name, captured pieces, clock. */
export function PlayerBar({ name, detail, captured, lead, icon, color, children }: {
  name: string;
  detail?: string;
  captured: string[];
  lead: number;
  icon: IconName;
  /** The player's colour: captured pieces are the other side's. */
  color: Color;
  children?: ReactNode;
}) {
  const piece = (t: string) => (color === 'white' ? t : t.toUpperCase());
  return (
    <View style={styles.bar}>
      <View style={styles.avatar}>
        <Icon name={icon} size={17} color={colors.accent} />
      </View>
      <View style={{ flex: 1, minWidth: 0 }}>
        <Text style={[font.body, { fontWeight: '700' }]} numberOfLines={1}>
          {name}
          {detail ? <Text style={[font.small, { fontWeight: '400' }]}> {detail}</Text> : null}
        </Text>
        <View
          style={styles.captured}
          accessible
          accessibilityLabel={`${name} captured ${captured.length} ${captured.length === 1 ? 'piece' : 'pieces'}${lead > 0 ? `, ahead by ${lead}` : ''}`}
        >
          {captured.map((t, i) => (
            <View key={i} style={{ marginLeft: i > 0 && captured[i - 1] === t ? -8 : 0 }}>
              <PieceIcon piece={piece(t)} size={17} />
            </View>
          ))}
          {lead > 0 && <Text style={[font.tiny, { marginLeft: 3 }]}>+{lead}</Text>}
        </View>
      </View>
      {children}
    </View>
  );
}

/** A small button with an icon and a word underneath, for the row below the board. */
export function IconAction({ icon, label, onPress, active, danger, hint }: { icon: IconName; label: string; onPress: () => void; active?: boolean; danger?: boolean; hint?: string }) {
  const c = danger ? colors.bad : active ? colors.accent : colors.muted;
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={hint ?? label}
      accessibilityState={active === undefined ? undefined : { selected: active }}
      style={(st) => [styles.action, active && { backgroundColor: colors.accentSoft }, (st.pressed || hovered(st)) && { backgroundColor: colors.neutralSoft }]}
    >
      <Icon name={icon} size={18} color={c} />
      <Text style={[font.tiny, { color: c, fontWeight: '600' }]}>{label}</Text>
    </Pressable>
  );
}

const PROMO: { piece: 'q' | 'r' | 'b' | 'n'; label: string }[] = [
  { piece: 'q', label: 'Queen' },
  { piece: 'r', label: 'Rook' },
  { piece: 'b', label: 'Bishop' },
  { piece: 'n', label: 'Knight' },
];

export function PromotionPicker({ color, onPick, onCancel }: { color: Color; onPick: (p: 'q' | 'r' | 'b' | 'n') => void; onCancel: () => void }) {
  return (
    <Overlay onClose={onCancel} label="Choose a piece to promote to">
      <Text style={[font.h2, { textAlign: 'center' }]}>Promote to</Text>
      <View style={{ flexDirection: 'row', gap: space(2), justifyContent: 'center' }}>
        {PROMO.map((p) => (
          <Pressable
            key={p.piece}
            onPress={() => onPick(p.piece)}
            accessibilityRole="button"
            accessibilityLabel={`Promote to ${p.label.toLowerCase()}`}
            style={(st) => [styles.promo, (st.pressed || hovered(st)) && { borderColor: colors.accent }]}
          >
            <PieceIcon piece={color === 'white' ? p.piece.toUpperCase() : p.piece} size={46} />
            <Text style={font.tiny}>{p.label}</Text>
          </Pressable>
        ))}
      </View>
    </Overlay>
  );
}

/** A card over the whole game. Tapping outside closes it. */
export function Overlay({ children, onClose, label, bottom }: { children: ReactNode; onClose?: () => void; label: string; bottom?: boolean }) {
  return (
    <View style={[StyleSheet.absoluteFill, styles.overlay, bottom && { justifyContent: 'flex-end' }]} accessibilityViewIsModal role="dialog" aria-label={label}>
      <Pressable style={[StyleSheet.absoluteFill, styles.scrim]} onPress={onClose} disabled={!onClose} accessibilityLabel={onClose ? 'Close' : undefined} accessibilityRole={onClose ? 'button' : undefined} />
      <View style={styles.sheet}>{children}</View>
    </View>
  );
}

export function MoveList({ sans, startPly }: { sans: string[]; startPly: number }) {
  if (!sans.length) return <Text style={font.small}>No moves yet.</Text>;
  const rows: { no: number; w: string; b: string }[] = [];
  sans.forEach((san, i) => {
    const ply = startPly + i; // 0 = White's first move
    const no = Math.floor(ply / 2) + 1;
    if (ply % 2 === 0) rows.push({ no, w: san, b: '' });
    else if (rows.length && rows[rows.length - 1].no === no) rows[rows.length - 1].b = san;
    else rows.push({ no, w: '…', b: san });
  });
  return (
    <View>
      {rows.map((r) => (
        <View key={r.no} style={{ flexDirection: 'row', paddingVertical: 3 }}>
          <Text style={[font.small, { width: 36 }]}>{r.no}.</Text>
          <Text style={[font.body, { flex: 1 }]}>{r.w}</Text>
          <Text style={[font.body, { flex: 1 }]}>{r.b}</Text>
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  bar: { height: 48, flexDirection: 'row', alignItems: 'center', gap: space(2) },
  avatar: { width: 34, height: 34, borderRadius: 17, backgroundColor: colors.accentSoft, alignItems: 'center', justifyContent: 'center' },
  captured: { flexDirection: 'row', alignItems: 'center', height: 18, overflow: 'hidden' },
  clock: { minWidth: 96, height: 44, paddingHorizontal: space(3), borderRadius: radius.md, alignItems: 'center', justifyContent: 'center' },
  clockText: { fontFamily: sans, fontSize: 25, fontWeight: '800', fontVariant: ['tabular-nums'], letterSpacing: -0.5 },
  action: { flex: 1, height: 48, borderRadius: radius.md, alignItems: 'center', justifyContent: 'center', gap: 2 },
  promo: { width: 66, paddingVertical: space(1.5), borderRadius: radius.md, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.boardLight, alignItems: 'center' },
  overlay: { alignItems: 'center', justifyContent: 'center', padding: space(3), zIndex: 10 },
  scrim: { backgroundColor: colors.ink, opacity: 0.45 },
  sheet: { width: '100%', maxWidth: 400, maxHeight: '100%', gap: space(3), padding: space(5), borderRadius: radius.lg, backgroundColor: colors.card, ...shadow },
});
