import { useMutation, useQueryClient } from '@tanstack/react-query';
import { router, Stack, useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { Platform, Text, View } from 'react-native';

import { clearGoogleProblem, googleProblem } from '@/components/SignIn';
import { Field, RecoveryCode } from '@/components/account-ui';
import { BringIn } from '@/components/MoveData';
import { Button, Card, ErrorBox, Note, Screen } from '@/components/ui';
import { useAccount } from '@/lib/account';
import { api } from '@/lib/api';
import { forgetAccount } from '@/lib/storage';
import { colors, font, space } from '@/lib/theme';

export default function Account() {
  const { user, session, refresh, signOut, signedOut } = useAccount();
  const [linkProblem] = useState(googleProblem);
  useEffect(clearGoogleProblem, []);
  const out = useMutation({ mutationFn: signOut });
  const qc = useQueryClient();
  const { welcome } = useLocalSearchParams<{ welcome?: string }>();
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [codePw, setCodePw] = useState('');
  const [linkPw, setLinkPw] = useState('');
  const [oldPw, setOldPw] = useState('');
  const [delPw, setDelPw] = useState('');
  const [delName, setDelName] = useState('');

  const password = useMutation({
    mutationFn: () => api.setPassword(next, current || undefined),
    onSuccess: async () => {
      setCurrent('');
      setNext('');
      await refresh();
    },
  });
  const code = useMutation({ mutationFn: () => api.newRecoveryCode(codePw || undefined), onSuccess: () => setCodePw('') });
  const link = useMutation({ mutationFn: () => api.googleStart({ link: true, password: linkPw }), onSuccess: (r) => window.location.assign(r.url) });
  const unlink = useMutation({
    mutationFn: () => api.unlinkGoogle(linkPw),
    onSuccess: async () => {
      setLinkPw('');
      await refresh();
    },
  });
  const claim = useMutation({
    mutationFn: () => api.claim(oldPw),
    onSuccess: async () => {
      setOldPw('');
      await qc.invalidateQueries({ queryKey: ['players'] });
      await refresh();
    },
  });
  const everywhere = useMutation({ mutationFn: api.signOutEverywhere, onSuccess: signedOut });
  const del = useMutation({ mutationFn: () => api.deleteAccount(delName, delPw || undefined), onSuccess: () => (forgetAccount(user?.username ?? ''), signedOut()) });

  if (!user) {
    return (
      <Screen topBar={false} back title="Account">
        <Note>
          <Text>This server doesn't use accounts.</Text>
        </Note>
      </Screen>
    );
  }
  return (
    <Screen wide={false} topBar={false} back>
      <Stack.Screen options={{ title: 'Account' }} />
      {welcome && (
        <Note>
          <Text>
            Welcome! Your username is <Text style={{ fontWeight: '700', color: colors.ink }}>{user.username}</Text>. Sign in with Google any time.
          </Text>
        </Note>
      )}
      <Card title={user.username} subtitle={[user.has_password && 'Password', user.has_google && 'Google'].filter(Boolean).join(' and ') + ' sign-in'}>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
          {session.owner && <Button title="People and numbers" icon="bar-chart-2" onPress={() => router.push('/stats')} />}
          <Button title="Sign out" icon="log-out" kind="secondary" onPress={() => out.mutate()} disabled={out.isPending} />
          <Button title="Sign out everywhere" kind="secondary" onPress={() => everywhere.mutate()} disabled={everywhere.isPending} />
        </View>
        {(out.error || everywhere.error || linkProblem) && <ErrorBox error={out.error || everywhere.error || linkProblem} />}
      </Card>

      {(session.claimable || claim.isSuccess) && (
        <Card title="Players from before accounts" subtitle="Players imported before this site had accounts. Enter the old site password to move them to your account.">
          <View style={{ gap: space(4) }}>
            {claim.data ? (
              <Text style={[font.small, { color: colors.good }]}>
                {claim.data.claimed === 1 ? '1 player is' : `${claim.data.claimed} players are`} now yours. You'll find them in the player menu.
              </Text>
            ) : (
              <>
                <Field label="Old site password" value={oldPw} onChangeText={setOldPw} secret autoComplete="off" />
                <Button title={claim.isPending ? 'Moving…' : 'Move them to my account'} kind="secondary" onPress={() => claim.mutate()} disabled={!oldPw || claim.isPending} />
              </>
            )}
            {claim.error && <ErrorBox error={claim.error} />}
          </View>
        </Card>
      )}

      <BringIn />

      <Card title={user.has_password ? 'Change password' : 'Add a password'} subtitle="Signs you out on your other devices.">
        <View style={{ gap: space(4) }}>
          {user.has_password && <Field label="Current password" value={current} onChangeText={setCurrent} secret autoComplete="current-password" />}
          <Field label="New password" value={next} onChangeText={setNext} secret hint="10 characters or more." autoComplete="new-password" />
          <Button title={password.isPending ? 'Saving…' : 'Save password'} onPress={() => password.mutate()} disabled={!next || (user.has_password && !current) || password.isPending} />
          {password.isSuccess && <Text style={[font.small, { color: colors.good }]}>Saved.</Text>}
          {password.error && <ErrorBox error={password.error} />}
        </View>
      </Card>

      {user.has_password && (user.has_google || (session.google && Platform.OS === 'web')) && (
        <Card
          title={user.has_google ? 'Unlink Google' : 'Link Google'}
          subtitle={user.has_google ? 'You will sign in with your password only.' : 'Sign in with Google as well as your password.'}
        >
          <View style={{ gap: space(4) }}>
            <Field label="Password" value={linkPw} onChangeText={setLinkPw} secret autoComplete="current-password" />
            <Button
              title={user.has_google ? 'Unlink Google' : 'Continue with Google'}
              kind="secondary"
              onPress={() => (user.has_google ? unlink.mutate() : link.mutate())}
              disabled={!linkPw || link.isPending || unlink.isPending}
            />
            {(link.error || unlink.error) && <ErrorBox error={link.error || unlink.error} />}
          </View>
        </Card>
      )}

      <Card title="Recovery code" subtitle="Gets you back in if you forget your password. A new one replaces the old one.">
        {code.data ? (
          <RecoveryCode code={code.data.recovery_code} />
        ) : (
          <View style={{ gap: space(4) }}>
            {user.has_password && <Field label="Password" value={codePw} onChangeText={setCodePw} secret autoComplete="current-password" />}
            <Button title="Make a new code" kind="secondary" onPress={() => code.mutate()} disabled={(user.has_password && !codePw) || code.isPending} />
            {code.error && <ErrorBox error={code.error} />}
          </View>
        )}
      </Card>

      <Card title="Delete account" subtitle="Deletes your account, players, games, drills, twins and chats, here and in the server's backups. It can't be undone.">
        <View style={{ gap: space(4) }}>
          <Field label={`Type ${user.username} to confirm`} value={delName} onChangeText={setDelName} autoComplete="off" />
          {user.has_password && <Field label="Password" value={delPw} onChangeText={setDelPw} secret autoComplete="current-password" />}
          <Button
            title={del.isPending ? 'Deleting…' : 'Delete my account'}
            kind="secondary"
            icon="trash-2"
            onPress={() => del.mutate()}
            disabled={delName.trim().toLowerCase() !== user.username || (user.has_password && !delPw) || del.isPending}
          />
          {del.error && <ErrorBox error={del.error} />}
        </View>
      </Card>
    </Screen>
  );
}
