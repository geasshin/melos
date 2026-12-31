import { Hono } from 'hono';
import type { AppEnv, Env } from './env';
import { HttpError } from './env';
import { authMiddleware } from './auth';
import { registerAuthRoutes } from './routes/auth';
import { registerMediaRoutes } from './routes/media';
import { registerLibraryRoutes } from './routes/library';
import { registerPlaylistRoutes } from './routes/playlists';
import { registerCustomMixRoutes } from './routes/custom-mixes';
import { ensureTodayMixes, registerMixRoutes } from './routes/mixes';
import { registerPlayerRoutes } from './routes/player';
import { registerOfflineRoutes } from './routes/offline';
import { registerSearchRoutes } from './routes/search';
import { registerEditRoutes } from './routes/edit';
import { registerTrashRoutes } from './routes/trash';
import { registerHomeRoutes } from './routes/home';
import { registerLyricsRoutes } from './routes/lyrics';
import { registerRadarRoutes, runRadarCheck, runRadarRetention } from './routes/radar';
import { registerSettingsRoutes } from './routes/settings';
import { registerDownloadRoutes } from './routes/downloads';
import { registerSpotifyRoutes } from './routes/spotify';
import { registerSyncRoutes } from './routes/sync';

export function createApp() {
  const app = new Hono<AppEnv>();

  app.onError((err, c) => {
    if (err instanceof HttpError) {
      return c.json(err.payload(), err.status as 400);
    }
    console.error(JSON.stringify({ level: 'error', msg: err.message, path: c.req.path }));
    return c.json(
      new HttpError(500, 'Erreur interne du serveur.', 'internal').payload(),
      500
    );
  });

  app.use('*', authMiddleware());

  registerAuthRoutes(app);
  registerMediaRoutes(app);
  registerHomeRoutes(app);
  registerLibraryRoutes(app);
  registerPlaylistRoutes(app);
  registerCustomMixRoutes(app);
  registerMixRoutes(app);
  registerPlayerRoutes(app);
  registerOfflineRoutes(app);
  registerSearchRoutes(app);
  registerEditRoutes(app);
  registerTrashRoutes(app);
  registerLyricsRoutes(app);
  registerRadarRoutes(app);
  registerSettingsRoutes(app);
  registerDownloadRoutes(app);
  registerSpotifyRoutes(app);
  registerSyncRoutes(app);

  // Unknown API or media routes return JSON 404
  app.all('/api/*', (c) => c.json(new HttpError(404, 'Route inconnue.', 'not_found').payload(), 404));
  app.all('/media/*', (c) => c.json(new HttpError(404, 'Fichier introuvable.', 'not_found').payload(), 404));

  // Fall back to static PWA assets (Workers Static Assets)
  app.all('*', async (c) => {
    return c.env.ASSETS.fetch(c.req.raw);
  });

  return app;
}

export async function runScheduledTasks(env: Env) {
  const nowSec = Math.floor(Date.now() / 1000);
  const oneHourAgoSec = nowSec - 3600;
  await env.DB.batch([
    env.DB.prepare('DELETE FROM auth_challenges WHERE expires_at < ?').bind(nowSec),
    env.DB.prepare('DELETE FROM auth_attempts WHERE attempted_at < ?').bind(oneHourAgoSec),
  ]);
  await ensureTodayMixes(env.DB, false);
  await runRadarRetention(env.DB, env.MEDIA);
  try {
    await runRadarCheck(env.DB);
  } catch (err) {
    console.error(JSON.stringify({ level: 'warn', msg: 'radar_cron_failed', err: String(err) }));
  }
}

const workerApp = createApp();

export default {
  fetch: workerApp.fetch,
  async scheduled(_controller: ScheduledController, env: Env, ctx: ExecutionContext) {
    ctx.waitUntil(runScheduledTasks(env));
  },
};
