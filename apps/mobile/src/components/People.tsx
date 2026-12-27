import { useQuery } from '@tanstack/react-query';
import { useMemo, useState, type ReactNode } from 'react';
import { Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, useWindowDimensions, View, type ViewStyle } from 'react-native';

import { hovered } from '@/lib/format';
import { colors, font, radius, sans, space, WIDE } from '@/lib/theme';
import { amount, day, daysBetween, matches, people, person, PLATFORMS, SHOW, when, type Person, type PersonRow, type Show } from '@/lib/usage';

import { Card, ErrorBox, Icon, Loading, Segmented } from './ui';

const QUIET = new Set(['A bit of everything', 'Only looked around', 'Not used yet']);
// The panel stays in view while a long list scrolls behind it. Only browsers have this.
const STICKY = (Platform.OS === 'web' ? { position: 'sticky', top: space(4), maxHeight: 'calc(100vh - 90px)' } : {}) as unknown as ViewStyle;

function Avatar({ name, size = 34 }: { name: string; size?: number }) {
  return (
    <View style={{ width: size, height: size, borderRadius: size / 2, backgroundColor: colors.raised, alignItems: 'center', justifyContent: 'center', borderWidth: 1, borderColor: colors.line }}>
      <Text style={{ fontFamily: sans, fontWeight: '700', fontSize: size * 0.42, color: colors.ink }}>{name[0]?.toUpperCase()}</Text>
    </View>
  );
}

function Mostly({ what }: { what: string }) {
  const quiet = QUIET.has(what);
  return (
    <View style={{ alignSelf: 'flex-start', maxWidth: '100%', borderRadius: radius.pill, paddingHorizontal: 10, paddingVertical: 4, backgroundColor: quiet ? colors.neutralSoft : colors.accentSoft }}>
      <Text numberOfLines={1} style={[font.tiny, { fontWeight: '600', color: quiet ? colors.muted : colors.accent }]}>
        {what}
      </Text>
    </View>
  );
}

function Week({ days }: { days: boolean[] }) {
  return (
    <View style={{ flexDirection: 'row', gap: 4 }} accessibilityLabel={`Used on ${days.filter(Boolean).length} of the last 7 days`}>
      {days.map((on, i) => (
        <View key={i} style={{ width: 10, height: 10, borderRadius: 5, borderWidth: 1, borderColor: on ? colors.accent : colors.faint, backgroundColor: on ? colors.accent : undefined }} />
      ))}
    </View>
  );
}

const chess = (p: PersonRow) => (p.chess ? p.chess.name + (p.more_players ? ` +${p.more_players}` : '') : 'None yet');

function Row({ p, today, on, table, onPress }: { p: PersonRow; today: string; on: boolean; table: boolean; onPress: () => void }) {
  const last = p.last_active ? when(p.last_active, today) : 'Never';
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityState={{ selected: on }}
      accessibilityLabel={`${p.username}, mostly ${p.mostly}, last active ${last}`}
      style={(st) => [styles.row, on ? { backgroundColor: colors.lime } : (hovered(st) || st.pressed) && { backgroundColor: colors.limeSoft }]}
    >
      <View style={[styles.cell, { flex: 1.25, flexDirection: 'row', alignItems: 'center', gap: space(3) }]}>
        <Avatar name={p.username} />
        <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
          <Text numberOfLines={1} style={[font.small, styles.strong]}>{p.username}</Text>
          {!table && <Text numberOfLines={1} style={font.tiny}>{p.chess ? `${chess(p)} · ${PLATFORMS[p.chess.platform]}` : 'No chess account yet'}</Text>}
        </View>
      </View>
      {table && (
        <View style={[styles.cell, { flex: 1.2 }]}>
          <Text numberOfLines={1} style={[font.small, { color: p.chess ? colors.ink : colors.muted }]}>{chess(p)}</Text>
          {p.chess && <Text style={font.tiny}>{PLATFORMS[p.chess.platform]}</Text>}
        </View>
      )}
      <View style={[styles.cell, table ? { flex: 1.2 } : { alignItems: 'flex-end', gap: 4, maxWidth: '46%' }]}>
        <Mostly what={p.mostly} />
        {!table && <Text style={font.tiny}>{last}</Text>}
      </View>
      {table && <Text style={[styles.cell, font.small, { flex: 0.75, color: colors.ink }]}>{last}</Text>}
      {table && <Week days={p.week} />}
    </Pressable>
  );
}

/** What one person used. On a wide screen next to the list, on a phone instead of it. */
export function PersonPanel({ id, onClose }: { id: number; onClose: () => void }) {
  const q = useQuery({ queryKey: ['stats', 'person', id], queryFn: () => person(id) });
  const p = q.data;
  return (
    <View style={{ gap: space(4) }}>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: space(3) }}>
        {p && <Avatar name={p.username} size={46} />}
        <View style={{ flex: 1, minWidth: 0 }}>
          {p && <Text numberOfLines={1} style={[font.title, { lineHeight: 34 }]} accessibilityRole="header">{p.username}</Text>}
          {p && <Text style={font.small}>{`Joined ${day(p.joined)} · used on ${p.used_14} of the last 14 days`}</Text>}
        </View>
        <Pressable onPress={onClose} accessibilityRole="button" accessibilityLabel="Close" hitSlop={10} style={{ padding: 6 }}>
          <Icon name="x" size={20} color={colors.muted} />
        </Pressable>
      </View>
      {q.isPending && <Loading />}
      {q.error && <ErrorBox error={q.error} onRetry={() => q.refetch()} />}
      {p && <Details p={p} />}
    </View>
  );
}

function Heading({ children }: { children: ReactNode }) {
  return <Text style={[font.body, { fontWeight: '600' }]} accessibilityRole="header">{children}</Text>;
}

function Details({ p }: { p: Person }) {
  const [all, setAll] = useState(false);
  const top = p.parts[0];
  const single = top && p.mostly === top.name;
  const shown = all ? p.daily : p.daily.slice(0, 14);
  return (
    <>
      <View style={{ gap: space(2) }}>
        <Heading>Chess accounts</Heading>
        {p.players.length === 0 && <Text style={font.small}>None yet: only the demo player, or nothing at all.</Text>}
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
          {p.players.slice(0, 10).map((x, i) => (
            <View key={x.platform + x.name} style={styles.account}>
              <Text style={font.tiny}>{`${PLATFORMS[x.platform]} · ${x.verified ? 'verified as theirs' : i === 0 ? 'imported first' : 'also imported'}`}</Text>
              <Text numberOfLines={1} style={[font.small, styles.strong]}>{x.name}</Text>
              <Text style={font.tiny}>{[x.rating && `${x.speed} ${x.rating}`, `${x.games} ${x.games === 1 ? 'game' : 'games'}`].filter(Boolean).join(' · ')}</Text>
            </View>
          ))}
        </View>
      </View>
      <View style={{ backgroundColor: colors.limeSoft, borderRadius: radius.md, padding: space(3.5), gap: 2 }}>
        <Text style={[font.small, styles.strong]}>{single ? `Mostly: ${p.mostly}` : p.mostly}</Text>
        <Text style={font.small}>
          {single
            ? `${top.days} of ${p.active_days} active days, ${p.nothing_else} of them with nothing else.`
            : top
              ? 'No single thing on most of their days.'
              : p.active_days
                ? 'Opened ChessTwin, but nothing was saved: no finished game, drill or question.'
                : `Nothing in the last ${p.days} days.`}
        </Text>
      </View>
      {top && (
        <View style={{ gap: space(2.5) }}>
          <Heading>{`What they use, last ${p.days} days`}</Heading>
          {p.parts.map((x) => (
            <View key={x.name} style={{ gap: 5 }}>
              <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: space(3) }}>
                <Text style={[font.small, { color: colors.ink }]}>{x.name}</Text>
                <Text style={font.small}>{`${x.days} ${x.days === 1 ? 'day' : 'days'} · ${amount(x)}`}</Text>
              </View>
              <View style={{ height: 6, borderRadius: 3, backgroundColor: colors.neutralSoft }}>
                <View style={{ height: 6, borderRadius: 3, backgroundColor: colors.accent, width: `${(100 * x.days) / p.active_days}%` }} />
              </View>
            </View>
          ))}
        </View>
      )}
      {p.daily.length > 0 && (
        <View style={{ gap: space(2), borderTopWidth: 1, borderColor: colors.line, paddingTop: space(4) }}>
          <Heading>Day by day</Heading>
          {shown.map((d) => (
            <View key={d.day} style={{ flexDirection: 'row', gap: space(3) }}>
              <Text style={[font.small, { width: 74 }]}>{when(d.day, p.today)}</Text>
              <Text style={[font.small, { flex: 1, color: d.did.length ? colors.ink : colors.muted }]}>
                {d.did.length ? d.did.map((x) => `${x.name}: ${amount(x)}`).join(' · ') : 'Looked around'}
              </Text>
            </View>
          ))}
          {!all && p.daily.length > shown.length && (
            <Pressable onPress={() => setAll(true)} accessibilityRole="button" hitSlop={8}>
              <Text style={[font.small, { color: colors.accent, fontWeight: '700' }]}>{`Show all ${p.daily.length} days`}</Text>
            </Pressable>
          )}
        </View>
      )}
    </>
  );
}

export function PeopleList({ open, setOpen }: { open: number | null; setOpen: (id: number | null) => void }) {
  const { width } = useWindowDimensions();
  const wide = width >= WIDE;
  const table = width >= (open === null ? WIDE : 1160); // the columns need room next to the panel
  const [show, setShow] = useState<Show>('all');
  const [text, setText] = useState('');
  const q = useQuery({ queryKey: ['stats', 'people'], queryFn: people });
  const rows = useMemo(() => (q.data ? q.data.people.filter((p) => matches(p, text) && SHOW[show].keep(p, (d) => daysBetween(d, q.data.today))) : []), [q.data, text, show]);
  if (q.isPending) return <Loading />;
  if (!q.data) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;
  return (
    <View style={{ flexDirection: 'row', alignItems: 'flex-start', gap: space(4) }}>
      <View style={[styles.list, { flex: 1, minWidth: 0 }]}>
        <View style={styles.tools}>
          <TextInput
            value={text}
            onChangeText={setText}
            placeholder="Search username or chess account"
            placeholderTextColor={colors.faint}
            accessibilityLabel="Search username or chess account"
            autoCapitalize="none"
            autoCorrect={false}
            style={styles.search}
          />
          <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ flexGrow: 0 }}>
            <Segmented options={(Object.keys(SHOW) as Show[]).map((value) => ({ value, label: SHOW[value].label }))} value={show} onChange={setShow} />
          </ScrollView>
        </View>
        {table && rows.length > 0 && (
          <View style={[styles.row, { minHeight: 0, borderTopWidth: 0, paddingVertical: space(1.5) }]}>
            <Text style={[styles.cell, font.tiny, { flex: 1.25 }]}>Account</Text>
            <Text style={[styles.cell, font.tiny, { flex: 1.2 }]}>Chess account</Text>
            <Text style={[styles.cell, font.tiny, { flex: 1.2 }]}>Mostly uses</Text>
            <Text style={[styles.cell, font.tiny, { flex: 0.75 }]}>Last active</Text>
            <Text style={[font.tiny, { width: 94 }]}>Last 7 days</Text>
          </View>
        )}
        {rows.map((p) => (
          <Row key={p.id} p={p} today={q.data.today} table={table} on={p.id === open} onPress={() => setOpen(p.id === open ? null : p.id)} />
        ))}
        {!rows.length && <Text style={[font.small, { padding: space(5) }]}>{q.data.people.length ? 'Nobody matches.' : 'No accounts yet, apart from yours and any test accounts.'}</Text>}
      </View>
      {wide && open !== null && (
        <View style={[{ width: 420 }, STICKY]}>
          <ScrollView style={styles.panel} contentContainerStyle={{ padding: space(5) }}>
            <PersonPanel key={open} id={open} onClose={() => setOpen(null)} />
          </ScrollView>
        </View>
      )}
    </View>
  );
}

/** On a phone: the page of one person, instead of the list. */
export function PersonCard({ id, onClose }: { id: number; onClose: () => void }) {
  return (
    <Card>
      <PersonPanel id={id} onClose={onClose} />
    </Card>
  );
}

const styles = StyleSheet.create({
  list: { backgroundColor: colors.card, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.line, overflow: 'hidden' },
  panel: { backgroundColor: colors.card, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.line },
  tools: { flexDirection: 'row', flexWrap: 'wrap', gap: space(3), alignItems: 'center', justifyContent: 'space-between', padding: space(4) },
  search: { flexGrow: 1, flexBasis: 220, maxWidth: 340, fontFamily: sans, fontSize: 16, color: colors.ink, backgroundColor: colors.bg, borderWidth: 1, borderColor: colors.line, borderRadius: radius.md, paddingHorizontal: space(3), paddingVertical: space(2) },
  row: { flexDirection: 'row', alignItems: 'center', gap: space(3), minHeight: 60, paddingHorizontal: space(4), paddingVertical: space(2), borderTopWidth: 1, borderColor: colors.line },
  cell: { minWidth: 0 },
  strong: { color: colors.ink, fontWeight: '600' },
  account: { flexGrow: 1, flexBasis: 160, backgroundColor: colors.raised, borderWidth: 1, borderColor: colors.line, borderRadius: radius.md, paddingHorizontal: space(3), paddingVertical: space(2.5), gap: 1 },
});
