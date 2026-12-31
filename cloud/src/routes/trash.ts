import type { App } from '../env';
import { pruneOrphans, TRACK_SELECT, trackJson } from '../db';

const RETIRED_DAYS = 30;

export function registerTrashRoutes(app: App) {
  app.get('/api/trash', async (c) => {
    const now = Date.now();
    const { results } = await c.env.DB.prepare(
      `${TRACK_SELECT} WHERE t.removed_at IS NOT NULL ORDER BY t.removed_at DESC, t.id DESC`
    ).all();
    const items = (results ?? []).map((r) => {
      const track = trackJson(r as Record<string, unknown>);
      const when = track.removed_at ? new Date(track.removed_at).getTime() : now;
      const daysElapsed = Math.floor(Math.max(0, now - when) / 86400000);
      return { ...track, days_left: Math.max(0, RETIRED_DAYS - daysElapsed) };
    });
    return c.json({ items, count: items.length, days: RETIRED_DAYS });
  });

  app.post('/api/trash/purge', async (c) => {
    const body = await c.req.json().catch(() => ({}));
    const days = body?.days === undefined || body?.days === null ? RETIRED_DAYS : Number(body.days);
    let rows: { id: number; r2_key: string; managed: number }[];
    if (days === 0) {
      const { results } = await c.env.DB.prepare(
        'SELECT id, r2_key, managed FROM tracks WHERE removed_at IS NOT NULL'
      ).all<{ id: number; r2_key: string; managed: number }>();
      rows = results ?? [];
    } else {
      const cutoff = new Date(Date.now() - days * 86400 * 1000).toISOString().replace(/\.\d{3}Z$/, 'Z');
      const { results } = await c.env.DB.prepare(
        'SELECT id, r2_key, managed FROM tracks WHERE removed_at IS NOT NULL AND removed_at < ?'
      )
        .bind(cutoff)
        .all<{ id: number; r2_key: string; managed: number }>();
      rows = results ?? [];
    }
    let deleted = 0;
    let fileTrashed = 0;
    for (const r of rows) {
      if (r.managed && r.r2_key) {
        await c.env.MEDIA.delete(r.r2_key).catch(() => {});
        fileTrashed += 1;
      }
      await c.env.DB.prepare('DELETE FROM plays WHERE track_id = ?').bind(r.id).run();
      await c.env.DB.prepare('UPDATE downloads SET track_id = NULL WHERE track_id = ?').bind(r.id).run();
      await c.env.DB.prepare('DELETE FROM tracks WHERE id = ?').bind(r.id).run();
      deleted += 1;
    }
    if (deleted) await pruneOrphans(c.env.DB);
    return c.json({ deleted, file_trashed: fileTrashed });
  });
}
