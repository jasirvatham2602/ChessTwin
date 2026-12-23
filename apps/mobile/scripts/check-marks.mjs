// Checks the rules for drawing on a board in src/lib/marks.ts, without a test framework:
//   node scripts/check-marks.mjs     (Node 23.6+ runs TypeScript files directly)
import assert from 'node:assert/strict';

import { Chess } from 'chess.js';

import * as m from '../src/lib/marks.ts';

let n = 0;
const check = (name, f) => {
  f();
  n++;
  console.log(`ok  ${name}`);
};
const arrow = (from, to, tone = 'idea') => ({ kind: 'arrow', from, to, tone });
const ring = (at, tone = 'danger') => ({ kind: 'ring', from: at, to: at, tone });
const square = (at, tone = 'key') => ({ kind: 'square', from: at, to: at, tone });

check('drawing twice removes, another color replaces', () => {
  let l = m.toggle([], arrow('c1', 'c4'));
  l = m.toggle(l, ring('f3'));
  assert.equal(l.length, 2);
  l = m.toggle(l, arrow('c1', 'c4', 'danger'));
  assert.deepEqual(l[0], arrow('c1', 'c4', 'danger'));
  assert.equal(l.length, 2);
  assert.deepEqual(m.toggle(l, arrow('c1', 'c4', 'danger')), [ring('f3')]);
  assert.equal(m.toggle([ring('f3')], square('f3')).length, 2, 'a ring and a highlight can share a square');
});

check('only knight jumps bend, along the long leg first', () => {
  assert.equal(m.knightCorner('g5', 'f3'), 'g3');
  assert.equal(m.knightCorner('b1', 'd2'), 'd1');
  assert.equal(m.knightCorner('a1', 'c3'), null);
  assert.equal(m.knightCorner('e2', 'e4'), null);
});

check('marks belong to the position, not the move counters', () => {
  assert.equal(m.positionKey('8/8/8/8/8/8/8/K1k5 w - - 0 1'), m.positionKey('8/8/8/8/8/8/8/K1k5 w - - 12 40'));
  assert.notEqual(m.positionKey('8/8/8/8/8/8/8/K1k5 w - - 0 1'), m.positionKey('8/8/8/8/8/8/8/K1k5 b - - 0 1'));
});

check('saving and loading, and damaged storage', () => {
  const map = { 'x w': [arrow('c1', 'c4'), ring('f3'), square('b5')], 'y b': [] };
  assert.deepEqual(m.unpack(m.pack(map)), { 'x w': map['x w'] });
  assert.equal(m.pack({ 'y b': [] }), null);
  for (const bad of [null, '', '{', '[]', '7', 'null', '{"x w":5}', '{"x w":"zz ae9e1i ac1c1i rc1c2d"}']) assert.deepEqual(m.unpack(bad), {});
});

check('PGN notes that a PGN reader accepts, with the moves unchanged', () => {
  const c = new Chess();
  const fens = [c.fen()];
  const sans = ['e4', 'e5', 'Nf3', 'Nc6', 'Bb5'];
  for (const s of sans) {
    c.move(s);
    fens.push(c.fen().split(' ').slice(0, 4).join(' ')); // the server stores positions without counters
  }
  const map = { [m.positionKey(fens[0])]: [arrow('e2', 'e4')], [m.positionKey(fens[3])]: [ring('e5'), square('e5', 'danger'), arrow('f3', 'e5', 'key')] };
  const text = m.pgnWithMarks([['White', 'A "Q" \\ B'], ['Result', '1-0']], sans, fens, map);
  assert.match(text, /\{ \[%cal Ye2e4\] \} 1\. e4 e5 2\. Nf3 \{ \[%csl Re5\]\[%cal Gf3e5\] \} 2\.\.\. Nc6 3\. Bb5 1-0\n$/);
  const back = new Chess();
  back.loadPgn(text);
  assert.deepEqual(back.history(), sans);
});

check('words for a screen reader', () => {
  assert.equal(m.describe([arrow('c1', 'c4'), ring('f3')]), 'arrow from c1 to c4 (idea), ring on f3 (danger)');
});

console.log(`${n} checks passed`);
