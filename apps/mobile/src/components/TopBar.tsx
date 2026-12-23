import Feather from '@expo/vector-icons/Feather';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { router, usePathname } from 'expo-router';
import { useRef, useState, type ReactNode } from 'react';
import { Modal, Platform, Pressable, ScrollView, StyleSheet, Text, useWindowDimensions, View, type HostInstance } from 'react-native';

import { useAccount } from '@/lib/account';
import { api, PLATFORM_LABEL, platformOf, type Player } from '@/lib/api';
import { hovered } from '@/lib/format';
import { goBack, isNested } from '@/lib/nav';
import { forgetMarks } from '@/components/BoardMarks';
import { forgetOffline } from '@/lib/offline';
import { usePlayer } from '@/lib/player';
import { colors, font, PHONE, radius, shadow, space, WIDE, sans } from '@/lib/theme';

import { BellIcon, News, useNews } from './Bell';
import { openSearch, SEARCH_KEY } from './Commands';

export const RANGES: { label: string; short: string; days: number | undefined }[] = [
  { label: 'All time', short: 'All time', days: undefined },
  { label: 'Last 12 months', short: '12 months', days: 365 },
  { label: 'Last 3 months', short: '3 months', days: 91 },
  { label: 'Last 30 days', short: '30 days', days: 30 },
];

export function rangeLabel(days: number | undefined) {
  return RANGES.find((r) => r.days === days)?.label ?? `Last ${days} days`;
}

/** The player switcher (left) and, on pages where it applies, the time range (right). */
export function TopBar({ range }: { range: boolean }) {
  const { username, days, setDays } = usePlayer();
  const { width } = useWindowDimensions();
  const phone = width < PHONE;
  const path = usePathname();
  const news = useNews(username);
  const player = useQuery({ queryKey: ['player', username], queryFn: () => api.player(username!), enabled: !!username, retry: false });
  const name = player.data?.display_name ?? username?.replace(/^(chesscom|pgn):/, '');
  const platform = username ? PLATFORM_LABEL[platformOf(username)] : '';
  return (
    <View style={[styles.bar, phone && styles.phoneBar]}>
      {width < WIDE && isNested(path) && (
        <Pressable onPress={() => goBack(path)} accessibilityRole="link" accessibilityLabel="Back" style={({ pressed }) => [styles.back, pressed && { opacity: 0.6 }]}>
          <Feather name="arrow-left" size={20} color={colors.ink} />
        </Pressable>
      )}
      <Dropdown
        align="left"
        panelWidth={320}
        label={username ? `Player: ${name}, ${platform}. Open the player menu` : 'Choose a player'}
        grow
        trigger={
          phone ? (
            <View style={styles.phonePlayer}>
              <View style={styles.avatar}>
                {name ? <Text style={styles.avatarText}>{name[0]?.toUpperCase()}</Text> : <Feather name="user-plus" size={16} color={colors.accent} />}
              </View>
              <View style={{ flexShrink: 1, minWidth: 0 }}>
                <Text style={styles.playerName} numberOfLines={1}>
                  {username ? name : 'Choose a player'}
                </Text>
                {!!platform && (
                  <Text style={styles.platform} numberOfLines={1}>
                    {platform}
                  </Text>
                )}
              </View>
              <Feather name="chevron-down" size={16} color={colors.muted} />
            </View>
          ) : (
            <View style={styles.pill}>
              <Feather name={username ? 'user' : 'user-plus'} size={16} color={colors.ink} />
              <Text style={[font.body, { fontWeight: '600', flexShrink: 1 }]} numberOfLines={1}>
                {username ? `${platform} · ${name}` : 'Choose a player'}
              </Text>
              <Feather name="chevron-down" size={16} color={colors.muted} />
            </View>
          )
        }
      >
        {(close) => <PlayerMenu player={player.data} close={close} />}
      </Dropdown>
      <Pressable
        onPress={openSearch}
        accessibilityRole="button"
        accessibilityLabel="Search"
        style={(st) => [width >= 1100 ? [styles.pill, styles.searchBox] : styles.round, hovered(st) && { borderColor: colors.lineStrong }]}
      >
        <Feather name="search" size={width >= 1100 ? 16 : 18} color={width >= 1100 ? colors.muted : colors.ink} />
        {width >= 1100 && (
          <>
            <Text style={[font.body, { color: colors.muted, flex: 1 }]}>Search</Text>
            {Platform.OS === 'web' && <Text style={font.tiny}>{SEARCH_KEY}</Text>}
          </>
        )}
      </Pressable>
      {!!username && (
        <Dropdown align="right" panelWidth={360} label={news.count ? `Notifications: ${news.count} new` : 'Notifications'} trigger={<BellIcon count={news.count} />}>
          {(close) => <News username={username} close={close} />}
        </Dropdown>
      )}
      {range && (
        <Dropdown
          align="right"
          panelWidth={300}
          label={`Time range: ${rangeLabel(days)}`}
          trigger={
            <View style={[styles.pill, phone && styles.phoneRange]}>
              {!phone && <Feather name="calendar" size={16} color={colors.ink} />}
              <Text style={[phone ? font.small : font.body, { fontWeight: '600', color: colors.ink }]}>
                {phone ? (RANGES.find((r) => r.days === days)?.short ?? rangeLabel(days)) : rangeLabel(days)}
              </Text>
              <Feather name="chevron-down" size={16} color={colors.muted} />
            </View>
          }
        >
          {(close) => (
            <View style={{ paddingVertical: space(1) }}>
              <Text style={[font.tiny, { paddingHorizontal: space(4), paddingVertical: space(2) }]}>
                Applies to results, openings and games. Strengths and weaknesses always use all games.
              </Text>
              {RANGES.map((r) => (
                <MenuItem
                  key={r.label}
                  icon={r.days === days ? 'check' : undefined}
                  label={r.label}
                  onPress={() => {
                    setDays(r.days);
                    close();
                  }}
                />
              ))}
            </View>
          )}
        </Dropdown>
      )}
    </View>
  );
}

async function signOut() {
  await fetch('/logout', { method: 'POST', redirect: 'manual' }).catch(() => {});
  window.location.assign('/login');
}

function PlayerMenu({ player, close }: { player: Player | undefined; close: () => void }) {
  const { setUsername } = usePlayer();
  const qc = useQueryClient();
  const [armed, setArmed] = useState(false);
  const { user, session } = useAccount();
  const others = useQuery({ queryKey: ['players'], queryFn: api.players, staleTime: 10_000 });
  const refresh = useMutation({
    mutationFn: () => api.startImport(player!.handle, {}),
    onSuccess: (p) => qc.setQueryData(['player', p.handle], p),
  });
  const analyze = useMutation({
    mutationFn: () => api.analyze(player!.handle),
    onSuccess: (p) => qc.setQueryData(['player', p.handle], p),
  });
  const del = useMutation({
    mutationFn: () => api.deletePlayer(player!.handle),
    onSuccess: () => {
      qc.clear();
      forgetMarks(player!.handle);
      void forgetOffline().catch(() => {});
      setUsername(null);
      close();
      router.navigate('/');
    },
  });
  return (
    <View style={{ paddingVertical: space(1) }}>
      {player && (
        <View style={{ paddingHorizontal: space(4), paddingVertical: space(3), gap: 2 }}>
          <Text style={[font.body, { fontWeight: '700' }]}>{player.display_name}</Text>
          <Text style={font.tiny}>
            {PLATFORM_LABEL[platformOf(player.handle)]} · {player.games_stored} games stored
            {player.games_without_evals ? ` · ${player.games_without_evals} without engine analysis` : ''}
          </Text>
          {player.import_status === 'running' && <Text style={[font.tiny, { color: colors.accent }]}>Importing… {player.import_done} new games</Text>}
          {player.analysis_status === 'running' && (
            <Text style={[font.tiny, { color: colors.accent }]}>
              Engine analysis: {player.analysis_done} of {player.analysis_total} games
            </Text>
          )}
        </View>
      )}
      {player && platformOf(player.handle) !== 'pgn' && (
        <MenuItem
          icon="refresh-cw"
          label={refresh.isPending ? 'Fetching…' : 'Fetch new games'}
          onPress={() => refresh.mutate()}
          disabled={refresh.isPending || player.import_status === 'running'}
        />
      )}
      {player && player.games_without_evals > 0 && player.engine_available && player.analysis_status !== 'running' && (
        <MenuItem icon="cpu" label={`Analyze ${player.games_without_evals} games with Stockfish`} onPress={() => analyze.mutate()} />
      )}
      {(others.data ?? [])
        .filter((p) => p.handle !== player?.handle)
        .slice(0, 8)
        .map((p) => (
          <MenuItem
            key={p.handle}
            icon="user"
            label={`${p.display_name} · ${PLATFORM_LABEL[platformOf(p.handle)]}`}
            onPress={() => {
              setUsername(p.handle);
              close();
            }}
          />
        ))}
      <MenuItem
        icon="user-plus"
        label="Analyze another player"
        onPress={() => {
          setUsername(null);
          close();
          router.navigate('/');
        }}
      />
      <MenuItem icon="shield" label="Privacy policy" onPress={() => (close(), router.push('/privacy'))} />
      {user && <MenuItem icon="settings" label={`Account (${user.username})`} onPress={() => (close(), router.push('/account'))} />}
      {session.sign_in && Platform.OS === 'web' && <MenuItem icon="log-out" label="Sign out" onPress={signOut} />}
      {player && (
        <MenuItem
          icon="trash-2"
          danger
          label={del.isPending ? 'Deleting…' : armed ? 'Tap again to delete permanently' : "Delete this player's data"}
          onPress={() => (armed ? del.mutate() : setArmed(true))}
        />
      )}
      {(refresh.error || analyze.error || del.error) && (
        <Text style={[font.tiny, { color: colors.bad, paddingHorizontal: space(4), paddingBottom: space(2) }]}>
          {String((refresh.error || analyze.error || del.error)?.message)}
        </Text>
      )}
    </View>
  );
}

export function MenuItem({
  icon,
  label,
  onPress,
  disabled,
  danger,
}: {
  icon?: React.ComponentProps<typeof Feather>['name'];
  label: string;
  onPress: () => void;
  disabled?: boolean;
  danger?: boolean;
}) {
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="menuitem"
      style={(st) => [
        styles.item,
        (hovered(st) || st.pressed) && { backgroundColor: colors.bg },
        disabled && { opacity: 0.5 },
      ]}
    >
      <View style={{ width: 18 }}>{icon && <Feather name={icon} size={16} color={danger ? colors.bad : colors.ink} />}</View>
      <Text style={[font.body, { flexShrink: 1 }, danger && { color: colors.bad }]}>{label}</Text>
    </Pressable>
  );
}

/** A trigger that opens a small floating panel under itself, kept inside the window. */
function Dropdown({
  trigger,
  children,
  align,
  panelWidth,
  label,
  grow,
}: {
  trigger: ReactNode;
  children: (close: () => void) => ReactNode;
  align: 'left' | 'right';
  panelWidth: number;
  label: string;
  /** Takes the free room in the bar (so a long name is shortened, not the rest of the bar). */
  grow?: boolean;
}) {
  const ref = useRef<HostInstance>(null);
  const win = useWindowDimensions();
  const [pos, setPos] = useState<{ x: number; y: number; w: number } | null>(null);
  const open = () => ref.current?.measureInWindow((x, y, w, h) => setPos({ x, y: y + h + 6, w }));
  const close = () => setPos(null);
  const width = Math.min(panelWidth, win.width - 16);
  const wanted = pos ? (align === 'left' ? pos.x : pos.x + pos.w - width) : 0;
  return (
    <>
      <Pressable
        ref={ref}
        onPress={open}
        accessibilityRole="button"
        accessibilityLabel={label}
        accessibilityState={{ expanded: !!pos }}
        aria-expanded={!!pos}
        style={({ pressed }) => [grow && { flexShrink: 1, minWidth: 0, marginRight: 'auto' }, pressed && { opacity: 0.7 }]}
      >
        {trigger}
      </Pressable>
      <Modal visible={!!pos} transparent animationType="fade" onRequestClose={close}>
        <Pressable style={StyleSheet.absoluteFill} onPress={close} accessibilityLabel="Close menu" />
        {pos && (
          <View style={[styles.panel, { top: pos.y, width, left: Math.max(8, Math.min(wanted, win.width - width - 8)), maxHeight: Math.max(200, win.height - pos.y - 16) }]}>
            <ScrollView>{children(close)}</ScrollView>
          </View>
        )}
      </Modal>
    </>
  );
}

const styles = StyleSheet.create({
  bar: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    gap: space(2),
    paddingBottom: space(3),
    borderBottomWidth: 1,
    borderBottomColor: colors.line,
  },
  pill: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space(2),
    paddingHorizontal: space(3.5),
    paddingVertical: space(2.5),
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.line,
    backgroundColor: colors.card,
    maxWidth: 360,
  },
  searchBox: { width: 210 },
  round: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center' },
  // Phones: no frame around the player and no rule under the bar, so the page itself comes first.
  phoneBar: { paddingBottom: 0, borderBottomWidth: 0, minHeight: 44 },
  phonePlayer: { flexDirection: 'row', alignItems: 'center', gap: space(2.5), minHeight: 44 },
  phoneRange: { paddingVertical: 0, paddingHorizontal: space(3), minHeight: 44, borderRadius: radius.pill, gap: space(1.5) },
  avatar: { width: 36, height: 36, borderRadius: 12, backgroundColor: colors.accentSoft, alignItems: 'center', justifyContent: 'center' },
  avatarText: { fontFamily: sans, fontSize: 15, fontWeight: '800', color: colors.accent },
  playerName: { fontFamily: sans, fontSize: 15, lineHeight: 19, fontWeight: '700', color: colors.ink },
  platform: { fontFamily: sans, fontSize: 12, lineHeight: 15, color: colors.muted },
  back: { width: 44, height: 44, marginLeft: -space(2.5), marginRight: -space(1), alignItems: 'center', justifyContent: 'center' },
  panel: {
    position: 'absolute',
    backgroundColor: colors.card,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.line,
    overflow: 'hidden',
    ...shadow,
  },
  item: { flexDirection: 'row', alignItems: 'center', gap: space(3), paddingHorizontal: space(4), paddingVertical: space(2.5), minHeight: 44 },
});
