import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Platform, Text, View } from 'react-native';

import { social, type Moved } from '@/lib/api-social';
import { usePlayer } from '@/lib/player';
import { colors, font, space } from '@/lib/theme';

import { Button, Card, ErrorBox } from './ui';

const WEB = Platform.OS === 'web';

/** On a copy without accounts: everything that exists only here, as one file. */
export function TakeAway() {
  const { username } = usePlayer();
  const go = useMutation({
    mutationFn: async () => {
      const file = await social.export(username!);
      const a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob([JSON.stringify(file)], { type: 'application/json' }));
      a.download = `chesstwin-${username!.replace(/[^a-z0-9]+/gi, '-')}.json`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 10_000);
    },
  });
  if (!WEB || !username) return null;
  return (
    <Card title="Move to your account" icon="upload" subtitle="Saves your games against twins, drills, goals, coach chats, folders and drawings as one file. Then open your public ChessTwin site, sign in, and add the file under Account.">
      <View style={{ gap: space(3) }}>
        <Button title={go.isPending ? 'Collecting…' : 'Export from this Mac'} icon="download" kind="secondary" disabled={go.isPending} onPress={() => go.mutate()} />
        {go.isSuccess && <Text style={[font.small, { color: colors.good }]}>Saved to your downloads. Nothing was removed here.</Text>}
        {go.error && <ErrorBox error={go.error} />}
      </View>
    </Card>
  );
}

const NAMES: Record<keyof Moved['added'], [string, string]> = {
  twin_games: ['game against twins', 'games against twins'],
  drills: ['drill', 'drills'],
  predictions: ['prediction', 'predictions'],
  endgames: ['endgame', 'endgames'],
  goals: ['goal', 'goals'],
  chats: ['coach chat', 'coach chats'],
  folders: ['tournament folder', 'tournament folders'],
  drawings: ['drawing', 'drawings'],
};

/** On an account: adds that file to the same player here. */
export function BringIn() {
  const qc = useQueryClient();
  const { username } = usePlayer();
  const go = useMutation({
    mutationFn: async (file: File) => {
      let data;
      try {
        data = JSON.parse(await file.text());
      } catch {
        data = null;
      }
      if (data?.chesstwin !== 1) throw new Error('That isn’t a file that ChessTwin exported.');
      return social.restore(username!, data);
    },
    onSuccess: () => qc.invalidateQueries(),
  });
  if (!WEB || !username) return null;
  const pick = () => {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = 'application/json,.json';
    input.onchange = () => input.files?.[0] && go.mutate(input.files[0]);
    input.click();
  };
  const r = go.data;
  const got = r ? (Object.keys(NAMES) as (keyof Moved['added'])[]).filter((k) => r.added[k]).map((k) => `${r.added[k]} ${NAMES[k][r.added[k] === 1 ? 0 : 1]}`) : [];
  return (
    <Card title="Bring in your data from a Mac" icon="download" subtitle="Import your Chess.com or Lichess games here first. Then choose the file you exported from ChessTwin on your Mac.">
      <View style={{ gap: space(3) }}>
        <Button title={go.isPending ? 'Adding…' : 'Choose the file'} kind="secondary" icon="file" disabled={go.isPending} onPress={pick} />
        {r && (
          <Text style={[font.small, { color: colors.good }]}>
            {got.length ? `Added ${got.join(', ')}.` : 'Everything in this file was already here.'}
            {r.missing ? ` ${r.missing} more belong to games that aren’t imported here yet. Import those games, then choose the file again.` : ''}
          </Text>
        )}
        {go.error && <ErrorBox error={go.error} />}
      </View>
    </Card>
  );
}
