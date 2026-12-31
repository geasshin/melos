import type { App } from '../env';
import { APP_VERSION, HttpError } from '../env';
import {
  COVER_NAME_RE,
  hostAllowed,
  MAX_IMAGE_BYTES,
  sniffImageMime,
} from '../util';

function parseSingleRange(header: string | null, size: number): [number, number] | null | 'invalid' {
  if (!header) return null;
  const first = header.split(',')[0].trim();
  const m = /^bytes=(\d*)-(\d*)$/.exec(first);
  if (!m || (m[1] === '' && m[2] === '')) return 'invalid';
  let start: number;
  let end: number;
  if (m[1] === '') {
    const suffix = Number(m[2]);
    if (!Number.isFinite(suffix) || suffix <= 0) return 'invalid';
    start = Math.max(0, size - suffix);
    end = size - 1;
  } else {
    start = Number(m[1]);
    end = m[2] === '' ? size - 1 : Math.min(Number(m[2]), size - 1);
  }
  if (!Number.isFinite(start) || !Number.isFinite(end) || size === 0 || start >= size || start > end) {
    return 'invalid';
  }
  return [start, end];
}

export function registerMediaRoutes(app: App) {
  app.get('/api/health', (c) =>
    c.json({
      ok: true,
      app: 'Melos',
      version: APP_VERSION,
      mode: 'cloud',
    })
  );

  app.get('/api/version', (c) =>
    c.json({
      version: APP_VERSION,
      mode: 'cloud',
    })
  );

  const handleStream = async (c: { req: { param: (k: string) => string; header: (k: string) => string | undefined; raw: Request; method: string }; env: { DB: D1Database; MEDIA: R2Bucket } }) => {
    const rawId = c.req.param('id');
    if (!/^\d+$/.test(rawId)) {
      throw new HttpError(404, 'Morceau introuvable.', 'track_not_found');
    }
    const trackId = Number(rawId);
    const row = await c.env.DB.prepare('SELECT r2_key, mime, size FROM tracks WHERE id = ?')
      .bind(trackId)
      .first<{ r2_key: string; mime: string | null; size: number | null }>();
    if (!row || !row.r2_key) {
      throw new HttpError(404, 'Morceau introuvable.', 'track_not_found');
    }

    const key = row.r2_key;
    const isHead = c.req.method === 'HEAD';
    const rangeHeader = c.req.header('Range') ?? null;

    if (isHead) {
      const head = await c.env.MEDIA.head(key);
      if (!head) {
        throw new HttpError(404, 'Le fichier de ce morceau est absent du stockage.', 'file_missing');
      }
      const headers = new Headers();
      head.writeHttpMetadata(headers);
      headers.set('Content-Type', row.mime || headers.get('Content-Type') || 'audio/mp4');
      headers.set('Accept-Ranges', 'bytes');
      headers.set('Content-Length', String(head.size));
      headers.set('ETag', head.httpEtag);
      headers.set('Cache-Control', 'private, max-age=86400');
      headers.set('X-Content-Type-Options', 'nosniff');
      return new Response(null, { status: 200, headers });
    }

    // Validate range bounds explicitly when size is known to always return a strict 416
    if (rangeHeader && row.size && row.size > 0) {
      const check = parseSingleRange(rangeHeader, row.size);
      if (check === 'invalid') {
        return new Response(null, {
          status: 416,
          headers: {
            'Content-Range': `bytes */${row.size}`,
            'Accept-Ranges': 'bytes',
            'Content-Length': '0',
            'Content-Type': row.mime || 'audio/mp4',
            'X-Content-Type-Options': 'nosniff',
          },
        });
      }
    }

    let object: R2ObjectBody | null;
    try {
      object = await c.env.MEDIA.get(
        key,
        rangeHeader ? { range: c.req.raw.headers } : undefined
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : '';
      if (msg.includes('10039') || msg.toLowerCase().includes('range')) {
        const total = row.size ? String(row.size) : '*';
        return new Response(null, {
          status: 416,
          headers: {
            'Content-Range': `bytes */${total}`,
            'Accept-Ranges': 'bytes',
            'Content-Length': '0',
          },
        });
      }
      throw err;
    }

    if (!object) {
      throw new HttpError(404, 'Le fichier de ce morceau est absent du stockage.', 'file_missing');
    }

    const headers = new Headers();
    object.writeHttpMetadata(headers);
    headers.set('Content-Type', row.mime || headers.get('Content-Type') || 'audio/mp4');
    headers.set('Accept-Ranges', 'bytes');
    headers.set('ETag', object.httpEtag);
    headers.set('Cache-Control', 'private, max-age=86400');
    headers.set('X-Content-Type-Options', 'nosniff');

    const totalSize = object.size;
    if (rangeHeader && 'range' in object && object.range) {
      const rng = object.range as { offset?: number; length?: number; suffix?: number };
      let offset: number;
      let length: number;
      if (typeof rng.suffix === 'number') {
        length = Math.min(rng.suffix, totalSize);
        offset = totalSize - length;
      } else {
        offset = rng.offset ?? 0;
        length = rng.length ?? totalSize - offset;
      }
      if (offset >= totalSize || length <= 0 || offset + length > totalSize) {
        return new Response(null, {
          status: 416,
          headers: {
            'Content-Range': `bytes */${totalSize}`,
            'Accept-Ranges': 'bytes',
            'Content-Length': '0',
          },
        });
      }
      headers.set('Content-Range', `bytes ${offset}-${offset + length - 1}/${totalSize}`);
      headers.set('Content-Length', String(length));
      return new Response(object.body, { status: 206, headers });
    }

    headers.set('Content-Length', String(totalSize));
    return new Response(object.body, { status: 200, headers });
  };

  app.get('/api/stream/:id', (c) => handleStream(c));
  app.on('HEAD', '/api/stream/:id', (c) => handleStream(c));

  const handleCover = async (c: { req: { param: (k: string) => string; method: string }; env: { MEDIA: R2Bucket } }) => {
    const name = c.req.param('name');
    if (!COVER_NAME_RE.test(name)) {
      throw new HttpError(404, 'Pochette introuvable.', 'cover_not_found');
    }
    const key = `covers/${name}`;
    if (c.req.method === 'HEAD') {
      const head = await c.env.MEDIA.head(key);
      if (!head) throw new HttpError(404, 'Pochette introuvable.', 'cover_not_found');
      const headers = new Headers();
      head.writeHttpMetadata(headers);
      headers.set('Content-Length', String(head.size));
      headers.set('ETag', head.httpEtag);
      headers.set('Cache-Control', 'private, max-age=31536000, immutable');
      headers.set('X-Content-Type-Options', 'nosniff');
      return new Response(null, { status: 200, headers });
    }
    const obj = await c.env.MEDIA.get(key);
    if (!obj) {
      throw new HttpError(404, 'Pochette introuvable.', 'cover_not_found');
    }
    const headers = new Headers();
    obj.writeHttpMetadata(headers);
    if (!headers.get('Content-Type')) {
      headers.set(
        'Content-Type',
        name.endsWith('.png') ? 'image/png' : name.endsWith('.webp') ? 'image/webp' : 'image/jpeg'
      );
    }
    headers.set('Content-Length', String(obj.size));
    headers.set('ETag', obj.httpEtag);
    headers.set('Cache-Control', 'private, max-age=31536000, immutable');
    headers.set('X-Content-Type-Options', 'nosniff');
    return new Response(obj.body, { status: 200, headers });
  };

  app.get('/media/covers/:name', (c) => handleCover(c));
  app.on('HEAD', '/media/covers/:name', (c) => handleCover(c));

  app.get('/api/image', async (c) => {
    const target = c.req.query('u') || '';
    if (!target || !hostAllowed(target)) {
      throw new HttpError(400, 'Image refusée.', 'image_host_refused');
    }
    const cache = typeof caches !== 'undefined' ? (caches as unknown as { default: Cache }).default : null;
    const cacheReq = new Request(c.req.url, { method: 'GET' });
    if (cache) {
      const hit = await cache.match(cacheReq);
      if (hit) return hit;
    }
    let upstream: Response;
    try {
      upstream = await fetch(target, {
        headers: {
          'User-Agent':
            'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15',
          Accept: 'image/*',
        },
        signal: AbortSignal.timeout(8000),
      });
    } catch {
      throw new HttpError(502, 'Image indisponible.', 'image_unavailable');
    }
    if (!upstream.ok) {
      throw new HttpError(502, 'Image indisponible.', 'image_unavailable');
    }
    const buf = new Uint8Array(await upstream.arrayBuffer());
    if (buf.byteLength > MAX_IMAGE_BYTES) {
      throw new HttpError(502, 'Image trop volumineuse.', 'image_unavailable');
    }
    const mime = sniffImageMime(buf) || upstream.headers.get('Content-Type') || 'image/jpeg';
    const resp = new Response(buf, {
      status: 200,
      headers: {
        'Content-Type': mime,
        'Content-Length': String(buf.byteLength),
        'Cache-Control': 'private, max-age=604800',
        'X-Content-Type-Options': 'nosniff',
      },
    });
    if (cache) {
      c.executionCtx.waitUntil(cache.put(cacheReq, resp.clone()).catch(() => {}));
    }
    return resp;
  });
}
