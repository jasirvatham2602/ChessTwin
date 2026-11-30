import { useInfiniteQuery } from '@tanstack/react-query';
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { FlatList, Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import { NeedsPlayer } from '@/components/NeedsPlayer';
import { TopBar } from '@/components/TopBar';
import { Button, Empty, ErrorBox, Loading, Segmented } from '@/components/ui';
import { api, type Color, type GameSummary } from '@/lib/api';
import { usePlayer } from '@/lib/player';
import { colors, font, space } from '@/lib/theme';

const PAGE = 40;
type ColorOpt = 'all' | Color;
type ResultOpt = 'all' | 'win' | 'draw' | 'loss';

export default function Games() {
  const { username, days } = usePlayer();
  const params = useLocalSearchParams<{ opening?: string; color?: string }>();
  const [color, setColor] = useState<ColorOpt>('all');
  const [result, setResult] = useState<ResultOpt>('all');
  const [opening, setOpening] = useState<string | undefined>(undefined);

  // Arriving from the Openings tab pre-fills the filters.
  useEffect(() => {
    if (params.opening) setOpening(params.opening);
    if (params.color === 'white' || params.color === 'black') setColor(params.color);
  }, [params.opening, params.color]);

  const q = useInfiniteQuery({
    queryKey: ['games', username, color, result, opening, days],
    queryFn: ({ pageParam }) =>
      api.games(username!, {
        color: color === 'all' ? undefined : color,
        result: result === 'all' ? undefined : result,
        opening,
        days,
        limit: PAGE,
        offset: pageParam,
      }),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((n, p) => n + p.items.length, 0);
      return loaded < last.total ? loaded : undefined;
    },
    enabled: !!username,
  });

  if (!username) return <NeedsPlayer />;
  const items = q.data?.pages.flatMap((p) => p.items) ?? [];
  const total = q.data?.pages[0]?.total;

  return (
    <FlatList
      style={{ flex: 1, backgroundColor: colors.bg }}
      contentContainerStyle={styles.content}
      data={items}
      keyExtractor={(g) => String(g.id)}
      renderItem={({ item }) => <GameRow g={item} />}
      ListHeaderComponent={
        <View style={{ gap: space(3), marginBottom: space(2) }}>
          <TopBar range />
          <Text style={[font.display, { fontSize: 34, lineHeight: 40 }]}>Games</Text>
          <Text style={[font.body, { color: colors.muted, marginTop: -space(2) }]}>
            {total != null ? `${total.toLocaleString()} games. ` : ''}Open one for a move-by-move review with the moments that cost you.
          </Text>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
            <Segmented
              options={[
                { label: 'Both', value: 'all' },
                { label: 'White', value: 'white' },
                { label: 'Black', value: 'black' },
              ]}
              value={color}
              onChange={setColor}
            />
            <Segmented
              options={[
                { label: 'All results', value: 'all' },
                { label: 'Wins', value: 'win' },
                { label: 'Draws', value: 'draw' },
                { label: 'Losses', value: 'loss' },
              ]}
              value={result}
              onChange={setResult}
            />
          </View>
          {opening && (
            <View style={{ flexDirection: 'row', alignItems: 'center', gap: space(2) }}>
              <Text style={font.small}>Opening: {opening}</Text>
              <Pressable onPress={() => setOpening(undefined)} accessibilityRole="button">
                <Text style={[font.small, { color: colors.accent, fontWeight: '600' }]}>Clear</Text>
              </Pressable>
            </View>
          )}
          {total != null && <Text style={font.tiny}>{total} games</Text>}
          {q.isLoading && <Loading />}
          {q.error && <ErrorBox error={q.error} onRetry={() => q.refetch()} />}
          {q.data && items.length === 0 && <Empty title="No games match these filters" />}
        </View>
      }
      ListFooterComponent={
        q.hasNextPage ? (
          <View style={{ alignSelf: 'center', marginTop: space(3) }}>
            <Button title={q.isFetchingNextPage ? 'Loading…' : 'Load more'} kind="secondary" onPress={() => q.fetchNextPage()} />
          </View>
        ) : undefined
      }
    />
  );
}

const RESULT_COLOR = { win: colors.good, draw: colors.neutral, loss: colors.bad };

function GameRow({ g }: { g: GameSummary }) {
  const { width } = useWindowDimensions();
  const date = new Date(g.played_at).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
  return (
    <Pressable
      onPress={() => router.push({ pathname: '/game', params: { id: String(g.id) } })}
      style={({ pressed }) => [styles.row, pressed && { opacity: 0.7 }]}
      accessibilityRole="button"
      accessibilityLabel={`${g.result} against ${g.opp_name}`}
    >
      <View style={[styles.result, { backgroundColor: RESULT_COLOR[g.result] }]}>
        <Text style={styles.resultText}>{g.result === 'win' ? 'W' : g.result === 'loss' ? 'L' : 'D'}</Text>
      </View>
      <View style={{ flex: 1, gap: 2 }}>
        <Text style={[font.body, { fontWeight: '600' }]} numberOfLines={1}>
          {g.color === 'white' ? '♔' : '♚'} vs {g.opp_name}
          {g.opp_rating ? <Text style={font.small}> ({g.opp_rating})</Text> : null}
        </Text>
        <Text style={font.small} numberOfLines={1}>
          {g.opening_name ?? 'Unknown opening'}
        </Text>
      </View>
      {g.has_evals && g.avg_win_pct_loss != null && width >= 560 && (
        <View style={{ alignItems: 'center', width: 86 }}>
          <Text style={[font.body, { fontWeight: '700', color: g.avg_win_pct_loss < 2 ? colors.good : g.avg_win_pct_loss < 4 ? colors.ink : colors.bad }]}>
            {g.avg_win_pct_loss.toFixed(1)}
          </Text>
          <Text style={font.tiny}>lost per move</Text>
        </View>
      )}
      <View style={{ alignItems: 'flex-end', gap: 2 }}>
        <Text style={font.tiny}>{date}</Text>
        <Text style={font.tiny}>
          {g.speed} · {Math.ceil(g.num_plies / 2)} moves
        </Text>
      </View>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  content: { padding: space(6), paddingTop: space(4), gap: space(2), width: '100%', maxWidth: 1240, alignSelf: 'center' },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space(3),
    backgroundColor: colors.card,
    padding: space(3.5),
    borderRadius: 14,
    borderWidth: 1,
    borderColor: colors.line,
  },
  result: { width: 28, height: 28, borderRadius: 14, alignItems: 'center', justifyContent: 'center' },
  resultText: { color: '#fff', fontWeight: '700', fontSize: 13 },
});
