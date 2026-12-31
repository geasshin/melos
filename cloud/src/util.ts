export const UNKNOWN_ARTIST = 'Artiste inconnu';

export const ALLOWED_IMAGE_HOSTS = new Set([
  'lh3.googleusercontent.com',
  'yt3.googleusercontent.com',
  'yt3.ggpht.com',
  'i.ytimg.com',
  'img.youtube.com',
  'i1.ytimg.com',
  'i9.ytimg.com',
  'e-cdns-images.dzcdn.net',
  'cdn-images.dzcdn.net',
  'cdns-images.dzcdn.net',
  'api.deezer.com',
  'i.scdn.co',
  'mosaic.scdn.co',
  'image-cdn-ak.spotifycdn.com',
  'image-cdn-fa.spotifycdn.com',
]);

export const COVER_NAME_RE = /^[A-Za-z0-9_-]{8,64}\.(jpg|png|webp)$/;
export const R2_KEY_RE = /^[A-Za-z0-9._/-]{1,200}$/;
export const MAX_IMAGE_BYTES = 6 * 1024 * 1024;
export const MAX_UPLOAD_BYTES = 8 * 1024 * 1024;

export function nowIso(): string {
  return new Date().toISOString().replace(/\.\d{3}Z$/, 'Z');
}

export function localDay(date: Date = new Date()): string {
  // Deterministic UTC YYYY-MM-DD (same across Cloudflare edge regions)
  return date.toISOString().slice(0, 10);
}

export function isoWeek(date: Date = new Date()): string {
  const d = new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), date.getUTCDate()));
  const dayNum = d.getUTCDay() || 7;
  d.setUTCDate(d.getUTCDate() + 4 - dayNum);
  const yearStart = new Date(Date.UTC(d.getUTCFullYear(), 0, 1));
  const weekNo = Math.ceil(((d.getTime() - yearStart.getTime()) / 86400000 + 1) / 7);
  return `${d.getUTCFullYear()}-W${String(weekNo).padStart(2, '0')}`;
}

export function nameKey(text: string | null | undefined): string {
  if (!text) return '';
  return text
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/&/g, ' and ')
    .replace(/[^\p{L}\p{N}_]+/gu, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

export function coverUrl(name: string | null | undefined): string | null {
  return name ? `/media/covers/${name}` : null;
}

export function imageProxyUrl(url: string | null | undefined): string | null {
  if (!url) return null;
  if (url.startsWith('/')) return url;
  return `/api/image?u=${encodeURIComponent(url)}`;
}

export function imageRawUrl(url: string | null | undefined): string | null {
  const value = String(url ?? '').trim();
  if (!value) return null;
  if (value.startsWith('/api/image?u=')) {
    try {
      const inner = new URL(value, 'http://localhost').searchParams.get('u');
      return inner || null;
    } catch {
      return null;
    }
  }
  return value;
}

export function hostAllowed(url: string): boolean {
  try {
    const parsed = new URL(url);
    if (parsed.protocol !== 'https:' && parsed.protocol !== 'http:') return false;
    return ALLOWED_IMAGE_HOSTS.has(parsed.hostname.toLowerCase());
  } catch {
    return false;
  }
}

export function sniffImageMime(bytes: Uint8Array): string | null {
  if (bytes.length < 12) return null;
  if (bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff) return 'image/jpeg';
  if (
    bytes[0] === 0x89 &&
    bytes[1] === 0x50 &&
    bytes[2] === 0x4e &&
    bytes[3] === 0x47 &&
    bytes[4] === 0x0d &&
    bytes[5] === 0x0a &&
    bytes[6] === 0x1a &&
    bytes[7] === 0x0a
  ) {
    return 'image/png';
  }
  if (
    bytes[0] === 0x52 &&
    bytes[1] === 0x49 &&
    bytes[2] === 0x46 &&
    bytes[3] === 0x46 &&
    bytes[8] === 0x57 &&
    bytes[9] === 0x45 &&
    bytes[10] === 0x42 &&
    bytes[11] === 0x50
  ) {
    return 'image/webp';
  }
  return null;
}

export function mimeToExt(mime: string): string {
  if (mime === 'image/png') return '.png';
  if (mime === 'image/webp') return '.webp';
  return '.jpg';
}

export async function sha1Hex(data: ArrayBuffer | Uint8Array): Promise<string> {
  const bytes = data instanceof Uint8Array ? data : new Uint8Array(data);
  const digest = await crypto.subtle.digest('SHA-1', bytes);
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('');
}

export function base64UrlEncode(bytes: Uint8Array): string {
  let binary = '';
  for (let i = 0; i < bytes.length; i++) binary += String.fromCharCode(bytes[i]);
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

export function base64UrlDecode(str: string): Uint8Array {
  const padded = str.replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((str.length + 3) % 4);
  const binary = atob(padded);
  const out = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) out[i] = binary.charCodeAt(i);
  return out;
}

export function constantTimeEqual(a: string, b: string): boolean {
  const enc = new TextEncoder();
  const ab = enc.encode(a);
  const bb = enc.encode(b);
  const len = Math.max(ab.length, bb.length);
  let diff = ab.length ^ bb.length;
  for (let i = 0; i < len; i++) {
    diff |= (ab[i] ?? 0) ^ (bb[i] ?? 0);
  }
  return diff === 0;
}

export function constantTimeEqualBytes(a: Uint8Array, b: Uint8Array): boolean {
  const len = Math.max(a.length, b.length);
  let diff = a.length ^ b.length;
  for (let i = 0; i < len; i++) {
    diff |= (a[i] ?? 0) ^ (b[i] ?? 0);
  }
  return diff === 0;
}

export function loudnessGain(lufs: number | null | undefined, targetLufs = -16.0): number {
  if (lufs === null || lufs === undefined || !Number.isFinite(lufs)) return 1.0;
  const delta = targetLufs - lufs;
  if (delta >= 0) return 1.0; // Never amplify, only turn down louder tracks
  const g = Math.pow(10, delta / 20);
  return Math.max(0.25, Math.min(1.0, Math.round(g * 10000) / 10000));
}

// Deterministic seeded PRNG (Mulberry32) seeded from a string hash
export function seededRng(seed: string): () => number {
  let h = 2166136261 >>> 0;
  for (let i = 0; i < seed.length; i++) {
    h ^= seed.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  let state = h >>> 0;
  return () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let t = state;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function parseIntParam(value: string | undefined, name = 'id'): number {
  if (!value || !/^\d+$/.test(value)) {
    throw new Error(`Invalid integer parameter: ${name}`);
  }
  return Number(value);
}

export function ftsQuery(raw: string): string {
  const words = (raw.match(/[\p{L}\p{N}_]+/gu) ?? []).filter(Boolean);
  if (!words.length) return '';
  return words.map((w) => `"${w.replace(/"/g, '')}"*`).join(' AND ');
}

export function ftsExactQuery(raw: string): string {
  const words = (raw.match(/[\p{L}\p{N}_]+/gu) ?? []).filter(Boolean);
  if (!words.length) return '';
  return words.map((w) => `"${w.replace(/"/g, '')}"`).join(' AND ');
}

export function clientIp(req: Request): string {
  return (
    req.headers.get('CF-Connecting-IP') ||
    req.headers.get('X-Forwarded-For')?.split(',')[0]?.trim() ||
    'unknown'
  );
}
