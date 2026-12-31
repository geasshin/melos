import { coverUrl, imageProxyUrl, loudnessGain, nameKey, nowIso, UNKNOWN_ARTIST } from './util';

export const TRACK_COVER_SQL =
  'CASE WHEN al.cover_locked = 1 AND al.cover IS NOT NULL THEN al.cover ELSE COALESCE(t.cover, al.cover) END';

export const TRACK_SELECT = `
SELECT t.id, t.title, t.artist_id, ar.name AS artist, t.artist_credit, t.album_id, al.title AS album,
       t.track_no, t.disc_no, COALESCE(t.year, al.year) AS year, t.duration, t.r2_key, t.sha256,
       t.size, t.mime, ${TRACK_COVER_SQL} AS cover, t.source, t.managed, t.yt_id, t.isrc,
       t.deezer_id, t.liked, t.liked_at, t.muted, t.removed_at,
       t.play_count, t.last_played_at, t.added_at, t.loudness
FROM tracks t
JOIN artists ar ON ar.id = t.artist_id
LEFT JOIN albums al ON al.id = t.album_id
`;

export const ALBUM_SELECT = `
SELECT al.id, al.title, al.artist_id, ar.name AS artist, al.year, al.cover, al.deezer_id, al.cover_locked,
       al.created_at, al.liked, al.liked_at,
       COUNT(CASE WHEN t.removed_at IS NULL THEN t.id END) AS track_count,
       COALESCE(SUM(CASE WHEN t.removed_at IS NULL THEN t.duration END), 0) AS duration,
       MAX(t.added_at) AS last_added_at
FROM albums al
JOIN artists ar ON ar.id = al.artist_id
JOIN tracks t ON t.album_id = al.id
`;

export const ARTIST_SELECT_WITHOUT_TRACKS = `
SELECT ar.id, ar.name, ar.image_url, ar.deezer_id,
       COUNT(CASE WHEN t.removed_at IS NULL THEN t.id END) AS track_count,
       COUNT(DISTINCT CASE WHEN t.removed_at IS NULL THEN t.album_id END) AS album_count,
       (SELECT COALESCE(al2.cover, t2.cover) FROM tracks t2 LEFT JOIN albums al2 ON al2.id = t2.album_id
         WHERE t2.artist_id = ar.id AND COALESCE(al2.cover, t2.cover) IS NOT NULL
         ORDER BY t2.added_at DESC LIMIT 1) AS cover,
       ar.liked, ar.liked_at,
       MAX(t.added_at) AS last_added_at
FROM artists ar
LEFT JOIN track_artists ta ON ta.artist_id = ar.id LEFT JOIN tracks t ON t.id = ta.track_id
`;

export const ARTIST_SELECT_LIBRARY = `
SELECT ar.id, ar.name, ar.image_url, ar.deezer_id,
       COUNT(CASE WHEN t.removed_at IS NULL THEN t.id END) AS track_count,
       COUNT(DISTINCT CASE WHEN t.removed_at IS NULL THEN t.album_id END) AS album_count,
       (SELECT COALESCE(al2.cover, t2.cover) FROM tracks t2 LEFT JOIN albums al2 ON al2.id = t2.album_id
         WHERE t2.artist_id = ar.id AND COALESCE(al2.cover, t2.cover) IS NOT NULL
         ORDER BY t2.added_at DESC LIMIT 1) AS cover,
       ar.liked, ar.liked_at,
       MAX(t.added_at) AS last_added_at
FROM artists ar
LEFT JOIN track_artists ta ON ta.artist_id = ar.id LEFT JOIN tracks t ON t.id = ta.track_id AND t.liked = 1 AND t.removed_at IS NULL
`;

export const TRACK_OF_ARTIST = 't.id IN (SELECT track_id FROM track_artists WHERE artist_id = ?)';
export const ALBUM_OF_ARTIST =
  '(al.artist_id = ? OR al.id IN (SELECT c.album_id FROM album_credits c JOIN artists x ON x.id = ? ' +
  'WHERE x.name_key = c.name_key OR (c.deezer_id IS NOT NULL AND x.deezer_id = c.deezer_id)))';
export const LIBRARY_ARTIST_HAVING = '(COUNT(t.id) > 0 OR ar.liked = 1)';

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function trackJson(r: Record<string, any>) {
  return {
    id: r.id,
    title: r.title,
    artist: r.artist ?? null,
    artist_id: r.artist_id ?? null,
    artist_credit: r.artist_credit || r.artist || null,
    album: r.album ?? null,
    album_id: r.album_id ?? null,
    track_no: r.track_no ?? null,
    disc_no: r.disc_no ?? null,
    year: r.year ?? null,
    duration: r.duration ?? null,
    cover: coverUrl(r.cover),
    liked: Boolean(r.liked),
    muted: Boolean(r.muted),
    removed_at: r.removed_at ?? null,
    source: r.source ?? null,
    yt_id: r.yt_id ?? null,
    play_count: Number(r.play_count ?? 0),
    added_at: r.added_at ?? null,
    last_played_at: r.last_played_at ?? null,
    stream: `/api/stream/${r.id}`,
    deletable: Boolean(r.managed),
    gain: loudnessGain(r.loudness),
  };
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function albumJson(r: Record<string, any>) {
  return {
    id: r.id,
    title: r.title,
    artist: r.artist ?? null,
    artist_id: r.artist_id ?? null,
    year: r.year ?? null,
    cover: coverUrl(r.cover),
    cover_raw: r.cover || null,
    liked: Boolean(r.liked),
    liked_at: r.liked_at ?? null,
    track_count: Number(r.track_count ?? 0),
    duration: Number(r.duration ?? 0),
    added_at: r.last_added_at || r.created_at || null,
  };
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function artistJson(r: Record<string, any>) {
  const image = r.image_url ? imageProxyUrl(r.image_url) : coverUrl(r.cover);
  return {
    id: r.id,
    name: r.name,
    image,
    cover: coverUrl(r.cover),
    cover_raw: r.cover || null,
    track_count: Number(r.track_count ?? 0),
    album_count: Number(r.album_count ?? 0),
    liked: Boolean(r.liked),
    liked_at: r.liked_at ?? null,
    deezer_id: r.deezer_id ?? null,
  };
}

export async function getTrack(db: D1Database, trackId: number) {
  const row = await db.prepare(`${TRACK_SELECT} WHERE t.id = ?`).bind(trackId).first();
  return row ? trackJson(row as Record<string, unknown>) : null;
}

export async function getTracks(db: D1Database, ids: (number | null | undefined)[]) {
  const clean = ids.filter((id): id is number => typeof id === 'number' && Number.isFinite(id));
  if (!clean.length) return [];
  const found = new Map<number, ReturnType<typeof trackJson>>();
  const unique = [...new Set(clean)];
  for (let start = 0; start < unique.length; start += 90) {
    const chunk = unique.slice(start, start + 90);
    const marks = chunk.map(() => '?').join(', ');
    const { results } = await db
      .prepare(`${TRACK_SELECT} WHERE t.id IN (${marks})`)
      .bind(...chunk)
      .all();
    for (const r of results ?? []) {
      const t = trackJson(r as Record<string, unknown>);
      found.set(t.id, t);
    }
  }
  return clean.map((id) => found.get(id)).filter((t): t is ReturnType<typeof trackJson> => Boolean(t));
}

export async function upsertArtist(db: D1Database, name: string | null | undefined): Promise<number> {
  const cleanName = (name || '').trim() || UNKNOWN_ARTIST;
  const key = nameKey(cleanName) || nameKey(UNKNOWN_ARTIST);
  const existing = await db.prepare('SELECT id FROM artists WHERE name_key = ?').bind(key).first<{ id: number }>();
  if (existing) return existing.id;
  const res = await db
    .prepare('INSERT INTO artists (name, name_key, created_at) VALUES (?, ?, ?)')
    .bind(cleanName, key, nowIso())
    .run();
  return Number(res.meta.last_row_id);
}

export async function upsertAlbum(
  db: D1Database,
  title: string | null | undefined,
  artistId: number,
  year: number | null = null,
  cover: string | null = null
): Promise<number | null> {
  const cleanTitle = (title || '').trim();
  if (!cleanTitle) return null;
  const key = nameKey(cleanTitle);
  const existing = await db
    .prepare('SELECT id, year, cover FROM albums WHERE artist_id = ? AND title_key = ?')
    .bind(artistId, key)
    .first<{ id: number; year: number | null; cover: string | null }>();
  if (existing) {
    if ((year && !existing.year) || (cover && !existing.cover)) {
      await db
        .prepare('UPDATE albums SET year = COALESCE(year, ?), cover = COALESCE(cover, ?) WHERE id = ?')
        .bind(year, cover, existing.id)
        .run();
    }
    return existing.id;
  }
  const res = await db
    .prepare('INSERT INTO albums (title, title_key, artist_id, year, cover, created_at) VALUES (?, ?, ?, ?, ?, ?)')
    .bind(cleanTitle, key, artistId, year, cover, nowIso())
    .run();
  return Number(res.meta.last_row_id);
}

export async function pruneOrphans(db: D1Database): Promise<void> {
  await db
    .prepare('DELETE FROM albums WHERE id NOT IN (SELECT DISTINCT album_id FROM tracks WHERE album_id IS NOT NULL)')
    .run();
  await db
    .prepare(
      'DELETE FROM artists WHERE id NOT IN (SELECT DISTINCT artist_id FROM tracks) ' +
        'AND id NOT IN (SELECT artist_id FROM albums) ' +
        'AND COALESCE(liked, 0) = 0 ' +
        'AND id NOT IN (SELECT artist_id FROM custom_mix_artists)'
    )
    .run();
}

export async function getSetting<T = unknown>(db: D1Database, key: string, fallback: T): Promise<T> {
  const row = await db.prepare('SELECT value FROM settings WHERE key = ?').bind(key).first<{ value: string | null }>();
  if (!row || row.value === null || row.value === undefined) return fallback;
  try {
    return JSON.parse(row.value) as T;
  } catch {
    return row.value as unknown as T;
  }
}

export async function setSetting(db: D1Database, key: string, value: unknown): Promise<void> {
  await db
    .prepare(
      'INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value'
    )
    .bind(key, JSON.stringify(value))
    .run();
}

export async function findExistingTrack(
  db: D1Database,
  opts: { video_id?: string | null; isrc?: string | null; title?: string | null; artist?: string | null }
): Promise<number | null> {
  if (opts.video_id) {
    const r = await db
      .prepare('SELECT id FROM tracks WHERE yt_id = ? ORDER BY id LIMIT 1')
      .bind(opts.video_id)
      .first<{ id: number }>();
    if (r) return r.id;
  }
  if (opts.isrc) {
    const r = await db
      .prepare('SELECT id FROM tracks WHERE UPPER(isrc) = ? ORDER BY id LIMIT 1')
      .bind(opts.isrc.trim().toUpperCase())
      .first<{ id: number }>();
    if (r) return r.id;
  }
  if (opts.title && opts.artist) {
    const tKey = nameKey(opts.title);
    const aKey = nameKey(opts.artist);
    if (tKey && aKey) {
      const { results } = await db
        .prepare(
          'SELECT t.id, t.title, ar.name AS artist FROM tracks t JOIN artists ar ON ar.id = t.artist_id WHERE ar.name_key = ?'
        )
        .bind(aKey)
        .all<{ id: number; title: string; artist: string }>();
      for (const row of results ?? []) {
        if (nameKey(row.title) === tKey) return row.id;
      }
    }
  }
  return null;
}

export async function radarPlaylistId(db: D1Database): Promise<number> {
  const row = await db.prepare("SELECT id FROM playlists WHERE kind = 'radar' LIMIT 1").first<{ id: number }>();
  if (row) return row.id;
  const ts = nowIso();
  const res = await db
    .prepare(
      "INSERT INTO playlists (name, kind, description, created_at, updated_at) VALUES ('Radar', 'radar', 'Nouveautés des artistes suivis, gardées trente jours sans like.', ?, ?)"
    )
    .bind(ts, ts)
    .run();
  return Number(res.meta.last_row_id);
}

export async function getPlaylistRow(db: D1Database, id: number) {
  const row = await db.prepare('SELECT * FROM playlists WHERE id = ?').bind(id).first();
  return row as Record<string, unknown> | null;
}

export async function playlistJson(db: D1Database, r: Record<string, unknown>) {
  const kind = String(r.kind);
  let covers: (string | null)[] = [];
  let trackCount = 0;
  let duration = 0;
  if (kind === 'imports') {
    const [cRows, stats] = await Promise.all([
      db
        .prepare(
          `SELECT ${TRACK_COVER_SQL} AS cover FROM tracks t LEFT JOIN albums al ON al.id = t.album_id
           WHERE t.source = 'import' AND t.removed_at IS NULL AND ${TRACK_COVER_SQL} IS NOT NULL
           GROUP BY ${TRACK_COVER_SQL} ORDER BY MAX(t.added_at) DESC LIMIT 4`
        )
        .all<{ cover: string }>(),
      db
        .prepare("SELECT COUNT(*) AS n, COALESCE(SUM(duration), 0) AS d FROM tracks WHERE source = 'import' AND removed_at IS NULL")
        .first<{ n: number; d: number }>(),
    ]);
    covers = (cRows.results ?? []).map((c) => coverUrl(c.cover));
    trackCount = Number(stats?.n ?? 0);
    duration = Number(stats?.d ?? 0);
  } else {
    const [cRows, stats] = await Promise.all([
      db
        .prepare(
          `SELECT ${TRACK_COVER_SQL} AS cover FROM playlist_tracks pt
           JOIN tracks t ON t.id = pt.track_id LEFT JOIN albums al ON al.id = t.album_id
           WHERE pt.playlist_id = ? AND t.removed_at IS NULL AND ${TRACK_COVER_SQL} IS NOT NULL
           GROUP BY ${TRACK_COVER_SQL} ORDER BY MIN(pt.added_at), MIN(pt.position) LIMIT 4`
        )
        .bind(r.id)
        .all<{ cover: string }>(),
      db
        .prepare(
          `SELECT COUNT(*) AS n, COALESCE(SUM(t.duration), 0) AS d FROM playlist_tracks pt
           JOIN tracks t ON t.id = pt.track_id WHERE pt.playlist_id = ? AND t.removed_at IS NULL`
        )
        .bind(r.id)
        .first<{ n: number; d: number }>(),
    ]);
    covers = (cRows.results ?? []).map((c) => coverUrl(c.cover));
    trackCount = Number(stats?.n ?? 0);
    duration = Number(stats?.d ?? 0);
  }
  return {
    id: r.id,
    name: r.name,
    kind,
    description: r.description ?? null,
    image: coverUrl(r.image as string | null),
    track_count: trackCount,
    duration,
    covers,
    created_at: r.created_at ?? null,
    updated_at: r.updated_at ?? null,
    editable: kind === 'user',
  };
}

export async function playlistTrackIds(db: D1Database, playlistId: number): Promise<number[]> {
  const row = await db.prepare('SELECT kind FROM playlists WHERE id = ?').bind(playlistId).first<{ kind: string }>();
  if (row?.kind === 'imports') {
    const { results } = await db
      .prepare("SELECT id FROM tracks WHERE source = 'import' AND removed_at IS NULL ORDER BY added_at DESC, id DESC")
      .all<{ id: number }>();
    return (results ?? []).map((r) => r.id);
  }
  const { results } = await db
    .prepare(
      'SELECT pt.track_id FROM playlist_tracks pt JOIN tracks t ON t.id = pt.track_id WHERE pt.playlist_id = ? AND t.removed_at IS NULL ORDER BY pt.position'
    )
    .bind(playlistId)
    .all<{ track_id: number }>();
  return (results ?? []).map((r) => r.track_id);
}

export async function listPlaylists(db: D1Database, includeRadar = true) {
  const sql = includeRadar
    ? "SELECT * FROM playlists ORDER BY CASE kind WHEN 'imports' THEN 0 WHEN 'radar' THEN 2 ELSE 1 END, updated_at DESC"
    : "SELECT * FROM playlists WHERE kind IN ('user', 'imports') ORDER BY CASE kind WHEN 'imports' THEN 0 ELSE 1 END, updated_at DESC";
  const { results } = await db.prepare(sql).all();
  const summaries = await Promise.all(
    (results ?? []).map((r) => playlistJson(db, r as Record<string, unknown>))
  );
  return summaries.filter((p) => p.kind !== 'imports' || p.track_count > 0);
}

export async function usedMediaBytes(db: D1Database): Promise<{ used: number; managed: number; count: number }> {
  const row = await db
    .prepare(
      'SELECT COUNT(*) AS n, COALESCE(SUM(size), 0) AS total, COALESCE(SUM(CASE WHEN managed = 1 THEN size ELSE 0 END), 0) AS managed FROM tracks'
    )
    .first<{ n: number; total: number; managed: number }>();
  return {
    used: Number(row?.total ?? 0),
    managed: Number(row?.managed ?? 0),
    count: Number(row?.n ?? 0),
  };
}

export async function absorbAlbum(db: D1Database, sourceId: number, targetId: number): Promise<void> {
  if (sourceId === targetId) return;
  const src = await db
    .prepare('SELECT liked, liked_at, cover, cover_locked, year, deezer_id FROM albums WHERE id = ?')
    .bind(sourceId)
    .first<Record<string, unknown>>();
  const dst = await db
    .prepare('SELECT liked, liked_at, cover, cover_locked, year, deezer_id FROM albums WHERE id = ?')
    .bind(targetId)
    .first<Record<string, unknown>>();
  if (!src || !dst) return;
  await db
    .prepare("UPDATE plays SET context_id = ? WHERE context_kind = 'album' AND context_id = ?")
    .bind(targetId, sourceId)
    .run();
  const sets: string[] = [];
  const vals: unknown[] = [];
  if (src.liked && !dst.liked) {
    sets.push('liked = 1', 'liked_at = ?');
    vals.push(src.liked_at || dst.liked_at);
  }
  if (src.cover && (!dst.cover || (src.cover_locked && !dst.cover_locked))) {
    sets.push('cover = ?', 'cover_locked = ?');
    vals.push(src.cover, src.cover_locked ? 1 : 0);
  }
  if (dst.year == null && src.year != null) {
    sets.push('year = ?');
    vals.push(src.year);
  }
  if (dst.deezer_id == null && src.deezer_id != null) {
    sets.push('deezer_id = ?');
    vals.push(src.deezer_id);
  }
  if (sets.length) {
    await db
      .prepare(`UPDATE albums SET ${sets.join(', ')} WHERE id = ?`)
      .bind(...vals, targetId)
      .run();
  }
}
