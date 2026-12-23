import { useRef, useState, type ReactNode } from 'react';
import { PanResponder, Platform, Pressable, StyleSheet, Text, View, type GestureResponderEvent } from 'react-native';

import { colors, font, space } from '@/lib/theme';

import { Icon } from './ui';

const MAX = 4;
const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v));

/** Pinch to zoom in on a picture and drag to move around in it. The buttons do the same without a touch screen. */
export function Zoomable({ children }: { children: ReactNode }) {
  const [at, setAt] = useState({ k: 1, x: 0, y: 0 });
  const now = useRef(at);
  now.current = at;
  const box = useRef({ w: 1, h: 1 });
  const start = useRef<{ dist: number; mx: number; my: number; k: number; x: number; y: number } | null>(null);
  const set = (k: number, x: number, y: number) => {
    const s = clamp(k, 1, MAX);
    const { w, h } = box.current;
    const next = { k: s, x: clamp(x, (-w * (s - 1)) / 2, (w * (s - 1)) / 2), y: clamp(y, (-h * (s - 1)) / 2, (h * (s - 1)) / 2) };
    now.current = next;
    setAt(next);
  };
  const read = (e: GestureResponderEvent) => {
    const t = e.nativeEvent.touches;
    const a = t[0] ?? e.nativeEvent;
    const b = t[1] ?? a;
    return { two: t.length > 1, dist: Math.hypot(a.pageX - b.pageX, a.pageY - b.pageY), mx: (a.pageX + b.pageX) / 2, my: (a.pageY + b.pageY) / 2 };
  };
  const grab = (e: GestureResponderEvent) => {
    const { dist, mx, my } = read(e);
    start.current = { dist, mx, my, ...now.current };
  };
  const pan = useRef(
    PanResponder.create({
      // Two fingers always zoom. One finger moves the picture only while it is zoomed in; a tap goes through to it.
      onStartShouldSetPanResponderCapture: (e) => e.nativeEvent.touches?.length === 2,
      onMoveShouldSetPanResponderCapture: (e, g) => e.nativeEvent.touches?.length === 2 || (now.current.k > 1 && Math.hypot(g.dx, g.dy) > 6),
      onPanResponderTerminationRequest: () => false,
      onPanResponderGrant: grab,
      onPanResponderMove: (e) => {
        const s = start.current;
        const { two, dist, mx, my } = read(e);
        // A finger was added or lifted: go on from here.
        if (!s || two !== s.dist > 0) return grab(e);
        set(two ? s.k * (dist / s.dist) : s.k, s.x + mx - s.mx, s.y + my - s.my);
      },
      onPanResponderRelease: () => {
        start.current = null;
        if (now.current.k < 1.05) set(1, 0, 0);
      },
    }),
  ).current;
  const zoomed = at.k > 1;
  return (
    <View>
      <View
        {...pan.panHandlers}
        onLayout={(e) => {
          box.current = { w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height };
        }}
        style={[{ overflow: 'hidden' }, Platform.OS === 'web' && ({ touchAction: zoomed ? 'none' : 'pan-y' } as object)]}
      >
        <View style={{ transform: [{ translateX: at.x }, { translateY: at.y }, { scale: at.k }] }}>{children}</View>
      </View>
      <View style={styles.tools}>
        {zoomed && (
          <Pressable onPress={() => set(1, 0, 0)} accessibilityRole="button" style={styles.reset}>
            <Text style={[font.tiny, { color: colors.sidebarText }]}>Whole picture</Text>
          </Pressable>
        )}
        <Tool icon="zoom-out" label="Zoom out" off={!zoomed} onPress={() => set(at.k / 1.5, at.x / 1.5, at.y / 1.5)} />
        <Tool icon="zoom-in" label="Zoom in" off={at.k >= MAX} onPress={() => set(at.k * 1.5, at.x * 1.5, at.y * 1.5)} />
      </View>
    </View>
  );
}

function Tool({ icon, label, off, onPress }: { icon: 'zoom-in' | 'zoom-out'; label: string; off: boolean; onPress: () => void }) {
  return (
    <Pressable onPress={onPress} disabled={off} accessibilityRole="button" accessibilityLabel={label} style={[styles.tool, off && { opacity: 0.35 }]}>
      <Icon name={icon} size={17} color={colors.sidebarText} />
    </Pressable>
  );
}

const styles = StyleSheet.create({
  tools: { flexDirection: 'row', justifyContent: 'flex-end', alignItems: 'center', paddingHorizontal: space(3) },
  tool: { width: 40, height: 40, alignItems: 'center', justifyContent: 'center' },
  reset: { minHeight: 40, justifyContent: 'center', paddingHorizontal: space(2) },
});
