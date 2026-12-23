import { router } from 'expo-router';
import { useRef, useState } from 'react';
import { Text, useWindowDimensions, View } from 'react-native';

import { buzz } from '@/lib/haptics';
import { codeIn } from '@/lib/links';
import { colors, font, space } from '@/lib/theme';

import { CAN_SCAN, Scanner } from './Scanner';
import { Below, Big, Input } from './social-ui';

/** Scan a friend's code, or type it. Opens their twin. */
export function ScanSheet({ onClose }: { onClose: () => void }) {
  const { width } = useWindowDimensions();
  const [text, setText] = useState('');
  const [other, setOther] = useState(false);
  const done = useRef(false);
  const open = (code: string) => {
    if (done.current) return; // the camera sees the same code many times a second
    done.current = true;
    buzz('good');
    onClose();
    router.push(`/t/${code}`);
  };
  const typed = codeIn(text);
  return (
    <Below onClose={onClose} label="Scan a code">
      <View style={{ gap: space(3), padding: space(2), alignItems: 'center' }}>
        <Text style={[font.title, { textAlign: 'center' }]}>Scan a friend’s code</Text>
        {CAN_SCAN && (
          <Scanner
            size={Math.min(300, width - 80)}
            onText={(t) => {
              const code = codeIn(t);
              if (code) open(code);
              else setOther(true);
            }}
          />
        )}
        {other && <Text style={[font.small, { color: colors.warn, textAlign: 'center' }]}>That QR code isn’t from ChessTwin.</Text>}
        <View style={{ flexDirection: 'row', gap: space(2), alignSelf: 'stretch' }}>
          <Input label="Code" value={text} onChangeText={setText} placeholder="Or type the code" autoCapitalize="characters" maxLength={60} style={{ flex: 1 }} onSubmitEditing={() => typed && open(typed)} />
          <View style={{ width: 92 }}>
            <Big title="Open" kind={typed ? 'main' : 'line'} disabled={!typed} onPress={() => typed && open(typed)} />
          </View>
        </View>
      </View>
    </Below>
  );
}
