import { useQuery } from '@tanstack/react-query';
import { Chess } from 'chess.js';
import { useEffect, useMemo, useState } from 'react';
import { Platform, Pressable, Share, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import Svg, { Line, Path, Rect } from 'react-native-svg';

import type { Evals } from '@/lib/api-extras';
import type { Color } from '@/lib/api';
import { hovered } from '@/lib/format';
import { colors, font, radius, space } from '@/lib/theme';

import { BigBoard } from './BigBoard';
import { Board } from './Board';
import { PenBar, useMarks } from './BoardMarks';
import { EvalBar, ExplorePanel, useExploration } from './Explore';
import { MoveBoard, type Picked } from './MoveBoard';
import { Fit, winChance } from './play/charts';
import { Button, Card, Icon, Tag } from './ui';

/** A game to show on a small board: one being played, or a finished one. */
export interface WallGame {
  key: string;
  white: string;
  black: string;
  /** "1-0", "0-1", "1/2-1/2", or null while it is being played. */
  result: string | null;
  note: string;
  moves: string[];
  evals: Evals | null;
  startFen?: string | null;
  orientation?: Color;
  pgn?: string;
}

export const score = (r: string) => (r === '1/2-1/2' ? '½–½' : r.replace('-', '–'));
const evalText = ([cp, mate]: Evals[number]) => (mate !== null ? (mate === 0 ? '#' : `${mate < 0 ? '−' : ''}M${Math.abs(mate)}`) : `${cp > 0 ? '+' : cp < 0 ? '−' : ''}${(Math.abs(cp) / 100).toFixed(1)}`);

function usePositions(g: WallGame) {
  const line = g.moves.join(' ');
  return useMemo(() => {
    const c = g.startFen ? new Chess(g.startFen) : new Chess();
    return [{ fen: c.fen(), last: null as string | null }, ...(line ? line.split(' ') : []).map((s) => {
      const m = c.move(s);
      return { fen: c.fen(), last: m.from + m.to };
    })];
  }, [line, g.startFen]);
}

const before = (g: WallGame, ply: number): Evals[number] | null => (ply === 0 ? (g.startFen ? null : [20, null]) : (g.evals?.[ply - 1] ?? null));

/** White's part of the bar is White's chance of winning. */
function MiniBar({ at, height, orientation }: { at: Evals[number] | null; height: number; orientation: Color }) {
  if (!at) return <View style={{ width: 8, height, borderRadius: 4, backgroundColor: colors.line }} />;
  const white = winChance(at[0], 'white');
  const top = orientation === 'white' ? 100 - white : white;
  return (
    <View style={{ width: 8, height, borderRadius: 4, overflow: 'hidden', borderWidth: 1, borderColor: colors.lineStrong, backgroundColor: orientation === 'white' ? '#FFFFFF' : '#23272A' }}>
      <View style={{ height: `${top}%`, backgroundColor: orientation === 'white' ? '#23272A' : '#FFFFFF' }} />
    </View>
  );
}

/** White's winning chances through the game. Tap to go to a move. */
function Graph({ evals, n, ply, width, height, onSelect }: { evals: Evals; n: number; ply: number; width: number; height: number; onSelect: (p: number) => void }) {
  const x = (i: number) => (i / Math.max(1, n)) * width;
  const y = (cp: number) => height - (winChance(cp, 'white') / 100) * height;
  const d = `M0 ${height / 2}${evals.map(([cp], i) => ` L${x(i + 1).toFixed(1)} ${y(cp).toFixed(1)}`).join('')}`;
  return (
    <Pressable onPress={(e) => onSelect(Math.max(0, Math.min(n, Math.round((e.nativeEvent.locationX / width) * n))))} accessibilityRole="button" accessibilityLabel="White’s chances through the game. Tap to go to a move.">
      <Svg width={width} height={height} pointerEvents="none">
        <Rect width={width} height={height} rx={6} fill="#23272A" />
        <Path d={`${d} L${x(evals.length)} ${height} L0 ${height} Z`} fill="#F4F1E8" />
        <Line x1={0} x2={width} y1={height / 2} y2={height / 2} stroke="#8A918C" strokeDasharray="3 4" strokeWidth={0.8} />
        <Line x1={x(ply)} x2={x(ply)} y1={0} y2={height} stroke={colors.gold} strokeWidth={2} />
      </Svg>
    </Pressable>
  );
}

function Step({ icon, label, onPress, disabled }: { icon: 'chevron-left' | 'chevron-right' | 'chevrons-left' | 'chevrons-right' | 'maximize-2' | 'minimize-2' | 'play' | 'pause'; label: string; onPress: () => void; disabled?: boolean }) {
  return (
    <Pressable onPress={onPress} disabled={disabled} accessibilityRole="button" accessibilityLabel={label} style={(s) => [styles.step, hovered(s) && { backgroundColor: colors.limeSoft }, disabled && { opacity: 0.35 }]}>
      <Icon name={icon} size={18} color={colors.ink} />
    </Pressable>
  );
}

/** One small board with its own arrows, evaluation and graph. Tapping the board opens it large. */
function Mini({ g, size, on, onOpen, loadEvals, missing }: { g: WallGame; size: number; on: boolean; onOpen: () => void; loadEvals?: (key: string) => Promise<Evals>; missing: string }) {
  const late = useQuery({ queryKey: ['game-evals', g.white, g.black, g.key, g.moves.length], queryFn: () => loadEvals!(g.key), enabled: !g.evals && !!loadEvals && !!g.result, staleTime: Infinity, retry: false });
  const evals = g.evals ?? late.data ?? null;
  const steps = usePositions(g);
  const end = steps.length - 1;
  const [at, setAt] = useState<number | null>(null); // null: the latest position, which follows a running game
  const ply = Math.min(at ?? end, end);
  const orientation = g.orientation ?? 'white';
  const e = before({ ...g, evals }, ply);
  const go = (p: number) => setAt(p >= end ? null : Math.max(0, p));
  const [top, bottom] = orientation === 'white' ? [g.black, g.white] : [g.white, g.black];
  const name = (who: string, side: Color) => {
    const won = g.result === (side === 'white' ? '1-0' : '0-1');
    return (
      <Text style={[font.small, { color: colors.ink, fontWeight: won ? '700' : '500' }]} numberOfLines={1}>
        {won ? '✓ ' : ''}
        {who}
      </Text>
    );
  };
  return (
    <View style={[styles.mini, { width: size + 14 + space(3) * 2 }, on && { borderColor: colors.accent }]}>
      {name(top, orientation === 'white' ? 'black' : 'white')}
      <Pressable onPress={onOpen} accessibilityRole="button" accessibilityLabel={`Open ${g.white} against ${g.black}`} style={{ flexDirection: 'row', gap: 4 }}>
        <MiniBar at={e} height={size} orientation={orientation} />
        <View pointerEvents="none">
          <Board fen={steps[ply].fen} lastMove={steps[ply].last} size={size} orientation={orientation} />
        </View>
      </Pressable>
      {name(bottom, orientation)}
      <View style={{ flexDirection: 'row', alignItems: 'center' }}>
        <Step icon="chevron-left" label="Previous move" onPress={() => go(ply - 1)} disabled={ply === 0} />
        <Step icon="chevron-right" label="Next move" onPress={() => go(ply + 1)} disabled={ply >= end} />
        <Text style={[font.tiny, { flex: 1, textAlign: 'center' }]} numberOfLines={1}>
          {ply ? `${Math.ceil(ply / 2)}${ply % 2 ? '.' : '…'} ${g.moves[ply - 1]}` : 'Start'}
        </Text>
        <Text style={[font.small, { color: colors.ink, fontWeight: '700', fontVariant: ['tabular-nums'] }]}>{e && ply ? evalText(e) : ''}</Text>
      </View>
      {evals && evals.length > 1 ? <Graph evals={evals} n={end} ply={ply} width={size + 12} height={30} onSelect={go} /> : <Text style={[font.tiny, { height: 30, paddingTop: 8 }]}>{late.isFetching ? 'Evaluating every move…' : g.result ? missing : ''}</Text>}
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: space(2) }}>
        {g.result ? <Text style={[font.small, { fontWeight: '700', color: colors.ink }]}>{score(g.result)}</Text> : <Tag label="Live" tone="good" />}
        <Text style={[font.tiny, { flex: 1 }]} numberOfLines={1}>
          {g.note}
        </Text>
      </View>
    </View>
  );
}

/** Every game at once. Wraps into rows; with `scroll` it is one row to swipe through. */
export function GameWall({ games, open, onOpen, limit = 12, loadEvals, missing = 'No evaluation' }: { loadEvals?: (key: string) => Promise<Evals>; /** Shown where a game has no evaluation. */ missing?: string; games: WallGame[]; open?: string | null; onOpen: (key: string) => void; limit?: number }) {
  const { width } = useWindowDimensions();
  const [shown, setShown] = useState(limit);
  const size = width < 600 ? Math.min(width - 90, 280) : 184;
  return (
    <View style={{ gap: space(3) }}>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(3) }}>
        {games.slice(0, shown).map((g) => (
          <Mini key={g.key} g={g} size={size} on={g.key === open} onOpen={() => onOpen(g.key)} loadEvals={loadEvals} missing={missing} />
        ))}
      </View>
      {games.length > shown && <Button title={`Show ${Math.min(limit, games.length - shown)} more`} kind="secondary" onPress={() => setShown(shown + limit)} />}
    </View>
  );
}

/** The large board: step or play through, see the evaluation and the best moves, and try your own. */
export function GameViewer({ g, loadEvals }: { g: WallGame; loadEvals?: () => Promise<Evals> }) {
  const { width } = useWindowDimensions();
  const wide = width >= 1180;
  const size = Math.min(wide ? 460 : width - 72, 460);
  const steps = usePositions(g);
  const end = steps.length - 1;
  const [at, setAt] = useState<number | null>(g.result ? 0 : null);
  const [playing, setPlaying] = useState(false);
  const [tries, setTries] = useState<Picked[]>([]);
  const [copied, setCopied] = useState(false);
  const [big, setBig] = useState(false);
  const late = useQuery({ queryKey: ['game-evals', g.white, g.black, g.key, g.moves.length], queryFn: loadEvals!, enabled: !g.evals && !!loadEvals && !!g.result, staleTime: Infinity });
  const evals = g.evals ?? late.data ?? null;
  const ply = Math.min(at ?? end, end);
  const orientation = g.orientation ?? 'white';
  const go = (p: number) => {
    setTries([]);
    setAt(!g.result && p >= end ? null : Math.max(0, Math.min(end, p)));
  };
  useEffect(() => {
    if (!playing) return;
    if (ply >= end) return setPlaying(false);
    const t = setTimeout(() => setAt(ply + 1), 800);
    return () => clearTimeout(t);
  }, [playing, ply, end]);
  useEffect(() => {
    if (Platform.OS !== 'web') return;
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement | null)?.closest?.('input, textarea')) return;
      if (e.key === 'ArrowLeft') (tries.length ? setTries(tries.slice(0, -1)) : go(ply - 1));
      else if (e.key === 'ArrowRight' && !tries.length) go(ply + 1);
      else return;
      e.preventDefault();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });
  const base = steps[ply].fen;
  const fen = tries[tries.length - 1]?.fen ?? base;
  const view = useExploration(playing ? null : fen, null);
  const prior = useExploration(tries.length ? (tries[tries.length - 2]?.fen ?? base) : null, null);
  const marks = useMarks(fen);
  const best = tries.length ? null : view.data?.lines[0]?.uci;
  const play = (uci: string) => {
    const m = new Chess(fen).move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] });
    setPlaying(false);
    setTries([...tries, { uci, san: m.san, fen: m.after }]);
  };
  const e = before(g, ply);
  // While it plays, the stored evaluation moves the bar; stopped, the engine looks deeper.
  const stored = e && (g.evals || late.data || ply === 0) ? { eval: evalText(evals?.[ply - 1] ?? e), white_win: winChance((evals?.[ply - 1] ?? e)[0], 'white'), game_over: null, lines: [], played: null } : undefined;
  const share = async () => {
    if (Platform.OS === 'web') {
      await navigator.clipboard.writeText(g.pgn!);
      setCopied(true);
    } else await Share.share({ message: g.pgn! });
  };
  const board = (size: number) => (
    <MoveBoard
      key={fen}
      fen={fen}
      size={size}
      explain
      marks={marks}
      orientation={orientation}
      lastMove={tries.length ? tries[tries.length - 1].uci : steps[ply].last}
      arrows={best && !playing ? [{ from: best.slice(0, 2), to: best.slice(2, 4), color: colors.boardGood }] : []}
      onMove={(m) => {
        setPlaying(false);
        setTries([...tries, m]);
      }}
    />
  );
  return (
    <Card title={`${g.white} – ${g.black}`} subtitle={g.result ? `${score(g.result)} · ${g.note}` : g.note} right={g.result ? undefined : <Tag label="Live" tone="good" />}>
      {big && (
        <BigBoard
          onClose={() => setBig(false)}
          board={board}
          controls={
            <View style={{ gap: space(2) }}>
              <EvalBar data={playing ? stored : (view.data ?? stored)} width={200} orientation={orientation} />
              <View style={{ flexDirection: 'row', alignItems: 'center' }}>
                <Text style={[font.body, { flex: 1, fontWeight: '700' }]} numberOfLines={1}>
                  {tries.length ? 'Your line' : ply ? `${Math.ceil(ply / 2)}${ply % 2 ? '.' : '…'} ${g.moves[ply - 1]}` : 'Start'}
                </Text>
                <Step icon="chevron-left" label="Previous move" onPress={() => (tries.length ? setTries(tries.slice(0, -1)) : go(ply - 1))} disabled={ply === 0 && !tries.length} />
                <Step icon="chevron-right" label="Next move" onPress={() => go(ply + 1)} disabled={ply >= end} />
                <Step icon="minimize-2" label="Close the big board" onPress={() => setBig(false)} />
              </View>
            </View>
          }
        />
      )}
      <View style={{ flexDirection: wide ? 'row' : 'column', gap: space(5) }}>
        <View style={{ width: size, gap: space(3), alignSelf: wide ? 'flex-start' : 'center' }}>
          <EvalBar data={playing ? stored : (view.data ?? stored)} width={size} orientation={orientation} />
          {board(size)}
          <View style={{ flexDirection: 'row', alignItems: 'center' }}>
            <Text style={[font.body, { flex: 1, fontWeight: '700' }]} numberOfLines={1}>
              {tries.length ? 'Your line' : ply ? `${Math.ceil(ply / 2)}${ply % 2 ? '.' : '…'} ${g.moves[ply - 1]}` : 'Start'}
            </Text>
            <Step icon="chevrons-left" label="First position" onPress={() => go(0)} disabled={ply === 0} />
            <Step icon="chevron-left" label="Previous move" onPress={() => go(ply - 1)} disabled={ply === 0} />
            <Step icon={playing ? 'pause' : 'play'} label={playing ? 'Pause' : 'Play through'} onPress={() => { setTries([]); if (!playing && ply >= end) setAt(0); setPlaying(!playing); }} />
            <Step icon="chevron-right" label="Next move" onPress={() => go(ply + 1)} disabled={ply >= end} />
            <Step icon="chevrons-right" label="Last position" onPress={() => go(end)} disabled={ply >= end} />
            <Step icon="maximize-2" label="Big board" onPress={() => setBig(true)} />
          </View>
          <PenBar marks={marks} />
        </View>
        <View style={{ flex: wide ? 1 : undefined, gap: space(4), minWidth: 0 }}>
          {evals && evals.length > 0 ? <Fit>{(w) => <Graph evals={evals} n={end} ply={ply} width={w} height={80} onSelect={go} />}</Fit> : late.isFetching && <Text style={font.small}>Evaluating every move…</Text>}
          <View style={styles.moves}>
            {g.moves.map((m, i) => (
              <Pressable key={i} onPress={() => go(i + 1)} accessibilityRole="button" accessibilityLabel={`Go to ${m}`} style={[styles.move, i + 1 === ply && !tries.length && { backgroundColor: colors.lime }]}>
                <Text style={font.mono}>{i % 2 ? m : `${i / 2 + 1}. ${m}`}</Text>
              </Pressable>
            ))}
          </View>
          {!playing && (
            <ExplorePanel q={view} tries={tries} before={prior.data} mover={fen.split(' ')[1] === 'w' ? 'black' : 'white'} playedLabel={null} onPlay={play} onJump={(n) => setTries(tries.slice(0, n))} onReset={() => setTries([])} />
          )}
          {g.pgn && (
            <View style={{ flexDirection: 'row' }}>
              <Button title={copied ? 'Copied' : 'Copy game'} kind="secondary" icon="share-2" onPress={share} />
            </View>
          )}
        </View>
      </View>
    </Card>
  );
}

const styles = StyleSheet.create({
  mini: { gap: 6, padding: space(3), borderRadius: radius.md, borderWidth: 1.5, borderColor: colors.line, backgroundColor: colors.card },
  step: { width: 36, height: 36, borderRadius: 18, alignItems: 'center', justifyContent: 'center' },
  moves: { flexDirection: 'row', flexWrap: 'wrap', gap: 2 },
  move: { paddingHorizontal: 6, paddingVertical: 3, borderRadius: 6 },
});
