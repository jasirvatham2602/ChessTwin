import { createAudioPlayer, setAudioModeAsync, type AudioPlayer } from 'expo-audio';

import type { Sound } from './sound-kinds';

const players: Partial<Record<Sound, AudioPlayer>> = {};

/** Silent when the phone's switch is on silent, and music that is already playing goes on. */
export function prepare(files: Record<Sound, number>) {
  if (players.move) return;
  setAudioModeAsync({ playsInSilentMode: false, interruptionMode: 'mixWithOthers' }).catch(() => {});
  for (const [kind, file] of Object.entries(files) as [Sound, number][]) players[kind] = createAudioPlayer(file);
}

export function emit(kind: Sound) {
  const p = players[kind];
  if (!p) return;
  p.seekTo(0).then(
    () => p.play(),
    () => {},
  );
}
