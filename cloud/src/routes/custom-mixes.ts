import type { App } from '../env';
import { HttpError } from '../env';
import { getTracks } from '../db';
import { coverUrl, imageProxyUrl, localDay, nowIso, seededRng } from '../util';
import { saveUploadedCoverToR2 } from './playlists';

const MAX_NAME = 60;
const MAX_PICTURES = 4;

function cleanName(raw: unknown): string {
  const text = String(raw ?? '').trim();
  if (!text) throw new HttpError(422, 'Donne un nom à ce mix.', 'name_required');
  return text.slice(0, MAX_NAME);
}

async function cleanArtists(db: D1Database, raw: unknown): Promise<number[]> {
  if (!Array.isArray(raw)) throw new HttpError(422, 'artist_ids doit être une liste.', 'artist_ids_invalid');
  const ids: number[] = [];
  for (const v of raw) {
    const id = Number(v);
    if (!Number.isInteger(id) || id <= 0) {
      throw new HttpError(422, 'Identifiant d’artiste invalide.', 'artist_id_invalid');
    }
    if (!ids.includes(id)) ids.push(id);
  }
  if (!ids.length) throw new HttpError(422, 'Choisis au moins un artiste.', 'artist_required');
  const marks = ids.map(() => '?').join(',');
  const { results } = await db.prepare(`SELECT id FROM artists WHERE id IN (${marks})`).bind(...ids).all<{ id: number }>();
  const found = new Set((results ?? []).map((r) => r.id));
  const missing = ids.find((id) => !found.has(id));
  if (missing !== undefined) throw new HttpError(422, `Artiste inconnu : ${missing}.`, 'artist_not_found');
  return ids;
}

async function selection(db: D1Database, mixId: number, day: string): Promise<number[]> {
  const { results: arRows } = await db
    .prepare('SELECT artist_id FROM custom_mix_artists WHERE mix_id = ? ORDER BY artist_id')
    .bind(mixId)
    .all<{ artist_id: number }>();
  const artistIds = (arRows ?? []).map((r) => r.artist_id);
  if (!artistIds.length) return [];
  const marks = artistIds.map(() => '?').join(',');
  const { results: tRows } = await db
    .prepare(
      `SELECT id FROM tracks WHERE liked = 1 AND muted = 0 AND removed_at IS NULL
       AND id IN (SELECT track_id FROM track_artists WHERE artist_id IN (${marks})) ORDER BY id`
    )
    .bind(...artistIds)
    .all<{ id: number }>();
  const ids = (tRows ?? []).map((r) => r.id);
  const rng = seededRng(`${day}:${mixId}`);
  for (let i = ids.length - 1; i > 0; i--) {
    const j = Math.floor(rng() * (i + 1));
    [ids[i], ids[j]] = [ids[j], ids[i]];
  }
  return [...new Set(ids)];
}

export async function customMixSummary(db: D1Database, row: Record<string, unknown>, day = localDay()) {
  const mixId = Number(row.id);
  const ids = await selection(db, mixId, day);
  const tracks = await getTracks(db, ids);
  const covers: string[] = [];
  for (const t of tracks) {
    if (t.cover && !covers.includes(t.cover)) covers.push(t.cover);
    if (covers.length >= 4) break;
  }
  const { results: artists } = await db
    .prepare(
      'SELECT ar.id, ar.name, ar.image_url FROM custom_mix_artists cma JOIN artists ar ON ar.id = cma.artist_id WHERE cma.mix_id = ? ORDER BY ar.name_key, ar.id'
    )
    .bind(mixId)
    .all<{ id: number; name: string; image_url: string | null }>();
  const pictures = (artists ?? [])
    .map((a) => (a.image_url ? imageProxyUrl(a.image_url) : null))
    .filter((u): u is string => Boolean(u))
    .slice(0, MAX_PICTURES);
  return {
    mix: {
      id: mixId,
      name: row.name,
      created_at: row.created_at,
      day,
      artists: (artists ?? []).map((a) => ({ id: a.id, name: a.name })),
      track_count: tracks.length,
      duration: tracks.reduce((n, t) => n + (Number(t.duration) || 0), 0),
      covers,
      image: coverUrl(row.image as string | null),
      pictures,
    },
    tracks,
  };
}

export function registerCustomMixRoutes(app: App) {
  app.get('/api/custom-mixes', async (c) => {
    const day = localDay();
    const { results } = await c.env.DB.prepare('SELECT * FROM custom_mixes ORDER BY created_at, id').all();
    const items = [];
    for (const r of results ?? []) {
      const { mix } = await customMixSummary(c.env.DB, r as Record<string, unknown>, day);
      items.push(mix);
    }
    return c.json({ day, items });
  });

  app.post('/api/custom-mixes', async (c) => {
    const body = await c.req.json().catch(() => ({}));
    const name = cleanName(body?.name);
    const artistIds = await cleanArtists(c.env.DB, body?.artist_ids);
    const res = await c.env.DB.prepare('INSERT INTO custom_mixes (name, created_at) VALUES (?, ?)')
      .bind(name, nowIso())
      .run();
    const mixId = Number(res.meta.last_row_id);
    await c.env.DB.batch(
      artistIds.map((aid) =>
        c.env.DB.prepare('INSERT INTO custom_mix_artists (mix_id, artist_id) VALUES (?, ?)').bind(mixId, aid)
      )
    );
    const row = await c.env.DB.prepare('SELECT * FROM custom_mixes WHERE id = ?').bind(mixId).first();
    const { mix } = await customMixSummary(c.env.DB, row as Record<string, unknown>);
    return c.json({ mix }, 201);
  });

  app.get('/api/custom-mixes/:id', async (c) => {
    const rawId = c.req.param('id');
    if (!/^\d+$/.test(rawId)) throw new HttpError(404, 'Mix personnalisé introuvable.', 'custom_mix_not_found');
    const row = await c.env.DB.prepare('SELECT * FROM custom_mixes WHERE id = ?').bind(Number(rawId)).first();
    if (!row) throw new HttpError(404, 'Mix personnalisé introuvable.', 'custom_mix_not_found');
    return c.json(await customMixSummary(c.env.DB, row as Record<string, unknown>));
  });

  app.patch('/api/custom-mixes/:id', async (c) => {
    const rawId = c.req.param('id');
    if (!/^\d+$/.test(rawId)) throw new HttpError(404, 'Mix personnalisé introuvable.', 'custom_mix_not_found');
    const mixId = Number(rawId);
    const row = await c.env.DB.prepare('SELECT * FROM custom_mixes WHERE id = ?').bind(mixId).first();
    if (!row) throw new HttpError(404, 'Mix personnalisé introuvable.', 'custom_mix_not_found');
    const body = await c.req.json().catch(() => ({}));
    if (body?.name !== undefined) {
      await c.env.DB.prepare('UPDATE custom_mixes SET name = ? WHERE id = ?')
        .bind(cleanName(body.name), mixId)
        .run();
    }
    if (body?.artist_ids !== undefined) {
      const artistIds = await cleanArtists(c.env.DB, body.artist_ids);
      await c.env.DB.prepare('DELETE FROM custom_mix_artists WHERE mix_id = ?').bind(mixId).run();
      await c.env.DB.batch(
        artistIds.map((aid) =>
          c.env.DB.prepare('INSERT INTO custom_mix_artists (mix_id, artist_id) VALUES (?, ?)').bind(mixId, aid)
        )
      );
    }
    const updated = await c.env.DB.prepare('SELECT * FROM custom_mixes WHERE id = ?').bind(mixId).first();
    const { mix } = await customMixSummary(c.env.DB, updated as Record<string, unknown>);
    return c.json({ mix });
  });

  app.delete('/api/custom-mixes/:id', async (c) => {
    const rawId = c.req.param('id');
    if (!/^\d+$/.test(rawId)) throw new HttpError(404, 'Mix personnalisé introuvable.', 'custom_mix_not_found');
    const res = await c.env.DB.prepare('DELETE FROM custom_mixes WHERE id = ?').bind(Number(rawId)).run();
    if ((res.meta?.changes ?? 0) === 0) {
      throw new HttpError(404, 'Mix personnalisé introuvable.', 'custom_mix_not_found');
    }
    return c.body(null, 204);
  });

  app.post('/api/custom-mixes/:id/image', async (c) => {
    const rawId = c.req.param('id');
    if (!/^\d+$/.test(rawId)) throw new HttpError(404, 'Mix personnalisé introuvable.', 'custom_mix_not_found');
    const mixId = Number(rawId);
    const exists = await c.env.DB.prepare('SELECT id FROM custom_mixes WHERE id = ?').bind(mixId).first();
    if (!exists) throw new HttpError(404, 'Mix personnalisé introuvable.', 'custom_mix_not_found');
    const buf = new Uint8Array(await c.req.arrayBuffer());
    const name = await saveUploadedCoverToR2(c.env.MEDIA, buf);
    await c.env.DB.prepare('UPDATE custom_mixes SET image = ? WHERE id = ?').bind(name, mixId).run();
    const row = await c.env.DB.prepare('SELECT * FROM custom_mixes WHERE id = ?').bind(mixId).first();
    const { mix } = await customMixSummary(c.env.DB, row as Record<string, unknown>);
    return c.json({ mix });
  });

  app.delete('/api/custom-mixes/:id/image', async (c) => {
    const rawId = c.req.param('id');
    if (!/^\d+$/.test(rawId)) throw new HttpError(404, 'Mix personnalisé introuvable.', 'custom_mix_not_found');
    const mixId = Number(rawId);
    const exists = await c.env.DB.prepare('SELECT id FROM custom_mixes WHERE id = ?').bind(mixId).first();
    if (!exists) throw new HttpError(404, 'Mix personnalisé introuvable.', 'custom_mix_not_found');
    await c.env.DB.prepare('UPDATE custom_mixes SET image = NULL WHERE id = ?').bind(mixId).run();
    const row = await c.env.DB.prepare('SELECT * FROM custom_mixes WHERE id = ?').bind(mixId).first();
    const { mix } = await customMixSummary(c.env.DB, row as Record<string, unknown>);
    return c.json({ mix });
  });
}
