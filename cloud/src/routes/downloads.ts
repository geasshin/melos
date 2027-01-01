import type { App } from '../env';
import { HttpError } from '../env';
import { findExistingTrack, getPlaylistRow, getTrack } from '../db';
import { getAlbum } from '../deezer';
import { nameKey, nowIso } from '../util';
import { addTracksToPlaylist } from './playlists';

function unwrapImageUrl(raw: unknown): string | null {
  const value = String(raw ?? '').trim();
  if (!value) return null;
  try {
    const parsed = value.startsWith('/') ? new URL(value, 'https://local.invalid') : new URL(value);
    if (parsed.pathname === '/api/image') {
      const inner = parsed.searchParams.get('u');
      if (inner && inner.trim()) return inner.trim();
    }
  } catch {
    return value;
  }
  return value;
}

const ACTIVE = ['queued', 'searching', 'downloading', 'processing'];
const FINISHED = new Set(['done', 'error', 'cancelled']);
const CANCELLABLE = new Set(['queued', 'choice', 'searching']);
const CLEARABLE: Record<string, string[]> = {
  done: ['done'],
  failed: ['error', 'cancelled'],
  all: ['done', 'error', 'cancelled'],
};

async function downloadJson(db: D1Database, r: Record<string, unknown>) {
  const track = typeof r.track_id === 'number' ? await getTrack(db, r.track_id) : null;
  let candidates: unknown[] = [];
  if (typeof r.candidates === 'string' && r.candidates) {
    try {
      const parsed = JSON.parse(r.candidates);
      if (Array.isArray(parsed)) candidates = parsed;
    } catch {
      candidates = [];
    }
  }
  return {
    id: r.id,
    status: r.status,
    source: r.source,
    query: r.query ?? null,
    title: r.title ?? null,
    artist: r.artist ?? null,
    album: r.album ?? null,
    video_id: r.video_id ?? null,
    isrc: r.isrc ?? null,
    duration: r.duration ?? null,
    ref_duration: r.ref_duration ?? null,
    track_no: r.track_no ?? null,
    disc_no: r.disc_no ?? null,
    year: r.year ?? null,
    thumbnail: r.thumbnail ?? null,
    progress: Number(r.progress ?? 0),
    error: r.error ?? null,
    track_id: r.track_id ?? null,
    track,
    playlist_id: r.playlist_id ?? null,
    liked: r.liked === null || r.liked === undefined ? null : Boolean(r.liked),
    candidates: r.status === 'choice' ? candidates : [],
    created_at: r.created_at,
    updated_at: r.updated_at,
  };
}

async function queueBatch(
  db: D1Database,
  source: 'spotify' | 'album',
  items: Record<string, unknown>[],
  playlistName?: string | null,
  playlistId?: number | null
) {
  let pid: number | null = null;
  const cleanPlName = String(playlistName || '').trim();
  if (cleanPlName) {
    const ts = nowIso();
    const res = await db
      .prepare("INSERT INTO playlists (name, kind, created_at, updated_at) VALUES (?, 'user', ?, ?)")
      .bind(cleanPlName.slice(0, 120), ts, ts)
      .run();
    pid = Number(res.meta.last_row_id);
  } else if (playlistId !== null && playlistId !== undefined) {
    const row = await getPlaylistRow(db, Number(playlistId));
    if (!row) throw new HttpError(404, 'Playlist introuvable.', 'playlist_not_found');
    pid = Number(playlistId);
  }

  const statuses = [...ACTIVE, 'choice'];
  const marks = statuses.map(() => '?').join(',');
  const { results: pendingRows } = await db
    .prepare(`SELECT isrc, title, artist FROM downloads WHERE status IN (${marks})`)
    .bind(...statuses)
    .all<{ isrc: string | null; title: string | null; artist: string | null }>();
  const pendingIsrcs = new Set<string>();
  const pendingPairs = new Set<string>();
  for (const r of pendingRows ?? []) {
    if (r.isrc) pendingIsrcs.add(r.isrc.trim().toUpperCase());
    const tk = nameKey(r.title);
    const ak = nameKey(r.artist);
    if (tk && ak) pendingPairs.add(`${tk}|${ak}`);
  }

  let queued = 0;
  let already = 0;
  let pending = 0;
  const downloadIds: number[] = [];
  const ts = nowIso();

  for (const item of items) {
    const title = String(item?.title || '').trim();
    if (!title) continue;
    const artist = item?.artist ? String(item.artist).trim() : null;
    const album = item?.album ? String(item.album).trim() : null;
    const isrc = item?.isrc ? String(item.isrc).trim().toUpperCase() : null;
    const duration = typeof item?.duration === 'number' ? item.duration : null;

    const existing = await findExistingTrack(db, { isrc, title, artist });
    if (existing) {
      already += 1;
      await db.prepare('UPDATE tracks SET liked = 1, liked_at = COALESCE(liked_at, ?), removed_at = NULL WHERE id = ?').bind(ts, existing).run();
      if (source === 'album') {
        const tRow = await db.prepare('SELECT album_id FROM tracks WHERE id = ?').bind(existing).first<{ album_id: number | null }>();
        if (tRow?.album_id) {
          await db.prepare('UPDATE albums SET liked = 1, liked_at = COALESCE(liked_at, ?) WHERE id = ?').bind(ts, tRow.album_id).run();
        }
      }
      if (pid) await addTracksToPlaylist(db, pid, [existing], true);
      continue;
    }

    const pair = `${nameKey(title)}|${nameKey(artist)}`;
    if ((isrc && pendingIsrcs.has(isrc)) || (pair !== '|' && pendingPairs.has(pair))) {
      pending += 1;
      continue;
    }

    const res = await db
      .prepare(
        `INSERT INTO downloads (status, source, title, artist, album, duration, ref_duration, isrc, track_no, disc_no, year, thumbnail, playlist_id, liked, progress, attempts, created_at, updated_at)
         VALUES ('queued', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 0, 0, ?, ?)`
      )
      .bind(
        source,
        title,
        artist,
        album,
        duration,
        duration,
        isrc,
        item?.track_no ?? null,
        item?.disc_no ?? null,
        item?.year ?? null,
        item?.thumbnail ?? null,
        pid,
        ts,
        ts
      )
      .run();
    downloadIds.push(Number(res.meta.last_row_id));
    if (isrc) pendingIsrcs.add(isrc);
    if (pair !== '|') pendingPairs.add(pair);
    queued += 1;
  }

  return {
    playlist_id: pid,
    queued,
    already_in_library: already,
    already_queued: pending,
    download_ids: downloadIds,
  };
}

export function registerDownloadRoutes(app: App) {
  app.post('/api/downloads', async (c) => {
    const data = await c.req.json().catch(() => ({}));
    const videoId = data?.video_id ? String(data.video_id).trim() : null;
    const query = data?.query ? String(data.query).trim() : null;
    const title = data?.title ? String(data.title).trim() : query;
    if (!videoId && !query && !title) {
      throw new HttpError(422, 'Il manque la vidéo ou la recherche.', 'video_required');
    }
    const artist = data?.artist ? String(data.artist).trim() : null;
    const album = data?.album ? String(data.album).trim() : null;
    const duration = typeof data?.duration === 'number' ? data.duration : null;
    const isrc = data?.isrc ? String(data.isrc).trim().toUpperCase() : null;
    const thumbnail = unwrapImageUrl(data?.thumbnail);
    const playlistId = data?.playlist_id !== undefined && data?.playlist_id !== null ? Number(data.playlist_id) : null;
    const like = typeof data?.like === 'boolean' ? data.like : null;

    if (playlistId !== null) {
      const pl = await getPlaylistRow(c.env.DB, playlistId);
      if (!pl) throw new HttpError(404, 'Playlist introuvable.', 'playlist_not_found');
    }

    const existing = await findExistingTrack(c.env.DB, { video_id: videoId, isrc, title, artist });
    const ts = nowIso();
    if (existing) {
      if (playlistId) await addTracksToPlaylist(c.env.DB, playlistId, [existing], true);
      if (like === true) {
        await c.env.DB.prepare('UPDATE tracks SET liked = 1, liked_at = COALESCE(liked_at, ?), removed_at = NULL WHERE id = ?')
          .bind(ts, existing)
          .run();
      }
      const res = await c.env.DB.prepare(
        `INSERT INTO downloads (status, source, query, video_id, title, artist, album, duration, ref_duration, isrc, thumbnail, playlist_id, track_id, liked, progress, attempts, created_at, updated_at)
         VALUES ('done', 'search', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 0, ?, ?)`
      )
        .bind(query, videoId, title, artist, album, duration, duration, isrc, thumbnail, playlistId, existing, like === null ? null : like ? 1 : 0, ts, ts)
        .run();
      const row = await c.env.DB.prepare('SELECT * FROM downloads WHERE id = ?').bind(res.meta.last_row_id).first();
      return c.json({ download: await downloadJson(c.env.DB, row as Record<string, unknown>) });
    }

    const res = await c.env.DB.prepare(
      `INSERT INTO downloads (status, source, query, video_id, title, artist, album, duration, ref_duration, isrc, thumbnail, playlist_id, liked, progress, attempts, created_at, updated_at)
       VALUES ('queued', 'search', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?)`
    )
      .bind(query || `${title} ${artist || ''}`.trim(), videoId, title, artist, album, duration, duration, isrc, thumbnail, playlistId, like === null ? null : like ? 1 : 0, ts, ts)
      .run();
    const row = await c.env.DB.prepare('SELECT * FROM downloads WHERE id = ?').bind(res.meta.last_row_id).first();
    return c.json({ download: await downloadJson(c.env.DB, row as Record<string, unknown>) });
  });

  app.post('/api/downloads/batch', async (c) => {
    const data = await c.req.json().catch(() => ({}));
    const source = data?.source === 'album' ? 'album' : data?.source === 'spotify' || !data?.source ? 'spotify' : null;
    if (!source) throw new HttpError(422, 'Source de lot inconnue.', 'source_invalid');
    const items = Array.isArray(data?.items) ? data.items : null;
    if (!items) throw new HttpError(422, 'items doit être une liste.', 'items_invalid');
    if (!items.length) throw new HttpError(422, 'Aucun morceau à télécharger.', 'items_empty');
    if (items.length > 2000) throw new HttpError(422, 'Un lot ne peut pas dépasser 2000 morceaux.', 'batch_too_large');
    return c.json(await queueBatch(c.env.DB, source, items, data?.playlist_name, data?.playlist_id));
  });

  app.post('/api/albums/download', async (c) => {
    const data = await c.req.json().catch(() => ({}));
    const albumId = Number(data?.deezer_album_id);
    if (!Number.isInteger(albumId) || albumId <= 0) {
      throw new HttpError(422, 'Identifiant d’album invalide.', 'album_id_invalid');
    }
    const album = await getAlbum(albumId);
    if (!album) throw new HttpError(502, 'Le catalogue ne répond pas. Réessaie plus tard.', 'deezer_unavailable');
    const tracks = album.tracks ?? [];
    if (!tracks.length) throw new HttpError(422, 'Cet album ne contient aucun morceau.', 'album_empty');
    const year = album.release_date && /^\d{4}/.test(album.release_date) ? Number(album.release_date.slice(0, 4)) : null;
    const items = tracks.map((t) => ({
      title: t.title,
      artist: t.artist || album.artist,
      album: album.title || t.album,
      duration: t.duration,
      isrc: t.isrc,
      track_no: t.track_position,
      disc_no: t.disk_number,
      year,
      thumbnail: album.cover,
    }));
    return c.json(await queueBatch(c.env.DB, 'album', items, data?.playlist_name));
  });

  app.get('/api/downloads', async (c) => {
    const scope = c.req.query('scope') || 'active';
    const db = c.env.DB;
    const activeMarks = ACTIVE.map(() => '?').join(',');
    let rows: Record<string, unknown>[] = [];
    let failed: unknown[] = [];
    let choices: unknown[] = [];
    let failedTotal = 0;

    if (scope === 'recent') {
      rows = ((await db.prepare('SELECT * FROM downloads ORDER BY id DESC LIMIT 50').all()).results ?? []) as Record<string, unknown>[];
      const fRows = ((await db.prepare("SELECT * FROM downloads WHERE status IN ('error', 'cancelled') ORDER BY updated_at DESC, id DESC LIMIT 300").all()).results ?? []) as Record<string, unknown>[];
      const cRows = ((await db.prepare("SELECT * FROM downloads WHERE status = 'choice' ORDER BY id DESC LIMIT 100").all()).results ?? []) as Record<string, unknown>[];
      failed = await Promise.all(fRows.map((r) => downloadJson(db, r)));
      choices = await Promise.all(cRows.map((r) => downloadJson(db, r)));
      const ft = await db.prepare("SELECT COUNT(*) AS n FROM downloads WHERE status IN ('error', 'cancelled')").first<{ n: number }>();
      failedTotal = Number(ft?.n ?? 0);
    } else {
      const st = [...ACTIVE, 'choice'];
      const marks = st.map(() => '?').join(',');
      rows = ((await db.prepare(`SELECT * FROM downloads WHERE status IN (${marks}) ORDER BY id`).bind(...st).all()).results ?? []) as Record<string, unknown>[];
    }

    const items = await Promise.all(rows.map((r) => downloadJson(db, r)));
    const aCnt = await db.prepare(`SELECT COUNT(*) AS n FROM downloads WHERE status IN (${activeMarks})`).bind(...ACTIVE).first<{ n: number }>();
    const cCnt = await db.prepare("SELECT COUNT(*) AS n FROM downloads WHERE status = 'choice'").first<{ n: number }>();
    const eCnt = await db.prepare("SELECT COUNT(*) AS n FROM downloads WHERE status = 'error'").first<{ n: number }>();

    const payload: Record<string, unknown> = {
      items,
      active: Number(aCnt?.n ?? 0),
      choice: Number(cCnt?.n ?? 0),
      errors: Number(eCnt?.n ?? 0),
      paused_until: null,
    };
    if (scope === 'recent') {
      payload.failed = failed;
      payload.failed_total = failedTotal;
      payload.choices = choices;
    }
    return c.json(payload);
  });

  app.get('/api/downloads/:id', async (c) => {
    const did = Number(c.req.param('id'));
    const row = await c.env.DB.prepare('SELECT * FROM downloads WHERE id = ?').bind(did).first();
    if (!row) throw new HttpError(404, 'Téléchargement introuvable.', 'download_not_found');
    return c.json({ download: await downloadJson(c.env.DB, row as Record<string, unknown>) });
  });

  app.post('/api/downloads/:id/choose', async (c) => {
    const did = Number(c.req.param('id'));
    const body = await c.req.json().catch(() => ({}));
    const videoId = String(body?.video_id || '').trim();
    if (!videoId) throw new HttpError(422, 'Choisis une vidéo.', 'video_required');
    const row = await c.env.DB.prepare('SELECT status FROM downloads WHERE id = ?').bind(did).first<{ status: string }>();
    if (!row) throw new HttpError(404, 'Téléchargement introuvable.', 'download_not_found');
    if (row.status !== 'choice') throw new HttpError(409, 'Ce téléchargement n’attend pas de choix.', 'not_choosing');
    await c.env.DB.prepare(
      "UPDATE downloads SET status = 'queued', video_id = ?, error = NULL, progress = 0, candidates = NULL, updated_at = ? WHERE id = ?"
    )
      .bind(videoId, nowIso(), did)
      .run();
    const updated = await c.env.DB.prepare('SELECT * FROM downloads WHERE id = ?').bind(did).first();
    return c.json({ download: await downloadJson(c.env.DB, updated as Record<string, unknown>) });
  });

  app.post('/api/downloads/:id/retry', async (c) => {
    const did = Number(c.req.param('id'));
    const row = await c.env.DB.prepare('SELECT status FROM downloads WHERE id = ?').bind(did).first<{ status: string }>();
    if (!row) throw new HttpError(404, 'Téléchargement introuvable.', 'download_not_found');
    if (row.status !== 'error' && row.status !== 'cancelled') {
      throw new HttpError(409, 'Ce téléchargement n’a pas échoué.', 'not_failed');
    }
    await c.env.DB.prepare("UPDATE downloads SET status = 'queued', error = NULL, progress = 0, updated_at = ? WHERE id = ?")
      .bind(nowIso(), did)
      .run();
    const updated = await c.env.DB.prepare('SELECT * FROM downloads WHERE id = ?').bind(did).first();
    return c.json({ download: await downloadJson(c.env.DB, updated as Record<string, unknown>) });
  });

  app.delete('/api/downloads/:id', async (c) => {
    const did = Number(c.req.param('id'));
    const row = await c.env.DB.prepare('SELECT status FROM downloads WHERE id = ?').bind(did).first<{ status: string }>();
    if (!row) throw new HttpError(404, 'Téléchargement introuvable.', 'download_not_found');
    if (CANCELLABLE.has(row.status)) {
      await c.env.DB.prepare("UPDATE downloads SET status = 'cancelled', updated_at = ? WHERE id = ?").bind(nowIso(), did).run();
      return c.json({ cancelled: true, deleted: false });
    }
    if (FINISHED.has(row.status)) {
      await c.env.DB.prepare('DELETE FROM downloads WHERE id = ?').bind(did).run();
      return c.json({ cancelled: false, deleted: true });
    }
    throw new HttpError(409, 'Un téléchargement en cours ne peut pas être annulé.', 'download_running');
  });

  app.post('/api/downloads/clear', async (c) => {
    const status = (c.req.query('status') || 'done').trim() || 'done';
    const statuses = CLEARABLE[status];
    if (!statuses) throw new HttpError(422, 'Portée d’effacement inconnue.', 'clear_status_invalid');
    const marks = statuses.map(() => '?').join(',');
    const res = await c.env.DB.prepare(`DELETE FROM downloads WHERE status IN (${marks})`).bind(...statuses).run();
    return c.json({ cleared: Number(res.meta?.changes ?? 0) });
  });

  app.post('/api/downloads/resume', (c) => c.json({ paused_until: null }));
}
