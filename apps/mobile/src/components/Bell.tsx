import Feather from '@expo/vector-icons/Feather';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { router } from 'expo-router';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { extras } from '@/lib/api-extras';
import { hovered } from '@/lib/format';
import { colors, font, sans, space } from '@/lib/theme';

import { gameLine, openDebrief, useDebriefs } from './DebriefCard';

/** What is waiting for this player: debriefs they haven't opened, and homework that isn't done. */
export function useNews(username: string | null) {
  const debriefs = useDebriefs(username).data?.items.filter((d) => !d.seen) ?? [];
  const homework = useQuery({ queryKey: ['homework', username], queryFn: () => extras.homework(username!), enabled: !!username, retry: false }).data?.filter((h) => !h.complete) ?? [];
  return { debriefs, homework, count: debriefs.length + homework.length };
}

export function BellIcon({ count }: { count: number }) {
  return (
    <View style={styles.bell}>
      <Feather name="bell" size={18} color={colors.ink} />
      {count > 0 && (
        <View style={styles.badge}>
          <Text style={styles.badgeText}>{count > 9 ? '9+' : count}</Text>
        </View>
      )}
    </View>
  );
}

export function News({ username, close }: { username: string; close: () => void }) {
  const qc = useQueryClient();
  const { debriefs, homework, count } = useNews(username);
  const clear = useMutation({
    mutationFn: () => Promise.all(debriefs.map((d) => extras.seen(username, d.game_id))),
    onSettled: () => qc.invalidateQueries({ queryKey: ['debriefs', username] }),
  });
  return (
    <View style={{ paddingVertical: space(2) }}>
      <Text style={[font.h2, { paddingHorizontal: space(4), paddingVertical: space(2) }]}>Notifications</Text>
      {homework.map((h) => (
        <Row
          key={`h${h.id}`}
          title={`Homework: ${h.title}`}
          note={`${h.done} of ${h.count} done${h.late ? ' · late' : h.due ? ` · due ${h.due}` : ''}`}
          onPress={() => (close(), router.push({ pathname: '/drill', params: { dimension: 'concept', value: h.concept, title: h.title } }))}
        />
      ))}
      {debriefs.slice(0, 6).map((d) => (
        <Row key={d.game_id} title={d.title} note={gameLine(d)} onPress={() => (close(), openDebrief(d))} />
      ))}
      {!count && <Text style={[font.small, { paddingHorizontal: space(4), paddingBottom: space(3) }]}>Nothing new. Debriefs of your new games and homework show up here.</Text>}
      {debriefs.length > 0 && (
        <View style={{ flexDirection: 'row', gap: space(5), paddingHorizontal: space(4), paddingVertical: space(2) }}>
          <Link label="All debriefs" onPress={() => (close(), router.navigate('/debrief'))} />
          <Link label={clear.isPending ? 'Marking…' : 'Mark debriefs as read'} onPress={() => clear.mutate()} />
        </View>
      )}
    </View>
  );
}

function Link({ label, onPress }: { label: string; onPress: () => void }) {
  return (
    <Pressable onPress={onPress} accessibilityRole="button" hitSlop={8}>
      <Text style={[font.small, { color: colors.accent, fontWeight: '600' }]}>{label}</Text>
    </Pressable>
  );
}

function Row({ title, note, onPress }: { title: string; note: string; onPress: () => void }) {
  return (
    <Pressable onPress={onPress} accessibilityRole="link" style={(s) => [styles.row, hovered(s) && { backgroundColor: colors.bg }]}>
      <Text style={[font.body, { color: colors.ink, fontWeight: '600' }]} numberOfLines={2}>
        {title}
      </Text>
      <Text style={font.tiny}>{note}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  bell: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center' },
  badge: { position: 'absolute', top: 5, right: 4, minWidth: 17, height: 17, borderRadius: 9, paddingHorizontal: 4, backgroundColor: colors.accent, alignItems: 'center', justifyContent: 'center' },
  badgeText: { color: colors.onAccent, fontFamily: sans, fontSize: 10.5, lineHeight: 14, fontWeight: '700' },
  row: { paddingHorizontal: space(4), paddingVertical: space(2.5), gap: 2 },
});
