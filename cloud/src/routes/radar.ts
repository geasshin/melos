import type { App } from '../env';
import { ARTIST_SELECT_WITHOUT_TRACKS, artistJson, getSetting, getTracks, playlistTrackIds, radarPlaylistId, TRACK_SELECT, trackJson } from '../db';
import { getAlbum, getArtistAlbums } from '../deezer';
import { nowIso } from '../util';
import { removeTrackFromDbAndR2 } from './library';

export async function runRadarCheck(db: D1Database) {
  const { results: artists } = await db
    .prepare('SELECT id, name, deezer_id, radar_release_date FROM artists WHERE liked = 1 AND deezer_id IS NOT NULL')
    .all<{ id: number; name: string; deezer_id: number; radar_release_date: string | null }>();
  const radarId = await radarPlaylistId(db);
  let checked = 0;
  let queued = 0;
  const ts = nowIso();
  for (const artist of artists ?? []) {
    checked += 1;
    const albums = await getArtistAlbums(artist.deezer_id, 20, 20);
    if (!albums.length) continue;
    const latest = albums[0].release_date || null;
    if (!artist.radar_release_date) {
      await db
        .prepare('UPDATE artists SET radar_release_date = ?, radar_checked_at = ? WHERE id = ?')
        .bind(latest, ts, artist.id)
        .run();
      continue;
    }
    for (const al of albums) {
      if (!al.id || !al.release_date || al.release_date <= artist.radar_release_date) continue;
      const already = await db
        .prepare('SELECT 1 FROM radar_releases WHERE deezer_album_id = ?')
        .bind(al.id)
        .first();
      if (already) continue;
      await db
        .prepare(
          'INSERT INTO radar_releases (deezer_album_id, artist_id, artist, title, release_date, record_type, cover_url, track_count, queued_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)'
        )
        .bind(al.id, artist.id, artist.name, al.title, al.release_date, al.record_type, al.cover, al.nb_tracks, ts)
        .run();
      const full = await getAlbum(al.id);
      for (const t of full?.tracks ?? []) {
        await db
          .prepare(
            `INSERT INTO downloads (status, source, title, artist, album, duration, ref_duration, isrc, track_no, disc_no, year, thumbnail, playlist_id, liked, progress, attempts, created_at, updated_at)
             VALUES ('queued', 'radar', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, ?, ?)`
          )
          .bind(
            t.title,
            t.artist || artist.name,
            al.title,
            t.duration,
            t.duration,
            t.isrc,
            t.track_position,
            t.disk_number,
            al.release_date ? Number(al.release_date.slice(0, 4)) || null : null,
            al.cover,
            radarId,
            ts,
            ts
          )
          .run();
        queued += 1;
      }
    }
    if (latest && latest > artist.radar_release_date) {
      await db
        .prepare('UPDATE artists SET radar_release_date = ?, radar_checked_at = ? WHERE id = ?')
        .bind(latest, ts, artist.id)
        .run();
    } else {
      await db.prepare('UPDATE artists SET radar_checked_at = ? WHERE id = ?').bind(ts, artist.id).run();
    }
  }
  return { status: 'done', checked, queued, finished_at: ts };
}

export async function runRadarRetention(db: D1Database, media: R2Bucket) {
  const radarDays = Number(await getSetting(db, 'radar_days', 30)) || 30;
  const cutoff = new Date(Date.now() - radarDays * 86400 * 1000).toISOString().replace(/\.\d{3}Z$/, 'Z');
  const { results } = await db
    .prepare(
      `${TRACK_SELECT} WHERE t.liked = 0 AND t.source <> 'import' AND t.removed_at IS NULL
       AND COALESCE(al.liked, 0) = 0
       AND t.id NOT IN (SELECT pt.track_id FROM playlist_tracks pt JOIN playlists p ON p.id = pt.playlist_id WHERE p.kind = 'user')
       AND MAX(COALESCE(t.liked_at, ''), COALESCE(t.added_at, ''), COALESCE(t.last_played_at, '')) < ?`
    )
    .bind(cutoff)
    .all();
  let deleted = 0;
  for (const r of results ?? []) {
    const t = trackJson(r as Record<string, unknown>);
    const res = await removeTrackFromDbAndR2(db, media, t.id, true);
    if (res.deleted) deleted += 1;
  }
  return { deleted, radar_days: radarDays };
}

export function registerRadarRoutes(app: App) {
  app.get('/api/radar', async (c) => {
    const db = c.env.DB;
    const radarDays = Number(await getSetting(db, 'radar_days', 30)) || 30;
    const radarId = await radarPlaylistId(db);
    const ids = await playlistTrackIds(db, radarId);
    const tracks = await getTracks(db, [...ids].reverse());

    const { results: arRows } = await db
      .prepare(
        `${ARTIST_SELECT_WITHOUT_TRACKS} WHERE ar.liked = 1 GROUP BY ar.id ORDER BY ar.name COLLATE NOCASE`
      )
      .all<Record<string, unknown>>();
    const artists = [];
    for (const r of arRows ?? []) {
      const releaseRow = await db
        .prepare('SELECT radar_release_date FROM artists WHERE id = ?')
        .bind(r.id)
        .first<{ radar_release_date: string | null }>();
      artists.push({
        ...artistJson(r),
        last_release_date: releaseRow?.radar_release_date ?? null,
      });
    }

    const now = Date.now();
    const likedAtById = new Map<number, string>();
    if (tracks.length) {
      const marks = tracks.map(() => '?').join(',');
      const { results: lRows } = await db
        .prepare(`SELECT id, liked_at FROM tracks WHERE id IN (${marks})`)
        .bind(...tracks.map((t) => t.id))
        .all<{ id: number; liked_at: string | null }>();
      for (const lr of lRows ?? []) {
        if (lr.liked_at) likedAtById.set(lr.id, lr.liked_at);
      }
    }
    const items = tracks.map((t) => {
      const dates = [likedAtById.get(t.id), t.added_at, t.last_played_at].filter(Boolean) as string[];
      const freshest = dates.sort().pop() || t.added_at || '';
      const elapsed = freshest ? Math.floor(Math.max(0, now - new Date(freshest).getTime()) / 86400000) : 0;
      const protectedItem = t.liked || t.source === 'import';
      return {
        ...t,
        days_left: protectedItem ? null : Math.max(0, radarDays - elapsed),
      };
    });

    return c.json({
      playlist_id: radarId,
      tracks: items,
      artists,
      radar_days: radarDays,
    });
  });

  app.post('/api/radar/check', async (c) => {
    const job = await runRadarCheck(c.env.DB);
    return c.json({ job });
  });

  app.post('/api/radar/retention', async (c) => {
    const res = await runRadarRetention(c.env.DB, c.env.MEDIA);
    return c.json(res);
  });
}
