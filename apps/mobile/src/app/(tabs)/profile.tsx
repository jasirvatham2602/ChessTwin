import { useQuery } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useState } from 'react';
import { Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import { Board } from '@/components/Board';
import { NeedsPlayer } from '@/components/NeedsPlayer';
import { ListGroup, PositionBars, SignalLine } from '@/components/phone';
import { PositionProfile, profileRows, SignalRow } from '@/components/Signals';
import { Card, Empty, ErrorBox, Icon, Loading, Screen, usePhone } from '@/components/ui';
import { api, type BreakdownRow, type Insight, type InsightKind } from '@/lib/api';
import { topSignals, type Signal } from '@/lib/insights';
import { usePlayer } from '@/lib/player';
import { colors, font, radius, space, WIDE } from '@/lib/theme';

const KIND_STYLE: Record<InsightKind, { label: string; fg: string; bg: string }> = {
  weakness: { label: 'Weakness', fg: colors.bad, bg: colors.badSoft },
  strength: { label: 'Strength', fg: colors.good, bg: colors.goodSoft },
  neutral: { label: 'No clear difference', fg: colors.muted, bg: colors.neutralSoft },
  insufficient: { label: 'Not enough evidence', fg: colors.faint, bg: colors.neutralSoft },
};

const DIM_TITLES: Record<string, string> = {
  structure: 'By pawn structure',
  phase: 'By game phase',
  tension: 'By tension',
  time_pressure: 'Time pressure',
  cluster: 'By learned position type',
};

export default function ProfileScreen() {
  const { username } = usePlayer();
  const [showAll, setShowAll] = useState(false);
  const q = useQuery({ queryKey: ['profile', username], queryFn: () => api.profile(username!), enabled: !!username });
  const validation = useQuery({ queryKey: ['validation', username], queryFn: () => api.validation(username!), enabled: !!username });
  const { width } = useWindowDimensions();
  const narrow = width < WIDE + 200;
  const phone = usePhone();

  if (!username) return <NeedsPlayer />;
  if (q.isLoading) return (
    <Screen title="Your" highlight="profile.">
      <Loading label="Analyzing positions…" />
    </Screen>
  );
  if (q.error) return (
    <Screen title="Your" highlight="profile.">
      <ErrorBox error={q.error} onRetry={() => q.refetch()} />
    </Screen>
  );
  const p = q.data!;
  if (!p.analyzed_moves) {
    return (
      <Screen title="Your" highlight="profile.">
        <Empty
          title="No analyzed moves yet"
          body="Move-quality findings need games with Lichess computer analysis. Request analysis on Lichess, then refresh the import."
        />
      </Screen>
    );
  }

  const rest = p.insights.filter((i) => i.kind === 'neutral' || i.kind === 'insufficient');
  const signals = topSignals(p.insights, validation.data, 60, 60);
  const weak = signals.filter((s) => !s.good);
  const strong = signals.filter((s) => s.good);
  const { rows, peers } = profileRows(p);

  return (
    <Screen
      title="Your"
      highlight="profile."
      subtitle={`Where you play better and worse, from ${p.analyzed_moves.toLocaleString()} analyzed moves.${phone ? '' : ' Compared with players at your rating when the model is on, and with your own average otherwise.'}`}
    >
      {p.peer_baseline && (
        <View style={styles.summary}>
          <Icon name="users" color={colors.accent} />
          <Text style={[font.body, { flex: 1 }]}>
            Overall you slip up on <Text style={{ fontWeight: '800' }}>{p.peer_baseline.mean.toFixed(1)}%</Text> of moves. Players at your rating would on{' '}
            <Text style={{ fontWeight: '800' }}>{p.peer_baseline.rest_mean.toFixed(1)}%</Text> in the same positions.
          </Text>
        </View>
      )}
      {phone ? (
        <>
          <SignalGroup title="Weak spots" signals={weak} empty="No clear weak spots yet." />
          <SignalGroup title="Strengths" signals={strong} empty="No clear strengths yet." />
          {rows.length > 0 && (
            <Card
              title={`Position profile (${rows.length} types)`}
              subtitle={peers ? 'You vs. players at your rating. Right of the line: fewer mistakes than them.' : 'You vs. your own average. Right of the line: better than usual.'}
            >
              <PositionBars rows={rows} />
            </Card>
          )}
        </>
      ) : (
        <>
          <View style={[styles.row, narrow && { flexDirection: 'column', alignItems: 'stretch' }]}>
            <Card style={narrow ? undefined : { flex: 1.3 }} title="Weak spots" icon="alert-triangle" subtitle="Where you lose the most, with the evidence. Tap one to open an example.">
              {weak.length === 0 ? <Text style={font.small}>No clear weak spots yet.</Text> : <View style={{ gap: space(2.5) }}>{weak.map((s) => <SignalRow key={s.key} s={s} />)}</View>}
            </Card>
            <Card style={narrow ? undefined : { flex: 1 }} title={`Position profile (${rows.length} types)`} icon="hexagon" subtitle={peers ? 'You vs. players at your rating. Right of the line: fewer mistakes than them.' : 'You vs. your own average. Right of the line: better than usual.'}>
              <PositionProfile rows={rows} max={12} />
            </Card>
          </View>
          <Card title="Strengths" icon="award" subtitle="Where you do better than expected.">
            {strong.length === 0 ? <Text style={font.small}>No clear strengths yet.</Text> : <View style={{ gap: space(2.5) }}>{strong.map((s) => <SignalRow key={s.key} s={s} />)}</View>}
          </Card>
        </>
      )}

      <ValidationCard username={username} />

      <Text style={[font.title, { marginTop: space(2) }]}>In detail</Text>
      <Text style={[font.small, { marginTop: -space(2) }]}>{p.method}</Text>
      <View style={styles.grid}>
        {Object.entries(p.breakdowns).map(([dim, rows]) => (
          <Breakdown key={dim} title={DIM_TITLES[dim] ?? dim} rows={rows} baseline={p.baseline_mean_loss ?? 0} />
        ))}
      </View>

      <Card>
        <Pressable onPress={() => setShowAll(!showAll)} accessibilityRole="button" aria-expanded={showAll} hitSlop={10}>
          <Text style={[font.h2, { color: colors.accent }]}>
            {showAll ? 'Hide' : 'Show'} the {rest.length} findings without a clear verdict
          </Text>
        </Pressable>
        {showAll &&
          rest.map((i) => (
            <View key={i.key} style={styles.restRow}>
              <KindBadge kind={i.kind} />
              <Text style={[font.small, { flex: 1 }]}>{i.claim}</Text>
            </View>
          ))}
      </Card>
    </Screen>
  );
}

/** Phones: findings as one list, three at first. */
function SignalGroup({ title, signals, empty }: { title: string; signals: Signal[]; empty: string }) {
  const [all, setAll] = useState(false);
  const shown = all ? signals : signals.slice(0, 3);
  return (
    <ListGroup title={title} action={signals.length > 3 ? { label: all ? 'Show fewer' : `Show all ${signals.length}`, onPress: () => setAll(!all) } : undefined}>
      {signals.length === 0 && <Text style={[font.small, { padding: space(4) }]}>{empty}</Text>}
      {shown.map((s, i) => (
        <SignalLine key={s.key} s={s} first={i === 0} full />
      ))}
    </ListGroup>
  );
}

/** Do findings from older games hold up in the newest games, which the analysis never saw? */
function ValidationCard({ username }: { username: string }) {
  const q = useQuery({ queryKey: ['validation', username], queryFn: () => api.validation(username) });
  const v = q.data;
  const phone = usePhone();
  if (!v || v.status === 'no_findings') return null;
  return (
    <Card>
      <Text style={font.h2}>
        {v.status === 'ok' ? `Do these findings hold up? ${v.held_up} of ${v.checked} do` : 'Checking the findings'}
      </Text>
      <Text style={[font.small, { marginTop: space(1) }]}>{v.message}</Text>
      {v.status === 'ok' && v.baseline && v.baseline.checked > 0 && (
        <Text style={[font.small, { marginTop: space(1) }]}>
          For comparison: raw differences, without the statistical checks, held up {v.baseline.held_up} of {v.baseline.checked} times (
          {Math.round((100 * v.baseline.held_up) / v.baseline.checked)}%), and a coin flip would be right half the time. Across 20 Lichess players
          tested, findings that passed the checks held up 86% of the time, against 70% for raw differences.
        </Text>
      )}
      {v.findings.map((f) => (
        <View key={f.key} style={[styles.valRow, phone && styles.valRowPhone]}>
          <Text style={[font.small, phone ? { width: '100%', color: colors.ink } : { flex: 1 }]}>
            {f.label} <Text style={font.tiny}>({f.kind})</Text>
          </Text>
          <Text style={[font.small, { fontVariant: ['tabular-nums'] }, phone ? { flex: 1 } : { width: 160, textAlign: 'right' }]}>
            older {f.train_diff > 0 ? '+' : ''}{f.train_diff.toFixed(1)} · newer {f.test_diff == null ? '—' : `${f.test_diff > 0 ? '+' : ''}${f.test_diff.toFixed(1)}`}
          </Text>
          <Text
            style={[
              font.small,
              { width: phone ? undefined : 110, textAlign: 'right', fontWeight: '600', color: f.holds_up == null ? colors.faint : f.holds_up ? colors.good : colors.bad },
            ]}
          >
            {f.holds_up == null ? 'too few moves' : f.holds_up ? 'holds up' : "doesn't hold"}
          </Text>
        </View>
      ))}
    </Card>
  );
}

function KindBadge({ kind }: { kind: InsightKind }) {
  const k = KIND_STYLE[kind];
  return (
    <View style={[styles.badge, { backgroundColor: k.bg }]}>
      <Text style={[font.tiny, { color: k.fg, fontWeight: '700' }]}>{k.label}</Text>
    </View>
  );
}

function InsightCard({ insight: i }: { insight: Insight }) {
  const evidence = i.data.evidence ?? [];
  return (
    <Card style={styles.insight}>
      <KindBadge kind={i.kind} />
      <Text style={[font.h2, { marginTop: space(2) }]}>{i.label}</Text>
      <Text style={[font.small, { marginTop: space(1) }]}>{i.claim}</Text>
      <Text style={[font.tiny, { marginTop: space(2) }]}>
        {i.data.games} games{i.data.moves ? ` · ${i.data.moves} moves` : ''}
        {i.data.q != null ? ` · false-discovery-adjusted p = ${i.data.q}` : ''}
      </Text>
      {i.dimension === 'opening' && (
        <Pressable
          onPress={() => router.push({ pathname: '/games', params: { opening: String(i.data.name), color: String(i.data.color) } })}
          accessibilityRole="button"
        >
          <Text style={[font.small, { color: colors.accent, fontWeight: '600', marginTop: space(2) }]}>See these games →</Text>
        </Pressable>
      )}
      {evidence.length > 0 && (
        <>
          <Text style={[font.tiny, { marginTop: space(3), fontWeight: '600' }]}>
            {i.kind === 'weakness' ? 'Costliest moves here' : 'Examples'}
          </Text>
          <View style={styles.evidence}>
            {evidence.map((e) => (
              <Pressable
                key={`${e.game_id}-${e.ply}`}
                onPress={() => router.push({ pathname: '/game', params: { id: String(e.game_id), ply: String(e.ply) } })}
                accessibilityRole="button"
                accessibilityLabel={`Open game at move ${Math.ceil(e.ply / 2)}`}
                style={({ pressed }) => [{ gap: 4 }, pressed && { opacity: 0.7 }]}
              >
                <Board fen={e.fen} size={104} orientation={e.ply % 2 === 1 ? 'white' : 'black'} />
                <Text style={font.tiny}>
                  {Math.ceil(e.ply / 2)}
                  {e.ply % 2 ? '.' : '...'} {e.san} · −{e.win_pct_loss}%
                </Text>
              </Pressable>
            ))}
          </View>
        </>
      )}
    </Card>
  );
}

/** Average loss per move in each group, drawn against the player's overall average. */
function Breakdown({ title, rows, baseline }: { title: string; rows: BreakdownRow[]; baseline: number }) {
  const max = Math.max(baseline * 2, ...rows.map((r) => r.mean_loss)) || 1;
  const W = usePhone() ? 96 : 150;
  return (
    <Card style={styles.breakdown}>
      <Text style={font.h2}>{title}</Text>
      <Text style={[font.tiny, { marginBottom: space(2) }]}>Win-chance points lost per move · line = your average</Text>
      {rows.map((r) => {
        const k = KIND_STYLE[r.kind];
        const tint = r.kind === 'weakness' ? colors.bad : r.kind === 'strength' ? colors.good : colors.neutral;
        return (
          <View key={r.value} style={styles.bRow}>
            <View style={{ flex: 1, minWidth: 0 }}>
              <Text style={font.small} numberOfLines={2}>
                {r.label}
              </Text>
              <Text style={[font.tiny, { color: r.kind === 'insufficient' ? colors.faint : colors.muted }]}>
                {r.moves} moves · {r.games} games{r.kind === 'insufficient' ? ' · too few' : ''}
              </Text>
            </View>
            <View style={{ width: W, height: 12, justifyContent: 'center' }}>
              <View style={{ position: 'absolute', left: 0, width: (r.mean_loss / max) * W, height: 8, borderRadius: 4, backgroundColor: tint, opacity: r.kind === 'insufficient' ? 0.3 : 0.85 }} />
              <View style={{ position: 'absolute', left: (baseline / max) * W, width: 1.5, height: 14, backgroundColor: colors.ink }} />
            </View>
            <Text style={[font.small, { width: 36, textAlign: 'right', color: k.fg === colors.faint ? colors.muted : colors.ink }]}>
              {r.mean_loss.toFixed(1)}
            </Text>
          </View>
        );
      })}
    </Card>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', gap: space(4), alignItems: 'flex-start' },
  summary: { flexDirection: 'row', gap: space(3), alignItems: 'center', padding: space(4), borderRadius: radius.lg, backgroundColor: colors.limeSoft, borderWidth: 1, borderColor: colors.limeLine },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: space(3) },
  insight: { flexGrow: 1, flexBasis: 320, minWidth: 280 },
  breakdown: { flexGrow: 1, flexBasis: 320, minWidth: 280 },
  badge: { paddingHorizontal: space(2), paddingVertical: 2, borderRadius: 999, alignSelf: 'flex-start' },
  evidence: { flexDirection: 'row', flexWrap: 'wrap', gap: space(3), marginTop: space(2) },
  bRow: { flexDirection: 'row', alignItems: 'center', gap: space(2), paddingVertical: space(1.5) },
  valRow: { flexDirection: 'row', alignItems: 'center', gap: space(2), paddingTop: space(2) },
  valRowPhone: { flexWrap: 'wrap', gap: space(1), paddingTop: space(3), marginTop: space(2), borderTopWidth: 1, borderTopColor: colors.line },
  restRow: { flexDirection: 'row', gap: space(2), alignItems: 'flex-start', paddingTop: space(3) },
});
