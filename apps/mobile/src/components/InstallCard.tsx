import { Text, View } from 'react-native';

import { install, useInstall, type InstallWay } from '@/lib/install';
import { font, space } from '@/lib/theme';

import { Button, Card } from './ui';

const HOW: Record<Exclude<InstallWay, 'none' | 'prompt'>, string> = {
  'mac-safari': 'In Safari’s menu bar, choose File, then Add to Dock.',
  iphone: 'Tap Share, then Add to Home Screen.',
  android: 'Open the browser’s menu, then tap Install app or Add to Home screen.',
};

/** Shown only where it can be installed and isn't yet. */
export function InstallCard() {
  const way = useInstall();
  if (way === 'none') return null;
  return (
    <Card title="Get the app" icon="download">
      <View style={{ gap: space(3) }}>
        <Text style={font.body}>ChessTwin gets its own icon and window, without the browser around it. It is the same app and the same data.</Text>
        {way === 'prompt' ? (
          <View style={{ flexDirection: 'row' }}>
            <Button title="Install ChessTwin" icon="download" onPress={() => void install()} />
          </View>
        ) : (
          <Text style={[font.body, { fontWeight: '600' }]}>{HOW[way]}</Text>
        )}
      </View>
    </Card>
  );
}
