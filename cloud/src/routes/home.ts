import type { App } from '../env';
import { getTracks, listPlaylists, playlistTrackIds, radarPlaylistId, TRACK_SELECT, trackJson } from '../db';
import { ensureTodayMixes } from './mixes';
import { customMixSummary } from './custom-mixes';
import { coverUrl } from '../util';

const ACTIVE_STATUSES = ['queued', 'searching', 'downloading', 'processing'];

async function resumeEntries(db: D1Database, limit = 12) {
  const { results: plays } = await db
    .prepare(
      'SELECT track_id, played_at, context_kind, context_id FROM plays WHERE context_kind IS NOT NULL AND context_id IS NOT NULL ORDER BY played_at DESC, id DESC LIMIT 400'
    )
    .all<{ track_id: number | null; played_at: string; context_kind: string; context_id: number }>();

  const out = [];
  const seen = new Set<string>();
  for (const r of plays ?? []) {
    const key = `${r.context_kind}:${r.context_id}`;
    if (seen.has(key)) continue;
    seen.add(key);
    if (r.context_kind === 'album') {
      const al = await db
        .prepare('SELECT al.id, al.title, al.cover, ar.name AS artist FROM albums al JOIN artists ar ON ar.id = al.artist_id WHERE al.id = ?')
        .bind(r.context_id)
        .first<{ id: number; title: string; cover: string | null; artist: string }>();
      if (al) {
        out.push({
          kind: 'album',
          id: al.id,
          name: al.title,
          subtitle: al.artist,
          cover: coverUrl(al.cover),
          covers: [],
          href: `/album/${al.id}`,
          at: r.played_at,
        });
      }
    } else if (r.context_kind === 'playlist') {
      const pl = await db
        .prepare("SELECT * FROM playlists WHERE id = ? AND kind = 'user'")
        .bind(r.context_id)
        .first<Record<string, unknown>>();
      if (pl) {
        const list = await listPlaylists(db, false);
        const found = list.find((p) => p.id === pl.id);
        if (found) {
          out.push({
            kind: 'playlist',
            id: found.id,
            name: found.name,
            subtitle: `${found.track_count} titre${found.track_count > 1 ? 's' : ''}`,
            cover: found.image,
            covers: found.covers,
            href: `/playlist/${found.id}`,
            at: r.played_at,
          });
        }
      }
    } else if (r.context_kind === 'custom-mix') {
      const cm = await db
        .prepare('SELECT * FROM custom_mixes WHERE id = ?')
        .bind(r.context_id)
        .first<Record<string, unknown>>();
      if (cm) {
        const { mix } = await customMixSummary(db, cm);
        out.push({
          kind: 'mix',
          id: mix.id,
          name: mix.name,
          subtitle: mix.artists.map((a) => a.name).join(', '),
          cover: mix.image,
          covers: mix.covers,
          pictures: mix.pictures,
          href: `/mes-mix/${mix.id}`,
          at: r.played_at,
        });
      }
    }
    if (out.length >= limit) break;
  }
  return out;
}

async function recentAlbums(db: D1Database, limit = 8) {
  const { results } = await db
    .prepare(
      `SELECT al.id, al.title, al.cover, al.artist_id, ar.name AS artist, MAX(p.played_at) AS at
       FROM plays p
       LEFT JOIN tracks t ON t.id = p.track_id
       JOIN albums al ON al.id = COALESCE(t.album_id, CASE WHEN p.context_kind = 'album' THEN p.context_id END)
       JOIN artists ar ON ar.id = al.artist_id
       GROUP BY al.id ORDER BY at DESC, al.id DESC LIMIT ?`
    )
    .bind(limit)
    .all<{ id: number; title: string; cover: string | null; artist_id: number; artist: string; at: string }>();
  return (results ?? []).map((r) => ({
    id: r.id,
    name: r.title,
    artist: r.artist,
    artist_id: r.artist_id,
    cover: coverUrl(r.cover),
    at: r.at,
  }));
}

export function registerHomeRoutes(app: App) {
  app.get('/api/home', async (c) => {
    const db = c.env.DB;
    const mixes = await ensureTodayMixes(db, false).catch(() => ({ items: [] }));
    const countRow = await db.prepare('SELECT COUNT(*) AS n FROM tracks WHERE removed_at IS NULL').first<{ n: number }>();
    const recent = await resumeEntries(db);
    const albums = await recentAlbums(db);
    const { results: addedRows } = await db
      .prepare(`${TRACK_SELECT} WHERE t.liked = 1 AND t.removed_at IS NULL ORDER BY t.added_at DESC, t.id DESC LIMIT 12`)
      .all();
    const userPlaylists = (await listPlaylists(db, false)).filter((p) => p.kind === 'user').slice(0, 12);
    const radarId = await radarPlaylistId(db);
    const radarIds = await playlistTrackIds(db, radarId);
    const radarTracks = await getTracks(db, [...radarIds].reverse().slice(0, 10));
    const marks = ACTIVE_STATUSES.map(() => '?').join(',');
    const activeRow = await db
      .prepare(`SELECT COUNT(*) AS n FROM downloads WHERE status IN (${marks})`)
      .bind(...ACTIVE_STATUSES)
      .first<{ n: number }>();
    const choiceRow = await db.prepare("SELECT COUNT(*) AS n FROM downloads WHERE status = 'choice'").first<{ n: number }>();

    return c.json({
      track_count: Number(countRow?.n ?? 0),
      mixes: mixes.items,
      recent,
      albums,
      added: (addedRows ?? []).map((r) => trackJson(r as Record<string, unknown>)),
      playlists: userPlaylists,
      radar: { playlist_id: radarId, count: radarIds.length, tracks: radarTracks },
      downloads: {
        active: Number(activeRow?.n ?? 0),
        choice: Number(choiceRow?.n ?? 0),
      },
    });
  });
}
