import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { api, type TwinVersion } from '@/lib/api';
import { monthName } from '@/lib/format';
import { colors, font, radius, space } from '@/lib/theme';

import { Button, Icon } from './ui';

const lastDay = (m: string) => `${m}-${String(new Date(Number(m.slice(0, 4)), Number(m.slice(5, 7)), 0).getDate()).padStart(2, '0')}`;

/** Saved twins: pick one to play, keep a copy of today's, or learn a past self from a stretch of months. */
export function VersionPicker({ username, chosen, onChoose }: { username: string; chosen?: TwinVersion; onChoose: (v: TwinVersion | undefined) => void }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['versions', username], queryFn: () => api.versions(username) });
  const [from, setFrom] = useState<number>();
  const [to, setTo] = useState<number>();
  const [armed, setArmed] = useState<number>();
  const refresh = () => qc.invalidateQueries({ queryKey: ['versions', username] });
  const make = useMutation({
    mutationFn: (a: Parameters<typeof api.makeVersion>[1]) => api.makeVersion(username, a),
    onSuccess: (v) => {
      void refresh();
      onChoose(v);
      setFrom(undefined);
      setTo(undefined);
    },
  });
  const remove = useMutation({
    mutationFn: (id: number) => api.deleteVersion(username, id),
    onSuccess: (_, id) => {
      if (chosen?.id === id) onChoose(undefined);
      void refresh();
    },
  });
  const d = q.data;
  if (!d) return <Text style={font.small}>{q.error ? 'Your saved versions could not be loaded.' : 'Loading your versions…'}</Text>;
  const months = d.months;
  const [a, b] = from === undefined ? [-1, -1] : [Math.min(from, to ?? from), Math.max(from, to ?? from)];
  const games = months.slice(a < 0 ? 0 : a, b + 1).reduce((n, m) => n + m.games, 0);
  const most = Math.max(...months.map((m) => m.games), 1);
  const tap = (i: number) => {
    if (from === undefined || to !== undefined) {
      setFrom(i);
      setTo(undefined);
    } else setTo(i);
  };
  const full = d.versions.length >= d.max;
  return (
    <View style={{ gap: space(3), padding: space(4), borderRadius: radius.lg, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.card }}>
      <Text style={font.h2}>Which you?</Text>
      {d.versions.map((v) => {
        const on = chosen?.id === v.id;
        return (
          <View key={v.id} style={[styles.version, on && { borderColor: colors.accent, backgroundColor: colors.limeSoft }]}>
            <Pressable onPress={() => onChoose(on ? undefined : v)} accessibilityRole="radio" accessibilityState={{ checked: on }} style={{ flex: 1, paddingVertical: space(2) }}>
              <Text style={[font.body, { fontWeight: '600', color: colors.ink }]}>{v.name}</Text>
              <Text style={font.tiny}>
                {v.games} games, rating {v.rating}
                {v.kind === 'snapshot' ? ', saved copy' : ''}
                {v.same_as_now_pct !== null ? `. Same favorite move as today’s twin in ${Math.round(v.same_as_now_pct)}% of positions` : ''}
              </Text>
            </Pressable>
            <Pressable onPress={() => (armed === v.id ? remove.mutate(v.id) : setArmed(v.id))} accessibilityRole="button" accessibilityLabel={armed === v.id ? `Tap again to delete ${v.name}` : `Delete ${v.name}`} style={styles.delete}>
              {armed === v.id ? <Text style={[font.tiny, { color: colors.bad, fontWeight: '700' }]}>Delete?</Text> : <Icon name="trash-2" size={16} color={colors.muted} />}
            </Pressable>
          </View>
        );
      })}
      {!full && (
        <>
          <Text style={font.small}>
            {a < 0 ? 'Make a past self: tap the first month, then the last one.' : to === undefined ? `From ${monthName(months[a].month)}. Now tap the last month.` : `${monthName(months[a].month)} to ${monthName(months[b].month)}: ${games} games.`}
          </Text>
          <View style={styles.months}>
            {months.map((m, i) => {
              const on = i >= a && i <= b;
              return (
                <Pressable key={m.month} onPress={() => tap(i)} accessibilityRole="button" accessibilityState={{ selected: on }} accessibilityLabel={`${monthName(m.month)}, ${m.games} games`} style={[styles.month, on && { backgroundColor: colors.limeSoft }]}>
                  <View style={{ height: 40, justifyContent: 'flex-end' }}>
                    <View style={{ width: 22, height: Math.max(3, (40 * m.games) / most), borderRadius: 3, backgroundColor: on ? colors.accent : colors.lineStrong }} />
                  </View>
                  <Text style={[font.tiny, on && { color: colors.ink, fontWeight: '700' }]}>{monthName(m.month).split(' ')[0]}</Text>
                  <Text style={font.tiny}>’{m.month.slice(2, 4)}</Text>
                </Pressable>
              );
            })}
          </View>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
            <Button
              title={make.isPending ? 'Learning from those games…' : 'Make this past self'}
              disabled={a < 0 || games < d.min_games || make.isPending}
              onPress={() => make.mutate({ kind: 'period', start: `${months[a].month}-01`, end: lastDay(months[b].month) })}
            />
            <Button title="Save today’s twin" kind="secondary" disabled={make.isPending} onPress={() => make.mutate({ kind: 'snapshot' })} />
          </View>
          {a >= 0 && games < d.min_games && <Text style={font.small}>A past self needs at least {d.min_games} games.</Text>}
        </>
      )}
      {full && <Text style={font.small}>You have {d.max} versions, the most you can keep. Delete one to make another.</Text>}
      {(make.error || remove.error) && <Text style={[font.small, { color: colors.bad }]}>{(make.error ?? remove.error)!.message}</Text>}
    </View>
  );
}

const styles = StyleSheet.create({
  version: { flexDirection: 'row', alignItems: 'center', gap: space(2), paddingLeft: space(3), borderRadius: radius.md, borderWidth: 1, borderColor: colors.line },
  delete: { minWidth: 48, height: 48, alignItems: 'center', justifyContent: 'center' },
  months: { flexDirection: 'row', flexWrap: 'wrap', gap: space(1) },
  month: { alignItems: 'center', minWidth: 44, paddingVertical: space(1), paddingHorizontal: space(1), borderRadius: radius.sm },
});
