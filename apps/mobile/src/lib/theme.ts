import { Appearance, Platform } from 'react-native';

import { loadItem, saveItem } from './storage';

// The 2.0 palette. Gold is kept for identity (the ChessPrint); lime is the sage used for selected items.
const light = {
  bg: '#FAF8F2',
  card: '#FFFEFA',
  raised: '#FFFEFA',
  ink: '#202420',
  muted: '#5F665F',
  // Dark enough for small text (4.5:1) on cards and on the page.
  faint: '#687068',
  line: '#E6E0D2',
  lineStrong: '#CDD3C8',
  // Brand: forest green; `onAccent` is text on it, `onAccentSoft` its quieter second line.
  accent: '#0B3825',
  onAccent: '#FAF8F2',
  onAccentSoft: '#DCE6CF',
  accentSoft: '#E4EFE6',
  lime: '#DCE6CF',
  limeSoft: '#EEF3E7',
  limeInk: '#16301F',
  limeLine: '#C4D3B4',
  sidebar: '#06291B',
  sidebarHover: '#0F3A28',
  sidebarText: '#E6EEE8',
  sidebarMuted: '#93AA9D',
  // Text and lines that stand out on the dark panels (sidebar color), in both themes.
  glow: '#DCE6CF',
  gold: '#D8B774',
  goldInk: '#7A5A1C',
  good: '#226B49',
  goodSoft: '#E2F0E5',
  bad: '#A84430',
  badSoft: '#F8E7E1',
  warn: '#85560F',
  warnSoft: '#FAEFD9',
  info: '#2863A3',
  infoSoft: '#E5EFFA',
  neutral: '#6C746C',
  neutralSoft: '#EFEEE7',
  inaccuracy: '#C9A227',
  mistake: '#D99035',
  blunder: '#B7503D',
};

const dark: typeof light = {
  bg: '#101713',
  card: '#18221C',
  raised: '#223129',
  ink: '#F5F2E9',
  muted: '#A7B5AB',
  faint: '#93A298',
  line: '#2A382F',
  lineStrong: '#3B4C41',
  accent: '#8AC79D',
  onAccent: '#0E1B14',
  onAccentSoft: '#21402D',
  accentSoft: '#21352A',
  lime: '#2C4635',
  limeSoft: '#1F3026',
  limeInk: '#DDEEDF',
  limeLine: '#3F5F4A',
  sidebar: '#0A1F16',
  sidebarHover: '#153125',
  sidebarText: '#E6EEE8',
  sidebarMuted: '#93AA9D',
  glow: '#CFE3D0',
  gold: '#E5C78E',
  goldInk: '#E5C78E',
  good: '#86CB9B',
  goodSoft: '#1D3627',
  bad: '#EE9A85',
  badSoft: '#3D2620',
  warn: '#E8B765',
  warnSoft: '#392D19',
  info: '#93BDEB',
  infoSoft: '#1D2E40',
  neutral: '#9BA89F',
  neutralSoft: '#26332B',
  inaccuracy: '#D9B544',
  mistake: '#E5A04C',
  blunder: '#E0745D',
};

// The same in both themes: the board keeps its own colors, as a real one would.
const fixed = {
  boardLight: '#F1EBDC',
  boardDark: '#8FA58F',
  highlight: 'rgba(214, 242, 94, 0.65)',
  piece: '#202420',
  boardAccent: '#0B3825',
  boardGood: '#1F7A3D',
  // What the player draws (components/BoardMarks.tsx). Dark enough to show on every board below.
  markIdea: '#C9962E',
  markDanger: '#C9543F',
  markKey: '#226B49',
  markLine: '#06291B',
};

/** Board colors to choose from: light square, dark square. */
export const BOARDS = {
  ivory: ['Ivory', '#F1EBDC', '#8FA58F'],
  forest: ['Forest', '#EEF1DE', '#7F9E6C'],
  walnut: ['Walnut', '#F0DDBF', '#B08362'],
  slate: ['Slate', '#E6EAEE', '#8296A8'],
  plum: ['Plum', '#EFE8F1', '#9A83A8'],
  contrast: ['High contrast', '#FFFFFF', '#5E8C61'],
} as const;
export type BoardChoice = keyof typeof BOARDS;
const BOARD_KEY = 'repertoire-coach:board';

export function boardChoice(): BoardChoice {
  const v = loadItem(BOARD_KEY);
  return v && v in BOARDS ? (v as BoardChoice) : 'ivory';
}

function board(): Pick<typeof fixed, 'boardLight' | 'boardDark'> {
  const [, boardLight, boardDark] = BOARDS[boardChoice()];
  if (Platform.OS !== 'web' || typeof document === 'undefined') return { boardLight, boardDark };
  applyBoard();
  return { boardLight: 'var(--b-light)', boardDark: 'var(--b-dark)' };
}

function applyBoard() {
  const [, l, d] = BOARDS[boardChoice()];
  document.documentElement.style.setProperty('--b-light', l);
  document.documentElement.style.setProperty('--b-dark', d);
}

export function setBoard(choice: BoardChoice) {
  saveItem(BOARD_KEY, choice === 'ivory' ? null : choice);
  if (Platform.OS === 'web') applyBoard();
}

export type ThemeChoice = 'system' | 'light' | 'dark';
const KEY = 'repertoire-coach:theme';

export function themeChoice(): ThemeChoice {
  const v = loadItem(KEY);
  return v === 'light' || v === 'dark' ? v : 'system';
}

export function isDark(choice: ThemeChoice = themeChoice()): boolean {
  return choice === 'dark' || (choice === 'system' && Appearance.getColorScheme() === 'dark');
}

/**
 * Styles are created once, when a page's code loads. On the web each color is a CSS variable, so switching the theme
 * repaints everything at once; on phones the theme is picked when the app starts.
 */
export const THEME_NEEDS_RESTART = Platform.OS !== 'web';
const names = Object.keys(light) as (keyof typeof light)[];

function palette(): typeof light {
  if (Platform.OS !== 'web' || typeof document === 'undefined') return isDark() ? dark : light;
  const css = (p: typeof light) => names.map((n) => `--c-${n}:${p[n]}`).join(';');
  const el = document.createElement('style');
  el.textContent = `:root{color-scheme:light;${css(light)}}:root[data-theme=dark]{color-scheme:dark;${css(dark)}}`;
  document.head.appendChild(el);
  applyTheme();
  window.matchMedia?.('(prefers-color-scheme: dark)').addEventListener('change', applyTheme);
  return Object.fromEntries(names.map((n) => [n, `var(--c-${n})`])) as typeof light;
}

function applyTheme() {
  document.documentElement.dataset.theme = isDark() ? 'dark' : 'light';
}

export function setTheme(choice: ThemeChoice) {
  saveItem(KEY, choice === 'system' ? null : choice);
  if (Platform.OS === 'web') applyTheme();
}

export const colors = { ...palette(), ...fixed, ...board() };

/** Inter for reading, Instrument Serif for titles, JetBrains Mono for moves. Files: public/fonts. */
const fallback = Platform.OS === 'web';
export const sans = fallback ? 'Inter, system-ui, sans-serif' : 'Inter';
export const serif = fallback ? '"Instrument Serif", Georgia, serif' : 'Instrument Serif';
export const mono = fallback ? '"JetBrains Mono", ui-monospace, Menlo, monospace' : 'JetBrains Mono';

export const space = (n: number) => n * 4;

export const radius = { sm: 8, md: 12, lg: 18, pill: 999 };

export const font = {
  display: { fontFamily: serif, fontSize: 44, lineHeight: 50, fontWeight: '400' as const, color: colors.ink, letterSpacing: -0.5 },
  title: { fontFamily: serif, fontSize: 30, lineHeight: 35, fontWeight: '400' as const, color: colors.ink, letterSpacing: -0.2 },
  h2: { fontFamily: sans, fontSize: 18, lineHeight: 24, fontWeight: '600' as const, color: colors.ink, letterSpacing: -0.2 },
  body: { fontFamily: sans, fontSize: 15, lineHeight: 23, color: colors.ink },
  small: { fontFamily: sans, fontSize: 13.5, color: colors.muted, lineHeight: 19.5 },
  tiny: { fontFamily: sans, fontSize: 12, lineHeight: 17, color: colors.muted },
  mono: { fontFamily: mono, fontSize: 13.5, lineHeight: 20, color: colors.ink },
};

export const shadow = Platform.select({
  web: { boxShadow: '0 1px 2px rgba(16, 24, 16, 0.04), 0 4px 16px rgba(16, 24, 16, 0.04)' } as object,
  default: { shadowColor: '#000', shadowOpacity: 0.05, shadowRadius: 10, shadowOffset: { width: 0, height: 2 }, elevation: 1 },
});

// Win-probability loss thresholds (percentage points), matching Lichess's move labels.
export const LOSS = { inaccuracy: 5, mistake: 10, blunder: 15 };

export function moveLabel(loss: number | null): 'blunder' | 'mistake' | 'inaccuracy' | null {
  if (loss == null) return null;
  if (loss >= LOSS.blunder) return 'blunder';
  if (loss >= LOSS.mistake) return 'mistake';
  if (loss >= LOSS.inaccuracy) return 'inaccuracy';
  return null;
}

/** Above this width the app shows a sidebar instead of bottom tabs. */
export const WIDE = 900;

/** Below this width pages use their phone layout (one column, compact rows). */
export const PHONE = 600;
