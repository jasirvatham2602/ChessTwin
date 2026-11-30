import Feather from '@expo/vector-icons/Feather';
import type { BottomTabBarProps } from 'expo-router/tabs';
import { useQuery } from '@tanstack/react-query';
import { router } from 'expo-router';
import type { ComponentProps } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { api, PLATFORM_LABEL, platformOf } from '@/lib/api';
import { usePlayer } from '@/lib/player';
import { hovered } from '@/lib/format';
import { colors, font, radius, space } from '@/lib/theme';

type IconName = ComponentProps<typeof Feather>['name'];

/** The seven main sections. Other routes highlight the section they belong to. */
export const NAV: { route: string; label: string; short: string; icon: IconName; also?: string[] }[] = [
  { route: 'index', label: 'Home', short: 'Home', icon: 'home' },
  { route: 'profile', label: 'Profile', short: 'Profile', icon: 'user' },
  { route: 'openings', label: 'Lines & Tree', short: 'Lines', icon: 'git-branch', also: ['tree', 'repertoire'] },
  { route: 'games', label: 'Games', short: 'Games', icon: 'grid', also: ['game'] },
  { route: 'study', label: 'Study', short: 'Study', icon: 'book-open', also: ['drill'] },
  { route: 'prep', label: 'Opponent prep', short: 'Prep', icon: 'crosshair' },
  { route: 'twin', label: 'Chess twin', short: 'Twin', icon: 'cpu' },
  { route: 'coach', label: 'Coach', short: 'Coach', icon: 'message-circle' },
];

function activeSection(current: string) {
  return NAV.find((n) => n.route === current || n.also?.includes(current))?.route ?? 'index';
}

export function NavBar({ state, navigateToTab, wide }: BottomTabBarProps & { wide: boolean }) {
  const current = activeSection(state.routes[state.index].name);
  const go = (route: string) => {
    const r = state.routes.find((x) => x.name === route);
    if (r) navigateToTab(r.key);
  };
  return wide ? <Sidebar current={current} go={go} /> : <BottomBar current={current} go={go} />;
}

function Logo() {
  return (
    <View style={styles.logo}>
      <View style={styles.logoMark}>
        <Text style={{ fontSize: 22, color: colors.sidebar, marginTop: -2 }}>♞</Text>
      </View>
      <Text style={styles.logoText}>Repertoire Coach</Text>
    </View>
  );
}

function Sidebar({ current, go }: { current: string; go: (r: string) => void }) {
  const { username } = usePlayer();
  const player = useQuery({ queryKey: ['player', username], queryFn: () => api.player(username!), enabled: !!username, retry: false });
  const name = player.data?.display_name ?? username?.replace(/^(chesscom|pgn):/, '');
  return (
    <View style={styles.sidebar} accessibilityRole="navigation">
      <Logo />
      <View style={{ gap: space(1), marginTop: space(6) }}>
        {NAV.map((n) => {
          const active = n.route === current;
          return (
            <Pressable
              key={n.route}
              onPress={() => go(n.route)}
              accessibilityRole="link"
              accessibilityState={{ selected: active }}
              style={(st) => [styles.item, active ? styles.itemActive : hovered(st) && { backgroundColor: colors.sidebarHover }]}
            >
              <Feather name={n.icon} size={19} color={active ? colors.limeInk : colors.sidebarText} />
              <Text style={[styles.itemText, active && { color: colors.limeInk, fontWeight: '700' }]}>{n.label}</Text>
            </Pressable>
          );
        })}
      </View>
      <View style={{ flex: 1 }} />
      <Pressable onPress={() => router.push('/privacy')} accessibilityRole="link" style={styles.privacy}>
        <Feather name="shield" size={16} color={colors.sidebarMuted} />
        <Text style={{ color: colors.sidebarMuted, fontSize: 13.5 }}>No account needed · data stays private</Text>
      </Pressable>
      <View style={styles.account}>
        <View style={styles.avatar}>
          <Text style={{ color: colors.sidebarText, fontWeight: '700' }}>{(name ?? '?')[0]?.toUpperCase()}</Text>
        </View>
        <View style={{ flex: 1, minWidth: 0 }}>
          <Text style={{ color: colors.sidebarText, fontWeight: '600' }} numberOfLines={1}>
            {name ?? 'No player yet'}
          </Text>
          <Text style={{ color: colors.sidebarMuted, fontSize: 12 }} numberOfLines={1}>
            {username ? `${PLATFORM_LABEL[platformOf(username)]} · ${player.data?.games_stored ?? 0} games` : 'Enter a username on Home'}
          </Text>
        </View>
      </View>
    </View>
  );
}

function BottomBar({ current, go }: { current: string; go: (r: string) => void }) {
  const insets = useSafeAreaInsets();
  return (
    <View style={[styles.bottom, { paddingBottom: Math.max(insets.bottom, space(1.5)) }]} accessibilityRole="tablist">
      {NAV.map((n) => {
        const active = n.route === current;
        return (
          <Pressable
            key={n.route}
            onPress={() => go(n.route)}
            accessibilityRole="tab"
            accessibilityLabel={n.label}
            accessibilityState={{ selected: active }}
            style={styles.tab}
          >
            <View style={[styles.tabIcon, active && { backgroundColor: colors.lime }]}>
              <Feather name={n.icon} size={18} color={active ? colors.limeInk : colors.muted} />
            </View>
            <Text style={[font.tiny, { fontSize: 10, color: active ? colors.ink : colors.muted, fontWeight: active ? '700' : '500' }]}>{n.short}</Text>
          </Pressable>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  sidebar: { width: 248, backgroundColor: colors.sidebar, paddingHorizontal: space(3), paddingTop: space(5), paddingBottom: space(4) },
  logo: { flexDirection: 'row', alignItems: 'center', gap: space(2.5), paddingHorizontal: space(2) },
  logoMark: { width: 34, height: 34, borderRadius: 10, backgroundColor: colors.lime, alignItems: 'center', justifyContent: 'center' },
  logoText: { color: '#fff', fontSize: 18, fontWeight: '800', letterSpacing: -0.3 },
  item: { flexDirection: 'row', alignItems: 'center', gap: space(3), paddingHorizontal: space(3.5), paddingVertical: space(3), borderRadius: radius.md },
  itemActive: { backgroundColor: colors.lime },
  itemText: { color: colors.sidebarText, fontSize: 15.5, fontWeight: '500' },
  privacy: { flexDirection: 'row', alignItems: 'center', gap: space(2), paddingHorizontal: space(3), paddingVertical: space(3) },
  account: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space(3),
    paddingHorizontal: space(3),
    paddingTop: space(4),
    borderTopWidth: 1,
    borderTopColor: 'rgba(255,255,255,0.08)',
  },
  avatar: { width: 36, height: 36, borderRadius: 10, backgroundColor: colors.sidebarHover, alignItems: 'center', justifyContent: 'center' },
  bottom: { flexDirection: 'row', backgroundColor: colors.card, borderTopWidth: 1, borderTopColor: colors.line, paddingTop: space(1.5) },
  tab: { flex: 1, alignItems: 'center', gap: 2 },
  tabIcon: { width: 40, height: 28, borderRadius: 14, alignItems: 'center', justifyContent: 'center' },
});
