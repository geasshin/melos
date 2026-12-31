import type { App } from '../env';
import { HttpError } from '../env';
import {
  absorbAlbum,
  ALBUM_SELECT,
  ARTIST_SELECT_WITHOUT_TRACKS,
  albumJson,
  artistJson,
  getTrack,
  pruneOrphans,
  upsertAlbum,
  upsertArtist,
} from '../db';
import { hostAllowed, MAX_IMAGE_BYTES, mimeToExt, nameKey, sha1Hex, sniffImageMime } from '../util';
import { saveUploadedCoverToR2 } from './playlists';

const EDITABLE_FIELDS = ['title', 'artist', 'album', 'year', 'track_no', 'disc_no'] as const;

function parseNumber(value: unknown, msg: string, code: string): number | null {
  if (value === null || value === '') return null;
  if (typeof value === 'boolean') throw new HttpError(422, msg, code);
  const s = String(value).trim();
  if (!s) return null;
  if (!/^\d+$/.test(s)) throw new HttpError(422, msg, code);
  const n = Number(s);
  if (n > 9999) throw new HttpError(422, msg, code);
  return n;
}

function parseEdited(raw: unknown): string[] {
  try {
    const arr = typeof raw === 'string' && raw ? JSON.parse(raw) : [];
    return Array.isArray(arr) ? arr.map(String) : [];
  } catch {
    return [];
  }
}

export function registerEditRoutes(app: App) {
  app.patch('/api/tracks/:id', async (c) => {
    const trackId = Number(c.req.param('id'));
    const body = await c.req.json().catch(() => null);
    if (!body || typeof body !== 'object') {
      throw new HttpError(422, 'Les champs à modifier doivent être un objet JSON.', 'fields_invalid');
    }
    const keys = Object.keys(body);
    const unknown = keys.filter((k) => !(EDITABLE_FIELDS as readonly string[]).includes(k));
    if (unknown.length) throw new HttpError(422, `Champ non modifiable : ${unknown.join(', ')}.`, 'unknown_field');
    if (!keys.length) throw new HttpError(422, 'Aucun champ à modifier.', 'no_fields');

    const old = await c.env.DB.prepare(
      `SELECT t.id, t.title, t.artist_id, ar.name AS artist, t.album_id, al.title AS album,
              t.track_no, t.disc_no, COALESCE(t.year, al.year) AS year, t.edited
       FROM tracks t JOIN artists ar ON ar.id = t.artist_id LEFT JOIN albums al ON al.id = t.album_id WHERE t.id = ?`
    )
      .bind(trackId)
      .first<Record<string, unknown>>();
    if (!old) throw new HttpError(404, 'Morceau introuvable.', 'track_not_found');

    const sets: string[] = [];
    const vals: unknown[] = [];
    const marked = new Set(parseEdited(old.edited));
    let artistId = Number(old.artist_id);
    let relinked = false;

    if ('artist' in body) {
      const name = String(body.artist ?? '').trim();
      if (!name) throw new HttpError(422, 'L’artiste doit être un texte non vide.', 'artist_invalid');
      if (nameKey(name) !== nameKey(String(old.artist))) {
        artistId = await upsertArtist(c.env.DB, name);
        sets.push('artist_id = ?', 'artist_credit = ?');
        vals.push(artistId, name);
        marked.add('artist');
        relinked = true;
      }
    }
    if ('title' in body) {
      const title = String(body.title ?? '').trim();
      if (!title) throw new HttpError(422, 'Le titre doit être un texte non vide.', 'title_invalid');
      if (title !== old.title) {
        sets.push('title = ?');
        vals.push(title);
        marked.add('title');
      }
    }
    if ('album' in body) {
      const alb = body.album === null ? null : String(body.album).trim() || null;
      if (nameKey(alb) !== nameKey(old.album as string | null)) {
        const albumId = alb ? await upsertAlbum(c.env.DB, alb, artistId, (old.year as number | null) ?? null) : null;
        sets.push('album_id = ?');
        vals.push(albumId);
        marked.add('album');
        relinked = true;
      }
    }
    if ('year' in body) {
      const y = parseNumber(body.year, 'L’année doit être un nombre entier valide.', 'year_invalid');
      if (y !== old.year) {
        sets.push('year = ?');
        vals.push(y);
        marked.add('year');
      }
    }
    if ('track_no' in body) {
      const n = parseNumber(body.track_no, 'Le numéro de piste doit être un nombre entier.', 'track_no_invalid');
      if (n !== old.track_no) {
        sets.push('track_no = ?');
        vals.push(n);
        marked.add('track_no');
      }
    }
    if ('disc_no' in body) {
      const n = parseNumber(body.disc_no, 'Le numéro de disque doit être un nombre entier.', 'disc_no_invalid');
      if (n !== old.disc_no) {
        sets.push('disc_no = ?');
        vals.push(n);
        marked.add('disc_no');
      }
    }

    const edited = EDITABLE_FIELDS.filter((f) => marked.has(f));
    if (sets.length) {
      sets.push('edited = ?');
      vals.push(JSON.stringify(edited));
      await c.env.DB.prepare(`UPDATE tracks SET ${sets.join(', ')} WHERE id = ?`)
        .bind(...vals, trackId)
        .run();
      if (relinked) await pruneOrphans(c.env.DB);
    }
    const track = await getTrack(c.env.DB, trackId);
    return c.json({ track, edited });
  });

  app.patch('/api/albums/:id', async (c) => {
    const albumId = Number(c.req.param('id'));
    const body = await c.req.json().catch(() => null);
    if (!body || typeof body !== 'object') {
      throw new HttpError(422, 'Les champs à modifier doivent être un objet JSON.', 'fields_invalid');
    }
    const allowed = ['title', 'artist', 'year'];
    const unknown = Object.keys(body).filter((k) => !allowed.includes(k));
    if (unknown.length) throw new HttpError(422, `Champ non modifiable : ${unknown.join(', ')}.`, 'unknown_field');
    if (!Object.keys(body).length) throw new HttpError(422, 'Aucun champ à modifier.', 'no_fields');

    const old = await c.env.DB.prepare(
      'SELECT al.id, al.title, al.artist_id, al.year, ar.name AS artist FROM albums al JOIN artists ar ON ar.id = al.artist_id WHERE al.id = ?'
    )
      .bind(albumId)
      .first<{ id: number; title: string; artist_id: number; year: number | null; artist: string }>();
    if (!old) throw new HttpError(404, 'Album introuvable.', 'album_not_found');

    const newTitle = 'title' in body ? String(body.title ?? '').trim() : old.title;
    if (!newTitle) throw new HttpError(422, 'Le titre doit être un texte non vide.', 'title_invalid');
    let artistId = old.artist_id;
    let newArtistName = old.artist;
    if ('artist' in body) {
      const a = String(body.artist ?? '').trim();
      if (!a) throw new HttpError(422, 'L’artiste doit être un texte non vide.', 'artist_invalid');
      if (nameKey(a) !== nameKey(old.artist)) {
        artistId = await upsertArtist(c.env.DB, a);
        const arRow = await c.env.DB.prepare('SELECT name FROM artists WHERE id = ?').bind(artistId).first<{ name: string }>();
        newArtistName = arRow?.name || a;
      }
    }
    const newYear = 'year' in body ? parseNumber(body.year, 'L’année doit être un nombre entier valide.', 'year_invalid') : old.year;
    const tKey = nameKey(newTitle);
    const taken = await c.env.DB.prepare(
      'SELECT id FROM albums WHERE artist_id = ? AND title_key = ? AND id <> ?'
    )
      .bind(artistId, tKey, albumId)
      .first();
    if (taken) throw new HttpError(409, 'Un album de ce nom existe déjà pour cet artiste.', 'album_exists');

    await c.env.DB.prepare('UPDATE albums SET title = ?, title_key = ?, artist_id = ?, year = ? WHERE id = ?')
      .bind(newTitle, tKey, artistId, newYear, albumId)
      .run();
    if (artistId !== old.artist_id) {
      const oldKey = nameKey(old.artist);
      const { results } = await c.env.DB.prepare(
        'SELECT id, artist_credit FROM tracks WHERE album_id = ? AND artist_id = ?'
      )
        .bind(albumId, old.artist_id)
        .all<{ id: number; artist_credit: string | null }>();
      for (const tr of results ?? []) {
        if (tr.artist_credit && nameKey(tr.artist_credit) !== oldKey) {
          await c.env.DB.prepare('UPDATE tracks SET artist_id = ? WHERE id = ?').bind(artistId, tr.id).run();
        } else {
          await c.env.DB.prepare('UPDATE tracks SET artist_id = ?, artist_credit = ? WHERE id = ?')
            .bind(artistId, newArtistName, tr.id)
            .run();
        }
      }
      await pruneOrphans(c.env.DB);
    }
    const row = await c.env.DB.prepare(`${ALBUM_SELECT} WHERE al.id = ? GROUP BY al.id`).bind(albumId).first();
    if (!row) throw new HttpError(404, 'Album introuvable.', 'album_not_found');
    return c.json({ album: albumJson(row as Record<string, unknown>) });
  });

  app.post('/api/albums/:id/cover', async (c) => {
    const albumId = Number(c.req.param('id'));
    const exists = await c.env.DB.prepare('SELECT id FROM albums WHERE id = ?').bind(albumId).first();
    if (!exists) throw new HttpError(404, 'Album introuvable.', 'album_not_found');
    const ct = (c.req.header('Content-Type') || '').split(';')[0].trim().toLowerCase();
    let name: string;
    if (ct === 'application/json') {
      const body = await c.req.json().catch(() => ({}));
      const url = String(body?.url || '').trim();
      if (!url || !hostAllowed(url)) {
        throw new HttpError(422, 'Cette image ne vient pas d’un site autorisé.', 'image_host_refused');
      }
      const res = await fetch(url, { signal: AbortSignal.timeout(8000) }).catch(() => null);
      if (!res || !res.ok) throw new HttpError(422, 'Cette image est indisponible.', 'image_unavailable');
      const buf = new Uint8Array(await res.arrayBuffer());
      if (buf.byteLength > MAX_IMAGE_BYTES) throw new HttpError(413, 'Image trop lourde.', 'image_too_large');
      const mime = sniffImageMime(buf);
      if (!mime) throw new HttpError(422, 'Ce fichier n’est pas une image.', 'image_invalid');
      const digest = (await sha1Hex(buf)).slice(0, 20);
      name = `${digest}${mimeToExt(mime)}`;
      await c.env.MEDIA.put(`covers/${name}`, buf, {
        httpMetadata: { contentType: mime, cacheControl: 'private, max-age=31536000, immutable' },
      });
    } else {
      name = await saveUploadedCoverToR2(c.env.MEDIA, new Uint8Array(await c.req.arrayBuffer()));
    }
    await c.env.DB.prepare('UPDATE albums SET cover = ?, cover_locked = 1 WHERE id = ?').bind(name, albumId).run();
    await c.env.DB.prepare('UPDATE tracks SET cover = NULL WHERE album_id = ?').bind(albumId).run();
    const row = await c.env.DB.prepare(`${ALBUM_SELECT} WHERE al.id = ? GROUP BY al.id`).bind(albumId).first();
    return c.json({ album: albumJson(row as Record<string, unknown>) });
  });

  app.get('/api/artists/:id/merge-preview', async (c) => {
    const srcId = Number(c.req.param('id'));
    const intoId = Number(c.req.query('into'));
    if (!Number.isInteger(srcId) || !Number.isInteger(intoId)) {
      throw new HttpError(422, 'Indique l’artiste qui garde les morceaux (into).', 'artist_invalid');
    }
    if (srcId === intoId) throw new HttpError(422, 'Choisis un artiste différent pour la fusion.', 'same_artist');
    const src = await c.env.DB.prepare(`${ARTIST_SELECT_WITHOUT_TRACKS} WHERE ar.id = ? GROUP BY ar.id`).bind(srcId).first();
    const dst = await c.env.DB.prepare(`${ARTIST_SELECT_WITHOUT_TRACKS} WHERE ar.id = ? GROUP BY ar.id`).bind(intoId).first();
    if (!src || !dst) throw new HttpError(404, 'Artiste introuvable.', 'artist_not_found');
    const tCnt = await c.env.DB.prepare('SELECT COUNT(*) AS n FROM tracks WHERE artist_id = ?').bind(srcId).first<{ n: number }>();
    const aCnt = await c.env.DB.prepare('SELECT COUNT(*) AS n FROM albums WHERE artist_id = ?').bind(srcId).first<{ n: number }>();
    const { results: dstAl } = await c.env.DB.prepare('SELECT title, title_key FROM albums WHERE artist_id = ?').bind(intoId).all<{ title: string; title_key: string }>();
    const dstMap = new Map((dstAl ?? []).map((a) => [a.title_key, a.title]));
    const { results: srcAl } = await c.env.DB.prepare('SELECT title_key FROM albums WHERE artist_id = ? ORDER BY title_key').bind(srcId).all<{ title_key: string }>();
    const conflicts = (srcAl ?? []).map((a) => dstMap.get(a.title_key)).filter((v): v is string => Boolean(v));
    return c.json({
      from: artistJson(src as Record<string, unknown>),
      into: artistJson(dst as Record<string, unknown>),
      tracks: Number(tCnt?.n ?? 0),
      albums: Number(aCnt?.n ?? 0),
      conflicts,
      liked: {
        kept: Boolean((dst as Record<string, unknown>).liked),
        absorbed: Boolean((src as Record<string, unknown>).liked),
      },
    });
  });

  app.post('/api/artists/:id/merge', async (c) => {
    const srcId = Number(c.req.param('id'));
    const body = await c.req.json().catch(() => ({}));
    const intoId = Number(body?.into);
    if (!Number.isInteger(srcId) || !Number.isInteger(intoId)) {
      throw new HttpError(422, 'Indique l’artiste qui garde les morceaux (into).', 'artist_invalid');
    }
    if (srcId === intoId) throw new HttpError(422, 'Choisis un artiste différent pour la fusion.', 'same_artist');
    const src = await c.env.DB.prepare('SELECT * FROM artists WHERE id = ?').bind(srcId).first<Record<string, unknown>>();
    const dst = await c.env.DB.prepare('SELECT * FROM artists WHERE id = ?').bind(intoId).first<Record<string, unknown>>();
    if (!src || !dst) throw new HttpError(404, 'Artiste introuvable.', 'artist_not_found');

    const { results: dstAl } = await c.env.DB.prepare('SELECT id, title_key FROM albums WHERE artist_id = ?').bind(intoId).all<{ id: number; title_key: string }>();
    const dstMap = new Map((dstAl ?? []).map((a) => [a.title_key, a.id]));
    const { results: srcAl } = await c.env.DB.prepare('SELECT id, title_key FROM albums WHERE artist_id = ?').bind(srcId).all<{ id: number; title_key: string }>();
    for (const a of srcAl ?? []) {
      const other = dstMap.get(a.title_key);
      if (other !== undefined) {
        await absorbAlbum(c.env.DB, a.id, other);
        await c.env.DB.prepare('UPDATE tracks SET album_id = ? WHERE album_id = ?').bind(other, a.id).run();
        await c.env.DB.prepare('DELETE FROM albums WHERE id = ?').bind(a.id).run();
      } else {
        await c.env.DB.prepare('UPDATE albums SET artist_id = ? WHERE id = ?').bind(intoId, a.id).run();
        dstMap.set(a.title_key, a.id);
      }
    }
    await c.env.DB.prepare('UPDATE tracks SET artist_id = ? WHERE artist_id = ?').bind(intoId, srcId).run();
    await c.env.DB.prepare('UPDATE radar_releases SET artist_id = ? WHERE artist_id = ?').bind(intoId, srcId).run();
    await c.env.DB.prepare('INSERT OR IGNORE INTO custom_mix_artists (mix_id, artist_id) SELECT mix_id, ? FROM custom_mix_artists WHERE artist_id = ?').bind(intoId, srcId).run();
    await c.env.DB.prepare('DELETE FROM custom_mix_artists WHERE artist_id = ?').bind(srcId).run();
    if (src.liked && !dst.liked) {
      await c.env.DB.prepare('UPDATE artists SET liked = 1, liked_at = COALESCE(liked_at, ?) WHERE id = ?')
        .bind(src.liked_at || null, intoId)
        .run();
    }
    await c.env.DB.prepare('UPDATE artists SET deezer_id = COALESCE(deezer_id, ?), image_url = COALESCE(image_url, ?) WHERE id = ?')
      .bind(src.deezer_id ?? null, src.image_url ?? null, intoId)
      .run();
    await c.env.DB.prepare('DELETE FROM artists WHERE id = ?').bind(srcId).run();
    const row = await c.env.DB.prepare(`${ARTIST_SELECT_WITHOUT_TRACKS} WHERE ar.id = ? GROUP BY ar.id`).bind(intoId).first();
    return c.json({ artist: artistJson(row as Record<string, unknown>) });
  });
}
