import { Platform } from 'react-native';

export const colors = {
  bg: '#F6F7F3',
  card: '#FFFFFF',
  ink: '#111511',
  muted: '#5E655E',
  // Dark enough for small text (4.5:1) on cards and on the page.
  faint: '#687068',
  line: '#E5E8E1',
  lineStrong: '#CDD3C8',
  // Brand: deep green with a lime highlight.
  accent: '#1F5A3A',
  accentSoft: '#E4EFE6',
  lime: '#D6F25E',
  limeSoft: '#F1FAD0',
  limeInk: '#1D2E0B',
  sidebar: '#0F2419',
  sidebarHover: '#183526',
  sidebarText: '#E6EEE8',
  sidebarMuted: '#8FA597',
  good: '#26713F',
  goodSoft: '#E2F3E6',
  bad: '#B43A26',
  badSoft: '#FBE7E2',
  warn: '#8A5A12',
  warnSoft: '#FBF1DC',
  info: '#2863A3',
  infoSoft: '#E5EFFA',
  neutral: '#6C746C',
  neutralSoft: '#EEF0EB',
  boardLight: '#EEF1DE',
  boardDark: '#7F9E6C',
  highlight: 'rgba(214, 242, 94, 0.65)',
  inaccuracy: '#C9A227',
  mistake: '#D9822B',
  blunder: '#C0412C',
};

export const space = (n: number) => n * 4;

export const radius = { sm: 8, md: 12, lg: 18, pill: 999 };

export const font = {
  display: { fontSize: 40, lineHeight: 46, fontWeight: '800' as const, color: colors.ink, letterSpacing: -1 },
  title: { fontSize: 24, lineHeight: 30, fontWeight: '800' as const, color: colors.ink, letterSpacing: -0.4 },
  h2: { fontSize: 18, lineHeight: 24, fontWeight: '700' as const, color: colors.ink, letterSpacing: -0.2 },
  body: { fontSize: 15, lineHeight: 22, color: colors.ink },
  small: { fontSize: 13.5, color: colors.muted, lineHeight: 19 },
  tiny: { fontSize: 12, lineHeight: 17, color: colors.muted },
  mono: { fontFamily: Platform.select({ ios: 'Menlo', android: 'monospace', default: 'ui-monospace, Menlo, monospace' }), fontSize: 13, color: colors.ink },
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
