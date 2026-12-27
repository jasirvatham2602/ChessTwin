import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { Stack } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { useState } from 'react';

import '@/lib/install';
import { AccountGate } from '@/lib/account';
import { colors } from '@/lib/theme';

export default function RootLayout() {
  const [client] = useState(
    () =>
      // Holds only who is signed in; each account gets its own cache (see lib/account).
      new QueryClient({
        defaultOptions: { queries: { staleTime: 30_000, retry: 1 } },
      }),
  );
  return (
    <QueryClientProvider client={client}>
      <AccountGate>
        <StatusBar style="auto" />
        <Stack
          screenOptions={{
            headerStyle: { backgroundColor: colors.bg },
            headerShadowVisible: false,
            headerTintColor: colors.ink,
            contentStyle: { backgroundColor: colors.bg },
          }}
        >
          <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
          <Stack.Screen name="account" options={{ title: 'Account' }} />
          <Stack.Screen name="stats" options={{ title: 'People' }} />
          <Stack.Screen name="privacy" options={{ title: 'Privacy' }} />
          <Stack.Screen name="t/[code]" options={{ headerShown: false }} />
          <Stack.Screen name="g/[code]" options={{ headerShown: false }} />
        </Stack>
      </AccountGate>
    </QueryClientProvider>
  );
}
