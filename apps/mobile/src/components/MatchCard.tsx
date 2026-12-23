import { useState } from 'react';
import { Platform, StyleSheet, Text, View } from 'react-native';

import type { EvidenceLevel, PrintRegion, PrintVisual } from '@/lib/api';
import { likeness, matchWords } from '@/lib/match';
import { shareCard, SIZES, type ShareSize } from '@/lib/share-print';
import { colors, font, radius, sans, space } from '@/lib/theme';

import { Fingerprint, PRINT_RATIO } from './Fingerprint';
import { Below, Big, sharedLayer, SwitchRow } from './social-ui';
import { Segmented } from './ui';

interface Side {
  archetype: { name: string; piece: string };
  visual: PrintVisual;
  regions: Record<PrintRegion, { preference: number | null; evidence: EvidenceLevel }>;
}

/** Two halves of two prints, meeting in the middle, with a name for the pair. `theirs` null: a name that isn't put on a picture. */
export function MatchCard({ you, them, range, name, mine, theirs, id, onPlay, closeness }: { you: Side; them: Side; range: [number, number]; name: string; mine: string; theirs: string | null; id: string; onPlay?: () => void; closeness?: number }) {
  const [open, setOpen] = useState(false);
  const [size, setSize] = useState<ShareSize>('square');
  const [named, setNamed] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const words = matchWords(you.regions, them.regions, range, name, named ? { you: mine, them: theirs } : undefined);
  const share = async () => {
    setError(null);
    try {
      await shareCard({ title: words.title, line: words.card, foot: named && theirs ? `${mine}  ·  ${theirs}` : 'Two players, one print', words: `${words.title}. ${words.card} Compared by ChessTwin.` }, size, id, 'style-match');
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };
  const settled = range[0] > 0 || range[1] < 0;
  const native = NATIVE;
  return (
    <View style={{ gap: space(3), width: '100%', maxWidth: 440, alignSelf: 'center' }}>
      <View style={styles.card}>
        <Text style={[font.small, { color: colors.gold, letterSpacing: 2, fontWeight: '600' }]}>STYLE MATCH</Text>
        <View id={id} style={{ width: '88%', maxWidth: 250, aspectRatio: PRINT_RATIO }}>
          <Fingerprint id={`${id}-print`} layer={sharedLayer(them, 'emerald')} then={sharedLayer(you, 'gold')} split={0.5} piece={null} marks={false} />
        </View>
        <View style={{ flexDirection: 'row', width: '100%', maxWidth: 250 }}>
          <Text style={[styles.who, { color: '#E5C78E' }]} numberOfLines={1}>
            {mine}
          </Text>
          <Text style={[styles.who, { color: '#8AC79D' }]} numberOfLines={1}>
            {name}
          </Text>
        </View>
        <Text style={[font.display, { color: '#F5F2E9', textAlign: 'center', fontSize: 36, lineHeight: 39, maxWidth: 300 }]} accessibilityRole="header">
          {words.title}
        </Text>
        <Text style={[font.body, { color: colors.sidebarMuted, textAlign: 'center' }]}>{words.line}</Text>
        {settled && closeness !== undefined && (
          <View style={styles.pill}>
            <Text style={[font.small, { color: '#DDEEDF', fontWeight: '600' }]}>{likeness(closeness, true)} styles</Text>
          </View>
        )}
      </View>
      <View style={{ flexDirection: 'row', gap: space(2.5) }}>
        <Big row title="Share card" icon="share" onPress={() => setOpen(true)} />
        {onPlay && <Big row title={`Play ${name}`} icon="play" kind="line" onPress={onPlay} />}
      </View>
      {open && (
        <Below onClose={() => setOpen(false)} label="Share this match">
          <View style={{ gap: space(3), padding: space(2) }}>
            <Text style={font.title}>Share this match</Text>
            <Text style={font.small}>{native ? 'The name of your match, in words.' : 'A picture of both prints and the name of your match.'} No ratings and no games.</Text>
            {Platform.OS === 'web' && <Segmented options={(Object.keys(SIZES) as ShareSize[]).map((s) => ({ value: s, label: SIZES[s].label }))} value={size} onChange={setSize} />}
            <SwitchRow label={theirs ? `Show names (${mine} and ${theirs})` : `Show my name (${mine})`} on={named} onChange={setNamed} />
            {named && theirs && <Text style={font.tiny}>Check with {theirs} before you post their name.</Text>}
            <Big title={native ? 'Share' : 'Get the picture'} icon="download" onPress={share} />
            {error && <Text style={[font.small, { color: colors.bad }]}>{error}</Text>}
          </View>
        </Below>
      )}
    </View>
  );
}
const NATIVE = Platform.OS !== 'web';

const styles = StyleSheet.create({
  card: { alignItems: 'center', gap: space(2), paddingHorizontal: space(4), paddingVertical: space(5), borderRadius: 26, borderWidth: 1, borderColor: 'rgba(216,183,116,0.5)', backgroundColor: '#06291B' },
  who: { flex: 1, textAlign: 'center', fontFamily: sans, fontSize: 16, fontWeight: '600' },
  pill: { marginTop: space(1), paddingHorizontal: space(4), paddingVertical: space(1.5), borderRadius: radius.pill, backgroundColor: '#2C4635' },
});
