import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useState, type ReactNode } from 'react';
import { Platform, Pressable, ScrollView, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { StatusBar } from 'expo-status-bar';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Board } from '@/components/Board';
import { Fingerprint, PRINT_RATIO } from '@/components/Fingerprint';
import { NeedsPlayer } from '@/components/NeedsPlayer';
import { Below, Big, DARK, Dots, PhoneHeader, plainLayer, Steps, SwitchRow, type MenuItem } from '@/components/social-ui';
import { MONTHS as NAMES, SEEN } from '@/components/ReportTeaser';
import { Empty, ErrorBox, Icon, Loading, Screen, Segmented, type IconName } from '@/components/ui';
import { api } from '@/lib/api';
import { social, type Report, type ReportData } from '@/lib/api-social';
import { buzz } from '@/lib/haptics';
import { goBack } from '@/lib/nav';
import { usePlayer } from '@/lib/player';
import { shareCard, SIZES, type ShareSize } from '@/lib/share-print';
import { saveItem } from '@/lib/storage';
import { colors, font, space, WIDE } from '@/lib/theme';

const named = (m: string) => `${NAMES[Number(m.slice(5)) - 1]} ${m.slice(0, 4)}`;

export default function ReportScreen() {
  const { username } = usePlayer();
  const { month } = useLocalSearchParams<{ month?: string }>();
  if (!username) return <NeedsPlayer />;
  return <Reports key={`${username}${month ?? ''}`} username={username} first={month} />;
}

function Reports({ username, first }: { username: string; first?: string }) {
  const qc = useQueryClient();
  const months = useQuery({ queryKey: ['report-months', username], queryFn: () => social.months(username) });
  const [picked, setPicked] = useState<string | null>(first ?? null);
  const month = picked ?? months.data?.[0]?.month ?? null;
  const key = ['report', username, month];
  const q = useQuery({ queryKey: key, queryFn: () => social.report(username, month!), enabled: !!month, refetchInterval: (x) => (x.state.data?.state === 'running' ? 2000 : false) });
  const make = useMutation({ mutationFn: () => social.makeReport(username, month!), onSuccess: (d: Report) => qc.setQueryData(key, d) });
  const d = q.data;
  const ready = d?.state === 'done' ? d : null;
  const newest = months.data?.[0]?.month;
  useEffect(() => {
    if (ready && ready.month === newest) saveItem(SEEN + username, newest);
  }, [ready, newest, username]);
  const phone = useWindowDimensions().width < WIDE;
  const menu: MenuItem[] = (months.data ?? []).slice(0, 8).map((m) => ({ label: `${named(m.month)} · ${m.games} games`, icon: m.month === month ? 'check' : 'calendar', onPress: () => setPicked(m.month) }));
  if (ready) return <Story key={ready.month} username={username} month={ready.month} name={ready.name} d={ready.data} phone={phone} menu={menu} />;
  return (
    <Screen topBar={!phone} sections={!phone}>
      <View style={{ width: '100%', maxWidth: 440, alignSelf: 'center', gap: space(4) }}>
        <PhoneHeader title="Twin Report" onBack={() => goBack('/report')} menu={menu} />
        {months.error && <ErrorBox error={months.error} onRetry={() => months.refetch()} />}
        {(months.isLoading || q.isLoading) && <Loading />}
        {months.data && !months.data.length && <Empty icon="calendar" title="No finished month yet" body="A report needs a month that is over, with at least 20 games in it." />}
        {q.error && <ErrorBox error={q.error} onRetry={() => q.refetch()} />}
        {d?.state === 'error' && <ErrorBox error={d.error} onRetry={() => make.mutate()} />}
        {month && (d?.state === 'none' || d?.state === 'running') && (
          <View style={styles.cover}>
            <Eyebrow>{`YOUR ${NAMES[Number(month.slice(5)) - 1].toUpperCase()}`}</Eyebrow>
            <Text style={[styles.head, { marginVertical: space(4) }]}>Your month in under a minute</Text>
            {d.state === 'running' ? (
              <Text style={styles.text}>Writing it now. It trains a twin on your earlier games first, so give it a minute or two. You can leave this page.</Text>
            ) : (
              <Big title="Write my report" icon="edit-3" kind="gold" disabled={make.isPending} onPress={() => make.mutate()} />
            )}
          </View>
        )}
        {make.error && <ErrorBox error={make.error} />}
      </View>
    </Screen>
  );
}

const MOVED = { more: 'trending-up', less: 'trending-down', steady: 'minus' } as const;

function Story({ username, month, name, d, phone, menu }: { username: string; month: string; name: string; d: ReportData; phone: boolean; menu: MenuItem[] }) {
  const { width } = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const [at, setAt] = useState(0);
  const [sharing, setSharing] = useState(false);
  const size = Math.min(300, width - 60);
  const open = (id: number, ply: number) => router.push({ pathname: '/game', params: { id: String(id), ply: String(ply) } });
  const s = d.summary;
  const short = NAMES[Number(month.slice(5)) - 1];
  const headline = d.style?.changes.length ? d.style.changes[0].title : s.verdict === 'above' ? 'A strong month' : s.verdict === 'below' ? 'A hard month' : 'A steady month';
  const pages: { key: string; body: ReactNode }[] = [];
  if (d.style)
    pages.push({
      key: 'overview',
      body: (
        <>
          <Eyebrow>{`YOUR ${short.toUpperCase()}`}</Eyebrow>
          <Text style={styles.head} accessibilityRole="header">
            {headline}
          </Text>
          <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: space(4), paddingVertical: space(2) }}>
            <View style={{ alignItems: 'center', gap: space(1) }}>
              <View style={{ width: Math.min(100, width * 0.26), aspectRatio: PRINT_RATIO, opacity: 0.75 }}>
                <Fingerprint id="report-then" layer={plainLayer(d.style.then_visual, d.style.then_preference, 'silver')} piece="n" marks={false} plain />
              </View>
              <Text style={[font.small, { color: colors.sidebarMuted }]}>Before</Text>
            </View>
            <Icon name="arrow-right" size={20} color={colors.sidebarMuted} />
            <View style={{ alignItems: 'center', gap: space(1) }}>
              <View style={{ width: Math.min(156, width * 0.39), aspectRatio: PRINT_RATIO }}>
                <Fingerprint id="report-now" layer={plainLayer(d.style.now_visual, d.style.now_preference, 'gold')} piece="n" marks={false} plain />
              </View>
              <Text style={[font.small, { color: '#E5C78E', fontWeight: '600' }]}>{short}</Text>
            </View>
          </View>
          {d.habit && <Fact icon={MOVED[d.habit.verdict]} title={d.habit.title} text={`${d.habit.count} in ${d.habit.games} games${d.habit.games_before ? `, ${d.habit.before} in the ${d.habit.games_before} before` : ''}`} onPress={() => go('habit')} />}
          {d.twin && <Fact icon="award" title="You vs. your earlier twin" text={`It guessed ${d.twin.same_pct}% of your ${short} moves`} onPress={() => go('twin')} />}
        </>
      ),
    });
  pages.push({
    key: 'month',
    body: (
      <>
        <Eyebrow>{named(month).toUpperCase()}</Eyebrow>
        <Text style={styles.big}>{s.games} games</Text>
        <Text style={styles.text}>
          {s.wins} won, {s.draws} drawn, {s.losses} lost.
        </Text>
        <Text style={styles.say}>{s.line}</Text>
        {s.rating && (
          <Text style={styles.quiet}>
            Your {s.rating.speed} rating went from {s.rating.from} to {s.rating.to} over {s.rating.games} games.
          </Text>
        )}
        {d.style && <Text style={styles.quiet}>{d.style.text}</Text>}
      </>
    ),
  });
  if (d.best)
    pages.push({
      key: 'best',
      body: (
        <>
          <Eyebrow>YOUR BEST MOMENT</Eyebrow>
          <Text style={styles.say}>{d.best.title}</Text>
          <Board fen={d.best.fen} size={size} orientation={d.best.color} lastMove={d.best.kind === 'win' ? d.best.uci : null} />
          <Text style={styles.text}>{d.best.text}</Text>
          <Quiet title="Open the game" onPress={() => open(d.best!.game_id, d.best!.ply)} />
        </>
      ),
    });
  if (d.habit)
    pages.push({
      key: 'habit',
      body: (
        <>
          <Eyebrow>THE HABIT THAT COST YOU MOST</Eyebrow>
          <Text style={styles.say}>{d.habit.title}</Text>
          <Text style={styles.text}>{d.habit.text}</Text>
          <Text style={styles.quiet}>For example: {d.habit.example.text}</Text>
          <Quiet title="See that move" onPress={() => open(d.habit!.example.game_id, d.habit!.example.ply)} />
        </>
      ),
    });
  if (d.twin)
    pages.push({
      key: 'twin',
      body: (
        <>
          <Eyebrow>YOU AGAINST YOUR EARLIER TWIN</Eyebrow>
          <Text style={styles.big}>{d.twin.same_pct}%</Text>
          <Text style={styles.text}>{d.twin.text}</Text>
          {d.twin.example && (
            <>
              <Board
                fen={d.twin.example.fen}
                size={size}
                orientation={d.twin.example.color}
                arrows={[
                  { from: d.twin.example.old_uci.slice(0, 2), to: d.twin.example.old_uci.slice(2, 4), color: '#8C978F' },
                  { from: d.twin.example.uci.slice(0, 2), to: d.twin.example.uci.slice(2, 4), color: colors.boardGood },
                ]}
              />
              <Text style={styles.quiet}>{d.twin.example.text}</Text>
            </>
          )}
        </>
      ),
    });
  if (d.goal) pages.push({ key: 'goal', body: <Goal username={username} d={d} /> });
  const last = pages.length - 1;
  const turn = (to: number) => {
    buzz('tick');
    setAt(Math.max(0, Math.min(last, to)));
  };
  const go = (key: string) => turn(pages.findIndex((p) => p.key === key));
  useEffect(() => {
    if (Platform.OS !== 'web') return;
    const f = (e: KeyboardEvent) => {
      if (/^(INPUT|TEXTAREA)$/.test((e.target as HTMLElement)?.tagName) || window.location.pathname !== '/report') return;
      if (e.key === 'ArrowRight') setAt((n) => Math.min(last, n + 1));
      if (e.key === 'ArrowLeft') setAt((n) => Math.max(0, n - 1));
    };
    window.addEventListener('keydown', f);
    return () => window.removeEventListener('keydown', f);
  }, [last]);
  const inside = (
    <>
      <View style={{ flexDirection: 'row', alignItems: 'center', marginRight: -space(2) }}>
        <Steps of={pages.length} at={at} done="#E5C78E" rest="#2C4A3C" onPick={turn} />
        <View style={styles.onDark}>
          <Dots items={menu} color="#F5F2E9" />
          {phone && (
            <Pressable onPress={() => goBack('/report')} accessibilityRole="button" accessibilityLabel="Close" style={{ width: 40, height: 44, alignItems: 'center', justifyContent: 'center' }}>
              <Icon name="x" size={22} color="#F5F2E9" />
            </Pressable>
          )}
        </View>
      </View>
      <View key={pages[at].key} style={{ flexGrow: 1, minHeight: 440, width: '100%', alignItems: 'center', justifyContent: at ? 'center' : 'flex-start', gap: space(3), paddingVertical: space(2) }}>
        {pages[at].body}
      </View>
      <View style={{ gap: space(2.5) }}>
        {(at === 0 || at === last) && d.style && <Big title={`Share my ${short}`} icon="share" kind="gold" onPress={() => setSharing(true)} />}
        <View style={{ flexDirection: 'row', gap: space(2.5) }}>
          {at > 0 && <Turn title="Back" onPress={() => turn(at - 1)} />}
          {at < last && <Turn title="Next" strong onPress={() => turn(at + 1)} />}
        </View>
      </View>
      {sharing && <ShareMonth month={month} name={name} d={d} onClose={() => setSharing(false)} />}
    </>
  );
  if (!phone)
    return (
      <Screen>
        <View style={[styles.cover, { maxWidth: 500, width: '100%', alignSelf: 'center', gap: space(2) }]}>{inside}</View>
      </Screen>
    );
  return (
    <View style={{ flex: 1, backgroundColor: DARK }}>
      <StatusBar style="light" />
      {/* Up to the top edge of the screen, behind the clock. */}
      <View style={{ position: 'absolute', top: -insets.top, left: 0, right: 0, height: insets.top + 1, backgroundColor: DARK }} />
      <ScrollView contentContainerStyle={{ flexGrow: 1, paddingHorizontal: space(5), paddingTop: space(2), paddingBottom: Math.max(insets.bottom, space(5)), gap: space(2) }}>{inside}</ScrollView>
    </View>
  );
}

const Eyebrow = ({ children }: { children: string }) => <Text style={[font.small, { color: '#E5C78E', letterSpacing: 2, fontWeight: '600', textAlign: 'center' }]}>{children}</Text>;

function Fact({ icon, title, text, onPress }: { icon: IconName; title: string; text: string; onPress: () => void }) {
  return (
    <Pressable onPress={onPress} accessibilityRole="button" style={(s) => [styles.fact, s.pressed && { opacity: 0.7 }]}>
      <View style={styles.factIcon}>
        <Icon name={icon} size={20} color={icon === 'award' ? '#E5C78E' : '#8AC79D'} />
      </View>
      <View style={{ flex: 1, minWidth: 0 }}>
        <Text style={[font.body, { color: '#F5F2E9', fontWeight: '600' }]}>{title}</Text>
        <Text style={[font.small, { color: colors.sidebarMuted }]}>{text}</Text>
      </View>
    </Pressable>
  );
}

const Quiet = ({ title, onPress, disabled }: { title: string; onPress: () => void; disabled?: boolean }) => (
  <Pressable onPress={onPress} disabled={disabled} accessibilityRole="button" style={(s) => [styles.quietButton, (s.pressed || disabled) && { opacity: 0.6 }]}>
    <Text style={[font.body, { color: '#F5F2E9', fontWeight: '600' }]}>{title}</Text>
  </Pressable>
);

const Turn = ({ title, onPress, strong }: { title: string; onPress: () => void; strong?: boolean }) => (
  <Pressable onPress={onPress} accessibilityRole="button" style={(s) => [styles.quietButton, { flex: 1, minHeight: 50 }, strong && { backgroundColor: '#17402E' }, s.pressed && { opacity: 0.6 }]}>
    <Text style={[font.body, { color: '#F5F2E9', fontWeight: '600' }]}>{title}</Text>
  </Pressable>
);

function Goal({ username, d }: { username: string; d: ReportData }) {
  const qc = useQueryClient();
  const add = useMutation({ mutationFn: () => api.addGoal(username, d.goal!.text), onSuccess: () => qc.invalidateQueries({ queryKey: ['goals', username] }) });
  return (
    <>
      <Eyebrow>ONE GOAL FOR NEXT MONTH</Eyebrow>
      <Text style={styles.say}>{d.goal!.text}</Text>
      <Quiet title={add.isSuccess ? 'Your coach will remember' : 'Make it my goal'} disabled={add.isPending || add.isSuccess} onPress={() => add.mutate()} />
      <Quiet title="Practice it now" onPress={() => router.push({ pathname: '/drill', params: { dimension: 'concept', value: d.goal!.concept, title: d.goal!.title } })} />
      {add.error && <Text style={styles.quiet}>{add.error.message}</Text>}
    </>
  );
}

function ShareMonth({ month, name, d, onClose }: { month: string; name: string; d: ReportData; onClose: () => void }) {
  const [size, setSize] = useState<ShareSize>('story');
  const [error, setError] = useState<string | null>(null);
  const [withName, setWithName] = useState(false);
  const s = d.summary;
  const share = async () => {
    setError(null);
    const line = `${s.games} games: ${s.wins} won, ${s.draws} drawn, ${s.losses} lost.`;
    try {
      await shareCard({ title: named(month), under: s.verdict === 'above' ? 'A strong month' : null, line, foot: withName ? name : 'My Twin Report', words: `My ${named(month)} on ChessTwin. ${line}` }, size, 'report-card-print', `twin-report-${month}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };
  return (
    <Below onClose={onClose} label="Share">
      <View style={{ gap: space(3), padding: space(2), alignItems: 'center' }}>
        <Text style={font.title}>Share my {NAMES[Number(month.slice(5)) - 1]}</Text>
        <View id="report-card-print" style={{ width: 130, aspectRatio: PRINT_RATIO, borderRadius: 14, overflow: 'hidden' }}>
          <Fingerprint id="report-card" layer={plainLayer(d.style!.now_visual, d.style!.now_preference, 'gold')} piece="n" marks={false} />
        </View>
        {Platform.OS === 'web' && <Segmented options={(Object.keys(SIZES) as ShareSize[]).map((x) => ({ value: x, label: SIZES[x].label }))} value={size} onChange={setSize} />}
        <View style={{ alignSelf: 'stretch' }}>
          <SwitchRow label={`Show my name (${name})`} on={withName} onChange={setWithName} />
        </View>
        <Big title={Platform.OS === 'web' ? 'Get the picture' : 'Share'} icon="download" kind="gold" onPress={share} />
        {error && <Text style={[font.small, { color: colors.bad }]}>{error}</Text>}
      </View>
    </Below>
  );
}

const styles = StyleSheet.create({
  cover: { backgroundColor: DARK, borderRadius: 26, padding: space(5) },
  head: { ...font.display, color: '#F5F2E9', fontSize: 40, lineHeight: 43, textAlign: 'center' },
  big: { ...font.display, color: colors.sidebarText, fontSize: 56, lineHeight: 62, textAlign: 'center' },
  say: { ...font.title, color: colors.sidebarText, textAlign: 'center' },
  text: { ...font.body, color: colors.sidebarText, textAlign: 'center' },
  quiet: { ...font.small, color: colors.sidebarMuted, textAlign: 'center' },
  onDark: { flexDirection: 'row' },
  fact: { flexDirection: 'row', alignItems: 'center', gap: space(3), alignSelf: 'stretch', minHeight: 70, padding: space(3), borderRadius: 18, borderWidth: 1, borderColor: '#1F4A37', backgroundColor: 'rgba(3,22,14,0.55)' },
  factIcon: { width: 42, height: 42, borderRadius: 12, alignItems: 'center', justifyContent: 'center', backgroundColor: '#0F3A28' },
  quietButton: { minHeight: 46, paddingHorizontal: space(5), borderRadius: 14, borderWidth: 1, borderColor: '#2C5A45', alignItems: 'center', justifyContent: 'center' },
});
