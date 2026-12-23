import { useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Platform, Pressable, StyleSheet, Text, View } from 'react-native';
import { Circle, G, Path, Rect } from 'react-native-svg';

import { hovered } from '@/lib/format';
import { social } from '@/lib/api-social';
import { buzz } from '@/lib/haptics';
import { knightCorner, pack, positionKey, toggle, TONE_LABEL, TONES, unpack, type Mark, type MarkMap, type Tone } from '@/lib/marks';
import { loadItem, saveItem } from '@/lib/storage';
import { colors, font, radius, space } from '@/lib/theme';

import { Icon } from './ui';

// Drawing on a board. The marks look engraved, with the fine lines of the ChessPrint, so they can't be mistaken for the
// engine's plain arrows. Board.tsx listens to the mouse and the finger; the state and the pen bar are here.

const WEB = Platform.OS === 'web';
const SEEN = 'repertoire-coach:marks-seen';
const PREFIX = 'repertoire-coach:marks:';

export interface Marks {
  list: Mark[]; // on the position shown
  all: MarkMap;
  tone: Tone;
  setTone: (t: Tone) => void;
  pen: boolean; // one finger or the left button draws instead of moving pieces
  setPen: (on: boolean) => void;
  shape: 'ring' | 'square'; // what a tap with the pen makes
  setShape: (s: 'ring' | 'square') => void;
  /** A key held down on a keyboard: A draws, H highlights. */
  held: () => 'a' | 'h' | null;
  draw: (from: string, to: string, shape: 'ring' | 'square') => void;
  clear: () => void;
  fresh: boolean; // nothing was ever drawn on this device: explain how
}

/** `save`: a name to keep the marks under between visits. Without it they last as long as the page. */
export function useMarks(fen: string, save?: string): Marks {
  const [all, setAll] = useState<MarkMap>(() => (save ? unpack(loadItem(PREFIX + save)) : {}));
  const [tone, setTone] = useState<Tone>('idea');
  const [pen, setPen] = useState(false);
  const [shape, setShape] = useState<'ring' | 'square'>('ring');
  const [fresh, setFresh] = useState(() => loadItem(SEEN) !== '1');
  const down = useRef<'a' | 'h' | null>(null);
  const key = positionKey(fen);
  useEffect(() => {
    if (!save) return;
    let over = false;
    void fetchMarks(save).then((text) => !over && text !== null && setAll(unpack(text)));
    return () => {
      over = true;
    };
  }, [save]);
  const list = all[key] ?? NONE;

  const put = (next: Mark[]) => {
    const map = { ...all, [key]: next };
    if (!next.length) delete map[key];
    setAll(map);
    if (save) {
      saveItem(PREFIX + save, pack(map));
      sendMarks(save);
    }
  };
  const clear = () => list.length > 0 && put([]);
  const live = useRef(clear);
  live.current = clear;

  useFocusEffect(
    useCallback(() => {
      if (!WEB) return;
      const onKey = (e: KeyboardEvent) => {
        const el = e.target as HTMLElement | null;
        if (e.metaKey || e.ctrlKey || e.altKey || el?.closest?.('input, textarea, select, [contenteditable=true]')) return;
        const k = e.key.toLowerCase();
        if (k === 'a' || k === 'h') down.current = k;
        else if (k === 'escape') live.current();
        else if (k === '1' || k === '2' || k === '3') setTone(TONES[Number(k) - 1]);
      };
      const onUp = (e: KeyboardEvent) => {
        if (e.key.toLowerCase() === down.current) down.current = null;
      };
      const drop = () => void (down.current = null); // the key may come up in another window
      window.addEventListener('keydown', onKey);
      window.addEventListener('keyup', onUp);
      window.addEventListener('blur', drop);
      return () => {
        drop();
        window.removeEventListener('keydown', onKey);
        window.removeEventListener('keyup', onUp);
        window.removeEventListener('blur', drop);
      };
    }, []),
  );

  return {
    list,
    all,
    tone,
    setTone,
    pen,
    setPen,
    shape,
    setShape,
    held: () => down.current,
    draw: (from, to, s) => {
      buzz('tick');
      put(toggle(list, { kind: from !== to ? 'arrow' : s, from, to, tone }));
      if (fresh) {
        setFresh(false);
        saveItem(SEEN, '1');
      }
    },
    clear,
    fresh,
  };
}
const NONE: Mark[] = [];

/* ------------------------------------------------------- on the account */

// The server keeps a copy, so drawings follow the player to other devices. `~at`: the server's time of the copy this
// device has; `~new`: drawn here and not sent yet. Whoever drew last wins.
const parts = (save: string) => {
  const i = save.lastIndexOf(':');
  return [save.slice(0, i), save.slice(i + 1)] as const;
};
const waiting: Record<string, ReturnType<typeof setTimeout>> = {};

async function push(save: string) {
  const [handle, key] = parts(save);
  const text = loadItem(PREFIX + save) ?? '';
  try {
    const { at } = await social.saveMarks(handle, key, text);
    saveItem(`${PREFIX}${save}~at`, at);
    if ((loadItem(PREFIX + save) ?? '') === text) saveItem(`${PREFIX}${save}~new`, null);
  } catch {} // sent the next time this game is opened
}

function sendMarks(save: string) {
  saveItem(`${PREFIX}${save}~new`, '1');
  clearTimeout(waiting[save]);
  waiting[save] = setTimeout(() => void push(save), 900);
}

/** The newer drawing from the account, or null when this device already has it. */
async function fetchMarks(save: string): Promise<string | null> {
  const [handle, key] = parts(save);
  try {
    if (loadItem(`${PREFIX}${save}~new`)) return void (await push(save)), null;
    const r = await social.marks(handle, key);
    const mine = loadItem(PREFIX + save);
    if (!r.at) return mine ? (await push(save), null) : null; // drawn before accounts kept them
    if (r.at === loadItem(`${PREFIX}${save}~at`) || loadItem(`${PREFIX}${save}~new`)) return null;
    saveItem(PREFIX + save, r.data || null);
    saveItem(`${PREFIX}${save}~at`, r.at);
    return r.data ?? '';
  } catch {
    return null; // no connection: what is on this device
  }
}

/** Forgets the marks on a player's games, for example when their data is deleted. */
export function forgetMarks(handle: string) {
  try {
    const store = globalThis.localStorage;
    const keys = Array.from({ length: store?.length ?? 0 }, (_, i) => store.key(i)).filter((k): k is string => !!k && k.toLowerCase().startsWith(`${PREFIX}${handle}:`.toLowerCase()));
    keys.forEach((k) => store.removeItem(k));
  } catch {}
}

/* --------------------------------------------------------------- drawing */

export const MARK_COLOR: Record<Tone, string> = { idea: colors.markIdea, danger: colors.markDanger, key: colors.markKey };

interface Geometry {
  sq: number;
  centre: (square: string) => { x: number; y: number };
}

/** Highlights and rings, below the pieces. */
export function MarksBelow({ list, sq, centre }: Geometry & { list: Mark[] }) {
  return (
    <G pointerEvents="none">
      {list.map((m) => {
        const c = MARK_COLOR[m.tone];
        const { x, y } = centre(m.from);
        if (m.kind === 'square') {
          const a = sq * 0.46;
          const b = sq * 0.22;
          return (
            <G key={`s${m.from}`}>
              <Rect x={x - sq / 2} y={y - sq / 2} width={sq} height={sq} fill={c} opacity={0.3} />
              <Path
                d={`M${x - a} ${y - b}V${y - a}H${x - b}M${x + b} ${y - a}H${x + a}V${y - b}M${x + a} ${y + b}V${y + a}H${x + b}M${x - b} ${y + a}H${x - a}V${y + b}`}
                stroke={c}
                strokeWidth={Math.max(2, sq * 0.06)}
                fill="none"
              />
            </G>
          );
        }
        if (m.kind !== 'ring') return null;
        // Three broken ridges, turned against each other like the lines of a fingerprint.
        return (
          <G key={`r${m.from}`} stroke={c} fill="none" strokeLinecap="round">
            {RIDGES.map(([r, w, share, turn], i) => (
              <Circle key={i} cx={x} cy={y} r={r * sq} strokeWidth={Math.max(1, w * sq)} strokeDasharray={`${2 * Math.PI * r * sq * share} ${10 * sq}`} transform={`rotate(${turn} ${x} ${y})`} />
            ))}
          </G>
        );
      })}
    </G>
  );
}
const RIDGES = [
  [0.445, 0.06, 0.88, -60],
  [0.36, 0.036, 0.72, -5],
  [0.29, 0.024, 0.6, 50],
] as const;

/** Arrows, above the pieces. `taken`: squares with a piece, so the head stops short of it. */
export function MarksAbove({ list, sq, centre, taken, faint }: Geometry & { list: Mark[]; taken: (square: string) => boolean; faint?: boolean }) {
  return (
    <G pointerEvents="none" opacity={faint ? 0.6 : 1}>
      {list.map((m) => {
        if (m.kind !== 'arrow') return null;
        const c = MARK_COLOR[m.tone];
        const corner = knightCorner(m.from, m.to);
        const a = centre(m.from);
        const z = centre(m.to);
        const bend = corner ? centre(corner) : a;
        const unit = (p: { x: number; y: number }, q: { x: number; y: number }) => {
          const d = Math.hypot(q.x - p.x, q.y - p.y) || 1;
          return { x: (q.x - p.x) / d, y: (q.y - p.y) / d };
        };
        const out = unit(a, corner ? bend : z); // leaving
        const into = unit(bend, z); // arriving
        const start = { x: a.x + out.x * sq * 0.3, y: a.y + out.y * sq * 0.3 };
        const gap = taken(m.to) ? sq * 0.3 : sq * 0.06;
        const tip = { x: z.x - into.x * gap, y: z.y - into.y * gap };
        const neck = { x: tip.x - into.x * sq * 0.3, y: tip.y - into.y * sq * 0.3 };
        const side = { x: -into.y * sq * 0.24, y: into.x * sq * 0.24 };
        const line = `M${start.x} ${start.y}${corner ? `L${bend.x} ${bend.y}` : ''}L${neck.x} ${neck.y}`;
        const w = sq * 0.2;
        return (
          <G key={`a${m.from}${m.to}`} fill="none" strokeLinejoin="round">
            <Path d={line} stroke={c} strokeWidth={w} strokeLinecap="round" />
            {/* The engraving tells the meanings apart without color: two hairlines, a row of cuts, or one line. */}
            <Path d={line} stroke={colors.markLine} strokeWidth={w * (m.tone === 'key' ? 0.16 : 0.5)} strokeDasharray={m.tone === 'danger' ? `${sq * 0.05} ${sq * 0.09}` : undefined} />
            {m.tone === 'idea' && <Path d={line} stroke={c} strokeWidth={w * 0.28} />}
            <Path d={`M${tip.x} ${tip.y}L${neck.x + side.x} ${neck.y + side.y}L${neck.x - side.x} ${neck.y - side.y}Z`} fill={c} stroke={c} strokeWidth={sq * 0.03} />
          </G>
        );
      })}
    </G>
  );
}

/* --------------------------------------------------------------- the bar */

const mouse = WEB && typeof window !== 'undefined' && !!window.matchMedia?.('(hover: hover) and (pointer: fine)').matches;

/** Under a board: turns the pen on, picks a meaning, and clears. */
export function PenBar({ marks: m, width }: { marks: Marks; width?: number }) {
  return (
    <View style={{ width, gap: space(1) }}>
      <View style={styles.bar} role="toolbar" aria-label="Draw on the board">
        <Pressable
          onPress={() => m.setPen(!m.pen)}
          accessibilityRole="switch"
          accessibilityState={{ checked: m.pen }}
          aria-checked={m.pen}
          accessibilityLabel="Pen: draw instead of moving pieces"
          style={(s) => [styles.pen, m.pen && { backgroundColor: colors.lime }, hovered(s) && !m.pen && { backgroundColor: colors.bg }]}
        >
          <Icon name="edit-2" size={15} color={m.pen ? colors.limeInk : colors.muted} />
          <Text style={[font.small, { fontWeight: '600', color: m.pen ? colors.limeInk : colors.ink }]}>Pen</Text>
        </Pressable>
        <View role="radiogroup" aria-label="Meaning" style={styles.group}>
          {TONES.map((t) => (
            <Pressable key={t} onPress={() => m.setTone(t)} accessibilityRole="radio" accessibilityState={{ checked: m.tone === t }} aria-checked={m.tone === t} accessibilityLabel={TONE_LABEL[t]} style={styles.dot}>
              <View style={[styles.swatch, { backgroundColor: MARK_COLOR[t] }, m.tone === t && { borderColor: colors.ink }]} />
            </Pressable>
          ))}
        </View>
        {m.pen && (
          <View role="radiogroup" aria-label="A tap makes" style={styles.group}>
            {(['ring', 'square'] as const).map((s) => (
              <Pressable
                key={s}
                onPress={() => m.setShape(s)}
                accessibilityRole="radio"
                accessibilityState={{ checked: m.shape === s }}
                aria-checked={m.shape === s}
                accessibilityLabel={s === 'ring' ? 'Tap for a ring' : 'Tap for a highlight'}
                style={[styles.dot, m.shape === s && { backgroundColor: colors.limeSoft }]}
              >
                <Icon name={s === 'ring' ? 'circle' : 'square'} size={16} color={m.shape === s ? colors.ink : colors.muted} />
              </Pressable>
            ))}
          </View>
        )}
        <Text style={[font.tiny, { flex: 1, minWidth: 0 }]} numberOfLines={1}>
          {TONE_LABEL[m.tone]}
        </Text>
        <Pressable onPress={m.clear} disabled={!m.list.length} accessibilityRole="button" accessibilityLabel="Clear the drawing" style={[styles.pen, !m.list.length && { opacity: 0.4 }]}>
          <Text style={[font.small, { fontWeight: '600' }]}>Clear</Text>
        </Pressable>
      </View>
      {m.pen ? (
        <Text style={font.tiny}>Drag for an arrow, tap for a {m.shape === 'ring' ? 'ring' : 'highlight'}. Turn the pen off to move pieces.</Text>
      ) : (
        m.fresh && <Text style={font.tiny}>{mouse ? 'Right-drag draws an arrow, right-click a ring. On a trackpad, hold A and drag, or H and click.' : 'Turn on the pen to draw arrows and rings.'}</Text>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  bar: { flexDirection: 'row', alignItems: 'center', gap: space(1), paddingHorizontal: space(1), minHeight: 46, borderRadius: radius.md, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.card },
  pen: { flexDirection: 'row', alignItems: 'center', gap: space(1.5), paddingHorizontal: space(2.5), minHeight: 38, borderRadius: radius.sm },
  group: { flexDirection: 'row', alignItems: 'center' },
  dot: { width: 34, height: 38, alignItems: 'center', justifyContent: 'center', borderRadius: radius.sm },
  swatch: { width: 22, height: 22, borderRadius: 11, borderWidth: 2.5, borderColor: 'transparent' },
});
