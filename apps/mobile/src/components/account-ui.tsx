import { StyleSheet, Text, TextInput, View, type TextInputProps } from 'react-native';

import { colors, font, radius, space, sans } from '@/lib/theme';

export function Field({
  label,
  value,
  onChangeText,
  secret,
  hint,
  autoComplete,
  onSubmit,
}: {
  label: string;
  value: string;
  onChangeText: (t: string) => void;
  secret?: boolean;
  hint?: string;
  autoComplete?: TextInputProps['autoComplete'];
  onSubmit?: () => void;
}) {
  return (
    <View style={{ gap: space(1.5) }}>
      <Text style={[font.small, { color: colors.ink, fontWeight: '600' }]}>{label}</Text>
      <TextInput
        value={value}
        onChangeText={onChangeText}
        secureTextEntry={secret}
        autoCapitalize="none"
        autoCorrect={false}
        autoComplete={autoComplete}
        maxLength={200}
        onSubmitEditing={onSubmit}
        style={styles.input}
        accessibilityLabel={label}
      />
      {hint && <Text style={font.tiny}>{hint}</Text>}
    </View>
  );
}

export function RecoveryCode({ code }: { code: string }) {
  return (
    <View style={{ gap: space(3), marginBottom: space(4) }}>
      <Text style={font.h2}>Save your recovery code</Text>
      <Text style={font.small}>
        It's the only way back in if you forget your password, because we don't have your email. Keep it somewhere safe, like a password manager. It
        won't be shown again, and works once.
      </Text>
      <Text selectable style={styles.code} accessibilityLabel={`Recovery code ${code}`}>
        {code}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  input: {
    borderWidth: 1,
    borderColor: colors.line,
    borderRadius: radius.md,
    paddingHorizontal: space(3),
    paddingVertical: space(3),
    fontFamily: sans, fontSize: 16,
    color: colors.ink,
    backgroundColor: colors.bg,
  },
  code: {
    fontSize: 17,
    fontWeight: '700',
    letterSpacing: 1,
    textAlign: 'center',
    color: colors.ink,
    backgroundColor: colors.limeSoft,
    borderRadius: radius.md,
    paddingVertical: space(4),
    paddingHorizontal: space(2),
  },
});
