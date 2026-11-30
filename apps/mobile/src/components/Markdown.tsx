import { Text, View } from 'react-native';

import { colors, font, space } from '@/lib/theme';

/** Inline **bold** spans. */
function inline(text: string, key: string) {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((p, i) =>
    p.startsWith('**') && p.endsWith('**') ? (
      <Text key={`${key}-${i}`} style={{ fontWeight: '700', color: colors.ink }}>
        {p.slice(2, -2)}
      </Text>
    ) : (
      <Text key={`${key}-${i}`}>{p}</Text>
    ),
  );
}

/** A small renderer for the report text: ## headings, **bold**, "- " bullets and paragraphs. */
export function Markdown({ text }: { text: string }) {
  const blocks = text.split(/\n{2,}/);
  return (
    <View style={{ gap: space(3) }}>
      {blocks.map((block, bi) => {
        const lines = block.split('\n').filter((l) => l.trim());
        return (
          <View key={bi} style={{ gap: space(1.5) }}>
            {lines.map((line, li) => {
              const k = `${bi}-${li}`;
              if (line.startsWith('### ') || line.startsWith('## ') || line.startsWith('# '))
                return (
                  <Text key={k} style={[font.h2, { marginTop: bi ? space(1) : 0 }]}>
                    {line.replace(/^#+\s*/, '')}
                  </Text>
                );
              if (/^\s*[-*•]\s+/.test(line))
                return (
                  <View key={k} style={{ flexDirection: 'row', gap: space(2), paddingLeft: space(1) }}>
                    <Text style={[font.body, { color: colors.accent }]}>•</Text>
                    <Text style={[font.body, { flex: 1, lineHeight: 22, color: colors.ink }]}>{inline(line.replace(/^\s*[-*•]\s+/, ''), k)}</Text>
                  </View>
                );
              return (
                <Text key={k} style={[font.body, { lineHeight: 23, color: colors.ink }]}>
                  {inline(line, k)}
                </Text>
              );
            })}
          </View>
        );
      })}
    </View>
  );
}
