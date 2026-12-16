import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import { KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, useWindowDimensions, View, type ScrollViewInstance } from 'react-native';

import { Goals } from '@/components/Goals';
import { CoachBoard } from '@/components/CoachBoard';
import { NeedsPlayer } from '@/components/NeedsPlayer';
import { TopBar } from '@/components/TopBar';
import { Button, Card, ErrorBox, Icon, PageTitle, usePhone } from '@/components/ui';
import { useAccount } from '@/lib/account';
import { api, type ChatMessage, type SavedMessage } from '@/lib/api';
import { usePlayer } from '@/lib/player';
import { loadItem, saveItem } from '@/lib/storage';
import { colors, font, radius, space, WIDE, sans } from '@/lib/theme';

const SUGGESTIONS = [
  'What should I work on?',
  'What mistakes do I make most?',
  'Quiz me on a position from my games',
  'What’s my playing style, and how can I improve?',
  'Do I play the Queen’s Gambit well?',
  'How do I handle time pressure?',
  'How are my endgames?',
  'Do I stick to my repertoire?',
  'What are my strengths?',
];
const CONSENT_KEY = 'repertoire-coach:ai-consent-2'; // 2: positions from the games are sent too

interface Turn extends ChatMessage {
  reply?: SavedMessage['reply'];
}


export default function Coach() {
  const { username } = usePlayer();
  const { width } = useWindowDimensions();
  const phone = usePhone();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [draft, setDraft] = useState('');
  const [chatId, setChatId] = useState<number | null>(null);
  const [showChats, setShowChats] = useState(false);
  const [armed, setArmed] = useState<number | null>(null);
  const qc = useQueryClient();
  const { user } = useAccount();
  const consentKey = user ? `${CONSENT_KEY}:${user.username}` : CONSENT_KEY; // each account agrees for itself
  const [consent, setConsent] = useState(() => loadItem(consentKey) === 'yes');
  const scroll = useRef<ScrollViewInstance>(null);
  const status = useQuery({ queryKey: ['chat-status'], queryFn: api.chatStatus, staleTime: Infinity });
  const { q } = useLocalSearchParams<{ q?: string }>();
  const asked = useRef<string | null>(null);

  // A different player means a different conversation.
  const shown = useRef(0); // which conversation is on screen, so a late answer can't land in another one
  const startNew = () => {
    shown.current += 1;
    setTurns([]);
    setChatId(null);
    setShowChats(false);
    send.reset();
    open.reset();
  };
  useEffect(() => {
    startNew();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [username]);

  const chats = useQuery({ queryKey: ['conversations', username], queryFn: () => api.conversations(username!), enabled: !!username });
  const send = useMutation({
    mutationFn: ({ q }: { q: string; at: number }) => api.chat(username!, q, chatId),
    onSuccess: (reply, { at }) => {
      qc.invalidateQueries({ queryKey: ['conversations', username] });
      void qc.invalidateQueries({ queryKey: ['goals', username] }); // the coach can save one when asked
      if (at !== shown.current) return;
      setChatId(reply.conversation_id);
      setTurns((t) => [...t, { role: 'assistant', content: reply.answer, reply }]);
    },
  });
  const open = useMutation({
    mutationFn: ({ id }: { id: number; at: number }) => api.conversation(username!, id),
    onSuccess: (c, { at }) => {
      if (at !== shown.current) return; // another chat or player was opened meanwhile
      send.reset();
      setChatId(c.id);
      setTurns(c.messages.map(({ role, content, reply }) => ({ role, content, reply })));
      setShowChats(false);
    },
  });
  const remove = useMutation({
    mutationFn: (id: number) => api.deleteConversation(username!, id),
    onSuccess: (_, id) => {
      qc.invalidateQueries({ queryKey: ['conversations', username] });
      setArmed(null);
      if (id === chatId) startNew();
    },
  });

  const name = username?.replace(/^(chesscom|pgn):/, '') ?? '';
  const needsConsent = status.data?.llm_enabled && !consent;

  const ask = (text: string) => {
    const q = text.trim();
    if (!q || !username || send.isPending || open.isPending || needsConsent) return;
    const next: Turn[] = [...turns, { role: 'user', content: q }];
    setTurns(next);
    setDraft('');
    send.mutate({ q, at: shown.current });
  };

  // A question passed from another screen ("Ask the coach" buttons) is sent once.
  useEffect(() => {
    if (!q) {
      asked.current = null;
    } else if (username && q !== asked.current && status.data && !needsConsent && !send.isPending && !open.isPending) {
      asked.current = q;
      router.setParams({ q: undefined }); // so a reload or a new sign-in doesn't ask it again
      ask(q);
    }
  });

  const agree = () => {
    setConsent(true);
    saveItem(consentKey, 'yes');
  };

  if (!username) return <NeedsPlayer />;
  return (
    <KeyboardAvoidingView style={{ flex: 1, backgroundColor: colors.bg }} behavior={Platform.OS === 'ios' ? 'padding' : undefined} keyboardVerticalOffset={0}>
      {width < WIDE && (
        <View style={styles.pinned}>
          <TopBar range={false} />
        </View>
      )}
      <ScrollView
        ref={scroll}
        contentContainerStyle={[styles.content, width < WIDE && styles.contentNarrow]}
        keyboardShouldPersistTaps="handled"
        // Follow the conversation; before it starts, the page is read from the top.
        onContentSizeChange={() => turns.length > 0 && scroll.current?.scrollToEnd({ animated: true })}
      >
        <View style={styles.inner}>
          {width >= WIDE && <TopBar range={false} />}
          {turns.length > 0 && phone ? null : (
            <PageTitle title="Ask the" highlight="coach." subtitle={`Anything about ${name}'s games. Every number is checked against the statistics, with links to the games.`} />
          )}
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
            <Button title={`Saved chats${chats.data?.length ? ` (${chats.data.length})` : ''}`} icon="clock" kind="secondary" onPress={() => setShowChats(!showChats)} />
            {turns.length > 0 && <Button title="New chat" icon="plus" kind="secondary" onPress={startNew} disabled={send.isPending} />}
          </View>
          {turns.length === 0 && <Goals username={username} />}
          {showChats && (
            <Card title="Saved chats" icon="clock">
              {chats.data?.length === 0 && <Text style={font.small}>Your chats about {name} will appear here.</Text>}
              {(chats.error || open.error || remove.error) && <ErrorBox error={chats.error || open.error || remove.error} />}
              {(chats.data ?? []).map((c) => (
                <View key={c.id} style={styles.chatRow}>
                  <Pressable onPress={() => open.mutate({ id: c.id, at: ++shown.current })} disabled={send.isPending} style={{ flex: 1, minWidth: 0 }} accessibilityRole="button" accessibilityLabel={`Open chat: ${c.title}`}>
                    <Text style={[font.body, c.id === chatId && { fontWeight: '700' }]} numberOfLines={1}>
                      {c.title}
                    </Text>
                    <Text style={font.tiny}>{new Date(`${c.updated_at}Z`).toLocaleString()}</Text>
                  </Pressable>
                  <Pressable
                    onPress={() => (armed === c.id ? remove.mutate(c.id) : setArmed(c.id))}
                    accessibilityRole="button"
                    accessibilityLabel={armed === c.id ? `Tap again to delete chat: ${c.title}` : `Delete chat: ${c.title}`}
                    style={styles.delete}
                  >
                    {armed === c.id ? <Text style={[font.tiny, { color: colors.bad, fontWeight: '700' }]}>Delete?</Text> : <Icon name="trash-2" size={16} color={colors.muted} />}
                  </Pressable>
                </View>
              ))}
            </Card>
          )}
          {needsConsent && (
            <Card>
              <Text style={font.h2}>Before you chat</Text>
              <Text style={[font.small, { marginTop: space(1) }]}>
                Your questions, the goals you save, statistics about {name}'s games and positions from them are sent to {status.data?.provider} ({status.data?.model}) to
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
            <View style={{ gap: space(2.5) }}>
              <Text style={[font.h2, { paddingHorizontal: space(1) }]}>Try asking</Text>
              <View style={styles.suggestions}>
                {SUGGESTIONS.map((s) => (
                  <Pressable key={s} onPress={() => ask(s)} style={({ pressed }) => [styles.suggestion, phone && styles.suggestionPhone, pressed && { opacity: 0.7 }]} accessibilityRole="button">
                    <Text style={[font.body, { color: colors.ink, flexShrink: 1 }]}>{s}</Text>
                    <Icon name="arrow-up-right" size={16} color={colors.accent} />
                  </Pressable>
                ))}
              </View>
            </View>
          )}

          {turns.map((t, i) => (
            <Bubble key={i} turn={t} username={username} onAsk={ask} />
          ))}
          {send.isPending && (
            <View style={styles.turnRow}>
              {!phone && (
                <View style={styles.spark}>
                  <Icon name="star" size={16} color={colors.limeInk} />
                </View>
              )}
              <View style={[styles.bubble, styles.coach]}>
                <Text style={font.small}>Looking through the games…</Text>
              </View>
            </View>
          )}
          {send.error && <ErrorBox error={send.error} />}
        </View>
      </ScrollView>

      <View style={styles.composer}>
        <View style={[styles.inner, { flexDirection: 'row', alignItems: 'center', gap: space(2) }]}>
          <TextInput
            value={draft}
            onChangeText={setDraft}
            onSubmitEditing={() => ask(draft)}
            placeholder={needsConsent ? 'Agree above to start chatting' : phone ? 'Ask about your games…' : 'Ask about openings, strengths, time pressure…'}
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

/** Questions sent from a board or a game name the exact position for the coach; people don't need to read that. */
const readable = (q: string) => q.replace(/^In the position \S+ [wb] \S+ \S+( \d+ \d+)? I would/, 'Here I would').replace(/ \(game \d+, ply \d+\)/, '');

function Bubble({ turn, username, onAsk }: { turn: Turn; username: string; onAsk: (q: string) => void }) {
  const phone = usePhone();
  const user = turn.role === 'user';
  const r = turn.reply;
  const verified = r && r.unverified_numbers.length === 0;
  return (
    <View style={[styles.turnRow, user && { flexDirection: 'row-reverse' }]}>
      {!phone && (
        <View style={[styles.spark, user && { backgroundColor: colors.card, borderWidth: 1, borderColor: colors.line }]}>
          <Icon name={user ? 'user' : 'star'} size={16} color={user ? colors.muted : colors.limeInk} />
        </View>
      )}
      <View style={{ flex: 1, minWidth: 0, paddingLeft: phone && user ? space(10) : 0, alignItems: user ? 'flex-end' : 'flex-start', gap: space(2) }}>
        <View style={[styles.bubble, user ? styles.user : styles.coach]}>
          <Text style={[font.body, { lineHeight: 23 }]}>{user ? readable(turn.content) : turn.content}</Text>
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
        {r?.boards?.map((b, i) => <CoachBoard key={i} board={b} username={username} onAsk={onAsk} />)}
        {r?.practice && (
          <View style={{ alignItems: 'flex-start' }}>
            <Button title={`Practice: ${r.practice.title}`} icon="target" onPress={() => router.push({ pathname: '/drill', params: { dimension: 'concept', value: r.practice!.concept, title: r.practice!.title } })} />
          </View>
        )}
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
                  <Text style={[font.tiny, { color: colors.accent, fontWeight: '600', flexShrink: 1 }]} numberOfLines={1}>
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
  // Below the desktop width the player switcher and the way back stay in view during a long chat.
  pinned: { paddingHorizontal: space(4), paddingVertical: space(2) },
  contentNarrow: { paddingHorizontal: space(4), paddingTop: space(2) },
  inner: { width: '100%', maxWidth: 880, gap: space(4) },
  suggestions: { flexDirection: 'row', flexWrap: 'wrap', gap: space(2) },
  suggestion: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space(2),
    maxWidth: '100%',
    minHeight: 46,
    paddingHorizontal: space(3.5),
    paddingVertical: space(2),
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.line,
    backgroundColor: colors.card,
  },
  suggestionPhone: { width: '100%', justifyContent: 'space-between' },
  delete: { minWidth: 44, minHeight: 44, alignItems: 'center', justifyContent: 'center' },
  turnRow: { flexDirection: 'row', gap: space(3), alignItems: 'flex-start' },
  spark: { width: 34, height: 34, borderRadius: 17, backgroundColor: colors.lime, alignItems: 'center', justifyContent: 'center' },
  bubble: { padding: space(4), borderRadius: radius.lg, maxWidth: '100%' },
  user: { backgroundColor: colors.limeSoft, borderWidth: 1, borderColor: colors.limeLine },
  coach: { backgroundColor: colors.card, borderWidth: 1, borderColor: colors.line },
  verified: { flexDirection: 'row', alignItems: 'center', gap: space(1.5), alignSelf: 'flex-start', marginTop: space(3), backgroundColor: colors.goodSoft, borderRadius: radius.sm, paddingHorizontal: space(2.5), paddingVertical: space(1.5) },
  chatRow: { flexDirection: 'row', alignItems: 'center', gap: space(2), paddingVertical: space(2), borderBottomWidth: 1, borderBottomColor: colors.line },
  citations: { flexDirection: 'row', flexWrap: 'wrap', gap: space(2) },
  citation: { flexDirection: 'row', alignItems: 'center', gap: space(1.5), borderWidth: 1, borderColor: colors.line, backgroundColor: colors.card, borderRadius: radius.sm, paddingHorizontal: space(3), paddingVertical: space(2), minHeight: 40, maxWidth: '100%' },
  composer: { borderTopWidth: 1, borderTopColor: colors.line, backgroundColor: colors.card, paddingHorizontal: space(4), paddingVertical: space(2.5), alignItems: 'center' },
  input: {
    flex: 1,
    minWidth: 0,
    borderWidth: 1,
    borderColor: colors.line,
    borderRadius: radius.md,
    paddingHorizontal: space(3.5),
    minHeight: 46,
    fontFamily: sans, fontSize: 16,
    color: colors.ink,
    backgroundColor: colors.bg,
  },
});
