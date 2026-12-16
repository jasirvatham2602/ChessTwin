import { useQuery } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useRef, useState } from 'react';
import { PanResponder, Platform, Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import { api, type EvidenceLevel, type PrintRegion, type PrintVersus, type ReadyPrint } from '@/lib/api';
import { extras } from '@/lib/api-extras';
import { sharePrint, SIZES, type ShareSize } from '@/lib/share-print';
import { monthName } from '@/lib/format';
import { usePlayer } from '@/lib/player';
import { colors, font, mono, radius, sans, space, WIDE } from '@/lib/theme';

import { Board } from './Board';
import { Fingerprint, PRINT_RATIO, REGIONS, type Layer, type Tone } from './Fingerprint';
import { Button, Card, Chip, ErrorBox, EvidenceTag, Segmented } from './ui';
import { Zoomable } from './Zoomable';

type Mode = 'identity' | 'ability' | 'evolution';
const MODES = [
  { value: 'identity' as Mode, label: 'Identity' },
  { value: 'ability' as Mode, label: 'Ability' },
  { value: 'evolution' as Mode, label: 'Evolution' },
];
const ABOUT: Record<Mode, string> = {
  identity: 'What you naturally choose, compared with players at your rating in the same positions.',
  ability: 'Where you do best against the opponents you actually faced, relative to your own overall level.',
  evolution: 'How your choices have changed. Drag the line to compare.',
};
const VERSUS: { value: PrintVersus; label: string }[] = [
  { value: 'half', label: 'Older half' },
  { value: '1m', label: '1 month' },
  { value: '3m', label: '3 months' },
  { value: '6m', label: '6 months' },
  { value: '12m', label: '1 year' },
  { value: 'peak', label: 'Best rating' },
  { value: '20', label: 'A date' },
];
const toneOf = (e: EvidenceLevel): Tone => (e === 'confirmed' || e === 'supported' ? 'gold' : e === 'emerging' ? 'emerald' : 'faint');

const everyRegion = <T,>(f: (r: PrintRegion) => T) => Object.fromEntries(REGIONS.map((r) => [r, f(r)])) as Record<PrintRegion, T>;

/** The print of who someone is (identity), or of what they do well (ability). */
export function layerOf(p: ReadyPrint, mode: Mode = 'identity'): Layer {
  return {
    visual: p.visual,
    looks: everyRegion((r) => {
      const x = p.regions[r];
      return mode === 'ability'
        ? { level: x.ability.score, tone: toneOf(x.ability.evidence), light: x.ability.evidence === 'supported' && (x.ability.points ?? 0) > 0 }
        : { level: x.preference, tone: toneOf(x.evidence), light: x.evidence === 'confirmed' && Math.abs((x.preference ?? 0.5) - 0.5) > 0.25 };
    }),
  };
}

export function useChessPrint(username: string, versus: PrintVersus = 'half') {
  return useQuery({
    queryKey: ['chessprint', username, versus],
    queryFn: () => api.chessprint(username, versus),
    staleTime: 60_000,
    refetchInterval: (q) => (q.state.data?.state === 'building' ? 1500 : false),
    placeholderData: (before) => before,
  });
}

export function ChessPrint({ username }: { username: string }) {
  const [versus, setVersus] = useState<PrintVersus>('half');
  const q = useChessPrint(username, versus);
  if (q.error) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;
  const d = q.data;
  if (!d) return <Waiting text="Opening your ChessPrint…" />;
  if (d.state === 'building')
    return <Waiting text="Drawing your ChessPrint" detail={`Reading your decisions: ${d.done} of ${d.total} games. This only happens once for each game.`} pct={d.total ? d.done / d.total : 0} />;
  if (d.state === 'few') return <Waiting text="Your ChessPrint is waiting for more games" detail={`It needs ${d.needed} games to say anything fair about your style. You have ${d.games}.`} />;
  if (d.state === 'unavailable') return <Waiting text="The ChessPrint isn't set up on this server" detail="It needs the base move-prediction network and onnxruntime, like the Chess twin." />;
  if (d.state === 'error') return <ErrorBox error={`Your ChessPrint could not be drawn: ${d.error}`} onRetry={() => q.refetch()} />;
  return <Print username={username} p={d} versus={versus} setVersus={setVersus} />;
}

function Waiting({ text, detail, pct }: { text: string; detail?: string; pct?: number }) {
  return (
    <View style={[styles.panel, { padding: space(8), gap: space(3), alignItems: 'center' }]} accessibilityLiveRegion="polite">
      <Text style={[font.title, { color: colors.sidebarText, textAlign: 'center' }]}>{text}</Text>
      {detail && <Text style={[font.body, { color: colors.sidebarMuted, textAlign: 'center', maxWidth: 440 }]}>{detail}</Text>}
      {pct !== undefined && (
        <View style={styles.track}>
          <View style={[styles.fill, { width: `${Math.max(3, pct * 100)}%` }]} />
        </View>
      )}
    </View>
  );
}

function Print({ username, p, versus, setVersus }: { username: string; p: ReadyPrint; versus: PrintVersus; setVersus: (v: PrintVersus) => void }) {
  const { width } = useWindowDimensions();
  const wide = width >= WIDE + 60;
  const [mode, setMode] = useState<Mode>('identity');
  const [picked, pick] = useState<PrintRegion | null>(null);
  const [split, setSplit] = useState(0.5);
  const [legend, setLegend] = useState(false);
  const evo = p.evolution;
  const compare = mode === 'evolution' && evo.ready;
  const layer: Layer = compare
    ? { visual: evo.now_visual, looks: everyRegion((r) => ({ level: evo.now_preference[r], tone: 'gold' })) }
    : layerOf(p, mode);
  const then: Layer | undefined = compare
    ? { visual: evo.then_visual, looks: everyRegion((r) => ({ level: evo.then_preference[r], tone: 'silver' })) }
    : undefined;

  return (
    <View style={{ flexDirection: wide ? 'row' : 'column', gap: space(5), alignItems: 'stretch' }}>
      <View style={[styles.panel, wide ? { width: 440 } : { width: '100%' }]}>
        <View style={{ padding: space(5), paddingBottom: space(2), gap: 2 }}>
          <Text style={styles.eyebrow}>YOUR CHESSPRINT</Text>
          <Text style={[font.title, { color: colors.sidebarText }]}>{p.archetype.name}</Text>
          {p.archetype.secondary && <Text style={[font.small, { color: colors.gold }]}>With elements of the {p.archetype.secondary}</Text>}
        </View>
        <Zoomable>
        <Art id="chessprint-art" split={compare ? split : null} setSplit={setSplit}>
          <Fingerprint layer={layer} then={then} split={split} piece={p.archetype.piece} selected={mode === 'evolution' ? null : picked} onSelect={mode === 'evolution' ? undefined : (r) => pick(r === picked ? null : r)} />
        </Art>
        </Zoomable>
        {compare && (
          <View style={styles.ends}>
            <Text style={styles.end}>
              {evo.then.start} – {evo.then.end}
            </Text>
            <Text style={[styles.end, { color: colors.gold }]}>
              {evo.now.start} – {evo.now.end}
            </Text>
          </View>
        )}
        <Pressable onPress={() => setLegend(!legend)} accessibilityRole="button" accessibilityState={{ expanded: legend }} style={styles.legendToggle}>
          <Text style={[font.small, { color: colors.sidebarMuted, textDecorationLine: 'underline' }]}>{legend ? 'Hide the legend' : 'What do the lines mean?'}</Text>
        </Pressable>
        {legend && <Legend p={p} />}
      </View>

      <View style={{ flex: wide ? 1 : undefined, gap: space(4), minWidth: 0 }}>
        <View style={{ gap: space(2) }}>
          <Segmented options={MODES} value={mode} onChange={(m) => setMode(m)} />
          <Text style={font.small}>{ABOUT[mode]}</Text>
        </View>
        {mode === 'evolution' ? (
          <Evolution p={p} versus={versus} setVersus={setVersus} />
        ) : (
          <>
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
              {REGIONS.map((r) => (
                <Chip key={r} label={p.regions[r].title} active={picked === r} onPress={() => pick(picked === r ? null : r)} />
              ))}
            </View>
            {picked ? <Region username={username} p={p} region={picked} mode={mode} /> : <Overview p={p} mode={mode} pick={pick} />}
          </>
        )}
        <SharePanel username={username} p={p} />
      </View>
    </View>
  );
}

/** The artwork, with a draggable divider when two periods are compared. */
function Art({ id, split, setSplit, children }: { id: string; split: number | null; setSplit: (x: number) => void; children: React.ReactNode }) {
  const w = useRef(1);
  const from = useRef(0.5);
  const latest = useRef(split);
  latest.current = split;
  const pan = useRef(
    PanResponder.create({
      onStartShouldSetPanResponder: () => latest.current !== null,
      onMoveShouldSetPanResponder: () => latest.current !== null,
      onPanResponderTerminationRequest: () => false,
      onPanResponderGrant: () => {
        from.current = latest.current ?? 0.5;
      },
      onPanResponderMove: (_, g) => setSplit(Math.max(0, Math.min(1, from.current + g.dx / w.current))),
    }),
  ).current;
  const move = (by: number) => setSplit(Math.max(0, Math.min(1, (split ?? 0.5) + by)));
  return (
    <View
      nativeID={id}
      {...(split === null ? {} : pan.panHandlers)}
      onLayout={(e) => {
        w.current = e.nativeEvent.layout.width || 1;
      }}
      accessible={split !== null}
      accessibilityRole={split === null ? undefined : 'adjustable'}
      accessibilityLabel={split === null ? undefined : 'Compare the two periods'}
      accessibilityActions={split === null ? undefined : [{ name: 'increment' }, { name: 'decrement' }]}
      onAccessibilityAction={(e) => move(e.nativeEvent.actionName === 'increment' ? 0.1 : -0.1)}
      style={[
        { width: '100%', maxWidth: 440, alignSelf: 'center', aspectRatio: PRINT_RATIO },
        split !== null && Platform.OS === 'web' && ({ cursor: 'ew-resize', touchAction: 'pan-y', userSelect: 'none' } as object),
      ]}
    >
      {children}
    </View>
  );
}

function Overview({ p, mode, pick }: { p: ReadyPrint; mode: Mode; pick: (r: PrintRegion) => void }) {
  const ability = mode === 'ability';
  const strength = (r: PrintRegion) => Math.abs(((ability ? p.regions[r].ability.score : p.regions[r].preference) ?? 0.5) - 0.5);
  const clear = (r: PrintRegion) => (ability ? p.regions[r].ability.evidence : p.regions[r].evidence) !== 'inconclusive';
  const top = REGIONS.filter(clear).sort((a, b) => strength(b) - strength(a)).slice(0, 3);
  return (
    <Card>
      <View style={{ gap: space(4) }}>
        {!ability && (
          <View style={{ gap: space(1.5) }}>
            <Text style={font.title}>{p.archetype.about}</Text>
            {p.surprise && <Text style={[font.body, { color: colors.muted }]}>{p.surprise}</Text>}
          </View>
        )}
        {top.length === 0 && (
          <Text style={font.body}>
            {ability
              ? 'No situation stands out yet. This needs engine analysis of more of your games, and it fills in as they are analyzed.'
              : 'Nothing stands out yet: your choices are close to those of other players at your rating.'}
          </Text>
        )}
        {top.map((r, i) => {
          const x = p.regions[r];
          return (
            <Pressable key={r} onPress={() => pick(r)} accessibilityRole="button" style={({ pressed }) => [styles.line, i === 0 && ability && { borderTopWidth: 0, paddingTop: 0 }, pressed && { opacity: 0.6 }]}>
              <View style={{ flex: 1, gap: 2 }}>
                <Text style={[font.body, { fontWeight: '600' }]}>{ability ? abilityHead(p, r) : x.headline}</Text>
                <Text style={font.small}>{x.title}</Text>
              </View>
              <EvidenceTag evidence={ability ? x.ability.evidence : x.evidence} />
            </Pressable>
          );
        })}
        <Text style={font.tiny}>
          From your latest {p.games} games, {p.start} to {p.end}. Tap part of the print to see what is behind it.
        </Text>
      </View>
    </Card>
  );
}

function abilityHead(p: ReadyPrint, r: PrintRegion) {
  const a = p.regions[r].ability;
  if (a.points == null) return `Not enough analyzed games: ${a.context}`;
  if (a.evidence === 'inconclusive') return `About your usual level: ${a.context}`;
  return `${a.points > 0 ? 'You do better than usual' : 'You slip more than usual'}: ${a.context}`;
}

function Region({ username, p, region, mode }: { username: string; p: ReadyPrint; region: PrintRegion; mode: Mode }) {
  const [more, setMore] = useState(false);
  const x = p.regions[region];
  const a = x.ability;
  const ability = mode === 'ability';
  const ex = x.example;
  return (
    <Card>
      <View style={{ gap: space(4) }}>
        <View style={{ gap: space(2) }}>
          <EvidenceTag evidence={ability ? a.evidence : x.evidence} />
          <Text style={font.title} accessibilityLiveRegion="polite">
            {ability ? abilityHead(p, region) : x.headline}
          </Text>
          <Text style={font.body}>
            {!ability
              ? x.text
              : a.points == null
                ? 'Findings about how well you play need engine analysis. Analyze more of your games from Home.'
                : `Against the opponents in your games, you ${a.points >= 0 ? 'save' : 'lose'} ${Math.abs(a.points).toFixed(1)} more win-chance points per move here than you do overall.`}
          </Text>
        </View>
        {ex && !ability && (
          <View style={styles.example}>
            <Board fen={ex.fen} size={156} orientation={ex.color} arrows={[{ from: ex.uci.slice(0, 2), to: ex.uci.slice(2, 4) }]} />
            <View style={{ flex: 1, minWidth: 180, gap: space(2) }}>
              <Text style={{ fontFamily: mono, fontSize: 15, color: colors.ink }}>
                {Math.ceil(ex.ply / 2)}
                {ex.ply % 2 ? '.' : '…'} {ex.san}
              </Text>
              <Text style={font.body}>{ex.caption}</Text>
              <Text style={font.small}>
                vs {ex.opponent}, {ex.date}
                {ex.opening ? ` · ${ex.opening}` : ''}
              </Text>
            </View>
          </View>
        )}
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
          {ex && !ability && <Button title="Open the game" onPress={() => router.push({ pathname: '/game', params: { id: String(ex.id), ply: String(ex.ply) } })} />}
          {ex && !ability && (
            <Button title="Play it out against my twin" kind="secondary" onPress={() => router.push({ pathname: '/play', params: { fen: ex.fen, variant: 'like' } })} />
          )}
          <Button
            title="Ask the coach"
            kind="secondary"
            onPress={() => router.push({ pathname: '/coach', params: { q: ability ? `How well do I play in this situation: ${a.context}?` : `Explain this part of my style: ${x.title.toLowerCase()}.` } })}
          />
        </View>
        <Button title={more ? 'Hide the evidence' : 'Show the evidence'} kind="link" onPress={() => setMore(!more)} />
        {more &&
          (ability ? (
            <Text style={font.small}>
              {a.moves.toLocaleString()} of your moves in {a.games} analyzed games. The comparison uses your opponents&apos; moves in the same kind of situation, and takes out the gap
              between you overall, so being the stronger player doesn&apos;t make everything look like a strength.
            </Text>
          ) : (
            <View style={{ gap: space(2) }}>
              {x.details.map((d) => (
                <View key={d.name} style={styles.detail}>
                  <Text style={[font.small, { flex: 1, minWidth: 180, color: colors.ink }]}>How often you {d.name}</Text>
                  <Text style={styles.num}>
                    {d.played_pct ?? '—'}% vs {d.expected_pct ?? '—'}% expected
                  </Text>
                  <Text style={font.tiny}>
                    opponents {d.opponents_pct ?? '—'}% vs {d.opponents_expected_pct ?? '—'}% · {d.decisions.toLocaleString()} decisions
                  </Text>
                </View>
              ))}
              <Text style={font.tiny}>
                “Expected” is what a network trained on 1.5 million human positions says players of that rating choose in exactly these positions. Your opponents are measured the same way, which
                cancels out the network&apos;s own habits.
              </Text>
            </View>
          ))}
      </View>
    </Card>
  );
}

function Evolution({ p, versus, setVersus }: { p: ReadyPrint; versus: PrintVersus; setVersus: (v: PrintVersus) => void }) {
  const evo = p.evolution;
  const { username } = usePlayer();
  const dated = versus.startsWith('20');
  const [picking, setPicking] = useState(dated);
  const [pair, setPair] = useState<PrintRegion | null>(null);
  const months = useQuery({ queryKey: ['versions', username], queryFn: () => api.versions(username!), enabled: !!username && picking }).data?.months;
  return (
    <Card>
      <View style={{ gap: space(4) }}>
        <View style={{ gap: space(2) }}>
          <Text style={[font.small, { fontWeight: '600', color: colors.ink }]}>Compare with</Text>
          <Segmented
            options={VERSUS}
            value={picking ? '20' : versus}
            onChange={(v) => {
              setPicking(v === '20');
              if (v !== '20') setVersus(v);
            }}
          />
          {picking && (
            <View style={{ gap: space(2) }}>
              <Text style={font.small}>Compare your games before and after the start of:</Text>
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(1.5) }}>
                {months?.slice(1).map((m) => <Chip key={m.month} label={monthName(m.month)} active={versus === `${m.month}-01`} onPress={() => setVersus(`${m.month}-01` as PrintVersus)} />)}
              </View>
            </View>
          )}
          {versus === 'peak' && !picking && <Text style={font.small}>Before and after your highest rating, averaged over 20 games at your most played speed.</Text>}
        </View>
        {!evo.ready ? (
          <Text style={font.body}>{evo.reason}</Text>
        ) : evo.changes.length === 0 ? (
          <View style={{ gap: space(1.5) }}>
            <Text style={font.title}>Your style has held steady</Text>
            <Text style={font.body}>The two prints differ a little, but no more than your games vary from week to week. A real change shows up here once it is too large to be chance.</Text>
          </View>
        ) : (
          evo.changes.map((c) => (
            <View key={c.region} style={styles.line}>
              <View style={{ flex: 1, gap: 2 }}>
                <Text style={[font.body, { fontWeight: '600' }]}>{c.text}</Text>
                <Text style={font.small}>{c.title}</Text>
              </View>
              <EvidenceTag evidence="supported" />
              <Button title="Compare two games" kind="secondary" onPress={() => setPair(pair === c.region ? null : c.region)} />
            </View>
          ))
        )}
        {evo.ready && pair && <TwoGames username={username!} region={pair} versus={versus} />}
        {evo.ready && (
          <Text style={font.tiny}>
            Silver: {evo.then.games} games. Gold: {evo.now.games} games. Each period is measured against what players of your rating at the time choose in the same positions, so a new opening or a
            higher rating isn&apos;t counted as a change in style.
          </Text>
        )}
      </View>
    </Card>
  );
}

/** The same side of chess in an older game and a newer one. */
function TwoGames({ username, region, versus }: { username: string; region: PrintRegion; versus: PrintVersus }) {
  const q = useQuery({ queryKey: ['print-pair', username, region, versus], queryFn: () => extras.pair(username, region, versus) });
  if (q.error) return <ErrorBox error={q.error} />;
  if (!q.data) return <Text style={font.small}>Choosing two games…</Text>;
  const side = (g: typeof q.data.then, title: string) => (
    <View style={{ flex: 1, minWidth: 220, gap: space(2) }}>
      <Text style={[font.small, { fontWeight: '600', color: colors.ink }]}>{title}</Text>
      {g ? (
        <>
          <Pressable onPress={() => router.push({ pathname: '/game', params: { id: String(g.id), ply: String(g.ply) } })} accessibilityRole="link" accessibilityLabel={`Open the game against ${g.opponent}`}>
            <Board fen={g.fen} size={220} orientation={g.color} arrows={[{ from: g.uci.slice(0, 2), to: g.uci.slice(2, 4) }]} />
          </Pressable>
          <Text style={font.body}>
            {Math.ceil(g.ply / 2)}
            {g.ply % 2 ? '.' : '…'} {g.san}. {g.caption}
          </Text>
          <Text style={font.tiny}>
            vs {g.opponent} · {g.date}
          </Text>
        </>
      ) : (
        <Text style={font.small}>No clear example in this period.</Text>
      )}
    </View>
  );
  return (
    <View style={{ gap: space(2) }}>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(5) }}>
        {side(q.data.then, 'Then')}
        {side(q.data.now, 'Now')}
      </View>
      <Text style={font.tiny}>Picked because they show the change clearly. The change itself was measured over all the games.</Text>
    </View>
  );
}

function Legend({ p }: { p: ReadyPrint }) {
  const v = p.visual;
  const word = (x: number, low: string, mid: string, high: string) => (x < 0.4 ? low : x > 0.6 ? high : mid);
  const rows: [string, string][] = [
    ['Central piece', `Your archetype: the ${p.archetype.name}`],
    ['Thickness', 'How strongly you lean toward that side of chess'],
    ['Spacing', `${word(v.density, 'Open: you prefer clear positions', 'In between', 'Dense: you seek complicated positions')}`],
    ['Waves', `${word(v.curvature, 'Calm: you play quietly', 'In between', 'Strong: you play dynamically')}`],
    ['Forks', `Your repertoire is as varied as ${v.openings} equally common openings`],
    ['Breaks', `In positions you know, you repeat your usual move ${v.same_move_pct}% of the time`],
    ['Gold', 'Established: it passed the statistical checks'],
    ['Emerald', 'Emerging: visible, but not certain yet'],
    ['Dim green', 'Close to typical for your rating'],
    ['Points of light', 'Something that clearly stands out'],
  ];
  return (
    <View style={{ paddingHorizontal: space(5), paddingBottom: space(5), gap: space(1.5) }}>
      {rows.map(([a, b]) => (
        <View key={a} style={{ flexDirection: 'row', gap: space(3) }}>
          <Text style={[font.small, { width: 104, color: colors.gold }]}>{a}</Text>
          <Text style={[font.small, { flex: 1, color: colors.sidebarText }]}>{b}</Text>
        </View>
      ))}
    </View>
  );
}

function SharePanel({ username, p }: { username: string; p: ReadyPrint }) {
  const [open, setOpen] = useState(false);
  const [size, setSize] = useState<ShareSize>('square');
  const [named, setNamed] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const name = username.replace(/^(chesscom|pgn):/, '');
  const go = async () => {
    setError(null);
    try {
      await sharePrint(
        {
          name: named ? name : null,
          archetype: p.archetype.name,
          secondary: p.archetype.secondary,
          opening: p.signature_opening?.name ?? null,
          line: p.archetype.about,
        },
        size,
        'chessprint-art',
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };
  return (
    <View style={{ gap: space(3) }}>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
        <Button title="Play my twin" icon="play" onPress={() => router.navigate('/play')} />
        <Button title={open ? 'Close sharing' : 'Share my ChessPrint'} icon="share-2" kind="secondary" onPress={() => setOpen(!open)} />
      </View>
      {open && (
        <Card>
          <View style={{ gap: space(3) }}>
            <Text style={font.small}>A picture of your print, archetype and most played opening. No games, no rating, and no name unless you add it.</Text>
            {Platform.OS === 'web' && (
              <Segmented options={(Object.keys(SIZES) as ShareSize[]).map((s) => ({ value: s, label: SIZES[s].label }))} value={size} onChange={setSize} />
            )}
            <Chip label={`Show my name (${name})`} active={named} onPress={() => setNamed(!named)} />
            <Button title={Platform.OS === 'web' ? 'Download picture' : 'Share'} icon="download" onPress={go} />
            {error && <Text style={[font.small, { color: colors.bad }]}>{error}</Text>}
          </View>
        </Card>
      )}
    </View>
  );
}

/** The dark panel on Home: the print in small, who you are, and the way to the rest. */
export function TwinStatus({ username, trained, stacked }: { username: string; trained: string; stacked?: boolean }) {
  const q = useChessPrint(username);
  const d = q.data;
  const ready = d?.state === 'ready' ? d : null;
  return (
    <View style={[styles.panel, { flexDirection: stacked ? 'row' : 'column', alignItems: stacked ? 'center' : 'stretch' }]}>
      {ready && (
        <Pressable onPress={() => router.navigate('/twin')} accessibilityRole="link" accessibilityLabel="Explore your ChessPrint" style={{ width: stacked ? 128 : '100%', maxWidth: 270, alignSelf: 'center' }}>
          <View style={{ aspectRatio: PRINT_RATIO }}>
            <Fingerprint id="mini" layer={layerOf(ready)} piece={ready.archetype.piece} marks={!stacked} />
          </View>
        </Pressable>
      )}
      <View style={{ flex: stacked ? 1 : undefined, padding: space(stacked ? 4 : 5), gap: space(2), minWidth: 0 }}>
        <Text style={styles.eyebrow}>YOUR TWIN</Text>
        <Text style={[font.title, { color: colors.sidebarText }, stacked && { fontSize: 24, lineHeight: 28 }]}>
          {ready ? ready.archetype.name : d?.state === 'building' ? 'Getting to know you…' : 'Your ChessPrint'}
        </Text>
        <Text style={[font.small, { color: colors.sidebarMuted }]}>
          {d?.state === 'building' ? `Reading your decisions: ${d.done} of ${d.total} games. ` : ''}
          {d?.state === 'few' ? `It needs ${d.needed} games. You have ${d.games}. ` : ''}
          {trained}
        </Text>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2), marginTop: space(1) }}>
          <PanelButton title="Play my twin" solid onPress={() => router.navigate('/play')} />
          <PanelButton title="Explore" onPress={() => router.navigate('/twin')} />
        </View>
      </View>
    </View>
  );
}

/** Buttons on the dark panels look the same in both themes. */
export function PanelButton({ title, onPress, solid }: { title: string; onPress: () => void; solid?: boolean }) {
  return (
    <Pressable onPress={onPress} accessibilityRole="button" style={({ pressed }) => [styles.panelButton, solid && { backgroundColor: colors.gold, borderColor: colors.gold }, pressed && { opacity: 0.7 }]}>
      <Text style={{ fontFamily: sans, fontSize: 14.5, fontWeight: '600', color: solid ? '#1E1606' : colors.sidebarText }}>{title}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  panel: { backgroundColor: '#06291B', borderRadius: 20, overflow: 'hidden' },
  eyebrow: { fontFamily: sans, color: colors.gold, letterSpacing: 1.6, fontSize: 11.5, lineHeight: 16, fontWeight: '600' },
  track: { width: '100%', maxWidth: 360, height: 6, borderRadius: 3, backgroundColor: 'rgba(255,255,255,0.12)', overflow: 'hidden' },
  fill: { height: 6, backgroundColor: colors.gold },
  ends: { flexDirection: 'row', justifyContent: 'space-between', paddingHorizontal: space(5), paddingTop: space(2) },
  end: { fontFamily: sans, fontSize: 12, lineHeight: 16, color: '#C3CEC8' },
  legendToggle: { alignSelf: 'center', minHeight: 44, justifyContent: 'center', paddingHorizontal: space(4) },
  line: { flexDirection: 'row', alignItems: 'center', gap: space(3), borderTopWidth: 1, borderTopColor: colors.line, paddingTop: space(3) },
  example: { flexDirection: 'row', flexWrap: 'wrap', gap: space(4), alignItems: 'center', padding: space(3), borderRadius: radius.md, backgroundColor: colors.bg },
  detail: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'baseline', columnGap: space(3), rowGap: 2, borderTopWidth: 1, borderTopColor: colors.line, paddingTop: space(2) },
  num: { fontFamily: sans, fontSize: 13.5, lineHeight: 19, fontWeight: '600', color: colors.ink, fontVariant: ['tabular-nums'] },
  panelButton: { minHeight: 44, paddingHorizontal: space(4), borderRadius: radius.md, borderWidth: 1, borderColor: 'rgba(255,255,255,0.28)', alignItems: 'center', justifyContent: 'center' },
});
