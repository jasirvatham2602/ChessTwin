import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { Linking, Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import { NeedsPlayer } from '@/components/NeedsPlayer';
import { Qr } from '@/components/Qr';
import { Big, GameStrip, Input, PhoneHeader, SwitchRow, type MenuItem } from '@/components/social-ui';
import { ScanSheet } from '@/components/ScanSheet';
import { Button, Card, Chip, ErrorBox, Icon, Loading, Screen } from '@/components/ui';
import { REACTIONS, social, type GuestResult, type Proof, type Reaction, type ShareState } from '@/lib/api-social';
import { hovered } from '@/lib/format';
import { buzz } from '@/lib/haptics';
import { linkTo, onlyHere, onlyNearby, shareLink } from '@/lib/links';
import { goBack } from '@/lib/nav';
import { usePlayer } from '@/lib/player';
import { loadItem, saveItem } from '@/lib/storage';
import { colors, font, mono, radius, space, WIDE } from '@/lib/theme';
import { learned } from '@/lib/words';

export default function ChallengeScreen() {
  const { username } = usePlayer();
  if (!username) return <NeedsPlayer />;
  return <Challenge key={username} username={username} />;
}

function Challenge({ username }: { username: string }) {
  const qc = useQueryClient();
  const phone = useWindowDimensions().width < WIDE;
  const key = ['share', username];
  const q = useQuery({ queryKey: key, queryFn: () => social.share(username), refetchInterval: 30_000 });
  const set = (d: ShareState) => qc.setQueryData(key, d);
  const [scan, setScan] = useState(false);
  const d = q.data;
  const share = d?.share;
  const unseen = d?.games.some((g) => !g.seen);
  useEffect(() => {
    if (unseen) void social.seen(username).catch(() => {});
  }, [unseen, username]);
  const off = useMutation({ mutationFn: () => social.turnOff(username), onSuccess: set });
  const fresh = useMutation({ mutationFn: () => social.publish(username, { refresh: true }), onSuccess: set });
  const on = !!share?.active;
  const menu: MenuItem[] = on
    ? [
        { label: 'See what friends see', icon: 'eye', onPress: () => router.push(`/t/${share.code}`) },
        { label: 'Update the shared twin', icon: 'refresh-cw', onPress: () => fresh.mutate() },
        { label: 'Friends', icon: 'users', onPress: () => router.navigate('/friends') },
        { label: 'Turn off my link', icon: 'power', danger: true, onPress: () => off.mutate() },
      ]
    : [{ label: 'Friends', icon: 'users', onPress: () => router.navigate('/friends') }];
  return (
    <Screen topBar={!phone} sections={!phone}>
      <View style={styles.column}>
        <PhoneHeader title="Challenge a friend" onBack={() => goBack('/challenge')} menu={menu} />
        {q.isLoading && <Loading />}
        {q.error && <ErrorBox error={q.error} onRetry={() => q.refetch()} />}
        {(off.error || fresh.error) && <ErrorBox error={off.error ?? fresh.error} />}
        {d && !d.trained && (
          <Card title="Your twin comes first" icon="cpu">
            <View style={{ gap: space(3) }}>
              <Text style={font.body}>{d.available ? 'Train your twin once, and you can share it.' : 'The twin network isn’t set up on this server.'}</Text>
              {d.available && <Button title="Go to My Twin" onPress={() => router.navigate('/twin')} />}
            </View>
          </Card>
        )}
        {d?.trained && !d.proof.ok && <Prove username={username} proof={d.proof} onDone={() => q.refetch()} />}
        {d?.trained && d.proof.ok && !on && <TurnOn username={username} d={d} onDone={set} />}
        {d && on && <Live username={username} d={d} onScan={() => setScan(true)} />}
        {d && on && (share.newer || fresh.isPending) && (
          <Pressable onPress={() => fresh.mutate()} disabled={fresh.isPending} accessibilityRole="button" style={styles.newer}>
            <Icon name="refresh-cw" size={15} color={colors.gold} />
            <Text style={[font.small, { flex: 1 }]}>{fresh.isPending ? 'Updating the shared twin…' : 'Your twin has learned more since you shared it. Update it'}</Text>
          </Pressable>
        )}
        {d && !on && <Big title="Scan a friend’s code" icon="maximize" kind="line" onPress={() => setScan(true)} />}
        {d && d.games.length > 0 && <Results username={username} d={d} onChange={() => q.refetch()} />}
        <Text style={[font.tiny, { textAlign: 'center' }]}>Friends see the name you chose, your ChessPrint and your twin’s moves. Never your games, mistakes or username.</Text>
      </View>
      {scan && <ScanSheet onClose={() => setScan(false)} />}
    </Screen>
  );
}

/** Showing that the analyzed account is yours, by putting a code in its public profile for a moment. */
export function Prove({ username, proof, onDone }: { username: string; proof: Proof; onDone: () => void }) {
  const check = useMutation({ mutationFn: () => social.prove(username), onSuccess: (r) => r.found && onDone() });
  if (proof.ok) return null;
  if (!proof.code) return <Card title="This twin can’t be shared" icon="lock"><Text style={font.body}>{proof.why}</Text></Card>;
  return (
    <Card title="Show that this account is yours" icon="shield" subtitle="Anyone can type any username into ChessTwin, so this stops people from sharing someone else’s twin as their own.">
      <View style={{ gap: space(3) }}>
        <Text style={font.body}>
          Put this code in the {proof.field} field of your public profile. You can remove it as soon as the check is done.
        </Text>
        <Text selectable style={styles.code}>{proof.code}</Text>
        {proof.slow && <Text style={font.small}>Chess.com can take 12 hours or more to publish a profile change, so this may not work right away. Your code stays the same.</Text>}
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
          <Button title="Open my profile settings" kind="secondary" icon="external-link" onPress={() => void Linking.openURL(proof.where!)} />
          <Button title={check.isPending ? 'Checking…' : 'Check now'} icon="check" disabled={check.isPending} onPress={() => check.mutate()} />
        </View>
        {check.data && !check.data.found && <Text style={[font.small, { color: colors.bad }]}>The code isn’t in your public profile yet.</Text>}
        {check.error && <ErrorBox error={check.error} />}
      </View>
    </Card>
  );
}

function TurnOn({ username, d, onDone }: { username: string; d: ShareState; onDone: (d: ShareState) => void }) {
  const [name, setName] = useState(d.share?.nickname ?? '');
  const go = useMutation({ mutationFn: () => social.publish(username, { nickname: name.trim() || undefined }), onSuccess: onDone });
  return (
    <Card title={d.share ? 'Your link is off' : 'Share your twin'} icon="share-2" subtitle={d.share ? 'Nobody can open it. Turn it on again and the same link works.' : 'Choose the name guests will see. A first name or nickname is enough.'}>
      <View style={{ gap: space(3) }}>
        <Input label="Name guests see" value={name} onChangeText={setName} placeholder="First name or nickname" maxLength={24} />
        <Button title={go.isPending ? 'Getting your twin ready…' : 'Turn on my link'} icon="zap" disabled={go.isPending || !name.trim()} onPress={() => go.mutate()} />
        {go.error && <ErrorBox error={go.error} />}
      </View>
    </Card>
  );
}

const spaced = (code: string) => `${code.slice(0, 4)} – ${code.slice(4)}`;
const ADDS = 'repertoire-coach:scan-adds-friend';

function Live({ username, d, onScan }: { username: string; d: ShareState; onScan: () => void }) {
  const { width } = useWindowDimensions();
  const share = d.share!;
  const [adds, setAdds] = useState(() => loadItem(ADDS) !== 'off');
  const [now, setNow] = useState(() => Date.now());
  const [said, setSaid] = useState<string | null>(null);
  const quick = useQuery({
    queryKey: ['quick', username, adds],
    queryFn: async () => ({ ...(await social.quick(username, adds)), until: Date.now() }),
    staleTime: Infinity,
    gcTime: 0,
    refetchOnMount: 'always',
  });
  const left = quick.data ? Math.max(0, Math.ceil((quick.data.until + quick.data.seconds * 1000 - now) / 1000)) : 0;
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  const { refetch, isFetching } = quick;
  const over = !!quick.data && left === 0;
  useEffect(() => {
    if (over && !isFetching) void refetch();
  }, [over, isFetching, refetch]);
  const size = Math.min(256, width - 100);
  const send = () =>
    void shareLink(linkTo(`/t/${share.code}`), `Can you beat ${share.nickname}’s twin?`)
      .then((r) => r !== 'cancelled' && (setSaid(r === 'copied' ? 'Link copied' : 'Shared'), setTimeout(() => setSaid(null), 2500)))
      .catch(() => setSaid(linkTo(`/t/${share.code}`)));
  return (
    <View style={{ gap: space(3), alignItems: 'center' }}>
      <View style={{ alignItems: 'center' }}>
        <Text style={[font.title, { fontSize: 36, lineHeight: 41 }]} accessibilityRole="header">
          Play my twin
        </Text>
        <Text style={[font.body, { color: colors.muted }]}>Scan with any phone camera</Text>
      </View>
      <View style={styles.halo}>
        <View style={[styles.paper, { width: size, height: size }]}>
          {quick.data ? <Qr value={linkTo(`/t/${quick.data.code}`)} size={size - 16} /> : quick.error ? <ErrorBox error={quick.error} onRetry={() => refetch()} /> : <Loading label="Making a code…" />}
        </View>
      </View>
      <View style={{ alignItems: 'center' }}>
        <Text style={[font.title, { fontSize: 27, lineHeight: 32 }]}>{share.nickname}’s twin</Text>
        <Text style={[font.body, { color: colors.goldInk, fontWeight: '600' }]}>{[share.print?.archetype.name, learned(share.learned)].filter(Boolean).join(' · ') || 'Plays like you'}</Text>
      </View>
      {quick.data && (
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: space(4), minHeight: 30 }}>
          <Text selectable style={styles.quick}>{spaced(quick.data.code)}</Text>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: 5 }} accessibilityLabel={`New code in ${Math.ceil(left / 60)} minutes`}>
            <Icon name="refresh-cw" size={13} color={colors.muted} />
            <Text style={[font.small, { fontVariant: ['tabular-nums'] }]}>
              {Math.floor(left / 60)}:{String(left % 60).padStart(2, '0')}
            </Text>
          </View>
        </View>
      )}
      <View style={{ flexDirection: 'row', gap: space(2.5), alignSelf: 'stretch' }}>
        <Big row title={said ?? 'Share link'} icon={said ? 'check' : 'share'} onPress={send} />
        <Big row title="Scan" icon="maximize" kind="line" onPress={onScan} />
      </View>
      <View style={{ alignSelf: 'stretch' }}>
        {d.accounts && (
          <SwitchRow
            icon="user-plus"
            label="Add people who scan this"
            on={adds}
            onChange={(x) => {
              saveItem(ADDS, x ? null : 'off');
              setAdds(x);
            }}
          />
        )}
        {onlyNearby() && <Text style={[font.small, { color: colors.warn }]}>You’re using the copy on your computer, so this code works only for phones on the same Wi-Fi or hotspot.</Text>}
        {onlyHere() && <Text style={[font.small, { color: colors.warn }]}>This copy runs on your computer, so the code opens only here. Friends can use it once ChessTwin runs on your public site.</Text>}
      </View>
    </View>
  );
}

function Results({ username, d, onChange }: { username: string; d: ShareState; onChange: () => void }) {
  const [open, setOpen] = useState<number | null>(null);
  const s = d.score!;
  return (
    <Card title="Games against your twin" icon="flag" subtitle={`Your twin has won ${s.twin}, drawn ${s.drawn} and lost ${s.guests}.`}>
      {d.games.map((g) => (
        <Result key={g.id} g={g} username={username} open={open === g.id} onOpen={() => setOpen(open === g.id ? null : g.id)} onChange={onChange} />
      ))}
    </Card>
  );
}

function Result({ g, username, open, onOpen, onChange }: { g: GuestResult; username: string; open: boolean; onOpen: () => void; onChange: () => void }) {
  const { width } = useWindowDimensions();
  const react = useMutation({ mutationFn: (r: Reaction) => social.react(username, g.id, r), onSuccess: onChange });
  const drop = useMutation({ mutationFn: () => social.forget(username, g.id), onSuccess: onChange });
  return (
    <View style={styles.result}>
      <Pressable onPress={onOpen} accessibilityRole="button" accessibilityState={{ expanded: open }} style={(st) => [{ flexDirection: 'row', alignItems: 'center', gap: space(3), minHeight: 48 }, hovered(st) && { opacity: 0.8 }]}>
        <Icon name={g.result === 'win' ? 'user' : g.result === 'loss' ? 'cpu' : 'minus'} color={colors.accent} />
        <Text style={[font.body, { flex: 1 }, !g.seen && { fontWeight: '700' }]}>{g.text}</Text>
        <Icon name={open ? 'chevron-up' : 'chevron-down'} color={colors.faint} />
      </Pressable>
      {open && (
        <View style={{ gap: space(3), paddingBottom: space(3) }}>
          <GameStrip moves={g.moves} orientation={g.color} size={Math.min(320, width - 80)} />
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
            {g.friend && (Object.keys(REACTIONS) as Reaction[]).map((r) => <Chip key={r} label={REACTIONS[r].label} active={g.reaction === r} onPress={() => (buzz('move'), react.mutate(r))} />)}
            <Button title="Remove" kind="secondary" icon="trash-2" disabled={drop.isPending} onPress={() => drop.mutate()} />
          </View>
          {g.friend && <Text style={font.tiny}>Your friend sees the reaction you pick.</Text>}
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  code: { fontFamily: mono, fontSize: 26, lineHeight: 34, letterSpacing: 2, color: colors.ink, textAlign: 'center', paddingVertical: space(2), paddingHorizontal: space(4), borderRadius: radius.md, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.bg },
  column: { width: '100%', maxWidth: 440, alignSelf: 'center', gap: space(3) },
  halo: { padding: 7, borderRadius: 34, backgroundColor: 'rgba(216,183,116,0.18)' },
  paper: { borderRadius: 27, borderWidth: 2, borderColor: '#E5C78E', backgroundColor: '#FAF8F2', alignItems: 'center', justifyContent: 'center', overflow: 'hidden' },
  quick: { fontFamily: mono, fontSize: 19, lineHeight: 26, letterSpacing: 1, color: colors.ink },
  newer: { flexDirection: 'row', alignItems: 'center', gap: space(2), minHeight: 44, paddingHorizontal: space(3), borderRadius: radius.md, backgroundColor: colors.card },
  result: { borderTopWidth: 1, borderTopColor: colors.line },
});
