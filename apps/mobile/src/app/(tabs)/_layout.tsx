import { Tabs } from 'expo-router';
import { useWindowDimensions } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { NavBar } from '@/components/NavBar';
import { colors, WIDE } from '@/lib/theme';

// Pages without their own nav item: they highlight their section (see NAV in NavBar). They stay
// ordinary routes (no `href: null`, which would also make them unreachable by URL); the custom
// NavBar only shows the main sections anyway.
const HIDDEN = ['tree', 'repertoire', 'drill', 'game'];

export default function TabLayout() {
  const { width } = useWindowDimensions();
  const wide = width >= WIDE;
  const insets = useSafeAreaInsets(); // pages have no header, so keep them clear of the notch
  return (
    <Tabs
      tabBar={(props) => <NavBar {...props} wide={wide} />}
      screenOptions={{
        headerShown: false,
        tabBarPosition: wide ? 'left' : 'bottom',
        sceneStyle: { backgroundColor: colors.bg, paddingTop: insets.top },
      }}
    >
      <Tabs.Screen name="index" options={{ title: 'Home' }} />
      <Tabs.Screen name="profile" options={{ title: 'Profile' }} />
      <Tabs.Screen name="openings" options={{ title: 'Lines & Tree' }} />
      <Tabs.Screen name="games" options={{ title: 'Games' }} />
      <Tabs.Screen name="study" options={{ title: 'Study' }} />
      <Tabs.Screen name="prep" options={{ title: 'Opponent prep' }} />
      <Tabs.Screen name="twin" options={{ title: 'Chess twin' }} />
      <Tabs.Screen name="coach" options={{ title: 'Coach' }} />
      {HIDDEN.map((name) => (
        <Tabs.Screen key={name} name={name} />
      ))}
    </Tabs>
  );
}
