import { Stack } from 'expo-router';
import { Text } from 'react-native';

import { Card, Screen } from '@/components/ui';
import { font, space } from '@/lib/theme';

// Keep in sync with docs/PRIVACY.md (the version linked from the app store listings).
const SECTIONS: [string, string][] = [
  [
    'What the app stores',
    'Public game records you ask it to import from Lichess or Chess.com, or PGN you paste: moves, clocks, ratings, results and opening names. ' +
      'From those it stores engine evaluations and the statistics shown in the app. There are no accounts and no passwords.',
  ],
  [
    'Whose data',
    "Games on Lichess and Chess.com are public. You can analyze any player's public games, the same way those sites' own tools allow. " +
      'Analysis describes play in games; it is not a judgment of a person.',
  ],
  [
    'The coach chat',
    'If the server has an AI provider configured, your questions and statistics about the analyzed games are sent to that provider (OpenAI) to write answers, ' +
      'and only after you agree in the app. Nothing else is sent. The provider\'s own privacy terms apply to that data.',
  ],
  ['What is not collected', 'No location, contacts, advertising identifiers, analytics or tracking.'],
  [
    'Deleting data',
    "In the player menu (top left of every page), “Delete this player's data” removes every game, move and finding stored for that player from the server immediately. " +
      'If the server keeps backups, they are replaced with ones made after the deletion.',
  ],
  ['Contact', 'Questions about this policy: see the contact address in the app store listing.'],
];

export default function Privacy() {
  return (
    <Screen>
      <Stack.Screen options={{ title: 'Privacy' }} />
      <Card>
        <Text style={font.title}>Privacy policy</Text>
        <Text style={[font.small, { marginTop: space(1) }]}>Repertoire Coach · last updated 29 November 2026</Text>
      </Card>
      {SECTIONS.map(([title, body]) => (
        <Card key={title}>
          <Text style={font.h2}>{title}</Text>
          <Text style={[font.body, { marginTop: space(1.5), lineHeight: 22 }]}>{body}</Text>
        </Card>
      ))}
    </Screen>
  );
}
