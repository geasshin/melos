import type { App } from '../env';
import { HttpError } from '../env';
import {
  getPlaylistRow,
  getTracks,
  listPlaylists,
  playlistJson,
  playlistTrackIds,
} from '../db';
import { MAX_UPLOAD_BYTES, mimeToExt, nowIso, sha1Hex, sniffImageMime } from '../util';

const MAX_NAME = 120;

function cleanName(name: unknown): string {
  const text = String(name ?? '').trim();
  if (!text) throw new HttpError(422, 'Donne un nom à la playlist.', 'name_required');
  return text.slice(0, MAX_NAME);
}

async function requireEditable(db: D1Database, playlistId: number) {
  const row = await getPlaylistRow(db, playlistId);
  if (!row) throw new HttpError(404, 'Playlist introuvable.', 'playlist_not_found');
  if (row.kind !== 'user') {
    throw new HttpError(409, 'Cette playlist est gérée par Melos.', 'playlist_locked');
  }
  return row;
}

export async function saveUploadedCoverToR2(media: R2Bucket, data: Uint8Array): Promise<string> {
  if (!data.byteLength) throw new HttpError(422, 'Aucune image reçue.', 'image_missing');
  if (data.byteLength > MAX_UPLOAD_BYTES) {
    throw new HttpError(413, 'L’image est trop lourde (8 Mo au maximum).', 'image_too_large');
  }
  const mime = sniffImageMime(data);
  if (!mime) throw new HttpError(422, 'Ce fichier n’est pas une image (JPEG, PNG ou WebP).', 'image_invalid');
  const digest = (await sha1Hex(data)).slice(0, 20);
  const name = `${digest}${mimeToExt(mime)}`;
  await media.put(`covers/${name}`, data, {
    httpMetadata: { contentType: mime, cacheControl: 'private, max-age=31536000, immutable' },
  });
  return name;
}

export async function addTracksToPlaylist(
  db: D1Database,
  playlistId: number,
  trackIds: number[],
  internal = false
): Promise<number> {
  const row = await getPlaylistRow(db, playlistId);
  if (!row) throw new HttpError(404, 'Playlist introuvable.', 'playlist_not_found');
  if (!internal && row.kind !== 'user') {
    throw new HttpError(409, 'Cette playlist est gérée par Melos.', 'playlist_locked');
  }
  const maxRow = await db
    .prepare('SELECT COALESCE(MAX(position), -1) AS p FROM playlist_tracks WHERE playlist_id = ?')
    .bind(playlistId)
    .first<{ p: number }>();
  let pos = Number(maxRow?.p ?? -1);
  let added = 0;
  const ts = nowIso();
  for (const raw of trackIds) {
    const tid = Number(raw);
    if (!Number.isInteger(tid) || tid <= 0) continue;
    const exists = await db.prepare('SELECT 1 FROM tracks WHERE id = ?').bind(tid).first();
    if (!exists) continue;
    const res = await db
      .prepare('INSERT OR IGNORE INTO playlist_tracks (playlist_id, track_id, position, added_at) VALUES (?, ?, ?, ?)')
      .bind(playlistId, tid, pos + 1, ts)
      .run();
    if ((res.meta?.changes ?? 0) > 0) {
      pos += 1;
      added += 1;
    }
  }
  if (added > 0) {
    await db.prepare('UPDATE playlists SET updated_at = ? WHERE id = ?').bind(ts, playlistId).run();
  }
  return added;
}

export function registerPlaylistRoutes(app: App) {
  app.get('/api/playlists', async (c) => {
    const includeRadar = c.req.query('radar') !== '0';
    const items = await listPlaylists(c.env.DB, includeRadar);
    return c.json({ items });
  });

  app.post('/api/playlists', async (c) => {
    const body = await c.req.json().catch(() => ({}));
    const name = cleanName(body?.name);
    const description = body?.description ? String(body.description).trim() || null : null;
    const trackIds = Array.isArray(body?.track_ids) ? body.track_ids : [];
    const ts = nowIso();
    const res = await c.env.DB.prepare(
      "INSERT INTO playlists (name, kind, description, created_at, updated_at) VALUES (?, 'user', ?, ?, ?)"
    )
      .bind(name, description, ts, ts)
      .run();
    const pid = Number(res.meta.last_row_id);
    if (trackIds.length) {
      await addTracksToPlaylist(c.env.DB, pid, trackIds, true);
    }
    const row = await getPlaylistRow(c.env.DB, pid);
    return c.json({ playlist: await playlistJson(c.env.DB, row!) }, 201);
  });

  app.get('/api/playlists/:id', async (c) => {
    const rawId = c.req.param('id');
    if (!/^\d+$/.test(rawId)) throw new HttpError(404, 'Playlist introuvable.', 'playlist_not_found');
    const pid = Number(rawId);
    const row = await getPlaylistRow(c.env.DB, pid);
    if (!row) throw new HttpError(404, 'Playlist introuvable.', 'playlist_not_found');
    const ids = await playlistTrackIds(c.env.DB, pid);
    const tracks = await getTracks(c.env.DB, ids);
    return c.json({ playlist: await playlistJson(c.env.DB, row), tracks });
  });

  app.patch('/api/playlists/:id', async (c) => {
    const rawId = c.req.param('id');
    if (!/^\d+$/.test(rawId)) throw new HttpError(404, 'Playlist introuvable.', 'playlist_not_found');
    const pid = Number(rawId);
    await requireEditable(c.env.DB, pid);
    const body = await c.req.json().catch(() => ({}));
    const name = cleanName(body?.name);
    await c.env.DB.prepare('UPDATE playlists SET name = ?, updated_at = ? WHERE id = ?')
      .bind(name, nowIso(), pid)
      .run();
    const row = await getPlaylistRow(c.env.DB, pid);
    return c.json({ playlist: await playlistJson(c.env.DB, row!) });
  });

  app.delete('/api/playlists/:id', async (c) => {
    const rawId = c.req.param('id');
    if (!/^\d+$/.test(rawId)) throw new HttpError(404, 'Playlist introuvable.', 'playlist_not_found');
    const pid = Number(rawId);
    await requireEditable(c.env.DB, pid);
    await c.env.DB.prepare('DELETE FROM playlists WHERE id = ?').bind(pid).run();
    return c.json({ deleted: true });
  });

  app.post('/api/playlists/:id/tracks', async (c) => {
    const rawId = c.req.param('id');
    if (!/^\d+$/.test(rawId)) throw new HttpError(404, 'Playlist introuvable.', 'playlist_not_found');
    const pid = Number(rawId);
    const body = await c.req.json().catch(() => ({}));
    const ids = Array.isArray(body?.track_ids) ? body.track_ids : [];
    const added = await addTracksToPlaylist(c.env.DB, pid, ids);
    const row = await getPlaylistRow(c.env.DB, pid);
    return c.json({ added, playlist: await playlistJson(c.env.DB, row!) });
  });

  app.delete('/api/playlists/:id/tracks/:trackId', async (c) => {
    const rawPid = c.req.param('id');
    const rawTid = c.req.param('trackId');
    if (!/^\d+$/.test(rawPid) || !/^\d+$/.test(rawTid)) {
      throw new HttpError(404, 'Playlist introuvable.', 'playlist_not_found');
    }
    const pid = Number(rawPid);
    const tid = Number(rawTid);
    await requireEditable(c.env.DB, pid);
    const res = await c.env.DB.prepare('DELETE FROM playlist_tracks WHERE playlist_id = ? AND track_id = ?')
      .bind(pid, tid)
      .run();
    if ((res.meta?.changes ?? 0) > 0) {
      const { results } = await c.env.DB.prepare(
        'SELECT track_id FROM playlist_tracks WHERE playlist_id = ? ORDER BY position'
      )
        .bind(pid)
        .all<{ track_id: number }>();
      const stmts = (results ?? []).map((r, i) =>
        c.env.DB.prepare('UPDATE playlist_tracks SET position = ? WHERE playlist_id = ? AND track_id = ?').bind(
          i,
          pid,
          r.track_id
        )
      );
      if (stmts.length) await c.env.DB.batch(stmts);
      await c.env.DB.prepare('UPDATE playlists SET updated_at = ? WHERE id = ?').bind(nowIso(), pid).run();
    }
    const row = await getPlaylistRow(c.env.DB, pid);
    return c.json({ removed: (res.meta?.changes ?? 0) > 0, playlist: await playlistJson(c.env.DB, row!) });
  });

  app.put('/api/playlists/:id/order', async (c) => {
    const rawPid = c.req.param('id');
    if (!/^\d+$/.test(rawPid)) throw new HttpError(404, 'Playlist introuvable.', 'playlist_not_found');
    const pid = Number(rawPid);
    await requireEditable(c.env.DB, pid);
    const body = await c.req.json().catch(() => ({}));
    const rawIds = Array.isArray(body?.track_ids) ? body.track_ids : null;
    if (!rawIds) {
      throw new HttpError(422, 'L’ordre envoyé ne correspond pas aux morceaux de la playlist.', 'order_mismatch');
    }
    const wanted = rawIds.map((v: unknown) => Number(v));
    const { results } = await c.env.DB.prepare(
      'SELECT track_id FROM playlist_tracks WHERE playlist_id = ? ORDER BY position'
    )
      .bind(pid)
      .all<{ track_id: number }>();
    const current = (results ?? []).map((r) => r.track_id);
    const sortedCur = [...current].sort((a, b) => a - b);
    const sortedWan = [...wanted].sort((a, b) => a - b);
    if (
      sortedCur.length !== sortedWan.length ||
      new Set(wanted).size !== wanted.length ||
      sortedCur.some((v, i) => v !== sortedWan[i])
    ) {
      throw new HttpError(422, 'L’ordre envoyé ne correspond pas aux morceaux de la playlist.', 'order_mismatch');
    }
    const stmts = wanted.map((tid: number, idx: number) =>
      c.env.DB.prepare('UPDATE playlist_tracks SET position = ? WHERE playlist_id = ? AND track_id = ?').bind(
        idx,
        pid,
        tid
      )
    );
    if (stmts.length) await c.env.DB.batch(stmts);
    await c.env.DB.prepare('UPDATE playlists SET updated_at = ? WHERE id = ?').bind(nowIso(), pid).run();
    return c.json({ ok: true });
  });

  app.post('/api/playlists/:id/image', async (c) => {
    const rawPid = c.req.param('id');
    if (!/^\d+$/.test(rawPid)) throw new HttpError(404, 'Playlist introuvable.', 'playlist_not_found');
    const pid = Number(rawPid);
    await requireEditable(c.env.DB, pid);
    const buf = new Uint8Array(await c.req.arrayBuffer());
    const name = await saveUploadedCoverToR2(c.env.MEDIA, buf);
    await c.env.DB.prepare('UPDATE playlists SET image = ?, updated_at = ? WHERE id = ?')
      .bind(name, nowIso(), pid)
      .run();
    const row = await getPlaylistRow(c.env.DB, pid);
    return c.json({ playlist: await playlistJson(c.env.DB, row!) });
  });

  app.delete('/api/playlists/:id/image', async (c) => {
    const rawPid = c.req.param('id');
    if (!/^\d+$/.test(rawPid)) throw new HttpError(404, 'Playlist introuvable.', 'playlist_not_found');
    const pid = Number(rawPid);
    await requireEditable(c.env.DB, pid);
    await c.env.DB.prepare('UPDATE playlists SET image = NULL, updated_at = ? WHERE id = ?')
      .bind(nowIso(), pid)
      .run();
    const row = await getPlaylistRow(c.env.DB, pid);
    return c.json({ playlist: await playlistJson(c.env.DB, row!) });
  });

  // Export M3U / CSV
  const csvCell = (v: unknown) => {
    const s = String(v ?? '').replace(/[\r\n]+/g, ' ');
    return /[",]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const safeFile = (name: string, ext: string) => {
    const base = name.replace(/[\\/:*?"<>|\x00-\x1f]/g, ' ').trim().slice(0, 80) || 'melos-export';
    return `${base}${ext}`;
  };

  app.get('/api/playlists/:id/export.m3u', async (c) => {
    const pid = Number(c.req.param('id'));
    const row = await getPlaylistRow(c.env.DB, pid);
    if (!row) throw new HttpError(404, 'Playlist introuvable.', 'playlist_not_found');
    const tracks = await getTracks(c.env.DB, await playlistTrackIds(c.env.DB, pid));
    const origin = new URL(c.req.url).origin;
    const lines = ['#EXTM3U'];
    for (const t of tracks) {
      const dur = t.duration ? Math.round(t.duration) : -1;
      lines.push(`#EXTINF:${dur},${t.artist_credit || t.artist || ''} - ${t.title}`);
      lines.push(`${origin}${t.stream}`);
    }
    return new Response(lines.join('\n') + '\n', {
      headers: {
        'Content-Type': 'audio/x-mpegurl; charset=utf-8',
        'Content-Disposition': `attachment; filename="${safeFile(String(row.name), '.m3u8')}"`,
      },
    });
  });

  app.get('/api/playlists/:id/export.csv', async (c) => {
    const pid = Number(c.req.param('id'));
    const row = await getPlaylistRow(c.env.DB, pid);
    if (!row) throw new HttpError(404, 'Playlist introuvable.', 'playlist_not_found');
    const tracks = await getTracks(c.env.DB, await playlistTrackIds(c.env.DB, pid));
    const lines = tracks.map((t) =>
      [t.title, t.artist_credit || t.artist, t.album, t.year ?? '', t.duration ? Math.round(t.duration) : '', t.stream]
        .map(csvCell)
        .join(',')
    );
    return new Response(lines.join('\r\n') + (lines.length ? '\r\n' : ''), {
      headers: {
        'Content-Type': 'text/csv; charset=utf-8',
        'Content-Disposition': `attachment; filename="${safeFile(String(row.name), '.csv')}"`,
      },
    });
  });

  app.get('/api/albums/:id/export.m3u', async (c) => {
    const aid = Number(c.req.param('id'));
    const al = await c.env.DB.prepare(
      'SELECT al.title, ar.name AS artist FROM albums al JOIN artists ar ON ar.id = al.artist_id WHERE al.id = ?'
    )
      .bind(aid)
      .first<{ title: string; artist: string }>();
    if (!al) throw new HttpError(404, 'Album introuvable.', 'album_not_found');
    const { results } = await c.env.DB.prepare(
      'SELECT id FROM tracks WHERE album_id = ? AND removed_at IS NULL ORDER BY COALESCE(disc_no,0), COALESCE(track_no,0), id'
    )
      .bind(aid)
      .all<{ id: number }>();
    const tracks = await getTracks(c.env.DB, (results ?? []).map((r) => r.id));
    const origin = new URL(c.req.url).origin;
    const lines = ['#EXTM3U'];
    for (const t of tracks) {
      const dur = t.duration ? Math.round(t.duration) : -1;
      lines.push(`#EXTINF:${dur},${t.artist_credit || t.artist || ''} - ${t.title}`);
      lines.push(`${origin}${t.stream}`);
    }
    return new Response(lines.join('\n') + '\n', {
      headers: {
        'Content-Type': 'audio/x-mpegurl; charset=utf-8',
        'Content-Disposition': `attachment; filename="${safeFile(`${al.artist} - ${al.title}`, '.m3u8')}"`,
      },
    });
  });
}
