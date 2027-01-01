import type { App } from '../env';
import { HttpError, quotaBytes } from '../env';
import { getSetting, setSetting, upsertAlbum, upsertArtist, usedMediaBytes } from '../db';
import { COVER_NAME_RE, nameKey, nowIso, R2_KEY_RE } from '../util';
import { addTracksToPlaylist } from './playlists';

export function registerSyncRoutes(app: App) {
  app.get('/api/sync/status', async (c) => {
    const quota = quotaBytes(c.env);
    const storage = await usedMediaBytes(c.env.DB);
    const queuedRow = await c.env.DB.prepare("SELECT COUNT(*) AS n FROM downloads WHERE status = 'queued'").first<{ n: number }>();
    const agentLastSeen = await getSetting<string | null>(c.env.DB, 'agent_last_seen_at', null);
    return c.json({
      track_count: storage.count,
      used_bytes: storage.used,
      quota_bytes: quota,
      remaining_bytes: Math.max(0, quota - storage.used),
      queued_downloads: Number(queuedRow?.n ?? 0),
      agent_last_seen_at: agentLastSeen,
    });
  });

  app.post('/api/sync/heartbeat', async (c) => {
    const ts = nowIso();
    const staleCutoff = new Date(Date.now() - 10 * 60 * 1000).toISOString().replace(/\.\d{3}Z$/, 'Z');
    await c.env.DB.batch([
      c.env.DB.prepare(
        "UPDATE downloads SET status = 'queued', progress = 0, updated_at = ? WHERE status IN ('searching', 'downloading', 'processing') AND updated_at < ?"
      ).bind(ts, staleCutoff),
    ]);
    await setSetting(c.env.DB, 'agent_last_seen_at', ts);
    const { results: queued } = await c.env.DB.prepare(
      "SELECT * FROM downloads WHERE status = 'queued' ORDER BY CASE source WHEN 'search' THEN 0 WHEN 'album' THEN 1 WHEN 'spotify' THEN 2 ELSE 3 END, id LIMIT 20"
    ).all();
    return c.json({
      ok: true,
      agent_last_seen_at: ts,
      queued: queued ?? [],
    });
  });

  app.patch('/api/sync/downloads/:id', async (c) => {
    const did = Number(c.req.param('id'));
    const body = await c.req.json().catch(() => ({}));
    const sets: string[] = ['updated_at = ?'];
    const vals: unknown[] = [nowIso()];
    for (const col of ['status', 'video_id', 'error', 'title', 'artist', 'album', 'thumbnail']) {
      if (col in body) {
        sets.push(`${col} = ?`);
        vals.push(body[col] ?? null);
      }
    }
    if ('progress' in body) {
      sets.push('progress = ?');
      vals.push(Math.max(0, Math.min(1, Number(body.progress) || 0)));
    }
    if ('track_id' in body) {
      sets.push('track_id = ?');
      vals.push(body.track_id ?? null);
    }
    if ('candidates' in body) {
      sets.push('candidates = ?');
      vals.push(body.candidates ? JSON.stringify(body.candidates) : null);
    }
    await c.env.DB.prepare(`UPDATE downloads SET ${sets.join(', ')} WHERE id = ?`)
      .bind(...vals, did)
      .run();
    return c.json({ ok: true });
  });

  app.get('/api/sync/media/keys', async (c) => {
    const prefix = c.req.query('prefix') || '';
    const keys: string[] = [];
    let cursor: string | undefined = undefined;
    for (let i = 0; i < 20; i++) {
      const list = await c.env.MEDIA.list({ prefix, cursor, limit: 1000 });
      for (const obj of list.objects) keys.push(obj.key);
      if (!list.truncated) break;
      cursor = list.cursor;
    }
    return c.json({ keys, count: keys.length });
  });

  app.put('/api/sync/media/tracks/:key{.+}', async (c) => {
    const rawKey = c.req.param('key');
    if (!R2_KEY_RE.test(rawKey) || rawKey.includes('..')) {
      throw new HttpError(422, 'Clé de fichier invalide.', 'invalid_key');
    }
    const r2Key = rawKey.startsWith('tracks/') ? rawKey : `tracks/${rawKey}`;
    const len = Number(c.req.header('Content-Length') || 0);
    const quota = quotaBytes(c.env);
    const storage = await usedMediaBytes(c.env.DB);
    if (len > 0 && storage.used + len > quota) {
      throw new HttpError(
        507,
        `Plafond de sécurité R2 atteint (${Math.round(quota / 1e9 * 10) / 10} Go). Upload bloqué pour rester à 0 €.`,
        'quota_guard',
        { used_bytes: storage.used, quota_bytes: quota, incoming_bytes: len }
      );
    }
    const ct = c.req.header('Content-Type') || 'audio/mp4';
    const body = c.req.raw.body;
    if (!body) throw new HttpError(422, 'Corps audio vide.', 'empty_body');
    const obj = await c.env.MEDIA.put(r2Key, body, {
      httpMetadata: { contentType: ct, cacheControl: 'private, max-age=86400' },
    });
    return c.json({ ok: true, key: r2Key, size: obj.size, etag: obj.httpEtag });
  });

  app.put('/api/sync/media/covers/:name', async (c) => {
    const name = c.req.param('name');
    if (!COVER_NAME_RE.test(name)) {
      throw new HttpError(422, 'Nom de pochette invalide.', 'invalid_cover');
    }
    const ct = c.req.header('Content-Type') || 'image/jpeg';
    const body = new Uint8Array(await c.req.arrayBuffer());
    if (!body.byteLength) throw new HttpError(422, 'Image vide.', 'empty_body');
    const key = `covers/${name}`;
    const obj = await c.env.MEDIA.put(key, body, {
      httpMetadata: { contentType: ct, cacheControl: 'private, max-age=31536000, immutable' },
    });
    return c.json({ ok: true, key, size: obj.size });
  });

  app.post('/api/sync/tracks', async (c) => {
    const body = await c.req.json().catch(() => null);
    if (!body || !body.r2_key || !body.title) {
      throw new HttpError(422, 'Champs r2_key et title requis.', 'invalid_track');
    }
    const db = c.env.DB;
    const artistId = await upsertArtist(db, body.artist || 'Artiste inconnu');
    if (body.artist_deezer_id || body.artist_image_url) {
      await db
        .prepare('UPDATE artists SET deezer_id = COALESCE(deezer_id, ?), image_url = COALESCE(image_url, ?) WHERE id = ?')
        .bind(body.artist_deezer_id ?? null, body.artist_image_url ?? null, artistId)
        .run();
    }
    const albumArtistId = body.album_artist ? await upsertArtist(db, body.album_artist) : artistId;
    const albumId = body.album
      ? await upsertAlbum(db, body.album, albumArtistId, body.year ?? null, body.cover ?? null)
      : null;
    if (albumId && body.album_deezer_id) {
      await db.prepare('UPDATE albums SET deezer_id = COALESCE(deezer_id, ?) WHERE id = ?').bind(body.album_deezer_id, albumId).run();
    }
    if (albumId && body.like) {
      await db.prepare('UPDATE albums SET liked = 1, liked_at = COALESCE(liked_at, ?) WHERE id = ?').bind(nowIso(), albumId).run();
    }
    const ts = nowIso();
    const liked = body.liked === false ? 0 : body.liked === true || body.like === true ? 1 : 1;
    const r2Key = String(body.r2_key);

    await db
      .prepare(
        `INSERT INTO tracks (title, artist_id, artist_credit, album_id, track_no, disc_no, year, duration,
                             r2_key, sha256, size, mime, cover, source, managed, yt_id, isrc, deezer_id,
                             liked, liked_at, added_at, loudness, loudness_at)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?)
         ON CONFLICT(r2_key) DO UPDATE SET
           title = excluded.title, artist_id = excluded.artist_id, artist_credit = excluded.artist_credit,
           album_id = excluded.album_id, track_no = excluded.track_no, disc_no = excluded.disc_no,
           year = excluded.year, duration = excluded.duration, sha256 = excluded.sha256,
           size = excluded.size, mime = excluded.mime, cover = excluded.cover,
           yt_id = COALESCE(excluded.yt_id, tracks.yt_id), isrc = COALESCE(excluded.isrc, tracks.isrc),
           loudness = COALESCE(excluded.loudness, tracks.loudness),
           loudness_at = COALESCE(excluded.loudness_at, tracks.loudness_at),
           removed_at = NULL`
      )
      .bind(
        body.title,
        artistId,
        body.artist_credit || body.artist || null,
        albumId,
        body.track_no ?? null,
        body.disc_no ?? null,
        body.year ?? null,
        body.duration ?? null,
        r2Key,
        body.sha256 ?? null,
        body.size ?? null,
        body.mime || 'audio/mp4',
        body.cover ?? null,
        body.source || 'sync',
        body.yt_id ?? null,
        body.isrc ?? null,
        body.deezer_id ?? null,
        liked,
        liked ? body.liked_at || ts : null,
        body.added_at || ts,
        body.loudness ?? null,
        body.loudness !== undefined && body.loudness !== null ? ts : null
      )
      .run();

    const trackRow = await db.prepare('SELECT id FROM tracks WHERE r2_key = ?').bind(r2Key).first<{ id: number }>();
    const trackId = trackRow!.id;
    if (body.playlist_id) {
      await addTracksToPlaylist(db, Number(body.playlist_id), [trackId], true).catch(() => {});
    }
    if (body.download_id) {
      await db
        .prepare("UPDATE downloads SET status = 'done', progress = 1, track_id = ?, error = NULL, updated_at = ? WHERE id = ?")
        .bind(trackId, ts, Number(body.download_id))
        .run();
    }
    return c.json({ ok: true, track_id: trackId });
  });

  // Idempotent batch importer for initial migration from local melos.db
  app.post('/api/sync/import-db', async (c) => {
    const body = await c.req.json().catch(() => null);
    if (!body || typeof body !== 'object') {
      throw new HttpError(422, 'Charge JSON invalide.', 'invalid_payload');
    }
    const db = c.env.DB;
    const stmts: D1PreparedStatement[] = [];

    for (const a of Array.isArray(body.artists) ? body.artists : []) {
      stmts.push(
        db
          .prepare(
            `INSERT INTO artists (id, name, name_key, deezer_id, image_url, created_at, liked, liked_at, radar_release_date, radar_checked_at)
             VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
             ON CONFLICT(id) DO UPDATE SET
               name = excluded.name, name_key = excluded.name_key, deezer_id = excluded.deezer_id,
               image_url = excluded.image_url, liked = excluded.liked, liked_at = excluded.liked_at,
               radar_release_date = excluded.radar_release_date, radar_checked_at = excluded.radar_checked_at`
          )
          .bind(
            a.id,
            a.name,
            a.name_key || nameKey(a.name),
            a.deezer_id ?? null,
            a.image_url ?? null,
            a.created_at || nowIso(),
            a.liked ? 1 : 0,
            a.liked_at ?? null,
            a.radar_release_date ?? null,
            a.radar_checked_at ?? null
          )
      );
    }

    for (const al of Array.isArray(body.albums) ? body.albums : []) {
      stmts.push(
        db
          .prepare(
            `INSERT INTO albums (id, title, title_key, artist_id, year, cover, deezer_id, created_at, liked, liked_at, cover_locked, credits_checked_at)
             VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
             ON CONFLICT(id) DO UPDATE SET
               title = excluded.title, title_key = excluded.title_key, artist_id = excluded.artist_id,
               year = excluded.year, cover = excluded.cover, deezer_id = excluded.deezer_id,
               liked = excluded.liked, liked_at = excluded.liked_at, cover_locked = excluded.cover_locked,
               credits_checked_at = excluded.credits_checked_at`
          )
          .bind(
            al.id,
            al.title,
            al.title_key || nameKey(al.title),
            al.artist_id,
            al.year ?? null,
            al.cover ?? null,
            al.deezer_id ?? null,
            al.created_at || nowIso(),
            al.liked ? 1 : 0,
            al.liked_at ?? null,
            al.cover_locked ? 1 : 0,
            al.credits_checked_at ?? null
          )
      );
    }

    for (const cr of Array.isArray(body.album_credits) ? body.album_credits : []) {
      stmts.push(
        db
          .prepare(
            `INSERT OR REPLACE INTO album_credits (album_id, name, name_key, deezer_id, position)
             VALUES (?, ?, ?, ?, ?)`
          )
          .bind(cr.album_id, cr.name, cr.name_key || nameKey(cr.name), cr.deezer_id ?? null, cr.position ?? 0)
      );
    }

    for (const t of Array.isArray(body.tracks) ? body.tracks : []) {
      stmts.push(
        db
          .prepare(
            `INSERT INTO tracks (id, title, artist_id, artist_credit, album_id, track_no, disc_no, year, duration,
                                 r2_key, sha256, size, mime, cover, source, managed, yt_id, isrc, deezer_id,
                                 liked, liked_at, play_count, last_played_at, added_at, mtime, loudness, loudness_at,
                                 edited, muted, removed_at)
             VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
             ON CONFLICT(id) DO UPDATE SET
               title = excluded.title, artist_id = excluded.artist_id, artist_credit = excluded.artist_credit,
               album_id = excluded.album_id, track_no = excluded.track_no, disc_no = excluded.disc_no,
               year = excluded.year, duration = excluded.duration, r2_key = excluded.r2_key,
               sha256 = excluded.sha256, size = excluded.size, mime = excluded.mime, cover = excluded.cover,
               liked = excluded.liked, liked_at = excluded.liked_at, muted = excluded.muted,
               removed_at = excluded.removed_at`
          )
          .bind(
            t.id,
            t.title,
            t.artist_id,
            t.artist_credit ?? null,
            t.album_id ?? null,
            t.track_no ?? null,
            t.disc_no ?? null,
            t.year ?? null,
            t.duration ?? null,
            t.r2_key,
            t.sha256 ?? null,
            t.size ?? null,
            t.mime || 'audio/mp4',
            t.cover ?? null,
            t.source || 'import',
            t.managed ? 1 : 0,
            t.yt_id ?? null,
            t.isrc ?? null,
            t.deezer_id ?? null,
            t.liked ? 1 : 0,
            t.liked_at ?? null,
            t.play_count ?? 0,
            t.last_played_at ?? null,
            t.added_at || nowIso(),
            t.mtime ?? null,
            t.loudness ?? null,
            t.loudness_at ?? null,
            t.edited ?? null,
            t.muted ? 1 : 0,
            t.removed_at ?? null
          )
      );
    }

    for (const p of Array.isArray(body.playlists) ? body.playlists : []) {
      const kind = p.kind || 'user';
      if (kind !== 'user') {
        stmts.push(
          db.prepare('DELETE FROM playlists WHERE kind = ? AND id != ?').bind(kind, p.id)
        );
      }
      stmts.push(
        db
          .prepare(
            `INSERT INTO playlists (id, name, kind, description, image, created_at, updated_at)
             VALUES (?, ?, ?, ?, ?, ?, ?)
             ON CONFLICT(id) DO UPDATE SET
               name = excluded.name, kind = excluded.kind, description = excluded.description,
               image = excluded.image, updated_at = excluded.updated_at`
          )
          .bind(p.id, p.name, kind, p.description ?? null, p.image ?? null, p.created_at || nowIso(), p.updated_at || nowIso())
      );
    }

    for (const pt of Array.isArray(body.playlist_tracks) ? body.playlist_tracks : []) {
      stmts.push(
        db
          .prepare(
            'INSERT OR REPLACE INTO playlist_tracks (playlist_id, track_id, position, added_at) VALUES (?, ?, ?, ?)'
          )
          .bind(pt.playlist_id, pt.track_id, pt.position ?? 0, pt.added_at || nowIso())
      );
    }

    for (const cm of Array.isArray(body.custom_mixes) ? body.custom_mixes : []) {
      stmts.push(
        db
          .prepare(
            'INSERT OR REPLACE INTO custom_mixes (id, name, image, created_at) VALUES (?, ?, ?, ?)'
          )
          .bind(cm.id, cm.name, cm.image ?? null, cm.created_at || nowIso())
      );
    }

    for (const cma of Array.isArray(body.custom_mix_artists) ? body.custom_mix_artists : []) {
      stmts.push(
        db
          .prepare('INSERT OR IGNORE INTO custom_mix_artists (mix_id, artist_id) VALUES (?, ?)')
          .bind(cma.mix_id, cma.artist_id)
      );
    }

    for (const pl of Array.isArray(body.plays) ? body.plays : []) {
      stmts.push(
        db
          .prepare(
            `INSERT OR IGNORE INTO plays (id, track_id, played_at, seconds, completed, title, artist, duration, client_id, context_kind, context_id)
             VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
          )
          .bind(
            pl.id,
            pl.track_id ?? null,
            pl.played_at,
            pl.seconds ?? 0,
            pl.completed ? 1 : 0,
            pl.title ?? null,
            pl.artist ?? null,
            pl.duration ?? null,
            pl.client_id ?? null,
            pl.context_kind ?? null,
            pl.context_id ?? null
          )
      );
    }

    // Execute in batches of 40 statements (safe for D1 batch limits)
    for (let i = 0; i < stmts.length; i += 40) {
      await db.batch(stmts.slice(i, i + 40));
    }

    return c.json({ ok: true, applied: stmts.length });
  });

  // Read-only metadata snapshot for local Mac backup (excludes auth/passkey secrets).
  app.get('/api/sync/export-db', async (c) => {
    const db = c.env.DB;
    const tables = [
      'artists',
      'albums',
      'album_credits',
      'tracks',
      'playlists',
      'playlist_tracks',
      'custom_mixes',
      'custom_mix_artists',
      'plays',
      'settings',
      'radar_releases',
      'unavailable_tracks',
    ] as const;
    const data: Record<string, unknown[]> = {};
    for (const table of tables) {
      const { results } = await db.prepare(`SELECT * FROM ${table}`).all();
      data[table] = results ?? [];
    }
    return c.json({
      exported_at: nowIso(),
      schema_version: 20,
      tables: data,
    });
  });
}
