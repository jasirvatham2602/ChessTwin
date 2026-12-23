import Feather from '@expo/vector-icons/Feather';
import { router, usePathname } from 'expo-router';
import type { ComponentProps, ReactNode } from 'react';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, useWindowDimensions, View, type ViewStyle } from 'react-native';

import type { Confidence, EvidenceLevel, ResultStats } from '@/lib/api';
import { explainResult, hovered } from '@/lib/format';
import { goBack, isNested } from '@/lib/nav';
import { colors, font, PHONE, radius, shadow, space, WIDE, sans } from '@/lib/theme';

import { TopBar } from './TopBar';

import { Hold } from './Hold';

export type IconName = ComponentProps<typeof Feather>['name'];

export function Icon({ name, size = 18, color = colors.ink }: { name: IconName; size?: number; color?: string }) {
  return <Feather name={name} size={size} color={color} />;
}

/** True when the page should use its phone layout. */
export function usePhone(): boolean {
  return useWindowDimensions().width < PHONE;
}

/** The big title of a page. `highlight` is the part shown on a lime marker. */
export function PageTitle({ title, highlight, subtitle }: { title: string; highlight?: string; subtitle?: string }) {
  const phone = usePhone();
  const { width } = useWindowDimensions();
  return (
    <View style={{ gap: space(phone ? 1.5 : 1) }}>
      <Text style={[font.display, width < WIDE && styles.titleNarrow, phone && styles.titlePhone]} accessibilityRole="header">
        {title}
        {highlight ? ' ' : ''}
        {highlight && <Text style={styles.highlight}>{highlight}</Text>}
      </Text>
      {subtitle && <Text style={[font.body, { color: colors.muted }]}>{subtitle}</Text>}
    </View>
  );
}

/**
 * A page: the top bar (player switcher and time range), an optional big title, then the content.
 * `highlight` is the part of the title shown on a lime marker, as in "Your decisions, *in context.*"
 */
export function Screen({
  children,
  scroll = true,
  wide = true,
  title,
  highlight,
  subtitle,
  back,
  range = false,
  topBar = true,
  sections = true,
}: {
  children: ReactNode;
  scroll?: boolean;
  wide?: boolean;
  title?: string;
  highlight?: string;
  subtitle?: string;
  back?: boolean;
  range?: boolean;
  topBar?: boolean;
  /** The links to the other pages of the section. */
  sections?: boolean;
}) {
  const { width } = useWindowDimensions();
  const narrow = width < WIDE;
  const path = usePathname();
  // Below the desktop width the top bar already has a back arrow on these pages.
  const backRow = back && !(topBar && narrow && isNested(path));
  const inner = (
    <View style={[styles.inner, { maxWidth: wide ? 1240 : 820 }]}>
      {topBar && <TopBar range={range} />}
      {sections && <SectionLinks path={path} narrow={narrow} />}
      {(title || backRow) && (
        <View style={{ gap: space(1), marginTop: space(1) }}>
          {backRow && (
            <Pressable onPress={() => goBack(path)} accessibilityRole="link" style={styles.back}>
              <Icon name="arrow-left" size={16} color={colors.muted} />
              <Text style={font.small}>Back</Text>
            </Pressable>
          )}
          {title && <PageTitle title={title} highlight={highlight} subtitle={subtitle} />}
        </View>
      )}
      {children}
    </View>
  );
  return scroll ? (
    <ScrollView style={styles.screen} contentContainerStyle={[styles.content, narrow && styles.contentNarrow]} keyboardShouldPersistTaps="handled">
      {inner}
    </ScrollView>
  ) : (
    <View style={[styles.screen, styles.content, narrow && styles.contentNarrow]}>{inner}</View>
  );
}

const SECTIONS: { to: string; label: string; also?: string }[][] = [
  [{ to: '/more', label: 'Settings & shortcuts' }],
  [{ to: '/twin', label: 'My Twin' }, { to: '/profile', label: 'Strengths' }, { to: '/compare', label: 'Who you play like' }, { to: '/report', label: 'Twin Report' }],
  [{ to: '/play', label: 'Play' }, { to: '/challenge', label: 'Challenge a friend' }, { to: '/friends', label: 'Friends' }, { to: '/guess', label: 'Guess the human' }, { to: '/arena', label: 'Arena' }],
  [{ to: '/games', label: 'Games' }, { to: '/debrief', label: 'Debriefs' }, { to: '/openings', label: 'Openings', also: '/tree' }, { to: '/prep', label: 'Opponents' }, { to: '/folders', label: 'Tournaments' }],
];

/** Links between the pages of a section, at the top of each of them. */
export function SectionLinks({ path, narrow }: { path: string; narrow: boolean }) {
  const links = path === '/' ? (narrow ? SECTIONS[0] : undefined) : SECTIONS.slice(1).find((s) => s.some((l) => l.to === path || l.also === path));
  if (!links) return null;
  return (
    <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 6 }}>
      {links.map((l) => (
        <Pressable
          accessibilityRole="link"
          key={l.to}
          onPress={() => router.navigate(l.to as import('expo-router').Href)}
          style={{ paddingHorizontal: 12, paddingVertical: 11, borderRadius: 18, backgroundColor: path === l.to || path === l.also ? colors.lime : colors.card }}
        >
          <Text style={[font.small, { color: colors.accent, fontWeight: '600' }]}>{l.label}</Text>
        </Pressable>
      ))}
    </View>
  );
}

export function Card({
  children,
  style,
  title,
  subtitle,
  right,
  icon,
}: {
  children?: ReactNode;
  style?: ViewStyle | ViewStyle[];
  title?: string;
  subtitle?: string;
  right?: ReactNode;
  icon?: IconName;
}) {
  const phone = usePhone();
  return (
    <View style={[styles.card, phone && styles.cardPhone, style]}>
      {(title || right) && (
        <View style={[styles.cardHead, phone && { marginBottom: space(3) }]}>
          <View style={{ flex: 1, minWidth: 200, gap: 2 }}>
            {title && (
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: space(2) }}>
                {icon && <Icon name={icon} size={18} color={colors.accent} />}
                <Text style={[font.h2, { flexShrink: 1 }]}>{title}</Text>
              </View>
            )}
            {subtitle && <Text style={font.small}>{subtitle}</Text>}
          </View>
          {right}
        </View>
      )}
      {children}
    </View>
  );
}

type ButtonKind = 'primary' | 'dark' | 'secondary' | 'link';

export function Button({
  title,
  onPress,
  disabled,
  kind = 'primary',
  icon,
  full,
}: {
  title: string;
  onPress: () => void;
  disabled?: boolean;
  kind?: ButtonKind;
  icon?: IconName;
  full?: boolean;
}) {
  const fg = kind === 'dark' || kind === 'primary' ? colors.onAccent : kind === 'link' ? colors.accent : colors.ink;
  return (
    <Pressable
      accessibilityRole="button"
      onPress={onPress}
      disabled={disabled}
      hitSlop={kind === 'link' ? 8 : undefined}
      style={(st) => [
        styles.button,
        styles[`button_${kind}`],
        full && { alignSelf: 'stretch' },
        hovered(st) && !disabled && kind !== 'link' && { opacity: 0.9 },
        (st.pressed || disabled) && { opacity: 0.55 },
      ]}
    >
      {icon && <Icon name={icon} size={16} color={fg} />}
      <Text style={[styles.buttonText, { color: fg }, kind === 'link' && { textDecorationLine: 'underline' }]}>{title}</Text>
      {kind === 'link' && <Icon name="arrow-right" size={15} color={fg} />}
    </Pressable>
  );
}

export function Segmented<T extends string>({
  options,
  value,
  onChange,
}: {
  options: { label: string; value: T }[];
  value: T;
  onChange: (v: T) => void;
}) {
  return (
    <View style={styles.segmented} accessibilityRole="tablist">
      {options.map((o) => {
        const active = o.value === value;
        return (
          <Pressable
            key={o.value}
            accessibilityRole="tab"
            accessibilityState={{ selected: active }}
            aria-selected={active}
            onPress={() => onChange(o.value)}
            style={[styles.segment, active && styles.segmentActive]}
          >
            <Text style={[font.small, { color: active ? colors.limeInk : colors.muted, fontWeight: active ? '700' : '500' }]}>{o.label}</Text>
          </Pressable>
        );
      })}
    </View>
  );
}

export function Chip({ label, active, onPress }: { label: string; active: boolean; onPress: () => void }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="checkbox"
      accessibilityState={{ checked: active }}
      aria-checked={active}
      style={[styles.chip, active && styles.chipActive]}
    >
      {active && <Icon name="check" size={13} color={colors.limeInk} />}
      <Text style={[font.small, active && { color: colors.limeInk, fontWeight: '700' }]}>{label}</Text>
    </Pressable>
  );
}

/** Small category label: "Opening", "Position type", "Game situation". */
export function Tag({ label, tone = 'neutral' }: { label: string; tone?: Tone }) {
  const t = TONES[tone];
  return (
    <View style={[styles.tag, { backgroundColor: t.bg }]}>
      <Text style={[font.tiny, { color: t.fg, fontWeight: '600' }]}>{label}</Text>
    </View>
  );
}

type Tone = 'good' | 'bad' | 'neutral' | 'warn' | 'info' | 'lime';
const TONES: Record<Tone, { fg: string; bg: string }> = {
  good: { fg: colors.good, bg: colors.goodSoft },
  bad: { fg: colors.bad, bg: colors.badSoft },
  neutral: { fg: colors.muted, bg: colors.neutralSoft },
  warn: { fg: colors.warn, bg: colors.warnSoft },
  info: { fg: colors.info, bg: colors.infoSoft },
  lime: { fg: colors.limeInk, bg: colors.limeSoft },
};

/** An effect size as a coloured pill ("+6 pts") with its 95% range underneath. */
export function EffectPill({
  value,
  ci,
  good,
  unit = 'pts',
}: {
  value: number;
  ci?: [number, number] | null;
  good?: boolean | null;
  unit?: string;
}) {
  const tone: Tone = good == null ? 'neutral' : good ? 'good' : 'bad';
  const t = TONES[tone];
  return (
    <View style={{ alignItems: 'center', gap: 2, minWidth: 74 }}>
      <View style={[styles.pill, { backgroundColor: t.bg }]}>
        <Text style={{ color: t.fg, fontWeight: '700', fontFamily: sans, fontSize: 15, fontVariant: ['tabular-nums'] }}>
          {fmtDelta(value)} {unit}
        </Text>
      </View>
      {ci && (
        <Text style={[font.tiny, { fontVariant: ['tabular-nums'] }]}>
          [{fmtDelta(ci[0])}, {fmtDelta(ci[1])}]
        </Text>
      )}
    </View>
  );
}

const EVIDENCE: Record<EvidenceLevel, { label: string; tone: Tone }> = {
  confirmed: { label: 'Confirmed', tone: 'good' },
  supported: { label: 'Supported', tone: 'lime' },
  emerging: { label: 'Emerging', tone: 'info' },
  inconclusive: { label: 'Inconclusive', tone: 'neutral' },
};

const MEANS: Record<EvidenceLevel, string> = {
  confirmed: 'It passed the statistical checks in your older games, and it showed up again in your newer ones.',
  supported: 'It passed the statistical checks: chance alone would rarely produce a difference this large.',
  emerging: 'A pattern worth watching. There isn’t enough evidence yet to rule out chance.',
  inconclusive: 'There are too few games, or they point both ways. Don’t read anything into it.',
};

/** The four evidence labels used everywhere: repeated in newer games, passed the checks, a pattern, or unclear. */
export function EvidenceTag({ evidence }: { evidence: EvidenceLevel }) {
  return (
    <Hold title={EVIDENCE[evidence].label} text={MEANS[evidence]}>
      <Tag {...EVIDENCE[evidence]} />
    </Hold>
  );
}

const CONF: Record<Confidence, { label: string; tone: Tone }> = {
  significant: { label: 'Supported', tone: 'lime' },
  inconclusive: { label: 'Inconclusive', tone: 'neutral' },
  insufficient: { label: 'Too few games', tone: 'neutral' },
};

export function ConfidenceBadge({ confidence }: { confidence: Confidence }) {
  const c = CONF[confidence];
  return <Tag label={c.label} tone={c.tone} />;
}

/** Performance vs Elo expectation: a bar centred on zero with the 95% interval as a whisker. */
export function DeltaBar({ stats, width = 140 }: { stats: ResultStats; width?: number }) {
  const max = 40; // ±40 percentage points spans the bar
  const x = (v: number) => ((Math.max(-max, Math.min(max, v)) + max) / (2 * max)) * width;
  const d = stats.delta_pct;
  const ci = stats.delta_ci95;
  const sig = stats.confidence === 'significant';
  const tint = d == null || !sig ? colors.neutral : d > 0 ? colors.good : colors.bad;
  return (
    <View style={{ width, height: 14, justifyContent: 'center' }} accessibilityLabel={`Performance versus expected: ${d ?? 'n/a'} points`}>
      <View style={{ position: 'absolute', left: 0, right: 0, height: 4, borderRadius: 2, backgroundColor: colors.neutralSoft }} />
      <View style={{ position: 'absolute', left: width / 2 - 0.5, width: 1, height: 14, backgroundColor: colors.faint }} />
      {ci && (
        <View
          style={{
            position: 'absolute',
            left: x(ci[0]),
            width: Math.max(2, x(ci[1]) - x(ci[0])),
            height: 4,
            borderRadius: 2,
            backgroundColor: tint,
            opacity: 0.35,
          }}
        />
      )}
      {d != null && <View style={{ position: 'absolute', left: x(d) - 5, width: 10, height: 10, borderRadius: 5, backgroundColor: tint }} />}
    </View>
  );
}

export function fmtDelta(d: number | null): string {
  if (d == null) return '—';
  return `${d > 0 ? '+' : d < 0 ? '−' : ''}${Math.abs(d).toFixed(1)}`;
}

export function StatsLine({ stats, explain = true }: { stats: ResultStats; explain?: boolean }) {
  const why = explain ? explainResult(stats) : null;
  return (
    <>
      <Text style={font.small}>
        {stats.games} {stats.games === 1 ? 'game' : 'games'} · {stats.wins}W {stats.draws}D {stats.losses}L · score {stats.score_pct ?? '—'}% vs{' '}
        {stats.expected_pct ?? '—'}% expected
      </Text>
      {why && <Text style={[font.tiny, { color: colors.faint, marginTop: 2 }]}>{why}</Text>}
    </>
  );
}

export function Loading({ label = 'Loading…' }: { label?: string }) {
  return (
    <View style={styles.center}>
      <ActivityIndicator color={colors.accent} />
      <Text style={[font.small, { marginTop: space(2) }]}>{label}</Text>
    </View>
  );
}

export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const msg = error instanceof Error ? error.message : String(error);
  return (
    <Card style={{ borderColor: colors.badSoft, backgroundColor: colors.card }}>
      <View style={{ flexDirection: 'row', gap: space(2), alignItems: 'flex-start' }}>
        <Icon name="alert-circle" color={colors.bad} />
        <Text style={[font.body, { color: colors.bad, flex: 1 }]}>{msg}</Text>
      </View>
      {onRetry && (
        <View style={{ marginTop: space(3), alignSelf: 'flex-start' }}>
          <Button title="Try again" kind="secondary" onPress={onRetry} />
        </View>
      )}
    </Card>
  );
}

export function Empty({ title, body, icon = 'inbox' }: { title: string; body?: string; icon?: IconName }) {
  return (
    <View style={[styles.center, { paddingVertical: space(10) }]}>
      <View style={styles.emptyIcon}>
        <Icon name={icon} size={22} color={colors.accent} />
      </View>
      <Text style={[font.h2, { marginTop: space(3), textAlign: 'center' }]}>{title}</Text>
      {body && <Text style={[font.small, { marginTop: space(2), textAlign: 'center', maxWidth: 380 }]}>{body}</Text>}
    </View>
  );
}

/** A thin footer note explaining how numbers are measured. */
export function Note({ children, icon = 'info' }: { children: ReactNode; icon?: IconName }) {
  return (
    <View style={styles.note}>
      <Icon name={icon} size={15} color={colors.muted} />
      <Text style={[font.tiny, { flex: 1, lineHeight: 17 }]}>{children}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  content: { padding: space(6), paddingTop: space(4), alignItems: 'center' },
  contentNarrow: { paddingHorizontal: space(4), paddingTop: space(2), paddingBottom: space(8) },
  titleNarrow: { fontSize: 36, lineHeight: 42 },
  titlePhone: { fontSize: 32, lineHeight: 37 },
  inner: { width: '100%', gap: space(4) },
  back: { flexDirection: 'row', alignItems: 'center', gap: space(1), alignSelf: 'flex-start', paddingVertical: space(1) },
  highlight: { color: colors.good },
  card: {
    backgroundColor: colors.card,
    borderRadius: radius.lg,
    padding: space(5),
    borderWidth: 1,
    borderColor: colors.line,
    ...shadow,
  },
  cardPhone: { padding: space(4) },
  cardHead: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'flex-start', gap: space(3), marginBottom: space(4) },
  button: {
    flexDirection: 'row',
    gap: space(2),
    paddingHorizontal: space(5),
    paddingVertical: space(3),
    borderRadius: radius.md,
    alignItems: 'center',
    justifyContent: 'center',
    alignSelf: 'flex-start',
    minHeight: 44,
    maxWidth: '100%',
  },
  button_primary: { backgroundColor: colors.accent },
  button_dark: { backgroundColor: colors.accent },
  button_secondary: { backgroundColor: colors.card, borderWidth: 1, borderColor: colors.lineStrong },
  button_link: { paddingHorizontal: 0, paddingVertical: space(1), minHeight: 0 },
  buttonText: { fontFamily: sans, fontSize: 15, lineHeight: 20, fontWeight: '700', flexShrink: 1, textAlign: 'center' },
  segmented: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    backgroundColor: colors.card,
    borderRadius: radius.md,
    padding: 3,
    alignSelf: 'flex-start',
    maxWidth: '100%',
    borderWidth: 1,
    borderColor: colors.line,
  },
  segment: { paddingHorizontal: space(3.5), minHeight: 38, alignItems: 'center', justifyContent: 'center', borderRadius: radius.sm },
  segmentActive: { backgroundColor: colors.lime },
  chip: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    paddingHorizontal: space(3.5),
    minHeight: 40,
    borderRadius: radius.pill,
    borderWidth: 1,
    borderColor: colors.line,
    backgroundColor: colors.card,
  },
  chipActive: { borderColor: colors.limeLine, backgroundColor: colors.limeSoft },
  tag: { paddingHorizontal: space(2), paddingVertical: 3, borderRadius: radius.pill, alignSelf: 'flex-start' },
  pill: { paddingHorizontal: space(2.5), paddingVertical: space(1), borderRadius: radius.sm },
  center: { alignItems: 'center', justifyContent: 'center', padding: space(6) },
  emptyIcon: { width: 48, height: 48, borderRadius: 24, backgroundColor: colors.accentSoft, alignItems: 'center', justifyContent: 'center' },
  note: {
    flexDirection: 'row',
    gap: space(2),
    alignItems: 'flex-start',
    padding: space(4),
    borderRadius: radius.lg,
    backgroundColor: colors.card,
    borderWidth: 1,
    borderColor: colors.line,
  },
});
