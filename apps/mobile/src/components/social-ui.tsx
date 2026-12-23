import { Chess } from 'chess.js';
import { useMemo, useState, type ReactNode } from 'react';
import { Modal, Pressable, StyleSheet, Text, TextInput, View, type TextInputProps } from 'react-native';

import type { Color, EvidenceLevel, PrintRegion, PrintVisual } from '@/lib/api';
import type { SharedPrint } from '@/lib/api-social';
import { buzz } from '@/lib/haptics';
import { hovered } from '@/lib/format';
import { colors, font, radius, sans, shadow, space } from '@/lib/theme';

import { Board } from './Board';
import { Fingerprint, PRINT_RATIO, REGIONS, type Layer, type Tone } from './Fingerprint';
import { Icon, type IconName } from './ui';

export const DARK = '#06291B';

const toneOf = (e: EvidenceLevel): Tone => (e === 'confirmed' || e === 'supported' ? 'gold' : e === 'emerging' ? 'emerald' : 'faint');

export const sharedLayer = (p: Pick<SharedPrint, 'visual' | 'regions'>, tone?: Tone): Layer => ({
  visual: p.visual,
  looks: Object.fromEntries(REGIONS.map((r) => [r, { level: p.regions[r].preference, tone: tone ?? toneOf(p.regions[r].evidence) }])) as Layer['looks'],
});

export const plainLayer = (visual: PrintVisual, levels: Record<PrintRegion, number | null>, tone: Tone): Layer => ({
  visual,
  looks: Object.fromEntries(REGIONS.map((r) => [r, { level: levels[r], tone }])) as Layer['looks'],
});

export function SmallPrint({ print, width, id }: { print: SharedPrint; width: number; id: string }) {
  return (
    <View style={{ width, aspectRatio: PRINT_RATIO, borderRadius: radius.md, overflow: 'hidden' }}>
      <Fingerprint id={id} layer={sharedLayer(print)} piece={print.archetype.piece} marks={false} />
    </View>
  );
}

/* ------------------------------------------------------------- the parts of the one-screen pages */

export interface MenuItem {
  label: string;
  icon: IconName;
  onPress: () => void;
  danger?: boolean;
}

/** The top of a one-screen page: back (or close), a small title, and everything rarely needed behind three dots. */
export function PhoneHeader({ title, onBack, close, menu, children }: { title?: string; onBack: () => void; close?: boolean; menu?: MenuItem[]; children?: ReactNode }) {
  return (
    <View style={styles.header}>
      <Pressable onPress={onBack} accessibilityRole="button" accessibilityLabel={close ? 'Close' : 'Back'} style={(s) => [styles.headerButton, s.pressed && { opacity: 0.6 }]}>
        <Icon name={close ? 'x' : 'chevron-left'} size={24} color={colors.ink} />
      </Pressable>
      <View style={{ flex: 1, minWidth: 0 }}>
        {children ?? (
          <Text style={[font.body, { fontWeight: '600', textAlign: 'center' }]} numberOfLines={1} accessibilityRole="header">
            {title}
          </Text>
        )}
      </View>
      {menu?.length ? <Dots items={menu} /> : children ? null : <View style={styles.headerButton} />}
    </View>
  );
}

export function Dots({ items, color = colors.ink }: { items: MenuItem[]; color?: string }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Pressable onPress={() => setOpen(true)} accessibilityRole="button" accessibilityLabel="More" style={(s) => [styles.headerButton, (s.pressed || hovered(s)) && { opacity: 0.6 }]}>
        <Icon name="more-horizontal" size={22} color={color} />
      </Pressable>
      {open && (
        <Below onClose={() => setOpen(false)} label="More">
          {items.map((i) => (
            <Pressable
              key={i.label}
              accessibilityRole="button"
              onPress={() => {
                setOpen(false);
                i.onPress();
              }}
              style={(s) => [styles.menuRow, (s.pressed || hovered(s)) && { backgroundColor: colors.bg }]}
            >
              <Icon name={i.icon} size={18} color={i.danger ? colors.bad : colors.muted} />
              <Text style={[font.body, i.danger && { color: colors.bad }]}>{i.label}</Text>
            </Pressable>
          ))}
        </Below>
      )}
    </>
  );
}

/** A panel at the bottom of the screen, for a menu or a short form. */
export function Below({ children, onClose, label }: { children: ReactNode; onClose: () => void; label: string }) {
  return (
    <Modal visible transparent animationType="fade" onRequestClose={onClose} supportedOrientations={['portrait', 'landscape']}>
      <Pressable style={[StyleSheet.absoluteFill, { backgroundColor: 'rgba(6,20,14,0.55)' }]} onPress={onClose} accessibilityLabel="Close" />
      <View style={styles.below} role="dialog" aria-label={label}>
        {children}
      </View>
    </Modal>
  );
}

/** A setting with a switch at the end of its line. */
export function SwitchRow({ icon, label, on, onChange }: { icon?: IconName; label: string; on: boolean; onChange: (on: boolean) => void }) {
  return (
    <Pressable
      onPress={() => {
        buzz('tick');
        onChange(!on);
      }}
      accessibilityRole="switch"
      accessibilityState={{ checked: on }}
      aria-checked={on}
      accessibilityLabel={label}
      style={styles.switchRow}
    >
      {icon && <Icon name={icon} size={18} color={colors.muted} />}
      <Text style={[font.body, { flex: 1, color: colors.muted }]}>{label}</Text>
      <View style={[styles.track, { backgroundColor: on ? colors.accent : colors.lineStrong, alignItems: on ? 'flex-end' : 'flex-start' }]}>
        <View style={styles.knob} />
      </View>
    </Pressable>
  );
}

/** The large buttons of these pages. `row`: shares a line equally with its neighbors. */
export function Big({ title, icon, onPress, kind = 'main', disabled, row }: { title: string; icon?: IconName; onPress: () => void; kind?: 'main' | 'line' | 'gold' | 'soft'; disabled?: boolean; row?: boolean }) {
  const fg = { main: colors.onAccent, line: colors.ink, gold: '#23190A', soft: colors.ink }[kind];
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
      style={(s) => [
        styles.big,
        row ? { flex: 1 } : { alignSelf: 'stretch' },
        kind === 'main' && { backgroundColor: colors.accent },
        kind === 'gold' && { backgroundColor: '#E5C78E' },
        kind === 'soft' && { backgroundColor: colors.lime, borderColor: colors.limeLine, borderWidth: 1 },
        kind === 'line' && { borderColor: colors.lineStrong, borderWidth: 1 },
        hovered(s) && { opacity: 0.9 },
        (s.pressed || disabled) && { opacity: 0.55 },
      ]}
    >
      {icon && <Icon name={icon} size={18} color={fg} />}
      <Text style={{ fontFamily: sans, fontSize: 15.5, fontWeight: '600', color: fg, flexShrink: 1 }} numberOfLines={1}>
        {title}
      </Text>
    </Pressable>
  );
}

const FACES = ['#2F6449', '#3D4F7A', '#74414F', '#7F5C1D', '#2F6470', '#5E4A7C'];
/** Someone's first letter on a color that stays theirs. */
export function Avatar({ name, size = 42 }: { name: string; size?: number }) {
  const n = [...name].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 7);
  return (
    <View style={{ width: size, height: size, borderRadius: size * 0.29, alignItems: 'center', justifyContent: 'center', backgroundColor: FACES[n % FACES.length] }}>
      <Text style={{ fontFamily: sans, fontSize: size * 0.42, fontWeight: '700', color: '#F5F2E9' }}>{(name[0] ?? '?').toUpperCase()}</Text>
    </View>
  );
}

/** Thin bars for the steps of something: done, now, still to come. */
export function Steps({ of, at, now = '#E5C78E', done = colors.accent, rest = colors.lineStrong, onPick }: { of: number; at: number; now?: string; done?: string; rest?: string; onPick?: (i: number) => void }) {
  return (
    <View style={{ flexDirection: 'row', gap: 6, flex: 1 }} accessibilityLabel={`Step ${at + 1} of ${of}`}>
      {Array.from({ length: of }, (_, i) => (
        <Pressable key={i} disabled={!onPick} onPress={() => onPick?.(i)} accessibilityRole={onPick ? 'tab' : undefined} accessibilityLabel={onPick ? `Page ${i + 1} of ${of}` : undefined} style={{ flex: 1, height: 28, justifyContent: 'center' }}>
          <View style={{ height: 4, borderRadius: 2, backgroundColor: i < at ? done : i === at ? now : rest }} />
        </Pressable>
      ))}
    </View>
  );
}

/** The dark panel used for anything that is shared. */
export function Panel({ children, center }: { children: ReactNode; center?: boolean }) {
  return <View style={[styles.panel, center && { alignItems: 'center' }]}>{children}</View>;
}

/** Buttons line up at the start of a card by themselves; on a centered panel they need this. */
export const Mid = ({ children }: { children: ReactNode }) => <View style={{ flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'center', gap: space(2) }}>{children}</View>;

export function Input(props: TextInputProps & { label: string }) {
  const { label, style, ...rest } = props;
  return <TextInput accessibilityLabel={label} placeholderTextColor={colors.faint} autoCorrect={false} {...rest} style={[styles.input, style]} />;
}

/** Positions of a clip: the start, then one after each move. */
export function useClip(fen: string, moves: string[]) {
  return useMemo(() => {
    const c = new Chess(fen);
    const out = [c.fen()];
    for (const m of moves) {
      c.move({ from: m.slice(0, 2), to: m.slice(2, 4), promotion: m[4] });
      out.push(c.fen());
    }
    return out;
  }, [fen, moves]);
}

const START = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';

/** A finished game to step through. */
export function GameStrip({ moves, orientation, size }: { moves: string[]; orientation: Color; size: number }) {
  const fens = useClip(START, moves);
  const [at, setAt] = useState(moves.length);
  const step = (icon: 'chevrons-left' | 'chevron-left' | 'chevron-right' | 'chevrons-right', label: string, to: number) => (
    <Pressable onPress={() => setAt(Math.max(0, Math.min(moves.length, to)))} accessibilityRole="button" accessibilityLabel={label} style={styles.step}>
      <Icon name={icon} size={20} color={colors.ink} />
    </Pressable>
  );
  return (
    <View style={{ width: size, gap: space(1) }}>
      <Board fen={fens[at]} size={size} orientation={orientation} lastMove={at ? moves[at - 1] : null} />
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
        {step('chevrons-left', 'Start', 0)}
        {step('chevron-left', 'Back one move', at - 1)}
        <Text style={font.small}>{at ? `Move ${Math.ceil(at / 2)}` : 'Start'}</Text>
        {step('chevron-right', 'Forward one move', at + 1)}
        {step('chevrons-right', 'End', moves.length)}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  panel: { backgroundColor: DARK, borderRadius: 20, padding: space(5), gap: space(3) },
  input: { minHeight: 46, borderWidth: 1, borderColor: colors.lineStrong, borderRadius: radius.md, paddingHorizontal: space(3.5), backgroundColor: colors.card, color: colors.ink, fontFamily: sans, fontSize: 16, minWidth: 0 },
  header: { flexDirection: 'row', alignItems: 'center', minHeight: 44, marginHorizontal: -space(2.5) },
  headerButton: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center' },
  below: { position: 'absolute', bottom: space(4), alignSelf: 'center', width: '94%', maxWidth: 480, padding: space(3), gap: space(1), borderRadius: 22, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.card, ...shadow },
  menuRow: { flexDirection: 'row', alignItems: 'center', gap: space(3), minHeight: 50, paddingHorizontal: space(3), borderRadius: radius.md },
  switchRow: { flexDirection: 'row', alignItems: 'center', gap: space(2.5), minHeight: 44 },
  track: { width: 51, height: 31, borderRadius: 16, padding: 2, justifyContent: 'center' },
  knob: { width: 27, height: 27, borderRadius: 14, backgroundColor: '#FFFFFF' },
  big: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: space(2), minHeight: 52, paddingHorizontal: space(3), borderRadius: 16 },
  step: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center' },
});
