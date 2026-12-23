import { useEffect, useState } from 'react';
import { Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import type { GuessResult, GuessRound, RoundAnswer } from '@/lib/api-social';
import { buzz } from '@/lib/haptics';
import { colors, font, serif, space } from '@/lib/theme';

import { Board } from './Board';
import { Big, PhoneHeader, Steps, useClip } from './social-ui';
import { ErrorBox, Icon } from './ui';

const STEP_MS = 900;
const ENOUGH = 100; // guesses (20 whole sets) before others' results are worth a sentence

/**
 * Rounds of two clips from the same position. Each guess is answered at once by the server; the whole set is sent at the
 * end, and only that is counted.
 */
export function GuessRounds({
  rounds,
  name,
  everyone,
  check,
  send,
  after,
  onClose,
}: {
  rounds: GuessRound[];
  /** Whose games these are; "you" on their own page. */
  name: string;
  everyone?: { guesses: number; fooled: number };
  check: (round: number, pick: number) => Promise<RoundAnswer>;
  send: (picks: number[]) => Promise<GuessResult>;
  after: (r: GuessResult) => React.ReactNode;
  onClose: () => void;
}) {
  const [picks, setPicks] = useState<number[]>([]);
  const [answers, setAnswers] = useState<RoundAnswer[]>([]);
  const [look, setLook] = useState(0); // the round on screen
  const [watching, setWatching] = useState(0); // the clip in focus
  const [result, setResult] = useState<GuessResult | null>(null);
  const [error, setError] = useState<{ e: unknown; again: () => void } | null>(null);
  const [busy, setBusy] = useState(false);
  const mine = name === 'you';
  const total = rounds.length;
  const right = answers.filter((a) => a.right).length;
  const answer = answers[look];

  const pick = async (side: number) => {
    setBusy(true);
    setError(null);
    try {
      const a = await check(look, side);
      buzz(a.right ? 'good' : 'bad');
      setPicks([...picks, side]);
      setAnswers([...answers, a]);
      setWatching(a.human);
    } catch (e) {
      setError({ e, again: () => void pick(side) });
    }
    setBusy(false);
  };
  const next = () => {
    buzz('tick');
    if (look + 1 < total) {
      setLook(look + 1);
      setWatching(0);
      return;
    }
    setBusy(true);
    setError(null);
    send(picks)
      .then(setResult, (e) => setError({ e, again: next }))
      .finally(() => setBusy(false));
  };

  // What others manage, once there are enough of them.
  const others = everyone && everyone.guesses >= ENOUGH ? `Friends get ${Math.round(((everyone.guesses - everyone.fooled) / everyone.guesses) * total * 10) / 10} of ${total} on average` : 'Guessing gets about half right';

  if (result) {
    const n = total - result.fooled;
    return (
      <View style={styles.column}>
        <PhoneHeader title="Guess the human" onBack={onClose} close />
        <View style={[styles.score, { paddingVertical: space(7), flexDirection: 'column', gap: space(2) }]}>
          <Text style={[styles.big, { fontSize: 72, lineHeight: 78 }]}>
            {n}/{total}
          </Text>
          <Text style={[font.title, { color: '#F5F2E9', textAlign: 'center' }]}>
            {n === total ? 'Nobody fools you.' : mine ? `Your twin fooled you ${times(result.fooled)}.` : `The twin fooled you ${times(result.fooled)}.`}
          </Text>
          <Text style={[font.body, { color: colors.sidebarMuted, textAlign: 'center' }]}>{others}</Text>
        </View>
        {after(result)}
      </View>
    );
  }
  return (
    <View style={styles.column}>
      <PhoneHeader onBack={onClose} close>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: space(3), paddingRight: space(2.5) }}>
          <Steps of={total} at={look} />
          <Text style={[font.body, { fontWeight: '600' }]}>
            {look + 1} of {total}
          </Text>
        </View>
      </PhoneHeader>
      <View style={{ gap: space(1) }}>
        <Text style={[font.display, { fontSize: 38, lineHeight: 43 }]} accessibilityRole="header">
          Guess the human
        </Text>
        <Text style={[font.body, { color: colors.muted }]}>
          {mine ? 'One of these is really you. The other is your twin.' : `One of these is really ${name}. The other is the twin.`} Same position, {rounds[look].clips[0].length / 2} moves each, {rounds[look].color === 'white' ? 'White' : 'Black'} is {mine ? 'you' : name}.
        </Text>
      </View>
      <Pair key={look} round={rounds[look]} focus={watching} onFocus={setWatching} human={answer?.human} mine={mine} name={name} />
      {error && <ErrorBox error={error.e} onRetry={error.again} />}
      {answer ? (
        <Big title={look + 1 < total ? 'Next round' : 'See my result'} icon="arrow-right" disabled={busy} onPress={next} />
      ) : (
        <View style={{ gap: space(2.5) }}>
          {[0, 1].map((i) => (
            <Big key={i} title={mine ? `${'AB'[i]} is really me` : `${'AB'[i]} is the real ${name}`} icon="user" kind={i === watching ? 'main' : 'line'} disabled={busy} onPress={() => void pick(i)} />
          ))}
        </View>
      )}
      {answers.length > 0 && (
        <View style={styles.score} accessibilityLiveRegion="polite">
          <Text style={styles.big}>
            {right}/{answers.length}
          </Text>
          <View style={{ flex: 1 }}>
            <Text style={[font.body, { color: '#F5F2E9', fontWeight: '600' }]}>{answer ? (answer.right ? 'Right.' : 'The twin fooled you.') : right === answers.length ? 'Nobody’s fooling you yet' : 'So far'}</Text>
            <Text style={[font.small, { color: colors.sidebarMuted }]}>{others}</Text>
          </View>
        </View>
      )}
    </View>
  );
}

const times = (n: number) => (n === 1 ? 'once' : n === 2 ? 'twice' : `${n} times`);

/** Both clips. They play together until one is touched; then that one steps on its own. */
function Pair({ round, focus, onFocus, human, mine, name }: { round: GuessRound; focus: number; onFocus: (i: number) => void; human?: number; mine: boolean; name: string }) {
  const { width } = useWindowDimensions();
  const [at, setAt] = useState([0, 0]);
  const [playing, setPlaying] = useState([true, true]);
  const a = useClip(round.fen, round.clips[0]);
  const b = useClip(round.fen, round.clips[1]);
  const end = round.clips[0].length;
  const moving = [0, 1].some((i) => playing[i] && at[i] < end);
  useEffect(() => {
    if (!moving) return;
    const t = setTimeout(() => setAt((x) => x.map((n, i) => (playing[i] && n < end ? n + 1 : n))), STEP_MS);
    return () => clearTimeout(t);
  }, [moving, at, playing, end]);
  const size = Math.floor((Math.min(width - space(8), 560) - space(2.5)) / 2) - 18;
  const put = <T,>(list: T[], i: number, v: T) => list.map((x, j) => (j === i ? v : x));
  const toggle = (i: number) => {
    onFocus(i);
    if (at[i] >= end) setAt(put(at, i, 0));
    setPlaying(put(playing, i, at[i] >= end || !playing[i]));
  };
  const step = (i: number, by: number) => {
    onFocus(i);
    setPlaying(put(playing, i, false));
    setAt(put(at, i, Math.max(0, Math.min(end, at[i] + by))));
  };
  return (
    <View style={{ flexDirection: 'row', gap: space(2.5) }}>
      {[a, b].map((fens, i) => {
        const known = human !== undefined;
        const on = known ? human === i : focus === i;
        return (
          <View key={i} style={[styles.clip, on && { borderColor: known ? colors.accent : '#E5C78E' }]}>
            <Pressable onPress={() => onFocus(i)} accessibilityRole="button" accessibilityLabel={`Game ${'AB'[i]}`} style={{ borderRadius: 9, overflow: 'hidden' }}>
              <Board fen={fens[at[i]]} size={size} orientation={round.color} lastMove={at[i] ? round.clips[i][at[i] - 1] : null} />
            </Pressable>
            <View style={{ flexDirection: 'row', alignItems: 'center', paddingLeft: 2 }}>
              <Text style={[font.body, { flex: 1, fontWeight: '600' }, known && human === i && { color: colors.good }]} numberOfLines={1}>
                {!known ? `Game ${'AB'[i]}` : human === i ? (mine ? 'You' : name) : 'The twin'}
              </Text>
              <Pressable onPress={() => toggle(i)} accessibilityRole="button" accessibilityLabel={at[i] >= end ? 'Watch again' : playing[i] ? 'Pause' : 'Play'} hitSlop={6} style={styles.small}>
                <Icon name={at[i] >= end ? 'rotate-ccw' : playing[i] ? 'pause-circle' : 'play-circle'} size={20} color={colors.accent} />
              </Pressable>
            </View>
            <View style={{ flexDirection: 'row', alignItems: 'center' }}>
              <Pressable onPress={() => step(i, -1)} disabled={!at[i]} accessibilityRole="button" accessibilityLabel="Back one move" style={[styles.small, !at[i] && { opacity: 0.35 }]}>
                <Icon name="chevron-left" size={18} color={colors.muted} />
              </Pressable>
              <View style={styles.track}>
                <View style={{ width: `${(100 * at[i]) / end}%`, height: 4, borderRadius: 2, backgroundColor: colors.accent }} />
              </View>
              <Pressable onPress={() => step(i, 1)} disabled={at[i] >= end} accessibilityRole="button" accessibilityLabel="Forward one move" style={[styles.small, at[i] >= end && { opacity: 0.35 }]}>
                <Icon name="chevron-right" size={18} color={colors.muted} />
              </Pressable>
            </View>
          </View>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  column: { width: '100%', maxWidth: 560, alignSelf: 'center', gap: space(3.5) },
  clip: { flex: 1, minWidth: 0, padding: 7, gap: 4, alignItems: 'stretch', borderRadius: 16, borderWidth: 2, borderColor: colors.line, backgroundColor: colors.card },
  small: { width: 36, height: 40, alignItems: 'center', justifyContent: 'center' },
  track: { flex: 1, height: 4, borderRadius: 2, backgroundColor: colors.lineStrong },
  score: { flexDirection: 'row', alignItems: 'center', gap: space(4), padding: space(4), borderRadius: 20, borderWidth: 1, borderColor: '#1F4A37', backgroundColor: '#0B3022' },
  big: { fontFamily: serif, fontSize: 38, lineHeight: 44, color: '#E5C78E' },
});
