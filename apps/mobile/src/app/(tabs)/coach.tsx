import { useMutation, useQuery } from '@tanstack/react-query';
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import { KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View, type ScrollViewInstance } from 'react-native';

import { NeedsPlayer } from '@/components/NeedsPlayer';
import { TopBar } from '@/components/TopBar';
import { Button, Card, ErrorBox, Icon } from '@/components/ui';
import { api, type ChatMessage, type ChatReply } from '@/lib/api';
import { usePlayer } from '@/lib/player';
import { colors, font, radius, space } from '@/lib/theme';

const SUGGESTIONS = [
  'What should I work on?',
  'What’s my playing style, and how can I improve?',
  'Do I play the Queen’s Gambit well?',
  'How do I handle time pressure?',
  'How are my endgames?',
  'Do I stick to my repertoire?',
  'What are my strengths?',
];
const CONSENT_KEY = 'repertoire-coach:ai-consent';

interface Turn extends ChatMessage {
  reply?: ChatReply;
}

function loadConsent(): boolean {
  if (Platform.OS !== 'web') return false;
  try {
    return globalThis.localStorage?.getItem(CONSENT_KEY) === 'yes';
  } catch {
    return false;
  }
}

export default function Coach() {
  const { username } = usePlayer();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [draft, setDraft] = useState('');
  const [consent, setConsent] = useState(loadConsent);
  const scroll = useRef<ScrollViewInstance>(null);
  const status = useQuery({ queryKey: ['chat-status'], queryFn: api.chatStatus, staleTime: Infinity });
  const { q } = useLocalSearchParams<{ q?: string }>();
  const asked = useRef<string | null>(null);

  // A different player means a different conversation.
  useEffect(() => setTurns([]), [username]);

  const send = useMutation({
    mutationFn: (history: ChatMessage[]) => api.chat(username!, history),
    onSuccess: (reply) => setTurns((t) => [...t, { role: 'assistant', content: reply.answer, reply }]),
  });

  const name = username?.replace(/^(chesscom|pgn):/, '') ?? '';
  const needsConsent = status.data?.llm_enabled && !consent;

  const ask = (text: string) => {
    const q = text.trim();
    if (!q || !username || send.isPending || needsConsent) return;
    const next: Turn[] = [...turns, { role: 'user', content: q }];
    setTurns(next);
    setDraft('');
    send.mutate(next.map(({ role, content }) => ({ role, content })));
  };

  // A question passed from another screen ("Ask the coach" buttons) is sent once.
  useEffect(() => {
    if (q && username && q !== asked.current && status.data && !needsConsent) {
      asked.current = q;
      ask(q);
    }
  });

  const agree = () => {
    setConsent(true);
    if (Platform.OS === 'web') {
      try {
        globalThis.localStorage?.setItem(CONSENT_KEY, 'yes');
      } catch {}
    }
  };

  if (!username) return <NeedsPlayer />;
  return (
    <KeyboardAvoidingView style={{ flex: 1, backgroundColor: colors.bg }} behavior={Platform.OS === 'ios' ? 'padding' : undefined} keyboardVerticalOffset={90}>
      <ScrollView
        ref={scroll}
        contentContainerStyle={styles.content}
        onContentSizeChange={() => scroll.current?.scrollToEnd({ animated: true })}
      >
        <View style={styles.inner}>
          <TopBar range={false} />
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: space(3), marginTop: space(1) }}>
            <View style={styles.spark}>
              <Icon name="star" size={18} color={colors.limeInk} />
            </View>
            <View style={{ flex: 1 }}>
              <Text style={font.title}>Coach</Text>
              <Text style={font.small}>Ask anything about {name}'s games. Every number is checked against the statistics, with links to the games.</Text>
            </View>
          </View>
          {needsConsent && (
            <Card>
              <Text style={font.h2}>Before you chat</Text>
              <Text style={[font.small, { marginTop: space(1) }]}>
                Your questions and statistics about {name}'s games are sent to {status.data?.provider} ({status.data?.model}) to
                write answers. Nothing else about you is sent.
              </Text>
              <View style={{ marginTop: space(3), flexDirection: 'row', gap: space(3), alignItems: 'center' }}>
                <Button title="I agree" onPress={agree} />
                <Pressable onPress={() => router.push('/privacy')} accessibilityRole="link">
                  <Text style={[font.small, { textDecorationLine: 'underline' }]}>Privacy policy</Text>
                </Pressable>
              </View>
            </Card>
          )}

          {turns.length === 0 && (
            <Card title="Try asking" icon="help-circle">
              <View style={styles.suggestions}>
                {SUGGESTIONS.map((s) => (
                  <Pressable key={s} onPress={() => ask(s)} style={styles.suggestion} accessibilityRole="button">
                    <Text style={[font.body, { color: colors.limeInk }]}>{s}</Text>
                  </Pressable>
                ))}
              </View>
            </Card>
          )}

          {turns.map((t, i) => (
            <Bubble key={i} turn={t} />
          ))}
          {send.isPending && (
            <View style={styles.turnRow}>
              <View style={styles.spark}>
                <Icon name="star" size={16} color={colors.limeInk} />
              </View>
              <View style={[styles.bubble, styles.coach]}>
                <Text style={font.small}>Looking through the games…</Text>
              </View>
            </View>
          )}
          {send.error && <ErrorBox error={send.error} />}
        </View>
      </ScrollView>

      <View style={styles.composer}>
        <View style={[styles.inner, { flexDirection: 'row', gap: space(2) }]}>
          <TextInput
            value={draft}
            onChangeText={setDraft}
            onSubmitEditing={() => ask(draft)}
            placeholder={needsConsent ? 'Agree above to start chatting' : 'Ask about openings, strengths, time pressure…'}
            placeholderTextColor={colors.faint}
            editable={!needsConsent}
            style={styles.input}
            accessibilityLabel="Question for the coach"
          />
          <Button title="Send" onPress={() => ask(draft)} disabled={!draft.trim() || send.isPending || !!needsConsent} />
        </View>
      </View>
    </KeyboardAvoidingView>
  );
}

function Bubble({ turn }: { turn: Turn }) {
  const user = turn.role === 'user';
  const r = turn.reply;
  const verified = r && r.unverified_numbers.length === 0;
  return (
    <View style={[styles.turnRow, user && { flexDirection: 'row-reverse' }]}>
      <View style={[styles.spark, user && { backgroundColor: colors.card, borderWidth: 1, borderColor: colors.line }]}>
        <Icon name={user ? 'user' : 'star'} size={16} color={user ? colors.muted : colors.limeInk} />
      </View>
      <View style={{ flex: 1, alignItems: user ? 'flex-end' : 'flex-start', gap: space(2) }}>
        <View style={[styles.bubble, user ? styles.user : styles.coach]}>
          <Text style={[font.body, { lineHeight: 23 }]}>{turn.content}</Text>
          {verified && (
            <View style={styles.verified}>
              <Icon name="check-circle" size={15} color={colors.good} />
              <Text style={[font.tiny, { color: colors.ink, fontWeight: '600' }]}>Verified against your stats</Text>
            </View>
          )}
          {r && r.unverified_numbers.length > 0 && (
            <Text style={[font.tiny, { color: colors.bad, marginTop: space(2) }]}>
              Check these figures: {r.unverified_numbers.join(', ')} don't match the statistics.
            </Text>
          )}
        </View>
        {r && r.citations.length > 0 && (
          <View style={{ gap: space(1.5), maxWidth: '100%' }}>
            <Text style={[font.tiny, { fontWeight: '700', color: colors.ink }]}>Evidence</Text>
            <View style={styles.citations}>
              {r.citations.map((c) => (
                <Pressable
                  key={`${c.game_id}-${c.ply}`}
                  onPress={() => router.push({ pathname: '/game', params: { id: String(c.game_id), ply: String(c.ply) } })}
                  style={styles.citation}
                  accessibilityRole="button"
                  accessibilityLabel={`Open game: ${c.label}`}
                >
                  <Icon name="file-text" size={14} color={colors.accent} />
                  <Text style={[font.tiny, { color: colors.accent, fontWeight: '600' }]} numberOfLines={1}>
                    {c.label}
                  </Text>
                  <Icon name="external-link" size={13} color={colors.accent} />
                </Pressable>
              ))}
            </View>
          </View>
        )}
        {r && <Text style={[font.tiny, { color: colors.faint }]}>{r.mode === 'llm' ? 'AI coach' : 'Offline coach (no AI key set): answers straight from your statistics'}</Text>}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  content: { padding: space(6), paddingTop: space(4), alignItems: 'center', paddingBottom: space(8) },
  inner: { width: '100%', maxWidth: 880, gap: space(4) },
  suggestions: { flexDirection: 'row', flexWrap: 'wrap', gap: space(2) },
  suggestion: { backgroundColor: colors.limeSoft, borderRadius: radius.md, paddingHorizontal: space(3.5), paddingVertical: space(2.5) },
  turnRow: { flexDirection: 'row', gap: space(3), alignItems: 'flex-start' },
  spark: { width: 34, height: 34, borderRadius: 17, backgroundColor: colors.lime, alignItems: 'center', justifyContent: 'center' },
  bubble: { padding: space(4), borderRadius: radius.lg, maxWidth: '100%' },
  user: { backgroundColor: colors.limeSoft, borderWidth: 1, borderColor: '#E3F0B4' },
  coach: { backgroundColor: colors.card, borderWidth: 1, borderColor: colors.line },
  verified: { flexDirection: 'row', alignItems: 'center', gap: space(1.5), alignSelf: 'flex-start', marginTop: space(3), backgroundColor: colors.goodSoft, borderRadius: radius.sm, paddingHorizontal: space(2.5), paddingVertical: space(1.5) },
  citations: { flexDirection: 'row', flexWrap: 'wrap', gap: space(2) },
  citation: { flexDirection: 'row', alignItems: 'center', gap: space(1.5), borderWidth: 1, borderColor: colors.line, backgroundColor: colors.card, borderRadius: radius.sm, paddingHorizontal: space(3), paddingVertical: space(2), maxWidth: 300 },
  composer: { borderTopWidth: 1, borderTopColor: colors.line, backgroundColor: colors.card, padding: space(3), alignItems: 'center' },
  input: {
    flex: 1,
    minWidth: 0,
    borderWidth: 1,
    borderColor: colors.line,
    borderRadius: radius.md,
    paddingHorizontal: space(3),
    paddingVertical: space(2.5),
    fontSize: 16,
    color: colors.ink,
    backgroundColor: colors.bg,
  },
});
