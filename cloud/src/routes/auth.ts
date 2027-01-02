import type { App } from '../env';
import { HttpError } from '../env';
import {
  checkRateLimit,
  clearFailedAttempts,
  clearSessionCookie,
  createSessionToken,
  getClientIp,
  passkeyCount,
  recordFailedAttempt,
  setSessionCookie,
  verifyPassword,
} from '../auth';
import {
  beginPasskeyLogin,
  beginPasskeyRegistration,
  deletePasskey,
  finishPasskeyLogin,
  finishPasskeyRegistration,
  listPasskeys,
} from '../passkey';

export function registerAuthRoutes(app: App) {
  app.get('/api/auth/status', async (c) => {
    const authMode = c.get('authMode');
    const authenticated = authMode === 'session' || authMode === 'sync';
    const count = await passkeyCount(c.env.DB);
    return c.json({
      ok: true,
      mode: 'cloud',
      authenticated,
      has_passkeys: count > 0,
      passkeys_count: count,
    });
  });

  app.post('/api/auth/login', async (c) => {
    const ip = getClientIp(c);
    await checkRateLimit(c.env.DB, ip);
    const body = await c.req.json().catch(() => ({}));
    const password = typeof body?.password === 'string' ? body.password : '';
    const ok = await verifyPassword(password, c.env.AUTH_PASSWORD_HASH);
    if (!ok) {
      await recordFailedAttempt(c.env.DB, ip);
      throw new HttpError(401, 'Mot de passe incorrect.', 'invalid_credentials');
    }
    await clearFailedAttempts(c.env.DB, ip);
    const { token } = await createSessionToken(c.env.SESSION_SECRET);
    setSessionCookie(c, token);
    const count = await passkeyCount(c.env.DB);
    return c.json({
      ok: true,
      authenticated: true,
      has_passkeys: count > 0,
      passkeys_count: count,
    });
  });

  app.post('/api/auth/logout', (c) => {
    clearSessionCookie(c);
    return c.json({ ok: true, authenticated: false });
  });

  app.post('/api/auth/sync-session', async (c) => {
    if (c.get('authMode') !== 'sync') {
      throw new HttpError(401, 'Jeton de synchronisation requis.', 'sync_auth_required');
    }
    const { token, exp } = await createSessionToken(c.env.SESSION_SECRET);
    setSessionCookie(c, token);
    return c.json({ ok: true, authenticated: true, exp });
  });

  app.post('/api/auth/passkey/login/options', async (c) => {
    const ip = getClientIp(c);
    await checkRateLimit(c.env.DB, ip);
    const options = await beginPasskeyLogin(c.env.DB, new URL(c.req.url));
    return c.json(options);
  });

  app.post('/api/auth/passkey/login/verify', async (c) => {
    const ip = getClientIp(c);
    await checkRateLimit(c.env.DB, ip);
    const body = await c.req.json().catch(() => null);
    try {
      await finishPasskeyLogin(c.env.DB, new URL(c.req.url), body?.response ?? body);
    } catch (err) {
      await recordFailedAttempt(c.env.DB, ip);
      throw err;
    }
    await clearFailedAttempts(c.env.DB, ip);
    const { token } = await createSessionToken(c.env.SESSION_SECRET);
    setSessionCookie(c, token);
    const count = await passkeyCount(c.env.DB);
    return c.json({
      ok: true,
      authenticated: true,
      has_passkeys: count > 0,
      passkeys_count: count,
    });
  });

  app.post('/api/auth/passkey/register/options', async (c) => {
    const options = await beginPasskeyRegistration(
      c.env.DB,
      new URL(c.req.url),
      c.env.RP_NAME || 'Melos'
    );
    return c.json(options);
  });

  app.post('/api/auth/passkey/register/verify', async (c) => {
    const body = await c.req.json().catch(() => null);
    const created = await finishPasskeyRegistration(
      c.env.DB,
      new URL(c.req.url),
      body?.response ?? body,
      typeof body?.device_name === 'string' ? body.device_name : undefined
    );
    return c.json({ passkey: created });
  });

  app.get('/api/auth/passkeys', async (c) => {
    const items = await listPasskeys(c.env.DB);
    return c.json({ items });
  });

  app.delete('/api/auth/passkeys/:id', async (c) => {
    const deleted = await deletePasskey(c.env.DB, decodeURIComponent(c.req.param('id')));
    if (!deleted) throw new HttpError(404, 'Clé d’accès introuvable.', 'passkey_not_found');
    return c.json({ ok: true, deleted: true });
  });
}
