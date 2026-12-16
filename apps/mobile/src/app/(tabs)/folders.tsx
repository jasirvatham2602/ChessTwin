import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useState } from 'react';
import { Platform, Share, StyleSheet, Text, TextInput, View, type TextInputProps } from 'react-native';

import { NeedsPlayer } from '@/components/NeedsPlayer';
import { Button, Card, Empty, ErrorBox, Loading, Screen, Segmented } from '@/components/ui';
import { handleFor, type Platform as Site } from '@/lib/api';
import { extras, type Folder, type FolderBody, type FolderOpponent } from '@/lib/api-extras';
import { usePlayer } from '@/lib/player';
import { colors, font, radius, space } from '@/lib/theme';

const EMPTY: FolderBody = { name: '', date: null, notes: '', opponents: [] };

export default function FoldersScreen() {
  const { username } = usePlayer();
  const q = useQuery({ queryKey: ['folders', username], queryFn: () => extras.folders(username!), enabled: !!username });
  const [edit, setEdit] = useState<Folder | 'new'>();
  if (!username) return <NeedsPlayer />;
  return (
    <Screen title="Tournament" highlight="folders." subtitle="One place for each event: who you may face, the lines you want to remember, and a summary to take along.">
      {edit ? (
        <Editor key={edit === 'new' ? 'new' : edit.id} username={username} folder={edit === 'new' ? null : edit} close={() => setEdit(undefined)} />
      ) : (
        <>
          <View style={{ flexDirection: 'row' }}>
            <Button title="New folder" icon="plus" onPress={() => setEdit('new')} />
          </View>
          {q.error && <ErrorBox error={q.error} onRetry={() => q.refetch()} />}
          {q.isLoading && <Loading />}
          {q.data?.length === 0 && <Empty title="No folders yet" body="Make one for your next tournament or club night." icon="folder" />}
          {q.data?.map((f) => <FolderCard key={f.id} username={username} f={f} edit={() => setEdit(f)} />)}
        </>
      )}
    </Screen>
  );
}

async function save(name: string, text: string) {
  if (Platform.OS !== 'web') return void (await Share.share({ message: text }));
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([text], { type: 'text/markdown' }));
  a.download = `${name.replace(/[^\p{L}\p{N} _-]/gu, '').trim() || 'Tournament'}.md`;
  a.click();
  URL.revokeObjectURL(a.href);
}

function FolderCard({ username, f, edit }: { username: string; f: Folder; edit: () => void }) {
  const qc = useQueryClient();
  const [armed, arm] = useState(false);
  const get = useMutation({ mutationFn: () => extras.folderSummary(username, f.id), onSuccess: (r) => save(f.name, r.markdown) });
  const del = useMutation({ mutationFn: () => extras.deleteFolder(username, f.id), onSuccess: () => qc.invalidateQueries({ queryKey: ['folders', username] }) });
  return (
    <Card title={f.name} subtitle={f.date ?? undefined} icon="folder">
      <View style={{ gap: space(3) }}>
        {!!f.notes && <Text style={font.body}>{f.notes}</Text>}
        {f.opponents.map((o) => (
          <View key={o.handle} style={styles.opp}>
            <View style={{ flex: 1, minWidth: 200, gap: 2 }}>
              <Text style={[font.body, { fontWeight: '600' }]}>{o.name}</Text>
              {!!o.note && <Text style={font.small}>{o.note}</Text>}
              {!!o.surprise && <Text style={font.small}>Surprise: {o.surprise}</Text>}
              {o.lines.map((l) => (
                <Text key={l} style={font.mono}>
                  {l}
                </Text>
              ))}
            </View>
            <View style={{ flexDirection: 'row', gap: space(2) }}>
              <Button title={o.imported ? 'Prepare' : 'Import and prepare'} kind="secondary" onPress={() => router.push({ pathname: '/prep', params: { vs: o.handle } })} />
              {o.imported && <Button title="Practice game" kind="secondary" onPress={() => router.push({ pathname: '/play', params: { vs: o.handle } })} />}
            </View>
          </View>
        ))}
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
          <Button title="Edit" icon="edit-2" onPress={edit} />
          <Button title={get.isPending ? 'Writing…' : 'Download summary'} kind="secondary" icon="download" onPress={() => get.mutate()} disabled={get.isPending} />
          <Button title={armed ? 'Yes, delete it' : 'Delete'} kind="secondary" icon="trash-2" onPress={() => (armed ? del.mutate() : arm(true))} disabled={del.isPending} />
        </View>
        {(get.error || del.error) && <ErrorBox error={get.error ?? del.error} />}
      </View>
    </Card>
  );
}

function Field({ label, ...p }: TextInputProps & { label: string }) {
  return (
    <View style={{ gap: space(1), flexGrow: 1 }}>
      <Text style={[font.small, { fontWeight: '600', color: colors.ink }]}>{label}</Text>
      <TextInput {...p} accessibilityLabel={label} placeholderTextColor={colors.faint} style={[styles.input, p.multiline && { minHeight: 84, textAlignVertical: 'top' }]} />
    </View>
  );
}

function Editor({ username, folder, close }: { username: string; folder: Folder | null; close: () => void }) {
  const qc = useQueryClient();
  const [b, set] = useState<FolderBody>(folder ?? EMPTY);
  const [text, setText] = useState<Record<string, string>>(Object.fromEntries((folder?.opponents ?? []).map((o) => [o.handle, o.lines.join('\n')])));
  const [site, setSite] = useState<Site>('chesscom');
  const [name, setName] = useState('');
  const opp = (h: string, change: Partial<FolderOpponent>) => set({ ...b, opponents: b.opponents.map((o) => (o.handle === h ? { ...o, ...change } : o)) });
  const add = () => {
    const h = handleFor(site, name.trim()).toLowerCase();
    if (name.trim() && !b.opponents.some((o) => o.handle === h)) set({ ...b, opponents: [...b.opponents, { handle: h, note: '', surprise: '', lines: [] }] });
    setName('');
  };
  const go = useMutation({
    mutationFn: () =>
      extras.saveFolder(
        username,
        { name: b.name.trim() || 'Tournament', date: b.date || null, notes: b.notes, opponents: b.opponents.map((o) => ({ handle: o.handle, note: o.note, surprise: o.surprise, lines: (text[o.handle] ?? '').split('\n').filter((l) => l.trim()) })) },
        folder?.id,
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['folders', username] });
      close();
    },
  });
  return (
    <>
      <Card title={folder ? 'Edit folder' : 'New folder'}>
        <View style={{ gap: space(3) }}>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(3) }}>
            <Field label="Name" value={b.name} onChangeText={(v) => set({ ...b, name: v })} placeholder="Michigan Open" maxLength={80} />
            <Field label="Date" value={b.date ?? ''} onChangeText={(v) => set({ ...b, date: v })} placeholder="2027-01-16" maxLength={10} />
          </View>
          <Field label="Notes" multiline value={b.notes} onChangeText={(v) => set({ ...b, notes: v })} placeholder="Time control, round times, what to bring…" maxLength={5000} />
        </View>
      </Card>
      {b.opponents.map((o) => (
        <Card key={o.handle} title={o.name ?? o.handle.replace(/^chesscom:/, '')} right={<Button title="Remove" kind="secondary" onPress={() => set({ ...b, opponents: b.opponents.filter((x) => x.handle !== o.handle) })} />}>
          <View style={{ gap: space(3) }}>
            <Field label="Notes" multiline value={o.note} onChangeText={(v) => opp(o.handle, { note: v })} maxLength={2000} />
            <Field label="Opening surprise" value={o.surprise} onChangeText={(v) => opp(o.handle, { surprise: v })} maxLength={500} />
            <Field label="Lines to remember, one per row" multiline value={text[o.handle] ?? ''} onChangeText={(v) => setText({ ...text, [o.handle]: v })} placeholder="1. d4 Nf6 2. c4 e6 3. g3" autoCapitalize="none" autoCorrect={false} />
          </View>
        </Card>
      ))}
      <Card title="Add an opponent">
        <View style={{ gap: space(3) }}>
          <Segmented
            options={[
              { label: 'Chess.com', value: 'chesscom' as Site },
              { label: 'Lichess', value: 'lichess' as Site },
            ]}
            value={site}
            onChange={setSite}
          />
          <View style={{ flexDirection: 'row', gap: space(2), alignItems: 'flex-end' }}>
            <Field label="Username" value={name} onChangeText={setName} onSubmitEditing={add} autoCapitalize="none" autoCorrect={false} />
            <Button title="Add" onPress={add} disabled={!name.trim()} />
          </View>
        </View>
      </Card>
      {go.error && <ErrorBox error={go.error} />}
      <View style={{ flexDirection: 'row', gap: space(2) }}>
        <Button title={go.isPending ? 'Saving…' : 'Save folder'} icon="check" onPress={() => go.mutate()} disabled={go.isPending} />
        <Button title="Cancel" kind="secondary" onPress={close} />
      </View>
    </>
  );
}

const styles = StyleSheet.create({
  input: { ...font.body, borderWidth: 1, borderColor: colors.line, borderRadius: radius.md, padding: space(3), backgroundColor: colors.bg },
  opp: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: space(3), borderTopWidth: 1, borderTopColor: colors.line, paddingTop: space(3) },
});
