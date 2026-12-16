import { useState, type ReactNode } from 'react';
import { Modal, StyleSheet, useWindowDimensions, View } from 'react-native';
import { SafeAreaProvider, useSafeAreaInsets } from 'react-native-safe-area-context';

import { colors, space } from '@/lib/theme';

/** The board as large as the screen allows. Turn the phone on its side and the controls move next to it. */
export function BigBoard({ onClose, board, controls }: { onClose: () => void; board: (size: number) => ReactNode; controls: ReactNode }) {
  return (
    <Modal visible animationType="fade" onRequestClose={onClose} supportedOrientations={['portrait', 'landscape']}>
      <SafeAreaProvider>
        <Stage board={board} controls={controls} />
      </SafeAreaProvider>
    </Modal>
  );
}

function Stage({ board, controls }: { board: (size: number) => ReactNode; controls: ReactNode }) {
  const win = useWindowDimensions();
  const edge = useSafeAreaInsets();
  const [tall, setTall] = useState(130); // the height of the controls below an upright board
  const w = win.width - edge.left - edge.right - space(2) * 2;
  const h = win.height - edge.top - edge.bottom - space(2) * 2;
  const side = w > h;
  const size = Math.max(160, Math.floor((side ? Math.min(h, w - 210) : Math.min(w, h - tall - space(3))) / 8) * 8);
  return (
    <View style={[styles.stage, { flexDirection: side ? 'row' : 'column', paddingTop: edge.top + space(2), paddingBottom: edge.bottom + space(2), paddingLeft: edge.left + space(2), paddingRight: edge.right + space(2) }]}>
      {board(size)}
      <View style={side ? { width: Math.min(320, w - size - space(4)) } : { width: size }} onLayout={side ? undefined : (e) => setTall(e.nativeEvent.layout.height)}>
        {controls}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  stage: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: space(3), backgroundColor: colors.bg },
});
