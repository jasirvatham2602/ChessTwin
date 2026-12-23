import { useEffect, useRef, useState } from 'react';
import { Text, View } from 'react-native';

import { colors, font } from '@/lib/theme';

export const CAN_SCAN = typeof navigator !== 'undefined' && !!navigator.mediaDevices?.getUserMedia;

/** The camera, until it sees a QR code. The pictures are read in the browser and go nowhere. */
export function Scanner({ size, onText }: { size: number; onText: (text: string) => void }) {
  const video = useRef<HTMLVideoElement>(null);
  const told = useRef(onText);
  told.current = onText;
  const [problem, setProblem] = useState<string | null>(null);
  useEffect(() => {
    let stream: MediaStream | null = null;
    let timer: ReturnType<typeof setTimeout>;
    let over = false;
    void (async () => {
      try {
        const [{ default: read }, media] = await Promise.all([import('jsqr'), navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } })]);
        stream = media;
        if (over || !video.current) return media.getTracks().forEach((t) => t.stop());
        video.current.srcObject = media;
        await video.current.play();
        const canvas = document.createElement('canvas');
        const c = canvas.getContext('2d', { willReadFrequently: true })!;
        const look = () => {
          const v = video.current;
          if (over || !v) return;
          if (v.videoWidth) {
            const side = Math.min(v.videoWidth, v.videoHeight);
            canvas.width = canvas.height = Math.min(480, side);
            c.drawImage(v, (v.videoWidth - side) / 2, (v.videoHeight - side) / 2, side, side, 0, 0, canvas.width, canvas.height);
            const found = read(c.getImageData(0, 0, canvas.width, canvas.height).data, canvas.width, canvas.height, { inversionAttempts: 'dontInvert' });
            if (found?.data) told.current(found.data);
          }
          timer = setTimeout(look, 180);
        };
        look();
      } catch (e) {
        const denied = (e as Error).name === 'NotAllowedError';
        if (!over) setProblem(denied ? 'ChessTwin can’t use the camera. Allow it in your browser’s settings for this site, or type the code instead.' : 'No camera was found. Type the code instead.');
      }
    })();
    return () => {
      over = true;
      clearTimeout(timer);
      stream?.getTracks().forEach((t) => t.stop());
    };
  }, []);
  if (problem) return <Text style={[font.body, { color: colors.bad }]}>{problem}</Text>;
  return (
    <View style={{ width: size, height: size, borderRadius: 22, overflow: 'hidden', backgroundColor: '#000' }}>
      <video ref={video} muted playsInline style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
    </View>
  );
}
