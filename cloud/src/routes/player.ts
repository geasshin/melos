import type { App } from '../env';
import { HttpError } from '../env';
import { getTracks } from '../db';
import { nowIso } from '../util';
import { addTracksToPlaylist } from './playlists';

const REPEAT_MODES = new Set(['off', 'all', 'one']);
const MAX_QUEUE = 2000;
const QUEUE_MAX = 500;
const PLAY_ID_RE = /^[A-Za-z0-9_-]{8,64}$/;
const CONTEXT_KINDS = new Set(['album', 'playlist', 'custom-mix']);

function cleanState(data: Record<string, unknown>) {
  const queue = (Array.isArray(data.queue) ? data.queue : [])
    .map((v) => Number(v))
    .filter((n) => Number.isInteger(n) && n >= 0)
    .slice(0, MAX_QUEUE);
  const original = (Array.isArray(data.original_queue) ? data.original_queue : [])
    .map((v) => Number(v))
    .filter((n) => Number.isInteger(n) && n >= 0)
    .slice(0, MAX_QUEUE);
  const rawIdx = Number(data.index ?? 0);
  const index = queue.length ? Math.max(0, Math.min(Number.isInteger(rawIdx) ? rawIdx : 0, queue.length - 1)) : 0;
  const repeat = typeof data.repeat === 'string' && REPEAT_MODES.has(data.repeat) ? data.repeat : 'off';
  const position = Math.max(0, Number(data.position ?? 0) || 0);
  const volume = Math.min(1, Math.max(0, data.volume === undefined ? 1 : Number(data.volume) || 0));
  let context: Record<string, unknown> | null = null;
  if (data.context && typeof data.context === 'object') {
    const c = data.context as Record<string, unknown>;
    context = {};
    for (const k of ['type', 'id', 'name']) {
      if (k in c) context[k] = c[k];
    }
  }
  return {
    queue,
    original_queue: original.length ? original : null,
    index,
    position,
    shuffle: Boolean(data.shuffle),
    repeat,
    volume,
    context,
  };
}

function parsePlayedAt(value: unknown): string {
  if (value === undefined || value === null || value === '') return nowIso();
  const s = String(value);
  if (!/(Z|[+-]\d{2}:?\d{2})$/i.test(s)) {
    throw new HttpError(422, 'Heure d’écoute sans fuseau.', 'invalid_played_at');
  }
  const d = new Date(s);
  if (Number.isNaN(d.getTime())) {
    throw new HttpError(422, 'Heure d’écoute illisible.', 'invalid_played_at');
  }
  const now = Date.now();
  if (d.getTime() > now + 10 * 60 * 1000) {
    throw new HttpError(422, 'Heure d’écoute dans le futur.', 'invalid_played_at');
  }
  if (d.getTime() < now - 30 * 86400 * 1000) {
    throw new HttpError(422, 'Écoute trop ancienne pour être comptée.', 'invalid_played_at');
  }
  return d.toISOString().replace(/\.\d{3}Z$/, 'Z');
}

async function resolveContext(db: D1Database, value: unknown): Promise<[string | null, number | null]> {
  if (!value || typeof value !== 'object') return [null, null];
  const obj = value as Record<string, unknown>;
  const kind = String(obj.type || '');
  const id = Number(obj.id);
  if (!CONTEXT_KINDS.has(kind) || !Number.isInteger(id) || id <= 0) return [null, null];
  let sql = '';
  if (kind === 'album') sql = 'SELECT 1 FROM albums WHERE id = ?';
  else if (kind === 'playlist') sql = "SELECT 1 FROM playlists WHERE id = ? AND kind = 'user'";
  else sql = 'SELECT 1 FROM custom_mixes WHERE id = ?';
  const exists = await db.prepare(sql).bind(id).first();
  return exists ? [kind, id] : [null, null];
}

async function existingIds(db: D1Database, ids: number[]): Promise<Set<number>> {
  const unique = [...new Set(ids)];
  const found = new Set<number>();
  for (let start = 0; start < unique.length; start += 90) {
    const chunk = unique.slice(start, start + 90);
    const marks = chunk.map(() => '?').join(',');
    const { results } = await db.prepare(`SELECT id FROM tracks WHERE id IN (${marks})`).bind(...chunk).all<{ id: number }>();
    for (const r of results ?? []) found.add(r.id);
  }
  return found;
}

export function registerPlayerRoutes(app: App) {
  app.get('/api/queue', async (c) => {
    const row = await c.env.DB.prepare('SELECT state, updated_at FROM player_state WHERE id = 1')
      .first<{ state: string; updated_at: string }>();
    if (!row) return c.json({ track_ids: [], index: 0, updated_at: null });
    let state: Record<string, unknown> = {};
    try {
      state = JSON.parse(row.state);
    } catch {
      state = {};
    }
    const ids = (Array.isArray(state.queue) ? state.queue : []).map(Number).filter(Number.isInteger);
    const known = await existingIds(c.env.DB, ids);
    const kept = ids.filter((id) => known.has(id));
    const idx = Number(state.index ?? 0);
    const cur = ids[idx];
    const resolvedIdx = kept.length
      ? cur !== undefined && known.has(cur)
        ? ids.slice(0, idx).filter((id) => known.has(id)).length
        : Math.min(idx, kept.length - 1)
      : 0;
    return c.json({ track_ids: kept, index: resolvedIdx, updated_at: row.updated_at });
  });

  app.put('/api/queue', async (c) => {
    const body = await c.req.json().catch(() => ({}));
    const raw = body?.track_ids;
    if (!Array.isArray(raw)) {
      throw new HttpError(422, 'La file d’attente doit être une liste d’identifiants.', 'queue_invalid');
    }
    if (raw.length > QUEUE_MAX) {
      throw new HttpError(422, `La file d’attente ne peut pas dépasser ${QUEUE_MAX} titres.`, 'queue_too_long');
    }
    const ids = raw.map((v) => {
      if (typeof v === 'boolean' || (typeof v !== 'number' && typeof v !== 'string')) {
        throw new HttpError(422, 'Identifiant de morceau invalide dans la file d’attente.', 'queue_invalid');
      }
      const n = Number(v);
      if (!Number.isInteger(n) || n < 0) {
        throw new HttpError(422, 'Identifiant de morceau invalide dans la file d’attente.', 'queue_invalid');
      }
      return n;
    });
    const rawIndex = body?.index ?? 0;
    if (typeof rawIndex !== 'number' || !Number.isInteger(rawIndex)) {
      throw new HttpError(422, 'L’index de la file d’attente doit être un entier.', 'queue_index_invalid');
    }
    if ((ids.length === 0 && rawIndex !== 0) || (ids.length > 0 && (rawIndex < 0 || rawIndex >= ids.length))) {
      throw new HttpError(422, 'L’index de la file d’attente est hors bornes.', 'queue_index_invalid');
    }
    const known = await existingIds(c.env.DB, ids);
    const kept = ids.filter((id) => known.has(id));
    const cur = ids[rawIndex];
    const resolvedIdx = kept.length
      ? cur !== undefined && known.has(cur)
        ? ids.slice(0, rawIndex).filter((id) => known.has(id)).length
        : Math.min(rawIndex, kept.length - 1)
      : 0;
    const row = await c.env.DB.prepare('SELECT state FROM player_state WHERE id = 1').first<{ state: string }>();
    let state: Record<string, unknown> = {};
    try {
      state = row ? JSON.parse(row.state) : {};
    } catch {
      state = {};
    }
    state.queue = kept;
    state.index = resolvedIdx;
    const cleaned = cleanState(state);
    const ts = nowIso();
    await c.env.DB.prepare(
      'INSERT INTO player_state (id, state, updated_at) VALUES (1, ?, ?) ON CONFLICT(id) DO UPDATE SET state = excluded.state, updated_at = excluded.updated_at'
    )
      .bind(JSON.stringify(cleaned), ts)
      .run();
    return c.json({ track_ids: kept, index: resolvedIdx, updated_at: ts });
  });

  app.get('/api/player', async (c) => {
    const row = await c.env.DB.prepare('SELECT state, updated_at FROM player_state WHERE id = 1')
      .first<{ state: string; updated_at: string }>();
    if (!row) return c.json({ state: null, tracks: [] });
    const state = JSON.parse(row.state) as {
      queue?: number[];
      original_queue?: number[] | null;
      index?: number;
      position?: number;
      updated_at?: string;
    };
    const ids = [...new Set([...(state.queue || []), ...(state.original_queue || [])])];
    const tracks = await getTracks(c.env.DB, ids);
    const known = new Set(tracks.map((t) => t.id));
    const current = state.queue?.[state.index || 0];
    state.queue = (state.queue || []).filter((id) => known.has(id));
    if (state.original_queue) state.original_queue = state.original_queue.filter((id) => known.has(id));
    state.index = current !== undefined && state.queue.includes(current) ? state.queue.indexOf(current) : 0;
    if (current === undefined || !known.has(current)) state.position = 0;
    state.updated_at = row.updated_at;
    return c.json({ state, tracks });
  });

  app.put('/api/player', async (c) => {
    const state = cleanState(await c.req.json().catch(() => ({})));
    await c.env.DB.prepare(
      'INSERT INTO player_state (id, state, updated_at) VALUES (1, ?, ?) ON CONFLICT(id) DO UPDATE SET state = excluded.state, updated_at = excluded.updated_at'
    )
      .bind(JSON.stringify(state), nowIso())
      .run();
    return c.json({ ok: true });
  });

  app.post('/api/plays', async (c) => {
    const data = await c.req.json().catch(() => ({}));
    const trackId = Number(data?.track_id);
    if (!Number.isInteger(trackId) || trackId <= 0) {
      throw new HttpError(422, 'track_id manquant.', 'invalid');
    }
    const seconds = Number(data?.seconds ?? 0);
    if (!Number.isFinite(seconds)) throw new HttpError(422, 'Durée d’écoute illisible.', 'invalid');
    const completed = data?.completed ? 1 : 0;
    const playId = data?.play_id ?? null;
    if (playId !== null && (typeof playId !== 'string' || !PLAY_ID_RE.test(playId))) {
      throw new HttpError(422, 'Identifiant d’écoute illisible.', 'invalid');
    }
    const ts = parsePlayedAt(data?.played_at);
    const exists = await c.env.DB.prepare('SELECT 1 FROM tracks WHERE id = ?').bind(trackId).first();
    if (!exists) throw new HttpError(404, 'Morceau introuvable.', 'track_not_found');

    const [ctxKind, ctxId] = await resolveContext(c.env.DB, data?.context);
    const res = await c.env.DB.prepare(
      `INSERT OR IGNORE INTO plays (track_id, played_at, seconds, completed, title, artist, duration, client_id, context_kind, context_id)
       SELECT ?, ?, ?, ?, t.title, ar.name, t.duration, ?, ?, ? FROM tracks t LEFT JOIN artists ar ON ar.id = t.artist_id WHERE t.id = ?`
    )
      .bind(trackId, ts, seconds, completed, playId, ctxKind, ctxId, trackId)
      .run();
    if ((res.meta?.changes ?? 0) === 0) {
      return c.json({ ok: true, duplicate: true });
    }
    await c.env.DB.prepare(
      `UPDATE tracks SET play_count = play_count + 1,
       last_played_at = CASE WHEN last_played_at IS NULL OR last_played_at < ? THEN ? ELSE last_played_at END
       WHERE id = ?`
    )
      .bind(ts, ts, trackId)
      .run();
    return c.json({ ok: true, duplicate: false });
  });

  // History
  app.get('/api/history', async (c) => {
    const rawLimit = Number(c.req.query('limit') || 50);
    const limit = Math.max(1, Math.min(200, Number.isInteger(rawLimit) ? rawLimit : 50));
    const before = c.req.query('before') || '';
    let sql = `
      WITH ordered AS (
        SELECT p.id, p.track_id, p.played_at, p.seconds, p.completed,
               LAG(p.track_id) OVER (ORDER BY p.played_at DESC, p.id DESC) AS prev_id
        FROM plays p
      )
      SELECT id, track_id, played_at, seconds, completed FROM ordered
      WHERE (prev_id IS NULL OR prev_id <> track_id)`;
    const params: unknown[] = [];
    if (before) {
      const idx = before.lastIndexOf('|');
      const at = idx > 0 ? before.slice(0, idx) : '';
      const id = idx > 0 ? Number(before.slice(idx + 1)) : 0;
      if (!at || !Number.isInteger(id) || id < 1) {
        throw new HttpError(422, 'Curseur d’historique invalide.', 'before_invalid');
      }
      sql += ' AND (played_at < ? OR (played_at = ? AND id < ?))';
      params.push(at, at, id);
    }
    sql += ' ORDER BY played_at DESC, id DESC LIMIT ?';
    params.push(limit + 1);
    const { results } = await c.env.DB.prepare(sql).bind(...params).all<{
      id: number;
      track_id: number | null;
      played_at: string;
      seconds: number | null;
      completed: number;
    }>();
    let rows = results ?? [];
    const hasMore = rows.length > limit;
    rows = rows.slice(0, limit);
    const nextBefore = hasMore && rows.length ? `${rows[rows.length - 1].played_at}|${rows[rows.length - 1].id}` : null;
    const ids = rows.map((r) => r.track_id).filter((id): id is number => typeof id === 'number');
    const found = new Map((await getTracks(c.env.DB, ids)).map((t) => [t.id, t]));
    const items = rows
      .filter((r) => r.track_id !== null && found.has(r.track_id))
      .map((r) => ({
        id: r.id,
        played_at: r.played_at,
        seconds: Number(r.seconds ?? 0),
        completed: Boolean(r.completed),
        track: found.get(r.track_id!)!,
      }));
    return c.json({ items, next_before: nextBefore });
  });

  app.post('/api/history/playlist', async (c) => {
    const body = await c.req.json().catch(() => ({}));
    const days = Number(body?.days ?? 30);
    if (!Number.isInteger(days) || days < 1 || days > 3650) {
      throw new HttpError(422, 'La période doit être comprise entre 1 et 3650 jours.', 'days_invalid');
    }
    const start = new Date(Date.now() - days * 86400 * 1000).toISOString().replace(/\.\d{3}Z$/, 'Z');
    const { results } = await c.env.DB.prepare(
      'SELECT p.track_id FROM plays p JOIN tracks t ON t.id = p.track_id WHERE p.played_at >= ? GROUP BY p.track_id ORDER BY MIN(p.played_at), p.track_id'
    )
      .bind(start)
      .all<{ track_id: number }>();
    const ids = (results ?? []).map((r) => r.track_id);
    if (!ids.length) throw new HttpError(422, 'Aucune écoute sur la période.', 'period_empty');
    const name = String(body?.name || '').trim() || (days === 1 ? 'Écoutes du jour' : `Écoutes des ${days} derniers jours`);
    const existing = await c.env.DB.prepare(
      "SELECT id FROM playlists WHERE kind = 'user' AND name = ? ORDER BY id LIMIT 1"
    )
      .bind(name)
      .first<{ id: number }>();
    if (existing) {
      const cnt = await c.env.DB.prepare('SELECT COUNT(*) AS n FROM playlist_tracks WHERE playlist_id = ?')
        .bind(existing.id)
        .first<{ n: number }>();
      return c.json({ playlist_id: existing.id, created: false, tracks: Number(cnt?.n ?? 0) });
    }
    const ts = nowIso();
    const res = await c.env.DB.prepare(
      "INSERT INTO playlists (name, kind, description, created_at, updated_at) VALUES (?, 'user', ?, ?, ?)"
    )
      .bind(name, `Les ${ids.length} morceaux écoutés ces ${days} derniers jours.`, ts, ts)
      .run();
    const pid = Number(res.meta.last_row_id);
    await addTracksToPlaylist(c.env.DB, pid, ids, true);
    return c.json({ playlist_id: pid, created: true, tracks: ids.length });
  });
}
