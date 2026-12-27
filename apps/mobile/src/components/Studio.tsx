import { useState, useMemo } from 'react';
import { Chess, type Square } from 'chess.js';
import { useQuery } from '@tanstack/react-query';
import { Pressable, Text, View, useWindowDimensions } from 'react-native';
import { api, type CustomTwin, type SparOptions, type SparReport, type TwinVersion } from '@/lib/api';
import { colors, font, WIDE } from '@/lib/theme';
import { Board, GLYPH } from './Board';
import { PenBar, useMarks } from './BoardMarks';
import { PracticeReport } from './PracticeReport';
import { Dials, NEUTRAL } from './Dials';
import { Button, Segmented } from './ui';
import { VersionPicker } from './Versions';

const modes = [
  ['anti', 'Anti-Twin', 'Steers toward the positions you find hardest, and the replies you tend to get wrong.', 'n'],
  ['mirror', 'Mirror', 'Your trained moves, repertoire and familiar habits.', 'b'],
  [
    'past',
    'Past self',
    'You as you were: choose the months, play that version, and see what you do differently now.',
    'r',
  ],
  [
    'future',
    'Future self',
    'Your style with fewer mistakes, in the whole game or only in the part you choose.',
    'q',
  ],
  ['custom', 'Custom twin', 'Your twin with its habits turned up or down: more attacking, fewer trades, stronger or weaker.', 'p'],
];
const challenges = [
  ['Free play', ''],
  ['Closed center', 'e4 e6 d4 d5 e5 c5 c3 Nc6'],
  ['Queenless', 'd4 d6 c4 e5 dxe5 dxe5 Qxd8+ Kxd8'],
  ['King’s Indian', 'd4 Nf6 c4 g6 Nc3 Bg7 e4 d6 Nf3 O-O Be2 e5 O-O Nc6 d5 Ne7'],
  ['Opposite castles', 'e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 g6 Be3 Bg7 f3 O-O Qd2 Nc6 O-O-O Bd7'],
];
const guests = [
  ['GothamChess', 'IM Levy Rozman', 'gothamchess', 'Caro-Kann', 'e4 c6 d4 d5'],
  ['Hikaru', 'GM Hikaru Nakamura', 'hikaru', 'King’s Indian', 'd4 Nf6 c4 g6 Nc3 Bg7 e4 d6'],
  ['Eric Rosen', 'IM Eric Rosen', 'ericrosen', 'Stafford Gambit', 'e4 e5 Nf3 Nf6 Nxe5 Nc6 Nxc6 dxc6'],
];
const aims = [
  ['auto', 'My weak spots'],
  ['closed', 'Closed centers'],
  ['open', 'Open centers'],
  ['opposite_castling', 'Opposite castling'],
  ['sharp', 'Sharp positions'],
  ['calm', 'Calm positions'],
];
const levels = [
  { value: 'easy' as const, label: 'Easy' },
  { value: 'normal' as const, label: 'Normal' },
  { value: 'hard' as const, label: 'Hard' },
];
const parts = [
  { value: 'everything', label: 'Everything' },
  { value: 'openings', label: 'Opening' },
  { value: 'middlegames', label: 'Middlegame' },
  { value: 'endgames', label: 'Endgame' },
];
type Setup = { options?: SparOptions; label: string; variant: string; handle: string; line: string; black: boolean };
export function Studio({ username }: { username: string }) {
  const [setup, start] = useState<Setup>();
  const [choice, pick] = useState('anti');
  const [focus, setFocus] = useState('Free play');
  const [training, status] = useState('');
  const [side, flip] = useState('white');
  const [aim, setAim] = useState('auto');
  const [level, setLevel] = useState<'easy' | 'normal' | 'hard'>('normal');
  const [part, setPart] = useState('everything');
  const [custom, setCustom] = useState(NEUTRAL);
  const [version, setVersion] = useState<TwinVersion>();
  const twins = useQuery({ queryKey: ['twins'], queryFn: api.twins });
  const wide = useWindowDimensions().width >= WIDE;
  if (setup) return <Match username={username} setup={setup} leave={() => start(undefined)} />;
  const current = modes.find((m) => m[0] === choice)!;
  return (
    <View style={{ gap: 18 }}>
      <Text style={font.title}>Choose your opponent</Text>
      <View style={{ flexDirection: wide ? 'row' : 'column', gap: 12 }}>
        <View style={{ flex: 1, gap: 8 }}>
          {modes.map(([id, name, detail, piece]) => {
            const on = id === choice;
            return (
              <Pressable
                key={id}
                onPress={() => pick(id)}
                accessibilityRole="radio"
                accessibilityState={{ checked: on }}
                style={{
                  padding: 16,
                  flexDirection: 'row',
                  alignItems: 'center',
                  gap: 15,
                  borderRadius: 18,
                  backgroundColor: on ? colors.accent : colors.card,
                  borderWidth: 1,
                  borderColor: on ? colors.accent : colors.line,
                }}
              >
                <Text style={{ fontSize: 36, color: on ? colors.onAccent : colors.accent }}>{GLYPH[piece]}</Text>
                <View style={{ flex: 1, gap: 4 }}>
                  <Text style={[font.h2, { color: on ? colors.onAccent : colors.ink }]}>{name}</Text>
                  <Text style={[font.small, { color: on ? colors.onAccentSoft : colors.muted }]}>{detail}</Text>
                </View>
              </Pressable>
            );
          })}
          {choice === 'past' && <VersionPicker username={username} chosen={version} onChoose={setVersion} />}
          {choice === 'custom' && <Dials value={custom} onChange={setCustom} />}
          {choice === 'future' && (
            <>
              <Text style={font.h2}>Better at</Text>
              <Segmented value={part} onChange={setPart} options={parts} />
            </>
          )}
          {choice === 'anti' && (
            <>
              <Text style={font.h2}>What to practice</Text>
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 6 }}>
                {aims.map(([id, name]) => (
                  <Button key={id} title={name} kind={id === aim ? undefined : 'secondary'} onPress={() => setAim(id)} />
                ))}
              </View>
              <Text style={font.h2}>Strength</Text>
              <Segmented value={level} onChange={setLevel} options={levels} />
              <Text style={font.h2}>Starting position</Text>
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 6 }}>
                {challenges.map(([name]) => (
                  <Button
                    key={name}
                    title={name}
                    kind={name === focus ? undefined : 'secondary'}
                    onPress={() => setFocus(name)}
                  />
                ))}
              </View>
            </>
          )}
          <Segmented
            value={side}
            onChange={flip}
            options={[
              { value: 'white', label: 'Play White' },
              { value: 'black', label: 'Play Black' },
            ]}
          />
          <Button
            title={choice === 'past' ? (version ? `Play ${version.name}` : 'Play the older half of my games') : 'Play ' + current[1]}
            icon="play"
            onPress={() =>
              start({
                handle: username,
                variant: choice,
                label: choice === 'past' && version ? version.name : current[1],
                options: choice === 'anti' ? { focus: aim, level } : choice === 'future' ? { focus: part } : choice === 'custom' ? { custom } : choice === 'past' && version ? { version: version.id } : undefined,
                black: side === 'black',
                line: choice === 'anti' ? challenges.find((c) => c[0] === focus)![1] : '',
              })
            }
          />
        </View>
        <View style={{ flex: 1, gap: 12, padding: 18, borderRadius: 20, backgroundColor: colors.card }}>
          <Text style={{ ...font.tiny, letterSpacing: 2 }}>FEATURED PLAYERS</Text>
          <Text style={font.small}>
            Play an imported twin or try a themed opening against your own twin. Unofficial simulations.
          </Text>
          {!!training && <Text style={font.small}>{training}</Text>}
          {guests.map(([name, title, id, opening, line]) => {
            const handle = id === 'ericrosen' ? id : 'chesscom:' + id;
            const found = twins.data?.find((t) => t.handle.toLowerCase() === handle);
            return (
              <View key={id} style={{ borderTopWidth: 1, borderColor: colors.line, paddingTop: 12, gap: 6 }}>
                <Text style={font.h2}>{name}</Text>
                <Text style={font.small}>
                  {title} · {opening}
                </Text>
                {!found && (
                  <Button
                    kind="secondary"
                    title={'Import ' + name + ' · up to 500 games'}
                    onPress={async () => {
                      status('Requesting ' + name + ' games…');
                      try {
                        await api.startImport(handle, { max_games: 500 });
                        status('Import started. Train this player in My Twin when the import finishes.');
                      } catch (e) {
                        status(String(e));
                      }
                    }}
                  />
                )}
                {found && (
                  <Button
                    title={'Play ' + found.name + ' · ' + found.platform}
                    onPress={() =>
                      start({
                        label: name,
                        handle: found.handle,
                        variant: 'mirror',
                        black: side === 'black',
                        line: '',
                      })
                    }
                  />
                )}
                <Button
                  kind="secondary"
                  title={'Try ' + opening + ' vs my twin'}
                  onPress={() =>
                    start({
                      label: opening + ' · Mirror',
                      variant: 'mirror',
                      handle: username,
                      black: side === 'black',
                      line,
                    })
                  }
                />
              </View>
            );
          })}
        </View>
      </View>
    </View>
  );
}
function Match({ username, setup, leave }: { username: string; setup: Setup; leave: () => void }) {
  const { width } = useWindowDimensions();
  const [review, show] = useState<SparReport>();
  const [aimKeys, setAimKeys] = useState<string[]>([]);
  const offset = setup.line ? setup.line.split(' ').length : 0;
  const [history, update] = useState<string[]>([]);
  const [selected, select] = useState<Square>();
  const [busy, wait] = useState(false);
  const [error, fail] = useState('');
  const [info, describe] = useState('');
  const [promotion, promote] = useState<string>();
  const game = useMemo(() => {
    const g = new Chess();
    if (setup.line) for (const m of setup.line.split(' ')) g.move(m);
    for (const m of history) g.move(m);
    return g;
  }, [history, setup.line]);
  const marks = useMarks(game.fen());
  const ours = game.turn() === (setup.black ? 'b' : 'w');
  const done = game.isGameOver();
  async function reply(position: Chess, list: string[]) {
    wait(true);
    fail('');
    try {
      const r = await api.spar(setup.handle, setup.variant, position.fen(), setup.options);
      if (r.history)
        describe(
          r.history.games +
            ' earlier games · ' +
            r.history.start +
            ' – ' +
            r.history.end +
            ' · rating ' +
            r.history.rating,
        );
      if (r.aim_keys) setAimKeys(r.aim_keys);
      if (setup.variant === 'anti') describe(r.aim?.length ? 'Steering you toward ' + r.aim.join(' and ') : 'Looking for positions your usual replies handle badly');
      if (r.target && setup.variant === 'custom') describe(`Plays at about ${r.target}`);
      if (r.target && setup.variant === 'future') describe('Your style, with fewer mistakes' + (setup.options?.focus && setup.options.focus !== 'everything' ? ' in the ' + parts.find((x) => x.value === setup.options!.focus)!.label.toLowerCase() : ''));
      if (r.move) {
        const next = new Chess(position.fen());
        update([...list, next.move(r.move.uci).san]);
      } else if (!position.isGameOver()) fail('No move returned. Try again.');
    } catch (e) {
      fail(String(e));
    } finally {
      wait(false);
    }
  }
  function play(uci: string) {
    const next = new Chess();
    for (const san of game.history()) next.move(san);
    const m = next.move(uci);
    const list = [...history, m.san];
    select(undefined);
    promote(undefined);
    update(list);
    if (!next.isGameOver()) void reply(next, list);
  }
  function tap(s: string) {
    if (!ours || busy || done || promotion) return;
    const sq = s as Square;
    if (game.get(sq)?.color === game.turn()) {
      select(sq);
      return;
    }
    if (!selected) return;
    const m = game.moves({ square: selected, verbose: true }).find((x) => x.to === sq);
    if (!m) {
      select(undefined);
      return;
    }
    if (m.promotion) promote(selected + sq);
    else play(selected + sq);
  }
  if (review)
    return (
      <View style={{ alignItems: 'center', gap: 12 }}>
        <PracticeReport r={review} color={setup.black ? 'black' : 'white'} label={setup.label} />
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'center', gap: 8 }}>
          {review.costly[0] && (
            <Button
              title="Retry from your costliest move"
              onPress={() => {
                update(history.slice(0, review.costly[0].ply - 1 - offset));
                show(undefined);
              }}
            />
          )}
          <Button
            title="Rematch"
            kind="secondary"
            onPress={() => {
              update([]);
              show(undefined);
            }}
          />
          <Button title="Back to the board" kind="secondary" onPress={() => show(undefined)} />
          <Button title="Choose opponent" kind="secondary" onPress={leave} />
        </View>
      </View>
    );
  const last = game.history({ verbose: true }).at(-1);
  return (
    <View style={{ alignItems: 'center', gap: 12 }}>
      <Text style={font.title}>{setup.label}</Text>
      {!!info && <Text style={font.small}>{info}</Text>}
      <Text accessibilityLiveRegion="polite" style={font.body}>
        {done
          ? game.isCheckmate()
            ? ours
              ? 'Checkmate · Twin wins'
              : 'Checkmate · You win'
            : 'Draw'
          : busy
            ? 'Twin thinking…'
            : ours
              ? 'Your move'
              : 'Twin to move'}
      </Text>
      <Board
        size={Math.min(width - 48, 510)}
        fen={game.fen()}
        orientation={setup.black ? 'black' : 'white'}
        selected={selected}
        onSquarePress={tap}
        sound
        marks={marks}
        lastMove={last ? last.from + last.to : null}
        dots={selected ? game.moves({ square: selected, verbose: true }).map((m) => m.to) : []}
      />
      <PenBar marks={marks} width={Math.min(width - 48, 510)} />
      {!!promotion && (
        <View style={{ flexDirection: 'row' }}>
          {['q', 'r', 'b', 'n'].map((p) => (
            <Button key={p} title={GLYPH[p]} onPress={() => play(promotion + p)} />
          ))}
        </View>
      )}
      {!!error && <Text style={{ color: colors.bad }}>{error}</Text>}
      {!ours && !done && !busy && (
        <Button title={error ? 'Retry' : 'Start game'} onPress={() => reply(game, history)} />
      )}
      {history.length > (setup.black ? 1 : 0) && (
        <Button
          title={busy && ours ? 'Looking at your moves…' : done ? 'See how it went' : 'Review so far'}
          disabled={busy}
          onPress={async () => {
            wait(true);
            fail('');
            try {
              show(
                await api.sparReport(username, {
                  moves: game.history({ verbose: true }).map((m) => m.lan),
                  offset,
                  black: setup.black,
                  version: setup.options?.version,
                  aim: setup.variant === 'anti' ? aimKeys : [],
                }),
              );
            } catch (e) {
              fail(String(e));
            } finally {
              wait(false);
            }
          }}
        />
      )}
      <Text selectable style={font.mono}>
        {game.history().join(' ')}
      </Text>
      <View style={{ flexDirection: 'row', gap: 8 }}>
        <Button
          kind="secondary"
          title="Take back"
          disabled={busy || history.length <= (setup.black ? 1 : 0)}
          onPress={() => {
            update(history.slice(0, ours ? -2 : -1));
            select(undefined);
            promote(undefined);
          }}
        />
        <Button title="End practice" onPress={leave} />
      </View>
    </View>
  );
}
