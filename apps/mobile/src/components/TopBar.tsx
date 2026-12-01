import Feather from '@expo/vector-icons/Feather';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useRef, useState, type ReactNode } from 'react';
import { Modal, Platform, Pressable, StyleSheet, Text, View, type HostInstance } from 'react-native';

import { useAccount } from '@/lib/account';
import { api, PLATFORM_LABEL, platformOf, type Player } from '@/lib/api';
import { hovered } from '@/lib/format';
import { usePlayer } from '@/lib/player';
import { colors, font, radius, shadow, space } from '@/lib/theme';

export const RANGES: { label: string; days: number | undefined }[] = [
  { label: 'All time', days: undefined },
  { label: 'Last 12 months', days: 365 },
  { label: 'Last 3 months', days: 91 },
  { label: 'Last 30 days', days: 30 },
];

export function rangeLabel(days: number | undefined) {
  return RANGES.find((r) => r.days === days)?.label ?? `Last ${days} days`;
}

/** The player switcher (left) and, on pages where it applies, the time range (right). */
export function TopBar({ range }: { range: boolean }) {
  const { username, days, setDays } = usePlayer();
  const player = useQuery({ queryKey: ['player', username], queryFn: () => api.player(username!), enabled: !!username, retry: false });
  const name = player.data?.display_name ?? username?.replace(/^(chesscom|pgn):/, '');
  return (
    <View style={styles.bar}>
      <Dropdown
        align="left"
        trigger={
          <View style={styles.pill}>
            <Feather name={username ? 'user' : 'user-plus'} size={16} color={colors.ink} />
            <Text style={[font.body, { fontWeight: '600' }]} numberOfLines={1}>
              {username ? `${PLATFORM_LABEL[platformOf(username)]} · ${name}` : 'Choose a player'}
            </Text>
            <Feather name="chevron-down" size={16} color={colors.muted} />
          </View>
        }
      >
        {(close) => <PlayerMenu player={player.data} close={close} />}
      </Dropdown>
      {range && (
        <Dropdown
          align="right"
          trigger={
            <View style={styles.pill}>
              <Feather name="calendar" size={16} color={colors.ink} />
              <Text style={[font.body, { fontWeight: '600' }]}>{rangeLabel(days)}</Text>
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
      setUsername(null);
      close();
      router.navigate('/');
    },
  });
  return (
    <View style={{ paddingVertical: space(1), width: 320 }}>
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
      <Text style={[font.body, danger && { color: colors.bad }]}>{label}</Text>
    </Pressable>
  );
}

/** A trigger that opens a small floating panel under itself. */
function Dropdown({ trigger, children, align }: { trigger: ReactNode; children: (close: () => void) => ReactNode; align: 'left' | 'right' }) {
  const ref = useRef<HostInstance>(null);
  const [pos, setPos] = useState<{ x: number; y: number; w: number } | null>(null);
  const open = () => ref.current?.measureInWindow((x, y, w, h) => setPos({ x, y: y + h + 6, w }));
  const close = () => setPos(null);
  return (
    <>
      <Pressable ref={ref} onPress={open} accessibilityRole="button" accessibilityState={{ expanded: !!pos }}>
        {trigger}
      </Pressable>
      <Modal visible={!!pos} transparent animationType="fade" onRequestClose={close}>
        <Pressable style={StyleSheet.absoluteFill} onPress={close} accessibilityLabel="Close menu" />
        {pos && (
          <View
            style={[
              styles.panel,
              { top: pos.y },
              align === 'left' ? { left: Math.max(8, pos.x) } : { left: Math.max(8, pos.x + pos.w - 300), width: 300 },
            ]}
          >
            {children(close)}
          </View>
        )}
      </Modal>
    </>
  );
}

const styles = StyleSheet.create({
  bar: {
    flexDirection: 'row',
    flexWrap: 'wrap',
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
  panel: {
    position: 'absolute',
    backgroundColor: colors.card,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.line,
    maxWidth: '94%',
    ...shadow,
  },
  item: { flexDirection: 'row', alignItems: 'center', gap: space(3), paddingHorizontal: space(4), paddingVertical: space(2.5) },
});
