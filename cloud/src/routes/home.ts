import type { App } from '../env';
import { getTracks, listPlaylists, playlistTrackIds, radarPlaylistId, TRACK_SELECT, trackJson } from '../db';
import { ensureTodayMixes } from './mixes';
import { customMixSummary } from './custom-mixes';
import { coverUrl } from '../util';

const ACTIVE_STATUSES = ['queued', 'searching', 'downloading', 'processing'];

async function resumeEntries(
  db: D1Database,
  allPlaylists: Awaited<ReturnType<typeof listPlaylists>>,
  limit = 12
) {
  const { results: plays } = await db
    .prepare(
      'SELECT track_id, played_at, context_kind, context_id FROM plays WHERE context_kind IS NOT NULL AND context_id IS NOT NULL ORDER BY played_at DESC, id DESC LIMIT 400'
    )
    .all<{ track_id: number | null; played_at: string; context_kind: string; context_id: number }>();

  const picked: { kind: string; id: number; at: string }[] = [];
  const seen = new Set<string>();
  for (const r of plays ?? []) {
    const key = `${r.context_kind}:${r.context_id}`;
    if (seen.has(key)) continue;
    seen.add(key);
    picked.push({ kind: r.context_kind, id: r.context_id, at: r.played_at });
    if (picked.length >= limit * 2) break;
  }
  if (!picked.length) return [];

  const albumIds = [...new Set(picked.filter((p) => p.kind === 'album').map((p) => p.id))];
  const mixIds = [...new Set(picked.filter((p) => p.kind === 'custom-mix').map((p) => p.id))];
  const playlistById = new Map(allPlaylists.filter((p) => p.kind === 'user').map((p) => [Number(p.id), p]));

  const [albumMap, mixMap] = await Promise.all([
    (async () => {
      const map = new Map<number, { id: number; title: string; cover: string | null; artist: string }>();
      if (!albumIds.length) return map;
      const marks = albumIds.map(() => '?').join(',');
      const { results } = await db
        .prepare(
          `SELECT al.id, al.title, al.cover, ar.name AS artist FROM albums al JOIN artists ar ON ar.id = al.artist_id WHERE al.id IN (${marks})`
        )
        .bind(...albumIds)
        .all<{ id: number; title: string; cover: string | null; artist: string }>();
      for (const al of results ?? []) map.set(al.id, al);
      return map;
    })(),
    (async () => {
      const map = new Map<number, Awaited<ReturnType<typeof customMixSummary>>['mix']>();
      if (!mixIds.length) return map;
      const marks = mixIds.map(() => '?').join(',');
      const { results } = await db
        .prepare(`SELECT * FROM custom_mixes WHERE id IN (${marks})`)
        .bind(...mixIds)
        .all<Record<string, unknown>>();
      const summaries = await Promise.all((results ?? []).map((cm) => customMixSummary(db, cm)));
      for (const s of summaries) map.set(Number(s.mix.id), s.mix);
      return map;
    })(),
  ]);

  const out = [];
  for (const item of picked) {
    if (item.kind === 'album') {
      const al = albumMap.get(item.id);
      if (al) {
        out.push({
          kind: 'album',
          id: al.id,
          name: al.title,
          subtitle: al.artist,
          cover: coverUrl(al.cover),
          covers: [],
          href: `/album/${al.id}`,
          at: item.at,
        });
      }
    } else if (item.kind === 'playlist') {
      const found = playlistById.get(item.id);
      if (found) {
        out.push({
          kind: 'playlist',
          id: found.id,
          name: found.name,
          subtitle: `${found.track_count} titre${found.track_count > 1 ? 's' : ''}`,
          cover: found.image,
          covers: found.covers,
          href: `/playlist/${found.id}`,
          at: item.at,
        });
      }
    } else if (item.kind === 'custom-mix') {
      const mix = mixMap.get(item.id);
      if (mix) {
        out.push({
          kind: 'mix',
          id: mix.id,
          name: mix.name,
          subtitle: mix.artists.map((a) => a.name).join(', '),
          cover: mix.image,
          covers: mix.covers,
          pictures: mix.pictures,
          href: `/mes-mix/${mix.id}`,
          at: item.at,
        });
      }
    }
    if (out.length >= limit) break;
  }
  return out;
}

async function recentAlbums(db: D1Database, limit = 8) {
  const { results } = await db
    .prepare(
      `SELECT al.id, al.title, al.cover, al.artist_id, ar.name AS artist, MAX(p.played_at) AS at
       FROM plays p
       LEFT JOIN tracks t ON t.id = p.track_id
       JOIN albums al ON al.id = COALESCE(t.album_id, CASE WHEN p.context_kind = 'album' THEN p.context_id END)
       JOIN artists ar ON ar.id = al.artist_id
       GROUP BY al.id ORDER BY at DESC, al.id DESC LIMIT ?`
    )
    .bind(limit)
    .all<{ id: number; title: string; cover: string | null; artist_id: number; artist: string; at: string }>();
  return (results ?? []).map((r) => ({
    id: r.id,
    name: r.title,
    artist: r.artist,
    artist_id: r.artist_id,
    cover: coverUrl(r.cover),
    at: r.at,
  }));
}

export function registerHomeRoutes(app: App) {
  app.get('/api/home', async (c) => {
    const db = c.env.DB;
    const marks = ACTIVE_STATUSES.map(() => '?').join(',');
    const [mixes, countRow, albums, addedRes, allPlaylists, radarId, activeRow, choiceRow] = await Promise.all([
      ensureTodayMixes(db, false).catch(() => ({ items: [] })),
      db.prepare('SELECT COUNT(*) AS n FROM tracks WHERE removed_at IS NULL').first<{ n: number }>(),
      recentAlbums(db),
      db.prepare(`${TRACK_SELECT} WHERE t.liked = 1 AND t.removed_at IS NULL ORDER BY t.added_at DESC, t.id DESC LIMIT 12`).all(),
      listPlaylists(db, false),
      radarPlaylistId(db),
      db.prepare(`SELECT COUNT(*) AS n FROM downloads WHERE status IN (${marks})`).bind(...ACTIVE_STATUSES).first<{ n: number }>(),
      db.prepare("SELECT COUNT(*) AS n FROM downloads WHERE status = 'choice'").first<{ n: number }>(),
    ]);

    const [recent, radarIds] = await Promise.all([
      resumeEntries(db, allPlaylists),
      playlistTrackIds(db, radarId),
    ]);
    const radarTracks = radarIds.length ? await getTracks(db, [...radarIds].reverse().slice(0, 10)) : [];
    const userPlaylists = allPlaylists.filter((p) => p.kind === 'user').slice(0, 12);

    return c.json({
      track_count: Number(countRow?.n ?? 0),
      mixes: mixes.items,
      recent,
      albums,
      added: (addedRes.results ?? []).map((r) => trackJson(r as Record<string, unknown>)),
      playlists: userPlaylists,
      radar: { playlist_id: radarId, count: radarIds.length, tracks: radarTracks },
      downloads: {
        active: Number(activeRow?.n ?? 0),
        choice: Number(choiceRow?.n ?? 0),
      },
    });
  });
}
