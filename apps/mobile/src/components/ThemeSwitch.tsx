import { useState } from 'react';
import { Pressable, Text, View } from 'react-native';

import { setVibration, vibrationOn } from '@/lib/haptics';
import { setSound, soundOn } from '@/lib/sound';
import { BOARDS, boardChoice, colors, font, setBoard, setTheme, space, THEME_NEEDS_RESTART, themeChoice, type BoardChoice, type ThemeChoice } from '@/lib/theme';

import { Segmented } from './ui';

const OPTIONS: { value: ThemeChoice; label: string }[] = [
  { value: 'system', label: 'Match device' },
  { value: 'light', label: 'Light' },
  { value: 'dark', label: 'Dark' },
];

export function ThemeSwitch() {
  const [choice, setChoice] = useState(themeChoice);
  return (
    <View style={{ gap: space(2) }}>
      <Segmented
        options={OPTIONS}
        value={choice}
        onChange={(c) => {
          setTheme(c);
          setChoice(c);
        }}
      />
      {THEME_NEEDS_RESTART && <Text style={font.small}>Takes effect the next time you open the app.</Text>}
    </View>
  );
}

export function VibrationSwitch() {
  const [on, setOn] = useState(vibrationOn);
  return (
    <View style={{ gap: space(2) }}>
      <Text style={[font.small, { fontWeight: '600', color: colors.ink }]}>Vibrate on moves</Text>
      <Segmented
        options={[
          { value: 'on', label: 'On' },
          { value: 'off', label: 'Off' },
        ]}
        value={on ? 'on' : 'off'}
        onChange={(v) => {
          setVibration(v === 'on');
          setOn(v === 'on');
        }}
      />
    </View>
  );
}

export function SoundSwitch() {
  const [on, setOn] = useState(soundOn);
  return (
    <View style={{ gap: space(2) }}>
      <Text style={[font.small, { fontWeight: '600', color: colors.ink }]}>Sound on moves</Text>
      <Segmented
        options={[
          { value: 'on', label: 'On' },
          { value: 'off', label: 'Off' },
        ]}
        value={on ? 'on' : 'off'}
        onChange={(v) => {
          setSound(v === 'on');
          setOn(v === 'on');
        }}
      />
    </View>
  );
}

export function BoardSwitch() {
  const [choice, setChoice] = useState(boardChoice);
  return (
    <View style={{ gap: space(2) }}>
      <Text style={[font.small, { fontWeight: '600', color: colors.ink }]}>Board</Text>
      <View accessibilityRole="radiogroup" style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(3) }}>
        {(Object.keys(BOARDS) as BoardChoice[]).map((k) => {
          const [name, light, dark] = BOARDS[k];
          const on = k === choice;
          return (
            <Pressable
              key={k}
              onPress={() => {
                setBoard(k);
                setChoice(k);
              }}
              accessibilityRole="radio"
              accessibilityState={{ checked: on }}
              aria-checked={on}
              style={{ alignItems: 'center', gap: 4, padding: 6, borderRadius: 12, borderWidth: 2, borderColor: on ? colors.accent : 'transparent' }}
            >
              <View style={{ width: 56, height: 56, flexDirection: 'row', flexWrap: 'wrap', borderRadius: 8, overflow: 'hidden' }}>
                {Array.from({ length: 16 }, (_, i) => (
                  <View key={i} style={{ width: 14, height: 14, backgroundColor: (i + Math.floor(i / 4)) % 2 ? dark : light }} />
                ))}
              </View>
              <Text style={font.tiny}>{name}</Text>
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}
