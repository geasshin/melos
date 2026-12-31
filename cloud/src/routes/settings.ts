import type { App } from '../env';
import { APP_VERSION, HttpError, quotaBytes } from '../env';
import { setSetting, usedMediaBytes } from '../db';

function parseSettingValue<T>(raw: string | undefined, fallback: T): T {
  if (raw === undefined) return fallback;
  try {
    return JSON.parse(raw) as T;
  } catch {
    return raw as unknown as T;
  }
}

const VALID_MIX_ART_STYLES = ['glass', 'ink', 'classic'] as const;
type MixArtStyle = (typeof VALID_MIX_ART_STYLES)[number];

export async function buildSettings(db: D1Database, quota: number) {
  const [settingsRes, storage] = await Promise.all([
    db
      .prepare("SELECT key, value FROM settings WHERE key IN ('radar_days', 'normalize_volume', 'agent_last_seen_at', 'mix_art_style')")
      .all<{ key: string; value: string }>(),
    usedMediaBytes(db),
  ]);
  const map = new Map<string, string>();
  for (const row of settingsRes.results ?? []) map.set(row.key, row.value);
  const radarDays = Number(parseSettingValue(map.get('radar_days'), 30)) || 30;
  const normalizeVolume = String(parseSettingValue(map.get('normalize_volume'), '1')) !== '0';
  const agentLastSeen = parseSettingValue<string | null>(map.get('agent_last_seen_at'), null);
  const rawArt = String(parseSettingValue(map.get('mix_art_style'), 'glass'));
  const mixArtStyle: MixArtStyle = (VALID_MIX_ART_STYLES as readonly string[]).includes(rawArt) ? (rawArt as MixArtStyle) : 'glass';
  const freeBytes = Math.max(0, quota - storage.used);
  return {
    mode: 'cloud',
    version: APP_VERSION,
    music_dir: 'Cloudflare R2 (privé)',
    data_dir: 'Cloudflare D1',
    radar_days: radarDays,
    disk: {
      library_bytes: storage.used,
      managed_bytes: storage.managed,
      track_count: storage.count,
      free_bytes: freeBytes,
      total_bytes: quota,
      quota_bytes: quota,
      low_space: freeBytes < 500_000_000,
    },
    ytdlp: { version: null, installed: null, restart_required: false, job: null, last_update_at: null },
    tools: { ffmpeg: null, avconvert: null, js_runtime: null },
    spotify: { configured: false, client_id: null },
    lan_access: false,
    auto_update_check: false,
    auto_backup: false,
    normalize_volume: normalizeVolume,
    mix_art_style: mixArtStyle,
    agent_last_seen_at: agentLastSeen,
    addresses: [],
  };
}

export function registerSettingsRoutes(app: App) {
  app.get('/api/settings', async (c) => c.json(await buildSettings(c.env.DB, quotaBytes(c.env))));

  app.patch('/api/settings', async (c) => {
    const body = await c.req.json().catch(() => null);
    if (!body || typeof body !== 'object') {
      throw new HttpError(422, 'Réglages invalides.', 'invalid_settings');
    }
    if ('radar_days' in body) {
      const days = Number(body.radar_days);
      if (typeof body.radar_days === 'boolean' || !Number.isInteger(days) || days < 7 || days > 365) {
        throw new HttpError(422, 'radar_days doit être compris entre 7 et 365 jours.', 'radar_days_invalid');
      }
      await setSetting(c.env.DB, 'radar_days', days);
    }
    if ('normalize_volume' in body) {
      const on = body.normalize_volume === true || body.normalize_volume === 1 || body.normalize_volume === '1' || body.normalize_volume === 'true';
      await setSetting(c.env.DB, 'normalize_volume', on ? '1' : '0');
    }
    if ('mix_art_style' in body) {
      const style = String(body.mix_art_style || '');
      if (!(VALID_MIX_ART_STYLES as readonly string[]).includes(style)) {
        throw new HttpError(422, 'Style de pochettes inconnu.', 'invalid_mix_art_style');
      }
      await setSetting(c.env.DB, 'mix_art_style', style);
    }
    return c.json(await buildSettings(c.env.DB, quotaBytes(c.env)));
  });

  app.get('/api/notices', (c) => c.json({ notices: [] }));
  app.delete('/api/notices/:id', (c) => c.json({ ok: true }));
  app.get('/api/jobs', (c) => c.json({ jobs: {} }));
  app.get('/api/update', (c) => c.json({ available: false, bundled: false, current: APP_VERSION, latest: APP_VERSION }));
  app.post('/api/update/check', (c) => c.json({ available: false, bundled: false, current: APP_VERSION, latest: APP_VERSION }));
  app.post('/api/update/install', () => {
    throw new HttpError(409, 'La mise à jour cloud se fait via déploiement Worker.', 'not_bundle');
  });
  app.get('/api/service', (c) => c.json({ available: false, enabled: false, running: false }));
  app.get('/api/backup', (c) => c.json({ items: [] }));
}
