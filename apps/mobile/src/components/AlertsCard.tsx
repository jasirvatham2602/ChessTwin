import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';

import { useAccount } from '@/lib/account';
import { social, type Alerts } from '@/lib/api-social';
import { pushOnFor, pushSupport, turnOffPush, turnOnPush } from '@/lib/push';
import { colors, font, space } from '@/lib/theme';

import { Input } from './social-ui';
import { Button, Card, Chip, ErrorBox, Segmented } from './ui';

const hour = (h: number) => (h === 0 ? 'midnight' : h === 12 ? 'noon' : h < 12 ? `${h} am` : `${h - 12} pm`);
const QUIET: [string, number, number][] = [
  ['10 pm to 8 am', 22, 8],
  ['9 pm to 9 am', 21, 9],
  ['Midnight to 7 am', 0, 7],
  ['Never quiet', 0, 0],
];

/** Alerts with the site closed, and an email digest where the server can send one. */
export function AlertsCard({ username }: { username: string }) {
  const qc = useQueryClient();
  const { session } = useAccount();
  const key = ['alerts', username];
  const q = useQuery({ queryKey: key, queryFn: () => social.alerts(username) });
  const done = (d: Alerts) => {
    qc.setQueryData(key, d);
    void qc.invalidateQueries({ queryKey: ['debriefs', username] });
  };
  const [here, setHere] = useState(() => pushOnFor() === username);
  const on = useMutation({ mutationFn: () => turnOnPush(username, q.data!.key!, session.accounts), onSuccess: (d) => (setHere(true), done(d)) });
  const off = useMutation({ mutationFn: turnOffPush, onSuccess: () => (setHere(false), void q.refetch()) });
  const change = useMutation({ mutationFn: (b: Parameters<typeof social.setAlerts>[1]) => social.setAlerts(username, { ...b, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone }), onSuccess: done });
  const test = useMutation({ mutationFn: () => social.testAlert(username) });
  const d = q.data;
  if (!d) return null;
  const can = pushSupport();
  return (
    <Card title="Alerts on this device" icon="smartphone" subtitle="One alert after you stop playing, even with ChessTwin closed. Tap it and you’re in the 60-second fix.">
      <View style={{ gap: space(4) }}>
        {!d.push && <Text style={font.body}>This server is missing the package that sends alerts. Whoever runs it can add it by installing the server’s requirements again.</Text>}
        {d.push && can === 'no' && <Text style={font.body}>This browser can’t receive alerts. Chrome, Edge, Firefox and Safari can.</Text>}
        {d.push && can === 'install' && <Text style={font.body}>On an iPhone, alerts work from the home screen: tap Share, then Add to Home Screen, and open ChessTwin from there.</Text>}
        {d.push && can === 'yes' && (
          <View style={styles.row}>
            {here ? (
              <>
                <Button title={test.isPending ? 'Sending…' : 'Send a test'} kind="secondary" icon="send" disabled={test.isPending} onPress={() => test.mutate()} />
                <Button title="Turn off here" kind="secondary" icon="bell-off" disabled={off.isPending} onPress={() => off.mutate()} />
              </>
            ) : (
              <Button title={on.isPending ? 'Turning on…' : 'Turn on alerts here'} icon="bell" disabled={on.isPending} onPress={() => on.mutate()} />
            )}
          </View>
        )}
        {test.data && <Text style={font.small}>{test.data.sent ? 'Sent. It should appear in a few seconds.' : 'It couldn’t be sent. Turn alerts off and on again on this device.'}</Text>}
        {d.devices > 0 && (
          <View style={{ gap: space(3) }}>
            <View style={{ gap: space(1.5) }}>
              <Text style={styles.label}>Quiet hours</Text>
              <View style={styles.row}>
                {QUIET.map(([label, a, b]) => (
                  <Chip key={label} label={label} active={d.quiet_from === a && d.quiet_to === b} onPress={() => change.mutate({ quiet_from: a, quiet_to: b })} />
                ))}
              </View>
              {d.quiet_from !== d.quiet_to && <Text style={font.tiny}>Anything from the night arrives after {hour(d.quiet_to)}.</Text>}
            </View>
            <View style={{ gap: space(1.5) }}>
              <Text style={styles.label}>At most</Text>
              <Segmented value={String(d.per_day)} onChange={(v) => change.mutate({ per_day: Number(v) })} options={[1, 3, 6].map((n) => ({ value: String(n), label: `${n} a day` }))} />
            </View>
          </View>
        )}
        {d.mail && <Email d={d} username={username} onDone={done} />}
        {(on.error || off.error || change.error || test.error) && <ErrorBox error={on.error ?? off.error ?? change.error ?? test.error} />}
      </View>
    </Card>
  );
}

function Email({ d, username, onDone }: { d: Alerts; username: string; onDone: (d: Alerts) => void }) {
  const [text, setText] = useState('');
  const save = useMutation({ mutationFn: (every: 'day' | 'week') => social.setEmail(username, d.email ?? text, every), onSuccess: onDone });
  const drop = useMutation({ mutationFn: () => social.dropEmail(username), onSuccess: onDone });
  const every = (v: 'day' | 'week') => (d.email_confirmed ? social.setAlerts(username, { email_every: v }).then(onDone, () => {}) : undefined);
  return (
    <View style={{ gap: space(2), borderTopWidth: 1, borderTopColor: colors.line, paddingTop: space(4) }}>
      <Text style={styles.label}>By email</Text>
      {d.email ? (
        <>
          <Text style={font.body}>{d.email_confirmed ? `Debriefs go to ${d.email}.` : `Open the email we sent to ${d.email} and confirm it. Nothing else is sent until you do.`}</Text>
          <View style={styles.row}>
            {d.email_confirmed && <Segmented value={d.email_every} onChange={(v) => void every(v)} options={[{ value: 'day', label: 'Daily' }, { value: 'week', label: 'Weekly' }]} />}
            <Button title="Remove my address" kind="secondary" disabled={drop.isPending} onPress={() => drop.mutate()} />
          </View>
        </>
      ) : (
        <View style={styles.row}>
          <Input label="Email address" value={text} onChangeText={setText} placeholder="you@example.com" autoCapitalize="none" inputMode="email" autoComplete="email" maxLength={254} style={{ flex: 1, minWidth: 200 }} />
          <Button title="Send me a weekly digest" kind="secondary" disabled={!text.includes('@') || save.isPending} onPress={() => save.mutate('week')} />
        </View>
      )}
      {(save.error || drop.error) && <ErrorBox error={save.error ?? drop.error} />}
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: space(2) },
  label: { ...font.small, color: colors.ink, fontWeight: '600' },
});
