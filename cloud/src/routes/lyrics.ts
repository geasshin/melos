import type { App } from '../env';
import { HttpError } from '../env';
import { getTrack } from '../db';
import { nameKey, nowIso } from '../util';

const NEGATIVE_TTL_SEC = 7 * 86400;
const TS_RE = /\[(\d{1,3}):([0-5]?\d)(?:[.:](\d{1,3}))?\]/g;
const WORD_TS_RE = /<\d{1,3}:[0-5]?\d(?:[.:]\d{1,3})?>/g;

function parseLrc(text: string): { time: number; text: string }[] {
  if (!text || !text.trim()) return [];
  const found: { time: number; text: string }[] = [];
  for (const raw of text.replace(/^\ufeff/, '').split(/\r?\n/)) {
    const line = raw.trim();
    if (!line) continue;
    const matches = [...line.matchAll(TS_RE)];
    if (!matches.length) continue;
    const body = line.replace(TS_RE, '').replace(WORD_TS_RE, '').trim();
    if (!body) continue;
    for (const m of matches) {
      const min = Number(m[1]);
      const sec = Number(m[2]);
      const frac = m[3] ? Number(m[3].padEnd(3, '0').slice(0, 3)) / 1000 : 0;
      found.push({ time: Math.round((min * 60 + sec + frac) * 1000) / 1000, text: body });
    }
  }
  return found.sort((a, b) => a.time - b.time);
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function bestMatch(rows: any[], track: ReturnType<typeof getTrack> extends Promise<infer T> ? NonNullable<T> : never) {
  const wantTitle = nameKey(track.title);
  const wantArtist = nameKey(track.artist_credit || track.artist);
  const wantDur = typeof track.duration === 'number' && track.duration > 0 ? track.duration : null;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  let best: any = null;
  let bestScore = -1;
  for (const row of rows) {
    if (!row || row.instrumental) continue;
    const synced = typeof row.syncedLyrics === 'string' && row.syncedLyrics.trim();
    const plain = typeof row.plainLyrics === 'string' && row.plainLyrics.trim();
    if (!synced && !plain) continue;
    const tKey = nameKey(row.trackName || row.name);
    const aKey = nameKey(row.artistName);
    if (!tKey || !wantTitle) continue;
    const tScore = tKey === wantTitle ? 1 : tKey.includes(wantTitle) || wantTitle.includes(tKey) ? 0.85 : 0;
    if (tScore < 0.7) continue;
    const aScore = !wantArtist ? 1 : aKey.includes(wantArtist) || wantArtist.includes(aKey) ? 1 : 0.3;
    if (aScore < 0.4) continue;
    const gotDur = typeof row.duration === 'number' && row.duration > 0 ? row.duration : null;
    if (wantDur !== null && gotDur !== null && Math.abs(wantDur - gotDur) > 5) continue;
    const score = 50 * tScore + 35 * aScore + (synced ? 10 : 0);
    if (score > bestScore) {
      bestScore = score;
      best = row;
    }
  }
  return best;
}

export function registerLyricsRoutes(app: App) {
  app.get('/api/tracks/:id/lyrics', async (c) => {
    const rawId = c.req.param('id');
    if (!/^\d+$/.test(rawId)) throw new HttpError(404, 'Morceau introuvable.', 'track_not_found');
    const trackId = Number(rawId);
    const track = await getTrack(c.env.DB, trackId);
    if (!track) throw new HttpError(404, 'Morceau introuvable.', 'track_not_found');

    const nowSec = Math.floor(Date.now() / 1000);
    const cached = await c.env.DB.prepare('SELECT status, payload, expires_at FROM lyrics_cache WHERE track_id = ?')
      .bind(trackId)
      .first<{ status: string; payload: string; expires_at: number | null }>();
    if (cached) {
      if (cached.status === 'found') {
        return c.json({ ...JSON.parse(cached.payload), cached: true });
      }
      if (cached.status === 'missing' && cached.expires_at && cached.expires_at > nowSec) {
        throw new HttpError(404, 'Aucune parole disponible pour ce morceau.', 'lyrics_not_found');
      }
    }

    const params = new URLSearchParams({ track_name: track.title });
    if (track.artist) params.set('artist_name', track.artist);
    if (track.album) params.set('album_name', track.album);
    if (track.duration) params.set('duration', String(Math.round(track.duration)));

    let res: Response;
    try {
      res = await fetch(`https://lrclib.net/api/search?${params.toString()}`, {
        headers: { 'User-Agent': 'Melos/0.5.5-cloud (https://github.com/geasshin/melos)', Accept: 'application/json' },
        signal: AbortSignal.timeout(6000),
      });
    } catch {
      throw new HttpError(502, 'Service de paroles indisponible.', 'lyrics_unavailable');
    }
    if (res.status === 429) {
      throw new HttpError(503, 'Trop de demandes de paroles, réessaie dans un instant.', 'lyrics_rate_limited');
    }
    if (!res.ok) {
      throw new HttpError(502, 'Service de paroles indisponible.', 'lyrics_unavailable');
    }
    const rows = (await res.json().catch(() => [])) as unknown[];
    const match = bestMatch(Array.isArray(rows) ? rows : [], track);
    const ts = nowIso();
    if (!match) {
      await c.env.DB.prepare(
        'INSERT INTO lyrics_cache (track_id, status, payload, fetched_at, expires_at) VALUES (?, ?, ?, ?, ?) ON CONFLICT(track_id) DO UPDATE SET status = excluded.status, payload = excluded.payload, fetched_at = excluded.fetched_at, expires_at = excluded.expires_at'
      )
        .bind(trackId, 'missing', '{}', ts, nowSec + NEGATIVE_TTL_SEC)
        .run();
      throw new HttpError(404, 'Aucune parole disponible pour ce morceau.', 'lyrics_not_found');
    }

    const synced = typeof match.syncedLyrics === 'string' ? parseLrc(match.syncedLyrics) : [];
    const plain = typeof match.plainLyrics === 'string' && match.plainLyrics.trim() ? match.plainLyrics : null;
    const payload = {
      track_id: trackId,
      synced,
      plain,
      instrumental: false,
      source: {
        id: match.id ?? null,
        title: match.trackName || match.name || null,
        artist: match.artistName || null,
        album: match.albumName || null,
        duration: match.duration ?? null,
      },
    };
    const indexText = synced.length ? synced.map((l) => l.text).join('\n') : plain || '';
    await c.env.DB.batch([
      c.env.DB.prepare(
        'INSERT INTO lyrics_cache (track_id, status, payload, fetched_at, expires_at) VALUES (?, ?, ?, ?, NULL) ON CONFLICT(track_id) DO UPDATE SET status = excluded.status, payload = excluded.payload, fetched_at = excluded.fetched_at, expires_at = NULL'
      ).bind(trackId, 'found', JSON.stringify(payload), ts),
      c.env.DB.prepare('DELETE FROM lyrics_fts WHERE track_id = ?').bind(trackId),
      ...(indexText
        ? [c.env.DB.prepare('INSERT INTO lyrics_fts (track_id, text) VALUES (?, ?)').bind(trackId, indexText)]
        : []),
    ]);
    return c.json({ ...payload, cached: false });
  });
}
