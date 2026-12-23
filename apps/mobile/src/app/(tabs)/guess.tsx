import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useState } from 'react';
import { Text, useWindowDimensions, View } from 'react-native';

import { GuessRounds } from '@/components/GuessRounds';
import { NeedsPlayer } from '@/components/NeedsPlayer';
import { Big, Input, PhoneHeader } from '@/components/social-ui';
import { Button, Card, ErrorBox, Loading, Screen } from '@/components/ui';
import { social, type GuessState } from '@/lib/api-social';
import { linkTo, onlyHere, shareLink } from '@/lib/links';
import { goBack } from '@/lib/nav';
import { usePlayer } from '@/lib/player';
import { colors, font, space, WIDE } from '@/lib/theme';

export default function GuessScreen() {
  const { username } = usePlayer();
  if (!username) return <NeedsPlayer />;
  return <Guess key={username} username={username} />;
}

function Guess({ username }: { username: string }) {
  const qc = useQueryClient();
  const key = ['guess', username];
  const q = useQuery({ queryKey: key, queryFn: () => social.guess(username), refetchInterval: (x) => (x.state.data?.work?.state === 'running' ? 2000 : false) });
  const make = useMutation({ mutationFn: () => social.makeGuess(username), onSuccess: () => q.refetch() });
  const [playing, setPlaying] = useState<number | null>(null); // the set being played
  const d = q.data;
  const building = make.isPending || d?.work?.state === 'running';
  const set = d?.set;
  const on = set && playing === set.id && !building;
  const phone = useWindowDimensions().width < WIDE;
  if (on)
    return (
      <Screen topBar={!phone} sections={!phone}>
        <GuessRounds
          key={set.id}
          rounds={set.rounds}
          name="you"
          everyone={d?.others}
          check={(r, p) => social.checkOwn(username, set.id, r, p)}
          send={(p) => social.answerOwn(username, set.id, p)}
          onClose={() => setPlaying(null)}
          after={(r) => (
            <View style={{ gap: space(2.5) }}>
              <Big title="Send this set to a friend" icon="share" onPress={() => setPlaying(null)} />
              <View style={{ flexDirection: 'row', gap: space(2.5) }}>
                <Big row title="New set" icon="film" kind="line" onPress={() => (setPlaying(null), make.mutate())} />
                {r.games && <Big row title="Open game 1" icon="book-open" kind="line" onPress={() => router.push({ pathname: '/game', params: { id: String(r.games![0].game_id), ply: String(r.games![0].ply) } })} />}
              </View>
            </View>
          )}
        />
      </Screen>
    );
  return (
    <Screen topBar={!phone} sections={!phone}>
      <View style={{ width: '100%', maxWidth: 440, alignSelf: 'center', gap: space(4) }}>
        <PhoneHeader title="Guess the human" onBack={() => goBack('/guess')} menu={set ? [{ label: 'Make a new set', icon: 'film', onPress: () => make.mutate() }] : undefined} />
        <View style={{ gap: space(1) }}>
          <Text style={[font.display, { fontSize: 38, lineHeight: 43, textAlign: 'center' }]} accessibilityRole="header">
            Which one is you?
          </Text>
          <Text style={[font.body, { color: colors.muted, textAlign: 'center' }]}>Five rounds. Two clips from the same position: in one you play, in the other your twin does.</Text>
        </View>
        {q.isLoading && <Loading />}
        {q.error && <ErrorBox error={q.error} onRetry={() => q.refetch()} />}
        {building && (
          <Card>
            <Loading label="Training a separate twin and filming its clips. This takes a minute or two." />
            <Text style={[font.small, { textAlign: 'center' }]}>You can leave this page; it carries on.</Text>
          </Card>
        )}
        {!building && d?.work?.state === 'error' && <ErrorBox error={d.work.error} onRetry={() => make.mutate()} />}
        {make.error && <ErrorBox error={make.error} />}
        {d && !building && <Big title={set ? 'Play' : 'Make my first set'} icon={set ? 'play' : 'film'} onPress={() => (set ? setPlaying(set.id) : make.mutate())} />}
        {set && !building && d && <ShareSet username={username} d={d} set={set} onChange={(x) => qc.setQueryData(key, x)} />}
        {d && d.others.guesses > 0 && (
          <Text style={[font.small, { textAlign: 'center' }]}>
            Your twin has fooled friends in {d.others.fooled} of {d.others.guesses} guesses.{d.others.guesses < 500 ? ' That is too few to say how good it is.' : ' At half, nobody can tell you apart.'}
          </Text>
        )}
        <Text style={[font.tiny, { textAlign: 'center' }]}>The twin in the clips never studied the games they come from, so it can’t simply remember your moves.</Text>
      </View>
    </Screen>
  );
}

function ShareSet({ username, d, set, onChange }: { username: string; d: GuessState; set: NonNullable<GuessState['set']>; onChange: (d: GuessState) => void }) {
  const [name, setName] = useState(set.nickname);
  const [said, setSaid] = useState<string | null>(null);
  const go = useMutation({ mutationFn: (on: boolean) => social.shareGuess(username, set.id, on, name.trim() || undefined), onSuccess: onChange });
  const link = linkTo(`/g/${set.code}`);
  return (
    <Card title="Send this set to a friend" icon="share-2" subtitle="They see the clips and the name you choose. Nothing else about your games.">
      <View style={{ gap: space(3) }}>
        {!d.proof.ok ? (
          <View style={{ gap: space(2) }}>
            <Text style={font.body}>{d.proof.code ? 'First show that this account is yours, on the Challenge page.' : d.proof.why}</Text>
            {d.proof.code && <Button title="Go there" kind="secondary" onPress={() => router.navigate('/challenge')} />}
          </View>
        ) : set.active ? (
          <>
            {onlyHere() && <Text style={[font.small, { color: colors.warn }]}>This copy runs on your own computer, so the link opens only here.</Text>}
            <Text selectable style={font.mono}>{link}</Text>
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
              <Button title={said ?? 'Share link'} icon="share-2" onPress={() => void shareLink(link, `Can you tell ${set.nickname} from the twin?`).then((r) => r !== 'cancelled' && setSaid(r === 'copied' ? 'Copied' : 'Shared')).catch(() => setSaid('Select the link and copy it'))} />
              <Button title="Turn off" kind="secondary" icon="power" onPress={() => go.mutate(false)} />
            </View>
          </>
        ) : (
          <>
            <Input label="Name friends see" placeholder="First name or nickname" value={name} onChangeText={setName} maxLength={24} />
            <Button title="Make a link" icon="link" disabled={go.isPending || !name.trim()} onPress={() => go.mutate(true)} />
          </>
        )}
        {go.error && <ErrorBox error={go.error} />}
      </View>
    </Card>
  );
}
