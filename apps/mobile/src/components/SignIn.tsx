import { useMutation } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import Svg, { Path } from 'react-native-svg';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Field, RecoveryCode } from '@/components/account-ui';
import { Logo, Wordmark } from '@/components/Logo';
import { Button, Card, ErrorBox, Icon, Segmented } from '@/components/ui';
import { api, type Session } from '@/lib/api';
import { GOOGLE_IN_APP, googleInApp, NEEDS_BUILD } from '@/lib/google-app';
import { colors, font, radius, space, sans } from '@/lib/theme';
import { cameFrom, useOpened } from '@/lib/usage';

type Mode = 'in' | 'up' | 'recover';

const GOOGLE_PROBLEMS: Record<string, string> = {
  invite: 'No account uses that Google login yet. Create one here with an invite code, then choose Google.',
  linked_elsewhere: 'That Google login already belongs to another account here.',
  cancelled: 'Google sign-in was cancelled.',
  failed: "Google sign-in didn't work. Please try again.",
  full: "This server isn't taking new accounts right now. Try again tomorrow.",
  off: "Google sign-in isn't set up on this server.",
};

/** What went wrong with Google, if we just came back from there. Removed from the address so it shows once. */
export function googleProblem(): string | null {
  if (Platform.OS !== 'web') return null;
  const url = new URL(window.location.href);
  const code = url.searchParams.get('sign_in_error');
  return code ? (GOOGLE_PROBLEMS[code] ?? GOOGLE_PROBLEMS.failed) : null;
}

export function clearGoogleProblem() {
  if (Platform.OS !== 'web') return;
  const url = new URL(window.location.href);
  if (!url.searchParams.has('sign_in_error')) return;
  url.searchParams.delete('sign_in_error');
  window.history.replaceState(window.history.state, '', url.pathname + url.search + url.hash);
}

export function SignIn({ session, onHold, onDone }: { session: Session; onHold: () => void; onDone: () => Promise<void> }) {
  const insets = useSafeAreaInsets();
  const [mode, setMode] = useState<Mode>('in');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [invite, setInvite] = useState('');
  const [code, setCode] = useState('');
  const [problem, setProblem] = useState(googleProblem);
  const [recovery, setRecovery] = useState<string | null>(null);

  const go = useMutation({
    mutationFn: () =>
      mode === 'in'
        ? api.signIn(username, password)
        : mode === 'up'
          ? api.signUp(username, password, invite || undefined, cameFrom)
          : api.recover(username, code, password),
    onSuccess: (r) => {
      if (!r.recovery_code) return onDone();
      onHold(); // before anything can notice that someone is signed in and leave this screen
      setRecovery(r.recovery_code);
    },
  });
  const finish = useMutation({ mutationFn: onDone });
  useEffect(clearGoogleProblem, []);
  useOpened(session.user === null && problem === null); // not when coming back from Google
  const google = useMutation({
    mutationFn: async () => {
      if (GOOGLE_IN_APP) {
        if ((await googleInApp()) === 'done') await onDone();
        return;
      }
      window.location.assign((await api.googleStart({ invite: mode === 'up' ? invite || undefined : undefined, source: cameFrom })).url);
    },
  });

  const pick = (m: Mode) => {
    setMode(m);
    setPassword('');
    setProblem(null);
    go.reset();
    google.reset();
  };
  const ready =
    !!username.trim() && !!password && (mode !== 'up' || !session.invite_required || !!invite.trim()) && (mode !== 'recover' || !!code.trim());
  const submit = () => ready && !go.isPending && go.mutate();
  const error = go.error?.message ?? google.error?.message ?? problem;
  const showGoogle = session.google && !NEEDS_BUILD && mode !== 'recover';

  return (
    <KeyboardAvoidingView style={{ flex: 1, backgroundColor: colors.bg }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <ScrollView
        contentContainerStyle={[styles.content, { paddingTop: Math.max(insets.top, space(6)), paddingBottom: Math.max(insets.bottom, space(6)) }]}
        keyboardShouldPersistTaps="handled"
      >
        <View style={styles.box}>
          <View style={styles.logo}>
            <Logo size={72} />
            <Wordmark size={26} />
            <Text style={[font.small, { textAlign: 'center' }]}>Train on your own games. Play your chess twin.</Text>
          </View>
          {recovery ? (
            <Card>
              <RecoveryCode code={recovery} />
              <Button title={finish.isPending ? 'One moment…' : "I've saved it"} full onPress={() => finish.mutate()} disabled={finish.isPending} />
              {finish.error && <ErrorBox error={finish.error} />}
            </Card>
          ) : (
            <Card>
              {mode === 'recover' ? (
                <Text style={font.h2}>Reset your password</Text>
              ) : (
                <Segmented
                  options={[
                    { label: 'Sign in', value: 'in' as Mode },
                    { label: 'Create account', value: 'up' as Mode },
                  ]}
                  value={mode}
                  onChange={pick}
                />
              )}
              <View style={{ gap: space(4), marginTop: space(4) }}>
                {error && (
                  <View style={styles.error} accessibilityRole="alert">
                    <Icon name="alert-circle" size={16} color={colors.bad} />
                    <Text style={[font.small, { color: colors.bad, flex: 1 }]}>{error}</Text>
                  </View>
                )}
                {mode === 'up' && session.invite_required && (
                  <Field label="Invite code" value={invite} onChangeText={setInvite} secret hint="Ask the person who runs this site." autoComplete="off" />
                )}
                <Field label="Username" value={username} onChangeText={setUsername} autoComplete="username" onSubmit={submit} />
                {mode === 'recover' && <Field label="Recovery code" value={code} onChangeText={setCode} autoComplete="off" onSubmit={submit} />}
                <Field
                  label={mode === 'recover' ? 'New password' : 'Password'}
                  value={password}
                  onChangeText={setPassword}
                  secret
                  hint={mode === 'in' ? undefined : '10 characters or more.'}
                  autoComplete={mode === 'in' ? 'current-password' : 'new-password'}
                  onSubmit={submit}
                />
                <Button
                  title={go.isPending ? 'One moment…' : mode === 'in' ? 'Sign in' : mode === 'up' ? 'Create account' : 'Set new password'}
                  full
                  onPress={submit}
                  disabled={!ready || go.isPending}
                />
                {showGoogle && (
                  <>
                    <View style={styles.or}>
                      <View style={styles.line} />
                      <Text style={font.tiny}>or</Text>
                      <View style={styles.line} />
                    </View>
                    <GoogleButton
                      title={google.isPending ? 'Opening Google…' : 'Continue with Google'}
                      onPress={() => google.mutate()}
                      disabled={google.isPending || (mode === 'up' && session.invite_required && !invite.trim())}
                    />
                  </>
                )}
                {session.google && NEEDS_BUILD && mode !== 'recover' && <Text style={font.tiny}>Google sign-in works on the website and in the installed app, not in Expo Go. If your account uses Google, add a password on the website, under Account, and sign in with it here.</Text>}
                <Button
                  title={mode === 'recover' ? 'Back to sign in' : 'Forgot your password?'}
                  kind="link"
                  onPress={() => pick(mode === 'recover' ? 'in' : 'recover')}
                />
              </View>
            </Card>
          )}
          {!recovery && (
          <Text style={[font.tiny, { textAlign: 'center' }]}>
            Your players, drills, chess twins and chats are visible only to you and whoever runs this server.{' '}
            <Text style={{ textDecorationLine: 'underline' }} onPress={() => router.push('/privacy')} accessibilityRole="link">
              Privacy policy
            </Text>
          </Text>
          )}
        </View>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

/** Google's own mark and colors, as their sign-in guidelines ask. */
export function GoogleButton({ title, onPress, disabled }: { title: string; onPress: () => void; disabled?: boolean }) {
  return (
    <Pressable onPress={onPress} disabled={disabled} accessibilityRole="button" style={(st) => [styles.google, (st.pressed || disabled) && { opacity: 0.6 }]}>
      <Svg width={20} height={20} viewBox="0 0 48 48">
        <Path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z" />
        <Path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z" />
        <Path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z" />
        <Path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z" />
      </Svg>
      <Text style={{ fontFamily: sans, fontSize: 15, fontWeight: '600', color: '#1F1F1F' }}>{title}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  content: { flexGrow: 1, alignItems: 'center', justifyContent: 'center', paddingHorizontal: space(4) },
  box: { width: '100%', maxWidth: 420, gap: space(4) },
  logo: { alignItems: 'center', gap: space(2), marginBottom: space(2) },
  google: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: space(3),
    minHeight: 48,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: '#747775',
    backgroundColor: '#FFFFFF',
  },
  error: { flexDirection: 'row', gap: space(2), alignItems: 'flex-start', backgroundColor: colors.badSoft, borderRadius: radius.md, padding: space(3) },
  or: { flexDirection: 'row', alignItems: 'center', gap: space(3) },
  line: { flex: 1, height: 1, backgroundColor: colors.line },
});
