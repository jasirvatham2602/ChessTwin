import { useQuery } from '@tanstack/react-query';
import { createElement, useState } from 'react';
import { Platform, Pressable, StyleSheet, Text, TextInput, useWindowDimensions, View } from 'react-native';

import { api } from '@/lib/api';
import { colors, font, radius, sans, space } from '@/lib/theme';

import { Button, Card, Chip, Icon } from './ui';

export interface GameFilter {
  speed?: string[];
  opening?: string;
  since?: string;
  until?: string;
  opp_min?: number;
  opp_max?: number;
  structure?: string;
  ended?: string;
  castling?: string;
  material?: string;
  mistake?: string;
}

type Choice = [value: string, label: string];
const SPEEDS: Choice[] = [['bullet', 'Bullet'], ['blitz', 'Blitz'], ['rapid', 'Rapid'], ['classical', 'Classical']];
const PICKS: { key: 'structure' | 'ended' | 'castling' | 'material'; title: string; options: Choice[] }[] = [
  { key: 'ended', title: 'Where it ended', options: [['opening', 'In the opening'], ['middlegame', 'In the middlegame'], ['endgame', 'In an endgame']] },
  { key: 'structure', title: 'Pawn structure', options: [['closed', 'Closed center'], ['semi_open', 'Semi-open center'], ['open', 'Open center']] },
  { key: 'castling', title: 'Castling', options: [['same', 'Same side'], ['opposite', 'Opposite sides'], ['short', 'You castled short'], ['long', 'You castled long'], ['none', 'You never castled']] },
  {
    key: 'material',
    title: 'Material',
    options: [['up_piece', 'You were a piece up'], ['down_piece', 'You were a piece down'], ['exchange_up', 'Rook for a minor piece'], ['exchange_down', 'Minor piece for a rook'], ['queen_for', 'Queen against other pieces'], ['imbalance', 'Unequal pieces, equal value']],
  },
];
const FIRST = 8; // openings and mistakes shown before "More"

/** The filters as short labels, each with what removes it. */
function labels(f: GameFilter, mistakes: Choice[]): [string, Partial<GameFilter>][] {
  const name = (list: Choice[], v?: string) => list.find((o) => o[0] === v)?.[1] ?? v ?? '';
  const out: [string, Partial<GameFilter>][] = [];
  if (f.speed?.length) out.push([f.speed.map((s) => name(SPEEDS, s)).join(', '), { speed: undefined }]);
  if (f.opening) out.push([f.opening, { opening: undefined }]);
  if (f.since || f.until) out.push([f.since && f.until ? `${f.since} to ${f.until}` : f.since ? `From ${f.since}` : `Until ${f.until}`, { since: undefined, until: undefined }]);
  if (f.opp_min || f.opp_max) out.push([f.opp_min && f.opp_max ? `Opponent ${f.opp_min}–${f.opp_max}` : f.opp_min ? `Opponent ${f.opp_min}+` : `Opponent up to ${f.opp_max}`, { opp_min: undefined, opp_max: undefined }]);
  for (const p of PICKS) if (f[p.key]) out.push([p.key === 'castling' && ['same', 'opposite'].includes(f[p.key]!) ? `Castled: ${name(p.options, f[p.key]).toLowerCase()}` : name(p.options, f[p.key]), { [p.key]: undefined }]);
  if (f.mistake) out.push([name(mistakes, f.mistake), { mistake: undefined }]);
  return out;
}

export function GameFilters({ username, value, onChange }: { username: string; value: GameFilter; onChange: (f: GameFilter) => void }) {
  const [open, setOpen] = useState(false);
  const { width } = useWindowDimensions();
  const openings = useQuery({ queryKey: ['openings', username, 'filter'], queryFn: () => api.openings(username, {}), enabled: open });
  const library = useQuery({ queryKey: ['mistakes', username], queryFn: () => api.mistakes(username), enabled: open || !!value.mistake });
  const mistakes: Choice[] = (library.data?.concepts ?? []).map((c) => [c.key, c.title]);
  const counts = new Map<string, number>();
  for (const o of openings.data ?? []) counts.set(o.name, (counts.get(o.name) ?? 0) + o.stats.games);
  const names: Choice[] = [...counts].sort((a, b) => b[1] - a[1]).map(([n]) => [n, n]);
  const on = labels(value, mistakes);
  const put = (x: Partial<GameFilter>) => onChange({ ...value, ...x });
  return (
    <View style={{ gap: space(3) }}>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: space(2) }}>
        <Button title={open ? 'Hide filters' : on.length ? `Filters (${on.length})` : 'Filters'} icon="sliders" kind="secondary" onPress={() => setOpen(!open)} />
        {on.map(([label, off]) => (
          <Pressable key={label} onPress={() => put(off)} accessibilityRole="button" accessibilityLabel={`Remove filter: ${label}`} style={styles.on}>
            <Text style={[font.small, { color: colors.limeInk, fontWeight: '600', flexShrink: 1 }]} numberOfLines={1}>
              {label}
            </Text>
            <Icon name="x" size={14} color={colors.limeInk} />
          </Pressable>
        ))}
        {on.length > 1 && <Chip label="Clear all" active={false} onPress={() => onChange({})} />}
      </View>
      {open && (
        <Card>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(5) }}>
            <Group title="Time control" width={width}>
              {SPEEDS.map(([v, l]) => {
                const has = !!value.speed?.includes(v);
                const next = has ? value.speed!.filter((s) => s !== v) : [...(value.speed ?? []), v];
                return <Chip key={v} label={l} active={has} onPress={() => put({ speed: next.length ? next : undefined })} />;
              })}
            </Group>
            <Group title="Opponent’s rating" width={width}>
              <Num label="Lowest rating" placeholder="From" value={value.opp_min} onChange={(n) => put({ opp_min: n })} />
              <Num label="Highest rating" placeholder="To" value={value.opp_max} onChange={(n) => put({ opp_max: n })} />
            </Group>
            <Group title="Date" width={width}>
              <Day label="From this day" value={value.since} onChange={(d) => put({ since: d })} />
              <Day label="Until this day" value={value.until} onChange={(d) => put({ until: d })} />
            </Group>
            {PICKS.map((p) => (
              <Group key={p.key} title={p.title} width={width}>
                {p.options.map(([v, l]) => (
                  <Chip key={v} label={l} active={value[p.key] === v} onPress={() => put({ [p.key]: value[p.key] === v ? undefined : v })} />
                ))}
              </Group>
            ))}
            <Long title="Opening" width={width} options={names} value={value.opening} onChange={(v) => put({ opening: v })} empty={openings.isLoading ? 'Loading…' : 'No openings yet.'} />
            <Long title="Your mistake" width={width} options={mistakes} value={value.mistake} onChange={(v) => put({ mistake: v })} empty={library.isLoading ? 'Sorting your mistakes…' : 'Appears once games are analyzed.'} />
          </View>
        </Card>
      )}
    </View>
  );
}

function Group({ title, width, children }: { title: string; width: number; children: React.ReactNode }) {
  return (
    <View style={{ gap: space(2), flexGrow: 1, flexBasis: width < 700 ? '100%' : 300 }}>
      <Text style={[font.small, { fontWeight: '700', color: colors.ink }]}>{title}</Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(1.5) }}>{children}</View>
    </View>
  );
}

function Long({ title, width, options, value, onChange, empty }: { title: string; width: number; options: Choice[]; value?: string; onChange: (v?: string) => void; empty: string }) {
  const [all, setAll] = useState(false);
  const shown = all ? options : options.filter((o, i) => i < FIRST || o[0] === value);
  return (
    <Group title={title} width={width}>
      {!options.length && <Text style={font.small}>{empty}</Text>}
      {shown.map(([v, l]) => (
        <Chip key={v} label={l} active={v === value} onPress={() => onChange(v === value ? undefined : v)} />
      ))}
      {options.length > shown.length && <Chip label={`${options.length - shown.length} more…`} active={false} onPress={() => setAll(true)} />}
    </Group>
  );
}

function Num({ label, placeholder, value, onChange }: { label: string; placeholder: string; value?: number; onChange: (n?: number) => void }) {
  const [text, setText] = useState(value ? String(value) : '');
  const [was, setWas] = useState(value);
  if (was !== value) {
    setWas(value);
    if ((Number(text) || undefined) !== value) setText(value ? String(value) : '');
  }
  const done = () => onChange(Number(text) > 0 ? Number(text) : undefined);
  return <TextInput value={text} onChangeText={(t) => setText(t.replace(/\D/g, '').slice(0, 4))} onBlur={done} onSubmitEditing={done} placeholder={placeholder} placeholderTextColor={colors.faint} accessibilityLabel={label} inputMode="numeric" style={[styles.input, { width: 92 }]} />;
}

const valid = (d: string) => /^20\d\d-\d\d-\d\d$/.test(d) && !Number.isNaN(Date.parse(d)) && new Date(d).toISOString().startsWith(d);

function Day({ label, value, onChange }: { label: string; value?: string; onChange: (d?: string) => void }) {
  const [text, setText] = useState(value ?? '');
  if (Platform.OS === 'web')
    return createElement('input', {
      type: 'date',
      'aria-label': label,
      value: value ?? '',
      onChange: (e: { target: { value: string } }) => (!e.target.value || valid(e.target.value)) && onChange(e.target.value || undefined),
      style: { height: 44, boxSizing: 'border-box', padding: '0 12px', borderRadius: radius.md, border: `1px solid ${colors.line}`, background: colors.card, color: colors.ink, fontFamily: sans, fontSize: 16, colorScheme: 'light dark' },
    });
  const done = () => onChange(valid(text) ? text : undefined);
  return <TextInput value={text} onChangeText={setText} onBlur={done} onSubmitEditing={done} placeholder="2026-01-31" placeholderTextColor={colors.faint} accessibilityLabel={`${label}, year-month-day`} maxLength={10} style={[styles.input, { width: 130 }]} />;
}

const styles = StyleSheet.create({
  on: { flexDirection: 'row', alignItems: 'center', gap: 6, minHeight: 40, maxWidth: '100%', paddingHorizontal: space(3), borderRadius: 14, backgroundColor: colors.limeSoft },
  input: { height: 44, paddingHorizontal: space(3), borderRadius: radius.md, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.card, color: colors.ink, fontFamily: sans, fontSize: 16 },
});
