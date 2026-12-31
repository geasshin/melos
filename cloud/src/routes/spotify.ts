import type { App } from '../env';
import { HttpError } from '../env';
import { findExistingTrack } from '../db';
import { proxiedDeezerCover } from '../deezer';

const SPOTIFY_ID_RE = /^[A-Za-z0-9]{22}$/;
const SPOTIFY_URI_RE = /^spotify:(?:user:[^:]+:)?(playlist|album):([A-Za-z0-9]{22})$/i;
const NEXT_DATA_RE = /<script[^>]*\bid="__NEXT_DATA__"[^>]*>([\s\S]*?)<\/script>/;

function parseLink(rawUrl: string): [string, string] {
  const raw = (rawUrl || '').trim();
  if (!raw) throw new HttpError(422, 'Colle le lien complet de la playlist (open.spotify.com/playlist/…).', 'invalid_link');
  if (raw.toLowerCase().startsWith('spotify:')) {
    const m = SPOTIFY_URI_RE.exec(raw);
    if (m) return [m[1].toLowerCase(), m[2]];
    throw new HttpError(422, 'Colle le lien complet de la playlist (open.spotify.com/playlist/…).', 'invalid_link');
  }
  let parsed: URL;
  try {
    parsed = new URL(raw.includes('://') ? raw : `https://${raw}`);
  } catch {
    throw new HttpError(422, 'Colle le lien complet de la playlist (open.spotify.com/playlist/…).', 'invalid_link');
  }
  if (parsed.hostname.toLowerCase() !== 'open.spotify.com') {
    throw new HttpError(422, 'Colle le lien complet de la playlist (open.spotify.com/playlist/…).', 'invalid_link');
  }
  const segs = parsed.pathname.split('/').filter(Boolean);
  if (segs[0]?.toLowerCase().startsWith('intl-')) segs.shift();
  if (segs[0]?.toLowerCase() === 'embed') segs.shift();
  if (segs.length >= 2 && (segs[0].toLowerCase() === 'playlist' || segs[0].toLowerCase() === 'album') && SPOTIFY_ID_RE.test(segs[1])) {
    return [segs[0].toLowerCase(), segs[1]];
  }
  throw new HttpError(422, 'Colle le lien complet de la playlist (open.spotify.com/playlist/…).', 'invalid_link');
}

function foldHeader(s: string): string {
  return s
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, ' ')
    .trim();
}

function parseCsvLine(line: string, sep: string): string[] {
  const out: string[] = [];
  let cur = '';
  let inQuotes = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (inQuotes) {
      if (ch === '"') {
        if (line[i + 1] === '"') {
          cur += '"';
          i++;
        } else {
          inQuotes = false;
        }
      } else cur += ch;
    } else if (ch === '"') {
      inQuotes = true;
    } else if (ch === sep) {
      out.push(cur);
      cur = '';
    } else cur += ch;
  }
  out.push(cur);
  return out;
}

const ALIASES: Record<string, string[]> = {
  title: ['track name', 'titre', 'title', 'name', 'song', 'track title'],
  artist: ['artist name s', 'artist name', 'artiste', 'artist', 'artists', 'artiste s'],
  album: ['album name', 'album'],
  isrc: ['isrc'],
  uri: ['track uri', 'uri'],
  duration_ms: ['track duration ms', 'duration ms'],
  duration: ['duration', 'duree', 'track duration', 'length'],
  name: ['playlist name', 'nom de la playlist'],
};

export function registerSpotifyRoutes(app: App) {
  app.post('/api/spotify/parse', async (c) => {
    const body = await c.req.json().catch(() => ({}));
    const [kind, id] = parseLink(String(body?.url || ''));
    let res: Response;
    try {
      res = await fetch(`https://open.spotify.com/embed/${kind}/${id}`, {
        headers: { 'User-Agent': 'Mozilla/5.0 Safari/605.1.15', Accept: 'text/html' },
        signal: AbortSignal.timeout(10000),
      });
    } catch {
      throw new HttpError(
        502,
        'Impossible de joindre Spotify. Réessaie ou importe un fichier CSV (Exportify).',
        'spotify_unreachable'
      );
    }
    if (res.status === 404) {
      throw new HttpError(
        404,
        'Spotify ne trouve pas cette playlist : elle est privée ou n’existe plus. Rends-la publique, ou exporte-la en CSV, par exemple avec Exportify.',
        'spotify_not_found'
      );
    }
    if (!res.ok) {
      throw new HttpError(502, `Spotify a répondu par une erreur (HTTP ${res.status}).`, 'spotify_unreachable');
    }
    const html = await res.text();
    const match = NEXT_DATA_RE.exec(html);
    if (!match) throw new HttpError(502, 'Spotify a renvoyé une réponse inattendue.', 'spotify_error');
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const payload = JSON.parse(match[1]) as any;
    const pageStatus = Number(payload?.props?.pageProps?.status || 0);
    if (pageStatus === 404) {
      throw new HttpError(
        404,
        'Spotify ne trouve pas cette playlist : elle est privée ou n’existe plus. Rends-la publique, ou exporte-la en CSV, par exemple avec Exportify.',
        'spotify_not_found'
      );
    }
    const entity = payload?.props?.pageProps?.state?.data?.entity;
    const trackList = Array.isArray(entity?.trackList) ? entity.trackList : null;
    if (!trackList) throw new HttpError(422, 'Spotify demande une connexion pour cette playlist.', 'spotify_login_required');
    if (!trackList.length) throw new HttpError(422, 'Cette playlist Spotify est vide.', 'spotify_empty');

    const items = [];
    for (const tr of trackList) {
      const title = String(tr?.title || tr?.name || '').trim();
      const artists = String(tr?.subtitle || '')
        .split(/\s*[,;]\s*/)
        .map((s) => s.trim())
        .filter(Boolean);
      if (!title || !artists.length) continue;
      const inLib = await findExistingTrack(c.env.DB, { title, artist: artists[0] });
      items.push({
        index: items.length + 1,
        title,
        artist: artists[0],
        artists,
        album: null,
        duration: typeof tr?.duration === 'number' && tr.duration > 0 ? Math.round(tr.duration / 100) / 10 : null,
        isrc: null,
        uri: tr?.uri || null,
        in_library: inLib,
      });
    }
    const truncated = kind === 'playlist' && trackList.length >= 100;
    const cover = entity?.coverArt?.sources?.[0]?.url || null;
    return c.json({
      source: 'embed',
      name: entity?.name || entity?.title || null,
      owner: entity?.subtitle || null,
      cover: proxiedDeezerCover(cover),
      total: null,
      truncated,
      notes: truncated
        ? ['La page publique de Spotify s’arrête à 100 titres. Un export CSV (Exportify) récupère la suite.']
        : [],
      items,
    });
  });

  app.post('/api/spotify/csv', async (c) => {
    const body = await c.req.json().catch(() => ({}));
    const text = String(body?.text || '').replace(/^\ufeff/, '');
    if (!text.trim()) throw new HttpError(422, 'Le fichier CSV est vide.', 'csv_empty');
    const lines = text.split(/\r?\n/).filter((l) => l.trim());
    if (!lines.length) throw new HttpError(422, 'Le fichier CSV est vide.', 'csv_empty');
    const sep = lines[0].split(';').length > lines[0].split(',').length ? ';' : ',';
    const headers = parseCsvLine(lines[0], sep).map(foldHeader);
    const col: Record<string, number> = {};
    headers.forEach((h, idx) => {
      for (const [field, names] of Object.entries(ALIASES)) {
        if (names.includes(h) && col[field] === undefined) col[field] = idx;
      }
    });
    if (col.title === undefined || col.artist === undefined) {
      throw new HttpError(422, 'Le CSV doit contenir les colonnes de titre (Track Name) et d’artiste (Artist Name(s)).', 'csv_columns');
    }
    const items = [];
    let csvName: string | null = null;
    for (let i = 1; i < lines.length; i++) {
      const cells = parseCsvLine(lines[i], sep);
      const title = (cells[col.title] || '').trim();
      const artists = (cells[col.artist] || '')
        .split(/\s*[,;]\s*/)
        .map((s) => s.trim())
        .filter(Boolean);
      if (!title || !artists.length) continue;
      if (!csvName && col.name !== undefined && cells[col.name]?.trim()) csvName = cells[col.name].trim();
      const isrc = col.isrc !== undefined ? (cells[col.isrc] || '').replace(/\s+/g, '').toUpperCase() || null : null;
      const durMs = col.duration_ms !== undefined ? Number((cells[col.duration_ms] || '').replace(',', '.')) : NaN;
      const duration = Number.isFinite(durMs) && durMs > 0 ? Math.round(durMs / 100) / 10 : null;
      const inLib = await findExistingTrack(c.env.DB, { isrc, title, artist: artists[0] });
      items.push({
        index: items.length + 1,
        title,
        artist: artists[0],
        artists,
        album: col.album !== undefined ? (cells[col.album] || '').trim() || null : null,
        duration,
        isrc,
        uri: col.uri !== undefined ? (cells[col.uri] || '').trim() || null : null,
        in_library: inLib,
      });
    }
    return c.json({
      source: 'csv',
      name: (body?.name ? String(body.name).trim() : null) || csvName,
      owner: null,
      cover: null,
      total: items.length,
      truncated: false,
      notes: [],
      items,
    });
  });
}
