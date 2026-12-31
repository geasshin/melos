import type { App } from '../env';
import { HttpError } from '../env';
import { getTracks, TRACK_SELECT, trackJson } from '../db';
import { localDay, nowIso, seededRng, sha1Hex } from '../util';

const DAILY_SLOT = 1;
const DAILY_SIZE = 30;
const DAILY_MIN_LIBRARY = 6;
const DAILY_ARTIST_MAX = 3;
const RECENT_SLOT = 4;
const RECENT_LATEST = 30;
const RECENT_MIN = 5;
const RECENT_HUE = 35;
const LOOP_SLOT = 6;
const LOOP_DAYS = 14;
const LOOP_MIN = 8;
const LOOP_MAX = 30;
const LOOP_HUE = 300;
const NEGLECTED_DAYS = 60;
const NEGLECTED_MIN_PLAYS = 3;
const STARTED_MAX_PLAYS = 2;
const FAMILIAR_MIN_PLAYS = 3;
const HALF_LIFE_DAYS = 14.0;

type Track = ReturnType<typeof trackJson>;

function subtitleOf(tracks: Track[]): string {
  const names: string[] = [];
  for (const t of tracks) {
    const n = (t.artist || '').trim();
    if (n && !names.includes(n)) names.push(n);
    if (names.length >= 3) break;
  }
  if (!names.length) return '';
  if (names.length === 1) return names[0];
  if (names.length === 2) return `${names[0]} et ${names[1]}`;
  return `${names[0]}, ${names[1]} et plus`;
}

function weightedSample<T extends { id: number }>(pool: T[], weight: (t: T) => number, rng: () => number): T[] {
  return pool
    .map((t) => ({ t, score: Math.pow(Math.max(rng(), 1e-9), 1.0 / Math.max(weight(t), 1e-6)) }))
    .sort((a, b) => b.score - a.score || a.t.id - b.t.id)
    .map((x) => x.t);
}

function interleaveByArtist(tracks: Track[], rng: () => number): Track[] {
  const groups = new Map<number | null, Track[]>();
  for (const t of tracks) {
    const k = t.artist_id;
    const list = groups.get(k) ?? [];
    list.push(t);
    groups.set(k, list);
  }
  const out: Track[] = [];
  let last: number | null | undefined = undefined;
  while (out.length < tracks.length) {
    let keys = [...groups.entries()].filter(([, arr]) => arr.length > 0 && arr[0].artist_id !== last);
    if (!keys.length) keys = [...groups.entries()].filter(([, arr]) => arr.length > 0);
    if (!keys.length) break;
    const maxLen = Math.max(...keys.map(([, arr]) => arr.length));
    const best = keys.filter(([, arr]) => arr.length === maxLen);
    const chosen = best[Math.floor(rng() * best.length)];
    const next = chosen[1].shift()!;
    out.push(next);
    last = next.artist_id;
  }
  return out;
}

async function baseHue(kind: string, slot: number): Promise<number> {
  if (kind === 'discovery') return 140;
  if (kind === 'recent') return RECENT_HUE;
  if (kind === 'loop') return LOOP_HUE;
  const h = await sha1Hex(new TextEncoder().encode(`slot:${slot}`));
  return parseInt(h.slice(0, 12), 16) % 360;
}

async function summarizeMixRow(db: D1Database, row: Record<string, unknown>, hue: number) {
  let entries: unknown[] = [];
  try {
    entries = JSON.parse(String(row.track_ids || '[]'));
  } catch {
    entries = [];
  }
  const ids = entries.filter((e): e is number => typeof e === 'number');
  const tracks = await getTracks(db, ids);
  const covers: string[] = [];
  for (const t of tracks) {
    if (t.cover && !covers.includes(t.cover)) covers.push(t.cover);
    if (covers.length >= 4) break;
  }
  return {
    mix: {
      id: row.id,
      slot: row.slot,
      kind: row.kind,
      name: row.name,
      subtitle: row.subtitle,
      day: row.day,
      track_count: tracks.length,
      duration: tracks.reduce((s, t) => s + (Number(t.duration) || 0), 0),
      covers,
      seed_artist_id: row.seed_artist_id ?? null,
      hue,
    },
    tracks,
    catalog: [] as unknown[],
  };
}

export async function ensureTodayMixes(db: D1Database, force = false, day = localDay()) {
  if (!force) {
    const { results } = await db
      .prepare('SELECT * FROM mixes WHERE day = ? ORDER BY slot')
      .bind(day)
      .all<Record<string, unknown>>();
    if (results && results.length > 0) {
      const used = new Set<number>();
      const planned: { row: Record<string, unknown>; hue: number }[] = [];
      for (const row of results) {
        let hue = await baseHue(String(row.kind), Number(row.slot));
        for (let i = 0; i < 6 && used.has(Math.floor(hue / 60)); i++) hue = (hue + 60) % 360;
        used.add(Math.floor(hue / 60));
        planned.push({ row, hue });
      }
      const items = (await Promise.all(planned.map((p) => summarizeMixRow(db, p.row, p.hue)))).map((s) => s.mix);
      return { day, items };
    }
  }

  const now = new Date();
  const { results: trackRows } = await db
    .prepare(`${TRACK_SELECT} WHERE t.liked = 1 AND t.muted = 0 AND t.removed_at IS NULL ORDER BY t.id`)
    .all<Record<string, unknown>>();
  const likedAtMap = new Map<number, string>();
  const tracks = (trackRows ?? []).map((r) => {
    const t = trackJson(r);
    if (r.liked_at) likedAtMap.set(t.id, String(r.liked_at));
    return t;
  });

  if (!tracks.length) {
    return { day, items: [] };
  }

  const loopCut = new Date(now.getTime() - LOOP_DAYS * 86400 * 1000).toISOString().replace(/\.\d{3}Z$/, 'Z');
  const neglectCut = new Date(now.getTime() - NEGLECTED_DAYS * 86400 * 1000).toISOString().replace(/\.\d{3}Z$/, 'Z');
  const addedCut = new Date(now.getTime() - 30 * 86400 * 1000).toISOString().replace(/\.\d{3}Z$/, 'Z');

  const { results: loopRows } = await db
    .prepare(
      `SELECT p.track_id, COUNT(*) AS plays FROM plays p JOIN tracks t ON t.id = p.track_id
       WHERE p.played_at >= ? AND (p.completed = 1 OR COALESCE(p.seconds, 0) > 30) AND t.liked = 1 AND t.muted = 0 AND t.removed_at IS NULL
       GROUP BY p.track_id ORDER BY plays DESC, p.track_id`
    )
    .bind(loopCut)
    .all<{ track_id: number; plays: number }>();

  const recentPlays = new Map<number, number>();
  for (const r of loopRows ?? []) recentPlays.set(r.track_id, Number(r.plays));

  const byId = new Map(tracks.map((t) => [t.id, t]));
  const recent = [...tracks]
    .sort((a, b) => (likedAtMap.get(b.id) || '').localeCompare(likedAtMap.get(a.id) || '') || b.id - a.id)
    .slice(0, RECENT_LATEST);
  const loop = (loopRows ?? [])
    .map((r) => byId.get(r.track_id))
    .filter((t): t is Track => Boolean(t))
    .slice(0, LOOP_MAX);

  // Artist affinity
  const affinity = new Map<number, number>();
  const owned = new Map<number, number>();
  const played = new Map<number, number>();
  for (const t of tracks) {
    const aid = t.artist_id ?? 0;
    owned.set(aid, (owned.get(aid) ?? 0) + 1);
    if (t.play_count > 0 || recentPlays.has(t.id)) played.set(aid, (played.get(aid) ?? 0) + 1);
    affinity.set(aid, (affinity.get(aid) ?? 0) + 2.05 + (t.added_at && t.added_at >= addedCut ? 0.5 : 0));
  }
  const { results: playRows } = await db
    .prepare('SELECT t.artist_id, p.played_at FROM plays p JOIN tracks t ON t.id = p.track_id WHERE t.liked = 1')
    .all<{ artist_id: number; played_at: string }>();
  for (const p of playRows ?? []) {
    const ageDays = Math.max(0, (now.getTime() - new Date(p.played_at).getTime()) / 86400000);
    affinity.set(p.artist_id, (affinity.get(p.artist_id) ?? 0) + Math.exp(-ageDays / HALF_LIFE_DAYS));
  }
  const topAff = Math.max(...affinity.values(), 1.0);

  const plans: { slot: number; kind: string; name: string; subtitle: string; ids: number[] }[] = [];
  if (recent.length >= RECENT_MIN) {
    plans.push({
      slot: RECENT_SLOT,
      kind: 'recent',
      name: 'Nouveautés',
      subtitle: 'Les derniers ajouts à la bibliothèque',
      ids: recent.map((t) => t.id),
    });
  }
  if (loop.length >= LOOP_MIN) {
    plans.push({
      slot: LOOP_SLOT,
      kind: 'loop',
      name: 'En boucle',
      subtitle: 'Les plus écoutés des quatorze derniers jours',
      ids: loop.map((t) => t.id),
    });
  }

  // Daily mix (30 tracks)
  const recentIds = new Set(recent.length >= RECENT_MIN ? recent.map((t) => t.id) : []);
  const freeCount = tracks.filter((t) => !recentIds.has(t.id)).length;
  const excluded = freeCount >= DAILY_SIZE ? recentIds : new Set<number>();

  const rotation: Track[] = [];
  const neglected: Track[] = [];
  const explore: Track[] = [];
  for (const t of tracks) {
    if (excluded.has(t.id)) continue;
    const aid = t.artist_id ?? 0;
    if (recentPlays.has(t.id)) rotation.push(t);
    else if (t.play_count >= NEGLECTED_MIN_PLAYS && (t.last_played_at || '') < neglectCut) neglected.push(t);
    else if (t.play_count >= 1 && t.play_count <= STARTED_MAX_PLAYS) explore.push(t);
    else if (t.play_count === 0 && (played.get(aid) ?? 0) / (owned.get(aid) ?? 1) < 0.5) explore.push(t);
  }

  const rng = seededRng(`${day}:${DAILY_SLOT}`);
  const picked: Track[] = [];
  const taken = new Set<number>();
  const perArtist = new Map<number, number>();
  const qRot = Math.round(DAILY_SIZE / 3);
  const qNeg = Math.round(DAILY_SIZE / 4);
  const qExp = DAILY_SIZE - qRot - qNeg;

  const take = (pool: Track[], count: number, weight: (t: Track) => number, cap: number) => {
    let left = count;
    for (const t of weightedSample(pool, weight, rng)) {
      if (left <= 0) break;
      if (taken.has(t.id)) continue;
      const aid = t.artist_id ?? 0;
      if ((perArtist.get(aid) ?? 0) >= cap) continue;
      picked.push(t);
      taken.add(t.id);
      perArtist.set(aid, (perArtist.get(aid) ?? 0) + 1);
      left -= 1;
    }
  };

  const bestW = (t: Track) => 2.0 + Math.log1p(t.play_count) + (affinity.get(t.artist_id ?? 0) ?? 0) / topAff;
  take(rotation, qRot, (t) => recentPlays.get(t.id) ?? 1, DAILY_ARTIST_MAX);
  take(neglected, qNeg, (t) => 1 + Math.log1p(t.play_count), DAILY_ARTIST_MAX);
  take(explore, qExp, (t) => 1 + (affinity.get(t.artist_id ?? 0) ?? 0) / topAff, DAILY_ARTIST_MAX);
  take([...rotation, ...neglected, ...explore], DAILY_SIZE - picked.length, bestW, DAILY_ARTIST_MAX);
  const rest = tracks.filter((t) => !taken.has(t.id) && !excluded.has(t.id));
  take(rest, DAILY_SIZE - picked.length, bestW, DAILY_ARTIST_MAX);
  for (let cap = DAILY_ARTIST_MAX + 1; picked.length < DAILY_SIZE && cap <= DAILY_SIZE; cap++) {
    take(rest, DAILY_SIZE - picked.length, bestW, cap);
  }

  if (picked.length >= DAILY_MIN_LIBRARY) {
    const ordered = interleaveByArtist(picked, rng);
    const familiar = ordered.filter((t) => recentPlays.has(t.id) || t.play_count >= FAMILIAR_MIN_PLAYS);
    const head = familiar.slice(0, 2);
    const headIds = new Set(head.map((t) => t.id));
    const finalOrder = [...head, ...ordered.filter((t) => !headIds.has(t.id))];
    plans.unshift({
      slot: DAILY_SLOT,
      kind: 'daily',
      name: 'Mix quotidien',
      subtitle: subtitleOf(finalOrder),
      ids: finalOrder.map((t) => t.id),
    });
  }

  const ts = nowIso();
  const stmts = [
    db.prepare('DELETE FROM mixes WHERE day <= ?').bind(day),
    ...plans.map((p) =>
      db
        .prepare(
          'INSERT OR REPLACE INTO mixes (day, slot, kind, name, subtitle, seed_artist_id, track_ids, created_at) VALUES (?, ?, ?, ?, ?, NULL, ?, ?)'
        )
        .bind(day, p.slot, p.kind, p.name, p.subtitle, JSON.stringify(p.ids), ts)
    ),
  ];
  await db.batch(stmts);

  const { results: saved } = await db
    .prepare('SELECT * FROM mixes WHERE day = ? ORDER BY slot')
    .bind(day)
    .all<Record<string, unknown>>();
  const used = new Set<number>();
  const planned: { row: Record<string, unknown>; hue: number }[] = [];
  for (const row of saved ?? []) {
    let hue = await baseHue(String(row.kind), Number(row.slot));
    for (let i = 0; i < 6 && used.has(Math.floor(hue / 60)); i++) hue = (hue + 60) % 360;
    used.add(Math.floor(hue / 60));
    planned.push({ row, hue });
  }
  const items = (await Promise.all(planned.map((p) => summarizeMixRow(db, p.row, p.hue)))).map((s) => s.mix);
  return { day, items };
}

export function registerMixRoutes(app: App) {
  app.get('/api/mixes', async (c) => c.json(await ensureTodayMixes(c.env.DB, false)));

  app.post('/api/mixes/regenerate', async (c) => c.json(await ensureTodayMixes(c.env.DB, true)));

  app.get('/api/mixes/:id', async (c) => {
    const rawId = c.req.param('id');
    if (!/^\d+$/.test(rawId)) throw new HttpError(404, 'Mix introuvable.', 'mix_not_found');
    const row = await c.env.DB.prepare('SELECT * FROM mixes WHERE id = ?')
      .bind(Number(rawId))
      .first<Record<string, unknown>>();
    if (!row) throw new HttpError(404, 'Mix introuvable.', 'mix_not_found');
    const hue = await baseHue(String(row.kind), Number(row.slot));
    return c.json(await summarizeMixRow(c.env.DB, row, hue));
  });

  app.get('/api/discoveries', (c) => c.json({ items: [] }));
}
