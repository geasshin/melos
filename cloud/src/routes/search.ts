import type { App } from '../env';
import { HttpError } from '../env';
import {
  ALBUM_SELECT,
  ARTIST_SELECT_LIBRARY,
  ARTIST_SELECT_WITHOUT_TRACKS,
  albumJson,
  artistJson,
  findExistingTrack,
  getSetting,
  LIBRARY_ARTIST_HAVING,
  listPlaylists,
  setSetting,
  TRACK_SELECT,
  trackJson,
} from '../db';
import { proxiedDeezerCover, searchArtist, searchTrack } from '../deezer';
import { ftsExactQuery, ftsQuery, nameKey, nowIso } from '../util';

const HISTORY_KEY = 'search_history';
const MAX_QUERIES = 10;
const MAX_ARTISTS = 10;

interface StoredHistory {
  queries: { q: string; at: string }[];
  artists: { id: number; at: string }[];
  cleared_at: string;
}

async function readHistory(db: D1Database): Promise<StoredHistory> {
  const raw = await getSetting<Partial<StoredHistory>>(db, HISTORY_KEY, {});
  return {
    queries: Array.isArray(raw?.queries) ? raw.queries.slice(0, MAX_QUERIES) : [],
    artists: Array.isArray(raw?.artists) ? raw.artists.slice(0, MAX_ARTISTS) : [],
    cleared_at: String(raw?.cleared_at || ''),
  };
}

async function historyPayload(db: D1Database, stored: StoredHistory) {
  const { results: listened } = await db
    .prepare(
      `SELECT t.artist_id AS id, MAX(p.played_at) AS at FROM (
         SELECT track_id, played_at FROM plays WHERE track_id IS NOT NULL ORDER BY played_at DESC LIMIT 500
       ) p JOIN tracks t ON t.id = p.track_id
       WHERE t.artist_id IS NOT NULL AND p.played_at > ?
       GROUP BY t.artist_id ORDER BY at DESC LIMIT ?`
    )
    .bind(stored.cleared_at || '', MAX_ARTISTS)
    .all<{ id: number; at: string }>();

  const latest = new Map<number, string>();
  for (const item of [...stored.artists, ...(listened ?? [])]) {
    if (!latest.has(item.id) || item.at > (latest.get(item.id) || '')) {
      latest.set(item.id, item.at || '');
    }
  }
  const order = [...latest.entries()]
    .sort((a, b) => b[1].localeCompare(a[1]))
    .slice(0, MAX_ARTISTS)
    .map(([id]) => id);
  let artists: ReturnType<typeof artistJson>[] = [];
  if (order.length) {
    const marks = order.map(() => '?').join(',');
    const { results } = await db
      .prepare(`${ARTIST_SELECT_WITHOUT_TRACKS} WHERE ar.id IN (${marks}) GROUP BY ar.id`)
      .bind(...order)
      .all();
    const byId = new Map((results ?? []).map((r) => [Number((r as Record<string, unknown>).id), artistJson(r as Record<string, unknown>)]));
    artists = order.map((id) => byId.get(id)).filter((a): a is ReturnType<typeof artistJson> => Boolean(a));
  }
  return {
    artists,
    queries: stored.queries.map((x) => ({ q: x.q, at: x.at })),
  };
}

function lineParts(line: string, terms: string[]) {
  const wanted = new Set(terms.map((t) => nameKey(t)).filter(Boolean));
  const re = /[\p{L}\p{N}_]+/gu;
  const parts: { text: string; match: boolean }[] = [];
  let pos = 0;
  let prevHit = false;
  for (const m of line.matchAll(re)) {
    const start = m.index ?? 0;
    const hit = wanted.has(nameKey(m[0]));
    if (!hit) {
      prevHit = false;
      continue;
    }
    if (prevHit && parts.length && parts[parts.length - 1].match) {
      parts[parts.length - 1].text += line.slice(pos, start + m[0].length);
    } else {
      if (start > pos) parts.push({ text: line.slice(pos, start), match: false });
      parts.push({ text: m[0], match: true });
    }
    pos = start + m[0].length;
    prevHit = true;
  }
  if (pos < line.length) parts.push({ text: line.slice(pos), match: false });
  return parts;
}

export function registerSearchRoutes(app: App) {
  app.get('/api/search/local', async (c) => {
    const qRaw = (c.req.query('q') || '').trim();
    if (!qRaw) return c.json({ tracks: [], albums: [], artists: [], playlists: [] });
    const key = nameKey(qRaw);
    let tracks: ReturnType<typeof trackJson>[] = [];
    if (qRaw.length >= 2) {
      const fts = ftsQuery(qRaw);
      if (fts) {
        const { results } = await c.env.DB.prepare(
          `${TRACK_SELECT.replace('LEFT JOIN albums al ON al.id = t.album_id', 'LEFT JOIN albums al ON al.id = t.album_id JOIN tracks_fts fts ON fts.rowid = t.id')}
           WHERE tracks_fts MATCH ? AND t.liked = 1 AND t.removed_at IS NULL
           ORDER BY bm25(tracks_fts), t.title COLLATE NOCASE LIMIT 20`
        )
          .bind(fts)
          .all();
        tracks = (results ?? []).map((r) => trackJson(r as Record<string, unknown>));
      }
    } else {
      const like = `%${qRaw}%`;
      const { results } = await c.env.DB.prepare(
        `${TRACK_SELECT} WHERE t.liked = 1 AND t.removed_at IS NULL AND (t.title LIKE ? OR ar.name LIKE ? OR al.title LIKE ?) ORDER BY t.title COLLATE NOCASE LIMIT 20`
      )
        .bind(like, like, like)
        .all();
      tracks = (results ?? []).map((r) => trackJson(r as Record<string, unknown>));
    }

    const { results: alRows } = await c.env.DB.prepare(
      `${ALBUM_SELECT} WHERE al.liked = 1 AND t.removed_at IS NULL GROUP BY al.id HAVING COUNT(t.id) > 0`
    ).all();
    const albums = (alRows ?? [])
      .filter((r) => {
        const rec = r as Record<string, unknown>;
        return key && (nameKey(String(rec.title)).includes(key) || nameKey(String(rec.artist)).includes(key));
      })
      .slice(0, 8)
      .map((r) => albumJson(r as Record<string, unknown>));

    const { results: arRows } = await c.env.DB.prepare(
      `${ARTIST_SELECT_LIBRARY} GROUP BY ar.id HAVING ${LIBRARY_ARTIST_HAVING}`
    ).all();
    const artists = (arRows ?? [])
      .filter((r) => key && nameKey(String((r as Record<string, unknown>).name)).includes(key))
      .slice(0, 8)
      .map((r) => artistJson(r as Record<string, unknown>));

    const allPlaylists = await listPlaylists(c.env.DB, false);
    const playlists = allPlaylists.filter((p) => key && nameKey(String(p.name)).includes(key)).slice(0, 8);

    return c.json({ tracks, albums, artists, playlists });
  });

  app.get('/api/search/lyrics', async (c) => {
    const qRaw = (c.req.query('q') || '').trim();
    if (qRaw.length < 3) return c.json({ items: [] });
    const fts = ftsExactQuery(qRaw);
    const terms = (qRaw.match(/[\p{L}\p{N}_]+/gu) ?? []).filter(Boolean);
    if (!fts || !terms.length) return c.json({ items: [] });
    const lyricsSelect = TRACK_SELECT.replace('SELECT t.id,', 'SELECT l.track_id, l.text, t.id,').replace(
      'LEFT JOIN albums al ON al.id = t.album_id',
      'LEFT JOIN albums al ON al.id = t.album_id\nJOIN lyrics_fts l ON l.track_id = t.id'
    );
    const { results } = await c.env.DB.prepare(
      `${lyricsSelect}
       WHERE lyrics_fts MATCH ? AND t.liked = 1 AND t.removed_at IS NULL
       ORDER BY bm25(lyrics_fts), t.id LIMIT 30`
    )
      .bind(fts)
      .all<Record<string, unknown>>();
    const wanted = terms.map((t) => nameKey(t)).filter(Boolean);
    const items = (results ?? []).map((r) => {
      const lines = String(r.text || '').split('\n').map((s) => s.trim()).filter(Boolean);
      const best =
        lines.find((line) => {
          const words = new Set(nameKey(line).split(' '));
          return wanted.every((w) => words.has(w));
        }) || lines[0] || '';
      return {
        track: trackJson(r),
        line: best,
        parts: lineParts(best, terms),
      };
    });
    return c.json({ items });
  });

  app.get('/api/search/catalog', async (c) => {
    const query = (c.req.query('q') || '').trim();
    if (query.length < 2) {
      throw new HttpError(422, 'La recherche doit contenir au moins deux caractères.', 'query_too_short');
    }
    const limit = Math.max(1, Math.min(20, Number(c.req.query('limit') || 10) || 10));
    const [dzTracks, dzArtists] = await Promise.all([searchTrack(query, limit), searchArtist(query, 3)]);
    const candidates = [];
    for (const t of dzTracks) {
      const inLib = await findExistingTrack(c.env.DB, {
        isrc: t.isrc,
        title: t.title,
        artist: t.artist,
      });
      candidates.push({
        video_id: null,
        deezer_id: t.id,
        isrc: t.isrc,
        title: t.title,
        artists: t.artist ? [t.artist] : [],
        artist: t.artist,
        album: t.album,
        duration: t.duration,
        video_type: 'ATV',
        thumbnail: proxiedDeezerCover(t.cover),
        thumbnail_raw: t.cover,
        preview: t.preview,
        is_explicit: false,
        year: t.release_date ? Number(t.release_date.slice(0, 4)) || null : null,
        score: 90,
        reasons: [],
        flags: [],
        in_library: inLib,
        download: null,
      });
    }
    const artists = [];
    const seenNames = new Set<string>();
    for (const a of dzArtists) {
      const key = nameKey(a.name);
      if (!key || seenNames.has(key)) continue;
      seenNames.add(key);
      const local = await c.env.DB.prepare('SELECT id FROM artists WHERE deezer_id = ? OR name_key = ? LIMIT 1')
        .bind(a.id, key)
        .first<{ id: number }>();
      artists.push({
        deezer_id: a.id,
        name: a.name,
        picture: proxiedDeezerCover(a.picture),
        picture_raw: a.picture,
        library_artist_id: local?.id ?? null,
      });
    }
    return c.json({
      query,
      candidates,
      best: candidates[0] || null,
      needs_choice: false,
      artists,
      cached: false,
    });
  });

  app.get('/api/search/history', async (c) => {
    const stored = await readHistory(c.env.DB);
    return c.json(await historyPayload(c.env.DB, stored));
  });

  app.post('/api/search/history', async (c) => {
    const body = await c.req.json().catch(() => ({}));
    const stored = await readHistory(c.env.DB);
    if (body?.artist_id !== undefined && body?.artist_id !== null) {
      const aid = Number(body.artist_id);
      if (!Number.isInteger(aid) || aid <= 0) {
        throw new HttpError(422, 'Identifiant d’artiste invalide.', 'artist_id_invalid');
      }
      const exists = await c.env.DB.prepare('SELECT 1 FROM artists WHERE id = ?').bind(aid).first();
      if (!exists) throw new HttpError(404, 'Artiste introuvable.', 'artist_not_found');
      stored.artists = [{ id: aid, at: nowIso() }, ...stored.artists.filter((a) => a.id !== aid)].slice(0, MAX_ARTISTS);
    } else {
      const q = String(body?.q ?? '').replace(/\s+/g, ' ').trim().slice(0, 120);
      if (!q) throw new HttpError(422, 'La recherche est vide.', 'query_empty');
      const key = nameKey(q) || q.toLowerCase();
      stored.queries = [{ q, at: nowIso() }, ...stored.queries.filter((x) => (nameKey(x.q) || x.q.toLowerCase()) !== key)].slice(
        0,
        MAX_QUERIES
      );
    }
    await setSetting(c.env.DB, HISTORY_KEY, stored);
    return c.json(await historyPayload(c.env.DB, stored));
  });

  app.delete('/api/search/history', async (c) => {
    const q = (c.req.query('q') || '').replace(/\s+/g, ' ').trim();
    const stored = await readHistory(c.env.DB);
    if (!q) {
      const cleared: StoredHistory = { queries: [], artists: [], cleared_at: nowIso() };
      await setSetting(c.env.DB, HISTORY_KEY, cleared);
      return c.json(await historyPayload(c.env.DB, cleared));
    }
    const key = nameKey(q) || q.toLowerCase();
    stored.queries = stored.queries.filter((x) => (nameKey(x.q) || x.q.toLowerCase()) !== key);
    await setSetting(c.env.DB, HISTORY_KEY, stored);
    return c.json(await historyPayload(c.env.DB, stored));
  });
}
