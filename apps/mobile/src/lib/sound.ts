import { FILES } from './sound-files';
import { emit, prepare } from './sound-out';
import { soundBetween, type Sound } from './sound-kinds';
import { loadItem, saveItem } from './storage';

// Every sound of the app. The browser and the phone app play them differently: sound-out.web.ts and sound-out.ts.

const KEY = 'repertoire-coach:sound';
let on = loadItem(KEY) !== 'off';
let ended = 0;
let seen: string | null = null; // the position heard last, on whichever board

if (on) prepare(FILES);

export const soundOn = () => on;
export function setSound(value: boolean) {
  on = value;
  saveItem(KEY, value ? null : 'off');
  if (!value) return;
  prepare(FILES);
  emit('move');
}

export function playSound(kind: Sound) {
  if (!on) return;
  const now = Date.now();
  if (now - ended < 700) return; // the end of a game is heard once, and nothing on top of it
  if (kind === 'end') ended = now;
  emit(kind);
}

/** A board shows this position now: plays the move that led to it, whoever made it. */
export function hear(fen: string) {
  const before = seen;
  seen = fen;
  if (!on || !before || before === fen) return;
  const kind = soundBetween(before, fen);
  if (kind) playSound(kind);
}
