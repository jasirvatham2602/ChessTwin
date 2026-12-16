import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import { NeedsPlayer } from '@/components/NeedsPlayer';
import { Button, Card, Chip, Empty, ErrorBox, Icon, Loading, Screen, Segmented, Tag } from '@/components/ui';
import { api } from '@/lib/api';
import { extras, type Homework, type StudentDetail } from '@/lib/api-extras';
import { hovered } from '@/lib/format';
import { usePlayer } from '@/lib/player';
import { colors, font, radius, space } from '@/lib/theme';

export default function StudentsScreen() {
  const { username } = usePlayer();
  const { id } = useLocalSearchParams<{ id?: string }>();
  if (!username) return <NeedsPlayer />;
  return id ? <One key={id} username={username} id={Number(id)} /> : <All username={username} />;
}

const open = (id: number) => router.push({ pathname: '/students', params: { id: String(id) } });

function All({ username }: { username: string }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['students', username], queryFn: () => extras.students(username) });
  const players = useQuery({ queryKey: ['players'], queryFn: api.players });
  const add = useMutation({
    mutationFn: (h: string) => extras.addStudent(username, h),
    onSuccess: (s) => {
      void qc.invalidateQueries({ queryKey: ['students', username] });
      open(s.id);
    },
  });
  const have = new Set(q.data?.map((s) => s.handle.toLowerCase()));
  const free = (players.data ?? []).filter((p) => p.handle.toLowerCase() !== username.toLowerCase() && !have.has(p.handle.toLowerCase()) && p.games_stored > 0);
  return (
    <Screen back title="Coach’s" highlight="workspace." subtitle="For anyone who teaches: see what each student gets wrong, set homework from their own games, and keep notes.">
      {q.error && <ErrorBox error={q.error} onRetry={() => q.refetch()} />}
      {q.isLoading && <Loading />}
      {q.data?.map((s) => (
        <Pressable key={s.id} onPress={() => open(s.id)} accessibilityRole="link" style={(x) => [styles.row, hovered(x) && { borderColor: colors.lineStrong }]}>
          <View style={{ flex: 1, gap: 2 }}>
            <Text style={[font.body, { fontWeight: '600' }]}>
              {s.name} {s.rating && <Text style={font.tiny}>{s.rating}</Text>}
            </Text>
            <Text style={font.small}>{s.mistakes.length ? `Most often: ${s.mistakes.map((m) => m.title.toLowerCase()).join(', ')}` : 'No analyzed mistakes yet'}</Text>
          </View>
          {s.open_homework > 0 && <Tag label={`${s.open_homework} homework open`} tone="info" />}
          <Icon name="chevron-right" color={colors.faint} />
        </Pressable>
      ))}
      {q.data?.length === 0 && <Empty title="No students yet" body="Add someone whose games you have imported." icon="users" />}
      <Card title="Add a student" icon="user-plus">
        <View style={{ gap: space(3) }}>
          <View style={styles.wrap}>
            {free.map((p) => (
              <Chip key={p.handle} label={p.display_name} active={false} onPress={() => add.mutate(p.handle)} />
            ))}
          </View>
          {add.error && <ErrorBox error={add.error} />}
          <View style={{ flexDirection: 'row' }}>
            <Button title="Import another player" kind="link" onPress={() => router.push('/prep')} />
          </View>
          <Text style={font.tiny}>Uses only their public games. Nothing is sent to them: they do the homework here, after you switch to their name in the player menu.</Text>
        </View>
      </Card>
    </Screen>
  );
}

function One({ username, id }: { username: string; id: number }) {
  const qc = useQueryClient();
  const key = ['students', username, id];
  const q = useQuery({ queryKey: key, queryFn: () => extras.student(username, id) });
  const update = (d: StudentDetail) => {
    qc.setQueryData(key, d);
    void qc.invalidateQueries({ queryKey: ['students', username], exact: true });
  };
  const again = () => qc.invalidateQueries({ queryKey: ['students', username] });
  const remove = useMutation({
    mutationFn: () => extras.removeStudent(username, id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['students', username], exact: true });
      router.navigate('/students');
    },
  });
  const [armed, arm] = useState(false);
  const d = q.data;
  const max = Math.max(...(d?.progress.map((p) => p.loss_per_move) ?? [1]), 0.1);
  return (
    <Screen back title={d?.name ?? 'Student'} subtitle={d ? `${d.rating ? `Rated ${d.rating}. ` : ''}${d.drills.mastered} positions mastered, ${d.drills.due} due for review.` : undefined}>
      {q.error && <ErrorBox error={q.error} />}
      {q.isLoading && <Loading />}
      {d && (
        <>
          <View style={styles.wrap}>
            <Button title="Compare ChessPrints" kind="secondary" onPress={() => router.push({ pathname: '/compare', params: { vs: d.handle } })} />
            <Button title="Play their twin" kind="secondary" onPress={() => router.push({ pathname: '/play', params: { vs: d.handle } })} />
          </View>
          <Assign username={username} d={d} update={update} again={again} />
          <Card title="A lesson plan for this week" icon="clipboard" subtitle="Made from their tested weak spots and most frequent mistakes.">
            {d.lesson.map((l, i) => (
              <View key={l.title} style={styles.line}>
                <Text style={[font.h2, { width: 22, color: colors.muted }]}>{i + 1}</Text>
                <View style={{ flex: 1 }}>
                  <Text style={[font.body, { fontWeight: '600' }]}>{l.title}</Text>
                  <Text style={font.small}>{l.text}</Text>
                </View>
              </View>
            ))}
            {!d.lesson.length && <Text style={font.small}>More of their games need engine analysis first.</Text>}
          </Card>
          <Notes username={username} d={d} update={update} again={again} />
          {d.progress.length > 1 && (
            <Card title="Progress" icon="trending-down" subtitle="Win chance given away per move in analyzed games, by month. Shorter is better.">
              {d.progress.map((p) => (
                <View key={p.month} style={{ flexDirection: 'row', alignItems: 'center', gap: space(3), paddingVertical: 5 }}>
                  <Text style={[font.small, { width: 64 }]}>{p.month}</Text>
                  <View style={{ flex: 1, height: 10, borderRadius: 5, backgroundColor: colors.neutralSoft }}>
                    <View style={{ height: 10, borderRadius: 5, width: `${(100 * p.loss_per_move) / max}%`, backgroundColor: colors.accent }} />
                  </View>
                  <Text style={[font.small, { width: 130, color: colors.ink }]}>
                    {p.loss_per_move} · {p.games} {p.games === 1 ? 'game' : 'games'}
                  </Text>
                </View>
              ))}
            </Card>
          )}
          <View style={{ flexDirection: 'row' }}>
            <Button title={armed ? 'Yes, remove, with homework and notes' : 'Remove student'} kind="secondary" icon="user-minus" onPress={() => (armed ? remove.mutate() : arm(true))} />
          </View>
        </>
      )}
    </Screen>
  );
}

interface PartProps {
  username: string;
  d: StudentDetail;
  update: (d: StudentDetail) => void;
  again: () => void;
}

function Assign({ username, d, update, again }: PartProps) {
  const [concept, setConcept] = useState(d.all_mistakes[0]?.key);
  const [count, setCount] = useState('5');
  const [due, setDue] = useState('7');
  const go = useMutation({
    mutationFn: () => extras.assign(username, d.id, { concept: concept!, count: Number(count), due: due === '0' ? null : new Date(Date.now() + Number(due) * 86_400_000).toISOString().slice(0, 10) }),
    onSuccess: update,
  });
  const drop = useMutation({ mutationFn: (i: number) => extras.unassign(username, d.id, i), onSuccess: again });
  return (
    <Card title="Homework" icon="check-square" subtitle="Positions from their own games.">
      <View style={{ gap: space(4) }}>
        {d.homework.map((h) => (
          <View key={h.id} style={styles.line}>
            <View style={{ flex: 1 }}>
              <HomeworkText h={h} />
            </View>
            <Tag label={h.complete ? 'Done' : h.late ? 'Late' : 'Open'} tone={h.complete ? 'good' : h.late ? 'warn' : 'info'} />
            <Button title="Remove" kind="secondary" onPress={() => drop.mutate(h.id)} />
          </View>
        ))}
        {d.all_mistakes.length > 0 && concept && (
          <View style={{ gap: space(3) }}>
            <View style={styles.wrap}>
              {d.all_mistakes.map((m) => (
                <Chip key={m.key} label={`${m.title} (${m.count})`} active={m.key === concept} onPress={() => setConcept(m.key)} />
              ))}
            </View>
            <Segmented options={['3', '5', '10'].map((v) => ({ value: v, label: `${v} positions` }))} value={count} onChange={setCount} />
            <Segmented
              options={[
                { value: '3', label: 'Due in 3 days' },
                { value: '7', label: 'In a week' },
                { value: '0', label: 'No date' },
              ]}
              value={due}
              onChange={setDue}
            />
            <View style={{ flexDirection: 'row' }}>
              <Button title="Set homework" icon="plus" onPress={() => go.mutate()} disabled={go.isPending} />
            </View>
          </View>
        )}
        {go.error && <ErrorBox error={go.error} />}
      </View>
    </Card>
  );
}

function HomeworkText({ h }: { h: Homework }) {
  return (
    <>
      <Text style={[font.body, { fontWeight: '600' }]}>{h.title}</Text>
      <Text style={font.small}>
        {h.done} of {h.count} tried, {h.solved} solved{h.due ? ` · due ${h.due}` : ''}
      </Text>
    </>
  );
}

function Notes({ username, d, update, again }: PartProps) {
  const [text, setText] = useState('');
  const [game, setGame] = useState<number | null>(null);
  const games = useQuery({ queryKey: ['games', d.handle, 'recent'], queryFn: () => api.games(d.handle, { limit: 6 }) });
  const add = useMutation({
    mutationFn: () => extras.note(username, d.id, { text, game_id: game }),
    onSuccess: (x) => {
      setText('');
      setGame(null);
      update(x);
    },
  });
  const drop = useMutation({ mutationFn: (i: number) => extras.removeNote(username, d.id, i), onSuccess: again });
  return (
    <Card title="Notes" icon="edit-3">
      <View style={{ gap: space(3) }}>
        {d.notes.map((n) => (
          <View key={n.id} style={styles.line}>
            <View style={{ flex: 1, gap: 2 }}>
              <Text style={font.body}>{n.text}</Text>
              <Text style={font.tiny}>
                {n.created_at.slice(0, 10)}
                {n.game ? ` · ${n.game}` : ''}
              </Text>
            </View>
            <Button title="Delete" kind="secondary" onPress={() => drop.mutate(n.id)} />
          </View>
        ))}
        <TextInput value={text} onChangeText={setText} multiline maxLength={2000} placeholder="What did you notice? What should they try next?" placeholderTextColor={colors.faint} style={styles.input} accessibilityLabel="New note" />
        {!!games.data?.items.length && (
          <View style={styles.wrap}>
            <Text style={[font.small, { alignSelf: 'center' }]}>About a game:</Text>
            {games.data.items.map((g) => (
              <Chip key={g.id} label={`vs ${g.opp_name}`} active={game === g.id} onPress={() => setGame(game === g.id ? null : g.id)} />
            ))}
          </View>
        )}
        <View style={{ flexDirection: 'row' }}>
          <Button title="Save note" onPress={() => add.mutate()} disabled={!text.trim() || add.isPending} />
        </View>
        {add.error && <ErrorBox error={add.error} />}
      </View>
    </Card>
  );
}

const styles = StyleSheet.create({
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space(2) },
  row: { flexDirection: 'row', alignItems: 'center', gap: space(3), padding: space(4), borderRadius: radius.lg, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.card },
  line: { flexDirection: 'row', alignItems: 'center', gap: space(3), borderTopWidth: 1, borderTopColor: colors.line, paddingVertical: space(3) },
  input: { ...font.body, minHeight: 84, borderWidth: 1, borderColor: colors.line, borderRadius: radius.md, padding: space(3), backgroundColor: colors.bg, textAlignVertical: 'top' },
});
