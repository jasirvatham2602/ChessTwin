// Checks which sound a move makes (src/lib/sound-kinds.ts), without a test framework:
//   node scripts/check-sounds.mjs     (Node 23.6+ runs TypeScript files directly)
import assert from 'node:assert/strict';

import { Chess } from 'chess.js';

import { soundBetween } from '../src/lib/sound-kinds.ts';

const after = (...moves) => {
  const g = new Chess();
  for (const m of moves) g.move(m);
  return g.fen();
};
const last = (...moves) => soundBetween(after(...moves.slice(0, -1)), after(...moves));

assert.equal(last('e4'), 'move');
assert.equal(last('e4', 'd5', 'exd5'), 'capture');
assert.equal(last('e4', 'a6', 'e5', 'd5', 'exd6'), 'capture'); // en passant
assert.equal(last('e4', 'e5', 'Nf3', 'Nc6', 'Bc4', 'Bc5', 'O-O'), 'castle');
assert.equal(last('e4', 'f5', 'Qh5+'), 'check');
assert.equal(last('f3', 'e5', 'g4', 'Qh4#'), 'end');
assert.equal(soundBetween('7k/5K2/8/6Q1/8/8/8/8 w - - 0 1', '7k/5K2/6Q1/8/8/8/8/8 b - - 1 1'), 'end'); // stalemate
assert.equal(soundBetween('8/P6k/8/8/8/7p/8/K7 w - - 0 1', 'N7/7k/8/8/8/7p/8/K7 b - - 0 1'), 'move'); // promoting to a knight
const short = (fen) => fen.split(' ').slice(0, 4).join(' ');
assert.equal(soundBetween(short(after('e4')), short(after('e4', 'e5'))), 'move'); // positions saved without move numbers
assert.equal(soundBetween(after('e4', 'e5'), after('e4')), 'move'); // stepping back
assert.equal(soundBetween(after('e4'), after('e4')), null); // the same board drawn again
assert.equal(soundBetween(after('e4', 'e5', 'Nf3'), after()), null); // a jump, or another game
assert.equal(soundBetween('8/8/8/8/8/8/8/8 w - - 0 1', after('e4')), null); // a board being set up
console.log('sounds: all checks passed');
