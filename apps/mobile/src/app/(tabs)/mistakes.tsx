import { useQuery } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { Learned } from '@/components/Learned';
import { NeedsPlayer } from '@/components/NeedsPlayer';
import { TrainNav } from '@/components/SectionNav';
import { Button, Card, Empty, ErrorBox, Icon, Loading, Note, Screen, Segmented, Tag } from '@/components/ui';
import { api, type MistakeConcept } from '@/lib/api';
import { usePlayer } from '@/lib/player';
import { colors, font, space } from '@/lib/theme';

type Group = 'All' | MistakeConcept['group'];
const GROUPS: { value: Group; label: string }[] = (['All', 'Tactical', 'Positional', 'Strategic', 'Endgame'] as const).map((value) => ({ value, label: value }));
const VERDICT = {
  more: { label: 'More than your opponents', tone: 'bad' },
  less: { label: 'Less than your opponents', tone: 'good' },
  unclear: { label: 'No clear difference', tone: 'neutral' },
} as const;

export default function Mistakes() {
  const { username } = usePlayer();
  const q = useQuery({ queryKey: ['mistakes', username], queryFn: () => api.mistakes(username!), enabled: !!username });
  const [group, setGroup] = useState<Group>('All');
  const [open, setOpen] = useState<string | null>();
  if (!username) return <NeedsPlayer />;
  const lib = q.data;
  const rows = (lib?.concepts ?? []).filter((c) => group === 'All' || c.group === group);
  const shown = open === undefined ? rows[0]?.key : open;
  const worst = lib?.concepts.filter((c) => c.verdict === 'more') ?? [];
  return (
    <Screen title="Your mistake" highlight="library." subtitle="Every costly move from your analyzed games, sorted by the idea behind it and compared with your opponents in the same games.">
      <TrainNav current="mistakes" />
      {q.isLoading && <Loading label="Sorting your mistakes. The first time takes a few seconds…" />}
      {q.error && <ErrorBox error={q.error} onRetry={() => q.refetch()} />}
      {lib && !lib.concepts.length && <Empty title="Nothing to sort yet" body="Mistakes come from games with engine analysis. Once some are analyzed, they appear here." />}
      {lib && lib.concepts.length > 0 && (
        <>
          <Card>
            <Text style={font.title}>
              {worst.length ? `What sets you apart: ${worst.map((c) => c.title.toLowerCase()).join(' and ')}.` : 'You don’t make any kind of mistake clearly more often than your opponents.'}
            </Text>
            <Text style={[font.body, { marginTop: space(2) }]}>
              {lib.mistakes.toLocaleString()} costly moves in {lib.games} games.
              {lib.winning && ` You reached a winning position in ${lib.winning.reached} games and let ${lib.winning.slipped} of them slip (${Math.round(lib.winning.rate)}%). Your opponents let ${Math.round(lib.winning.opponents)}% of theirs slip.`}
            </Text>
          </Card>
          <Learned username={username} />
          <Segmented options={GROUPS} value={group} onChange={(g) => { setGroup(g); setOpen(undefined); }} />
          {rows.map((c) => (
            <Concept key={c.key} c={c} open={c.key === shown} onToggle={() => setOpen(c.key === shown ? null : c.key)} />
          ))}
          <Note>
            A costly move gives away at least 10 points of win chance. Names come from fixed rules about what can be seen on the board, so a few will be off. “More” and “less” appear only when the difference is larger than chance would explain, with every kind tested together.
          </Note>
        </>
      )}
    </Screen>
  );
}

function Concept({ c, open, onToggle }: { c: MistakeConcept; open: boolean; onToggle: () => void }) {
  const v = VERDICT[c.verdict];
  const top = Math.max(c.rate, c.opponents, 0.01);
  return (
    <Card>
      <Pressable onPress={onToggle} accessibilityRole="button" aria-expanded={open} accessibilityState={{ expanded: open }} style={styles.head}>
        <View style={{ flex: 1, minWidth: 0, gap: space(1) }}>
          <Text style={font.h2}>{c.title}</Text>
          <Text style={font.small}>
            {c.count} {c.count === 1 ? 'time' : 'times'}, about {Math.round(c.avg_loss)} points of win chance each
          </Text>
        </View>
        {c.verdict !== 'unclear' && <Tag label={v.label} tone={v.tone} />}
        <Icon name={open ? 'chevron-up' : 'chevron-down'} color={colors.muted} />
      </Pressable>
      {open && (
        <View style={{ gap: space(4), marginTop: space(3) }}>
          <Text style={font.body}>
            {c.what} <Text style={{ fontWeight: '600', color: colors.ink }}>{c.advice}</Text>
          </Text>
          <View style={{ gap: space(2) }}>
            <Bar label="You" value={c.rate} top={top} color={colors.accent} />
            <Bar label="Opponents" value={c.opponents} top={top} color={colors.faint} />
            <Text style={font.tiny}>
              Per 100 moves.{c.verdict === 'unclear' ? ' The difference could be chance.' : ''} Your older half of games: {c.older}. Newer half: {c.newer}.
            </Text>
          </View>
          <View>
            {c.examples.map((e) => (
              <Pressable key={`${e.game_id}-${e.ply}`} onPress={() => router.push({ pathname: '/game', params: { id: String(e.game_id), ply: String(e.ply) } })} accessibilityRole="link" style={styles.example}>
                <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
                  <Text style={[font.body, { color: colors.ink }]}>{e.text}</Text>
                  <Text style={font.tiny}>
                    Against {e.opponent}, {e.date}
                  </Text>
                </View>
                <Icon name="chevron-right" size={16} color={colors.faint} />
              </Pressable>
            ))}
          </View>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: space(2) }}>
            <Button title="Practice these" icon="target" onPress={() => router.push({ pathname: '/drill', params: { dimension: 'concept', value: c.key, title: c.title } })} />
            <Button title="Ask the coach" kind="secondary" onPress={() => router.push({ pathname: '/coach', params: { q: `Teach me about this mistake of mine: ${c.title.toLowerCase()}. Show me an example from my games.` } })} />
            {c.practiced > 0 && (
              <Text style={font.small}>
                {c.solved} of {c.practiced} practiced are solved
              </Text>
            )}
          </View>
        </View>
      )}
    </Card>
  );
}

function Bar({ label, value, top, color }: { label: string; value: number; top: number; color: string }) {
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: space(3) }}>
      <Text style={[font.small, { width: 78 }]}>{label}</Text>
      <View style={{ flex: 1, height: 10 }}>
        <View style={{ width: `${Math.max(1, (100 * value) / top)}%`, height: 10, borderRadius: 5, backgroundColor: color }} />
      </View>
      <Text style={[font.small, { width: 40, textAlign: 'right', fontWeight: '600', color: colors.ink }]}>{value.toFixed(2)}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  head: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: space(3), minHeight: 44 },
  example: { flexDirection: 'row', alignItems: 'center', gap: space(2), paddingVertical: space(2.5), borderTopWidth: 1, borderTopColor: colors.line },
});
