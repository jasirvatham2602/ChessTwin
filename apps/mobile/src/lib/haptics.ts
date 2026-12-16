import * as Haptics from 'expo-haptics';
import { Platform } from 'react-native';

import { loadItem, saveItem } from './storage';

const KEY = 'repertoire-coach:vibration';
let on = loadItem(KEY) !== 'off';
const canWeb = Platform.OS === 'web' && typeof navigator !== 'undefined' && 'vibrate' in navigator && navigator.maxTouchPoints > 0;
/** iPhone browsers can't vibrate; the app can. Computers have nothing to vibrate. */
export const CAN_VIBRATE = Platform.OS !== 'web' || canWeb;

export const vibrationOn = () => on;
export function setVibration(value: boolean) {
  on = value;
  saveItem(KEY, value ? null : 'off');
  if (value) buzz('move');
}

/** A light touch for a move, a firmer one for a capture or check, and a pattern when something ends or goes wrong. */
export function buzz(kind: 'move' | 'capture' | 'good' | 'bad') {
  if (!on || !CAN_VIBRATE) return;
  if (Platform.OS === 'web') {
    navigator.vibrate({ move: 12, capture: 28, good: [18, 60, 18], bad: [45, 50, 45] }[kind]);
    return;
  }
  const done =
    kind === 'move'
      ? Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light)
      : kind === 'capture'
        ? Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Medium)
        : Haptics.notificationAsync(kind === 'good' ? Haptics.NotificationFeedbackType.Success : Haptics.NotificationFeedbackType.Error);
  done.catch(() => {});
}

export const buzzMove = (san: string) => buzz(/[x+#]/.test(san) ? 'capture' : 'move');
