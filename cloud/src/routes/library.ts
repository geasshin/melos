import type { App } from '../env';
import { HttpError } from '../env';
import {
  ALBUM_OF_ARTIST,
  ALBUM_SELECT,
  ARTIST_SELECT_LIBRARY,
  ARTIST_SELECT_WITHOUT_TRACKS,
  albumJson,
  artistJson,
  findExistingTrack,
  getTrack,
  LIBRARY_ARTIST_HAVING,
  TRACK_OF_ARTIST,
  TRACK_SELECT,
  trackJson,
  pruneOrphans,
} from '../db';
import { getAlbum, getArtistAlbums, getTopTracks, proxiedDeezerCover } from '../deezer';
import { ftsQuery, imageRawUrl, nameKey, nowIso } from '../util';

const SORT_TRACKS: Record<string, string> = {
  title: 't.title COLLATE NOCASE ASC, t.id ASC',
  artist: 'ar.name COLLATE NOCASE ASC, al.title COLLATE NOCASE ASC, COALESCE(t.disc_no, 0) ASC, COALESCE(t.track_no, 0) ASC, t.id ASC',
  album: 'al.title COLLATE NOCASE ASC, COALESCE(t.disc_no, 0) ASC, COALESCE(t.track_no, 0) ASC, t.id ASC',
  added: 't.added_at DESC, t.id DESC',
  plays: 't.play_count DESC, t.title COLLATE NOCASE ASC, t.id ASC',
};

const SORT_ALBUMS: Record<string, string> = {
  title: 'al.title COLLATE NOCASE ASC, al.id ASC',
  artist: 'ar.name COLLATE NOCASE ASC, COALESCE(al.year, 0) DESC, al.title COLLATE NOCASE ASC',
  year: 'COALESCE(al.year, 0) DESC, al.title COLLATE NOCASE ASC',
  added: 'MAX(t.added_at) DESC, al.id DESC',
};

const SORT_ARTISTS: Record<string, string> = {
  name: 'ar.name COLLATE NOCASE ASC, ar.id ASC',
  tracks: 'track_count DESC, ar.name COLLATE NOCASE ASC',
  added: 'COALESCE(MAX(t.added_at), ar.liked_at, ar.created_at) DESC, ar.id DESC',
};

export async function removeTrackFromDbAndR2(
  db: D1Database,
  media: R2Bucket,
  trackId: number,
  deleteFile: boolean
): Promise<{ deleted: boolean; file_deleted: boolean }> {
  const row = await db
    .prepare('SELECT id, r2_key, managed FROM tracks WHERE id = ?')
    .bind(trackId)
    .first<{ id: number; r2_key: string; managed: number }>();
  if (!row) return { deleted: false, file_deleted: false };
  let fileDeleted = false;
  if (deleteFile && row.managed && row.r2_key) {
    await media.delete(row.r2_key).catch(() => {});
    fileDeleted = true;
  }
  await db.prepare('UPDATE downloads SET track_id = NULL WHERE track_id = ?').bind(trackId).run();
  await db.prepare('DELETE FROM tracks WHERE id = ?').bind(trackId).run();
  await pruneOrphans(db);
  return { deleted: true, file_deleted: fileDeleted };
}

export function registerLibraryRoutes(app: App) {
  app.get('/api/tracks', async (c) => {
    const sortKey = c.req.query('sort') || 'title';
    const orderParam = c.req.query('order');
    const qRaw = (c.req.query('q') || '').trim();
    const artistRaw = c.req.query('artist');
    const limitRaw = c.req.query('limit');
    const offset = Math.max(0, Number(c.req.query('offset') || 0) || 0);
    const limit = limitRaw !== undefined ? Math.max(1, Math.min(5000, Number(limitRaw) || 100)) : null;

    let artistId: number | null = null;
    if (artistRaw !== undefined && artistRaw !== '') {
      if (!/^\d+$/.test(artistRaw)) {
        throw new HttpError(400, 'Identifiant d’artiste invalide.', 'artist_invalid');
      }
      artistId = Number(artistRaw);
    }

    const where: string[] = ['t.liked = 1', 't.removed_at IS NULL'];
    const params: unknown[] = [];
    let fromExtra = '';
    let order = SORT_TRACKS[sortKey] || SORT_TRACKS.title;
    if (orderParam === 'desc' && sortKey === 'title') order = 't.title COLLATE NOCASE DESC, t.id DESC';
    if (orderParam === 'asc' && sortKey === 'added') order = 't.added_at ASC, t.id ASC';

    if (artistId !== null) {
      where.push(TRACK_OF_ARTIST);
      params.push(artistId);
    }

    if (qRaw.length >= 2) {
      const fts = ftsQuery(qRaw);
      if (!fts) return c.json({ items: [], total: 0 });
      fromExtra = 'JOIN tracks_fts fts ON fts.rowid = t.id';
      where.push('tracks_fts MATCH ?');
      params.push(fts);
      order = 'bm25(tracks_fts), t.title COLLATE NOCASE ASC';
    } else if (qRaw.length === 1) {
      const like = `%${qRaw}%`;
      where.push('(t.title LIKE ? OR ar.name LIKE ? OR al.title LIKE ?)');
      params.push(like, like, like);
    }

    const whereSql = `WHERE ${where.join(' AND ')}`;
    let sql = `${TRACK_SELECT.replace('LEFT JOIN albums al ON al.id = t.album_id', `LEFT JOIN albums al ON al.id = t.album_id ${fromExtra}`)} ${whereSql} ORDER BY ${order}`;
    const qParams = [...params];
    if (limit !== null) {
      sql += ' LIMIT ? OFFSET ?';
      qParams.push(limit, offset);
    }
    const [countRow, listRes] = await Promise.all([
      c.env.DB.prepare(
        `SELECT COUNT(*) AS n FROM tracks t JOIN artists ar ON ar.id = t.artist_id LEFT JOIN albums al ON al.id = t.album_id ${fromExtra} ${whereSql}`
      )
        .bind(...params)
        .first<{ n: number }>(),
      c.env.DB.prepare(sql).bind(...qParams).all(),
    ]);
    const total = Number(countRow?.n ?? 0);
    return c.json({
      items: (listRes.results ?? []).map((r) => trackJson(r as Record<string, unknown>)),
      total,
    });
  });

  app.get('/api/tracks/:id', async (c) => {
    const rawId = c.req.param('id');
    if (!/^\d+$/.test(rawId)) throw new HttpError(404, 'Morceau introuvable.', 'track_not_found');
    const track = await getTrack(c.env.DB, Number(rawId));
    if (!track) throw new HttpError(404, 'Morceau introuvable.', 'track_not_found');
    return c.json({ track });
  });

  app.delete('/api/tracks/:id', async (c) => {
    const rawId = c.req.param('id');
    if (!/^\d+$/.test(rawId)) throw new HttpError(404, 'Morceau introuvable.', 'track_not_found');
    const deleteFile = ['1', 'true', 'yes', 'on'].includes((c.req.query('delete_file') || '0').toLowerCase());
    const result = await removeTrackFromDbAndR2(c.env.DB, c.env.MEDIA, Number(rawId), deleteFile);
    return c.json(result);
  });

  app.post('/api/tracks/delete', async (c) => {
    const body = await c.req.json().catch(() => ({}));
    const ids = Array.isArray(body?.ids) ? body.ids : [];
    if (!ids.length) throw new HttpError(422, 'Aucun morceau sélectionné.', 'no_tracks');
    const deleteFile = ['1', 'true', 'yes', 'on'].includes(String(body?.delete_file ?? '1').toLowerCase());
    let deleted = 0;
    let files = 0;
    for (const raw of ids.slice(0, 500)) {
      const id = Number(raw);
      if (!Number.isInteger(id) || id <= 0) continue;
      const r = await removeTrackFromDbAndR2(c.env.DB, c.env.MEDIA, id, deleteFile);
      if (r.deleted) deleted += 1;
      if (r.file_deleted) files += 1;
    }
    return c.json({ deleted, files });
  });

  app.post('/api/tracks/:id/like', async (c) => {
    const rawId = c.req.param('id');
    if (!/^\d+$/.test(rawId)) throw new HttpError(404, 'Morceau introuvable.', 'track_not_found');
    const trackId = Number(rawId);
    const body = await c.req.json().catch(() => ({}));
    if (typeof body?.liked !== 'boolean') {
      throw new HttpError(422, 'Indique si le morceau est aimé (liked: true ou false).', 'invalid_liked');
    }
    const existing = await c.env.DB.prepare('SELECT id, managed FROM tracks WHERE id = ?')
      .bind(trackId)
      .first<{ id: number; managed: number }>();
    if (!existing) throw new HttpError(404, 'Morceau introuvable.', 'track_not_found');
    const ts = nowIso();
    if (body.liked) {
      await c.env.DB.prepare('UPDATE tracks SET liked = 1, liked_at = ?, removed_at = NULL WHERE id = ?')
        .bind(ts, trackId)
        .run();
    } else {
      await c.env.DB.prepare('UPDATE tracks SET liked = 0, removed_at = ? WHERE id = ?')
        .bind(ts, trackId)
        .run();
    }
    const track = await getTrack(c.env.DB, trackId);
    return c.json({ track, can_delete_file: Boolean(existing.managed) });
  });

  app.post('/api/tracks/:id/mute', async (c) => {
    const rawId = c.req.param('id');
    if (!/^\d+$/.test(rawId)) throw new HttpError(404, 'Morceau introuvable.', 'track_not_found');
    const trackId = Number(rawId);
    const body = await c.req.json().catch(() => ({}));
    if (typeof body?.muted !== 'boolean') {
      throw new HttpError(422, 'Indique si le morceau est masqué (muted: true ou false).', 'invalid_muted');
    }
    const res = await c.env.DB.prepare('UPDATE tracks SET muted = ? WHERE id = ?')
      .bind(body.muted ? 1 : 0, trackId)
      .run();
    if ((res.meta?.changes ?? 0) === 0) {
      throw new HttpError(404, 'Morceau introuvable.', 'track_not_found');
    }
    const track = await getTrack(c.env.DB, trackId);
    return c.json({ track });
  });

  app.get('/api/liked', async (c) => {
    const { results } = await c.env.DB.prepare(
      `${TRACK_SELECT} WHERE t.liked = 1 AND t.removed_at IS NULL ORDER BY t.liked_at DESC, t.id DESC`
    ).all();
    return c.json({ items: (results ?? []).map((r) => trackJson(r as Record<string, unknown>)) });
  });

  app.get('/api/albums', async (c) => {
    const sortKey = c.req.query('sort') || 'added';
    const order = SORT_ALBUMS[sortKey] || SORT_ALBUMS.title;
    const { results } = await c.env.DB.prepare(
      `${ALBUM_SELECT} WHERE al.liked = 1 AND t.removed_at IS NULL GROUP BY al.id HAVING COUNT(t.id) > 0 ORDER BY ${order}`
    ).all();
    return c.json({ items: (results ?? []).map((r) => albumJson(r as Record<string, unknown>)) });
  });

  app.get('/api/albums/:id', async (c) => {
    const rawId = c.req.param('id');
    if (!/^\d+$/.test(rawId)) throw new HttpError(404, 'Album introuvable.', 'album_not_found');
    const albumId = Number(rawId);
    const alRow = await c.env.DB.prepare(`${ALBUM_SELECT} WHERE al.id = ? GROUP BY al.id`)
      .bind(albumId)
      .first();
    if (!alRow) throw new HttpError(404, 'Album introuvable.', 'album_not_found');
    const { results } = await c.env.DB.prepare(
      `${TRACK_SELECT} WHERE t.album_id = ? AND t.removed_at IS NULL ORDER BY COALESCE(t.disc_no, 0) ASC, COALESCE(t.track_no, 0) ASC, t.title COLLATE NOCASE ASC, t.id ASC`
    )
      .bind(albumId)
      .all();
    return c.json({
      album: albumJson(alRow as Record<string, unknown>),
      tracks: (results ?? []).map((r) => trackJson(r as Record<string, unknown>)),
    });
  });

  app.get('/api/albums/:id/tracklist', async (c) => {
    const rawId = c.req.param('id');
    if (!/^\d+$/.test(rawId)) throw new HttpError(404, 'Album introuvable.', 'album_not_found');
    const albumId = Number(rawId);
    const alRow = await c.env.DB.prepare(`${ALBUM_SELECT} WHERE al.id = ? GROUP BY al.id`)
      .bind(albumId)
      .first<Record<string, unknown>>();
    if (!alRow) throw new HttpError(404, 'Album introuvable.', 'album_not_found');
    const { results } = await c.env.DB.prepare(
      `${TRACK_SELECT} WHERE t.album_id = ? ORDER BY COALESCE(t.disc_no, 0) ASC, COALESCE(t.track_no, 0) ASC, t.title COLLATE NOCASE ASC, t.id ASC`
    )
      .bind(albumId)
      .all();
    const localTracks = (results ?? []).map((r) => trackJson(r as Record<string, unknown>));
    const album = albumJson(alRow);
    const deezerId = typeof alRow.deezer_id === 'number' ? alRow.deezer_id : null;

    if (deezerId) {
      const dz = await getAlbum(deezerId);
      if (dz && dz.tracks && dz.tracks.length) {
        const byIsrc = new Map<string, ReturnType<typeof trackJson>>();
        const byKey = new Map<string, ReturnType<typeof trackJson>>();
        for (const t of localTracks) {
          if (t.yt_id) {
            // keep map lightweight
          }
          byKey.set(nameKey(t.title), t);
        }
        const rows = [];
        for (const dt of dz.tracks) {
          const hit = (dt.isrc && byIsrc.get(dt.isrc.toUpperCase())) || byKey.get(nameKey(dt.title)) || null;
          const visible = hit && !hit.removed_at ? hit : null;
          rows.push({
            position: dt.track_position,
            disc: dt.disk_number || 1,
            title: dt.title,
            duration: dt.duration,
            deezer_id: dt.id,
            isrc: dt.isrc,
            track: visible,
            liked: visible ? visible.liked : false,
          });
        }
        return c.json({
          album,
          rows,
          present: rows.filter((r) => r.track).length,
          missing: rows.filter((r) => !r.track).length,
          source: 'deezer',
          deezer_id: deezerId,
        });
      }
    }

    const rows = localTracks
      .filter((t) => !t.removed_at)
      .map((t, idx) => ({
        position: t.track_no || idx + 1,
        disc: t.disc_no || 1,
        title: t.title,
        duration: t.duration,
        deezer_id: null,
        isrc: null,
        track: t,
        liked: t.liked,
      }));
    return c.json({
      album,
      rows,
      present: rows.length,
      missing: 0,
      source: 'library',
      deezer_id: deezerId,
    });
  });

  app.post('/api/albums/:id/like', async (c) => {
    const rawId = c.req.param('id');
    if (!/^\d+$/.test(rawId)) throw new HttpError(404, 'Album introuvable.', 'album_not_found');
    const albumId = Number(rawId);
    const body = await c.req.json().catch(() => ({}));
    if (typeof body?.liked !== 'boolean') {
      throw new HttpError(422, 'Indique si l’album est aimé.', 'liked_invalid');
    }
    const existing = await c.env.DB.prepare('SELECT id FROM albums WHERE id = ?').bind(albumId).first();
    if (!existing) throw new HttpError(404, 'Album introuvable.', 'album_not_found');
    const ts = nowIso();
    if (body.liked) {
      await c.env.DB.prepare('UPDATE albums SET liked = 1, liked_at = COALESCE(liked_at, ?) WHERE id = ?')
        .bind(ts, albumId)
        .run();
      await c.env.DB.prepare('UPDATE tracks SET liked = 1, liked_at = COALESCE(liked_at, ?), removed_at = NULL WHERE album_id = ?')
        .bind(ts, albumId)
        .run();
    } else {
      await c.env.DB.prepare('UPDATE albums SET liked = 0 WHERE id = ?').bind(albumId).run();
      await c.env.DB.prepare('UPDATE tracks SET liked = 0, removed_at = ? WHERE album_id = ? AND removed_at IS NULL')
        .bind(ts, albumId)
        .run();
    }
    const alRow = await c.env.DB.prepare(`${ALBUM_SELECT} WHERE al.id = ? GROUP BY al.id`)
      .bind(albumId)
      .first();
    return c.json({ album: alRow ? albumJson(alRow as Record<string, unknown>) : null });
  });

  app.delete('/api/albums/:id', async (c) => {
    const rawId = c.req.param('id');
    if (!/^\d+$/.test(rawId)) throw new HttpError(404, 'Album introuvable.', 'album_not_found');
    const albumId = Number(rawId);
    const deleteFile = ['1', 'true', 'yes', 'on'].includes((c.req.query('delete_file') || '0').toLowerCase());
    const { results } = await c.env.DB.prepare('SELECT id FROM tracks WHERE album_id = ?')
      .bind(albumId)
      .all<{ id: number }>();
    let deleted = 0;
    let files = 0;
    for (const r of results ?? []) {
      const res = await removeTrackFromDbAndR2(c.env.DB, c.env.MEDIA, r.id, deleteFile);
      if (res.deleted) deleted += 1;
      if (res.file_deleted) files += 1;
    }
    await c.env.DB.prepare('DELETE FROM albums WHERE id = ?').bind(albumId).run();
    await pruneOrphans(c.env.DB);
    return c.json({ deleted, files });
  });

  app.get('/api/artists', async (c) => {
    const sortKey = c.req.query('sort') || 'added';
    const order = SORT_ARTISTS[sortKey] || SORT_ARTISTS.name;
    const { results } = await c.env.DB.prepare(
      `${ARTIST_SELECT_LIBRARY} GROUP BY ar.id HAVING ${LIBRARY_ARTIST_HAVING} ORDER BY ${order}`
    ).all();
    return c.json({ items: (results ?? []).map((r) => artistJson(r as Record<string, unknown>)) });
  });

  app.get('/api/artists/:id', async (c) => {
    const rawId = c.req.param('id');
    if (!/^\d+$/.test(rawId)) throw new HttpError(404, 'Artiste introuvable.', 'artist_not_found');
    const artistId = Number(rawId);
    const arRow = await c.env.DB.prepare(
      `${ARTIST_SELECT_WITHOUT_TRACKS} WHERE ar.id = ? GROUP BY ar.id`
    )
      .bind(artistId)
      .first();
    if (!arRow) throw new HttpError(404, 'Artiste introuvable.', 'artist_not_found');

    const { results: trackRows } = await c.env.DB.prepare(
      `${TRACK_SELECT} WHERE ${TRACK_OF_ARTIST} AND t.removed_at IS NULL
       ORDER BY t.play_count DESC, t.liked DESC, t.added_at DESC LIMIT 10`
    )
      .bind(artistId)
      .all();

    const { results: albumRows } = await c.env.DB.prepare(
      `${ALBUM_SELECT} WHERE ${ALBUM_OF_ARTIST} AND t.removed_at IS NULL
       GROUP BY al.id HAVING COUNT(t.id) > 0
       ORDER BY COALESCE(al.year, 0) DESC, al.title COLLATE NOCASE ASC`
    )
      .bind(artistId, artistId)
      .all();

    const { results: singleRows } = await c.env.DB.prepare(
      `${TRACK_SELECT} WHERE t.artist_id = ? AND t.album_id IS NULL AND t.removed_at IS NULL
       ORDER BY t.added_at DESC, t.id DESC`
    )
      .bind(artistId)
      .all();

    const artist = artistJson(arRow as Record<string, unknown>);
    return c.json({
      artist,
      top_tracks: (trackRows ?? []).map((r) => trackJson(r as Record<string, unknown>)),
      albums: (albumRows ?? []).map((r) => albumJson(r as Record<string, unknown>)),
      singles: (singleRows ?? []).map((r) => trackJson(r as Record<string, unknown>)),
      track_count: artist.track_count,
    });
  });

  app.post('/api/artists/open', async (c) => {
    const body = await c.req.json().catch(() => ({}));
    const deezerId = typeof body?.deezer_id === 'number' ? body.deezer_id : null;
    const rawName = String(body?.name || '').trim();
    const picture = imageRawUrl(body?.picture);
    if (!deezerId && !rawName) {
      throw new HttpError(422, 'Nom ou identifiant d’artiste manquant.', 'artist_required');
    }
    let found: { id: number; deezer_id: number | null; image_url: string | null } | null = null;
    if (deezerId) {
      found = await c.env.DB.prepare('SELECT id, deezer_id, image_url FROM artists WHERE deezer_id = ? ORDER BY id LIMIT 1')
        .bind(deezerId)
        .first();
    }
    if (!found && rawName) {
      const key = nameKey(rawName);
      if (key) {
        found = await c.env.DB.prepare('SELECT id, deezer_id, image_url FROM artists WHERE name_key = ?')
          .bind(key)
          .first();
      }
    }
    if (found) {
      if ((deezerId && !found.deezer_id) || (picture && !found.image_url)) {
        await c.env.DB.prepare(
          'UPDATE artists SET deezer_id = COALESCE(deezer_id, ?), image_url = COALESCE(image_url, ?) WHERE id = ?'
        )
          .bind(deezerId, picture, found.id)
          .run();
      }
      return c.json({ artist_id: found.id });
    }
    const name = rawName || `Artiste ${deezerId}`;
    const key = nameKey(name) || `deezer_${deezerId}`;
    const res = await c.env.DB.prepare(
      'INSERT INTO artists (name, name_key, deezer_id, image_url, created_at) VALUES (?, ?, ?, ?, ?)'
    )
      .bind(name, key, deezerId, picture, nowIso())
      .run();
    return c.json({ artist_id: Number(res.meta.last_row_id) });
  });

  app.post('/api/artists/:id/like', async (c) => {
    const rawId = c.req.param('id');
    if (!/^\d+$/.test(rawId)) throw new HttpError(404, 'Artiste introuvable.', 'artist_not_found');
    const artistId = Number(rawId);
    const body = await c.req.json().catch(() => ({}));
    if (typeof body?.liked !== 'boolean') {
      throw new HttpError(422, 'Indique si l’artiste est aimé.', 'liked_invalid');
    }
    const existing = await c.env.DB.prepare('SELECT id, deezer_id FROM artists WHERE id = ?')
      .bind(artistId)
      .first<{ id: number; deezer_id: number | null }>();
    if (!existing) throw new HttpError(404, 'Artiste introuvable.', 'artist_not_found');
    if (body.liked) {
      const ts = nowIso();
      await c.env.DB.prepare('UPDATE artists SET liked = 1, liked_at = COALESCE(liked_at, ?) WHERE id = ?')
        .bind(ts, artistId)
        .run();
      if (existing.deezer_id) {
        const albums = await getArtistAlbums(existing.deezer_id, 20, 20);
        const latest = albums[0]?.release_date || null;
        if (latest) {
          await c.env.DB.prepare(
            'UPDATE artists SET radar_release_date = COALESCE(radar_release_date, ?), radar_checked_at = ? WHERE id = ?'
          )
            .bind(latest, ts, artistId)
            .run();
        }
      }
    } else {
      await c.env.DB.prepare(
        'UPDATE artists SET liked = 0, radar_release_date = NULL, radar_checked_at = NULL WHERE id = ?'
      )
        .bind(artistId)
        .run();
      await c.env.DB.prepare('DELETE FROM radar_releases WHERE artist_id = ?').bind(artistId).run();
    }
    const arRow = await c.env.DB.prepare(
      `${ARTIST_SELECT_WITHOUT_TRACKS} WHERE ar.id = ? GROUP BY ar.id`
    )
      .bind(artistId)
      .first();
    return c.json({ artist: arRow ? artistJson(arRow as Record<string, unknown>) : null });
  });

  app.get('/api/artists/:id/top', async (c) => {
    const rawId = c.req.param('id');
    if (!/^\d+$/.test(rawId)) throw new HttpError(404, 'Artiste introuvable.', 'artist_not_found');
    const artist = await c.env.DB.prepare('SELECT deezer_id FROM artists WHERE id = ?')
      .bind(Number(rawId))
      .first<{ deezer_id: number | null }>();
    if (!artist?.deezer_id) return c.json({ items: [] });
    const tops = await getTopTracks(artist.deezer_id, 10);
    const items = [];
    for (const t of tops) {
      const inLib = await findExistingTrack(c.env.DB, {
        isrc: t.isrc,
        title: t.title,
        artist: t.artist,
      });
      items.push({
        title: t.title,
        artist: t.artist,
        album: t.album,
        duration: t.duration,
        cover: proxiedDeezerCover(t.cover),
        deezer_id: t.id,
        isrc: t.isrc,
        preview: t.preview,
        in_library: inLib,
      });
    }
    return c.json({ items });
  });

  app.get('/api/artists/:id/discography', async (c) => {
    const rawId = c.req.param('id');
    if (!/^\d+$/.test(rawId)) throw new HttpError(404, 'Artiste introuvable.', 'artist_not_found');
    const artistId = Number(rawId);
    const artist = await c.env.DB.prepare('SELECT deezer_id FROM artists WHERE id = ?')
      .bind(artistId)
      .first<{ deezer_id: number | null }>();
    if (!artist?.deezer_id) return c.json({ items: [] });
    const albums = await getArtistAlbums(artist.deezer_id, 100, 500);
    const { results: localAlbums } = await c.env.DB.prepare(
      'SELECT id, title_key, deezer_id FROM albums WHERE ' + ALBUM_OF_ARTIST
    )
      .bind(artistId, artistId)
      .all<{ id: number; title_key: string; deezer_id: number | null }>();
    const byDz = new Map<number, number>();
    const byTitle = new Map<string, number>();
    for (const la of localAlbums ?? []) {
      if (la.deezer_id) byDz.set(la.deezer_id, la.id);
      byTitle.set(la.title_key, la.id);
    }
    return c.json({
      items: albums.map((a) => {
        const localId = (a.id !== null && byDz.get(a.id)) || byTitle.get(nameKey(a.title)) || null;
        return {
          ...a,
          cover: proxiedDeezerCover(a.cover),
          in_library: localId !== null,
          album_id: localId,
        };
      }),
    });
  });

  app.get('/api/deezer/albums/:deezer_id', async (c) => {
    const rawId = c.req.param('deezer_id');
    if (!/^\d+$/.test(rawId)) throw new HttpError(404, 'Cet album n’est pas au catalogue.', 'album_not_found');
    const data = await getAlbum(Number(rawId));
    if (!data) throw new HttpError(404, 'Cet album n’est pas au catalogue.', 'album_not_found');
    const tracks = [];
    const albumIds: number[] = [];
    for (const track of data.tracks ?? []) {
      const found = await findExistingTrack(c.env.DB, {
        isrc: track.isrc,
        title: track.title,
        artist: track.artist || data.artist,
      });
      let liked: boolean | null = null;
      if (found) {
        const row = await c.env.DB.prepare('SELECT album_id, liked FROM tracks WHERE id = ?')
          .bind(found)
          .first<{ album_id: number | null; liked: number }>();
        if (row) {
          liked = Boolean(row.liked);
          if (row.album_id !== null) albumIds.push(row.album_id);
        }
      }
      tracks.push({
        ...track,
        cover: proxiedDeezerCover(track.cover),
        in_library: found,
        liked,
      });
    }
    let libraryAlbumId: number | null = null;
    if (albumIds.length) {
      const counts = new Map<number, number>();
      for (const id of albumIds) counts.set(id, (counts.get(id) ?? 0) + 1);
      libraryAlbumId = [...counts.entries()].sort((a, b) => b[1] - a[1] || a[0] - b[0])[0][0];
    }
    let albumLiked = false;
    if (libraryAlbumId !== null) {
      const r = await c.env.DB.prepare('SELECT liked FROM albums WHERE id = ?')
        .bind(libraryAlbumId)
        .first<{ liked: number }>();
      albumLiked = Boolean(r?.liked);
    }
    let localArtistId: number | null = null;
    if (data.artist_id !== null) {
      const r = await c.env.DB.prepare('SELECT id FROM artists WHERE deezer_id = ? LIMIT 1')
        .bind(data.artist_id)
        .first<{ id: number }>();
      localArtistId = r?.id ?? null;
    }
    if (localArtistId === null && data.artist) {
      const r = await c.env.DB.prepare('SELECT id FROM artists WHERE name_key = ? LIMIT 1')
        .bind(nameKey(data.artist))
        .first<{ id: number }>();
      localArtistId = r?.id ?? null;
    }
    return c.json({
      album: {
        ...data,
        cover: proxiedDeezerCover(data.cover),
        tracks: null,
        in_library: libraryAlbumId !== null,
        library_album_id: libraryAlbumId,
        liked: albumLiked,
        local_artist_id: localArtistId,
      },
      tracks,
      missing: tracks.filter((t) => !t.in_library).length,
    });
  });

  // Cloud stubs for Mac-only filesystem routes
  app.get('/api/library/import', (c) => c.json({ job: null }));
  app.post('/api/library/import', () => {
    throw new HttpError(409, 'L’import de dossiers se fait depuis ton Mac avec Melos.', 'mac_only');
  });
  app.post('/api/library/adopt', () => {
    throw new HttpError(409, 'L’adoption de fichiers se fait depuis ton Mac.', 'mac_only');
  });
  app.get('/api/fs', () => {
    throw new HttpError(409, 'La navigation dans les fichiers est disponible sur le Mac uniquement.', 'mac_only');
  });
}
