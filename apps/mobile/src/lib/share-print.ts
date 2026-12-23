import { Platform, Share } from 'react-native';

// The shareable ChessPrint card. On the web it is drawn on a canvas and downloaded; phones share the words.

export const SIZES = {
  square: { label: 'Square', w: 1080, h: 1080 },
  portrait: { label: 'Portrait', w: 1080, h: 1350 },
  story: { label: 'Story', w: 1080, h: 1920 },
} as const;
export type ShareSize = keyof typeof SIZES;

export interface ShareCard {
  name: string | null; // null: anonymous
  archetype: string;
  secondary: string | null;
  opening: string | null;
  line: string;
}

/** `host` is the DOM id of the view that holds the print. Returns false where nothing was shared. */
export async function sharePrint(card: ShareCard, size: ShareSize, host: string): Promise<boolean> {
  const who = card.name ? `${card.name} is` : "I'm";
  return shareCard(
    { title: `The ${card.archetype}`, under: card.secondary && `with elements of the ${card.secondary}`, line: card.line, foot: [card.name, card.opening].filter(Boolean).join('  ·  '), words: `${who} a ${card.archetype} on ChessTwin. ${card.line}` },
    size,
    host,
    'chessprint',
  );
}

export interface PrintCard {
  title: string;
  under?: string | null;
  line: string;
  foot: string;
  /** What phones share instead of the picture. */
  words: string;
}

/** A dark card with a print on it. */
export async function shareCard(card: PrintCard, size: ShareSize, host: string, file: string): Promise<boolean> {
  if (Platform.OS !== 'web') return (await Share.share({ message: card.words })).action === Share.sharedAction;
  const svg = document.getElementById(host)?.querySelector('svg');
  if (!svg) throw new Error('The print is not on the page yet.');
  const { w, h } = SIZES[size];
  const copy = svg.cloneNode(true) as SVGSVGElement;
  copy.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
  copy.setAttribute('width', '960');
  copy.setAttribute('height', '1152');
  const img = new Image();
  img.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(new XMLSerializer().serializeToString(copy))}`;
  await img.decode();
  await Promise.all(['72px "Instrument Serif"', '600 30px Inter', '30px Inter'].map((f) => document.fonts.load(f)));

  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const c = canvas.getContext('2d')!;
  c.fillStyle = '#06291B';
  c.fillRect(0, 0, w, h);
  c.strokeStyle = 'rgba(216,183,116,0.45)';
  c.lineWidth = 2;
  c.strokeRect(36, 36, w - 72, h - 72);
  c.textAlign = 'center';
  const text = (s: string, y: number, font: string, color: string, max = w - 180) => {
    c.font = font;
    c.fillStyle = color;
    const lines: string[] = [];
    for (const word of s.split(' ')) {
      const last = lines[lines.length - 1];
      if (last && c.measureText(`${last} ${word}`).width <= max) lines[lines.length - 1] = `${last} ${word}`;
      else lines.push(word);
    }
    const lh = Number(/(\d+)px/.exec(font)![1]) * 1.32;
    lines.forEach((l, i) => c.fillText(l, w / 2, y + i * lh));
    return y + lines.length * lh;
  };
  const words = 400 + (card.under ? 44 : 0);
  const ph = Math.min(h - words - 130, 1080);
  const top = size === 'story' ? 190 : 118;
  text('CHESSTWIN', size === 'story' ? 140 : 92, '600 26px Inter', '#D8B774');
  c.drawImage(img, (w - ph / 1.2) / 2, top, ph / 1.2, ph);
  let y = top + ph + 84;
  y = text(card.title, y, '84px "Instrument Serif"', '#F5F2E9');
  if (card.under) y = text(card.under, y - 30, '30px Inter', '#D8B774');
  y = text(card.line, y + 14, '31px Inter', '#DCE6CF');
  text(card.foot, Math.max(y + 20, h - 78), '600 27px Inter', '#93AA9D');

  const blob = await new Promise<Blob | null>((done) => canvas.toBlob(done, 'image/png'));
  if (!blob) throw new Error('The picture could not be made.');
  // A phone's browser can hand the picture straight to another app.
  const picture = new File([blob], `${file}-${size}.png`, { type: 'image/png' });
  if (navigator.maxTouchPoints > 0 && navigator.canShare?.({ files: [picture] })) {
    try {
      await navigator.share({ files: [picture] });
      return true;
    } catch (e) {
      if ((e as Error).name === 'AbortError') return false;
    }
  }
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `${file}-${size}.png`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 10_000);
  return true;
}
