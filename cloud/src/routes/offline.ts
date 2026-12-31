import type { App } from '../env';
import { HttpError } from '../env';
import { TRACK_SELECT, trackJson } from '../db';
import { nowIso } from '../util';

const KINDS = new Set(['album', 'playlist', 'mix', 'custom-mix', 'selection', 'library']);
const MAX_IDS = 20000;
const MAX_COLLECTIONS = 2000;

function parseIds(raw: unknown): number[] {
  if (!Array.isArray(raw) || raw.length > MAX_IDS) {
    throw new HttpError(422, 'La liste de titres est invalide.', 'ids_invalid');
  }
  const seen = new Set<number>();
  const out: number[] = [];
  for (const v of raw) {
    if (typeof v === 'boolean' || typeof v !== 'number' || !Number.isInteger(v) || v <= 0) {
      throw new HttpError(422, 'La liste de titres est invalide.', 'ids_invalid');
    }
    if (!seen.has(v)) {
      seen.add(v);
      out.push(v);
    }
  }
  return out;
}

function deviceName(raw: unknown): string {
  if (typeof raw !== 'string' || !raw.trim() || raw.trim().length > 40) {
    throw new HttpError(422, 'Le nom de l’appareil est invalide.', 'device_name_invalid');
  }
  return raw.trim();
}

export function registerOfflineRoutes(app: App) {
  app.get('/api/offline/library', async (c) => {
    const { results } = await c.env.DB.prepare(
      `${TRACK_SELECT} WHERE t.liked = 1 AND t.removed_at IS NULL ORDER BY t.title COLLATE NOCASE, t.id`
    ).all();
    const items = (results ?? []).map((r) => {
      const rec = r as Record<string, unknown>;
      return { ...trackJson(rec), size: typeof rec.size === 'number' ? rec.size : null };
    });
    const bytes = items.reduce((n, t) => n + (t.size || 0), 0);
    return c.json({ items, bytes });
  });

  app.post('/api/offline/tracks', async (c) => {
    const body = await c.req.json().catch(() => ({}));
    const ids = parseIds(body?.ids);
    const found = new Map<number, ReturnType<typeof trackJson> & { size: number | null }>();
    for (let start = 0; start < ids.length; start += 90) {
      const chunk = ids.slice(start, start + 90);
      const marks = chunk.map(() => '?').join(',');
      const { results } = await c.env.DB.prepare(`${TRACK_SELECT} WHERE t.id IN (${marks}) ORDER BY t.id`)
        .bind(...chunk)
        .all();
      for (const r of results ?? []) {
        const rec = r as Record<string, unknown>;
        const t = { ...trackJson(rec), size: typeof rec.size === 'number' ? rec.size : null };
        found.set(t.id, t);
      }
    }
    const items = ids.map((id) => found.get(id)).filter((t): t is NonNullable<typeof t> => Boolean(t));
    const missing = ids.filter((id) => !found.has(id));
    const bytes = items.reduce((n, t) => n + (t.size || 0), 0);
    return c.json({ items, missing, bytes });
  });

  app.get('/api/offline/device', async (c) => {
    const name = deviceName(c.req.query('name'));
    const row = await c.env.DB.prepare('SELECT payload FROM offline_devices WHERE name = ?')
      .bind(name)
      .first<{ payload: string }>();
    if (!row) return c.json({ device: null });
    try {
      return c.json({ device: JSON.parse(row.payload) });
    } catch {
      return c.json({ device: null });
    }
  });

  app.put('/api/offline/device', async (c) => {
    const body = await c.req.json().catch(() => null);
    if (!body || typeof body !== 'object') {
      throw new HttpError(422, 'Le témoin de l’appareil est invalide.', 'device_invalid');
    }
    const name = deviceName(body.name);
    const collections = body.collections;
    const trackCount = Number(body.track_count ?? 0);
    const bytes = Number(body.bytes ?? 0);
    if (
      !Array.isArray(collections) ||
      collections.length > MAX_COLLECTIONS ||
      !Number.isInteger(trackCount) ||
      trackCount < 0 ||
      !Number.isInteger(bytes) ||
      bytes < 0
    ) {
      throw new HttpError(422, 'Le témoin de l’appareil est invalide.', 'device_invalid');
    }
    const cleaned = collections.map((col: unknown) => {
      if (!col || typeof col !== 'object') {
        throw new HttpError(422, 'Le témoin de l’appareil est invalide.', 'device_invalid');
      }
      const cObj = col as Record<string, unknown>;
      const key = String(cObj.key || '');
      const kind = String(cObj.kind || '');
      if (!key || key.length > 60 || !KINDS.has(kind)) {
        throw new HttpError(422, 'Le témoin de l’appareil est invalide.', 'device_invalid');
      }
      const trackIds = Array.isArray(cObj.track_ids) ? cObj.track_ids : [];
      if (trackIds.some((i) => typeof i !== 'number' || !Number.isInteger(i) || i <= 0)) {
        throw new HttpError(422, 'Le témoin de l’appareil est invalide.', 'device_invalid');
      }
      return {
        key,
        kind,
        id: cObj.id ?? null,
        name: String(cObj.name ?? '').slice(0, 80),
        track_ids: trackIds,
      };
    });
    if (!cleaned.length && !trackCount) {
      await c.env.DB.prepare('DELETE FROM offline_devices WHERE name = ?').bind(name).run();
      return c.json({ device: null });
    }
    const ts = nowIso();
    const record = { name, collections: cleaned, track_count: trackCount, bytes, updated_at: ts };
    await c.env.DB.prepare(
      'INSERT INTO offline_devices (name, payload, updated_at) VALUES (?, ?, ?) ON CONFLICT(name) DO UPDATE SET payload = excluded.payload, updated_at = excluded.updated_at'
    )
      .bind(name, JSON.stringify(record), ts)
      .run();
    return c.json({ device: record });
  });
}
