import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Chess } from 'chess.js';
import { router, useLocalSearchParams } from 'expo-router';
import { useMemo, useState } from 'react';
import { Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import { Board } from '@/components/Board';
import { NeedsPlayer } from '@/components/NeedsPlayer';
import { Button, Card, ErrorBox, Icon, Loading, Screen, Tag } from '@/components/ui';
import { extras, type OpeningPage } from '@/lib/api-extras';
import { hovered } from '@/lib/format';
import { usePlayer } from '@/lib/player';
import { colors, font, radius, space } from '@/lib/theme';

const PACE: Record<string, string> = { calm: 'Calm', balanced: 'Some tension', sharp: 'Sharp' };
const CENTER: Record<string, string> = { closed: 'Closed center', semi_open: 'Half-open center', open: 'Open center', opposite_castling: 'Opposite castling' };

export const openOpening = (name: string) => router.push({ pathname: '/opening', params: { name } });

export default function OpeningScreen() {
  const { username } = usePlayer();
  const { name = '' } = useLocalSearchParams<{ name?: string }>();
  const q = useQuery({ queryKey: ['opening', username, name], queryFn: () => extras.opening(username!, name), enabled: !!username });
  if (!username) return <NeedsPlayer />;
  const o = q.data;
  return (
    <Screen back title={name} subtitle={o ? `For ${o.side === 'white' ? 'White' : 'Black'}: ${o.why}.` : undefined}>
      {q.error && <ErrorBox error={q.error} onRetry={() => q.refetch()} />}
      {q.isLoading && <Loading />}
      {o && <Page key={o.name} o={o} />}
    </Screen>
  );
}

/** Positions after each of the moves, the start position first. */
function positions(sans: string[]) {
  const g = new Chess();
  return [{ fen: g.fen(), last: null as string | null }, ...sans.map((s) => {
    const m = g.move(s);
    return { fen: g.fen(), last: m.from + m.to };
  })];
}

const moveText = (sans: string[]) => sans.map((s, i) => (i % 2 ? s : `${i / 2 + 1}. ${s}`));

function Page({ o }: { o: OpeningPage }) {
  const { width } = useWindowDimensions();
  const wide = width >= 1100;
  const size = Math.min(wide ? 420 : width - 80, 420);
  const steps = useMemo(() => positions(o.quiz.line), [o]);
  const [at, go] = useState(o.opening.length);
  return (
    <>
      <View style={{ flexDirection: wide ? 'row' : 'column', gap: space(4), alignItems: 'flex-start' }}>
        <Card style={wide ? undefined : { width: '100%' }}>
          <View style={{ gap: space(3), alignItems: 'center' }}>
            <Board sound fen={steps[at].fen} lastMove={steps[at].last} size={size} orientation={o.side} />
            <View style={{ flexDirection: 'row', gap: space(2) }}>
              <Button title="Back" kind="secondary" icon="chevron-left" onPress={() => go(at - 1)} disabled={at === 0} />
              <Button title="Next" kind="secondary" icon="chevron-right" onPress={() => go(at + 1)} disabled={at === steps.length - 1} />
            </View>
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 4, maxWidth: size, justifyContent: 'center' }}>
              {moveText(o.quiz.line).map((m, i) => (
                <Pressable key={i} onPress={() => go(i + 1)} accessibilityRole="button" accessibilityLabel={`Show ${m}`} style={[styles.move, at === i + 1 && { backgroundColor: colors.lime }]}>
                  <Text style={[font.mono, i >= o.opening.length && { color: colors.muted }]}>{m}</Text>
                </Pressable>
              ))}
            </View>
          </View>
        </Card>
        <View style={{ flex: 1, gap: space(4), minWidth: 0, width: wide ? undefined : '100%' }}>
          <Card>
            <View style={{ gap: space(3) }}>
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
                <Tag label={CENTER[o.kind.structure]} tone="info" />
                <Tag label={PACE[o.kind.tension]} />
              </View>
              <Text style={font.h2}>Does it suit you?</Text>
              {o.fit.map((f) => (
                <View key={f.text} style={{ flexDirection: 'row', gap: space(2) }}>
                  <Icon name={f.kind === 'strength' ? 'trending-up' : 'target'} size={17} color={f.kind === 'strength' ? colors.good : colors.warn} />
                  <Text style={[font.body, { flex: 1 }]}>{f.text}</Text>
                </View>
              ))}
              {!o.fit.length && <Text style={font.body}>Your games don’t clearly say. You neither stand out nor struggle in this kind of position.</Text>}
              <Text style={font.small}>
                {o.record.games === 0
                  ? 'You haven’t played it in your stored games.'
                  : `You’ve had it in ${o.record.games} ${o.record.games === 1 ? 'game' : 'games'} and scored ${o.record.score_pct}%${o.record.expected_pct != null ? ` (your ratings predict ${o.record.expected_pct}%)` : ''}.${o.record.games < 10 ? ' Too few to judge.' : ''}`}
              </Text>
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
                <Button title="Play it against your twin" icon="play" onPress={() => router.push({ pathname: '/play', params: { fen: o.fen } })} />
                <Choose name={o.name} chosen={o.chosen} />
                {o.record.games > 0 && <Button title="Check your repertoire" kind="secondary" onPress={() => router.push('/repertoire')} />}
              </View>
            </View>
          </Card>
          <Card title="The position" icon="grid">
            <View style={{ gap: space(3) }}>
              <Text style={font.body}>{o.structure}</Text>
              <Fact label="Pawn breaks" text={`${o.breaks}.`} />
              <Fact label="Endgames" text={o.end} />
            </View>
          </Card>
        </View>
      </View>
      <View style={{ flexDirection: wide ? 'row' : 'column', gap: space(4) }}>
        <Plans title="Your plans" items={o.plans} icon="arrow-up-right" flex={wide} />
        <Plans title="What they want" items={o.theirs} icon="shield" flex={wide} />
      </View>
      <Quiz o={o} size={size} wide={wide} />
      {o.examples.length > 0 && (
        <Card title="Your games with it" icon="list">
          {o.examples.map((g) => (
            <GameLine key={g.id} id={g.id} text={`${g.result === 'win' ? 'Won' : g.result === 'loss' ? 'Lost' : 'Drew'} vs ${g.opponent}`} note={`${g.name} · ${g.date}`} />
          ))}
        </Card>
      )}
      <Card title="Games to learn from" icon="award" subtitle="Wins by strong players you have imported.">
        {o.models.map((g) => (
          <View key={g.id} style={styles.line}>
            <View style={{ flex: 1 }}>
              <Text style={font.body}>
                {g.player} ({g.rating}) beat {g.opponent}
              </Text>
              <Text style={font.tiny}>{g.date}</Text>
            </View>
            {g.url && <Button title="Watch it" kind="link" onPress={() => router.push(g.url as never)} />}
          </View>
        ))}
        {!o.models.length && (
          <View style={{ gap: space(2), alignItems: 'flex-start' }}>
            <Text style={font.small}>None yet. Import a player rated 2300 or more and their wins with this opening show up here.</Text>
            <Button title="Find strong players" kind="secondary" onPress={() => router.push('/compare')} />
          </View>
        )}
      </Card>
      {o.similar.length > 0 && (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: space(2) }}>
          <Text style={font.small}>Similar positions:</Text>
          {o.similar.map((n) => (
            <Button key={n} title={n} kind="secondary" onPress={() => openOpening(n)} />
          ))}
        </View>
      )}
    </>
  );
}

function Choose({ name, chosen }: { name: string; chosen: boolean }) {
  const { username } = usePlayer();
  const qc = useQueryClient();
  const set = useMutation({
    mutationFn: () => extras.choose(username!, name, !chosen),
    onSuccess: () => Promise.all([qc.invalidateQueries({ queryKey: ['opening', username, name] }), qc.invalidateQueries({ queryKey: ['opening-library', username] })]),
  });
  return <Button title={set.error ? 'Couldn’t save. Try again' : chosen ? 'In your repertoire' : 'Add to repertoire'} icon={chosen ? 'check' : 'plus'} kind="secondary" onPress={() => set.mutate()} disabled={set.isPending} />;
}

function Fact({ label, text }: { label: string; text: string }) {
  return (
    <View style={{ gap: 2 }}>
      <Text style={[font.small, { fontWeight: '600', color: colors.ink }]}>{label}</Text>
      <Text style={font.body}>{text}</Text>
    </View>
  );
}

function Plans({ title, items, icon, flex }: { title: string; items: string[]; icon: 'arrow-up-right' | 'shield'; flex: boolean }) {
  return (
    <Card title={title} style={flex ? { flex: 1 } : undefined}>
      <View style={{ gap: space(2) }}>
        {items.map((t) => (
          <View key={t} style={{ flexDirection: 'row', gap: space(2) }}>
            <Icon name={icon} size={17} color={colors.accent} />
            <Text style={[font.body, { flex: 1 }]}>{t}</Text>
          </View>
        ))}
      </View>
    </Card>
  );
}

function GameLine({ id, text, note }: { id: number; text: string; note: string }) {
  return (
    <Pressable onPress={() => router.push({ pathname: '/game', params: { id: String(id) } })} accessibilityRole="link" style={(s) => [styles.line, hovered(s) && { opacity: 0.75 }]}>
      <View style={{ flex: 1 }}>
        <Text style={font.body}>{text}</Text>
        <Text style={font.tiny}>{note}</Text>
      </View>
      <Icon name="chevron-right" color={colors.faint} />
    </Pressable>
  );
}

/** Always the same order for one opening, but the right answer isn't always first. */
function arrange<T>(xs: T[], name: string) {
  const k = [...name].reduce((n, c) => n + c.charCodeAt(0), 0) % xs.length;
  return [...xs.slice(k), ...xs.slice(0, k)];
}

/** Out of the opening: choose a plan, see why, and play it on. */
function Quiz({ o, size, wide }: { o: OpeningPage; size: number; wide: boolean }) {
  const [pick, setPick] = useState<number>();
  const options = useMemo(() => arrange(o.quiz.options, o.name), [o]);
  const chosen = pick === undefined ? undefined : options[pick];
  const shown = useMemo(() => {
    const g = new Chess(o.quiz.fen);
    const m = chosen && g.move(chosen.san);
    return { fen: g.fen(), last: m ? m.from + m.to : null };
  }, [o, chosen]);
  return (
    <Card title="The opening is over. What’s your plan?" icon="compass" subtitle={`${o.side === 'white' ? 'White' : 'Black'} to move.`}>
      <View style={{ flexDirection: wide ? 'row' : 'column', gap: space(5), alignItems: wide ? 'flex-start' : 'center' }}>
        <Board sound fen={shown.fen} lastMove={shown.last} size={Math.min(size, 340)} orientation={o.side} />
        <View style={{ flex: 1, gap: space(2), width: wide ? undefined : '100%' }}>
          {options.map((x, i) => {
            const on = pick === i;
            const tone = pick === undefined ? null : x.best ? colors.good : on ? colors.bad : null;
            return (
              <Pressable
                key={x.san}
                onPress={() => setPick(i)}
                accessibilityRole="button"
                accessibilityState={{ selected: on }}
                style={(s) => [styles.option, tone && { borderColor: tone }, hovered(s) && !tone && { borderColor: colors.lineStrong }]}
              >
                <Text style={[font.body, { fontWeight: '600' }]}>{x.plan}</Text>
                {(on || (pick !== undefined && x.best)) && (
                  <Text style={font.small}>
                    <Text style={{ fontWeight: '700', color: tone ?? colors.ink }}>{x.best ? 'The best of these: ' : 'Not this one: '}</Text>
                    {x.san}. {x.why}
                  </Text>
                )}
              </Pressable>
            );
          })}
          {pick !== undefined && (
            <Button title="Play on from here against your twin" icon="play" onPress={() => router.push({ pathname: '/play', params: { fen: o.quiz.fen } })} />
          )}
        </View>
      </View>
    </Card>
  );
}

const styles = StyleSheet.create({
  move: { paddingHorizontal: 6, paddingVertical: 3, borderRadius: 6 },
  line: { flexDirection: 'row', alignItems: 'center', gap: space(3), paddingVertical: space(2.5), borderTopWidth: 1, borderTopColor: colors.line },
  option: { gap: 4, padding: space(4), borderRadius: radius.md, borderWidth: 1.5, borderColor: colors.line, backgroundColor: colors.bg },
});
