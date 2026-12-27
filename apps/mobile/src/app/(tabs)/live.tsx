import { useQuery, useQueryClient } from '@tanstack/react-query';
import type { Chess, Square } from 'chess.js';
import { router, useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AppState, Platform, ScrollView, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Board } from '@/components/Board';
import { useMarks } from '@/components/BoardMarks';
import { NeedsPlayer } from '@/components/NeedsPlayer';
import { ClockFace, IconAction, MoveList, Overlay, PlayerBar, PromotionPicker } from '@/components/play/live-ui';
import { loadLive, enqueue, loadDots, loadQueue, newId, PAGE_ID, retryQueued, saveDots, saveLive, scope, useFlush, useLive, useQueue, useSaved } from '@/components/play/store';
import { Button, Empty } from '@/components/ui';
import { useAccount } from '@/lib/account';
import { api, type Color } from '@/lib/api';
import { isTransient, playApi } from '@/lib/api-play';
import {
  finish,
  flag,
  flagAt,
  flagged,
  material,
  newGame,
  other,
  play,
  plyOf,
  remaining,
  replay,
  resultFor,
  resume,
  START_FEN,
  turnOf,
  twinSchedule,
  waitShown,
  type LiveGame,
  type Outcome,
} from '@/lib/clock';
import { buzz, buzzMove } from '@/lib/haptics';
import { playSound } from '@/lib/sound';
import { usePlayer } from '@/lib/player';
import { colors, font, radius, space, WIDE } from '@/lib/theme';

/**
 * A timed game without any help: the board shows the position, the last move, check, and (if wanted) where the
 * selected piece can go. Nothing here asks the server for predictions, evaluations or hints.
 */
export default function LiveScreen() {
  const { username } = usePlayer();
  const { user } = useAccount();
  if (!username) return <NeedsPlayer />;
  const s = scope(user?.username ?? null, username);
  return <Host key={s} s={s} username={username} />;
}

/** Picks the game to show: the running one, then (once it is over) that game's result until a new one starts. */
function Host({ s, username }: { s: string; username: string }) {
  const stored = useLive(s);
  const [shown, setShown] = useState<LiveGame | null>(stored);
  const [take, setTake] = useState(0); // "play on here" after another tab had it
  // A game started on this page (Play or Rematch) replaces what is shown; one from another tab doesn't.
  const current = stored && stored.id !== shown?.id && stored.owner === PAGE_ID ? stored : shown;
  if (current !== shown) setShown(current);
  const opened = useMemo(() => {
    if (!current) return null;
    try {
      const chess = replay(current);
      return { chess, game: resume(current, chess, Date.now()) };
    } catch {
      return 'broken' as const;
    }
    // Only when another game (or a taken-over one) is opened, not on each of its moves.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [current?.id, take]);

  if (!opened || opened === 'broken') {
    return (
      <View style={[styles.screen, { alignItems: 'center', justifyContent: 'center' }]}>
        <Empty
          icon="clock"
          title={opened ? 'This game could not be restored' : 'No game is running'}
          body={opened ? 'Its moves are damaged on this device.' : 'Choose an opponent and a time control to start one.'}
        />
        <Button
          title="Go to Play"
          onPress={() => {
            if (opened) {
              saveLive(s, null);
              setShown(null);
            }
            router.navigate('/play');
          }}
        />
      </View>
    );
  }
  return (
    <Game
      key={`${current!.id}:${take}`}
      s={s}
      username={username}
      first={opened.game}
      chess={opened.chess}
      onTakeOver={() => {
        if (stored) setShown(stored);
        setTake((n) => n + 1);
      }}
    />
  );
}

type Net = { stopped: boolean; message: string } | null;

function Game({ s, username, first, chess, onTakeOver }: { s: string; username: string; first: LiveGame; chess: Chess; onTakeOver: () => void }) {
  const qc = useQueryClient();
  const { width: winW } = useWindowDimensions();
  const { bottom } = useSafeAreaInsets(); // no tab bar here (see NavBar), so keep clear of the home indicator
  const [g, setG] = useState(first);
  const now = useRef(first); // the latest state, for handlers that run before the next render
  const [claimed, setClaimed] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [promo, setPromo] = useState<{ from: string; to: string } | null>(null);
  const [confirm, setConfirm] = useState<'resign' | 'abandon' | null>(null);
  const [showMoves, setShowMoves] = useState(false);
  const [showResult, setShowResult] = useState(true);
  const [discarded, setDiscarded] = useState(false);
  const [dotsOn, setDotsOn] = useState(loadDots);
  const [net, setNet] = useState<Net>(null);
  const [slow, setSlow] = useState(false); // the twin's move is taking the server a while
  // The first move needs the twin loaded; the server can do that while the player looks at the board.
  useEffect(() => {
    if (first.moves.length === 0 && first.opponent.kind === 'twin') playApi.ready(first.opponent.handle ?? username, first.mode).catch(() => {});
  }, [first, username]);
  const [attempt, setAttempt] = useState(0);
  const failed = useRef({ ply: -1, times: 0 }); // which of the twin's moves the network failed on, how often
  const [twinFrom, setTwinFrom] = useState<number | null>(null); // when the request that worked started
  const [box, setBox] = useState<{ w: number; h: number } | null>(null);

  const me = g.color;
  const them = other(me);
  const toMove: Color = chess.turn() === 'w' ? 'white' : 'black';
  const over = g.outcome;
  const player = useQuery({ queryKey: ['player', username], queryFn: () => api.player(username), retry: false });
  const myName = player.data?.display_name ?? username.replace(/^[a-z]+:/, '');
  const stored = useLive(s);
  // Another tab opened the same game: only one of them may play it.
  const [moved, setMoved] = useState(false); // stays: this page's copy is out of date from then on
  if (claimed && !moved && !now.current.outcome && (!stored || stored.id !== g.id || stored.owner !== PAGE_ID)) setMoved(true);

  const commit = useCallback(
    (next: LiveGame, keep = true) => {
      const was = now.current;
      if (next.outcome && !was.outcome) {
        buzz(next.outcome.winner === next.color ? 'good' : 'bad');
        playSound('end');
      }
      else if (next.moves.length > was.moves.length) buzzMove(next.moves[next.moves.length - 1].san);
      now.current = next;
      setG(next);
      if (!next.outcome) return saveLive(s, next);
      // Saved for sending before the running game is cleared. A game without a move isn't a game.
      if (keep && next.moves.length > 0) enqueue(s, next);
      else setDiscarded(true);
      saveLive(s, null);
      setSelected(null);
      setPromo(null);
      setConfirm(null);
      setNet(null);
      setShowMoves(false);
      setShowResult(true);
    },
    [s],
  );
  useEffect(() => {
    commit(now.current); // take the game over (and end it, if the time ran out while away)
    setClaimed(true);
  }, [commit]);
  useFlush(s, username, () => {
    void qc.invalidateQueries({ queryKey: ['twin-games', username] });
    void qc.invalidateQueries({ queryKey: ['twin-games-stats', username] });
  });

  /* ---- the player's flag: exactly when it falls, and whenever the page wakes up */
  const checkFlag = useCallback(() => {
    const cur = now.current;
    const t = Date.now();
    if (!cur.outcome && cur.clock && cur.clock.running === cur.color && flagged(cur.clock, t)) commit(flag(cur, chess, t));
  }, [chess, commit]);
  useEffect(() => {
    if (moved || g.outcome || !g.clock || g.clock.running !== g.color) return;
    const at = flagAt(g.clock);
    if (at == null) return;
    const t = setTimeout(checkFlag, Math.max(0, at - Date.now()) + 1);
    return () => clearTimeout(t);
  }, [g, moved, checkFlag]);
  // One warning a game, at ten seconds.
  const warned = useRef(false);
  useEffect(() => {
    if (warned.current || moved || g.outcome || !g.clock || g.clock.running !== g.color) return;
    const at = flagAt(g.clock);
    if (at == null || at - Date.now() < 1000) return;
    const t = setTimeout(() => {
      warned.current = true;
      buzz('warn');
      playSound('low');
    }, Math.max(0, at - 10_000 - Date.now()));
    return () => clearTimeout(t);
  }, [g, moved]);
  useEffect(() => {
    if (moved) return;
    const wake = () => {
      checkFlag();
      if (failed.current.ply === now.current.moves.length) setAttempt((n) => n + 1); // try the twin's move again now
    };
    const sub = AppState.addEventListener('change', (st) => {
      if (st === 'active') wake();
    });
    if (Platform.OS === 'web') window.addEventListener('online', wake);
    return () => {
      sub.remove();
      if (Platform.OS === 'web') window.removeEventListener('online', wake);
    };
  }, [moved, checkFlag]);

  /* ---- the opponent's move. Leaving, ending the game or a new attempt cancels it. */
  const ply = g.moves.length;
  useEffect(() => {
    if (!claimed || moved || over || toMove === me) return;
    const cur = now.current;
    const twin = other(cur.color);
    const abort = new AbortController();
    let off = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const retried = failed.current.ply === ply;
    const startedAt = !retried && cur.clock?.since != null ? cur.clock.since : Date.now();
    const limit = setTimeout(() => abort.abort(), 20_000);
    const late = setTimeout(() => setSlow(true), 4000);
    const fail = (e: unknown) => {
      if (off) return;
      const times = retried ? failed.current.times + 1 : 1;
      failed.current = { ply, times };
      if (isTransient(e)) {
        setNet({ stopped: false, message: 'No connection: retrying, clocks paused.' });
        timer = setTimeout(() => setAttempt((n) => n + 1), Math.min(15_000, 1000 * 2 ** (times - 1)));
      } else {
        setNet({ stopped: true, message: `${e instanceof Error ? e.message : String(e)} The clocks are paused.` });
      }
    };
    const run = async () => {
      const rated = cur.opponent.kind === 'rating';
      const { clock } = cur;
      const r = await playApi.move(
        rated ? username : (cur.opponent.handle ?? username),
        {
          fen: chess.fen(),
          seed: cur.id, // asking again (after a reload) gets the same move
          mode: cur.mode,
          custom: cur.custom,
          temperature: cur.mode === 'like' || cur.mode === 'custom' ? 1 : 0.3,
          ply: plyOf(cur.startFen ?? START_FEN) + ply,
          ...(clock ? { clock_ms: clock[twin], initial_s: clock.initialMs / 1000, increment_s: clock.incMs / 1000 } : {}),
          ...(rated ? { generic: true as const, rating: Math.max(400, Math.min(3200, cur.opponent.rating ?? 1500)) } : {}),
        },
        abort.signal,
      );
      clearTimeout(late);
      if (off) return;
      setSlow(false);
      const free = clock?.since == null; // no clock, or before the first move: thinking costs nothing
      const sch = twinSchedule(free ? Math.min(r.think_ms ?? 600, 1500) : r.think_ms, startedAt, Date.now(), free ? null : clock[twin]);
      setNet(null);
      setTwinFrom(startedAt);
      timer = setTimeout(
        () => {
          if (off) return;
          off = true;
          try {
            const t = sch.showAt;
            const next = sch.flags ? flag(now.current, chess, t) : play(now.current, chess, r.move.uci, sch.charge, t);
            setTwinFrom(null);
            setSelected(null);
            commit(next);
          } catch {
            off = false;
            fail(new Error('The server sent a move that is not possible here.'));
          }
        },
        Math.max(0, sch.showAt - Date.now()),
      );
    };
    run()
      .catch(fail)
      .finally(() => clearTimeout(limit));
    return () => {
      off = true;
      abort.abort();
      clearTimeout(timer);
      clearTimeout(limit);
      clearTimeout(late);
      setSlow(false);
    };
    // One run per position and attempt.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ply, !!over, toMove, me, moved, claimed, attempt]);

  /* ---- the player's move */
  const makeMove = (uci: string, at: number) => {
    const cur = now.current;
    if (cur.outcome || moved || turnOf(chess.fen()) !== cur.color) return; // already played (double tap) or too late
    const since = cur.clock?.since;
    setSelected(null);
    setPromo(null);
    try {
      commit(play(cur, chess, uci, since != null ? at - since : 0, at));
    } catch {}
  };
  const onSquare = (sq: string) => {
    const at = Date.now(); // the move is made when the finger says so, not after drawing
    if (now.current.outcome || moved || promo || confirm || turnOf(chess.fen()) !== me) return;
    if (selected && selected !== sq) {
      const m = chess.moves({ square: selected as Square, verbose: true }).filter((x) => x.to === sq);
      if (m.length) {
        if (m[0].promotion) setPromo({ from: selected, to: sq });
        else makeMove(selected + sq, at);
        return;
      }
    }
    const piece = chess.get(sq as Square);
    if (selected && sq !== selected && piece?.color !== chess.turn()) buzz('soft'); // it can't go there
    setSelected(piece && piece.color === chess.turn() ? sq : null);
  };
  const press = useRef(onSquare);
  press.current = onSquare;
  const onSquarePress = useCallback((sq: string) => press.current(sq), []);

  /* ---- what is on the board */
  const fen = chess.fen();
  const dots = useMemo(
    () => (dotsOn && selected ? [...new Set(chess.moves({ square: selected as Square, verbose: true }).map((m) => m.to as string))] : []),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [dotsOn, selected, fen],
  );
  const check = useMemo(
    () => (chess.inCheck() ? (chess.findPiece({ type: 'k', color: chess.turn() })[0] ?? null) : null),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [fen],
  );
  const mat = useMemo(() => material(fen), [fen]);
  const sans = g.moves.map((m) => m.san);

  const timeLeft = (side: Color) => () => {
    const c = g.clock;
    if (!c) return 0;
    if (c.running !== them || side !== them || c.since == null) return remaining(c, side, Date.now());
    // The opponent's clock stands still while the connection is down, and never reaches zero by waiting for it.
    if (net || failed.current.ply === ply && twinFrom == null) return c[them];
    // Until the answer is here, nobody knows how long the twin "thought", and waiting for the server isn't its time: the
    // clock runs a little and then stands still. The answer then charges only the thinking.
    const waited = Math.max(0, Date.now() - (twinFrom ?? c.since));
    return Math.max(100, c[them] - (twinFrom == null ? Math.min(waited, waitShown(c[them])) : waited));
  };
  const clockFor = (side: Color) =>
    g.clock ? (
      <ClockFace
        timeLeft={timeLeft(side)}
        running={!over && !moved && g.clock.running === side && g.clock.since != null && !(side === them && !!net)}
        initialMs={g.clock.initialMs}
        label={side === me ? 'Your clock' : "Opponent's clock"}
      />
    ) : null;

  const lead = (side: Color) => (side === 'white' ? mat.lead : -mat.lead);
  const status = over
    ? outcomeText(over, me)
    : net
      ? net.message
      : toMove === me
        ? g.clock?.since == null && g.clock
          ? 'Your move. The clocks start after it.'
          : check
            ? 'You are in check.'
            : 'Your move.'
        : slow
          ? `The server is slow right now. ${g.opponent.name}’s clock is paused.`
          : `${g.opponent.name} to move.`;

  /* ---- layout: everything fits, the board takes what is left */
  // A phone on its side: the board gets the full height and everything else stands next to it.
  const flat = !!box && box.w > box.h && box.h < 560;
  const wide = winW >= WIDE && !flat;
  const pad = space(2);
  const fixed = 48 * 2 + 24 + 48 + space(1) * 4 + pad * 2 + bottom;
  const roomW = box ? Math.min(box.w, 1100) - pad * 2 - (wide ? 300 : 0) : 0;
  const size = box ? Math.max(160, Math.floor(Math.min(...(flat ? [box.w - pad * 2 - 260, box.h - pad * 2 - bottom] : [roomW, box.h - fixed]), 720) / 8) * 8) : 0;
  const leave = () => router.navigate('/play');

  // Escape closes what is open, on a keyboard.
  useFocusEffect(
    useCallback(() => {
      if (Platform.OS !== 'web') return;
      const onKey = (e: KeyboardEvent) => {
        if (e.key !== 'Escape') return;
        setConfirm(null);
        setPromo(null);
        setShowMoves(false);
        setSelected(null);
      };
      window.addEventListener('keydown', onKey);
      return () => window.removeEventListener('keydown', onKey);
    }, []),
  );

  const started = g.moves.length > 0;
  const theirBar = (
    <PlayerBar
      name={g.opponent.name}
      detail={g.opponent.rating ? `(${g.opponent.rating})` : undefined}
      icon={g.opponent.kind === 'twin' ? 'cpu' : 'users'}
      color={them}
      captured={mat[them]}
      lead={lead(them)}
    >
      {clockFor(them)}
    </PlayerBar>
  );
  const marks = useMarks(fen); // no pen here: a finger always moves pieces while the clock runs
  const board = (
    <Board
      fen={fen}
      size={size}
      orientation={me}
      lastMove={g.moves[g.moves.length - 1]?.uci ?? null}
      selected={selected}
      dots={dots}
      check={check}
      marks={marks}
      sound
      onSquarePress={onSquarePress}
    />
  );
  const myBar = (
    <PlayerBar name={myName} icon="user" color={me} captured={mat[me]} lead={lead(me)}>
      {clockFor(me)}
    </PlayerBar>
  );
  const tools = (
    <>
      <View style={styles.status}>
        <Text style={[font.small, { flex: 1, color: net ? colors.bad : over ? colors.ink : colors.muted, fontWeight: over || net ? '700' : '500' }]} numberOfLines={1} accessibilityLiveRegion="polite" aria-live="polite">
          {status}
          {!net && !over && sans.length > 0 && toMove === me ? ` They played ${sans[sans.length - 1]}.` : ''}
        </Text>
      </View>
      <View style={{ flexDirection: 'row', gap: space(1) }}>
        <IconAction icon="arrow-left" label="Leave" hint={over ? 'Back to Play' : 'Leave the board; the clock keeps running'} onPress={leave} />
        {!wide && !flat && <IconAction icon="list" label="Moves" hint="Show the moves played" active={showMoves} onPress={() => setShowMoves(true)} />}
        <IconAction
          icon={dotsOn ? 'disc' : 'circle'}
          label="Dots"
          hint={`Dots where the selected piece can move: ${dotsOn ? 'on' : 'off'}`}
          active={dotsOn}
          onPress={() => {
            saveDots(!dotsOn);
            setDotsOn(!dotsOn);
          }}
        />
        {over ? (
          <IconAction icon="award" label="Result" onPress={() => setShowResult(true)} />
        ) : net?.stopped ? (
          <IconAction icon="x-circle" label="Abandon" hint="Abandon this game without saving it" danger onPress={() => setConfirm('abandon')} />
        ) : (
          <IconAction icon="flag" label={started ? 'Resign' : 'Cancel'} hint={started ? 'Resign this game' : 'Cancel this game'} danger onPress={() => setConfirm(started ? 'resign' : 'abandon')} />
        )}
      </View>
    </>
  );
  return (
    <View style={styles.screen} onLayout={(e) => setBox({ w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height })}>
      {box && (
        <View style={[styles.row, { padding: pad }]}>
          {flat ? (
            <>
              {board}
              <View style={{ width: Math.min(340, box.w - size - pad * 3), height: size, justifyContent: 'space-between', gap: space(1) }}>
                {theirBar}
                <ScrollView style={{ flex: 1 }}>
                  <MoveList sans={sans} startPly={plyOf(g.startFen ?? START_FEN)} />
                </ScrollView>
                {tools}
                {myBar}
              </View>
            </>
          ) : (
            <View style={{ width: size, gap: space(1) }}>
              {theirBar}
              {board}
              {myBar}
              {tools}
            </View>
          )}
          {wide && (
            <View style={[styles.panel, { height: size + 100 }]}>
              <Text style={font.small}>{[g.tc ?? 'No clock', g.source === 'second_chance' ? 'second chance' : null].filter(Boolean).join(' · ')}</Text>
              <ScrollView style={{ flex: 1, marginTop: space(2) }}>
                <MoveList sans={sans} startPly={plyOf(g.startFen ?? START_FEN)} />
              </ScrollView>
            </View>
          )}
        </View>
      )}

      {showMoves && !wide && !flat && (
        <Overlay bottom onClose={() => setShowMoves(false)} label="Moves played">
          <Text style={font.h2}>Moves</Text>
          <ScrollView style={{ maxHeight: 220 }}>
            <MoveList sans={sans} startPly={plyOf(g.startFen ?? START_FEN)} />
          </ScrollView>
          <Button title="Close" kind="secondary" full onPress={() => setShowMoves(false)} />
        </Overlay>
      )}
      {net?.stopped && !confirm && (
        <Overlay bottom label="The opponent can't move">
          <Text style={font.h2}>The opponent can't move right now</Text>
          <Text style={font.body}>{net.message}</Text>
          <Button
            title="Try again"
            icon="refresh-cw"
            full
            onPress={() => {
              setNet({ stopped: false, message: 'Trying again…' });
              setAttempt((n) => n + 1);
            }}
          />
          <Button title="Abandon without saving" kind="secondary" full onPress={() => setConfirm('abandon')} />
        </Overlay>
      )}
      {promo && (
        <PromotionPicker color={me} onCancel={() => setPromo(null)} onPick={(p) => makeMove(promo.from + promo.to + p, Date.now())} />
      )}
      {confirm && !over && (
        <Overlay onClose={() => setConfirm(null)} label={confirm === 'resign' ? 'Resign?' : 'Abandon?'}>
          <Text style={font.h2}>{confirm === 'resign' ? 'Resign this game?' : started ? 'Abandon this game?' : 'Cancel this game?'}</Text>
          <Text style={font.small}>{confirm === 'resign' ? 'It counts as a loss. Your clock is still running.' : 'It is not saved and counts for nothing.'}</Text>
          <Button
            title={confirm === 'resign' ? 'Yes, resign' : started ? 'Yes, abandon' : 'Yes, cancel'}
            kind="dark"
            icon={confirm === 'resign' ? 'flag' : 'x'}
            full
            onPress={() => {
              checkFlag(); // the flag may have fallen while the question was open
              if (now.current.outcome) return setConfirm(null);
              commit(finish(now.current, { winner: them, termination: 'resign' }, Date.now()), confirm === 'resign');
            }}
          />
          <Button title="Keep playing" kind="secondary" full onPress={() => setConfirm(null)} />
        </Overlay>
      )}
      {moved && (
        <Overlay label="Game open elsewhere">
          <Text style={font.h2}>{stored && stored.id === g.id ? 'This game is open in another tab' : 'This game ended in another tab'}</Text>
          {stored && stored.id === g.id && <Button title="Play on here" full onPress={onTakeOver} />}
          <Button title="Go to Play" kind="secondary" full onPress={leave} />
        </Overlay>
      )}
      {over && showResult && <ResultSheet s={s} g={g} discarded={discarded} onClose={() => setShowResult(false)} />}
    </View>
  );
}

const WHY: Record<Outcome['termination'], string> = {
  checkmate: 'by checkmate',
  resign: 'by resignation',
  timeout: 'on time',
  stalemate: 'by stalemate',
  repetition: 'by threefold repetition',
  insufficient: 'by insufficient material',
  fifty_move: 'by the fifty-move rule',
  agreement: 'because it got too long',
};

function outcomeText(o: Outcome, me: Color): string {
  const r = resultFor(o, me);
  if (r === 'draw' && o.termination === 'timeout') return 'Draw: time ran out, but there was not enough material to win.';
  return `${r === 'win' ? 'You won' : r === 'loss' ? 'You lost' : 'Draw'} ${WHY[o.termination]}.`;
}

function ResultSheet({ s, g, discarded, onClose }: { s: string; g: LiveGame; discarded: boolean; onClose: () => void }) {
  const queue = useQueue(s);
  const saved = useSaved(g.id);
  const waiting = queue.find((q) => q.game.client_id === g.id);
  const r = resultFor(g.outcome!, g.color);
  const again = () => {
    const color = g.startFen ? g.color : other(g.color); // a given position has a fixed side to play
    // A game started meanwhile in another tab goes on: a rematch must never replace it.
    saveLive(s, loadLive(s) ?? newGame(newId(), { color, opponent: g.opponent, mode: g.mode, custom: g.custom, tc: g.tc, startFen: g.startFen, source: g.source, sourceGameId: g.sourceGameId }, Date.now()));
  };
  return (
    <Overlay bottom onClose={onClose} label="Result">
      <Text style={[font.title, { textAlign: 'center', color: discarded ? colors.ink : r === 'win' ? colors.good : r === 'loss' ? colors.bad : colors.ink }]} accessibilityRole="header">
        {discarded ? 'Game not counted' : outcomeText(g.outcome!, g.color).replace(/\.$/, '')}
      </Text>
      {!discarded && (
        <Text style={[font.small, { textAlign: 'center', color: waiting?.refused ? colors.bad : colors.muted }]} aria-live="polite">
          {saved
            ? '✓ Game saved'
            : waiting?.refused
              ? 'Couldn’t save to the server. Your game is still on this device.'
              : 'Saving… If you are offline it is kept here and saved later.'}
        </Text>
      )}
      {waiting?.refused && <Button title="Try saving again" kind="secondary" icon="refresh-cw" full onPress={() => retryQueued(s, g.id)} />}
      {!discarded && (
        <Button
          title="Review match"
          icon="bar-chart-2"
          full
          disabled={!saved}
          onPress={() => saved && router.navigate({ pathname: '/replay', params: { id: String(saved.id), analyze: '1' } })}
        />
      )}
      <View style={{ flexDirection: 'row', gap: space(2) }}>
        <View style={{ flex: 1 }}>
          <Button title={g.startFen ? 'Try again' : 'Rematch'} kind="dark" icon="repeat" full onPress={again} />
        </View>
        <View style={{ flex: 1 }}>
          <Button title="New game" kind="secondary" icon="plus" full onPress={() => router.navigate('/play')} />
        </View>
      </View>
      <Button title="Look at the board" kind="secondary" full onPress={onClose} />
    </Overlay>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg, overflow: 'hidden' },
  row: { flex: 1, flexDirection: 'row', justifyContent: 'center', gap: space(5), alignItems: 'center' },
  status: { height: 24, flexDirection: 'row', alignItems: 'center' },
  panel: { width: 272, padding: space(4), borderRadius: radius.lg, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.card },
});
