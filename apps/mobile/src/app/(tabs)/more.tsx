import { router } from 'expo-router';

import { ListGroup, ListRow } from '@/components/phone';
import { Screen } from '@/components/ui';
import { useAccount } from '@/lib/account';

/** Everything that isn't in the phone bar. (The desktop sidebar lists these pages itself.) */
export default function More() {
  const { user } = useAccount();
  return (
    <Screen wide={false} title="More">
      <ListGroup title="Your chess">
        <ListRow first icon="bar-chart-2" title="Profile" body="Where you are strong and weak, with the evidence" onPress={() => router.navigate('/profile')} />
        <ListRow icon="git-branch" title="Openings & tree" body="How each line scores, move by move" onPress={() => router.navigate('/openings')} />
      </ListGroup>
      <ListGroup title="Prepare">
        <ListRow first icon="crosshair" title="Opponent prep" body="What they play, and where your lines meet theirs" onPress={() => router.navigate('/prep')} />
        <ListRow icon="cpu" title="Chess twin" body="A network trained on your moves, and your style in words" onPress={() => router.navigate('/twin')} />
        <ListRow icon="message-circle" title="Coach" body="Ask about your games and get answers with sources" onPress={() => router.navigate('/coach')} />
      </ListGroup>
      <ListGroup title="Settings">
        {user && <ListRow first icon="settings" title="Account" body={`Signed in as ${user.username}`} onPress={() => router.push('/account')} />}
        <ListRow first={!user} icon="shield" title="Privacy" body="How your data is handled" onPress={() => router.push('/privacy')} />
      </ListGroup>
    </Screen>
  );
}
