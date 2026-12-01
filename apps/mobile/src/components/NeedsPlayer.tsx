import { router } from 'expo-router';
import { View } from 'react-native';

import { Button, Empty, Screen } from './ui';

export function NeedsPlayer() {
  return (
    <Screen>
      <View style={{ paddingTop: 24 }}>
        <Empty icon="user-plus" title="Choose a player first" body="Enter a Lichess or Chess.com username on Home, or try the demo data." />
        <View style={{ alignSelf: 'center' }}>
          <Button title="Go to Home" icon="home" onPress={() => router.navigate('/')} />
        </View>
      </View>
    </Screen>
  );
}
