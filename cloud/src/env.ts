import type { Hono } from 'hono';

export interface Env {
  DB: D1Database;
  MEDIA: R2Bucket;
  ASSETS: Fetcher;
  AUTH_PASSWORD_HASH: string;
  SESSION_SECRET: string;
  SYNC_TOKEN: string;
  RP_NAME?: string;
  CLOUD_R2_QUOTA_BYTES?: string;
}

export interface Variables {
  authMode: 'session' | 'sync' | 'none';
  sessionExp?: number;
}

export type AppEnv = {
  Bindings: Env;
  Variables: Variables;
};

export type App = Hono<AppEnv>;

export const APP_VERSION = '0.5.12-cloud';
export const DEFAULT_QUOTA_BYTES = 9_500_000_000; // 9.5 GB safety guard under 10 GB R2 free tier

export function quotaBytes(env: Env): number {
  const parsed = Number(env.CLOUD_R2_QUOTA_BYTES);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : DEFAULT_QUOTA_BYTES;
}

export class HttpError extends Error {
  status: number;
  code: string;
  extra: Record<string, unknown>;

  constructor(status: number, message: string, code?: string, extra: Record<string, unknown> = {}) {
    super(message);
    this.status = status;
    this.code =
      code ||
      (
        {
          400: 'bad_request',
          401: 'auth_required',
          403: 'forbidden',
          404: 'not_found',
          405: 'method_not_allowed',
          409: 'conflict',
          413: 'too_large',
          416: 'range_not_satisfiable',
          422: 'invalid',
          429: 'rate_limited',
          502: 'upstream_error',
          503: 'unavailable',
          507: 'quota_guard',
        } as Record<number, string>
      )[status] ||
      'error';
    this.extra = extra;
  }

  payload() {
    return { error: { code: this.code, message: this.message, ...this.extra } };
  }
}
