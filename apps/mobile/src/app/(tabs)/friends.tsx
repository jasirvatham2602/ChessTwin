import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import { Board, GLYPH } from '@/components/Board';
import { MatchCard } from '@/components/MatchCard';
import { ScanSheet } from '@/components/ScanSheet';
import { Avatar, Below, Big, Input, PhoneHeader, SwitchRow, type MenuItem } from '@/components/social-ui';
import { Empty, ErrorBox, Icon, Loading, Screen } from '@/components/ui';
import { useAccount } from '@/lib/account';
import { REACTIONS, social, type Friend, type Friends, type Reaction } from '@/lib/api-social';
import { hovered } from '@/lib/format';
import { buzz } from '@/lib/haptics';
import { likeness } from '@/lib/match';
import { goBack } from '@/lib/nav';
import { colors, font, radius, serif, space, WIDE } from '@/lib/theme';
import { styleLine } from '@/lib/words';

const KEY = ['friends'];
type What = Parameters<typeof social.answer>[1];

export default function FriendsScreen() {
  const { user } = useAccount();
  const { add } = useLocalSearchParams<{ add?: string }>();
  return user ? <List key={add ?? ''} code={add} /> : <NoAccounts />;
}

const Page = ({ children }: { children: React.ReactNode }) => {
  const phone = useWindowDimensions().width < WIDE;
  return (
    <Screen topBar={!phone} sections={!phone}>
      <View style={styles.column}>{children}</View>
    </Screen>
  );
};

function NoAccounts() {
  return (
    <Page>
      <PhoneHeader title="Friends" onBack={() => goBack('/friends')} />
      <Empty icon="users" title="Friends need accounts" body="This copy of ChessTwin has no accounts, so there is nobody to add. On your public site, where people sign in, this page keeps your friends and scores. You can still share your twin here." />
      <Big title="Challenge a friend" icon="share" onPress={() => router.navigate('/challenge')} />
    </Page>
  );
}

function List({ code }: { code?: string }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: KEY, queryFn: social.friends, refetchInterval: 30_000 });
  const set = (d: Friends) => qc.setQueryData(KEY, d);
  const answer = useMutation({ mutationFn: (a: { id: number; what: What }) => social.answer(a.id, a.what), onSuccess: (d, a) => (a.what === 'accept' && buzz('good'), set(d)) });
  const react = useMutation({ mutationFn: (a: { id: number; r: Reaction }) => social.reactTo(a.id, a.r), onSuccess: set });
  const [adding, setAdding] = useState(!!code);
  const [scan, setScan] = useState(false);
  const [open, setOpen] = useState<number | null>(null);
  const d = q.data;
  const friend = d?.friends.find((f) => f.id === open);
  if (friend) return <Person f={friend} me={d!} onBack={() => setOpen(null)} onAnswer={(what) => (setOpen(null), answer.mutate({ id: friend.id, what }))} />;
  // The newest game a friend played against your twin.
  const news = d?.friends.filter((f) => f.news).sort((a, b) => b.news!.at.localeCompare(a.news!.at))[0];
  return (
    <Page>
      <View style={styles.head}>
        <Text style={[font.display, { fontSize: 38, lineHeight: 44, flex: 1 }]} accessibilityRole="header">
          Friends
        </Text>
        <View style={{ width: 108 }}>
          <Big title="Add" icon="plus" onPress={() => setAdding(true)} />
        </View>
      </View>
      {q.isLoading && <Loading />}
      {q.error && <ErrorBox error={q.error} onRetry={() => q.refetch()} />}
      {(answer.error || react.error) && <ErrorBox error={answer.error ?? react.error} />}
      {d?.requests.map((p) => (
        <View key={p.id} style={[styles.dark, { gap: space(3) }]}>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: space(3) }}>
            <Avatar name={p.username} />
            <View style={{ flex: 1, minWidth: 0 }}>
              <Text style={[font.body, styles.onDark, { fontWeight: '600' }]} numberOfLines={1}>
                {p.username} wants to be friends
              </Text>
              <Text style={[font.small, { color: colors.sidebarMuted }]}>They aren’t told if you ignore it</Text>
            </View>
          </View>
          <View style={{ flexDirection: 'row', gap: space(2.5) }}>
            <Big row title="Accept" kind="gold" onPress={() => answer.mutate({ id: p.id, what: 'accept' })} />
            <Pressable onPress={() => answer.mutate({ id: p.id, what: 'ignore' })} accessibilityRole="button" style={styles.ignore}>
              <Text style={[font.body, styles.onDark, { fontWeight: '600' }]}>Ignore</Text>
            </Pressable>
          </View>
        </View>
      ))}
      {!!d?.friends.length && (
        <View style={styles.list}>
          {d.friends.map((f, i) => (
            <Row key={f.id} f={f} mine={d.print} first={!i} onOpen={() => setOpen(f.id)} />
          ))}
        </View>
      )}
      {d && !d.friends.length && !d.requests.length && <Empty icon="users" title="No friends yet" body="Show someone your QR code, or scan theirs." />}
      {news && <News f={news} onReact={(r) => (buzz('move'), react.mutate({ id: news.id, r }))} />}
      {!!d?.sent.length && <Text style={[font.small, { textAlign: 'center' }]}>Waiting for {d.sent.map((p) => p.username).join(', ')}</Text>}
      {adding && d && <Add d={d} code={code} onSet={set} onDone={() => q.refetch()} onScan={() => (setAdding(false), setScan(true))} onClose={() => setAdding(false)} />}
      {scan && <ScanSheet onClose={() => setScan(false)} />}
    </Page>
  );
}

const points = (f: Friend) => {
  // Wins on both boards: yours against their twin, and theirs against yours.
  const mine = f.you.won + f.them.lost;
  const theirs = f.them.won + f.you.lost;
  const any = mine + theirs + f.you.drawn + f.them.drawn;
  return any ? `${mine}–${theirs}` : 'New';
};

function Row({ f, mine, first, onOpen }: { f: Friend; mine: Friends['print']; first: boolean; onOpen: () => void }) {
  return (
    <View style={[styles.row, !first && { borderTopWidth: 1, borderTopColor: colors.line }]}>
      <Pressable onPress={onOpen} accessibilityRole="button" accessibilityLabel={`${f.username}, score ${points(f)}`} style={(s) => [styles.rowMain, (s.pressed || hovered(s)) && { opacity: 0.8 }]}>
        <Avatar name={f.username} />
        <View style={{ flex: 1, minWidth: 0 }}>
          <Text style={[font.body, { fontWeight: '600' }]} numberOfLines={1}>
            {f.username}
          </Text>
          <Text style={font.small} numberOfLines={1}>
            {f.reaction ? `${f.reaction === 'gg' ? 'Says good game' : REACTIONS[f.reaction].said[0].toUpperCase() + REACTIONS[f.reaction].said.slice(1)}` : (styleLine(mine, f.twin?.print ?? null) ?? (f.twin ? 'No ChessPrint yet' : 'Not sharing a twin now'))}
          </Text>
        </View>
        <Text style={styles.score}>{points(f)}</Text>
      </Pressable>
      <Pressable
        onPress={() => f.twin && router.push(`/t/${f.twin.code}`)}
        disabled={!f.twin}
        accessibilityRole="button"
        accessibilityLabel={`Play ${f.username}’s twin`}
        style={(s) => [styles.play, (s.pressed || !f.twin) && { opacity: 0.35 }]}
      >
        <Icon name="play" size={19} color={colors.accent} />
      </Pressable>
    </View>
  );
}

const PIECES: [Reaction, string][] = [['king', 'k'], ['gg', 'n'], ['clock', 'q'], ['again', 'p']];

function News({ f, onReact }: { f: Friend; onReact: (r: Reaction) => void }) {
  const n = f.news!;
  return (
    <>
      <View style={[styles.dark, { flexDirection: 'row', gap: space(3), alignItems: 'center' }]}>
        <View style={{ borderRadius: 10, overflow: 'hidden' }}>
          <Board fen={n.fen} size={94} orientation={n.color} lastMove={n.last} />
        </View>
        <View style={{ flex: 1, minWidth: 0, gap: space(2) }}>
          <View>
            <Text style={[font.body, styles.onDark, { fontWeight: '600' }]}>{n.result === 'win' ? `${f.username} beat your twin` : n.result === 'loss' ? `Your twin beat ${f.username}` : `${f.username} drew with your twin`}</Text>
            <Text style={[font.small, { color: colors.sidebarMuted }]}>{n.text}</Text>
          </View>
          {f.twin && (
            <Pressable onPress={() => router.push(`/t/${f.twin!.code}`)} accessibilityRole="button" style={(s) => [styles.answer, s.pressed && { opacity: 0.7 }]}>
              <Text style={[font.body, styles.onDark, { fontWeight: '600' }]}>{f.rematch ? 'Your turn: play theirs' : 'Play their twin'}</Text>
            </Pressable>
          )}
        </View>
      </View>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: space(2.5) }}>
        <Text style={[font.body, { color: colors.muted, flex: 1 }]} accessibilityLiveRegion="polite">
          {n.reaction ? REACTIONS[n.reaction].label : 'React'}
        </Text>
        {PIECES.map(([r, p]) => (
          <Pressable key={r} onPress={() => onReact(r)} accessibilityRole="button" accessibilityLabel={REACTIONS[r].label} accessibilityState={{ selected: n.reaction === r }} style={(s) => [styles.react, n.reaction === r && { borderColor: colors.goldInk, backgroundColor: colors.limeSoft }, s.pressed && { opacity: 0.6 }]}>
            <Text style={{ fontSize: 25, lineHeight: 32, color: colors.goldInk }}>{GLYPH[p]}</Text>
          </Pressable>
        ))}
      </View>
    </>
  );
}

function Add({ d, code: first, onSet, onDone, onScan, onClose }: { d: Friends; code?: string; onSet: (d: Friends) => void; onDone: () => void; onScan: () => void; onClose: () => void }) {
  const [text, setText] = useState(first ?? '');
  const clean = text.trim();
  // Codes have 8 or 12 letters and digits, always in capitals; everything else is a username.
  const isCode = /^([2-9A-HJ-NP-TV-Z]{8}|[2-9A-HJ-NP-TV-Z]{12})$/.test(clean.replace(/[\s–-]/g, ''));
  const add = useMutation({
    mutationFn: async () => (isCode ? { ...(await social.addByCode(clean)), byCode: true } : { ...(await social.addByName(clean)), name: clean, byCode: false }),
    onSuccess: (r) => (r.state === 'friends' && buzz('good'), setText(''), onDone()),
  });
  const findable = useMutation({ mutationFn: social.setFindable, onSuccess: onSet });
  const unblock = useMutation({ mutationFn: (id: number) => social.answer(id, 'unblock'), onSuccess: onSet });
  return (
    <Below onClose={onClose} label="Add a friend">
      <View style={{ padding: space(2), gap: space(3) }}>
        <Text style={font.title}>Add a friend</Text>
        <Input label="Code or username" value={text} onChangeText={setText} autoCapitalize="none" placeholder="Their code or username" maxLength={40} onSubmitEditing={() => clean && add.mutate()} />
        <Big title={add.isPending ? 'Adding…' : 'Add'} disabled={!clean || add.isPending} onPress={() => add.mutate()} />
        {add.data && (
          <Text style={[font.small, { color: colors.good }]} accessibilityLiveRegion="polite">
            {add.data.state === 'friends' ? `You and ${add.data.name} are friends.` : add.data.byCode ? `Sent. ${add.data.name} has to accept it.` : 'Sent. If that person can be found by username, they’ll see your request.'}
          </Text>
        )}
        {add.error && <ErrorBox error={add.error} />}
        <View style={{ flexDirection: 'row', gap: space(2.5) }}>
          <Big row title="Scan" icon="maximize" kind="line" onPress={onScan} />
          <Big row title="My code" icon="grid" kind="line" onPress={() => (onClose(), router.navigate('/challenge'))} />
        </View>
        <SwitchRow icon="search" label={`People can find me as ${d.username}`} on={d.findable} onChange={(on) => findable.mutate(on)} />
        {d.blocked.map((p) => (
          <View key={p.id} style={{ flexDirection: 'row', alignItems: 'center' }}>
            <Text style={[font.small, { flex: 1 }]}>{p.username} is blocked</Text>
            <Pressable onPress={() => unblock.mutate(p.id)} accessibilityRole="button" hitSlop={10}>
              <Text style={[font.small, { color: colors.accent, fontWeight: '600' }]}>Unblock</Text>
            </Pressable>
          </View>
        ))}
      </View>
    </Below>
  );
}

/** One friend: the style match, the score both ways, and what is rarely needed behind the dots. */
function Person({ f, me, onBack, onAnswer }: { f: Friend; me: Friends; onBack: () => void; onAnswer: (what: What) => void }) {
  const [sure, setSure] = useState<'remove' | 'block' | null>(null);
  const q = useQuery({ queryKey: ['friend-match', f.id], queryFn: () => social.match(f.id) });
  const d = q.data;
  const play = f.twin ? () => router.push(`/t/${f.twin!.code}`) : undefined;
  const menu: MenuItem[] = [
    { label: `Remove ${f.username}`, icon: 'user-minus', onPress: () => setSure('remove') },
    { label: `Block ${f.username}`, icon: 'slash', danger: true, onPress: () => setSure('block') },
  ];
  const side = (label: string, t: Friend['you']) => (
    <View style={{ flex: 1, alignItems: 'center', gap: 2 }}>
      <Text style={styles.score}>
        {t.won}–{t.lost}
      </Text>
      <Text style={[font.tiny, { textAlign: 'center' }]}>
        {label}
        {t.drawn ? `, ${t.drawn} drawn` : ''}
      </Text>
    </View>
  );
  return (
    <Page>
      <PhoneHeader title={f.username} onBack={onBack} menu={menu} />
      {q.isLoading && <Loading label="Comparing…" />}
      {q.error && <ErrorBox error={q.error} onRetry={() => q.refetch()} />}
      {d?.state === 'missing' && (
        <Empty icon="users" title={f.username} body={d.who === 'you' ? 'Share your own twin to see your style match: it compares two shared twins.' : `${f.username} isn’t sharing a twin with a ChessPrint yet.`} />
      )}
      {d?.state === 'ready' && <MatchCard you={d.you} them={d.them} range={d.range} name={d.name} mine={me.username} theirs={d.name} id={`match-${f.id}`} onPlay={play} closeness={d.closeness} />}
      {d?.state === 'missing' && play && <Big title="Play their twin" icon="play" onPress={play} />}
      <View style={[styles.list, { flexDirection: 'row', paddingVertical: space(4) }]}>
        {side(`you against ${f.username}’s twin`, f.you)}
        {side(`${f.username} against yours`, f.them)}
      </View>
      {d?.state === 'ready' && (
        <Text style={[font.small, { textAlign: 'center' }]}>
          {likeness(d.closeness, d.range[0] > 0 || d.range[1] < 0)}. {d.shared.map((s) => `${s}.`).join(' ')}
        </Text>
      )}
      {sure && (
        <Below onClose={() => setSure(null)} label="Are you sure?">
          <View style={{ padding: space(2), gap: space(3) }}>
            <Text style={font.title}>{sure === 'block' ? `Block ${f.username}?` : `Remove ${f.username}?`}</Text>
            <Text style={font.body}>{sure === 'block' ? 'They can’t ask again, and they aren’t told.' : 'You can add each other again later. They aren’t told.'}</Text>
            <View style={{ flexDirection: 'row', gap: space(2.5) }}>
              <Big row title="Keep" kind="line" onPress={() => setSure(null)} />
              <Big row title={sure === 'block' ? 'Block' : 'Remove'} onPress={() => onAnswer(sure)} />
            </View>
          </View>
        </Below>
      )}
    </Page>
  );
}

const styles = StyleSheet.create({
  column: { width: '100%', maxWidth: 440, alignSelf: 'center', gap: space(3.5) },
  head: { flexDirection: 'row', alignItems: 'center', gap: space(3), paddingTop: space(2) },
  dark: { backgroundColor: '#0B3022', borderColor: '#1F4A37', borderWidth: 1, borderRadius: 20, padding: space(4) },
  onDark: { color: '#F5F2E9' },
  ignore: { flex: 1, minHeight: 52, borderRadius: 16, borderWidth: 1, borderColor: '#2C5A45', alignItems: 'center', justifyContent: 'center' },
  answer: { minHeight: 44, borderRadius: 13, backgroundColor: '#2C4635', borderWidth: 1, borderColor: '#3F5F4A', alignItems: 'center', justifyContent: 'center', paddingHorizontal: space(2) },
  list: { backgroundColor: colors.card, borderRadius: 20, borderWidth: 1, borderColor: colors.line, paddingHorizontal: space(4) },
  row: { flexDirection: 'row', alignItems: 'center', minHeight: 70 },
  rowMain: { flex: 1, minWidth: 0, flexDirection: 'row', alignItems: 'center', gap: space(3), paddingVertical: space(3) },
  score: { fontFamily: serif, fontSize: 26, lineHeight: 32, color: colors.goldInk },
  play: { width: 44, height: 44, alignItems: 'flex-end', justifyContent: 'center' },
  react: { width: 48, height: 46, borderRadius: radius.md, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.card, alignItems: 'center', justifyContent: 'center' },
});
