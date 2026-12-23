import Feather from '@expo/vector-icons/Feather';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { router, usePathname, type Href } from 'expo-router';
import { useEffect, useMemo, useState, useSyncExternalStore, type ComponentProps } from 'react';
import { Modal, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, useWindowDimensions, View } from 'react-native';

import { api, PLATFORM_LABEL, platformOf } from '@/lib/api';
import { extras } from '@/lib/api-extras';
import { usePlayer } from '@/lib/player';
import { colors, font, radius, sans, shadow, space } from '@/lib/theme';

type IconName = ComponentProps<typeof Feather>['name'];
type Shown = 'search' | 'keys' | null;

let shown: Shown = null;
const listeners = new Set<() => void>();
const subscribe = (f: () => void) => {
  listeners.add(f);
  return () => void listeners.delete(f);
};
const show = (s: Shown) => {
  shown = s;
  listeners.forEach((f) => f());
};
export const openSearch = () => show('search');
export const openKeys = () => show('keys');

const mac = Platform.OS === 'web' && typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform);
export const SEARCH_KEY = mac ? '⌘K' : 'Ctrl K';

/** Pages, with the letter that opens them after G. */
const PAGES: { to: Href; label: string; icon: IconName; words: string; key?: string }[] = [
  { to: '/', label: 'Home', icon: 'home', words: 'today start week', key: 'H' },
  { to: '/twin', label: 'My Twin', icon: 'user', words: 'chess twin train network', key: 'T' },
  { to: '/play', label: 'Play', icon: 'play', words: 'match game clock custom studio', key: 'P' },
  { to: '/games', label: 'Games', icon: 'list', words: 'analyze review history', key: 'A' },
  { to: '/study', label: 'Train', icon: 'target', words: 'study plan practice drills', key: 'R' },
  { to: '/coach', label: 'Coach', icon: 'message-circle', words: 'chat ask question', key: 'C' },
  { to: '/openings', label: 'Openings', icon: 'book-open', words: 'laboratory repertoire', key: 'O' },
  { to: '/arena', label: 'Twin arena', icon: 'award', words: 'tournament bracket knockout round robin pairings', key: 'B' },
  { to: '/challenge', label: 'Challenge a friend', icon: 'share-2', words: 'qr code link share twin guest play', key: 'Q' },
  { to: '/friends', label: 'Friends', icon: 'users', words: 'add request score', key: 'F' },
  { to: '/guess', label: 'Guess the human', icon: 'help-circle', words: 'fooled twin real clip', key: 'G' },
  { to: '/report', label: 'Twin Report', icon: 'calendar', words: 'month monthly recap story' },
  { to: '/debrief', label: 'Debriefs', icon: 'bell', words: 'after game', key: 'D' },
  { to: '/mistakes', label: 'Mistake library', icon: 'alert-triangle', words: 'blunders errors learned', key: 'M' },
  { to: '/endgames', label: 'Endgames', icon: 'flag', words: 'tablebase practice', key: 'E' },
  { to: '/profile', label: 'Strengths and weaknesses', icon: 'bar-chart-2', words: 'profile insights', key: 'S' },
  { to: '/repertoire', label: 'Repertoire check', icon: 'check-square', words: 'lines holes' },
  { to: '/tree', label: 'Opening tree', icon: 'git-branch', words: 'explorer moves' },
  { to: '/predict', label: 'Predict your move', icon: 'eye', words: 'guess' },
  { to: '/compare', label: 'Who you play like', icon: 'users', words: 'style similar compare' },
  { to: '/prep', label: 'Opponent prep', icon: 'crosshair', words: 'scout' },
  { to: '/folders', label: 'Tournament folders', icon: 'folder', words: 'event notes' },
  { to: '/students', label: 'Coach’s workspace', icon: 'clipboard', words: 'students homework' },
  { to: '/more', label: 'Settings', icon: 'sliders', words: 'theme dark board appearance' },
  { to: '/privacy', label: 'Privacy', icon: 'shield', words: 'data' },
];

interface Item {
  key: string;
  icon: IconName;
  label: string;
  note: string;
  run: () => void;
}

const typing = (t: EventTarget | null) => t instanceof HTMLElement && (t.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName));

/** The search window and the keyboard shortcuts. Mounted once, next to the pages. */
export function Commands() {
  const open = useSyncExternalStore(subscribe, () => shown, () => null);
  const path = usePathname();
  useEffect(() => {
    if (Platform.OS !== 'web') return;
    let wait = 0; // when G was pressed
    const onKey = (e: KeyboardEvent) => {
      if (path === '/live') return; // nothing takes you away from a running clock
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        show(shown === 'search' ? null : 'search');
        return;
      }
      if (shown || e.metaKey || e.ctrlKey || e.altKey || typing(e.target)) return;
      const k = e.key.toUpperCase();
      if (Date.now() - wait < 1200) {
        wait = 0;
        const page = PAGES.find((p) => p.key === k);
        if (page) {
          e.preventDefault();
          e.stopImmediatePropagation();
          router.navigate(page.to);
          return;
        }
      }
      if (k === 'G') wait = Date.now();
      else if (e.key === '/' || e.key === '?') {
        e.preventDefault();
        show(e.key === '/' ? 'search' : 'keys');
      }
    };
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  }, [path]);
  return (
    <Modal visible={!!open} transparent animationType="none" onRequestClose={() => show(null)}>
      <Pressable style={[StyleSheet.absoluteFill, styles.shade]} onPress={() => show(null)} accessibilityLabel="Close" />
      {open === 'search' && <Search />}
      {open === 'keys' && <Keys />}
    </Modal>
  );
}

const close = () => show(null);

function Search() {
  const { username, setUsername } = usePlayer();
  const { height } = useWindowDimensions();
  const qc = useQueryClient();
  const [text, setText] = useState('');
  const [at, setAt] = useState(0);
  const players = useQuery({ queryKey: ['players'], queryFn: api.players, staleTime: 10_000 });
  const openings = useQuery({ queryKey: ['opening-library', username], queryFn: () => extras.openings(username!), enabled: !!username, retry: false });
  const words = text.toLowerCase().split(/\s+/).filter(Boolean);
  const items = useMemo(() => {
    const has = (s: string) => words.every((w) => s.toLowerCase().includes(w));
    const go = (to: Href) => () => router.navigate(to);
    const out: Item[] = PAGES.filter((p) => has(`${p.label} ${p.words}`)).map((p) => ({ key: p.label, icon: p.icon, label: p.label, note: 'Page', run: go(p.to) }));
    if (!words.length) return out.slice(0, 8);
    const query = text.trim();
    for (const o of openings.data?.openings ?? [])
      if (has(o.name)) out.push({ key: `o${o.name}`, icon: 'book-open', label: o.name, note: 'Opening', run: go({ pathname: '/opening', params: { name: o.name } }) });
    for (const p of players.data ?? [])
      if (p.handle !== username && has(p.display_name))
        out.push({ key: p.handle, icon: 'user', label: p.display_name, note: `Switch player · ${PLATFORM_LABEL[platformOf(p.handle)]}`, run: () => setUsername(p.handle) });
    if (username && platformOf(username) !== 'pgn' && has('fetch new games import refresh'))
      out.push({ key: 'fetch', icon: 'refresh-cw', label: 'Fetch new games', note: 'Action', run: () => void api.startImport(username, {}).then((p) => qc.setQueryData(['player', p.handle], p)).catch(() => {}) });
    const rest = out.slice(0, 9);
    if (username) {
      rest.push({ key: 'games', icon: 'search', label: `Search my games: ${query}`, note: 'Games', run: go({ pathname: '/games', params: { q: query } }) });
      rest.push({ key: 'coach', icon: 'message-circle', label: `Ask the coach: ${query}`, note: 'Coach', run: go({ pathname: '/coach', params: { q: query } }) });
    }
    return rest;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text, players.data, openings.data, username]);
  const on = Math.min(at, items.length - 1);
  const run = (x: Item | undefined) => {
    if (!x) return;
    close();
    x.run();
  };
  return (
    <View style={[styles.window, { maxHeight: height * 0.7 }]} role="dialog" aria-label="Search">
      <View style={styles.box}>
        <Feather name="search" size={18} color={colors.muted} />
        <TextInput
          autoFocus
          value={text}
          onChangeText={(t) => {
            setText(t);
            setAt(0);
          }}
          onKeyPress={(e) => {
            const k = e.nativeEvent.key;
            if (k !== 'ArrowDown' && k !== 'ArrowUp' && k !== 'Escape') return;
            e.preventDefault?.();
            if (k === 'Escape') close();
            else setAt((on + (k === 'ArrowDown' ? 1 : items.length - 1)) % Math.max(1, items.length));
          }}
          onSubmitEditing={() => run(items[on])}
          placeholder="Pages, openings, players, or your games"
          placeholderTextColor={colors.faint}
          accessibilityLabel="Search pages, openings, players and games"
          maxLength={200}
          style={styles.input}
        />
        <Pressable onPress={close} accessibilityRole="button" accessibilityLabel="Close search" hitSlop={10}>
          <Feather name="x" size={18} color={colors.muted} />
        </Pressable>
      </View>
      <ScrollView keyboardShouldPersistTaps="handled">
        {items.map((x, i) => (
          <Pressable key={x.key} onPress={() => run(x)} onHoverIn={() => setAt(i)} accessibilityRole="link" aria-selected={i === on} style={[styles.row, i === on && { backgroundColor: colors.accentSoft }]}>
            <Feather name={x.icon} size={17} color={colors.ink} />
            <Text style={[font.body, { flex: 1, color: colors.ink }]} numberOfLines={1}>
              {x.label}
            </Text>
            <Text style={font.tiny}>{x.note}</Text>
          </Pressable>
        ))}
      </ScrollView>
      {Platform.OS === 'web' && (
        <Pressable onPress={openKeys} accessibilityRole="button" style={styles.foot}>
          <Text style={font.tiny}>Keyboard shortcuts</Text>
        </Pressable>
      )}
    </View>
  );
}

function Keys() {
  const { height } = useWindowDimensions();
  const rows: [string, string][] = [
    [`${SEARCH_KEY} or /`, 'Search'],
    ['?', 'This list'],
    ['← →', 'Step through a game'],
    ['Right-drag', 'Draw an arrow on a board'],
    ['Right-click', 'Draw a ring'],
    ['A + drag', 'Arrow, on a trackpad'],
    ['H + click', 'Highlight a square'],
    ['1 2 3', 'Draw an idea, a danger, a key square'],
    ['Esc', 'Clear the drawing'],
    ...PAGES.filter((p) => p.key).map((p): [string, string] => [`G then ${p.key}`, p.label]),
  ];
  return (
    <View style={[styles.window, { maxHeight: height * 0.75 }]} role="dialog" aria-label="Keyboard shortcuts">
      <View style={styles.box}>
        <Text style={[font.h2, { flex: 1 }]}>Keyboard shortcuts</Text>
        <Pressable onPress={close} accessibilityRole="button" accessibilityLabel="Close" hitSlop={10}>
          <Feather name="x" size={18} color={colors.muted} />
        </Pressable>
      </View>
      <ScrollView contentContainerStyle={{ paddingVertical: space(2) }}>
        {rows.map(([k, label]) => (
          <View key={k} style={[styles.row, { minHeight: 34, paddingVertical: 4 }]}>
            <Text style={[font.body, { flex: 1, color: colors.ink }]}>{label}</Text>
            <Text style={styles.key}>{k}</Text>
          </View>
        ))}
      </ScrollView>
    </View>
  );
}

const styles = StyleSheet.create({
  shade: { backgroundColor: 'rgba(6,20,14,0.45)' },
  window: { position: 'absolute', top: '11%', alignSelf: 'center', width: '92%', maxWidth: 580, backgroundColor: colors.card, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.line, overflow: 'hidden', ...shadow },
  box: { flexDirection: 'row', alignItems: 'center', gap: space(3), paddingHorizontal: space(4), minHeight: 54, borderBottomWidth: 1, borderBottomColor: colors.line },
  input: { flex: 1, fontFamily: sans, fontSize: 16, color: colors.ink, minHeight: 44, ...(Platform.OS === 'web' ? ({ outlineStyle: 'none' } as object) : {}) },
  row: { flexDirection: 'row', alignItems: 'center', gap: space(3), paddingHorizontal: space(4), minHeight: 44 },
  foot: { paddingHorizontal: space(4), paddingVertical: space(3), borderTopWidth: 1, borderTopColor: colors.line },
  key: { fontFamily: sans, fontSize: 12.5, fontWeight: '600', color: colors.ink, backgroundColor: colors.bg, borderWidth: 1, borderColor: colors.line, borderRadius: 6, paddingHorizontal: 8, paddingVertical: 2 },
});
