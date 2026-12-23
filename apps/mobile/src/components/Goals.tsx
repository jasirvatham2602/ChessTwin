import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import { api } from '@/lib/api';
import { colors, font, radius, sans, space } from '@/lib/theme';

import { Button, Card, Icon } from './ui';

/** What the player wants the coach to keep in mind. They write it, they see it, they delete it. */
export function Goals({ username }: { username: string }) {
  const qc = useQueryClient();
  const key = ['goals', username];
  const goals = useQuery({ queryKey: key, queryFn: () => api.goals(username) }).data ?? [];
  const [draft, setDraft] = useState('');
  const refresh = () => qc.invalidateQueries({ queryKey: key });
  const add = useMutation({
    mutationFn: (t: string) => api.addGoal(username, t),
    onSuccess: () => {
      setDraft('');
      void refresh();
    },
  });
  const remove = useMutation({ mutationFn: (id: number) => api.deleteGoal(username, id), onSuccess: refresh });
  const submit = () => draft.trim().length >= 3 && add.mutate(draft.trim());
  return (
    <Card title="Your goals" icon="flag" subtitle="The coach keeps these in mind in every chat.">
      <View style={{ gap: space(2) }}>
        {goals.map((g) => (
          <View key={g.id} style={styles.goal}>
            <Text style={[font.body, { flex: 1, color: colors.ink }]}>{g.text}</Text>
            <Pressable onPress={() => remove.mutate(g.id)} accessibilityRole="button" accessibilityLabel={`Delete goal: ${g.text}`} style={styles.delete}>
              <Icon name="x" size={16} color={colors.muted} />
            </Pressable>
          </View>
        ))}
        <View style={{ flexDirection: 'row', gap: space(2) }}>
          <TextInput
            value={draft}
            onChangeText={setDraft}
            onSubmitEditing={submit}
            placeholder={goals.length ? 'Another goal' : 'Stop losing on time in blitz'}
            placeholderTextColor={colors.faint}
            accessibilityLabel="New goal"
            maxLength={200}
            style={styles.input}
          />
          <Button title="Add" kind="secondary" disabled={draft.trim().length < 3 || add.isPending} onPress={submit} />
        </View>
        {(add.error || remove.error) && <Text style={[font.small, { color: colors.bad }]}>{String((add.error ?? remove.error)!.message)}</Text>}
      </View>
    </Card>
  );
}

const styles = StyleSheet.create({
  goal: { flexDirection: 'row', alignItems: 'center', gap: space(2), paddingLeft: space(3), borderRadius: radius.md, backgroundColor: colors.limeSoft },
  delete: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center' },
  input: { flex: 1, minWidth: 0, minHeight: 44, paddingHorizontal: space(3), borderRadius: radius.md, borderWidth: 1, borderColor: colors.line, fontFamily: sans, fontSize: 16, color: colors.ink, backgroundColor: colors.bg },
});
