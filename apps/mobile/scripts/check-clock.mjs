// Checks the clock and game rules in src/lib/clock.ts, without a test framework:
//   node scripts/check-clock.mjs     (Node 23.6+ runs TypeScript files directly)
import assert from 'node:assert/strict';

import { Chess } from 'chess.js';

import * as c from '../src/lib/clock.ts';

let n = 0;
const check = (name, f) => {
  f();
  n++;
  console.log(`ok  ${name}`);
};
const setup = (o = {}) => ({ color: 'white', opponent: { handle: 'me', name: 'Twin', kind: 'twin', rating: 1500 }, mode: 'like', tc: '3+2', startFen: null, source: 'play', sourceGameId: null, ...o });
const start = (o, now = 0) => {
  const g = c.newGame('x', setup(o), now);
  return [g, c.replay(g)];
};

check('time controls', () => {
  assert.deepEqual(c.parseTimeControl('15+10'), { initialMs: 900_000, incMs: 10_000 });
  assert.equal(c.speedOf('2+1'), 'bullet');
  assert.equal(c.speedOf('5+3'), 'blitz');
  assert.equal(c.speedOf('10+0'), 'rapid');
  assert.throws(() => c.parseTimeControl('abc'));
});

check('first move is free; then time runs from timestamps, with increment', () => {
  let [g, b] = start();
  assert.equal(c.remaining(g.clock, 'white', 99_999), 180_000);
  g = c.play(g, b, 'e2e4', 50_000, 50_000);
  assert.deepEqual([g.clock.white, g.clock.running, g.clock.since], [180_000, 'black', 50_000]);
  assert.equal(c.remaining(g.clock, 'black', 53_000), 177_000);
  assert.equal(c.remaining(g.clock, 'white', 53_000), 180_000);
  g = c.play(g, b, 'e7e5', 3000, 53_000);
  assert.equal(g.clock.black, 179_000);
  g = c.play(g, b, 'g1f3', 10_000, 63_000);
  assert.equal(g.clock.white, 172_000);
  assert.deepEqual(g.clocks, [180_000, 179_000, 172_000]);
  assert.deepEqual(c.timeSpent(g.clocks, '3+2', null), [0, 3000, 10_000]);
});

check('a clock going backwards never adds time', () => {
  const k = c.newClock('3+0', 'white', 1000);
  assert.equal(c.remaining(k, 'white', 0), 180_000);
});

check('flag: a move after time is up does not count', () => {
  let [g, b] = start();
  g = c.play(g, b, 'e2e4', 0, 0);
  g = c.play(g, b, 'e7e5', 1000, 1000);
  assert.equal(c.flagAt(g.clock), 181_000);
  g = c.play(g, b, 'g1f3', 180_000, 181_000);
  assert.deepEqual(g.outcome, { winner: 'black', termination: 'timeout' });
  assert.equal(g.moves.length, 2);
  assert.equal(b.history().length, 2);
  assert.equal(g.clock.white, 0);
});

check('timeout against insufficient material is a draw', () => {
  const t = (fen, side) => c.timeoutOutcome(fen, side).winner;
  assert.equal(t('8/8/4k3/8/8/3K4/8/7Q w - - 0 1', 'white'), null); // bare king can't win
  assert.equal(t('8/8/4k3/8/8/3K4/8/7Q w - - 0 1', 'black'), 'white');
  assert.equal(t('8/8/4kn2/8/8/3K4/8/7Q w - - 0 1', 'white'), null); // knight against king and queen
  assert.equal(t('8/8/4kn2/8/8/3K4/8/7R w - - 0 1', 'white'), 'black'); // knight against rook can mate
  assert.equal(t('8/8/4kb2/8/8/3K4/8/7R w - - 0 1', 'white'), null);
  assert.equal(t('8/8/4kb2/8/8/3K4/7P/8 w - - 0 1', 'white'), 'black');
  assert.equal(t('8/8/4knn1/8/8/3K4/8/7Q w - - 0 1', 'white'), 'black');
});

check('checkmate, stalemate, repetition, insufficient, fifty moves', () => {
  let [g, b] = start({ tc: null });
  for (const m of ['f2f3', 'e7e5', 'g2g4', 'd8h4']) g = c.play(g, b, m, 0, 0);
  assert.deepEqual(g.outcome, { winner: 'black', termination: 'checkmate' });
  assert.equal(c.resultFor(g.outcome, 'white'), 'loss');
  assert.equal(c.toSaved(g).result, 'loss');
  assert.deepEqual(c.toSaved(g).clocks_ms, []);
  [g, b] = start({ tc: null });
  for (let i = 0; i < 2; i++) for (const m of ['g1f3', 'g8f6', 'f3g1', 'f6g8']) g = c.play(g, b, m, 0, 0);
  assert.equal(g.outcome.termination, 'repetition');
  const one = (fen, m) => {
    const [h, ch] = start({ tc: null, startFen: fen });
    return c.play(h, ch, m, 0, 0).outcome;
  };
  assert.equal(one('7k/8/5K2/8/8/8/8/6Q1 w - - 0 1', 'g1g6').termination, 'stalemate');
  assert.equal(one('8/8/4k3/8/8/3Kp3/8/8 w - - 0 1', 'd3e3').termination, 'insufficient');
  assert.equal(one('8/8/4k3/8/8/3K4/8/7R w - - 99 80', 'h1h2').termination, 'fifty_move');
  assert.equal(one('7k/8/6K1/8/8/8/8/R7 w - - 99 80', 'a1a8').termination, 'checkmate');
});

check('promotion keeps the chosen piece; illegal moves change nothing', () => {
  let [g, b] = start({ startFen: '8/P6k/8/8/8/8/8/K7 w - -' });
  assert.equal(g.startFen, '8/P6k/8/8/8/8/8/K7 w - - 0 1');
  assert.throws(() => c.play(g, b, 'a1a3', 0, 0));
  assert.equal(b.history().length, 0);
  g = c.play(g, b, 'a7a8n', 0, 0);
  assert.equal(g.outcome.termination, 'insufficient');
  assert.equal(g.moves[0].uci, 'a7a8n');
});

check('the network is charged to nobody', () => {
  // Fast answer: shown after the thinking time.
  assert.deepEqual(c.twinSchedule(2000, 1000, 1300, 60_000), { charge: 2000, flags: false, showAt: 3000 });
  // Slow answer: shown on arrival, charged only the thinking time.
  assert.deepEqual(c.twinSchedule(2000, 1000, 9000, 60_000), { charge: 2000, flags: false, showAt: 9000 });
  assert.equal(c.twinSchedule(0, 0, 0, null).charge, 600);
  assert.equal(c.twinSchedule(20, 0, 0, null).charge, c.THINK_FLOOR_MS);
  assert.deepEqual(c.twinSchedule(250, 1000, 1050, 200), { charge: 250, flags: true, showAt: 1200 });
  // While waiting for the server only a little is seen to go.
  assert.deepEqual([60_000, 600_000, 2000].map(c.waitShown), [2400, 24_000, 1000]);
  // The player's time starts when the twin's move is shown.
  let [g, b] = start({ color: 'white' });
  g = c.play(g, b, 'e2e4', 0, 1000);
  g = c.play(g, b, 'e7e5', 2000, 9000);
  assert.deepEqual([g.clock.black, g.clock.since, c.remaining(g.clock, 'white', 9500)], [180_000, 9000, 179_500]);
});

check('resuming charges the player, never flags the twin', () => {
  let [g, b] = start();
  g = c.play(g, b, 'e2e4', 0, 0);
  const back = c.resume(g, b, 3_600_000); // twin to move: it starts thinking again
  assert.deepEqual([back.outcome, back.clock.since, back.clock.black], [null, 3_600_000, 180_000]);
  g = c.play(g, b, 'e7e5', 1000, 1000);
  assert.equal(c.resume(g, b, 61_000).outcome, null);
  assert.equal(c.remaining(g.clock, 'white', 61_000), 120_000);
  assert.equal(c.resume(g, c.replay(JSON.parse(JSON.stringify(g))), 3_600_000).outcome.termination, 'timeout');
});

check('second chance: the clock runs at once, the real move number is kept', () => {
  const [g] = start({ startFen: c.fullFen('8/8/4k3/8/8/3K4/8/7R b - -', 46), color: 'black' }, 500);
  assert.equal(g.startFen, '8/8/4k3/8/8/3K4/8/7R b - - 0 23');
  assert.equal(g.clock.since, 500);
  assert.equal(c.plyOf(g.startFen), 45);
});

check('clock text, material', () => {
  assert.equal(c.fmtMs(180_000), '3:00');
  assert.equal(c.fmtMs(20_000), '0:20');
  assert.equal(c.fmtMs(19_990), '0:19.9');
  assert.equal(c.fmtMs(40), '0:00.1');
  assert.equal(c.fmtMs(0), '0:00');
  assert.equal(c.lowTime(19_000, 180_000), false);
  assert.equal(c.lowTime(17_000, 180_000), true);
  const m = c.material(new Chess('rnb1kbnr/pppp1ppp/8/8/8/8/PPPPPPPP/RNBQKBN1 w Qkq - 0 1').fen());
  assert.deepEqual(m, { white: ['q', 'p'], black: ['r'], lead: 5 });
});

console.log(`${n} checks passed`);
