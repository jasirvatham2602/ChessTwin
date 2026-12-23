import Feather from '@expo/vector-icons/Feather';
import type { BottomTabBarProps } from 'expo-router/tabs';
import { useQuery } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useEffect, useState, type ComponentProps } from 'react';
import { AccessibilityInfo, Animated, Keyboard, Platform, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import Svg, { Circle, Path, Rect } from 'react-native-svg';

import { useAccount } from '@/lib/account';
import { api, PLATFORM_LABEL, platformOf } from '@/lib/api';
import { hovered } from '@/lib/format';
import { usePlayer } from '@/lib/player';
import { loadItem, saveItem } from '@/lib/storage';
import { colors, radius, space, sans } from '@/lib/theme';

import { Logo, Wordmark } from './Logo';

type IconName = ComponentProps<typeof Feather>['name'];

interface NavItem {
  route: string;
  label: string;
  icon: IconName;
  /** Pages that belong to this item: opening one of them highlights it. */
  also?: string[];
}

export const TABS: NavItem[] = [
  { route: 'index', label: 'Home', icon: 'home' },
  { route: 'twin', label: 'My Twin', icon: 'user', also: ['profile', 'compare', 'report'] },
  { route: 'play', label: 'Play', icon: 'play', also: ['live', 'replay', 'arena', 'challenge', 'friends', 'guess'] },
  { route: 'games', label: 'Analyze', icon: 'bar-chart-2', also: ['game', 'tree', 'openings', 'opening', 'prep', 'debrief', 'folders', 'students'] },
  { route: 'study', label: 'Train', icon: 'target', also: ['drill', 'practice', 'endgames', 'predict', 'mistakes', 'repertoire'] },
  { route: 'coach', label: 'Coach', icon: 'message-circle' },
];
export const NAV_GROUPS: { title: string | null; items: NavItem[] }[] = [{title:null,items:TABS}];

const owner = (items: NavItem[], current: string) => items.find((n) => n.route === current || n.also?.includes(current))?.route;

export function NavBar({ state, navigateToTab, wide }: BottomTabBarProps & { wide: boolean }) {
  const current = state.routes[state.index].name;
  if (current === 'live' || (current === 'report' && !wide)) return null; // a game in progress has the whole screen, and so does the monthly story
  const go = (route: string) => {
    const r = state.routes.find((x) => x.name === route);
    if (r) navigateToTab(r.key);
  };
  return wide ? <Sidebar current={current} go={go} /> : <BottomBar current={current} go={go} />;
}

/* ------------------------------------------------------------------ desktop */

const SLIM = 'repertoire-coach:slim-sidebar';

function Sidebar({ current, go }: { current: string; go: (r: string) => void }) {
  const { username } = usePlayer();
  const { user } = useAccount();
  const [slim, setSlim] = useState(() => loadItem(SLIM) === '1');
  const toggle = () => {
    saveItem(SLIM, slim ? null : '1');
    setSlim(!slim);
  };
  const player = useQuery({ queryKey: ['player', username], queryFn: () => api.player(username!), enabled: !!username, retry: false });
  const name = player.data?.display_name ?? username?.replace(/^(chesscom|pgn):/, '');
  const active = owner(NAV_GROUPS.flatMap((g) => g.items), current);
  return (
    <View style={[styles.sidebar, slim && styles.slim]} role="navigation">
      <View style={styles.logo}>
        <Logo size={34} />
        {!slim && <Wordmark size={21} color="#E8D5A4" />}
      </View>
      <ScrollView style={{ flex: 1, marginTop: space(4) }} contentContainerStyle={{ paddingBottom: space(4) }} showsVerticalScrollIndicator={false}>
        {NAV_GROUPS.map((g, i) => (
          <View key={g.title ?? i} style={{ gap: 2 }}>
            {g.title && !slim && <Text style={styles.group}>{g.title}</Text>}
            {g.items.map((n) => {
              const on = n.route === active;
              return (
                <Pressable
                  key={n.route}
                  onPress={() => go(n.route)}
                  accessibilityRole="link"
                  accessibilityState={{ selected: on }}
                  aria-selected={on}
                  accessibilityLabel={n.label}
                  {...(slim ? { title: n.label } : {})}
                  style={(st) => [styles.item, slim && styles.itemSlim, on ? styles.itemActive : hovered(st) && { backgroundColor: colors.sidebarHover }]}
                >
                  <Feather name={n.icon} size={18} color={on ? colors.limeInk : colors.sidebarText} />
                  {!slim && <Text style={[styles.itemText, on && { color: colors.limeInk, fontWeight: '700' }]}>{n.label}</Text>}
                </Pressable>
              );
            })}
          </View>
        ))}
      </ScrollView>
      <View style={styles.sidebarFoot}>
        <FootLink slim={slim} icon={slim ? 'chevrons-right' : 'chevrons-left'} label={slim ? 'Show the sidebar' : 'Hide the sidebar'} onPress={toggle} />
        {user && <FootLink slim={slim} icon="settings" label={`Account (${user.username})`} onPress={() => router.push('/account')} />}
        <FootLink slim={slim} icon="sliders" label="Settings" onPress={() => router.navigate('/more')} />
        <FootLink slim={slim} icon="shield" label="Your data" onPress={() => router.push('/privacy')} />
        <View style={[styles.account, slim && { paddingHorizontal: 0, justifyContent: 'center' }]}>
          <View style={styles.avatar}>
            <Text style={{ color: colors.ink, fontWeight: '700' }}>{(name ?? '?')[0]?.toUpperCase()}</Text>
          </View>
          {!slim && <View style={{ flex: 1, minWidth: 0 }}>
            <Text style={{ color: colors.sidebarText, fontWeight: '600' }} numberOfLines={1}>
              {name ?? 'No player yet'}
            </Text>
            <Text style={{ color: colors.sidebarMuted, fontFamily: sans, fontSize: 12 }} numberOfLines={1}>
              {username ? `${PLATFORM_LABEL[platformOf(username)]} · ${player.data?.games_stored ?? 0} games` : 'Enter a username on Home'}
            </Text>
          </View>}
        </View>
      </View>
    </View>
  );
}

function FootLink({ icon, label, onPress, slim }: { icon: IconName; label: string; slim: boolean; onPress: () => void }) {
  return (
    <Pressable onPress={onPress} accessibilityRole="link" accessibilityLabel={label} {...(slim ? { title: label } : {})} style={(st) => [styles.footLink, slim && styles.itemSlim, hovered(st) && { backgroundColor: colors.sidebarHover }]}>
      <Feather name={icon} size={16} color={colors.sidebarMuted} />
      {!slim && (
        <Text style={{ color: colors.sidebarMuted, fontFamily: sans, fontSize: 13.5, flex: 1 }} numberOfLines={1}>
          {label}
        </Text>
      )}
    </Pressable>
  );
}

/* ------------------------------------------------------------------ phone */

function BottomBar({ current, go }: { current: string; go: (r: string) => void }) {
  const insets = useSafeAreaInsets();
  const keyboard = useAndroidKeyboard();
  const reduced = useReducedMotion();
  const active = owner(TABS, current);
  if (keyboard) return null;
  return (
    // The home indicator needs a little less room than the full inset.
    <View style={[styles.bottom, { paddingBottom: Math.max(insets.bottom - space(1.5), space(2)) }]} accessibilityRole="tablist">
      {TABS.map((n) => {
        const on = n.route === active;
        const play = n.route === 'play';
        return (
          <Pressable
            key={n.route}
            onPress={() => go(n.route)}
            accessibilityRole="tab"
            accessibilityLabel={n.label}
            accessibilityState={{ selected: on }}
            aria-selected={on}
            style={({ pressed }) => [styles.tab, pressed && { opacity: 0.7 }]}
          >
            {play ? (
              <View style={[styles.playTile, on && { backgroundColor: colors.lime }]}>
                <Pawn color={on ? colors.limeInk : colors.onAccentSoft} />
              </View>
            ) : (
              <TabIcon icon={n.icon} on={on} reduced={reduced} />
            )}
            <Text style={[styles.tabText, on && styles.tabTextOn]} numberOfLines={1} adjustsFontSizeToFit maxFontSizeMultiplier={1.2}>
              {n.label}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}

/** The icon on a lime pill that grows out from the middle when its tab is chosen. */
function TabIcon({ icon, on, reduced }: { icon: IconName; on: boolean; reduced: boolean }) {
  const [t] = useState(() => new Animated.Value(on ? 1 : 0));
  useEffect(() => {
    const a = Animated.timing(t, { toValue: on ? 1 : 0, duration: reduced ? 0 : 160, useNativeDriver: Platform.OS !== 'web' });
    a.start();
    return () => a.stop();
  }, [on, reduced, t]);
  return (
    <View style={styles.tabIcon}>
      <Animated.View
        style={[styles.tabPill, { opacity: t, transform: [{ scaleX: t.interpolate({ inputRange: [0, 1], outputRange: [0.6, 1] }) }] }]}
      />
      <Feather name={icon} size={20} color={on ? colors.limeInk : colors.muted} />
    </View>
  );
}

function Pawn({ color }: { color: string }) {
  return (
    <Svg width={28} height={28} viewBox="0 0 24 24">
      <Circle cx={12} cy={6.4} r={3.5} fill={color} />
      <Rect x={8.1} y={10.1} width={7.8} height={1.9} rx={0.95} fill={color} />
      <Path d="M10.5 11.5h3c.2 3.1 1.4 4.8 3.1 6.2H7.4c1.7-1.4 2.9-3.1 3.1-6.2z" fill={color} />
      <Rect x={5.8} y={18.2} width={12.4} height={2.8} rx={1.2} fill={color} />
    </Svg>
  );
}

/** Android lifts the bar above the keyboard, where it only takes room from the page (iOS and the web cover it). */
function useAndroidKeyboard() {
  const [shown, setShown] = useState(false);
  useEffect(() => {
    if (Platform.OS !== 'android') return;
    const subs = [Keyboard.addListener('keyboardDidShow', () => setShown(true)), Keyboard.addListener('keyboardDidHide', () => setShown(false))];
    return () => subs.forEach((s) => s.remove());
  }, []);
  return shown;
}

function useReducedMotion() {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    let live = true;
    AccessibilityInfo.isReduceMotionEnabled()
      .then((r) => live && setReduced(r))
      .catch(() => {});
    const sub = AccessibilityInfo.addEventListener('reduceMotionChanged', setReduced);
    return () => {
      live = false;
      sub?.remove?.();
    };
  }, []);
  return reduced;
}

const styles = StyleSheet.create({
  sidebar: { width: 198, backgroundColor: colors.sidebar, paddingHorizontal: space(3), paddingTop: space(5), paddingBottom: space(4) },
  slim: { width: 66, paddingHorizontal: space(2) },
  itemSlim: { justifyContent: 'center', paddingHorizontal: 0 },
  logo: { flexDirection: 'row', alignItems: 'center', gap: space(2.5), paddingHorizontal: space(2) },
  group: {
    color: colors.muted,
    fontFamily: sans, fontSize: 12.5,
    fontWeight: '600',
    paddingHorizontal: space(3.5),
    paddingTop: space(4),
    paddingBottom: space(1.5),
  },
  item: { flexDirection: 'row', alignItems: 'center', gap: space(3), paddingHorizontal: space(3.5), minHeight: 42, borderRadius: radius.md },
  itemActive: { backgroundColor: colors.lime },
  itemText: { color: colors.sidebarText, fontFamily: sans, fontSize: 15, fontWeight: '500' },
  sidebarFoot: { borderTopWidth: 1, borderTopColor: 'rgba(255,255,255,0.08)', paddingTop: space(2) },
  footLink: { flexDirection: 'row', alignItems: 'center', gap: space(2.5), paddingHorizontal: space(3), minHeight: 38, borderRadius: radius.md },
  account: { flexDirection: 'row', alignItems: 'center', gap: space(3), paddingHorizontal: space(3), paddingTop: space(3) },
  avatar: { width: 36, height: 36, borderRadius: 10, backgroundColor: colors.accentSoft, alignItems: 'center', justifyContent: 'center' },

  bottom: {
    flexDirection: 'row',
    backgroundColor: colors.card,
    borderTopWidth: 1,
    borderTopColor: colors.line,
    paddingTop: space(2),
    paddingHorizontal: space(2),
  },
  tab: { flex: 1, alignItems: 'center', gap: 3, minHeight: 48 },
  tabIcon: { width: '95%', maxWidth: 52, height: 28, alignItems: 'center', justifyContent: 'center' },
  tabPill: { position: 'absolute', top: 0, bottom: 0, left: 0, right: 0, borderRadius: 14, backgroundColor: colors.lime },
  tabText: { fontFamily: sans, fontSize: 11, lineHeight: 15, fontWeight: '600', color: colors.muted },
  tabTextOn: { color: colors.ink, fontWeight: '700' },
  // 56 px with its white ring; rises out of the bar so that its label lines up with the others.
  playTile: {
    width: 46,
    height: 56,
    marginTop: -28,
    borderRadius: 20,
    borderWidth: 4,
    borderColor: colors.card,
    backgroundColor: colors.accent,
    alignItems: 'center',
    justifyContent: 'center',
  },
});
