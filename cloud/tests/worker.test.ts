import { describe, it, expect, beforeEach } from 'vitest';
// @ts-expect-error better-sqlite3 types not bundled
import Database from 'better-sqlite3';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { createApp, runScheduledTasks } from '../src/index';
import { hashPassword } from '../src/auth';
import type { Env } from '../src/env';

// Minimal D1 adapter backed by better-sqlite3 for fast, faithful unit & contract tests
class SqliteD1Prepared {
  constructor(private db: Database.Database, private sql: string, private params: unknown[] = []) {}
  bind(...values: unknown[]) {
    return new SqliteD1Prepared(this.db, this.sql, values);
  }
  async first<T = unknown>(): Promise<T | null> {
    const stmt = this.db.prepare(this.sql);
    const row = stmt.get(...this.params) as T | undefined;
    return row ?? null;
  }
  async all<T = unknown>(): Promise<{ results: T[] }> {
    const stmt = this.db.prepare(this.sql);
    return { results: stmt.all(...this.params) as T[] };
  }
  async run(): Promise<{ meta: { changes: number; last_row_id: number } }> {
    const stmt = this.db.prepare(this.sql);
    const info = stmt.run(...this.params);
    return { meta: { changes: info.changes, last_row_id: Number(info.lastInsertRowid) } };
  }
}

class SqliteD1 {
  db: Database.Database;
  constructor() {
    this.db = new Database(':memory:');
    this.db.pragma('foreign_keys = ON');
    const sql = readFileSync(resolve(__dirname, '../migrations/0001_init.sql'), 'utf-8');
    this.db.exec(sql);
  }
  prepare(sql: string) {
    return new SqliteD1Prepared(this.db, sql);
  }
  async batch(stmts: SqliteD1Prepared[]) {
    const results: unknown[] = [];
    const tx = this.db.transaction((list: SqliteD1Prepared[]) => {
      for (const s of list) {
        const stmt = this.db.prepare((s as unknown as { sql: string }).sql);
        const params = (s as unknown as { params: unknown[] }).params;
        if (stmt.reader) {
          results.push({ results: stmt.all(...params) });
        } else {
          const info = stmt.run(...params);
          results.push({ meta: { changes: info.changes, last_row_id: Number(info.lastInsertRowid) } });
        }
      }
    });
    tx(stmts);
    return results;
  }
}

// Minimal in-memory R2 adapter supporting Range requests (offset/length/suffix)
class MemoryR2 {
  objects = new Map<string, { data: Uint8Array; httpMetadata?: R2HTTPMetadata }>();
  async put(key: string, value: ReadableStream | ArrayBuffer | ArrayBufferView | string, opts?: R2PutOptions) {
    let bytes: Uint8Array;
    if (typeof value === 'string') {
      bytes = new TextEncoder().encode(value);
    } else if (value instanceof ReadableStream) {
      const buf = await new Response(value).arrayBuffer();
      bytes = new Uint8Array(buf);
    } else if (value instanceof ArrayBuffer) {
      bytes = new Uint8Array(value);
    } else {
      bytes = new Uint8Array(value.buffer, value.byteOffset, value.byteLength);
    }
    this.objects.set(key, { data: bytes.slice(), httpMetadata: opts?.httpMetadata as R2HTTPMetadata | undefined });
    return { key, size: bytes.byteLength, httpEtag: `"etag-${bytes.byteLength}"` };
  }
  async head(key: string) {
    const obj = this.objects.get(key);
    if (!obj) return null;
    return {
      key,
      size: obj.data.byteLength,
      httpEtag: `"etag-${obj.data.byteLength}"`,
      writeHttpMetadata: (h: Headers) => {
        if (obj.httpMetadata?.contentType) h.set('Content-Type', obj.httpMetadata.contentType);
      },
    };
  }
  async get(key: string, opts?: { range?: Headers | R2Range }) {
    const obj = this.objects.get(key);
    if (!obj) return null;
    const size = obj.data.byteLength;
    let offset = 0;
    let length = size;
    let range: { offset: number; length: number } | undefined;
    if (opts?.range instanceof Headers) {
      const raw = opts.range.get('Range');
      if (raw) {
        const m = /^bytes=(\d*)-(\d*)$/.exec(raw.trim());
        if (!m || (m[1] === '' && m[2] === '')) throw new Error('Invalid range (10039)');
        if (m[1] === '') {
          const suffix = Number(m[2]);
          length = Math.min(suffix, size);
          offset = size - length;
        } else {
          offset = Number(m[1]);
          const end = m[2] === '' ? size - 1 : Math.min(Number(m[2]), size - 1);
          if (offset >= size || offset > end) throw new Error('Invalid range (10039)');
          length = end - offset + 1;
        }
        range = { offset, length };
      }
    }
    const slice = obj.data.slice(offset, offset + length);
    return {
      key,
      size,
      httpEtag: `"etag-${size}"`,
      range,
      body: new ReadableStream({
        start(ctrl) {
          ctrl.enqueue(slice);
          ctrl.close();
        },
      }),
      writeHttpMetadata: (h: Headers) => {
        if (obj.httpMetadata?.contentType) h.set('Content-Type', obj.httpMetadata.contentType);
      },
    };
  }
  async delete(key: string) {
    this.objects.delete(key);
  }
  async list(opts?: { prefix?: string }) {
    const prefix = opts?.prefix || '';
    return {
      objects: [...this.objects.keys()].filter((k) => k.startsWith(prefix)).map((key) => ({ key })),
      truncated: false,
    };
  }
}

describe('Melos Cloud Worker', () => {
  let d1: SqliteD1;
  let r2: MemoryR2;
  let env: Env;
  let app: ReturnType<typeof createApp>;
  const PASSWORD = 'super-secret-password-123';
  const SYNC_TOKEN = 'sync-token-abc-123';
  const SESSION_SECRET = '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef';

  beforeEach(async () => {
    d1 = new SqliteD1();
    r2 = new MemoryR2();
    const hash = await hashPassword(PASSWORD, 10000);
    env = {
      DB: d1 as unknown as D1Database,
      MEDIA: r2 as unknown as R2Bucket,
      ASSETS: { fetch: async () => new Response('<html>Melos</html>', { headers: { 'Content-Type': 'text/html' } }) } as unknown as Fetcher,
      AUTH_PASSWORD_HASH: hash,
      SESSION_SECRET,
      SYNC_TOKEN,
      RP_NAME: 'Melos',
      CLOUD_R2_QUOTA_BYTES: '1000', // tiny quota for testing 507 guard
    };
    app = createApp();
  });

  async function req(path: string, init: RequestInit = {}) {
    return app.request(`https://melos.example${path}`, init, env);
  }

  async function login(): Promise<string> {
    const res = await req('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ password: PASSWORD }),
    });
    expect(res.status).toBe(200);
    const cookie = res.headers.get('Set-Cookie') || '';
    expect(cookie).toContain('melos_session=');
    expect(cookie).toContain('HttpOnly');
    expect(cookie).toContain('Secure');
    return cookie.split(';')[0];
  }

  it('blocks unauthenticated access to API and media routes (fail-closed 401)', async () => {
    expect((await req('/api/tracks')).status).toBe(401);
    expect((await req('/api/stream/1')).status).toBe(401);
    expect((await req('/media/covers/abcdef1234567890.jpg')).status).toBe(401);
    expect((await req('/api/sync/status')).status).toBe(401);

    const statusRes = await req('/api/auth/status');
    expect(statusRes.status).toBe(200);
    const statusJson = (await statusRes.json()) as { authenticated: boolean; mode: string };
    expect(statusJson.authenticated).toBe(false);
    expect(statusJson.mode).toBe('cloud');
  });

  it('authenticates with password, rejects wrong password, and enforces CSRF origin', async () => {
    const bad = await req('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ password: 'wrong' }),
    });
    expect(bad.status).toBe(401);

    const cookie = await login();
    const ok = await req('/api/tracks', { headers: { Cookie: cookie } });
    expect(ok.status).toBe(200);

    const csrf = await req('/api/playlists', {
      method: 'POST',
      headers: {
        Cookie: cookie,
        'Content-Type': 'application/json',
        Origin: 'https://evil.example',
      },
      body: JSON.stringify({ name: 'Hack' }),
    });
    expect(csrf.status).toBe(403);
  });

  it('enforces sync Bearer token and R2 quota guard (507)', async () => {
    const denied = await req('/api/sync/status', {
      headers: { Authorization: 'Bearer wrong' },
    });
    expect(denied.status).toBe(401);

    const status = await req('/api/sync/status', {
      headers: { Authorization: `Bearer ${SYNC_TOKEN}` },
    });
    expect(status.status).toBe(200);

    // Upload larger than CLOUD_R2_QUOTA_BYTES (1000) -> 507 quota_guard
    const tooBig = new Uint8Array(1500);
    const guard = await req('/api/sync/media/tracks/aa/big.m4a', {
      method: 'PUT',
      headers: {
        Authorization: `Bearer ${SYNC_TOKEN}`,
        'Content-Type': 'audio/mp4',
        'Content-Length': String(tooBig.byteLength),
      },
      body: tooBig,
    });
    expect(guard.status).toBe(507);
    const json = (await guard.json()) as { error: { code: string } };
    expect(json.error.code).toBe('quota_guard');
  });

  it('streams audio from R2 with exact 200, 206 Range (including bytes=0-1 probe), and 416', async () => {
    env.CLOUD_R2_QUOTA_BYTES = '9500000000';
    const payload = new Uint8Array(256);
    for (let i = 0; i < payload.length; i++) payload[i] = i;

    const up = await req('/api/sync/media/tracks/aa/demo.m4a', {
      method: 'PUT',
      headers: { Authorization: `Bearer ${SYNC_TOKEN}`, 'Content-Type': 'audio/mp4' },
      body: payload,
    });
    expect(up.status).toBe(200);

    const ins = await req('/api/sync/tracks', {
      method: 'POST',
      headers: { Authorization: `Bearer ${SYNC_TOKEN}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({
        r2_key: 'tracks/aa/demo.m4a',
        title: 'Démo Électrique',
        artist: 'Angèle',
        album: 'Brol',
        size: 256,
        duration: 180,
        liked: true,
      }),
    });
    expect(ins.status).toBe(200);
    const { track_id } = (await ins.json()) as { track_id: number };

    const cookie = await login();

    // Full 200
    const full = await req(`/api/stream/${track_id}`, { headers: { Cookie: cookie } });
    expect(full.status).toBe(200);
    expect(full.headers.get('Accept-Ranges')).toBe('bytes');
    expect(full.headers.get('Content-Length')).toBe('256');

    // Safari iOS 2-byte probe
    const probe = await req(`/api/stream/${track_id}`, {
      headers: { Cookie: cookie, Range: 'bytes=0-1' },
    });
    expect(probe.status).toBe(206);
    expect(probe.headers.get('Content-Range')).toBe('bytes 0-1/256');
    expect(probe.headers.get('Content-Length')).toBe('2');
    const probeBytes = new Uint8Array(await probe.arrayBuffer());
    expect([...probeBytes]).toEqual([0, 1]);

    // Out of bounds -> 416
    const badRange = await req(`/api/stream/${track_id}`, {
      headers: { Cookie: cookie, Range: 'bytes=999-1200' },
    });
    expect(badRange.status).toBe(416);
    expect(badRange.headers.get('Content-Range')).toBe('bytes */256');

    // Accent-insensitive FTS5 search ("angele" finds "Angèle")
    const searchRes = await req('/api/tracks?q=angele', { headers: { Cookie: cookie } });
    expect(searchRes.status).toBe(200);
    const searchJson = (await searchRes.json()) as { total: number; items: { title: string }[] };
    expect(searchJson.total).toBe(1);
    expect(searchJson.items[0].title).toBe('Démo Électrique');
  });

  it('supports playlists, system lock, likes/trash, plays deduplication, and offline witness', async () => {
    env.CLOUD_R2_QUOTA_BYTES = '9500000000';
    const cookie = await login();

    await req('/api/sync/tracks', {
      method: 'POST',
      headers: { Authorization: `Bearer ${SYNC_TOKEN}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ r2_key: 'tracks/bb/one.m4a', title: 'Track One', artist: 'Artist', size: 100, duration: 120, liked: true }),
    });

    // Playlist create + add track
    const plRes = await req('/api/playlists', {
      method: 'POST',
      headers: { Cookie: cookie, 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: 'Route de nuit', track_ids: [1] }),
    });
    expect(plRes.status).toBe(201);

    // Radar system playlist locked (409)
    const lists = (await (await req('/api/playlists', { headers: { Cookie: cookie } })).json()) as { items: { id: number; kind: string }[] };
    const radar = lists.items.find((p) => p.kind === 'radar')!;
    const lockRes = await req(`/api/playlists/${radar.id}`, {
      method: 'PATCH',
      headers: { Cookie: cookie, 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: 'Renamed' }),
    });
    expect(lockRes.status).toBe(409);

    // Play deduplication
    const play1 = await req('/api/plays', {
      method: 'POST',
      headers: { Cookie: cookie, 'Content-Type': 'application/json' },
      body: JSON.stringify({ track_id: 1, seconds: 45, completed: false, play_id: 'play_abc_12345' }),
    });
    expect((await play1.json() as { duplicate: boolean }).duplicate).toBe(false);
    const play2 = await req('/api/plays', {
      method: 'POST',
      headers: { Cookie: cookie, 'Content-Type': 'application/json' },
      body: JSON.stringify({ track_id: 1, seconds: 45, completed: false, play_id: 'play_abc_12345' }),
    });
    expect((await play2.json() as { duplicate: boolean }).duplicate).toBe(true);

    // Unlike -> Trash -> Restore
    await req('/api/tracks/1/like', {
      method: 'POST',
      headers: { Cookie: cookie, 'Content-Type': 'application/json' },
      body: JSON.stringify({ liked: false }),
    });
    const trash = (await (await req('/api/trash', { headers: { Cookie: cookie } })).json()) as { count: number };
    expect(trash.count).toBe(1);
    await req('/api/tracks/1/like', {
      method: 'POST',
      headers: { Cookie: cookie, 'Content-Type': 'application/json' },
      body: JSON.stringify({ liked: true }),
    });
    expect(((await (await req('/api/trash', { headers: { Cookie: cookie } })).json()) as { count: number }).count).toBe(0);

    // Offline witness round-trip
    const putDev = await req('/api/offline/device', {
      method: 'PUT',
      headers: { Cookie: cookie, 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: 'iPhone', collections: [{ key: 'library', kind: 'library', id: null, name: 'Bib', track_ids: [1] }], track_count: 1, bytes: 100 }),
    });
    expect(putDev.status).toBe(200);
    const getDev = await req('/api/offline/device?name=iPhone', { headers: { Cookie: cookie } });
    expect(((await getDev.json()) as { device: { track_count: number } }).device.track_count).toBe(1);
  });

  it('queues downloads from iPhone and exposes them to the Mac sync heartbeat', async () => {
    const cookie = await login();
    const dl = await req('/api/downloads', {
      method: 'POST',
      headers: { Cookie: cookie, 'Content-Type': 'application/json' },
      body: JSON.stringify({ query: 'Daft Punk One More Time', title: 'One More Time', artist: 'Daft Punk', like: true }),
    });
    expect(dl.status).toBe(200);

    const hb = await req('/api/sync/heartbeat', {
      method: 'POST',
      headers: { Authorization: `Bearer ${SYNC_TOKEN}` },
    });
    expect(hb.status).toBe(200);
    const hbJson = (await hb.json()) as { queued: { title: string }[] };
    expect(hbJson.queued.length).toBe(1);
    expect(hbJson.queued[0].title).toBe('One More Time');
  });

  it('exports metadata snapshot without auth secrets and runs daily scheduled maintenance', async () => {
    env.CLOUD_R2_QUOTA_BYTES = '9500000000';
    // Requires Bearer token
    expect((await req('/api/sync/export-db')).status).toBe(401);

    await req('/api/sync/tracks', {
      method: 'POST',
      headers: { Authorization: `Bearer ${SYNC_TOKEN}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ r2_key: 'tracks/cc/exp.m4a', title: 'Exportable', artist: 'Artiste', size: 120, duration: 150, liked: true }),
    });

    const expRes = await req('/api/sync/export-db', {
      headers: { Authorization: `Bearer ${SYNC_TOKEN}` },
    });
    expect(expRes.status).toBe(200);
    const snap = (await expRes.json()) as { schema_version: number; tables: Record<string, unknown[]> };
    expect(snap.schema_version).toBe(20);
    expect(snap.tables.tracks.length).toBe(1);
    expect('auth_passkeys' in snap.tables).toBe(false);
    expect('auth_challenges' in snap.tables).toBe(false);
    expect('auth_attempts' in snap.tables).toBe(false);

    // Seed expired challenge and old failed attempt; verify cron cleans both up
    await env.DB.prepare(
      "INSERT INTO auth_challenges (challenge, kind, expires_at) VALUES ('old-chal', 'login', 1000)"
    ).run();
    await env.DB.prepare(
      "INSERT INTO auth_attempts (ip, attempted_at) VALUES ('203.0.113.1', 1000)"
    ).run();
    await runScheduledTasks(env);
    const remaining = await env.DB.prepare("SELECT COUNT(*) AS n FROM auth_challenges WHERE challenge = 'old-chal'").first<{ n: number }>();
    const remainingAttempts = await env.DB.prepare("SELECT COUNT(*) AS n FROM auth_attempts WHERE ip = '203.0.113.1'").first<{ n: number }>();
    expect(Number(remaining?.n ?? 0)).toBe(0);
    expect(Number(remainingAttempts?.n ?? 0)).toBe(0);
  });

  it('persists mix_art_style setting and rejects invalid styles', async () => {
    const cookie = await login();
    const bad = await req('/api/settings', {
      method: 'PATCH',
      headers: { Cookie: cookie, 'Content-Type': 'application/json' },
      body: JSON.stringify({ mix_art_style: 'neon' }),
    });
    expect(bad.status).toBe(422);

    const ok = await req('/api/settings', {
      method: 'PATCH',
      headers: { Cookie: cookie, 'Content-Type': 'application/json' },
      body: JSON.stringify({ mix_art_style: 'ink' }),
    });
    expect(ok.status).toBe(200);
    expect(((await ok.json()) as { mix_art_style: string }).mix_art_style).toBe('ink');

    for (const style of ['chrome', 'pixel', 'paint'] as const) {
      const res = await req('/api/settings', {
        method: 'PATCH',
        headers: { Cookie: cookie, 'Content-Type': 'application/json' },
        body: JSON.stringify({ mix_art_style: style }),
      });
      expect(res.status).toBe(200);
      expect(((await res.json()) as { mix_art_style: string }).mix_art_style).toBe(style);
    }

    const read = (await (await req('/api/settings', { headers: { Cookie: cookie } })).json()) as { mix_art_style: string };
    expect(read.mix_art_style).toBe('paint');
  });

  it('recovers stale in-progress downloads on heartbeat and unwraps proxied thumbnails', async () => {
    const cookie = await login();
    const rawThumb = 'https://cdn-images.dzcdn.net/images/cover/abc123/1000x1000.jpg';
    const proxied = `/api/image?u=${encodeURIComponent(rawThumb)}`;
    const dl = await req('/api/downloads', {
      method: 'POST',
      headers: { Cookie: cookie, 'Content-Type': 'application/json' },
      body: JSON.stringify({ title: 'Stuck Track', artist: 'Artist', thumbnail: proxied }),
    });
    expect(dl.status).toBe(200);
    const created = ((await dl.json()) as { download: { id: number; thumbnail: string } }).download;
    expect(created.thumbnail).toBe(rawThumb);

    // Simulate a job stuck in 'downloading' for 15 minutes
    const staleTs = new Date(Date.now() - 15 * 60 * 1000).toISOString().replace(/\.\d{3}Z$/, 'Z');
    await env.DB.prepare("UPDATE downloads SET status = 'downloading', progress = 0.4, updated_at = ? WHERE id = ?")
      .bind(staleTs, created.id)
      .run();

    // Add a fresh in-progress job that must NOT be reset
    const freshTs = new Date().toISOString().replace(/\.\d{3}Z$/, 'Z');
    await env.DB.prepare(
      "INSERT INTO downloads (status, source, title, artist, progress, attempts, created_at, updated_at) VALUES ('downloading', 'search', 'Fresh', 'Artist', 0.5, 0, ?, ?)"
    )
      .bind(freshTs, freshTs)
      .run();

    const hb = await req('/api/sync/heartbeat', {
      method: 'POST',
      headers: { Authorization: `Bearer ${SYNC_TOKEN}` },
    });
    expect(hb.status).toBe(200);
    const hbJson = (await hb.json()) as { queued: { id: number; title: string }[] };
    expect(hbJson.queued.map((j) => j.title)).toEqual(['Stuck Track']);
  });

  it('mints a session cookie from Bearer sync token for the native macOS app', async () => {
    // Rejected without token or with regular session cookie only
    expect((await req('/api/auth/sync-session', { method: 'POST' })).status).toBe(401);
    const regularCookie = await login();
    expect(
      (await req('/api/auth/sync-session', { method: 'POST', headers: { Cookie: regularCookie } })).status
    ).toBe(401);

    // Accepted with valid Bearer SYNC_TOKEN
    const res = await req('/api/auth/sync-session', {
      method: 'POST',
      headers: { Authorization: `Bearer ${SYNC_TOKEN}` },
    });
    expect(res.status).toBe(200);
    const setCookie = res.headers.get('Set-Cookie') || '';
    expect(setCookie).toContain('melos_session=');
    const mintedCookie = setCookie.split(';')[0];

    const status = await req('/api/auth/status', { headers: { Cookie: mintedCookie } });
    expect(status.status).toBe(200);
    expect(((await status.json()) as { authenticated: boolean }).authenticated).toBe(true);
  });
});
