import { CameraView, useCameraPermissions } from 'expo-camera';
import { Linking, Text, View } from 'react-native';

import { font, space } from '@/lib/theme';

import { Button } from './ui';

export const CAN_SCAN = true;

/** The camera, until it sees a QR code. The browser has its own version (Scanner.web.tsx). */
export function Scanner({ size, onText }: { size: number; onText: (text: string) => void }) {
  const [allowed, ask] = useCameraPermissions();
  if (!allowed) return <View style={{ width: size, height: size }} />;
  if (!allowed.granted)
    return (
      <View style={{ gap: space(3) }}>
        <Text style={font.body}>The camera is used only to read the code. Nothing is recorded.</Text>
        <Button title={allowed.canAskAgain ? 'Use the camera' : 'Open Settings'} icon="camera" onPress={() => void (allowed.canAskAgain ? ask() : Linking.openSettings())} />
      </View>
    );
  return (
    <View style={{ width: size, height: size, borderRadius: 22, overflow: 'hidden' }}>
      <CameraView style={{ flex: 1 }} facing="back" barcodeScannerSettings={{ barcodeTypes: ['qr'] }} onBarcodeScanned={(r) => onText(r.data)} />
    </View>
  );
}
