// What a player draws on a board: arrows, rings and highlighted squares, each in one of three meanings.
// Plain functions only, so scripts/check-marks.mjs can test them without an app.

export const TONES = ['idea', 'danger', 'key'] as const;
export type Tone = (typeof TONES)[number];
export const TONE_LABEL: Record<Tone, string> = { idea: 'Idea', danger: 'Danger', key: 'Key square' };

export interface Mark {
  kind: 'arrow' | 'ring' | 'square';
  from: string; // "c1"; the only square of a ring or a highlight
  to: string; // "c4"; the same as `from` unless it is an arrow
  tone: Tone;
}
/** Marks by position. */
export type MarkMap = Record<string, Mark[]>;

/** Marks belong to a position: the pieces and whose move it is, not the move counters. */
export const positionKey = (fen: string) => fen.split(' ').slice(0, 2).join(' ');

/** Drawing the same thing again removes it; in another color, it changes color. */
export function toggle(list: Mark[], m: Mark): Mark[] {
  const same = (x: Mark) => x.kind === m.kind && x.from === m.from && x.to === m.to;
  const old = list.find(same);
  if (!old) return [...list, m];
  return old.tone === m.tone ? list.filter((x) => !same(x)) : list.map((x) => (same(x) ? m : x));
}

/** The corner of a knight's jump, or null for any other move: the long leg comes first. */
export function knightCorner(from: string, to: string): string | null {
  const df = Math.abs(from.charCodeAt(0) - to.charCodeAt(0));
  const dr = Math.abs(Number(from[1]) - Number(to[1]));
  if (df === 1 && dr === 2) return from[0] + to[1];
  if (df === 2 && dr === 1) return to[0] + from[1];
  return null;
}

/** For screen readers: "arrow from c1 to c4 (idea), ring on f3 (danger)". */
export const describe = (list: Mark[]) =>
  list
    .map((m) => `${m.kind === 'arrow' ? `arrow from ${m.from} to ${m.to}` : `${m.kind === 'ring' ? 'ring' : 'highlight'} on ${m.from}`} (${TONE_LABEL[m.tone].toLowerCase()})`)
    .join(', ');

/* ---------------------------------------------------------------- saving */

const KIND = { arrow: 'a', ring: 'r', square: 's' } as const;
const CODE = /^([ars])([a-h][1-8])([a-h][1-8])([idk])$/;

const encode = (m: Mark) => KIND[m.kind] + m.from + m.to + m.tone[0];
function decode(code: string): Mark | null {
  const x = CODE.exec(code);
  if (!x) return null;
  const kind = x[1] === 'a' ? 'arrow' : x[1] === 'r' ? 'ring' : 'square';
  if ((kind === 'arrow') === (x[2] === x[3])) return null;
  return { kind, from: x[2], to: x[3], tone: TONES.find((t) => t[0] === x[4])! };
}

/** Null when there is nothing to keep. */
export function pack(map: MarkMap): string | null {
  const rows = Object.entries(map).filter(([, l]) => l.length);
  return rows.length ? JSON.stringify(Object.fromEntries(rows.map(([k, l]) => [k, l.map(encode).join(' ')]))) : null;
}

/** Whatever is in storage, damaged or not. */
export function unpack(text: string | null): MarkMap {
  if (!text) return {};
  try {
    const out: MarkMap = {};
    for (const [k, v] of Object.entries(JSON.parse(text) as Record<string, unknown>)) {
      const list = typeof v === 'string' ? v.split(' ').map(decode).filter((m): m is Mark => !!m) : [];
      if (list.length) out[k] = list;
    }
    return out;
  } catch {
    return {};
  }
}

/* ------------------------------------------------------------------- PGN */

// The notes Lichess, Chess.com and ChessBase read: %cal for arrows, %csl for squares.
const LETTER: Record<Tone, string> = { idea: 'Y', danger: 'R', key: 'G' };

export function pgnNote(list: Mark[] | undefined): string {
  if (!list?.length) return '';
  const arrows = list.filter((m) => m.kind === 'arrow').map((m) => LETTER[m.tone] + m.from + m.to);
  const squares = [...new Set(list.filter((m) => m.kind !== 'arrow').map((m) => LETTER[m.tone] + m.from))];
  return `{ ${[squares.length ? `[%csl ${squares.join(',')}]` : '', arrows.length ? `[%cal ${arrows.join(',')}]` : ''].filter(Boolean).join('')} }`;
}

/** A game with the marks as notes. `fens[0]` is the starting position and `fens[i]` the one after move i. */
export function pgnWithMarks(tags: [string, string][], sans: string[], fens: string[], map: MarkMap): string {
  const result = tags.find(([k]) => k === 'Result')?.[1] ?? '*';
  const words: string[] = [];
  const note = (i: number) => {
    const n = fens[i] ? pgnNote(map[positionKey(fens[i])]) : '';
    if (n) words.push(n);
    return !!n;
  };
  let broken = note(0);
  sans.forEach((san, i) => {
    if (i % 2 === 0) words.push(`${i / 2 + 1}.`);
    else if (broken) words.push(`${(i + 1) / 2}...`);
    words.push(san);
    broken = note(i + 1);
  });
  // Not every reader understands escaped quotes, so there are none.
  const clean = (v: string) => v.replace(/[\r\n\\]+/g, ' ').replace(/"/g, "'");
  return `${tags.map(([k, v]) => `[${k} "${clean(v)}"]`).join('\n')}\n\n${[...words, result].join(' ')}\n`;
}
