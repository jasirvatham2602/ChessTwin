import { Tabs } from 'expo-router';
import { useWindowDimensions } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Commands } from '@/components/Commands';
import { DebriefWatcher } from '@/components/DebriefCard';
import { NavBar } from '@/components/NavBar';
import { colors, WIDE } from '@/lib/theme';

// Pages without their own item in the phone bar or the sidebar: they highlight their section (see NavBar).
// They stay ordinary routes (no `href: null`, which would also make them unreachable by URL); the custom
// NavBar decides what to show.
const HIDDEN = ['tree', 'repertoire', 'drill', 'practice', 'endgames', 'predict', 'mistakes', 'game', 'live', 'replay', 'debrief', 'opening', 'arena', 'compare', 'folders', 'students', 'challenge', 'friends', 'guess', 'report'];

export default function TabLayout() {
  const { width } = useWindowDimensions();
  const wide = width >= WIDE;
  const insets = useSafeAreaInsets(); // pages have no header, so keep them clear of the notch
  return (
    <>
    <DebriefWatcher />
    <Commands />
    <Tabs
      // Back means the page you came from, not always Home.
      backBehavior="history"
      tabBar={(props) => <NavBar {...props} wide={wide} />}
      screenOptions={{
        headerShown: false,
        tabBarPosition: wide ? 'left' : 'bottom',
        sceneStyle: { backgroundColor: colors.bg, paddingTop: insets.top },
      }}
    >
      <Tabs.Screen name="index" options={{ title: 'Home' }} />
      <Tabs.Screen name="games" options={{ title: 'Games' }} />
      <Tabs.Screen name="play" options={{ title: 'Play' }} />
      <Tabs.Screen name="study" options={{ title: 'Train' }} />
      <Tabs.Screen name="more" options={{ title: 'More' }} />
      <Tabs.Screen name="profile" options={{ title: 'Profile' }} />
      <Tabs.Screen name="openings" options={{ title: 'Openings & tree' }} />
      <Tabs.Screen name="prep" options={{ title: 'Opponent prep' }} />
      <Tabs.Screen name="twin" options={{ title: 'Chess twin' }} />
      <Tabs.Screen name="coach" options={{ title: 'Coach' }} />
      {HIDDEN.map((name) => (
        <Tabs.Screen key={name} name={name} />
      ))}
    </Tabs>
    </>
  );
}
