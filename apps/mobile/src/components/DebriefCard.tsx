import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { Platform, Text, View } from 'react-native';

import { extras, type DebriefItem } from '@/lib/api-extras';
import { usePlayer } from '@/lib/player';
import { pushOnFor } from '@/lib/push';
import { loadItem, saveItem } from '@/lib/storage';
import { colors, font, space } from '@/lib/theme';

import { PanelButton } from './ChessPrint';
import { Button, Card } from './ui';

const LAST = 'chesstwin:debrief-told:';
const MINUTE = 60_000;

export const useDebriefs = (username: string | null | undefined) =>
  useQuery({
    queryKey: ['debriefs', username],
    queryFn: () => extras.debriefs(username!),
    enabled: !!username,
    retry: false,
    refetchInterval: (q) => (q.state.data?.watching ? MINUTE : false),
    refetchIntervalInBackground: true,
  });

const canNotify = () => Platform.OS === 'web' && typeof Notification !== 'undefined';

export const openDebrief = (d: { game_id: number }) => router.navigate({ pathname: '/debrief', params: { id: String(d.game_id) } });

/** Shows a browser notification for a new debrief, unless the computer itself already does. Draws nothing. */
export function DebriefWatcher() {
  const { username } = usePlayer();
  const d = useDebriefs(username).data;
  const newest = d?.items[0];
  useEffect(() => {
    if (!username || !newest || newest.seen || !d.watching || d.desktop || pushOnFor() === username) return; // that one arrives as a push
    const key = LAST + username;
    if (Number(loadItem(key) ?? 0) === newest.game_id) return;
    saveItem(key, String(newest.game_id));
    if (!canNotify() || Notification.permission !== 'granted') return;
    const n = new Notification(newest.title, { body: newest.text, tag: 'chesstwin-debrief', icon: '/icon-192.png' });
    n.onclick = () => {
      window.focus();
      openDebrief(newest);
      n.close();
    };
  }, [username, newest, d?.watching, d?.desktop]);
  return null;
}

const ago = (iso: string) => {
  const h = (Date.now() - Date.parse(`${iso}Z`)) / 3_600_000;
  return h < 1 ? 'just now' : h < 24 ? `${Math.round(h)} h ago` : h < 48 ? 'yesterday' : `${Math.round(h / 24)} days ago`;
};

export const gameLine = (d: DebriefItem) =>
  `${d.result === 'win' ? 'Win' : d.result === 'loss' ? 'Loss' : 'Draw'} with ${d.color} vs ${d.opponent}${d.opp_rating ? ` (${d.opp_rating})` : ''} · ${d.speed} · ${ago(d.played_at)}`;

/** On Home: the newest game that hasn't been looked at yet. */
export function NewDebrief({ username }: { username: string }) {
  const d = useDebriefs(username).data;
  const item = d?.items[0];
  if (!d) return null;
  if (!item || item.seen) return d.can_watch && !d.watching ? <WatchSwitch username={username} watching={false} desktop={d.desktop} compact /> : null;
  return (
    <View style={{ backgroundColor: '#06291B', borderRadius: 20, padding: space(5), gap: space(2) }}>
      <Text style={[font.tiny, { color: colors.sidebarMuted }]}>{gameLine(item)}</Text>
      <Text style={[font.title, { color: '#fff' }]}>{item.title}</Text>
      <Text style={[font.body, { color: colors.sidebarText }]}>{item.text}</Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2), marginTop: space(2) }}>
        <PanelButton title={item.ply ? 'Fix it in 60 seconds' : 'See the game'} solid onPress={() => openDebrief(item)} />
        <PanelButton title="All debriefs" onPress={() => router.navigate('/debrief')} />
      </View>
    </View>
  );
}

export function WatchSwitch({ username, watching, desktop, compact }: { username: string; watching: boolean; desktop: boolean; compact?: boolean }) {
  const qc = useQueryClient();
  const [blocked, setBlocked] = useState(false);
  const set = useMutation({
    mutationFn: async (on: boolean) => {
      if (on && !desktop && canNotify() && Notification.permission !== 'granted') setBlocked((await Notification.requestPermission()) !== 'granted');
      return extras.watch(username, on);
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['debriefs', username] }),
  });
  return (
    <Card>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: space(4) }}>
        <View style={{ flex: 1, minWidth: 220, gap: 2 }}>
          <Text style={font.h2}>{watching ? 'Debriefs are on' : 'Get a debrief after every game'}</Text>
          <Text style={font.small}>
            {watching
              ? `ChessTwin looks for new games every few minutes while it is running, and ${desktop ? 'tells you with a notification on this computer' : blocked ? 'shows the debrief on Home (your browser blocks notifications)' : 'notifies you in this browser'}.`
              : 'Finish a game, and ChessTwin tells you where it turned and whether you have done it before. Then fix it in a minute.'}
          </Text>
          {set.error && <Text style={[font.small, { color: colors.bad }]}>{set.error.message}</Text>}
        </View>
        <Button title={watching ? 'Turn off' : 'Turn on'} kind={watching || compact ? 'secondary' : 'primary'} icon={watching ? 'bell-off' : 'bell'} onPress={() => set.mutate(!watching)} disabled={set.isPending} />
      </View>
    </Card>
  );
}
