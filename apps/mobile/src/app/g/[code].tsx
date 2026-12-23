import { useQuery } from '@tanstack/react-query';
import { router, useLocalSearchParams } from 'expo-router';
import { ScrollView, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { GuessRounds } from '@/components/GuessRounds';
import { Logo, Wordmark } from '@/components/Logo';
import { Big } from '@/components/social-ui';
import { Card, ErrorBox, Loading } from '@/components/ui';
import { ApiError } from '@/lib/api';
import { guest } from '@/lib/api-social';
import { colors, space } from '@/lib/theme';

/** A shared Guess the human, for whoever opens the link. */
export default function GuestGuess() {
  const { code: raw } = useLocalSearchParams<{ code: string }>();
  const code = (raw ?? '').toUpperCase().replace(/[^A-Z0-9]/g, '');
  const { top, bottom } = useSafeAreaInsets();
  const q = useQuery({ queryKey: ['open-guess', code], queryFn: () => guest.guess(code), retry: false, staleTime: Infinity });
  const gone = q.error instanceof ApiError && q.error.status === 404;
  return (
    <ScrollView style={{ flex: 1, backgroundColor: colors.bg }} contentContainerStyle={{ width: '100%', maxWidth: 900, alignSelf: 'center', gap: space(4), paddingHorizontal: space(4), paddingTop: top + space(4), paddingBottom: bottom + space(8) }}>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: space(2) }}>
        <Logo size={26} />
        <Wordmark size={18} />
      </View>
      {q.isLoading && <Loading />}
      {gone && <Card title="This link has been turned off" icon="clock" />}
      {q.error && !gone && <ErrorBox error={q.error} onRetry={() => q.refetch()} />}
      {q.data && (
          <GuessRounds
            rounds={q.data.rounds}
            name={q.data.name}
            everyone={q.data.everyone}
            check={(r, p) => guest.check(code, r, p)}
            send={(p) => guest.answer(code, p)}
            onClose={() => router.replace('/')}
            after={() => <Big title="Make my own twin" icon="cpu" onPress={() => router.push('/')} />}
          />
      )}
    </ScrollView>
  );
}
