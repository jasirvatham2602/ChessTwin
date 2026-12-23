import { useInfiniteQuery } from '@tanstack/react-query';
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { FlatList, Pressable, StyleSheet, Text, TextInput, useWindowDimensions, View } from 'react-native';

import { GameFilters, type GameFilter } from '@/components/GameFilters';
import { NeedsPlayer } from '@/components/NeedsPlayer';
import { TopBar } from '@/components/TopBar';
import { Button, Chip, Empty, ErrorBox, Icon, Loading, PageTitle, SectionLinks, Segmented, Tag, usePhone } from '@/components/ui';
import { api, type Color, type GameSummary } from '@/lib/api';
import { usePlayer } from '@/lib/player';
import { colors, font, space, WIDE, sans } from '@/lib/theme';

const PAGE = 40;
const EXAMPLES = ['Endgames I lost', 'Games where I hung a piece', 'Threw away a winning position', 'Wins against stronger players', 'Closed center wins'];
type ColorOpt = 'all' | Color;
type ResultOpt = 'all' | 'win' | 'draw' | 'loss';

export default function Games() {
  const { username, days } = usePlayer();
  const { width } = useWindowDimensions();
  const params = useLocalSearchParams<{ opening?: string; color?: string; q?: string }>();
  const [color, setColor] = useState<ColorOpt>('all');
  const [result, setResult] = useState<ResultOpt>('all');
  const [filter, setFilter] = useState<GameFilter>({});
  const [draft, setDraft] = useState('');
  const [words, setWords] = useState('');

  // Arriving from the Openings tab pre-fills the filters.
  useEffect(() => {
    if (params.opening) setFilter((f) => ({ ...f, opening: params.opening }));
    if (params.q) {
      setDraft(params.q);
      setWords(params.q);
    }
    if (params.color === 'white' || params.color === 'black') setColor(params.color);
  }, [params.opening, params.color, params.q]);

  const q = useInfiniteQuery({
    queryKey: ['games', username, color, result, filter, words, days],
    queryFn: ({ pageParam }) =>
      api.games(username!, {
        color: color === 'all' ? undefined : color,
        result: result === 'all' ? undefined : result,
        ...filter,
        q: words || undefined,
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
  const found = q.data?.pages[0];
  const total = found?.total;

  return (
    <FlatList
      style={{ flex: 1, backgroundColor: colors.bg }}
      contentContainerStyle={[styles.content, width < WIDE && styles.contentNarrow]}
      data={items}
      keyExtractor={(g) => String(g.id)}
      renderItem={({ item }) => <GameRow g={item} />}
      ListHeaderComponent={
        <View style={{ gap: space(3), marginBottom: space(2) }}>
          <TopBar range />
          <SectionLinks path="/games" narrow={width < WIDE} />
          <PageTitle
            title="Games"
            subtitle={`${total != null ? `${total.toLocaleString()} games. ` : ''}Open one for a move-by-move review with the moments that cost you.`}
          />
          <View style={styles.search}>
            <Icon name="search" size={18} color={colors.muted} />
            <TextInput
              value={draft}
              onChangeText={setDraft}
              onSubmitEditing={() => setWords(draft.trim())}
              placeholder="Losses with Black in time trouble"
              placeholderTextColor={colors.faint}
              accessibilityLabel="Search your games in plain words"
              returnKeyType="search"
              maxLength={200}
              style={styles.input}
            />
            {!!(draft || words) && (
              <Pressable
                onPress={() => {
                  setDraft('');
                  setWords('');
                }}
                accessibilityRole="button"
                accessibilityLabel="Clear the search"
                hitSlop={10}
              >
                <Icon name="x" size={18} color={colors.muted} />
              </Pressable>
            )}
            <Button title="Search" onPress={() => setWords(draft.trim())} />
          </View>
          {!!words && found && (
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: space(1.5) }}>
              {found.understood.map((l) => (
                <Tag key={l} label={l} tone="info" />
              ))}
              {!found.understood.length && <Text style={font.small}>I didn’t recognize a filter in that, so these are all your games.</Text>}
              {found.ignored.length > 0 && <Text style={font.small}>Not used: {found.ignored.join(', ')}</Text>}
            </View>
          )}
          {!words && (
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(1.5) }}>
              {EXAMPLES.map((e) => (
                <Chip
                  key={e}
                  label={e}
                  active={false}
                  onPress={() => {
                    setDraft(e);
                    setWords(e);
                  }}
                />
              ))}
            </View>
          )}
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
          <GameFilters username={username} value={filter} onChange={setFilter} />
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
  const phone = usePhone();
  const played = new Date(g.played_at);
  const thisYear = played.getFullYear() === new Date().getFullYear();
  const date = played.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: phone && thisYear ? undefined : 'numeric' });
  return (
    <Pressable
      onPress={() => router.push({ pathname: '/game', params: { id: String(g.id) } })}
      style={({ pressed }) => [styles.row, phone && { padding: space(3) }, pressed && { opacity: 0.7 }]}
      accessibilityRole="button"
      accessibilityLabel={`${g.result} against ${g.opp_name} as ${g.color}`}
    >
      <View style={[styles.result, { backgroundColor: RESULT_COLOR[g.result] }]}>
        <Text style={styles.resultText}>{g.result === 'win' ? 'W' : g.result === 'loss' ? 'L' : 'D'}</Text>
      </View>
      <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
        <View style={styles.opponent}>
          <View style={[styles.side, { backgroundColor: g.color === 'white' ? '#FFFFFF' : colors.piece }]} accessibilityLabel={`You had ${g.color}`} />
          <Text style={[font.body, { flexShrink: 1, fontWeight: '600' }]} numberOfLines={1}>
            {g.opp_name}
            {g.opp_rating ? <Text style={font.small}> ({g.opp_rating})</Text> : null}
          </Text>
        </View>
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
  search: { flexDirection: 'row', alignItems: 'center', gap: space(2.5), paddingLeft: space(3.5), padding: space(1), borderRadius: 14, borderWidth: 1, borderColor: colors.lineStrong, backgroundColor: colors.card },
  input: { flex: 1, minWidth: 0, minHeight: 44, fontFamily: sans, fontSize: 16, color: colors.ink },
  content: { padding: space(6), paddingTop: space(4), gap: space(2), width: '100%', maxWidth: 1240, alignSelf: 'center' },
  contentNarrow: { paddingHorizontal: space(4), paddingTop: space(2), paddingBottom: space(8) },
  opponent: { flexDirection: 'row', alignItems: 'center', gap: space(2) },
  // The color you had, as a small board square.
  side: { width: 11, height: 11, borderRadius: 3, borderWidth: 1, borderColor: colors.faint },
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
  resultText: { color: '#fff', fontWeight: '700', fontFamily: sans, fontSize: 13 },
});
