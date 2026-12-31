import { imageProxyUrl, nameKey } from './util';

const DEEZER_BASE = 'https://api.deezer.com';

export interface DeezerTrack {
  id: number | null;
  title: string;
  artist: string;
  artist_id: number | null;
  album: string | null;
  album_id: number | null;
  duration: number | null;
  isrc: string | null;
  track_position: number | null;
  disk_number: number | null;
  cover: string | null;
  release_date: string | null;
  preview: string | null;
}

export interface DeezerArtist {
  id: number | null;
  name: string;
  picture: string | null;
  nb_fan: number | null;
}

export interface DeezerAlbum {
  id: number | null;
  title: string;
  artist: string;
  artist_id: number | null;
  contributors: { id: number | null; name: string }[];
  release_date: string | null;
  record_type: string | null;
  cover: string | null;
  nb_tracks: number | null;
  tracks?: DeezerTrack[];
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function normTrack(d: any, album?: any): DeezerTrack {
  const al = d?.album && typeof d.album === 'object' ? d.album : album ?? {};
  const ar = d?.artist && typeof d.artist === 'object' ? d.artist : {};
  return {
    id: typeof d?.id === 'number' ? d.id : null,
    title: String(d?.title || ''),
    artist: String(ar?.name || ''),
    artist_id: typeof ar?.id === 'number' ? ar.id : null,
    album: al?.title ? String(al.title) : null,
    album_id: typeof al?.id === 'number' ? al.id : null,
    duration: typeof d?.duration === 'number' ? d.duration : null,
    isrc: d?.isrc || al?.isrc || null,
    track_position: typeof d?.track_position === 'number' ? d.track_position : null,
    disk_number: typeof d?.disk_number === 'number' ? d.disk_number : null,
    cover: al?.cover_xl || al?.cover_big || al?.cover_medium || al?.cover || d?.cover_xl || null,
    release_date: d?.release_date || al?.release_date || null,
    preview: d?.preview || null,
  };
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function normArtist(d: any): DeezerArtist {
  return {
    id: typeof d?.id === 'number' ? d.id : null,
    name: String(d?.name || ''),
    picture: d?.picture_xl || d?.picture_big || d?.picture_medium || d?.picture || null,
    nb_fan: typeof d?.nb_fan === 'number' ? d.nb_fan : null,
  };
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function normAlbum(d: any): DeezerAlbum {
  const ar = d?.artist && typeof d.artist === 'object' ? d.artist : {};
  const contributors = Array.isArray(d?.contributors)
    ? d.contributors
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        .filter((c: any) => c && c.name && (c.role || 'Main') === 'Main')
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        .map((c: any) => ({ id: typeof c.id === 'number' ? c.id : null, name: String(c.name) }))
    : [];
  return {
    id: typeof d?.id === 'number' ? d.id : null,
    title: String(d?.title || ''),
    artist: String(ar?.name || ''),
    artist_id: typeof ar?.id === 'number' ? ar.id : null,
    contributors,
    release_date: d?.release_date || null,
    record_type: d?.record_type || null,
    cover: d?.cover_xl || d?.cover_big || d?.cover_medium || d?.cover || null,
    nb_tracks: typeof d?.nb_tracks === 'number' ? d.nb_tracks : null,
  };
}

export function sortDeezerTracks(tracks: DeezerTrack[]): DeezerTrack[] {
  return [...tracks].sort((a, b) => {
    const da = a.disk_number && a.disk_number > 0 ? a.disk_number : 0;
    const db = b.disk_number && b.disk_number > 0 ? b.disk_number : 0;
    if (da !== db) return da - db;
    const pa = a.track_position && a.track_position > 0 ? a.track_position : 0;
    const pb = b.track_position && b.track_position > 0 ? b.track_position : 0;
    if (pa !== pb) return pa - pb;
    const ta = nameKey(a.title);
    const tb = nameKey(b.title);
    if (ta !== tb) return ta.localeCompare(tb);
    return (a.id ?? 0) - (b.id ?? 0);
  });
}

async function dzFetch(path: string, params?: Record<string, string | number>, ttlSec = 3600) {
  const url = new URL(DEEZER_BASE + path);
  if (params) {
    for (const [k, v] of Object.entries(params)) url.searchParams.set(k, String(v));
  }
  const cacheKey = new Request(url.toString(), { method: 'GET' });
  const cache = typeof caches !== 'undefined' ? (caches as unknown as { default: Cache }).default : null;
  if (cache) {
    const hit = await cache.match(cacheKey);
    if (hit) {
      try {
        return await hit.json();
      } catch {
        // ignore corrupt cache
      }
    }
  }
  try {
    const res = await fetch(url.toString(), {
      headers: { 'User-Agent': 'Melos', Accept: 'application/json' },
      signal: AbortSignal.timeout(5000),
    });
    if (!res.ok) return null;
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const data = (await res.json()) as any;
    if (!data || typeof data !== 'object' || data.error) return null;
    if (cache && ttlSec > 0) {
      const toCache = new Response(JSON.stringify(data), {
        headers: { 'Content-Type': 'application/json', 'Cache-Control': `public, max-age=${ttlSec}` },
      });
      await cache.put(cacheKey, toCache).catch(() => {});
    }
    return data;
  } catch {
    return null;
  }
}

export async function searchTrack(query: string, limit = 10): Promise<DeezerTrack[]> {
  if (!query.trim()) return [];
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const data = (await dzFetch('/search', { q: query.trim(), limit }, 3600)) as any;
  if (!Array.isArray(data?.data)) return [];
  return data.data.map((r: unknown) => normTrack(r));
}

export async function searchArtist(query: string, limit = 5): Promise<DeezerArtist[]> {
  if (!query.trim()) return [];
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const data = (await dzFetch('/search/artist', { q: query.trim(), limit }, 3600)) as any;
  if (!Array.isArray(data?.data)) return [];
  return data.data.map((r: unknown) => normArtist(r));
}

export async function getArtist(id: number): Promise<DeezerArtist | null> {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const data = (await dzFetch(`/artist/${id}`, undefined, 6 * 3600)) as any;
  if (!data?.id) return null;
  return normArtist(data);
}

export async function getTopTracks(deezerId: number, limit = 10): Promise<DeezerTrack[]> {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const data = (await dzFetch(`/artist/${deezerId}/top`, { limit }, 7 * 86400)) as any;
  if (!Array.isArray(data?.data)) return [];
  return data.data.slice(0, limit).map((r: unknown) => normTrack(r));
}

export async function getArtistAlbums(deezerId: number, limit = 100, maxAlbums = 500): Promise<DeezerAlbum[]> {
  const out: DeezerAlbum[] = [];
  const seen = new Set<number>();
  let index = 0;
  for (let page = 0; page < 5; page++) {
    const params: Record<string, string | number> = { limit: Math.min(limit, 100) };
    if (index) params.index = index;
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const data = (await dzFetch(`/artist/${deezerId}/albums`, params, 6 * 3600)) as any;
    if (!data || !Array.isArray(data.data)) break;
    for (const raw of data.data) {
      const al = normAlbum(raw);
      if (al.id !== null) {
        if (seen.has(al.id)) continue;
        seen.add(al.id);
      }
      out.push(al);
      if (out.length >= maxAlbums) break;
    }
    if (out.length >= maxAlbums || !data.next) break;
    try {
      const nextUrl = new URL(String(data.next));
      index = Number(nextUrl.searchParams.get('index')) || index + data.data.length;
    } catch {
      break;
    }
  }
  out.sort((a, b) => (b.release_date || '').localeCompare(a.release_date || ''));
  return out;
}

export async function getAlbum(albumId: number): Promise<DeezerAlbum | null> {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const data = (await dzFetch(`/album/${albumId}`, undefined, 7 * 86400)) as any;
  if (!data?.id) return null;
  const result = normAlbum(data);
  const rows = Array.isArray(data?.tracks?.data) ? data.tracks.data : [];
  const tracks = rows.map((r: unknown) => normTrack(r, data));
  if (tracks.length && !tracks.some((t: DeezerTrack) => t.track_position)) {
    tracks.forEach((t: DeezerTrack, i: number) => {
      t.track_position = i + 1;
      t.disk_number = t.disk_number || 1;
    });
  }
  result.tracks = sortDeezerTracks(tracks);
  return result;
}

export function proxiedDeezerCover(url: string | null | undefined): string | null {
  return url ? imageProxyUrl(url) : null;
}
