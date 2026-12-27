import { router } from 'expo-router';
import { View } from 'react-native';

import { InstallCard } from '@/components/InstallCard';
import { TakeAway } from '@/components/MoveData';
import { ListGroup, ListRow } from '@/components/phone';
import { BoardSwitch, SoundSwitch, ThemeSwitch, VibrationSwitch } from '@/components/ThemeSwitch';
import { Card, Screen } from '@/components/ui';
import { useAccount } from '@/lib/account';
import { CAN_VIBRATE } from '@/lib/haptics';
import { space } from '@/lib/theme';

/** Everything that isn't in the phone bar. (The desktop sidebar lists these pages itself.) */
export default function More() {
  const { user, session } = useAccount();
  return (
    <Screen wide={false} title="More">
      <ListGroup title="Your chess">
        <ListRow first icon="bar-chart-2" title="Profile" body="Where you are strong and weak, with the evidence" onPress={() => router.navigate('/profile')} />
        <ListRow icon="git-branch" title="Openings & tree" body="How each line scores, move by move" onPress={() => router.navigate('/openings')} />
      </ListGroup>
      <ListGroup title="After your games">
        <ListRow first icon="bell" title="Debriefs" body="Where each game turned, and a one-minute fix" onPress={() => router.navigate('/debrief')} />
        <ListRow icon="calendar" title="Twin Report" body="Your month in about 45 seconds" onPress={() => router.navigate('/report')} />
        <ListRow icon="users" title="Who you play like" body="Your style next to other players’" onPress={() => router.navigate('/compare')} />
      </ListGroup>
      <ListGroup title="Together">
        <ListRow first icon="share-2" title="Challenge a friend" body="A QR code or link: they play your twin, no account needed" onPress={() => router.navigate('/challenge')} />
        <ListRow icon="user-plus" title="Friends" body="Scores against each other’s twins" onPress={() => router.navigate('/friends')} />
        <ListRow icon="help-circle" title="Guess the human" body="Which clip was you, and which was your twin?" onPress={() => router.navigate('/guess')} />
        <ListRow icon="award" title="Twin arena" body="Twins against each other, one match or a tournament" onPress={() => router.navigate('/arena')} />
        <ListRow icon="clipboard" title="Coach’s workspace" body="Students, homework and notes" onPress={() => router.navigate('/students')} />
      </ListGroup>
      <ListGroup title="Prepare">
        <ListRow first icon="crosshair" title="Opponent prep" body="What they play, and where your lines meet theirs" onPress={() => router.navigate('/prep')} />
        <ListRow icon="folder" title="Tournament folders" body="Opponents, lines and notes for one event" onPress={() => router.navigate('/folders')} />
        <ListRow icon="cpu" title="Chess twin" body="A network trained on your moves, and your style in words" onPress={() => router.navigate('/twin')} />
        <ListRow icon="message-circle" title="Coach" body="Ask about your games and get answers with sources" onPress={() => router.navigate('/coach')} />
      </ListGroup>
      <Card title="Appearance">
        <View style={{ gap: space(5) }}>
          <ThemeSwitch />
          <BoardSwitch />
          <SoundSwitch />
          {CAN_VIBRATE && <VibrationSwitch />}
        </View>
      </Card>
      <InstallCard />
      {!user && <TakeAway />}
      <ListGroup title="Settings">
        {user && <ListRow first icon="settings" title="Account" body={`Signed in as ${user.username}`} onPress={() => router.push('/account')} />}
        {session.owner && <ListRow icon="bar-chart-2" title="People and numbers" body="How many use this server and come back" onPress={() => router.push('/stats')} />}
        <ListRow first={!user} icon="shield" title="Privacy" body="How your data is handled" onPress={() => router.push('/privacy')} />
      </ListGroup>
    </Screen>
  );
}
