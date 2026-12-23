import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useState } from 'react';
import { StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import { Board } from '@/components/Board';
import { PenBar, useMarks } from '@/components/BoardMarks';
import { MoveBoard, type Picked } from '@/components/MoveBoard';
import { NeedsPlayer } from '@/components/NeedsPlayer';
import { TrainNav } from '@/components/SectionNav';
import { Button, Card, Empty, ErrorBox, Loading, Note, Screen } from '@/components/ui';
import { api, type PredictPosition, type PredictRecord, type PredictReveal } from '@/lib/api';
import { usePlayer } from '@/lib/player';
import { colors, font, radius, space } from '@/lib/theme';

const ROUND = 5;
const ARROW = { today: '#2F6FB5', original: '#D99035', twin: '#7A4FB0', best: '#1F7A3D' } as const;

export default function Predict() {
  const { username } = usePlayer();
  if (!username) return <NeedsPlayer />;
  return <Round key={username} username={username} />;
}

function Round({ username }: { username: string }) {
  // A round stays the same while it is being played, even when the window gets the focus back.
  const q = useQuery({ queryKey: ['predict', username], queryFn: () => api.predict(username, ROUND), staleTime: Infinity, gcTime: 0 });
  const [index, setIndex] = useState(0);
  const [record, setRecord] = useState<PredictRecord>();
  const list = q.data?.positions ?? [];
  const totals = record ?? q.data?.record;
  const done = list.length > 0 && index >= list.length;
  return (
    <Screen title="Predict" highlight="yourself." subtitle="A position from one of your games. What would you play today, what did you play then, and what would your twin do?">
      <TrainNav current="predict" />
      {q.isLoading && <Loading label="Choosing positions from your games…" />}
      {q.error && <ErrorBox error={q.error} onRetry={() => q.refetch()} />}
      {q.data && !list.length && (
        <Empty title="No positions yet" body="This exercise needs games with engine analysis. Once a few are analyzed, positions from them appear here." />
      )}
      {list[index] && (
        <Position key={index} username={username} p={list[index]} number={index + 1} total={list.length} twin={q.data!.twin} onAnswer={setRecord} onNext={() => setIndex(index + 1)} />
      )}
      {done && (
        <Card>
          <Text style={font.title}>That’s the round.</Text>
          <Text style={[font.body, { marginTop: space(1), marginBottom: space(3) }]}>Five more come from other games.</Text>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
            <Button
              title="Play another round"
              onPress={() => {
                void q.refetch().then(() => setIndex(0));
              }}
            />
            <Button title="See your mistake library" kind="secondary" onPress={() => router.navigate('/mistakes')} />
          </View>
        </Card>
      )}
      {!!totals?.answered && <Totals r={totals} />}
      <Note>Half of the positions are ones you got wrong and half are ones you played well, so being asked doesn’t tell you which it was. Your twin has studied most of these games, so it knows you better here than in a new position.</Note>
    </Screen>
  );
}

function Position({ username, p, number, total, twin, onAnswer, onNext }: { username: string; p: PredictPosition; number: number; total: number; twin: boolean; onAnswer: (r: PredictRecord) => void; onNext: () => void }) {
  const { width } = useWindowDimensions();
  const wide = width >= 900;
  const size = wide ? Math.min(width - 640, 480) : Math.min(width - 32, 480);
  const qc = useQueryClient();
  const [picks, setPicks] = useState<Picked[]>([]);
  const send = useMutation({
    mutationFn: (m: Picked[]) => api.predictAnswer(username, { game_id: p.game_id, ply: p.ply, today: m[0].uci, original: m[1].uci, twin: m[2]?.uci ?? null }),
    onSuccess: (r) => {
      onAnswer(r.record);
      void qc.invalidateQueries({ queryKey: ['today', username] });
    },
  });
  const steps = [
    { title: 'What would you play today?', body: 'Take your time. Play the move you believe in now.' },
    { title: 'What did you play in the game?', body: 'You were here before. Play the move you think you chose then.' },
    ...(twin ? [{ title: 'What would your twin play?', body: 'It learned from your games. Play the move you think it would choose.' }] : []),
  ];
  const marks = useMarks(p.fen);
  const step = steps[picks.length];
  const r = send.data;
  const pick = (m: Picked) => {
    const next = [...picks, m];
    setPicks(next);
    if (next.length === steps.length) send.mutate(next);
  };
  return (
    <View style={{ gap: space(4), flexDirection: wide ? 'row' : 'column', alignItems: wide ? 'flex-start' : 'stretch' }}>
      {!wide && step && !r && (
        <View style={{ marginBottom: -space(1) }}>
          <Text style={font.title}>{step.title}</Text>
          <Text style={font.small}>{step.body}</Text>
        </View>
      )}
      <View style={{ gap: space(3), width: size }}>
        {r || !step ? (
          <Board fen={p.fen} size={size} orientation={p.color} lastMove={r ? null : p.last} arrows={r ? arrowsOf(r) : []} marks={marks} />
        ) : (
          <MoveBoard key={picks.length} fen={p.fen} size={size} orientation={p.color} lastMove={p.last} onMove={pick} marks={marks} />
        )}
        <PenBar marks={marks} />
      </View>
      <Card style={wide ? { flex: 1, minWidth: 280 } : undefined}>
        <Text style={font.tiny}>
          Position {number} of {total} · {p.color === 'white' ? 'White' : 'Black'} to move
        </Text>
        {r ? (
          <Reveal r={r} p={p} last={number === total} onNext={onNext} />
        ) : (
          <View style={{ gap: space(2), marginTop: space(1) }}>
            {(wide || !step) && <Text style={font.title}>{step?.title ?? (send.error ? 'That didn’t go through' : 'Comparing your answers…')}</Text>}
            {wide && step && <Text style={font.body}>{step.body}</Text>}
            {send.error && <ErrorBox error={send.error} onRetry={() => send.mutate(picks)} />}
            {picks.map((m, i) => (
              <Text key={i} style={font.small}>
                {['Today', 'In the game', 'Your twin'][i]}: <Text style={{ fontWeight: '700', color: colors.ink }}>{m.san}</Text>
              </Text>
            ))}
            {step && picks.length > 0 && (
              <View style={{ alignSelf: 'flex-start' }}>
                <Button title="Change my last answer" kind="secondary" onPress={() => setPicks(picks.slice(0, -1))} />
              </View>
            )}
          </View>
        )}
      </Card>
    </View>
  );
}

function arrowsOf(r: PredictReveal) {
  const all = [
    { uci: r.best.uci, color: ARROW.best },
    { uci: r.today.uci, color: ARROW.today },
    { uci: r.original.uci, color: ARROW.original },
    ...(r.twin ? [{ uci: r.twin.uci, color: ARROW.twin }] : []),
  ];
  // One arrow for each different move; a move several of them chose keeps the first color.
  return all.filter((a, i) => all.findIndex((b) => b.uci === a.uci) === i).map((a) => ({ from: a.uci.slice(0, 2), to: a.uci.slice(2, 4), color: a.color }));
}

const cost = (loss: number | null) => (loss === null ? '' : loss < 1 ? 'costs nothing' : `costs ${Math.round(loss)} points of win chance`);

function Reveal({ r, p, last, onNext }: { r: PredictReveal; p: PredictPosition; last: boolean; onNext: () => void }) {
  const rows = [
    { key: 'today', label: 'You, today', san: r.today.san, note: cost(r.today.loss) },
    { key: 'original', label: 'You, in the game', san: r.original.san, note: `${cost(r.original.loss)} · you guessed ${r.guess.original}${r.recalled ? ', right' : ''}` },
    ...(r.twin ? [{ key: 'twin', label: 'Your twin', san: r.twin.san, note: `${Math.round(r.twin.pct)}% likely · you guessed ${r.guess.twin}${r.twin_right ? ', right' : ''}` }] : []),
    { key: 'best', label: 'The engine', san: r.best.san, note: '' },
  ] as { key: keyof typeof ARROW; label: string; san: string; note: string }[];
  return (
    <View style={{ gap: space(3), marginTop: space(1) }}>
      <Text style={font.h2}>{r.explanation[0]}</Text>
      {r.explanation.slice(1).map((t) => (
        <Text key={t} style={font.body}>
          {t}
        </Text>
      ))}
      <View style={styles.table}>
        {rows.map((x, i) => (
          <View key={x.key} style={[styles.line, i > 0 && { borderTopWidth: 1, borderTopColor: colors.line }]}>
            <View style={[styles.dot, { backgroundColor: ARROW[x.key] }]} />
            <View style={{ flex: 1, minWidth: 0 }}>
              <Text style={[font.body, { fontWeight: '600', color: colors.ink }]}>{x.label}</Text>
              {!!x.note && <Text style={font.tiny}>{x.note}</Text>}
            </View>
            <Text style={[font.h2, { fontSize: 18 }]}>{x.san}</Text>
          </View>
        ))}
      </View>
      <Text style={font.small}>
        From your game against {r.game.opponent} on {r.game.date}
        {r.game.opening ? ` (${r.game.opening.split(':')[0]})` : ''}.
      </Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
        <Button title={last ? 'Finish' : 'Next position'} onPress={onNext} />
        {r.concept && (
          <Button
            title="Practice more like this"
            kind="secondary"
            onPress={() => router.push({ pathname: '/drill', params: { dimension: 'concept', value: r.concept!.key, title: r.concept!.title } })}
          />
        )}
        <Button title="Open the game" kind="secondary" onPress={() => router.push({ pathname: '/game', params: { id: String(p.game_id), ply: String(p.ply) } })} />
      </View>
    </View>
  );
}

function Totals({ r }: { r: PredictRecord }) {
  const cells = [
    { n: `${r.recalled} of ${r.answered}`, label: 'remembered your own move' },
    ...(r.twin_asked ? [{ n: `${r.twin_right} of ${r.twin_asked}`, label: 'predicted your twin' }] : []),
    ...(r.judged ? [{ n: `${r.better} of ${r.judged}`, label: `better move today${r.worse ? `, ${r.worse} worse` : ''}` }] : []),
  ];
  return (
    <Card title="So far">
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(5) }}>
        {cells.map((c) => (
          <View key={c.label} style={{ flexGrow: 1, minWidth: 120 }}>
            <Text style={font.title}>{c.n}</Text>
            <Text style={font.small}>{c.label}</Text>
          </View>
        ))}
      </View>
    </Card>
  );
}

const styles = StyleSheet.create({
  table: { borderWidth: 1, borderColor: colors.line, borderRadius: radius.md },
  line: { flexDirection: 'row', alignItems: 'center', gap: space(3), paddingHorizontal: space(3), paddingVertical: space(2) },
  dot: { width: 12, height: 12, borderRadius: 6 },
});
