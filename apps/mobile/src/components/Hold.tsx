import { useRef, useState, type ReactNode } from 'react';
import { Modal, Platform, Pressable, StyleSheet, Text, View } from 'react-native';

import { buzz } from '@/lib/haptics';
import { colors, font, radius, shadow, space } from '@/lib/theme';

import { Button } from './ui';

/** No text selection or callout menu in the way of a long press. */
export const noSelect = Platform.OS === 'web' ? ({ userSelect: 'none', WebkitUserSelect: 'none', WebkitTouchCallout: 'none' } as object) : {};

/** A short explanation that slides up from the bottom of the screen. */
export function Sheet({ title, text, action, onClose }: { title: string; text: string; action?: { label: string; onPress: () => void }; onClose: () => void }) {
  const began = useRef(false); // the finger that opened the sheet is still down: letting go must not close it
  return (
    <Modal visible transparent animationType="fade" onRequestClose={onClose} supportedOrientations={['portrait', 'landscape']}>
      <Pressable style={[StyleSheet.absoluteFill, styles.shade]} onPressIn={() => (began.current = true)} onPress={() => began.current && onClose()} accessibilityLabel="Close" />
      <View style={styles.sheet} role="dialog" aria-label={title}>
        <Text style={font.h2}>{title}</Text>
        <Text style={font.body}>{text}</Text>
        <View style={{ flexDirection: 'row', gap: space(2) }}>
          {action && (
            <Button
              title={action.label}
              onPress={() => {
                onClose();
                action.onPress();
              }}
            />
          )}
          <Button title="Close" kind="secondary" onPress={onClose} />
        </View>
      </View>
    </Modal>
  );
}

/** Tap or hold a label to read what it means. */
export function Hold({ title, text, children }: { title: string; text: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const show = () => {
    buzz('move');
    setOpen(true);
  };
  return (
    <>
      <Pressable onLongPress={show} delayLongPress={350} onPress={show} accessibilityRole="button" accessibilityHint={`Explains “${title}”`} hitSlop={6} style={[{ alignSelf: 'flex-start' }, noSelect]}>
        {children}
      </Pressable>
      {open && <Sheet title={title} text={text} onClose={() => setOpen(false)} />}
    </>
  );
}

const styles = StyleSheet.create({
  shade: { backgroundColor: 'rgba(6,20,14,0.45)' },
  sheet: { position: 'absolute', bottom: space(4), alignSelf: 'center', width: '94%', maxWidth: 520, gap: space(3), padding: space(5), borderRadius: radius.lg, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.card, ...shadow },
});
