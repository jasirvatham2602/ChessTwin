import { offlineLessons } from './offline';
import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from '@tanstack/react-query';
import { usePathname } from 'expo-router';
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { ActivityIndicator, View } from 'react-native';

import { SignIn } from '@/components/SignIn';
import { Button, ErrorBox } from '@/components/ui';
import { api, onUnauthorized, type AccountUser, type Session } from './api';
import { PlayerProvider } from './player';
import { turnOffPush } from './push';
import { colors, space } from './theme';
import { useActiveToday } from './usage';

interface AccountState {
  /** The signed-in account, or null on a server without accounts. */
  user: AccountUser | null;
  session: Session;
  /** Ask the server again who is signed in. Throws if it can't be reached. */
  refresh: () => Promise<void>;
  signOut: () => Promise<void>;
  /** The server has ended this session (signed out everywhere, account deleted). */
  signedOut: () => void;
}

const Ctx = createContext<AccountState | null>(null);

const newClient = () => new QueryClient({ defaultOptions: { queries: { staleTime: 30_000, retry: 1 } } });

/**
 * Shows the sign-in screen on servers with accounts until someone is signed in. Everything inside gets a
 * query cache of its own per account, so nothing loaded for one account can show up in another, even if the
 * account changes in a different tab.
 */
export function AccountGate({ children }: { children: ReactNode }) {
  const qc = useQueryClient(); // outside the account: only holds the session
  const path = usePathname();
  // Keeps the sign-in screen up after signing up, until the recovery code has been saved.
  const [holding, setHolding] = useState(false);
  const session = useQuery({ queryKey: ['session'], queryFn: api.session, staleTime: 60_000, retry: 1 });
  const user = session.data?.user ?? null;
  const name = user?.username ?? null;
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const client = useMemo(newClient, [name]);

  useActiveToday(name);
  const accounts = session.data?.accounts;
  useEffect(() => {
    if (accounts !== undefined) void offlineLessons(!accounts);
  }, [accounts]);
  useEffect(() => onUnauthorized(() => void qc.invalidateQueries({ queryKey: ['session'] })), [qc]);

  const value = useMemo(() => {
    const refresh = () => qc.refetchQueries({ queryKey: ['session'] }, { throwOnError: true });
    const signedOut = () => {
      // At once, even if the server can't be reached for the next check.
      qc.setQueryData<Session>(['session'], (s) => (s ? { ...s, user: null } : s));
      void qc.invalidateQueries({ queryKey: ['session'] });
    };
    return {
      user,
      session: session.data!,
      refresh,
      signedOut,
      signOut: async () => {
        await turnOffPush().catch(() => {});
        await api.signOut(); // if this fails we are still signed in, and the page says so
        signedOut();
      },
    };
  }, [session.data, user, qc]);

  if (session.isPending) {
    return (
      <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.bg }}>
        <ActivityIndicator color={colors.accent} />
      </View>
    );
  }
  if (!session.data) {
    return (
      <View style={{ flex: 1, padding: space(6), justifyContent: 'center', gap: space(4), backgroundColor: colors.bg }}>
        <ErrorBox error={session.error} />
        <Button title="Try again" onPress={() => session.refetch()} />
      </View>
    );
  }
  // Anyone may read the privacy policy, play a shared twin or a shared Guess the human.
  if (holding || (session.data.accounts && !user && path !== '/privacy' && !/^\/[tg]\/./.test(path))) {
    return (
      <SignIn
        session={session.data}
        onHold={() => setHolding(true)}
        onDone={async () => {
          await value.refresh();
          setHolding(false);
        }}
      />
    );
  }
  return (
    <Ctx.Provider value={value}>
      <QueryClientProvider client={client}>
        {/* The chosen player and filters belong to the account too. */}
        <PlayerProvider key={name ?? ''} account={name}>
          {children}
        </PlayerProvider>
      </QueryClientProvider>
    </Ctx.Provider>
  );
}

export function useAccount(): AccountState {
  const v = useContext(Ctx);
  if (!v) throw new Error('useAccount must be used inside AccountGate');
  return v;
}
