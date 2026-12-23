import type { Sound } from './sound-kinds';

// Made by scripts/make-sounds.py.
export const FILES: Record<Sound, number> = {
  move: require('../../assets/sounds/move.wav'),
  capture: require('../../assets/sounds/capture.wav'),
  castle: require('../../assets/sounds/castle.wav'),
  check: require('../../assets/sounds/check.wav'),
  end: require('../../assets/sounds/end.wav'),
  low: require('../../assets/sounds/low.wav'),
};
