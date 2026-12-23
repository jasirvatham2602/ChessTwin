import { memo, useMemo } from 'react';
import Svg, { Circle, ClipPath, Defs, Ellipse, G, Line, Path, RadialGradient, Rect, Stop, Text as SvgText } from 'react-native-svg';

import type { PrintRegion, PrintVisual } from '@/lib/api';

import { GLYPH } from './Board';

// The engraved fingerprint. Every line comes from measured behavior and a seed made from the player's name, so the
// same numbers always draw the same print, and a small change in the numbers moves the lines only a little.

export const REGIONS: PrintRegion[] = ['queen', 'bishop', 'king', 'rook', 'pawn', 'knight']; // clockwise from the top
const PIECE: Record<PrintRegion, string> = { queen: 'q', bishop: 'b', king: 'k', rook: 'r', pawn: 'p', knight: 'n' };
const W = 320;
const H = 384;
const CX = 160;
const CY = 186;
const CORE = 43; // clear space for the central piece
const STEP = Math.PI / 90;
/** The outline of a fingertip. */
const TIP = `M160 6 C246 6 306 78 306 176 C306 282 250 378 160 378 C70 378 14 282 14 176 C14 78 74 6 160 6 Z`;

export type Tone = 'gold' | 'emerald' | 'silver' | 'faint';
const TONE: Record<Tone, string> = { gold: '#D8B774', emerald: '#6FBF8F', silver: '#C3CEC8', faint: '#5C8270' };

export interface RegionLook {
  /** 0 to 1: how much this side of the player stands out. Null: not enough games. */
  level: number | null;
  tone: Tone;
  /** A point of light: something worth opening. */
  light?: boolean;
}

/** A small seeded generator (mulberry32): the same print on every device. */
function random(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const TAU = Math.PI * 2;
/** Angle measured clockwise from the top, 0 to 2π. */
const wrap = (t: number) => ((t % TAU) + TAU) % TAU;
const regionAt = (t: number) => Math.floor(wrap(t + Math.PI / 6) / (Math.PI / 3)) % 6;

interface Ridge {
  region: number;
  d: string;
  width: number;
}

function trace(visual: PrintVisual, levels: (number | null)[]): Ridge[] {
  const rnd = random(visual.seed);
  const phase = Array.from({ length: 5 }, () => rnd() * TAU);
  const gap = 8.6 - 2.6 * visual.density; // dense ridges: someone who seeks complicated positions
  const turns = Math.ceil(250 / gap);
  const bend = 2.5 + 9 * visual.curvature; // strongly curved: dynamic play
  const swell = (t: number) => {
    let x = 0;
    for (let i = 0; i < 6; i++) {
      const away = Math.abs(wrap(t - (i * Math.PI) / 3 + Math.PI) - Math.PI);
      x += ((levels[i] ?? 0.5) - 0.5) * Math.exp(-((away / 0.42) ** 2));
    }
    return x;
  };
  const radius = (k: number, t: number) => {
    const u = k + t / TAU; // a spiral, so each ridge runs into the next one
    const grow = Math.min(1, u / 7);
    const wave = Math.sin(2 * t + phase[0] + 0.05 * u) + 0.6 * Math.sin(3 * t + phase[1] - 0.07 * u) + 0.35 * Math.sin(5 * t + phase[2] + 0.09 * u);
    return CORE + u * gap + grow * bend * wave * 0.8 + grow * 20 * swell(t);
  };
  const at = (r: number, t: number) => `${(CX + r * Math.sin(t)).toFixed(1)} ${(CY - r * 1.13 * Math.cos(t)).toFixed(1)}`;

  // Where ridges stop and fork. Consistent players have few breaks; a wide repertoire has many forks.
  const breaks: { k: number; from: number; to: number; fork: boolean }[] = [];
  const nBreaks = Math.round(8 + 34 * (1 - visual.regularity));
  const nForks = Math.round(3 + 24 * visual.branching);
  for (let i = 0; i < nBreaks + nForks; i++) {
    const k = 2 + Math.floor(rnd() * (turns - 4));
    const size = ((i < nBreaks ? 5 : 16) + rnd() * 12) / (CORE + k * gap);
    const from = rnd() * (TAU - size); // never across the top, where one turn becomes the next
    breaks.push({ k, from, to: from + size, fork: i >= nBreaks });
  }
  // Without enough evidence a region stays incomplete.
  levels.forEach((l, i) => {
    if (l !== null) return;
    for (let j = 0; j < 26; j++) {
      const from = (i * Math.PI) / 3 - Math.PI / 6 + rnd() * 0.8;
      breaks.push({ k: 1 + Math.floor(rnd() * turns), from, to: from + 0.12 + rnd() * 0.25, fork: false });
    }
  });

  const out: Ridge[] = [];
  // Thickness follows the region's level and blends into the neighbor near the border, as an engraver would.
  const width = (t: number) => {
    const s = wrap(t) / (Math.PI / 3);
    const i = Math.round(s);
    const off = s - i; // -0.5 to 0.5 from the middle of the region
    const own = levels[i % 6] ?? 0.25;
    const next = levels[(i + (off < 0 ? 5 : 1)) % 6] ?? 0.25;
    const mix = Math.max(0, Math.abs(off) - 0.22) / 0.56;
    return gap * (0.2 + 0.46 * (own * (1 - mix) + next * mix));
  };
  for (let k = 0; k < turns; k++) {
    const mine = breaks.filter((b) => b.k === k);
    let points: string[] = [];
    let region = regionAt(0);
    let began = 0;
    const flush = (t: number) => {
      if (points.length > 1) out.push({ region, d: `M${points.join('L')}`, width: width((began + t) / 2) });
      points = [];
    };
    for (let t = 0; t <= TAU + 1e-6; t += STEP) {
      const r = radius(k, t);
      const here = regionAt(t);
      if (here !== region || points.length > 6) {
        points.push(at(r, t));
        flush(t);
        region = here;
      }
      if (mine.some((b) => wrap(t - b.from) < b.to - b.from)) flush(t);
      else {
        if (!points.length) began = t;
        points.push(at(r, t));
      }
    }
    flush(TAU);
    for (const b of mine) {
      if (!b.fork || k < 1) continue;
      // The ridge inside splits: one arm crosses over into the gap and carries this ridge on.
      const n = 8;
      const arm = Array.from({ length: n + 1 }, (_, i) => {
        const s = i / n;
        const t = b.from + (b.to - b.from) * s;
        const ease = s * s * (3 - 2 * s);
        return at(radius(k - 1, wrap(t)) * (1 - ease) + radius(k, wrap(t)) * ease, t);
      });
      out.push({ region: regionAt((b.from + b.to) / 2), d: `M${arm.join('L')}`, width: width(b.from) * 0.9 });
    }
  }
  return out;
}

/** Where each region's small engraved piece sits. */
const MARK = REGIONS.map((_, i) => {
  const t = (i * Math.PI) / 3;
  const r = i % 3 === 0 ? 112 : 104;
  return { x: CX + r * Math.sin(t), y: CY - r * 1.13 * Math.cos(t) };
});

export interface Layer {
  visual: PrintVisual;
  looks: Record<PrintRegion, RegionLook>;
}

function Ridges({ layer, selected }: { layer: Layer; selected: PrintRegion | null }) {
  const { visual, looks } = layer;
  const key = `${JSON.stringify(visual)}${REGIONS.map((r) => looks[r].level).join()}`;
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const ridges = useMemo(() => trace(visual, REGIONS.map((r) => looks[r].level)), [key]);
  return (
    <G>
      {REGIONS.map((r, i) => {
        const look = looks[r];
        const dim = selected && selected !== r;
        return (
          <G key={r} opacity={dim ? 0.28 : selected === r ? 1 : look.tone === 'faint' ? 0.75 : 0.92}>
            {ridges.filter((x) => x.region === i).map((x, j) => (
              <Path key={j} d={x.d} stroke={TONE[look.tone]} strokeWidth={x.width} strokeLinecap="round" strokeLinejoin="round" fill="none" />
            ))}
          </G>
        );
      })}
    </G>
  );
}

const PANEL = '#06291B';

function FingerprintImpl({
  layer,
  then,
  split = 0.5,
  piece,
  selected = null,
  onSelect,
  id = 'print',
  marks = true,
  plain = false,
}: {
  layer: Layer;
  /** An earlier print, shown left of `split` (0 to 1 across the width). */
  then?: Layer;
  split?: number;
  /** The engraved piece in the middle; null leaves it empty. */
  piece: string | null;
  selected?: PrintRegion | null;
  onSelect?: (r: PrintRegion) => void;
  id?: string;
  marks?: boolean;
  /** Without its own background, on a panel of the same color. */
  plain?: boolean;
}) {
  const x = split * W;
  return (
    <Svg width="100%" height="100%" viewBox={`0 0 ${W} ${H}`} accessibilityLabel="ChessPrint fingerprint">
      <Defs>
        <ClipPath id={`${id}-tip`}>
          <Path d={TIP} />
        </ClipPath>
        <ClipPath id={`${id}-old`}>
          <Rect x={0} y={0} width={x} height={H} />
        </ClipPath>
        <ClipPath id={`${id}-new`}>
          <Rect x={then ? x : 0} y={0} width={W} height={H} />
        </ClipPath>
        <RadialGradient id={`${id}-glow`} cx="50%" cy="48%" r="60%">
          <Stop offset="0" stopColor="#10452F" />
          <Stop offset="1" stopColor={PANEL} />
        </RadialGradient>
      </Defs>
      {!plain && <Rect width={W} height={H} fill={`url(#${id}-glow)`} />}
      <G clipPath={`url(#${id}-tip)`}>
        <G clipPath={`url(#${id}-new)`}>
          <Ridges layer={layer} selected={selected} />
        </G>
        {then && (
          <G clipPath={`url(#${id}-old)`}>
            <Ridges layer={then} selected={selected} />
          </G>
        )}
      </G>
      <Ellipse cx={CX} cy={CY} rx={CORE - 3} ry={(CORE - 3) * 1.13} fill={PANEL} opacity={0.75} />
      {piece && (
        <SvgText x={CX} y={CY + 25} fontSize={74} textAnchor="middle" fill="#E5C78E" pointerEvents="none">
          {GLYPH[piece]}
        </SvgText>
      )}
      {/* Engraving: fine lines in the panel's color, so they only show on the piece. */}
      <G pointerEvents="none">
        {Array.from({ length: piece ? 13 : 0 }, (_, i) => (
          <Line key={i} x1={CX - 30} x2={CX + 30} y1={CY - 34 + i * 5.2} y2={CY - 31 + i * 5.2} stroke={PANEL} strokeWidth={0.9} opacity={0.55} />
        ))}
      </G>
      {marks &&
        REGIONS.map((r, i) => {
          const on = selected === r;
          const { x: mx, y: my } = MARK[i];
          return (
            <G key={r} opacity={selected && !on ? 0.5 : 1} pointerEvents="none">
              <Circle cx={mx} cy={my} r={14.5} fill={on ? '#E5C78E' : PANEL} stroke={on ? '#E5C78E' : TONE[layer.looks[r].tone]} strokeWidth={1} />
              <SvgText x={mx} y={my + 6.6} fontSize={19} textAnchor="middle" fill={on ? PANEL : '#E5D9BC'}>
                {GLYPH[PIECE[r]]}
              </SvgText>
              {layer.looks[r].light && (
                <G>
                  <Circle cx={mx + 12} cy={my - 12} r={6} fill="#FFF1CC" opacity={0.25} />
                  <Circle cx={mx + 12} cy={my - 12} r={2.8} fill="#FFF1CC" />
                </G>
              )}
            </G>
          );
        })}
      {then && piece && <Line x1={x} x2={x} y1={0} y2={H} stroke="#F5F2E9" strokeWidth={1.5} />}
      {onSelect &&
        REGIONS.map((r, i) => {
          const a = (i * Math.PI) / 3 - Math.PI / 6;
          const p = (t: number) => `${CX + 400 * Math.sin(t)} ${CY - 400 * Math.cos(t)}`;
          return (
            <Path key={r} d={`M${CX} ${CY}L${p(a)}L${p(a + Math.PI / 6)}L${p(a + Math.PI / 3)}Z`} fill="transparent" onPress={() => onSelect(r)} accessibilityLabel={`Show ${r}`} />
          );
        })}
    </Svg>
  );
}

export const Fingerprint = memo(FingerprintImpl);
export const PRINT_RATIO = W / H;
