import { Asset } from 'expo-asset';

import type { Sound } from './sound-kinds';

// Web Audio rather than <audio>: Safari starts an <audio> element noticeably late, and a move has to be heard at once.
let out: AudioContext | null = null;
let files: Record<Sound, number> | null = null;
const ready: Partial<Record<Sound, AudioBuffer>> = {};
let waiting: { kind: Sound; at: number } | null = null; // asked for while the sounds were still loading

function unlock() {
  if (!files) return;
  if (!out) {
    if (typeof AudioContext === 'undefined') return;
    // iPhones: follow the silent switch, and let music go on.
    const session = (navigator as { audioSession?: { type: string } }).audioSession;
    if (session) session.type = 'ambient';
    out = new AudioContext({ latencyHint: 'interactive' });
    for (const [kind, file] of Object.entries(files) as [Sound, number][])
      fetch(Asset.fromModule(file).uri)
        .then((r) => r.arrayBuffer())
        .then((b) => out!.decodeAudioData(b))
        .then((b) => {
          ready[kind] = b;
          if (waiting?.kind === kind && Date.now() - waiting.at < 400) emit(kind);
        })
        .catch(() => {}); // no sound is no reason to stop a game
  }
  if (out.state !== 'running') void out.resume().catch(() => {});
}

/** Browsers allow sound only after the first click, tap or key. */
export function prepare(all: Record<Sound, number>) {
  if (files || typeof window === 'undefined') return;
  files = all;
  for (const e of ['pointerdown', 'pointerup', 'keydown']) window.addEventListener(e, unlock, { capture: true, passive: true });
}

export function emit(kind: Sound) {
  unlock();
  waiting = null;
  const sound = ready[kind];
  if (!out || !sound) {
    waiting = { kind, at: Date.now() };
    return;
  }
  if (out.state !== 'running') return; // never late: a sound held back would come with a later move
  const s = out.createBufferSource();
  s.buffer = sound;
  s.connect(out.destination);
  s.start();
}
