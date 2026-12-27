import { Stack } from 'expo-router';
import { Text } from 'react-native';

import { Card, Screen } from '@/components/ui';
import { font, space } from '@/lib/theme';

// Keep in sync with docs/PRIVACY.md (the version linked from the app store listings).
const SECTIONS: [string, string][] = [
  [
    'What the app stores',
    'Public game records you ask it to import from Lichess or Chess.com, or PGN you paste: moves, clocks, ratings, results and opening names. ' +
      'From those it stores engine evaluations, the statistics shown in the app, your drill results, after-game debriefs, the openings you choose for your repertoire, tournament folders, homework and notes, your chess twins, the games you play against them (moves, clocks, results, analysis) and your coach chats. ' +
      'A game in progress, one not saved yet, and what you draw on your games are kept on your device. Where nobody signs in, the browser also keeps a copy of the app and of opening pages you have opened, so that they work offline. In the endgame trainer, positions with 5 to 7 pieces are sent to Lichess’s public tablebase to look up their result, without your name. ' +
      'If you turn debriefs on, the server asks that site for your finished games every few minutes until you turn them off.',
  ],
  [
    'Accounts',
    'On servers with accounts, your username, a scrambled (hashed) password and recovery code, and when you signed up are stored. If you use Google, ' +
      "Google's id for your account is stored, and your first name is used once to suggest a username. Your email address is stored only if you ask for debriefs by email. " +
      'One cookie keeps you signed in. Each account sees only its own players, drills, twins and chats, and what others share with it; whoever runs the server can see what it stores.',
  ],
  [
    'Usage',
    "On servers with accounts, we store the dates on which your account was used, for up to 12 months, and daily totals such as sign-ups and visits to the front page. We use them to see how many people use ChessTwin, what they use and whether they come back. The person who runs the server has a private page that shows, for each account, its username, the chess players it imported, the days it was used and what it was used for each day, such as three games against a twin or two questions to the coach. That page doesn't show what you write to the coach. We don't store the pages you view or the time of day, or share this with an analytics company. Deleting your account deletes its dates.",
  ],
  [
    'Whose data',
    "Games on Lichess and Chess.com are public. You can analyze any player's public games, the same way those sites' own tools allow. " +
      'Analysis describes play in games; it is not a judgment of a person.',
  ],
  ['Sharing', 'Nothing is shared until you turn it on. A shared twin link shows the name you choose, your ChessPrint, an approximate rating and your twin’s moves; a shared Guess the human shows that name and ten short clips. Neither shows your username, your list of games or your mistakes. Before sharing on a server with accounts, you put a code in your public Lichess or Chess.com profile, and the server reads that profile to find it. Someone who plays your twin leaves the name they type, the moves and the result, which you can see and remove; guesses are counted without saying who made them. Network addresses are held in memory for up to a day to limit how much one visitor can use. Turning a link off closes it at once.'],
  ['Friends', 'Friends see your username, your shared twin, the games between you, a reaction you send, and how alike your styles are. People can find you by username only if you allow it. Nobody is told when you ignore or block them.'],
  ['Alerts and email', 'If you turn alerts on, the server keeps the address and keys your browser gives it and your time zone, and sends encrypted messages through your browser maker’s push service (Apple, Google, Microsoft or Mozilla). If you ask for debriefs by email, your address is kept for that alone, used only after you confirm it, and removed when you use the link in any email or the Debriefs page.'],
  [
    'The coach chat',
    'If the server has an AI provider configured, your questions, the goals you saved, statistics about the analyzed games and positions from them are sent to that provider (OpenAI) to write answers, ' +
      'and only after you agree in the app. Nothing else is sent. The provider\'s own privacy terms apply to that data. ' +
      'Your chats are saved so you can return to them; delete any of them on the Coach page.',
  ],
  ['What is not collected', 'No location, contacts, advertising identifiers or advertising trackers, and no outside analytics.'],
  [
    'Deleting data',
    "In the player menu (top left of every page), “Delete this player's data” removes every game, move, finding and twin game stored for that player from the server immediately. " +
      'Deleting your account (Account page) removes everything in it. After either, the server\'s backups are replaced with ones made after the deletion, within ten minutes. ' +
      'A chat or a game against a twin deleted on its own can stay in backups until they are replaced, normally within a week of use.',
  ],
  ['Contact', 'Questions about this policy: ask whoever runs the server you use.'],
];

export default function Privacy() {
  return (
    <Screen topBar={false} back>
      <Stack.Screen options={{ title: 'Privacy' }} />
      <Card>
        <Text style={font.title}>Privacy policy</Text>
        <Text style={[font.small, { marginTop: space(1) }]}>ChessTwin · last updated 27 December 2026</Text>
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
