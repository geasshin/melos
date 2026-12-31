import type { Context, MiddlewareHandler } from 'hono';
import { getCookie, setCookie, deleteCookie } from 'hono/cookie';
import type { AppEnv, Env } from './env';
import { HttpError } from './env';
import {
  base64UrlDecode,
  base64UrlEncode,
  clientIp,
  constantTimeEqual,
  constantTimeEqualBytes,
} from './util';

export const SESSION_COOKIE = 'melos_session';
export const SESSION_TTL_SECONDS = 90 * 24 * 3600; // 90 days
export const SESSION_RENEW_THRESHOLD_SECONDS = 45 * 24 * 3600; // renew if < 45 days left
export const MAX_LOGIN_ATTEMPTS = 10;
export const RATE_LIMIT_WINDOW_SECONDS = 15 * 60; // 15 min

const WRITE_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);

const PUBLIC_API_PATHS = new Set([
  '/api/auth/status',
  '/api/auth/login',
  '/api/auth/passkey/login/options',
  '/api/auth/passkey/login/verify',
]);

async function hmacKey(secret: string): Promise<CryptoKey> {
  return crypto.subtle.importKey(
    'raw',
    new TextEncoder().encode(secret),
    { name: 'HMAC', hash: 'SHA-256' },
    false,
    ['sign', 'verify']
  );
}

export async function createSessionToken(secret: string, nowSec = Math.floor(Date.now() / 1000)): Promise<{ token: string; exp: number }> {
  const exp = nowSec + SESSION_TTL_SECONDS;
  const payload = JSON.stringify({ sub: 'owner', iat: nowSec, exp });
  const payloadB64 = base64UrlEncode(new TextEncoder().encode(payload));
  const key = await hmacKey(secret);
  const sig = await crypto.subtle.sign('HMAC', key, new TextEncoder().encode(payloadB64));
  const sigB64 = base64UrlEncode(new Uint8Array(sig));
  return { token: `${payloadB64}.${sigB64}`, exp };
}

export async function verifySessionToken(secret: string, token: string | undefined): Promise<{ sub: string; iat: number; exp: number } | null> {
  if (!secret || !token) return null;
  const parts = token.split('.');
  if (parts.length !== 2) return null;
  const [payloadB64, sigB64] = parts;
  if (!payloadB64 || !sigB64) return null;
  try {
    const key = await hmacKey(secret);
    const expected = new Uint8Array(
      await crypto.subtle.sign('HMAC', key, new TextEncoder().encode(payloadB64))
    );
    const actual = base64UrlDecode(sigB64);
    if (!constantTimeEqualBytes(expected, actual)) return null;
    const payload = JSON.parse(new TextDecoder().decode(base64UrlDecode(payloadB64)));
    if (!payload || payload.sub !== 'owner' || typeof payload.exp !== 'number') return null;
    const nowSec = Math.floor(Date.now() / 1000);
    if (payload.exp <= nowSec) return null;
    return payload;
  } catch {
    return null;
  }
}

export function setSessionCookie(c: Context<AppEnv>, token: string): void {
  const url = new URL(c.req.url);
  setCookie(c, SESSION_COOKIE, token, {
    httpOnly: true,
    sameSite: 'Lax',
    path: '/',
    maxAge: SESSION_TTL_SECONDS,
    secure: url.protocol === 'https:',
  });
}

export function clearSessionCookie(c: Context<AppEnv>): void {
  const url = new URL(c.req.url);
  deleteCookie(c, SESSION_COOKIE, {
    path: '/',
    secure: url.protocol === 'https:',
  });
}

export async function hashPassword(password: string, iterations = 100000): Promise<string> {
  const salt = crypto.getRandomValues(new Uint8Array(16));
  const key = await crypto.subtle.importKey(
    'raw',
    new TextEncoder().encode(password),
    'PBKDF2',
    false,
    ['deriveBits']
  );
  const bits = await crypto.subtle.deriveBits(
    { name: 'PBKDF2', salt, iterations, hash: 'SHA-256' },
    key,
    256
  );
  return `pbkdf2_sha256$${iterations}$${btoa(String.fromCharCode(...salt))}$${btoa(String.fromCharCode(...new Uint8Array(bits)))}`;
}

export async function verifyPassword(password: string, storedHash: string | undefined): Promise<boolean> {
  if (!password || !storedHash) return false;
  const parts = storedHash.split('$');
  if (parts.length !== 4 || parts[0] !== 'pbkdf2_sha256') return false;
  const iterations = Number(parts[1]);
  if (!Number.isInteger(iterations) || iterations < 1000 || iterations > 500000) return false;
  try {
    const saltBin = atob(parts[2]);
    const salt = new Uint8Array(saltBin.length);
    for (let i = 0; i < saltBin.length; i++) salt[i] = saltBin.charCodeAt(i);
    const expectedBin = atob(parts[3]);
    const expected = new Uint8Array(expectedBin.length);
    for (let i = 0; i < expectedBin.length; i++) expected[i] = expectedBin.charCodeAt(i);
    const key = await crypto.subtle.importKey(
      'raw',
      new TextEncoder().encode(password),
      'PBKDF2',
      false,
      ['deriveBits']
    );
    const bits = await crypto.subtle.deriveBits(
      { name: 'PBKDF2', salt, iterations, hash: 'SHA-256' },
      key,
      expected.length * 8
    );
    return constantTimeEqualBytes(new Uint8Array(bits), expected);
  } catch {
    return false;
  }
}

export function verifySyncToken(authHeader: string | undefined, env: Env): boolean {
  if (!env.SYNC_TOKEN || !authHeader) return false;
  const match = /^Bearer\s+(.+)$/i.exec(authHeader.trim());
  if (!match) return false;
  return constantTimeEqual(match[1].trim(), env.SYNC_TOKEN);
}

export function originOk(req: Request): boolean {
  const secFetch = (req.headers.get('Sec-Fetch-Site') || '').toLowerCase();
  if (secFetch === 'cross-site') return false;
  const origin = req.headers.get('Origin');
  if (!origin) return true;
  if (origin === 'null') return false;
  try {
    const originUrl = new URL(origin);
    const reqUrl = new URL(req.url);
    const hostHeader = (req.headers.get('Host') || reqUrl.host).toLowerCase();
    const fwdHost = (req.headers.get('X-Forwarded-Host') || '').toLowerCase();
    const originHost = originUrl.host.toLowerCase();
    return originHost === hostHeader || (!!fwdHost && originHost === fwdHost);
  } catch {
    return false;
  }
}

export async function checkRateLimit(db: D1Database, ip: string): Promise<void> {
  const cutoff = Math.floor(Date.now() / 1000) - RATE_LIMIT_WINDOW_SECONDS;
  // Prune old entries opportunistically
  await db.prepare('DELETE FROM auth_attempts WHERE attempted_at < ?').bind(cutoff).run();
  const row = await db
    .prepare('SELECT COUNT(*) AS n FROM auth_attempts WHERE ip = ? AND attempted_at >= ?')
    .bind(ip, cutoff)
    .first<{ n: number }>();
  if ((row?.n ?? 0) >= MAX_LOGIN_ATTEMPTS) {
    throw new HttpError(429, 'Trop de tentatives. Réessaie dans quelques minutes.', 'rate_limited');
  }
}

export async function recordFailedAttempt(db: D1Database, ip: string): Promise<void> {
  const now = Math.floor(Date.now() / 1000);
  await db.prepare('INSERT INTO auth_attempts (ip, attempted_at) VALUES (?, ?)').bind(ip, now).run();
}

export async function clearFailedAttempts(db: D1Database, ip: string): Promise<void> {
  await db.prepare('DELETE FROM auth_attempts WHERE ip = ?').bind(ip).run();
}

export function authMiddleware(): MiddlewareHandler<AppEnv> {
  return async (c, next) => {
    const url = new URL(c.req.url);
    const path = url.pathname;
    const isApi = path.startsWith('/api/');
    const isMedia = path.startsWith('/media/');
    if (!isApi && !isMedia) {
      return next();
    }

    const isSync = path.startsWith('/api/sync/');
    const hasSyncToken = verifySyncToken(c.req.header('Authorization'), c.env);

    if (isSync) {
      if (!hasSyncToken) {
        return c.json(
          new HttpError(401, 'Jeton de synchronisation invalide.', 'sync_auth_required').payload(),
          401
        );
      }
      c.set('authMode', 'sync');
      return next();
    }

    // Check Bearer sync token first (allows CLI calls to regular API routes too)
    if (hasSyncToken) {
      c.set('authMode', 'sync');
      return next();
    }

    // Check session cookie
    const cookieToken = getCookie(c, SESSION_COOKIE);
    const session = await verifySessionToken(c.env.SESSION_SECRET, cookieToken);
    if (session) {
      c.set('authMode', 'session');
      c.set('sessionExp', session.exp);

      // CSRF protection for cookie-authenticated writes
      if (WRITE_METHODS.has(c.req.method) && !originOk(c.req.raw)) {
        return c.json(
          new HttpError(403, 'Requête refusée : origine différente.', 'bad_origin').payload(),
          403
        );
      }

      await next();

      // Sliding renewal when less than 45 days remain
      const nowSec = Math.floor(Date.now() / 1000);
      if (session.exp - nowSec < SESSION_RENEW_THRESHOLD_SECONDS) {
        const refreshed = await createSessionToken(c.env.SESSION_SECRET, nowSec);
        setSessionCookie(c, refreshed.token);
      }
      return;
    }

    // Allow public auth routes without a session
    if (PUBLIC_API_PATHS.has(path)) {
      c.set('authMode', 'none');
      if (WRITE_METHODS.has(c.req.method) && !originOk(c.req.raw)) {
        return c.json(
          new HttpError(403, 'Requête refusée : origine différente.', 'bad_origin').payload(),
          403
        );
      }
      return next();
    }

    // Fail-closed for every other /api/* and /media/* route
    return c.json(
      new HttpError(401, 'Connexion requise.', 'auth_required').payload(),
      401
    );
  };
}

export async function passkeyCount(db: D1Database): Promise<number> {
  const row = await db.prepare('SELECT COUNT(*) AS n FROM auth_passkeys').first<{ n: number }>();
  return Number(row?.n ?? 0);
}

export function getClientIp(c: Context<AppEnv>): string {
  return clientIp(c.req.raw);
}
