import { useQuery } from '@tanstack/react-query';
import { router, useLocalSearchParams } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ScrollView, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { PenBar, useMarks } from '@/components/BoardMarks';
import { Logo, Wordmark } from '@/components/Logo';
import { MoveBoard, type Picked } from '@/components/MoveBoard';
import { Fingerprint, PRINT_RATIO } from '@/components/Fingerprint';
import { Below, Big, Input, Panel, sharedLayer, SwitchRow, useClip } from '@/components/social-ui';
import { Button, Card, ErrorBox, Icon, Loading, Segmented } from '@/components/ui';
import { useAccount } from '@/lib/account';
import { ApiError, type Color } from '@/lib/api';
import { guest, type GuestGame, type OpenTwin } from '@/lib/api-social';
import { buzz, buzzMove } from '@/lib/haptics';
import { playSound } from '@/lib/sound';
import { loadItem, saveItem } from '@/lib/storage';
import { colors, font, serif, space } from '@/lib/theme';

const START = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';
const NAME = 'repertoire-coach:guest-name';
const THINK_MS = 700; // the twin never answers instantly

/** Someone's twin, for whoever opens the link. The server holds the game, so a reload picks it up again. */
export default function GuestTwin() {
  const { code: raw } = useLocalSearchParams<{ code: string }>();
  const code = (raw ?? '').toUpperCase().replace(/[^A-Z0-9]/g, '');
  return <Twin key={code} code={code} />;
}

function Twin({ code }: { code: string }) {
  const { top, bottom } = useSafeAreaInsets();
  const saved = `repertoire-coach:guest-game:${code}`;
  const q = useQuery({
    queryKey: ['open-twin', code],
    queryFn: async (): Promise<{ twin: OpenTwin; game: (GuestGame & { token: string }) | null }> => {
      const token = loadItem(saved);
      const running = token ? await guest.state(token).catch((e) => (e instanceof ApiError && e.status === 404 ? null : Promise.reject(e))) : null;
      // A ten-minute code can run out during the game; the game goes on.
      const twin = await guest.twin(code).catch((e) => (running && e instanceof ApiError && e.status === 404 ? { ...running.twin, friend: null, adds_at_once: false } : Promise.reject(e)));
      return { twin, game: running && (!running.result || running.ending === 'timeout') ? { ...running, token: token! } : null };
    },
    retry: false,
    staleTime: Infinity,
    gcTime: 0,
  });
  const [game, setGame] = useState<(GuestGame & { token: string }) | null>(null);
  const shown = game ?? q.data?.game ?? null;
  const gone = q.error instanceof ApiError && q.error.status === 404;
  return (
    <ScrollView style={{ flex: 1, backgroundColor: colors.bg }} contentContainerStyle={[styles.page, { paddingTop: top + space(4), paddingBottom: bottom + space(8) }]} keyboardShouldPersistTaps="handled">
      <View style={styles.head}>
        <Logo size={26} />
        <Wordmark size={18} />
      </View>
      {q.isLoading && <Loading />}
      {gone && (
        <Card title="This code has run out" icon="clock">
          <Text style={font.body}>The link has been turned off, or a ten-minute code is no longer good. Ask your friend for a new one.</Text>
        </Card>
      )}
      {q.error && !gone && <ErrorBox error={q.error} onRetry={() => q.refetch()} />}
      {q.data &&
        (shown ? (
          <Play
            key={shown.token}
            first={shown}
            twin={q.data.twin}
            code={code}
            onAgain={() => {
              saveItem(saved, null);
              setGame(null);
              void q.refetch();
            }}
          />
        ) : (
          <Welcome
            code={code}
            twin={q.data.twin}
            onStart={(g) => {
              saveItem(saved, g.token);
              setGame(g);
            }}
          />
        ))}
    </ScrollView>
  );
}

function Welcome({ code, twin, onStart }: { code: string; twin: OpenTwin; onStart: (g: GuestGame & { token: string }) => void }) {
  const { user } = useAccount();
  const { width } = useWindowDimensions();
  const [asking, setAsking] = useState(false);
  const [name, setName] = useState(() => loadItem(NAME) ?? '');
  const [color, setColor] = useState<Color>('white');
  const [clock, setClock] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const go = async () => {
    setBusy(true);
    setError(null);
    saveItem(NAME, name.trim() || null);
    try {
      onStart(await guest.start(code, name.trim(), color, clock));
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  };
  const s = twin.score;
  const facts: [string, string][] = [...(s ? ([[String(s.guests), 'friends’ wins'], [String(s.twin), 'twin’s wins']] as [string, string][]) : twin.rating ? ([[`~${twin.rating}`, 'its rating']] as [string, string][]) : []), ['5+3', clock ? 'your clock' : 'clock, if you like']];
  return (
    <View style={{ width: '100%', maxWidth: 440, alignSelf: 'center', gap: space(4) }}>
      {twin.print && (
        <View style={styles.print}>
          <View style={{ width: Math.min(270, width - 120), aspectRatio: PRINT_RATIO }}>
            <Fingerprint id="guest-print" layer={sharedLayer(twin.print)} piece={twin.print.archetype.piece} />
          </View>
        </View>
      )}
      <View style={{ gap: space(1) }}>
        <Text style={[font.display, { textAlign: 'center', fontSize: 40, lineHeight: 46 }]} accessibilityRole="header">
          Play {twin.name}’s twin
        </Text>
        <Text style={[font.body, { color: colors.muted, textAlign: 'center' }]}>
          An AI that learned from {twin.learned ? `${twin.learned} of ` : ''}{twin.name}’s games.{'\n'}It opens like {twin.name}, and slips up like {twin.name}.
        </Text>
      </View>
      <View style={styles.facts}>
        {facts.map(([n, l], i) => (
          <View key={l} style={[styles.fact, i > 0 && { borderLeftWidth: 1, borderLeftColor: colors.line }]}>
            <Text style={styles.number}>{n}</Text>
            <Text style={font.small}>{l}</Text>
          </View>
        ))}
      </View>
      <View style={{ gap: space(2.5) }}>
        <Big title="Play now" icon="play" onPress={() => setAsking(true)} />
        {twin.friend === 'can' && <Big title={`Add ${twin.name} as a friend`} icon="user-plus" kind="line" onPress={() => router.push({ pathname: '/friends', params: { add: code } })} />}
        <Text style={[font.small, { textAlign: 'center' }]}>{twin.friend === 'friends' ? `You and ${twin.name} are friends` : twin.friend === 'you' ? 'This is what your friends see' : 'No account needed to play'}</Text>
      </View>
      {asking && (
        <Below onClose={() => setAsking(false)} label="Before you play">
          <View style={{ padding: space(2), gap: space(3) }}>
            <Text style={font.title}>Before you play</Text>
            {!user && <Input label="Your name" value={name} onChangeText={setName} placeholder={`Your name, so ${twin.name} knows who won`} maxLength={24} />}
            <Segmented value={color} onChange={setColor} options={[{ value: 'white', label: 'White' }, { value: 'black', label: 'Black' }]} />
            <SwitchRow icon="clock" label="Play with a clock (5+3)" on={clock} onChange={setClock} />
            <Big title={busy ? 'Starting…' : 'Start'} icon="play" disabled={busy} onPress={go} />
            {error != null && <ErrorBox error={error} />}
            <Text style={[font.tiny, { textAlign: 'center' }]}>
              {twin.name} sees your name, the moves and the result.
            </Text>
          </View>
        </Below>
      )}
    </View>
  );
}

const WHY: Record<string, string> = { checkmate: 'by checkmate', resign: 'by resignation', stalemate: 'by stalemate', threefold_repeti: 'by repetition', fivefold_repetit: 'by repetition', fifty_moves: 'by the fifty-move rule', seventyfive_move: 'by the fifty-move rule', insufficient_mat: 'with too few pieces left', too_long: 'after a very long game', timeout: 'on time' };

function Play({ first, twin, code, onAgain }: { first: GuestGame & { token: string }; twin: OpenTwin; code: string; onAgain: () => void }) {
  const { width, height } = useWindowDimensions();
  const [g, setG] = useState<GuestGame>(first);
  const [mine, setMine] = useState<Picked | null>(null); // my move, shown while the twin thinks
  const [error, setError] = useState<Error | null>(null);
  const [sure, setSure] = useState(false);
  const live = useRef(true);
  useEffect(() => {
    live.current = true;
    return () => {
      live.current = false;
    };
  }, []);
  const fens = useClip(START, g.moves);
  const fen = mine?.fen ?? fens[fens.length - 1];
  const marks = useMarks(fen);
  const size = Math.min(width - space(8), height - 260, 560);
  const send = useCallback(
    async (m: Picked) => {
      setMine(m);
      setError(null);
      const from = Date.now();
      try {
        const next = await guest.move(first.token, g.moves.length, m.uci);
        await new Promise((r) => setTimeout(r, Math.max(0, THINK_MS - (Date.now() - from))));
        if (!live.current) return;
        if (next.result) {
          buzz(next.result === 'win' ? 'good' : 'bad');
          playSound('end');
        }
        else buzzMove('');
        setG(next);
        setGot(Date.now());
        setNow(Date.now());
        setMine(null);
      } catch (e) {
        if (live.current) setError(e as Error);
      }
    },
    [first.token, g.moves.length],
  );
  const resign = async () => {
    setSure(false);
    try {
      setG(await guest.resign(first.token));
      setMine(null);
    } catch (e) {
      setError(e as Error);
    }
  };
  const over = g.result;
  // The server keeps the time; this only shows it, and asks when it seems to have run out.
  const [got, setGot] = useState(() => Date.now());
  const [now, setNow] = useState(() => Date.now());
  const ticking = g.running && !over && !mine;
  const left = g.left_ms == null ? null : Math.max(0, g.left_ms - (ticking ? now - got : 0));
  const low = useRef(false);
  useEffect(() => {
    if (!ticking) return;
    const t = setInterval(() => setNow(Date.now()), 200);
    return () => clearInterval(t);
  }, [ticking]);
  useEffect(() => {
    if (ticking && left != null && left < 10_000 && left > 0 && !low.current) {
      low.current = true;
      buzz('warn');
      playSound('low');
    }
  }, [ticking, left]);
  const out = ticking && left === 0;
  useEffect(() => {
    if (!out) return;
    const ask = () =>
      guest.state(first.token).then((s) => {
        if (!live.current) return;
        if (s.result) {
          buzz('bad');
          playSound('end');
        }
        setG(s);
        setGot(Date.now());
      }, () => {});
    const t = setInterval(ask, 1200);
    return () => clearInterval(t);
  }, [out, first.token]);
  const last = mine?.uci ?? g.moves[g.moves.length - 1] ?? null;
  return (
    <View style={{ width: Math.max(size, 280), gap: space(3), alignSelf: 'center' }}>
      <Text style={font.h2} accessibilityLiveRegion="polite" aria-live="polite">
        {over ? (over === 'win' ? `You beat ${twin.name}’s twin` : over === 'loss' ? `${twin.name}’s twin won` : 'A draw') + ` ${WHY[g.ending ?? ''] ?? ''}.` : mine ? (error ? 'Your move wasn’t sent' : `${twin.name}’s twin is thinking…`) : 'Your move.'}
      </Text>
      {left != null && (
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: space(2) }} accessibilityLabel={`Your clock: ${Math.ceil(left / 1000)} seconds`}>
          <Icon name="clock" size={16} color={left < 20_000 ? colors.bad : colors.muted} />
          <Text style={[font.h2, { fontVariant: ['tabular-nums'], color: left < 20_000 ? colors.bad : colors.ink }]}>
            {Math.floor(left / 60_000)}:{left < 10_000 ? (Math.floor(left / 100) / 10).toFixed(1).padStart(4, '0') : String(Math.floor(left / 1000) % 60).padStart(2, '0')}
          </Text>
          <Text style={font.small}>{g.running || over ? 'your clock' : 'starts after your first move'}</Text>
        </View>
      )}
      <MoveBoard key={fen} fen={fen} size={size} orientation={g.color} lastMove={last} onMove={over || mine ? undefined : send} marks={marks} />
      {!over && <PenBar marks={marks} />}
      {error && (
        <View style={{ gap: space(2) }}>
          <ErrorBox error={error} onRetry={mine ? () => void send(mine) : undefined} />
          {mine && <Button title="Take my move back" kind="secondary" onPress={() => (setMine(null), setError(null))} />}
        </View>
      )}
      {!over && g.moves.length > 0 && (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
          {sure ? (
            <>
              <Button title="Yes, resign" kind="secondary" icon="flag" onPress={resign} />
              <Button title="Keep playing" onPress={() => setSure(false)} />
            </>
          ) : (
            <Button title="Resign" kind="secondary" icon="flag" disabled={!!mine} onPress={() => setSure(true)} />
          )}
        </View>
      )}
      {over && <After twin={twin} code={code} g={g} onAgain={onAgain} />}
    </View>
  );
}

function After({ twin, code, g, onAgain }: { twin: OpenTwin; code: string; g: GuestGame; onAgain: () => void }) {
  return (
    <Panel>
      <Text style={[font.title, { color: colors.sidebarText }]}>{g.result === 'win' ? 'It fell for it.' : g.result === 'loss' ? 'It knows its tricks.' : 'Neither of you gave way.'}</Text>
      <Text style={[font.body, { color: colors.sidebarText }]}>
        {g.move_number} {g.move_number === 1 ? 'move' : 'moves'} against a computer that plays like {twin.name}. What would one that plays like you do?
      </Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
        <Button title="Make my own twin" kind="secondary" icon="cpu" onPress={() => router.push('/')} />
        {twin.friend === 'can' && <Button title={`Add ${twin.name} as a friend`} kind="secondary" icon="user-plus" onPress={() => router.push({ pathname: '/friends', params: { add: code } })} />}
        <Button title="Play again" kind="secondary" icon="rotate-ccw" onPress={onAgain} />
      </View>
    </Panel>
  );
}

const styles = StyleSheet.create({
  page: { width: '100%', maxWidth: 620, alignSelf: 'center', paddingHorizontal: space(4), gap: space(4) },
  print: { alignItems: 'center', paddingVertical: space(3), borderRadius: 28, backgroundColor: '#06291B' },
  facts: { flexDirection: 'row', borderRadius: 18, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.card },
  fact: { flex: 1, alignItems: 'center', paddingVertical: space(3) },
  number: { fontFamily: serif, fontSize: 28, lineHeight: 33, color: colors.ink },
  head: { flexDirection: 'row', alignItems: 'center', gap: space(2) },
});
