import { OpeningLab } from '@/components/OpeningLab';
import { useQuery } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { NeedsPlayer } from '@/components/NeedsPlayer';
import { ConfidenceBadge, DeltaBar, Empty, ErrorBox, Loading, Screen, Segmented, StatsLine, fmtDelta, usePhone } from '@/components/ui';
import { api, type Color } from '@/lib/api';
import { fmtExit } from '@/lib/format';
import { usePlayer } from '@/lib/player';
import { LinesNav } from '@/components/SectionNav';
import { colors, font, space } from '@/lib/theme';

type ColorOpt = 'all' | Color;
type Group = 'family' | 'variation';

export default function Openings() {
  const { username, days } = usePlayer();
  const phone = usePhone();
  const [color, setColor] = useState<ColorOpt>('all');
  const [group, setGroup] = useState<Group>('family');
  const q = useQuery({
    queryKey: ['openings', username, group, color, days],
    queryFn: () => api.openings(username!, { group_by: group, color: color === 'all' ? undefined : color, days }),
    enabled: !!username,
  });

  if (!username) return <NeedsPlayer />;
  return (
    <Screen range title="Openings" subtitle="How you score in each opening, compared with what your ratings predict.">
      <LinesNav current="openings" />
      <OpeningLab key={username} username={username} />
      <View style={styles.controls}>
        <Segmented
          options={[
            { label: 'Both colors', value: 'all' },
            { label: 'White', value: 'white' },
            { label: 'Black', value: 'black' },
          ]}
          value={color}
          onChange={setColor}
        />
        <Segmented
          options={[
            { label: 'Openings', value: 'family' },
            { label: 'Variations', value: 'variation' },
          ]}
          value={group}
          onChange={setGroup}
        />
      </View>
      {q.isLoading && <Loading />}
      {q.error && <ErrorBox error={q.error} onRetry={() => q.refetch()} />}
      {q.data && q.data.length === 0 && <Empty title="No games yet" body="Import games from the Home page." />}
      {q.data?.map((r) => (
        <Pressable
          key={`${r.color}-${r.name}-${r.eco}`}
          onPress={() => router.push({ pathname: '/games', params: { opening: r.name, color: r.color } })}
          style={({ pressed }) => [styles.row, pressed && { opacity: 0.7 }]}
          accessibilityRole="button"
          accessibilityLabel={`${r.name} as ${r.color}`}
        >
          <View style={phone ? { width: '100%', gap: 2 } : { flex: 1, minWidth: 200, gap: 2 }}>
            <View style={{ flexDirection: 'row', gap: space(3) }}>
              <Text style={[font.body, { flex: 1, minWidth: 0, fontWeight: '700' }]} numberOfLines={2}>
                {r.name}
              </Text>
              {phone && <Text style={[font.body, styles.delta, styles.deltaPhone]}>{fmtDelta(r.stats.delta_pct)}</Text>}
            </View>
            <Text style={font.tiny}>
              {r.eco ? `${r.eco} · ` : ''}as {r.color}
              {r.exit_eval ? ` · ${fmtExit(r.exit_eval)}` : ''}
            </Text>
            <StatsLine stats={r.stats} />
          </View>
          {phone ? (
            <View style={styles.phoneFoot}>
              <DeltaBar stats={r.stats} width={130} />
              <ConfidenceBadge confidence={r.stats.confidence} />
            </View>
          ) : (
            <View style={{ alignItems: 'flex-end', gap: 4 }}>
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: space(2) }}>
                <DeltaBar stats={r.stats} width={110} />
                <Text style={[font.body, styles.delta]}>{fmtDelta(r.stats.delta_pct)}</Text>
              </View>
              <ConfidenceBadge confidence={r.stats.confidence} />
            </View>
          )}
        </Pressable>
      ))}
      {q.data && q.data.length > 0 && (
        <Text style={font.tiny}>
          Numbers are points above or below the score your ratings predict. "After move 12" counts the games where the
          engine had you at least half a pawn better or worse at that point, with the median eval in pawns from your
          side. Tap an opening to see its games.
        </Text>
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  controls: { flexDirection: 'row', flexWrap: 'wrap', gap: space(2) },
  row: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    gap: space(3),
    backgroundColor: colors.card,
    padding: space(4),
    borderRadius: 14,
    borderWidth: 1,
    borderColor: colors.line,
  },
  deltaPhone: { fontWeight: '800' },
  phoneFoot: { width: '100%', flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  delta: { width: 52, textAlign: 'right', fontVariant: ['tabular-nums'] },
});
